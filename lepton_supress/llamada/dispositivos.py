"""
Salidas de Windows para limpiar lo que llega de la llamada, y sus reglas.

Dos papeles:
  - "Parlante de paso": la salida que se elige en Meet o Zoiper. Queda
    silenciada en Windows; el programa escucha (loopback) lo que le mandan.
  - "Mis auriculares": donde el programa reproduce la llamada ya limpia.

Reglas (decididas por el coordinador):
  - Nunca el mismo dispositivo en los dos papeles (sería un bucle).
  - Los auriculares nunca pueden ser el cable virtual (VB-CABLE: es el
    micrófono que escuchan los demás) ni un virtual de otra marca (Krisp,
    NVIDIA Broadcast...). Para reconocerlos se usan las MISMAS reglas que la
    app principal (lepton_supress.audio.dispositivos).
  - Tampoco se aceptan como parlante de paso (decisión de esta prueba: el
    cable virtual mandaría la llamada a los demás, y un virtual de otra marca
    ya tiene su propio limpiador en el medio).
  - El parlante de paso tiene que tener loopback (si no, no se puede escuchar).
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import List, Optional

from lepton_supress.audio.dispositivos import (es_cable_virtual, es_virtual_de_terceros,
                                               nombre_corto, normalizar)


@dataclass
class TipoSalida:
    """Lo que Windows dice de una salida (ver silencio.ApiVolumenWindows.propiedades)."""
    forma: Optional[int] = None       # EndpointFormFactor (FORMA_*), None = no se pudo leer
    interna: Optional[bool] = None    # True = parte de la PC (mismo contenedor que la PC)
    bus: Optional[str] = None         # cómo la encontró Windows: "HDAUDIO", "USB", ... (informe)
    adaptador: Optional[str] = None   # nombre del adaptador (informe)


# EndpointFormFactor (learn.microsoft.com/windows/win32/api/mmdeviceapi/ne-mmdeviceapi-endpointformfactor)
FORMA_PARLANTES = 1
NOMBRES_FORMA = {
    0: "aparato remoto (por red)", 1: "parlantes", 2: "salida de línea", 3: "auriculares",
    4: "micrófono", 5: "auriculares con micrófono", 6: "tubo de teléfono",
    7: "salida digital", 8: "salida digital S/PDIF",
    9: "pantalla o monitor (HDMI / DisplayPort)", 10: "tipo desconocido",
}


@dataclass
class Salida:
    """Una salida activa de Windows (WASAPI) y, si tiene, su loopback."""
    indice: int                       # número del dispositivo para reproducir
    nombre: str                       # nombre completo de Windows
    canales: int                      # canales de reproducción
    frecuencia_hz: int                # frecuencia de trabajo de Windows
    indice_loopback: Optional[int] = None
    canales_loopback: int = 0
    frecuencia_loopback_hz: int = 0
    predeterminada: bool = False      # la salida predeterminada de Windows
    tipo: Optional[TipoSalida] = None  # None = no se pudo preguntar a Windows

    @property
    def cable_virtual(self) -> bool:
        return es_cable_virtual(self.nombre)

    @property
    def virtual_de_terceros(self) -> bool:
        return es_virtual_de_terceros(self.nombre)

    @property
    def nombre_corto(self) -> str:
        return nombre_corto(self.nombre)

    @property
    def tiene_loopback(self) -> bool:
        return self.indice_loopback is not None and self.canales_loopback > 0


# Solo para cuando Windows NO dice el tipo (descarte por nombre): lo que seguro no es
# un parlante interno. Con el tipo leído no se usa ningún nombre.
PATRONES_NO_INTERNO = [r"Bluetooth", r"AirPods", r"Hands-?Free", r"Manos libres",
                       r"Headphones?", r"Auriculares", r"Aud[ií]fono", r"Headset", r"USB",
                       r"Display Audio", r"HDMI", r"DisplayPort", r"NVIDIA High Definition"]


def _coincide(nombre: str, patrones: List[str]) -> bool:
    return any(re.search(p, nombre, re.IGNORECASE) for p in patrones)


def mismo_dispositivo(a: Optional[Salida], b: Optional[Salida]) -> bool:
    if a is None or b is None:
        return False
    return a.indice == b.indice or normalizar(a.nombre).lower() == normalizar(b.nombre).lower()


def sirve_de_paso(s: Salida) -> bool:
    return s.tiene_loopback and not s.cable_virtual and not s.virtual_de_terceros


def sirve_de_auriculares(s: Salida, paso: Optional[Salida]) -> bool:
    return not s.cable_virtual and not s.virtual_de_terceros and not mismo_dispositivo(s, paso)


def salidas_para_paso(salidas: List[Salida]) -> List[Salida]:
    return [s for s in salidas if sirve_de_paso(s)]


def salidas_para_auriculares(salidas: List[Salida], paso: Optional[Salida]) -> List[Salida]:
    return [s for s in salidas if sirve_de_auriculares(s, paso)]


def tipo_leido(s: Salida) -> bool:
    """¿Windows dijo qué tipo de aparato es y si es parte de la PC?"""
    return s.tipo is not None and s.tipo.forma is not None and s.tipo.interna is not None


def candidatos_paso(salidas: List[Salida]) -> List[Salida]:
    """
    Parlantes internos de la PC, por TIPO y no por nombre:
      - Si Windows dice el tipo de todas: tipo "parlantes" (form factor Speakers) y parte de la
        PC (mismo contenedor que la PC: no USB, no Bluetooth, no monitor).
      - Si no: descarte por nombre (no USB, no Bluetooth, no HDMI/monitor, no auriculares).
    En los dos casos, nunca el cable virtual ni un virtual de otra marca.
    """
    lista = salidas_para_paso(salidas)
    if lista and all(tipo_leido(s) for s in lista):
        return [s for s in lista if s.tipo.forma == FORMA_PARLANTES and s.tipo.interna]
    return [s for s in lista if not _coincide(s.nombre, PATRONES_NO_INTERNO)
            and not (tipo_leido(s) and (s.tipo.forma != FORMA_PARLANTES or not s.tipo.interna))]


def sugerir_paso(salidas: List[Salida]) -> Optional[Salida]:
    """El ÚNICO candidato; si hay varios o ninguno, None (la persona elige de la lista)."""
    c = candidatos_paso(salidas)
    return c[0] if len(c) == 1 else None


def describir_tipo(s: Salida) -> str:
    """'parlantes · interna de la PC (HDAUDIO)' — para el informe y la ventana."""
    t = s.tipo
    if t is None:
        return "tipo: no se pudo leer"
    forma = NOMBRES_FORMA.get(t.forma, f"tipo {t.forma}") if t.forma is not None \
        else "tipo: no se pudo leer"
    if t.interna is None:
        conexion = "conexión: no se pudo leer"
    else:
        conexion = "interna de la PC" if t.interna else "externa (no es parte de la PC)"
    if t.bus:
        conexion += f", Windows la encontró por «{t.bus}»"
    return f"{forma} · {conexion}"


def sugerir_auriculares(salidas: List[Salida], paso: Optional[Salida]) -> Optional[Salida]:
    """La predeterminada de Windows si sirve; si no, la primera que sirva."""
    lista = salidas_para_auriculares(salidas, paso)
    return next((s for s in lista if s.predeterminada), None) or (lista[0] if lista else None)


# ----------------------------------------------------------------------------
# Mensajes para la persona (sin jerga)
# ----------------------------------------------------------------------------
MENSAJE_FALTA_PASO = "Elegí el parlante que vas a usar en Meet o Zoiper."
MENSAJE_FALTA_AURICULARES = "Elegí tus auriculares."
MENSAJE_MISMO = ("El parlante elegido en Meet o Zoiper y tus auriculares no pueden ser el mismo "
                 "aparato: el sonido daría vueltas sin fin. Elegí otro en «Dónde escuchás la "
                 "llamada limpia».")


def mensaje_auriculares_virtuales(s: Salida) -> str:
    if s.cable_virtual:
        return (f"«{s.nombre_corto}» es el micrófono virtual de Lepton Supress: lo que suene "
                "ahí lo escucharían los demás. Elegí tus auriculares de verdad.")
    return (f"«{s.nombre_corto}» es un aparato virtual de otro programa (por ejemplo "
            "Krisp o NVIDIA Broadcast). Elegí tus auriculares de verdad.")


def mensaje_paso_virtual(s: Salida) -> str:
    if s.cable_virtual:
        return (f"«{s.nombre_corto}» es el micrófono virtual de Lepton Supress: no sirve como "
                "parlante para Meet o Zoiper. Elegí los parlantes de la computadora.")
    return (f"«{s.nombre_corto}» es un aparato virtual de otro programa: no sirve como "
            "parlante para Meet o Zoiper. Elegí los parlantes de la computadora.")


def mensaje_sin_loopback(s: Salida) -> str:
    return (f"No puedo escuchar lo que llega a «{s.nombre_corto}». "
            "Elegí otro parlante.")


def validar(paso: Optional[Salida], auriculares: Optional[Salida]) -> Optional[str]:
    """None si la combinación se puede usar; si no, el motivo para mostrar."""
    if paso is None:
        return MENSAJE_FALTA_PASO
    if auriculares is None:
        return MENSAJE_FALTA_AURICULARES
    if mismo_dispositivo(paso, auriculares):
        return MENSAJE_MISMO
    if paso.cable_virtual or paso.virtual_de_terceros:
        return mensaje_paso_virtual(paso)
    if not paso.tiene_loopback:
        return mensaje_sin_loopback(paso)
    if auriculares.cable_virtual or auriculares.virtual_de_terceros:
        return mensaje_auriculares_virtuales(auriculares)
    return None
