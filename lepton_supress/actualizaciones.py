"""
Actualizaciones de Lepton Supress (la parte que no es ventana).

De dónde sale la información
----------------------------
Del archivo `actualizacion.json` de la raíz del repositorio público, que se lee
de URL_INFORMACION (dirección fija). Formato (lo arma empaquetado\\publicar.py;
ver también el README):

    {
      "formato": 1,
      "versiones": [
        {
          "version": "1.1.0",
          "fecha": "2026-12-14",
          "novedades": ["Frase simple.", "Otra frase simple."],
          "url": "https://github.com/Lucas-Seyahian/Lepton-Supress/releases/download/v1.1.0/LeptonSupress-Actualizacion-1.1.0.exe",
          "tamano": 234567890,
          "sha256": "64 letras y números (0-9, a-f)"
        }
      ]
    }

Se lee con validación estricta: si algo no tiene la forma esperada, el archivo
entero se descarta (= "no hay actualización"). Las claves que no se conocen se
ignoran (así una versión futura del archivo puede agregar datos sin dejar a las
versiones viejas de la app sin avisos).

Reglas de seguridad
-------------------
- Solo HTTPS. La dirección del JSON está fija acá. La `url` del instalador se
  acepta solo si es  PREFIJO_DESCARGA + "v<versión>/<nombre>.exe"  (las
  redirecciones de GitHub a sus servidores de descarga se siguen, siempre por
  HTTPS; la garantía es el SHA-256).
- Nunca se ejecuta un archivo cuyo tamaño o SHA-256 no coincidan (se borra).
- Tope de tamaño: TAMANO_MAXIMO. Solo se ofrece una versión ESTRICTAMENTE mayor
  que la instalada (nunca se vuelve atrás).
- El pedido es una lectura común, con un User-Agent genérico
  ("LeptonSupress/N.N.N"). No se manda ningún dato del usuario ni de la PC.

Pruebas
-------
Las pruebas automáticas le pasan a `Actualizador` otra dirección y otra función
de red (parámetros). Para probar la app INSTALADA de prueba (empaquetado\\
probar_instalador_exe.py) existe UNA sola variable de entorno,
VARIABLE_PRUEBAS, que se acepta únicamente si:
  - también está la variable de pruebas del registro
    (LEPTON_SUPRESS_REGISTRO_PRUEBAS, con su subclave de pruebas válida), y
  - la dirección es exactamente "http://127.0.0.1:<puerto>/" (esta PC).
Si no se cumple, se ignora y se usa la dirección real. En producción no hay
ninguna otra forma de cambiar adónde se busca la actualización.
"""

from __future__ import annotations

import datetime
import hashlib
import json
import os
import re
import shutil
import subprocess
import tempfile
import threading
from dataclasses import dataclass
from typing import Callable, List, Optional, Tuple

from lepton_supress.version import __version__

URL_INFORMACION = ("https://raw.githubusercontent.com/Lucas-Seyahian/Lepton-Supress/"
                   "main/actualizacion.json")
PREFIJO_DESCARGA = "https://github.com/Lucas-Seyahian/Lepton-Supress/releases/download/"

FORMATO = 1
USER_AGENT = f"LeptonSupress/{__version__}"

TAMANO_MAXIMO = 600 * 1024 * 1024      # el instalador de actualización pesa unos 220 MB
TAMANO_MINIMO = 1024 * 1024
LIMITE_JSON = 256 * 1024               # el actualizacion.json no puede pesar más que esto
MAXIMO_VERSIONES = 500
MAXIMO_NOVEDADES = 30
LARGO_MAXIMO_NOVEDAD = 300

# Tiempos límite de la red (segundos): (para conectarse, para cada lectura).
TIEMPO_REVISAR = (8.0, 15.0)
TIEMPO_DESCARGAR = (15.0, 60.0)
MAXIMO_REDIRECCIONES = 5

# Prefijo de las carpetas temporales donde se baja el instalador.
PREFIJO_CARPETA = "LeptonSupress-actualizacion-"

# Solo para probar la app instalada de prueba (ver arriba).
VARIABLE_PRUEBAS = "LEPTON_SUPRESS_ACTUALIZACION_PRUEBAS"
_BASE_PRUEBAS = re.compile(r"^http://127\.0\.0\.1:(\d{1,5})/$")

# Resultados de una revisión.
NUEVA = "nueva"
AL_DIA = "al_dia"
ERROR = "error"

# Mensajes de la descarga (para la persona; sin jerga).
DESCARGA_DANADA = "La descarga llegó incompleta o dañada. Probá de nuevo más tarde."
DESCARGA_SIN_RED = "No pude bajar la actualización. Fijate si hay internet y probá de nuevo."
DESCARGA_CANCELADA = "Se canceló la descarga."
DESCARGA_SIN_LUGAR = ("No pude guardar la actualización en esta computadora. "
                      "Fijate si queda espacio libre en el disco y probá de nuevo.")
NO_SE_PUDO_ABRIR = "No pude abrir el instalador de la actualización. Probá de nuevo más tarde."


class FormatoInvalido(Exception):
    """El actualizacion.json no tiene la forma esperada."""


class ErrorDescarga(Exception):
    """La descarga no sirvió. `mensaje` es para mostrarle a la persona."""

    def __init__(self, mensaje: str, detalle: str = ""):
        super().__init__(detalle or mensaje)
        self.mensaje = mensaje


# ----------------------------------------------------------------------------
# Versiones
# ----------------------------------------------------------------------------
def version_tupla(texto) -> Optional[Tuple[int, int, int]]:
    """'1.2.3' -> (1, 2, 3). None si no es exactamente N.N.N (cada uno de 0 a 65535)."""
    if not isinstance(texto, str) or not re.fullmatch(r"\d{1,5}\.\d{1,5}\.\d{1,5}", texto):
        return None
    partes = tuple(int(p) for p in texto.split("."))
    if any(p > 65535 for p in partes):
        return None
    return partes  # type: ignore[return-value]


@dataclass(frozen=True)
class VersionPublicada:
    version: str
    fecha: str
    novedades: Tuple[str, ...]
    url: str
    tamano: int
    sha256: str          # en minúsculas

    @property
    def tupla(self) -> Tuple[int, int, int]:
        return version_tupla(self.version)  # type: ignore[return-value]

    @property
    def nombre_archivo(self) -> str:
        return self.url.rsplit("/", 1)[-1]


@dataclass(frozen=True)
class Nueva:
    """Lo que se le ofrece a la persona: la versión más nueva y qué trae."""
    publicada: VersionPublicada
    # (versión, frases) de todas las versiones más nuevas que la instalada,
    # la más nueva primero.
    novedades: Tuple[Tuple[str, Tuple[str, ...]], ...]

    @property
    def version(self) -> str:
        return self.publicada.version


@dataclass
class Resultado:
    estado: str                         # NUEVA, AL_DIA o ERROR
    nueva: Optional[Nueva] = None
    detalle: str = ""                   # para el registro (nunca se muestra tal cual)


# ----------------------------------------------------------------------------
# Lectura estricta del actualizacion.json
# ----------------------------------------------------------------------------
def _sin_duplicados(pares):
    datos = {}
    for k, v in pares:
        if k in datos:
            raise FormatoInvalido(f"clave repetida: {k}")
        datos[k] = v
    return datos


def _rechazar_constante(nombre):
    raise FormatoInvalido(f"valor no permitido: {nombre}")


def _texto_simple(valor, largo_maximo: int) -> bool:
    return (isinstance(valor, str) and valor.strip() == valor and 0 < len(valor) <= largo_maximo
            and not any(ord(c) < 32 or 0x7F <= ord(c) < 0xA0 for c in valor))


def patron_url(prefijo: str, version: str) -> "re.Pattern":
    return re.compile("^" + re.escape(prefijo + "v" + version + "/") + r"[A-Za-z0-9][A-Za-z0-9._-]{0,99}\.exe$")


def leer_informacion(datos: bytes, prefijo: str = PREFIJO_DESCARGA) -> List[VersionPublicada]:
    """Lee y valida el actualizacion.json. Cualquier cosa rara: FormatoInvalido."""
    if not isinstance(datos, (bytes, bytearray)) or len(datos) > LIMITE_JSON:
        raise FormatoInvalido("vacío o demasiado grande")
    try:
        texto = bytes(datos).decode("utf-8")
    except UnicodeDecodeError as exc:
        raise FormatoInvalido("no es UTF-8") from exc
    if texto.startswith("﻿"):
        texto = texto[1:]
    try:
        raiz = json.loads(texto, object_pairs_hook=_sin_duplicados,
                          parse_constant=_rechazar_constante)
    except FormatoInvalido:
        raise
    except ValueError as exc:
        raise FormatoInvalido(f"JSON roto: {exc}") from exc
    if not isinstance(raiz, dict):
        raise FormatoInvalido("no es un objeto")
    formato = raiz.get("formato")
    if type(formato) is not int or formato != FORMATO:
        raise FormatoInvalido(f"formato desconocido: {formato!r}")
    lista = raiz.get("versiones")
    if not isinstance(lista, list) or not lista or len(lista) > MAXIMO_VERSIONES:
        raise FormatoInvalido("falta la lista de versiones")
    vistas = set()
    resultado = []
    for item in lista:
        v = _leer_version(item, prefijo)
        if v.version in vistas:
            raise FormatoInvalido(f"versión repetida: {v.version}")
        vistas.add(v.version)
        resultado.append(v)
    resultado.sort(key=lambda v: v.tupla, reverse=True)
    return resultado


def _leer_version(item, prefijo: str) -> VersionPublicada:
    if not isinstance(item, dict):
        raise FormatoInvalido("una versión no es un objeto")
    faltan = [k for k in ("version", "fecha", "novedades", "url", "tamano", "sha256") if k not in item]
    if faltan:
        raise FormatoInvalido(f"faltan datos: {faltan}")
    version = item["version"]
    if version_tupla(version) is None:
        raise FormatoInvalido(f"versión inválida: {version!r}")
    fecha = item["fecha"]
    if not isinstance(fecha, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", fecha):
        raise FormatoInvalido(f"fecha inválida: {fecha!r}")
    try:
        datetime.date.fromisoformat(fecha)
    except ValueError as exc:
        raise FormatoInvalido(f"fecha inválida: {fecha!r}") from exc
    novedades = item["novedades"]
    if (not isinstance(novedades, list) or not novedades or len(novedades) > MAXIMO_NOVEDADES
            or not all(_texto_simple(n, LARGO_MAXIMO_NOVEDAD) for n in novedades)):
        raise FormatoInvalido(f"novedades inválidas en {version}")
    url = item["url"]
    if not isinstance(url, str) or not patron_url(prefijo, version).match(url):
        raise FormatoInvalido(f"dirección no permitida: {url!r}")
    tamano = item["tamano"]
    if type(tamano) is not int or not (TAMANO_MINIMO <= tamano <= TAMANO_MAXIMO):
        raise FormatoInvalido(f"tamaño inválido: {tamano!r}")
    sha = item["sha256"]
    if not isinstance(sha, str) or not re.fullmatch(r"[0-9a-fA-F]{64}", sha):
        raise FormatoInvalido("sha256 inválido")
    return VersionPublicada(version=version, fecha=fecha, novedades=tuple(novedades),
                            url=url, tamano=tamano, sha256=sha.lower())


def buscar_nueva(versiones: List[VersionPublicada], instalada: str) -> Optional[Nueva]:
    """La versión más nueva, solo si es ESTRICTAMENTE mayor que la instalada, con
    las novedades de todas las que son más nuevas que la instalada (la más nueva primero)."""
    actual = version_tupla(instalada)
    if actual is None:
        return None
    mayores = sorted((v for v in versiones if v.tupla > actual), key=lambda v: v.tupla, reverse=True)
    if not mayores:
        return None
    return Nueva(publicada=mayores[0],
                 novedades=tuple((v.version, v.novedades) for v in mayores))


# ----------------------------------------------------------------------------
# Red
# ----------------------------------------------------------------------------
def _sesion(confiar_en_entorno: bool = True):
    import requests
    s = requests.Session()
    s.trust_env = confiar_en_entorno     # proxy de Windows (en pruebas locales: no)
    s.headers.clear()
    s.headers.update({"User-Agent": USER_AGENT, "Accept": "*/*", "Accept-Encoding": "identity"})
    return s


def _es_local(url: str) -> bool:
    return url.startswith("http://127.0.0.1:")


def pedir(url: str, limite: int = LIMITE_JSON, tiempo=TIEMPO_REVISAR, permitir_local: bool = False) -> bytes:
    """GET simple de `url` (sin cookies ni datos). Devuelve el cuerpo, o lanza OSError
    (sin internet, respuesta que no es 200, demasiado grande o dirección no permitida)."""
    if not (url.startswith("https://") or (permitir_local and _es_local(url))):
        raise OSError(f"dirección no permitida: {url}")
    import requests
    try:
        with _sesion(not _es_local(url)) as s:
            r = s.get(url, timeout=tiempo, stream=True, allow_redirects=False)
            with r:
                if r.status_code != 200:
                    raise OSError(f"respuesta {r.status_code}")
                cuerpo = bytearray()
                for bloque in r.iter_content(16384):
                    cuerpo += bloque
                    if len(cuerpo) > limite:
                        raise OSError("respuesta demasiado grande")
                return bytes(cuerpo)
    except requests.RequestException as exc:
        raise OSError(str(exc)) from exc


# ----------------------------------------------------------------------------
# Revisar
# ----------------------------------------------------------------------------
def revisar(instalada: str = __version__, url: str = URL_INFORMACION,
            prefijo: str = PREFIJO_DESCARGA, obtener: Optional[Callable[[str], bytes]] = None) -> Resultado:
    """¿Hay una versión más nueva? Nunca lanza excepciones (todo lo raro es ERROR)."""
    try:
        datos = (obtener or pedir)(url)
    except Exception as exc:          # sin internet, 404, tiempo agotado...
        return Resultado(ERROR, detalle=f"no se pudo leer: {exc}")
    try:
        versiones = leer_informacion(datos, prefijo)
    except FormatoInvalido as exc:
        return Resultado(ERROR, detalle=f"archivo inválido: {exc}")
    nueva = buscar_nueva(versiones, instalada)
    return Resultado(NUEVA, nueva) if nueva else Resultado(AL_DIA)


# ----------------------------------------------------------------------------
# Bajar y verificar
# ----------------------------------------------------------------------------
def sha256_de(ruta: str) -> str:
    h = hashlib.sha256()
    with open(ruta, "rb") as f:
        for bloque in iter(lambda: f.read(1 << 20), b""):
            h.update(bloque)
    return h.hexdigest()


def verificar(ruta: str, publicada: VersionPublicada) -> bool:
    """¿El archivo tiene exactamente el tamaño y el SHA-256 publicados?"""
    try:
        return (os.path.getsize(ruta) == publicada.tamano
                and sha256_de(ruta) == publicada.sha256)
    except OSError:
        return False


def _abrir_respuesta(sesion, url: str, prefijo: str, tiempo):
    """Sigue las redirecciones a mano: todas tienen que ser HTTPS (o, en pruebas, a esta PC)."""
    from urllib.parse import urljoin
    local = _es_local(prefijo)
    for _ in range(MAXIMO_REDIRECCIONES + 1):
        if not (url.startswith("https://") or (local and _es_local(url))):
            raise ErrorDescarga(DESCARGA_SIN_RED, f"dirección no permitida: {url}")
        r = sesion.get(url, timeout=tiempo, stream=True, allow_redirects=False)
        if r.status_code in (301, 302, 303, 307, 308) and r.headers.get("Location"):
            url = urljoin(url, r.headers["Location"])
            r.close()
            continue
        return r
    raise ErrorDescarga(DESCARGA_SIN_RED, "demasiadas redirecciones")


def descargar(publicada: VersionPublicada, prefijo: str = PREFIJO_DESCARGA,
              al_progreso: Optional[Callable[[int, int], None]] = None,
              cancelado: Optional[threading.Event] = None,
              carpeta_base: Optional[str] = None, tiempo=TIEMPO_DESCARGAR) -> str:
    """Baja el instalador a una carpeta temporal nueva del usuario y lo verifica.

    Devuelve la ruta del archivo verificado. Si algo sale mal, borra lo bajado y
    lanza ErrorDescarga (con el mensaje para la persona).
    """
    if not patron_url(prefijo, publicada.version).match(publicada.url):
        raise ErrorDescarga(DESCARGA_DANADA, "dirección no permitida")
    cancelado = cancelado or threading.Event()
    try:
        carpeta = tempfile.mkdtemp(prefix=PREFIJO_CARPETA, dir=carpeta_base)
    except OSError as exc:
        raise ErrorDescarga(DESCARGA_SIN_LUGAR, str(exc)) from exc
    ruta = os.path.join(carpeta, publicada.nombre_archivo)
    import requests
    bajado = 0
    try:
        with _sesion(not _es_local(publicada.url)) as s:
            r = _abrir_respuesta(s, publicada.url, prefijo, tiempo)
            with r:
                if r.status_code != 200:
                    raise ErrorDescarga(DESCARGA_SIN_RED, f"respuesta {r.status_code}")
                largo = r.headers.get("Content-Length")
                if largo is not None and largo.strip().isdigit() and int(largo) != publicada.tamano:
                    raise ErrorDescarga(DESCARGA_DANADA, f"tamaño anunciado {largo}")
                h = hashlib.sha256()
                if al_progreso:
                    al_progreso(0, publicada.tamano)
                with open(ruta, "wb") as f:
                    for bloque in r.iter_content(1 << 16):
                        if cancelado.is_set():
                            raise ErrorDescarga(DESCARGA_CANCELADA, "cancelada")
                        if not bloque:
                            continue
                        bajado += len(bloque)
                        if bajado > publicada.tamano:
                            raise ErrorDescarga(DESCARGA_DANADA, "más grande que lo publicado")
                        f.write(bloque)
                        h.update(bloque)
                        if al_progreso:
                            al_progreso(bajado, publicada.tamano)
        if cancelado.is_set():
            raise ErrorDescarga(DESCARGA_CANCELADA, "cancelada")
        if bajado != publicada.tamano or h.hexdigest() != publicada.sha256:
            raise ErrorDescarga(DESCARGA_DANADA, f"bajado {bajado} bytes, sha {h.hexdigest()}")
        # Se vuelve a leer del disco: lo que se va a ejecutar es lo que quedó guardado.
        if not verificar(ruta, publicada):
            raise ErrorDescarga(DESCARGA_DANADA, "no coincide al releerlo del disco")
        return ruta
    except ErrorDescarga:
        borrar_carpeta(carpeta)
        raise
    except requests.RequestException as exc:
        borrar_carpeta(carpeta)
        # Si se cortó a mitad de camino, llegó incompleta; si no llegó nada, no hay red.
        raise ErrorDescarga(DESCARGA_DANADA if bajado else DESCARGA_SIN_RED, str(exc)) from exc
    except OSError as exc:
        borrar_carpeta(carpeta)
        raise ErrorDescarga(DESCARGA_SIN_LUGAR, str(exc)) from exc
    except Exception as exc:
        borrar_carpeta(carpeta)
        raise ErrorDescarga(DESCARGA_SIN_RED, repr(exc)) from exc


def borrar_carpeta(carpeta: str) -> None:
    shutil.rmtree(carpeta, ignore_errors=True)


def limpiar_descargas_viejas(carpeta_base: Optional[str] = None) -> None:
    """Borra las carpetas de descargas anteriores (si el instalador sigue abierto,
    Windows no deja borrar su archivo y esa carpeta queda para la próxima)."""
    base = carpeta_base or tempfile.gettempdir()
    try:
        nombres = os.listdir(base)
    except OSError:
        return
    for n in nombres:
        if n.startswith(PREFIJO_CARPETA):
            borrar_carpeta(os.path.join(base, n))


# ----------------------------------------------------------------------------
# Lanzar el instalador
# ----------------------------------------------------------------------------
def lanzar_instalador(ruta: str, publicada: VersionPublicada, destino: str,
                      argumentos_extra: Tuple[str, ...] = (),
                      popen=subprocess.Popen) -> None:
    """Verifica OTRA VEZ el archivo y lo abre en modo actualización. Si no
    coincide, lo borra y no lo abre. Lanza ErrorDescarga si no se pudo."""
    if not verificar(ruta, publicada):
        borrar_carpeta(os.path.dirname(ruta))
        raise ErrorDescarga(DESCARGA_DANADA, "no coincide antes de abrirlo")
    args = [ruta, "--actualizar", "--destino", destino] + list(argumentos_extra)
    banderas = (getattr(subprocess, "DETACHED_PROCESS", 0)
                | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0))
    try:
        popen(args, cwd=os.path.dirname(ruta), close_fds=True, creationflags=banderas,
              stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except OSError as exc:
        raise ErrorDescarga(NO_SE_PUDO_ABRIR, str(exc)) from exc


# ----------------------------------------------------------------------------
# Cuándo avisar (reglas puras, fáciles de probar)
# ----------------------------------------------------------------------------
UN_DIA_S = 24 * 3600

# Claves que se guardan en ventana.json (junto a las otras marcas de la ventana).
CLAVE_OMITIDA = "actualizacion_omitida"        # "No avisarme de esta versión": "1.1.0"
CLAVE_MAS_TARDE = "actualizacion_mas_tarde"    # "Más tarde": {"version": "1.1.0", "hasta": segundos}
CLAVE_GLOBO = "actualizacion_globo"            # último globo: {"version": "1.1.0", "cuando": segundos}


def omitida(estado: dict, version: str) -> bool:
    return estado.get(CLAVE_OMITIDA) == version


def en_mas_tarde(estado: dict, version: str, ahora: float) -> bool:
    mt = estado.get(CLAVE_MAS_TARDE)
    if not isinstance(mt, dict) or mt.get("version") != version:
        return False
    hasta = mt.get("hasta")
    return isinstance(hasta, (int, float)) and ahora < hasta


def mostrar_en_bandeja(estado: dict, version: str, activado: bool) -> bool:
    """El ítem del menú de la bandeja ("Actualizar a la versión X…"): mientras la
    casilla esté marcada y no se haya elegido "No avisarme de esta versión"."""
    return activado and not omitida(estado, version)


def mostrar_cartel(estado: dict, version: str, activado: bool, ahora: float) -> bool:
    """El cartel de la ventana: además, no durante el "Más tarde" (hasta el día siguiente)."""
    return mostrar_en_bandeja(estado, version, activado) and not en_mas_tarde(estado, version, ahora)


def mostrar_globo(estado: dict, version: str, activado: bool, ahora: float) -> bool:
    """El globo: como el cartel, y como mucho una vez por día por versión."""
    if not mostrar_cartel(estado, version, activado, ahora):
        return False
    g = estado.get(CLAVE_GLOBO)
    if isinstance(g, dict) and g.get("version") == version:
        cuando = g.get("cuando")
        if isinstance(cuando, (int, float)) and 0 <= ahora - cuando < UN_DIA_S:
            return False
    return True


# ----------------------------------------------------------------------------
# El "actualizador" que usa la ventana (las pruebas le pasan uno falso)
# ----------------------------------------------------------------------------
def configuracion_de_prueba(entorno=None) -> Optional[Tuple[str, Tuple[str, ...]]]:
    """(dirección base local, argumentos extra para el instalador) si se está
    probando la app instalada de prueba; si no, None. Ver el comentario del principio."""
    entorno = os.environ if entorno is None else entorno
    crudo = entorno.get(VARIABLE_PRUEBAS, "")
    if not crudo:
        return None
    from lepton_supress.ui import inicio_windows
    base_reg = entorno.get(inicio_windows.VARIABLE_PRUEBAS, "").strip().strip("\\")
    if not base_reg or not (base_reg + "\\").lower().startswith(inicio_windows.PREFIJO_PRUEBAS.lower()) \
            or len(base_reg) <= len(inicio_windows.PREFIJO_PRUEBAS):
        return None
    try:
        datos = json.loads(crudo)
    except ValueError:
        return None
    if not isinstance(datos, dict):
        return None
    base = datos.get("base")
    args = datos.get("argumentos", [])
    m = _BASE_PRUEBAS.match(base) if isinstance(base, str) else None
    if not m or not (0 < int(m.group(1)) < 65536):
        return None
    if not isinstance(args, list) or not all(isinstance(a, str) for a in args):
        return None
    return base, tuple(args)


class Actualizador:
    """Lo que la ventana necesita para buscar, bajar y abrir la actualización."""

    def __init__(self, instalada: str = __version__, url: str = URL_INFORMACION,
                 prefijo: str = PREFIJO_DESCARGA, obtener=None, argumentos_extra=(),
                 carpeta_base: Optional[str] = None):
        self.instalada = instalada
        self.url = url
        self.prefijo = prefijo
        self._obtener = obtener
        self.argumentos_extra = tuple(argumentos_extra)
        self.carpeta_base = carpeta_base

    @classmethod
    def para_la_app(cls) -> "Actualizador":
        """El de verdad (con la dirección fija), salvo en la prueba de la app instalada."""
        prueba = configuracion_de_prueba()
        if prueba is None:
            return cls()
        base, args = prueba
        return cls(url=base + "actualizacion.json", prefijo=base + "descargas/",
                   obtener=lambda u: pedir(u, permitir_local=True), argumentos_extra=args)

    # -- lo usa la ventana (siempre desde un hilo aparte) --------------------
    def revisar(self) -> Resultado:
        return revisar(self.instalada, self.url, self.prefijo, self._obtener)

    def puede_actualizar(self) -> bool:
        """Solo una copia instalada con el instalador se puede actualizar sola."""
        from lepton_supress.ui import inicio_windows
        return inicio_windows.esta_instalada()

    def carpeta_instalacion(self) -> Optional[str]:
        from lepton_supress.ui import inicio_windows
        exe = inicio_windows.ejecutable_instalado()
        return os.path.dirname(os.path.dirname(exe)) if exe else None

    def descargar(self, publicada: VersionPublicada, al_progreso=None, cancelado=None) -> str:
        limpiar_descargas_viejas(self.carpeta_base)
        return descargar(publicada, self.prefijo, al_progreso, cancelado, self.carpeta_base)

    def lanzar(self, ruta: str, publicada: VersionPublicada) -> None:
        destino = self.carpeta_instalacion()
        if not destino:
            raise ErrorDescarga(NO_SE_PUDO_ABRIR, "no está instalada")
        lanzar_instalador(ruta, publicada, destino, self.argumentos_extra)
