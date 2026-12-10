"""
Genera LeptonSupress.ico a partir del ícono que dibuja la app (lepton_supress.ui.icono.dibujar).

    python generar_icono.py SALIDA.ico      (con QT_QPA_PLATFORM=offscreen)

El .ico lleva varias medidas, cada una guardada como PNG (formato que Windows acepta en .ico
desde Vista). Se arma el archivo a mano para no depender de ningún complemento de Qt.
"""

import os
import struct
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QBuffer, QByteArray, QIODevice  # noqa: E402
from PySide6.QtGui import QGuiApplication  # noqa: E402

MEDIDAS = (16, 20, 24, 32, 40, 48, 64, 128, 256)


def png(tamano):
    from lepton_supress.ui.icono import dibujar
    datos = QByteArray()
    buf = QBuffer(datos)
    buf.open(QIODevice.WriteOnly)
    if not dibujar(tamano, "normal").save(buf, "PNG"):
        raise RuntimeError(f"No se pudo dibujar el ícono de {tamano} px")
    buf.close()
    return bytes(datos)


def main():
    salida = sys.argv[1]
    app = QGuiApplication.instance() or QGuiApplication(["icono"])  # noqa: F841
    imagenes = [(t, png(t)) for t in MEDIDAS]
    cabecera = struct.pack("<HHH", 0, 1, len(imagenes))
    entradas, cuerpo = b"", b""
    desplazamiento = 6 + 16 * len(imagenes)
    for t, datos in imagenes:
        lado = 0 if t >= 256 else t
        entradas += struct.pack("<BBBBHHII", lado, lado, 0, 0, 1, 32, len(datos),
                                desplazamiento + len(cuerpo))
        cuerpo += datos
    with open(salida, "wb") as f:
        f.write(cabecera + entradas + cuerpo)
    print(f"Ícono: {salida} ({len(imagenes)} medidas)")


if __name__ == "__main__":
    main()
