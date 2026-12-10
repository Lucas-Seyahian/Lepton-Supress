"""Pruebas de los motores y la cadena de limpieza de Lepton Supress.

Correr desde C:\\CoWork\\LeptonSupress con:
    .venv\\Scripts\\python.exe -m pytest pruebas\\motores -q

Usan solo audio generado acá o leído de archivos (nunca el micrófono ni los parlantes).
"""
import os
import subprocess
import sys

import numpy as np
import pytest

RAIZ = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if RAIZ not in sys.path:
    sys.path.insert(0, RAIZ)

from lepton_supress import contrato as C  # noqa: E402
from lepton_supress.motores import crear_cadena, medir_nivel_voz  # noqa: E402
from lepton_supress.motores.cadena import armar_cadena  # noqa: E402
from lepton_supress.motores.compuerta import CompuertaNivel, nivel_db  # noqa: E402

SR, F = C.SAMPLE_RATE, C.FRAME
VOZ_BANCO = r"C:\CoWork\VozLimpia\pruebas\banco\material\voz\voz1.wav"

# Todas las combinaciones que puede pedir la app
COMBINACIONES = [
    (C.MODO_APAGADO, C.MOTOR_CALIDAD, None),
    (C.MODO_APAGADO, C.MOTOR_LIVIANO, None),
    (C.MODO_RUIDO, C.MOTOR_CALIDAD, None),
    (C.MODO_RUIDO, C.MOTOR_LIVIANO, None),
    (C.MODO_RUIDO_Y_VOCES, C.MOTOR_CALIDAD, -30.0),
    (C.MODO_RUIDO_Y_VOCES, C.MOTOR_LIVIANO, -30.0),
    (C.MODO_RUIDO_Y_VOCES, C.MOTOR_CALIDAD, None),   # sin calibrar -> como MODO_RUIDO
]
_cache = {}


def cadena(modo, motor, nivel=None, **kw):
    """Crea (una sola vez por combinación) la cadena; cargar DeepFilterNet tarda unos segundos."""
    clave = (modo, motor, nivel, tuple(sorted(kw.items())))
    if clave not in _cache:
        _cache[clave] = armar_cadena(modo, motor, nivel, **kw) if kw else crear_cadena(modo, motor, nivel)
    c = _cache[clave]
    c.reiniciar()
    return c


def voz_de_prueba(segundos=3.0):
    """Voz real del banco si está, o una señal tipo voz (tono con armónicos que va y viene)."""
    if os.path.exists(VOZ_BANCO):
        import soundfile as sf
        x, sr = sf.read(VOZ_BANCO, dtype="float32")
        assert sr == SR
        return x[: int(segundos * SR)]
    t = np.arange(int(segundos * SR)) / SR
    x = sum(np.sin(2 * np.pi * 150 * k * t) / k for k in range(1, 15))
    return (0.05 * x * (np.sin(2 * np.pi * 2 * t) > 0)).astype(np.float32)


def pasar(c, x):
    n = len(x) // F
    return np.concatenate([c.procesar(np.ascontiguousarray(x[i * F:(i + 1) * F])) for i in range(n)])


def retardo_medido(entrada, salida):
    """Retardo (en muestras) de la salida respecto de la entrada, por correlación cruzada."""
    from scipy import signal
    c = signal.correlate(salida, entrada, mode="full", method="fft")
    lags = signal.correlation_lags(len(salida), len(entrada), mode="full")
    ok = (lags >= 0) & (lags <= SR // 5)
    return int(lags[ok][np.argmax(np.abs(c[ok]))])


# --------------------------------------------------------------------------------- contrato
def test_importar_es_liviano():
    """Importar lepton_supress.motores no carga torch ni el modelo (se prueba en un proceso nuevo)."""
    codigo = ("import sys; import lepton_supress.motores as m; "
              "print(int('torch' in sys.modules), int('df' in sys.modules), int(hasattr(m, 'crear_cadena')))")
    r = subprocess.run([sys.executable, "-c", codigo], cwd=RAIZ, capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    assert r.stdout.strip() == "0 0 1"


def test_no_sale_mensaje_de_git():
    """Crear la cadena con DeepFilterNet no imprime 'fatal: not a git repository'."""
    codigo = ("from lepton_supress.motores import crear_cadena; "
              "c = crear_cadena('ruido', 'calidad'); print('ok')")
    r = subprocess.run([sys.executable, "-c", codigo], cwd=RAIZ, capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    assert "fatal" not in (r.stdout + r.stderr).lower()
    assert "git" not in r.stderr.lower()


_HIJO_SIN_CONSOLA = r'''
import json, sys, traceback
salida = {"stdout_era_none": sys.stdout is None, "stderr_era_none": sys.stderr is None}
# Según cómo se lance, pythonw puede heredar algún destino; se fuerza el caso real de la app.
sys.stdout = None
sys.stderr = None
try:
    sys.path.insert(0, RAIZ)
    import numpy as np
    from lepton_supress.motores import crear_cadena
    c = crear_cadena("ruido", MOTOR)
    rng = np.random.default_rng(5)
    t = np.arange(3 * 48000) / 48000
    voz = 0.1 * np.sin(2 * np.pi * 220 * t) * (np.sin(2 * np.pi * 1.5 * t) > 0)
    x = (voz + 0.05 * rng.standard_normal(len(t))).astype(np.float32)
    y = np.concatenate([c.procesar(x[i * 480:(i + 1) * 480]) for i in range(len(x) // 480)])
    ruido = 0.05 * rng.standard_normal(2 * 48000).astype(np.float32)
    c.reiniciar()
    yr = np.concatenate([c.procesar(ruido[i * 480:(i + 1) * 480]) for i in range(len(ruido) // 480)])
    salida.update(ok=True, cadena=c.nombre, diferencia_max=float(np.max(np.abs(y - x[:len(y)]))),
                  baja_ruido_db=float(10 * np.log10(np.mean(ruido[48000:] ** 2) / (np.mean(yr[48000:] ** 2) + 1e-20))))
except Exception:
    salida.update(ok=False, error=traceback.format_exc())
with open(SALIDA, "w", encoding="utf-8") as f:
    json.dump(salida, f)
'''


@pytest.mark.parametrize("motor", C.MOTORES)
def test_funciona_sin_consola(motor, tmp_path):
    """Con pythonw.exe (la app sin consola) sys.stdout/stderr son None: la cadena igual tiene que
    armarse y limpiar de verdad (el ruido solo tiene que bajar mucho)."""
    pythonw = os.path.join(os.path.dirname(sys.executable), "pythonw.exe")
    if not os.path.exists(pythonw):
        pytest.skip("no hay pythonw.exe en este entorno")
    archivo = tmp_path / "resultado.json"
    script = tmp_path / "hijo.py"
    script.write_text(f"RAIZ = {RAIZ!r}\nMOTOR = {motor!r}\nSALIDA = {str(archivo)!r}\n" + _HIJO_SIN_CONSOLA,
                      encoding="utf-8")
    r = subprocess.run([pythonw, str(script)], cwd=RAIZ, timeout=300)
    assert r.returncode == 0
    import json
    res = json.loads(archivo.read_text(encoding="utf-8"))
    assert res["ok"], res.get("error")
    assert res["diferencia_max"] > 0.01          # la salida no es la entrada
    assert res["baja_ruido_db"] > 10.0, res      # y el ruido baja de verdad


@pytest.mark.parametrize("modo,motor,nivel", COMBINACIONES)
def test_formas_tipos_rango(modo, motor, nivel):
    c = cadena(modo, motor, nivel)
    assert c.sample_rate == SR and c.frame == F
    assert isinstance(c.latencia_ms, float)
    assert hasattr(c, "compuerta_abierta")
    rng = np.random.default_rng(1)
    for amp in (0.0, 0.01, 0.5, 1.0):
        for _ in range(20):
            x = np.clip(amp * rng.standard_normal(F), -1, 1).astype(np.float32)
            y = c.procesar(x)
            assert isinstance(y, np.ndarray) and y.shape == (F,) and y.dtype == np.float32
            assert np.all(np.isfinite(y)) and np.all(np.abs(y) <= 1.0)


@pytest.mark.parametrize("modo,motor,nivel", COMBINACIONES)
def test_cuadro_mal_formado_da_error(modo, motor, nivel):
    c = cadena(modo, motor, nivel)
    with pytest.raises(ValueError):
        c.procesar(np.zeros(F + 1, np.float32))
    with pytest.raises(ValueError):
        c.procesar(np.zeros((F, 2), np.float32))


def test_compuerta_abierta_segun_modo():
    assert cadena(C.MODO_APAGADO, C.MOTOR_CALIDAD).compuerta_abierta is None
    assert cadena(C.MODO_RUIDO, C.MOTOR_CALIDAD).compuerta_abierta is None
    assert cadena(C.MODO_RUIDO, C.MOTOR_LIVIANO).compuerta_abierta is None
    assert cadena(C.MODO_RUIDO_Y_VOCES, C.MOTOR_CALIDAD, None).compuerta_abierta is None
    for motor in C.MOTORES:
        c = cadena(C.MODO_RUIDO_Y_VOCES, motor, -30.0)
        assert c.compuerta_abierta is False   # arranca cerrada
        c.procesar(np.zeros(F, np.float32))
        assert isinstance(c.compuerta_abierta, bool)


def test_voces_sin_calibrar_es_igual_a_ruido():
    x = voz_de_prueba(1.0)
    a = pasar(cadena(C.MODO_RUIDO_Y_VOCES, C.MOTOR_LIVIANO, None), x)
    b = pasar(cadena(C.MODO_RUIDO, C.MOTOR_LIVIANO), x)
    np.testing.assert_array_equal(a, b)


def test_opciones_invalidas():
    with pytest.raises(ValueError):
        crear_cadena("cualquiera", C.MOTOR_CALIDAD)
    with pytest.raises(ValueError):
        crear_cadena(C.MODO_RUIDO, "turbo")


# --------------------------------------------------------------------------------- reiniciar
@pytest.mark.parametrize("modo,motor,nivel", COMBINACIONES)
def test_reiniciar_deja_todo_como_al_inicio(modo, motor, nivel):
    c = cadena(modo, motor, nivel)
    x = voz_de_prueba(1.5)
    x = x + 0.02 * np.random.default_rng(2).standard_normal(len(x)).astype(np.float32)
    x = np.clip(x, -1, 1).astype(np.float32)
    primera = pasar(c, x)
    estado_compuerta = c.compuerta_abierta
    # ensuciar la memoria con otro audio y reiniciar
    pasar(c, np.clip(0.3 * np.random.default_rng(3).standard_normal(SR), -1, 1).astype(np.float32))
    c.reiniciar()
    segunda = pasar(c, x)
    np.testing.assert_allclose(segunda, primera, rtol=0, atol=1e-6)
    assert c.compuerta_abierta == estado_compuerta


# --------------------------------------------------------------------------------- apagado
@pytest.mark.parametrize("motor", C.MOTORES)
def test_apagado_no_altera_el_audio(motor):
    c = crear_cadena(C.MODO_APAGADO, motor)
    assert c.latencia_ms == 0.0
    rng = np.random.default_rng(4)
    for _ in range(50):
        x = np.clip(0.5 * rng.standard_normal(F), -1, 1).astype(np.float32)
        y = c.procesar(x)
        assert y.dtype == np.float32
        np.testing.assert_array_equal(y, x)   # bit a bit igual
        assert y is not x                     # y es una copia: tocarla no cambia la entrada


# --------------------------------------------------------------------------------- latencia
CADENAS_LATENCIA = [
    # (modo, motor, nivel, opciones extra, latencia esperada)
    (C.MODO_RUIDO, C.MOTOR_CALIDAD, None, {}, 30.0),
    (C.MODO_RUIDO, C.MOTOR_LIVIANO, None, {}, 20.0),
    (C.MODO_RUIDO_Y_VOCES, C.MOTOR_CALIDAD, -200.0, {}, 50.0),   # compuerta siempre abierta
    (C.MODO_RUIDO_Y_VOCES, C.MOTOR_LIVIANO, -200.0, {}, 40.0),
]


def test_composicion_de_las_cadenas_de_fabrica():
    """calidad = pasa-altos 60 Hz orden 2 + DeepFilterNet [+ compuerta]; liviano = RNNoise [+ compuerta]."""
    from lepton_supress.motores.compuerta import CompuertaNivel
    from lepton_supress.motores.deepfilter import MotorDeepFilter
    from lepton_supress.motores.pasa_altos import PasaAltos
    from lepton_supress.motores.rnnoise import MotorRNNoise
    tipos = lambda c: [type(e) for e in c.etapas]  # noqa: E731
    cal = cadena(C.MODO_RUIDO, C.MOTOR_CALIDAD)
    assert tipos(cal) == [PasaAltos, MotorDeepFilter]
    assert cal.etapas[0].corte_hz == 60.0 and cal.etapas[0].orden == 2
    assert tipos(cadena(C.MODO_RUIDO_Y_VOCES, C.MOTOR_CALIDAD, -30.0)) == [PasaAltos, MotorDeepFilter, CompuertaNivel]
    assert tipos(cadena(C.MODO_RUIDO, C.MOTOR_LIVIANO)) == [MotorRNNoise]
    assert tipos(cadena(C.MODO_RUIDO_Y_VOCES, C.MOTOR_LIVIANO, -30.0)) == [MotorRNNoise, CompuertaNivel]


@pytest.mark.parametrize("modo,motor,nivel,kw,esperada", CADENAS_LATENCIA)
def test_latencia_medida_igual_a_declarada(modo, motor, nivel, kw, esperada):
    c = cadena(modo, motor, nivel, **kw)
    if esperada is not None:
        assert c.latencia_ms == esperada
    x = voz_de_prueba(3.0)
    y = pasar(c, x)
    medido_ms = 1000.0 * retardo_medido(x[: len(y)], y) / SR
    assert abs(medido_ms - c.latencia_ms) <= 0.5, f"medido {medido_ms} ms, declarado {c.latencia_ms} ms"


def test_pasa_altos_no_agrega_retardo():
    from lepton_supress.motores.pasa_altos import PasaAltos
    pa = PasaAltos()
    x = voz_de_prueba(3.0)
    y = pasar(pa, x)
    assert retardo_medido(x[: len(y)], y) == 0


# --------------------------------------------------------------------------------- compuerta
def tono(nivel_dbfs, cuadros, f=300.0):
    """Tono con potencia media `nivel_dbfs` (misma cuenta que nivel_db)."""
    t = np.arange(cuadros * F) / SR
    amp = np.sqrt(2 * 10 ** (nivel_dbfs / 10))
    return (amp * np.sin(2 * np.pi * f * t)).astype(np.float32)


def correr_compuerta(comp, x):
    salida, abierta = [], []
    for i in range(len(x) // F):
        salida.append(comp.procesar(x[i * F:(i + 1) * F]))
        abierta.append(comp.abierta)
    return np.stack(salida), np.array(abierta)


def test_nivel_db_del_tono():
    assert abs(nivel_db(tono(-25.0, 1)) - (-25.0)) < 0.1


def test_compuerta_abre_con_voz_al_nivel_calibrado():
    nivel = -25.0
    comp = CompuertaNivel(nivel - 3.0)
    x = np.concatenate([np.zeros(10 * F, np.float32), tono(nivel, 50)])
    y, abierta = correr_compuerta(comp, x)
    assert abierta[-30:].all()
    # con la compuerta abierta la ganancia es 1: sale igual que entró (2 cuadros después)
    np.testing.assert_allclose(y[-10:].ravel(), x[-12 * F:-2 * F], atol=1e-6)


def test_compuerta_cierra_con_voz_12db_mas_baja():
    nivel = -25.0
    comp = CompuertaNivel(nivel - 3.0)
    x = tono(nivel - 12.0, 100)
    y, abierta = correr_compuerta(comp, x)
    assert not abierta.any()
    # baja 30 dB respecto de la entrada
    ganancia_db = nivel_db(y[-20:].ravel()) - nivel_db(x[-20 * F:])
    assert abs(ganancia_db - (-30.0)) < 0.5


def test_compuerta_cierra_al_bajar_la_voz_despues_de_mantener():
    nivel = -25.0
    comp = CompuertaNivel(nivel - 3.0)
    x = np.concatenate([tono(nivel, 50), tono(nivel - 12.0, 100)])
    y, abierta = correr_compuerta(comp, x)
    assert not abierta[-50:].any()
    assert abs(nivel_db(y[-20:].ravel()) - nivel_db(x[-20 * F:]) - (-30.0)) < 0.5


def test_compuerta_respeta_anticipo():
    """Abre 20 ms (2 cuadros) ANTES de que llegue el comienzo de la voz a la salida."""
    nivel = -25.0
    comp = CompuertaNivel(nivel - 3.0)
    assert comp.latencia_ms == 20.0
    inicio = 30                                  # la voz entra en el cuadro 30
    x = np.concatenate([np.zeros(inicio * F, np.float32), tono(nivel, 30)])
    y, abierta = correr_compuerta(comp, x)
    # la salida está atrasada 2 cuadros: la voz SALE en el cuadro 32
    primero_abierto = int(np.argmax(abierta))
    assert primero_abierto == inicio            # abre cuando la voz recién entra...
    salida_voz = int(np.argmax(np.abs(y).max(axis=1) > 0))
    assert salida_voz == inicio + 2             # ...y la voz sale 2 cuadros después
    # el primer cuadro de voz que sale ya va con ganancia completa (no se come el comienzo)
    np.testing.assert_allclose(y[inicio + 2], x[inicio * F:(inicio + 1) * F], atol=1e-6)


def test_compuerta_respeta_mantener():
    """Después del último cuadro fuerte sigue abierta 200 ms y recién ahí empieza a cerrar (60 ms)."""
    nivel = -25.0
    comp = CompuertaNivel(nivel - 3.0)
    fin = 40                                     # voz fuerte en los cuadros 0..39, después silencio
    x = np.concatenate([tono(nivel, fin), np.zeros(60 * F, np.float32)])
    y, abierta = correr_compuerta(comp, x)
    # decisión del cuadro de entrada k: abierta hasta k = fin-1 + 20 (mantener);
    # el cuadro que sale en el paso k es la entrada k-2, y se abre si alguna de las entradas
    # k-2..k dijo "voz" -> abierta en la salida hasta el paso fin-1+20+2
    ultimo = fin - 1 + 20 + 2
    assert abierta[:ultimo + 1][2:].all()
    assert not abierta[ultimo + 1:].any()
    # luego baja de a poco: 6 cuadros (60 ms) hasta el piso de -30 dB
    comp2 = CompuertaNivel(nivel - 3.0)
    x2 = np.concatenate([tono(nivel, fin), tono(nivel - 12.0, 60)])   # ahora sigue entrando audio bajo
    y2, _ = correr_compuerta(comp2, x2)
    entrada_salida = np.concatenate([np.zeros(2 * F, np.float32), x2])[: len(x2)].reshape(-1, F)
    g = [np.max(np.abs(y2[k])) / max(np.max(np.abs(entrada_salida[k])), 1e-9) for k in range(len(y2))]
    assert abs(g[ultimo] - 1.0) < 1e-3                       # último cuadro abierto: ganancia 1
    assert 0.1 < g[ultimo + 1] <= 1.0                         # empieza a bajar
    assert abs(20 * np.log10(g[ultimo + 7]) - (-30.0)) < 0.5  # a los 60 ms ya está en -30 dB


def test_compuerta_reiniciar():
    comp = CompuertaNivel(-28.0)
    x = tono(-25.0, 40)
    a, ab_a = correr_compuerta(comp, x)
    comp.reiniciar()
    b, ab_b = correr_compuerta(comp, x)
    np.testing.assert_array_equal(a, b)
    np.testing.assert_array_equal(ab_a, ab_b)


# --------------------------------------------------------------------------------- calibración
def test_medir_nivel_voz():
    # tono de -25 dBFS con pausas: el nivel típico es -25
    x = np.concatenate([tono(-25.0, 100), np.zeros(50 * F, np.float32), tono(-25.0, 100)])
    assert abs(medir_nivel_voz(x) - (-25.0)) < 0.2
    # silencio o casi nada: no hay voz
    assert medir_nivel_voz(np.zeros(5 * SR, np.float32)) is None
    assert medir_nivel_voz(tono(-80.0, 300)) is None
    # muy corto (menos de 1 s)
    assert medir_nivel_voz(tono(-25.0, 50)) is None


def test_calibrar_y_cadena_con_voz_real():
    """Con la voz del banco: calibrar con la cadena de ruido y verificar que la compuerta abre
    con esa voz y cierra con la misma voz 12 dB más baja."""
    if not os.path.exists(VOZ_BANCO):
        pytest.skip("no está el banco de pruebas")
    x = voz_de_prueba(10.0)
    limpio = pasar(cadena(C.MODO_RUIDO, C.MOTOR_LIVIANO), x)
    nivel = medir_nivel_voz(limpio)
    assert nivel is not None and -60 < nivel < 0
    c = cadena(C.MODO_RUIDO_Y_VOCES, C.MOTOR_LIVIANO, nivel)
    y = pasar(c, x)
    perdida = nivel_db(y) - nivel_db(x)
    assert perdida > -1.5, f"la voz calibrada perdió {perdida:.1f} dB"
    c.reiniciar()
    baja = (x * 10 ** (-12 / 20)).astype(np.float32)
    y2 = pasar(c, baja)
    assert nivel_db(y2) - nivel_db(baja) < -15, "la voz 12 dB más baja debería quedar muy atenuada"
