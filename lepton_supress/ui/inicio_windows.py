"""
Inicio automático con Windows (solo para el usuario actual, sin administrador).

Mecanismo elegido: un valor en
    HKEY_CURRENT_USER\\Software\\Microsoft\\Windows\\CurrentVersion\\Run
(documentación de Microsoft: "Run and RunOnce Registry Keys"). Windows corre
ese comando cada vez que el usuario inicia sesión. Es por usuario, no pide
permisos de administrador, el instalador y la app lo manejan con el mismo
nombre, y Windows lo muestra en Administrador de tareas -> Inicio, donde el
usuario lo puede desactivar.

Si el usuario lo desactiva desde el Administrador de tareas, Windows NO borra
el valor de Run: anota "desactivado" en
    HKCU\\...\\CurrentVersion\\Explorer\\StartupApproved\\Run
(un valor binario con el mismo nombre; si el primer byte es impar, está
desactivado). Eso no está documentado oficialmente por Microsoft, así que se
lee con cuidado: si no se entiende, se considera activado.

Reglas:
  - Al abrir, la app solo LEE (Microsoft pide no escribir en Run mientras
    corre un programa lanzado desde ahí).
  - Se escribe solo cuando el usuario cambia la opción (o el instalador lo pide
    con `--inicio-automatico si|no`).
  - Activar desde la app también borra la marca de "desactivado" del
    Administrador de tareas (si no, no tendría efecto).

Pruebas: con la variable LEPTON_SUPRESS_REGISTRO_PRUEBAS = una subclave de
HKCU que empiece con "Software\\LeptonSupress_pruebas\\", todo se lee y escribe
ahí en lugar de las claves reales de Windows.
"""

from __future__ import annotations

import os
import sys
from dataclasses import dataclass
from typing import Optional, Tuple

NOMBRE_VALOR = "LeptonSupress"
CLAVE_RUN = r"Software\Microsoft\Windows\CurrentVersion\Run"
CLAVE_APROBADO = r"Software\Microsoft\Windows\CurrentVersion\Explorer\StartupApproved\Run"

VARIABLE_PRUEBAS = "LEPTON_SUPRESS_REGISTRO_PRUEBAS"
PREFIJO_PRUEBAS = "Software\\LeptonSupress_pruebas\\"

NOMBRE_EXE = "LeptonSupress.exe"
LARGO_MAXIMO = 260     # Microsoft: el comando no puede pasar de 260 caracteres
ARGUMENTOS = "-m lepton_supress --bandeja"

NO_INSTALADA = "Disponible cuando Lepton Supress está instalado."


class InicioNoDisponible(Exception):
    """No se puede activar (por ejemplo, la app no corre desde una instalación)."""


@dataclass
class EstadoInicio:
    registrado: bool = False                 # hay un valor en Run
    comando: Optional[str] = None
    desactivado_por_windows: bool = False    # lo apagaron en Administrador de tareas -> Inicio

    @property
    def activo(self) -> bool:
        return self.registrado and not self.desactivado_por_windows


# ----------------------------------------------------------------------------
# ¿Está instalada?
# ----------------------------------------------------------------------------
def ejecutable_instalado() -> Optional[str]:
    """Ruta de LeptonSupress.exe si la app corre desde una instalación; si no, None.

    Criterio (es como la arma el empaquetado):
      1. el programa que corre (sys.executable) se llama LeptonSupress.exe y existe;
      2. el código de la app está en  <carpeta del programa>\\..\\app\\lepton_supress
         (o sea: <instalación>\\python\\LeptonSupress.exe y <instalación>\\app\\).
    Desde el .venv de desarrollo (python.exe / pythonw.exe) da None.
    """
    exe = os.path.abspath(sys.executable or "")
    if os.path.basename(exe).lower() != NOMBRE_EXE.lower() or not os.path.isfile(exe):
        return None
    import lepton_supress
    carpeta_codigo = os.path.dirname(os.path.dirname(os.path.abspath(lepton_supress.__file__)))
    esperada = os.path.join(os.path.dirname(os.path.dirname(exe)), "app")
    if os.path.normcase(os.path.normpath(carpeta_codigo)) != os.path.normcase(os.path.normpath(esperada)):
        return None
    return exe


def esta_instalada() -> bool:
    return ejecutable_instalado() is not None


def comando_para(exe: str) -> str:
    """Comando que se registra (con comillas, por las rutas con espacios)."""
    return f'"{exe}" {ARGUMENTOS}'


# ----------------------------------------------------------------------------
# Registro
# ----------------------------------------------------------------------------
def claves() -> Tuple[str, str]:
    """(clave Run, clave StartupApproved\\Run) dentro de HKEY_CURRENT_USER."""
    base = os.environ.get(VARIABLE_PRUEBAS, "").strip().strip("\\")
    if base:
        # Protección: en pruebas solo se acepta una subclave propia de pruebas.
        if not (base + "\\").lower().startswith(PREFIJO_PRUEBAS.lower()) \
                or len(base) <= len(PREFIJO_PRUEBAS):
            raise RuntimeError(f"{VARIABLE_PRUEBAS} tiene que empezar con {PREFIJO_PRUEBAS}")
        return base + "\\Run", base + "\\StartupApproved\\Run"
    return CLAVE_RUN, CLAVE_APROBADO


def _leer_valor(clave: str, nombre: str):
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, clave, 0, winreg.KEY_READ) as k:
            return winreg.QueryValueEx(k, nombre)
    except FileNotFoundError:
        return None


def _borrar_valor(clave: str, nombre: str) -> None:
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, clave, 0, winreg.KEY_SET_VALUE) as k:
            winreg.DeleteValue(k, nombre)
    except FileNotFoundError:
        pass


def leer() -> EstadoInicio:
    """Estado real del inicio automático (solo lee)."""
    run, aprobado = claves()
    valor = _leer_valor(run, NOMBRE_VALOR)
    if valor is None:
        return EstadoInicio()
    estado = EstadoInicio(registrado=True, comando=str(valor[0]))
    marca = _leer_valor(aprobado, NOMBRE_VALOR)
    if marca is not None:
        datos = marca[0]
        if isinstance(datos, (bytes, bytearray)) and len(datos) > 0:
            estado.desactivado_por_windows = bool(datos[0] & 1)
    return estado


def activar(exe: Optional[str] = None) -> EstadoInicio:
    """Registra el inicio automático con el ejecutable instalado."""
    import winreg
    exe = exe or ejecutable_instalado()
    if not exe:
        raise InicioNoDisponible(NO_INSTALADA)
    comando = comando_para(exe)
    if len(comando) > LARGO_MAXIMO:
        raise InicioNoDisponible("La carpeta de instalación tiene una ruta demasiado larga.")
    run, aprobado = claves()
    with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, run, 0, winreg.KEY_SET_VALUE) as k:
        winreg.SetValueEx(k, NOMBRE_VALOR, 0, winreg.REG_SZ, comando)
    # Si lo habían desactivado en el Administrador de tareas, se saca esa marca.
    _borrar_valor(aprobado, NOMBRE_VALOR)
    return leer()


def desactivar() -> EstadoInicio:
    """Saca el inicio automático (y la marca del Administrador de tareas, si había)."""
    run, aprobado = claves()
    _borrar_valor(run, NOMBRE_VALOR)
    _borrar_valor(aprobado, NOMBRE_VALOR)
    return leer()


def borrar_clave_de_pruebas() -> None:
    """Borra la subclave de pruebas entera (solo si se está en modo pruebas)."""
    import winreg
    base = os.environ.get(VARIABLE_PRUEBAS, "").strip().strip("\\")
    if not base:
        return
    claves()     # valida que sea una subclave de pruebas

    def borrar(ruta: str) -> None:
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, ruta, 0,
                                winreg.KEY_READ | winreg.KEY_WRITE) as k:
                hijas = []
                i = 0
                while True:
                    try:
                        hijas.append(winreg.EnumKey(k, i))
                    except OSError:
                        break
                    i += 1
            for h in hijas:
                borrar(ruta + "\\" + h)
            winreg.DeleteKey(winreg.HKEY_CURRENT_USER, ruta)
        except FileNotFoundError:
            pass

    borrar(base)
    # La carpeta común de pruebas se borra si quedó vacía.
    comun = PREFIJO_PRUEBAS.rstrip("\\")
    try:
        winreg.DeleteKey(winreg.HKEY_CURRENT_USER, comun)
    except OSError:
        pass


# ----------------------------------------------------------------------------
# Línea de comandos (para el instalador): --inicio-automatico si|no|estado
# ----------------------------------------------------------------------------
def linea_de_comandos(pedido: str) -> int:
    """Hace lo pedido, escribe el estado final ("si" o "no") y devuelve el código.

    0 = hecho (o consultado). 1 = no se pudo (escribe el motivo).
    No abre ventanas ni arranca el audio.
    """
    try:
        if pedido == "si":
            estado = activar()
        elif pedido == "no":
            estado = desactivar()
        else:
            estado = leer()
    except InicioNoDisponible as exc:
        _escribir(f"no ({exc})")
        return 1
    except OSError as exc:
        _escribir(f"error: {exc}")
        return 1
    _escribir("si" if estado.activo else "no")
    return 0


def _escribir(texto: str) -> None:
    # Con LeptonSupress.exe (sin consola) puede no haber dónde escribir.
    if sys.stdout is not None:
        try:
            print(texto, flush=True)
        except OSError:
            pass
