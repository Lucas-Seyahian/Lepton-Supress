"""
ClienteLlamada: lo que usa la ventana para "Limpiar lo que escucho".

Igual que audio/cliente.py (el del micrófono), pero para la llamada:

  - El audio corre en un PROCESO APARTE (trabajador.py). Se lanza recién al
    prender y se cierra al apagar (así, apagado, no ocupa memoria).
  - listar_salidas() se resuelve acá, en el proceso de la ventana, y SOLO LEE
    (la lista de Windows y el tipo de cada aparato).
  - estado() devuelve la última foto que mandó el proceso. No bloquea.
  - Si el proceso se muere de golpe: enseguida se le devuelve el sonido al
    parlante de paso (la marca en disco de silencio.py) y, si la persona lo
    tenía prendido, se vuelve a abrir solo. Si se cae muchas veces seguidas
    (REINICIOS_MAXIMOS en VENTANA_REINICIOS segundos), se deja de intentar y se
    avisa.
  - Sin proceso andando (al abrir la app, o al apagar mientras esperaba un
    aparato), restaurar_pendiente() devuelve el sonido a un parlante que quedó
    silenciado de una vez anterior (por ejemplo, si se apagó la computadora con
    la función prendida).

Los métodos pueden tardar (lanzar o cerrar el proceso, leer la lista): la
ventana los llama desde un hilo aparte (ui/puente_llamada.py).
"""

from __future__ import annotations

import multiprocessing
import threading
import time
from dataclasses import replace
from typing import Callable, List, Optional

from lepton_supress.contrato import MOTOR_CALIDAD
from lepton_supress.llamada.estado import EstadoLlamada, estado_desde_dict
from lepton_supress.llamada.trabajador import OpcionesLlamada, principal

REINICIOS_MAXIMOS = 3
VENTANA_REINICIOS = 120.0
ESPERA_CIERRE = 3.0

MENSAJE_SE_CAYO = ("La parte que limpia lo que escuchás se cerró de golpe y la volví a abrir. "
                   "Si se repite, avisale a soporte.")
MENSAJE_NO_SE_PUDO = ("La parte que limpia lo que escuchás se cerró de golpe varias veces y la "
                      "dejé apagada. Tocá «Reintentar»; si sigue igual, avisale a soporte.")
MENSAJE_NO_ARRANCA = ("No se pudo poner en marcha la limpieza de lo que escuchás. Cerrá y volvé "
                      "a abrir Lepton Supress; si sigue igual, avisale a soporte.")


class ClienteLlamada:
    def __init__(self, fabrica_backend: Optional[Callable] = None,
                 fabrica_api: Optional[Callable] = None,
                 fabrica_cadena: Optional[Callable] = None,
                 ruta_marca: Optional[str] = None, ruta_informe: Optional[str] = None,
                 prioridad: Optional[str] = "above_normal", quitar_freno_energia: bool = True,
                 mmcss: bool = True, reloj: Callable[[], float] = time.monotonic):
        self._opciones = OpcionesLlamada(
            fabrica_backend=fabrica_backend, fabrica_api=fabrica_api,
            fabrica_cadena=fabrica_cadena, ruta_marca=ruta_marca, ruta_informe=ruta_informe,
            prioridad=prioridad, quitar_freno_energia=quitar_freno_energia, mmcss=mmcss)
        self._reloj = reloj
        self._ctx = multiprocessing.get_context("spawn")
        self._candado = threading.RLock()
        self._candado_envio = threading.Lock()
        self._estado = EstadoLlamada()
        self._proceso = None
        self._conn = None
        self._hilo = None
        self._cerrando_proceso = None       # el proceso que se está cerrando a propósito
        self._cerrado = False
        self._pedido: Optional[tuple] = None   # (paso, auriculares, motor, sin_limpiar) si está prendido
        self._caidas: List[float] = []
        self._reinicios = 0
        self._aviso_caida: Optional[str] = None
        self._aviso_restaurado: Optional[str] = None   # lo que hizo restaurar_pendiente()
        self._backend_local = None
        self._api_local = None
        self.pid_trabajador: Optional[int] = None
        self.rendimiento: Optional[dict] = None
        self.fotos_recibidas = 0

    # ================================================================ lista (solo lectura)
    def listar_salidas(self):
        """Salidas de Windows con su tipo (lista de dispositivos.Salida)."""
        from lepton_supress.llamada.sesion import leer_salidas
        with self._candado:
            if self._backend_local is None:
                if self._opciones.fabrica_backend is not None:
                    self._backend_local = self._opciones.fabrica_backend()
                else:
                    from lepton_supress.llamada.backend_wasapi import BackendWasapi
                    self._backend_local = BackendWasapi()
            if self._api_local is None:
                self._api_local = self._crear_api()
            return leer_salidas(self._backend_local, self._api_local, refrescar=True)

    def _crear_api(self):
        try:
            if self._opciones.fabrica_api is not None:
                return self._opciones.fabrica_api()
            from lepton_supress.llamada.silencio import ApiVolumenWindows
            return ApiVolumenWindows()
        except Exception:  # noqa: BLE001
            return None

    # ================================================================ órdenes
    def prender(self, paso: Optional[str], auriculares: Optional[str],
                motor: str = MOTOR_CALIDAD, sin_limpiar: bool = False) -> None:
        with self._candado:
            if self._cerrado:
                return
            self._pedido = (paso, auriculares, motor, bool(sin_limpiar))
            self._caidas.clear()
            self._aviso_caida = None
            self._aviso_restaurado = None
            if not self._asegurar_trabajador():
                return
            self._estado = replace(self._estado, arrancando=True, error=None, corte=None)
            self._enviar(("prender",) + self._pedido)

    def apagar(self) -> None:
        """Apaga y cierra el proceso (el parlante de paso vuelve a quedar como estaba)."""
        with self._candado:
            self._pedido = None
            self._aviso_caida = None
            habia_proceso = self._proceso is not None
        self._cerrar_trabajador()
        if not habia_proceso:
            # Sin proceso (por ejemplo, estaba esperando los auriculares): si quedó un
            # parlante silenciado de una vez anterior, se le devuelve el sonido acá.
            self.restaurar_pendiente()
        with self._candado:
            if not self._cerrado:
                aviso = self._estado.error if self._estado.error and not self._estado.activo \
                    and not self._estado.corte else None
                self._estado = EstadoLlamada(motor=self._estado.motor, error=aviso,
                                             reinicios=self._reinicios)

    def restaurar_pendiente(self) -> Optional[str]:
        """Si una vez anterior quedó un parlante silenciado (Lepton Supress se cerró de golpe,
        se apagó la computadora con la función prendida...), le devuelve el sonido.

        Solo cuando NO hay proceso de la llamada andando (si lo hay, ese parlante lo tiene
        silenciado a propósito). Lo llaman la ventana al abrir (por el puente, sin trabarla)
        y apagar() cuando no había proceso. Devuelve el texto para mostrar, o None.
        """
        with self._candado:
            if self._cerrado or self._vivo():
                return None
            try:
                from lepton_supress.llamada.silencio import GuardiaSilencio
                if self._api_local is None:
                    self._api_local = self._crear_api()
                if self._api_local is None:
                    return None
                # Con la ruta de fábrica se mira también la marca de la versión de prueba.
                rutas_viejas = [] if self._opciones.ruta_marca else None
                mensaje = GuardiaSilencio(self._api_local, self._opciones.ruta_marca,
                                          rutas_viejas=rutas_viejas).restaurar_pendiente()
            except Exception:  # noqa: BLE001 - se vuelve a intentar al prender o al abrir
                return None
            if mensaje:
                self._aviso_restaurado = mensaje
            return mensaje

    def cambiar_motor(self, motor: str) -> None:
        with self._candado:
            if self._pedido is not None:
                self._pedido = self._pedido[:2] + (motor,) + self._pedido[3:]
        self._enviar(("motor", motor))

    def poner_sin_limpiar(self, valor: bool) -> None:
        with self._candado:
            if self._pedido is not None:
                self._pedido = self._pedido[:3] + (bool(valor),)
        self._enviar(("sin_limpiar", bool(valor)))

    def volver_a_silenciar(self) -> None:
        self._enviar(("silenciar_de_nuevo",))

    def estado(self) -> EstadoLlamada:
        with self._candado:
            e = replace(self._estado, reinicios=self._reinicios)
            if self._aviso_caida and not e.error:
                e.aviso_info = self._aviso_caida
            elif self._aviso_restaurado and not e.error and not e.aviso_info:
                e.aviso_info = self._aviso_restaurado
            return e

    @property
    def prendido(self) -> bool:
        return self._pedido is not None

    def cerrar(self) -> None:
        with self._candado:
            if self._cerrado:
                return
            self._cerrado = True
            self._pedido = None
        self._cerrar_trabajador()
        for obj in (self._backend_local,):
            try:
                if obj is not None:
                    obj.cerrar()
            except Exception:  # noqa: BLE001
                pass

    # ================================================================ interno
    def _vivo(self) -> bool:
        p = self._proceso
        return p is not None and p.is_alive()

    def _asegurar_trabajador(self) -> bool:
        if self._vivo() and self._conn is not None:
            return True
        self._descartar()
        try:
            aca, alla = self._ctx.Pipe(duplex=True)
            p = self._ctx.Process(target=principal, args=(alla, self._opciones),
                                  name="LeptonSupress-llamada", daemon=True)
            p.start()
            alla.close()
        except Exception as e:  # noqa: BLE001
            self._estado = EstadoLlamada(error=f"{MENSAJE_NO_ARRANCA} (Detalle técnico: {e})")
            return False
        self._proceso, self._conn = p, aca
        self._hilo = threading.Thread(target=self._escuchar, args=(p, aca),
                                      name="lepton-llamada-escucha", daemon=True)
        self._hilo.start()
        return True

    def _descartar(self) -> None:
        p, self._proceso = self._proceso, None
        c, self._conn = self._conn, None
        if c is not None:
            try:
                c.close()
            except Exception:  # noqa: BLE001
                pass
        if p is not None:
            try:
                if p.is_alive():
                    p.terminate()
                p.join(timeout=2)
            except Exception:  # noqa: BLE001
                pass

    def _cerrar_trabajador(self) -> None:
        with self._candado:
            p, conn, hilo = self._proceso, self._conn, self._hilo
            self._cerrando_proceso = p
        if p is None:
            return
        self._enviar(("cerrar",))
        p.join(timeout=ESPERA_CIERRE)
        if p.is_alive():
            p.terminate()
            p.join(timeout=2)
            self._restaurar_local()      # se cortó a la fuerza: que el parlante no quede mudo
        if hilo is not None and hilo is not threading.current_thread():
            hilo.join(timeout=2)
        with self._candado:
            if self._proceso is p:
                self._proceso = self._conn = self._hilo = None
            if conn is not None:
                try:
                    conn.close()
                except Exception:  # noqa: BLE001
                    pass

    def _enviar(self, msg) -> bool:
        conn = self._conn
        if conn is None:
            return False
        with self._candado_envio:
            try:
                conn.send(msg)
                return True
            except (OSError, EOFError, BrokenPipeError, ValueError):
                return False

    def _restaurar_local(self) -> None:
        """Devuelve el sonido al parlante de paso con la marca que dejó el proceso."""
        try:
            from lepton_supress.llamada.silencio import GuardiaSilencio
            api = self._api_local or self._crear_api()
            if api is not None:
                GuardiaSilencio(api, self._opciones.ruta_marca, rutas_viejas=[]).restaurar_pendiente()
        except Exception:  # noqa: BLE001
            pass

    def _escuchar(self, proceso, conn) -> None:
        while True:
            try:
                msg = conn.recv()
            except (EOFError, OSError, ValueError):
                break
            except Exception:  # noqa: BLE001
                continue
            tipo = msg[0]
            if tipo == "estado":
                with self._candado:
                    if self._proceso is proceso:
                        e = estado_desde_dict(msg[1])
                        if self._pedido is None and proceso is not self._cerrando_proceso:
                            e.arrancando = False
                        self._estado = e
                        self.fotos_recibidas += 1
            elif tipo == "listo":
                self.pid_trabajador = msg[1]
            elif tipo == "rendimiento":
                self.rendimiento = msg[1]
            elif tipo == "cerrado":
                break
        with self._candado:
            if self._proceso is not proceso or proceso is self._cerrando_proceso or self._cerrado:
                return
            # Se murió sin que nadie lo cerrara.
            self._proceso = self._conn = self._hilo = None
        try:
            proceso.join(timeout=1)
        except Exception:  # noqa: BLE001
            pass
        self._restaurar_local()
        self._caida()

    def _caida(self) -> None:
        with self._candado:
            if self._cerrado:
                return
            pedido = self._pedido
            ahora = self._reloj()
            self._caidas = [t for t in self._caidas if ahora - t < VENTANA_REINICIOS] + [ahora]
            if pedido is None:
                self._estado = EstadoLlamada(motor=self._estado.motor)
                return
            if len(self._caidas) > REINICIOS_MAXIMOS:
                self._pedido = None
                self._estado = EstadoLlamada(motor=pedido[2], error=MENSAJE_NO_SE_PUDO)
                return
            self._reinicios += 1
            self._aviso_caida = MENSAJE_SE_CAYO
            if not self._asegurar_trabajador():
                self._pedido = None
                return
            self._estado = replace(self._estado, activo=False, arrancando=True, error=None,
                                   corte=None)
            self._enviar(("prender",) + pedido)

