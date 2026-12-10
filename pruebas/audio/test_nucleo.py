"""
Núcleo del servicio (en el mismo proceso) con backend falso y cadenas falsas:
arranque, intercambio en caliente, política de fallas, desconexión y calibración.
"""

import threading
import time

import numpy as np
import pytest

from lepton_supress.contrato import (MODO_APAGADO, MODO_RUIDO, MODO_RUIDO_Y_VOCES, Config)
from lepton_supress.audio.cadena import ProcesadorSeguro
from lepton_supress.audio.servicio import (MENSAJE_FALLA_CADENA, MENSAJE_FALLA_CARGA,
                                           NucleoServicio)
from lepton_supress.audio.dispositivos import MENSAJE_FALTA_CABLE
import falsos_audio as F

ENTRADA_DB = -23.0     # nivel del seno falso (amplitud 0.1)


def esperar(cond, segundos=5.0):
    fin = time.monotonic() + segundos
    while time.monotonic() < fin:
        if cond():
            return True
        time.sleep(0.02)
    return False


def nucleo(fabrica=F.fabrica_ganancia, backend=None, medir=F.medir_rms):
    mensajes = []
    n = NucleoServicio(backend or F.BackendFalso(), fabrica, medir, enviar=mensajes.append)
    n.mensajes = mensajes
    return n


def caida_db(n):
    e = n.foto()
    return e.nivel_entrada_db - e.nivel_salida_db


@pytest.fixture
def cerrar_despues():
    creados = []
    yield creados.append
    for n in creados:
        n.cerrar()


def test_arranque_normal(cerrar_despues):
    n = nucleo()
    cerrar_despues(n)
    n.iniciar(Config(modo=MODO_RUIDO))
    assert esperar(lambda: n.foto().activo and not n.foto().cargando)
    assert esperar(lambda: abs(caida_db(n) - 6.0) < 0.5)      # ganancia 0.5 = -6 dB
    e = n.foto()
    assert e.microfono == F.JABRA_MIC and e.salida == F.CABLE_IN
    assert e.error is None and e.aviso is None and not e.pasando_sin_limpiar
    assert abs(e.nivel_entrada_db - ENTRADA_DB) < 0.5
    assert e.latencia_ms == pytest.approx(60.0)      # 50 del puente falso + 10 de la cadena


def test_sin_cable_no_arranca(cerrar_despues):
    n = nucleo(backend=F.BackendFalso(con_cable=False))
    cerrar_despues(n)
    n.iniciar(Config())
    e = n.foto()
    assert not e.activo and e.error == MENSAJE_FALTA_CABLE and e.aviso is None
    assert n.backend.puentes_abiertos == 0


def test_salida_a_mano_sin_cable_arranca(cerrar_despues):
    n = nucleo(backend=F.BackendFalso(con_cable=False))
    cerrar_despues(n)
    n.iniciar(Config(salida=F.REALTEK_SAL))
    assert n.foto().activo and n.foto().salida == F.REALTEK_SAL


def test_mic_guardado_inexistente_avisa_y_sigue(cerrar_despues):
    n = nucleo()
    cerrar_despues(n)
    n.iniciar(Config(microfono="Micrófono (Otro USB)"))
    e = n.foto()
    assert e.activo and e.microfono == F.JABRA_MIC and "Otro USB" in e.aviso and e.error is None


def test_carga_lenta_no_traba_y_pasa_voz_mientras(cerrar_despues):
    n = nucleo(fabrica=F.fabrica_lenta)
    cerrar_despues(n)
    t0 = time.monotonic()
    n.iniciar(Config(modo=MODO_RUIDO))
    assert time.monotonic() - t0 < 0.5             # iniciar no espera a la cadena
    time.sleep(0.3)
    e = n.foto()
    assert e.activo and e.cargando
    assert abs(caida_db(n)) < 0.5                  # mientras carga, pasa la voz tal cual
    assert esperar(lambda: not n.foto().cargando, 4)
    assert esperar(lambda: abs(caida_db(n) - 6.0) < 0.5)


def test_intercambio_en_caliente_sigue_la_anterior(cerrar_despues):
    n = nucleo(fabrica=F.fabrica_lenta)
    cerrar_despues(n)
    n.iniciar(Config(modo=MODO_RUIDO))
    assert esperar(lambda: not n.foto().cargando, 4)
    assert esperar(lambda: abs(caida_db(n) - 6.0) < 0.5)
    aperturas = len(n.backend.aperturas)
    t0 = time.monotonic()
    n.aplicar(Config(modo=MODO_RUIDO_Y_VOCES))
    time.sleep(0.5)
    assert n.foto().cargando
    assert abs(caida_db(n) - 6.0) < 0.5            # sigue la cadena anterior
    assert esperar(lambda: abs(caida_db(n) - 12.0) < 0.5, 4)    # ahora la nueva (x0.25)
    assert time.monotonic() - t0 >= 1.4
    assert len(n.backend.aperturas) == aperturas  # no se reabrió el audio


def test_varios_aplicar_seguidos_gana_el_ultimo(cerrar_despues):
    n = nucleo(fabrica=F.fabrica_lenta)
    cerrar_despues(n)
    n.iniciar(Config(modo=MODO_RUIDO))
    time.sleep(0.2)
    n.aplicar(Config(modo=MODO_RUIDO_Y_VOCES))
    time.sleep(0.2)
    n.aplicar(Config(modo=MODO_APAGADO))
    assert esperar(lambda: not n.foto().cargando, 4)
    time.sleep(0.3)
    assert abs(caida_db(n)) < 0.5                   # quedó MODO_APAGADO (x1)
    time.sleep(0.5)
    assert abs(caida_db(n)) < 0.5                   # y no la pisó una carga vieja


def test_cambio_de_dispositivo_reabre(cerrar_despues):
    n = nucleo()
    cerrar_despues(n)
    n.iniciar(Config())
    assert esperar(lambda: not n.foto().cargando)
    n.aplicar(Config(microfono=F.REALTEK_MIC))
    e = n.foto()
    assert e.activo and e.microfono == F.REALTEK_MIC
    assert n.backend.aperturas[-1][0] == 29
    assert n.backend.puentes_abiertos == 1


def test_cambio_de_dispositivo_a_salida_inexistente_sin_cable_detiene(cerrar_despues):
    n = nucleo(backend=F.BackendFalso(con_cable=False))
    cerrar_despues(n)
    n.iniciar(Config(salida=F.REALTEK_SAL))
    n.aplicar(Config(salida="Auriculares (No existe)"))
    e = n.foto()
    assert not e.activo and "VB-CABLE" in e.error
    assert n.backend.puentes_abiertos == 0


def test_aplicar_sin_estar_activo_solo_guarda(cerrar_despues):
    n = nucleo()
    cerrar_despues(n)
    n.aplicar(Config(modo=MODO_RUIDO_Y_VOCES))
    assert not n.foto().activo and n.backend.puentes_abiertos == 0
    n.iniciar(Config(modo=MODO_RUIDO_Y_VOCES))
    assert esperar(lambda: abs(caida_db(n) - 12.0) < 0.5)


def test_detener_y_volver_a_iniciar(cerrar_despues):
    n = nucleo()
    cerrar_despues(n)
    n.iniciar(Config())
    n.detener()
    assert not n.foto().activo and n.backend.puentes_abiertos == 0
    n.iniciar(Config())
    assert n.foto().activo and n.backend.puentes_abiertos == 1


# ---------------------------------------------------------------- fallas
def test_cadena_que_tira_error_deja_pasar_voz(cerrar_despues):
    n = nucleo(fabrica=F.fabrica_cadena_que_falla)
    cerrar_despues(n)
    n.iniciar(Config())
    assert esperar(lambda: n.foto().pasando_sin_limpiar)
    e = n.foto()
    assert e.activo and abs(caida_db(n)) < 0.5     # la voz original sale entera
    assert e.aviso == MENSAJE_FALLA_CADENA and e.error is None
    time.sleep(1.5)                                 # ya abandonó la cadena
    assert n._procesador.abandonada and n.foto().pasando_sin_limpiar


def test_cadena_mal_formada_deja_pasar_voz(cerrar_despues):
    for fabrica in (F.fabrica_mal_formada, F.fabrica_nan):
        n = nucleo(fabrica=fabrica)
        cerrar_despues(n)
        n.iniciar(Config())
        assert esperar(lambda: n.foto().pasando_sin_limpiar)
        assert abs(caida_db(n)) < 0.5


def test_fabrica_que_falla_deja_pasar_voz(cerrar_despues):
    n = nucleo(fabrica=F.fabrica_que_falla)
    cerrar_despues(n)
    n.iniciar(Config())
    assert esperar(lambda: not n.foto().cargando)
    e = n.foto()
    assert e.activo and e.pasando_sin_limpiar and e.aviso == MENSAJE_FALLA_CARGA and e.error is None
    assert abs(caida_db(n)) < 0.5


def test_nueva_cadena_buena_quita_el_aviso(cerrar_despues):
    n = nucleo(fabrica=F.fabrica_ganancia)
    cerrar_despues(n)
    n.iniciar(Config())
    assert esperar(lambda: not n.foto().cargando)
    n._procesador.instalar(F.CadenaQueFalla(0.5))
    assert esperar(lambda: n.foto().pasando_sin_limpiar)
    n.aplicar(Config(modo=MODO_RUIDO_Y_VOCES))
    assert esperar(lambda: not n.foto().pasando_sin_limpiar, 3)
    assert n.foto().aviso is None and n.foto().error is None


def test_procesador_falla_suelta_es_transitoria():
    p = ProcesadorSeguro()

    class UnaFalla:
        n = 0

        def procesar(self, c):
            self.n += 1
            if self.n == 3:
                raise RuntimeError("una vez")
            return c * 0.5
    p.instalar(UnaFalla())
    x = np.full(480, 0.2, dtype=np.float32)
    salidas = [p.procesar(x) for _ in range(5)]
    assert np.allclose(salidas[2], 0.2) and np.allclose(salidas[4], 0.1)
    assert p.pasando_sin_limpiar and not p.abandonada and p.fallos_total == 1


def test_desconexion_en_plena_llamada(cerrar_despues):
    n = nucleo(backend=F.BackendFalso(desconectar_mic_tras=1.0))
    cerrar_despues(n)
    n.iniciar(Config())
    assert n.foto().activo
    parar = threading.Event()

    def vigilante():
        while not parar.is_set():
            n.vigilar()
            time.sleep(0.1)
    h = threading.Thread(target=vigilante, daemon=True)
    h.start()
    try:
        assert esperar(lambda: not n.foto().activo, 5)
    finally:
        parar.set()
        h.join()
    e = n.foto()
    assert "Se desconectó el micrófono 'Jabra EVOLVE 20 MS'" in e.error and e.aviso is None and not e.activo
    assert n.backend.puentes_abiertos == 0
    time.sleep(0.5)
    assert n.backend.puentes_abiertos == 0          # no reintenta en bucle


# ---------------------------------------------------------------- calibración
def _calibrar(n, cfg, segundos=1.0):
    n.calibrar(cfg, segundos, 7)
    assert esperar(lambda: any(m[0] == "calib_fin" for m in n.mensajes), 10)
    return [m for m in n.mensajes if m[0] == "calib_fin"][0]


def test_calibracion_sin_servicio_activo(cerrar_despues):
    n = nucleo(fabrica=F.fabrica_ganancia)
    cerrar_despues(n)
    fin = _calibrar(n, Config())
    _, ident, nivel, error = fin
    assert ident == 7 and error is None
    # seno de -23 dBFS pasado por la cadena de MODO_RUIDO (x0.5) => -29 dBFS
    assert nivel == pytest.approx(ENTRADA_DB - 6.0, abs=0.3)
    progresos = [m[2] for m in n.mensajes if m[0] == "calib_progreso"]
    assert progresos[0] == 0.0 and progresos[-1] == 1.0
    assert progresos == sorted(progresos)
    assert n.backend.grabaciones == [27]            # el Jabra, no NVIDIA ni AirPods


def test_calibracion_con_servicio_activo(cerrar_despues):
    n = nucleo(fabrica=F.fabrica_ganancia)
    cerrar_despues(n)
    n.iniciar(Config(modo=MODO_RUIDO_Y_VOCES))
    _, _, nivel, error = _calibrar(n, Config(modo=MODO_RUIDO_Y_VOCES))
    assert error is None and nivel == pytest.approx(ENTRADA_DB - 6.0, abs=0.3)
    assert n.foto().activo


def test_calibracion_sin_voz(cerrar_despues):
    n = nucleo(medir=F.medir_nada)
    cerrar_despues(n)
    _, _, nivel, error = _calibrar(n, Config())
    assert nivel is None and "voz" in error


def test_calibracion_con_cadena_rota(cerrar_despues):
    n = nucleo(fabrica=F.fabrica_que_falla)
    cerrar_despues(n)
    _, _, nivel, error = _calibrar(n, Config())
    assert nivel is None and error


def test_calibracion_doble(cerrar_despues):
    n = nucleo()
    n.backend.segundos_por_cuadro_grabacion = 0.01
    cerrar_despues(n)
    n.calibrar(Config(), 1.0, 1)
    n.calibrar(Config(), 1.0, 2)
    assert esperar(lambda: len([m for m in n.mensajes if m[0] == "calib_fin"]) == 2, 10)
    fines = {m[1]: m for m in n.mensajes if m[0] == "calib_fin"}
    assert "en curso" in fines[2][3] and fines[1][3] is None


def test_aviso_se_limpia_al_reiniciar_con_otra_config(cerrar_despues):
    n = nucleo()
    cerrar_despues(n)
    n.iniciar(Config(microfono="Micrófono (Otro USB)"))
    assert n.foto().aviso and n.foto().error is None
    n.detener()
    assert n.foto().aviso is None and n.foto().error is None
    n.iniciar(Config(microfono=F.REALTEK_MIC))
    e = n.foto()
    assert e.activo and e.aviso is None and e.error is None


def test_aviso_se_limpia_al_aplicar_un_mic_que_existe(cerrar_despues):
    n = nucleo()
    cerrar_despues(n)
    n.iniciar(Config(microfono="Micrófono (Otro USB)"))
    assert n.foto().aviso
    n.aplicar(Config(microfono=F.REALTEK_MIC))
    e = n.foto()
    assert e.activo and e.microfono == F.REALTEK_MIC and e.aviso is None
