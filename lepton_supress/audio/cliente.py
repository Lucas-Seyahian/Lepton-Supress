"""
ClienteServicio: lo que usa la ventana de Lepton Supress para manejar el audio.

Cumple `contrato.ServicioAudio`. Por dentro lanza un PROCESO APARTE (el
trabajador, ver trabajador.py) que es el que abre el micrófono, limpia y
entrega la voz. La ventana nunca espera al audio:

  - iniciar / detener / aplicar / reabrir / calibrar / cerrar mandan una orden por la
    tubería y vuelven enseguida.
  - estado() devuelve la última foto que mandó el trabajador (unas 10 por
    segundo). No bloquea.
  - listar_dispositivos() se resuelve acá mismo, en el proceso de la ventana
    (lee la lista de Windows; tarda unas decenas de milisegundos).

Si el trabajador se muere, estado().error lo dice en español simple y el
próximo iniciar() lanza uno nuevo.

AVISOS DE CALIBRACIÓN (importante para la ventana): `al_progreso` y
`al_terminar` se llaman desde un HILO DEL CLIENTE ("lepton-avisos"), NO desde
el hilo de la ventana. Con Qt hay que pasarlos al hilo de la ventana (por
ejemplo emitiendo una señal, o con QMetaObject.invokeMethod / QTimer).
Si un aviso tira un error, se ignora (no rompe el servicio).

REQUISITO de multiprocessing en modo spawn: el programa principal de la
ventana tiene que estar protegido con `if __name__ == "__main__":` (y si se
empaqueta con PyInstaller, llamar a multiprocessing.freeze_support() al
principio).
"""

from __future__ import annotations

import itertools
import multiprocessing
import queue
import threading
import time
from dataclasses import asdict, fields, replace
from typing import Callable, Optional

from lepton_supress.contrato import Config, Dispositivos, Estado
from lepton_supress.audio.trabajador import OpcionesTrabajador, principal

MENSAJE_TRABAJADOR_MUERTO = (
    "El servicio de audio se cerró de golpe. Tu micrófono no se está limpiando. "
    "Volvé a encender la limpieza; si vuelve a pasar, avisale a soporte.")
MENSAJE_NO_ARRANCA = (
    "No se pudo poner en marcha el servicio de audio. Cerrá y volvé a abrir "
    "Lepton Supress; si sigue igual, avisale a soporte.")


def _estado_desde_dict(d: dict) -> Estado:
    validos = {f.name for f in fields(Estado)}
    return Estado(**{k: v for k, v in d.items() if k in validos})


class ClienteServicio:
    """
    Parámetros (todos opcionales; la app los usa sin argumentos):
      fabrica_cadena    función como motores.crear_cadena (para pruebas)
      medir_nivel_voz   función como motores.medir_nivel_voz (para pruebas)
      fabrica_backend   crea el acceso a la placa de sonido (para pruebas
                        sin placa). Se usa en el trabajador y para listar.
      silenciar_salida  True = a la salida va silencio digital (pruebas y
                        diagnóstico); los medidores igual funcionan.
      prioridad, quitar_freno_energia, mmcss, simular_falla_rendimiento
                        ajustes de rendimiento del trabajador (ver
                        rendimiento.py); la app usa los valores por defecto.
                        Existen para medir el "antes" y para las pruebas.
    Las funciones tienen que estar definidas a nivel de módulo (se mandan al
    otro proceso por nombre).
    """

    def __init__(self, fabrica_cadena: Optional[Callable] = None,
                 medir_nivel_voz: Optional[Callable] = None,
                 fabrica_backend: Optional[Callable] = None,
                 silenciar_salida: bool = False,
                 prioridad: Optional[str] = "above_normal",
                 quitar_freno_energia: bool = True, mmcss: bool = True,
                 simular_falla_rendimiento: bool = False):
        self._opciones = OpcionesTrabajador(
            fabrica_cadena=fabrica_cadena, medir_nivel_voz=medir_nivel_voz,
            fabrica_backend=fabrica_backend, silenciar_salida=silenciar_salida,
            prioridad=prioridad, quitar_freno_energia=quitar_freno_energia, mmcss=mmcss,
            simular_falla_rendimiento=simular_falla_rendimiento)
        self._ctx = multiprocessing.get_context("spawn")
        self._candado = threading.RLock()
        self._candado_envio = threading.Lock()
        self._estado = Estado()
        self._proceso = None
        self._conn = None
        self._hilo_escucha = None
        self._cerrando = False
        self._cerrado = False
        self._backend_local = None
        self._ids = itertools.count(1)
        self._calibraciones = {}          # id -> (al_progreso, al_terminar)
        self.pid_trabajador: Optional[int] = None
        self.fotos_recibidas = 0          # cuántos estados llegaron (diagnóstico)
        # Ajustes de rendimiento que quedaron puestos en el trabajador (freno de
        # energía, prioridad, MMCSS). Solo para soporte y pruebas.
        self.rendimiento: Optional[dict] = None
        self._mediciones = {}             # id -> al_terminar
        # Los avisos a la ventana salen de este hilo (ver docstring del módulo).
        self._avisos: "queue.Queue" = queue.Queue()
        self._hilo_avisos = threading.Thread(target=self._bucle_avisos, name="lepton-avisos",
                                             daemon=True)
        self._hilo_avisos.start()

    # ================================================================ contrato
    def listar_dispositivos(self) -> Dispositivos:
        from lepton_supress.audio.dispositivos import listar_dispositivos
        with self._candado:
            if self._backend_local is None:
                if self._opciones.fabrica_backend is not None:
                    self._backend_local = self._opciones.fabrica_backend()
                else:
                    from lepton_supress.audio.puente import BackendSounddevice
                    self._backend_local = BackendSounddevice()
            return listar_dispositivos(self._backend_local.leer_dispositivos, refrescar=True)

    def iniciar(self, cfg: Config) -> None:
        with self._candado:
            if self._cerrado:
                return
            if not self._asegurar_trabajador():
                return
            # Foto provisoria hasta que conteste el trabajador.
            self._estado = replace(self._estado, cargando=True, error=None, aviso=None,
                                   modo=cfg.modo, motor=cfg.motor)
        self._enviar(("iniciar", asdict(cfg)))

    def detener(self) -> None:
        if self._vivo():
            self._enviar(("detener",))

    def aplicar(self, cfg: Config) -> None:
        if self._vivo():
            self._enviar(("aplicar", asdict(cfg)))

    def reabrir(self, cfg: Config) -> None:
        if self._vivo():
            self._enviar(("reabrir", asdict(cfg)))

    def estado(self) -> Estado:
        with self._candado:
            return replace(self._estado)

    def calibrar(self, cfg: Config, segundos: float = 20.0,
                 al_progreso: Optional[Callable[[float], None]] = None,
                 al_terminar: Optional[Callable[[Optional[float], Optional[str]], None]] = None) -> None:
        ident = next(self._ids)
        with self._candado:
            ok = (not self._cerrado) and self._asegurar_trabajador()
            if ok:
                self._calibraciones[ident] = (al_progreso, al_terminar)
        if not ok:
            self._avisar(al_terminar, None, MENSAJE_NO_ARRANCA)
            return
        if not self._enviar(("calibrar", asdict(cfg), float(segundos), ident)):
            self._terminar_calibracion(ident, None, MENSAJE_TRABAJADOR_MUERTO)

    def medir_motores(self, motores=("calidad", "liviano"), segundos: float = 10.0,
                      al_terminar: Optional[Callable[[dict], None]] = None) -> None:
        """
        (Extra, para el diagnóstico; no está en el contrato.) Mide cada motor
        DENTRO del trabajador a ritmo real (un cuadro cada 10 ms), sin abrir
        micrófono ni salida. `al_terminar(resultados)` llega en el hilo de avisos.
        """
        ident = next(self._ids)
        with self._candado:
            ok = (not self._cerrado) and self._asegurar_trabajador()
            if ok:
                self._mediciones[ident] = al_terminar
        if not ok or not self._enviar(("medir_motores", list(motores), float(segundos), ident)):
            self._mediciones.pop(ident, None)
            self._avisar(al_terminar, {"error": MENSAJE_NO_ARRANCA})

    def cerrar(self) -> None:
        """Apaga el trabajador en orden (si no contesta en 3 s, se lo corta)."""
        with self._candado:
            if self._cerrado:
                return
            self._cerrado = True
            self._cerrando = True
            p, conn, escucha = self._proceso, self._conn, self._hilo_escucha
        if p is not None:
            self._enviar(("cerrar",))
            p.join(timeout=3)
            if p.is_alive():
                p.terminate()
                p.join(timeout=2)
        if conn is not None:
            try:
                conn.close()
            except Exception:
                pass
        if escucha is not None and escucha is not threading.current_thread():
            escucha.join(timeout=2)
        for ident in list(self._calibraciones):
            self._terminar_calibracion(ident, None, "Se cerró Lepton Supress antes de terminar.")
        with self._candado:
            self._estado = replace(self._estado, activo=False, cargando=False)
        self._avisos.put(None)
        self._hilo_avisos.join(timeout=2)

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.cerrar()
        return False

    # ================================================================ interno
    def _vivo(self) -> bool:
        p = self._proceso
        return p is not None and p.is_alive()

    def _asegurar_trabajador(self) -> bool:
        """Lanza el proceso trabajador si no hay uno vivo. True si quedó andando."""
        if self._vivo() and self._conn is not None:
            return True
        self._descartar_trabajador()
        try:
            conn_aca, conn_alla = self._ctx.Pipe(duplex=True)
            p = self._ctx.Process(target=principal, args=(conn_alla, self._opciones),
                                  name="LeptonSupress-audio", daemon=True)
            p.start()
            conn_alla.close()      # así, si el trabajador muere, acá nos enteramos
        except Exception as e:  # noqa: BLE001
            self._estado = Estado(error=f"{MENSAJE_NO_ARRANCA} (Detalle técnico: {e})")
            return False
        self._proceso, self._conn = p, conn_aca
        self._hilo_escucha = threading.Thread(target=self._escuchar, args=(p, conn_aca),
                                              name="lepton-escucha", daemon=True)
        self._hilo_escucha.start()
        return True

    def _descartar_trabajador(self) -> None:
        p, self._proceso = self._proceso, None
        c, self._conn = self._conn, None
        if c is not None:
            try:
                c.close()
            except Exception:
                pass
        if p is not None:
            try:
                if p.is_alive():
                    p.terminate()
                p.join(timeout=2)
            except Exception:
                pass

    def _enviar(self, msg) -> bool:
        conn = self._conn
        if conn is None:
            return False
        with self._candado_envio:
            try:
                conn.send(msg)
                return True
            except (OSError, EOFError, BrokenPipeError, ValueError):
                return False

    def _escuchar(self, proceso, conn) -> None:
        """Hilo que recibe lo que manda el trabajador."""
        while True:
            try:
                msg = conn.recv()
            except (EOFError, OSError, ValueError):
                break
            except Exception:
                continue
            tipo = msg[0]
            if tipo == "estado":
                with self._candado:
                    if self._proceso is proceso:
                        self._estado = _estado_desde_dict(msg[1])
                        self.fotos_recibidas += 1
            elif tipo == "listo":
                self.pid_trabajador = msg[1]
            elif tipo == "rendimiento":
                self.rendimiento = msg[1]
            elif tipo == "medicion_fin":
                self._avisar(self._mediciones.pop(msg[1], None), msg[2])
            elif tipo == "calib_progreso":
                cb = self._calibraciones.get(msg[1])
                if cb is not None:
                    self._avisar(cb[0], msg[2])
            elif tipo == "calib_fin":
                self._terminar_calibracion(msg[1], msg[2], msg[3])
            elif tipo == "cerrado":
                break
        # Se cortó la tubería: o lo cerramos nosotros, o el trabajador murió.
        with self._candado:
            if self._proceso is not proceso:
                return
            murio = not self._cerrando
            if murio:
                self._estado = Estado(error=MENSAJE_TRABAJADOR_MUERTO)
        if murio:
            for ident in list(self._calibraciones):
                self._terminar_calibracion(ident, None, MENSAJE_TRABAJADOR_MUERTO)
            for ident in list(self._mediciones):
                self._avisar(self._mediciones.pop(ident, None), {"error": MENSAJE_TRABAJADOR_MUERTO})

    def _terminar_calibracion(self, ident, nivel, error) -> None:
        cb = self._calibraciones.pop(ident, None)
        if cb is not None:
            self._avisar(cb[1], nivel, error)

    def _avisar(self, funcion, *args) -> None:
        if funcion is not None:
            self._avisos.put((funcion, args))

    def _bucle_avisos(self) -> None:
        while True:
            item = self._avisos.get()
            if item is None:
                return
            funcion, args = item
            try:
                funcion(*args)
            except Exception:
                pass    # un aviso de la ventana que falla no rompe el servicio
