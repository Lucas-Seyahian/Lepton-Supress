"""
Protocolo cliente <-> trabajador (proceso aparte de verdad, modo spawn) con
backend falso: no abre la placa de sonido.
"""

import threading
import time

import pytest

from lepton_supress.contrato import MODO_RUIDO, MODO_RUIDO_Y_VOCES, Config, Dispositivos
from lepton_supress.audio import ClienteServicio
from lepton_supress.audio.cliente import MENSAJE_TRABAJADOR_MUERTO
from lepton_supress.audio.dispositivos import MENSAJE_FALTA_CABLE
import falsos_audio as F


def esperar(cond, segundos=10.0):
    fin = time.monotonic() + segundos
    while time.monotonic() < fin:
        if cond():
            return True
        time.sleep(0.02)
    return False


@pytest.fixture
def cliente():
    creados = []

    def crear(**kw):
        kw.setdefault("fabrica_cadena", F.fabrica_ganancia)
        kw.setdefault("medir_nivel_voz", F.medir_rms)
        kw.setdefault("fabrica_backend", F.backend_con_cable)
        c = ClienteServicio(**kw)
        creados.append(c)
        return c
    yield crear
    for c in creados:
        p = c._proceso
        c.cerrar()
        if p is not None:
            assert not p.is_alive(), "quedó un trabajador vivo"


def test_construir_sin_argumentos_no_lanza_nada():
    c = ClienteServicio()
    assert c._proceso is None and not c.estado().activo
    c.cerrar()


def test_iniciar_estado_detener_cerrar(cliente):
    c = cliente()
    t0 = time.monotonic()
    c.iniciar(Config(modo=MODO_RUIDO))
    assert time.monotonic() - t0 < 1.0             # no bloquea
    assert c.estado().cargando                      # foto provisoria
    assert esperar(lambda: c.estado().activo and not c.estado().cargando)
    e = c.estado()
    assert e.microfono == F.JABRA_MIC and e.salida == F.CABLE_IN
    assert abs((e.nivel_entrada_db - e.nivel_salida_db) - 6.0) < 0.5
    assert c.pid_trabajador == c._proceso.pid
    c.detener()
    assert esperar(lambda: not c.estado().activo)


def test_estado_es_barato(cliente):
    c = cliente()
    c.iniciar(Config())
    assert esperar(lambda: c.estado().activo)
    t0 = time.perf_counter()
    for _ in range(1000):
        c.estado()
    assert (time.perf_counter() - t0) / 1000 < 0.001


def test_estado_llega_10_veces_por_segundo(cliente):
    c = cliente()
    c.iniciar(Config())
    assert esperar(lambda: c.estado().activo)
    antes = c.fotos_recibidas
    time.sleep(2.0)
    por_segundo = (c.fotos_recibidas - antes) / 2.0
    assert 7 <= por_segundo <= 11


def test_sin_cable_error_claro(cliente):
    c = cliente(fabrica_backend=F.backend_sin_cable)
    c.iniciar(Config())
    assert esperar(lambda: c.estado().error is not None and not c.estado().cargando)
    assert c.estado().error == MENSAJE_FALTA_CABLE and not c.estado().activo


def test_listar_dispositivos_con_backend_falso(cliente):
    c = cliente()
    ls = c.listar_dispositivos()
    assert isinstance(ls, Dispositivos) and ls.hay_cable_virtual
    assert c._proceso is None                       # listar no necesita el trabajador


def test_aplicar_en_caliente(cliente):
    c = cliente(fabrica_cadena=F.fabrica_lenta)
    c.iniciar(Config(modo=MODO_RUIDO))
    assert esperar(lambda: c.estado().activo and not c.estado().cargando)
    assert esperar(lambda: abs(c.estado().nivel_entrada_db - c.estado().nivel_salida_db - 6) < .5)
    c.aplicar(Config(modo=MODO_RUIDO_Y_VOCES))
    assert esperar(lambda: c.estado().cargando, 2)
    e = c.estado()
    assert e.activo and abs(e.nivel_entrada_db - e.nivel_salida_db - 6) < 0.5
    assert esperar(lambda: abs(c.estado().nivel_entrada_db - c.estado().nivel_salida_db - 12) < .5)
    assert c.estado().modo == MODO_RUIDO_Y_VOCES


def test_falla_de_cadena_se_informa(cliente):
    c = cliente(fabrica_cadena=F.fabrica_cadena_que_falla)
    c.iniciar(Config())
    assert esperar(lambda: c.estado().pasando_sin_limpiar)
    e = c.estado()
    assert e.activo and abs(e.nivel_entrada_db - e.nivel_salida_db) < 0.5


def test_muerte_del_trabajador_y_reinicio(cliente):
    c = cliente()
    c.iniciar(Config())
    assert esperar(lambda: c.estado().activo)
    primero = c._proceso
    primero.kill()                                  # muerte brusca
    assert esperar(lambda: c.estado().error == MENSAJE_TRABAJADOR_MUERTO, 5)
    assert not c.estado().activo
    c.iniciar(Config())                             # se lanza uno nuevo
    assert esperar(lambda: c.estado().activo)
    assert c._proceso is not primero and c._proceso.is_alive()


def test_muerte_durante_calibracion_avisa(cliente):
    c = cliente()
    fin = threading.Event()
    res = {}

    def al_terminar(nivel, error):
        res["v"] = (nivel, error)
        fin.set()
    c.calibrar(Config(), 30.0, al_terminar=al_terminar)
    assert esperar(lambda: c._proceso is not None and c.pid_trabajador is not None)
    c._enviar(("_prueba_morir",))
    assert fin.wait(5)
    assert res["v"] == (None, MENSAJE_TRABAJADOR_MUERTO)


def test_calibrar_avisos_en_hilo_del_cliente(cliente):
    c = cliente()
    progresos, hilos = [], set()
    fin = threading.Event()
    res = {}

    def al_progreso(f):
        progresos.append(f)
        hilos.add(threading.current_thread().name)

    def al_terminar(nivel, error):
        res["v"] = (nivel, error)
        hilos.add(threading.current_thread().name)
        fin.set()
    t0 = time.monotonic()
    c.calibrar(Config(), 1.0, al_progreso, al_terminar)
    assert time.monotonic() - t0 < 1.0
    assert fin.wait(10)
    nivel, error = res["v"]
    assert error is None and nivel == pytest.approx(-29.0, abs=0.3)
    assert progresos[0] == 0.0 and progresos[-1] == 1.0
    assert hilos == {"lepton-avisos"}
    assert not c.estado().activo                    # calibrar no enciende la limpieza


def test_aviso_que_explota_no_rompe_nada(cliente):
    c = cliente()
    fin = threading.Event()

    def malo(_):
        raise RuntimeError("bug de la ventana")
    c.calibrar(Config(), 0.5, al_progreso=malo, al_terminar=lambda n, e: fin.set())
    assert fin.wait(10)
    c.iniciar(Config())
    assert esperar(lambda: c.estado().activo)


def test_cerrar_dos_veces_y_ordenes_despues(cliente):
    c = cliente()
    c.iniciar(Config())
    assert esperar(lambda: c.estado().activo)
    p = c._proceso
    c.cerrar()
    c.cerrar()
    assert not p.is_alive() and p.exitcode == 0     # salió en orden, no a la fuerza
    c.iniciar(Config())                              # no hace nada ni explota
    c.detener()
    assert not c.estado().activo


def test_aviso_llega_al_cliente_y_error_queda_vacio(cliente):
    c = cliente()
    c.iniciar(Config(microfono="Micrófono (Otro USB)"))
    assert esperar(lambda: c.estado().activo and c.estado().aviso is not None)
    e = c.estado()
    assert "Otro USB" in e.aviso and e.error is None


def test_reabrir_pasa_por_el_trabajador(cliente):
    """El Jabra elegido aparece 1,5 s después de abrir: con reabrir() el
    trabajador (proceso aparte) se pasa a él."""
    c = cliente(fabrica_backend=F.backend_jabra_tarde)
    cfg = Config(microfono=F.JABRA_MIC)
    c.iniciar(cfg)
    assert esperar(lambda: c.estado().activo and c.estado().microfono == F.REALTEK_MIC)
    assert "vuelvo a usarlo solo" in c.estado().aviso
    time.sleep(1.6)
    c.reabrir(cfg)
    assert esperar(lambda: c.estado().microfono == F.JABRA_MIC)
    e = c.estado()
    assert e.activo and e.aviso is None and e.error is None
