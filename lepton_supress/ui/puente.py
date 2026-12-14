"""
Puente entre la ventana y el servicio de audio.

Todas las llamadas al servicio se hacen desde UN hilo aparte (siempre el
mismo, en orden), nunca desde el hilo de la ventana. Así, aunque algún método
tarde, la ventana no se congela. Los resultados vuelven a la ventana con
señales de Qt, que Qt entrega en el hilo de la ventana.

Ese mismo hilo pregunta el estado ~10 veces por segundo. La lista de
dispositivos se pide al arrancar y cuando la ventana la necesita.
"""

from __future__ import annotations

import queue
import sys
import threading
import time
import traceback
from dataclasses import replace
from typing import Optional

from PySide6.QtCore import QObject, Signal

from lepton_supress.contrato import Config

INTERVALO_ESTADO = 0.1        # segundos entre consultas de estado
# Los dispositivos NO se consultan solos cada tanto (listar tarda): se piden al
# abrir, al desplegar un selector o con el botón "Actualizar". La única
# excepción la maneja la ventana: mientras falta el micrófono elegido, la pide
# cada pocos segundos para volver a él cuando aparezca (ver ventana.py).
INTERVALO_DISPOSITIVOS: Optional[float] = None

MENSAJE_FALLO = ("Hubo un problema al comunicarse con el servicio de audio. "
                 "Si se repite, cerrá Lepton Supress desde el ícono junto al "
                 "reloj y volvé a abrirlo.")


class PuenteServicio(QObject):
    """Habla con el servicio desde un hilo propio y avisa con señales."""

    # (contrato.Estado, cuántos pedidos ya se habían hecho al tomar la foto).
    # El número permite a la ventana descartar fotos viejas, tomadas antes de
    # un pedido suyo (por ejemplo, un error anterior a "Reintentar").
    estado_nuevo = Signal(object, int)
    dispositivos_nuevos = Signal(object)       # contrato.Dispositivos
    calibracion_progreso = Signal(float)       # 0..1
    calibracion_terminada = Signal(object, object)   # (nivel_dbfs | None, error | None)
    fallo = Signal(str, str)                   # (mensaje para el usuario, detalle técnico)

    def __init__(self, servicio, parent: Optional[QObject] = None,
                 intervalo_estado: float = INTERVALO_ESTADO,
                 intervalo_dispositivos: Optional[float] = INTERVALO_DISPOSITIVOS):
        super().__init__(parent)
        self.servicio = servicio
        self._intervalo_estado = intervalo_estado
        self._intervalo_dispositivos = intervalo_dispositivos
        self._cola: "queue.Queue[tuple]" = queue.Queue()
        self._encolados = 0      # pedidos encolados (lo cuenta el hilo de la ventana)
        self._hechos = 0         # pedidos ya hechos (lo cuenta el hilo del puente)
        self._terminado = threading.Event()
        self._hilo = threading.Thread(target=self._bucle, name="puente-servicio",
                                      daemon=True)

    def arrancar(self) -> None:
        """Arranca el hilo. Llamarlo DESPUÉS de conectar las señales, para no
        perder la primera lista de dispositivos."""
        if not self._hilo.is_alive() and not self._terminado.is_set():
            self._hilo.start()

    # ------------------------------------------------------------------
    # Pedidos desde la ventana (no bloquean: se encolan)
    # ------------------------------------------------------------------
    def _encolar(self, pedido: tuple) -> int:
        """Encola un pedido y devuelve su número de orden."""
        self._encolados += 1
        self._cola.put(pedido)
        return self._encolados

    def iniciar(self, cfg: Config) -> int:
        return self._encolar(("iniciar", replace(cfg)))

    def detener(self) -> int:
        return self._encolar(("detener",))

    def aplicar(self, cfg: Config) -> int:
        return self._encolar(("aplicar", replace(cfg)))

    def reabrir(self, cfg: Config) -> int:
        return self._encolar(("reabrir", replace(cfg)))

    def pedir_dispositivos(self) -> int:
        return self._encolar(("listar",))

    def calibrar(self, cfg: Config, segundos: float = 20.0) -> int:
        return self._encolar(("calibrar", replace(cfg), segundos))

    def cerrar(self, espera: float = 5.0) -> bool:
        """Detiene el hilo y llama a servicio.cerrar(). Espera hasta `espera` s.

        Devuelve True si el hilo terminó a tiempo.
        """
        if self._hilo.ident is None and not self._terminado.is_set():
            # El hilo nunca arrancó: se cierra el servicio directamente.
            self._terminado.set()
            self._llamar("cerrar", self.servicio.cerrar)
            return True
        if not self._hilo.is_alive():
            return True
        self._encolar(("cerrar",))
        self._hilo.join(timeout=espera)
        return not self._hilo.is_alive()

    @property
    def vivo(self) -> bool:
        return self._hilo.is_alive()

    # ------------------------------------------------------------------
    # Hilo del puente
    # ------------------------------------------------------------------
    def _llamar(self, nombre: str, funcion, *args):
        try:
            return funcion(*args)
        except Exception as exc:  # el servicio no debería tirar excepciones, pero por las dudas
            detalle = f"{nombre}: {exc!r}"
            traceback.print_exc(file=sys.stderr)
            self.fallo.emit(MENSAJE_FALLO, detalle)
            return None

    def _bucle(self) -> None:
        s = self.servicio
        proximo_estado = time.monotonic()
        proximo_disp: Optional[float] = time.monotonic()   # una vez al arrancar
        while True:
            limite = proximo_estado if proximo_disp is None else min(proximo_estado, proximo_disp)
            espera = max(0.0, limite - time.monotonic())
            try:
                pedido = self._cola.get(timeout=espera)
            except queue.Empty:
                pedido = None

            if pedido is not None:
                tipo = pedido[0]
                if tipo == "cerrar":
                    self._llamar("cerrar", s.cerrar)
                    self._terminado.set()
                    return
                if tipo == "iniciar":
                    self._llamar("iniciar", s.iniciar, pedido[1])
                elif tipo == "detener":
                    self._llamar("detener", s.detener)
                elif tipo == "aplicar":
                    self._llamar("aplicar", s.aplicar, pedido[1])
                elif tipo == "reabrir":
                    self._llamar("reabrir", s.reabrir, pedido[1])
                elif tipo == "listar":
                    proximo_disp = time.monotonic()   # forzar consulta ya
                elif tipo == "calibrar":
                    self._llamar("calibrar", s.calibrar, pedido[1], pedido[2],
                                 self.calibracion_progreso.emit,
                                 self.calibracion_terminada.emit)
                self._hechos += 1

            ahora = time.monotonic()
            if ahora >= proximo_estado:
                est = self._llamar("estado", s.estado)
                if est is not None:
                    self.estado_nuevo.emit(est, self._hechos)
                proximo_estado = time.monotonic() + self._intervalo_estado
            if proximo_disp is not None and ahora >= proximo_disp:
                disp = self._llamar("listar_dispositivos", s.listar_dispositivos)
                if disp is not None:
                    self.dispositivos_nuevos.emit(disp)
                proximo_disp = (None if self._intervalo_dispositivos is None
                                else time.monotonic() + self._intervalo_dispositivos)
