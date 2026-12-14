"""Silenciar el parlante de paso y dejarlo como estaba (con una API de volumen FALSA)."""

import json
import os

import pytest

from falsos_llamada import JABRA, REALTEK, ApiVolumenFalsa
from lepton_supress.llamada.silencio import ErrorVolumen, GuardiaSilencio


@pytest.fixture
def marca(tmp_path):
    return str(tmp_path / "silencio_pendiente.json")


def test_silencia_y_restaura(marca):
    api = ApiVolumenFalsa({REALTEK: False})
    g = GuardiaSilencio(api, marca)
    g.silenciar(REALTEK)
    assert api.estados[REALTEK] is True
    assert g.activa and g.estaba_silenciado is False
    with open(marca, encoding="utf-8") as f:
        assert json.load(f) == {"nombre": REALTEK, "estaba_silenciado": False}
    assert g.sigue_silenciado() is True
    assert g.restaurar() is None
    assert api.estados[REALTEK] is False
    assert not g.activa and not os.path.exists(marca)


def test_si_ya_estaba_silenciado_no_lo_toca(marca):
    api = ApiVolumenFalsa({REALTEK: True})
    g = GuardiaSilencio(api, marca)
    g.silenciar(REALTEK)
    g.restaurar()
    assert api.estados[REALTEK] is True
    assert api.cambios == []


def test_detecta_que_le_sacaron_el_silencio_y_vuelve_a_silenciar(marca):
    api = ApiVolumenFalsa({REALTEK: False})
    g = GuardiaSilencio(api, marca)
    g.silenciar(REALTEK)
    api.estados[REALTEK] = False             # alguien lo tocó desde Windows
    assert g.sigue_silenciado() is False
    g.volver_a_silenciar()
    assert g.sigue_silenciado() is True
    g.restaurar()
    assert api.estados[REALTEK] is False


def test_no_encuentra_el_dispositivo(marca):
    g = GuardiaSilencio(ApiVolumenFalsa({}), marca)
    with pytest.raises(ErrorVolumen):
        g.silenciar(REALTEK)
    assert not g.activa and not os.path.exists(marca)


def test_si_windows_no_obedece_deja_todo_como_estaba(marca):
    api = ApiVolumenFalsa({REALTEK: False}, no_obedece=True)
    g = GuardiaSilencio(api, marca)
    with pytest.raises(ErrorVolumen):
        g.silenciar(REALTEK)
    assert not g.activa and not os.path.exists(marca)


def test_falla_al_restaurar_avisa(marca):
    api = ApiVolumenFalsa({REALTEK: False})
    g = GuardiaSilencio(api, marca)
    g.silenciar(REALTEK)
    api.falla_poner = True
    msg = g.restaurar()
    assert msg and "ícono de volumen" in msg
    assert os.path.exists(marca)             # queda anotado para la próxima vez


def test_restaura_lo_pendiente_de_un_cierre_de_golpe(marca):
    api = ApiVolumenFalsa({REALTEK: False})
    GuardiaSilencio(api, marca).silenciar(REALTEK)     # y el programa "se cae" sin restaurar
    assert api.estados[REALTEK] is True
    nueva = GuardiaSilencio(api, marca)
    msg = nueva.restaurar_pendiente()
    assert msg and "devolví el sonido" in msg
    assert api.estados[REALTEK] is False
    assert not os.path.exists(marca)
    assert nueva.restaurar_pendiente() is None


def test_marca_rota_o_sin_nada_que_restaurar(marca):
    with open(marca, "w", encoding="utf-8") as f:
        f.write("{roto")
    assert GuardiaSilencio(ApiVolumenFalsa({}), marca).restaurar_pendiente() is None
    assert not os.path.exists(marca)
    with open(marca, "w", encoding="utf-8") as f:
        json.dump({"nombre": REALTEK, "estaba_silenciado": True}, f)
    api = ApiVolumenFalsa({REALTEK: True})
    assert GuardiaSilencio(api, marca).restaurar_pendiente() is None
    assert api.cambios == []


def test_cambiar_de_dispositivo_restaura_el_anterior(marca):
    api = ApiVolumenFalsa({REALTEK: False, JABRA: False})
    g = GuardiaSilencio(api, marca)
    g.silenciar(REALTEK)
    g.silenciar(JABRA)
    assert api.estados == {REALTEK: False, JABRA: True}
    g.restaurar()
    assert api.estados == {REALTEK: False, JABRA: False}


def test_marca_de_la_version_de_prueba_tambien_se_restaura(appdata_temporal):
    """La versión de prueba dejaba la marca en prueba_llamada\\: la app nueva también la mira."""
    from lepton_supress.llamada.silencio import ruta_marca_por_defecto, ruta_marca_vieja
    vieja = ruta_marca_vieja()
    os.makedirs(os.path.dirname(vieja), exist_ok=True)
    with open(vieja, "w", encoding="utf-8") as f:
        json.dump({"nombre": REALTEK, "estaba_silenciado": False}, f)
    api = ApiVolumenFalsa({REALTEK: True})
    g = GuardiaSilencio(api)
    assert g.ruta_marca == ruta_marca_por_defecto()
    assert os.path.dirname(g.ruta_marca).endswith(os.path.join("LeptonSupress", "llamada"))
    msg = g.restaurar_pendiente()
    assert msg and "Lepton Supress se cerró sin avisar" in msg
    assert api.estados[REALTEK] is False and not os.path.exists(vieja)
