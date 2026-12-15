"""
La Grabacion de verdad (la que usa la calibración) tiene que iniciar COM de
Windows en el hilo que la abre: PortAudio (WASAPI) lo necesita en el hilo que
abre y arranca el flujo, y la calibración corre en un hilo propio. Sin eso,
con el puente abierto, fallaba al arrancar con "Unanticipated host error".

No abre ningún dispositivo: se reemplaza sounddevice.InputStream por uno falso
que, al arrancar, se fija si COM está iniciado en ese hilo.
"""

import sys
import threading

import pytest

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="COM es de Windows")

S_OK, S_FALSE = 0, 1


def _com_iniciado_en_este_hilo() -> bool:
    """Pregunta sin dejar nada cambiado: S_FALSE = ya estaba iniciado."""
    import ctypes
    ole32 = ctypes.windll.ole32
    r = ole32.CoInitializeEx(None, 0x0)
    if r in (S_OK, S_FALSE):
        ole32.CoUninitialize()
    return r == S_FALSE


class _FlujoFalso:
    def __init__(self, **kw):
        self.callback = kw["callback"]
        self.com_al_arrancar = None

    def start(self):
        self.com_al_arrancar = _com_iniciado_en_este_hilo()

    def stop(self):
        pass

    def close(self):
        pass


@pytest.fixture
def flujos(monkeypatch):
    import sounddevice as sd
    creados = []

    def crear(**kw):
        f = _FlujoFalso(**kw)
        creados.append(f)
        return f
    monkeypatch.setattr(sd, "InputStream", crear)
    return creados


def _en_hilo_nuevo(funcion):
    res = {}

    def correr():
        try:
            res["v"] = funcion()
        except BaseException as e:  # noqa: BLE001
            res["e"] = e
    h = threading.Thread(target=correr)
    h.start()
    h.join(10)
    if "e" in res:
        raise res["e"]
    return res["v"]


def test_grabacion_inicia_com_en_el_hilo_de_la_calibracion(flujos):
    from lepton_supress.audio import puente

    def calibrar():
        antes = _com_iniciado_en_este_hilo()
        g = puente.Grabacion(5, lambda c: None)
        g.cerrar()
        despues = _com_iniciado_en_este_hilo()
        return antes, despues

    antes, despues = _en_hilo_nuevo(calibrar)
    assert antes is False                       # un hilo nuevo arranca sin COM
    assert flujos[0].com_al_arrancar is True    # pero al arrancar el flujo ya lo tiene
    assert despues is False                     # y al cerrar lo devuelve (no queda colgado)
    assert puente._abiertos == 0


def test_grabacion_que_falla_al_arrancar_tambien_devuelve_com(monkeypatch):
    import sounddevice as sd
    from lepton_supress.audio import puente

    class FlujoQueFalla(_FlujoFalso):
        def start(self):
            raise sd.PortAudioError("Error starting stream: Unanticipated host error")
    monkeypatch.setattr(sd, "InputStream", lambda **kw: FlujoQueFalla(**kw))

    def calibrar():
        with pytest.raises(sd.PortAudioError):
            puente.Grabacion(5, lambda c: None)
        return _com_iniciado_en_este_hilo()

    assert _en_hilo_nuevo(calibrar) is False
    assert puente._abiertos == 0


def test_hilo_que_ya_tenia_com_queda_como_estaba(flujos):
    """Si el hilo ya tenía COM (como el principal del trabajador), sigue igual."""
    import ctypes
    from lepton_supress.audio import puente

    def calibrar():
        ctypes.windll.ole32.CoInitializeEx(None, 0x0)
        try:
            g = puente.Grabacion(5, lambda c: None)
            g.cerrar()
            return _com_iniciado_en_este_hilo()
        finally:
            ctypes.windll.ole32.CoUninitialize()

    assert _en_hilo_nuevo(calibrar) is True
    assert flujos[0].com_al_arrancar is True
