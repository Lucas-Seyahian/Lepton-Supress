"""
La limpieza vista desde el servicio de audio.

`ProcesadorSeguro` envuelve la cadena de limpieza (la arma el paquete
`lepton_supress.motores`) y le agrega dos cosas:

  1) Intercambio en caliente: la cadena nueva se instala entre un cuadro y
     el siguiente, sin cortar el audio. Mientras no haya cadena (cargando),
     la voz pasa tal cual.
  2) Política de fallas (decisión del coordinador): si la cadena tira un
     error o devuelve algo mal formado (otra forma, NaN, infinito), se deja
     pasar la voz ORIGINAL de ese cuadro para que la llamada no quede muda,
     y se marca `pasando_sin_limpiar`. Si falla 100 cuadros seguidos (1 s),
     se deja de llamar a esa cadena hasta que se arme una nueva.
"""

from __future__ import annotations

import collections
import threading
import time
from typing import Any, Callable, Optional

import numpy as np

from lepton_supress.contrato import FRAME, SAMPLE_RATE

FALLOS_SEGUIDOS_PARA_ABANDONAR = 100     # 1 segundo de cuadros fallados
SEGUNDOS_AVISO_FALLA = 1.0               # cuánto dura el aviso después de un fallo suelto
CUADROS_PROMEDIO = 300                   # ms_por_cuadro = promedio de los últimos ~3 s


def fabrica_motores(modo, motor, nivel_voz_dbfs=None, sensibilidad_db=3.0):
    """Fábrica real: la cadena del paquete de motores (se importa recién acá)."""
    from lepton_supress.motores import crear_cadena
    return crear_cadena(modo, motor, nivel_voz_dbfs=nivel_voz_dbfs,
                        sensibilidad_db=sensibilidad_db)


def medir_nivel_motores(audio):
    from lepton_supress.motores import medir_nivel_voz
    return medir_nivel_voz(audio)


class CadenaSinLimpieza:
    """Cadena que no toca el audio (para el diagnóstico)."""
    sample_rate = SAMPLE_RATE
    frame = FRAME
    latencia_ms = 0.0
    compuerta_abierta = None

    def procesar(self, cuadro):
        return cuadro

    def reiniciar(self):
        pass


def fabrica_sin_limpieza(modo, motor, nivel_voz_dbfs=None, sensibilidad_db=3.0):
    return CadenaSinLimpieza()


def validar_cuadro(salida: Any) -> np.ndarray:
    """Devuelve el cuadro como float32 (480,) o tira ValueError si está mal formado."""
    arr = np.asarray(salida, dtype=np.float32)
    if arr.shape != (FRAME,):
        raise ValueError(f"la cadena devolvió forma {arr.shape}")
    if not np.all(np.isfinite(arr)):
        raise ValueError("la cadena devolvió valores no numéricos")
    return arr


class ProcesadorSeguro:
    def __init__(self):
        self._candado = threading.Lock()
        self._cadena = None             # la que se usa ahora (None = pasa tal cual)
        self._pendiente = None          # la que se instala en el próximo cuadro
        self._hay_pendiente = False
        self._reiniciar_pedido = False
        self.abandonada = False         # la cadena falló demasiado: ya no se llama
        self.fallos_total = 0
        self._fallos_seguidos = 0
        self._t_ultimo_fallo = None
        self.ultimo_error: Optional[str] = None
        self._tiempos = collections.deque(maxlen=CUADROS_PROMEDIO)

    # ---------------------------------------------- desde otros hilos
    def instalar(self, cadena) -> None:
        """Pide usar esta cadena a partir del próximo cuadro."""
        with self._candado:
            self._pendiente = cadena
            self._hay_pendiente = True

    def pedir_reinicio(self) -> None:
        """Borra la memoria de la cadena en el próximo cuadro (p. ej. al cambiar de micrófono)."""
        self._reiniciar_pedido = True

    @property
    def cadena(self):
        return self._cadena

    @property
    def pasando_sin_limpiar(self) -> bool:
        if self.abandonada:
            return True
        t = self._t_ultimo_fallo
        return t is not None and (time.monotonic() - t) < SEGUNDOS_AVISO_FALLA

    @property
    def ms_por_cuadro(self) -> float:
        t = list(self._tiempos)
        return float(np.mean(t)) * 1000.0 if t else 0.0

    @property
    def promedio_completo(self) -> bool:
        """True cuando ya hay ~3 s de cuadros medidos con la cadena actual."""
        return len(self._tiempos) >= CUADROS_PROMEDIO

    @property
    def latencia_ms(self) -> float:
        return _atributo_seguro(self._cadena, "latencia_ms", 0.0, float)

    @property
    def compuerta_abierta(self) -> Optional[bool]:
        v = _atributo_seguro(self._cadena, "compuerta_abierta", None, None)
        return None if v is None else bool(v)

    # ---------------------------------------------- en el hilo de proceso
    def procesar(self, cuadro: np.ndarray) -> np.ndarray:
        if self._hay_pendiente:
            with self._candado:
                self._cadena = self._pendiente
                self._pendiente = None
                self._hay_pendiente = False
                self.abandonada = False
                self._fallos_seguidos = 0
                self._t_ultimo_fallo = None
                self._tiempos.clear()
        cadena = self._cadena
        if cadena is None or self.abandonada:
            return cuadro
        if self._reiniciar_pedido:
            self._reiniciar_pedido = False
            try:
                cadena.reiniciar()
            except Exception:
                pass
        t0 = time.perf_counter()
        try:
            # Le damos una copia: si la cadena rompe el cuadro y después falla,
            # igual tenemos el original para dejarlo pasar.
            salida = validar_cuadro(cadena.procesar(cuadro.copy()))
        except Exception as e:  # noqa: BLE001 - cualquier falla de la cadena
            self.fallos_total += 1
            self._fallos_seguidos += 1
            self._t_ultimo_fallo = time.monotonic()
            self.ultimo_error = f"{type(e).__name__}: {e}"
            if self._fallos_seguidos >= FALLOS_SEGUIDOS_PARA_ABANDONAR:
                self.abandonada = True
            return cuadro
        self._tiempos.append(time.perf_counter() - t0)
        self._fallos_seguidos = 0
        return salida


def _atributo_seguro(obj, nombre, defecto, tipo: Optional[Callable]):
    if obj is None:
        return defecto
    try:
        v = getattr(obj, nombre, defecto)
        return tipo(v) if (tipo is not None and v is not None) else v
    except Exception:
        return defecto
