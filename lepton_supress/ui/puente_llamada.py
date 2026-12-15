"""
Puente entre la ventana y "Limpiar lo que escucho" (el cliente de la llamada).

Como ui/puente.py: todo lo que se le pide al cliente (que puede tardar: lanzar
o cerrar el proceso de la llamada, leer la lista de salidas) se hace desde UN
hilo aparte, en orden. Los resultados vuelven con señales de Qt. El mismo hilo
pregunta el estado unas 10 veces por segundo.
"""

from __future__ import annotations

import queue
import sys
import threading
import time
import traceback
from typing import Optional

from PySide6.QtCore import QObject, Signal

INTERVALO_ESTADO = 0.1

MENSAJE_FALLO = ("Hubo un problema con «Limpiar lo que escucho». Si se repite, cerrá "
                 "Lepton Supress desde el ícono junto al reloj y volvé a abrirlo.")


class PuenteLlamada(QObject):
    estado_nuevo = Signal(object, int)      # (EstadoLlamada, pedidos ya hechos)
    salidas_nuevas = Signal(object)         # lista de llamada.dispositivos.Salida
    fallo = Signal(str, str)                # (mensaje para la persona, detalle técnico)

    def __init__(self, cliente, parent: Optional[QObject] = None,
                 intervalo_estado: float = INTERVALO_ESTADO):
        super().__init__(parent)
        self.cliente = cliente
        self._intervalo = intervalo_estado
        self._cola: "queue.Queue[tuple]" = queue.Queue()
        self._encolados = 0
        self._hechos = 0
        self._terminado = threading.Event()
        self._hilo = threading.Thread(target=self._bucle, name="puente-llamada", daemon=True)

    def arrancar(self) -> None:
        if not self._hilo.is_alive() and not self._terminado.is_set():
            self._hilo.start()

    def _encolar(self, pedido: tuple) -> int:
        self._encolados += 1
        self._cola.put(pedido)
        return self._encolados

    def pedir_salidas(self) -> int:
        return self._encolar(("listar",))

    def prender(self, paso, auriculares, motor, sin_limpiar=False) -> int:
        return self._encolar(("prender", paso, auriculares, motor, bool(sin_limpiar)))

    def apagar(self) -> int:
        return self._encolar(("apagar",))

    def cambiar_motor(self, motor: str) -> int:
        return self._encolar(("motor", motor))

    def poner_sin_limpiar(self, valor: bool) -> int:
        return self._encolar(("sin_limpiar", bool(valor)))

    def volver_a_silenciar(self) -> int:
        return self._encolar(("silenciar",))

    def restaurar_pendiente(self) -> int:
        """Devolver el sonido a un parlante que quedó silenciado de una vez anterior."""
        return self._encolar(("restaurar",))

    def cerrar(self, espera: float = 8.0) -> bool:
        """Apaga (el parlante de paso vuelve a como estaba) y termina el hilo."""
        if self._hilo.ident is None and not self._terminado.is_set():
            self._terminado.set()
            self._llamar("cerrar", self.cliente.cerrar)
            return True
        if not self._hilo.is_alive():
            return True
        self._encolar(("cerrar",))
        self._hilo.join(timeout=espera)
        return not self._hilo.is_alive()

    @property
    def vivo(self) -> bool:
        return self._hilo.is_alive()

    def _llamar(self, nombre: str, funcion, *args):
        try:
            return funcion(*args)
        except Exception as exc:  # noqa: BLE001
            traceback.print_exc(file=sys.stderr)
            self.fallo.emit(MENSAJE_FALLO, f"{nombre}: {exc!r}")
            return None

    def _bucle(self) -> None:
        c = self.cliente
        proximo = time.monotonic()
        listar = True          # una vez al arrancar
        while True:
            try:
                pedido = self._cola.get(timeout=max(0.0, proximo - time.monotonic()))
            except queue.Empty:
                pedido = None
            if pedido is not None:
                tipo = pedido[0]
                if tipo == "cerrar":
                    self._llamar("cerrar", c.cerrar)
                    self._terminado.set()
                    return
                if tipo == "listar":
                    listar = True
                elif tipo == "prender":
                    self._llamar("prender", c.prender, *pedido[1:])
                elif tipo == "apagar":
                    self._llamar("apagar", c.apagar)
                elif tipo == "motor":
                    self._llamar("motor", c.cambiar_motor, pedido[1])
                elif tipo == "sin_limpiar":
                    self._llamar("sin_limpiar", c.poner_sin_limpiar, pedido[1])
                elif tipo == "silenciar":
                    self._llamar("silenciar", c.volver_a_silenciar)
                elif tipo == "restaurar":
                    funcion = getattr(c, "restaurar_pendiente", None)
                    if funcion is not None:
                        self._llamar("restaurar_pendiente", funcion)
                self._hechos += 1
            if listar:
                listar = False
                salidas = self._llamar("listar_salidas", c.listar_salidas)
                if salidas is not None:
                    self.salidas_nuevas.emit(salidas)
            if time.monotonic() >= proximo:
                e = self._llamar("estado", c.estado)
                if e is not None:
                    self.estado_nuevo.emit(e, self._hechos)
                proximo = time.monotonic() + self._intervalo
