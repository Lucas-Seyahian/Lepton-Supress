"""
Genera los archivos del ícono de Lepton Supress (dibujado con vectores por
código, sin imágenes agrandadas). Uso:

    .venv/Scripts/python.exe recursos/generar_icono.py

Deja en recursos/:
    icono.ico                 varias medidas (16 a 256) para Windows
    icono_<variante>.png      256 x 256 de cada variante
"""

import os
import struct
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(AQUI))

from PySide6.QtCore import QBuffer, QByteArray, QIODevice  # noqa: E402
from PySide6.QtGui import QGuiApplication  # noqa: E402

from lepton_supress.ui.icono import VARIANTES, dibujar  # noqa: E402

MEDIDAS_ICO = (16, 20, 24, 32, 40, 48, 64, 128, 256)


def _png(tamano: int, variante: str) -> bytes:
    datos = QByteArray()
    buf = QBuffer(datos)
    buf.open(QIODevice.WriteOnly)
    dibujar(tamano, variante).save(buf, "PNG")
    buf.close()
    return bytes(datos)


def armar_ico(variante: str = "normal") -> bytes:
    """Archivo .ico con una imagen PNG por medida (formato válido desde Windows Vista)."""
    imagenes = [(t, _png(t, variante)) for t in MEDIDAS_ICO]
    cabecera = struct.pack("<HHH", 0, 1, len(imagenes))
    directorio = b""
    cuerpo = b""
    desplazamiento = 6 + 16 * len(imagenes)
    for t, png in imagenes:
        lado = 0 if t >= 256 else t       # 0 significa 256
        directorio += struct.pack("<BBBBHHII", lado, lado, 0, 0, 1, 32, len(png),
                                  desplazamiento + len(cuerpo))
        cuerpo += png
    return cabecera + directorio + cuerpo


def _guardar(ruta: str, datos: bytes) -> None:
    # Se escribe aparte y se reemplaza de una vez: nunca queda a medio escribir.
    temporal = ruta + ".tmp"
    with open(temporal, "wb") as f:
        f.write(datos)
    os.replace(temporal, ruta)


if __name__ == "__main__":
    app = QGuiApplication([])
    for variante in VARIANTES:
        _guardar(os.path.join(AQUI, f"icono_{variante}.png"), _png(256, variante))
    _guardar(os.path.join(AQUI, "icono.ico"), armar_ico("normal"))
    print("listo:", ", ".join(f"icono_{v}.png" for v in VARIANTES), "+ icono.ico",
          f"({len(MEDIDAS_ICO)} medidas)")
