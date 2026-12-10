"""
Listado y elección de micrófonos y salidas para Lepton Supress.

Solo se usa la API WASAPI de Windows (la moderna). PortAudio muestra cada
dispositivo una vez por cada API (MME, DirectSound, WASAPI, WDM-KS); acá nos
quedamos con WASAPI y sacamos duplicados.

Este archivo tiene dos partes:

  1) Lectura y clasificación: qué dispositivos hay y de qué tipo es cada uno
     (cable virtual, virtual de otra marca como Krisp o NVIDIA Broadcast, o
     físico).
  2) Elección: dado lo que pidió el usuario (Config.microfono / Config.salida)
     decide qué dispositivo se usa DE VERDAD, siguiendo las reglas del
     coordinador (ver `elegir_microfono` y `elegir_salida`).

La parte de elección trabaja sobre una lista de `DispositivoCrudo`, así se
puede probar con listas inventadas sin placa de sonido.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Callable, List, Optional

from lepton_supress.contrato import Dispositivo, Dispositivos

# ----------------------------------------------------------------------------
# PATRONES (único lugar donde se agregan nombres nuevos)
# ----------------------------------------------------------------------------
# Todos se buscan sin distinguir mayúsculas. Son expresiones regulares.

# Cable virtual: la app MANDA el audio limpio a su lado de reproducción
# ("CABLE Input") y Meet/Zoom/Teams lo toman de su lado de grabación
# ("CABLE Output"), que para ellos es un micrófono más.
PATRONES_CABLE_VIRTUAL_SALIDA = [      # lado reproducción (donde escribimos)
    r"\bCABLE Input\b",                # VB-CABLE: "CABLE Input (VB-Audio Virtual Cable)"
]
PATRONES_CABLE_VIRTUAL_MICROFONO = [   # lado grabación (lo que eligen Meet/Zoom)
    r"\bCABLE Output\b",               # VB-CABLE: "CABLE Output (VB-Audio Virtual Cable)"
]
PATRONES_CABLE_VIRTUAL_DRIVER = [      # nombre del driver (va entre paréntesis y no cambia
    r"VB-Audio Virtual Cable",         # aunque la persona renombre el dispositivo en Windows,
]                                      # ej. "Lepton Supress (VB-Audio Virtual Cable)")
# OJO: "CABLE Input"/"CABLE Output" se usan SOLO para reconocer el cable y para
# preferir el par original cuando hay varios. Nada depende de ese texto para
# funcionar: un cable renombrado se reconoce por el driver.

# Virtuales de otras marcas: son limpiadores de otros programas. Limpiar
# encima de otro limpiador anda mal, así que no se eligen solos.
PATRONES_VIRTUAL_DE_TERCEROS = [
    r"NVIDIA Broadcast",
    r"RTX[- ]?Voice",
    r"Krisp",
]

# Micrófonos de auriculares Bluetooth en modo "manos libres". Abrirlos cambia
# los auriculares a modo llamada y les empeora el sonido a su dueño, así que
# solo se usan si el usuario los elige a mano. Se reconocen por la frecuencia
# baja (16 kHz o menos) o por el nombre.
PATRONES_MANOS_LIBRES = [
    r"Hands-?Free",
    r"Manos libres",
]
FRECUENCIA_MAXIMA_MANOS_LIBRES = 16000

# Palabras genéricas que Windows pone delante del nombre del equipo
# (para armar el nombre corto que se muestra en la ventana).
_TIPOS_GENERICOS = (r"^(Micr[oó]fono|Microphone|Altavoces|Speakers?|Auriculares|Headphones|"
                    r"Headset|Aud[ií]fono|Line|L[ií]nea|Output|Input|Salida|Entrada|"
                    r"Communication Speaker)")


def _coincide(nombre: str, patrones: List[str]) -> bool:
    return any(re.search(p, nombre, re.IGNORECASE) for p in patrones)


def normalizar(nombre: str) -> str:
    """Saca saltos de línea y espacios dobles."""
    return " ".join(str(nombre).split())


def _clave_flexible(nombre: str) -> str:
    """
    Nombre sin el número que Windows agrega a los USB ('3- Jabra' -> 'Jabra').
    Ese número puede cambiar si se enchufa en otro puerto; así un micrófono
    guardado se sigue encontrando.
    """
    return re.sub(r"\(\d+-\s*", "(", normalizar(nombre)).lower()


def es_cable_virtual(nombre: str) -> bool:
    return _coincide(nombre, PATRONES_CABLE_VIRTUAL_SALIDA + PATRONES_CABLE_VIRTUAL_MICROFONO
                     + PATRONES_CABLE_VIRTUAL_DRIVER)


def es_virtual_de_terceros(nombre: str) -> bool:
    return (not es_cable_virtual(nombre)) and _coincide(nombre, PATRONES_VIRTUAL_DE_TERCEROS)


def nombre_corto(nombre: str) -> str:
    """
    Nombre corto y legible. Windows usa el formato 'Tipo (Equipo)', por ejemplo
    'Micrófono de los auriculares con micrófono (3- Jabra EVOLVE 20 MS)'.
    Nos quedamos con el equipo ('Jabra EVOLVE 20 MS'), sin el '3- '.
    Si lo de afuera es un nombre propio (ej. 'SyncMaster'), se usa eso.
    """
    nombre = normalizar(nombre)
    m = re.match(r"^(.*?)\s*\((.*)\)\s*$", nombre)
    if not m:
        return nombre
    tipo = m.group(1).strip()
    equipo = re.sub(r"^\d+-\s*", "", m.group(2)).strip()
    if tipo and es_cable_virtual(nombre):
        # Cable virtual: el nombre visible es el que eligió la persona (lo de
        # afuera: "CABLE Output" o, si lo renombró, por ejemplo "Lepton Supress").
        return tipo
    if tipo and not re.match(_TIPOS_GENERICOS, tipo, re.IGNORECASE):
        return tipo
    return equipo or nombre


# ----------------------------------------------------------------------------
# Lectura de dispositivos
# ----------------------------------------------------------------------------
@dataclass
class DispositivoCrudo:
    """Lo que sabemos de un dispositivo WASAPI (uso interno del servicio)."""
    indice: int                 # número de PortAudio (cambia al refrescar)
    nombre: str                 # nombre completo, normalizado
    entradas: int               # canales de grabación (0 si es solo salida)
    salidas: int                # canales de reproducción (0 si es solo micrófono)
    frecuencia_hz: int = 48000
    pred_entrada: bool = False  # es el micrófono predeterminado de Windows
    pred_salida: bool = False   # es la salida predeterminada de Windows

    @property
    def es_microfono(self) -> bool:
        return self.entradas > 0

    @property
    def es_salida(self) -> bool:
        return self.salidas > 0


def leer_wasapi(refrescar: bool = False) -> List[DispositivoCrudo]:
    """
    Lee los dispositivos WASAPI con sounddevice.

    PortAudio arma la lista UNA vez al arrancar; para ver un auricular recién
    enchufado hay que reiniciarlo (`refrescar=True`). OJO: reiniciar PortAudio
    con audio abierto lo corta; quien llama tiene que asegurarse de que no
    haya nada abierto en este proceso.
    """
    import sounddevice as sd
    if refrescar:
        sd._terminate()     # función interna de sounddevice (ver sounddevice.py)
        sd._initialize()
    api = None
    for a in sd.query_hostapis():
        if "WASAPI" in a["name"]:
            api = a
            break
    if api is None:
        raise RuntimeError("No se encontró la API WASAPI en esta PC.")
    pred_e = api["default_input_device"]
    pred_s = api["default_output_device"]
    crudos = []
    for idx in api["devices"]:
        d = sd.query_devices(idx)
        crudos.append(DispositivoCrudo(
            indice=idx, nombre=normalizar(d["name"]),
            entradas=int(d["max_input_channels"]), salidas=int(d["max_output_channels"]),
            frecuencia_hz=int(d["default_samplerate"]),
            pred_entrada=(idx == pred_e), pred_salida=(idx == pred_s)))
    return crudos


def depurar(crudos: List[DispositivoCrudo]) -> List[DispositivoCrudo]:
    """Saca los de 'loopback' y los repetidos (mismo nombre y mismo sentido)."""
    vistos = set()
    resultado = []
    for c in crudos:
        if "[loopback]" in c.nombre.lower():
            continue
        clave = (c.nombre.lower(), c.es_microfono, c.es_salida)
        if clave in vistos:
            continue
        vistos.add(clave)
        resultado.append(c)
    return resultado


def _a_contrato(lista: List[DispositivoCrudo], es_entrada: bool) -> List[Dispositivo]:
    cortos = [nombre_corto(c.nombre) for c in lista]
    resultado = []
    for c, corto in zip(lista, cortos):
        if cortos.count(corto) > 1:   # dos con el mismo nombre corto: mostramos el completo
            corto = c.nombre
        resultado.append(Dispositivo(
            nombre=c.nombre, nombre_corto=corto,
            predeterminado=c.pred_entrada if es_entrada else c.pred_salida,
            cable_virtual=es_cable_virtual(c.nombre),
            virtual_de_terceros=es_virtual_de_terceros(c.nombre)))
    return resultado


def armar_listado(crudos: List[DispositivoCrudo]) -> Dispositivos:
    """Convierte la lista cruda al formato del contrato."""
    crudos = depurar(crudos)
    mics = [c for c in crudos if c.es_microfono]
    sals = [c for c in crudos if c.es_salida]
    lista_mics = _a_contrato(mics, True)
    cable_sal = _cable_de_salida(crudos)
    cable_mic = _cable_lado_microfono(crudos, cable_sal)
    nombre_virtual = None
    if cable_sal is not None and cable_mic is not None:
        nombre_virtual = next(d.nombre_corto for d in lista_mics if d.nombre == cable_mic.nombre)
    return Dispositivos(
        microfonos=lista_mics,
        salidas=_a_contrato(sals, False),
        hay_cable_virtual=cable_sal is not None,
        nombre_microfono_virtual=nombre_virtual)


def listar_dispositivos(leer: Optional[Callable[[bool], List[DispositivoCrudo]]] = None,
                        refrescar: bool = True) -> Dispositivos:
    """Lista de micrófonos y salidas tal como la pide el contrato."""
    return armar_listado((leer or leer_wasapi)(refrescar))


# ----------------------------------------------------------------------------
# Elección (reglas del coordinador)
# ----------------------------------------------------------------------------
@dataclass
class Eleccion:
    dispositivo: Optional[DispositivoCrudo] = None   # None = no se puede arrancar
    aviso: Optional[str] = None     # se usa otro distinto del guardado (se sigue igual)
    error: Optional[str] = None     # no se puede arrancar


MENSAJE_FALTA_CABLE = (
    "Falta instalar el micrófono virtual (VB-CABLE). Sin él, Meet, Zoom o Teams "
    "no pueden recibir tu voz limpia. Pedile a soporte que lo instale.")
MENSAJE_SIN_MICROFONO = (
    "No encontré ningún micrófono. Conectá los auriculares o el micrófono y "
    "volvé a encender la limpieza.")


def _buscar(crudos: List[DispositivoCrudo], nombre: str, de_entrada: bool) -> Optional[DispositivoCrudo]:
    """Busca por nombre exacto; si no, ignorando el número USB de Windows."""
    candidatos = [c for c in crudos if (c.es_microfono if de_entrada else c.es_salida)]
    buscado = normalizar(nombre)
    for c in candidatos:
        if c.nombre == buscado:
            return c
    flex = _clave_flexible(buscado)
    parecidos = [c for c in candidatos if _clave_flexible(c.nombre) == flex]
    return parecidos[0] if len(parecidos) == 1 else None


def _es_cable_lado_microfono(nombre: str) -> bool:
    """'CABLE Output' (o cualquier lado de grabación del cable virtual)."""
    return es_cable_virtual(nombre)


def _parece_manos_libres(c: DispositivoCrudo) -> bool:
    return (c.frecuencia_hz <= FRECUENCIA_MAXIMA_MANOS_LIBRES
            or _coincide(c.nombre, PATRONES_MANOS_LIBRES))


def _cable_de_salida(crudos: List[DispositivoCrudo]) -> Optional[DispositivoCrudo]:
    """El lado de reproducción del cable virtual ('CABLE Input'), si está."""
    sals = [c for c in crudos if c.es_salida and es_cable_virtual(c.nombre)]
    preferidos = [c for c in sals if _coincide(c.nombre, PATRONES_CABLE_VIRTUAL_SALIDA)]
    return (preferidos or sals or [None])[0]


def _driver(nombre: str) -> str:
    """Lo de adentro del paréntesis, sin el número de Windows ('2- ')."""
    m = re.match(r"^.*?\((.*)\)\s*$", normalizar(nombre))
    return re.sub(r"^\d+-\s*", "", m.group(1)).strip().lower() if m else ""


def _cable_lado_microfono(crudos: List[DispositivoCrudo],
                          salida: Optional[DispositivoCrudo]) -> Optional[DispositivoCrudo]:
    """
    El lado micrófono del cable virtual (lo que se elige en Meet/Zoom/Teams).
    Si hay varios, el del mismo driver que la salida que usamos; si no, el
    que se llama 'CABLE Output'; si no, el primero.
    """
    mics = [c for c in crudos if c.es_microfono and es_cable_virtual(c.nombre)]
    if not mics:
        return None
    if salida is not None:
        mismo = [c for c in mics if _driver(c.nombre) == _driver(salida.nombre)]
        if len(mismo) == 1:
            return mismo[0]
        if mismo:
            mics = mismo
    preferidos = [c for c in mics if _coincide(c.nombre, PATRONES_CABLE_VIRTUAL_MICROFONO)]
    return (preferidos or mics)[0]


def _microfono_automatico(mics: List[DispositivoCrudo]) -> Eleccion:
    """Regla para Config.microfono = None."""
    pred = next((c for c in mics if c.pred_entrada), None)
    if pred is not None and not es_cable_virtual(pred.nombre) \
            and not es_virtual_de_terceros(pred.nombre):
        return Eleccion(pred)
    fisicos = [c for c in mics
               if not es_cable_virtual(c.nombre) and not es_virtual_de_terceros(c.nombre)]
    # Primero los que no son manos libres de Bluetooth (ver PATRONES_MANOS_LIBRES).
    buenos = [c for c in fisicos if not _parece_manos_libres(c)]
    elegido = (buenos or fisicos or [None])[0]
    if elegido is None:
        if pred is not None and es_virtual_de_terceros(pred.nombre):
            # Solo hay virtuales de terceros: mejor eso que nada.
            return Eleccion(pred, aviso=(
                f"No encontré un micrófono físico; uso '{nombre_corto(pred.nombre)}'."))
        return Eleccion(error=MENSAJE_SIN_MICROFONO)
    return Eleccion(elegido)


def elegir_microfono(crudos: List[DispositivoCrudo], pedido: Optional[str]) -> Eleccion:
    """
    Reglas:
      - Nunca el lado de grabación del cable virtual ('CABLE Output'): haría
        un bucle (la app escucharía su propia salida).
      - None: el predeterminado de Windows, salvo que sea un virtual de otra
        marca (NVIDIA Broadcast, Krisp) o el cable; ahí, el primer micrófono
        físico (dejando para el final los de Bluetooth manos libres).
      - Nombre guardado que ya no existe: regla de None + aviso.
      - Nombre elegido a mano que existe: se respeta.
    """
    crudos = depurar(crudos)
    mics = [c for c in crudos if c.es_microfono and not _es_cable_lado_microfono(c.nombre)]
    if pedido:
        if _es_cable_lado_microfono(pedido):
            e = _microfono_automatico(mics)
            if e.dispositivo is not None:
                e.aviso = ("El micrófono virtual no se puede usar como micrófono de "
                           f"entrada. Uso '{nombre_corto(e.dispositivo.nombre)}'.")
            return e
        encontrado = _buscar(mics, pedido, True)
        if encontrado is not None:
            return Eleccion(encontrado)
        e = _microfono_automatico(mics)
        if e.dispositivo is not None:
            e.aviso = (f"No encontré el micrófono '{nombre_corto(pedido)}' (¿está "
                       f"desconectado?). Uso '{nombre_corto(e.dispositivo.nombre)}'.")
        return e
    return _microfono_automatico(mics)


def elegir_salida(crudos: List[DispositivoCrudo], pedido: Optional[str]) -> Eleccion:
    """
    Reglas:
      - None: el cable virtual. Si no está, NO se arranca (error claro). Nunca
        se manda a parlantes o auriculares solo (se escucharía a sí mismo o
        haría acople).
      - Nombre elegido a mano que existe: se respeta (aunque sea un parlante).
      - Nombre guardado que ya no existe: regla de None + aviso.
    """
    crudos = depurar(crudos)
    cable = _cable_de_salida(crudos)
    if pedido:
        encontrado = _buscar(crudos, pedido, False)
        if encontrado is not None:
            return Eleccion(encontrado)
        if cable is None:
            return Eleccion(error=(f"No encontré la salida '{nombre_corto(pedido)}' y "
                                   "tampoco está instalado el micrófono virtual (VB-CABLE). "
                                   "Pedile a soporte que lo instale."))
        return Eleccion(cable, aviso=(f"No encontré la salida '{nombre_corto(pedido)}'. "
                                      "Uso el micrófono virtual."))
    if cable is None:
        return Eleccion(error=MENSAJE_FALTA_CABLE)
    return Eleccion(cable)
