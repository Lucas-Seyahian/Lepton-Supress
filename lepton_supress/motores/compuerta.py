"""Compuerta por nivel para apagar las voces de fondo (compañeros de oficina).

Idea: con el micrófono cerca de la boca, la voz del usuario llega bastante más fuerte que la de
un compañero a unos metros. Entonces, DESPUÉS del motor de ruido, se deja pasar solo lo que
llega con un volumen parecido al de la voz del usuario y se baja todo lo demás.

- El "nivel típico" de la voz del usuario sale de una calibración manual (unos segundos
  hablando normal), con `medir_nivel_voz()`. No se recalibra sola.
- Umbral = nivel típico - sensibilidad_db (3 dB de fábrica).
- Anticipo de 20 ms: el audio se atrasa 2 cuadros para poder abrir ANTES de que llegue el
  comienzo de la palabra (así no se come la primera sílaba). Cuesta 20 ms de latencia.
- Mantener 200 ms: después del último cuadro fuerte la compuerta sigue abierta 200 ms
  (no corta los finales de palabra ni las pausas cortas).
- Cerrar en 60 ms: al cerrar, el volumen baja de a poco (sin chasquido).
- Al cerrar baja 30 dB (no es silencio total: queda un fondo muy bajo, suena más natural).
- Histéresis de 3 dB: una vez abierta, recién cierra si el nivel cae 3 dB por debajo del
  umbral (evita que "tartamudee" cuando la voz anda justo en el límite). Igual que el
  prototipo medido.
"""
from collections import deque

import numpy as np

from ..contrato import FRAME, SAMPLE_RATE

ANTICIPO_MS = 20
MANTENER_MS = 200
CERRAR_MS = 60
PISO_DB = -30.0
HISTERESIS_DB = 3.0

# Para la calibración
_MARGEN_VOZ_DB = 30.0        # cuadros a menos de 30 dB del más fuerte cuentan como voz
_MIN_CUADROS_VOZ = 100       # hace falta al menos 1 segundo de voz
_MIN_NIVEL_MAXIMO_DBFS = -60.0   # si lo más fuerte no llega a esto, no hubo voz


def nivel_db(cuadro):
    """Nivel de un cuadro en dBFS (potencia media; 0 dB = onda cuadrada a fondo de escala)."""
    x = cuadro.astype(np.float64)
    return 10.0 * np.log10(float(np.dot(x, x)) / len(x) + 1e-12)


class CompuertaNivel:
    """Compuerta por nivel con anticipo, mantener, cierre suave e histéresis."""

    sample_rate = SAMPLE_RATE
    frame = FRAME

    def __init__(self, umbral_db, anticipo_ms=ANTICIPO_MS, mantener_ms=MANTENER_MS,
                 cerrar_ms=CERRAR_MS, piso_db=PISO_DB, histeresis_db=HISTERESIS_DB):
        cuadro_ms = 1000.0 * self.frame / self.sample_rate   # 10 ms
        self.umbral_db = float(umbral_db)
        self.umbral_cierre_db = self.umbral_db - float(histeresis_db)
        self.anticipo = int(round(anticipo_ms / cuadro_ms))       # 2 cuadros
        self.mantener = int(round(mantener_ms / cuadro_ms))       # 20 cuadros
        self.cerrar = max(int(round(cerrar_ms / cuadro_ms)), 1)   # 6 cuadros
        self.piso = 10.0 ** (piso_db / 20.0)
        self.latencia_ms = cuadro_ms * self.anticipo
        self.reiniciar()

    def reiniciar(self):
        """Vuelve al estado inicial: cerrada, sin audio guardado."""
        self._ganancia = self.piso          # arranca cerrada
        self._detecta = False               # lo que dice el detector del último cuadro que entró
        self._resto_mantener = 0
        self._cola = deque(np.zeros(self.frame, np.float32) for _ in range(self.anticipo))
        self._decisiones = deque([False] * self.anticipo)
        self.abierta = False                # estado aplicado al cuadro que SALE

    def _decidir(self, cuadro):
        """¿El cuadro que acaba de entrar es voz del usuario (o está dentro del mantener)?"""
        n = nivel_db(cuadro)
        if n >= self.umbral_db or (self._detecta and n >= self.umbral_cierre_db):
            self._detecta = True
            self._resto_mantener = self.mantener
        elif self._resto_mantener > 0:
            self._resto_mantener -= 1
        else:
            self._detecta = False
        return self._detecta

    def procesar(self, cuadro):
        abrir_ahora = self._decidir(cuadro)
        # Sale el cuadro de hace `anticipo` cuadros; se abre si en esos cuadros, o en alguno de
        # los que ya entraron después, el detector dijo "voz".
        self._cola.append(np.asarray(cuadro, dtype=np.float32))
        self._decisiones.append(abrir_ahora)
        viejo = self._cola.popleft()
        abrir = any(self._decisiones)
        self._decisiones.popleft()
        self.abierta = abrir

        # Rampa de ganancia dentro del cuadro: abre en 1 cuadro, cierra en `cerrar` cuadros.
        if abrir:
            nueva = 1.0
        else:
            nueva = max(self.piso, self._ganancia - (1.0 - self.piso) / self.cerrar)
        if nueva == self._ganancia:
            salida = viejo * np.float32(nueva)
        else:
            rampa = np.linspace(self._ganancia, nueva, self.frame, endpoint=False, dtype=np.float32)
            salida = viejo * rampa
        self._ganancia = nueva
        return salida.astype(np.float32, copy=False)


def medir_nivel_voz(audio):
    """Nivel típico de la voz del usuario en dBFS, o None si no hay voz suficiente.

    `audio`: grabación de calibración, float32 mono a 48 kHz, YA pasada por el motor de ruido.
    Cuenta como voz cada cuadro de 10 ms que está a menos de 30 dB del cuadro más fuerte, y
    devuelve la mediana de esos cuadros (la misma cuenta que el prototipo medido).
    Devuelve None si: hay menos de 1 segundo de voz, o lo más fuerte no llega a -60 dBFS.
    """
    x = np.asarray(audio, dtype=np.float32).reshape(-1)
    n_cuadros = len(x) // FRAME
    if n_cuadros < _MIN_CUADROS_VOZ:
        return None
    cuadros = x[: n_cuadros * FRAME].astype(np.float64).reshape(n_cuadros, FRAME)
    niveles = 10.0 * np.log10(np.mean(cuadros ** 2, axis=1) + 1e-12)
    maximo = float(niveles.max())
    if maximo < _MIN_NIVEL_MAXIMO_DBFS:
        return None
    voz = niveles[niveles > maximo - _MARGEN_VOZ_DB]
    if len(voz) < _MIN_CUADROS_VOZ:
        return None
    return float(np.median(voz))
