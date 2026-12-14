"""
Proceso de "Limpiar lo que escucho" (lo que llega de la llamada).

Igual que el micrófono (lepton_supress/audio/trabajador.py), el audio de la
llamada corre en un PROCESO APARTE: ni la ventana ni el micrófono lo pueden
trabar, y si este proceso se cae, la ventana y el micrófono siguen. Se lanza
con multiprocessing en modo "spawn" y habla con la ventana por una tubería:

  ventana -> proceso   ("prender", paso, auriculares, motor, sin_limpiar)
                       ("apagar",) ("motor", motor) ("sin_limpiar", bool)
                       ("silenciar_de_nuevo",) ("cerrar",)
  proceso -> ventana   ("listo", pid)
                       ("estado", dict de EstadoLlamada)   unas 10 veces por segundo
                       ("rendimiento", dict)                freno de energía, prioridad, MMCSS
                       ("cerrado",)

Los aparatos se piden por NOMBRE: el proceso los busca en su propia lista
(recién leída) con la misma regla que el micrófono (contrato.buscar_nombre:
si Windows le cambió el número a un USB, lo encuentra igual).

Al arrancar: sin freno de energía y prioridad un poco más alta (solo este
proceso); el hilo que limpia se anota en MMCSS "Pro Audio" (ver
audio/rendimiento.py). También devuelve el sonido al parlante de paso si la
vez anterior quedó silenciado (Lepton Supress se cerró de golpe).

Al apagar, al cerrarse o si la ventana desaparece (la tubería se corta), el
parlante de paso vuelve a quedar como estaba. Si este proceso muere de golpe,
la marca en disco (silencio.py) permite restaurarlo después: lo hace el
cliente enseguida (cliente.py) o la próxima vez que se abre.
"""

from __future__ import annotations

import time
from dataclasses import asdict, dataclass
from typing import Callable, Optional

INTERVALO_ESTADO = 0.1          # segundos entre fotos de estado
INTERVALO_SILENCIO = 1.0        # cada cuánto se pregunta a Windows si sigue silenciado
INTERVALO_INFORME = 60.0        # cada cuánto se reescribe el último informe mientras anda

MENSAJE_SIN_SONIDO = ("No pude abrir el sonido de Windows para escuchar la llamada. Tocá "
                      "«Reintentar»; si sigue igual, reiniciá la computadora o avisale a soporte.")


@dataclass
class OpcionesLlamada:
    """Todo lo que se le pasa al proceso nuevo (tiene que poder 'picklearse')."""
    fabrica_backend: Optional[Callable] = None   # None = la placa real (PyAudioWPatch)
    fabrica_api: Optional[Callable] = None       # None = el control de volumen real de Windows
    fabrica_cadena: Optional[Callable] = None    # None = los motores de siempre
    ruta_marca: Optional[str] = None             # None = %APPDATA%\LeptonSupress\llamada\...
    ruta_informe: Optional[str] = None           # None = %APPDATA%\LeptonSupress\llamada\ultimo_informe.txt
    prioridad: Optional[str] = "above_normal"
    quitar_freno_energia: bool = True
    mmcss: bool = True


class Trabajo:
    """Lo que hace el proceso, sin la tubería (así se prueba directo, en el mismo proceso)."""

    def __init__(self, opciones: OpcionesLlamada, info_proceso: Optional[dict] = None):
        from lepton_supress.llamada.sesion import SesionLlamada
        self.opciones = opciones
        if opciones.fabrica_backend is not None:
            backend = opciones.fabrica_backend()
        else:
            from lepton_supress.llamada.backend_wasapi import BackendWasapi
            backend = BackendWasapi()
        api = None
        try:
            if opciones.fabrica_api is not None:
                api = opciones.fabrica_api()
            else:
                from lepton_supress.llamada.silencio import ApiVolumenWindows
                api = ApiVolumenWindows()
        except Exception:  # noqa: BLE001 - sin control de volumen igual anda (con aviso)
            api = None
        self.sesion = SesionLlamada(backend, api, fabrica_cadena=opciones.fabrica_cadena,
                                    ruta_marca=opciones.ruta_marca, usar_mmcss=opciones.mmcss)
        self.sesion.info_proceso = dict(info_proceso or {})
        self.error: Optional[str] = None
        self.corte: Optional[str] = None
        self.aviso_info: Optional[str] = None
        self._estaba_activo = False
        self._t_informe = 0.0
        try:
            self.aviso_info = self.sesion.restaurar_pendiente()
        except Exception:  # noqa: BLE001
            pass

    # ------------------------------------------------------------ órdenes
    def prender(self, paso: Optional[str], auriculares: Optional[str], motor: str,
                sin_limpiar: bool) -> None:
        from lepton_supress.contrato import buscar_nombre
        from lepton_supress.llamada import estado as E
        from lepton_supress.llamada.dispositivos import (MENSAJE_FALTA_AURICULARES,
                                                         MENSAJE_FALTA_PASO, nombre_corto)
        self.error = self.corte = None
        if self.sesion.camino.activo:
            self.sesion.apagar("Se vuelve a prender con otros datos.")
        try:
            salidas = self.sesion.actualizar_salidas()
        except Exception as e:  # noqa: BLE001
            self.error = f"No pude leer los aparatos de sonido de Windows. (Detalle técnico: {e})"
            return
        nombres = [s.nombre for s in salidas]
        if not paso:
            self.error = MENSAJE_FALTA_PASO
            return
        if not auriculares:
            self.error = MENSAJE_FALTA_AURICULARES
            return
        n_paso, n_aur = buscar_nombre(nombres, paso), buscar_nombre(nombres, auriculares)
        if n_paso is None:
            self.corte = E.CORTE_FALTA_PASO
            self.error = f"No encuentro «{nombre_corto(paso)}»."
            self.sesion.anotar("No está el parlante de paso elegido.")
            return
        if n_aur is None:
            self.corte = E.CORTE_FALTA_AURICULARES
            self.error = f"No encuentro tus auriculares «{nombre_corto(auriculares)}»."
            self.sesion.anotar("No están los auriculares elegidos.")
            return
        s_paso = next(s for s in salidas if s.nombre == n_paso)
        s_aur = next(s for s in salidas if s.nombre == n_aur)
        problema = self.sesion.prender(s_paso, s_aur, motor, sin_limpiar)
        if problema:
            self.error = problema
        self._estaba_activo = self.sesion.camino.activo
        self._t_informe = 0.0

    def apagar(self) -> None:
        aviso = self.sesion.apagar()
        self.error, self.corte = aviso, None
        self._estaba_activo = False
        self.guardar_informe()

    def cambiar_motor(self, motor: str) -> None:
        self.sesion.cambiar_motor(motor)

    def poner_sin_limpiar(self, valor: bool) -> None:
        self.sesion.poner_sin_limpiar(valor)

    def silenciar_de_nuevo(self) -> None:
        aviso = self.sesion.volver_a_silenciar()
        if aviso:
            self.aviso_info = aviso

    def cerrar(self) -> None:
        try:
            self.sesion.cerrar()
        finally:
            self.guardar_informe()

    def guardar_informe(self) -> None:
        try:
            self.sesion.guardar_informe(self.opciones.ruta_informe)
        except Exception:  # noqa: BLE001 - el informe nunca molesta al audio
            pass

    # ------------------------------------------------------------ cada 100 ms
    def foto(self) -> dict:
        from lepton_supress.llamada.estado import EstadoLlamada
        s = self.sesion
        m = s.revisar()
        if self._estaba_activo and not m.activo:
            # Se apagó solo: se desconectó un aparato (el silencio ya se devolvió).
            self.corte = s.camino.ultimo_corte
            self.error = s.error
            self.guardar_informe()
        self._estaba_activo = m.activo
        if m.activo and time.monotonic() - self._t_informe >= INTERVALO_INFORME:
            self._t_informe = time.monotonic()
            self.guardar_informe()
        paso, aur = s.camino.paso, s.camino.auriculares
        e = EstadoLlamada(
            activo=m.activo, preparando=m.preparando, motor=m.motor,
            sin_limpiar_pedido=m.sin_limpiar_pedido, pasando_sin_limpiar=m.pasando_sin_limpiar,
            llega_audio=m.llega_audio, nivel_entrada_db=m.nivel_entrada_db,
            nivel_salida_db=m.nivel_salida_db,
            paso=paso.nombre if (paso and m.activo) else None,
            auriculares=aur.nombre if (aur and m.activo) else None,
            error=None if m.activo else self.error, corte=None if m.activo else self.corte,
            avisos=s.avisos(m), silencio_quitado=bool(m.activo and s.silencio_quitado),
            aviso_info=self.aviso_info,
            ms_mediana=m.ms_mediana, ms_peor=m.ms_peor, cuadros_medidos=m.cuadros_medidos,
            latencia_ms=m.latencia_ms, cortes=m.cortes, perdidos=m.perdidos,
            recortes=m.recortes, atrasados=m.atrasados)
        return asdict(e)

    def revisar_silencio(self) -> None:
        try:
            self.sesion.revisar_silencio()
        except Exception:  # noqa: BLE001
            pass

    def rendimiento(self) -> dict:
        info = dict(self.sesion.info_proceso)
        info["hilo de audio con MMCSS"] = self.sesion.camino.mmcss_activo
        return info


def principal(conn, opciones: OpcionesLlamada) -> None:
    """Punto de entrada del proceso de la llamada."""
    import os
    from lepton_supress.audio import rendimiento

    def enviar(msg) -> bool:
        try:
            conn.send(msg)
            return True
        except (OSError, EOFError, BrokenPipeError, ValueError):
            return False

    try:
        info = rendimiento.preparar_proceso(opciones.prioridad, opciones.quitar_freno_energia)
    except Exception as e:  # noqa: BLE001
        info = {"freno_quitado": False, "prioridad": None, "error": str(e)}

    trabajo: Optional[Trabajo] = None
    error_inicio: Optional[str] = None

    def crear() -> None:
        """Abre el sonido de Windows. Si no se puede, el proceso sigue vivo y lo
        avisa (así "Reintentar" vuelve a probar, sin caídas en cadena)."""
        nonlocal trabajo, error_inicio
        try:
            trabajo = Trabajo(opciones, info)
            error_inicio = None
        except Exception as e:  # noqa: BLE001
            trabajo = None
            error_inicio = f"{MENSAJE_SIN_SONIDO} (Detalle técnico: {type(e).__name__}: {e})"

    def foto_sin_trabajo() -> dict:
        from lepton_supress.llamada.estado import EstadoLlamada
        return asdict(EstadoLlamada(error=error_inicio))

    crear()
    enviar(("listo", os.getpid()))
    if trabajo is not None:
        enviar(("rendimiento", trabajo.rendimiento()))
    proximo_estado = proximo_silencio = time.monotonic()
    ultimo_rend = None
    try:
        while True:
            espera = max(0.0, min(proximo_estado, proximo_silencio) - time.monotonic())
            try:
                hay = conn.poll(espera)
                msg = conn.recv() if hay else None
            except (EOFError, OSError):
                break                       # la ventana se cerró o murió
            if msg is not None:
                orden = msg[0]
                if orden == "cerrar":
                    break
                if orden == "_prueba_morir":            # solo para pruebas automáticas
                    os._exit(3)
                if trabajo is None and orden == "prender":
                    crear()
                try:
                    if trabajo is None:
                        pass
                    elif orden == "prender":
                        trabajo.prender(msg[1], msg[2], msg[3], msg[4])
                    elif orden == "apagar":
                        trabajo.apagar()
                    elif orden == "motor":
                        trabajo.cambiar_motor(msg[1])
                    elif orden == "sin_limpiar":
                        trabajo.poner_sin_limpiar(msg[1])
                    elif orden == "silenciar_de_nuevo":
                        trabajo.silenciar_de_nuevo()
                except Exception as e:  # noqa: BLE001 - una orden rota no tumba el proceso
                    trabajo.error = f"Error interno: {type(e).__name__}: {e}"
                    trabajo.sesion.anotar(trabajo.error)
            ahora = time.monotonic()
            if ahora >= proximo_silencio:
                if trabajo is not None:
                    trabajo.revisar_silencio()
                proximo_silencio = ahora + INTERVALO_SILENCIO
            if ahora >= proximo_estado:
                if trabajo is None:
                    foto = foto_sin_trabajo()
                else:
                    try:
                        foto = trabajo.foto()
                    except Exception as e:  # noqa: BLE001
                        foto = None
                        trabajo.sesion.anotar(f"Error al revisar: {type(e).__name__}: {e}")
                if foto is not None and not enviar(("estado", foto)):
                    break
                if trabajo is not None:
                    rend = trabajo.rendimiento()
                    if rend != ultimo_rend:
                        enviar(("rendimiento", rend))
                        ultimo_rend = rend
                proximo_estado = time.monotonic() + INTERVALO_ESTADO
    finally:
        try:
            if trabajo is not None:
                trabajo.cerrar()
        finally:
            try:
                enviar(("estado", trabajo.foto() if trabajo is not None else foto_sin_trabajo()))
            except Exception:  # noqa: BLE001
                pass
            enviar(("cerrado",))
            try:
                conn.close()
            except Exception:  # noqa: BLE001
                pass
