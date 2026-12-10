"""
Acceso "Diagnóstico de Lepton Supress": corre el diagnóstico de audio, lo muestra en pantalla y
guarda una copia en el Escritorio para mandarla a soporte.

    python.exe diagnostico.py            (lo que hace el acceso directo)
    python.exe diagnostico.py --probar   (solo para probar el acceso: no abre el micrófono)
"""

import ctypes
import datetime
import os
import subprocess
import sys
import uuid


def escritorio():
    """Carpeta del Escritorio real (también si está en OneDrive)."""
    try:
        class GUID(ctypes.Structure):
            _fields_ = [("d1", ctypes.c_uint32), ("d2", ctypes.c_uint16), ("d3", ctypes.c_uint16),
                        ("d4", ctypes.c_ubyte * 8)]
        u = uuid.UUID("{B4BFCC3A-DB2C-424C-B029-7FE99A87C641}")   # FOLDERID_Desktop
        g = GUID(u.fields[0], u.fields[1], u.fields[2], (ctypes.c_ubyte * 8)(*u.bytes[8:]))
        ruta = ctypes.c_wchar_p()
        if ctypes.windll.shell32.SHGetKnownFolderPath(ctypes.byref(g), 0, None, ctypes.byref(ruta)) == 0:
            valor = ruta.value
            ctypes.windll.ole32.CoTaskMemFree(ruta)
            if valor and os.path.isdir(valor):
                return valor
    except Exception:
        pass
    return os.path.expanduser("~")


def version_instalada():
    """Versión de Lepton Supress (la del código instalado; si no, la de version.txt)."""
    try:
        from lepton_supress.version import __version__
        return __version__
    except Exception:
        pass
    try:
        ruta = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "version.txt")
        with open(ruta, encoding="utf-8") as f:
            return f.read().strip() or "desconocida"
    except Exception:
        return "desconocida"


def main():
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    version = version_instalada()
    probar = "--probar" in sys.argv
    destino = os.environ.get("LEPTON_DIAGNOSTICO_CARPETA") or escritorio()
    archivo = os.path.join(destino, f"Diagnostico Lepton Supress {datetime.datetime.now():%Y-%m-%d %H-%M}.txt")
    print("Lepton Supress - diagnóstico de audio")
    print(f"Versión: {version}")
    print("Primero lista tus dispositivos de sonido. Después mide si esta computadora llega a tiempo")
    print("con cada motor (alrededor de un minuto). Al final prueba el micrófono 5 segundos")
    print("(la salida va en silencio): cuando llegue ese momento, hablá cerca del micrófono.\n")
    # --medir-motores: además del diagnóstico normal, mide si esta PC llega a tiempo con cada motor.
    args = [sys.executable, "-m", "lepton_supress.audio.diagnostico"] + (["--help"] if probar else ["--medir-motores"])
    env = dict(os.environ, PYTHONIOENCODING="utf-8")
    lineas = []
    try:
        p = subprocess.Popen(args, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, env=env,
                             text=True, encoding="utf-8", errors="replace")
        for linea in p.stdout:
            print(linea, end="", flush=True)
            lineas.append(linea)
        codigo = p.wait()
    except Exception as e:  # noqa: BLE001
        codigo = -1
        lineas.append(f"No se pudo correr el diagnóstico: {e}\n")
        print(lineas[-1])
    with open(archivo, "w", encoding="utf-8") as f:
        f.write(f"Diagnóstico de Lepton Supress - {datetime.datetime.now():%Y-%m-%d %H:%M}\n")
        f.write(f"Versión: {version}\n")
        f.write(f"Python: {sys.executable}\nCódigo de salida: {codigo}\n\n")
        f.writelines(lineas)
    print(f"\nSe guardó una copia en:\n  {archivo}")
    print("Mandale ese archivo a soporte (ver 'Instrucciones de Lepton Supress' en el menú Inicio).")
    if not probar:
        input("\nApretá Enter para cerrar esta ventana.")
    return codigo


if __name__ == "__main__":
    sys.exit(main())
