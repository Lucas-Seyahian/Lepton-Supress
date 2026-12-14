"""
CONTRATO de Lepton Supress.

Este archivo define cómo se hablan entre sí las tres partes de la app:

    motores/  -> limpian el audio (ruido, música, voces de fondo)
    audio/    -> captura el micrófono, llama a los motores y entrega la salida
    ui/       -> la ventana que ve el usuario

Lo escribe y lo mantiene el coordinador. Si a alguna parte le falta algo acá,
NO se cambia por cuenta propia: se le pide al coordinador.
"""

from __future__ import annotations

import json
import os
import re
from dataclasses import asdict, dataclass, field, fields
from typing import Callable, Optional, Protocol

import numpy as np

NOMBRE_APP = "Lepton Supress"

# ----------------------------------------------------------------------------
# Formato de audio interno (igual para todos)
# ----------------------------------------------------------------------------
SAMPLE_RATE = 48000   # Hz
FRAME = 480           # muestras por cuadro = 10 ms

# ----------------------------------------------------------------------------
# Opciones que elige el usuario
# ----------------------------------------------------------------------------
MODO_APAGADO = "apagado"                # pasa el micrófono tal cual
MODO_RUIDO = "ruido"                    # saca ruido y música
MODO_RUIDO_Y_VOCES = "ruido_y_voces"    # además apaga las voces de fondo
MODOS = (MODO_APAGADO, MODO_RUIDO, MODO_RUIDO_Y_VOCES)

MOTOR_CALIDAD = "calidad"    # DeepFilterNet3 (mejor voz, más pesado)
MOTOR_LIVIANO = "liviano"    # RNNoise (muy liviano)
MOTORES = (MOTOR_CALIDAD, MOTOR_LIVIANO)


class Motor(Protocol):
    """Cualquier etapa que procesa audio cuadro por cuadro, con memoria."""

    sample_rate: int      # siempre SAMPLE_RATE
    frame: int            # siempre FRAME
    latencia_ms: float    # retraso que agrega esta etapa (o la cadena entera)

    def procesar(self, cuadro: np.ndarray) -> np.ndarray:
        """Recibe float32 mono de forma (FRAME,) en [-1, 1]; devuelve lo mismo."""
        ...

    def reiniciar(self) -> None:
        """Borra la memoria interna."""
        ...


# Lo que tiene que ofrecer el paquete lepton_supress.motores (lo usa audio/):
#
#   crear_cadena(modo, motor, nivel_voz_dbfs=None, sensibilidad_db=3.0) -> Motor
#       Devuelve la cadena completa lista para usar según lo que eligió el
#       usuario. Con MODO_APAGADO devuelve una cadena que no toca el audio.
#       Con MODO_RUIDO_Y_VOCES hace falta nivel_voz_dbfs (sale de calibrar);
#       si viene None, se comporta como MODO_RUIDO.
#       La cadena devuelta además tiene el atributo `compuerta_abierta`
#       (True/False, o None si ese modo no usa compuerta).
#
#   medir_nivel_voz(audio) -> float | None
#       Recibe la grabación de calibración (float32 mono a SAMPLE_RATE, YA
#       pasada por el motor de ruido) y devuelve el nivel típico de la voz del
#       usuario en dBFS, o None si no encontró voz suficiente.


# ----------------------------------------------------------------------------
# Configuración guardada del usuario
# ----------------------------------------------------------------------------
@dataclass
class Config:
    microfono: Optional[str] = None     # nombre del micrófono; None = el predeterminado de Windows
    salida: Optional[str] = None        # nombre de la salida; None = el cable virtual si existe
    modo: str = MODO_RUIDO
    motor: str = MOTOR_CALIDAD
    nivel_voz_dbfs: Optional[float] = None   # resultado de la calibración de voz
    sensibilidad_db: float = 3.0             # cuántos dB por debajo de la voz del usuario corta la compuerta
    activar_al_abrir: bool = False           # empezar a limpiar apenas se abre la app
    iniciar_con_windows: bool = False        # abrir la app (en la bandeja) al prender la PC.
                                             # Es un reflejo: lo que vale es el registro de Windows
                                             # (lo lee y escribe ui/inicio_windows.py).
    avisar_actualizaciones: bool = True      # buscar sola las versiones nuevas y avisar
                                             # (el botón "Buscar actualizaciones" anda igual)
    # "Limpiar lo que escucho" (lo que llega de la llamada; ver lepton_supress/llamada).
    llamada_activa: bool = False             # la persona la dejó prendida: se prende sola al abrir
    llamada_paso: Optional[str] = None       # "parlante de paso" (el que se elige en Meet/Zoiper)
    llamada_auriculares: Optional[str] = None  # adonde se escucha la llamada limpia
    llamada_motor: str = MOTOR_CALIDAD


def carpeta_datos() -> str:
    """Carpeta del usuario donde se guarda la configuración."""
    base = os.environ.get("APPDATA") or os.path.expanduser("~")
    ruta = os.path.join(base, "LeptonSupress")
    os.makedirs(ruta, exist_ok=True)
    return ruta


def ruta_config() -> str:
    return os.path.join(carpeta_datos(), "config.json")


def cargar_config(ruta: Optional[str] = None) -> Config:
    """Lee la configuración. Si no existe o está rota, devuelve la de fábrica."""
    ruta = ruta or ruta_config()
    try:
        with open(ruta, encoding="utf-8") as f:
            datos = json.load(f)
    except (OSError, ValueError):
        return Config()
    validos = {c.name for c in fields(Config)}
    cfg = Config(**{k: v for k, v in datos.items() if k in validos})
    if cfg.modo not in MODOS:
        cfg.modo = MODO_RUIDO
    if cfg.motor not in MOTORES:
        cfg.motor = MOTOR_CALIDAD
    # Configs viejas (sin el campo) o con un valor raro: queda en False.
    cfg.iniciar_con_windows = cfg.iniciar_con_windows is True
    # Configs viejas (sin el campo) o con un valor raro: queda activado (lo de fábrica).
    cfg.avisar_actualizaciones = cfg.avisar_actualizaciones is not False
    # Limpiar lo que escucho: apagado salvo que diga exactamente "prendido".
    cfg.llamada_activa = cfg.llamada_activa is True
    if cfg.llamada_motor not in MOTORES:
        cfg.llamada_motor = MOTOR_CALIDAD
    for campo in ("llamada_paso", "llamada_auriculares"):
        valor = getattr(cfg, campo)
        if not isinstance(valor, str) or not valor.strip():
            setattr(cfg, campo, None)
    return cfg


def guardar_config(cfg: Config, ruta: Optional[str] = None) -> None:
    ruta = ruta or ruta_config()
    temporal = ruta + ".tmp"
    with open(temporal, "w", encoding="utf-8") as f:
        json.dump(asdict(cfg), f, ensure_ascii=False, indent=2)
    os.replace(temporal, ruta)


# ----------------------------------------------------------------------------
# Lo que el servicio de audio le cuenta a la ventana (unas 10 veces por segundo)
# ----------------------------------------------------------------------------
@dataclass
class Estado:
    activo: bool = False                 # está capturando y entregando audio
    cargando: bool = False               # está arrancando el motor (puede tardar unos segundos)
    modo: str = MODO_APAGADO
    motor: str = MOTOR_CALIDAD
    microfono: Optional[str] = None      # nombre del dispositivo que se está usando de verdad
    salida: Optional[str] = None
    nivel_entrada_db: float = -120.0     # dBFS, para el medidor
    nivel_salida_db: float = -120.0
    compuerta_abierta: Optional[bool] = None   # None si el modo no usa compuerta
    cuadros_perdidos: int = 0
    ms_por_cuadro: float = 0.0           # promedio reciente de lo que tarda el motor
    latencia_ms: float = 0.0             # estimación total micrófono -> salida
    pasando_sin_limpiar: bool = False    # el motor falló y se está dejando pasar la voz original
    error: Optional[str] = None          # algo impide funcionar (activo=False); mensaje para el usuario, en español simple
    aviso: Optional[str] = None          # sigue funcionando pero hay algo que contar (ej.: "No encontré el micrófono X, uso Y")


@dataclass
class Dispositivo:
    nombre: str                 # nombre completo, el que se guarda en Config
    nombre_corto: str           # para mostrar en la ventana
    predeterminado: bool = False
    cable_virtual: bool = False     # es un cable virtual utilizable (por ejemplo VB-CABLE)
    virtual_de_terceros: bool = False   # micrófono/salida de Krisp, NVIDIA Broadcast, etc.


@dataclass
class Dispositivos:
    microfonos: list = field(default_factory=list)   # lista de Dispositivo
    salidas: list = field(default_factory=list)      # lista de Dispositivo
    hay_cable_virtual: bool = False
    # Nombre (corto) del lado micrófono del cable virtual, el que la persona
    # elige en Meet/Zoom/Teams: "CABLE Output", o el que le puso en Windows
    # (ej. "Lepton Supress"). None si no hay cable virtual.
    nombre_microfono_virtual: Optional[str] = None


def _clave_flexible(nombre: str) -> str:
    """Nombre sin el número que Windows agrega a los USB ('3- Jabra' -> 'Jabra')."""
    return re.sub(r"\(\d+-\s*", "(", " ".join(str(nombre).split())).lower()


def buscar_nombre(nombres, pedido: Optional[str]) -> Optional[str]:
    """
    Regla común (servicio y ventana) para encontrar un dispositivo guardado
    en una lista de nombres: primero el nombre exacto; si no, el ÚNICO que
    coincide ignorando el número que Windows les pone a los USB ('3- Jabra'),
    que puede cambiar si se enchufa en otro puerto. Devuelve el nombre de la
    lista, o None si no está (o si hay dos iguales y no se sabe cuál es).
    """
    if not pedido:
        return None
    nombres = list(nombres)
    buscado = " ".join(str(pedido).split())
    for n in nombres:
        if " ".join(str(n).split()) == buscado:
            return n
    flex = _clave_flexible(buscado)
    parecidos = [n for n in nombres if _clave_flexible(n) == flex]
    return parecidos[0] if len(parecidos) == 1 else None


class ServicioAudio(Protocol):
    """
    Lo que la ventana puede pedirle al servicio de audio.

    El servicio corre en un PROCESO APARTE (para que la ventana nunca corte el
    audio). Ningún método puede bloquear la ventana más de un instante: lo que
    tarda (arrancar el motor, calibrar) se hace en segundo plano y se informa
    por `estado()` o por el aviso de progreso.
    """

    def listar_dispositivos(self) -> Dispositivos: ...

    def iniciar(self, cfg: Config) -> None:
        """Empieza a capturar y limpiar. No bloquea: mirar estado().cargando / .activo / .error."""
        ...

    def detener(self) -> None: ...

    def aplicar(self, cfg: Config) -> None:
        """Cambia opciones en caliente (modo, motor, dispositivos, sensibilidad)."""
        ...

    def reabrir(self, cfg: Config) -> None:
        """
        Como aplicar(), pero además vuelve a buscar el micrófono elegido
        (cfg.microfono) y, si ahora está y se estaba usando otro, lo abre.
        La ventana lo pide cuando ve que reapareció el micrófono que faltaba.
        Si ya se usa el elegido, si es "Automático" o si hay una calibración
        en curso, no reabre nada (no corta el audio). No bloquea.
        """
        ...

    def estado(self) -> Estado:
        """Última foto del estado. Barato: se puede llamar 10 veces por segundo."""
        ...

    def calibrar(self, cfg: Config, segundos: float = 20.0,
                 al_progreso: Optional[Callable[[float], None]] = None,
                 al_terminar: Optional[Callable[[Optional[float], Optional[str]], None]] = None) -> None:
        """
        Graba la voz del usuario unos segundos para medir su nivel típico.
        No bloquea. `al_progreso(fraccion 0..1)` avisa el avance;
        `al_terminar(nivel_dbfs, error)` avisa el resultado (uno de los dos es None).
        El audio grabado NO se guarda en disco.
        """
        ...

    def cerrar(self) -> None:
        """Apaga el proceso de audio. Se llama al salir de la app."""
        ...
