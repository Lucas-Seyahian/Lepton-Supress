"""
Proceso trabajador de Lepton Supress (el que maneja el audio en vivo).

Decisión del coordinador: la ventana y el audio NO comparten proceso, para
que la ventana nunca corte el audio. Este archivo es lo que corre en el
proceso aparte (multiprocessing, modo "spawn"). Habla con la ventana por una
tubería (Pipe):

  ventana -> trabajador   ("iniciar", cfg_dict) ("detener",) ("aplicar", cfg_dict)
                          ("reabrir", cfg_dict)
                          ("calibrar", cfg_dict, segundos, id)
                          ("medir_motores", motores, segundos, id) ("cerrar",)
  trabajador -> ventana   ("listo", pid)
                          ("estado", estado_dict)        unas 10 veces por segundo
                          ("rendimiento", dict)          freno de energía, prioridad, MMCSS
                          ("calib_progreso", id, fraccion)
                          ("calib_fin", id, nivel_o_None, error_o_None)
                          ("medicion_fin", id, resultados)
                          ("cerrado",)

Al arrancar, el trabajador le saca el freno de energía a su propio proceso y
le sube la prioridad; los hilos del camino del audio se anotan en MMCSS
"Pro Audio" (ver rendimiento.py). Si alguna de esas funciones falla, sigue
igual y lo informa en el mensaje "rendimiento".

Si la ventana desaparece (la tubería se corta), el trabajador se apaga solo:
nunca queda un proceso colgado.
"""

from __future__ import annotations

import threading
from dataclasses import asdict, dataclass, fields
from typing import Callable, Optional

from lepton_supress.contrato import Config

INTERVALO_ESTADO = 0.1      # segundos entre fotos de estado


@dataclass
class OpcionesTrabajador:
    """Todo lo que se le pasa al proceso nuevo (tiene que poder 'picklearse')."""
    fabrica_cadena: Optional[Callable] = None    # None = lepton_supress.motores.crear_cadena
    medir_nivel_voz: Optional[Callable] = None   # None = lepton_supress.motores.medir_nivel_voz
    fabrica_backend: Optional[Callable] = None   # None = la placa de sonido real
    silenciar_salida: bool = False               # True = a la salida va silencio (pruebas)
    # Ajustes de rendimiento (ver rendimiento.py). Se pueden apagar para medir el "antes".
    prioridad: Optional[str] = "above_normal"    # 'normal', 'above_normal', 'high' o None
    quitar_freno_energia: bool = True
    mmcss: bool = True
    simular_falla_rendimiento: bool = False      # solo pruebas: como un Windows sin esas funciones


def _cfg_desde_dict(d: dict) -> Config:
    validos = {f.name for f in fields(Config)}
    return Config(**{k: v for k, v in (d or {}).items() if k in validos})


def principal(conn, opciones: OpcionesTrabajador) -> None:
    """Punto de entrada del proceso trabajador."""
    import os
    from lepton_supress.audio import rendimiento
    from lepton_supress.audio.cadena import fabrica_motores, medir_nivel_motores
    from lepton_supress.audio.servicio import NucleoServicio

    candado_envio = threading.Lock()
    fin = threading.Event()

    def enviar(msg):
        with candado_envio:
            try:
                conn.send(msg)
            except (OSError, EOFError, BrokenPipeError):
                fin.set()          # la ventana ya no está

    # Ajustes de rendimiento del propio proceso (nunca cortan el arranque).
    if opciones.simular_falla_rendimiento:
        rendimiento.SIMULAR_FALLA = True
    try:
        info_proceso = rendimiento.preparar_proceso(opciones.prioridad,
                                                    opciones.quitar_freno_energia)
    except Exception as e:  # noqa: BLE001
        info_proceso = {"freno_quitado": False, "prioridad": None, "error": str(e)}

    if opciones.fabrica_backend is not None:
        backend = opciones.fabrica_backend()
    else:
        from lepton_supress.audio.puente import BackendSounddevice
        backend = BackendSounddevice(usar_mmcss=opciones.mmcss)

    nucleo = NucleoServicio(
        backend,
        fabrica_cadena=opciones.fabrica_cadena or fabrica_motores,
        medir_nivel=opciones.medir_nivel_voz or medir_nivel_motores,
        silenciar_salida=opciones.silenciar_salida,
        enviar=enviar,
        usar_mmcss=opciones.mmcss)
    nucleo.info_proceso = info_proceso

    def bucle_estado():
        ultimo_rend = None
        while not fin.is_set():
            try:
                nucleo.vigilar()
                enviar(("estado", asdict(nucleo.foto())))
                rend = nucleo.info_rendimiento()
                if rend != ultimo_rend:
                    enviar(("rendimiento", rend))
                    ultimo_rend = rend
            except Exception:
                pass
            fin.wait(INTERVALO_ESTADO)

    hilo_estado = threading.Thread(target=bucle_estado, name="lepton-estado", daemon=True)
    hilo_estado.start()
    enviar(("listo", os.getpid()))

    try:
        while not fin.is_set():
            try:
                if not conn.poll(0.2):
                    continue
                msg = conn.recv()
            except (EOFError, OSError):
                break                       # la ventana se cerró o murió
            orden = msg[0]
            try:
                if orden == "iniciar":
                    nucleo.iniciar(_cfg_desde_dict(msg[1]))
                elif orden == "detener":
                    nucleo.detener()
                elif orden == "aplicar":
                    nucleo.aplicar(_cfg_desde_dict(msg[1]))
                elif orden == "reabrir":
                    nucleo.reabrir(_cfg_desde_dict(msg[1]))
                elif orden == "calibrar":
                    nucleo.calibrar(_cfg_desde_dict(msg[1]), msg[2], msg[3])
                elif orden == "medir_motores":
                    nucleo.medir_motores(msg[1], msg[2], msg[3])
                elif orden == "cerrar":
                    break
                elif orden == "_prueba_morir":       # solo para pruebas automáticas
                    os._exit(3)
            except Exception as e:  # noqa: BLE001 - una orden rota no tumba el servicio
                nucleo._error_fatal = f"Error interno del servicio de audio: {type(e).__name__}: {e}"
    finally:
        try:
            nucleo.cerrar()
        finally:
            enviar(("estado", asdict(nucleo.foto())))
            enviar(("cerrado",))
            fin.set()
            hilo_estado.join(timeout=1)
            try:
                conn.close()
            except Exception:
                pass
