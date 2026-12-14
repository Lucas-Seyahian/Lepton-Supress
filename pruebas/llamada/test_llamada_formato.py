"""Conversión de formatos: canales, frecuencias, enteros/float y cuadros de 10 ms."""

import numpy as np
import pytest

from falsos_llamada import a_formato, tono
from lepton_supress.llamada.formato import (ConversorEntrada, ConversorSalida, Remuestreador,
                                            a_mono, bytes_a_float, describir_formato)


def _frecuencia_dominante(x, fs):
    espectro = np.abs(np.fft.rfft(x * np.hanning(len(x))))
    return np.fft.rfftfreq(len(x), 1 / fs)[int(np.argmax(espectro))]


@pytest.mark.parametrize("muestra", ["float32", "int16", "int32"])
def test_bytes_a_float_formatos(muestra):
    senal = np.array([[0.5, -0.25], [0.0, 0.75], [-0.5, 0.125]], np.float32)
    crudo = a_formato(senal, muestra).tobytes()
    salida = bytes_a_float(crudo, muestra, 2)
    assert salida.dtype == np.float32 and salida.shape == (3, 2)
    assert np.allclose(salida, senal, atol=1e-4)


def test_bytes_a_float_int24():
    valores = [0, 1 << 22, -(1 << 22), (1 << 23) - 1, -(1 << 23)]
    crudo = b"".join(int(v).to_bytes(3, "little", signed=True) for v in valores)
    salida = bytes_a_float(crudo, "int24", 1)[:, 0]
    assert np.allclose(salida, [0.0, 0.5, -0.5, 1 - 2 ** -23, -1.0])


def test_bytes_a_float_descarta_sobrante_y_rechaza_formatos_raros():
    crudo = np.zeros(5, np.float32).tobytes() + b"\x01\x02"     # 5 muestras + basura, 2 canales
    assert bytes_a_float(crudo, "float32", 2).shape == (2, 2)
    with pytest.raises(ValueError):
        bytes_a_float(crudo, "float64", 2)


def test_a_mono_promedia_canales():
    estereo = np.array([[1.0, 0.0], [0.5, 0.5]], np.float32)
    assert np.allclose(a_mono(estereo), [0.5, 0.5])
    assert np.allclose(a_mono(np.array([[0.3]], np.float32)), [0.3])


def test_entrada_48k_estereo_da_cuadros_de_480_exactos():
    conv = ConversorEntrada(48000, 2, "float32")
    senal = tono(440, 0.1, 48000, canales=2)
    cuadros = []
    # bloques de tamaño raro, como puede mandar Windows
    for i in range(0, len(senal), 333):
        cuadros += conv.agregar(senal[i:i + 333].tobytes())
    assert len(cuadros) == 10
    assert all(c.shape == (480,) and c.dtype == np.float32 for c in cuadros)
    unido = np.concatenate(cuadros)
    assert np.allclose(unido, senal[:4800, 0], atol=1e-6)     # sin cambio de frecuencia: idéntico
    assert conv.retraso_ms() == 0.0


@pytest.mark.parametrize("muestra", ["float32", "int16"])
def test_entrada_44100_estereo_pasa_a_48k(muestra):
    conv = ConversorEntrada(44100, 2, muestra)
    senal = tono(1000, 1.0, 44100, canales=2)
    cuadros = []
    for i in range(0, len(senal), 441):                       # bloques de 10 ms a 44,1 kHz
        cuadros += conv.agregar(a_formato(senal[i:i + 441], muestra).tobytes())
    assert 98 <= len(cuadros) <= 100                          # 1 s = 100 cuadros (menos lo retenido)
    assert all(c.shape == (480,) for c in cuadros)
    unido = np.concatenate(cuadros)[4800:]                    # sin el arranque
    assert abs(_frecuencia_dominante(unido, 48000) - 1000) < 5
    assert 0.25 < float(np.max(np.abs(unido))) < 0.35         # el nivel se mantiene
    assert 0.3 < conv.retraso_ms() < 1.0                      # casi sin retraso (~0,5 ms)


def test_salida_48k_duplica_en_los_dos_canales():
    conv = ConversorSalida(48000, 2)
    cuadro = tono(500, 0.01, 48000)[:, 0]
    out = conv.convertir(cuadro)
    assert out.shape == (480, 2) and out.dtype == np.float32
    assert np.array_equal(out[:, 0], out[:, 1])
    assert np.allclose(out[:, 0], cuadro)


def test_salida_a_44100_y_canales_de_mas_en_silencio():
    conv = ConversorSalida(44100, 6)
    senal = tono(1000, 1.0, 48000)[:, 0]
    partes = [conv.convertir(senal[i:i + 480]) for i in range(0, len(senal), 480)]
    out = np.concatenate(partes)
    assert out.shape[1] == 6
    assert 43000 < out.shape[0] <= 44100
    assert np.array_equal(out[:, 0], out[:, 1])
    assert not np.any(out[:, 2:])
    assert abs(_frecuencia_dominante(out[4410:, 0], 44100) - 1000) < 5


def test_salida_mono():
    out = ConversorSalida(48000, 1).convertir(np.full(480, 0.2, np.float32))
    assert out.shape == (480, 1)


def test_describir_formato():
    assert describir_formato(48000, 2, "float32") == "48000 Hz, 2 canales, float32"
    assert describir_formato(None, None, None) == "-"


def _rms_db(x, referencia=0.3):
    return 20 * np.log10(np.sqrt(np.mean(np.square(x))) / (referencia / np.sqrt(2)) + 1e-12)


@pytest.mark.parametrize("desde,hasta", [(44100, 48000), (48000, 44100), (96000, 48000),
                                         (48000, 96000), (16000, 48000), (32000, 48000)])
def test_remuestreador_de_a_pedazos_igual_que_de_una_vez_y_fiel(desde, hasta):
    """Sin cortes entre bloques (de tamaños raros) y la señal sale igual, corrida el retraso."""
    x = tono(1000, 0.5, desde)[:, 0]
    r = Remuestreador(desde, hasta)
    tam = [1, 7, 441, 333, 2000, 13]
    partes, i, j = [], 0, 0
    while i < len(x):
        partes.append(r.resample_chunk(x[i:i + tam[j % len(tam)]]))
        i += tam[j % len(tam)]
        j += 1
    y = np.concatenate(partes)
    y_una = Remuestreador(desde, hasta).resample_chunk(x)
    assert y.dtype == np.float32 and len(y) == len(y_una)
    assert np.allclose(y, y_una, atol=1e-6)
    assert abs(len(y) - len(x) * hasta / desde) <= 2
    n = np.arange(len(y))
    ideal = 0.3 * np.sin(2 * np.pi * 1000 * (n - r.delay()) / hasta)
    assert np.max(np.abs(y[hasta // 20:] - ideal[hasta // 20:])) < 1e-3


def test_remuestreador_frena_lo_que_se_doblaria_al_bajar():
    """De 48 a 44,1 kHz: la voz pasa igual y lo de arriba de 22 kHz no vuelve "doblado"."""
    for f, minimo, maximo in [(1000, -0.1, 0.1), (15000, -0.1, 0.1), (23000, -200, -60), (26000, -200, -60)]:
        r = Remuestreador(48000, 44100)
        x = tono(f, 0.5, 48000)[:, 0]
        y = np.concatenate([r.resample_chunk(x[i:i + 480]) for i in range(0, len(x), 480)])[4410:]
        assert minimo < _rms_db(y) < maximo, f


def test_remuestreador_retraso_y_cambio_vacio():
    r = Remuestreador(44100, 48000)
    assert 0.3 < 1000 * r.delay() / 48000 < 1.0
    assert r.resample_chunk(np.zeros(0, np.float32)).size == 0
    with pytest.raises(ValueError):
        Remuestreador(0, 48000)
