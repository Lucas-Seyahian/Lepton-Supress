"""
Prueba el instalador de un solo archivo (distribucion\\Instalar Lepton Supress.exe) SIN tocar esta PC:

  - Todo en una carpeta temporal con espacios y acentos (destino, Escritorio, menú, TEMP).
  - Modo --auto (sin ventanas; respuestas fijadas por la prueba).
  - El audio de Windows se SIMULA (--simular-audio). El ayudante del micrófono es la versión de
    PRUEBA de LeptonSupressAdmin.cs (se compila acá con /define:PRUEBAS): usa dispositivos
    SIMULADOS, un setup de VB-CABLE FALSO, nunca escribe en un dispositivo real y se niega a correr
    con administrador. El instalador nunca lo eleva en pruebas (--admin) y no reinicia en --auto.
  - El inicio automático va a una clave de PRUEBA (LEPTON_SUPRESS_REGISTRO_PRUEBAS =
    HKCU\\Software\\LeptonSupress_pruebas\\<id>), que se borra al final. Se controla que no quede un
    valor "LeptonSupress" en la clave Run real (no se toca ningún otro valor de esa clave).

Uso (desde C:\\CoWork\\LeptonSupress):
    .venv\\Scripts\\python.exe empaquetado\\probar_instalador_exe.py [--exe OTRO.exe] [--solo-cable]
"""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import time
import uuid
import winreg
from pathlib import Path

AQUI = Path(__file__).resolve().parent
EXE = AQUI.parent / "distribucion" / "Instalar Lepton Supress.exe"
PAQUETE = AQUI / "terceros" / "VBCABLE_Driver_Pack46.zip"
SR = os.environ.get("SystemRoot", r"C:\Windows")
POWERSHELL = rf"{SR}\System32\WindowsPowerShell\v1.0\powershell.exe"
CSC = Path(SR) / "Microsoft.NET" / "Framework64" / "v4.0.30319" / "csc.exe"
RUN_REAL = r"Software\Microsoft\Windows\CurrentVersion\Run"
PREFIJO_PRUEBAS = "Software\\LeptonSupress_pruebas"
CLAVE_PRUEBAS = f"{PREFIJO_PRUEBAS}\\exe-{uuid.uuid4().hex[:8]}"

# Textos que la prueba espera ver (los mismos del instalador).
NOMBRE_OK = "El micrófono virtual ahora se llama «Lepton Supress»."
INICIO_SI = "Lepton Supress se va a abrir sola al prender la computadora. Se puede cambiar en Ajustes."

resultados: list[tuple[str, bool, str]] = []


def version_esperada() -> str:
    """La versión de lepton_supress\\version.py (leída como texto, igual que armar.py)."""
    import re
    texto = (AQUI.parent / "lepton_supress" / "version.py").read_text(encoding="utf-8")
    return re.search(r'^__version__\s*=\s*"([^"]*)"', texto, re.M).group(1)


def propiedades_exe(ruta: Path) -> tuple[str, str]:
    """(versión de archivo, versión de producto) de las propiedades del .exe (solo lee)."""
    ps = "$i=(Get-Item -LiteralPath $env:LEPTON_ARG).VersionInfo; $i.FileVersion + '|' + $i.ProductVersion"
    r = subprocess.run([POWERSHELL, "-NoProfile", "-Command", ps], capture_output=True, text=True,
                       env=dict(os.environ, LEPTON_ARG=str(ruta)))
    partes = r.stdout.strip().split("|")
    return (partes[0], partes[1]) if len(partes) == 2 else ("", "")


def registrar(nombre, ok, detalle=""):
    resultados.append((nombre, bool(ok), detalle))
    print(f"[{'OK ' if ok else 'MAL'}] {nombre}" + (f"  ({detalle})" if detalle else ""), flush=True)


def entorno(tmp: Path, **extra):
    env = {k: os.environ[k] for k in ("SystemRoot", "SystemDrive", "windir", "USERPROFILE", "USERNAME",
                                       "ComSpec", "PATHEXT", "NUMBER_OF_PROCESSORS", "PROCESSOR_ARCHITECTURE",
                                       "OS", "HOMEDRIVE", "HOMEPATH") if k in os.environ}
    t = tmp / "t"
    env.update(TEMP=str(t), TMP=str(t), APPDATA=str(tmp / "AppData" / "Roaming"),
               LOCALAPPDATA=str(tmp / "AppData" / "Local"), QT_QPA_PLATFORM="offscreen",
               LEPTON_SUPRESS_CANAL="lepton-prueba-exe-" + uuid.uuid4().hex[:8],
               LEPTON_SUPRESS_REGISTRO_PRUEBAS=CLAVE_PRUEBAS,
               PATH=rf"{SR}\system32;{SR};{SR}\System32\Wbem;{SR}\System32\WindowsPowerShell\v1.0")
    env.update(extra)
    return env


def correr(tmp: Path, nombre: str, args: list[str], env) -> tuple[int, str]:
    log = tmp / f"log {nombre}.txt"
    r = subprocess.run([str(EXE), "--auto", "--log", str(log)] + args, env=env, timeout=900)
    texto = log.read_text(encoding="utf-8-sig") if log.exists() else ""
    return r.returncode, texto


def archivo_kv(ruta: Path, **valores) -> Path:
    ruta.write_text("".join(f"{k}={v}\n" for k, v in valores.items()), encoding="utf-8")
    return ruta


def leer_kv(ruta: Path) -> dict:
    return dict(l.split("=", 1) for l in ruta.read_text(encoding="utf-8").splitlines() if "=" in l)


def procesos_bajo(carpeta: Path) -> list[int]:
    ps = ("Get-CimInstance Win32_Process | Where-Object { $_.ExecutablePath -and "
          "$_.ExecutablePath.StartsWith($env:LEPTON_ARG, [StringComparison]::OrdinalIgnoreCase) } | "
          "ForEach-Object { 'PID=' + $_.ProcessId }")
    r = subprocess.run([POWERSHELL, "-NoProfile", "-Command", ps], capture_output=True, text=True,
                       env=dict(os.environ, LEPTON_ARG=str(carpeta) + "\\"))
    return [int(l[4:]) for l in r.stdout.split() if l.startswith("PID=")]


def valor_reg(clave: str, nombre: str):
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, clave) as k:
            return winreg.QueryValueEx(k, nombre)[0]
    except FileNotFoundError:
        return None


def borrar_clave(ruta: str):
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, ruta, 0, winreg.KEY_READ) as k:
            hijas = []
            while True:
                try:
                    hijas.append(winreg.EnumKey(k, len(hijas)))
                except OSError:
                    break
        for h in hijas:
            borrar_clave(ruta + "\\" + h)
        winreg.DeleteKey(winreg.HKEY_CURRENT_USER, ruta)
    except FileNotFoundError:
        pass


def compilar_ayudante_prueba(destino: Path) -> Path:
    fuente = AQUI / "instalador_exe"
    exe = destino / "LeptonSupressAdmin_prueba.exe"
    r = subprocess.run([str(CSC), "/nologo", "/target:winexe", "/codepage:65001", "/define:PRUEBAS", f"/out:{exe}",
                        f"/win32manifest:{fuente / 'LeptonSupressAdmin.manifest'}", "/r:System.IO.Compression.dll",
                        str(fuente / "LeptonSupressAdmin.cs")], capture_output=True, text=True, errors="replace")
    if r.returncode != 0:
        sys.exit("No compiló el ayudante de prueba:\n" + r.stdout + r.stderr)
    return exe


def main():
    global EXE
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", help="probar otro instalador (por ejemplo, uno compilado aparte)")
    ap.add_argument("--solo-cable", action="store_true", help="solo los escenarios de VB-CABLE y el nombre")
    a = ap.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")
    if a.exe:
        EXE = Path(a.exe)
    if not EXE.is_file():
        sys.exit(f"No está {EXE}: correr antes armar.py")
    run_antes = valor_reg(RUN_REAL, "LeptonSupress")
    tmp = Path(os.environ["TEMP"]) / f"Prueba exe ñandú {uuid.uuid4().hex[:6]}"
    (tmp / "t").mkdir(parents=True)
    (tmp / "AppData" / "Roaming").mkdir(parents=True)
    (tmp / "AppData" / "Local").mkdir(parents=True)
    print(f"Carpeta de prueba: {tmp}  (instalador: {EXE.stat().st_size / 1048576:.0f} MB)")
    print(f"Clave de registro de prueba: HKCU\\{CLAVE_PRUEBAS}\n", flush=True)
    version = version_esperada()
    archivo, producto = propiedades_exe(EXE)
    registrar("0. propiedades del instalador .exe: versión de archivo y de producto",
              archivo == version + ".0" and producto == version, f"archivo {archivo!r}, producto {producto!r}")
    try:
        admin = compilar_ayudante_prueba(tmp)
        if not a.solo_cable:
            probar_completo(tmp, admin)
        probar_cable(tmp, admin)
    finally:
        for pid in procesos_bajo(tmp):
            subprocess.run(["taskkill", "/F", "/T", "/PID", str(pid)], capture_output=True)
        time.sleep(1)
        # Se guardan los registros del instalador (para revisar) y se borra todo lo demás.
        logs = Path(os.environ["TEMP"]) / "lepton-prueba-exe-registros"
        shutil.rmtree(logs, ignore_errors=True)
        logs.mkdir()
        for f in list(tmp.glob("log *.txt")) + list(tmp.glob("**/registro_admin.txt")):
            shutil.copy2(f, logs / (f.name if f.name.startswith("log ") else f"ayudante {f.parent.name}.txt"))
        print(f"Registros del instalador en: {logs}")
        shutil.rmtree(tmp, ignore_errors=True)
        print(f"\nCarpeta de prueba borrada: {not tmp.exists()}")
        borrar_clave(CLAVE_PRUEBAS)
        try:
            winreg.DeleteKey(winreg.HKEY_CURRENT_USER, PREFIJO_PRUEBAS)     # solo si quedó vacía
        except OSError:
            pass
        registrar("Z. no quedó la clave de registro de prueba", valor_reg(CLAVE_PRUEBAS + "\\Run", "LeptonSupress") is None
                  and not _existe(CLAVE_PRUEBAS))
        registrar("Z. la clave Run real no tiene un valor LeptonSupress (como antes de la prueba)",
                  valor_reg(RUN_REAL, "LeptonSupress") == run_antes, f"antes: {run_antes!r}")
    malos = [r for r in resultados if not r[1]]
    print(f"\n{len(resultados) - len(malos)} OK, {len(malos)} MAL")
    sys.exit(1 if malos else 0)


def _existe(clave: str) -> bool:
    try:
        winreg.OpenKey(winreg.HKEY_CURRENT_USER, clave).Close()
        return True
    except FileNotFoundError:
        return False


# ------------------------------------------------------------------------------------------------
def probar_completo(tmp: Path, admin: Path):
    destino = tmp / "Programs" / "LeptonSupress"
    escritorio, menu = tmp / "Escritorio", tmp / "Menú" / "Lepton Supress"
    rutas = ["--destino", str(destino), "--escritorio", str(escritorio), "--menu", str(menu)]
    env = entorno(tmp)
    disp = archivo_kv(tmp / "dispositivos completo.txt", descripcion="CABLE Output", denegar="1")
    adm = ["--admin", str(admin), "--admin-args",
           f'--instalacion "{destino}" --simular-dispositivos "{disp}"']

    # SEGURIDAD: el instalador abre la app instalada, y la app, al abrirse, lanza sola el ayudante REAL
    # para renombrar el micrófono real (en Windows 11 funciona sin administrador). Acá no se puede
    # cambiar el ayudante (va dentro del .exe), así que se deja en el APPDATA de PRUEBA la marca de la
    # app "renombrar_intentado" con la ruta de ese ayudante: la app no lo lanza.
    import json
    vj = tmp / "AppData" / "Roaming" / "LeptonSupress" / "ventana.json"
    vj.parent.mkdir(parents=True, exist_ok=True)
    ruta_ayudante = os.path.join(os.path.abspath(str(destino)), "admin", "LeptonSupressAdmin.exe")
    vj.write_text(json.dumps({"renombrar_intentado": ruta_ayudante}), encoding="utf-8")

    # ---------------------------------------------------------------- 1) instalación completa
    a = archivo_kv(tmp / "audio fabrica.txt", cable="si", nombre_de_fabrica="si", salida="Auriculares", microfono="Mic")
    t0 = time.time()
    rc, log = correr(tmp, "1 completo", rutas + ["--simular-audio", str(a), "--abrir", "si"] + adm, env)
    dur = time.time() - t0
    exe_app = destino / "python" / "LeptonSupress.exe"
    registrar("1. instalación completa desde el .exe", rc == 0 and exe_app.is_file(), f"código {rc}, {dur:.0f} s")
    accesos = [escritorio / "Lepton Supress.lnk", menu / "Lepton Supress.lnk",
               menu / "Diagnóstico de Lepton Supress.lnk", menu / "Instrucciones de Lepton Supress.lnk",
               menu / "Desinstalar Lepton Supress.lnk"]
    registrar("1. accesos directos", all(p.exists() for p in accesos),
              ", ".join(p.name for p in accesos if not p.exists()))
    registrar("1. guía PDF instalada", (destino / "Guía de Lepton Supress.pdf").is_file())
    registrar("1. ayudante instalado en admin\\LeptonSupressAdmin.exe", (destino / "admin" / "LeptonSupressAdmin.exe").is_file())
    registrar("1. progreso de descompresión", "PROGRESO 100% Preparando" in log and "PROGRESO 50%" in log)
    registrar("1. VB-CABLE ya instalado: se saltea", "VB-CABLE ya está instalado" in log and "PANTALLA [Micrófono virtual VB-CABLE]" not in log)
    registrar("1. renombra sin preguntar: primero sin elevar, y por 'acceso denegado' (3) una vez elevado",
              "Ayudante (sin elevar)" in log and "terminó con código 3" in log and "Ayudante (elevado)" in log
              and leer_kv(disp)["descripcion"] == "Lepton Supress" and "PANTALLA [Nombre del micrófono virtual]" not in log)
    registrar("1. guardó el nombre original en la instalación",
              (destino / "nombre_original_microfono.txt").read_text(encoding="utf-8").strip() == "CABLE Output"
              if (destino / "nombre_original_microfono.txt").exists() else False)
    comando = valor_reg(CLAVE_PRUEBAS + "\\Run", "LeptonSupress")
    registrar("1. inicio automático activado (clave de prueba) con --bandeja",
              comando == f'"{exe_app}" -m lepton_supress --bandeja' and "INICIO_AUTOMATICO=activado" in log
              and (destino / "inicio_automatico.txt").is_file(), str(comando))
    registrar("1. pantalla final: nombre, inicio automático y «Abrir Lepton Supress ahora»",
              "PANTALLA [Listo]" in log and NOMBRE_OK in log and INICIO_SI in log
              and "BOTONES: Abrir Lepton Supress ahora | Cerrar" in log)
    version = version_esperada()
    vtxt = destino / "version.txt"
    leida = vtxt.read_text(encoding="utf-8") if vtxt.is_file() else None
    registrar("1. version.txt en la carpeta instalada (solo el número, el de version.py)", leida == version,
              f"{leida!r}, esperada {version}")
    registrar("1. el registro y la pantalla final dicen la versión",
              f"=== Instalador de Lepton Supress {version} ===" in log
              and f"Lepton Supress quedó instalada (versión {version})." in log and "VERSION_ANTERIOR=" not in log)
    archivo, producto = propiedades_exe(destino / "admin" / "LeptonSupressAdmin.exe")
    registrar("1. propiedades del ayudante instalado: misma versión", archivo == version + ".0" and producto == version,
              f"archivo {archivo!r}, producto {producto!r}")
    r = subprocess.run([str(exe_app), "-m", "lepton_supress", "--version"], env=env, cwd=str(destino),
                       capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60)
    registrar("1. LeptonSupress.exe instalado responde --version (sin abrir nada)",
              r.returncode == 0 and (r.stdout + r.stderr).strip() == f"Lepton Supress {version}",
              f"código {r.returncode}, '{(r.stdout + r.stderr).strip()}'")
    restos = list((tmp / "t").glob("LS-*"))
    registrar("1. se borró la carpeta temporal del instalador", not restos, ", ".join(p.name for p in restos))
    # Se abrió la app (con ventana, offscreen): esperar a que esté y cerrarla limpio con --salir.
    abierta = False
    for _ in range(60):
        if procesos_bajo(destino):
            abierta = True
            break
        time.sleep(1)
    registrar("1. abrió Lepton Supress normal (LeptonSupress.exe -m lepton_supress)", abierta and "Abrir: " + str(exe_app) in log)
    cerrada = not abierta
    for _ in range(90 if abierta else 0):
        subprocess.run([str(destino / "python" / "python.exe"), "-m", "lepton_supress", "--salir"], env=env,
                       capture_output=True, timeout=60)
        time.sleep(2)
        if not procesos_bajo(destino):
            cerrada = True
            break
    registrar("1. la app se cerró sola con --salir", cerrada)
    # Control de seguridad: la app no lanzó el ayudante (las llamadas del instalador de prueba
    # llevan --instalacion; una de la app no).
    reg = destino / "registro_admin.txt"
    llamadas = [l for l in (reg.read_text(encoding="utf-8").splitlines() if reg.exists() else [])
                if "=== LeptonSupressAdmin" in l and "--instalacion" not in l]
    marca_app = json.loads(vj.read_text(encoding="utf-8")).get("renombrar_intentado") if vj.exists() else None
    registrar("1. la app instalada de prueba NO lanzó el ayudante del micrófono",
              not llamadas and marca_app == ruta_ayudante, f"llamadas: {llamadas}, marca: {marca_app!r}")

    # Reinstalar encima (actualización): respeta el inicio automático y conserva los archivos propios.
    a2 = archivo_kv(tmp / "audio lepton.txt", cable="si", nombre_lepton="si")
    rc, log = correr(tmp, "1 actualizar", rutas + ["--simular-audio", str(a2)] + adm, env)
    registrar("1. volver a instalar encima (actualizar)", rc == 0 and exe_app.is_file(), f"código {rc}")
    registrar("1. actualizar a la misma versión: la pantalla final dice la versión (sin «de X a Y»)",
              f"VERSION_ANTERIOR={version}" in log and f"Lepton Supress quedó instalada (versión {version})." in log
              and "se actualizó de la versión" not in log)
    registrar("1. actualizar: respeta el inicio automático (activado) y conserva marca y nombre original",
              "INICIO_AUTOMATICO=respetado:si" in log and INICIO_SI in log
              and (destino / "inicio_automatico.txt").is_file() and (destino / "nombre_original_microfono.txt").is_file()
              and (destino / "registro_admin.txt").is_file())
    registrar("1. actualizar: ya se llama «Lepton Supress», no llama al ayudante", "Ayudante (" not in log)

    # El usuario lo apaga desde la app (mismo comando que usa Ajustes) y vuelve a actualizar.
    r = subprocess.run([str(destino / "python" / "python.exe"), "-c",
                        "import sys; from lepton_supress.ui.inicio_windows import desactivar; desactivar()"],
                       env=env, cwd=str(destino), capture_output=True, text=True, timeout=60)
    (destino / "version.txt").write_text("0.9.0", encoding="utf-8")    # como si fuera una versión anterior
    rc, log = correr(tmp, "1 actualizar apagado", rutas + ["--simular-audio", str(a2)] + adm, env)
    registrar("1. si el usuario lo había apagado, al actualizar queda apagado",
              rc == 0 and r.returncode == 0 and "INICIO_AUTOMATICO=respetado:no" in log
              and valor_reg(CLAVE_PRUEBAS + "\\Run", "LeptonSupress") is None
              and "quedó apagado, como lo tenías" in log, f"código {rc}")
    leida = vtxt.read_text(encoding="utf-8") if vtxt.is_file() else None
    registrar("1. actualizar desde otra versión: la pantalla final dice «de la X a la Y» y queda el version.txt nuevo",
              f"Lepton Supress se actualizó de la versión 0.9.0 a la {version}." in log and leida == version,
              f"version.txt: {leida!r}")


# ------------------------------------------------------------------------------------------------
def probar_cable(tmp: Path, admin: Path):
    if not PAQUETE.is_file():
        registrar("2. hay paquete de VB-CABLE", False, str(PAQUETE))
        return
    inst = tmp / "instalación solo cable"
    inst.mkdir()
    marca = tmp / "setup falso corrió.txt"
    falso = tmp / "setup falso.cmd"
    falso.write_text("@echo off\r\necho si> \"%FALSO_MARCA%\"\r\n"
                     "if defined FALSO_AUDIO_NUEVO copy /y \"%FALSO_AUDIO_NUEVO%\" \"%FALSO_AUDIO%\" >nul\r\nexit /b 0\r\n",
                     encoding="ascii")
    paq = ["--paquete-cable", str(PAQUETE)]

    def escenario(nombre, audio, disp=None, extra=(), nuevo=None, paquete=paq):
        marca.unlink(missing_ok=True)
        (inst / "registro_admin.txt").unlink(missing_ok=True)
        (inst / "nombre_original_microfono.txt").unlink(missing_ok=True)
        f = archivo_kv(tmp / f"audio {nombre}.txt", **audio)
        d = archivo_kv(tmp / f"dispositivos {nombre}.txt", **(disp or dict(descripcion="CABLE Output")))
        e = {"FALSO_MARCA": str(marca), "FALSO_AUDIO": str(f)}
        if nuevo:
            e["FALSO_AUDIO_NUEVO"] = str(archivo_kv(tmp / f"audio {nombre} nuevo.txt", **nuevo))
        adm = ["--admin", str(admin), "--admin-args",
               f'--instalacion "{inst}" --temporal "{tmp / "t"}" --simular-dispositivos "{d}" '
               f'--setup-falso "{falso}" --espera 3']
        rc, log = correr(tmp, nombre, ["--solo-cable", "--simular-audio", str(f)] + list(paquete) + adm + list(extra),
                         entorno(tmp, **e))
        reg = (inst / "registro_admin.txt")
        return rc, log, marca.exists(), leer_kv(d), reg.read_text(encoding="utf-8") if reg.exists() else ""

    sin = dict(cable="no", salida="Auriculares Jabra", microfono="Micrófono Jabra")
    nuevo_ok = dict(cable="si", nombre_de_fabrica="si", salida="Auriculares Jabra", microfono="Micrófono Jabra")

    rc, log, corrio, d, reg = escenario("2a no instalado", sin, dict(descripcion="CABLE Output", aparece_en="2"), nuevo=nuevo_ok)
    registrar("2a. el instalador verifica SHA-256 y firma antes de abrir nada",
              "SHA-256 del paquete: BC44E897" in log and "Firma del setup: Valid|CN=BUREL VINCENT Entrepreneur individuel," in log)
    registrar("2a. pantalla propia con origen, donationware, traducción y licencia",
              all(s in log for s in ("PANTALLA [Micrófono virtual VB-CABLE]", "www.vb-cable.com",
                                      "\"VB-CABLE is a donationware, all participations are welcome.\"",
                                      "se usa gratis y su autor agradece las donaciones",
                                      "https://vb-audio.com/Services/licensing.htm", "Install Driver",
                                      "permiso de administrador una sola vez")))
    registrar("2a. UNA sola elevación: el ayudante verifica de nuevo, corre el setup (falso) y renombra",
              corrio and rc == 0 and log.count("Ayudante (") == 1 and "Ayudante (elevado)" in log
              and "--instalar-cable" in log and "SHA-256 del setup: 734C35DF" in reg
              and d["descripcion"] == "Lepton Supress")
    registrar("2a. pide reiniciar sin reiniciar e informa el nombre nuevo",
              "BOTONES: Reiniciar ahora | Más tarde" in log and "RESPUESTA: Más tarde" in log and NOMBRE_OK in log
              and "Revisá tus auriculares" not in log and "PANTALLA [Nombre del micrófono virtual]" not in log)
    registrar("2a. borró las copias temporales de VB-CABLE", not list((tmp / "t").glob("LS-*"))
              and not list((tmp / "t").glob("LeptonSupress-VBCABLE-*")))

    rc, log, corrio, d, reg = escenario("2b predeterminados cambiados", sin, nuevo=dict(
        cable="si", nombre_de_fabrica="si", salida="CABLE Input (VB-Audio Virtual Cable)",
        microfono="CABLE Output (VB-Audio Virtual Cable)"))
    registrar("2b. avisa en grande si Windows pasó el sonido al cable",
              corrio and "PANTALLA [Revisá tus auriculares] (DESTACADA)" in log
              and "Abrir configuración de sonido | Listo, sigo" in log and "Antes:   parlantes/auriculares: Auriculares Jabra" in log)

    rc, log, corrio, d, reg = escenario("2c UAC cancelado", sin, extra=["--simular-uac-cancelado"])
    registrar("2c. si se cancela el permiso: no corre nada, sigue y avisa que falta el micrófono virtual",
              rc == 0 and not corrio and "El ayudante terminó" not in log
              and "FALTA EL MICRÓFONO VIRTUAL VB-CABLE (no se dio el permiso de administrador" in log
              and "BOTONES: Abrir Lepton Supress ahora | Cerrar" in log)

    rc, log, corrio, d, reg = escenario("2d ahora no", sin, extra=["--instalar-cable", "no"])
    registrar("2d. si elige «Ahora no»: no corre nada y avisa", not corrio and "Ayudante (" not in log
              and "elegiste no instalarlo ahora" in log)

    rc, log, corrio, d, reg = escenario("2e sin paquete", sin, paquete=["--paquete-cable", str(tmp / "no existe.zip")])
    registrar("2e. instalador armado sin VB-CABLE: explica cómo conseguirlo",
              not corrio and "este instalador no trae VB-CABLE" in log and "https://vb-audio.com/Cable/" in log)

    alterado = tmp / "VBCABLE alterado.zip"
    alterado.write_bytes(PAQUETE.read_bytes() + b"x")
    rc, log, corrio, d, reg = escenario("2f paquete alterado", sin, paquete=["--paquete-cable", str(alterado)])
    registrar("2f. paquete alterado: no se abre nada", not corrio and "no es el esperado" in log and "Ayudante (" not in log
              and "PANTALLA [Micrófono virtual VB-CABLE]" not in log)

    rc, log, corrio, d, reg = escenario("2g ya se llama Lepton Supress", dict(cable="si", nombre_lepton="si"))
    registrar("2g. cable ya instalado y ya renombrado: no llama al ayudante ni pregunta nada",
              rc == 0 and not corrio and "Ayudante (" not in log and "Nombre del micrófono virtual" not in log
              and "PANTALLA [Micrófono virtual VB-CABLE]" not in log)

    rc, log, corrio, d, reg = escenario("2h no aparece tras instalar", sin, dict(existe="no"), nuevo=nuevo_ok)
    registrar("2h. instalado pero el micrófono aún no aparece (2): no es error, lo hace la app tras reiniciar",
              rc == 0 and corrio and "terminó con código 2" in log and "PANTALLA [Nombre del micrófono virtual]" not in log
              and "Después de reiniciar, Lepton Supress le va a poner al micrófono virtual el nombre «Lepton Supress»." in log)

    rc, log, corrio, d, reg = escenario("2i falla la escritura tras instalar", sin,
                                        dict(descripcion="CABLE Output", escritura="falla"), nuevo=nuevo_ok)
    registrar("2i. instalado pero falla el nombre (4): plan B con los pasos a mano",
              rc == 0 and corrio and "terminó con código 4" in log and "PANTALLA [Nombre del micrófono virtual]" in log
              and "después de reiniciar la computadora" in log and "Cambiar nombre" in log
              and "BOTONES: Reiniciar ahora | Más tarde" in log)

    rc, log, corrio, d, reg = escenario("2j renombrar, permiso cancelado", dict(cable="si", nombre_de_fabrica="si"),
                                        dict(descripcion="CABLE Output", escritura="denegada"),
                                        extra=["--simular-uac-cancelado"])
    registrar("2j. ya instalado, Windows niega sin admin (3) y se cancela el permiso: plan B, sigue bien",
              rc == 0 and "Ayudante (sin elevar)" in log and "terminó con código 3" in log
              and "PANTALLA [Nombre del micrófono virtual]" in log and "no se dio el permiso de administrador" in log
              and d["descripcion"] == "CABLE Output" and NOMBRE_OK not in log)

    rc, log, corrio, d, reg = escenario("2k renombrar sin admin", dict(cable="si", nombre_de_fabrica="si"))
    registrar("2k. ya instalado, renombra sin elevar y sin preguntar",
              rc == 0 and "Ayudante (sin elevar)" in log and "Ayudante (elevado)" not in log
              and d["descripcion"] == "Lepton Supress" and NOMBRE_OK in log
              and "PANTALLA [Nombre del micrófono virtual]" not in log)

    rc, log, corrio, d, reg = escenario("2l nombre propio", dict(cable="si"), dict(descripcion="Mi micrófono"))
    registrar("2l. el usuario le puso otro nombre: no se toca ni se pregunta",
              rc == 0 and "Ayudante (" not in log and "nombre propio" in log and d["descripcion"] == "Mi micrófono"
              and "PANTALLA [Nombre del micrófono virtual]" not in log)


if __name__ == "__main__":
    main()
