"""Procesa un WAV con la cadena de limpieza de Lepton Supress, cuadro por cuadro (10 ms),
como si llegara del micrófono. Compatible con el banco de pruebas.

Uso:
    python procesar_archivo.py ENTRADA.wav SALIDA.wav --modo ruido_y_voces --motor calidad
        [--calibrar-con CARPETA_DE_VOCES | --nivel-voz DBFS] [--sensibilidad 3]
        [--pasa-altos-hz HZ] [--orden-pasa-altos N] [--cache-calibracion CARPETA] [--sin-alinear]
    (sin --pasa-altos-hz se usa la cadena de fábrica: 60 Hz con "calidad", ninguno con "liviano")

- Convierte a 48 kHz mono si hace falta.
- Al final mete cuadros de silencio para "vaciar" el retardo de la cadena y, salvo que se pida
  --sin-alinear, recorta ese retardo para que la salida quede alineada con la entrada.
- Imprime al final una línea JSON con: rtf, ms_por_cuadro_promedio, ms_por_cuadro_p99,
  ms_por_cuadro_max, latencia_ms, arranque_s (y algunos datos extra).

Calibración de la compuerta (--calibrar-con CARPETA): toma de CARPETA el archivo vozN.wav cuyo
nombre coincide con el comienzo del archivo de entrada (por ejemplo voz3__zira__menos12.wav ->
voz3.wav), lo pasa por las etapas de ruido de la misma cadena y mide el nivel con
medir_nivel_voz(). LIMITACIÓN: en el banco esa voz es la misma grabación (mismo texto) que está
dentro de la mezcla, así que la calibración es más "justa" que en la vida real.
"""
import argparse
import json
import math
import os
import re
import sys
import time

# Un solo hilo para las librerías de cálculo (como en vivo): evita que varios procesos en paralelo
# se peleen por los núcleos. Tiene que fijarse ANTES de importar numpy.
for _var in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS"):
    os.environ.setdefault(_var, "1")

import numpy as np  # noqa: E402
import soundfile as sf

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if RAIZ not in sys.path:
    sys.path.insert(0, RAIZ)

SR = 48000
FRAME = 480


def leer_48k_mono(ruta):
    x, sr = sf.read(ruta, dtype="float32", always_2d=True)
    x = x.mean(axis=1)   # a mono
    if sr != SR:
        import soxr
        x = soxr.resample(x, sr, SR).astype(np.float32)
    return np.clip(x, -1.0, 1.0).astype(np.float32)


def pasar(cadena, x, medir=False):
    """Pasa x por la cadena de a un cuadro. Devuelve (salida, tiempos_en_s, fraccion_abierta)."""
    n = len(x)
    total = math.ceil(n / FRAME) * FRAME
    xp = np.zeros(total, np.float32)
    xp[:n] = x
    salida = np.empty(total, np.float32)
    cuadros = total // FRAME
    tiempos = np.empty(cuadros) if medir else None
    abiertos = 0
    for i in range(cuadros):
        cuadro = xp[i * FRAME:(i + 1) * FRAME].copy()   # copia: como un cuadro nuevo del micrófono
        if medir:
            t = time.perf_counter()
            salida[i * FRAME:(i + 1) * FRAME] = cadena.procesar(cuadro)
            tiempos[i] = time.perf_counter() - t
        else:
            salida[i * FRAME:(i + 1) * FRAME] = cadena.procesar(cuadro)
        if cadena.compuerta_abierta:
            abiertos += 1
    return salida, tiempos, abiertos / max(cuadros, 1)


def main():
    ap = argparse.ArgumentParser(description="Procesa un WAV con la cadena de Lepton Supress")
    ap.add_argument("entrada")
    ap.add_argument("salida")
    ap.add_argument("--modo", default="ruido", help="apagado | ruido | ruido_y_voces")
    ap.add_argument("--motor", default="calidad", help="calidad | liviano")
    ap.add_argument("--pasa-altos-hz", type=float, default=None,
                    help="solo para medir: corte distinto al de fábrica (0 = sin pasa-altos)")
    ap.add_argument("--orden-pasa-altos", type=int, default=None)
    ap.add_argument("--calibrar-con", default=None, help="carpeta con vozN.wav (voz limpia de referencia)")
    ap.add_argument("--cache-calibracion", default=None,
                    help="carpeta donde guardar/reusar el nivel calibrado (solo acelera el banco)")
    ap.add_argument("--nivel-voz", type=float, default=None, help="nivel de voz en dBFS ya calibrado")
    ap.add_argument("--sensibilidad", type=float, default=3.0)
    ap.add_argument("--sin-alinear", action="store_true",
                    help="guardar la salida tal cual sale en vivo (con su retardo)")
    a = ap.parse_args()

    t0 = time.perf_counter()
    from lepton_supress import contrato
    from lepton_supress.motores import medir_nivel_voz
    from lepton_supress.motores.cadena import armar_cadena, etapas_de_ruido

    extra = {}
    nivel = a.nivel_voz
    if a.modo == contrato.MODO_RUIDO_Y_VOCES and a.calibrar_con and nivel is None:
        # 1) etapas de ruido de la cadena (se cargan una sola vez y se reusan después)
        ruido = etapas_de_ruido(a.motor, a.pasa_altos_hz, a.orden_pasa_altos)
        t_carga = time.perf_counter() - t0
        # 2) calibrar con la voz limpia (no cuenta en el arranque)
        nombre = os.path.basename(a.entrada)
        m = re.match(r"(voz\d+)__", nombre)
        if not m:
            sys.exit(f"No se puede deducir la voz de referencia del nombre {nombre!r} (se espera vozN__...).")
        ruta_voz = os.path.join(a.calibrar_con, m.group(1) + ".wav")
        tc = time.perf_counter()
        # Guardado opcional del resultado (el mismo cálculo da siempre el mismo número): solo acelera
        # las corridas largas del banco.
        ruta_cache = None
        if a.cache_calibracion:
            os.makedirs(a.cache_calibracion, exist_ok=True)
            clave = re.sub(r"[^0-9A-Za-z]+", "_", f"{m.group(1)} {ruido[1]}")
            ruta_cache = os.path.join(a.cache_calibracion, clave + ".json")
        if ruta_cache and os.path.exists(ruta_cache):
            with open(ruta_cache, encoding="utf-8") as fh:
                nivel = json.load(fh)["nivel_voz_dbfs"]
            extra["calibracion_guardada"] = True
        else:
            cad_cal = armar_cadena(contrato.MODO_RUIDO, a.motor, calentar=False,
                                   etapas_ruido=ruido)
            limpio, _, _ = pasar(cad_cal, leer_48k_mono(ruta_voz))
            nivel = medir_nivel_voz(limpio)
            if ruta_cache and nivel is not None:
                temporal = ruta_cache + f".{os.getpid()}.tmp"
                with open(temporal, "w", encoding="utf-8") as fh:
                    json.dump({"nivel_voz_dbfs": nivel, "cadena": ruido[1]}, fh)
                os.replace(temporal, ruta_cache)
        extra["calibracion_s"] = round(time.perf_counter() - tc, 3)
        extra["calibrado_con"] = os.path.basename(ruta_voz)
        if nivel is None:
            sys.exit("La calibración no encontró voz suficiente.")
        # 3) cadena final, reusando las etapas ya cargadas
        t1 = time.perf_counter()
        cadena = armar_cadena(a.modo, a.motor, nivel, a.sensibilidad, etapas_ruido=ruido)
        arranque_s = t_carga + (time.perf_counter() - t1)
    else:
        cadena = armar_cadena(a.modo, a.motor, nivel, a.sensibilidad,
                              pasa_altos_hz=a.pasa_altos_hz, orden_pasa_altos=a.orden_pasa_altos)
        arranque_s = time.perf_counter() - t0   # incluye importar y cargar el modelo

    x = leer_48k_mono(a.entrada)
    n = len(x)
    retardo = int(round(cadena.latencia_ms * SR / 1000))
    relleno = math.ceil(retardo / FRAME) * FRAME
    xp = np.concatenate([x, np.zeros(relleno + (-n) % FRAME, np.float32)])
    salida, tiempos, abierta = pasar(cadena, xp, medir=True)

    y = salida[:n] if a.sin_alinear else salida[retardo:retardo + n]
    sf.write(a.salida, y, SR, subtype="FLOAT")

    ms = tiempos * 1000
    resultado = {
        "rtf": round(float(tiempos.sum() / (len(xp) / SR)), 4),
        "ms_por_cuadro_promedio": round(float(ms.mean()), 3),
        "ms_por_cuadro_p99": round(float(np.percentile(ms, 99)), 3),
        "ms_por_cuadro_max": round(float(ms.max()), 3),
        "latencia_ms": cadena.latencia_ms,
        "arranque_s": round(arranque_s, 3),
        "cadena": cadena.nombre,
    }
    if nivel is not None:
        resultado["nivel_voz_dbfs"] = round(float(nivel), 2)
    if cadena.compuerta is not None:
        resultado["fraccion_compuerta_abierta"] = round(abierta, 3)
    resultado.update(extra)
    print(json.dumps(resultado, ensure_ascii=False))


if __name__ == "__main__":
    main()
