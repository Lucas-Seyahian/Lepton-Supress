"""
Una sola instancia de Lepton Supress por usuario.

La primera instancia abre un "canal local" con nombre fijo. Si se abre la app
de nuevo, la segunda se conecta a ese canal, le pide que muestre su ventana y
termina. (QLocalServer usa un "named pipe" de Windows: no toca el registro ni
necesita permisos.)

Mensajes del canal (una línea de texto; la primera instancia contesta "ok"):
    mostrar   trae la ventana al frente.
    salir     hace lo mismo que "Salir" de la bandeja (lo usa el instalador
              con `python -m lepton_supress --salir`).
"""

from __future__ import annotations

import getpass
import hashlib
import os
import time
from typing import Optional

from PySide6.QtCore import QObject, Signal
from PySide6.QtNetwork import QLocalServer, QLocalSocket

MENSAJE_MOSTRAR = b"mostrar\n"
MENSAJE_SALIR = b"salir\n"
CONFIRMACION = b"ok\n"

# Solo para las pruebas: permite usar otro nombre de canal y no chocar con
# una Lepton Supress abierta de verdad.
VARIABLE_CANAL = "LEPTON_SUPRESS_CANAL"


def nombre_canal() -> str:
    propio = os.environ.get(VARIABLE_CANAL)
    if propio:
        return propio
    try:
        usuario = getpass.getuser()
    except Exception:
        usuario = "usuario"
    sufijo = hashlib.sha1(usuario.encode("utf-8")).hexdigest()[:12]
    return f"LeptonSupress-{sufijo}"


class InstanciaUnica(QObject):
    """Avisa con `pedido_mostrar` / `pedido_salir` lo que pide otra instancia."""

    pedido_mostrar = Signal()
    pedido_salir = Signal()

    def __init__(self, nombre: Optional[str] = None, parent: Optional[QObject] = None):
        super().__init__(parent)
        self.nombre = nombre or nombre_canal()
        self.servidor: Optional[QLocalServer] = None

    # ------------------------------------------------------------------
    # Lado de la instancia nueva (cliente)
    # ------------------------------------------------------------------
    def _enviar(self, mensaje: bytes, espera_ms: int) -> bool:
        """Manda un mensaje a la instancia abierta. False si no hay ninguna."""
        sock = QLocalSocket()
        sock.connectToServer(self.nombre)
        if not sock.waitForConnected(espera_ms):
            return False
        sock.write(mensaje)
        sock.flush()
        sock.waitForBytesWritten(espera_ms)
        # Se espera la confirmación antes de cortar: si se corta enseguida,
        # en Windows el mensaje puede perderse. Si no llega, igual había otra
        # instancia (se pudo conectar).
        sock.waitForReadyRead(espera_ms)
        sock.disconnectFromServer()
        if sock.state() != QLocalSocket.UnconnectedState:
            sock.waitForDisconnected(espera_ms)
        return True

    def hay_otra(self, espera_ms: int = 300) -> bool:
        """¿Hay una instancia abierta escuchando?"""
        sock = QLocalSocket()
        sock.connectToServer(self.nombre)
        conectado = sock.waitForConnected(espera_ms)
        if conectado:
            sock.disconnectFromServer()
            if sock.state() != QLocalSocket.UnconnectedState:
                sock.waitForDisconnected(espera_ms)
        return conectado

    def avisar_a_la_otra(self, espera_ms: int = 1000) -> bool:
        """Si ya hay otra instancia, le pide que se muestre y devuelve True."""
        return self._enviar(MENSAJE_MOSTRAR, espera_ms)

    def pedir_salir(self, espera_s: float = 10.0) -> Optional[bool]:
        """Le pide a la instancia abierta que salga y espera a que termine.

        Devuelve None si no había ninguna abierta, True si se cerró a tiempo
        y False si sigue abierta después de `espera_s` segundos.
        """
        if not self._enviar(MENSAJE_SALIR, 1000):
            return None
        limite = time.monotonic() + espera_s
        while time.monotonic() < limite:
            if not self.hay_otra(300):
                return True
            time.sleep(0.2)
        return not self.hay_otra(300)

    # ------------------------------------------------------------------
    # Lado de la instancia abierta (servidor)
    # ------------------------------------------------------------------
    def escuchar(self) -> bool:
        """Se queda escuchando como primera instancia."""
        self.servidor = QLocalServer(self)
        if not self.servidor.listen(self.nombre):
            # En Windows no quedan restos de una instancia anterior, pero por
            # las dudas se limpia y se reintenta una vez.
            QLocalServer.removeServer(self.nombre)
            if not self.servidor.listen(self.nombre):
                return False
        self.servidor.newConnection.connect(self._nueva_conexion)
        return True

    def _nueva_conexion(self) -> None:
        while self.servidor is not None and self.servidor.hasPendingConnections():
            sock = self.servidor.nextPendingConnection()
            sock.readyRead.connect(lambda s=sock: self._leer(s))
            sock.disconnected.connect(sock.deleteLater)
            if sock.bytesAvailable():
                self._leer(sock)

    def _leer(self, sock: QLocalSocket) -> None:
        datos = bytes(sock.readAll())
        if MENSAJE_SALIR.strip() in datos:
            sock.write(CONFIRMACION)
            sock.flush()
            self.pedido_salir.emit()
        elif MENSAJE_MOSTRAR.strip() in datos:
            sock.write(CONFIRMACION)
            sock.flush()
            self.pedido_mostrar.emit()

    def cerrar(self) -> None:
        if self.servidor is not None:
            self.servidor.close()
            self.servidor = None
