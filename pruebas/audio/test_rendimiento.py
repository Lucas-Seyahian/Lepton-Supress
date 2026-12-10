"""
Ajustes de rendimiento del trabajador (sin freno de energía, prioridad, MMCSS),
el aviso de lentitud y la medición de motores a ritmo real. Sin placa de sonido.
"""

import threading
import time

import pytest

from lepton_supress.contrato import MOTOR_CALIDAD, MOTOR_LIVIANO, Config
from lepton_supress.audio import ClienteServicio, rendimiento
from lepton_supress.audio.puente import PuenteAudio
from lepton_supress.audio.servicio import (MENSAJE_LENTO_CALIDAD, MENSAJE_LENTO_OTRO,
                                           NucleoServicio)
import falsos_audio as F


def esperar(cond, segundos=10.0):
    fin = time.monotonic() + segundos
    while time.monotonic() < fin:
        if cond():
            return True
        time.sleep(0.02)
    return False


def _calibrar_y_esperar(c):
    fin = threading.Event()
    c.calibrar(Config(), 0.3, al_terminar=lambda n, e: fin.set())
    assert fin.wait(10)


def test_trabajador_aplica_los_tres_ajustes():
    c = ClienteServicio(fabrica_cadena=F.fabrica_nula, medir_nivel_voz=F.medir_rms,
                        fabrica_backend=F.backend_con_cable)
    try:
        _calibrar_y_esperar(c)
        assert esperar(lambda: c.rendimiento is not None
                       and c.rendimiento.get("mmcss_calibracion") is not None)
        pid = c.pid_trabajador
        # Consultado desde AFUERA, sobre el proceso real:
        assert rendimiento.leer_prioridad(pid) == "above_normal"
        freno = rendimiento.leer_freno_energia(pid)
        assert freno is not None and freno["sin_freno"] is True
        # Lo que informa el propio trabajador:
        assert c.rendimiento["freno_quitado"] is True
        assert c.rendimiento["mmcss_calibracion"] is True
        # Y el proceso de la ventana (este) no se tocó:
        assert rendimiento.leer_prioridad() == "normal"
    finally:
        c.cerrar()


def test_falla_de_las_apis_no_rompe_el_arranque():
    c = ClienteServicio(fabrica_cadena=F.fabrica_nula, medir_nivel_voz=F.medir_rms,
                        fabrica_backend=F.backend_con_cable, simular_falla_rendimiento=True)
    try:
        c.iniciar(Config())
        assert esperar(lambda: c.estado().activo and not c.estado().cargando)
        assert c.estado().error is None
        _calibrar_y_esperar(c)
        assert esperar(lambda: c.rendimiento is not None
                       and c.rendimiento.get("mmcss_calibracion") is not None)
        r = c.rendimiento
        assert r["freno_quitado"] is False and r["prioridad"] is None
        assert r["mmcss_calibracion"] is False
        assert rendimiento.leer_prioridad(c.pid_trabajador) == "normal"
    finally:
        c.cerrar()


def test_hilo_de_proceso_del_puente_entra_en_mmcss():
    """El hilo que llama a la limpieza se anota en MMCSS (sin abrir dispositivos)."""
    for usar, esperado in ((True, True), (False, False)):
        p = PuenteAudio(lambda x: x, 0, 0, usar_mmcss=usar)
        p._seguir.set()
        h = threading.Thread(target=p._trabajar, daemon=True)
        h.start()
        assert esperar(lambda: p.mmcss_activo is not None, 3)
        p._seguir.clear()
        p._hay_datos.set()
        h.join(2)
        assert p.mmcss_activo is esperado


def test_preparar_proceso_con_falla_simulada():
    rendimiento.SIMULAR_FALLA = True
    try:
        info = rendimiento.preparar_proceso("high")
        assert info["freno_quitado"] is False and info["prioridad"] is None
        assert rendimiento.registrar_hilo_mmcss() is None
        rendimiento.revertir_hilo_mmcss(None)        # no explota
    finally:
        rendimiento.SIMULAR_FALLA = False


# ---------------------------------------------------------------- aviso de lentitud
def test_aviso_de_lentitud_aparece_baja_y_se_limpia_al_cambiar_motor():
    n = NucleoServicio(F.BackendFalso(), F.fabrica_8ms, F.medir_rms)
    try:
        n.iniciar(Config(motor=MOTOR_CALIDAD))
        assert esperar(lambda: not n.foto().cargando)
        time.sleep(1.0)
        assert n.foto().aviso is None                  # todavía no hay 3 s medidos
        assert esperar(lambda: n.foto().aviso == MENSAJE_LENTO_CALIDAD, 6)
        e = n.foto()
        assert e.activo and e.error is None and e.ms_por_cuadro > 7
        # Si la PC se pone al día, el aviso se va solo.
        n._procesador.cadena.demora_s = 0.0
        assert esperar(lambda: n.foto().aviso is None, 6)
        # Vuelve a estar lenta, y al cambiar de motor se limpia en el acto.
        n._procesador.cadena.demora_s = 0.008
        assert esperar(lambda: n.foto().aviso == MENSAJE_LENTO_CALIDAD, 6)
        n.aplicar(Config(motor=MOTOR_LIVIANO))
        assert esperar(lambda: n.foto().aviso is None, 2)
        assert n.foto().motor == MOTOR_LIVIANO          # no se cambió nada por su cuenta
        assert esperar(lambda: n.foto().aviso == MENSAJE_LENTO_OTRO, 6)
    finally:
        n.cerrar()


def test_cadena_rapida_no_avisa():
    n = NucleoServicio(F.BackendFalso(), F.fabrica_demora_3ms, F.medir_rms)
    try:
        n.iniciar(Config())
        time.sleep(4.0)
        assert n.foto().activo and n.foto().aviso is None
    finally:
        n.cerrar()


# ---------------------------------------------------------------- medición de motores
def test_medir_motores_en_el_trabajador():
    c = ClienteServicio(fabrica_cadena=F.fabrica_demora_3ms, fabrica_backend=F.backend_con_cable)
    fin = threading.Event()
    res = {}
    try:
        c.medir_motores(("calidad", "liviano"), 1.0, lambda r: (res.update(r), fin.set()))
        assert fin.wait(30)
    finally:
        c.cerrar()
    for motor in ("calidad", "liviano"):
        r = res["motores"][motor]
        assert r["cuadros"] == 100
        assert 2.5 < r["mediana_ms"] < 10 and r["max_ms"] >= r["p99_ms"] >= r["mediana_ms"]
        assert 0 <= r["pct_mayor_10ms"] <= 100
    rend = res["rendimiento"]
    assert rend["mmcss_medicion"] is True
    assert rend["freno_leido_ahora"]["sin_freno"] is True
    assert rend["prioridad_ahora"] == "above_normal"


def test_medir_motores_con_limpieza_encendida_se_niega():
    c = ClienteServicio(fabrica_cadena=F.fabrica_nula, fabrica_backend=F.backend_con_cable)
    fin = threading.Event()
    res = {}
    try:
        c.iniciar(Config())
        assert esperar(lambda: c.estado().activo)
        c.medir_motores(("liviano",), 1.0, lambda r: (res.update(r), fin.set()))
        assert fin.wait(10) and "Detené" in res["error"]
    finally:
        c.cerrar()
