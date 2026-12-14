"""
Diagnóstico de audio de Lepton Supress (para soporte en la oficina).

    python -m lepton_supress.audio.diagnostico
    python -m lepton_supress.audio.diagnostico --microfono Jabra --salida Realtek
    python -m lepton_supress.audio.diagnostico --con-limpieza    (usa el motor real)
    python -m lepton_supress.audio.diagnostico --solo-motores    (sin micrófono ni salida)
    python -m lepton_supress.audio.diagnostico --medir-motores   (todo lo anterior + motores)

Qué hace:
  1) Muestra los micrófonos y salidas que ve Windows (WASAPI) y cuáles
     elegiría la app sola. También la parte de "Limpiar lo que escucho": las
     salidas con su tipo, la sugerencia, lo elegido y el último informe (todo
     SOLO LEYENDO: no silencia ni abre ningún aparato).
  2) (Opcional) Mide los motores "calidad" y "liviano" DENTRO del proceso de
     audio de verdad, a ritmo real (un cuadro cada 10 ms, ~10 s por motor),
     sin abrir micrófono ni salida. Muestra mediana, p99, máximo y % de
     cuadros de más de 10 ms (esos son los que harían cortar el audio), y si
     quedaron puestos el "sin freno de energía", la prioridad y MMCSS.
  3) Corre una prueba de 5 segundos con el servicio de verdad (proceso
     aparte), con la SALIDA EN SILENCIO (no se escucha nada), mostrando los
     medidores. Habla cerca del micrófono para ver moverse el nivel.

No guarda audio en ningún lado.
"""

from __future__ import annotations

import argparse
import sys
import time

from lepton_supress.contrato import MODO_APAGADO, MODO_RUIDO, NOMBRE_APP, Config
from lepton_supress.version import __version__


def _barra(db: float, ancho: int = 30) -> str:
    lleno = int(max(0.0, min(1.0, (db + 60.0) / 60.0)) * ancho)
    return "#" * lleno + "." * (ancho - lleno)


def medir_motores(segundos: float = 10.0, motores=("calidad", "liviano")) -> int:
    """Medición de motores a ritmo real dentro de un trabajador de verdad."""
    import threading
    from lepton_supress.audio import ClienteServicio
    print(f"Midiendo motores a ritmo real ({segundos:.0f} s cada uno, sin micrófono ni salida)...",
          flush=True)
    servicio = ClienteServicio()
    fin = threading.Event()
    res = {}
    try:
        servicio.medir_motores(motores, segundos, lambda r: (res.update(r), fin.set()))
        if not fin.wait(60 + 3 * segundos * len(motores)):
            print("La medición no terminó a tiempo.")
            return 1
    finally:
        servicio.cerrar()
    if res.get("error"):
        print("No se pudo medir:", res["error"])
        return 1
    print(f"  {'motor':9s} {'mediana':>8s} {'p99':>7s} {'máx':>7s} {'> 10 ms':>8s} {'carga':>7s}")
    codigo = 0
    for motor, r in res["motores"].items():
        if "error" in r:
            print(f"  {motor:9s} ERROR: {r['error']}")
            codigo = 1
            continue
        print(f"  {motor:9s} {r['mediana_ms']:6.2f}ms {r['p99_ms']:5.2f}ms {r['max_ms']:5.2f}ms "
              f"{r['pct_mayor_10ms']:7.1f}% {r['segundos_carga']:5.1f} s")
        if r["pct_mayor_10ms"] > 1.0:
            print(f"    -> con '{motor}' esta PC no llega a tiempo: el audio se cortaría.")
            codigo = 1
    rend = res.get("rendimiento") or {}
    freno = rend.get("freno_leido_ahora")
    print("  Sin freno de energía:", "sí" if (freno or {}).get("sin_freno") else
          ("no" if freno is not None else "no se pudo verificar (Windows no lo informa)"))
    print("  Prioridad del proceso:", rend.get("prioridad_ahora") or "no se pudo leer")
    print("  MMCSS 'Pro Audio' en el hilo que mide:", "sí" if rend.get("mmcss_medicion") else "no")
    print()
    return codigo


def seccion_llamada() -> str:
    """Texto de "Limpiar lo que escucho" para el Diagnóstico. SOLO LEE."""
    from lepton_supress.contrato import cargar_config
    from lepton_supress.llamada import informe
    salidas, error = [], None
    backend = None
    try:
        from lepton_supress.llamada.backend_wasapi import BackendWasapi
        from lepton_supress.llamada.sesion import leer_salidas
        backend = BackendWasapi()
        try:
            from lepton_supress.llamada.silencio import ApiVolumenWindows
            api = ApiVolumenWindows()
        except Exception:  # noqa: BLE001 - sin el tipo igual se listan
            api = None
        salidas = leer_salidas(backend, api, refrescar=False)
    except Exception as e:  # noqa: BLE001
        error = f"{type(e).__name__}: {e}"
    finally:
        if backend is not None:
            try:
                backend.cerrar()
            except Exception:  # noqa: BLE001
                pass
    try:
        cfg = cargar_config()
    except Exception:  # noqa: BLE001
        cfg = Config()
    return informe.texto_diagnostico(salidas, cfg, informe.leer_ultimo(), error)


def _buscar(lista, parte):
    if not parte:
        return None
    hallados = [d for d in lista if parte.lower() in d.nombre.lower()]
    if len(hallados) != 1:
        nombres = ", ".join(d.nombre for d in hallados) or "ninguno"
        raise SystemExit(f"'{parte}' tiene que coincidir con UN dispositivo (coinciden: {nombres}).")
    return hallados[0].nombre


def main(argv=None) -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description=f"Diagnóstico de audio de {NOMBRE_APP} (versión {__version__})")
    ap.add_argument("--microfono", help="parte del nombre del micrófono (si no, el que elige la app)")
    ap.add_argument("--salida", help="parte del nombre de la salida (igual va en silencio)")
    ap.add_argument("--segundos", type=float, default=5.0)
    ap.add_argument("--con-limpieza", action="store_true",
                    help="usar el motor de limpieza real (tarda unos segundos en cargar)")
    ap.add_argument("--medir-motores", action="store_true",
                    help="además medir los motores a ritmo real (sin micrófono ni salida)")
    ap.add_argument("--solo-motores", action="store_true",
                    help="SOLO medir los motores (no abre micrófono ni salida)")
    ap.add_argument("--segundos-motor", type=float, default=10.0)
    args = ap.parse_args(argv)
    if args.solo_motores:
        print(f"=== {NOMBRE_APP}: medición de motores ===")
        print(f"Versión: {__version__}\n")
        return medir_motores(args.segundos_motor)

    from lepton_supress.audio import ClienteServicio
    from lepton_supress.audio.cadena import fabrica_sin_limpieza
    from lepton_supress.audio.dispositivos import elegir_microfono, elegir_salida, leer_wasapi

    print(f"=== {NOMBRE_APP}: diagnóstico de audio ===")
    print(f"Versión: {__version__}\n")
    crudos = leer_wasapi(refrescar=False)
    from lepton_supress.audio.dispositivos import armar_listado
    ls = armar_listado(crudos)
    for titulo, lista in (("MICRÓFONOS", ls.microfonos), ("SALIDAS", ls.salidas)):
        print(titulo)
        for d in lista:
            marcas = []
            if d.predeterminado:
                marcas.append("predeterminado de Windows")
            if d.cable_virtual:
                marcas.append("CABLE VIRTUAL")
            if d.virtual_de_terceros:
                marcas.append("virtual de otro programa")
            extra = f"  [{', '.join(marcas)}]" if marcas else ""
            print(f"  - {d.nombre_corto:28s} {d.nombre}{extra}")
        print()
    print("Micrófono virtual (VB-CABLE):", "instalado" if ls.hay_cable_virtual else "NO INSTALADO")
    if ls.nombre_microfono_virtual:
        print(f"  En Meet/Zoom/Teams hay que elegir el micrófono «{ls.nombre_microfono_virtual}».")

    mic_auto = elegir_microfono(crudos, None)
    sal_auto = elegir_salida(crudos, None)
    print("La app usaría sola -> micrófono:",
          mic_auto.dispositivo.nombre if mic_auto.dispositivo else f"NINGUNO ({mic_auto.error})")
    print("                   -> salida:   ",
          sal_auto.dispositivo.nombre if sal_auto.dispositivo else f"NINGUNA ({sal_auto.error})")
    print()
    print(seccion_llamada(), flush=True)

    codigo_motores = medir_motores(args.segundos_motor) if args.medir_motores else 0

    microfono = _buscar(ls.microfonos, args.microfono)
    salida = _buscar(ls.salidas, args.salida)
    if salida is None and not ls.hay_cable_virtual:
        # Solo para esta prueba (en silencio): la salida predeterminada.
        pred = next((d for d in ls.salidas if d.predeterminado), None)
        if pred is None:
            print("No hay ninguna salida de audio para la prueba.")
            return 1
        salida = pred.nombre
        print(f"(Para la prueba se usa la salida '{pred.nombre_corto}' EN SILENCIO.)")

    cfg = Config(microfono=microfono, salida=salida,
                 modo=MODO_RUIDO if args.con_limpieza else MODO_APAGADO)
    servicio = ClienteServicio(
        fabrica_cadena=None if args.con_limpieza else fabrica_sin_limpieza,
        silenciar_salida=True)
    codigo = 0
    try:
        t0 = time.perf_counter()
        servicio.iniciar(cfg)
        while True:
            e = servicio.estado()
            if (e.activo and not e.cargando) or (not e.activo and e.error and not e.cargando):
                break
            if time.perf_counter() - t0 > 30:
                print("El servicio no arrancó en 30 segundos.")
                return 1
            time.sleep(0.05)
        t_arranque = time.perf_counter() - t0
        if not e.activo:
            print("NO ARRANCÓ:", e.error)
            return 1
        print(f"Arrancó en {t_arranque:.2f} s  |  micrófono: {e.microfono}  |  salida: {e.salida}")
        if e.aviso:
            print("Aviso:", e.aviso)
        print(f"Prueba de {args.segundos:.0f} s (la salida va en silencio). Hablá cerca del micrófono.\n")
        fin = time.perf_counter() + args.segundos
        while time.perf_counter() < fin:
            time.sleep(0.5)
            e = servicio.estado()
            print(f"  entrada {e.nivel_entrada_db:7.1f} dB {_barra(e.nivel_entrada_db)}  "
                  f"salida {e.nivel_salida_db:7.1f} dB  perdidos {e.cuadros_perdidos:3d}  "
                  f"motor {e.ms_por_cuadro:5.2f} ms  latencia {e.latencia_ms:5.1f} ms"
                  + ("  [SIN LIMPIAR]" if e.pasando_sin_limpiar else ""), flush=True)
            if not e.activo:
                print("Se detuvo:", e.error)
                codigo = 1
                break
        e = servicio.estado()
        print("\nRESULTADO:", "BIEN" if (e.activo and e.cuadros_perdidos <= 5) else "REVISAR",
              f"(cuadros perdidos: {e.cuadros_perdidos}, latencia estimada: {e.latencia_ms:.1f} ms)")
        if e.nivel_entrada_db <= -100:
            print("Ojo: el micrófono no está mandando sonido (¿silenciado?).")
    finally:
        servicio.cerrar()
    return codigo or codigo_motores


if __name__ == "__main__":
    raise SystemExit(main())
