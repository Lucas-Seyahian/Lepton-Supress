"""Cadena de limpieza: une etapas (pasa-altos, motores de ruido, compuerta) en un solo "motor".

Todas las etapas cumplen el contrato de motor (procesar / reiniciar / latencia_ms) y la cadena
también. La latencia de la cadena es la suma de las latencias de sus etapas.
"""
import time

import numpy as np

from ..contrato import (FRAME, MODO_APAGADO, MODO_RUIDO_Y_VOCES, MODOS, MOTOR_CALIDAD, MOTORES,
                        SAMPLE_RATE)

# ---------------------------------------------------------------------------------------------
# Cadenas de fábrica (decididas por el coordinador el 09/12/2026 con el banco de pruebas):
#   motor "calidad": pasa-altos 60 Hz (orden 2) + DeepFilterNet3 [+ compuerta en modo voces]
#   motor "liviano": RNNoise [+ compuerta en modo voces]  (RNNoise no necesita pasa-altos)
# ---------------------------------------------------------------------------------------------

_CUADROS_CALENTAMIENTO = 50   # 0,5 s de audio de prueba al crear la cadena


class Cadena:
    """Varias etapas en fila. Cumple el contrato de motor."""

    sample_rate = SAMPLE_RATE
    frame = FRAME

    def __init__(self, etapas, compuerta=None, nombre=""):
        self.etapas = list(etapas)
        self.compuerta = compuerta            # la etapa compuerta (también está en `etapas`), o None
        self.nombre = nombre                  # descripción corta, para mensajes y mediciones
        self.latencia_ms = float(sum(e.latencia_ms for e in self.etapas))
        self.arranque_s = 0.0                 # lo completa crear_cadena

    @property
    def compuerta_abierta(self):
        """True/False según la compuerta deja pasar el audio que sale; None si no hay compuerta."""
        return None if self.compuerta is None else bool(self.compuerta.abierta)

    def procesar(self, cuadro):
        if not isinstance(cuadro, np.ndarray) or cuadro.shape != (self.frame,):
            forma = getattr(cuadro, "shape", None)
            raise ValueError(f"El cuadro tiene que ser un arreglo de forma ({self.frame},); llegó {forma}.")
        y = cuadro if cuadro.dtype == np.float32 else cuadro.astype(np.float32)
        for etapa in self.etapas:
            y = etapa.procesar(y)
        return y

    def reiniciar(self):
        for etapa in self.etapas:
            etapa.reiniciar()

    def calentar(self, cuadros=_CUADROS_CALENTAMIENTO):
        """Procesa un poco de audio de prueba y vuelve a cero.

        Así la primera vez que llega audio real ya están reservadas las memorias y "despiertas"
        las rutinas internas (sobre todo de torch) y los primeros cuadros en vivo no tienen picos.
        """
        if not self.etapas:
            return
        rng = np.random.default_rng(0)
        t = np.arange(cuadros * self.frame) / self.sample_rate
        # mezcla de un tono tipo voz y ruido suave, para que pasen por todos los caminos
        audio = (0.1 * np.sin(2 * np.pi * 200 * t) * (np.sin(2 * np.pi * 3 * t) > 0)
                 + 0.01 * rng.standard_normal(len(t))).astype(np.float32)
        for i in range(cuadros):
            self.procesar(audio[i * self.frame:(i + 1) * self.frame])
        self.reiniciar()


class PasoDirecto:
    """Cadena del modo apagado: devuelve exactamente el mismo audio (sin retraso)."""

    sample_rate = SAMPLE_RATE
    frame = FRAME
    latencia_ms = 0.0
    compuerta_abierta = None
    compuerta = None
    etapas = ()
    nombre = "apagado"
    arranque_s = 0.0

    def procesar(self, cuadro):
        if not isinstance(cuadro, np.ndarray) or cuadro.shape != (self.frame,):
            forma = getattr(cuadro, "shape", None)
            raise ValueError(f"El cuadro tiene que ser un arreglo de forma ({self.frame},); llegó {forma}.")
        return np.array(cuadro, dtype=np.float32, copy=True)

    def reiniciar(self):
        pass

    def calentar(self, cuadros=0):
        pass


def etapas_de_ruido(motor, pasa_altos_hz=None, orden_pasa_altos=None):
    """Arma la lista de etapas que sacan ruido (sin compuerta) y su nombre.

    pasa_altos_hz: None = el de fábrica según el motor (60 Hz con "calidad", ninguno con
    "liviano"); 0 = sin pasa-altos; otro valor = ese corte (solo para mediciones).
    """
    etapas, partes = [], []
    if pasa_altos_hz is None:
        from .pasa_altos import FRECUENCIA_CORTE_HZ
        pasa_altos_hz = FRECUENCIA_CORTE_HZ if motor == MOTOR_CALIDAD else 0
    if pasa_altos_hz and pasa_altos_hz > 0:
        from .pasa_altos import ORDEN, PasaAltos
        orden = orden_pasa_altos or ORDEN
        etapas.append(PasaAltos(pasa_altos_hz, orden))
        partes.append(f"pasa-altos {pasa_altos_hz:g} Hz (orden {orden})")
    if motor == MOTOR_CALIDAD:
        from .deepfilter import MotorDeepFilter
        etapas.append(MotorDeepFilter())
        partes.append("DeepFilterNet3")
    else:
        from .rnnoise import MotorRNNoise
        etapas.append(MotorRNNoise())
        partes.append("RNNoise")
    return etapas, " + ".join(partes)


def armar_cadena(modo, motor, nivel_voz_dbfs=None, sensibilidad_db=3.0, pasa_altos_hz=None,
                 orden_pasa_altos=None, calentar=True, etapas_ruido=None):
    """Versión completa de crear_cadena, con opciones extra para mediciones y herramientas.

    etapas_ruido: (etapas, nombre) ya creadas por etapas_de_ruido(), para reusarlas sin volver
                  a cargar el modelo (por ejemplo después de calibrar).
    """
    t0 = time.perf_counter()
    if modo not in MODOS:
        raise ValueError(f"Modo desconocido: {modo!r}. Opciones: {MODOS}.")
    if motor not in MOTORES:
        raise ValueError(f"Motor desconocido: {motor!r}. Opciones: {MOTORES}.")
    if modo == MODO_APAGADO:
        return PasoDirecto()

    if etapas_ruido is None:
        etapas_ruido = etapas_de_ruido(motor, pasa_altos_hz, orden_pasa_altos)
    etapas, nombre = list(etapas_ruido[0]), etapas_ruido[1]
    for e in etapas:
        e.reiniciar()

    compuerta = None
    if modo == MODO_RUIDO_Y_VOCES and nivel_voz_dbfs is not None:
        from .compuerta import CompuertaNivel
        compuerta = CompuertaNivel(float(nivel_voz_dbfs) - float(sensibilidad_db))
        etapas.append(compuerta)
        nombre += f" + compuerta (umbral {compuerta.umbral_db:.1f} dBFS)"
    # MODO_RUIDO_Y_VOCES sin calibración: se comporta como MODO_RUIDO (lo pide el contrato).

    cadena = Cadena(etapas, compuerta, nombre)
    if calentar:
        cadena.calentar()
    cadena.arranque_s = time.perf_counter() - t0
    return cadena
