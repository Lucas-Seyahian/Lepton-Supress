"""Filtro pasa-altos con memoria (estado), para usar ANTES del motor de ruido.

Por qué está: DeepFilterNet casi no saca los graves muy bajos (por debajo de ~60 Hz), así que
un ruido con mucha energía grave (ruido rosa, zumbidos, golpes en la mesa) sobrevive.
La voz casi no tiene energía útil por debajo de 60 Hz, así que se pueden cortar esos graves
antes del motor sin dañarla.

Es un filtro Butterworth (respuesta plana en la zona que deja pasar) de tipo IIR: no mira
hacia adelante, así que no agrega latencia de cuadros (latencia_ms = 0).
Guarda su memoria entre cuadros, así no aparecen chasquidos en los bordes de cada cuadro.
"""
import numpy as np

from ..contrato import FRAME, SAMPLE_RATE

FRECUENCIA_CORTE_HZ = 60.0   # de fábrica (decisión del coordinador, verificado en el banco)
# Orden 2 (12 dB por octava). Medido a 80 Hz: con orden 4 el ruido rosa bajaba apenas más
# (60 contra 57 dB) pero la forma de onda de la voz se deformaba bastante más.
ORDEN = 2


class PasaAltos:
    sample_rate = SAMPLE_RATE
    frame = FRAME
    latencia_ms = 0.0

    def __init__(self, corte_hz=FRECUENCIA_CORTE_HZ, orden=ORDEN):
        from scipy import signal   # se importa recién al crear el filtro (import liviano del paquete)

        self._sosfilt = signal.sosfilt
        self.corte_hz = float(corte_hz)
        self.orden = int(orden)
        # Coeficientes en "secciones de segundo orden": numéricamente estables a frecuencias bajas.
        self._sos = signal.butter(self.orden, self.corte_hz, btype="highpass",
                                  fs=self.sample_rate, output="sos")
        self.reiniciar()

    def reiniciar(self):
        """Borra la memoria del filtro (como si antes hubiera habido silencio)."""
        self._zi = np.zeros((self._sos.shape[0], 2), dtype=np.float64)

    def procesar(self, cuadro):
        y, self._zi = self._sosfilt(self._sos, cuadro.astype(np.float64), zi=self._zi)
        y = y.astype(np.float32)
        np.clip(y, -1.0, 1.0, out=y)
        return y

