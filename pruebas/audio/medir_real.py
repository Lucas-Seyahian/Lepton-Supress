"""
Mediciones con dispositivos REALES del servicio de audio de Lepton Supress.

- La salida va SIEMPRE en silencio digital (silenciar_salida=True).
- No se guarda audio: solo números (en resultados_reales.json).
- Nunca abre el micrófono de los AirPods (se usan Jabra y Realtek).
- Usa cadenas falsas (los motores reales los arma otro agente).

Uso:  .venv\\Scripts\\python.exe pruebas\\audio\\medir_real.py
"""

import json
import os
import sys
import time

AQUI = os.path.dirname(os.path.abspath(__file__))
RAIZ = os.path.abspath(os.path.join(AQUI, "..", ".."))
for r in (RAIZ, AQUI):
    if r not in sys.path:
        sys.path.insert(0, r)

from lepton_supress.contrato import MODO_RUIDO, MODO_RUIDO_Y_VOCES, Config  # noqa: E402
from lepton_supress.audio import ClienteServicio  # noqa: E402
import falsos_audio as F  # noqa: E402

MIC_A = F.JABRA_MIC
MIC_B = F.REALTEK_MIC
SALIDA = F.REALTEK_SAL


def esperar(cond, segundos=30.0):
    t0 = time.perf_counter()
    while time.perf_counter() - t0 < segundos:
        if cond():
            return time.perf_counter() - t0
        time.sleep(0.005)
    raise TimeoutError("no pasó a tiempo")


def chequear_no_airpods(e):
    assert e.microfono is None or "AirPods" not in e.microfono, "¡se abrió el mic de los AirPods!"


def corrida_estable(fabrica, segundos, nombre):
    c = ClienteServicio(fabrica_cadena=fabrica, silenciar_salida=True)
    try:
        t0 = time.perf_counter()
        c.iniciar(Config(microfono=MIC_A, salida=SALIDA, modo=MODO_RUIDO))
        t_act = esperar(lambda: c.estado().activo)
        t_listo = esperar(lambda: c.estado().activo and not c.estado().cargando)
        chequear_no_airpods(c.estado())
        perdidos_ini = c.estado().cuadros_perdidos
        time.sleep(segundos)
        e = c.estado()
        return {
            "escenario": nombre, "segundos": segundos,
            "arranque_hasta_activo_s": round(t_act, 3),
            "arranque_hasta_cadena_lista_s": round(t_listo, 3),
            "cuadros_perdidos_en_la_ventana": e.cuadros_perdidos - perdidos_ini,
            "cuadros_perdidos_total": e.cuadros_perdidos,
            "latencia_estimada_ms": e.latencia_ms, "ms_por_cuadro": e.ms_por_cuadro,
            "activo": e.activo, "error": e.error, "aviso": e.aviso, "pasando_sin_limpiar": e.pasando_sin_limpiar,
            "fotos_por_segundo": None, "_t": time.perf_counter() - t0,
        }
    finally:
        c.cerrar()


def corrida_cambios():
    """Arranque en frío, cambio de modo en caliente y cambio de micrófono."""
    c = ClienteServicio(fabrica_cadena=F.fabrica_lenta, silenciar_salida=True)
    r = {}
    try:
        t0 = time.perf_counter()
        c.iniciar(Config(microfono=MIC_A, salida=SALIDA, modo=MODO_RUIDO))
        r["frio_iniciar_retorna_s"] = round(time.perf_counter() - t0, 4)
        esperar(lambda: c.estado().activo)
        r["frio_hasta_activo_s"] = round(time.perf_counter() - t0, 3)
        esperar(lambda: not c.estado().cargando)
        r["frio_hasta_cadena_lista_s(fabrica de 1,5 s)"] = round(time.perf_counter() - t0, 3)
        time.sleep(1.0)
        f0 = c.fotos_recibidas
        time.sleep(2.0)
        r["fotos_de_estado_por_segundo"] = (c.fotos_recibidas - f0) / 2.0
        # cambio de modo en caliente (la cadena nueva tarda 1,5 s en armarse)
        p0 = c.estado().cuadros_perdidos
        t1 = time.perf_counter()
        c.aplicar(Config(microfono=MIC_A, salida=SALIDA, modo=MODO_RUIDO_Y_VOCES))
        r["aplicar_retorna_s"] = round(time.perf_counter() - t1, 4)
        esperar(lambda: c.estado().cargando, 2)
        esperar(lambda: not c.estado().cargando)
        r["modo_hasta_cadena_nueva_s(fabrica de 1,5 s)"] = round(time.perf_counter() - t1, 3)
        r["modo_activo_todo_el_tiempo"] = c.estado().activo
        time.sleep(0.5)
        r["modo_cuadros_perdidos_en_el_cambio"] = c.estado().cuadros_perdidos - p0
        # cambio de micrófono (reabre el puente)
        p0 = c.estado().cuadros_perdidos
        t2 = time.perf_counter()
        c.aplicar(Config(microfono=MIC_B, salida=SALIDA, modo=MODO_RUIDO_Y_VOCES))
        esperar(lambda: c.estado().microfono == MIC_B and c.estado().activo)
        r["mic_hasta_estado_con_mic_nuevo_s"] = round(time.perf_counter() - t2, 3)
        chequear_no_airpods(c.estado())
        time.sleep(2.0)
        e = c.estado()
        r["mic_cuadros_perdidos_2s_despues"] = e.cuadros_perdidos - p0
        r["mic_activo"] = e.activo
        r["mic_error"] = e.error
        r["mic_aviso"] = e.aviso
        r["latencia_estimada_ms_realtek"] = e.latencia_ms
        # detener / cerrar
        t3 = time.perf_counter()
        c.detener()
        r["detener_hasta_inactivo_s"] = round(esperar(lambda: not c.estado().activo), 3)
        p = c._proceso
        t4 = time.perf_counter()
        c.cerrar()
        r["cerrar_s"] = round(time.perf_counter() - t4, 3)
        r["trabajador_salio_en_orden"] = (p.exitcode == 0)
        _ = t3
    finally:
        c.cerrar()
    return r


def medir_listar():
    c = ClienteServicio()
    tiempos = []
    for _ in range(5):
        t0 = time.perf_counter()
        c.listar_dispositivos()
        tiempos.append(time.perf_counter() - t0)
    c.cerrar()
    return {"listar_dispositivos_ms": [round(t * 1000, 1) for t in tiempos]}


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    res = {"dispositivos": {"microfono": MIC_A, "microfono_2": MIC_B, "salida_en_silencio": SALIDA}}
    res["listar"] = medir_listar()
    print(res["listar"], flush=True)
    res["corridas"] = []
    for fabrica, nombre in ((F.fabrica_nula, "cadena_nula"),
                            (F.fabrica_demora_3ms, "cadena_3ms_por_cuadro")):
        r = corrida_estable(fabrica, 8.0, nombre)
        r.pop("_t"); r.pop("fotos_por_segundo")
        res["corridas"].append(r)
        print(r, flush=True)
    res["cambios"] = corrida_cambios()
    print(res["cambios"], flush=True)
    with open(os.path.join(AQUI, "resultados_reales.json"), "w", encoding="utf-8") as f:
        json.dump(res, f, ensure_ascii=False, indent=2)


if __name__ == "__main__":
    main()
