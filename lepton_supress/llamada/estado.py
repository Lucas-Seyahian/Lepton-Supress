"""
Lo que el proceso de la llamada le cuenta a la ventana (unas 10 veces por
segundo). Es una "foto": la ventana nunca le pregunta nada al audio
directamente (ver cliente.py y ui/puente_llamada.py).
"""

from __future__ import annotations

from dataclasses import dataclass, field, fields
from typing import List, Optional

from lepton_supress.contrato import MOTOR_CALIDAD

# Por qué se apagó solo (EstadoLlamada.corte).
CORTE_AURICULARES = "auriculares"     # se desconectaron (o dejaron de andar) los auriculares
CORTE_PASO = "paso"                   # dejó de andar el parlante de paso
CORTE_FALTA_AURICULARES = "falta_auriculares"   # al prender, no estaban conectados
CORTE_FALTA_PASO = "falta_paso"


@dataclass
class EstadoLlamada:
    activo: bool = False                  # está escuchando el parlante de paso y sonando en los auriculares
    arrancando: bool = False              # se pidió prender y todavía no contestó el proceso
    preparando: bool = False              # el motor se está cargando (mientras tanto pasa sin limpiar)
    motor: str = MOTOR_CALIDAD
    sin_limpiar_pedido: bool = False      # "Escuchar sin limpiar (para comparar)"
    pasando_sin_limpiar: bool = False     # el motor falló o no llega a tiempo
    llega_audio: bool = False
    nivel_entrada_db: float = -120.0      # lo que llega de la llamada
    nivel_salida_db: float = -120.0       # lo que se escucha en los auriculares
    paso: Optional[str] = None            # nombres completos de Windows en uso
    auriculares: Optional[str] = None
    error: Optional[str] = None           # no pudo prender o se apagó (texto para la persona)
    corte: Optional[str] = None           # CORTE_*: se apagó porque falta o se desconectó un aparato
    avisos: List[str] = field(default_factory=list)   # mientras anda: silencio, motor lento...
    silencio_quitado: bool = False        # alguien le sacó el silencio al parlante de paso
    aviso_info: Optional[str] = None      # algo que contar una vez (lo pendiente de la vez anterior...)
    reinicios: int = 0                    # cuántas veces se volvió a abrir el proceso (se cerró de golpe)
    # Datos técnicos (Opciones avanzadas)
    ms_mediana: float = 0.0
    ms_peor: float = 0.0
    cuadros_medidos: int = 0
    latencia_ms: float = 0.0
    cortes: int = 0
    perdidos: int = 0
    recortes: int = 0
    atrasados: int = 0


def estado_desde_dict(d: dict) -> EstadoLlamada:
    validos = {f.name for f in fields(EstadoLlamada)}
    return EstadoLlamada(**{k: v for k, v in (d or {}).items() if k in validos})
