"""Motores y cadena de limpieza de Lepton Supress.

Lo que ofrece este paquete (ver lepton_supress/contrato.py):

    crear_cadena(modo, motor, nivel_voz_dbfs=None, sensibilidad_db=3.0) -> cadena
    medir_nivel_voz(audio) -> float | None

Importar este paquete es liviano: torch, el modelo DeepFilterNet y la librería de RNNoise se
cargan recién cuando se crea una cadena que los usa.
"""
from .cadena import armar_cadena as _armar_cadena
from .compuerta import medir_nivel_voz

__all__ = ["crear_cadena", "medir_nivel_voz"]


def crear_cadena(modo, motor, nivel_voz_dbfs=None, sensibilidad_db=3.0):
    """Devuelve la cadena completa lista para usar, según lo que eligió el usuario.

    - MODO_APAGADO: una cadena que no toca el audio.
    - MODO_RUIDO: con "calidad", pasa-altos 60 Hz + DeepFilterNet3; con "liviano", RNNoise solo.
    - MODO_RUIDO_Y_VOCES: además la compuerta por nivel (umbral = nivel_voz_dbfs -
      sensibilidad_db). Si nivel_voz_dbfs es None se comporta como MODO_RUIDO.

    La cadena tiene: procesar(cuadro), reiniciar(), latencia_ms, sample_rate, frame y
    compuerta_abierta (True/False, o None si no usa compuerta). Ya viene "calentada".
    Con "calidad" tarda unos segundos (carga el modelo): conviene llamarla en segundo plano.
    """
    return _armar_cadena(modo, motor, nivel_voz_dbfs, sensibilidad_db)
