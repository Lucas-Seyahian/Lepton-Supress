"""
Aparatos de sonido y control de volumen SIMULADOS para "Limpiar lo que escucho".

Se usan en tres casos (nunca tocan la placa de sonido ni el volumen reales):
  - la demostración (--simulado) y las capturas de pantalla de la guía;
  - las pruebas automáticas;
  - las pruebas del INSTALADOR (probar_distribucion.py y probar_instalador_exe.py):
    la app instalada de prueba usa esto en vez de los aparatos reales solo si
    está la variable LEPTON_SUPRESS_LLAMADA_PRUEBAS=1 JUNTO con la variable de
    pruebas del registro (LEPTON_SUPRESS_REGISTRO_PRUEBAS, con la clave de
    pruebas). Igual de estricto que LEPTON_SUPRESS_ACTUALIZACION_PRUEBAS
    (ver actualizaciones.configuracion_de_prueba): sola no hace nada.

Además, red de seguridad: con LEPTON_SUPRESS_SIN_AUDIO_REAL=1 (la ponen las
pruebas) crear el acceso REAL a la placa (backend_wasapi.BackendWasapi) o al
volumen (silencio.ApiVolumenWindows) tira un error. Esa variable solo
prohíbe, nunca habilita nada, así que no necesita más control.
"""

from __future__ import annotations

import os
import threading
import time
from typing import Callable, Dict, List, Optional

import numpy as np

VARIABLE_PRUEBAS = "LEPTON_SUPRESS_LLAMADA_PRUEBAS"
VARIABLE_SIN_AUDIO_REAL = "LEPTON_SUPRESS_SIN_AUDIO_REAL"

PARLANTES = "Altavoces (Realtek(R) Audio)"
AURICULARES = "Auriculares (Jabra EVOLVE 20)"
CABLE = "CABLE Input (VB-Audio Virtual Cable)"
MONITOR = "Monitor (HD Audio Driver for Display Audio)"


def prohibir_audio_real(que: str) -> None:
    """La llaman BackendWasapi y ApiVolumenWindows al crearse."""
    if os.environ.get(VARIABLE_SIN_AUDIO_REAL, "").strip() == "1":
        raise RuntimeError(f"Pruebas: no se puede usar {que} real "
                           f"({VARIABLE_SIN_AUDIO_REAL}=1).")


def modo_pruebas(entorno=None) -> bool:
    """True si la app instalada de PRUEBA tiene que usar aparatos simulados (ver arriba)."""
    entorno = os.environ if entorno is None else entorno
    if entorno.get(VARIABLE_PRUEBAS, "").strip() != "1":
        return False
    from lepton_supress.ui import inicio_windows
    base_reg = entorno.get(inicio_windows.VARIABLE_PRUEBAS, "").strip().strip("\\")
    return bool(base_reg) and (base_reg + "\\").lower().startswith(
        inicio_windows.PREFIJO_PRUEBAS.lower()) and len(base_reg) > len(inicio_windows.PREFIJO_PRUEBAS)


def salidas_simuladas():
    from lepton_supress.llamada.dispositivos import Salida
    return [
        Salida(1, MONITOR, 2, 48000, 11, 2, 48000),
        Salida(2, AURICULARES, 2, 48000, 12, 2, 48000, predeterminada=True),
        Salida(3, PARLANTES, 2, 48000, 13, 2, 48000),
        Salida(4, CABLE, 2, 48000, 14, 2, 48000),
    ]


PROPIEDADES_SIMULADAS = {
    MONITOR: {"forma": 9, "interna": False, "bus": "HDAUDIO", "adaptador": "Monitor"},
    AURICULARES: {"forma": 3, "interna": False, "bus": "USB", "adaptador": "Jabra EVOLVE 20"},
    PARLANTES: {"forma": 1, "interna": True, "bus": "HDAUDIO", "adaptador": "Realtek(R) Audio"},
    CABLE: {"forma": 1, "interna": True, "bus": "ROOT", "adaptador": "VB-Audio Virtual Cable"},
}


class _FlujoSimulado:
    """Un flujo que cada 10 ms entrega (captura) o pide (reproducción) un bloque, en un hilo."""

    def __init__(self, formato, trabajo: Callable[[int], None]):
        self.formato = formato
        self._trabajo = trabajo
        self._seguir = threading.Event()
        self._hilo: Optional[threading.Thread] = None
        self.roto = False

    def iniciar(self) -> None:
        self._seguir.set()
        self._hilo = threading.Thread(target=self._bucle, name="llamada-simulada", daemon=True)
        self._hilo.start()

    def _bucle(self) -> None:
        n = self.formato.frecuencia_hz // 100
        proximo = time.perf_counter()
        while self._seguir.is_set():
            try:
                self._trabajo(n)
            except Exception:
                pass
            proximo += 0.01
            espera = proximo - time.perf_counter()
            if espera > 0:
                time.sleep(espera)
            else:
                proximo = time.perf_counter()

    def activo(self) -> bool:
        return self._seguir.is_set() and not self.roto

    def cerrar(self) -> None:
        self._seguir.clear()
        h, self._hilo = self._hilo, None
        if h is not None and h is not threading.current_thread():
            h.join(timeout=1)


class BackendSimulado:
    """Placa de sonido de mentira: el "parlante de paso" entrega una voz inventada con ruido."""

    def __init__(self, salidas=None):
        self.salidas = list(salidas) if salidas is not None else salidas_simuladas()
        self._rng = np.random.default_rng(7)
        self._t = 0

    def listar_salidas(self, refrescar: bool = True):
        return list(self.salidas)

    def abrir_captura(self, salida, al_bloque):
        from lepton_supress.llamada.camino import FormatoFlujo
        fmt = FormatoFlujo(salida.frecuencia_loopback_hz or 48000, salida.canales_loopback or 2,
                           "float32", 0.01)

        def entregar(n: int) -> None:
            t = (self._t + np.arange(n)) / fmt.frecuencia_hz
            self._t += n
            voz = 0.08 * np.sin(2 * np.pi * 180 * t) * (0.5 + 0.5 * np.sin(2 * np.pi * 1.5 * t))
            ruido = 0.01 * self._rng.standard_normal(n)
            x = (voz + ruido).astype(np.float32)
            al_bloque(np.repeat(x[:, None], fmt.canales, axis=1).tobytes(), 0)
        return _FlujoSimulado(fmt, entregar)

    def abrir_reproduccion(self, salida, pedir):
        from lepton_supress.llamada.camino import FormatoFlujo
        fmt = FormatoFlujo(salida.frecuencia_hz or 48000, salida.canales or 2, "float32", 0.02)
        return _FlujoSimulado(fmt, lambda n: pedir(n))     # lo pedido se descarta: no suena nada

    def cerrar(self) -> None:
        pass


class ApiVolumenSimulada:
    """Control de volumen de mentira (en memoria)."""

    def __init__(self, estados: Optional[Dict[str, bool]] = None, propiedades=None):
        self.estados = dict(estados) if estados is not None else {
            n: False for n in PROPIEDADES_SIMULADAS}
        self._propiedades = dict(propiedades) if propiedades is not None else dict(PROPIEDADES_SIMULADAS)

    def propiedades(self) -> dict:
        return dict(self._propiedades)

    def nombres(self) -> List[str]:
        return list(self.estados)

    def leer_silencio(self, nombre: str) -> bool:
        from lepton_supress.llamada.silencio import ErrorVolumen
        if nombre not in self.estados:
            raise ErrorVolumen(f"No encontré «{nombre}» en Windows.")
        return self.estados[nombre]

    def poner_silencio(self, nombre: str, silenciado: bool) -> None:
        from lepton_supress.llamada.silencio import ErrorVolumen
        if nombre not in self.estados:
            raise ErrorVolumen(f"No encontré «{nombre}» en Windows.")
        self.estados[nombre] = bool(silenciado)


# Funciones de módulo (se mandan al proceso de la llamada por nombre).
def fabrica_backend_simulado():
    return BackendSimulado()


def fabrica_api_simulada():
    return ApiVolumenSimulada()


class ServicioLlamadaSimulado:
    """
    Igual que cliente.ClienteLlamada pero sin proceso ni audio: para la
    demostración (--simulado), las capturas de la guía y las pruebas de la ventana.
    Los medidores se mueven con valores inventados. Las pruebas pueden cambiar
    `salidas`, desconectar aparatos o simular errores.
    """

    def __init__(self, salidas=None, propiedades=None):
        from lepton_supress.llamada.sesion import leer_salidas
        self.salidas = leer_salidas(BackendSimulado(salidas),
                                    ApiVolumenSimulada(propiedades=propiedades), True)
        self.pedido = None              # (paso, auriculares, motor, sin_limpiar)
        self.error_al_prender: Optional[str] = None
        self.avisos: List[str] = []
        self.aviso_info: Optional[str] = None
        self.silencio_quitado = False
        self.preparando = False
        self.pasando_sin_limpiar = False
        self.reinicios = 0
        self.ordenes: List[tuple] = []
        self.cerrado = False
        self.listados = 0
        self._estado = None
        self._activo = False
        self._error: Optional[str] = None
        self._corte: Optional[str] = None
        self._t0 = time.monotonic()
        self._motor = "calidad"
        self._sin_limpiar = False

    def listar_salidas(self):
        self.listados += 1
        import copy
        return copy.deepcopy(self.salidas)

    def _buscar(self, nombre):
        from lepton_supress.contrato import buscar_nombre
        return buscar_nombre([s.nombre for s in self.salidas], nombre) if nombre else None

    def prender(self, paso, auriculares, motor="calidad", sin_limpiar=False):
        from lepton_supress.llamada import estado as E
        from lepton_supress.llamada.dispositivos import nombre_corto, validar
        self.ordenes.append(("prender", paso, auriculares, motor, sin_limpiar))
        self.pedido = (paso, auriculares, motor, bool(sin_limpiar))
        self._motor, self._sin_limpiar = motor, bool(sin_limpiar)
        self._error = self._corte = None
        self._activo = False
        n_paso, n_aur = self._buscar(paso), self._buscar(auriculares)
        if paso and n_paso is None:
            self._corte, self._error = E.CORTE_FALTA_PASO, f"No encuentro «{nombre_corto(paso)}»."
            return
        if auriculares and n_aur is None:
            self._corte = E.CORTE_FALTA_AURICULARES
            self._error = f"No encuentro tus auriculares «{nombre_corto(auriculares)}»."
            return
        s_paso = next((s for s in self.salidas if s.nombre == n_paso), None)
        s_aur = next((s for s in self.salidas if s.nombre == n_aur), None)
        problema = validar(s_paso, s_aur) or self.error_al_prender
        if problema:
            self._error = problema
            return
        self._activo = True
        self._paso, self._aur = n_paso, n_aur

    def apagar(self):
        self.ordenes.append(("apagar",))
        self.pedido = None
        self._activo = False
        self._error = self._corte = None

    def cambiar_motor(self, motor):
        self.ordenes.append(("motor", motor))
        self._motor = motor

    def poner_sin_limpiar(self, valor):
        self.ordenes.append(("sin_limpiar", bool(valor)))
        self._sin_limpiar = bool(valor)

    def volver_a_silenciar(self):
        self.ordenes.append(("silenciar",))
        self.silencio_quitado = False

    def restaurar_pendiente(self):
        self.ordenes.append(("restaurar",))
        return None

    # ---- ayudas para las pruebas
    def desconectar(self, nombre, corte="auriculares"):
        """Saca un aparato de la lista; si estaba en uso, se apaga como el de verdad."""
        self.salidas = [s for s in self.salidas if s.nombre != nombre]
        if self._activo and nombre in (self._paso, self._aur):
            self._activo = False
            self._corte = corte
            self._error = "Se cortó el sonido."

    def conectar(self, salida):
        self.salidas.append(salida)

    def estado(self):
        from lepton_supress.llamada.estado import EstadoLlamada
        e = EstadoLlamada(activo=self._activo, motor=self._motor,
                          sin_limpiar_pedido=self._sin_limpiar and self._activo,
                          reinicios=self.reinicios, aviso_info=self.aviso_info)
        if self._activo:
            t = time.monotonic() - self._t0
            nivel = -28.0 + 6.0 * abs(np.sin(t * 1.7))
            e.preparando = self.preparando
            e.pasando_sin_limpiar = self.pasando_sin_limpiar
            e.llega_audio = True
            e.nivel_entrada_db = round(nivel, 1)
            e.nivel_salida_db = round(nivel - (0 if self._sin_limpiar else 4.0), 1)
            e.paso, e.auriculares = self._paso, self._aur
            e.avisos = list(self.avisos)
            e.silencio_quitado = self.silencio_quitado
            e.ms_mediana, e.ms_peor, e.cuadros_medidos = 3.9, 6.2, 300
            e.latencia_ms = 52.0
        else:
            e.error, e.corte = self._error, self._corte
        return e

    @property
    def prendido(self):
        return self.pedido is not None

    def cerrar(self):
        self.ordenes.append(("cerrar",))
        self.cerrado = True
        self.pedido = None
        self._activo = False
