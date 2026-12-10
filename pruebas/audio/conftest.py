"""
Configuración de las pruebas del servicio de audio.

Las pruebas que abren dispositivos REALES están marcadas `dispositivos_reales`
y se saltean salvo que se pida:  set LEPTON_REALES=1  (y luego pytest).
"""

import os
import sys

RAIZ = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
AQUI = os.path.dirname(os.path.abspath(__file__))
for ruta in (RAIZ, AQUI):
    if ruta not in sys.path:
        sys.path.insert(0, ruta)


def pytest_configure(config):
    config.addinivalue_line(
        "markers", "dispositivos_reales: abre el micrófono y la salida reales (LEPTON_REALES=1)")
