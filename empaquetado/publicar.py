"""
Prepara la publicación de una versión nueva: actualiza actualizacion.json (en la raíz del
repositorio) con los datos del instalador de ACTUALIZACIÓN ya armado.

Uso (desde C:\\CoWork\\LeptonSupress, después de  armar.py --actualizacion):

    .venv\\Scripts\\python.exe empaquetado\\publicar.py

Qué hace:
  1. Lee la versión de lepton_supress\\version.py.
  2. Lee las novedades de esa versión de NOVEDADES.txt (sección [N.N.N]).
  3. Toma distribucion\\LeptonSupress-Actualizacion-N.N.N.exe y calcula su tamaño y SHA-256.
  4. Agrega (o reemplaza) esa versión en actualizacion.json, con la dirección de descarga
     https://github.com/Lucas-Seyahian/Lepton-Supress/releases/download/vN.N.N/<nombre>
     y la fecha de hoy. Las versiones anteriores quedan (sus novedades se muestran juntas a
     quien se salteó versiones).
  5. Valida el resultado con las MISMAS reglas que usa la app (si la app no lo aceptaría,
     no se guarda nada).

NO sube nada a internet, no hace commit ni crea el Release: eso se hace a mano (ver README).
"""

from __future__ import annotations

import datetime
import hashlib
import json
import re
import sys
from pathlib import Path

AQUI = Path(__file__).resolve().parent
RAIZ = AQUI.parent
sys.path.insert(0, str(RAIZ))
sys.path.insert(0, str(AQUI))

from armar import exe_actualizacion, leer_version  # noqa: E402
from lepton_supress import actualizaciones  # noqa: E402

NOVEDADES = RAIZ / "NOVEDADES.txt"
JSON = RAIZ / "actualizacion.json"


def leer_novedades(version: str, ruta: Path = NOVEDADES) -> list[str]:
    """Las líneas "- ..." de la sección [version] de NOVEDADES.txt."""
    try:
        texto = ruta.read_text(encoding="utf-8-sig")
    except OSError as e:
        sys.exit(f"No se pudo leer {ruta.name}: {e}")
    novedades, en_seccion, vista = [], False, False
    for linea in texto.splitlines():
        m = re.fullmatch(r"\s*\[(\d+\.\d+\.\d+)\]\s*", linea)
        if m:
            en_seccion = m.group(1) == version
            vista = vista or en_seccion
            continue
        if en_seccion and linea.startswith("- "):
            novedades.append(linea[2:].strip())
    if not vista:
        sys.exit(f"En {ruta.name} no está la sección [{version}]. Escribí las novedades primero.")
    if not novedades:
        sys.exit(f"La sección [{version}] de {ruta.name} no tiene novedades (líneas que empiecen con \"- \").")
    for n in novedades:
        if not actualizaciones._texto_simple(n, actualizaciones.LARGO_MAXIMO_NOVEDAD):
            sys.exit(f"Esta novedad es demasiado larga o tiene caracteres raros:\n  {n}")
    if len(novedades) > actualizaciones.MAXIMO_NOVEDADES:
        sys.exit(f"Son {len(novedades)} novedades: como mucho {actualizaciones.MAXIMO_NOVEDADES}.")
    return novedades


def sha256(ruta: Path) -> str:
    h = hashlib.sha256()
    with open(ruta, "rb") as f:
        for bloque in iter(lambda: f.read(1 << 20), b""):
            h.update(bloque)
    return h.hexdigest()


def leer_json_actual(ruta: Path = JSON) -> list[dict]:
    if not ruta.exists():
        return []
    try:
        datos = json.loads(ruta.read_text(encoding="utf-8-sig"))
        actualizaciones.leer_informacion(ruta.read_bytes())       # que el actual sea válido
    except (ValueError, actualizaciones.FormatoInvalido) as e:
        sys.exit(f"El {ruta.name} actual no es válido ({e}). Revisalo antes de seguir.")
    return list(datos["versiones"])


def armar_entrada(version: str, novedades: list[str], exe: Path, fecha: str) -> dict:
    return {
        "version": version,
        "fecha": fecha,
        "novedades": novedades,
        "url": f"{actualizaciones.PREFIJO_DESCARGA}v{version}/{exe.name}",
        "tamano": exe.stat().st_size,
        "sha256": sha256(exe),
    }


def main(argv=None):
    sys.stdout.reconfigure(encoding="utf-8")
    version = leer_version()
    exe = exe_actualizacion(version)
    if not exe.is_file():
        sys.exit(f"No está {exe}.\nArmalo primero:  .venv\\Scripts\\python.exe empaquetado\\armar.py --actualizacion")
    if not (actualizaciones.TAMANO_MINIMO <= exe.stat().st_size <= actualizaciones.TAMANO_MAXIMO):
        sys.exit(f"El tamaño de {exe.name} ({exe.stat().st_size} bytes) está fuera de lo permitido.")
    novedades = leer_novedades(version)
    entrada = armar_entrada(version, novedades, exe, datetime.date.today().isoformat())

    versiones = [v for v in leer_json_actual() if v.get("version") != version]
    versiones.append(entrada)
    versiones.sort(key=lambda v: actualizaciones.version_tupla(v["version"]) or (0, 0, 0), reverse=True)
    if versiones[0]["version"] != version:
        sys.exit(f"Ya hay una versión más nueva ({versiones[0]['version']}) en {JSON.name}: no se sigue.")
    contenido = {"formato": actualizaciones.FORMATO, "versiones": versiones}
    texto = json.dumps(contenido, ensure_ascii=False, indent=2) + "\n"

    # Validación con las reglas de la app: la versión anterior la tiene que ver como nueva.
    leidas = actualizaciones.leer_informacion(texto.encode("utf-8"))
    nueva = actualizaciones.buscar_nueva(leidas, "0.0.0")
    if nueva is None or nueva.version != version or nueva.publicada.sha256 != entrada["sha256"]:
        sys.exit("La validación del archivo armado falló: no se guardó nada.")

    JSON.write_text(texto, encoding="utf-8", newline="\n")
    print(f"Listo: {JSON}")
    print(f"  versión  {version}  ({entrada['fecha']})")
    print(f"  archivo  {exe.name}")
    print(f"  tamaño   {entrada['tamano']} bytes")
    print(f"  SHA-256  {entrada['sha256']}")
    print(f"  url      {entrada['url']}")
    print("  novedades:")
    for n in novedades:
        print(f"    - {n}")
    print()
    print("Próximos pasos (a mano, en este orden):")
    print(f"  1. En GitHub, crear el Release con la etiqueta v{version} y adjuntarle")
    print(f"     {exe}")
    print("     (con ese nombre exacto; el instalador completo NO se publica).")
    print("  2. Recién cuando el Release esté publicado, subir actualizacion.json al repositorio")
    print("     (commit y push a main). Desde ese momento las apps instaladas ven la versión nueva.")


if __name__ == "__main__":
    main()
