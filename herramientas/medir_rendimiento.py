"""Mide el rendimiento de cada cadena final de Lepton Supress (solo archivos, nada de micrófono).

Uso:
    python medir_rendimiento.py [--audio MEZCLA.wav] [--segundos 60] [--repeticiones 3]

Para cada cadena, en un proceso nuevo (así el arranque incluye importar torch y cargar el modelo):
- arranque_s: desde importar el paquete hasta tener la cadena lista (ya calentada);
- ms por cuadro (promedio, p99, máximo) procesando el audio de a 10 ms;
- máximo de los primeros 50 cuadros (para ver si el calentamiento evita los picos iniciales),
  y lo mismo SIN calentar, para comparar.
Imprime una tabla y una línea JSON por cadena.
"""
import argparse
import json
import os
import subprocess
import sys

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
AUDIO_DE_FABRICA = r"C:\CoWork\VozLimpia\pruebas\banco\material\mezclas_voces\voz1__zira__menos12__ventilador.wav"

CADENAS = [
    ("apagado", "calidad", None),
    ("ruido", "calidad", None),
    ("ruido", "liviano", None),
    ("ruido_y_voces", "calidad", -30.0),
    ("ruido_y_voces", "liviano", -30.0),
]

HIJO = r'''
import json, sys, time
t0 = time.perf_counter()
sys.path.insert(0, RAIZ)
import numpy as np, soundfile as sf
from lepton_supress.motores.cadena import armar_cadena
c = armar_cadena(MODO, MOTOR, NIVEL, calentar=CALENTAR)
arranque = time.perf_counter() - t0
x, sr = sf.read(AUDIO, dtype="float32", always_2d=True)
x = x.mean(axis=1)
reps = max(1, int(SEGUNDOS * 48000 // len(x)) + 1)
x = np.tile(x, reps)[: int(SEGUNDOS * 48000)]
n = len(x) // 480
t = np.empty(n)
for i in range(n):
    cu = x[i * 480:(i + 1) * 480].copy()
    a = time.perf_counter()
    c.procesar(cu)
    t[i] = time.perf_counter() - a
ms = t * 1000
print(json.dumps({"cadena": getattr(c, "nombre", ""), "latencia_ms": c.latencia_ms,
                  "arranque_s": round(arranque, 3), "ms_promedio": round(float(ms.mean()), 3),
                  "ms_p99": round(float(np.percentile(ms, 99)), 3), "ms_max": round(float(ms.max()), 3),
                  "ms_max_primeros_50": round(float(ms[:50].max()), 3),
                  "ms_promedio_primeros_50": round(float(ms[:50].mean()), 3)}, ensure_ascii=False))
'''


def correr(modo, motor, nivel, audio, segundos, calentar):
    codigo = (f"RAIZ={RAIZ!r}\nMODO={modo!r}\nMOTOR={motor!r}\nNIVEL={nivel!r}\nAUDIO={audio!r}\n"
              f"SEGUNDOS={segundos!r}\nCALENTAR={calentar!r}\n" + HIJO)
    r = subprocess.run([sys.executable, "-c", codigo], capture_output=True, text=True, encoding="utf-8")
    if r.returncode != 0:
        raise RuntimeError(r.stderr[-1000:])
    if r.stderr.strip():
        print("  (mensajes por la consola de error:)", r.stderr.strip()[:300])
    return json.loads(r.stdout.strip().splitlines()[-1])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--audio", default=AUDIO_DE_FABRICA)
    ap.add_argument("--segundos", type=float, default=60.0)
    ap.add_argument("--repeticiones", type=int, default=3)
    a = ap.parse_args()
    for modo, motor, nivel in CADENAS:
        for rep in range(a.repeticiones):
            r = correr(modo, motor, nivel, a.audio, a.segundos, True)
            r.update({"modo": modo, "motor": motor, "repeticion": rep + 1, "calentada": True})
            print(json.dumps(r, ensure_ascii=False), flush=True)
        if modo != "apagado":
            r = correr(modo, motor, nivel, a.audio, 5.0, False)
            r.update({"modo": modo, "motor": motor, "calentada": False})
            print(json.dumps(r, ensure_ascii=False), flush=True)


if __name__ == "__main__":
    main()
