"""
Ponerle «Lepton Supress» al micrófono virtual.

El ayudante es  <instalación>\\admin\\LeptonSupressAdmin.exe  (lo hace otro agente).
  1. Al arrancar, UNA sola vez por instalación, la ventana lo lanza normal, SIN
     permisos de administrador y sin ventana (en Windows 11 suele alcanzar).
  2. Solo si contesta "acceso denegado" se muestra un cartel con un botón que
     lo lanza CON elevación (verbo "runas" de ShellExecuteEx: Windows muestra
     el pedido de permiso). La elevación nunca se pide sin el clic del usuario.

Todo corre en un hilo aparte para no trabar la ventana. El resultado vuelve a
la ventana con una señal de Qt.

Pruebas: `ejecutar_ayudante` se busca en este módulo en el momento de usarla,
así las pruebas la reemplazan por una falsa (nunca se ejecuta el ayudante real).
"""

from __future__ import annotations

import os
import threading
from typing import Optional

from PySide6.QtCore import QObject, Signal

from lepton_supress.ui import inicio_windows

NOMBRE_DESEADO = "Lepton Supress"
NOMBRE_DE_FABRICA = "CABLE Output"
PARAMETROS = f'--renombrar-microfono "{NOMBRE_DESEADO}"'
ESPERA_SIN_ELEVAR_S = 60
ESPERA_ELEVADO_S = 120

# Resultados posibles.
LISTO = "listo"
DENEGADO = "denegado"            # hace falta administrador
SIN_MICROFONO = "sin_microfono"  # el ayudante no encontró el micrófono virtual
CANCELADO = "cancelado"          # el usuario no dio el permiso
FALLO = "fallo"                  # el ayudante terminó con error (o no se pudo lanzar)
NO_EXISTE = "no_existe"          # no está el ayudante

# Códigos de salida del ayudante (los fija el agente que lo hace: ajustar acá).
CODIGOS_AYUDANTE = {
    0: LISTO,            # renombrado, o ya tenía nombre propio
    1: FALLO,            # uso incorrecto
    2: SIN_MICROFONO,    # no encontró el micrófono virtual
    3: DENEGADO,         # acceso denegado: hace falta administrador
    4: FALLO,            # otra falla
}

ERROR_CANCELADO = 1223       # ERROR_CANCELLED de Windows (no se dio el permiso)


def resultado_de_codigo(codigo: int) -> str:
    return CODIGOS_AYUDANTE.get(codigo, FALLO)


def ruta_ayudante() -> Optional[str]:
    """<instalación>\\admin\\LeptonSupressAdmin.exe si la app está instalada y existe."""
    exe = inicio_windows.ejecutable_instalado()
    if not exe:
        return None
    instalacion = os.path.dirname(os.path.dirname(exe))    # la que contiene python\LeptonSupress.exe
    ruta = os.path.join(instalacion, "admin", "LeptonSupressAdmin.exe")
    return ruta if os.path.isfile(ruta) else None


def ejecutar_ayudante(exe: str, parametros: str, elevado: bool) -> str:
    """Lanza el ayudante, espera que termine y devuelve uno de los resultados.

    Sin elevar: proceso normal, sin ventana. Elevado: ShellExecuteEx "runas".
    Se llama desde un hilo aparte (nunca desde la ventana).
    """
    if not elevado:
        import subprocess
        try:
            r = subprocess.run([exe, "--renombrar-microfono", NOMBRE_DESEADO],
                               cwd=os.path.dirname(exe), capture_output=True,
                               timeout=ESPERA_SIN_ELEVAR_S,
                               creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        except (OSError, subprocess.SubprocessError):
            return FALLO
        return resultado_de_codigo(r.returncode)
    return _ejecutar_elevado(exe, parametros)


def _ejecutar_elevado(exe: str, parametros: str) -> str:
    """ShellExecuteEx con "runas". Este hilo no tiene bucle de mensajes: SEE_MASK_NOASYNC."""
    import ctypes
    from ctypes import wintypes

    class SHELLEXECUTEINFOW(ctypes.Structure):
        _fields_ = [("cbSize", wintypes.DWORD), ("fMask", ctypes.c_ulong),
                    ("hwnd", wintypes.HWND), ("lpVerb", wintypes.LPCWSTR),
                    ("lpFile", wintypes.LPCWSTR), ("lpParameters", wintypes.LPCWSTR),
                    ("lpDirectory", wintypes.LPCWSTR), ("nShow", ctypes.c_int),
                    ("hInstApp", wintypes.HINSTANCE), ("lpIDList", ctypes.c_void_p),
                    ("lpClass", wintypes.LPCWSTR), ("hkeyClass", wintypes.HKEY),
                    ("dwHotKey", wintypes.DWORD), ("hIconOrMonitor", wintypes.HANDLE),
                    ("hProcess", wintypes.HANDLE)]

    SEE_MASK_NOCLOSEPROCESS = 0x00000040
    SEE_MASK_NOASYNC = 0x00000100
    SEE_MASK_FLAG_NO_UI = 0x00000400
    SW_HIDE = 0
    WAIT_OBJECT_0 = 0

    shell32 = ctypes.WinDLL("shell32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    shell32.ShellExecuteExW.argtypes = [ctypes.POINTER(SHELLEXECUTEINFOW)]
    shell32.ShellExecuteExW.restype = wintypes.BOOL
    kernel32.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
    kernel32.WaitForSingleObject.restype = wintypes.DWORD
    kernel32.GetExitCodeProcess.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD)]
    kernel32.GetExitCodeProcess.restype = wintypes.BOOL
    kernel32.CloseHandle.argtypes = [wintypes.HANDLE]

    info = SHELLEXECUTEINFOW()
    info.cbSize = ctypes.sizeof(info)
    info.fMask = SEE_MASK_NOCLOSEPROCESS | SEE_MASK_NOASYNC | SEE_MASK_FLAG_NO_UI
    info.lpVerb = "runas"
    info.lpFile = exe
    info.lpParameters = parametros
    info.lpDirectory = os.path.dirname(exe)
    info.nShow = SW_HIDE
    if not shell32.ShellExecuteExW(ctypes.byref(info)):
        return CANCELADO if ctypes.get_last_error() == ERROR_CANCELADO else FALLO
    if not info.hProcess:
        return FALLO
    try:
        if kernel32.WaitForSingleObject(info.hProcess, ESPERA_ELEVADO_S * 1000) != WAIT_OBJECT_0:
            return FALLO
        codigo = wintypes.DWORD()
        if not kernel32.GetExitCodeProcess(info.hProcess, ctypes.byref(codigo)):
            return FALLO
        resultado = resultado_de_codigo(codigo.value)
        return FALLO if resultado == DENEGADO else resultado   # ya elevado: no debería negarse
    finally:
        kernel32.CloseHandle(info.hProcess)


class Renombrador(QObject):
    """Lanza el ayudante en un hilo y avisa con `terminado(resultado, elevado)`."""

    terminado = Signal(str, bool)

    def __init__(self, parent: Optional[QObject] = None):
        super().__init__(parent)
        self.ocupado = False
        self.terminado.connect(self._liberar)

    def lanzar(self, elevado: bool) -> bool:
        """`elevado=True` solo desde el clic del usuario. False si ya había uno en curso."""
        if self.ocupado:
            return False
        self.ocupado = True
        ruta = ruta_ayudante()

        def trabajo():
            import lepton_supress.ui.renombrar as m     # se busca al momento (pruebas)
            if ruta is None:
                resultado = NO_EXISTE
            else:
                try:
                    resultado = m.ejecutar_ayudante(ruta, PARAMETROS, elevado)
                except Exception:
                    resultado = FALLO
            self.terminado.emit(resultado, elevado)    # llega a la ventana por cola de Qt

        threading.Thread(target=trabajo, name="lepton-renombrar", daemon=True).start()
        return True

    def _liberar(self, _resultado: str, _elevado: bool) -> None:
        self.ocupado = False
