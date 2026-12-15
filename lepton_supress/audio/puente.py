"""
Puente de audio en vivo de Lepton Supress: micrófono -> limpieza -> salida.

Basado en el prototipo medido en la etapa de pruebas. Lo
medido ahí: sin proceso no se pierden cuadros; si el proceso tarda más de
10 ms por cuadro de forma sostenida se pierde 20-25 % del audio.

Cómo está armado (tres "hilos" que trabajan en paralelo):

  1) Captura: Windows entrega el micrófono en bloques de 480 muestras
     (10 ms). Cada bloque va a la COLA DE ENTRADA; acá no se procesa nada,
     para no trabar nunca la captura.
  2) Proceso: un hilo saca bloques de la cola de entrada, llama a la función
     de proceso (la limpieza) y deja el resultado en la COLA DE SALIDA.
  3) Reproducción: Windows pide bloques para la salida. Arranca recién cuando
     hay un "colchón" de 3 cuadros, para absorber demoras ocasionales.

Si después de un pico sobran cuadros en la cola durante medio segundo, se
tira uno para que la demora no quede alta (eso también corrige la pequeña
diferencia de reloj entre micrófono y salida).

Los dispositivos se abren en modo compartido de WASAPI con `auto_convert`:
Windows convierte la frecuencia y los canales, y el programa siempre ve
48 kHz mono.

Además de lo del prototipo, acá se guarda la hora del último bloque de
captura y de salida: si dejan de llegar, es que se desconectó un dispositivo
(lo vigila el servicio).
"""

from __future__ import annotations

import collections
import math
import threading
import time
from typing import Callable, List, Optional

import numpy as np

from lepton_supress.contrato import FRAME, SAMPLE_RATE
from lepton_supress.audio.dispositivos import DispositivoCrudo, leer_wasapi

CUADROS_PARA_RECORTAR = 50       # 0,5 s seguidos con cuadros de más


def db(valor: float) -> float:
    """Nivel lineal (0..1) a decibeles respecto del máximo (dBFS), con piso -120."""
    return 20.0 * math.log10(valor) if valor > 1e-6 else -120.0


# Cuántos flujos de audio hay abiertos en ESTE proceso. Mientras haya alguno,
# no se puede reiniciar PortAudio para refrescar la lista de dispositivos.
_abiertos = 0
_candado_abiertos = threading.Lock()


def _sumar_abierto(n: int) -> None:
    global _abiertos
    with _candado_abiertos:
        _abiertos += n


class PuenteAudio:
    """
    proceso           función cuadro(480,) float32 -> cuadro(480,) float32
    idx_entrada/salida número de dispositivo de PortAudio (WASAPI)
    silenciar_salida  si es True, a la placa va SILENCIO aunque el proceso
                      devuelva audio (para pruebas y diagnóstico). Los
                      medidores igual muestran el nivel que se habría enviado.
    """

    def __init__(self, proceso: Callable[[np.ndarray], np.ndarray], idx_entrada: int,
                 idx_salida: int, silenciar_salida: bool = False, colchon_cuadros: int = 3,
                 max_cola_entrada: int = 8, max_cola_salida: int = 8, latencia="low",
                 usar_mmcss: bool = True):
        if colchon_cuadros < 1 or max_cola_salida <= colchon_cuadros:
            raise ValueError("max_cola_salida tiene que ser mayor que colchon_cuadros.")
        self.proceso = proceso
        self.idx_entrada = idx_entrada
        self.idx_salida = idx_salida
        self.silenciar_salida = silenciar_salida
        self.colchon_cuadros = colchon_cuadros
        self.max_cola_entrada = max_cola_entrada
        self.max_cola_salida = max_cola_salida
        self.latencia = latencia
        self.usar_mmcss = usar_mmcss
        self.mmcss_activo: Optional[bool] = None   # el hilo de proceso quedó en MMCSS
        self._cola_entrada = collections.deque()
        self._cola_salida = collections.deque()
        self._hay_datos = threading.Event()
        self._seguir = threading.Event()
        self._hilo = None
        self._stream_entrada = None
        self._stream_salida = None
        self._contado = False
        self._reiniciar_medidores()

    # ------------------------------------------------------------ medidores
    def _reiniciar_medidores(self):
        self._llenando_colchon = True
        self.cuadros_capturados = 0
        self.cuadros_procesados = 0
        self.cuadros_reproducidos = 0
        self.perdidos_cola_entrada = 0       # el proceso no dio abasto
        self.faltantes_salida = 0            # la salida pidió y no había: silencio
        self.descartados_cola_salida = 0     # la cola de salida se llenó
        self.recortes_demora = 0             # tirados para bajar demora acumulada
        self._exceso_seguido = 0
        self.errores_proceso = 0
        self.avisos_windows = collections.Counter()
        self.nivel_entrada = 0.0
        self.nivel_salida = 0.0
        self.tiempos_proceso = collections.deque(maxlen=500)
        self.demoras_internas = collections.deque(maxlen=500)
        self._inicio = None
        self.t_ultima_captura = None
        self.t_ultima_salida = None
        self._lat_entrada = 0.0
        self._lat_salida = 0.0

    def cuadros_perdidos(self) -> int:
        # La salida "sin datos" mientras se junta el primer colchón no cuenta.
        return (self.perdidos_cola_entrada + self.faltantes_salida
                + self.descartados_cola_salida + self.recortes_demora)

    def medidores(self) -> dict:
        demoras = list(self.demoras_internas)
        demora_interna = float(np.mean(demoras)) if demoras else 0.0
        tp = list(self.tiempos_proceso)
        return {
            "segundos_andando": (time.perf_counter() - self._inicio) if self._inicio else 0.0,
            "nivel_entrada_dbfs": round(db(self.nivel_entrada), 1),
            "nivel_salida_dbfs": round(db(self.nivel_salida), 1),
            "cuadros_capturados": self.cuadros_capturados,
            "cuadros_procesados": self.cuadros_procesados,
            "cuadros_reproducidos": self.cuadros_reproducidos,
            "cuadros_perdidos": self.cuadros_perdidos(),
            "detalle_perdidos": {
                "cola_entrada_llena": self.perdidos_cola_entrada,
                "salida_sin_datos": self.faltantes_salida,
                "cola_salida_llena": self.descartados_cola_salida,
                "recorte_demora_acumulada": self.recortes_demora,
            },
            "errores_proceso": self.errores_proceso,
            "avisos_windows": dict(self.avisos_windows),
            "proceso_ms_promedio": round(float(np.mean(tp)) * 1000, 3) if tp else 0.0,
            "proceso_ms_max": round(float(np.max(tp)) * 1000, 3) if tp else 0.0,
            "latencia_dispositivo_entrada_ms": round(self._lat_entrada * 1000, 1),
            "latencia_dispositivo_salida_ms": round(self._lat_salida * 1000, 1),
            "demora_interna_ms": round(demora_interna * 1000, 1),
            # latencia = lo que informa Windows de cada placa + lo medido entre
            # captura y entrega a la salida (no incluye la del motor).
            "latencia_estimada_ms": round(
                (self._lat_entrada + self._lat_salida + demora_interna) * 1000, 1),
        }

    def segundos_sin_captura(self) -> float:
        ref = self.t_ultima_captura or self._inicio
        return (time.perf_counter() - ref) if ref else 0.0

    def segundos_sin_salida(self) -> float:
        ref = self.t_ultima_salida or self._inicio
        return (time.perf_counter() - ref) if ref else 0.0

    def flujos_activos(self) -> bool:
        """False si Windows/PortAudio cortó alguno de los dos flujos."""
        try:
            return bool(self._stream_entrada is not None and self._stream_entrada.active
                        and self._stream_salida is not None and self._stream_salida.active)
        except Exception:
            return False

    # ------------------------------------------------------------ callbacks
    def _al_capturar(self, indata, frames, tiempo, estado):
        ahora = time.perf_counter()
        self.t_ultima_captura = ahora
        if estado:
            self.avisos_windows[str(estado).strip()] += 1
        cuadro = indata[:, 0].copy()
        self.nivel_entrada = float(np.sqrt(np.mean(cuadro * cuadro)))
        self.cuadros_capturados += 1
        if len(self._cola_entrada) >= self.max_cola_entrada:
            self._cola_entrada.popleft()     # tiramos el más viejo
            self.perdidos_cola_entrada += 1
        self._cola_entrada.append((ahora, cuadro))
        self._hay_datos.set()

    def _al_reproducir(self, outdata, frames, tiempo, estado):
        self.t_ultima_salida = time.perf_counter()
        if estado:
            self.avisos_windows[str(estado).strip()] += 1
        if self._llenando_colchon:
            if len(self._cola_salida) >= self.colchon_cuadros:
                self._llenando_colchon = False
            else:
                outdata.fill(0)
                return
        try:
            t_captura, cuadro = self._cola_salida.popleft()
        except IndexError:
            outdata.fill(0)                  # no llegó a tiempo: silencio
            self.faltantes_salida += 1
            self._llenando_colchon = True
            return
        if len(self._cola_salida) > self.colchon_cuadros:
            self._exceso_seguido += 1
            if self._exceso_seguido >= CUADROS_PARA_RECORTAR:
                try:
                    self._cola_salida.popleft()
                    self.recortes_demora += 1
                except IndexError:
                    pass
                self._exceso_seguido = 0
        else:
            self._exceso_seguido = 0
        self.demoras_internas.append(time.perf_counter() - t_captura)
        self.nivel_salida = float(np.sqrt(np.mean(cuadro * cuadro)))
        self.cuadros_reproducidos += 1
        if self.silenciar_salida:
            outdata.fill(0)
        else:
            outdata[:, 0] = cuadro

    # ------------------------------------------------------------ proceso
    def _trabajar(self):
        # Este hilo llama a la limpieza: se anota en MMCSS "Pro Audio" para
        # que Windows le dé prioridad de audio (se deshace al terminar).
        from lepton_supress.audio import rendimiento
        mmcss = rendimiento.registrar_hilo_mmcss() if self.usar_mmcss else None
        self.mmcss_activo = mmcss is not None
        try:
            self._trabajar_bucle()
        finally:
            rendimiento.revertir_hilo_mmcss(mmcss)

    def _trabajar_bucle(self):
        while self._seguir.is_set():
            if not self._cola_entrada:
                self._hay_datos.wait(0.05)
                self._hay_datos.clear()
                continue
            try:
                t_captura, cuadro = self._cola_entrada.popleft()
            except IndexError:
                continue
            t0 = time.perf_counter()
            try:
                salida = np.asarray(self.proceso(cuadro), dtype=np.float32)
                if salida.shape != (FRAME,):
                    raise ValueError(f"forma {salida.shape}")
            except Exception:
                # Última red de seguridad (la limpieza ya tiene la suya):
                # pasa la voz original para que la llamada no quede muda.
                self.errores_proceso += 1
                salida = cuadro
            self.tiempos_proceso.append(time.perf_counter() - t0)
            self.cuadros_procesados += 1
            if len(self._cola_salida) >= self.max_cola_salida:
                self._cola_salida.popleft()
                self.descartados_cola_salida += 1
            self._cola_salida.append((t_captura, salida))

    # ------------------------------------------------------------ arrancar / parar
    def arrancar(self):
        import sounddevice as sd
        if self._hilo is not None:
            raise RuntimeError("El puente ya está andando.")
        self._reiniciar_medidores()
        self._cola_entrada.clear()
        self._cola_salida.clear()
        ajustes = sd.WasapiSettings(auto_convert=True)
        _sumar_abierto(1)
        self._contado = True
        try:
            self._stream_entrada = sd.InputStream(
                device=self.idx_entrada, samplerate=SAMPLE_RATE, blocksize=FRAME,
                channels=1, dtype="float32", latency=self.latencia,
                extra_settings=ajustes, callback=self._al_capturar)
            self._stream_salida = sd.OutputStream(
                device=self.idx_salida, samplerate=SAMPLE_RATE, blocksize=FRAME,
                channels=1, dtype="float32", latency=self.latencia,
                extra_settings=ajustes, callback=self._al_reproducir)
            self._lat_entrada = float(self._stream_entrada.latency)
            self._lat_salida = float(self._stream_salida.latency)
            self._seguir.set()
            self._hilo = threading.Thread(target=self._trabajar, name="lepton-proceso",
                                          daemon=True)
            self._hilo.start()
            self._inicio = time.perf_counter()
            self._stream_salida.start()
            self._stream_entrada.start()
        except Exception:
            self.parar()
            raise

    def parar(self):
        """Para en orden: captura, salida y después el hilo de proceso."""
        for s in (self._stream_entrada, self._stream_salida):
            if s is not None:
                try:
                    s.stop()
                except Exception:
                    pass
                try:
                    s.close()
                except Exception:
                    pass
        self._seguir.clear()
        self._hay_datos.set()
        if self._hilo is not None:
            self._hilo.join(timeout=2)
        self._hilo = None
        self._stream_entrada = None
        self._stream_salida = None
        if self._contado:
            _sumar_abierto(-1)
            self._contado = False


S_OK, S_FALSE = 0, 1
COINIT_MULTITHREADED = 0x0


def iniciar_com_del_hilo() -> bool:
    """
    Inicia COM de Windows en el hilo actual. True si quedó iniciado por esta
    llamada (hay que devolverlo con `terminar_com_del_hilo` en el MISMO hilo).

    Por qué: PortAudio (WASAPI) necesita COM iniciado en el hilo que abre y
    arranca un flujo. PortAudio lo inicia solo en el hilo donde se inicializó
    (el que leyó la lista de dispositivos). Si se abre un flujo desde otro hilo
    sin COM, falla al arrancar con "Unanticipated host error" y un texto viejo
    de WDM-KS que no tiene nada que ver. Le pasaba a la calibración (su propio
    hilo) cuando el puente ya estaba abierto, o sea, casi siempre.
    """
    try:
        import ctypes
        r = ctypes.windll.ole32.CoInitializeEx(None, COINIT_MULTITHREADED)
    except Exception:       # no es Windows o no hay ole32: no hay nada que hacer
        return False
    # S_FALSE = ya estaba iniciado en este hilo (igual hay que devolverlo).
    # Otro valor (por ejemplo, el hilo ya usa otro modo de COM): no se toca.
    return r in (S_OK, S_FALSE)


def terminar_com_del_hilo() -> None:
    try:
        import ctypes
        ctypes.windll.ole32.CoUninitialize()
    except Exception:
        pass


class Grabacion:
    """Solo captura del micrófono (para calibrar). Entrega cuadros de 480.
    Se abre desde el hilo de la calibración (no el que inicializó PortAudio):
    por eso inicia COM en ese hilo (ver `iniciar_com_del_hilo`)."""

    def __init__(self, idx_entrada: int, al_cuadro: Callable[[np.ndarray], None]):
        import sounddevice as sd
        self._al_cuadro = al_cuadro
        self._hilo_com = threading.get_ident() if iniciar_com_del_hilo() else None
        _sumar_abierto(1)
        self._contado = True
        try:
            self._stream = sd.InputStream(
                device=idx_entrada, samplerate=SAMPLE_RATE, blocksize=FRAME, channels=1,
                dtype="float32", extra_settings=sd.WasapiSettings(auto_convert=True),
                callback=self._cb)
            self._stream.start()
        except Exception:
            self._stream = None
            self.cerrar()
            raise

    def _cb(self, indata, frames, tiempo, estado):
        self._al_cuadro(indata[:, 0].copy())

    def cerrar(self):
        s, self._stream = getattr(self, "_stream", None), None
        if s is not None:
            try:
                s.stop()
                s.close()
            except Exception:
                pass
        if self._contado:
            _sumar_abierto(-1)
            self._contado = False
        # COM se devuelve en el mismo hilo que lo inició (si se cierra desde
        # otro, se deja: Windows lo libera cuando termina ese hilo).
        if getattr(self, "_hilo_com", None) == threading.get_ident():
            self._hilo_com = None
            terminar_com_del_hilo()


class BackendSounddevice:
    """
    Acceso a la placa de sonido real (WASAPI vía sounddevice).
    El servicio habla SOLO con este objeto, así en las pruebas se puede
    reemplazar por uno falso sin placa de sonido.
    """

    def __init__(self, usar_mmcss: bool = True):
        self._ultima_lista: Optional[List[DispositivoCrudo]] = None
        self.usar_mmcss = usar_mmcss

    def leer_dispositivos(self, refrescar: bool = True) -> List[DispositivoCrudo]:
        """Refresca solo si no hay audio abierto en este proceso (si no, usa la última lista)."""
        with _candado_abiertos:
            se_puede = _abiertos == 0
        if self._ultima_lista is None or (refrescar and se_puede):
            self._ultima_lista = leer_wasapi(refrescar=refrescar and se_puede)
        return list(self._ultima_lista)

    def crear_puente(self, proceso, idx_entrada: int, idx_salida: int,
                     silenciar_salida: bool = False) -> PuenteAudio:
        return PuenteAudio(proceso, idx_entrada, idx_salida, silenciar_salida=silenciar_salida,
                           usar_mmcss=self.usar_mmcss)

    def abrir_grabacion(self, idx_entrada: int, al_cuadro) -> Grabacion:
        return Grabacion(idx_entrada, al_cuadro)
