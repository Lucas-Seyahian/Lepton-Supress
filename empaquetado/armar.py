"""
Arma la distribución de Lepton Supress (carpeta autocontenida, sin instalar nada).

Uso (desde C:\\CoWork\\LeptonSupress):

    .venv\\Scripts\\python.exe empaquetado\\armar.py               carpeta + .zip + instalador .exe
    .venv\\Scripts\\python.exe empaquetado\\armar.py --sin-zip     solo la carpeta
    .venv\\Scripts\\python.exe empaquetado\\armar.py --sin-vbcable sin el paquete de VB-CABLE adentro
    .venv\\Scripts\\python.exe empaquetado\\armar.py --actualizacion
                                       instalador de ACTUALIZACIÓN (sin VB-CABLE): el que se publica
                                       en GitHub y baja la app sola (ver publicar.py)

Resultado:

    distribucion\\Instalar Lepton Supress.exe   <- instalador de un solo archivo (lleva el .zip adentro)
    distribucion\\LeptonSupress-Actualizacion-N.N.N.exe   <- (con --actualizacion) el mismo programa
                                             sin VB-CABLE; no pisa al completo y viceversa
    distribucion\\LeptonSupress\\
        Instalar Lepton Supress.cmd             <- alternativa al .exe (carpeta descomprimida)
        Desinstalar Lepton Supress.cmd
        LEEME - Instalación.txt
        Guía de Lepton Supress.pdf             <- instructivo oficial (de guia\\)
        VB-CABLE\\VBCABLE_Driver_Pack46.zip     <- paquete oficial de VB-Audio, tal cual (si está)
        programa\\                        <- lo que se copia a %LOCALAPPDATA%\\Programs\\LeptonSupress
            version.txt                  <- solo el número de versión (de lepton_supress\\version.py)
            LeptonSupress.ico            <- copia de recursos\\icono.ico (también del instalador y del ayudante)
            admin\\LeptonSupressAdmin.exe <- ayudante: instala VB-CABLE verificado y renombra el micrófono
            python\\                      <- Python 3.11 "standalone" (el que bajó uv) + paquetes
                LeptonSupress.exe        <- copia de pythonw.exe (sin consola), abre la app
                python.exe               <- con consola (diagnóstico)
                python311._pth           <- fija sys.path e ignora variables PYTHON* y el registro
                Lib\\site-packages\\       <- solo los paquetes que usa la app (recortados)
            app\\lepton_supress\\          <- código actual de la app (+ app\\recursos si existe)
            instalacion\\                 <- instalar.ps1, desinstalar.ps1, diagnostico.py
    distribucion\\LeptonSupress.zip

Siempre toma el código ACTUAL de lepton_supress\\ y recursos\\. No modifica nada fuera de
distribucion\\ (lee .uv_python\\ y .venv\\ sin tocarlos).

La versión sale de lepton_supress\\version.py (se lee como texto; tiene que ser N.N.N o el armado se
frena). Se escribe en programa\\version.txt y se le pone al instalador .exe y al ayudante (propiedades
del archivo y manifest) con un .cs chico que se genera en la carpeta temporal de compilación.
"""

from __future__ import annotations

import argparse
import ast
import datetime
import fnmatch
import os
import re
import shutil
import subprocess
import sys
import sysconfig
import time
import zipfile
from pathlib import Path

AQUI = Path(__file__).resolve().parent
RAIZ = AQUI.parent
VENV = RAIZ / ".venv"
SITE_VENV = VENV / "Lib" / "site-packages"
DIST_RAIZ = RAIZ / "distribucion"
DIST = DIST_RAIZ / "LeptonSupress"
PROG = DIST / "programa"
PY = PROG / "python"
APP = PROG / "app"

# --------------------------------------------------------------------------------------------
# Paquetes (distribuciones) que se copian. Se decidió mirando qué módulos carga de verdad la app
# (verificacion_app.py --modulos) y se valida con probar_distribucion.py.
#   - pyrnnoise: solo su rnnoise.dll + __init__ (la app no importa pyrnnoise: busca la DLL).
#   - sympy/mpmath (los carga torch), tqdm (lo carga torchaudio/df), loguru+colorama+
#     win32_setctime (registro de df), appdirs/packaging (df), typing_extensions.
#   - requests + urllib3/idna/certifi/charset_normalizer: buscar y bajar actualizaciones
#     (lepton_supress\actualizaciones.py; certifi trae los certificados para HTTPS).
#   - PyAudioWPatch (Apache-2.0; trae PortAudio compilado adentro, licencia estilo MIT):
#     "Limpiar lo que escucho" escucha el parlante de paso por loopback de WASAPI
#     (lepton_supress\llamada\backend_wasapi.py). Su LICENSE.txt viaja en su dist-info.
# NO se copian: pytest, matplotlib, av, audiolab, PIL, fontTools, pygments,
# soxr (LGPL: "Limpiar lo que escucho" usa su propio cambio de frecuencia, llamada\formato.py),
# networkx, jinja2, fsspec, filelock, smart_open, wrapt, click, humanize, setuptools/pip,
# y los módulos extra de PySide6.
# --------------------------------------------------------------------------------------------
DISTRIBUCIONES = [
    "numpy", "scipy", "torch", "torchaudio", "deepfilternet", "DeepFilterLib",
    "sounddevice", "soundfile", "cffi", "pycparser",
    "PySide6_Essentials", "shiboken6",
    "loguru", "colorama", "win32_setctime", "appdirs", "packaging", "typing_extensions",
    "sympy", "mpmath", "tqdm",
    "requests", "urllib3", "idna", "certifi", "charset_normalizer",
    "PyAudioWPatch",
]
# Distribuciones de las que se copia solo una parte.
PARCIALES = {
    "pyrnnoise": ["pyrnnoise/__init__.py", "pyrnnoise/rnnoise.dll", "pyrnnoise-*.dist-info/*"],
}

# Qué se deja de PySide6 (todo lo demás de PySide6 se descarta).
PYSIDE_MODULOS = ["QtCore", "QtGui", "QtWidgets", "QtNetwork"]
PYSIDE_CONSERVAR = [
    "PySide6/__init__.py", "PySide6/_config.py", "PySide6/_git_pyside_version.py",
    "PySide6/py.typed", "PySide6/pyside6.abi3.dll",
    "PySide6/support/*",
    "PySide6/msvcp140*.dll", "PySide6/vcruntime140*.dll", "PySide6/concrt140.dll",
    "PySide6/plugins/platforms/qwindows.dll", "PySide6/plugins/platforms/qoffscreen.dll",
    "PySide6/plugins/platforms/qminimal.dll",
    "PySide6/plugins/styles/qmodernwindowsstyle.dll",
    "PySide6/plugins/imageformats/qico.dll", "PySide6/plugins/imageformats/qgif.dll",
    "PySide6/plugins/imageformats/qjpeg.dll",
] + [f"PySide6/Qt6{m[2:]}.dll" for m in PYSIDE_MODULOS] + [f"PySide6/{m}.pyd" for m in PYSIDE_MODULOS]

# Recortes generales dentro de los paquetes copiados.
EXCLUIR_SITE = [
    "*/__pycache__/*", "*.pyc", "*.pyi", "*.lib", "*.h", "*.hpp", "*.cmake",
    "torch/include/*", "torch/bin/*", "torch/share/*",
    "torch/test/*", "*/tests/*",
    "numpy/*/tests/*", "scipy/*/tests/*",
    "shiboken6/lib/*", "shiboken6/include/*", "shiboken6/vcomp140.dll", "shiboken6/vcamp140.dll",
    "shiboken6/vccorlib140.dll",
    "_sounddevice_data/portaudio-binaries/*32bit*", "_sounddevice_data/portaudio-binaries/*arm64*",
    "_sounddevice_data/portaudio-binaries/*.dylib", "_sounddevice_data/portaudio-binaries/.github/*",
]
# Ojo: "*/tests/*" no saca torch/testing (torch lo importa al arrancar).

# Biblioteca estándar: lo que no hace falta.
EXCLUIR_STDLIB_DIRS = {"site-packages", "test", "idlelib", "tkinter", "turtledemo", "ensurepip",
                       "lib2to3", "__pycache__"}
EXCLUIR_DLLS = ["_test*.pyd", "_ctypes_test.pyd", "_tkinter.pyd", "tcl86t.dll", "tk86t.dll"]

# Runtime de Visual C++ que se pone al lado de python.exe (sacado de PySide6, que lo redistribuye).
# (msvcp140 y vcomp140 los pide torch; en esta PC salían de System32 porque está instalado el
# redistribuible de Visual C++, pero en una PC limpia podrían faltar.)
# VB-CABLE (micrófono virtual de VB-Audio): el paquete oficial se incluye TAL CUAL, sin tocarlo.
# Lo pone el coordinador en empaquetado\terceros\ (no se descarga). El instalador .exe verifica
# este mismo SHA-256 y la firma antes de abrir el setup. Con --sin-vbcable no se incluye.
VBCABLE_ZIP = AQUI / "terceros" / "VBCABLE_Driver_Pack46.zip"
VBCABLE_SHA256 = "BC44E8974191A5A2427D6C979E2DAB08DBB09925F3F435DFA2F0BA3E45B6EB90"
VBCABLE_FIRMANTE = "CN=BUREL VINCENT Entrepreneur individuel"
GUIA_PDF = RAIZ / "guia" / "Guía de Lepton Supress.pdf"
ICONO = RAIZ / "recursos" / "icono.ico"
VBCABLE_SETUP = "VBCABLE_Setup_x64.exe"
CSC = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "Microsoft.NET" / "Framework64" / "v4.0.30319" / "csc.exe"
EXE_INSTALADOR = DIST_RAIZ / "Instalar Lepton Supress.exe"
# El de actualización: nombre sin espacios ni acentos (va como adjunto de un Release de GitHub).
PREFIJO_EXE_ACTUALIZACION = "LeptonSupress-Actualizacion-"


def exe_actualizacion(version: str) -> Path:
    return DIST_RAIZ / f"{PREFIJO_EXE_ACTUALIZACION}{version}.exe"
VERSION_PY = RAIZ / "lepton_supress" / "version.py"

RUNTIME_VC = ["msvcp140.dll", "msvcp140_1.dll", "msvcp140_2.dll", "msvcp140_codecvt_ids.dll",
              "concrt140.dll", "vcruntime140.dll", "vcruntime140_1.dll", "vcomp140.dll"]


def log(*a):
    print(*a, flush=True)


def leer_version(ruta: Path = VERSION_PY) -> str:
    """La versión de lepton_supress\\version.py, leída como TEXTO (sin importar el paquete).
    Si no está o no tiene el formato N.N.N, el armado se frena con un mensaje claro."""
    try:
        texto = ruta.read_text(encoding="utf-8")
    except OSError as e:
        sys.exit(f"No se pudo leer la versión ({ruta}): {e}")
    m = re.search(r'^__version__\s*=\s*["\']([^"\']*)["\']\s*$', texto, re.M)
    if not m:
        sys.exit(f'No se encontró la línea __version__ = "N.N.N" en {ruta}.')
    version = m.group(1)
    partes = version.split(".")
    if not re.fullmatch(r"\d+\.\d+\.\d+", version) or any(int(p) > 65535 for p in partes):
        sys.exit(f'La versión "{version}" de {ruta} no es válida: tiene que ser tres números separados '
                 f'por puntos (por ejemplo 1.0.0 o 1.2.3), cada uno de 0 a 65535.')
    return version


def tamano(ruta: Path) -> int:
    if ruta.is_file():
        return ruta.stat().st_size
    return sum(f.stat().st_size for f in ruta.rglob("*") if f.is_file())


def mb(n: int) -> str:
    return f"{n / 1024 / 1024:,.0f} MB".replace(",", ".")


def python_base() -> Path:
    """La carpeta del Python standalone que usa el venv (sale de pyvenv.cfg)."""
    cfg = (VENV / "pyvenv.cfg").read_text(encoding="utf-8")
    home = next(l.split("=", 1)[1].strip() for l in cfg.splitlines() if l.startswith("home"))
    base = Path(os.path.realpath(home))
    if not (base / "python.exe").exists() or not (base / "Lib" / "os.py").exists():
        sys.exit(f"No encuentro el Python base en {base}")
    return base


def borrar(ruta: Path):
    if not ruta.exists():
        return
    assert DIST_RAIZ in ruta.resolve().parents or ruta.resolve() == DIST_RAIZ, ruta
    for intento in range(5):
        try:
            shutil.rmtree(ruta) if ruta.is_dir() else ruta.unlink()
            return
        except PermissionError:
            time.sleep(1)
    shutil.rmtree(ruta)


def copiar_python(base: Path):
    log("1) Python standalone desde", base)
    PY.mkdir(parents=True)
    for f in base.iterdir():
        if f.is_file() and f.suffix.lower() in (".exe", ".dll") or f.name == "LICENSE.txt":
            shutil.copy2(f, PY / f.name)
    shutil.copy2(base / "pythonw.exe", PY / "LeptonSupress.exe")
    (PY / "DLLs").mkdir()
    for f in (base / "DLLs").iterdir():
        if not any(fnmatch.fnmatch(f.name, p) for p in EXCLUIR_DLLS):
            shutil.copy2(f, PY / "DLLs" / f.name)

    def ignorar(carpeta, nombres):
        rel = Path(carpeta).relative_to(base / "Lib")
        fuera = [n for n in nombres if n == "__pycache__" or n.endswith(".pyc")]
        if rel == Path("."):
            fuera += [n for n in nombres if n in EXCLUIR_STDLIB_DIRS]
        return fuera

    shutil.copytree(base / "Lib", PY / "Lib", ignore=ignorar)
    (PY / "Lib" / "site-packages").mkdir()
    # sys.path fijo: rutas relativas a esta carpeta. Con este archivo Python además ignora
    # PYTHONPATH/PYTHONHOME y el registro (modo aislado), así no lo afecta otro Python instalado.
    (PY / "python311._pth").write_text(
        "Lib\nDLLs\nLib\\site-packages\n..\\app\nimport site\n", encoding="utf-8")


def archivos_de(dist: str):
    """Lista de archivos (relativos a site-packages) según el RECORD de la distribución."""
    candidatos = [d for d in SITE_VENV.glob("*.dist-info")
                  if d.name.split("-")[0].lower().replace("_", "-") == dist.lower().replace("_", "-")]
    if len(candidatos) != 1:
        sys.exit(f"No encuentro (o hay varias) {dist} en {SITE_VENV}: {candidatos}")
    record = candidatos[0] / "RECORD"
    rutas = []
    for linea in record.read_text(encoding="utf-8").splitlines():
        if not linea.strip():
            continue
        ruta = linea.rsplit(",", 2)[0].strip('"')
        if ruta.startswith(".."):
            continue           # ejecutables de Scripts\
        rutas.append(ruta.replace("\\", "/"))
    return candidatos[0].name, rutas


def excluido(ruta: str) -> bool:
    if ruta.startswith("PySide6/"):
        return not any(fnmatch.fnmatch(ruta, p) for p in PYSIDE_CONSERVAR)
    return any(fnmatch.fnmatch(ruta, p) for p in EXCLUIR_SITE)


def copiar_paquetes():
    log("2) Paquetes de Python (desde el venv, recortados)")
    destino = PY / "Lib" / "site-packages"
    total = descartado = 0
    resumen = []
    for dist in DISTRIBUCIONES + list(PARCIALES):
        nombre, rutas = archivos_de(dist)
        copiados = 0
        for r in rutas:
            origen = SITE_VENV / r
            if not origen.is_file():
                continue
            if dist in PARCIALES:
                sirve = any(fnmatch.fnmatch(r, p) for p in PARCIALES[dist]) and not r.endswith("RECORD")
            else:
                sirve = not excluido(r)
            if not sirve:
                descartado += origen.stat().st_size
                continue
            (destino / r).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(origen, destino / r)
            copiados += origen.stat().st_size
        total += copiados
        resumen.append(f"   {nombre:45s} {mb(copiados):>9s}")
    log("\n".join(resumen))
    log(f"   copiado {mb(total)}, descartado {mb(descartado)}")


def copiar_app():
    log("3) Código de la app (lepton_supress + recursos)")
    ign = shutil.ignore_patterns("__pycache__", "*.pyc", ".pytest_cache")
    shutil.copytree(RAIZ / "lepton_supress", APP / "lepton_supress", ignore=ign)
    if (RAIZ / "recursos").is_dir():
        shutil.copytree(RAIZ / "recursos", APP / "recursos", ignore=ign)
    else:
        log("   (no hay carpeta recursos\\: se sigue sin ella)")
    if not (APP / "lepton_supress" / "__main__.py").exists():
        sys.exit("Falta lepton_supress\\__main__.py: la app no se puede abrir con -m lepton_supress")


def copiar_runtime_vc():
    log("4) Runtime de Visual C++ al lado de python.exe")
    origen = SITE_VENV / "PySide6"
    for n in RUNTIME_VC:
        if (origen / n).exists():
            shutil.copy2(origen / n, PY / n)       # misma versión (14.44) que trae el Python base
    log("   " + ", ".join(RUNTIME_VC))
    # Ver sitecustomize.py: sin consola, sys.stdout/stderr no pueden quedar en None.
    shutil.copy2(AQUI / "sitecustomize.py", PY / "Lib" / "site-packages" / "sitecustomize.py")


def correr(args, **kw):
    """Corre con el Python de la distribución, con entorno limpio."""
    env = entorno_limpio()
    env.update(kw.pop("env", {}))
    r = subprocess.run([str(PY / "python.exe")] + args, env=env, capture_output=True, text=True,
                       encoding="utf-8", errors="replace", **kw)
    if r.returncode != 0:
        log(r.stdout, r.stderr)
        sys.exit(f"Falló: {args}")
    return r.stdout


def entorno_limpio():
    sr = os.environ.get("SystemRoot", r"C:\Windows")
    env = {k: os.environ[k] for k in ("SystemRoot", "SystemDrive", "windir", "TEMP", "TMP",
                                       "USERPROFILE", "USERNAME", "APPDATA", "LOCALAPPDATA",
                                       "ComSpec", "PATHEXT", "NUMBER_OF_PROCESSORS",
                                       "PROCESSOR_ARCHITECTURE", "OS", "HOMEDRIVE", "HOMEPATH")
           if k in os.environ}
    env["PATH"] = rf"{sr}\system32;{sr};{sr}\System32\Wbem;{sr}\System32\WindowsPowerShell\v1.0"
    return env


def copiar_icono():
    # El ícono oficial de la app (recursos\icono.ico, 9 medidas). Se usa para los accesos directos,
    # el instalador .exe y el ayudante de administrador.
    log("5) Ícono: recursos\\icono.ico")
    if not ICONO.is_file():
        sys.exit(f"Falta el ícono: {ICONO}")
    shutil.copy2(ICONO, PROG / "LeptonSupress.ico")


def compilar_cs(fuente: Path, salida: Path, manifest: Path, icono: Path | None, refs: list[str],
                definir: list[str] = (), extras: list[Path] = ()):
    """Compila con el csc.exe de .NET Framework 4 que trae Windows."""
    if not CSC.is_file():
        sys.exit(f"No está el compilador de C# de Windows: {CSC}")
    args = [str(CSC), "/nologo", "/target:winexe", "/optimize+", "/codepage:65001", f"/out:{salida}",
            f"/win32manifest:{manifest}"] + [f"/r:{r}" for r in refs] + [f"/define:{d}" for d in definir]
    if icono:
        args.append(f"/win32icon:{icono}")
    r = subprocess.run(args + [str(fuente)] + [str(e) for e in extras], capture_output=True, text=True,
                       errors="replace")
    if r.returncode != 0:
        log(r.stdout, r.stderr)
        sys.exit(f"No compiló {fuente.name}")


def preparar_version(carpeta: Path, version: str, manifest: Path, titulo: str,
                     espacio: str | None) -> tuple[Path, Path]:
    """Genera, en la carpeta TEMPORAL de compilación (nunca en el repositorio):
      - un .cs chico con la versión del ensamblado (propiedades del .exe: versión de archivo y de
        producto) y, si se pide `espacio`, la clase VersionLepton.Texto que usa el programa;
      - una copia del manifest con la misma versión (N.N.N.0) en assemblyIdentity.
    Devuelve (archivo .cs, manifest)."""
    cuatro = version + ".0"
    lineas = ["// Generado por armar.py al compilar. No se edita: la versión sale de lepton_supress\\version.py.",
              "using System.Reflection;",
              f'[assembly: AssemblyTitle("{titulo}")]',
              '[assembly: AssemblyProduct("Lepton Supress")]',
              f'[assembly: AssemblyVersion("{cuatro}")]',
              f'[assembly: AssemblyFileVersion("{cuatro}")]',
              f'[assembly: AssemblyInformationalVersion("{version}")]']
    if espacio:
        lineas += [f"namespace {espacio}", "{",
                   f'    static class VersionLepton {{ public const string Texto = "{version}"; }}', "}"]
    cs = carpeta / f"version_{manifest.stem}.cs"
    cs.write_text("\n".join(lineas) + "\n", encoding="utf-8")
    texto = manifest.read_text(encoding="utf-8")
    nuevo, n = re.subn(r'(<assemblyIdentity\s+version=")[^"]*(")', rf"\g<1>{cuatro}\g<2>", texto, count=1)
    if n != 1:
        sys.exit(f"No se encontró assemblyIdentity version=\"...\" en {manifest.name}.")
    man = carpeta / manifest.name
    man.write_text(nuevo, encoding="utf-8")
    return cs, man


def hacer_ayudante(version: str):
    """admin\\LeptonSupressAdmin.exe: instala VB-CABLE (verificado) y renombra el micrófono virtual."""
    log("6c) Ayudante del micrófono virtual (admin\\LeptonSupressAdmin.exe)")
    fuente = AQUI / "instalador_exe"
    (PROG / "admin").mkdir()
    tmp = Path(os.environ["TEMP"]) / f"lepton-csc-admin-{os.getpid()}"
    shutil.rmtree(tmp, ignore_errors=True)
    tmp.mkdir()
    try:
        cs, man = preparar_version(tmp, version, fuente / "LeptonSupressAdmin.manifest",
                                   "Lepton Supress - ayudante del micrófono virtual", None)
        compilar_cs(fuente / "LeptonSupressAdmin.cs", PROG / "admin" / "LeptonSupressAdmin.exe",
                    man, PROG / "LeptonSupress.ico", ["System.IO.Compression.dll"], extras=[cs])
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    log(f"   {tamano(PROG / 'admin' / 'LeptonSupressAdmin.exe') / 1024:.0f} KB (versión {version})")


def copiar_instaladores(version: str):
    log("6) Instalador, desinstalador, diagnóstico y textos")
    shutil.copytree(AQUI / "instalacion", PROG / "instalacion")
    for f in (AQUI / "lanzadores").iterdir():
        shutil.copy2(f, DIST / f.name)
    contacto = contacto_soporte()
    for txt in AQUI.glob("*.txt"):
        crudo = txt.read_bytes()
        bom = crudo.startswith(b"\xef\xbb\xbf")
        texto = crudo.decode("utf-8-sig").replace("{CONTACTO_SOPORTE}", contacto)
        for destino in (DIST / txt.name, PROG / txt.name):
            destino.write_bytes((b"\xef\xbb\xbf" if bom else b"") + texto.encode("utf-8"))
    # La guía en PDF es el instructivo oficial (la mantiene otro agente en guia\).
    if not GUIA_PDF.is_file():
        sys.exit(f"Falta la guía: {GUIA_PDF}")
    shutil.copy2(GUIA_PDF, DIST / GUIA_PDF.name)
    shutil.copy2(GUIA_PDF, PROG / GUIA_PDF.name)
    (PROG / "LEPTON_SUPRESS.txt").write_text(
        "Carpeta de programa de Lepton Supress (la usa el instalador para reconocerla).\n"
        f"Versión: {version}\n"
        f"Armado: {datetime.datetime.now():%Y-%m-%d %H:%M}\n", encoding="utf-8")
    # Solo el número (sin salto de línea): queda en la carpeta instalada y lo lee el instalador
    # al actualizar ("de la versión X a la Y").
    (PROG / "version.txt").write_bytes(version.encode("ascii"))


def sha256(ruta: Path) -> str:
    import hashlib
    h = hashlib.sha256()
    with open(ruta, "rb") as f:
        for bloque in iter(lambda: f.read(1 << 20), b""):
            h.update(bloque)
    return h.hexdigest().upper()


def firmas_de_exes(carpeta: Path) -> list[tuple[str, str, str]]:
    """(archivo, estado, firmante) de cada .exe, con Get-AuthenticodeSignature (no ejecuta nada)."""
    ps = ("Get-ChildItem -LiteralPath $env:LEPTON_ARG -Filter *.exe | ForEach-Object { "
          "$s = Get-AuthenticodeSignature -LiteralPath $_.FullName; "
          "$_.Name + '|' + $s.Status + '|' + $s.SignerCertificate.Subject }")
    r = subprocess.run(["powershell", "-NoProfile", "-Command", ps], capture_output=True, text=True,
                       encoding="utf-8", errors="replace", env=dict(os.environ, LEPTON_ARG=str(carpeta)))
    return [tuple(l.split("|", 2)) for l in r.stdout.splitlines() if l.count("|") >= 2]


def copiar_vbcable(sin_vbcable: bool) -> str:
    """Pone el paquete oficial de VB-CABLE en distribucion\\LeptonSupress\\VB-CABLE\\ (tal cual)."""
    if sin_vbcable:
        log("6b) VB-CABLE: NO se incluye (--sin-vbcable)")
        return "no incluido (--sin-vbcable)"
    if not VBCABLE_ZIP.is_file():
        log("6b) " + "!" * 70)
        log(f"    AVISO: falta {VBCABLE_ZIP}")
        log("    Se arma IGUAL, sin VB-CABLE: el instalador va a explicar cómo conseguirlo.")
        log("    " + "!" * 70)
        return "FALTA el paquete (se armó sin VB-CABLE)"
    log("6b) VB-CABLE: se incluye el paquete oficial tal cual")
    h = sha256(VBCABLE_ZIP)
    if h != VBCABLE_SHA256:
        sys.exit(f"El paquete de VB-CABLE no es el esperado: SHA-256 {h} (se esperaba {VBCABLE_SHA256}).")
    tmp = Path(os.environ["TEMP"]) / f"lepton-vbcable-{os.getpid()}"
    shutil.rmtree(tmp, ignore_errors=True)
    with zipfile.ZipFile(VBCABLE_ZIP) as z:
        z.extractall(tmp)
    try:
        firmas = firmas_de_exes(tmp)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    with zipfile.ZipFile(VBCABLE_ZIP) as z:
        import hashlib
        h_setup = hashlib.sha256(z.read(VBCABLE_SETUP)).hexdigest().upper()
    fuente = (AQUI / "instalador_exe" / "LeptonSupressAdmin.cs").read_text(encoding="utf-8")
    if f'Sha256Paquete = "{h}"' not in fuente or f'Sha256Setup = "{h_setup}"' not in fuente:
        sys.exit("Los SHA-256 escritos en LeptonSupressAdmin.cs no coinciden con el paquete de VB-CABLE "
                 f"(paquete {h}, setup {h_setup}).")
    log(f"   SHA-256 del setup ({VBCABLE_SETUP}): {h_setup} (coincide con el ayudante)")
    malas = [f for f in firmas if f[1] != "Valid" or not f[2].startswith(VBCABLE_FIRMANTE + ",")]
    if not firmas or malas:
        sys.exit(f"Firma inesperada en el paquete de VB-CABLE: {malas or 'no hay .exe'}")
    dest = DIST / "VB-CABLE"
    dest.mkdir()
    shutil.copy2(VBCABLE_ZIP, dest / VBCABLE_ZIP.name)
    lineas = [f"Paquete: {VBCABLE_ZIP.name}  (tal cual lo publica VB-Audio: www.vb-cable.com)",
              f"SHA-256: {h}", "Firmas digitales de los .exe (verificadas al armar):"]
    lineas += [f"  {n}: {e} - {s.split(',')[0]}" for n, e, s in firmas]
    lineas += ["", '"VB-CABLE is a donationware, all participations are welcome."',
               "Licencia: https://vb-audio.com/Services/licensing.htm"]
    (dest / "VB-CABLE - verificación.txt").write_text("\n".join(lineas) + "\n", encoding="utf-8")
    for l in lineas[1:2 + len(firmas) + 1]:
        log("   " + l)
    return f"incluido, SHA-256 {h}"


def hacer_exe(zip_: Path, version: str, salida: Path = EXE_INSTALADOR):
    """Instalador de un solo archivo: programa C# (compilado con el csc.exe de .NET Framework 4
    que trae Windows) + el .zip pegado al final + largo + marca "LEPTONZ1"."""
    log(f"11) Instalador .exe de un solo archivo (versión {version}): {salida.name}")
    fuente = AQUI / "instalador_exe"
    tmp = Path(os.environ["TEMP"]) / f"lepton-csc-{os.getpid()}"
    shutil.rmtree(tmp, ignore_errors=True)
    tmp.mkdir()
    try:
        prog = tmp / "instalador.exe"
        cs, man = preparar_version(tmp, version, fuente / "Instalador.manifest",
                                   "Instalar Lepton Supress", "LeptonSupressInstalador")
        compilar_cs(fuente / "Instalador.cs", prog, man, PROG / "LeptonSupress.ico",
                    ["System.IO.Compression.dll", "System.Windows.Forms.dll", "System.Drawing.dll"],
                    extras=[cs])
        borrar(salida)
        largo = zip_.stat().st_size
        with open(salida, "wb") as out:
            out.write(prog.read_bytes())
            with open(zip_, "rb") as z:
                shutil.copyfileobj(z, out, 1 << 22)
            out.write(largo.to_bytes(8, "little") + b"LEPTONZ1")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    log(f"   {salida.name}: {mb(salida.stat().st_size)}")


def revisar_imports():
    """Todo import del código de la app tiene que poder encontrarse en la distribución."""
    log("7) Revisión de imports del código de la app")
    nombres = set()
    for f in (APP / "lepton_supress").rglob("*.py"):
        arbol = ast.parse(f.read_text(encoding="utf-8"))
        for n in ast.walk(arbol):
            if isinstance(n, ast.Import):
                nombres.update(a.name.split(".")[0] for a in n.names)
            elif isinstance(n, ast.ImportFrom) and n.level == 0 and n.module:
                nombres.add(n.module.split(".")[0])
    nombres.discard("__future__")
    codigo = ("import importlib.util, sys\n"
              f"faltan = [n for n in {sorted(nombres)!r} if importlib.util.find_spec(n) is None]\n"
              "print(','.join(faltan))")
    faltan = correr(["-c", codigo]).strip()
    if faltan:
        sys.exit(f"El código de la app importa paquetes que no están en la distribución: {faltan}")
    log(f"   {len(nombres)} nombres importados, todos presentes")


def contacto_soporte() -> str:
    """El contacto de soporte se escribe en UN solo lugar: Textos.Soporte de Instalador.cs.
    Desde acá se copia a los textos (marca {CONTACTO_SOPORTE} del LEEME)."""
    fuente = (AQUI / "instalador_exe" / "Instalador.cs").read_text(encoding="utf-8")
    m = re.search(r'public const string Soporte = "([^"\\]+)";', fuente)
    if not m or not m.group(1).strip():
        sys.exit("No se encontró el contacto de soporte (Textos.Soporte) en Instalador.cs.")
    return m.group(1)


def revisar_sin_completar():
    """Falla si queda una marca "[COMPLETAR" (o {CONTACTO_SOPORTE} sin reemplazar) en lo
    distribuido o en los fuentes del instalador: el usuario nunca tiene que verla."""
    log("9b) Control: no queda ningún \"[COMPLETAR\" en lo distribuido ni en los fuentes del instalador")
    marcas = [m.encode(c) for m in ("[COMPLETAR", "{CONTACTO_SOPORTE}") for c in ("utf-8", "utf-16-le")]
    archivos = [f for f in DIST.rglob("*") if f.is_file()]
    archivos += [f for f in (AQUI / "instalador_exe").glob("*") if f.is_file()]
    archivos += [f for f in (AQUI / "instalacion").rglob("*") if f.is_file()]
    malos = []
    for f in archivos:
        datos = f.read_bytes()
        if any(m in datos for m in marcas):
            malos.append(str(f))
    if malos:
        sys.exit("Quedan textos sin completar en:\n  " + "\n  ".join(malos))
    log("   ninguno")


def revisar_nombre_viejo():
    """Falla si el nombre viejo de la app aparece en cualquier archivo distribuido."""
    log("9) Control: el nombre viejo de la app no aparece en nada de lo distribuido")
    # Busca el nombre (VozLimpia, Voz_Limpia, voz-limpia...). No cuenta la frase común
    # "voz limpia" con espacio, que aparece en textos normales de la app.
    patron = re.compile(rb"(?i)voz[_-]?limpia")
    malos = []
    for f in DIST.rglob("*"):
        if f.is_file():
            datos = f.read_bytes()
            if patron.search(datos) or patron.search(datos.replace(b"\x00", b"")):   # también UTF-16
                malos.append(str(f.relative_to(DIST)))
    if malos:
        sys.exit("El nombre viejo de la app aparece en:\n  " + "\n  ".join(malos))
    log("   ningún archivo lo contiene")


def precompilar():
    log("8) Precompilando .pyc (arranque más rápido; válidos aunque cambie la fecha del archivo)")
    correr(["-m", "compileall", "-q", "-j", "0", "--invalidation-mode", "unchecked-hash",
            str(PY / "Lib"), str(APP)])


def hacer_zip(nombre: str = "LeptonSupress.zip"):
    destino = DIST_RAIZ / nombre
    borrar(destino)
    log("10) Comprimiendo", destino)
    with zipfile.ZipFile(destino, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as z:
        for f in sorted(DIST.rglob("*")):
            if f.is_file():
                z.write(f, f.relative_to(DIST_RAIZ).as_posix())
    return destino


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--sin-zip", action="store_true", help="solo la carpeta (sin .zip ni .exe)")
    ap.add_argument("--sin-vbcable", action="store_true", help="no incluir el paquete de VB-CABLE")
    ap.add_argument("--actualizacion", action="store_true",
                    help="instalador de actualización (sin VB-CABLE): LeptonSupress-Actualizacion-N.N.N.exe")
    args = ap.parse_args()
    if args.actualizacion:
        if args.sin_zip:
            sys.exit("--actualizacion y --sin-zip no van juntos (la actualización es el .exe).")
        args.sin_vbcable = True
    sys.stdout.reconfigure(encoding="utf-8")
    t0 = time.time()
    version = leer_version()       # lo primero: si no es N.N.N, se frena sin tocar nada
    log(f"Lepton Supress, versión {version}")
    base = python_base()
    if sysconfig.get_python_version() != "3.11":
        log("Aviso: este script se probó con el Python 3.11 del venv.")
    DIST_RAIZ.mkdir(exist_ok=True)
    borrar(DIST)
    copiar_python(base)
    copiar_paquetes()
    copiar_app()
    copiar_runtime_vc()
    copiar_icono()
    copiar_instaladores(version)
    estado_cable = copiar_vbcable(args.sin_vbcable)
    hacer_ayudante(version)
    revisar_imports()
    precompilar()
    revisar_nombre_viejo()
    revisar_sin_completar()
    largo = max(len(str(f.relative_to(PROG))) for f in PROG.rglob("*"))
    log(f"   Tamaño de la carpeta: {mb(tamano(DIST))}  (ruta interna más larga: {largo} caracteres)")
    if not args.sin_zip:
        # El completo y el de actualización tienen nombres distintos (zip y .exe): uno no pisa al otro.
        salida = exe_actualizacion(version) if args.actualizacion else EXE_INSTALADOR
        z = hacer_zip("LeptonSupress-Actualizacion.zip" if args.actualizacion else "LeptonSupress.zip")
        log(f"   Zip: {mb(z.stat().st_size)}")
        hacer_exe(z, version, salida)
        # El programa del instalador guarda sus textos en UTF-16: se revisa también el .exe final.
        datos = salida.read_bytes()[:-z.stat().st_size - 16]
        if any(m.encode(c) in datos for m in ("[COMPLETAR", "{CONTACTO_SOPORTE}") for c in ("utf-8", "utf-16-le")):
            borrar(salida)
            sys.exit("El instalador .exe tiene textos sin completar: se borró.")
        if args.actualizacion:
            log(f"Instalador de ACTUALIZACIÓN: {salida}")
            log(f"   tamaño {salida.stat().st_size} bytes, SHA-256 {sha256(salida).lower()}")
            log("   Siguiente paso: empaquetado\\publicar.py (ver README, \"Cómo sacar una versión nueva\").")
    log(f"VB-CABLE: {estado_cable}")
    log(f"Versión: {version}")
    log(f"Listo en {time.time() - t0:.0f} s -> {DIST}")


if __name__ == "__main__":
    main()
