"""
Conversión de formatos de audio para limpiar lo que llega de la llamada.

Los dispositivos de Windows entregan (y piden) el audio en SU formato: puede
ser estéreo o con más canales, a 44,1 kHz o 48 kHz, en números con coma
(float32) o enteros (16, 24 o 32 bits). Los motores de Lepton Supress
trabajan siempre con 48 kHz, mono, float32, en cuadros de 480 muestras
(10 ms). Este archivo hace las dos conversiones:

  ConversorEntrada: lo que captura el loopback -> cuadros de 480 a 48 kHz mono.
  ConversorSalida:  cuadro de 480 a 48 kHz mono -> formato de los auriculares
                    (el mismo sonido en los dos primeros canales).

El cambio de frecuencia usa soxr (ya era parte del proyecto) en modo
"streaming" con calidad "LQ": medido en esta PC, agrega menos de 0,5 ms al
pasar de 44,1 a 48 kHz y unos 4,4 ms al volver (con "MQ" eran ~10 ms y con
"HQ" ~15 ms). Para voz alcanza de sobra. Si la frecuencia ya es 48 kHz no se
usa soxr y no agrega nada.
"""

from __future__ import annotations

from typing import List, Optional

import numpy as np

from lepton_supress.contrato import FRAME, SAMPLE_RATE

# Formatos de muestra que se aceptan (nombre -> bytes por muestra)
BYTES_POR_MUESTRA = {"float32": 4, "int16": 2, "int24": 3, "int32": 4}
CALIDAD_SOXR = "LQ"


def bytes_a_float(datos, muestra: str, canales: int) -> np.ndarray:
    """
    Convierte un bloque crudo (bytes o arreglo) a float32 de forma (n, canales)
    en [-1, 1]. `muestra`: "float32", "int16", "int24" o "int32".
    Si el bloque no tiene un número entero de muestras, se descarta el sobrante.
    """
    if canales < 1:
        raise ValueError("canales tiene que ser 1 o más")
    if muestra not in BYTES_POR_MUESTRA:
        raise ValueError(f"Formato de muestra desconocido: {muestra!r}")
    if isinstance(datos, np.ndarray):
        crudo = datos.tobytes() if muestra == "int24" else None
        if muestra != "int24":
            arr = np.ascontiguousarray(datos).reshape(-1)
            if muestra == "float32":
                plano = arr.astype(np.float32, copy=False)
            elif muestra == "int16":
                plano = arr.astype(np.float32) / 32768.0
            else:   # int32
                plano = arr.astype(np.float32) / 2147483648.0
            n = (plano.size // canales) * canales
            return np.ascontiguousarray(plano[:n], dtype=np.float32).reshape(-1, canales)
    else:
        crudo = bytes(datos)
    ancho = BYTES_POR_MUESTRA[muestra]
    n_muestras = len(crudo) // ancho
    n_muestras -= n_muestras % canales
    crudo = crudo[:n_muestras * ancho]
    if muestra == "float32":
        plano = np.frombuffer(crudo, dtype="<f4").astype(np.float32)
    elif muestra == "int16":
        plano = np.frombuffer(crudo, dtype="<i2").astype(np.float32) / 32768.0
    elif muestra == "int32":
        plano = np.frombuffer(crudo, dtype="<i4").astype(np.float32) / 2147483648.0
    else:   # int24: tres bytes por muestra, little-endian, con signo
        b = np.frombuffer(crudo, dtype=np.uint8).reshape(-1, 3).astype(np.int32)
        v = b[:, 0] | (b[:, 1] << 8) | (b[:, 2] << 16)
        v = np.where(v >= 1 << 23, v - (1 << 24), v)
        plano = v.astype(np.float32) / 8388608.0
    return plano.reshape(-1, canales)


def a_mono(bloque: np.ndarray) -> np.ndarray:
    """Promedio de los canales (n, canales) -> (n,). Mono queda igual."""
    if bloque.ndim == 1:
        return bloque.astype(np.float32, copy=False)
    if bloque.shape[1] == 1:
        return bloque[:, 0].astype(np.float32, copy=True)
    return bloque.mean(axis=1, dtype=np.float32)


def _remuestreador(desde: int, hasta: int):
    if int(desde) == int(hasta):
        return None
    import soxr
    return soxr.ResampleStream(float(desde), float(hasta), 1, dtype="float32",
                               quality=CALIDAD_SOXR)


class ConversorEntrada:
    """Bloques del dispositivo (cualquier tamaño) -> cuadros de 480 a 48 kHz mono."""

    def __init__(self, frecuencia_hz: int, canales: int, muestra: str = "float32"):
        if frecuencia_hz <= 0:
            raise ValueError("frecuencia inválida")
        self.frecuencia_hz = int(frecuencia_hz)
        self.canales = int(canales)
        self.muestra = muestra
        self._rs = _remuestreador(self.frecuencia_hz, SAMPLE_RATE)
        self._resto = np.zeros(0, np.float32)

    def agregar(self, datos) -> List[np.ndarray]:
        """Devuelve los cuadros completos (480,) float32 que se pudieron armar."""
        bloque = bytes_a_float(datos, self.muestra, self.canales)
        mono = a_mono(bloque)
        if self._rs is not None and mono.size:
            mono = self._rs.resample_chunk(mono)
        if self._resto.size:
            mono = np.concatenate((self._resto, mono))
        n = mono.size // FRAME
        cuadros = [np.array(mono[i * FRAME:(i + 1) * FRAME], dtype=np.float32)
                   for i in range(n)]
        self._resto = np.array(mono[n * FRAME:], dtype=np.float32)
        return cuadros

    def pendientes(self) -> int:
        """Muestras (a 48 kHz) que esperan completar un cuadro."""
        return int(self._resto.size)

    def retraso_ms(self) -> float:
        """Lo que retiene el cambio de frecuencia (0 si no hay cambio)."""
        if self._rs is None:
            return 0.0
        try:
            return 1000.0 * float(self._rs.delay()) / SAMPLE_RATE
        except Exception:
            return 0.0


class ConversorSalida:
    """Cuadro de 480 a 48 kHz mono -> (m, canales) float32 a la frecuencia del dispositivo."""

    def __init__(self, frecuencia_hz: int, canales: int):
        if frecuencia_hz <= 0 or canales < 1:
            raise ValueError("formato de salida inválido")
        self.frecuencia_hz = int(frecuencia_hz)
        self.canales = int(canales)
        self._rs = _remuestreador(SAMPLE_RATE, self.frecuencia_hz)

    def convertir(self, cuadro: np.ndarray) -> np.ndarray:
        mono = np.asarray(cuadro, dtype=np.float32).reshape(-1)
        if self._rs is not None:
            mono = self._rs.resample_chunk(mono)
        salida = np.zeros((mono.size, self.canales), dtype=np.float32)
        # El mismo sonido en los dos primeros canales (izquierdo y derecho);
        # si hubiera más canales (parlantes 5.1, etc.) quedan en silencio.
        for c in range(min(2, self.canales)):
            salida[:, c] = mono
        np.clip(salida, -1.0, 1.0, out=salida)
        return salida

    def retraso_ms(self) -> float:
        if self._rs is None:
            return 0.0
        try:
            return 1000.0 * float(self._rs.delay()) / self.frecuencia_hz
        except Exception:
            return 0.0


def describir_formato(frecuencia_hz: Optional[float], canales: Optional[int],
                      muestra: Optional[str]) -> str:
    """Texto corto para el informe: '48000 Hz, 2 canales, float32'."""
    if not frecuencia_hz:
        return "-"
    return f"{int(frecuencia_hz)} Hz, {canales} canal{'es' if canales != 1 else ''}, {muestra}"
