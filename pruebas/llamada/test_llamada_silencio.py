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


def test_el_paso_desaparece_y_vuelve_en_el_mismo_proceso_no_queda_mudo(marca):
    """Caso 1 de la revisión (1.2.1): el parlante de paso desaparece con la función prendida,
    no se le puede devolver el sonido, vuelve (todavía silenciado por Lepton) y la función se
    prende sola en el mismo proceso. Antes se anotaba "ya estaba silenciado" y quedaba mudo."""
    api = ApiVolumenFalsa({REALTEK: False})
    g = GuardiaSilencio(api, marca)
    g.silenciar(REALTEK)
    del api.estados[REALTEK]                 # desaparece de Windows
    assert g.restaurar()                     # no pudo: avisa...
    assert os.path.exists(marca)             # ...y deja la marca
    api.estados[REALTEK] = True              # vuelve, con el silencio que le puso Lepton
    g.silenciar(REALTEK)                     # se prende sola de nuevo
    assert g.estaba_silenciado is False      # el "cómo estaba" verdadero sale de la marca
    with open(marca, encoding="utf-8") as f:
        assert json.load(f) == {"nombre": REALTEK, "estaba_silenciado": False}
    assert g.restaurar() is None
    assert api.estados[REALTEK] is False     # al apagar vuelve a sonar
    assert not os.path.exists(marca)


def test_marca_pendiente_de_otro_aparato_se_restaura_antes_de_silenciar(marca):
    with open(marca, "w", encoding="utf-8") as f:
        json.dump({"nombre": JABRA, "estaba_silenciado": False}, f)
    api = ApiVolumenFalsa({REALTEK: False, JABRA: True})
    g = GuardiaSilencio(api, marca)
    g.silenciar(REALTEK)
    assert api.estados == {REALTEK: True, JABRA: False}
    with open(marca, encoding="utf-8") as f:
        assert json.load(f) == {"nombre": REALTEK, "estaba_silenciado": False}
    g.restaurar()
    assert api.estados == {REALTEK: False, JABRA: False}
    assert not os.path.exists(marca)


def test_marca_de_otro_aparato_que_ya_estaba_silenciado_no_se_toca(marca):
    """Si la persona ya tenía silenciado ese otro aparato, no se le saca el silencio
    y la marca no lo conserva (no hay nada que devolverle)."""
    with open(marca, "w", encoding="utf-8") as f:
        json.dump({"nombre": JABRA, "estaba_silenciado": True}, f)
    api = ApiVolumenFalsa({REALTEK: False, JABRA: True})
    g = GuardiaSilencio(api, marca)
    g.silenciar(REALTEK)
    assert api.estados == {REALTEK: True, JABRA: True}
    with open(marca, encoding="utf-8") as f:
        assert json.load(f) == {"nombre": REALTEK, "estaba_silenciado": False}
    g.restaurar()
    assert api.estados == {REALTEK: False, JABRA: True}
    assert not os.path.exists(marca)


def test_marca_de_otro_aparato_que_no_esta_se_sigue_guardando(marca):
    """Si el otro aparato no se puede restaurar (no está), no se pierde: queda anotado."""
    with open(marca, "w", encoding="utf-8") as f:
        json.dump({"nombre": JABRA, "estaba_silenciado": False}, f)
    api = ApiVolumenFalsa({REALTEK: False})          # el Jabra no está conectado
    g = GuardiaSilencio(api, marca)
    g.silenciar(REALTEK)
    with open(marca, encoding="utf-8") as f:
        datos = json.load(f)
    assert datos["nombre"] == REALTEK
    assert datos["otros"] == [{"nombre": JABRA, "estaba_silenciado": False}]
    g.restaurar()
    assert api.estados[REALTEK] is False
    assert os.path.exists(marca)                     # sigue el Jabra pendiente
    api.estados[JABRA] = True                        # vuelve el Jabra (silenciado)
    msg = GuardiaSilencio(api, marca).restaurar_pendiente()
    assert msg and "Jabra" in msg
    assert api.estados[JABRA] is False and not os.path.exists(marca)


def test_restaurar_pendiente_con_varios_deja_solo_lo_que_no_pudo(marca):
    with open(marca, "w", encoding="utf-8") as f:
        json.dump({"nombre": REALTEK, "estaba_silenciado": False,
                   "otros": [{"nombre": JABRA, "estaba_silenciado": False}]}, f)
    api = ApiVolumenFalsa({REALTEK: True})            # el Jabra no está
    msg = GuardiaSilencio(api, marca).restaurar_pendiente()
    assert "devolví el sonido" in msg and "no se pudo devolver" in msg
    assert api.estados[REALTEK] is False
    with open(marca, encoding="utf-8") as f:
        assert json.load(f) == {"nombre": JABRA, "estaba_silenciado": False}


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
