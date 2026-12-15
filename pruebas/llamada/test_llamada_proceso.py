"""
El proceso aparte de "Limpiar lo que escucho" (trabajador.py) y el cliente que
lo maneja (cliente.py). Todo con aparatos, volumen y motor SIMULADOS: nunca se
toca la placa de sonido ni el volumen reales (ver conftest.py; además la
variable LEPTON_SUPRESS_SIN_AUDIO_REAL=1 vale también dentro del proceso
lanzado).
"""

import json
import os

import pytest

from falsos_llamada import CadenaFalsa, FabricaFalsa, esperar
from lepton_supress.llamada import estado as E
from lepton_supress.llamada import simulado as S
from lepton_supress.llamada.cliente import (MENSAJE_NO_SE_PUDO, MENSAJE_SE_CAYO,
                                            REINICIOS_MAXIMOS, ClienteLlamada)
from lepton_supress.llamada.trabajador import OpcionesLlamada, Trabajo


# ---------------------------------------------------------------------------
# Trabajo (lo que hace el proceso), en el mismo proceso
# ---------------------------------------------------------------------------
@pytest.fixture
def trabajo(tmp_path):
    api = S.ApiVolumenSimulada()
    op = OpcionesLlamada(fabrica_backend=S.fabrica_backend_simulado, fabrica_api=lambda: api,
                         fabrica_cadena=FabricaFalsa(), ruta_marca=str(tmp_path / "marca.json"),
                         ruta_informe=str(tmp_path / "informe.txt"), prioridad=None,
                         quitar_freno_energia=False, mmcss=False)
    t = Trabajo(op, {"prueba": True})
    t.api = api
    yield t
    t.cerrar()


def test_trabajo_prende_silencia_el_paso_y_apaga_devolviendo_el_sonido(trabajo, tmp_path):
    trabajo.prender(S.PARLANTES, S.AURICULARES, "calidad", False)
    assert trabajo.error is None
    assert trabajo.api.leer_silencio(S.PARLANTES) is True
    assert os.path.exists(tmp_path / "marca.json")
    assert esperar(lambda: trabajo.foto()["llega_audio"], 3)
    foto = trabajo.foto()
    assert foto["activo"] and foto["paso"] == S.PARLANTES and foto["auriculares"] == S.AURICULARES
    json.dumps(foto)                          # se puede mandar por la tubería
    trabajo.apagar()
    assert trabajo.api.leer_silencio(S.PARLANTES) is False
    assert not os.path.exists(tmp_path / "marca.json")
    assert not trabajo.foto()["activo"]
    texto = (tmp_path / "informe.txt").read_text(encoding="utf-8-sig")
    assert "Lepton Supress - Limpiar lo que escucho" in texto


def test_trabajo_busca_los_aparatos_por_nombre_aunque_cambie_el_numero(trabajo):
    # contrato.buscar_nombre: Windows le cambia el número a un USB ("3- Jabra") y lo encuentra igual.
    trabajo.prender(S.PARLANTES, "Auriculares (3- Jabra EVOLVE 20)", "calidad", False)
    assert trabajo.error is None, trabajo.error
    assert trabajo.foto()["activo"]


def test_trabajo_si_faltan_los_auriculares_avisa_con_el_corte(trabajo):
    trabajo.prender(S.PARLANTES, "Auriculares (AirPods)", "calidad", False)
    foto = trabajo.foto()
    assert not foto["activo"]
    assert foto["corte"] == E.CORTE_FALTA_AURICULARES
    assert trabajo.api.leer_silencio(S.PARLANTES) is False       # no silenció nada


def test_trabajo_si_falta_el_paso_avisa_con_el_corte(trabajo):
    trabajo.prender("Altavoces (otra placa)", S.AURICULARES, "calidad", False)
    assert trabajo.foto()["corte"] == E.CORTE_FALTA_PASO


@pytest.mark.parametrize("paso,aur", [
    (S.AURICULARES, S.AURICULARES),          # el mismo aparato
    (S.PARLANTES, S.CABLE),                  # el micrófono virtual nunca como auriculares
    (S.CABLE, S.AURICULARES),                # ni como parlante de paso
])
def test_trabajo_rechaza_combinaciones_prohibidas_sin_silenciar(trabajo, paso, aur):
    trabajo.prender(paso, aur, "calidad", False)
    foto = trabajo.foto()
    assert not foto["activo"] and foto["error"] and not foto["corte"]
    assert not any(trabajo.api.leer_silencio(n) for n in trabajo.api.nombres())


def test_trabajo_sin_elegir_aparatos_avisa(trabajo):
    trabajo.prender(None, S.AURICULARES, "calidad", False)
    assert trabajo.foto()["error"]
    trabajo.prender(S.PARLANTES, None, "calidad", False)
    assert trabajo.foto()["error"]


def test_trabajo_restaura_el_silencio_que_quedo_de_la_vez_anterior(tmp_path):
    api = S.ApiVolumenSimulada({S.PARLANTES: True})
    marca = tmp_path / "marca.json"
    marca.write_text(json.dumps({"nombre": S.PARLANTES, "estaba_silenciado": False}),
                     encoding="utf-8")
    op = OpcionesLlamada(fabrica_backend=S.fabrica_backend_simulado, fabrica_api=lambda: api,
                         fabrica_cadena=FabricaFalsa(), ruta_marca=str(marca),
                         ruta_informe=str(tmp_path / "i.txt"), prioridad=None,
                         quitar_freno_energia=False, mmcss=False)
    t = Trabajo(op)
    try:
        assert api.leer_silencio(S.PARLANTES) is False
        assert "se cerró sin avisar" in (t.foto()["aviso_info"] or "")
    finally:
        t.cerrar()


# ---------------------------------------------------------------------------
# Cliente + proceso de verdad (spawn), con aparatos simulados
# ---------------------------------------------------------------------------
def _cliente(tmp_path, cadena=None):
    return ClienteLlamada(fabrica_backend=S.fabrica_backend_simulado,
                          fabrica_api=S.fabrica_api_simulada,
                          fabrica_cadena=FabricaFalsa(cadena or CadenaFalsa()),
                          ruta_marca=str(tmp_path / "marca.json"),
                          ruta_informe=str(tmp_path / "informe.txt"),
                          prioridad=None, quitar_freno_energia=False, mmcss=False)


@pytest.fixture
def cliente(tmp_path):
    c = _cliente(tmp_path)
    yield c
    c.cerrar()
    assert c._proceso is None or not c._proceso.is_alive()


def test_cliente_lista_sin_lanzar_el_proceso(cliente):
    salidas = cliente.listar_salidas()
    assert {s.nombre for s in salidas} >= {S.PARLANTES, S.AURICULARES}
    assert cliente._proceso is None                      # apagado: no hay proceso
    assert not cliente.prendido


def test_cliente_prende_en_otro_proceso_y_apaga_cerrandolo(cliente, tmp_path):
    cliente.prender(S.PARLANTES, S.AURICULARES, "calidad", False)
    assert cliente.prendido
    assert esperar(lambda: cliente.estado().activo and cliente.estado().llega_audio, 30), \
        cliente.estado()
    assert cliente.pid_trabajador and cliente.pid_trabajador != os.getpid()
    assert esperar(lambda: cliente.rendimiento is not None, 5)
    e = cliente.estado()
    assert e.paso == S.PARLANTES and e.auriculares == S.AURICULARES
    proceso = cliente._proceso
    cliente.apagar()
    assert not proceso.is_alive()
    assert cliente._proceso is None
    assert not cliente.estado().activo and not cliente.prendido
    assert (tmp_path / "informe.txt").exists()
    assert not (tmp_path / "marca.json").exists()      # el parlante volvió a como estaba


def test_cliente_cambia_motor_y_sin_limpiar(cliente):
    cliente.prender(S.PARLANTES, S.AURICULARES, "calidad", False)
    assert esperar(lambda: cliente.estado().activo, 30)
    cliente.poner_sin_limpiar(True)
    assert esperar(lambda: cliente.estado().sin_limpiar_pedido, 5)
    cliente.cambiar_motor("liviano")
    assert esperar(lambda: cliente.estado().motor == "liviano", 5)
    assert cliente._pedido == (S.PARLANTES, S.AURICULARES, "liviano", True)


def test_cliente_si_el_proceso_se_cae_lo_vuelve_a_abrir_y_avisa(cliente, tmp_path):
    cliente.prender(S.PARLANTES, S.AURICULARES, "calidad", False)
    assert esperar(lambda: cliente.estado().activo, 30)
    primero = cliente._proceso
    # Queda la marca de silencio (el proceso muere sin devolver el sonido).
    assert (tmp_path / "marca.json").exists()
    cliente._enviar(("_prueba_morir",))
    assert esperar(lambda: cliente._proceso is not None and cliente._proceso is not primero, 10)
    assert esperar(lambda: cliente.estado().activo, 30)
    e = cliente.estado()
    assert e.reinicios == 1
    assert e.aviso_info == MENSAJE_SE_CAYO


def test_cliente_si_se_cae_muchas_veces_queda_apagado_con_error(tmp_path):
    reloj = [0.0]
    c = _cliente(tmp_path)
    c._reloj = lambda: reloj[0]
    try:
        c.prender(S.PARLANTES, S.AURICULARES, "calidad", False)
        for i in range(REINICIOS_MAXIMOS + 1):
            assert esperar(lambda: c._proceso is not None and c._conn is not None, 10)
            p = c._proceso
            c._enviar(("_prueba_morir",))
            assert esperar(lambda: c._proceso is not p, 10)
        assert esperar(lambda: c.estado().error == MENSAJE_NO_SE_PUDO, 10), c.estado()
        assert not c.prendido
        assert c._proceso is None
    finally:
        c.cerrar()


def test_cliente_si_no_puede_abrir_el_sonido_sigue_vivo_y_reintenta(tmp_path, monkeypatch):
    # Sin fábrica: intentaría la placa REAL, que en las pruebas está prohibida
    # (LEPTON_SUPRESS_SIN_AUDIO_REAL=1 vale también en el proceso lanzado).
    c = ClienteLlamada(fabrica_api=S.fabrica_api_simulada, fabrica_cadena=FabricaFalsa(),
                       ruta_marca=str(tmp_path / "marca.json"),
                       ruta_informe=str(tmp_path / "informe.txt"),
                       prioridad=None, quitar_freno_energia=False, mmcss=False)
    try:
        c.prender(S.PARLANTES, S.AURICULARES, "calidad", False)
        assert esperar(lambda: bool(c.estado().error), 30), c.estado()
        e = c.estado()
        assert "No pude abrir el sonido de Windows" in e.error
        assert "LEPTON_SUPRESS_SIN_AUDIO_REAL" in e.error
        assert c._proceso is not None and c._proceso.is_alive()   # no se cayó en cadena
        assert c.estado().reinicios == 0
    finally:
        c.cerrar()


# ---------------------------------------------------------------------------
# Caso 2 de la revisión (1.2.1): parlante mudo de una vez anterior, sin proceso
# ---------------------------------------------------------------------------
def _cliente_con_marca(tmp_path):
    """Quedó la marca de una vez anterior (por ejemplo, se apagó la PC con la función
    prendida) y el parlante sigue silenciado. API de volumen simulada y compartida."""
    api = S.ApiVolumenSimulada({S.PARLANTES: True, S.AURICULARES: False})
    marca = tmp_path / "marca.json"
    marca.write_text(json.dumps({"nombre": S.PARLANTES, "estaba_silenciado": False}),
                     encoding="utf-8")
    c = ClienteLlamada(fabrica_backend=S.fabrica_backend_simulado, fabrica_api=lambda: api,
                       fabrica_cadena=FabricaFalsa(), ruta_marca=str(marca),
                       ruta_informe=str(tmp_path / "informe.txt"), prioridad=None,
                       quitar_freno_energia=False, mmcss=False)
    return c, api, marca


def test_al_abrir_devuelve_el_sonido_pendiente_sin_lanzar_el_proceso(tmp_path):
    c, api, marca = _cliente_con_marca(tmp_path)
    try:
        msg = c.restaurar_pendiente()
        assert msg and "devolví el sonido" in msg
        assert api.leer_silencio(S.PARLANTES) is False
        assert not marca.exists()
        assert c._proceso is None                        # no hizo falta prender nada
        assert c.estado().aviso_info == msg              # la tarjeta lo muestra
        assert c.restaurar_pendiente() is None           # ya no queda nada
    finally:
        c.cerrar()


def test_apagar_sin_proceso_devuelve_el_sonido_pendiente(tmp_path):
    """La función quedó esperando los auriculares (sin proceso) y la persona la apaga."""
    c, api, marca = _cliente_con_marca(tmp_path)
    try:
        c.apagar()
        assert api.leer_silencio(S.PARLANTES) is False
        assert not marca.exists()
        assert c._proceso is None
    finally:
        c.cerrar()


def test_no_restaura_mientras_el_proceso_tiene_el_parlante_silenciado(cliente, tmp_path):
    cliente.prender(S.PARLANTES, S.AURICULARES, "calidad", False)
    assert esperar(lambda: cliente.estado().activo, 30)
    assert (tmp_path / "marca.json").exists()
    assert cliente.restaurar_pendiente() is None
    assert (tmp_path / "marca.json").exists()            # sigue a cargo del proceso


def test_el_proceso_lanzado_hereda_la_prohibicion_de_audio_real():
    assert os.environ.get(S.VARIABLE_SIN_AUDIO_REAL) == "1"
    with pytest.raises(RuntimeError):
        S.prohibir_audio_real("la placa de sonido")
