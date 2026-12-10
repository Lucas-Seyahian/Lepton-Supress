"""Mide qué hace el pasa-altos delante de DeepFilterNet, con voz limpia y con ruido rosa solos.

Uso:
    python medir_pasa_altos.py [--banco C:\\CoWork\\VozLimpia\\pruebas\\banco\\material]

Para cada configuración (sin pasa-altos, y varios cortes/órdenes) pasa por pasa-altos + DeepFilterNet:
- la voz limpia del banco (voz1..voz4, 8 s cada una): cuánto cambia su energía (dB) y el SI-SDR
  de la salida contra la voz original (cuánto se parece la forma de onda; 30 dB o más = idéntica);
- el ruido rosa del banco, solo, 10 dB por debajo de la voz: cuánto baja en total y por bandas.
Solo lee archivos del banco; no escribe nada.
"""
import argparse
import os
import sys

import numpy as np
import soundfile as sf
from scipy import signal

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, RAIZ)

from lepton_supress.motores.deepfilter import MotorDeepFilter  # noqa: E402
from lepton_supress.motores.pasa_altos import PasaAltos  # noqa: E402

F = 480
SR = 48000


def si_sdr(est, ref):
    a = np.dot(est, ref) / np.dot(ref, ref)
    t = a * ref
    return 10 * np.log10(np.sum(t ** 2) / max(np.sum((est - t) ** 2), 1e-20))


def db(x):
    return 10 * np.log10(np.mean(np.asarray(x, np.float64) ** 2) + 1e-20)


def banda(x, lo, hi):
    f, p = signal.welch(x, SR, nperseg=8192)
    return 10 * np.log10(p[(f >= lo) & (f < hi)].sum() + 1e-20)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--banco", default=r"C:\CoWork\VozLimpia\pruebas\banco\material")
    ap.add_argument("--segundos", type=float, default=8.0)
    a = ap.parse_args()
    n = int(a.segundos * SR) // F * F
    voces = [sf.read(os.path.join(a.banco, "voz", f"voz{i}.wav"), dtype="float32")[0][:n] for i in range(1, 5)]
    rosa = sf.read(os.path.join(a.banco, "fondos", "rosa.wav"), dtype="float32")[0][:n]
    rosa = rosa * np.sqrt(10 ** ((db(voces[0]) - 10) / 10) / np.mean(rosa.astype(np.float64) ** 2))
    rosa = rosa.astype(np.float32)

    motor = MotorDeepFilter()
    retardo = motor.retardo_muestras

    def cadena(x, pa):
        motor.reiniciar()
        if pa:
            pa.reiniciar()
        xp = np.concatenate([x, np.zeros(retardo + F, np.float32)])
        salida = []
        for i in range(len(xp) // F):
            c = xp[i * F:(i + 1) * F]
            if pa:
                c = pa.procesar(c)
            salida.append(motor.procesar(c))
        return np.concatenate(salida)[retardo:retardo + len(x)]

    configs = [("sin pasa-altos", None), ("60 Hz orden 2 (fabrica)", (60, 2)), ("80 Hz orden 2", (80, 2)),
               ("80 Hz orden 4", (80, 4)), ("40 Hz orden 2", (40, 2))]
    print(f"{'configuracion':<26}{'voz: energia dB':>16}{'voz: SI-SDR dB':>16}"
          f"{'rosa: baja total':>18}{'<60 Hz':>9}{'60-120 Hz':>11}{'>120 Hz':>9}")
    for nombre, c in configs:
        pa = PasaAltos(*c) if c else None
        energia, sisdr = [], []
        for v in voces:
            y = cadena(v, pa)
            energia.append(db(y) - db(v))
            sisdr.append(si_sdr(y.astype(np.float64), v.astype(np.float64)))
        yr = cadena(rosa, pa)
        print(f"{nombre:<26}{np.mean(energia):>16.2f}{np.mean(sisdr):>16.1f}"
              f"{db(rosa) - db(yr):>18.1f}{banda(rosa, 0, 60) - banda(yr, 0, 60):>9.1f}"
              f"{banda(rosa, 60, 120) - banda(yr, 60, 120):>11.1f}"
              f"{banda(rosa, 120, 24000) - banda(yr, 120, 24000):>9.1f}", flush=True)
    # contenido de la voz de referencia por debajo de 20 Hz (explica parte de la baja de SI-SDR)
    v = np.concatenate(voces).astype(np.float64)
    f, p = signal.welch(v, SR, nperseg=SR)
    print(f"\nVoz de referencia del banco: valor medio (corriente continua) {v.mean():.5f}; "
          f"energia por debajo de 20 Hz = {10 * np.log10(p[f < 20].sum() / p.sum()):.1f} dB respecto del total; "
          f"entre 40 y 100 Hz = {10 * np.log10(p[(f >= 40) & (f < 100)].sum() / p.sum()):.1f} dB.")


if __name__ == "__main__":
    main()
