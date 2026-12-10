"""Pruebas del número de versión (lepton_supress\version.py): formato, "Acerca de",
--version, Diagnóstico y el control de formato de armar.py."""

import ast
import importlib.util
import os
import re
import subprocess
import sys
import uuid

import pytest

from lepton_supress import version as modulo_version
from lepton_supress.version import __version__

RAIZ = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
VERSION_PY = os.path.join(RAIZ, "lepton_supress", "version.py")


def cargar_desde(ruta, nombre):
    spec = importlib.util.spec_from_file_location(nombre, ruta)
    modulo = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modulo)
    return modulo


def test_formato_de_la_version():
    assert re.fullmatch(r"\d+\.\d+\.\d+", __version__), __version__


def test_version_py_es_liviano():
    """Solo la asignación de __version__ (sin imports ni nada que cargar)."""
    with open(VERSION_PY, encoding="utf-8") as f:
        arbol = ast.parse(f.read())
    assert len(arbol.body) == 1
    asignacion = arbol.body[0]
    assert isinstance(asignacion, ast.Assign)
    assert [t.id for t in asignacion.targets] == ["__version__"]
    assert modulo_version.__version__ == __version__


def test_acerca_de_muestra_la_version(qapp):
    from lepton_supress.ui import ayuda
    d = ayuda.DialogoAyuda()
    try:
        assert ayuda.VERSION == f"Versión {__version__}"
        assert d.version.text() == f"Versión {__version__}"
        d.show()
        qapp.processEvents()
        assert d.version.isVisible()
        # Está dentro de la tarjeta "Acerca de".
        tarjeta = d.version.parentWidget()
        assert tarjeta is not None and tarjeta.titulo.text() == "Acerca de"
    finally:
        d.close()
        d.deleteLater()


def _entorno(tmp_path):
    env = dict(os.environ)
    env.update(QT_QPA_PLATFORM="offscreen", APPDATA=str(tmp_path / "appdata"),
               LEPTON_SUPRESS_CANAL="lepton-prueba-version-" + uuid.uuid4().hex[:8],
               PYTHONPATH=RAIZ)
    (tmp_path / "appdata").mkdir(exist_ok=True)
    return env


def test_parametro_version_imprime_y_sale(tmp_path):
    r = subprocess.run([sys.executable, "-m", "lepton_supress", "--version"], cwd=RAIZ,
                       env=_entorno(tmp_path), capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stderr
    assert r.stdout.strip() == f"Lepton Supress {__version__}"
    # No creó nada en la carpeta de datos (no abrió la app).
    assert not any((tmp_path / "appdata").iterdir())


def test_parametro_version_no_carga_nada_pesado(tmp_path):
    """--version no importa Qt, ni el audio, ni la ventana: no puede abrir nada."""
    codigo = ("import sys\n"
              "from lepton_supress.app import main\n"
              "rc = main(['lepton_supress', '--version'])\n"
              "pesados = sorted(m for m in sys.modules if m.split('.')[0] in "
              "('PySide6', 'shiboken6', 'torch', 'numpy', 'scipy', 'sounddevice', 'df') "
              "or m.startswith(('lepton_supress.ui', 'lepton_supress.audio', 'lepton_supress.motores')))\n"
              "print('RC', rc)\n"
              "print('PESADOS', pesados)\n")
    r = subprocess.run([sys.executable, "-c", codigo], cwd=RAIZ, env=_entorno(tmp_path),
                       capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stderr
    lineas = r.stdout.strip().splitlines()
    assert lineas == [f"Lepton Supress {__version__}", "RC 0", "PESADOS []"], r.stdout


def test_diagnostico_dice_la_version(tmp_path):
    """--help no abre micrófono ni salida; la descripción lleva la versión."""
    r = subprocess.run([sys.executable, "-m", "lepton_supress.audio.diagnostico", "--help"], cwd=RAIZ,
                       env=dict(_entorno(tmp_path), PYTHONIOENCODING="utf-8"), capture_output=True,
                       text=True, encoding="utf-8", timeout=60)
    assert r.returncode == 0, r.stderr
    assert f"versión {__version__}" in r.stdout


def test_diagnostico_pone_la_version_al_principio():
    """Las dos salidas del diagnóstico ponen "Versión: N.N.N" en la segunda línea."""
    with open(os.path.join(RAIZ, "lepton_supress", "audio", "diagnostico.py"), encoding="utf-8") as f:
        fuente = f.read()
    for titulo in ("diagnóstico de audio ===", "medición de motores ==="):
        i = fuente.index(titulo)
        assert fuente[i:i + 120].count('print(f"Versión: {__version__}') == 1, titulo


def test_informe_del_diagnostico_toma_la_version():
    m = cargar_desde(os.path.join(RAIZ, "empaquetado", "instalacion", "diagnostico.py"), "diagnostico_instalado")
    assert m.version_instalada() == __version__


# ----------------------------------------------------------------------
# armar.py: lee la versión como texto y frena si no es N.N.N
# ----------------------------------------------------------------------
@pytest.fixture(scope="module")
def armar():
    return cargar_desde(os.path.join(RAIZ, "empaquetado", "armar.py"), "armar_para_pruebas")


def test_armar_lee_la_version_real(armar):
    assert armar.leer_version() == __version__


@pytest.mark.parametrize("valor", ["2.3.4", "0.0.1", "10.20.30"])
def test_armar_acepta_formato_valido(armar, tmp_path, valor):
    ruta = tmp_path / "version.py"
    ruta.write_text(f'# comentario\n__version__ = "{valor}"\n', encoding="utf-8")
    assert armar.leer_version(ruta) == valor


@pytest.mark.parametrize("valor", ["1.0", "1.0.0.0", "v1.0.0", "1.0.0-beta", "1.0.a", "", " 1.0.0", "70000.0.0"])
def test_armar_rechaza_formato_invalido(armar, tmp_path, valor):
    ruta = tmp_path / "version.py"
    ruta.write_text(f'__version__ = "{valor}"\n', encoding="utf-8")
    with pytest.raises(SystemExit) as e:
        armar.leer_version(ruta)
    assert "no es válida" in str(e.value)


def test_armar_rechaza_si_falta_la_version(armar, tmp_path):
    ruta = tmp_path / "version.py"
    ruta.write_text("VERSION = '1.0.0'\n", encoding="utf-8")
    with pytest.raises(SystemExit) as e:
        armar.leer_version(ruta)
    assert "__version__" in str(e.value)
    with pytest.raises(SystemExit):
        armar.leer_version(tmp_path / "no_existe.py")


def test_armar_genera_version_y_manifest_en_la_carpeta_dada(armar, tmp_path):
    """El .cs de la versión y el manifest se generan donde se pide (la carpeta temporal de
    compilación), nunca en el repositorio, y el manifest queda con la misma versión."""
    fuente = os.path.join(RAIZ, "empaquetado", "instalador_exe")
    from pathlib import Path
    cs, man = armar.preparar_version(tmp_path, "2.3.4", Path(fuente) / "Instalador.manifest",
                                     "Instalar Lepton Supress", "LeptonSupressInstalador")
    assert cs.parent == tmp_path and man.parent == tmp_path
    texto = cs.read_text(encoding="utf-8")
    assert 'AssemblyFileVersion("2.3.4.0")' in texto and 'AssemblyInformationalVersion("2.3.4")' in texto
    assert 'public const string Texto = "2.3.4";' in texto
    assert '<assemblyIdentity version="2.3.4.0"' in man.read_text(encoding="utf-8")
