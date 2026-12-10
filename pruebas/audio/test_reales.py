"""
Pruebas con dispositivos REALES (micrófono Jabra/Realtek, salida Realtek EN
SILENCIO). Se saltean salvo que se pida:  set LEPTON_REALES=1
Nunca abren el micrófono de los AirPods. No guardan audio.
"""

import os
import threading
import time

import pytest

from lepton_supress.contrato import MODO_RUIDO, Config
from lepton_supress.audio import ClienteServicio
from lepton_supress.audio.dispositivos import leer_wasapi
import falsos_audio as F

pytestmark = [
    pytest.mark.dispositivos_reales,
    pytest.mark.skipif(os.environ.get("LEPTON_REALES") != "1",
                       reason="abre dispositivos reales: correr con LEPTON_REALES=1"),
]


def esperar(cond, segundos=15.0):
    fin = time.monotonic() + segundos
    while time.monotonic() < fin:
        if cond():
            return True
        time.sleep(0.02)
    return False


@pytest.fixture(scope="module")
def nombres():
    n = {c.nombre for c in leer_wasapi()}
    for requerido in (F.JABRA_MIC, F.REALTEK_MIC, F.REALTEK_SAL):
        if requerido not in n:
            pytest.skip(f"no está conectado: {requerido}")
    return n


def test_listado_real_sin_duplicados(nombres):
    c = ClienteServicio()
    ls = c.listar_dispositivos()
    c.cerrar()
    todos = [d.nombre for d in ls.microfonos] + [d.nombre for d in ls.salidas]
    assert len(todos) == len(set(todos))
    nvidia = [d for d in ls.microfonos if "NVIDIA Broadcast" in d.nombre]
    assert all(d.virtual_de_terceros for d in nvidia)


def test_vivo_5s_sin_perder_cuadros(nombres):
    c = ClienteServicio(fabrica_cadena=F.fabrica_nula, silenciar_salida=True)
    try:
        c.iniciar(Config(microfono=F.JABRA_MIC, salida=F.REALTEK_SAL, modo=MODO_RUIDO))
        assert esperar(lambda: c.estado().activo and not c.estado().cargando)
        assert "AirPods" not in c.estado().microfono
        time.sleep(5)
        e = c.estado()
        assert e.activo and e.error is None and e.aviso is None
        assert e.cuadros_perdidos <= 5
        assert 20 < e.latencia_ms < 200
        # El hilo real que llama a la limpieza quedó en MMCSS y el proceso sin freno.
        assert c.rendimiento["mmcss_hilo_audio"] is True
        assert c.rendimiento["freno_leido"]["sin_freno"] is True
    finally:
        c.cerrar()


def test_cambio_de_mic_en_caliente(nombres):
    c = ClienteServicio(fabrica_cadena=F.fabrica_nula, silenciar_salida=True)
    try:
        c.iniciar(Config(microfono=F.JABRA_MIC, salida=F.REALTEK_SAL))
        assert esperar(lambda: c.estado().activo)
        c.aplicar(Config(microfono=F.REALTEK_MIC, salida=F.REALTEK_SAL))
        assert esperar(lambda: c.estado().microfono == F.REALTEK_MIC and c.estado().activo)
        time.sleep(1)
        assert c.estado().activo and c.estado().error is None and c.estado().aviso is None
    finally:
        c.cerrar()


def test_calibracion_real_2s(nombres):
    c = ClienteServicio(fabrica_cadena=F.fabrica_nula, medir_nivel_voz=F.medir_rms)
    fin = threading.Event()
    res = {}
    try:
        c.calibrar(Config(microfono=F.JABRA_MIC), 2.0,
                   al_terminar=lambda n, e: (res.update(v=(n, e)), fin.set()))
        assert fin.wait(15)
        nivel, error = res["v"]
        # En una sala en silencio total podría no medir nada; lo normal es un nivel.
        assert (nivel is not None and nivel < 0) or (nivel is None and error)
    finally:
        c.cerrar()
