"""
Ajustes de rendimiento del PROPIO proceso de audio de Lepton Supress.

Problema medido por el coordinador: procesando un cuadro cada 10 ms (ritmo
real) con la PC tranquila, Windows trata al proceso como de "bajo consumo"
(núcleos lentos o frecuencia baja) y el motor "calidad" tarda ~12 ms por
cuadro: no llega a tiempo. Sacándole el freno de energía baja a ~4 ms.

Tres ajustes, todos sobre este proceso o sus hilos (NO cambian ninguna
configuración de Windows; dejan de valer cuando el proceso termina):

  1) Sin freno de energía: SetProcessInformation(ProcessPowerThrottling) con
     ControlMask = EXECUTION_SPEED y StateMask = 0 ("HighQoS" según la
     documentación de Microsoft). Desde Windows 8 / Server 2012; en Windows
     viejos puede no existir: se sigue sin eso y se anota.
  2) Prioridad del proceso (SetPriorityClass).
  3) MMCSS "Pro Audio" en cada hilo del camino del audio
     (AvSetMmThreadCharacteristicsW / AvRevertMmThreadCharacteristics, de
     avrt.dll, desde Windows Vista).

Ninguna falla de estas funciones corta el arranque: devuelven False/None.
Documentación: learn.microsoft.com, páginas de SetProcessInformation,
PROCESS_POWER_THROTTLING_STATE, PROCESS_INFORMATION_CLASS,
GetProcessInformation y AvSetMmThreadCharacteristicsW.
"""

from __future__ import annotations

import ctypes
import sys
from typing import Optional

# PROCESS_INFORMATION_CLASS: ProcessMemoryPriority=0, ProcessMemoryExhaustionInfo=1,
# ProcessAppMemoryInfo=2, ProcessInPrivateInfo=3, ProcessPowerThrottling=4.
PROCESS_POWER_THROTTLING = 4
PROCESS_POWER_THROTTLING_CURRENT_VERSION = 1
PROCESS_POWER_THROTTLING_EXECUTION_SPEED = 0x1
PROCESS_QUERY_LIMITED_INFORMATION = 0x1000

PRIORIDADES = {
    "normal": 0x00000020,          # NORMAL_PRIORITY_CLASS
    "above_normal": 0x00008000,    # ABOVE_NORMAL_PRIORITY_CLASS
    "high": 0x00000080,            # HIGH_PRIORITY_CLASS
}
NOMBRES_PRIORIDAD = {v: k for k, v in PRIORIDADES.items()}

TAREA_MMCSS = "Pro Audio"


class _EstadoFreno(ctypes.Structure):
    """PROCESS_POWER_THROTTLING_STATE: tres ULONG."""
    _fields_ = [("Version", ctypes.c_ulong), ("ControlMask", ctypes.c_ulong),
                ("StateMask", ctypes.c_ulong)]


# Para las pruebas: si se pone en True, todas las funciones se comportan como
# en un Windows que no las tiene (sin romper nada).
SIMULAR_FALLA = False


def _kernel32():
    if SIMULAR_FALLA or sys.platform != "win32":
        raise OSError("no disponible")
    from ctypes import wintypes
    k = ctypes.WinDLL("kernel32", use_last_error=True)
    k.GetCurrentProcess.restype = wintypes.HANDLE
    k.SetPriorityClass.argtypes = [wintypes.HANDLE, wintypes.DWORD]
    k.SetPriorityClass.restype = wintypes.BOOL
    k.GetPriorityClass.argtypes = [wintypes.HANDLE]
    k.GetPriorityClass.restype = wintypes.DWORD
    k.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    k.OpenProcess.restype = wintypes.HANDLE
    k.CloseHandle.argtypes = [wintypes.HANDLE]
    k.CloseHandle.restype = wintypes.BOOL
    for nombre in ("SetProcessInformation", "GetProcessInformation"):
        f = getattr(k, nombre)     # AttributeError en Windows muy viejos
        f.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD]
        f.restype = wintypes.BOOL
    return k


def _avrt():
    if SIMULAR_FALLA or sys.platform != "win32":
        raise OSError("no disponible")
    from ctypes import wintypes
    a = ctypes.WinDLL("avrt", use_last_error=True)
    a.AvSetMmThreadCharacteristicsW.argtypes = [wintypes.LPCWSTR, ctypes.POINTER(wintypes.DWORD)]
    a.AvSetMmThreadCharacteristicsW.restype = wintypes.HANDLE
    a.AvRevertMmThreadCharacteristics.argtypes = [wintypes.HANDLE]
    a.AvRevertMmThreadCharacteristics.restype = wintypes.BOOL
    return a


# ---------------------------------------------------------------- proceso
def quitar_freno_energia() -> bool:
    """Le saca el freno de energía (EcoQoS) a ESTE proceso. True si Windows aceptó."""
    try:
        k = _kernel32()
        e = _EstadoFreno(PROCESS_POWER_THROTTLING_CURRENT_VERSION,
                         PROCESS_POWER_THROTTLING_EXECUTION_SPEED, 0)
        return bool(k.SetProcessInformation(k.GetCurrentProcess(), PROCESS_POWER_THROTTLING,
                                            ctypes.byref(e), ctypes.sizeof(e)))
    except Exception:
        return False


def poner_prioridad(nombre: str) -> bool:
    """Prioridad de ESTE proceso: 'normal', 'above_normal' o 'high'."""
    try:
        k = _kernel32()
        return bool(k.SetPriorityClass(k.GetCurrentProcess(), PRIORIDADES[nombre]))
    except Exception:
        return False


def _con_proceso(pid: Optional[int], funcion):
    k = _kernel32()
    if pid is None:
        return funcion(k, k.GetCurrentProcess())
    h = k.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
    if not h:
        raise OSError(f"no se pudo abrir el proceso {pid}")
    try:
        return funcion(k, h)
    finally:
        k.CloseHandle(h)


def leer_freno_energia(pid: Optional[int] = None) -> Optional[dict]:
    """
    Lee el estado del freno de energía de un proceso (None si Windows no lo
    informa). {'control': ..., 'estado': ..., 'sin_freno': bool}
    """
    def leer(k, h):
        e = _EstadoFreno(PROCESS_POWER_THROTTLING_CURRENT_VERSION, 0, 0)
        if not k.GetProcessInformation(h, PROCESS_POWER_THROTTLING, ctypes.byref(e),
                                       ctypes.sizeof(e)):
            return None
        return {"control": int(e.ControlMask), "estado": int(e.StateMask),
                "sin_freno": bool(e.ControlMask & PROCESS_POWER_THROTTLING_EXECUTION_SPEED)
                and not (e.StateMask & PROCESS_POWER_THROTTLING_EXECUTION_SPEED)}
    try:
        return _con_proceso(pid, leer)
    except Exception:
        return None


def leer_prioridad(pid: Optional[int] = None) -> Optional[str]:
    try:
        v = _con_proceso(pid, lambda k, h: int(k.GetPriorityClass(h)))
        return NOMBRES_PRIORIDAD.get(v, hex(v)) if v else None
    except Exception:
        return None


# ---------------------------------------------------------------- hilos
def registrar_hilo_mmcss(tarea: str = TAREA_MMCSS):
    """
    Anota el hilo ACTUAL en el planificador multimedia de Windows (MMCSS).
    Devuelve un 'identificador' para revertir, o None si no se pudo.
    """
    try:
        from ctypes import wintypes
        a = _avrt()
        indice = wintypes.DWORD(0)          # la primera vez tiene que ser 0
        h = a.AvSetMmThreadCharacteristicsW(tarea, ctypes.byref(indice))
        return h or None
    except Exception:
        return None


def revertir_hilo_mmcss(identificador) -> None:
    if identificador is None:
        return
    try:
        _avrt().AvRevertMmThreadCharacteristics(identificador)
    except Exception:
        pass


def preparar_proceso(prioridad: str = "above_normal", quitar_freno: bool = True) -> dict:
    """Aplica los ajustes de proceso y devuelve qué quedó (para el estado y el diagnóstico)."""
    info = {"freno_quitado": False, "prioridad_pedida": prioridad, "prioridad": None}
    if quitar_freno:
        info["freno_quitado"] = quitar_freno_energia()
    if prioridad:
        poner_prioridad(prioridad)
    info["prioridad"] = leer_prioridad()
    lectura = leer_freno_energia()
    info["freno_leido"] = lectura
    return info
