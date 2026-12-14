"""
Prueba que distribucion\\LeptonSupress funciona copiada a otra ruta, sin nada del entorno de
desarrollo. Uso (desde C:\\CoWork\\LeptonSupress, con cualquier Python 3):

    .venv\\Scripts\\python.exe empaquetado\\probar_distribucion.py

Qué hace (todo dentro de %TEMP%\\Prueba Lepton ñandú <código>\\, que se borra al final):
  A. Copia la distribución a una carpeta con espacios y acentos.
  B. Con un entorno limpio (PATH mínimo de Windows, sin variables PYTHON*, sin el venv) corre
     verificacion_app.py con el Python de la copia: imports, cadena "calidad" y "liviano" sobre
     un WAV de prueba, lista de dispositivos, proceso de audio aparte (con placa FALSA) y la
     ventana en modo offscreen. Revisa además qué DLL y módulos se cargaron: nada puede venir
     de C:\\CoWork, y el runtime de Visual C++ no puede salir de System32.
  C. Instalador con destino alternativo (dentro de la carpeta temporal, también los accesos
     directos): instala, revisa archivos y accesos, abre la app instalada (offscreen),
     actualiza con la app abierta (se cierra sola con --salir) y prueba el plan B (un proceso
     que no responde: sin permiso no toca nada; con permiso lo termina). Prueba el acceso de
     diagnóstico (sin abrir el micrófono). Mide ms por cuadro desde LeptonSupress.exe.
     Inicio automático: lo activa la primera vez y lo respeta al actualizar (clave de registro de
     PRUEBA, ver abajo). El ayudante admin\\LeptonSupressAdmin.exe queda instalado.
  D. Desinstalador (el que quedó dentro de la carpeta instalada), con la app abierta: saca el
     inicio automático, devuelve el nombre original al micrófono (ayudante de PRUEBA con
     dispositivos simulados: nunca toca un dispositivo real), borra programa y accesos, conserva o
     borra la configuración de prueba.
  F. Actualizaciones con el Python de la copia (sin internet: servidor en 127.0.0.1): que estén
     requests/certifi (y los certificados para HTTPS) DENTRO de la copia, que la dirección real
     sea la fija y la de prueba solo se acepte con la variable del registro de pruebas, y que
     busque, baje y verifique (SHA-256 bien y mal). El instalador en modo --actualizar se prueba
     de punta a punta en probar_instalador_exe.py (parte 3).
Todas las instancias de prueba usan un canal propio (LEPTON_SUPRESS_CANAL) y la clave de registro
de prueba HKCU\\Software\\LeptonSupress_pruebas\\<id> (LEPTON_SUPRESS_REGISTRO_PRUEBAS), que se
borra al final; se controla que no quede un valor "LeptonSupress" en la clave Run real.

Opciones: --dist OTRA_CARPETA (probar otra distribución) y --solo-instalacion (solo C y D).
No usa el micrófono, no reproduce sonido, no abre ventanas en el escritorio y no toca el
Escritorio, el menú Inicio ni %LOCALAPPDATA%\\Programs del usuario.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import uuid
import winreg
from pathlib import Path

AQUI = Path(__file__).resolve().parent
RAIZ = AQUI.parent
DIST = RAIZ / "distribucion" / "LeptonSupress"
FALSOS = RAIZ / "pruebas" / "audio" / "falsos_audio.py"
PS = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32" / "WindowsPowerShell" / "v1.0" / "powershell.exe"

RESULTADOS: list[tuple[str, bool, str]] = []
CANAL = f"LSPrueba-{uuid.uuid4().hex[:8]}"
CSC = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "Microsoft.NET" / "Framework64" / "v4.0.30319" / "csc.exe"
RUN_REAL = r"Software\Microsoft\Windows\CurrentVersion\Run"
PREFIJO_PRUEBAS = "Software\\LeptonSupress_pruebas"
CLAVE_PRUEBAS = f"{PREFIJO_PRUEBAS}\\dist-{uuid.uuid4().hex[:8]}"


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


def marcar_renombrar_intentado(appdata: Path, instalacion: Path):
    """SEGURIDAD: deja en el APPDATA de PRUEBA la marca de la app "renombrar_intentado" (ventana.json)
    con la ruta del ayudante de esa instalación, así la app instalada de prueba no lo lanza al abrirse."""
    import json
    carpeta = appdata / "LeptonSupress"
    carpeta.mkdir(parents=True, exist_ok=True)
    ruta = carpeta / "ventana.json"
    datos = json.loads(ruta.read_text(encoding="utf-8")) if ruta.exists() else {}
    datos["renombrar_intentado"] = os.path.join(os.path.abspath(str(instalacion)), "admin", "LeptonSupressAdmin.exe")
    ruta.write_text(json.dumps(datos), encoding="utf-8")


def compilar_ayudante_prueba(destino: Path) -> Path:
    """Versión de PRUEBA del ayudante (dispositivos simulados; nunca escribe en uno real)."""
    fuente = AQUI / "instalador_exe"
    exe = destino / "LeptonSupressAdmin_prueba.exe"
    r = subprocess.run([str(CSC), "/nologo", "/target:winexe", "/codepage:65001", "/define:PRUEBAS", f"/out:{exe}",
                        f"/win32manifest:{fuente / 'LeptonSupressAdmin.manifest'}", "/r:System.IO.Compression.dll",
                        str(fuente / "LeptonSupressAdmin.cs")], capture_output=True, text=True, errors="replace")
    if r.returncode != 0:
        sys.exit("No compiló el ayudante de prueba:\n" + r.stdout + r.stderr)
    return exe


def version_esperada() -> str:
    """La versión de lepton_supress\\version.py (leída como texto, igual que armar.py)."""
    import re
    texto = (RAIZ / "lepton_supress" / "version.py").read_text(encoding="utf-8")
    return re.search(r'^__version__\s*=\s*"([^"]*)"', texto, re.M).group(1)


def preguntar_version(exe: Path, env, carpeta: Path) -> tuple[int, str]:
    """`<exe> -m lepton_supress --version`: (código, lo que escribió)."""
    r = subprocess.run([str(exe), "-m", "lepton_supress", "--version"], cwd=str(carpeta), env=env,
                       capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60)
    return r.returncode, (r.stdout + r.stderr).strip()


def registrar(nombre, ok, detalle=""):
    RESULTADOS.append((nombre, ok, detalle))
    print(f"[{'OK' if ok else 'FALLA'}] {nombre}" + (f": {detalle}" if detalle else ""), flush=True)


def entorno_limpio(tmp: Path, **extra):
    sr = os.environ.get("SystemRoot", r"C:\Windows")
    env = {k: os.environ[k] for k in ("SystemRoot", "SystemDrive", "windir", "USERPROFILE",
                                       "USERNAME", "LOCALAPPDATA", "ComSpec", "PATHEXT",
                                       "NUMBER_OF_PROCESSORS", "PROCESSOR_ARCHITECTURE", "OS",
                                       "HOMEDRIVE", "HOMEPATH", "USERDOMAIN", "COMPUTERNAME")
           if k in os.environ}
    env["PATH"] = rf"{sr}\system32;{sr};{sr}\System32\Wbem;{sr}\System32\WindowsPowerShell\v1.0"
    env["TEMP"] = env["TMP"] = str(tmp / "temp")
    env["APPDATA"] = str(tmp / "appdata")       # la config de prueba no va a la del usuario
    env["QT_QPA_PLATFORM"] = "offscreen"        # nunca ventanas en el escritorio
    env["LEPTON_SUPRESS_CANAL"] = CANAL         # no choca con una Lepton Supress abierta de verdad
    env["LEPTON_SUPRESS_REGISTRO_PRUEBAS"] = CLAVE_PRUEBAS   # el inicio automático no va a la clave Run real
    # "Limpiar lo que escucho" de la app abierta en estas pruebas: aparatos y volumen SIMULADOS
    # (vale solo junto con la variable del registro de pruebas; ver llamada/simulado.py).
    env["LEPTON_SUPRESS_LLAMADA_PRUEBAS"] = "1"
    env.update(extra)
    assert not any(k.upper().startswith("PYTHON") for k in env)
    return env


def ps(args, env, timeout=600):
    r = subprocess.run([str(PS), "-NoProfile", "-ExecutionPolicy", "Bypass"] + args, env=env,
                       capture_output=True, text=True, encoding="utf-8", errors="replace",
                       timeout=timeout)
    return r.returncode, r.stdout + r.stderr


def leer_acceso(lnk: Path, env) -> dict:
    # (Con -Command no llegan argumentos en $args: la ruta va por una variable de entorno.)
    codigo = ("$s=(New-Object -ComObject WScript.Shell).CreateShortcut($env:LEPTON_ARG);"
              "[Console]::OutputEncoding=[Text.Encoding]::UTF8;"
              "@{t=$s.TargetPath;a=$s.Arguments;w=$s.WorkingDirectory;i=$s.IconLocation} | ConvertTo-Json")
    rc, out = ps(["-Command", codigo], dict(env, LEPTON_ARG=str(lnk)))
    return json.loads(out[out.index("{"):]) if rc == 0 and "{" in out else {}


def procesos_en(carpeta: Path, env) -> list[int]:
    codigo = ("$c=$env:LEPTON_ARG.TrimEnd('\\')+'\\'; Get-Process | Where-Object { try { $_.Path -and "
              "$_.Path.StartsWith($c,[StringComparison]::OrdinalIgnoreCase) } catch { $false } } | "
              "ForEach-Object { 'PID=' + $_.Id }")
    rc, out = ps(["-Command", codigo], dict(env, LEPTON_ARG=str(carpeta)))
    return [int(x[4:]) for x in out.split() if x.startswith("PID=") and x[4:].isdigit()]


def esperar(cond, segundos, paso=0.5):
    limite = time.monotonic() + segundos
    while time.monotonic() < limite:
        if cond():
            return True
        time.sleep(paso)
    return cond()


def prueba_portable(tmp: Path, copia: Path):
    py = copia / "programa" / "python" / "python.exe"
    herramientas = tmp / "herramientas"
    herramientas.mkdir()
    shutil.copy2(AQUI / "verificacion_app.py", herramientas)
    shutil.copy2(FALSOS, herramientas)
    trabajo = tmp / "trabajo"
    env = entorno_limpio(tmp)
    modulos = trabajo / "modulos.json"
    resultado = trabajo / "resultado.json"
    t0 = time.time()
    r = subprocess.run([str(py), str(herramientas / "verificacion_app.py"), "--trabajo", str(trabajo),
                        "--falsos", str(herramientas), "--modulos", str(modulos),
                        "--resultado", str(resultado)],
                       env=env, cwd=str(tmp), capture_output=True, text=True, encoding="utf-8",
                       errors="replace", timeout=1500)
    print(r.stdout[-6000:])
    if r.returncode != 0:
        print(r.stderr[-4000:])

    # El proceso de audio lanzado desde LeptonSupress.exe (sin consola, como en el uso real).
    sin_consola = trabajo / "resultado_sin_consola.json"
    r2 = subprocess.run([str(py.with_name("LeptonSupress.exe")), str(herramientas / "verificacion_app.py"),
                         "--trabajo", str(trabajo / "sin consola"), "--falsos", str(herramientas),
                         "--solo", "cadena,trabajador,rendimiento", "--resultado", str(sin_consola)],
                        env=env, cwd=str(tmp), timeout=900)
    pasos = json.loads(sin_consola.read_text(encoding="utf-8"))["resultados"] if sin_consola.exists() else []
    for paso in pasos:
        registrar(f"B. sin consola (LeptonSupress.exe): {paso['paso']}", paso["ok"],
                  paso["detalle"] if paso["ok"] else paso["detalle"].strip().splitlines()[-1])
    registrar("B. sin consola (LeptonSupress.exe): terminó bien", r2.returncode == 0 and len(pasos) == 8,
              f"código {r2.returncode}")
    if resultado.exists():
        for paso in json.loads(resultado.read_text(encoding="utf-8"))["resultados"]:
            registrar(f"B. {paso['paso']}", paso["ok"],
                      paso["detalle"] if paso["ok"] else paso["detalle"].strip().splitlines()[-1])
    registrar("B. verificación completa", r.returncode == 0, f"{time.time() - t0:.0f} s")
    if not modulos.exists():
        registrar("B. DLL y módulos cargados", False, "no se generó la lista")
        return
    datos = json.loads(modulos.read_text(encoding="utf-8"))
    raiz = str(RAIZ).lower()
    fuera = [d for d in datos["dlls"] if d.lower().startswith(raiz)]
    fuera += [f for f in datos["modulos"].values() if f and f.lower().startswith(raiz)]
    registrar("B. nada se carga desde C:\\CoWork", not fuera, "; ".join(fuera[:5]))
    sistema = [d for d in datos["dlls"] if "\\system32\\" in d.lower() and any(
        k in os.path.basename(d).lower() for k in ("msvcp140", "vcruntime140", "concrt140", "vcomp140"))]
    registrar("B. runtime de Visual C++ tomado de la carpeta (no de System32)", not sistema,
              "; ".join(sistema) or "msvcp140/vcruntime140/vcomp140/concrt140 desde la carpeta")
    propias = sorted({os.path.basename(d) for d in datos["dlls"] if "\\system32\\" in d.lower()})
    print("   DLL de System32 que se usan:", ", ".join(propias))


LIMITE_PCT_CALIDAD = 2.0     # % de cuadros de "calidad" sobre 10 ms que hace fallar la prueba


def leer_medicion(texto: str) -> dict:
    """Saca de la salida de `diagnostico --solo-motores` la tabla y los controles."""
    import re
    datos = {"motores": {}}
    for m in re.finditer(r"^\s+(calidad|liviano)\s+([\d.]+)ms\s+([\d.]+)ms\s+([\d.]+)ms\s+([\d.]+)%\s+([\d.]+) s",
                         texto, re.M):
        datos["motores"][m.group(1)] = dict(mediana=float(m.group(2)), p99=float(m.group(3)),
                                            max=float(m.group(4)), pct10=float(m.group(5)),
                                            carga=float(m.group(6)))
    m = re.search(r"Sin freno de energía:\s*(.+)", texto)
    datos["sin_freno"] = m.group(1).strip() if m else "?"
    m = re.search(r"MMCSS 'Pro Audio'.*?:\s*(.+)", texto)
    datos["mmcss"] = m.group(1).strip() if m else "?"
    m = re.search(r"Prioridad del proceso:\s*(.+)", texto)
    datos["prioridad"] = m.group(1).strip() if m else "?"
    return datos


def prueba_medicion_motores(tmp: Path, copia: Path):
    """Medición a ritmo real (diagnostico --solo-motores: sin micrófono ni salida)."""
    py = copia / "programa" / "python"
    env = entorno_limpio(tmp)
    herramientas = tmp / "herramientas"
    shutil.copy2(AQUI / "capturar_salida.py", herramientas)
    formas = {
        "LeptonSupress.exe (sin consola)": [str(py / "LeptonSupress.exe"), str(herramientas / "capturar_salida.py"),
                                            str(tmp / "medicion_sin_consola.txt"), "lepton_supress.audio.diagnostico",
                                            "--solo-motores"],
        "python.exe (con consola)": [str(py / "python.exe"), "-m", "lepton_supress.audio.diagnostico",
                                     "--solo-motores"],
    }
    for nombre, args in formas.items():
        r = subprocess.run(args, env=env, cwd=str(tmp), capture_output=True, text=True, encoding="utf-8",
                           errors="replace", timeout=600)
        texto = r.stdout + r.stderr
        if nombre.startswith("LeptonSupress"):
            archivo = tmp / "medicion_sin_consola.txt"
            texto = archivo.read_text(encoding="utf-8") if archivo.exists() else texto
        print(f"--- medición de motores, {nombre} ---\n{texto.strip()}\n", flush=True)
        d = leer_medicion(texto)
        cal, liv = d["motores"].get("calidad"), d["motores"].get("liviano")
        tabla = "; ".join(f"{k}: mediana {v['mediana']:.2f} ms, p99 {v['p99']:.2f}, máx {v['max']:.2f}, "
                          f"{v['pct10']:.1f}% > 10 ms" for k, v in d["motores"].items())
        registrar(f"E. medición de motores, {nombre}: tabla",
                  cal is not None and liv is not None, tabla or texto.strip()[-300:])
        registrar(f"E. {nombre}: 'calidad' con ≤ {LIMITE_PCT_CALIDAD:g}% de cuadros sobre 10 ms",
                  cal is not None and cal["pct10"] <= LIMITE_PCT_CALIDAD,
                  f"{cal['pct10']:.1f}%" if cal else "sin dato")
        registrar(f"E. {nombre}: sin freno de energía y MMCSS",
                  d["sin_freno"] == "sí" and d["mmcss"] == "sí",
                  f"sin freno: {d['sin_freno']}, MMCSS: {d['mmcss']}, prioridad: {d['prioridad']}")


GUION_ACTUALIZACIONES = r"""
import hashlib, json, os, sys
res = {}
import requests, certifi, urllib3, idna, charset_normalizer
res["modulos"] = {m.__name__: os.path.abspath(m.__file__) for m in (requests, certifi, urllib3, idna, charset_normalizer)}
res["certificados"] = os.path.abspath(certifi.where())
res["certificados_existe"] = os.path.isfile(certifi.where())
from lepton_supress import actualizaciones as act
base = os.environ.pop("LEPTON_PRUEBA_BASE")
registro = os.environ.pop("LEPTON_SUPRESS_REGISTRO_PRUEBAS")
res["sin_variable"] = act.Actualizador.para_la_app().url
os.environ[act.VARIABLE_PRUEBAS] = json.dumps({"base": base})
res["sin_registro"] = act.Actualizador.para_la_app().url
os.environ["LEPTON_SUPRESS_REGISTRO_PRUEBAS"] = registro
a = act.Actualizador.para_la_app()
res["con_todo"] = a.url
r = a.revisar()
res["estado"] = r.estado
if r.nueva:
    ruta = a.descargar(r.nueva.publicada)
    res["bajado_ok"] = act.verificar(ruta, r.nueva.publicada) and ruta.startswith(os.environ["TEMP"])
    malo = act.VersionPublicada(**{**r.nueva.publicada.__dict__, "sha256": "0" * 64})
    try:
        a.descargar(malo)
        res["sha_malo"] = "lo aceptó"
    except act.ErrorDescarga as e:
        res["sha_malo"] = e.mensaje
print("RESULTADO=" + json.dumps(res, ensure_ascii=True))
"""


def prueba_actualizaciones(tmp: Path, copia: Path):
    import hashlib
    sys.path.insert(0, str(RAIZ / "pruebas" / "ui"))
    from servidor_local_pruebas import ServidorLocal
    cuerpo = os.urandom(2 * 1024 * 1024)
    guion = tmp / "guion actualizaciones.py"
    guion.write_text(GUION_ACTUALIZACIONES, encoding="utf-8")
    with ServidorLocal() as srv:
        url = f"{srv.base}descargas/v99.0.0/LeptonSupress-Actualizacion-99.0.0.exe"
        info = {"formato": 1, "versiones": [{"version": "99.0.0", "fecha": "2026-12-14", "novedades": ["Prueba."],
                                             "url": url, "tamano": len(cuerpo),
                                             "sha256": hashlib.sha256(cuerpo).hexdigest()}]}
        srv.rutas["/actualizacion.json"] = (200, json.dumps(info).encode(), {})
        srv.rutas["/descargas/v99.0.0/LeptonSupress-Actualizacion-99.0.0.exe"] = (200, cuerpo, {})
        env = entorno_limpio(tmp, LEPTON_PRUEBA_BASE=srv.base)
        r = subprocess.run([str(copia / "programa" / "python" / "python.exe"), str(guion)], env=env,
                           cwd=str(copia / "programa"), capture_output=True, text=True, encoding="utf-8",
                           errors="replace", timeout=300)
    linea = next((l for l in r.stdout.splitlines() if l.startswith("RESULTADO=")), None)
    res = json.loads(linea[len("RESULTADO="):]) if linea else {}
    if not res:
        registrar("F. actualizaciones con el Python de la copia", False, (r.stdout + r.stderr)[-800:])
        return
    adentro = lambda ruta: os.path.normcase(ruta).startswith(os.path.normcase(str(copia)))
    registrar("F. requests, certifi, urllib3, idna y charset_normalizer salen de la copia",
              all(adentro(v) for v in res["modulos"].values()), str(res["modulos"]))
    registrar("F. los certificados para HTTPS (certifi) están en la copia",
              res["certificados_existe"] and adentro(res["certificados"]), res["certificados"])
    real = "https://raw.githubusercontent.com/Lucas-Seyahian/Lepton-Supress/main/actualizacion.json"
    registrar("F. sin variable de prueba, o sin la del registro de pruebas: la dirección real fija",
              res["sin_variable"] == real and res["sin_registro"] == real)
    registrar("F. con las dos variables: la dirección local de prueba", res["con_todo"] == srv.base + "actualizacion.json")
    registrar("F. busca, baja y verifica la versión nueva", res.get("estado") == "nueva" and res.get("bajado_ok") is True,
              str({k: res.get(k) for k in ("estado", "bajado_ok")}))
    registrar("F. con el SHA-256 equivocado no la acepta",
              res.get("sha_malo") == "La descarga llegó incompleta o dañada. Probá de nuevo más tarde.", str(res.get("sha_malo")))
    pedidos = [c for c, _ in srv.pedidos]
    registrar("F. solo se habló con el servidor local de prueba",
              set(pedidos) <= {"/actualizacion.json", "/descargas/v99.0.0/LeptonSupress-Actualizacion-99.0.0.exe"}, str(pedidos))


def prueba_instalacion(tmp: Path, copia: Path):
    destino = tmp / "Programas ñandú" / "LeptonSupress"
    escritorio = tmp / "Escritorio de prueba"
    menu = tmp / "Menú Inicio" / "Lepton Supress"
    config = tmp / "appdata" / "LeptonSupress"
    env = entorno_limpio(tmp)
    comunes = ["-Destino", str(destino), "-CarpetaEscritorio", str(escritorio), "-CarpetaMenu", str(menu)]
    instalar = ["-File", str(copia / "programa" / "instalacion" / "instalar.ps1")] + comunes + ["-SinPreguntas"]
    marcar_renombrar_intentado(tmp / "appdata", destino)

    rc, out = ps(instalar, env)
    exe = destino / "python" / "LeptonSupress.exe"
    registrar("C. instalar", rc == 0 and exe.exists() and (destino / "LEPTON_SUPRESS.txt").exists(),
              f"código {rc}" + ("" if rc == 0 else f" | {out.strip()[-500:]}"))
    version = version_esperada()
    vtxt = destino / "version.txt"
    leida = vtxt.read_text(encoding="utf-8") if vtxt.is_file() else None
    registrar("C. version.txt en la carpeta instalada, solo con el número (el de version.py)",
              leida == version and f"VERSION={version}" in out.splitlines() and "VERSION_ANTERIOR=" not in out,
              f"version.txt: {leida!r}, esperada {version}; salida: "
              + " / ".join(l for l in out.splitlines() if l.startswith("VERSION")))
    rc_v, texto_v = preguntar_version(exe, env, destino)
    registrar("C. LeptonSupress.exe instalado responde --version (sin abrir nada)",
              rc_v == 0 and texto_v == f"Lepton Supress {version}" and not procesos_en(destino, env),
              f"código {rc_v}, '{texto_v}'")
    accesos = {
        "escritorio": escritorio / "Lepton Supress.lnk",
        "menu": menu / "Lepton Supress.lnk",
        "diagnostico": menu / "Diagnóstico de Lepton Supress.lnk",
        "instrucciones": menu / "Instrucciones de Lepton Supress.lnk",
        "desinstalar": menu / "Desinstalar Lepton Supress.lnk",
    }
    faltan = [k for k, v in accesos.items() if not v.exists()]
    registrar("C. accesos directos creados", not faltan, ", ".join(faltan))
    a = leer_acceso(accesos["escritorio"], env)
    ok = (a.get("t", "").lower() == str(exe).lower() and a.get("a") == "-m lepton_supress"
          and a.get("w", "").lower() == str(destino).lower()
          and a.get("i", "").lower().startswith(str(destino / "LeptonSupress.ico").lower()))
    registrar("C. acceso del Escritorio: LeptonSupress.exe (sin consola) -m lepton_supress, con ícono", ok, str(a))
    d = leer_acceso(accesos["desinstalar"], env)
    registrar("C. acceso de desinstalar", "desinstalar.ps1" in d.get("a", ""), d.get("a", ""))
    comando = valor_reg(CLAVE_PRUEBAS + "\\Run", "LeptonSupress")
    registrar("C. inicio automático activado la primera vez (clave de prueba), con --bandeja",
              comando == f'"{exe}" -m lepton_supress --bandeja' and "INICIO_AUTOMATICO=activado" in out
              and (destino / "inicio_automatico.txt").is_file(), str(comando))
    registrar("C. ayudante instalado en admin\\LeptonSupressAdmin.exe", (destino / "admin" / "LeptonSupressAdmin.exe").is_file())
    g = leer_acceso(accesos["instrucciones"], env)
    guia = destino / "Guía de Lepton Supress.pdf"
    registrar("C. acceso de instrucciones: abre la guía PDF instalada",
              g.get("t", "").lower() == str(guia).lower() and guia.is_file(), g.get("t", ""))

    # Diagnóstico (modo --probar: no abre el micrófono).
    carpeta_diag = tmp / "diagnostico"
    carpeta_diag.mkdir()
    r = subprocess.run([str(destino / "python" / "python.exe"), str(destino / "instalacion" / "diagnostico.py"),
                        "--probar"], env=entorno_limpio(tmp, LEPTON_DIAGNOSTICO_CARPETA=str(carpeta_diag)),
                       capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=120)
    informes = list(carpeta_diag.glob("Diagnostico Lepton Supress *.txt"))
    contenido = informes[0].read_text(encoding="utf-8") if informes else ""
    registrar("C. acceso de diagnóstico (en modo prueba)", r.returncode == 0 and "--medir-motores" in contenido,
              f"código {r.returncode}, informe: {informes[0].name if informes else 'NO'}")
    en_pantalla = r.stdout.splitlines()[:2]
    registrar("C. el diagnóstico dice la versión al principio (en pantalla y en el informe)",
              f"Versión: {version}" in contenido.splitlines()[:2] and f"Versión: {version}" in en_pantalla,
              " | ".join(contenido.splitlines()[:2]) + " || " + " | ".join(en_pantalla))

    # Abrir la app instalada como lo hace el acceso directo (pero offscreen).
    app = subprocess.Popen([str(exe), "-m", "lepton_supress"], cwd=str(destino), env=env)
    esperar(lambda: bool(procesos_en(destino, env)) or app.poll() is not None, 20)
    time.sleep(10)      # que termine de arrancar (si fallara al abrir, ya habría terminado)
    # Una segunda instancia tiene que encontrar a la primera (prueba que llegó a escuchar).
    codigo = ("from PySide6.QtCore import QCoreApplication; from lepton_supress.ui.instancia import InstanciaUnica;"
              "a = QCoreApplication([]); print('OTRA' if InstanciaUnica().avisar_a_la_otra(3000) else 'SOLA')")
    r = subprocess.run([str(destino / "python" / "python.exe"), "-c", codigo], env=env,
                       capture_output=True, text=True, timeout=60)
    registrar("C. la app instalada abre (offscreen, sin consola) y responde como instancia única",
              app.poll() is None and r.stdout.strip() == "OTRA",
              f"pid {app.pid}, respuesta: {r.stdout.strip() or r.stderr.strip()[-200:]}, "
              f"procesos en la carpeta: {procesos_en(destino, env)}")

    # Actualizar con la app abierta: el instalador le pide que se cierre sola (--salir), sin
    # preguntar ni forzar (-SinPreguntas, SIN -CerrarSinPreguntar).
    marca = destino / "app" / "sobrante_de_version_vieja.txt"
    marca.write_text("x", encoding="utf-8")
    vtxt.write_text("0.9.0", encoding="utf-8")      # como si lo instalado fuera una versión anterior
    t0 = time.time()
    rc, out = ps(instalar, env)
    cerrada = esperar(lambda: app.poll() is not None, 15)
    leida = vtxt.read_text(encoding="utf-8") if vtxt.is_file() else None
    registrar("C. actualizar: informa de qué versión a cuál y deja el version.txt nuevo",
              "VERSION_ANTERIOR=0.9.0" in out.splitlines() and f"VERSION={version}" in out.splitlines()
              and leida == version, f"version.txt: {leida!r}")
    registrar("C. actualizar con la app abierta: se cierra sola con --salir (sin forzar) y actualiza",
              rc == 0 and cerrada and app.returncode == 0 and not marca.exists() and exe.exists()
              and not procesos_en(destino, env) and "INICIO_AUTOMATICO=respetado:si" in out,
              f"código {rc}, la app terminó con código {app.returncode} (0 = salió sola), "
              f"sobrante borrado: {not marca.exists()}, {time.time() - t0:.0f} s"
              + ("" if rc == 0 else f" | {out.strip()[-400:]}"))
    if app.poll() is None:
        app.kill()

    # Plan B: un proceso de la carpeta que NO responde a --salir (simulado con python.exe dormido).
    def colgado():
        return subprocess.Popen([str(destino / "python" / "python.exe"), "-c", "import time; time.sleep(300)"],
                                cwd=str(destino), env=env)
    p = colgado()
    time.sleep(2)
    rc, out = ps(instalar, env)
    registrar("C. plan B: si no se cierra sola y no hay permiso, no toca nada", rc == 2 and p.poll() is None,
              f"código {rc}")
    rc, out = ps(instalar + ["-CerrarSinPreguntar"], env)
    registrar("C. plan B: con permiso, termina el proceso y actualiza",
              rc == 0 and esperar(lambda: p.poll() is not None, 10), f"código {rc}")
    if p.poll() is None:
        p.kill()

    # Control de seguridad: la app de prueba no lanzó el ayudante (la marca sigue igual y el
    # ayudante no anotó ninguna llamada).
    import json
    vj = tmp / "appdata" / "LeptonSupress" / "ventana.json"
    marca_app = json.loads(vj.read_text(encoding="utf-8")).get("renombrar_intentado") if vj.exists() else None
    reg_admin = destino / "registro_admin.txt"
    llamadas = reg_admin.read_text(encoding="utf-8") if reg_admin.exists() else ""
    registrar("C. la app instalada de prueba NO lanzó el ayudante del micrófono",
              marca_app == os.path.join(os.path.abspath(str(destino)), "admin", "LeptonSupressAdmin.exe")
              and "--renombrar-microfono" not in llamadas, f"marca: {marca_app!r}")

    # Desinstalar (con la app abierta) con el script que quedó DENTRO de la carpeta instalada.
    config.mkdir(parents=True, exist_ok=True)
    (config / "config.json").write_text("{}", encoding="utf-8")
    otro = escritorio / "Otro programa.lnk"        # un acceso ajeno: no se tiene que borrar
    otro.write_bytes(b"")
    app = subprocess.Popen([str(exe), "-m", "lepton_supress"], cwd=str(destino), env=env)
    esperar(lambda: bool(procesos_en(destino, env)) or app.poll() is not None, 20)
    time.sleep(8)
    abierta = app.poll() is None
    # Como si el instalador hubiera renombrado el micrófono: archivo con el nombre original y
    # dispositivo SIMULADO llamado "Lepton Supress".
    (destino / "nombre_original_microfono.txt").write_text("CABLE Output\n", encoding="utf-8")
    disp = tmp / "dispositivos simulados.txt"
    disp.write_text("descripcion=Lepton Supress\n", encoding="utf-8")
    env_d = dict(env, LEPTON_ADMIN_ARGS_PRUEBA=f'--instalacion "{destino}" --simular-dispositivos "{disp}"')
    inicio_antes = valor_reg(CLAVE_PRUEBAS + "\\Run", "LeptonSupress")
    rc, out = ps(["-File", str(destino / "instalacion" / "desinstalar.ps1")] + comunes +
                 ["-CarpetaConfig", str(config), "-SinPreguntas", "-RestaurarNombre",
                  "-AdminDePrueba", str(AYUDANTE_PRUEBA)], env_d)
    nombre = dict(l.split("=", 1) for l in disp.read_text(encoding="utf-8").splitlines() if "=" in l).get("descripcion")
    registrar("D. desinstalar saca el inicio automático", inicio_antes is not None
              and valor_reg(CLAVE_PRUEBAS + "\\Run", "LeptonSupress") is None, f"antes: {inicio_antes!r}")
    registrar("D. desinstalar devuelve el nombre original al micrófono (ayudante de prueba, simulado)",
              nombre == "CABLE Output" and "volvió a llamarse «CABLE Output»" in out, f"nombre: {nombre!r}")
    esperar(lambda: app.poll() is not None, 10)
    if app.poll() is None:
        app.kill()
    registrar("D. desinstalar con la app abierta (se cierra sola; config conservada)",
              rc == 0 and abierta and app.returncode == 0 and not destino.exists() and not menu.exists()
              and not accesos["escritorio"].exists() and otro.exists() and config.exists(),
              f"código {rc}, app abierta antes: {abierta}, terminó con código {app.returncode}, "
              f"programa borrado: {not destino.exists()}, menú borrado: {not menu.exists()}, "
              f"acceso borrado: {not accesos['escritorio'].exists()}, config conservada: {config.exists()}"
              + ("" if rc == 0 else f" | {out.strip()[-400:]}"))
    restos = list(Path(env["TEMP"]).glob("LeptonSupress-desinstalar-*"))
    registrar("D. no quedan copias temporales del desinstalador", not restos, str(restos))

    # Reinstalar y desinstalar pidiendo borrar la configuración (desde la carpeta distribuida).
    rc1, _ = ps(instalar, env)
    rc2, out = ps(["-File", str(copia / "programa" / "instalacion" / "desinstalar.ps1")] + comunes +
                  ["-CarpetaConfig", str(config), "-SinPreguntas", "-BorrarConfiguracion"], env)
    registrar("D. reinstalar y desinstalar borrando la configuración",
              rc1 == 0 and rc2 == 0 and not destino.exists() and not config.exists()
              and valor_reg(CLAVE_PRUEBAS + "\\Run", "LeptonSupress") is None, f"códigos {rc1}/{rc2}")


AYUDANTE_PRUEBA: Path


def main():
    global DIST, AYUDANTE_PRUEBA
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--dist", help="otra carpeta de distribución")
    ap.add_argument("--solo-instalacion", action="store_true", help="solo instalar/desinstalar (C y D)")
    opciones = ap.parse_args()
    if opciones.dist:
        DIST = Path(opciones.dist)
    sys.stdout.reconfigure(encoding="utf-8")
    run_antes = valor_reg(RUN_REAL, "LeptonSupress")
    if not (DIST / "programa" / "python" / "python.exe").exists():
        sys.exit("No hay distribución armada: correr primero empaquetado\\armar.py")
    tmp = Path(tempfile.gettempdir()) / f"Prueba Lepton ñandú {uuid.uuid4().hex[:6]}"
    tmp.mkdir()
    (tmp / "temp").mkdir()
    (tmp / "appdata").mkdir()
    print("Carpeta temporal:", tmp, flush=True)
    print(f"Clave de registro de prueba: HKCU\\{CLAVE_PRUEBAS}", flush=True)
    try:
        AYUDANTE_PRUEBA = compilar_ayudante_prueba(tmp)
        copia = tmp / "Lepton Supress copia ñ"
        t0 = time.time()
        r = subprocess.run(["robocopy", str(DIST), str(copia), "/E", "/NFL", "/NDL", "/NJH", "/NJS", "/NP"],
                           capture_output=True)
        registrar("A. copiar a una ruta con espacios y acentos", r.returncode < 8,
                  f"{copia} ({time.time() - t0:.0f} s)")
        # SEGURIDAD: la app instalada, al abrirse, lanza sola el ayudante para renombrar el micrófono
        # REAL (y en Windows 11 eso funciona sin administrador). En la COPIA de prueba el ayudante se
        # reemplaza por la versión de PRUEBA, que nunca escribe en un dispositivo real: todo lo que
        # se instale desde esta copia lleva ese ayudante inofensivo.
        ayudante_copia = copia / "programa" / "admin" / "LeptonSupressAdmin.exe"
        if ayudante_copia.is_file():
            shutil.copy2(AYUDANTE_PRUEBA, ayudante_copia)
        if not opciones.solo_instalacion:
            prueba_portable(tmp, copia)
            prueba_medicion_motores(tmp, copia)
            prueba_actualizaciones(tmp, copia)
        prueba_instalacion(tmp, copia)
    finally:
        # Ningún proceso colgado de la carpeta temporal; después se borra todo.
        env = entorno_limpio(tmp)
        for pid in procesos_en(tmp, env):
            subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"], capture_output=True)
        for _ in range(10):
            try:
                shutil.rmtree(tmp)
                break
            except OSError:
                time.sleep(1)
        print("Carpeta temporal borrada:", not tmp.exists())
        borrar_clave(CLAVE_PRUEBAS)
        try:
            winreg.DeleteKey(winreg.HKEY_CURRENT_USER, PREFIJO_PRUEBAS)     # solo si quedó vacía
        except OSError:
            pass
        quedo = True
        try:
            winreg.OpenKey(winreg.HKEY_CURRENT_USER, CLAVE_PRUEBAS).Close()
        except FileNotFoundError:
            quedo = False
        registrar("Z. no quedó la clave de registro de prueba", not quedo)
        registrar("Z. la clave Run real no tiene un valor LeptonSupress (como antes de la prueba)",
                  valor_reg(RUN_REAL, "LeptonSupress") == run_antes, f"antes: {run_antes!r}")
    malos = [n for n, ok, _ in RESULTADOS if not ok]
    print("\nRESUMEN:", "TODO BIEN" if not malos else "FALLARON: " + " | ".join(malos))
    return 1 if malos else 0


if __name__ == "__main__":
    sys.exit(main())
