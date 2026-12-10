"""
Servicio de audio SIMULADO para desarrollar y probar la ventana.

Cumple el mismo contrato que el servicio real (contrato.ServicioAudio) pero no
toca el micrófono ni reproduce sonido: inventa niveles que se mueven, tarda
unos segundos en "preparar" el motor y permite simular errores.

Escenarios (parámetro `escenario`):
    "normal"        todo anda bien, hay micrófono virtual.
    "sin_cable"     no hay micrófono virtual instalado (VB-CABLE).
    "motor_caido"   a los pocos segundos de empezar a limpiar, el motor falla:
                    la voz sale sin limpiar.
    "desconectado"  arranca bien y a los pocos segundos se desconecta el
                    micrófono: el servicio se detiene solo (con error).
    "error_inicio"  no logra arrancar (iniciar falla).
    "sin_voz"       la calibración no detecta voz.
    "lento"         cada método tarda un rato (para comprobar que la ventana
                    no se congela).
    "sonido_tarde"  como recién prendida la PC: las primeras listas de
                    dispositivos vienen vacías (sin micrófonos ni micrófono
                    virtual); después aparece todo (ver `listas_vacias`).

`nombre_virtual`: cómo se llama en Windows el lado micrófono del cable virtual
("CABLE Output" de fábrica; se puede renombrar, por ejemplo "Lepton Supress").
"""

from __future__ import annotations

import math
import random
import threading
import time
from dataclasses import replace
from typing import Callable, Optional

from lepton_supress.contrato import (
    MODO_APAGADO,
    MODO_RUIDO_Y_VOCES,
    Config,
    Dispositivo,
    Dispositivos,
    Estado,
)

ESCENARIOS = ("normal", "sin_cable", "motor_caido", "desconectado",
              "error_inicio", "sin_voz", "lento", "sonido_tarde")

# Textos de error que "manda" el simulado (como los mandaría el servicio real).
ERROR_INICIO = "No se pudo preparar la limpieza. Probá apagar y volver a encender."
ERROR_DESCONECTADO = ("Se desconectó el micrófono. Conectalo de nuevo y volvé "
                      "a encender la limpieza.")
ERROR_SIN_SALIDA = ("No hay micrófono virtual instalado, así que no hay "
                    "adónde mandar tu voz limpia.")
ERROR_CALIBRACION_EN_CURSO = "Ya hay una calibración en curso."
ERROR_SIN_VOZ = ("No escuchamos tu voz. Revisá que el micrófono de los "
                 "auriculares esté conectado y probá de nuevo.")


class ServicioSimulado:
    """Imitación del servicio de audio. Es segura para usar desde varios hilos."""

    def __init__(self, escenario: str = "normal", segundos_carga: float = 4.0,
                 segundos_hasta_falla: float = 3.0, factor_tiempo: float = 1.0,
                 demora_metodos: float = 2.0, nombre_virtual: str = "CABLE Output",
                 listas_vacias: int = 2):
        if escenario not in ESCENARIOS:
            raise ValueError(f"Escenario desconocido: {escenario}")
        self.escenario = escenario
        self.segundos_carga = segundos_carga
        self.segundos_hasta_falla = segundos_hasta_falla
        # Acelera la calibración en las pruebas (0.05 = 20 veces más rápido).
        self.factor_tiempo = factor_tiempo
        self.demora_metodos = demora_metodos if escenario == "lento" else 0.0
        self.nombre_virtual = nombre_virtual
        self.listas_vacias = listas_vacias if escenario == "sonido_tarde" else 0
        self._listados = 0

        self._candado = threading.Lock()
        self._cfg = Config()
        self._t_inicio: Optional[float] = None   # cuándo se pidió iniciar
        self._t_motor: Optional[float] = None    # cuándo empezó a armarse el motor
        self._activo_pedido = False
        self._cerrado = False
        self._parar_calibracion = threading.Event()
        self._hilo_calibracion: Optional[threading.Thread] = None
        self._azar = random.Random(1234)
        # Registro de llamadas, útil en las pruebas.
        self.llamadas: list = []

    # ------------------------------------------------------------------
    def _demora(self) -> None:
        if self.demora_metodos:
            time.sleep(self.demora_metodos)

    def _anotar(self, nombre: str, *args) -> None:
        with self._candado:
            self.llamadas.append((nombre,) + args)

    # ------------------------------------------------------------------
    def listar_dispositivos(self) -> Dispositivos:
        self._demora()
        self._anotar("listar_dispositivos")
        with self._candado:
            self._listados += 1
            vacia = self._listados <= self.listas_vacias
        if vacia:
            # Recién prendida la PC: Windows todavía no mostró los dispositivos.
            return Dispositivos(microfonos=[], salidas=[], hay_cable_virtual=False)
        microfonos = [
            Dispositivo("Micrófono (Realtek(R) Audio)", "Micrófono de la PC",
                        predeterminado=True),
            Dispositivo("Micrófono de auriculares (Jabra Evolve2 30)",
                        "Auriculares Jabra"),
            Dispositivo("Micrófono (NVIDIA Broadcast)", "NVIDIA Broadcast",
                        virtual_de_terceros=True),
            Dispositivo("Krisp Microphone (Krisp Audio)", "Krisp Microphone",
                        virtual_de_terceros=True),
        ]
        salidas = [
            Dispositivo("Altavoces (Realtek(R) Audio)", "Altavoces de la PC",
                        predeterminado=True),
            Dispositivo("Auriculares (Jabra Evolve2 30)", "Auriculares Jabra"),
            Dispositivo("Krisp Speaker (Krisp Audio)", "Krisp Speaker",
                        virtual_de_terceros=True),
        ]
        hay_cable = self.escenario != "sin_cable"
        if hay_cable:
            # Como en la PC del dueño: VB-CABLE aparece con dos salidas.
            salidas.insert(0, Dispositivo("CABLE In 16ch (VB-Audio Virtual Cable)",
                                          "CABLE In 16ch", cable_virtual=True))
            salidas.insert(0, Dispositivo("CABLE Input (VB-Audio Virtual Cable)",
                                          "CABLE Input", cable_virtual=True))
            # El lado micrófono del cable (lo que se elige en Meet/Zoom). La
            # ventana y la bandeja no lo ofrecen como micrófono.
            microfonos.append(Dispositivo(f"{self.nombre_virtual} (VB-Audio Virtual Cable)",
                                          self.nombre_virtual, cable_virtual=True))
        if self.escenario == "desconectado" and self._fallo_ocurrido():
            microfonos = microfonos[:1] + microfonos[2:]
        return Dispositivos(microfonos=microfonos, salidas=salidas,
                            hay_cable_virtual=hay_cable,
                            nombre_microfono_virtual=self.nombre_virtual if hay_cable else None)

    def _nombres_microfonos(self) -> set:
        nombres = {"Micrófono (Realtek(R) Audio)", "Micrófono (NVIDIA Broadcast)",
                   "Krisp Microphone (Krisp Audio)"}
        if not (self.escenario == "desconectado" and self._fallo_ocurrido()):
            nombres.add("Micrófono de auriculares (Jabra Evolve2 30)")
        return nombres

    def iniciar(self, cfg: Config) -> None:
        self._demora()
        self._anotar("iniciar", replace(cfg))
        with self._candado:
            self._cfg = replace(cfg)
            self._t_inicio = time.monotonic()
            self._t_motor = self._t_inicio
            self._activo_pedido = True

    def detener(self) -> None:
        self._demora()
        self._anotar("detener")
        with self._candado:
            self._activo_pedido = False
            self._t_inicio = None
            self._t_motor = None

    def aplicar(self, cfg: Config) -> None:
        self._demora()
        self._anotar("aplicar", replace(cfg))
        with self._candado:
            anterior = self._cfg
            self._cfg = replace(cfg)
            # Pasar de "apagado" a limpiar, o cambiar de motor, vuelve a
            # armar el motor (tarda unos segundos, como el real).
            if self._activo_pedido and cfg.modo != MODO_APAGADO and (
                    anterior.modo == MODO_APAGADO or anterior.motor != cfg.motor):
                self._t_motor = time.monotonic()

    # ------------------------------------------------------------------
    def _fallo_ocurrido(self) -> bool:
        """¿Ya pasó el momento en que el escenario simula la falla?"""
        if self.escenario == "motor_caido":
            t = self._t_motor
        else:
            t = self._t_inicio
        if t is None:
            return False
        return time.monotonic() - t >= self.segundos_carga + self.segundos_hasta_falla

    def estado(self) -> Estado:
        with self._candado:
            cfg = replace(self._cfg)
            pedido = self._activo_pedido
            t = self._t_inicio
            t_motor = self._t_motor
        e = Estado(modo=MODO_APAGADO, motor=cfg.motor)
        if not pedido or t is None:
            return e
        ahora = time.monotonic()
        transcurrido = ahora - t
        if self.escenario == "error_inicio":
            e.error = ERROR_INICIO          # no llega a arrancar
            return e
        if self.escenario == "desconectado" and self._fallo_ocurrido():
            e.error = ERROR_DESCONECTADO    # se detuvo solo
            return e
        if self.escenario == "sin_cable" and not cfg.salida:
            # Como el real: no manda audio a parlantes/auriculares por defecto.
            e.error = ERROR_SIN_SALIDA
            return e

        e.activo = True
        e.modo = cfg.modo
        e.microfono = cfg.microfono or "Micrófono (Realtek(R) Audio)"
        if cfg.microfono and cfg.microfono not in self._nombres_microfonos():
            # Sigue funcionando con otro micrófono: es un aviso, no un error.
            e.aviso = (f"No encontré el micrófono «{cfg.microfono}», uso "
                       f"«Micrófono (Realtek(R) Audio)».")
            e.microfono = "Micrófono (Realtek(R) Audio)"
        if cfg.salida:
            e.salida = cfg.salida
        elif self.escenario != "sin_cable":
            e.salida = "CABLE Input (VB-Audio Virtual Cable)"

        # Niveles que suben y bajan como una voz.
        habla = 0.5 + 0.5 * math.sin(transcurrido * 2.1) * math.sin(transcurrido * 0.7)
        e.nivel_entrada_db = -55 + 40 * habla + self._azar.uniform(-3, 3)
        e.latencia_ms = 32.0 if cfg.motor == "calidad" else 18.0

        if cfg.modo == MODO_APAGADO:
            e.nivel_salida_db = e.nivel_entrada_db      # pasa tal cual
            return e
        if t_motor is not None and ahora - t_motor < self.segundos_carga:
            # Como el servicio real: activo, pero armando el motor (la voz
            # pasa sin limpiar mientras tanto).
            e.cargando = True
            e.nivel_salida_db = e.nivel_entrada_db
            return e

        # Limpiando.
        e.nivel_salida_db = -70 + 50 * habla if habla > 0.35 else -75.0
        if cfg.modo == MODO_RUIDO_Y_VOCES and cfg.nivel_voz_dbfs is not None:
            e.compuerta_abierta = habla > 0.45
            if not e.compuerta_abierta:
                e.nivel_salida_db = -90.0
        e.ms_por_cuadro = (4.2 if cfg.motor == "calidad" else 0.6) + self._azar.uniform(0, 0.3)
        e.cuadros_perdidos = int(transcurrido // 30)
        if self.escenario == "motor_caido" and self._fallo_ocurrido():
            e.pasando_sin_limpiar = True
            e.nivel_salida_db = e.nivel_entrada_db
            e.compuerta_abierta = None
        return e

    # ------------------------------------------------------------------
    def calibrar(self, cfg: Config, segundos: float = 20.0,
                 al_progreso: Optional[Callable[[float], None]] = None,
                 al_terminar: Optional[Callable[[Optional[float], Optional[str]], None]] = None) -> None:
        self._demora()
        self._anotar("calibrar", replace(cfg), segundos)
        hilo = self._hilo_calibracion
        if hilo is not None and hilo.is_alive():
            if al_terminar:
                threading.Thread(target=al_terminar, args=(None, ERROR_CALIBRACION_EN_CURSO),
                                 daemon=True).start()
            return
        self._parar_calibracion.clear()

        def trabajo():
            # Avisa desde ESTE hilo, como lo haría el servicio real.
            pasos = 20
            duracion = segundos * self.factor_tiempo
            for i in range(1, pasos + 1):
                if self._parar_calibracion.wait(duracion / pasos):
                    return
                if al_progreso:
                    al_progreso(i / pasos)
            if al_terminar:
                if self.escenario == "sin_voz":
                    al_terminar(None, ERROR_SIN_VOZ)
                else:
                    al_terminar(-24.5, None)

        self._hilo_calibracion = threading.Thread(
            target=trabajo, name="calibracion-simulada", daemon=True)
        self._hilo_calibracion.start()

    def cerrar(self) -> None:
        self._anotar("cerrar")
        self._parar_calibracion.set()
        hilo = self._hilo_calibracion
        if hilo is not None:
            hilo.join(timeout=2)
        with self._candado:
            self._activo_pedido = False
            self._cerrado = True

    @property
    def cerrado(self) -> bool:
        return self._cerrado
