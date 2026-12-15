"""
Piezas FALSAS para probar el servicio de audio sin placa de sonido y sin los
motores reales (que los arma otro agente en paralelo).

Todo está definido a nivel de módulo para que se pueda mandar al proceso
trabajador (multiprocessing en modo spawn manda las funciones por nombre).
"""

from __future__ import annotations

import math
import threading
import time

import numpy as np

from lepton_supress.contrato import (FRAME, MODO_APAGADO, MODO_RUIDO, MODO_RUIDO_Y_VOCES,
                                     SAMPLE_RATE)
from lepton_supress.audio.dispositivos import DispositivoCrudo

# ----------------------------------------------------------------------------
# Listas de dispositivos simuladas
# ----------------------------------------------------------------------------
JABRA_MIC = "Micrófono de los auriculares con micrófono (3- Jabra EVOLVE 20 MS)"
AIRPODS_MIC = "Auriculares con micrófono (AirPods Pro de Ana Pérez - Find My)"
REALTEK_MIC = "Micrófono (Realtek(R) Audio)"
NVIDIA_MIC = "Micrófono (NVIDIA Broadcast)"
SYNCMASTER = "SyncMaster (HD Audio Driver for Display Audio)"
JABRA_SAL = "Audífono de los auriculares con micrófono (3- Jabra EVOLVE 20 MS)"
NVIDIA_SAL = "Speakers (NVIDIA Broadcast)"
REALTEK_SAL = "Altavoces (Realtek(R) Audio)"
AIRPODS_SAL = "Auriculares (AirPods Pro de Ana Pérez - Find My)"
CABLE_IN = "CABLE Input (VB-Audio Virtual Cable)"
CABLE_OUT = "CABLE Output (VB-Audio Virtual Cable)"


def lista_esta_pc(con_cable=False, pred_mic=NVIDIA_MIC, pred_sal=AIRPODS_SAL, sin=()):
    """Copia de lo que muestra WASAPI en la PC de desarrollo (+ cable opcional)."""
    filas = [
        (22, SYNCMASTER, 0, 2, 48000), (23, JABRA_SAL, 0, 2, 48000),
        (24, NVIDIA_SAL, 0, 2, 48000), (25, REALTEK_SAL, 0, 2, 48000),
        (26, AIRPODS_SAL, 0, 2, 48000), (27, JABRA_MIC, 2, 0, 48000),
        (28, AIRPODS_MIC, 1, 0, 16000), (29, REALTEK_MIC, 2, 0, 48000),
        (30, NVIDIA_MIC, 2, 0, 48000),
    ]
    if con_cable:
        filas += [(31, CABLE_IN, 0, 8, 48000), (32, CABLE_OUT, 8, 0, 48000)]
    return [DispositivoCrudo(indice=i, nombre=n, entradas=e, salidas=s, frecuencia_hz=f,
                             pred_entrada=(n == pred_mic), pred_salida=(n == pred_sal))
            for (i, n, e, s, f) in filas if n not in sin]


# ----------------------------------------------------------------------------
# Backend falso (en vez de la placa de sonido)
# ----------------------------------------------------------------------------
AMPLITUD = 0.1      # seno de amplitud 0.1 -> RMS 0.0707 -> -23 dBFS


def _db(x):
    return 20 * math.log10(x) if x > 1e-6 else -120.0


class PuenteFalso:
    """Imita al puente: cada 10 ms 'captura' un seno, lo procesa y lo 'entrega'."""

    def __init__(self, backend, proceso, idx_entrada, idx_salida):
        self.backend = backend
        self.proceso = proceso
        self.idx_entrada = idx_entrada
        self.idx_salida = idx_salida
        self._seguir = threading.Event()
        self._hilo = None
        self.nivel_entrada = 0.0
        self.nivel_salida = 0.0
        self.t_ultima_captura = None
        self.t_ultima_salida = None
        self._inicio = None
        self.cuadros = 0

    def arrancar(self):
        if self.backend.abrir_falla or self.idx_entrada in self.backend.falla_indices:
            raise RuntimeError("dispositivo ocupado (simulado)")
        self.backend.puentes_abiertos += 1
        self.backend.aperturas.append((self.idx_entrada, self.idx_salida))
        self._inicio = time.perf_counter()
        self._seguir.set()
        self._hilo = threading.Thread(target=self._bucle, daemon=True)
        self._hilo.start()

    def _bucle(self):
        n = 0
        t = np.arange(FRAME) / SAMPLE_RATE
        proximo = time.perf_counter()
        while self._seguir.is_set():
            proximo += FRAME / SAMPLE_RATE
            if self.backend.mic_desconectado():
                time.sleep(0.01)          # el micrófono ya no manda nada
                continue
            cuadro = (AMPLITUD * np.sin(2 * np.pi * 440 * (t + n * FRAME / SAMPLE_RATE))
                      ).astype(np.float32)
            n += 1
            self.t_ultima_captura = time.perf_counter()
            self.nivel_entrada = float(np.sqrt(np.mean(cuadro ** 2)))
            salida = np.asarray(self.proceso(cuadro), dtype=np.float32)
            self.nivel_salida = float(np.sqrt(np.mean(salida ** 2)))
            self.t_ultima_salida = time.perf_counter()
            self.cuadros += 1
            espera = proximo - time.perf_counter()
            if espera > 0:
                time.sleep(espera)
            else:
                proximo = time.perf_counter()

    def parar(self):
        if self._hilo is not None:
            self._seguir.clear()
            self._hilo.join(timeout=2)
            self._hilo = None
            self.backend.puentes_abiertos -= 1

    def cuadros_perdidos(self):
        return 0

    def medidores(self):
        return {"nivel_entrada_dbfs": round(_db(self.nivel_entrada), 1),
                "nivel_salida_dbfs": round(_db(self.nivel_salida), 1),
                "cuadros_perdidos": 0, "latencia_estimada_ms": 50.0}

    def segundos_sin_captura(self):
        ref = self.t_ultima_captura or self._inicio
        return time.perf_counter() - ref if ref else 0.0

    def segundos_sin_salida(self):
        ref = self.t_ultima_salida or self._inicio
        return time.perf_counter() - ref if ref else 0.0

    def flujos_activos(self):
        return self._hilo is not None and not self.backend.mic_desconectado()


class GrabacionFalsa:
    """Entrega cuadros de 'voz' (seno) a velocidad real para la calibración."""

    def __init__(self, backend, idx, al_cuadro):
        self._seguir = True
        backend.grabaciones.append(idx)

        def bucle():
            t = np.arange(FRAME) / SAMPLE_RATE
            while self._seguir:
                al_cuadro((AMPLITUD * np.sin(2 * np.pi * 300 * t)).astype(np.float32))
                time.sleep(backend.segundos_por_cuadro_grabacion)
        self._hilo = threading.Thread(target=bucle, daemon=True)
        self._hilo.start()

    def cerrar(self):
        self._seguir = False
        self._hilo.join(timeout=2)


class BackendFalso:
    def __init__(self, con_cable=True, desconectar_mic_tras=None, abrir_falla=False,
                 pred_mic=NVIDIA_MIC, segundos_por_cuadro_grabacion=0.001,
                 ausentes=(), ausentes_hasta=None):
        """`ausentes`: nombres que todavía no están conectados (se puede cambiar
        el atributo en cualquier momento). Con `ausentes_hasta` (segundos desde
        que se crea el backend) aparecen solos a ese tiempo, como unos
        auriculares que Windows muestra unos segundos más tarde."""
        self.ausentes = set(ausentes)
        self.falla_indices = set()     # micrófonos que no se pueden abrir (otro programa los usa)
        self.ausentes_hasta = ausentes_hasta
        self.con_cable = con_cable
        self.desconectar_mic_tras = desconectar_mic_tras
        self.abrir_falla = abrir_falla
        self.pred_mic = pred_mic
        self.segundos_por_cuadro_grabacion = segundos_por_cuadro_grabacion
        self.t0 = time.monotonic()
        self.puentes_abiertos = 0
        self.aperturas = []
        self.grabaciones = []
        self.falla_grabacion = None    # excepción que tira abrir_grabacion (None = abre bien)
        self.hilos_grabacion = []      # en qué hilo se abrió cada grabación

    def mic_desconectado(self):
        return (self.desconectar_mic_tras is not None
                and time.monotonic() - self.t0 > self.desconectar_mic_tras)

    def leer_dispositivos(self, refrescar=True):
        sin = (JABRA_MIC,) if self.mic_desconectado() else ()
        if self.ausentes_hasta is None or time.monotonic() - self.t0 < self.ausentes_hasta:
            sin += tuple(self.ausentes)
        return lista_esta_pc(con_cable=self.con_cable, pred_mic=self.pred_mic, sin=sin)

    def crear_puente(self, proceso, idx_entrada, idx_salida, silenciar_salida=False):
        return PuenteFalso(self, proceso, idx_entrada, idx_salida)

    def abrir_grabacion(self, idx, al_cuadro):
        if self.falla_grabacion is not None:
            raise self.falla_grabacion       # como Windows/PortAudio al no poder abrir
        self.hilos_grabacion.append(threading.get_ident())
        return GrabacionFalsa(self, idx, al_cuadro)


def backend_con_cable():
    return BackendFalso(con_cable=True)


def backend_sin_cable():
    return BackendFalso(con_cable=False)


def backend_jabra_tarde():
    """El Jabra recién aparece a los 1,5 segundos de creado el backend."""
    return BackendFalso(con_cable=True, ausentes=(JABRA_MIC,), ausentes_hasta=1.5)


def backend_desconexion():
    """El Jabra 'se desenchufa' a los 2 segundos de creado el backend."""
    return BackendFalso(con_cable=True, desconectar_mic_tras=2.0)


# ----------------------------------------------------------------------------
# Cadenas falsas
# ----------------------------------------------------------------------------
GANANCIAS = {MODO_APAGADO: 1.0, MODO_RUIDO: 0.5, MODO_RUIDO_Y_VOCES: 0.25}


class CadenaGanancia:
    """No limpia: multiplica por un número que depende del modo (así se ve cuál está puesta)."""
    sample_rate = SAMPLE_RATE
    frame = FRAME

    def __init__(self, ganancia, latencia_ms=10.0, demora_s=0.0):
        self.ganancia = ganancia
        self.latencia_ms = latencia_ms
        self.demora_s = demora_s
        self.compuerta_abierta = None
        self.reinicios = 0

    def procesar(self, cuadro):
        if self.demora_s:
            time.sleep(self.demora_s)
        return cuadro * self.ganancia

    def reiniciar(self):
        self.reinicios += 1


def fabrica_ganancia(modo, motor, nivel_voz_dbfs=None, sensibilidad_db=3.0):
    return CadenaGanancia(GANANCIAS[modo])


def fabrica_nula(modo, motor, nivel_voz_dbfs=None, sensibilidad_db=3.0):
    """Cadena que no hace nada."""
    return CadenaGanancia(1.0, latencia_ms=0.0)


def fabrica_lenta(modo, motor, nivel_voz_dbfs=None, sensibilidad_db=3.0):
    """Tarda 1,5 s en armarse (como el motor real, que tarda unos 4 s)."""
    time.sleep(1.5)
    return CadenaGanancia(GANANCIAS[modo])


def fabrica_demora_3ms(modo, motor, nivel_voz_dbfs=None, sensibilidad_db=3.0):
    """Cada cuadro tarda 3 ms (sleep: suelta el GIL, como un motor nativo)."""
    return CadenaGanancia(GANANCIAS[modo], demora_s=0.003)


def fabrica_que_falla(modo, motor, nivel_voz_dbfs=None, sensibilidad_db=3.0):
    raise RuntimeError("no se encontró el modelo (simulado)")


class CadenaQueFalla(CadenaGanancia):
    def procesar(self, cuadro):
        cuadro[:] = 0.0          # además rompe el cuadro que le dieron
        raise RuntimeError("falla simulada")


def fabrica_cadena_que_falla(modo, motor, nivel_voz_dbfs=None, sensibilidad_db=3.0):
    return CadenaQueFalla(0.5)


class CadenaMalFormada(CadenaGanancia):
    def procesar(self, cuadro):
        return cuadro[:240]


def fabrica_mal_formada(modo, motor, nivel_voz_dbfs=None, sensibilidad_db=3.0):
    return CadenaMalFormada(0.5)


class CadenaConNaN(CadenaGanancia):
    def procesar(self, cuadro):
        s = cuadro * 0.5
        s[0] = np.nan
        return s


def fabrica_nan(modo, motor, nivel_voz_dbfs=None, sensibilidad_db=3.0):
    return CadenaConNaN(0.5)


def medir_rms(audio):
    """Nivel RMS en dBFS (o None si es silencio)."""
    rms = float(np.sqrt(np.mean(np.asarray(audio, dtype=np.float64) ** 2)))
    return None if rms < 1e-5 else 20 * math.log10(rms)


def medir_nada(audio):
    return None


def fabrica_8ms(modo, motor, nivel_voz_dbfs=None, sensibilidad_db=3.0):
    """Cada cuadro tarda 8 ms: más que el umbral de lentitud (7 ms)."""
    return CadenaGanancia(GANANCIAS[modo], demora_s=0.008)
