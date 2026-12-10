"""
Motor "liviano" de Lepton Supress: RNNoise.

Procesa de a un cuadro de 10 ms (480 muestras a 48 kHz), igual que llega del micrófono.

Detalles:
- Usamos directamente la librería nativa rnnoise.dll que trae el paquete pyrnnoise
  (funciones de C rnnoise_create / rnnoise_process_frame / rnnoise_destroy).
  No usamos la clase de Python del paquete porque convierte a int16 sin recortar
  (si la salida se pasa de rango "da la vuelta" y se escucha un chasquido).
- Cargamos la DLL nosotros mismos (sin ejecutar `import pyrnnoise`), porque ese import
  arrastra otras librerías y tarda casi 1 segundo sin necesidad.
"""

import ctypes
import importlib.util
import os
import platform

import numpy as np

from ..contrato import FRAME, SAMPLE_RATE

# RNNoise trabaja con números float pero en la escala de int16 (-32768..32767).
_ESCALA = 32768.0
_TAMANIO_CUADRO_NATIVO = 480   # RNNoise está compilado para cuadros de 10 ms a 48 kHz

_lib = None   # la DLL se carga una sola vez, la primera vez que se crea un motor


def _cargar_libreria():
    """Busca rnnoise.dll dentro del paquete pyrnnoise instalado y la carga."""
    global _lib
    if _lib is not None:
        return _lib
    spec = importlib.util.find_spec("pyrnnoise")
    if spec is None or not spec.submodule_search_locations:
        raise RuntimeError("No está instalado el paquete pyrnnoise (trae la librería de RNNoise).")
    carpeta = list(spec.submodule_search_locations)[0]
    nombres = {"Windows": "rnnoise.dll", "Darwin": "librnnoise.dylib", "Linux": "librnnoise.so"}
    ruta = os.path.join(carpeta, nombres.get(platform.system(), "rnnoise.dll"))
    if not os.path.exists(ruta):
        raise RuntimeError(f"No se encontró la librería de RNNoise en {ruta}.")
    lib = ctypes.CDLL(ruta)
    lib.rnnoise_create.argtypes = [ctypes.c_void_p]
    lib.rnnoise_create.restype = ctypes.c_void_p
    lib.rnnoise_destroy.argtypes = [ctypes.c_void_p]
    lib.rnnoise_destroy.restype = None
    lib.rnnoise_process_frame.argtypes = [
        ctypes.c_void_p, ctypes.POINTER(ctypes.c_float), ctypes.POINTER(ctypes.c_float)]
    lib.rnnoise_process_frame.restype = ctypes.c_float
    lib.rnnoise_get_frame_size.argtypes = []
    lib.rnnoise_get_frame_size.restype = ctypes.c_int
    if lib.rnnoise_get_frame_size() != _TAMANIO_CUADRO_NATIVO:
        raise RuntimeError("La librería RNNoise instalada no usa cuadros de 480 muestras.")
    _lib = lib
    return lib


class MotorRNNoise:
    """Saca ruido y música con RNNoise. Muy liviano (alrededor de 0,5 ms por cuadro)."""

    sample_rate = SAMPLE_RATE
    frame = FRAME
    # Retraso que agrega: la voz sale 960 muestras (20 ms) después de entrar.
    # Valor MEDIDO en las pruebas previas (correlación entre entrada y salida) y
    # verificado de nuevo en pruebas/motores. No incluye los 10 ms de juntar un cuadro.
    latencia_ms = 20.0

    def __init__(self):
        self._lib = _cargar_libreria()
        self._estado = None
        # Buffer fijo que se reutiliza en cada cuadro (no pide memoria cada 10 ms).
        self._buffer = np.zeros(self.frame, dtype=np.float32)
        self._ptr = self._buffer.ctypes.data_as(ctypes.POINTER(ctypes.c_float))
        self.prob_voz = 0.0   # probabilidad de voz del último cuadro (0 a 1), informativa
        self.reiniciar()

    def reiniciar(self):
        """Borra la memoria interna del motor (empieza de cero)."""
        self._liberar()
        self._estado = self._lib.rnnoise_create(None)
        if not self._estado:
            raise RuntimeError("No se pudo crear el estado de RNNoise.")
        self.prob_voz = 0.0

    def procesar(self, cuadro):
        """Recibe float32 (480,) en [-1, 1] y devuelve lo mismo, ya sin ruido."""
        # Pasamos a la escala de int16 dentro del buffer fijo.
        np.multiply(cuadro, _ESCALA, out=self._buffer, casting="unsafe")
        # Procesa "en el lugar": entrada y salida son el mismo buffer.
        self.prob_voz = self._lib.rnnoise_process_frame(self._estado, self._ptr, self._ptr)
        salida = self._buffer / np.float32(_ESCALA)
        np.clip(salida, -1.0, 1.0, out=salida)
        return salida

    def _liberar(self):
        if self._estado:
            self._lib.rnnoise_destroy(self._estado)
            self._estado = None

    def __del__(self):
        try:
            self._liberar()
        except Exception:
            pass
