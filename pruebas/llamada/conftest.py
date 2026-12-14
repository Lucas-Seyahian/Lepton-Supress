"""
Preparación de las pruebas de "limpiar lo que escucho".

NINGUNA prueba de esta carpeta toca la placa de sonido ni el volumen reales:
todo va con aparatos, audio y control de volumen FALSOS. Como red de
seguridad, crear el backend real (PyAudioWPatch) o la API real de volumen
hace fallar la prueba.
"""

import os
import sys

# Nada de ventanas en el escritorio: Qt dibuja en memoria.
os.environ["QT_QPA_PLATFORM"] = "offscreen"
# Red de seguridad que también vale en los procesos que lancen las pruebas (el proceso
# de la llamada se lanza aparte): crear el acceso REAL a la placa o al volumen falla.
os.environ["LEPTON_SUPRESS_SIN_AUDIO_REAL"] = "1"

RAIZ = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
AQUI = os.path.dirname(os.path.abspath(__file__))
for ruta in (RAIZ, AQUI):
    if ruta not in sys.path:
        sys.path.insert(0, ruta)

import pytest  # noqa: E402


@pytest.fixture(autouse=True)
def appdata_temporal(tmp_path, monkeypatch):
    """La carpeta de datos cae en una carpeta temporal, nunca en la del usuario."""
    carpeta = tmp_path / "appdata"
    carpeta.mkdir()
    monkeypatch.setenv("APPDATA", str(carpeta))
    return carpeta


@pytest.fixture(autouse=True)
def temp_propio(tmp_path, monkeypatch):
    """TEMP de la prueba (por ejemplo, para la limpieza de descargas viejas)."""
    import tempfile
    carpeta = tmp_path / "temp"
    carpeta.mkdir()
    monkeypatch.setenv("TEMP", str(carpeta))
    monkeypatch.setenv("TMP", str(carpeta))
    monkeypatch.setattr(tempfile, "tempdir", str(carpeta))
    return carpeta


@pytest.fixture(autouse=True)
def sin_audio_real(monkeypatch):
    from lepton_supress.llamada import backend_wasapi, silencio

    def prohibido(*_a, **_k):
        raise AssertionError("Una prueba intentó usar la placa de sonido o el volumen reales")

    monkeypatch.setattr(backend_wasapi.BackendWasapi, "__init__", prohibido)
    monkeypatch.setattr(silencio.ApiVolumenWindows, "__init__", prohibido)


@pytest.fixture(scope="session")
def qapp():
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication(["pruebas"])
    app.setStyle("Fusion")
    yield app
