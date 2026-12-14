"""Camino captura -> limpieza -> colchón -> auriculares, con placa y motor FALSOS."""

import numpy as np
import pytest

from falsos_llamada import (CABLE, JABRA, REALTEK, BackendFalso, CadenaFalsa, FabricaFalsa,
                            a_formato, buscar, esperar, salidas_tipicas, tono)
from lepton_supress.contrato import MODO_RUIDO, MOTOR_CALIDAD, MOTOR_LIVIANO
from lepton_supress.llamada.camino import CaminoLlamada, Colchon, ErrorCamino


class Reloj:
    def __init__(self):
        self.t = 100.0

    def __call__(self):
        return self.t


def _armar(salidas=None, cadena=None, falla_fabrica=None, reloj=None, **kw_backend):
    b = BackendFalso(salidas if salidas is not None else salidas_tipicas(), **kw_backend)
    fab = FabricaFalsa(cadena or CadenaFalsa(), falla=falla_fabrica)
    kw = {"reloj": reloj} if reloj is not None else {}
    c = CaminoLlamada(b, fabrica_cadena=fab, usar_mmcss=False, **kw)
    return b, fab, c


def _prender(b, c, motor=MOTOR_LIVIANO, sin_limpiar=False):
    s = b.salidas
    c.arrancar(buscar(s, REALTEK), buscar(s, JABRA), motor, sin_limpiar)
    assert esperar(lambda: not c.medidas().preparando)


def _empujar(b, senal, bloque, muestra="float32"):
    """De golpe (como si la PC se hubiera trabado un momento)."""
    for i in range(0, len(senal), bloque):
        b.empujar(a_formato(senal[i:i + bloque], muestra))


def _empujar_al_ritmo(b, c, senal, bloque, muestra="float32"):
    """De a un bloque, esperando que se procese (como llega en una llamada)."""
    for i in range(0, len(senal), bloque):
        b.empujar(a_formato(senal[i:i + bloque], muestra))
        assert esperar(lambda: c._muestras_en_cola == 0)


def _sacar(b, total, de_a=480):
    return np.concatenate([b.pedir(de_a) for _ in range(total // de_a)])


# ---------------------------------------------------------------------------- camino completo
def test_48k_estereo_float_sale_limpio_e_igual_en_los_dos_canales():
    b, fab, c = _armar(cadena=CadenaFalsa(factor=1.0))
    _prender(b, c)
    assert b.captura.iniciado and b.salida.iniciado
    senal = tono(440, 0.2, 48000, canales=2)
    _empujar(b, senal, 480)
    assert esperar(lambda: c.cuadros_procesados >= 20)
    out = _sacar(b, 9600)
    assert out.shape == (9600, 2)
    assert np.array_equal(out[:, 0], out[:, 1])
    assert np.allclose(out[:, 0], senal[:, 0], atol=1e-6)     # mismo audio, en orden, sin huecos
    assert fab.pedidos == [(MODO_RUIDO, MOTOR_LIVIANO, None)]   # solo ruido, sin compuerta
    m = c.medidas()
    assert m.activo and m.llega_audio and m.cortes == 0 and m.perdidos == 0
    assert m.formato_captura == "48000 Hz, 2 canales, float32"
    c.parar()
    assert b.captura.cerrado and b.salida.cerrado and not c.activo


@pytest.mark.parametrize("muestra", ["int16", "float32"])
def test_44100_entero_a_48k_y_vuelta_a_44100(muestra):
    salidas = salidas_tipicas(frec_realtek=44100, frec_jabra=44100)
    b, _fab, c = _armar(salidas=salidas, cadena=CadenaFalsa(factor=0.5), muestra_captura=muestra)
    _prender(b, c)
    senal = tono(1000, 0.5, 44100, canales=2, amplitud=0.3)
    _empujar_al_ritmo(b, c, senal, 441, muestra)
    assert esperar(lambda: c.cuadros_procesados >= 45)
    out = _sacar(b, 441 * 40, de_a=441)
    assert out.shape[1] == 2
    pico = float(np.max(np.abs(out[4410:, 0])))
    assert 0.12 < pico < 0.18                                  # 0,3 * 0,5: pasó por el motor
    assert np.array_equal(out[:, 0], out[:, 1])
    c.parar()


def test_medidas_y_retraso_estimado():
    b, _fab, c = _armar(cadena=CadenaFalsa(factor=1.0))
    _prender(b, c, motor=MOTOR_CALIDAD)
    _empujar(b, tono(300, 0.3, 48000, 2), 480)
    assert esperar(lambda: c.cuadros_procesados >= 30)
    _sacar(b, 4800)
    m = c.medidas()
    assert m.cuadros_medidos > 0 and m.ms_peor >= m.ms_mediana >= 0
    assert m.nivel_entrada_db > -20 and m.nivel_salida_db > -20
    partes = m.partes_latencia
    assert partes["captura de Windows (loopback)"] == 10.0
    assert partes["salida de Windows (auriculares)"] == 20.0
    assert partes["motor de limpieza"] == 20.0
    assert m.latencia_ms == pytest.approx(sum(partes.values()), abs=0.2)
    datos = c.datos_informe()
    assert "retraso estimado total (ms)" in datos
    c.parar()


# ---------------------------------------------------------------------------- silencio del loopback
def test_si_no_llega_nada_no_es_error():
    b, _fab, c = _armar()
    _prender(b, c)
    out = _sacar(b, 4800)                       # la placa pide, nadie reproduce en la llamada
    assert not np.any(out)
    m = c.medidas()
    assert m.activo and not m.llega_audio
    assert m.cortes == 0 and m.perdidos == 0
    assert m.nivel_entrada_db == -120.0
    assert c.vigilar() is None and c.activo
    c.parar()


def test_cortes_solo_cuando_la_captura_venia_seguida():
    reloj = Reloj()
    b, _fab, c = _armar(cadena=CadenaFalsa(factor=1.0), reloj=reloj)
    _prender(b, c)
    bloque = tono(200, 0.01, 48000, 2)
    for _ in range(5):
        reloj.t += 0.01
        b.empujar(bloque)
    assert esperar(lambda: c.cuadros_procesados >= 5)
    for _ in range(6):                          # 5 con audio y 1 que encuentra el colchón vacío
        b.pedir(480)
    reloj.t += 0.01                             # la captura sigue: fue un corte de verdad
    b.empujar(bloque)
    assert c.cortes == 1
    assert esperar(lambda: c.cuadros_procesados >= 6)
    reloj.t += 0.2                              # lo que quedó suena igual aunque no llegue más
    assert np.any(b.pedir(480))
    b.pedir(480)                                # se vacía de nuevo...
    reloj.t += 1.0                              # ...porque la llamada hizo una pausa: no es corte
    b.empujar(bloque)
    assert c.cortes == 1
    c.parar()


# ---------------------------------------------------------------------------- fallas del motor
def test_motor_que_falla_deja_pasar_el_audio_sin_limpiar():
    b, _fab, c = _armar(cadena=CadenaFalsa(falla=True))
    _prender(b, c)
    senal = tono(440, 0.1, 48000, 2)
    _empujar_al_ritmo(b, c, senal, 480)
    assert esperar(lambda: c.cuadros_procesados >= 10)
    out = _sacar(b, 4800)
    assert np.allclose(out[:, 0], senal[:, 0], atol=1e-6)
    m = c.medidas()
    assert m.pasando_sin_limpiar and m.fallos_motor >= 10
    assert "SIN limpiar" in m.error_motor
    c.parar()


def test_motor_que_no_carga_deja_pasar_el_audio_sin_limpiar():
    b, _fab, c = _armar(falla_fabrica="no hay modelo")
    _prender(b, c)
    senal = tono(440, 0.05, 48000, 2)
    _empujar(b, senal, 480)
    assert esperar(lambda: c.cuadros_procesados >= 5)
    assert np.allclose(_sacar(b, 2400)[:, 0], senal[:, 0], atol=1e-6)
    m = c.medidas()
    assert m.pasando_sin_limpiar and "No se pudo preparar" in m.error_motor
    assert "no hay modelo" in m.ultimo_error_tecnico
    c.parar()


def test_motor_lento_pasa_sin_limpiar_hasta_ponerse_al_dia():
    cadena = CadenaFalsa(factor=0.5, demora_s=0.02)       # el doble de lo que hay (10 ms)
    b, _fab, c = _armar(cadena=cadena)
    _prender(b, c)
    _empujar(b, tono(440, 0.4, 48000, 2), 480)           # llegan 400 ms de golpe
    assert esperar(lambda: c.cuadros_procesados >= 40, segundos=5)
    m = c.medidas()
    assert m.atrasados > 0 and m.pasando_sin_limpiar
    assert m.perdidos == 0
    assert cadena.llamadas < 40                          # no todos pasaron por el motor
    c.parar()


def test_escuchar_sin_limpiar_no_usa_el_motor():
    cadena = CadenaFalsa(factor=0.5)
    b, _fab, c = _armar(cadena=cadena)
    _prender(b, c, sin_limpiar=True)
    senal = tono(440, 0.05, 48000, 2)
    _empujar(b, senal, 480)
    assert esperar(lambda: c.cuadros_procesados >= 5)
    assert np.allclose(_sacar(b, 2400)[:, 0], senal[:, 0], atol=1e-6)
    assert cadena.llamadas == 0
    m = c.medidas()
    assert m.sin_limpiar_pedido and not m.pasando_sin_limpiar
    assert m.partes_latencia["motor de limpieza"] == 0.0
    c.poner_sin_limpiar(False)
    _empujar(b, senal, 480)
    assert esperar(lambda: cadena.llamadas >= 5)
    assert cadena.reinicios >= 1                          # vuelve a limpiar sin memoria vieja
    c.parar()


def test_cambiar_de_motor_en_caliente():
    b, fab, c = _armar()
    _prender(b, c, motor=MOTOR_CALIDAD)
    c.cambiar_motor(MOTOR_LIVIANO)
    assert esperar(lambda: len(fab.pedidos) == 2)
    assert [p[1] for p in fab.pedidos] == [MOTOR_CALIDAD, MOTOR_LIVIANO]
    c.parar()


# ---------------------------------------------------------------------------- reglas y aperturas
def test_no_arranca_con_el_mismo_aparato_ni_con_el_cable():
    b, _fab, c = _armar()
    s = b.salidas
    with pytest.raises(ErrorCamino, match="mismo aparato"):
        c.arrancar(buscar(s, REALTEK), buscar(s, REALTEK))
    with pytest.raises(ErrorCamino, match="micrófono virtual"):
        c.arrancar(buscar(s, REALTEK), buscar(s, CABLE))
    assert b.captura is None and b.salida is None and not c.activo


def test_falla_al_abrir_los_auriculares():
    b, _fab, c = _armar(falla_salida="ocupado")
    with pytest.raises(ErrorCamino, match="No pude abrir tus auriculares"):
        _prender(b, c)
    assert not c.activo


def test_falla_al_abrir_el_loopback_cierra_los_auriculares():
    b, _fab, c = _armar(falla_captura="no hay loopback")
    with pytest.raises(ErrorCamino, match="No pude escuchar"):
        _prender(b, c)
    assert b.salida.cerrado and not c.activo


def test_si_se_desconectan_los_auriculares_se_apaga_y_avisa():
    b, _fab, c = _armar()
    _prender(b, c)
    b.salida.roto = True
    msg = c.vigilar()
    assert msg and "Se cortó el sonido" in msg
    assert not c.activo and b.captura.cerrado


# ---------------------------------------------------------------------------- colchón
def test_colchon_junta_antes_de_sonar_y_completa_con_silencio():
    reloj = Reloj()
    col = Colchon(48000, 2, objetivo_ms=30, reloj=reloj)
    col.poner(np.ones((960, 2), np.float32))
    out, vacio = col.sacar(480)
    assert not np.any(out) and not vacio and col.llenando        # todavía junta
    col.poner(np.ones((960, 2), np.float32))                    # 40 ms: alcanza
    out, vacio = col.sacar(480)
    assert np.all(out == 1) and not vacio
    col.sacar(480)
    col.sacar(480)
    out, vacio = col.sacar(480)                                 # quedaban 480
    assert np.all(out == 1)
    out, vacio = col.sacar(480)
    assert vacio and not np.any(out) and col.subcorridas == 1


def test_colchon_tira_lo_que_sobra_si_un_reloj_va_mas_rapido():
    reloj = Reloj()
    col = Colchon(48000, 2, objetivo_ms=30, margen_ms=20, segundos_exceso=0.5, reloj=reloj)
    col.poner(np.zeros((48 * 80, 2), np.float32))               # 80 ms: sobran 50
    for _ in range(60):                                         # 0,6 s: entra lo mismo que sale
        col.sacar(480)
        col.poner(np.zeros((480, 2), np.float32))
    assert col.recortes == 1
    assert col.disponibles <= 48 * 30 + 480


def test_colchon_nunca_acumula_de_mas():
    col = Colchon(48000, 1, objetivo_ms=30, maximo_ms=300, reloj=Reloj())
    col.poner(np.zeros((48 * 400, 1), np.float32))
    assert col.disponibles == 48 * 30 and col.recortes == 1
