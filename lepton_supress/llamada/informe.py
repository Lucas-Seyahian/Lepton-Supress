"""
Informe de la prueba "limpiar lo que escucho".

Un .txt con dispositivos, formatos, medidas y errores, para que quien prueba se lo
pase al coordinador. NUNCA lleva audio. Tampoco datos personales: los nombres
de aparatos Bluetooth suelen traer el nombre del dueño ("AirPods de Fulano"),
así que se tapan; no se escriben rutas de carpetas, ni el nombre de la PC ni
el del usuario de Windows.

Se guarda en %APPDATA%\\LeptonSupress\\prueba_llamada\\informes\\ (una carpeta
propia de esta prueba: no toca la configuración de la app principal).
"""

from __future__ import annotations

import os
import platform
import re
import time
from typing import Iterable, List, Optional

CARPETA_PRUEBA = "prueba_llamada"


def carpeta_prueba() -> str:
    base = os.environ.get("APPDATA") or os.path.expanduser("~")
    ruta = os.path.join(base, "LeptonSupress", CARPETA_PRUEBA)
    os.makedirs(ruta, exist_ok=True)
    return ruta


def carpeta_informes() -> str:
    ruta = os.path.join(carpeta_prueba(), "informes")
    os.makedirs(ruta, exist_ok=True)
    return ruta


# "AirPods Pro de Juan Pérez - Find My" -> "AirPods Pro de [nombre] - Find My"
_DE_PERSONA = re.compile(
    r"\b(de|of)\s+([A-ZÁÉÍÓÚÑÜ][\w'’.\-]*(?:\s+[A-ZÁÉÍÓÚÑÜ][\w'’.\-]*)*)", re.UNICODE)
# "Juan's AirPods" -> "[nombre]'s AirPods"
_POSESIVO = re.compile(r"\b([A-ZÁÉÍÓÚÑÜ][\w.\-]*(?:\s+[A-ZÁÉÍÓÚÑÜ][\w.\-]*)*)['’]s\b", re.UNICODE)
# Palabras que no son nombres de personas aunque vengan con mayúscula.
_NO_PERSONAS = {"Audio", "Realtek", "Display", "Bluetooth", "Microsoft", "Windows", "NVIDIA",
                "Intel", "High", "Definition", "USB", "Find", "My"}


def anonimizar(texto: Optional[str]) -> str:
    """Tapa nombres de personas dentro de nombres de dispositivos (lo mejor posible)."""
    if not texto:
        return texto or ""

    def tapar_de(m):
        palabras = m.group(2).split()
        if palabras and palabras[0] in _NO_PERSONAS:
            return m.group(0)
        # Deja lo que viene después de un guion ("- Find My") fuera de lo tapado.
        return f"{m.group(1)} [nombre]"

    texto = _DE_PERSONA.sub(tapar_de, texto)
    texto = _POSESIVO.sub(
        lambda m: m.group(0) if m.group(1).split()[0] in _NO_PERSONAS else "[nombre]'s", texto)
    # Por las dudas: nada de rutas de usuario.
    texto = re.sub(r"[A-Za-z]:\\Users\\[^\\\s]+", r"C:\\Users\\[usuario]", texto)
    return texto


def _lineas_dict(d: dict, sangria: str = "  ") -> List[str]:
    out = []
    for k, v in d.items():
        k = anonimizar(str(k))
        if isinstance(v, dict):
            out.append(f"{sangria}{k}:")
            out.extend(_lineas_dict(v, sangria + "  "))
        else:
            out.append(f"{sangria}{k}: {anonimizar(str(v))}")
    return out


def armar_texto(datos: dict, eventos: Iterable[str] = ()) -> str:
    """
    `datos`: diccionario con secciones (cada valor puede ser otro diccionario).
    `eventos`: mensajes y errores en orden, con hora.
    Solo texto; nada de audio.
    """
    from lepton_supress.version import __version__
    lineas = [
        "Lepton Supress - Prueba: limpiar lo que escucho",
        "=" * 48,
        f"Versión del programa: {__version__}",
        f"Fecha: {time.strftime('%Y-%m-%d %H:%M:%S')}",
        f"Windows: {platform.release()} ({platform.version()}), {platform.machine()}",
        f"Python: {platform.python_version()}",
        "",
        "Este informe NO tiene audio ni datos personales (los nombres de personas en los",
        "aparatos Bluetooth aparecen como [nombre]).",
        "",
    ]
    for seccion, contenido in datos.items():
        lineas.append(f"[{seccion}]")
        if isinstance(contenido, dict):
            lineas.extend(_lineas_dict(contenido))
        elif isinstance(contenido, (list, tuple)):
            lineas.extend(f"  - {anonimizar(str(x))}" for x in contenido)
        else:
            lineas.append(f"  {anonimizar(str(contenido))}")
        lineas.append("")
    lineas.append("[Eventos y errores]")
    ev = list(eventos)
    lineas.extend(f"  {anonimizar(e)}" for e in ev) if ev else lineas.append("  (ninguno)")
    lineas.append("")
    return "\n".join(lineas)


def guardar(texto: str, carpeta: Optional[str] = None) -> str:
    """Escribe el informe y devuelve la ruta completa del archivo."""
    carpeta = carpeta or carpeta_informes()
    os.makedirs(carpeta, exist_ok=True)
    base = time.strftime("informe_%Y%m%d_%H%M%S")
    ruta = os.path.join(carpeta, base + ".txt")
    n = 2
    while os.path.exists(ruta):
        ruta = os.path.join(carpeta, f"{base}_{n}.txt")
        n += 1
    with open(ruta, "w", encoding="utf-8-sig", newline="\r\n") as f:
        f.write(texto)
    return ruta
