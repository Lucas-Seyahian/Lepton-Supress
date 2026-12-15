"""
Núcleo del servicio de audio de Lepton Supress.

Toda la lógica (arrancar, cambiar en caliente, fallas, desconexiones,
calibración) vive acá, en una clase común y corriente. El proceso trabajador
(trabajador.py) solo la conecta con la tubería que va a la ventana. Así se
puede probar entera sin multiprocessing y sin placa de sonido (con un
"backend" falso).

Hilos dentro del proceso trabajador:
  - el que recibe órdenes de la ventana (llama a iniciar/aplicar/...);
  - el de estado, que cada 100 ms llama a `vigilar()` y manda la foto;
  - los del puente (captura, proceso, salida);
  - uno de fondo por cada cadena que se arma (puede tardar ~4 s);
  - uno para la calibración, si hay una en curso.
"""

from __future__ import annotations

import queue
import threading
import time
from dataclasses import replace
from typing import Callable, Optional

import numpy as np

from lepton_supress.contrato import (FRAME, MODO_RUIDO, MOTOR_CALIDAD, SAMPLE_RATE, Config,
                                     Estado, buscar_nombre)
from lepton_supress.audio import rendimiento
from lepton_supress.audio.cadena import ProcesadorSeguro
from lepton_supress.audio.dispositivos import (elegir_microfono, elegir_salida, es_cable_virtual,
                                               nombre_corto)

# Si el micrófono o la salida no entregan audio durante este tiempo, se da
# por desconectado. Al arrancar se espera un poco más.
SEGUNDOS_SIN_AUDIO = 1.5
SEGUNDOS_GRACIA_ARRANQUE = 3.0
CUADROS_CALENTAMIENTO = 100      # en la medición, el primer segundo no cuenta

MENSAJE_FALLA_CARGA = ("No se pudo preparar la limpieza. Tu voz está pasando SIN "
                       "limpiar. Probá apagar y volver a encender.")
# Aviso de lentitud: si el promedio de los últimos ~3 s supera este tiempo por
# cuadro de 10 ms, la PC no llega a tiempo de forma sostenida.
MS_POR_CUADRO_LENTO = 7.0
MENSAJE_LENTO_CALIDAD = ("Esta computadora no llega a tiempo con «Mejor calidad». "
                         "Probá «Liviano» en Ajustes › Opciones avanzadas (abajo de todo).")
MENSAJE_LENTO_OTRO = ("Esta computadora no llega a tiempo con la limpieza. Cerrá "
                      "otros programas pesados y probá de nuevo.")

MENSAJE_FALLA_CADENA = ("La limpieza tuvo un problema. Tu voz está pasando SIN "
                        "limpiar para que la llamada no se corte. Probá apagar y "
                        "volver a encender.")


_DE_LA_CONFIG = object()    # _abrir_puente: usar el micrófono de la configuración


def aviso_no_se_pudo_abrir(elegido: str, en_uso: str) -> str:
    return (f"No pude abrir tu micrófono «{nombre_corto(elegido)}» (¿lo está usando otro "
            f"programa?). Sigo con «{nombre_corto(en_uso)}».")


def _mensaje_no_abre_calibracion(nombre_mic: str, e: Exception) -> str:
    """La calibración no pudo abrir el micrófono (por ejemplo, otro programa lo
    tomó en modo exclusivo o se desconectó justo). Qué hacer, y el detalle al final."""
    return (f"No pude escuchar tu micrófono «{nombre_corto(nombre_mic)}» para calibrar. "
            "Revisá que esté conectado y probá de nuevo. Si sigue pasando, cerrá "
            "Lepton Supress (clic derecho en el ícono junto al reloj › Salir), "
            f"volvé a abrirlo y calibrá otra vez. (Detalle técnico: {type(e).__name__}: {e})")


def _abrir_error(e: Exception) -> str:
    return ("No pude abrir el micrófono o la salida de audio. Puede que otro "
            "programa lo esté usando en modo exclusivo o que se haya desconectado. "
            f"(Detalle técnico: {e})")


class NucleoServicio:
    def __init__(self, backend, fabrica_cadena: Callable, medir_nivel: Callable,
                 silenciar_salida: bool = False,
                 enviar: Optional[Callable[[tuple], None]] = None,
                 usar_mmcss: bool = True):
        self.backend = backend
        self.fabrica_cadena = fabrica_cadena
        self.medir_nivel = medir_nivel
        self.silenciar_salida = silenciar_salida
        self.enviar = enviar or (lambda msg: None)
        self.usar_mmcss = usar_mmcss
        self.info_proceso: dict = {}            # lo que dejó rendimiento.preparar_proceso
        self.mmcss_calibracion: Optional[bool] = None
        self.mmcss_medicion: Optional[bool] = None
        self._midiendo = False
        self._candado = threading.RLock()
        self._cfg = Config()
        self._puente = None
        self._procesador: Optional[ProcesadorSeguro] = None
        self._microfono = None          # DispositivoCrudo en uso
        self._salida = None
        self._activo = False
        self._generacion = 0            # cada armado de cadena tiene su número
        self._cargando = False
        self._error_fatal: Optional[str] = None   # por qué está parado
        self._aviso: Optional[str] = None         # aviso estando activo
        self._error_carga: Optional[str] = None   # no se pudo armar la cadena
        self._perdidos_previos = 0      # cuadros perdidos de puentes anteriores (misma sesión)
        self._t_arranque_puente = 0.0
        self._cerrado = False
        # calibración
        self._calibrando = False
        self._cancelar_calibracion = threading.Event()
        self._hilo_calibracion: Optional[threading.Thread] = None
        # mediciones internas (para pruebas y diagnóstico)
        self.t_ultima_instalacion: Optional[float] = None
        self.segundos_ultima_reapertura: Optional[float] = None
        self.ultimo_error_tecnico: Optional[str] = None

    # ================================================================ órdenes
    def iniciar(self, cfg: Config) -> None:
        with self._candado:
            if self._cerrado:
                return
            if self._activo:
                self.aplicar(cfg)
                return
            self._cfg = replace(cfg)
            self._error_fatal = None
            self._aviso = None
            self._error_carga = None
            self._perdidos_previos = 0
            self._procesador = ProcesadorSeguro()
            if not self._abrir_puente(refrescar=True):
                self._procesador = None
                return
            self._activo = True
            self._lanzar_carga(self._cfg)

    def detener(self) -> None:
        with self._candado:
            self._generacion += 1       # descarta cadenas que se estén armando
            self._cerrar_puente()
            self._activo = False
            self._cargando = False
            self._procesador = None
            self._aviso = None
            self._error_carga = None

    def aplicar(self, cfg: Config) -> None:
        self._aplicar(cfg, reabrir=False)

    def reabrir(self, cfg: Config) -> None:
        """Como aplicar(), pero si se está usando otro micrófono distinto del
        elegido (porque no estaba al abrir), vuelve a abrir para tomar el
        elegido. La ventana lo pide cuando ve que el elegido reapareció."""
        self._aplicar(cfg, reabrir=True)

    def _usa_el_elegido(self) -> bool:
        """¿El micrófono abierto es el que pide la configuración?"""
        if self._microfono is None or not self._cfg.microfono:
            return True        # "Automático": no hay un elegido al que volver
        if es_cable_virtual(self._cfg.microfono):
            return True        # el micrófono virtual nunca se usa como entrada
        return buscar_nombre([self._microfono.nombre], self._cfg.microfono) is not None

    def _aplicar(self, cfg: Config, reabrir: bool) -> None:
        with self._candado:
            if self._cerrado:
                return
            viejo, self._cfg = self._cfg, replace(cfg)
            if not self._activo:
                return
            cambia_disp = (cfg.microfono != viejo.microfono or cfg.salida != viejo.salida)
            volviendo = False       # volver al elegido sin que cambie la configuración
            if reabrir and not cambia_disp:
                # Reabrir corta el audio un instante: solo si hace falta. Durante
                # una calibración no (refrescar la lista de Windows la cortaría).
                volviendo = cambia_disp = not self._usa_el_elegido() and not self._calibrando
            t_corte = time.monotonic()
            cambia_cadena = (cfg.modo != viejo.modo or cfg.motor != viejo.motor
                             or cfg.nivel_voz_dbfs != viejo.nivel_voz_dbfs
                             or cfg.sensibilidad_db != viejo.sensibilidad_db)
            if cambia_disp:
                # Primero se cierra (para poder refrescar la lista de Windows y
                # ver dispositivos recién enchufados) y se vuelve a abrir.
                anterior = self._microfono
                self._cerrar_puente()
                self._aviso = None
                if not self._abrir_puente(refrescar=True):
                    if (volviendo and anterior is not None
                            and self._abrir_puente(refrescar=True, microfono=anterior.nombre)):
                        # El elegido está pero no se pudo abrir (por ejemplo, otro
                        # programa lo usa en modo exclusivo): se sigue con el que
                        # estaba, para no dejar la llamada muda.
                        self._error_fatal = None
                        self._aviso = aviso_no_se_pudo_abrir(cfg.microfono, anterior.nombre)
                        self._procesador.pedir_reinicio()
                        return
                    self._activo = False
                    self._cargando = False
                    self._generacion += 1
                    self._procesador = None
                    return
                self._procesador.pedir_reinicio()
                # Cuánto estuvo cerrado el audio (cerrar, releer la lista, abrir).
                self.segundos_ultima_reapertura = time.monotonic() - t_corte
            if cambia_cadena:
                self._lanzar_carga(self._cfg)

    def cerrar(self) -> None:
        self._cancelar_calibracion.set()
        with self._candado:
            self._cerrado = True
        self.detener()
        h = self._hilo_calibracion
        if h is not None:
            h.join(timeout=3)

    # ================================================================ puente
    def _abrir_puente(self, refrescar: bool, microfono=_DE_LA_CONFIG) -> bool:
        """Elige dispositivos y abre el puente. False (con _error_fatal) si no se pudo.
        `microfono`: pedir este en vez del de la configuración."""
        try:
            crudos = self.backend.leer_dispositivos(refrescar)
        except Exception as e:  # noqa: BLE001
            self._error_fatal = f"No pude leer los dispositivos de audio de Windows. ({e})"
            return False
        mic = elegir_microfono(crudos, self._cfg.microfono if microfono is _DE_LA_CONFIG
                               else microfono)
        sal = elegir_salida(crudos, self._cfg.salida)
        if mic.error or sal.error:
            self._error_fatal = mic.error or sal.error
            return False
        avisos = [a for a in (mic.aviso, sal.aviso) if a]
        try:
            puente = self.backend.crear_puente(self._procesador.procesar, mic.dispositivo.indice,
                                               sal.dispositivo.indice, self.silenciar_salida)
            puente.arrancar()
        except Exception as e:  # noqa: BLE001
            self._error_fatal = _abrir_error(e)
            return False
        self._puente = puente
        self._microfono = mic.dispositivo
        self._salida = sal.dispositivo
        self._aviso = " ".join(avisos) or None
        self._t_arranque_puente = time.monotonic()
        return True

    def _cerrar_puente(self) -> None:
        p, self._puente = self._puente, None
        if p is not None:
            try:
                self._perdidos_previos += p.cuadros_perdidos()
            except Exception:
                pass
            try:
                p.parar()
            except Exception:
                pass

    # ================================================================ cadena
    def _lanzar_carga(self, cfg: Config) -> None:
        """Arma la cadena nueva de fondo; mientras tanto sigue la anterior."""
        self._generacion += 1
        gen = self._generacion
        self._cargando = True
        hilo = threading.Thread(target=self._cargar, args=(gen, replace(cfg)),
                                name=f"lepton-carga-{gen}", daemon=True)
        hilo.start()

    def _cargar(self, gen: int, cfg: Config) -> None:
        try:
            cadena = self.fabrica_cadena(cfg.modo, cfg.motor, nivel_voz_dbfs=cfg.nivel_voz_dbfs,
                                         sensibilidad_db=cfg.sensibilidad_db)
            if cadena is None or not hasattr(cadena, "procesar"):
                raise TypeError("la fábrica no devolvió una cadena")
            error = None
        except Exception as e:  # noqa: BLE001
            cadena, error = None, f"{type(e).__name__}: {e}"
        with self._candado:
            if gen != self._generacion or not self._activo or self._procesador is None:
                return                          # quedó vieja: la descartamos
            self._cargando = False
            if error is not None:
                self._error_carga = MENSAJE_FALLA_CARGA
                self.ultimo_error_tecnico = error
                # Si había una cadena anterior andando, sigue esa.
                if self._procesador.cadena is None:
                    self._procesador.abandonada = True
                return
            self._error_carga = None
            self._procesador.instalar(cadena)
            self.t_ultima_instalacion = time.monotonic()

    # ================================================================ vigilancia
    def vigilar(self) -> None:
        """Se llama cada 100 ms: detecta dispositivos desconectados."""
        with self._candado:
            p = self._puente
            if not self._activo or p is None:
                return
            if time.monotonic() - self._t_arranque_puente < SEGUNDOS_GRACIA_ARRANQUE:
                if p.flujos_activos():
                    return
            sin_mic = p.segundos_sin_captura() > SEGUNDOS_SIN_AUDIO
            sin_sal = p.segundos_sin_salida() > SEGUNDOS_SIN_AUDIO
            if not (sin_mic or sin_sal or not p.flujos_activos()):
                return
            mic, sal = self._microfono, self._salida
            self.detener()
            # Ahora que no hay nada abierto se puede mirar qué sigue conectado.
            try:
                nombres = {c.nombre for c in self.backend.leer_dispositivos(True)}
            except Exception:
                nombres = set()
            if mic is not None and mic.nombre not in nombres:
                self._error_fatal = (f"Se desconectó el micrófono '{nombre_corto(mic.nombre)}'. "
                                     "Conectalo de nuevo y volvé a encender la limpieza.")
            elif sal is not None and sal.nombre not in nombres:
                self._error_fatal = (f"Se desconectó la salida '{nombre_corto(sal.nombre)}'. "
                                     "Revisá el micrófono virtual y volvé a encender la limpieza.")
            elif sin_mic:
                self._error_fatal = ("El micrófono dejó de mandar sonido (¿se desconectó?). "
                                     "Revisalo y volvé a encender la limpieza.")
            else:
                self._error_fatal = ("Se cortó el audio de salida (¿se desconectó algo?). "
                                     "Revisalo y volvé a encender la limpieza.")

    # ================================================================ estado
    def foto(self) -> Estado:
        with self._candado:
            e = Estado(activo=self._activo, cargando=self._cargando and self._activo,
                       modo=self._cfg.modo, motor=self._cfg.motor)
            if self._activo:
                e.microfono = self._microfono.nombre if self._microfono else None
                e.salida = self._salida.nombre if self._salida else None
            p, proc = self._puente, self._procesador
            if p is not None:
                m = p.medidores()
                e.nivel_entrada_db = max(-120.0, float(m["nivel_entrada_dbfs"]))
                e.nivel_salida_db = max(-120.0, float(m["nivel_salida_dbfs"]))
                e.cuadros_perdidos = self._perdidos_previos + int(m["cuadros_perdidos"])
                e.latencia_ms = float(m["latencia_estimada_ms"])
            else:
                e.cuadros_perdidos = self._perdidos_previos
            if proc is not None:
                e.ms_por_cuadro = round(proc.ms_por_cuadro, 3)
                e.latencia_ms = round(e.latencia_ms + proc.latencia_ms, 1)
                e.compuerta_abierta = proc.compuerta_abierta
                e.pasando_sin_limpiar = proc.pasando_sin_limpiar
            mensaje_cadena = None
            if proc is not None and proc.pasando_sin_limpiar and self._error_carga is None:
                mensaje_cadena = MENSAJE_FALLA_CADENA
            mensaje_lento = None
            if (proc is not None and proc.cadena is not None and proc.promedio_completo
                    and proc.ms_por_cuadro > MS_POR_CUADRO_LENTO):
                mensaje_lento = (MENSAJE_LENTO_CALIDAD if self._cfg.motor == MOTOR_CALIDAD
                                 else MENSAJE_LENTO_OTRO)
            # Regla del contrato: `error` solo cuando algo impide funcionar
            # (activo=False); con el servicio andando, todo mensaje va en `aviso`.
            if self._activo:
                e.error = None
                e.aviso = (self._error_fatal or self._error_carga or mensaje_cadena
                           or mensaje_lento or self._aviso)
            else:
                e.error = self._error_fatal
                e.aviso = None
            return e

    def info_rendimiento(self) -> dict:
        """Qué ajustes de rendimiento quedaron puestos (para soporte y pruebas)."""
        p = self._puente
        return {**self.info_proceso,
                "mmcss_hilo_audio": getattr(p, "mmcss_activo", None) if p is not None else None,
                "mmcss_calibracion": self.mmcss_calibracion,
                "mmcss_medicion": self.mmcss_medicion}

    def medidores_puente(self) -> dict:
        p = self._puente
        return p.medidores() if p is not None else {}

    # ================================================================ calibración
    def calibrar(self, cfg: Config, segundos: float, ident) -> None:
        with self._candado:
            if self._cerrado:
                self.enviar(("calib_fin", ident, None, "El servicio de audio se está cerrando."))
                return
            if self._calibrando:
                self.enviar(("calib_fin", ident, None, "Ya hay una calibración en curso."))
                return
            self._calibrando = True
            self._cancelar_calibracion.clear()
            h = threading.Thread(target=self._calibrar, args=(replace(cfg), float(segundos), ident),
                                 name="lepton-calibracion", daemon=True)
            self._hilo_calibracion = h
            h.start()

    def _calibrar(self, cfg: Config, segundos: float, ident) -> None:
        # Este hilo llama a la cadena: mismo trato que el hilo de audio (MMCSS).
        mmcss = rendimiento.registrar_hilo_mmcss() if self.usar_mmcss else None
        self.mmcss_calibracion = mmcss is not None
        try:
            self._calibrar_hilo(cfg, segundos, ident)
        finally:
            rendimiento.revertir_hilo_mmcss(mmcss)

    def _calibrar_hilo(self, cfg: Config, segundos: float, ident) -> None:
        nivel, error = None, None
        grabacion = None
        trozos = []
        try:
            self.enviar(("calib_progreso", ident, 0.0))
            crudos = self.backend.leer_dispositivos(True)
            mic = elegir_microfono(crudos, cfg.microfono)
            if mic.error:
                raise _ErrorUsuario(mic.error)
            cadena = self.fabrica_cadena(MODO_RUIDO, cfg.motor, nivel_voz_dbfs=None,
                                         sensibilidad_db=cfg.sensibilidad_db)
            if self._cancelar_calibracion.is_set():
                raise _ErrorUsuario("Se canceló la calibración.")
            cola: "queue.Queue[np.ndarray]" = queue.Queue(maxsize=1000)

            def al_cuadro(c):
                try:
                    cola.put_nowait(c)
                except queue.Full:
                    pass
            try:
                grabacion = self.backend.abrir_grabacion(mic.dispositivo.indice, al_cuadro)
            except Exception as e:  # noqa: BLE001
                raise _ErrorUsuario(_mensaje_no_abre_calibracion(mic.dispositivo.nombre, e))
            total = max(1, int(round(segundos * SAMPLE_RATE / FRAME)))
            hechos = 0
            ultimo_aviso = 0.0
            while hechos < total:
                if self._cancelar_calibracion.is_set():
                    raise _ErrorUsuario("Se canceló la calibración.")
                try:
                    c = cola.get(timeout=2.0)
                except queue.Empty:
                    raise _ErrorUsuario("El micrófono dejó de mandar sonido durante la "
                                        "calibración. Revisalo y probá de nuevo.")
                try:
                    trozos.append(_validar(cadena.procesar(c.copy())))
                except Exception as e:  # noqa: BLE001
                    raise _ErrorUsuario("La limpieza tuvo un problema durante la calibración. "
                                        f"Probá de nuevo. (Detalle técnico: {e})")
                hechos += 1
                frac = hechos / total
                if frac - ultimo_aviso >= 0.02 or hechos == total:
                    ultimo_aviso = frac
                    self.enviar(("calib_progreso", ident, frac))
            grabacion.cerrar()
            grabacion = None
            audio = np.concatenate(trozos).astype(np.float32)
            trozos.clear()
            nivel = self.medir_nivel(audio)
            del audio     # el audio grabado NO se guarda en ningún lado
            if nivel is None:
                error = ("No escuché tu voz lo suficiente. Probá de nuevo hablando "
                         "normal, cerca del micrófono.")
            else:
                nivel = float(nivel)
        except _ErrorUsuario as e:
            error = str(e)
        except Exception as e:  # noqa: BLE001
            error = f"No se pudo calibrar. (Detalle técnico: {type(e).__name__}: {e})"
        finally:
            if grabacion is not None:
                try:
                    grabacion.cerrar()
                except Exception:
                    pass
            trozos.clear()
            with self._candado:
                self._calibrando = False
        if error is not None:
            nivel = None
        self.enviar(("calib_fin", ident, nivel, error))

    # ================================================================ medición de motores
    def medir_motores(self, motores, segundos, ident) -> None:
        """Mide cada motor a ritmo real (un cuadro cada 10 ms), sin abrir dispositivos."""
        with self._candado:
            if self._activo or self._midiendo or self._cerrado:
                self.enviar(("medicion_fin", ident, {"error": "Detené la limpieza antes de medir."}))
                return
            self._midiendo = True
        threading.Thread(target=self._medir, args=(list(motores), float(segundos), ident),
                         name="lepton-medicion", daemon=True).start()

    def _medir(self, motores, segundos, ident):
        mmcss = rendimiento.registrar_hilo_mmcss() if self.usar_mmcss else None
        self.mmcss_medicion = mmcss is not None
        resultados = {"rendimiento": None, "motores": {}}
        try:
            azar = np.random.default_rng(1234)
            t = np.arange(FRAME) / SAMPLE_RATE
            for motor in motores:
                r = {}
                try:
                    t0 = time.perf_counter()
                    cadena = self.fabrica_cadena(MODO_RUIDO, motor, nivel_voz_dbfs=None,
                                                 sensibilidad_db=3.0)
                    r["segundos_carga"] = round(time.perf_counter() - t0, 2)
                    total = max(1, int(round(segundos * SAMPLE_RATE / FRAME)))
                    tiempos = []
                    proximo = time.perf_counter()
                    for i in range(total + CUADROS_CALENTAMIENTO):
                        if self._cancelar_calibracion.is_set():
                            raise RuntimeError("cancelada")
                        # "voz" de prueba: un tono más ruido, sin micrófono
                        cuadro = (0.05 * np.sin(2 * np.pi * 220 * (t + i * FRAME / SAMPLE_RATE))
                                  + 0.01 * azar.standard_normal(FRAME)).astype(np.float32)
                        a = time.perf_counter()
                        cadena.procesar(cuadro)
                        if i >= CUADROS_CALENTAMIENTO:
                            tiempos.append((time.perf_counter() - a) * 1000.0)
                        # ritmo real: un cuadro cada 10 ms (si se atrasa, no se "recupera")
                        proximo += FRAME / SAMPLE_RATE
                        espera = proximo - time.perf_counter()
                        if espera > 0:
                            time.sleep(espera)
                        else:
                            proximo = time.perf_counter()
                    arr = np.array(tiempos)
                    r.update({"cuadros": int(arr.size),
                              "mediana_ms": round(float(np.median(arr)), 2),
                              "p99_ms": round(float(np.percentile(arr, 99)), 2),
                              "max_ms": round(float(arr.max()), 2),
                              "promedio_ms": round(float(arr.mean()), 2),
                              "pct_mayor_10ms": round(float((arr > 10.0).mean() * 100), 1)})
                    del cadena
                except Exception as e:  # noqa: BLE001
                    r["error"] = f"{type(e).__name__}: {e}"
                resultados["motores"][motor] = r
            resultados["rendimiento"] = {
                **self.info_rendimiento(),
                "freno_leido_ahora": rendimiento.leer_freno_energia(),
                "prioridad_ahora": rendimiento.leer_prioridad()}
        finally:
            rendimiento.revertir_hilo_mmcss(mmcss)
            with self._candado:
                self._midiendo = False
        self.enviar(("medicion_fin", ident, resultados))


class _ErrorUsuario(Exception):
    """Error con un mensaje ya pensado para mostrarle al usuario."""


def _validar(salida) -> np.ndarray:
    from lepton_supress.audio.cadena import validar_cuadro
    return validar_cuadro(salida)
