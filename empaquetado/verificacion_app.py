"""
Verificación de Lepton Supress dentro de un Python dado (el del venv o el de la distribución).

La usa probar_distribucion.py: se corre CON EL PYTHON QUE SE QUIERE PROBAR, por ejemplo

    <distribucion>\\python\\python.exe verificacion_app.py --trabajo CARPETA [--falsos CARPETA]

Pasos (cada uno se informa por separado; si alguno falla, el código de salida es 1):
  1. importar         importa todos los paquetes que usa la app
  2. cadena_<motor>   crea la cadena de limpieza ("calidad" y "liviano") y procesa un WAV de prueba
                      generado acá (seno + ruido), leído y escrito con soundfile
  3. dispositivos     el servicio de audio lista micrófonos y salidas (NO abre el micrófono)
  4. trabajador_<m>   el servicio de audio lanza su proceso aparte (spawn) con un backend FALSO
                      (sin placa de sonido, copiado de pruebas/audio/falsos_audio.py) y la cadena
                      real; espera a que esté activo y lo cierra. Solo si se pasa --falsos.
  5. llamada         "Limpiar lo que escucho": lista las salidas de Windows con su tipo, SOLO
                      LEYENDO (PyAudioWPatch y el control de volumen, sin abrir ni silenciar nada).
                      No se corre si está LEPTON_SUPRESS_SIN_AUDIO_REAL=1.
  6. trabajador_llamada_<m>  el proceso aparte de la llamada (spawn) con aparatos y volumen
                      SIMULADOS (llamada/simulado.py) y el motor real; espera a que limpie.
  7. ambos_procesos   el proceso del micrófono y el de la llamada a la vez (los dos con audio
                      falso y motor "calidad"): cuánto tarda el motor en cada uno.
                      Los pasos 6 y 7 solo si se pasa --falsos.
  8. ventana          abre la app real (python -m lepton_supress) en modo offscreen, espera a que
                      se vea la ventana y la cierra con su propio "salir".

Nada usa el micrófono ni reproduce sonido. La configuración se escribe en una carpeta temporal
(APPDATA se redirige a CARPETA\\appdata).

--modulos ARCHIVO.json  además guarda la lista de módulos de Python y DLL cargados (sirve para
                        decidir qué recortar).
"""

from __future__ import annotations

import argparse
import faulthandler
import json
import os
import sys
import time
import traceback

RESULTADOS = []
LIMITE_PASO_S = 240


def paso(nombre):
    def deco(fn):
        def envoltura(*a, **kw):
            t0 = time.perf_counter()
            print(f"...     {nombre}", flush=True)
            # Si un paso se cuelga, se muestra dónde y se corta todo (no quedan procesos colgados).
            if sys.stderr is not None:
                faulthandler.dump_traceback_later(LIMITE_PASO_S, exit=True)
            try:
                detalle = fn(*a, **kw)
                RESULTADOS.append({"paso": nombre, "ok": True, "detalle": detalle,
                                   "segundos": round(time.perf_counter() - t0, 2)})
                print(f"[OK]    {nombre}: {detalle}", flush=True)
            except Exception:
                RESULTADOS.append({"paso": nombre, "ok": False, "detalle": traceback.format_exc(),
                                   "segundos": round(time.perf_counter() - t0, 2)})
                print(f"[FALLA] {nombre}:\n{traceback.format_exc()}", flush=True)
            finally:
                faulthandler.cancel_dump_traceback_later()
        return envoltura
    return deco


@paso("importar")
def importar():
    import importlib
    nombres = ["numpy", "scipy.signal", "torch", "torchaudio", "df", "df.enhance", "libdf",
               "soundfile", "sounddevice", "PySide6.QtCore", "PySide6.QtGui",
               "PySide6.QtWidgets", "PySide6.QtNetwork", "lepton_supress", "lepton_supress.app",
               "lepton_supress.contrato", "lepton_supress.motores", "lepton_supress.audio",
               "lepton_supress.audio.diagnostico", "lepton_supress.ui.ventana",
               "pyaudiowpatch", "lepton_supress.llamada.backend_wasapi",
               "lepton_supress.llamada.cliente", "lepton_supress.llamada.trabajador",
               "lepton_supress.llamada.silencio", "lepton_supress.ui.llamada"]
    versiones = {}
    for n in nombres:
        m = importlib.import_module(n)
        v = getattr(m, "__version__", None)
        if v and "." not in n:
            versiones[n] = str(v)
    return f"{len(nombres)} módulos; versiones {versiones}"


def _wav_de_prueba(carpeta):
    import numpy as np
    import soundfile as sf
    sr = 48000
    t = np.arange(int(sr * 2.0)) / sr
    rng = np.random.default_rng(0)
    x = 0.2 * np.sin(2 * np.pi * 220 * t) * (0.5 + 0.5 * np.sin(2 * np.pi * 1.5 * t))
    x = (x + 0.05 * rng.standard_normal(t.size)).astype("float32")
    ruta = os.path.join(carpeta, "prueba ñandú entrada.wav")
    sf.write(ruta, x, sr, subtype="PCM_16")
    return ruta


def probar_cadena(carpeta, motor):
    @paso(f"cadena_{motor}")
    def _():
        import numpy as np
        import soundfile as sf
        from lepton_supress.contrato import FRAME, MODO_RUIDO, MODO_RUIDO_Y_VOCES, SAMPLE_RATE
        from lepton_supress.motores import crear_cadena, medir_nivel_voz
        x, sr = sf.read(_wav_de_prueba(carpeta), dtype="float32")
        assert sr == SAMPLE_RATE, sr
        n = (x.size // FRAME) * FRAME
        partes = []
        for modo, nivel in ((MODO_RUIDO, None), (MODO_RUIDO_Y_VOCES, -25.0)):
            t0 = time.perf_counter()
            cadena = crear_cadena(modo, motor, nivel_voz_dbfs=nivel)
            arranque = time.perf_counter() - t0
            salida = np.concatenate([cadena.procesar(x[i:i + FRAME]) for i in range(0, n, FRAME)])
            assert salida.shape == (n,) and salida.dtype == np.float32, (salida.shape, salida.dtype)
            assert np.all(np.isfinite(salida)), "la salida tiene valores no finitos"
            rms_in = float(np.sqrt(np.mean(x[:n] ** 2)))
            rms_out = float(np.sqrt(np.mean(salida ** 2)))
            sf.write(os.path.join(carpeta, f"salida {motor} {modo}.wav"), salida, sr)
            partes.append(f"{modo}: arranque {arranque:.1f} s, RMS {rms_in:.3f}->{rms_out:.3f}, "
                          f"latencia {cadena.latencia_ms:.1f} ms")
        nivel = medir_nivel_voz(x)
        partes.append(f"medir_nivel_voz={nivel}")
        return "; ".join(partes)
    _()


def medir_rendimiento(motor, segundos=30.0):
    @paso(f"rendimiento_{motor}")
    def _():
        import numpy as np
        from lepton_supress.contrato import FRAME, MODO_RUIDO, SAMPLE_RATE
        from lepton_supress.motores import crear_cadena
        rng = np.random.default_rng(1)
        n = int(segundos * SAMPLE_RATE) // FRAME
        t = np.arange(n * FRAME) / SAMPLE_RATE
        x = (0.2 * np.sin(2 * np.pi * 220 * t) + 0.05 * rng.standard_normal(t.size)).astype("float32")
        cadena = crear_cadena(MODO_RUIDO, motor)
        tiempos = []
        for i in range(n):
            c = x[i * FRAME:(i + 1) * FRAME]
            t0 = time.perf_counter()
            cadena.procesar(c)
            tiempos.append((time.perf_counter() - t0) * 1000)
        ms = np.array(tiempos[50:])          # sin los primeros cuadros
        return (f"{segundos:.0f} s de audio, {ms.size} cuadros de 10 ms: mediana {np.median(ms):.2f} ms, "
                f"promedio {ms.mean():.2f} ms, p99 {np.percentile(ms, 99):.2f} ms, máx {ms.max():.2f} ms")
    _()


@paso("dispositivos")
def dispositivos():
    from lepton_supress.audio import ClienteServicio
    c = ClienteServicio()
    try:
        d = c.listar_dispositivos()
        return (f"{len(d.microfonos)} micrófonos, {len(d.salidas)} salidas, "
                f"cable virtual: {d.hay_cable_virtual}")
    finally:
        c.cerrar()


@paso("llamada")
def salidas_llamada():
    """SOLO LEE: la lista de salidas de Windows y su tipo (no abre flujos ni silencia)."""
    from lepton_supress.llamada.backend_wasapi import BackendWasapi
    from lepton_supress.llamada.dispositivos import sugerir_auriculares, sugerir_paso
    from lepton_supress.llamada.sesion import leer_salidas
    from lepton_supress.llamada.silencio import ApiVolumenWindows
    b = BackendWasapi()
    try:
        salidas = leer_salidas(b, ApiVolumenWindows(), refrescar=False)
    finally:
        b.cerrar()
    con_tipo = sum(1 for x in salidas if x.tipo is not None)
    paso = sugerir_paso(salidas)
    return (f"{len(salidas)} salidas ({con_tipo} con tipo); sugerencia: parlante de paso "
            f"{'sí' if paso else 'no'}, auriculares {'sí' if sugerir_auriculares(salidas, paso) else 'no'}")


def _cliente_llamada(motor):
    from lepton_supress.llamada import simulado
    from lepton_supress.llamada.cliente import ClienteLlamada
    c = ClienteLlamada(fabrica_backend=simulado.fabrica_backend_simulado,
                       fabrica_api=simulado.fabrica_api_simulada,
                       ruta_marca=os.path.join(os.environ["APPDATA"], "marca_prueba.json"),
                       ruta_informe=os.path.join(os.environ["APPDATA"], "informe_prueba.txt"))
    c.prender(simulado.PARLANTES, simulado.AURICULARES, motor, False)
    return c


def _esperar_llamada(c, segundos=120):
    limite = time.monotonic() + segundos
    while time.monotonic() < limite:
        e = c.estado()
        if e.activo and not e.preparando and e.cuadros_medidos > 50:
            return e
        if e.error and not e.activo and not e.arrancando:
            raise RuntimeError(f"la llamada informó un error: {e.error}")
        time.sleep(0.1)
    raise RuntimeError(f"la llamada no quedó limpiando en {segundos} s: {c.estado()}")


def probar_trabajador_llamada(motor):
    @paso(f"trabajador_llamada_{motor}")
    def _():
        c = _cliente_llamada(motor)
        try:
            _esperar_llamada(c)
            time.sleep(3)
            e = c.estado()
            assert e.activo and not e.pasando_sin_limpiar, (
                f"la llamada pasa SIN LIMPIAR (avisos: {e.avisos}, error: {e.error})")
            return (f"pid {c.pid_trabajador}, motor {e.motor}, llega {e.nivel_entrada_db:.1f} dB, "
                    f"sale {e.nivel_salida_db:.1f} dB, mediana {e.ms_mediana:.2f} ms/cuadro, "
                    f"peor {e.ms_peor:.2f} ms, {e.cuadros_medidos} cuadros, cortes {e.cortes}, "
                    f"atrasados {e.atrasados}, rendimiento {c.rendimiento}")
        finally:
            c.cerrar()
    _()


def probar_ambos(carpeta_falsos, segundos=20.0):
    @paso("ambos_procesos")
    def _():
        if carpeta_falsos not in sys.path:
            sys.path.insert(0, carpeta_falsos)
        import falsos_audio as F
        from lepton_supress.audio import ClienteServicio
        from lepton_supress.contrato import MODO_RUIDO, Config
        mic = ClienteServicio(fabrica_backend=F.backend_con_cable, silenciar_salida=True)
        llamada = None
        try:
            mic.iniciar(Config(modo=MODO_RUIDO, motor="calidad"))
            llamada = _cliente_llamada("calidad")
            limite = time.monotonic() + 120
            while time.monotonic() < limite:
                e = mic.estado()
                if e.activo and not e.cargando:
                    break
                time.sleep(0.1)
            else:
                raise RuntimeError("el micrófono no quedó activo en 120 s")
            _esperar_llamada(llamada)
            ms_mic, perdidos0 = [], mic.estado().cuadros_perdidos
            fin = time.monotonic() + segundos
            while time.monotonic() < fin:
                time.sleep(0.1)
                ms_mic.append(mic.estado().ms_por_cuadro)
            e_mic, e_ll = mic.estado(), llamada.estado()
            assert e_mic.activo and not e_mic.pasando_sin_limpiar, "el micrófono pasó sin limpiar"
            assert e_ll.activo and not e_ll.pasando_sin_limpiar, "la llamada pasó sin limpiar"
            ms_mic.sort()
            return (f"{segundos:.0f} s los dos a la vez. Micrófono: mediana {ms_mic[len(ms_mic) // 2]:.2f} ms/cuadro, "
                    f"máx (de las fotos) {ms_mic[-1]:.2f} ms, perdidos {e_mic.cuadros_perdidos - perdidos0}. "
                    f"Llamada: mediana {e_ll.ms_mediana:.2f} ms, peor {e_ll.ms_peor:.2f} ms, "
                    f"cortes {e_ll.cortes}, atrasados {e_ll.atrasados}")
        finally:
            if llamada is not None:
                llamada.cerrar()
            mic.cerrar()
    _()


def probar_trabajador(carpeta_falsos, motor):
    @paso(f"trabajador_{motor}")
    def _():
        if carpeta_falsos not in sys.path:
            sys.path.insert(0, carpeta_falsos)
        import falsos_audio as F
        from lepton_supress.audio import ClienteServicio
        from lepton_supress.contrato import MODO_RUIDO, Config
        c = ClienteServicio(fabrica_backend=F.backend_con_cable, silenciar_salida=True)
        try:
            c.iniciar(Config(modo=MODO_RUIDO, motor=motor))
            limite = time.monotonic() + 120
            while time.monotonic() < limite:
                e = c.estado()
                if e.activo and not e.cargando:
                    break
                if e.error and not e.cargando:
                    raise RuntimeError(f"el trabajador informó un error: {e.error}")
                time.sleep(0.1)
            else:
                raise RuntimeError("el trabajador no quedó activo en 120 s")
            muestras = []
            for _ in range(30):                 # 3 s de fotos del estado
                time.sleep(0.1)
                muestras.append(c.estado().ms_por_cuadro)
            e = c.estado()
            e.ms_por_cuadro = sum(muestras) / len(muestras)   # promedio para el informe
            assert e.activo and not e.error, e
            # Si la cadena real no se pudo crear, el servicio pasa el audio sin limpiar:
            # eso también es una falla para esta prueba.
            assert not e.pasando_sin_limpiar and e.ms_por_cuadro > 0, (
                f"el audio pasa SIN LIMPIAR (aviso: {e.aviso}, error: {e.error})")
            return (f"pid {c.pid_trabajador}, motor {e.motor}, entrada {e.nivel_entrada_db:.1f} dB, "
                    f"salida {e.nivel_salida_db:.1f} dB, {e.ms_por_cuadro:.2f} ms/cuadro, "
                    f"perdidos {e.cuadros_perdidos}")
        finally:
            c.cerrar()
    _()


@paso("ventana")
def ventana():
    os.environ["QT_QPA_PLATFORM"] = "offscreen"
    import uuid
    from PySide6.QtCore import QTimer
    from PySide6.QtWidgets import QApplication
    from lepton_supress import app
    from lepton_supress.ui import instancia
    from lepton_supress.ui.ventana import VentanaPrincipal
    # Canal propio de prueba: no molesta a una Lepton Supress abierta de verdad.
    os.environ.setdefault("LEPTON_SUPRESS_CANAL", f"LSPrueba-{uuid.uuid4().hex[:8]}")
    vistas = []
    limite = time.monotonic() + 60

    def cerrar_luego():
        for w in QApplication.topLevelWidgets():
            if isinstance(w, VentanaPrincipal) and w.isVisible():
                vistas.append(w.windowTitle())
                QTimer.singleShot(1500, w.salir)   # que alcance a pedir la lista de dispositivos
                return
        if time.monotonic() > limite:
            QApplication.instance().quit()
            return
        QTimer.singleShot(50, cerrar_luego)

    # La QApplication se crea antes (app.main reusa la que haya) para poder programar el cierre.
    QApplication.instance() or QApplication(["lepton_supress"])
    QTimer.singleShot(100, cerrar_luego)
    codigo = app.main(["lepton_supress"])
    assert codigo == 0, f"main devolvió {codigo}"
    assert vistas == ["Lepton Supress"], vistas
    return f"se abrió '{vistas[0]}' (offscreen) y cerró con código {codigo}"


def modulos_cargados():
    import ctypes
    from ctypes import wintypes
    psapi = ctypes.WinDLL("psapi")
    k32 = ctypes.WinDLL("kernel32")
    k32.GetCurrentProcess.restype = wintypes.HANDLE
    proc = k32.GetCurrentProcess()
    arr = (wintypes.HMODULE * 4096)()
    necesarios = wintypes.DWORD()
    psapi.EnumProcessModules.argtypes = [wintypes.HANDLE, ctypes.c_void_p, wintypes.DWORD,
                                         ctypes.POINTER(wintypes.DWORD)]
    psapi.EnumProcessModules(proc, arr, ctypes.sizeof(arr), ctypes.byref(necesarios))
    k32.GetModuleFileNameW.argtypes = [wintypes.HMODULE, wintypes.LPWSTR, wintypes.DWORD]
    dlls = []
    for i in range(necesarios.value // ctypes.sizeof(wintypes.HMODULE)):
        buf = ctypes.create_unicode_buffer(1024)
        k32.GetModuleFileNameW(arr[i], buf, 1024)
        dlls.append(buf.value)
    mods = {}
    for nombre, m in list(sys.modules.items()):
        mods[nombre] = getattr(m, "__file__", None)
    return {"dlls": sorted(dlls), "modulos": mods}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--trabajo", required=True, help="carpeta temporal para archivos de prueba")
    ap.add_argument("--falsos", help="carpeta con falsos_audio.py (backend sin placa de sonido)")
    ap.add_argument("--modulos", help="guardar módulos y DLL cargados en este JSON")
    ap.add_argument("--resultado", help="guardar el resultado en este JSON")
    ap.add_argument("--sin-ventana", action="store_true")
    ap.add_argument("--solo", help="pasos a correr, separados por coma (por ejemplo: importar,ventana)")
    args = ap.parse_args()
    if sys.stdout is not None:      # con LeptonSupress.exe (pythonw) no hay consola
        sys.stdout.reconfigure(encoding="utf-8")
    os.makedirs(args.trabajo, exist_ok=True)
    appdata = os.path.join(args.trabajo, "appdata")
    os.makedirs(appdata, exist_ok=True)
    os.environ["APPDATA"] = appdata          # la configuración no va a la carpeta del usuario
    os.environ["QT_QPA_PLATFORM"] = "offscreen"

    print("Python:", sys.executable, sys.version.split()[0], flush=True)
    print("sys.path:", sys.path, flush=True)
    solo = set(args.solo.split(",")) if args.solo else None

    def toca(n):
        return solo is None or n in solo

    if toca("importar"):
        importar()
    for motor in ("calidad", "liviano"):
        if toca("cadena"):
            probar_cadena(args.trabajo, motor)
    if solo is not None and "rendimiento" in solo:      # solo si se pide (tarda ~1 min)
        for motor in ("calidad", "liviano"):
            medir_rendimiento(motor)
    if toca("dispositivos"):
        dispositivos()
    if toca("llamada") and os.environ.get("LEPTON_SUPRESS_SIN_AUDIO_REAL", "").strip() != "1":
        salidas_llamada()
    if args.falsos and toca("trabajador"):
        probar_trabajador(args.falsos, "liviano")
        probar_trabajador(args.falsos, "calidad")
        probar_trabajador_llamada("calidad")
        probar_ambos(args.falsos)
    if not args.sin_ventana and toca("ventana"):
        ventana()

    if args.modulos:
        with open(args.modulos, "w", encoding="utf-8") as f:
            json.dump(modulos_cargados(), f, ensure_ascii=False, indent=1)
    if args.resultado:
        with open(args.resultado, "w", encoding="utf-8") as f:
            json.dump({"python": sys.executable, "resultados": RESULTADOS}, f,
                      ensure_ascii=False, indent=1)
    malos = [r["paso"] for r in RESULTADOS if not r["ok"]]
    print("RESUMEN:", "TODO BIEN" if not malos else f"FALLARON: {', '.join(malos)}", flush=True)
    return 1 if malos else 0


if __name__ == "__main__":
    sys.exit(main())
