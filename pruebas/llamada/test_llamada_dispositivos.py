"""Reglas de origen (parlante de paso) y destino (auriculares)."""

from falsos_llamada import (AIRPODS, CABLE, JABRA, MONITOR, NVIDIA, REALTEK, buscar,
                            salidas_tipicas)
from lepton_supress.llamada.dispositivos import (MENSAJE_FALTA_AURICULARES, MENSAJE_FALTA_PASO,
                                                 MENSAJE_MISMO, Salida, mismo_dispositivo,
                                                 salidas_para_auriculares, salidas_para_paso,
                                                 sugerir_auriculares, sugerir_paso, validar)


def test_sugiere_los_parlantes_internos():
    salidas = salidas_tipicas()
    assert sugerir_paso(salidas).nombre == REALTEK


def test_sin_parlantes_internos_no_sugiere_nada_raro():
    salidas = [s for s in salidas_tipicas() if s.nombre != REALTEK]
    assert sugerir_paso(salidas) is None


def test_lista_de_paso_sin_virtuales_ni_sin_loopback():
    salidas = salidas_tipicas() + [Salida(9, "Altavoces (Otro)", 2, 48000)]   # sin loopback
    nombres = [s.nombre for s in salidas_para_paso(salidas)]
    assert CABLE not in nombres and NVIDIA not in nombres
    assert "Altavoces (Otro)" not in nombres
    assert REALTEK in nombres and JABRA in nombres


def test_lista_de_auriculares_sin_el_de_paso_ni_virtuales():
    salidas = salidas_tipicas()
    paso = buscar(salidas, REALTEK)
    nombres = [s.nombre for s in salidas_para_auriculares(salidas, paso)]
    assert REALTEK not in nombres and CABLE not in nombres and NVIDIA not in nombres
    assert set(nombres) == {MONITOR, JABRA, AIRPODS}


def test_sugiere_la_salida_predeterminada_como_auriculares():
    salidas = salidas_tipicas()
    assert sugerir_auriculares(salidas, buscar(salidas, REALTEK)).nombre == AIRPODS
    # si la predeterminada es el parlante de paso, toma otra
    assert sugerir_auriculares(salidas, buscar(salidas, AIRPODS)).nombre != AIRPODS


def test_validar_combinaciones():
    s = salidas_tipicas()
    assert validar(buscar(s, REALTEK), buscar(s, JABRA)) is None
    assert validar(None, buscar(s, JABRA)) == MENSAJE_FALTA_PASO
    assert validar(buscar(s, REALTEK), None) == MENSAJE_FALTA_AURICULARES
    assert validar(buscar(s, REALTEK), buscar(s, REALTEK)) == MENSAJE_MISMO
    assert "micrófono virtual" in validar(buscar(s, REALTEK), buscar(s, CABLE))
    assert "otro programa" in validar(buscar(s, REALTEK), buscar(s, NVIDIA))
    assert "micrófono virtual" in validar(buscar(s, CABLE), buscar(s, JABRA))
    assert "otro programa" in validar(buscar(s, NVIDIA), buscar(s, JABRA))
    sin_lb = Salida(9, "Altavoces (Otro)", 2, 48000)
    assert "No puedo escuchar" in validar(sin_lb, buscar(s, JABRA))


def test_mismo_dispositivo_por_nombre_o_numero():
    a = Salida(1, "Altavoces (Realtek(R) Audio)", 2, 48000, 10, 2, 48000)
    b = Salida(7, "altavoces  (Realtek(R) Audio)", 2, 48000)
    c = Salida(1, "Otro", 2, 48000)
    assert mismo_dispositivo(a, b) and mismo_dispositivo(a, c)
    assert not mismo_dispositivo(a, None)


# ---------------------------------------------------------------------------- sugerencia por TIPO
from falsos_llamada import PROPIEDADES_TIPICAS, prop  # noqa: E402
from lepton_supress.llamada.dispositivos import (TipoSalida, candidatos_paso,  # noqa: E402
                                                 describir_tipo)


def _con_tipos(salidas, props):
    for s in salidas:
        p = props.get(s.nombre)
        if p is not None:
            s.tipo = TipoSalida(**p)
    return salidas


def test_sugiere_por_tipo_aunque_no_se_llame_realtek():
    salidas = _con_tipos(salidas_tipicas(), PROPIEDADES_TIPICAS)
    otro = "Lautsprecher (Irgendein Audio)"
    for s in salidas:
        if s.nombre == REALTEK:
            s.nombre = otro
    salidas[3].tipo = TipoSalida(**prop(1, True, "HDAUDIO"))
    assert sugerir_paso(salidas).nombre == otro


def test_por_tipo_no_importa_que_se_llame_altavoces():
    # Un "Altavoces" que en realidad es la salida de auriculares de la PC (tipo auriculares)
    salidas = _con_tipos(salidas_tipicas(), {**PROPIEDADES_TIPICAS, REALTEK: prop(3, True)})
    assert sugerir_paso(salidas) is None
    # y unos parlantes USB externos tampoco
    salidas = _con_tipos(salidas_tipicas(), {**PROPIEDADES_TIPICAS, REALTEK: prop(1, False, "USB")})
    assert sugerir_paso(salidas) is None


def test_varios_candidatos_no_sugiere_nada():
    salidas = _con_tipos(salidas_tipicas(), {**PROPIEDADES_TIPICAS, MONITOR: prop(1, True)})
    assert len(candidatos_paso(salidas)) == 2
    assert sugerir_paso(salidas) is None


def test_ningun_candidato_no_sugiere_nada():
    salidas = [s for s in _con_tipos(salidas_tipicas(), PROPIEDADES_TIPICAS) if s.nombre != REALTEK]
    assert candidatos_paso(salidas) == [] and sugerir_paso(salidas) is None


def test_si_windows_no_dice_el_tipo_usa_descarte_por_nombre():
    salidas = salidas_tipicas()                    # sin tipos
    assert [s.nombre for s in candidatos_paso(salidas)] == [REALTEK]
    # si falta el tipo de alguna, igual se descartan las que sí dicen que no sirven
    salidas = _con_tipos(salidas_tipicas(), {REALTEK: prop(3, True)})
    assert candidatos_paso(salidas) == []


def test_describir_tipo():
    s = _con_tipos(salidas_tipicas(), PROPIEDADES_TIPICAS)
    assert describir_tipo(buscar(s, REALTEK)) == \
        "parlantes · interna de la PC, Windows la encontró por «HDAUDIO»"
    assert describir_tipo(buscar(s, JABRA)).startswith("auriculares con micrófono · externa")
    assert describir_tipo(buscar(s, MONITOR)).startswith("pantalla o monitor")
    assert describir_tipo(salidas_tipicas()[0]) == "tipo: no se pudo leer"