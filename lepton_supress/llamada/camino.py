"""
Camino del audio que LLEGA de la llamada:

    parlante de paso (loopback) -> 48 kHz mono -> limpieza -> auriculares

Tres hilos, igual que el puente del micrófono (lepton_supress/audio/puente.py):

  1) Captura (lo maneja la librería de audio): cada bloque que entrega el
     loopback va CRUDO a una cola. Acá no se convierte ni se limpia nada, para
     no trabar nunca la captura.
  2) Proceso (hilo propio, anotado en MMCSS "Pro Audio" como el del micrófono):
     convierte a cuadros de 480 muestras a 48 kHz mono, los limpia con la
     cadena de los motores (a través de ProcesadorSeguro, la misma red de
     seguridad que usa el micrófono), los pasa al formato de los auriculares y
     los deja en el COLCHÓN de salida.
  3) Reproducción (lo maneja la librería de audio): saca del colchón lo que
     pide la placa de los auriculares.

Cosas propias de este camino:

  - El loopback NO entrega nada cuando nadie reproduce. Eso no es un error:
    los auriculares reciben silencio y no se cuenta como corte.
  - Si el motor falla, pasa el audio sin limpiar (ProcesadorSeguro).
  - Si el motor no llega a tiempo y se acumulan más de LIMITE_ATRASO_MS de
    audio esperando, esos cuadros pasan sin limpiar hasta ponerse al día
    (mejor escuchar la llamada sin limpiar que con huecos).
  - Colchón y relojes: el loopback y los auriculares son dos aparatos con
    relojes distintos (uno siempre va un poquito más rápido). Ver `Colchon`.

Todo lo que toca la placa de sonido está detrás de un "backend" (ver
backend_wasapi.py); las pruebas usan uno falso.
"""

from __future__ import annotations

import collections
import math
import threading
import time
from dataclasses import dataclass, field
from typing import Callable, Dict, List, Optional, Protocol

import numpy as np

from lepton_supress.contrato import FRAME, MODO_RUIDO, MOTOR_CALIDAD, MOTORES, SAMPLE_RATE
from lepton_supress.llamada.dispositivos import Salida, nombre_corto, validar
from lepton_supress.llamada.formato import (BYTES_POR_MUESTRA, ConversorEntrada,
                                            ConversorSalida, describir_formato)

# ---------------------------------------------------------------------------- ajustes
COLCHON_MS = 30.0               # lo que se junta antes de empezar a sonar (como el micrófono: 3 cuadros)
MARGEN_DERIVA_MS = 20.0         # si sobra más que esto...
SEGUNDOS_EXCESO = 0.5           # ...durante medio segundo seguido, se tira lo que sobra
COLCHON_MAXIMO_MS = 300.0       # pase lo que pase, nunca más de esto acumulado
ESPERA_VACIAR_S = 0.1           # sin audio nuevo, lo que quedó en el colchón suena igual
LIMITE_ATRASO_MS = 60.0         # más que esto esperando: pasa sin limpiar...
VUELTA_ATRASO_MS = 20.0         # ...hasta bajar a esto
COLA_MAXIMA_MS = 500.0          # tope de la cola de captura (si no, se tira lo más viejo)
HUECO_CAPTURA_S = 0.05          # bloques de captura separados por menos que esto = audio seguido
SEGUNDOS_SIN_CAPTURA = 0.3      # sin bloques hace más que esto: "no llega audio"
CUADROS_MEDICION = 300          # mediana y peor caso de los últimos ~3 s


def db(valor: float) -> float:
    return 20.0 * math.log10(valor) if valor > 1e-6 else -120.0


class ErrorCamino(Exception):
    """No se pudo arrancar (mensaje ya pensado para la persona)."""


@dataclass
class FormatoFlujo:
    frecuencia_hz: int
    canales: int
    muestra: str = "float32"
    latencia_s: float = 0.0

    def describir(self) -> str:
        return describir_formato(self.frecuencia_hz, self.canales, self.muestra)


class Flujo(Protocol):
    """Un flujo ya abierto pero QUIETO: arranca recién con iniciar()."""
    formato: FormatoFlujo

    def iniciar(self) -> None: ...
    def activo(self) -> bool: ...
    def cerrar(self) -> None: ...


class Backend(Protocol):
    def listar_salidas(self, refrescar: bool = True) -> List[Salida]: ...
    def abrir_captura(self, salida: Salida, al_bloque: Callable[[bytes], None]) -> Flujo: ...
    def abrir_reproduccion(self, salida: Salida, pedir: Callable[[int], np.ndarray]) -> Flujo: ...
    def cerrar(self) -> None: ...


def fabrica_motores(modo, motor, nivel_voz_dbfs=None, sensibilidad_db=3.0):
    from lepton_supress.audio.cadena import fabrica_motores as real
    return real(modo, motor, nivel_voz_dbfs=nivel_voz_dbfs, sensibilidad_db=sensibilidad_db)


# ============================================================================
# Colchón de salida
# ============================================================================
class Colchon:
    """
    Cola de muestras (ya en el formato de los auriculares) entre el hilo de
    proceso y la placa de los auriculares.

    Estrategia para los dos relojes (decisión de esta prueba):
      - Arranca a sonar recién cuando junta `objetivo_ms` (30 ms).
      - Si se vacía (la placa pidió y no había), completa con silencio y
        vuelve a juntar los 30 ms. Si el que va más rápido es el de los
        auriculares, esto pasa muy de vez en cuando.
      - Si sobra audio (más de objetivo + margen) durante medio segundo
        seguido, tira lo que sobra de una vez (lo más viejo). Si el que va
        más rápido es el loopback, esto pasa muy de vez en cuando.
    Con relojes que difieren 0,01 % (lo normal) es un ajuste cada ~3 minutos.
    Se eligió esto en vez de "estirar" el audio porque es simple, no agrega
    retraso y para confirmar en una llamada alcanza; si se escucharan saltos
    seguido, el informe lo muestra (recortes y cortes) y se cambia.
    """

    def __init__(self, frecuencia_hz: int, canales: int, objetivo_ms: float = COLCHON_MS,
                 margen_ms: float = MARGEN_DERIVA_MS, segundos_exceso: float = SEGUNDOS_EXCESO,
                 maximo_ms: float = COLCHON_MAXIMO_MS, reloj: Callable[[], float] = time.perf_counter):
        self.frecuencia_hz = int(frecuencia_hz)
        self.canales = int(canales)
        self.objetivo = int(round(objetivo_ms * self.frecuencia_hz / 1000.0))
        self.margen = int(round(margen_ms * self.frecuencia_hz / 1000.0))
        self.muestras_exceso = int(round(segundos_exceso * self.frecuencia_hz))
        self.maximo = int(round(maximo_ms * self.frecuencia_hz / 1000.0))
        self._reloj = reloj
        self._candado = threading.Lock()
        self._partes: "collections.deque[np.ndarray]" = collections.deque()
        self._disponibles = 0
        self._exceso_acumulado = 0
        self._t_ultimo_poner: Optional[float] = None
        self.llenando = True
        self.subcorridas = 0             # se vació mientras sonaba
        self.recortes = 0                # veces que se tiró lo que sobraba
        self.muestras_recortadas = 0
        self._niveles = collections.deque(maxlen=200)

    # ------------------------------------------------------------ interno
    def _tomar(self, n: int) -> np.ndarray:
        """Saca n muestras (n <= disponibles)."""
        salida = np.empty((n, self.canales), np.float32)
        puesto = 0
        while puesto < n:
            parte = self._partes[0]
            falta = n - puesto
            if parte.shape[0] <= falta:
                salida[puesto:puesto + parte.shape[0]] = parte
                puesto += parte.shape[0]
                self._partes.popleft()
            else:
                salida[puesto:] = parte[:falta]
                self._partes[0] = parte[falta:]
                puesto = n
        self._disponibles -= n
        return salida

    def _tirar(self, n: int) -> None:
        if n <= 0:
            return
        self._tomar(min(n, self._disponibles))
        self.recortes += 1
        self.muestras_recortadas += n

    # ------------------------------------------------------------ desde el hilo de proceso
    def poner(self, bloque: np.ndarray) -> None:
        if bloque.shape[0] == 0:
            return
        with self._candado:
            self._partes.append(bloque)
            self._disponibles += bloque.shape[0]
            self._t_ultimo_poner = self._reloj()
            if self._disponibles > self.maximo:
                self._tirar(self._disponibles - self.objetivo)

    # ------------------------------------------------------------ desde la placa
    def sacar(self, n: int):
        """Devuelve (muestras (n, canales), se_vacio_mientras_sonaba)."""
        with self._candado:
            self._niveles.append(self._disponibles)
            if self.llenando:
                vieja = (self._t_ultimo_poner is not None
                         and self._reloj() - self._t_ultimo_poner > ESPERA_VACIAR_S)
                if self._disponibles >= self.objetivo or (self._disponibles > 0 and vieja):
                    self.llenando = False
                else:
                    return np.zeros((n, self.canales), np.float32), False
            if self._disponibles < n:
                salida = np.zeros((n, self.canales), np.float32)
                hay = self._disponibles
                if hay:
                    salida[:hay] = self._tomar(hay)
                self.llenando = True
                self.subcorridas += 1
                self._exceso_acumulado = 0
                return salida, True
            salida = self._tomar(n)
            if self._disponibles > self.objetivo + self.margen:
                self._exceso_acumulado += n
                if self._exceso_acumulado >= self.muestras_exceso:
                    self._tirar(self._disponibles - self.objetivo)
                    self._exceso_acumulado = 0
            else:
                self._exceso_acumulado = 0
            return salida, False

    # ------------------------------------------------------------ medidas
    @property
    def disponibles(self) -> int:
        return self._disponibles

    def nivel_promedio_ms(self) -> float:
        with self._candado:
            niveles = list(self._niveles)
        if not niveles:
            return 0.0
        return 1000.0 * float(np.mean(niveles)) / self.frecuencia_hz

    def vaciar(self) -> None:
        with self._candado:
            self._partes.clear()
            self._disponibles = 0
            self.llenando = True


# ============================================================================
# Medidas
# ============================================================================
@dataclass
class Medidas:
    activo: bool = False
    preparando: bool = False             # el motor se está cargando (pasa sin limpiar)
    motor: str = MOTOR_CALIDAD
    sin_limpiar_pedido: bool = False     # la persona eligió "Escuchar sin limpiar"
    pasando_sin_limpiar: bool = False    # el motor falló o no llega a tiempo
    llega_audio: bool = False            # el loopback está mandando bloques
    nivel_entrada_db: float = -120.0
    nivel_salida_db: float = -120.0
    ms_mediana: float = 0.0              # lo que tarda el motor por cuadro de 10 ms
    ms_peor: float = 0.0
    cuadros_medidos: int = 0
    latencia_ms: float = 0.0
    partes_latencia: Dict[str, float] = field(default_factory=dict)
    cortes: int = 0                      # los auriculares se quedaron sin audio en medio de la llamada
    perdidos: int = 0                    # bloques tirados porque la cola de captura se llenó
    recortes: int = 0                    # ajustes del colchón por los relojes
    atrasados: int = 0                   # cuadros que pasaron sin limpiar por no llegar a tiempo
    fallos_motor: int = 0
    bloques_capturados: int = 0
    cuadros_procesados: int = 0
    avisos_windows: int = 0
    formato_captura: str = "-"
    formato_salida: str = "-"
    error_motor: Optional[str] = None
    ultimo_error_tecnico: Optional[str] = None


# ============================================================================
# Camino
# ============================================================================
class CaminoLlamada:
    def __init__(self, backend: Backend, fabrica_cadena: Optional[Callable] = None,
                 reloj: Callable[[], float] = time.perf_counter, usar_mmcss: bool = True,
                 colchon_ms: float = COLCHON_MS):
        self.backend = backend
        self.fabrica_cadena = fabrica_cadena or fabrica_motores
        self._reloj = reloj
        self.usar_mmcss = usar_mmcss
        self.colchon_ms = colchon_ms
        self._control = threading.RLock()
        self._activo = False
        self._paso: Optional[Salida] = None
        self._auriculares: Optional[Salida] = None
        self._motor = MOTOR_CALIDAD
        self._sin_limpiar = False
        self._generacion = 0
        self._cargando = False
        self._error_carga: Optional[str] = None
        self.ultimo_error_tecnico: Optional[str] = None
        self.ultimo_corte: Optional[str] = None     # "auriculares" o "paso" (lo pone vigilar)
        self.mmcss_activo: Optional[bool] = None
        self._flujo_captura: Optional[Flujo] = None
        self._flujo_salida: Optional[Flujo] = None
        self._hilo: Optional[threading.Thread] = None
        self._seguir = threading.Event()
        self._hay_datos = threading.Event()
        self._cola = collections.deque()
        self._candado_cola = threading.Lock()
        self._reiniciar_medidas()

    # ------------------------------------------------------------ medidas internas
    def _reiniciar_medidas(self) -> None:
        self._procesador = None
        self._conv_entrada: Optional[ConversorEntrada] = None
        self._conv_salida: Optional[ConversorSalida] = None
        self._colchon: Optional[Colchon] = None
        self._muestras_en_cola = 0
        self._bytes_por_cuadro_captura = 1
        self._frecuencia_captura = SAMPLE_RATE
        self._t_ultima_captura: Optional[float] = None
        self._subcorrida_pendiente = False
        self._atrasado = False
        self._reiniciar_motor = False
        self.bloques_capturados = 0
        self.cuadros_procesados = 0
        self.cortes = 0
        self.perdidos = 0
        self.atrasados = 0
        self.avisos_windows = 0
        self.errores_conversion = 0
        self._t_ultimo_atraso: Optional[float] = None
        self._nivel_entrada = 0.0
        self._nivel_salida = 0.0
        self._tiempos = collections.deque(maxlen=CUADROS_MEDICION)
        self._esperas = collections.deque(maxlen=CUADROS_MEDICION)

    # ------------------------------------------------------------ órdenes
    @property
    def activo(self) -> bool:
        return self._activo

    @property
    def paso(self) -> Optional[Salida]:
        return self._paso

    @property
    def auriculares(self) -> Optional[Salida]:
        return self._auriculares

    def arrancar(self, paso: Optional[Salida], auriculares: Optional[Salida],
                 motor: str = MOTOR_CALIDAD, sin_limpiar: bool = False) -> None:
        """Abre los dos aparatos y empieza. Tira ErrorCamino con un mensaje para la persona."""
        problema = validar(paso, auriculares)
        if problema:
            raise ErrorCamino(problema)
        if motor not in MOTORES:
            raise ErrorCamino(f"Motor desconocido: {motor}")
        from lepton_supress.audio.cadena import ProcesadorSeguro
        with self._control:
            if self._activo:
                self.parar()
            self._reiniciar_medidas()
            self._paso, self._auriculares = paso, auriculares
            self._motor, self._sin_limpiar = motor, bool(sin_limpiar)
            self._procesador = ProcesadorSeguro()
            self._error_carga = None
            with self._candado_cola:
                self._cola.clear()
            # Primero los auriculares (si fallan, no se llegó a escuchar nada).
            try:
                self._flujo_salida = self.backend.abrir_reproduccion(auriculares, self._pedir)
            except Exception as e:  # noqa: BLE001
                self._cerrar_flujos()
                self.ultimo_error_tecnico = f"{type(e).__name__}: {e}"
                raise ErrorCamino(
                    f"No pude abrir tus auriculares «{auriculares.nombre_corto}». ¿Se "
                    "desconectaron, o los está usando otro programa en modo exclusivo? "
                    f"(Detalle técnico: {e})") from e
            fs = self._flujo_salida.formato
            self._conv_salida = ConversorSalida(fs.frecuencia_hz, fs.canales)
            self._colchon = Colchon(fs.frecuencia_hz, fs.canales, objetivo_ms=self.colchon_ms,
                                    reloj=self._reloj)
            self._seguir.set()
            self._hilo = threading.Thread(target=self._trabajar, name="lepton-llamada-proceso",
                                          daemon=True)
            self._hilo.start()
            try:
                self._flujo_captura = self.backend.abrir_captura(paso, self._al_bloque)
            except Exception as e:  # noqa: BLE001
                self._cerrar_flujos()
                self.ultimo_error_tecnico = f"{type(e).__name__}: {e}"
                raise ErrorCamino(
                    f"No pude escuchar lo que llega a «{paso.nombre_corto}». "
                    f"(Detalle técnico: {e})") from e
            fc = self._flujo_captura.formato
            self._frecuencia_captura = fc.frecuencia_hz
            self._bytes_por_cuadro_captura = BYTES_POR_MUESTRA.get(fc.muestra, 4) * fc.canales
            self._conv_entrada = ConversorEntrada(fc.frecuencia_hz, fc.canales, fc.muestra)
            # Recién con todo preparado se ponen en marcha (primero la salida).
            try:
                self._flujo_salida.iniciar()
                self._flujo_captura.iniciar()
            except Exception as e:  # noqa: BLE001
                self._cerrar_flujos()
                self.ultimo_error_tecnico = f"{type(e).__name__}: {e}"
                raise ErrorCamino("No pude poner en marcha el sonido. Probá de nuevo. "
                                  f"(Detalle técnico: {e})") from e
            self._activo = True
            self._lanzar_carga()

    def parar(self) -> None:
        with self._control:
            self._generacion += 1          # descarta un motor que se esté cargando
            self._cerrar_flujos()
            self._activo = False
            self._cargando = False
            # Los conversores ya no se usan (el hilo terminó): se sueltan.
            self._conv_entrada = None
            self._conv_salida = None

    def _cerrar_flujos(self) -> None:
        # Primero la captura (deja de entrar), después la salida y el hilo.
        for nombre in ("_flujo_captura", "_flujo_salida"):
            f = getattr(self, nombre)
            setattr(self, nombre, None)
            if f is not None:
                try:
                    f.cerrar()
                except Exception:
                    pass
        self._seguir.clear()
        self._hay_datos.set()
        h, self._hilo = self._hilo, None
        if h is not None and h is not threading.current_thread():
            h.join(timeout=2)

    def cambiar_motor(self, motor: str) -> None:
        if motor not in MOTORES:
            raise ValueError(motor)
        with self._control:
            if motor == self._motor:
                return
            self._motor = motor
            if self._activo:
                self._lanzar_carga()

    def poner_sin_limpiar(self, valor: bool) -> None:
        valor = bool(valor)
        if self._sin_limpiar and not valor:
            self._reiniciar_motor = True     # vuelve a limpiar sin memoria vieja
        self._sin_limpiar = valor

    @property
    def motor(self) -> str:
        return self._motor

    @property
    def sin_limpiar(self) -> bool:
        return self._sin_limpiar

    # ------------------------------------------------------------ carga del motor
    def _lanzar_carga(self) -> None:
        self._generacion += 1
        gen, motor = self._generacion, self._motor
        self._cargando = True
        threading.Thread(target=self._cargar, args=(gen, motor),
                         name=f"lepton-llamada-carga-{gen}", daemon=True).start()

    def _cargar(self, gen: int, motor: str) -> None:
        try:
            # Solo ruido: sin la compuerta de "voces de fondo".
            cadena = self.fabrica_cadena(MODO_RUIDO, motor, nivel_voz_dbfs=None)
            if cadena is None or not hasattr(cadena, "procesar"):
                raise TypeError("la fábrica no devolvió una cadena")
            error = None
        except Exception as e:  # noqa: BLE001
            cadena, error = None, f"{type(e).__name__}: {e}"
        with self._control:
            if gen != self._generacion or not self._activo or self._procesador is None:
                return
            self._cargando = False
            if error is not None:
                self._error_carga = ("No se pudo preparar la limpieza: estás escuchando la "
                                     "llamada SIN limpiar.")
                self.ultimo_error_tecnico = error
                return
            self._error_carga = None
            self._procesador.instalar(cadena)

    # ------------------------------------------------------------ captura (hilo de la placa)
    def _al_bloque(self, datos, estado: int = 0) -> None:
        ahora = self._reloj()
        if estado:
            self.avisos_windows += 1
        previo, self._t_ultima_captura = self._t_ultima_captura, ahora
        if self._subcorrida_pendiente:
            # Los auriculares se quedaron sin audio. Si la captura venía seguida
            # (no hubo pausa del loopback), fue un corte de verdad.
            self._subcorrida_pendiente = False
            if previo is not None and ahora - previo < HUECO_CAPTURA_S:
                self.cortes += 1
        n = len(datos) // max(1, self._bytes_por_cuadro_captura) if isinstance(
            datos, (bytes, bytearray, memoryview)) else int(np.asarray(datos).shape[0])
        tope = int(COLA_MAXIMA_MS * self._frecuencia_captura / 1000.0)
        with self._candado_cola:
            while self._cola and self._muestras_en_cola + n > tope:
                _t, _d, n_viejo = self._cola.popleft()
                self._muestras_en_cola -= n_viejo
                self.perdidos += 1
            self._cola.append((ahora, bytes(datos) if isinstance(datos, memoryview) else datos, n))
            self._muestras_en_cola += n
        self.bloques_capturados += 1
        self._hay_datos.set()

    def _atraso_ms(self) -> float:
        en_cola = self._muestras_en_cola * 1000.0 / max(1, self._frecuencia_captura)
        armando = (self._conv_entrada.pendientes() * 1000.0 / SAMPLE_RATE
                   if self._conv_entrada is not None else 0.0)
        return en_cola + armando

    # ------------------------------------------------------------ salida (hilo de la placa)
    def _pedir(self, n: int) -> np.ndarray:
        colchon = self._colchon
        if colchon is None:
            canales = self._flujo_salida.formato.canales if self._flujo_salida else 2
            return np.zeros((n, canales), np.float32)
        muestras, vacio = colchon.sacar(int(n))
        if vacio:
            self._subcorrida_pendiente = True
        return muestras

    # ------------------------------------------------------------ proceso (hilo propio)
    def _trabajar(self) -> None:
        mmcss = None
        if self.usar_mmcss:
            from lepton_supress.audio import rendimiento
            mmcss = rendimiento.registrar_hilo_mmcss()
        self.mmcss_activo = mmcss is not None
        try:
            self._bucle()
        finally:
            if mmcss is not None:
                from lepton_supress.audio import rendimiento
                rendimiento.revertir_hilo_mmcss(mmcss)

    def _bucle(self) -> None:
        while self._seguir.is_set():
            with self._candado_cola:
                item = self._cola.popleft() if self._cola else None
                if item is not None:
                    self._muestras_en_cola -= item[2]
            if item is None:
                self._hay_datos.wait(0.05)
                self._hay_datos.clear()
                continue
            self._procesar_bloque(*item[:2])

    def _procesar_bloque(self, t_llegada: float, datos) -> None:
        conv, conv_sal, colchon, proc = (self._conv_entrada, self._conv_salida, self._colchon,
                                         self._procesador)
        if conv is None or conv_sal is None or colchon is None or proc is None:
            return
        try:
            cuadros = conv.agregar(datos)
        except Exception as e:  # noqa: BLE001
            self.errores_conversion += 1
            self.ultimo_error_tecnico = f"conversión: {type(e).__name__}: {e}"
            return
        # ¿El motor viene atrasado? (con histéresis)
        atraso = self._atraso_ms()
        if atraso > LIMITE_ATRASO_MS:
            self._atrasado = True
        elif atraso <= VUELTA_ATRASO_MS:
            if self._atrasado:
                self._reiniciar_motor = True
            self._atrasado = False
        for cuadro in cuadros:
            self._nivel_entrada = float(np.sqrt(np.mean(cuadro * cuadro)))
            if self._sin_limpiar:
                salida = cuadro
            elif self._atrasado:
                salida = cuadro
                self.atrasados += 1
                self._t_ultimo_atraso = self._reloj()
            else:
                if self._reiniciar_motor:
                    self._reiniciar_motor = False
                    proc.pedir_reinicio()
                t0 = time.perf_counter()
                salida = proc.procesar(cuadro)
                if proc.cadena is not None and not proc.abandonada:
                    self._tiempos.append(time.perf_counter() - t0)
            self._nivel_salida = float(np.sqrt(np.mean(salida * salida)))
            try:
                colchon.poner(conv_sal.convertir(salida))
            except Exception as e:  # noqa: BLE001
                self.errores_conversion += 1
                self.ultimo_error_tecnico = f"conversión de salida: {type(e).__name__}: {e}"
            self.cuadros_procesados += 1
        self._esperas.append(self._reloj() - t_llegada)

    # ------------------------------------------------------------ vigilancia y medidas
    def vigilar(self) -> Optional[str]:
        """Si se cortó alguno de los dos aparatos, apaga y devuelve el motivo."""
        with self._control:
            if not self._activo:
                return None
            fs, fc = self._flujo_salida, self._flujo_captura
            salida_ok = fs is not None and _seguro(fs.activo)
            captura_ok = fc is not None and _seguro(fc.activo)
            if salida_ok and captura_ok:
                return None
            aur, paso = self._auriculares, self._paso
            self.parar()
            self.ultimo_corte = "auriculares" if not salida_ok else "paso"
            if not salida_ok:
                return (f"Se cortó el sonido hacia «{aur.nombre_corto if aur else '?'}» "
                        "(¿se desconectaron?). Revisá y volvé a prender.")
            return (f"Se cortó la escucha de «{paso.nombre_corto if paso else '?'}». "
                    "Revisá y volvé a prender.")

    def medidas(self) -> Medidas:
        m = Medidas(activo=self._activo, motor=self._motor, sin_limpiar_pedido=self._sin_limpiar)
        proc = self._procesador
        ahora = self._reloj()
        m.preparando = bool(self._activo and self._cargando)
        m.llega_audio = (self._activo and self._t_ultima_captura is not None
                         and ahora - self._t_ultima_captura < SEGUNDOS_SIN_CAPTURA)
        if m.llega_audio:
            m.nivel_entrada_db = round(db(self._nivel_entrada), 1)
            m.nivel_salida_db = round(db(self._nivel_salida), 1)
        tiempos = list(self._tiempos)
        if tiempos:
            arr = np.array(tiempos) * 1000.0
            m.ms_mediana = round(float(np.median(arr)), 2)
            m.ms_peor = round(float(arr.max()), 2)
            m.cuadros_medidos = len(tiempos)
        atraso_reciente = (self._t_ultimo_atraso is not None
                           and ahora - self._t_ultimo_atraso < 3.0)
        motor_falla = proc is not None and proc.pasando_sin_limpiar
        m.pasando_sin_limpiar = bool(self._activo and not self._sin_limpiar
                                     and (motor_falla or atraso_reciente
                                          or self._error_carga is not None))
        m.cortes, m.perdidos, m.atrasados = self.cortes, self.perdidos, self.atrasados
        m.avisos_windows = self.avisos_windows
        m.bloques_capturados, m.cuadros_procesados = self.bloques_capturados, self.cuadros_procesados
        m.fallos_motor = proc.fallos_total if proc is not None else 0
        if self._colchon is not None:
            m.recortes = self._colchon.recortes
        if self._flujo_captura is not None:
            m.formato_captura = self._flujo_captura.formato.describir()
        if self._flujo_salida is not None:
            m.formato_salida = self._flujo_salida.formato.describir()
        m.error_motor = self._error_carga or (
            "La limpieza tuvo un problema: estás escuchando la llamada SIN limpiar."
            if motor_falla else None)
        m.ultimo_error_tecnico = self.ultimo_error_tecnico or (
            proc.ultimo_error if proc is not None else None)
        m.partes_latencia = self.partes_latencia(m)
        m.latencia_ms = round(sum(m.partes_latencia.values()), 1)
        return m

    def partes_latencia(self, m: Optional[Medidas] = None) -> Dict[str, float]:
        """De dónde sale el retraso (ms). Estimado: Windows informa lo suyo y el resto se mide."""
        if not self._activo:
            return {}
        fc, fs, proc = self._flujo_captura, self._flujo_salida, self._procesador
        esperas = list(self._esperas)
        limpiando = (not self._sin_limpiar and proc is not None and proc.cadena is not None
                     and not proc.abandonada)
        partes = {
            "captura de Windows (loopback)": 1000.0 * (fc.formato.latencia_s if fc else 0.0),
            "armado de cuadros de 10 ms y cambio de frecuencia": (
                (self._conv_entrada.retraso_ms() if self._conv_entrada else 0.0)
                + 1000.0 * (float(np.mean(esperas)) if esperas else 0.0)),
            "motor de limpieza": (proc.latencia_ms if limpiando else 0.0),
            "colchón para los dos relojes": (self._colchon.nivel_promedio_ms()
                                             if self._colchon else 0.0),
            "cambio de frecuencia de salida": (self._conv_salida.retraso_ms()
                                               if self._conv_salida else 0.0),
            "salida de Windows (auriculares)": 1000.0 * (fs.formato.latencia_s if fs else 0.0),
        }
        return {k: round(v, 1) for k, v in partes.items()}

    def datos_informe(self) -> dict:
        m = self.medidas()
        return {
            "activo": m.activo,
            "motor": m.motor,
            "escuchar sin limpiar (pedido)": m.sin_limpiar_pedido,
            "formato del loopback": m.formato_captura,
            "formato de los auriculares": m.formato_salida,
            "ms por cuadro del motor (mediana)": m.ms_mediana,
            "ms por cuadro del motor (peor de los últimos ~3 s)": m.ms_peor,
            "retraso estimado total (ms)": m.latencia_ms,
            "partes del retraso (ms)": dict(m.partes_latencia),
            "bloques capturados": m.bloques_capturados,
            "cuadros procesados": m.cuadros_procesados,
            "cortes (auriculares sin audio en medio de la llamada)": m.cortes,
            "bloques perdidos (cola llena)": m.perdidos,
            "ajustes por los dos relojes": m.recortes,
            "cuadros sin limpiar por no llegar a tiempo": m.atrasados,
            "fallos del motor": m.fallos_motor,
            "avisos de Windows en la captura": m.avisos_windows,
            "hilo de proceso con prioridad de audio (MMCSS)": self.mmcss_activo,
            "último error técnico": m.ultimo_error_tecnico or "-",
        }


def _seguro(funcion) -> bool:
    try:
        return bool(funcion())
    except Exception:
        return False


__all__ = ["CaminoLlamada", "Colchon", "ErrorCamino", "FormatoFlujo", "Medidas", "nombre_corto"]
