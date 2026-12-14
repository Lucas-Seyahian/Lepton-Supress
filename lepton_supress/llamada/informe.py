"""
Informe de "Limpiar lo que escucho" (lo que llega de la llamada).

Texto con las salidas de Windows y su tipo, la elección, las medidas y los
eventos. NUNCA lleva audio. Tampoco datos personales: los nombres de aparatos
Bluetooth suelen traer el nombre del dueño ("AirPods de Fulano"), así que se
tapan; no se escriben rutas de carpetas, ni el nombre de la PC ni el del
usuario de Windows.

El proceso de la llamada (trabajador.py) deja el último informe en
%APPDATA%\\LeptonSupress\\llamada\\ultimo_informe.txt (lo reescribe cada tanto
mientras está prendido y al apagarse). El Diagnóstico de Lepton Supress lo
agrega a su archivo (ver lepton_supress/audio/diagnostico.py).
"""

from __future__ import annotations

import os
import platform
import re
import time
from typing import Iterable, List, Optional

CARPETA_LLAMADA = "llamada"
CARPETA_PRUEBA_VIEJA = "prueba_llamada"      # la usaba la versión de prueba (antes de 1.2.0)
ARCHIVO_ULTIMO = "ultimo_informe.txt"


def _base() -> str:
    return os.path.join(os.environ.get("APPDATA") or os.path.expanduser("~"), "LeptonSupress")


def carpeta_llamada() -> str:
    ruta = os.path.join(_base(), CARPETA_LLAMADA)
    os.makedirs(ruta, exist_ok=True)
    return ruta


def carpeta_prueba_vieja() -> str:
    """Carpeta de la versión de prueba (no se crea: solo se mira si quedó algo)."""
    return os.path.join(_base(), CARPETA_PRUEBA_VIEJA)


def ruta_ultimo_informe() -> str:
    return os.path.join(carpeta_llamada(), ARCHIVO_ULTIMO)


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
        "Lepton Supress - Limpiar lo que escucho",
        "=" * 40,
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


def guardar_ultimo(texto: str, ruta: Optional[str] = None) -> str:
    """Escribe (reemplaza) el último informe de una vez y devuelve la ruta."""
    ruta = ruta or ruta_ultimo_informe()
    os.makedirs(os.path.dirname(ruta), exist_ok=True)
    temporal = ruta + ".tmp"
    with open(temporal, "w", encoding="utf-8-sig", newline="\r\n") as f:
        f.write(texto)
    os.replace(temporal, ruta)
    return ruta


def leer_ultimo(ruta: Optional[str] = None) -> Optional[str]:
    """El último informe (para el Diagnóstico), o None si no hay."""
    ruta = ruta or os.path.join(_base(), CARPETA_LLAMADA, ARCHIVO_ULTIMO)
    try:
        with open(ruta, encoding="utf-8-sig") as f:
            return f.read()
    except OSError:
        return None


def texto_diagnostico(salidas, cfg, ultimo: Optional[str] = None,
                      error_lista: Optional[str] = None) -> str:
    """Sección "Limpiar lo que escucho" del Diagnóstico de Lepton Supress.

    `salidas`: lista de dispositivos.Salida (con su tipo), leída SOLO LEYENDO.
    `cfg`: la configuración (lo que eligió la persona). `ultimo`: el último
    informe que dejó el proceso de la llamada (o None). Sin audio ni datos personales.
    """
    from lepton_supress.llamada.dispositivos import (describir_tipo, salidas_para_paso,
                                                     sugerir_auriculares, sugerir_paso)
    lineas = ["LIMPIAR LO QUE ESCUCHO (lo que llega de la llamada)"]
    if error_lista:
        lineas.append(f"  No se pudieron leer las salidas: {anonimizar(error_lista)}")
        salidas = []
    else:
        lineas.append("  Salidas que ve Windows (con su tipo):")
        for s in salidas:
            marcas = []
            if s.predeterminada:
                marcas.append("predeterminada de Windows")
            if s not in salidas_para_paso(salidas):
                marcas.append("no sirve de parlante de paso")
            extra = f"  [{', '.join(marcas)}]" if marcas else ""
            lineas.append(f"  - {anonimizar(s.nombre)}: {describir_tipo(s)}{extra}")
        if not salidas:
            lineas.append("  (ninguna)")
        paso = sugerir_paso(salidas)
        aur = sugerir_auriculares(salidas, paso)
        lineas.append("  Sugerencia de la app -> parlante de paso: "
                      + (anonimizar(paso.nombre) if paso else "ninguna (que elija la persona)"))
        lineas.append("                       -> auriculares:      "
                      + (anonimizar(aur.nombre) if aur else "ninguna (que elija la persona)"))
    lineas.append("  Elegido por la persona -> prendido: "
                  + ("sí" if getattr(cfg, "llamada_activa", False) else "no"))
    lineas.append("                         -> parlante de paso: "
                  + (anonimizar(cfg.llamada_paso) if getattr(cfg, "llamada_paso", None) else "(sin elegir)"))
    lineas.append("                         -> auriculares:      "
                  + (anonimizar(cfg.llamada_auriculares)
                     if getattr(cfg, "llamada_auriculares", None) else "(sin elegir)"))
    lineas.append("                         -> motor: " + str(getattr(cfg, "llamada_motor", "")))
    lineas.append("")
    if ultimo:
        lineas.append("  Último informe de «Limpiar lo que escucho»:")
        lineas.extend("  | " + anonimizar(x) for x in ultimo.splitlines())
    else:
        lineas.append("  Todavía no hay informe (nunca se prendió «Limpiar lo que escucho»).")
    lineas.append("")
    return "\n".join(lineas)
