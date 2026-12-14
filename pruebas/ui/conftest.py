"""Preparación común de las pruebas de la ventana (sin abrir ventanas reales)."""

import os
import sys

# Nada de ventanas en el escritorio: Qt dibuja en memoria.
os.environ["QT_QPA_PLATFORM"] = "offscreen"
# "Limpiar lo que escucho": crear el acceso REAL a la placa o al volumen falla, también en
# los procesos que lancen las pruebas (ver lepton_supress/llamada/simulado.py).
os.environ["LEPTON_SUPRESS_SIN_AUDIO_REAL"] = "1"

RAIZ = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
if RAIZ not in sys.path:
    sys.path.insert(0, RAIZ)

import pytest  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402


@pytest.fixture(scope="session")
def qapp():
    app = QApplication.instance() or QApplication(["pruebas"])
    app.setStyle("Fusion")
    yield app


@pytest.fixture(autouse=True)
def appdata_temporal(tmp_path, monkeypatch):
    """Red de seguridad: si algo usara la carpeta de datos por defecto,
    cae en una carpeta temporal y no en la del usuario."""
    carpeta = tmp_path / "appdata"
    carpeta.mkdir()
    monkeypatch.setenv("APPDATA", str(carpeta))
    return carpeta


@pytest.fixture(autouse=True)
def temp_propio(tmp_path, monkeypatch):
    """TEMP de la prueba: la app, al abrir, borra ahí las descargas viejas de actualizaciones."""
    import tempfile
    carpeta = tmp_path / "temp"
    carpeta.mkdir()
    monkeypatch.setenv("TEMP", str(carpeta))
    monkeypatch.setenv("TMP", str(carpeta))
    monkeypatch.setattr(tempfile, "tempdir", str(carpeta))
    return carpeta


@pytest.fixture(autouse=True)
def sin_audio_real_llamada(monkeypatch):
    """Además de la variable: la placa y el volumen reales de la llamada no se pueden crear."""
    from lepton_supress.llamada import backend_wasapi, silencio

    def prohibido(*_a, **_k):
        raise AssertionError("Una prueba intentó usar la placa de sonido o el volumen reales")

    monkeypatch.setattr(backend_wasapi.BackendWasapi, "__init__", prohibido)
    monkeypatch.setattr(silencio.ApiVolumenWindows, "__init__", prohibido)


@pytest.fixture(autouse=True)
def registro_de_pruebas(monkeypatch):
    """El inicio automático se lee y escribe en una subclave temporal de
    pruebas (HKCU\\Software\\LeptonSupress_pruebas\\<id>), NUNCA en la clave
    Run real de Windows. Se borra al terminar."""
    import uuid

    from lepton_supress.ui import inicio_windows
    base = inicio_windows.PREFIJO_PRUEBAS + uuid.uuid4().hex[:12]
    monkeypatch.setenv(inicio_windows.VARIABLE_PRUEBAS, base)
    yield base
    os.environ[inicio_windows.VARIABLE_PRUEBAS] = base    # por si la prueba la cambió
    inicio_windows.borrar_clave_de_pruebas()


@pytest.fixture(autouse=True)
def sin_elevacion_real(monkeypatch):
    """Nunca se ejecuta el ayudante real ni se pide permiso de administrador."""
    from lepton_supress.ui import renombrar

    def prohibido(exe, parametros, elevado):
        raise AssertionError("Una prueba intentó lanzar el ayudante real con elevación")

    monkeypatch.setattr(renombrar, "ejecutar_ayudante", prohibido)


LOCALES = ("127.0.0.1", "localhost", "::1")


@pytest.fixture(autouse=True)
def sin_internet(monkeypatch):
    """Ninguna prueba sale a internet: solo se permite conectarse a esta PC
    (los servidores de prueba escuchan en 127.0.0.1)."""
    import socket

    conectar, conectar_ex, resolver = socket.socket.connect, socket.socket.connect_ex, socket.getaddrinfo

    def revisar(direccion):
        host = direccion[0] if isinstance(direccion, tuple) else direccion
        if host not in LOCALES:
            raise AssertionError(f"Una prueba intentó salir a internet ({host})")

    def connect(self, direccion):
        if self.family in (socket.AF_INET, socket.AF_INET6):
            revisar(direccion)
        return conectar(self, direccion)

    def connect_ex(self, direccion):
        if self.family in (socket.AF_INET, socket.AF_INET6):
            revisar(direccion)
        return conectar_ex(self, direccion)

    def getaddrinfo(host, *a, **k):
        if host not in LOCALES and host is not None:
            raise AssertionError(f"Una prueba intentó salir a internet ({host})")
        return resolver(host, *a, **k)

    monkeypatch.setattr(socket.socket, "connect", connect)
    monkeypatch.setattr(socket.socket, "connect_ex", connect_ex)
    monkeypatch.setattr(socket, "getaddrinfo", getaddrinfo)


@pytest.fixture
def ruta_cfg(tmp_path):
    """Configuración en una carpeta temporal (no se toca la del usuario)."""
    return str(tmp_path / "config.json")


@pytest.fixture
def crear_ventana(qapp, ruta_cfg):
    """Fábrica de ventanas con servicio simulado rápido; las cierra al final."""
    from lepton_supress.ui.simulado import ServicioSimulado
    from lepton_supress.ui.ventana import VentanaPrincipal

    creadas = []

    def fabrica(escenario="normal", ruta=None, **kw_servicio):
        kw = dict(segundos_carga=0.3, segundos_hasta_falla=0.3, factor_tiempo=0.02)
        kw.update(kw_servicio)
        servicio = ServicioSimulado(escenario=escenario, **kw)
        v = VentanaPrincipal(servicio, ruta_config=ruta or ruta_cfg, usar_bandeja=False,
                             intervalo_estado=0.05)
        creadas.append(v)
        return v, servicio

    yield fabrica
    for v in creadas:
        v.salir()
        v.deleteLater()
    QApplication.processEvents()
