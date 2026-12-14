"""Aparatos, audio, motores y control de volumen FALSOS para las pruebas."""

from __future__ import annotations

import time
from typing import Callable, Dict, List, Optional

import numpy as np

from lepton_supress.llamada.camino import FormatoFlujo
from lepton_supress.llamada.dispositivos import Salida
from lepton_supress.llamada.silencio import ErrorVolumen

REALTEK = "Altavoces (Realtek(R) Audio)"
JABRA = "Audífono de los auriculares con micrófono (3- Jabra EVOLVE 20 MS)"
AIRPODS = "Auriculares (AirPods Pro de Fulano Mengano - Find My)"
CABLE = "CABLE Input (VB-Audio Virtual Cable)"
NVIDIA = "Speakers (NVIDIA Broadcast)"
MONITOR = "SyncMaster (HD Audio Driver for Display Audio)"


def salidas_tipicas(frec_realtek=48000, canales_realtek=2, frec_jabra=48000, canales_jabra=2):
    return [
        Salida(1, MONITOR, 2, 48000, 11, 2, 48000),
        Salida(2, JABRA, canales_jabra, frec_jabra, 12, canales_jabra, frec_jabra),
        Salida(3, NVIDIA, 2, 48000, 13, 2, 48000),
        Salida(4, REALTEK, canales_realtek, frec_realtek, 14, canales_realtek, frec_realtek),
        Salida(5, AIRPODS, 2, 48000, 15, 2, 48000, predeterminada=True),
        Salida(6, CABLE, 2, 48000, 16, 2, 48000),
    ]


def prop(forma, interna, bus=None, adaptador=None):
    return {"forma": forma, "interna": interna, "bus": bus, "adaptador": adaptador}


# Lo que leyó esta PC de verdad (solo lectura), más los AirPods y el cable como se esperan.
PROPIEDADES_TIPICAS = {
    MONITOR: prop(9, False, "HDAUDIO", "HD Audio Driver for Display Audio"),
    JABRA: prop(5, False, "USB", "3- Jabra EVOLVE 20 MS"),
    NVIDIA: prop(9, False, "ROOT", "NVIDIA Broadcast"),
    REALTEK: prop(1, True, "HDAUDIO", "Realtek(R) Audio"),
    AIRPODS: prop(3, False, None, None),
    CABLE: prop(1, True, "ROOT", "VB-Audio Virtual Cable"),
}


def buscar(salidas, nombre) -> Salida:
    return next(s for s in salidas if s.nombre == nombre)


class FlujoFalso:
    def __init__(self, formato: FormatoFlujo, callback: Callable):
        self.formato = formato
        self.callback = callback
        self.iniciado = False
        self.cerrado = False
        self.roto = False

    def iniciar(self):
        self.iniciado = True

    def activo(self):
        return self.iniciado and not self.cerrado and not self.roto

    def cerrar(self):
        self.cerrado = True


class BackendFalso:
    """La 'placa de sonido' de mentira. La prueba empuja bloques y pide salida a mano."""

    def __init__(self, salidas: Optional[List[Salida]] = None, muestra_captura="float32",
                 latencia_captura=0.01, latencia_salida=0.02, falla_captura=None,
                 falla_salida=None):
        self.salidas = salidas if salidas is not None else salidas_tipicas()
        self.muestra_captura = muestra_captura
        self.latencia_captura = latencia_captura
        self.latencia_salida = latencia_salida
        self.falla_captura = falla_captura
        self.falla_salida = falla_salida
        self.captura: Optional[FlujoFalso] = None
        self.salida: Optional[FlujoFalso] = None
        self.listados = 0
        self.cerrado = False

    def listar_salidas(self, refrescar=True):
        self.listados += 1
        return list(self.salidas)

    def abrir_captura(self, salida: Salida, al_bloque):
        if self.falla_captura:
            raise RuntimeError(self.falla_captura)
        fmt = FormatoFlujo(salida.frecuencia_loopback_hz, salida.canales_loopback,
                           self.muestra_captura, self.latencia_captura)
        self.captura = FlujoFalso(fmt, al_bloque)
        return self.captura

    def abrir_reproduccion(self, salida: Salida, pedir):
        if self.falla_salida:
            raise RuntimeError(self.falla_salida)
        fmt = FormatoFlujo(salida.frecuencia_hz, salida.canales, "float32", self.latencia_salida)
        self.salida = FlujoFalso(fmt, pedir)
        return self.salida

    def cerrar(self):
        self.cerrado = True

    # ---- ayudas para las pruebas
    def empujar(self, bloque: np.ndarray):
        """bloque: (n, canales) en el formato de muestra de la captura."""
        self.captura.callback(np.ascontiguousarray(bloque).tobytes())

    def pedir(self, n: int) -> np.ndarray:
        return self.salida.callback(n)


def a_formato(senal: np.ndarray, muestra: str) -> np.ndarray:
    """float32 (n, canales) -> el formato pedido (para empujar)."""
    if muestra == "float32":
        return senal.astype(np.float32)
    if muestra == "int16":
        return np.clip(np.round(senal * 32767), -32768, 32767).astype("<i2")
    if muestra == "int32":
        return np.clip(np.round(senal * 2147483647.0), -2147483648, 2147483647).astype("<i4")
    raise ValueError(muestra)


class CadenaFalsa:
    """Motor de mentira: multiplica por `factor`. Puede fallar o tardar."""

    sample_rate = 48000
    frame = 480
    latencia_ms = 20.0
    compuerta_abierta = None

    def __init__(self, factor=0.5, falla=False, demora_s=0.0):
        self.factor = factor
        self.falla = falla
        self.demora_s = demora_s
        self.llamadas = 0
        self.reinicios = 0

    def procesar(self, cuadro):
        self.llamadas += 1
        if self.demora_s:
            time.sleep(self.demora_s)
        if self.falla:
            raise RuntimeError("motor roto (falso)")
        return (cuadro * self.factor).astype(np.float32)

    def reiniciar(self):
        self.reinicios += 1


class FabricaFalsa:
    def __init__(self, cadena=None, falla=None):
        self.cadena = cadena if cadena is not None else CadenaFalsa()
        self.falla = falla
        self.pedidos = []

    def __call__(self, modo, motor, nivel_voz_dbfs=None, sensibilidad_db=3.0):
        self.pedidos.append((modo, motor, nivel_voz_dbfs))
        if self.falla:
            raise RuntimeError(self.falla)
        return self.cadena


class ApiVolumenFalsa:
    """Control de volumen de mentira: un diccionario nombre -> silenciado."""

    def __init__(self, estados: Optional[Dict[str, bool]] = None, falla_poner=False,
                 no_obedece=False, propiedades: Optional[Dict[str, dict]] = None):
        self.estados = dict(estados or {})
        self._propiedades = propiedades
        self.falla_poner = falla_poner
        self.no_obedece = no_obedece
        self.cambios = []

    def propiedades(self):
        if self._propiedades is None:
            raise ErrorVolumen("sin propiedades (falso)")
        return dict(self._propiedades)

    def leer_silencio(self, nombre):
        if nombre not in self.estados:
            raise ErrorVolumen(f"No encontré «{nombre}» en Windows.")
        return self.estados[nombre]

    def poner_silencio(self, nombre, silenciado):
        if self.falla_poner:
            raise ErrorVolumen("Windows no dejó (falso)")
        if nombre not in self.estados:
            raise ErrorVolumen(f"No encontré «{nombre}» en Windows.")
        self.cambios.append((nombre, silenciado))
        if not self.no_obedece:
            self.estados[nombre] = silenciado


def esperar(condicion, segundos=3.0):
    limite = time.monotonic() + segundos
    while time.monotonic() < limite:
        if condicion():
            return True
        time.sleep(0.005)
    return condicion()


def tono(frecuencia_hz, segundos, fs, canales=1, amplitud=0.3):
    t = np.arange(int(round(segundos * fs))) / fs
    x = (amplitud * np.sin(2 * np.pi * frecuencia_hz * t)).astype(np.float32)
    return np.repeat(x[:, None], canales, axis=1)
