"""Pruebas de las actualizaciones: lectura y validación de actualizacion.json,
cuándo avisar, novedades acumuladas, descarga con verificación, app no
instalada y la interfaz (cartel, diálogo, ítem de la bandeja, globo y botón de
la Ayuda). Además, el arreglo del micrófono con el número USB cambiado.

NINGUNA prueba sale a internet: se usa una red falsa o un servidor local en
127.0.0.1 (y conftest.sin_internet frena cualquier otra conexión).
"""

import hashlib
import json
import os
import threading

import pytest

from lepton_supress import actualizaciones as act
from lepton_supress import contrato
from lepton_supress.ui import actualizar, simulado

from ayudas_ui import esperar
from servidor_local_pruebas import ServidorLocal

MB = 1024 * 1024
URL_OK = act.PREFIJO_DESCARGA + "v1.2.0/LeptonSupress-Actualizacion-1.2.0.exe"


def entrada(version="1.2.0", novedades=("Arregla algo.",), url=None, tamano=2 * MB,
            sha="ab" * 32, fecha="2026-12-14", prefijo=act.PREFIJO_DESCARGA, **extra):
    d = {"version": version, "fecha": fecha, "novedades": list(novedades),
         "url": url or f"{prefijo}v{version}/LeptonSupress-Actualizacion-{version}.exe",
         "tamano": tamano, "sha256": sha}
    d.update(extra)
    return d


def archivo(*entradas, formato=1):
    return json.dumps({"formato": formato, "versiones": list(entradas)}).encode("utf-8")


# ======================================================================
# Lectura estricta del actualizacion.json
# ======================================================================
def test_lee_un_archivo_bueno_y_ordena_de_mas_nueva_a_mas_vieja():
    vs = act.leer_informacion(archivo(entrada("1.1.0"), entrada("1.3.0"), entrada("1.2.5")))
    assert [v.version for v in vs] == ["1.3.0", "1.2.5", "1.1.0"]
    v = vs[0]
    assert v.sha256 == "ab" * 32 and v.tamano == 2 * MB and v.novedades == ("Arregla algo.",)
    assert v.nombre_archivo == "LeptonSupress-Actualizacion-1.3.0.exe"


def test_sha_en_mayusculas_se_acepta_y_queda_en_minusculas():
    v = act.leer_informacion(archivo(entrada(sha="AB" * 32)))[0]
    assert v.sha256 == "ab" * 32


def test_claves_desconocidas_se_ignoran():
    datos = json.loads(archivo(entrada(otra="cosa")))
    datos["algo_nuevo"] = 1
    assert act.leer_informacion(json.dumps(datos).encode())[0].version == "1.2.0"


def test_con_bom_utf8_se_lee():
    assert act.leer_informacion(b"\xef\xbb\xbf" + archivo(entrada()))


@pytest.mark.parametrize("datos", [
    b"", b"no es json", b"{", b"[]", b"null", b'"texto"',
    archivo(entrada(), formato=2),
    json.dumps({"versiones": [entrada()]}).encode(),                      # sin formato
    json.dumps({"formato": True, "versiones": [entrada()]}).encode(),     # formato raro
    json.dumps({"formato": 1}).encode(),                                  # sin versiones
    json.dumps({"formato": 1, "versiones": []}).encode(),
    json.dumps({"formato": 1, "versiones": [1]}).encode(),
    b'{"formato": 1, "formato": 1, "versiones": []}',                    # clave repetida
    b'{"formato": NaN, "versiones": []}',
    b"\xff\xfe" + archivo(entrada()),                                    # no es UTF-8
    archivo(entrada(), entrada()),                                       # versión repetida
], ids=lambda d: repr(d[:30]))
def test_archivo_roto(datos):
    with pytest.raises(act.FormatoInvalido):
        act.leer_informacion(datos)


@pytest.mark.parametrize("campo", ["version", "fecha", "novedades", "url", "tamano", "sha256"])
def test_campo_faltante(campo):
    e = entrada()
    del e[campo]
    with pytest.raises(act.FormatoInvalido):
        act.leer_informacion(archivo(e))


@pytest.mark.parametrize("cambio", [
    dict(version="1.2"), dict(version="v1.2.0"), dict(version="1.2.0-beta"), dict(version=120),
    dict(version="70000.0.0"),
    dict(fecha="14/12/2026"), dict(fecha="2026-13-01"), dict(fecha=20261214),
    dict(novedades=[]), dict(novedades="Una sola frase"), dict(novedades=[""]), dict(novedades=[3]),
    dict(novedades=[" con espacio adelante"]), dict(novedades=["con\nsalto"]),
    dict(novedades=["x" * 301]), dict(novedades=["ok"] * 31),
    dict(tamano="2000000"), dict(tamano=True), dict(tamano=10), dict(tamano=700 * MB),
    dict(tamano=2.5 * MB),
    dict(sha="ab" * 31), dict(sha="zz" * 32), dict(sha=None),
], ids=lambda c: repr(c)[:60])
def test_campo_con_valor_raro(cambio):
    with pytest.raises(act.FormatoInvalido):
        act.leer_informacion(archivo(entrada(**cambio)))


@pytest.mark.parametrize("url", [
    "https://otro-sitio.com/LeptonSupress-Actualizacion-1.2.0.exe",
    "http://github.com/Lucas-Seyahian/Lepton-Supress/releases/download/v1.2.0/a.exe",
    "https://github.com/OTRO/Lepton-Supress/releases/download/v1.2.0/a.exe",
    "https://github.com/Lucas-Seyahian/Lepton-Supress/releases/download/v1.1.0/a.exe",   # otra etiqueta
    "https://github.com/Lucas-Seyahian/Lepton-Supress/releases/download/v1.2.0/../x/a.exe",
    "https://github.com/Lucas-Seyahian/Lepton-Supress/releases/download/v1.2.0/a.zip",
    "https://github.com/Lucas-Seyahian/Lepton-Supress/releases/download/v1.2.0/a.exe?x=1",
    "https://github.com/Lucas-Seyahian/Lepton-Supress/releases/download/v1.2.0/con espacio.exe",
    "https://github.com.evil.com/Lucas-Seyahian/Lepton-Supress/releases/download/v1.2.0/a.exe",
])
def test_url_de_otro_sitio_o_rara(url):
    with pytest.raises(act.FormatoInvalido):
        act.leer_informacion(archivo(entrada(url=url)))


def test_demasiado_grande():
    with pytest.raises(act.FormatoInvalido):
        act.leer_informacion(b" " * (act.LIMITE_JSON + 1))


# ======================================================================
# Versión menor, igual o mayor; novedades acumuladas
# ======================================================================
def test_solo_ofrece_una_version_estrictamente_mayor():
    vs = act.leer_informacion(archivo(entrada("1.1.0")))
    assert act.buscar_nueva(vs, "1.1.0") is None          # igual
    assert act.buscar_nueva(vs, "1.2.0") is None          # la instalada es más nueva: nunca volver atrás
    assert act.buscar_nueva(vs, "1.10.0") is None         # se compara como números, no como texto
    n = act.buscar_nueva(vs, "1.0.1")
    assert n is not None and n.version == "1.1.0"
    assert act.buscar_nueva(vs, "no es versión") is None


def test_novedades_acumuladas_la_mas_nueva_arriba():
    vs = act.leer_informacion(archivo(
        entrada("1.1.0", ["Uno."]), entrada("1.3.0", ["Tres a.", "Tres b."]),
        entrada("1.2.0", ["Dos."]), entrada("1.0.0", ["Viejo."])))
    n = act.buscar_nueva(vs, "1.1.0")
    assert n.version == "1.3.0"
    assert n.novedades == (("1.3.0", ("Tres a.", "Tres b.")), ("1.2.0", ("Dos.",)))
    html = actualizar.texto_novedades(n)
    assert html.index("1.3.0") < html.index("1.2.0") and "Viejo" not in html and "Uno." not in html


def test_novedades_se_muestran_escapadas():
    vs = act.leer_informacion(archivo(entrada(novedades=["<b>negrita</b> & <a href='x'>enlace</a>"])))
    html = actualizar.texto_novedades(act.buscar_nueva(vs, "1.0.0"))
    assert "<b>negrita" not in html and "&lt;b&gt;negrita" in html and "<a " not in html


def test_revisar_resultados():
    def red(datos):
        return lambda url: datos
    assert act.revisar("1.1.0", obtener=red(archivo(entrada("1.2.0")))).estado == act.NUEVA
    assert act.revisar("1.2.0", obtener=red(archivo(entrada("1.2.0")))).estado == act.AL_DIA
    assert act.revisar("1.2.0", obtener=red(b"roto")).estado == act.ERROR

    def sin_red(url):
        raise OSError("sin internet")
    assert act.revisar("1.1.0", obtener=sin_red).estado == act.ERROR


def test_la_direccion_real_esta_fija_y_es_https(monkeypatch):
    assert act.URL_INFORMACION == ("https://raw.githubusercontent.com/Lucas-Seyahian/"
                                   "Lepton-Supress/main/actualizacion.json")
    assert act.PREFIJO_DESCARGA == "https://github.com/Lucas-Seyahian/Lepton-Supress/releases/download/"
    monkeypatch.delenv(act.VARIABLE_PRUEBAS, raising=False)
    a = act.Actualizador.para_la_app()
    assert a.url == act.URL_INFORMACION and a.prefijo == act.PREFIJO_DESCARGA
    assert a.argumentos_extra == ()


# ======================================================================
# Variable de pruebas: solo 127.0.0.1 y solo junto con la del registro de pruebas
# ======================================================================
def test_variable_de_pruebas_solo_con_registro_de_pruebas_y_127(registro_de_pruebas):
    ok = json.dumps({"base": "http://127.0.0.1:8123/", "argumentos": ["--auto"]})
    assert act.configuracion_de_prueba({act.VARIABLE_PRUEBAS: ok}) is None       # sin la del registro
    reg = {"LEPTON_SUPRESS_REGISTRO_PRUEBAS": registro_de_pruebas}
    assert act.configuracion_de_prueba(dict(reg, **{act.VARIABLE_PRUEBAS: ok})) == \
        ("http://127.0.0.1:8123/", ("--auto",))
    malos = ["https://127.0.0.1:8123/", "http://localhost:8123/", "http://127.0.0.1/",
             "http://127.0.0.1:8123/x/", "http://10.0.0.1:8123/", "https://github.com/",
             "http://127.0.0.1:8123@evil.com/", "http://127.0.0.1:0/"]
    for base in malos:
        v = json.dumps({"base": base})
        assert act.configuracion_de_prueba(dict(reg, **{act.VARIABLE_PRUEBAS: v})) is None, base
    otro_reg = {"LEPTON_SUPRESS_REGISTRO_PRUEBAS": r"Software\Microsoft\Windows\CurrentVersion\Run"}
    assert act.configuracion_de_prueba(dict(otro_reg, **{act.VARIABLE_PRUEBAS: ok})) is None
    assert act.configuracion_de_prueba(dict(reg, **{act.VARIABLE_PRUEBAS: "no json"})) is None


# ======================================================================
# Cuándo avisar
# ======================================================================
def test_reglas_de_aviso():
    ahora = 1_000_000.0
    vacio = {}
    assert act.mostrar_cartel(vacio, "1.2.0", True, ahora)
    assert act.mostrar_en_bandeja(vacio, "1.2.0", True)
    assert act.mostrar_globo(vacio, "1.2.0", True, ahora)
    # Casilla desactivada: nada.
    assert not act.mostrar_cartel(vacio, "1.2.0", False, ahora)
    assert not act.mostrar_en_bandeja(vacio, "1.2.0", False)
    assert not act.mostrar_globo(vacio, "1.2.0", False, ahora)
    # "Más tarde": ni cartel ni globo hasta el día siguiente (el ítem de la bandeja queda).
    mt = {act.CLAVE_MAS_TARDE: {"version": "1.2.0", "hasta": ahora + act.UN_DIA_S}}
    assert not act.mostrar_cartel(mt, "1.2.0", True, ahora)
    assert not act.mostrar_globo(mt, "1.2.0", True, ahora + 3600)
    assert act.mostrar_en_bandeja(mt, "1.2.0", True)
    assert act.mostrar_cartel(mt, "1.2.0", True, ahora + act.UN_DIA_S + 1)
    assert act.mostrar_cartel(mt, "1.3.0", True, ahora)               # otra versión: sí
    # "No avisarme de esta versión": nada de esa versión; la siguiente sí.
    om = {act.CLAVE_OMITIDA: "1.2.0"}
    assert not act.mostrar_cartel(om, "1.2.0", True, ahora + 10 * act.UN_DIA_S)
    assert not act.mostrar_en_bandeja(om, "1.2.0", True)
    assert act.mostrar_cartel(om, "1.3.0", True, ahora)
    # Globo: como mucho una vez por día por versión.
    g = {act.CLAVE_GLOBO: {"version": "1.2.0", "cuando": ahora}}
    assert not act.mostrar_globo(g, "1.2.0", True, ahora + 23 * 3600)
    assert act.mostrar_globo(g, "1.2.0", True, ahora + act.UN_DIA_S + 1)
    assert act.mostrar_globo(g, "1.3.0", True, ahora + 60)
    # Datos raros guardados: no rompen nada.
    raro = {act.CLAVE_MAS_TARDE: "x", act.CLAVE_GLOBO: [1], act.CLAVE_OMITIDA: 5}
    assert act.mostrar_globo(raro, "1.2.0", True, ahora)


def test_config_avisar_actualizaciones(tmp_path):
    assert contrato.Config().avisar_actualizaciones is True
    ruta = tmp_path / "c.json"
    ruta.write_text('{"modo": "ruido"}', encoding="utf-8")            # config vieja, sin el campo
    assert contrato.cargar_config(str(ruta)).avisar_actualizaciones is True
    ruta.write_text('{"avisar_actualizaciones": false}', encoding="utf-8")
    assert contrato.cargar_config(str(ruta)).avisar_actualizaciones is False
    ruta.write_text('{"avisar_actualizaciones": "no"}', encoding="utf-8")
    assert contrato.cargar_config(str(ruta)).avisar_actualizaciones is True


# ======================================================================
# Red: servidor local en 127.0.0.1
# ======================================================================
def publicada_local(servidor, cuerpo, version="1.2.0", sha=None, tamano=None, nombre="LS-Act.exe"):
    prefijo = servidor.base + "descargas/"
    return prefijo, act.VersionPublicada(
        version=version, fecha="2026-12-14", novedades=("x",),
        url=f"{prefijo}v{version}/{nombre}", tamano=len(cuerpo) if tamano is None else tamano,
        sha256=sha or hashlib.sha256(cuerpo).hexdigest())


def test_pedir_no_manda_datos_y_respeta_los_limites():
    with ServidorLocal({"/a.json": (200, b'{"x": 1}', {}), "/grande": (200, b"x" * 5000, {})}) as srv:
        assert act.pedir(srv.base + "a.json", permitir_local=True) == b'{"x": 1}'
        camino, encabezados = srv.pedidos[-1]
        assert camino == "/a.json"
        assert encabezados.get("User-Agent") == act.USER_AGENT
        assert act.USER_AGENT.startswith("LeptonSupress/")
        assert "Cookie" not in encabezados and "Authorization" not in encabezados
        with pytest.raises(OSError):
            act.pedir(srv.base + "no-esta.json", permitir_local=True)       # 404
        with pytest.raises(OSError):
            act.pedir(srv.base + "grande", limite=1000, permitir_local=True)
        with pytest.raises(OSError):
            act.pedir(srv.base + "a.json")            # http sin permiso de prueba: no


def test_revisar_contra_servidor_local_y_404_en_silencio():
    with ServidorLocal() as srv:
        a = act.Actualizador(instalada="1.1.0", url=srv.base + "actualizacion.json",
                             prefijo=srv.base + "descargas/",
                             obtener=lambda u: act.pedir(u, permitir_local=True))
        assert a.revisar().estado == act.ERROR       # "no encontrado", como hoy en GitHub
        cuerpo = os.urandom(2 * MB)
        prefijo, pub = publicada_local(srv, cuerpo)
        srv.rutas["/actualizacion.json"] = (200, archivo(entrada(
            "1.2.0", prefijo=prefijo, tamano=pub.tamano, sha=pub.sha256,
            url=pub.url)), {})
        r = a.revisar()
        assert r.estado == act.NUEVA and r.nueva.version == "1.2.0"


def test_descarga_correcta_queda_verificada(tmp_path):
    cuerpo = os.urandom(2 * MB + 123)
    with ServidorLocal() as srv:
        prefijo, pub = publicada_local(srv, cuerpo)
        srv.rutas[pub.url[len(srv.base) - 1:]] = (200, cuerpo, {})
        avance = []
        ruta = act.descargar(pub, prefijo, lambda b, t: avance.append((b, t)), carpeta_base=str(tmp_path))
        assert open(ruta, "rb").read() == cuerpo
        assert os.path.basename(os.path.dirname(ruta)).startswith(act.PREFIJO_CARPETA)
        assert avance[0] == (0, len(cuerpo)) and avance[-1] == (len(cuerpo), len(cuerpo))
        assert act.verificar(ruta, pub)


def _sin_restos(tmp_path):
    return not [n for n in os.listdir(tmp_path) if n.startswith(act.PREFIJO_CARPETA)]


def test_descarga_con_sha_equivocado_se_borra(tmp_path):
    cuerpo = os.urandom(2 * MB)
    with ServidorLocal() as srv:
        prefijo, pub = publicada_local(srv, cuerpo, sha="00" * 32)
        srv.rutas[pub.url[len(srv.base) - 1:]] = (200, cuerpo, {})
        with pytest.raises(act.ErrorDescarga) as e:
            act.descargar(pub, prefijo, carpeta_base=str(tmp_path))
        assert e.value.mensaje == act.DESCARGA_DANADA == \
            "La descarga llegó incompleta o dañada. Probá de nuevo más tarde."
        assert _sin_restos(tmp_path)


def test_descarga_cortada_se_borra(tmp_path):
    cuerpo = os.urandom(2 * MB)
    with ServidorLocal() as srv:
        prefijo, pub = publicada_local(srv, cuerpo)
        srv.rutas[pub.url[len(srv.base) - 1:]] = (200, cuerpo, {"_cortar_en": MB})
        with pytest.raises(act.ErrorDescarga) as e:
            act.descargar(pub, prefijo, carpeta_base=str(tmp_path))
        assert e.value.mensaje == act.DESCARGA_DANADA
        assert _sin_restos(tmp_path)


def test_descarga_de_otro_tamano_se_frena(tmp_path):
    cuerpo = os.urandom(2 * MB)
    with ServidorLocal() as srv:
        prefijo, pub = publicada_local(srv, cuerpo, tamano=2 * MB - 10)
        srv.rutas[pub.url[len(srv.base) - 1:]] = (200, cuerpo, {})
        with pytest.raises(act.ErrorDescarga) as e:
            act.descargar(pub, prefijo, carpeta_base=str(tmp_path))
        assert e.value.mensaje == act.DESCARGA_DANADA
        # Sin Content-Length correcto (anuncia de menos): igual se frena al pasarse.
        srv.rutas[pub.url[len(srv.base) - 1:]] = (200, cuerpo, {"_largo": 2 * MB - 10})
        with pytest.raises(act.ErrorDescarga):
            act.descargar(pub, prefijo, carpeta_base=str(tmp_path))
        assert _sin_restos(tmp_path)


def test_descarga_cancelada_se_borra(tmp_path):
    cuerpo = os.urandom(3 * MB)
    cancelar = threading.Event()
    with ServidorLocal() as srv:
        prefijo, pub = publicada_local(srv, cuerpo)
        srv.rutas[pub.url[len(srv.base) - 1:]] = (200, cuerpo, {})

        def avance(b, t):
            if b > MB:
                cancelar.set()
        with pytest.raises(act.ErrorDescarga) as e:
            act.descargar(pub, prefijo, avance, cancelar, carpeta_base=str(tmp_path))
        assert e.value.mensaje == act.DESCARGA_CANCELADA
        assert _sin_restos(tmp_path)


def test_descarga_sin_servidor(tmp_path):
    with ServidorLocal() as srv:
        prefijo, pub = publicada_local(srv, os.urandom(2 * MB))
    # El servidor ya está cerrado: no hay a quién pedirle.
    with pytest.raises(act.ErrorDescarga) as e:
        act.descargar(pub, prefijo, carpeta_base=str(tmp_path), tiempo=(2, 2))
    assert e.value.mensaje == act.DESCARGA_SIN_RED
    assert _sin_restos(tmp_path)


def test_redireccion_a_un_lugar_no_permitido_se_frena(tmp_path):
    cuerpo = os.urandom(2 * MB)
    with ServidorLocal() as srv:
        prefijo, pub = publicada_local(srv, cuerpo)
        srv.rutas[pub.url[len(srv.base) - 1:]] = (302, b"", {"Location": "http://example.com/a.exe"})
        with pytest.raises(act.ErrorDescarga):
            act.descargar(pub, prefijo, carpeta_base=str(tmp_path))
        # Una redirección dentro de lo permitido se sigue.
        srv.rutas[pub.url[len(srv.base) - 1:]] = (302, b"", {"Location": "/otro/archivo.exe"})
        srv.rutas["/otro/archivo.exe"] = (200, cuerpo, {})
        assert act.verificar(act.descargar(pub, prefijo, carpeta_base=str(tmp_path)), pub)


def test_descarga_con_url_no_permitida_ni_se_intenta(tmp_path):
    pub = act.VersionPublicada("1.2.0", "2026-12-14", ("x",), "https://otro.com/v1.2.0/a.exe",
                               2 * MB, "ab" * 32)
    with pytest.raises(act.ErrorDescarga):
        act.descargar(pub, carpeta_base=str(tmp_path))
    assert _sin_restos(tmp_path)


# ======================================================================
# Lanzar el instalador: se verifica otra vez justo antes
# ======================================================================
def test_lanzar_verifica_otra_vez_y_pasa_modo_actualizar(tmp_path):
    carpeta = tmp_path / (act.PREFIJO_CARPETA + "x")
    carpeta.mkdir()
    exe = carpeta / "a.exe"
    cuerpo = os.urandom(MB + 5)
    exe.write_bytes(cuerpo)
    pub = act.VersionPublicada("1.2.0", "2026-12-14", ("x",), URL_OK, len(cuerpo),
                               hashlib.sha256(cuerpo).hexdigest())
    lanzados = []
    act.lanzar_instalador(str(exe), pub, r"C:\Destino de prueba", ("--auto",),
                          popen=lambda args, **kw: lanzados.append((args, kw)))
    args, kw = lanzados[0]
    assert args == [str(exe), "--actualizar", "--destino", r"C:\Destino de prueba", "--auto"]
    # Si alguien lo cambió en el disco después de bajarlo: no se abre y se borra.
    exe.write_bytes(cuerpo[:-1] + b"x")
    with pytest.raises(act.ErrorDescarga) as e:
        act.lanzar_instalador(str(exe), pub, "C:\\d", popen=lambda *a, **k: lanzados.append(a))
    assert e.value.mensaje == act.DESCARGA_DANADA
    assert len(lanzados) == 1 and not carpeta.exists()


def test_limpia_descargas_viejas(tmp_path):
    (tmp_path / (act.PREFIJO_CARPETA + "vieja")).mkdir()
    (tmp_path / "otra cosa").mkdir()
    act.limpiar_descargas_viejas(str(tmp_path))
    assert "otra cosa" in os.listdir(tmp_path)
    assert not [n for n in os.listdir(tmp_path) if n.startswith(act.PREFIJO_CARPETA)]


# ======================================================================
# Interfaz (todo simulado)
# ======================================================================
def nueva_falsa(version="1.2.0", novedades=("Arregla el micrófono.", "Avisa las versiones nuevas.")):
    vs = act.leer_informacion(archivo(entrada(version, list(novedades))))
    return act.buscar_nueva(vs, "1.1.0")


class ActualizadorFalso:
    """Imita a actualizaciones.Actualizador sin red."""

    def __init__(self, resultado=None, instalada="1.1.0", instalada_ok=True):
        self.instalada = instalada
        self.resultado = resultado or act.Resultado(act.NUEVA, nueva_falsa())
        self.revisiones = 0
        self.instalada_ok = instalada_ok
        self.error_descarga = None
        self.lanzados = []
        self.cancelados = []
        self.frenar = threading.Event()        # para probar "Cancelar"

    def revisar(self):
        self.revisiones += 1
        return self.resultado

    def puede_actualizar(self):
        return self.instalada_ok

    def descargar(self, publicada, al_progreso=None, cancelado=None):
        total = publicada.tamano
        for i in range(11):
            if self.frenar.is_set():
                while not cancelado.is_set():
                    cancelado.wait(0.01)
            if cancelado is not None and cancelado.is_set():
                self.cancelados.append(publicada.version)
                raise act.ErrorDescarga(act.DESCARGA_CANCELADA)
            if al_progreso:
                al_progreso(total * i // 10, total)
        if self.error_descarga:
            raise act.ErrorDescarga(self.error_descarga)
        return "C:\\falso\\a.exe"

    def lanzar(self, ruta, publicada):
        self.lanzados.append((ruta, publicada.version))


class Reloj:
    def __init__(self):
        self.t = 2_000_000_000.0

    def __call__(self):
        return self.t


def _ventana(ruta_cfg, actualizador, bandeja=True, reloj=None, demostracion=False, **kw):
    from lepton_supress.ui.ventana import VentanaPrincipal
    s = simulado.ServicioSimulado("normal", segundos_carga=0.2, factor_tiempo=0.02)
    v = VentanaPrincipal(s, ruta_config=ruta_cfg, usar_bandeja=bandeja, intervalo_estado=0.05,
                         actualizador=actualizador, demora_actualizaciones=0.0,
                         reloj_actualizaciones=reloj or Reloj(), demostracion=demostracion, **kw)
    if v.bandeja is not None:
        v.globos = []
        v.bandeja.mensaje = lambda t, x, problema=False: v.globos.append((t, x))
    return v, s


def _textos_menu(v):
    return [a.text() for a in v.bandeja.menu.actions() if not a.isSeparator()]


def test_avisa_con_cartel_item_de_bandeja_y_un_globo_sin_abrir_ventanas(qapp, ruta_cfg):
    a = ActualizadorFalso()
    reloj = Reloj()
    v, s = _ventana(ruta_cfg, a, reloj=reloj)
    try:
        assert esperar(lambda: a.revisiones == 1 and not v.revisor.ocupado, 10)
        assert esperar(lambda: not v.aviso_actualizacion.isHidden())
        assert v.aviso_actualizacion.titulo.text() == "Hay una versión nueva de Lepton Supress: la 1.2.0"
        assert v.aviso_actualizacion.boton.text() == "Ver qué trae"
        assert "Actualizar a la versión 1.2.0…" in _textos_menu(v)
        assert _textos_menu(v)[-1] == "Salir"
        assert v.globos == [("Hay una versión nueva de Lepton Supress",
                             "Ya está la versión 1.2.0. Hacé clic acá para ver qué trae.")]
        assert not v.isVisible() and v.dialogo_actualizacion is None      # nada emergente
        # Una hora después: no revisa de nuevo ni repite el globo.
        reloj.t += 3600
        v._tic_revision()
        esperar(lambda: False, 0.2)
        assert a.revisiones == 1 and len(v.globos) == 1
        # Al día siguiente: revisa otra vez y vuelve a avisar con un globo.
        reloj.t += act.UN_DIA_S
        v._tic_revision()
        assert esperar(lambda: a.revisiones == 2 and len(v.globos) == 2, 10)
    finally:
        v.salir()


def test_con_la_ventana_a_la_vista_no_hay_globo(qapp, ruta_cfg):
    a = ActualizadorFalso()
    v, s = _ventana(ruta_cfg, a)
    v.show()
    try:
        assert esperar(lambda: not v.aviso_actualizacion.isHidden(), 10)
        assert v.globos == []
    finally:
        v.salir()


def test_dialogo_que_trae_y_mas_tarde(qapp, ruta_cfg):
    a = ActualizadorFalso()
    reloj = Reloj()
    v, s = _ventana(ruta_cfg, a, reloj=reloj)
    try:
        assert esperar(lambda: not v.aviso_actualizacion.isHidden(), 10)
        v.aviso_actualizacion.boton.click()
        d = v.dialogo_actualizacion
        assert d is not None and d.isVisible() and v.isVisible()
        assert d.windowTitle() == "Versión nueva - Lepton Supress"
        assert d.versiones.text() == "Versión nueva: 1.2.0. La que tenés ahora: 1.1.0."
        assert "Arregla el micrófono." in d.novedades.text() and "Avisa las versiones nuevas." in d.novedades.text()
        assert [d.boton_actualizar.text(), d.boton_mas_tarde.text(), d.boton_no_avisar.text()] == \
            ["Actualizar ahora", "Más tarde", "No avisarme de esta versión"]
        assert d.boton_actualizar.isVisible() and d.nota.text() == actualizar.NOTA_ACTUALIZAR
        d.boton_mas_tarde.click()
        assert esperar(lambda: v.dialogo_actualizacion is None)
        assert v.aviso_actualizacion.isHidden()
        assert "Actualizar a la versión 1.2.0…" in _textos_menu(v)       # el ítem queda
        assert a.lanzados == []                                           # nunca se actualiza solo
        # Al día siguiente vuelve el cartel.
        reloj.t += act.UN_DIA_S + 1
        v._tic_revision()
        assert esperar(lambda: not v.aviso_actualizacion.isHidden(), 10)
    finally:
        v.salir()


def test_no_avisarme_de_esta_version_pero_si_de_la_siguiente(qapp, ruta_cfg):
    a = ActualizadorFalso()
    reloj = Reloj()
    v, s = _ventana(ruta_cfg, a, reloj=reloj)
    try:
        assert esperar(lambda: not v.aviso_actualizacion.isHidden(), 10)
        v.bandeja.accion_nueva_version.trigger()            # desde el menú de la bandeja
        d = v.dialogo_actualizacion
        assert d is not None
        d.boton_no_avisar.click()
        assert esperar(lambda: v.dialogo_actualizacion is None)
        assert v.aviso_actualizacion.isHidden()
        assert not any("Actualizar a la versión" in t for t in _textos_menu(v))
        n = len(v.globos)
        reloj.t += 3 * act.UN_DIA_S
        v._tic_revision()
        assert esperar(lambda: a.revisiones == 2 and not v.revisor.ocupado, 10)
        esperar(lambda: False, 0.2)
        assert v.aviso_actualizacion.isHidden() and len(v.globos) == n
        # Sale la 1.3.0: se avisa de nuevo.
        a.resultado = act.Resultado(act.NUEVA, nueva_falsa("1.3.0"))
        reloj.t += act.UN_DIA_S + 1
        v._tic_revision()
        assert esperar(lambda: not v.aviso_actualizacion.isHidden(), 10)
        assert "1.3.0" in v.aviso_actualizacion.titulo.text()
        assert "Actualizar a la versión 1.3.0…" in _textos_menu(v)
    finally:
        v.salir()


def test_globo_tocado_abre_el_dialogo(qapp, ruta_cfg):
    a = ActualizadorFalso()
    v, s = _ventana(ruta_cfg, a)
    try:
        assert esperar(lambda: v.globos, 10)
        v.bandeja.tipo_ultimo_globo = "actualizacion"
        v.bandeja.icono.messageClicked.emit()
        assert v.dialogo_actualizacion is not None
        v.dialogo_actualizacion.reject()
        # Un globo de otra cosa (por ejemplo un problema) no abre el diálogo.
        assert esperar(lambda: v.dialogo_actualizacion is None)
        v.bandeja.tipo_ultimo_globo = ""
        v.bandeja.icono.messageClicked.emit()
        assert v.dialogo_actualizacion is None
    finally:
        v.salir()


def test_casilla_desactivada_no_revisa_sola_pero_el_boton_anda(qapp, ruta_cfg):
    contrato.guardar_config(contrato.Config(avisar_actualizaciones=False), ruta_cfg)
    a = ActualizadorFalso()
    v, s = _ventana(ruta_cfg, a)
    try:
        v.show()
        assert v.check_actualizaciones.text() == "Avisarme cuando haya una versión nueva"
        assert not v.check_actualizaciones.isChecked()
        esperar(lambda: False, 0.5)
        assert a.revisiones == 0 and v.aviso_actualizacion.isHidden()
        d = v.abrir_ayuda()
        assert d.boton_buscar.isVisible() and d.boton_buscar.text() == "Buscar actualizaciones"
        d.boton_buscar.click()
        assert esperar(lambda: v.dialogo_actualizacion is not None, 10)
        assert a.revisiones == 1
        assert d.resultado_busqueda.text() == "Hay una versión nueva: la 1.2.0."
        assert v.aviso_actualizacion.isHidden()      # con la casilla apagada, no hay cartel
        v.dialogo_actualizacion.reject()
        # Se vuelve a marcar: se guarda y aparecen los avisos.
        v.check_actualizaciones.click()
        assert contrato.cargar_config(ruta_cfg).avisar_actualizaciones is True
        assert esperar(lambda: not v.aviso_actualizacion.isHidden(), 10)
        # Se desmarca: se esconden.
        v.check_actualizaciones.click()
        assert contrato.cargar_config(ruta_cfg).avisar_actualizaciones is False
        assert v.aviso_actualizacion.isHidden()
        assert not any("Actualizar a la versión" in t for t in _textos_menu(v))
    finally:
        v.salir()


def test_boton_buscar_ya_tenes_la_ultima_y_sin_internet(qapp, ruta_cfg):
    a = ActualizadorFalso(act.Resultado(act.AL_DIA))
    v, s = _ventana(ruta_cfg, a)
    try:
        assert esperar(lambda: a.revisiones == 1 and not v.revisor.ocupado, 10)
        d = v.abrir_ayuda()
        d.boton_buscar.click()
        assert esperar(lambda: d.resultado_busqueda.text() == "Ya tenés la última versión (1.1.0).", 10)
        assert d.boton_buscar.isEnabled() and v.dialogo_actualizacion is None
        a.resultado = act.Resultado(act.ERROR, detalle="sin internet")
        d.boton_buscar.click()
        assert esperar(lambda: d.resultado_busqueda.text() ==
                       "No pude revisar. Fijate si hay internet y probá de nuevo.", 10)
    finally:
        v.salir()


def test_boton_buscar_ofrece_la_version_aunque_se_haya_dicho_no_avisar(qapp, ruta_cfg):
    a = ActualizadorFalso()
    v, s = _ventana(ruta_cfg, a)
    try:
        assert esperar(lambda: not v.aviso_actualizacion.isHidden(), 10)
        v.abrir_actualizacion().boton_no_avisar.click()
        assert esperar(lambda: v.dialogo_actualizacion is None)
        d = v.abrir_ayuda()
        d.boton_buscar.click()
        assert esperar(lambda: v.dialogo_actualizacion is not None, 10)
        assert v.aviso_actualizacion.isHidden()
    finally:
        v.salir()


def test_revision_automatica_que_falla_no_muestra_nada(qapp, ruta_cfg):
    a = ActualizadorFalso(act.Resultado(act.ERROR, detalle="sin internet"))
    reloj = Reloj()
    v, s = _ventana(ruta_cfg, a, reloj=reloj)
    try:
        assert esperar(lambda: a.revisiones == 1 and not v.revisor.ocupado, 10)
        esperar(lambda: False, 0.2)
        assert v.aviso_actualizacion.isHidden() and v.globos == []
        assert not any("Actualizar a la versión" in t for t in _textos_menu(v))
        # Se reintenta en la próxima (una hora después), también en silencio.
        reloj.t += 3600
        v._tic_revision()
        assert esperar(lambda: a.revisiones == 2, 10)
    finally:
        v.salir()


def test_copia_no_instalada_avisa_pero_no_ofrece_actualizar(qapp, ruta_cfg):
    a = ActualizadorFalso(instalada_ok=False)
    v, s = _ventana(ruta_cfg, a)
    try:
        assert esperar(lambda: not v.aviso_actualizacion.isHidden(), 10)
        d = v.abrir_actualizacion()
        assert not d.boton_actualizar.isVisible()
        assert d.nota.text() == ("Esta copia de Lepton Supress no se instaló con el instalador, "
                                 "así que no se puede actualizar sola.")
        assert "Arregla el micrófono." in d.novedades.text()
        d.actualizar_ahora()              # ni aunque se llame igual
        esperar(lambda: False, 0.2)
        assert a.lanzados == []
    finally:
        v.salir()


def test_la_app_real_sin_instalar_no_puede_actualizarse():
    # Desde el .venv de desarrollo no está instalada.
    assert act.Actualizador().puede_actualizar() is False
    assert act.Actualizador().carpeta_instalacion() is None
    with pytest.raises(act.ErrorDescarga):
        act.Actualizador().lanzar("C:\\no\\existe.exe", nueva_falsa().publicada)


def test_actualizar_ahora_baja_y_abre_el_instalador(qapp, ruta_cfg):
    a = ActualizadorFalso()
    v, s = _ventana(ruta_cfg, a)
    try:
        assert esperar(lambda: not v.aviso_actualizacion.isHidden(), 10)
        d = v.abrir_actualizacion()
        d.boton_actualizar.click()
        assert d.paginas.currentIndex() in (1, 2)
        assert esperar(lambda: d.paginas.currentIndex() == 2, 10)
        assert a.lanzados == [("C:\\falso\\a.exe", "1.2.0")]
        assert d.etiqueta_final.text() == actualizar.LISTO
        assert d.barra.value() == 1000
    finally:
        v.salir()


def test_descarga_danada_avisa_y_no_abre_nada(qapp, ruta_cfg):
    a = ActualizadorFalso()
    a.error_descarga = act.DESCARGA_DANADA
    v, s = _ventana(ruta_cfg, a)
    try:
        assert esperar(lambda: not v.aviso_actualizacion.isHidden(), 10)
        d = v.abrir_actualizacion()
        d.boton_actualizar.click()
        assert esperar(lambda: d.paginas.currentIndex() == 2, 10)
        assert d.etiqueta_final.text() == "La descarga llegó incompleta o dañada. Probá de nuevo más tarde."
        assert a.lanzados == []
        assert v.situacion in ("pasa", "apagado", "preparando")     # la app sigue andando
    finally:
        v.salir()


def test_cancelar_la_descarga(qapp, ruta_cfg):
    a = ActualizadorFalso()
    a.frenar.set()
    v, s = _ventana(ruta_cfg, a)
    try:
        assert esperar(lambda: not v.aviso_actualizacion.isHidden(), 10)
        d = v.abrir_actualizacion()
        d.boton_actualizar.click()
        assert d.boton_cancelar.text() == "Cancelar"
        d.boton_cancelar.click()
        assert esperar(lambda: a.cancelados == ["1.2.0"] and v.dialogo_actualizacion is None, 10)
        assert a.lanzados == []
    finally:
        v.salir()


def test_la_demostracion_no_revisa_sola(qapp, ruta_cfg):
    a = ActualizadorFalso()
    v, s = _ventana(ruta_cfg, a, demostracion=True)
    try:
        esperar(lambda: False, 0.5)
        assert a.revisiones == 0
    finally:
        v.salir()


def test_sin_actualizador_no_hay_boton_ni_revision(qapp, ruta_cfg):
    from lepton_supress.ui.ventana import VentanaPrincipal
    s = simulado.ServicioSimulado("normal", segundos_carga=0.2)
    v = VentanaPrincipal(s, ruta_config=ruta_cfg, usar_bandeja=False, intervalo_estado=0.05)
    try:
        d = v.abrir_ayuda()
        assert not d.boton_buscar.isVisibleTo(d)
        assert v.abrir_actualizacion() is None
    finally:
        v.salir()


def test_espera_inicial_antes_de_revisar(qapp, ruta_cfg):
    from lepton_supress.ui import ventana as modulo
    a = ActualizadorFalso()
    v, s = _ventana(ruta_cfg, a)
    v.salir()
    # Por defecto: un minuto después de abrir; con --bandeja, después de la espera inicial.
    s2 = simulado.ServicioSimulado("normal")
    w = modulo.VentanaPrincipal(s2, ruta_config=ruta_cfg, usar_bandeja=False, actualizador=a)
    try:
        assert w._temporizador_primera_revision.interval() == 60_000
    finally:
        w.salir()
    s3 = simulado.ServicioSimulado("normal")
    w = modulo.VentanaPrincipal(s3, ruta_config=ruta_cfg, usar_bandeja=False, actualizador=a,
                                arranque_bandeja=True)
    try:
        assert w._temporizador_primera_revision.interval() == 120_000
        assert w._tic_actualizaciones.interval() == 3_600_000
    finally:
        w.salir()


# ======================================================================
# Micrófono con el número USB cambiado ("3- Jabra" -> el que está ahora)
# ======================================================================
JABRA_GUARDADO = "Micrófono de auriculares (3- Jabra Evolve2 30)"


def test_selector_y_bandeja_marcan_el_microfono_encontrado(qapp, ruta_cfg):
    contrato.guardar_config(contrato.Config(microfono=JABRA_GUARDADO), ruta_cfg)
    v, s = _ventana(ruta_cfg, None)
    try:
        assert esperar(lambda: v.dispositivos is not None and v.combo_micro.count() > 1)
        textos = [v.combo_micro.itemText(i) for i in range(v.combo_micro.count())]
        assert not any("no conectado" in t for t in textos)
        assert v.combo_micro.currentData() == simulado.JABRA
        assert v.combo_micro.currentText() == "Auriculares Jabra"
        assert esperar(lambda: len(v.bandeja.acciones_microfono) > 1)
        assert v.bandeja.microfono_tildado() == simulado.JABRA
        assert not any("no conectado" in a.text() for a in v.bandeja.acciones_microfono)
        assert sum(1 for a in v.bandeja.acciones_microfono if a.isChecked()) == 1
        # La elección guardada no se reescribe sola.
        assert v.cfg.microfono == JABRA_GUARDADO
        assert contrato.cargar_config(ruta_cfg).microfono == JABRA_GUARDADO
        assert v.microfono_en_uso() in ("Auriculares Jabra",)
    finally:
        v.salir()


def test_microfono_que_de_verdad_no_esta_sigue_como_no_conectado(qapp, ruta_cfg):
    contrato.guardar_config(contrato.Config(microfono="Micrófono viejo USB"), ruta_cfg)
    v, s = _ventana(ruta_cfg, None)
    try:
        assert esperar(lambda: v.dispositivos is not None and v.combo_micro.count() > 1)
        assert v.combo_micro.currentText() == "Micrófono viejo USB (no conectado)"
        assert esperar(lambda: len(v.bandeja.acciones_microfono) > 1)
        assert v.bandeja.microfono_tildado() == "Micrófono viejo USB"
        assert any(a.text() == "Micrófono viejo USB (no conectado)" and a.isChecked()
                   for a in v.bandeja.acciones_microfono)
    finally:
        v.salir()
