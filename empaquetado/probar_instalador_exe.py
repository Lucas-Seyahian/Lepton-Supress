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

Además (parte 3) prueba la ACTUALIZACIÓN de punta a punta, sin internet: instala con el .exe completo,
hace creer a la copia instalada que es una versión vieja, levanta un servidor en 127.0.0.1 con un
actualizacion.json de prueba y el instalador de actualización (distribucion\\LeptonSupress-Actualizacion-
N.N.N.exe, de  armar.py --actualizacion), y desde la app instalada (con su Python) busca, baja,
verifica y abre el instalador en modo --actualizar con el mismo diálogo de la app ("Actualizar ahora").
Controla que cierre la app abierta, instale encima conservando la configuración, no toque VB-CABLE ni
el nombre del micrófono virtual, vuelva a abrir la app y termine con "se actualizó a la versión X".
La app instalada de prueba usa la dirección local SOLO porque está la variable de pruebas
LEPTON_SUPRESS_ACTUALIZACION_PRUEBAS junto con LEPTON_SUPRESS_REGISTRO_PRUEBAS (ver actualizaciones.py).
Con --desde INSTALADOR_VIEJO.exe la instalación de partida es la de ese instalador (por ejemplo el 1.1.0
publicado): así se prueba la actualización con el código VIEJO de verdad buscando y bajando la nueva.
También prueba que, si se cierra la ventana del instalador mientras actualiza, vuelve a abrir la app, y
que la app al abrir borra las descargas viejas de TEMP.

"Limpiar lo que escucho" en la app instalada de prueba: con LEPTON_SUPRESS_LLAMADA_PRUEBAS=1 (vale
solo junto con la variable del registro de pruebas) usa aparatos y volumen SIMULADOS, y con
LEPTON_SUPRESS_SIN_AUDIO_REAL=1 crear el acceso real a la placa o al volumen falla (doble red).
La parte 1 la deja prendida en la configuración de prueba y controla que el proceso de la llamada
anduvo (escribió su informe) con su marca de silencio SIMULADA, nunca la real.

Uso (desde C:\\CoWork\\LeptonSupress):
    .venv\\Scripts\\python.exe empaquetado\\probar_instalador_exe.py [--exe OTRO.exe] [--solo-cable]
                                                           [--exe-actualizacion OTRO.exe] [--desde VIEJO.exe]
"""

from __future__ import annotations

import argparse
import hashlib
import json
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
EXE_ACTUALIZACION = None      # distribucion\LeptonSupress-Actualizacion-<versión>.exe (se arma en main)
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
               # "Limpiar lo que escucho": aparatos simulados y prohibido el audio real (ver arriba).
               LEPTON_SUPRESS_LLAMADA_PRUEBAS="1", LEPTON_SUPRESS_SIN_AUDIO_REAL="1",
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
    ap.add_argument("--exe-actualizacion", help="otro instalador de actualización")
    ap.add_argument("--desde", help="instalador completo VIEJO para la instalación de partida de la parte 3")
    a = ap.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")
    global EXE_ACTUALIZACION, EXE_DESDE, VERSION_VIEJA
    if a.desde:
        EXE_DESDE = Path(a.desde)
        VERSION_VIEJA = propiedades_exe(EXE_DESDE)[1]
        if not EXE_DESDE.is_file() or not VERSION_VIEJA:
            sys.exit(f"No se puede usar {EXE_DESDE} como instalador viejo")
        print(f"Parte 3 desde el instalador viejo {EXE_DESDE.name} (versión {VERSION_VIEJA})")
    EXE_ACTUALIZACION = (Path(a.exe_actualizacion) if a.exe_actualizacion else
                         AQUI.parent / "distribucion" / f"LeptonSupress-Actualizacion-{version_esperada()}.exe")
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
            probar_actualizar(tmp)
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
    # "Limpiar lo que escucho" prendido, con los aparatos SIMULADOS (llamada/simulado.py): al abrirse,
    # la app lanza el proceso de la llamada. La marca de silencio va a un archivo propio de pruebas.
    datos = vj.parent
    (datos / "config.json").write_text(json.dumps({
        "llamada_activa": True, "llamada_paso": LLAMADA_PASO, "llamada_auriculares": LLAMADA_AURICULARES}),
        encoding="utf-8")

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
    carpeta_llamada = datos / "llamada"
    informe = carpeta_llamada / "ultimo_informe.txt"
    marca_sim = carpeta_llamada / "silencio_pendiente_simulado.json"
    anduvo = esperar(lambda: informe.is_file() and LLAMADA_PASO in informe.read_text(encoding="utf-8-sig"), 120, 1)
    marca_vista = marca_sim.is_file()
    registrar("1. «Limpiar lo que escucho» se prendió sola con aparatos SIMULADOS (proceso aparte, informe escrito)",
              anduvo and marca_vista and not (carpeta_llamada / "silencio_pendiente.json").exists(),
              f"informe: {informe.is_file()}, marca simulada: {marca_vista}")
    cerrada = not abierta
    for _ in range(90 if abierta else 0):
        subprocess.run([str(destino / "python" / "python.exe"), "-m", "lepton_supress", "--salir"], env=env,
                       capture_output=True, timeout=60)
        time.sleep(2)
        if not procesos_bajo(destino):
            cerrada = True
            break
    registrar("1. la app se cerró sola con --salir", cerrada)
    registrar("1. al salir, la llamada dejó el parlante (simulado) como estaba (sin marca de silencio)",
              cerrada and not marca_sim.exists() and not (carpeta_llamada / "silencio_pendiente.json").exists())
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
# 3) Actualización de punta a punta (servidor local en 127.0.0.1, nada de internet)
# ------------------------------------------------------------------------------------------------
VERSION_VIEJA = "1.0.0"         # con --desde: la del instalador viejo
EXE_DESDE = None                # con --desde: el instalador completo viejo (instalación de partida)
# Los aparatos simulados de llamada/simulado.py (los mismos nombres).
LLAMADA_PASO = "Altavoces (Realtek(R) Audio)"
LLAMADA_AURICULARES = "Auriculares (Jabra EVOLVE 20)"

# Lo corre el Python de la app INSTALADA de prueba (LeptonSupress.exe = su pythonw): busca la versión
# nueva con el Actualizador de la app y toca "Actualizar ahora" en el mismo diálogo que ve la persona.
GUION_ACTUALIZAR = r"""
import json, sys, time, traceback
res = {}
try:
    from PySide6.QtWidgets import QApplication
    app = QApplication([])
    from lepton_supress import actualizaciones
    from lepton_supress.ui.actualizar import DialogoActualizacion
    a = actualizaciones.Actualizador.para_la_app()
    res.update(url=a.url, prefijo=a.prefijo, instalada=a.instalada, puede=a.puede_actualizar(),
               carpeta=a.carpeta_instalacion())
    r = a.revisar()
    res.update(estado=r.estado, detalle=r.detalle)
    if r.nueva is not None:
        res["nueva"] = r.nueva.version
        res["novedades"] = [list(x[1]) for x in r.nueva.novedades]
        d = DialogoActualizacion(r.nueva, a, a.puede_actualizar())
        d.show()
        res["boton_visible"] = d.boton_actualizar.isVisible()
        d.actualizar_ahora()
        t0 = time.time()
        while d.salio_bien is None and time.time() - t0 < 600:
            app.processEvents()
            time.sleep(0.05)
        res.update(salio_bien=d.salio_bien, final=d.etiqueta_final.text())
except Exception:
    res["error"] = traceback.format_exc()
with open(sys.argv[1], "w", encoding="utf-8") as f:
    json.dump(res, f, ensure_ascii=False)
"""


def sha256_archivo(ruta: Path) -> str:
    h = hashlib.sha256()
    with open(ruta, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def esperar(condicion, segundos: float, paso: float = 1.0) -> bool:
    fin = time.time() + segundos
    while time.time() < fin:
        if condicion():
            return True
        time.sleep(paso)
    return bool(condicion())


def probar_actualizar(tmp: Path):
    if EXE_ACTUALIZACION is None or not EXE_ACTUALIZACION.is_file():
        registrar("3. hay instalador de actualización (armar.py --actualizacion)", False, str(EXE_ACTUALIZACION))
        return
    sys.path.insert(0, str(AQUI.parent / "pruebas" / "ui"))
    from servidor_local_pruebas import ServidorLocal

    version = version_esperada()
    destino = tmp / "Programs act" / "LeptonSupress"
    escritorio, menu = tmp / "Escritorio act", tmp / "Menú act" / "Lepton Supress"
    rutas = ["--destino", str(destino), "--escritorio", str(escritorio), "--menu", str(menu)]
    appdata = tmp / "AppData act" / "Roaming"
    datos = appdata / "LeptonSupress"
    datos.mkdir(parents=True)
    # SEGURIDAD (igual que en la parte 1): la marca para que la app instalada de prueba NO lance el
    # ayudante real del micrófono. Y una configuración propia, para ver que se conserva.
    ruta_ayudante = os.path.join(os.path.abspath(str(destino)), "admin", "LeptonSupressAdmin.exe")
    vj = datos / "ventana.json"
    vj.write_text(json.dumps({"renombrar_intentado": ruta_ayudante}), encoding="utf-8")
    cfg = datos / "config.json"
    cfg.write_text(json.dumps({"modo": "ruido", "sensibilidad_db": 7.5, "activar_al_abrir": False,
                               "avisar_actualizaciones": True}), encoding="utf-8")
    env = entorno(tmp, APPDATA=str(appdata))

    # a) Instalar con el .exe completo (cable ya instalado y ya renombrado: no llama al ayudante).
    a = archivo_kv(tmp / "audio act.txt", cable="si", nombre_lepton="si")
    global EXE
    exe_partida = EXE_DESDE or EXE
    EXE, guardado = exe_partida, EXE
    try:
        rc, log = correr(tmp, "3 instalar", rutas + ["--simular-audio", str(a), "--abrir", "no"], env)
    finally:
        EXE = guardado
    exe_app = destino / "python" / "LeptonSupress.exe"
    registrar(f"3. instalación de partida ({exe_partida.name})", rc == 0 and exe_app.is_file(), f"código {rc}")
    if rc != 0 or not exe_app.is_file():
        return
    if EXE_DESDE is None:
        # b) Que la copia instalada se crea una versión vieja (el .pyc de version.py se borra: se
        #    compiló con "unchecked-hash" y si no, Python no relee el .py).
        vpy = destino / "app" / "lepton_supress" / "version.py"
        vpy.write_text(vpy.read_text(encoding="utf-8").replace(f'"{version}"', f'"{VERSION_VIEJA}"'), encoding="utf-8")
        for pyc in (vpy.parent / "__pycache__").glob("version.*.pyc"):
            pyc.unlink()
        (destino / "version.txt").write_text(VERSION_VIEJA, encoding="utf-8")
    r = subprocess.run([str(destino / "python" / "python.exe"), "-m", "lepton_supress", "--version"], env=env,
                       cwd=str(destino), capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60)
    registrar("3. la copia instalada dice ser la versión vieja", (r.stdout + r.stderr).strip() == f"Lepton Supress {VERSION_VIEJA}",
              (r.stdout + r.stderr).strip())

    tam, sha = EXE_ACTUALIZACION.stat().st_size, sha256_archivo(EXE_ACTUALIZACION)
    # Una versión entre la vieja y la nueva (sus novedades también se muestran).
    VERSION_INTERMEDIA = VERSION_VIEJA + ".5" if VERSION_VIEJA.count(".") == 1 else \
        ".".join(VERSION_VIEJA.split(".")[:2] + [str(int(VERSION_VIEJA.split(".")[2]) + 5)])
    # Solo si entra ESTRICTAMENTE entre la vieja y la nueva: entre versiones seguidas (por
    # ejemplo 1.2.0 -> 1.2.1) no hay lugar, y una "intermedia" mayor que la nueva sería la
    # que la app elige (y su descarga no existe). En ese caso se prueba solo con la nueva.
    def _tupla(v):
        return tuple(int(x) for x in v.split("."))
    hay_intermedia = _tupla(VERSION_VIEJA) < _tupla(VERSION_INTERMEDIA) < _tupla(version)
    if not hay_intermedia:
        print(f"   (sin versión intermedia: no hay lugar entre {VERSION_VIEJA} y {version})", flush=True)
    log_act = tmp / "log 3 actualizar.txt"
    with ServidorLocal() as srv:
        nombre = EXE_ACTUALIZACION.name
        url = f"{srv.base}descargas/v{version}/{nombre}"
        info = {"formato": 1, "versiones": [
            {"version": version, "fecha": "2026-12-14", "novedades": ["Novedad de prueba nueva."],
             "url": url, "tamano": tam, "sha256": sha}]
            + ([{"version": VERSION_INTERMEDIA, "fecha": "2026-12-01", "novedades": ["Novedad de prueba intermedia."],
                 "url": f"{srv.base}descargas/v{VERSION_INTERMEDIA}/{nombre}", "tamano": tam, "sha256": sha}]
               if hay_intermedia else [])
            + [{"version": VERSION_VIEJA, "fecha": "2026-11-01", "novedades": ["No se tiene que mostrar."],
                "url": f"{srv.base}descargas/v{VERSION_VIEJA}/{nombre}", "tamano": tam, "sha256": sha}]}
        novedades_esperadas = [["Novedad de prueba nueva."]] + (
            [["Novedad de prueba intermedia."]] if hay_intermedia else [])
        srv.rutas["/actualizacion.json"] = (200, json.dumps(info).encode("utf-8"), {})
        srv.rutas[f"/descargas/v{version}/{nombre}"] = (200, EXE_ACTUALIZACION, {})
        prueba = json.dumps({"base": srv.base, "argumentos": ["--auto", "--log", str(log_act),
                                                              "--escritorio", str(escritorio), "--menu", str(menu)]})
        env_act = dict(env, LEPTON_SUPRESS_ACTUALIZACION_PRUEBAS=prueba)

        # c) La app abierta (la que el instalador tiene que cerrar y volver a abrir).
        p_app = subprocess.Popen([str(exe_app), "-m", "lepton_supress"], env=env_act, cwd=str(destino))
        abierta = esperar(lambda: p_app.pid in procesos_bajo(destino), 60)
        time.sleep(3)
        registrar("3. la app vieja está abierta", abierta and p_app.poll() is None, f"PID {p_app.pid}")
        # La app, al abrir, puede volver a escribir la configuración completa: se compara desde acá.
        cfg_antes = json.loads(cfg.read_text(encoding="utf-8"))

        # d) Buscar, bajar, verificar y abrir el instalador, desde la app instalada.
        guion = tmp / "guion actualizar.py"
        guion.write_text(GUION_ACTUALIZAR, encoding="utf-8")
        salida = tmp / "resultado guion.json"
        t0 = time.time()
        g = subprocess.run([str(exe_app), str(guion), str(salida)], env=env_act, cwd=str(destino), timeout=900)
        res = json.loads(salida.read_text(encoding="utf-8")) if salida.exists() else {}
        registrar("3. la app instalada de prueba usa la dirección local (variable de pruebas)",
                  res.get("url") == srv.base + "actualizacion.json" and res.get("instalada") == VERSION_VIEJA
                  and res.get("puede") is True
                  and os.path.normcase(res.get("carpeta") or "") == os.path.normcase(os.path.abspath(str(destino))),
                  str({k: res.get(k) for k in ("url", "instalada", "puede", "carpeta", "error")}))
        registrar("3. ve la versión nueva y las novedades acumuladas (la más nueva arriba, sin las viejas)",
                  res.get("estado") == "nueva" and res.get("nueva") == version
                  and res.get("novedades") == novedades_esperadas
                  and res.get("boton_visible") is True, str(res.get("novedades")))
        registrar("3. bajó, verificó y abrió el instalador (diálogo de la app, «Actualizar ahora»)",
                  g.returncode == 0 and res.get("salio_bien") is True,
                  f"{res.get('final')!r} {res.get('error') or ''} ({time.time() - t0:.0f} s)")
        pedidos = [c for c, _ in srv.pedidos]
        agentes = {h.get("User-Agent") for _, h in srv.pedidos}
        registrar("3. pedidos: el json y el instalador, con User-Agent genérico y sin datos",
                  "/actualizacion.json" in pedidos and f"/descargas/v{version}/{nombre}" in pedidos
                  and agentes == {f"LeptonSupress/{VERSION_VIEJA}"}
                  and not any("Cookie" in h or "Authorization" in h for _, h in srv.pedidos), f"{pedidos} {agentes}")

        # e) Esperar a que el instalador (separado de la app) termine.
        terminado = esperar(lambda: log_act.exists() and "=== fin ===" in log_act.read_text(encoding="utf-8-sig"), 900, 2)
    log = log_act.read_text(encoding="utf-8-sig") if log_act.exists() else ""
    registrar("3. el instalador de actualización terminó", terminado, str(log_act))
    registrar("3. modo actualizar: sin VB-CABLE, sin ayudante, sin preguntas de audio",
              "MODO ACTUALIZAR" in log and "VB-CABLE" not in log.split("MODO ACTUALIZAR", 1)[-1].replace("VBCABLE", "")
              and "Ayudante (" not in log and "PANTALLA [Micrófono virtual VB-CABLE]" not in log
              and "PANTALLA [Nombre del micrófono virtual]" not in log and "PANTALLA [Revisá tus auriculares]" not in log
              and "--simular-audio" not in log)
    pantallas = [l for l in log.splitlines() if "PANTALLA [" in l]
    registrar("3. una sola pantalla al final: «Lepton Supress se actualizó a la versión X.»",
              pantallas == [l for l in log.splitlines() if "PANTALLA [Actualización lista]" in l] and len(pantallas) == 1
              and f"Lepton Supress se actualizó a la versión {version}." in log and "BOTONES: Cerrar" in log,
              " / ".join(pantallas))
    leida = (destino / "version.txt").read_text(encoding="utf-8") if (destino / "version.txt").exists() else None
    r = subprocess.run([str(destino / "python" / "python.exe"), "-m", "lepton_supress", "--version"], env=env,
                       cwd=str(destino), capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60)
    registrar("3. quedó instalada la versión nueva", leida == version and (r.stdout + r.stderr).strip() == f"Lepton Supress {version}",
              f"version.txt {leida!r}, --version {(r.stdout + r.stderr).strip()!r}")
    registrar("3. cerró la app vieja (con --salir) y respetó lo de la instalación",
              p_app.poll() is not None and f"VERSION_ANTERIOR={VERSION_VIEJA}" in log
              and "INICIO_AUTOMATICO=respetado:si" in log and (destino / "inicio_automatico.txt").is_file(),
              f"código de la app vieja: {p_app.poll()}")
    nuevos = esperar(lambda: [p for p in procesos_bajo(destino) if p != p_app.pid], 60) and \
        [p for p in procesos_bajo(destino) if p != p_app.pid]
    registrar("3. volvió a abrir Lepton Supress", bool(nuevos) and f"Abrir: {exe_app}" in log, f"PIDs {nuevos}")
    cfg_despues = json.loads(cfg.read_text(encoding="utf-8")) if cfg.exists() else {}
    # La versión nueva puede agregar campos nuevos (con sus valores de fábrica); lo de antes no cambia.
    nuevos_campos = {k: v for k, v in cfg_despues.items() if k not in cfg_antes}
    registrar("3. la configuración del usuario se mantuvo (y los campos nuevos quedan de fábrica)",
              all(cfg_despues.get(k) == v for k, v in cfg_antes.items()) and cfg_despues.get("sensibilidad_db") == 7.5
              and nuevos_campos.get("llamada_activa", False) is False,
              f"antes {cfg_antes}, después {cfg_despues}")
    accesos = [escritorio / "Lepton Supress.lnk", menu / "Lepton Supress.lnk"]
    registrar("3. accesos directos en su lugar (los de prueba)", all(p.exists() for p in accesos))
    restos = [p.name for p in (tmp / "t").glob("LS-*")]
    registrar("3. el instalador borró su carpeta temporal", not restos, ", ".join(restos))

    # e2) Si la persona cierra la ventana del instalador mientras actualiza (cuando la app ya se
    #     cerró), el instalador vuelve a abrir la app que haya.
    antes = set(procesos_bajo(destino))
    EXE, guardado = EXE_ACTUALIZACION, EXE
    try:
        rc, log_c = correr(tmp, "3 cancelado", ["--actualizar"] + rutas + ["--simular-cancelado-al-actualizar"], env)
    finally:
        EXE = guardado
    reabierta = esperar(lambda: set(procesos_bajo(destino)) - antes, 60) and (set(procesos_bajo(destino)) - antes)
    registrar("3. cerrar la ventana mientras actualiza: vuelve a abrir la app",
              rc == 1 and "Cancelado después de instalar" in log_c and f"Abrir: {exe_app}" in log_c and bool(reabierta)
              and not (set(antes) & set(procesos_bajo(destino))),
              f"código {rc}, nuevos PIDs {sorted(reabierta) if reabierta else []}")
    # La app, al abrir, borra las carpetas de descargas viejas de TEMP (LeptonSupress-actualizacion-*).
    sin_descargas = esperar(lambda: not list((tmp / "t").glob("LeptonSupress-actualizacion-*")), 60)
    registrar("3. la app al abrir borró las descargas viejas de TEMP", sin_descargas,
              ", ".join(p.name for p in (tmp / "t").glob("LeptonSupress-actualizacion-*")))

    # f) Cerrar la app nueva limpio y controlar el blindaje del ayudante.
    cerrada = esperar(lambda: (subprocess.run([str(destino / "python" / "python.exe"), "-m", "lepton_supress", "--salir"],
                                              env=env, capture_output=True, timeout=60) and False)
                      or not procesos_bajo(destino), 120, 3)
    registrar("3. la app nueva se cerró con --salir", cerrada)
    reg = destino / "registro_admin.txt"
    llamadas = [l for l in (reg.read_text(encoding="utf-8").splitlines() if reg.exists() else [])
                if "=== LeptonSupressAdmin" in l]
    marca_app = json.loads(vj.read_text(encoding="utf-8")).get("renombrar_intentado") if vj.exists() else None
    registrar("3. la app instalada de prueba NO lanzó el ayudante del micrófono",
              not llamadas and marca_app == ruta_ayudante, f"llamadas: {llamadas}, marca: {marca_app!r}")
    for pid in procesos_bajo(destino):
        subprocess.run(["taskkill", "/F", "/T", "/PID", str(pid)], capture_output=True)
    descargas = [p.name for p in (tmp / "t").glob("LeptonSupress-actualizacion-*")]
    print(f"   (carpetas de descarga que quedan para limpiar la próxima vez: {descargas})")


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
