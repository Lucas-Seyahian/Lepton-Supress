"""
Silenciar el "parlante de paso" mientras la limpieza de la llamada está prendida.

Por qué: Meet o Zoiper mandan la llamada a ese parlante. Si no estuviera
silenciado, se escucharía por los parlantes de la notebook ADEMÁS de en los
auriculares. Microsoft documenta que el loopback se toma ANTES del volumen y
del silencio del dispositivo, así que silenciarlo no le quita nada a lo que
capturamos (eso es justamente lo que la prueba tiene que confirmar).

Cómo: la API de Windows IAudioEndpointVolume (GetMute / SetMute). Es por
usuario y no pide permisos de administrador. Se llama con ctypes directo
(sin paquetes nuevos), igual que lepton_supress/audio/rendimiento.py.
Documentación: learn.microsoft.com, páginas de IMMDeviceEnumerator,
IMMDevice, IPropertyStore, PKEY_Device_FriendlyName e IAudioEndpointVolume.

`GuardiaSilencio` se ocupa de:
  - silenciar al prender, recordando cómo estaba;
  - revisar si alguien le sacó el silencio (para avisar);
  - dejarlo como estaba al apagar o salir;
  - si el programa se cerró de golpe sin restaurar, hacerlo la próxima vez
    que se abre (deja anotado en un archivo chico qué tiene que restaurar).
"""

from __future__ import annotations

import json
import os
import sys
import uuid
from typing import List, Optional, Protocol

from lepton_supress.audio.dispositivos import nombre_corto, normalizar


class ErrorVolumen(Exception):
    """No se pudo leer o cambiar el silencio (mensaje para la persona)."""


class ApiVolumen(Protocol):
    def leer_silencio(self, nombre: str) -> bool: ...
    def poner_silencio(self, nombre: str, silenciado: bool) -> None: ...


# ============================================================================
# Implementación real (Windows, ctypes)
# ============================================================================
CLSID_MMDEVICE_ENUMERATOR = "BCDE0395-E52F-467C-8E3D-C4579291692E"
IID_IMMDEVICE_ENUMERATOR = "A95664D2-9614-4F35-A746-DE8DB63617E6"
IID_IAUDIO_ENDPOINT_VOLUME = "5CDF2C82-841E-4546-9722-0CF74078229A"
PKEY_FRIENDLY_NAME = ("A45C254E-DF1C-4EFD-8020-67D146A850E0", 14)
# Propiedades para saber QUÉ es cada salida (solo lectura). Las claves son las de los
# encabezados de Windows (mmdeviceapi.h y devpkey.h; copiadas de los de Wine, que las repiten).
#   PKEY_AudioEndpoint_FormFactor: tipo de aparato (parlantes, auriculares, HDMI...).
#     learn.microsoft.com/windows/win32/coreaudio/pkey-audioendpoint-formfactor
#   PKEY_Device_ContainerId: "contenedor" (el aparato físico). Los aparatos que no se pueden
#     sacar heredan el contenedor de la PC; los externos (USB, Bluetooth, monitor) tienen el suyo.
#     learn.microsoft.com/windows/win32/coreaudio/device-properties y
#     learn.microsoft.com/windows-hardware/drivers/install/how-container-ids-are-generated-from-the-removable-device-capability
#   PKEY_Device_EnumeratorName: por qué "bus" lo encontró Windows (HDAUDIO, USB, ...). No está en
#     la lista de propiedades de audio de Microsoft, pero Windows la guarda: solo se usa para el informe.
#   PKEY_DeviceInterface_FriendlyName: nombre del adaptador ("Realtek(R) Audio"); solo informe.
PKEY_FORM_FACTOR = ("1DA5D803-D492-4EDD-8C23-E0C0FFEE7F0E", 0)
PKEY_CONTAINER_ID = ("8C7ED206-3F8A-4827-B3AB-AE9E1FAEFC6C", 2)
PKEY_ENUMERATOR_NAME = ("A45C254E-DF1C-4EFD-8020-67D146A850E0", 24)
PKEY_ADAPTADOR = ("026E516E-B814-414B-83CD-856D6FEF4822", 2)
E_RENDER = 0
DEVICE_STATE_ACTIVE = 0x1
CLSCTX_ALL = 0x17
STGM_READ = 0
VT_LPWSTR = 31
VT_UI4 = 19
VT_CLSID = 72
DEVPROP_TYPE_GUID = 0x0D
COINIT_APARTMENTTHREADED = 0x2
RPC_E_CHANGED_MODE = 0x80010106 - (1 << 32)

# Posición de cada método en la tabla de la interfaz (vtable).
# IUnknown: 0 QueryInterface, 1 AddRef, 2 Release.
_ENUM_ENUM_AUDIO_ENDPOINTS = 3
_COLECCION_GET_COUNT = 3
_COLECCION_ITEM = 4
_DISPOSITIVO_ACTIVATE = 3
_DISPOSITIVO_OPEN_PROPERTY_STORE = 4
_PROPIEDADES_GET_VALUE = 5
_VOLUMEN_SET_MUTE = 14
_VOLUMEN_GET_MUTE = 15


class ApiVolumenWindows:
    """Lee y cambia el silencio de una salida de Windows, buscándola por su nombre."""

    def __init__(self):
        from lepton_supress.llamada.simulado import prohibir_audio_real
        prohibir_audio_real("el control de volumen")
        if sys.platform != "win32":
            raise ErrorVolumen("Esto solo funciona en Windows.")
        import ctypes
        from ctypes import wintypes
        self._c = ctypes
        self._w = wintypes

        class GUID(ctypes.Structure):
            _fields_ = [("Data1", wintypes.DWORD), ("Data2", wintypes.WORD),
                        ("Data3", wintypes.WORD), ("Data4", ctypes.c_ubyte * 8)]

        class PROPERTYKEY(ctypes.Structure):
            _fields_ = [("fmtid", GUID), ("pid", wintypes.DWORD)]

        class PROPVARIANT(ctypes.Structure):
            # vt + 3 reservados + unión de 16 bytes (24 bytes en 64 bits)
            _fields_ = [("vt", ctypes.c_ushort), ("r1", ctypes.c_ushort),
                        ("r2", ctypes.c_ushort), ("r3", ctypes.c_ushort),
                        ("p", ctypes.c_void_p), ("p2", ctypes.c_void_p)]

        self._GUID, self._PROPERTYKEY, self._PROPVARIANT = GUID, PROPERTYKEY, PROPVARIANT
        ole32 = ctypes.WinDLL("ole32")
        ole32.CoInitializeEx.argtypes = [ctypes.c_void_p, wintypes.DWORD]
        ole32.CoInitializeEx.restype = ctypes.c_long
        ole32.CoUninitialize.argtypes = []
        ole32.CoUninitialize.restype = None
        ole32.CoCreateInstance.argtypes = [ctypes.c_void_p, ctypes.c_void_p, wintypes.DWORD,
                                           ctypes.c_void_p, ctypes.c_void_p]
        ole32.CoCreateInstance.restype = ctypes.HRESULT
        ole32.PropVariantClear.argtypes = [ctypes.c_void_p]
        ole32.PropVariantClear.restype = ctypes.HRESULT
        self._ole32 = ole32

    # ---------------------------------------------------------------- COM a mano
    def _guid(self, texto: str):
        return self._GUID.from_buffer_copy(uuid.UUID(texto).bytes_le)

    def _llamar(self, obj, indice: int, *args_tipos_y_valores):
        """Llama al método `indice` de la interfaz `obj` (c_void_p). Tira OSError si falla."""
        c = self._c
        tipos = [t for t, _ in args_tipos_y_valores]
        valores = [v for _, v in args_tipos_y_valores]
        tabla = c.cast(obj, c.POINTER(c.POINTER(c.c_void_p)))[0]
        prototipo = c.WINFUNCTYPE(c.HRESULT, c.c_void_p, *tipos)
        return prototipo(tabla[indice])(obj, *valores)

    def _soltar(self, obj) -> None:
        c = self._c
        if obj:
            tabla = c.cast(obj, c.POINTER(c.POINTER(c.c_void_p)))[0]
            c.WINFUNCTYPE(c.c_ulong, c.c_void_p)(tabla[2])(obj)

    def _con_com(self, funcion):
        hr = self._ole32.CoInitializeEx(None, COINIT_APARTMENTTHREADED)
        hay_que_cerrar = hr in (0, 1)        # S_OK / S_FALSE
        if not hay_que_cerrar and hr != RPC_E_CHANGED_MODE:
            raise ErrorVolumen(f"Windows no dejó usar el control de volumen (código {hr}).")
        try:
            return funcion()
        finally:
            if hay_que_cerrar:
                self._ole32.CoUninitialize()

    def _salidas(self):
        """[(nombre, IMMDevice)] de las salidas activas. Quien llama suelta cada IMMDevice."""
        c, w = self._c, self._w
        enum = c.c_void_p()
        self._ole32.CoCreateInstance(c.byref(self._guid(CLSID_MMDEVICE_ENUMERATOR)), None,
                                     CLSCTX_ALL, c.byref(self._guid(IID_IMMDEVICE_ENUMERATOR)),
                                     c.byref(enum))
        coleccion = c.c_void_p()
        resultado = []
        try:
            self._llamar(enum, _ENUM_ENUM_AUDIO_ENDPOINTS, (c.c_int, E_RENDER),
                         (w.DWORD, DEVICE_STATE_ACTIVE), (c.c_void_p, c.byref(coleccion)))
            cantidad = c.c_uint()
            self._llamar(coleccion, _COLECCION_GET_COUNT, (c.c_void_p, c.byref(cantidad)))
            for i in range(cantidad.value):
                disp = c.c_void_p()
                self._llamar(coleccion, _COLECCION_ITEM, (c.c_uint, i), (c.c_void_p, c.byref(disp)))
                try:
                    nombre = self._nombre(disp)
                except OSError:
                    self._soltar(disp)
                    continue
                resultado.append((nombre, disp))
        except Exception:
            for _n, d in resultado:
                self._soltar(d)
            raise
        finally:
            self._soltar(coleccion)
            self._soltar(enum)
        return resultado

    def _valor(self, props, clave):
        """Lee una propiedad: texto, número (UI4) o GUID (como texto). None si no está."""
        c = self._c
        k = self._PROPERTYKEY(self._guid(clave[0]), clave[1])
        valor = self._PROPVARIANT()
        self._llamar(props, _PROPIEDADES_GET_VALUE, (c.c_void_p, c.byref(k)),
                     (c.c_void_p, c.byref(valor)))
        try:
            if valor.vt == VT_LPWSTR and valor.p:
                return c.wstring_at(valor.p)
            if valor.vt == VT_UI4:
                return int((valor.p or 0) & 0xFFFFFFFF)
            if valor.vt == VT_CLSID and valor.p:
                return str(uuid.UUID(bytes_le=c.string_at(valor.p, 16)))
            return None
        finally:
            self._ole32.PropVariantClear(c.byref(valor))

    def _con_propiedades(self, disp, funcion):
        c = self._c
        props = c.c_void_p()
        self._llamar(disp, _DISPOSITIVO_OPEN_PROPERTY_STORE, (self._w.DWORD, STGM_READ),
                     (c.c_void_p, c.byref(props)))
        try:
            return funcion(props)
        finally:
            self._soltar(props)

    def _nombre(self, disp) -> str:
        return self._con_propiedades(disp, lambda p: self._valor(p, PKEY_FRIENDLY_NAME) or "")

    def contenedor_pc(self) -> Optional[str]:
        """Contenedor de la PC misma (el del nodo raíz de dispositivos). Solo lectura."""
        c, w = self._c, self._w
        try:
            cfg = c.WinDLL("cfgmgr32")
            nodo = w.DWORD()
            if cfg.CM_Locate_DevNodeW(c.byref(nodo), None, 0) != 0:      # NULL = raíz
                return None
            clave = self._PROPERTYKEY(self._guid(PKEY_CONTAINER_ID[0]), PKEY_CONTAINER_ID[1])
            tipo, buf, largo = w.ULONG(), (c.c_ubyte * 16)(), w.ULONG(16)
            if cfg.CM_Get_DevNode_PropertyW(nodo, c.byref(clave), c.byref(tipo), buf,
                                            c.byref(largo), 0) != 0:
                return None
            if tipo.value != DEVPROP_TYPE_GUID:
                return None
            return str(uuid.UUID(bytes_le=bytes(buf)))
        except Exception:  # noqa: BLE001
            return None

    def propiedades(self) -> dict:
        """
        {nombre: {"forma": int|None, "interna": bool|None, "bus": str|None,
                  "adaptador": str|None}} de las salidas activas. Solo lectura.
        "interna" sale de comparar el contenedor de la salida con el de la PC.
        """
        pc = self.contenedor_pc()

        def leer(props):
            contenedor = self._valor(props, PKEY_CONTAINER_ID)
            return {"forma": self._valor(props, PKEY_FORM_FACTOR),
                    "interna": (None if pc is None or contenedor is None
                                else contenedor.lower() == pc.lower()),
                    "bus": self._valor(props, PKEY_ENUMERATOR_NAME),
                    "adaptador": self._valor(props, PKEY_ADAPTADOR)}

        def trabajo():
            salidas = self._salidas()
            try:
                resultado = {}
                for n, d in salidas:
                    try:
                        resultado[n] = self._con_propiedades(d, leer)
                    except OSError:
                        resultado[n] = {"forma": None, "interna": None, "bus": None,
                                        "adaptador": None}
                return resultado
            finally:
                for _n, d in salidas:
                    self._soltar(d)
        return self._con_com(trabajo)

    def _con_volumen(self, nombre: str, funcion):
        def trabajo():
            salidas = self._salidas()
            try:
                buscado = normalizar(nombre).lower()
                iguales = [d for n, d in salidas if normalizar(n).lower() == buscado]
                if not iguales:
                    raise ErrorVolumen(f"No encontré «{nombre_corto(nombre)}» en Windows.")
                if len(iguales) > 1:
                    raise ErrorVolumen(f"Hay dos salidas que se llaman «{nombre_corto(nombre)}»: "
                                       "no sé cuál silenciar.")
                c = self._c
                vol = c.c_void_p()
                self._llamar(iguales[0], _DISPOSITIVO_ACTIVATE,
                             (c.c_void_p, c.byref(self._guid(IID_IAUDIO_ENDPOINT_VOLUME))),
                             (self._w.DWORD, CLSCTX_ALL), (c.c_void_p, None),
                             (c.c_void_p, c.byref(vol)))
                try:
                    return funcion(vol)
                finally:
                    self._soltar(vol)
            finally:
                for _n, d in salidas:
                    self._soltar(d)
        try:
            return self._con_com(trabajo)
        except ErrorVolumen:
            raise
        except OSError as e:
            raise ErrorVolumen(f"Windows no dejó usar el control de volumen ({e}).") from e

    # ---------------------------------------------------------------- API pública
    def nombres(self) -> List[str]:
        """Nombres de las salidas activas (solo lectura)."""
        def trabajo():
            salidas = self._salidas()
            try:
                return [n for n, _d in salidas]
            finally:
                for _n, d in salidas:
                    self._soltar(d)
        return self._con_com(trabajo)

    def leer_silencio(self, nombre: str) -> bool:
        c, w = self._c, self._w

        def leer(vol):
            valor = w.BOOL()
            self._llamar(vol, _VOLUMEN_GET_MUTE, (c.c_void_p, c.byref(valor)))
            return bool(valor.value)
        return self._con_volumen(nombre, leer)

    def poner_silencio(self, nombre: str, silenciado: bool) -> None:
        c, w = self._c, self._w

        def poner(vol):
            self._llamar(vol, _VOLUMEN_SET_MUTE, (w.BOOL, 1 if silenciado else 0),
                         (c.c_void_p, None))
        self._con_volumen(nombre, poner)


# ============================================================================
# Guardia: silenciar, vigilar y restaurar
# ============================================================================
ARCHIVO_MARCA = "silencio_pendiente.json"


def ruta_marca_por_defecto() -> str:
    from lepton_supress.llamada.informe import carpeta_llamada
    return os.path.join(carpeta_llamada(), ARCHIVO_MARCA)


def ruta_marca_vieja() -> str:
    """Donde la dejaba la versión de prueba (antes de 1.2.0): se revisa también."""
    from lepton_supress.llamada.informe import carpeta_prueba_vieja
    return os.path.join(carpeta_prueba_vieja(), ARCHIVO_MARCA)


class GuardiaSilencio:
    def __init__(self, api: ApiVolumen, ruta_marca: Optional[str] = None,
                 rutas_viejas: Optional[List[str]] = None):
        self.api = api
        self.ruta_marca = ruta_marca or ruta_marca_por_defecto()
        # Marcas que pudo dejar la versión de prueba (solo se leen al abrir).
        self.rutas_viejas = list(rutas_viejas) if rutas_viejas is not None else (
            [] if ruta_marca else [ruta_marca_vieja()])
        self.nombre: Optional[str] = None          # dispositivo que tenemos a cargo
        self.estaba_silenciado: Optional[bool] = None
        # Otros aparatos que quedaron silenciados por nosotros y todavía no se pudieron
        # devolver (por ejemplo, el parlante desapareció de Windows): siguen en la marca.
        self._otros: List[dict] = []
        self.ultimo_error: Optional[str] = None

    @property
    def activa(self) -> bool:
        return self.nombre is not None

    # ---------------------------------------------------------------- marca en disco
    def _escribir_marca(self) -> None:
        datos = {"nombre": self.nombre, "estaba_silenciado": self.estaba_silenciado}
        if self._otros:
            datos["otros"] = list(self._otros)
        _escribir(self.ruta_marca, datos)

    def _borrar_marca(self) -> None:
        if self._otros:
            # Quedan otros aparatos por devolver: la marca sigue, solo con ellos.
            _escribir(self.ruta_marca, {"nombre": None, "estaba_silenciado": None,
                                        "otros": list(self._otros)})
            return
        try:
            os.remove(self.ruta_marca)
        except FileNotFoundError:
            pass

    # ---------------------------------------------------------------- acciones
    def silenciar(self, nombre: str) -> None:
        """Silencia `nombre` recordando cómo estaba. Tira ErrorVolumen si no pudo.

        Si en disco quedó una marca pendiente (por ejemplo: el parlante desapareció de
        Windows con la función prendida y no se le pudo devolver el sonido), se usa:
          - del MISMO aparato: su "cómo estaba" es el verdadero (ahora está silenciado
            porque lo silenció Lepton Supress, no la persona);
          - de OTRO aparato: primero se le devuelve el sonido; si no se puede, se sigue
            anotando para devolvérselo más adelante.
        """
        if self.activa:
            if normalizar(self.nombre).lower() == normalizar(nombre).lower():
                return
            self.restaurar()
        original: Optional[bool] = None
        otros: List[dict] = []
        for p in _leer_pendientes(self.ruta_marca):
            if normalizar(p["nombre"]).lower() == normalizar(nombre).lower():
                if original is None:
                    original = p["estaba_silenciado"]
                continue
            if p["estaba_silenciado"] is not False:
                # Ya estaba silenciado por la persona (o no se sabe): no hay nada que
                # devolverle y no se guarda (igual que _restaurar_marca).
                continue
            try:
                self.api.poner_silencio(p["nombre"], False)
            except Exception as e:  # noqa: BLE001 - se vuelve a intentar más adelante
                self.ultimo_error = str(e)
                otros.append(p)
        self._otros = otros
        if original is None:
            try:
                original = self.api.leer_silencio(nombre)
            except Exception:
                # No se toca este aparato; la marca queda solo con lo que falta devolver.
                self._borrar_marca()
                raise
        self.nombre, self.estaba_silenciado = nombre, original
        self._escribir_marca()          # antes de tocar nada: si se corta, se sabe qué restaurar
        if not original:
            try:
                self.api.poner_silencio(nombre, True)
                if not self.api.leer_silencio(nombre):
                    raise ErrorVolumen(f"Windows no dejó silenciar «{nombre_corto(nombre)}».")
            except Exception:
                self.restaurar()
                raise

    def sigue_silenciado(self) -> Optional[bool]:
        """True/False mientras está a cargo; None si no está a cargo o no se pudo leer."""
        if not self.activa:
            return None
        try:
            return self.api.leer_silencio(self.nombre)
        except Exception as e:  # noqa: BLE001
            self.ultimo_error = str(e)
            return None

    def volver_a_silenciar(self) -> None:
        if self.activa:
            self.api.poner_silencio(self.nombre, True)

    def restaurar(self) -> Optional[str]:
        """Deja el dispositivo como estaba. Devuelve un mensaje si no pudo (y deja la marca)."""
        if not self.activa:
            return None
        nombre, original = self.nombre, self.estaba_silenciado
        try:
            if original is False:
                self.api.poner_silencio(nombre, False)
        except Exception as e:  # noqa: BLE001
            self.ultimo_error = str(e)
            self.nombre = self.estaba_silenciado = None
            return (f"No pude sacarle el silencio a «{nombre_corto(nombre)}». Si querés volver a "
                    "escuchar por esos parlantes, sacale el silencio desde el ícono de volumen "
                    "de Windows.")
        self.nombre = self.estaba_silenciado = None
        self._borrar_marca()
        return None

    def restaurar_pendiente(self) -> Optional[str]:
        """
        Si una vez anterior Lepton Supress se cerró sin restaurar, lo hace ahora.
        Devuelve un texto para mostrar (lo que hizo o lo que no pudo), o None.
        """
        mensajes = [m for m in (self._restaurar_marca(r) for r in [self.ruta_marca] + self.rutas_viejas)
                    if m]
        return " ".join(mensajes) or None

    def _restaurar_marca(self, ruta: str) -> Optional[str]:
        if not os.path.exists(ruta):
            return None
        pendientes = _leer_pendientes(ruta)
        mensajes, quedan = [], []
        for p in pendientes:
            nombre = p["nombre"]
            if p["estaba_silenciado"] is not False:
                continue                # no había nada que devolver
            try:
                self.api.poner_silencio(nombre, False)
            except Exception:  # noqa: BLE001
                quedan.append(p)
                mensajes.append(
                    f"La vez anterior no se pudo devolver el sonido a «{nombre_corto(nombre)}». "
                    "Si querés usar esos parlantes, sacale el silencio desde el ícono de "
                    "volumen de Windows.")
                continue
            mensajes.append(f"La vez anterior Lepton Supress se cerró sin avisar: le devolví el "
                            f"sonido a «{nombre_corto(nombre)}».")
        if not quedan:
            _borrar(ruta)
        elif len(quedan) != len(pendientes):
            primero = quedan[0]
            datos = {"nombre": primero["nombre"], "estaba_silenciado": primero["estaba_silenciado"]}
            if quedan[1:]:
                datos["otros"] = quedan[1:]
            try:
                _escribir(ruta, datos)
            except OSError:
                pass
        return " ".join(mensajes) or None


def _leer_pendientes(ruta: str) -> List[dict]:
    """Aparatos anotados en la marca: [{"nombre", "estaba_silenciado"}]. [] si no hay o está rota.

    Formato: {"nombre", "estaba_silenciado"} (el aparato a cargo) y, si quedaron otros sin
    poder devolver, "otros": [{"nombre", "estaba_silenciado"}, ...]. La marca rota se borra.
    """
    try:
        with open(ruta, encoding="utf-8") as f:
            datos = json.load(f)
    except FileNotFoundError:
        return []
    except (OSError, ValueError):
        _borrar(ruta)
        return []
    if not isinstance(datos, dict):
        _borrar(ruta)
        return []
    otros = datos.get("otros")
    entradas = [datos] + ([o for o in otros if isinstance(o, dict)] if isinstance(otros, list) else [])
    resultado = []
    for d in entradas:
        nombre, original = d.get("nombre"), d.get("estaba_silenciado")
        if isinstance(nombre, str) and nombre.strip() and isinstance(original, bool):
            resultado.append({"nombre": nombre, "estaba_silenciado": original})
    return resultado


def _escribir(ruta: str, datos: dict) -> None:
    os.makedirs(os.path.dirname(ruta), exist_ok=True)
    temporal = ruta + ".tmp"
    with open(temporal, "w", encoding="utf-8") as f:
        json.dump(datos, f, ensure_ascii=False)
    os.replace(temporal, ruta)


def _borrar(ruta: str) -> None:
    try:
        os.remove(ruta)
    except OSError:
        pass
