"""Pruebas del arranque, la bandeja, la instancia única y el simulado."""

import inspect
import os
import subprocess
import sys
import time
import types
import uuid

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication, QMessageBox

from lepton_supress import contrato
from lepton_supress.ui import simulado
from lepton_supress.ui.instancia import InstanciaUnica

from ayudas_ui import esperar


# ----------------------------------------------------------------------
# Simulado
# ----------------------------------------------------------------------
def test_simulado_cumple_el_contrato():
    for nombre, miembro in inspect.getmembers(contrato.ServicioAudio, inspect.isfunction):
        if nombre.startswith("_"):
            continue
        propio = getattr(simulado.ServicioSimulado, nombre)
        esperado = list(inspect.signature(miembro).parameters)
        assert list(inspect.signature(propio).parameters) == esperado, nombre


def test_simulado_carga_y_limpia():
    s = simulado.ServicioSimulado(segundos_carga=0.2)
    assert not s.estado().activo
    s.iniciar(contrato.Config())
    assert s.estado().cargando
    assert esperar(lambda: s.estado().activo and not s.estado().cargando, 2)
    e = s.estado()
    assert e.nivel_entrada_db > -120 and e.latencia_ms > 0
    s.detener()
    assert not s.estado().activo
    s.cerrar()


def test_simulado_segunda_calibracion_termina_con_error():
    s = simulado.ServicioSimulado(factor_tiempo=0.05)
    resultados = []
    s.calibrar(contrato.Config(), 20.0, None, lambda n, e: resultados.append((n, e)))
    s.calibrar(contrato.Config(), 20.0, None, lambda n, e: resultados.append((n, e)))
    assert esperar(lambda: len(resultados) == 2, 5)
    assert (None, simulado.ERROR_CALIBRACION_EN_CURSO) in resultados
    assert (-24.5, None) in resultados
    s.cerrar()


def test_simulado_activo_mientras_carga():
    s = simulado.ServicioSimulado(segundos_carga=5)
    s.iniciar(contrato.Config())
    e = s.estado()
    assert e.activo and e.cargando
    s.cerrar()


# ----------------------------------------------------------------------
# Instancia única
# ----------------------------------------------------------------------
def test_instancia_unica(qapp):
    """La segunda instancia (otro proceso) le pide a la primera que se muestre."""
    nombre = f"LeptonSupressPrueba-{uuid.uuid4().hex[:8]}"
    primera = InstanciaUnica(nombre)
    assert not primera.avisar_a_la_otra(200)     # no hay otra todavía
    assert primera.escuchar()
    pedidos = []
    primera.pedido_mostrar.connect(lambda: pedidos.append(True))

    raiz = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
    codigo = (
        "import sys; sys.path.insert(0, sys.argv[2]);"
        "from PySide6.QtCore import QCoreApplication;"
        "from lepton_supress.ui.instancia import InstanciaUnica;"
        "app = QCoreApplication([]);"
        "print('OTRA' if InstanciaUnica(sys.argv[1]).avisar_a_la_otra(3000) else 'SOLA')"
    )
    proceso = subprocess.Popen([sys.executable, "-c", codigo, nombre, raiz],
                               stdout=subprocess.PIPE, text=True)
    try:
        assert esperar(lambda: proceso.poll() is not None, 20)
        assert proceso.stdout.read().strip() == "OTRA"
        assert esperar(lambda: pedidos == [True], 3)
    finally:
        if proceso.poll() is None:
            proceso.kill()
        proceso.wait()
        primera.cerrar()


# ----------------------------------------------------------------------
# Bandeja
# ----------------------------------------------------------------------
def test_cerrar_ventana_queda_en_bandeja(qapp, ruta_cfg, tmp_path):
    from lepton_supress.ui.ventana import VentanaPrincipal
    s = simulado.ServicioSimulado(segundos_carga=0.1)
    v = VentanaPrincipal(s, ruta_config=ruta_cfg, usar_bandeja=True, intervalo_estado=0.05)
    mensajes = []
    v.bandeja.mensaje = lambda titulo, texto, problema=False: mensajes.append(titulo)
    terminado = []
    v.terminado.connect(lambda: terminado.append(True))
    try:
        v.show()
        v.close()
        assert not v.isVisible() and not terminado        # sigue viva
        assert len(mensajes) == 1                          # avisa la primera vez
        assert os.path.exists(os.path.join(str(tmp_path), "ventana.json"))
        v.show()
        v.close()
        assert len(mensajes) == 1                          # no vuelve a avisar

        # Menú de la bandeja: encender / apagar.
        assert v.bandeja.accion_alternar.text() == "Limpiar mi micrófono"
        assert esperar(lambda: v.bandeja.accion_alternar.isEnabled())
        assert not v.bandeja.accion_alternar.isChecked()
        v.bandeja.accion_alternar.trigger()
        assert v.encendido
        assert v.bandeja.accion_alternar.isChecked()
        assert esperar(lambda: v.bandeja.variante == "limpiando")
        assert v.bandeja.icono.toolTip().startswith("Lepton Supress — Limpiando · ")
        v.bandeja.accion_alternar.trigger()
        assert not v.encendido and not v.bandeja.accion_alternar.isChecked()

        # Abrir.
        v.bandeja.accion_abrir.trigger()
        assert v.isVisible()

        # Salir: detiene y cierra el servicio.
        v.bandeja.accion_salir.trigger()
        assert terminado == [True]
        assert s.cerrado
        assert [c[0] for c in s.llamadas][-2:] == ["detener", "cerrar"]
    finally:
        v.salir()


# ----------------------------------------------------------------------
# Arranque
# ----------------------------------------------------------------------
def test_crear_servicio_real_sin_modulo_da_error_claro(monkeypatch):
    from lepton_supress import app
    falso = types.ModuleType("lepton_supress.audio")    # sin ClienteServicio
    monkeypatch.setitem(sys.modules, "lepton_supress.audio", falso)
    servicio, error = app.crear_servicio(simulado=False)
    assert servicio is None
    assert "ClienteServicio" in error


def test_crear_servicio_simulado():
    from lepton_supress import app
    servicio, error = app.crear_servicio(simulado=True, escenario="sin_cable")
    assert error is None
    assert isinstance(servicio, simulado.ServicioSimulado)
    assert servicio.escenario == "sin_cable"
    servicio.cerrar()


def test_main_sin_servicio_real_muestra_error_y_termina(qapp, monkeypatch):
    from lepton_supress import app
    from lepton_supress.ui import instancia
    monkeypatch.setattr(instancia, "nombre_canal", lambda: f"LSPrueba-{uuid.uuid4().hex[:8]}")
    monkeypatch.setitem(sys.modules, "lepton_supress.audio", types.ModuleType("lepton_supress.audio"))
    mostrados = []

    def exec_falso(caja):
        mostrados.append((caja.text(), caja.detailedText()))
        return 0

    monkeypatch.setattr(QMessageBox, "exec", exec_falso)
    codigo = app.main(["lepton_supress"])
    assert codigo == 1
    assert mostrados and "servicio de audio" in mostrados[0][0]
    assert "ClienteServicio" in mostrados[0][1]


def test_main_simulado_abre_y_sale(qapp, monkeypatch, appdata_temporal):
    from lepton_supress import app
    from lepton_supress.ui import instancia
    from lepton_supress.ui.ventana import VentanaPrincipal
    monkeypatch.setattr(instancia, "nombre_canal", lambda: f"LSPrueba-{uuid.uuid4().hex[:8]}")
    vistas = []

    def cerrar_luego():
        for w in QApplication.topLevelWidgets():
            if isinstance(w, VentanaPrincipal) and w.isVisible():
                vistas.append(w.windowTitle())
                w.salir()
                return
        QTimer.singleShot(50, cerrar_luego)

    QTimer.singleShot(100, cerrar_luego)
    codigo = app.main(["lepton_supress", "--simulado"])
    assert codigo == 0
    assert vistas == ["Lepton Supress (demostración)"]


# ----------------------------------------------------------------------
# Cerrar desde afuera: python -m lepton_supress --salir (para el instalador)
# ----------------------------------------------------------------------
RAIZ_PROYECTO = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))


def _entorno(appdata, canal):
    """Entorno de un proceso aparte: sin ventanas reales, datos y canal propios."""
    from lepton_supress.ui.instancia import VARIABLE_CANAL
    env = dict(os.environ)
    env["QT_QPA_PLATFORM"] = "offscreen"
    env["APPDATA"] = str(appdata)
    env[VARIABLE_CANAL] = canal
    env["PYTHONPATH"] = RAIZ_PROYECTO
    return env


def _terminar(proceso):
    if proceso.poll() is None:
        proceso.kill()
    proceso.wait(timeout=10)


def test_salir_sin_instancia_abierta_termina_enseguida(tmp_path):
    canal = f"LSPrueba-{uuid.uuid4().hex[:8]}"
    t0 = time.monotonic()
    r = subprocess.run([sys.executable, "-m", "lepton_supress", "--salir"],
                       env=_entorno(tmp_path, canal), cwd=RAIZ_PROYECTO,
                       capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stderr
    assert time.monotonic() - t0 < 15          # incluye arrancar Python
    # No abrió la app: ni siquiera creó su carpeta de datos.
    assert not os.path.exists(os.path.join(str(tmp_path), "LeptonSupress"))


def test_salir_cierra_la_app_abierta(qapp, tmp_path):
    canal = f"LSPrueba-{uuid.uuid4().hex[:8]}"
    env = _entorno(tmp_path, canal)
    app = subprocess.Popen([sys.executable, "-m", "lepton_supress", "--simulado"],
                           env=env, cwd=RAIZ_PROYECTO,
                           stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    try:
        sonda = InstanciaUnica(canal)
        assert esperar(lambda: sonda.hay_otra(200) or app.poll() is not None, 60)
        assert app.poll() is None, app.stderr.read()

        t0 = time.monotonic()
        r = subprocess.run([sys.executable, "-m", "lepton_supress", "--salir"],
                           env=env, cwd=RAIZ_PROYECTO,
                           capture_output=True, text=True, timeout=60)
        assert r.returncode == 0, r.stderr
        assert app.wait(timeout=15) == 0           # la app terminó sola, prolija
        assert time.monotonic() - t0 < 25
        # Hizo lo mismo que "Salir": guardó la configuración (la de la demostración).
        assert os.path.exists(os.path.join(str(tmp_path), "LeptonSupress", "simulado",
                                           "config_simulado.json"))
        assert "Traceback" not in app.stderr.read()
    finally:
        _terminar(app)


def test_pedir_salir_avisa_si_no_logra_cerrarla(qapp, tmp_path):
    """Una instancia que contesta pero no se cierra -> False (y --salir daría 1)."""
    canal = f"LSPrueba-{uuid.uuid4().hex[:8]}"
    codigo = (
        "from PySide6.QtCore import QCoreApplication, QTimer;"
        "from lepton_supress.ui.instancia import InstanciaUnica;"
        "app = QCoreApplication([]);"
        "i = InstanciaUnica(); i.escuchar();"     # ignora el pedido de salir
        "QTimer.singleShot(30000, app.quit); app.exec()"
    )
    terca = subprocess.Popen([sys.executable, "-c", codigo], env=_entorno(tmp_path, canal),
                             cwd=RAIZ_PROYECTO)
    try:
        sonda = InstanciaUnica(canal)
        assert esperar(lambda: sonda.hay_otra(200), 30)
        t0 = time.monotonic()
        assert sonda.pedir_salir(espera_s=1.5) is False
        assert time.monotonic() - t0 < 6
        assert terca.poll() is None
    finally:
        _terminar(terca)


def test_main_salir_devuelve_error_si_no_cierra(monkeypatch):
    from lepton_supress import app
    from lepton_supress.ui import instancia
    monkeypatch.setattr(instancia.InstanciaUnica, "pedir_salir", lambda self, espera_s: False)
    assert app.main(["lepton_supress", "--salir"]) == 1
    monkeypatch.setattr(instancia.InstanciaUnica, "pedir_salir", lambda self, espera_s: None)
    assert app.main(["lepton_supress", "--salir"]) == 0
    monkeypatch.setattr(instancia.InstanciaUnica, "pedir_salir", lambda self, espera_s: True)
    assert app.main(["lepton_supress", "--salir"]) == 0


# ----------------------------------------------------------------------
# Demostración (--simulado): no toca la configuración real y se nota
# ----------------------------------------------------------------------
def test_ruta_config_de_la_demostracion_es_aparte(appdata_temporal):
    from lepton_supress import app
    assert app.ruta_config_para(False) is None          # la real, la de siempre
    ruta = app.ruta_config_para(True)
    assert ruta == os.path.join(str(appdata_temporal), "LeptonSupress", "simulado",
                                "config_simulado.json")
    assert ruta != contrato.ruta_config()


def test_simulado_no_cambia_la_configuracion_real(qapp, tmp_path):
    canal = f"LSPrueba-{uuid.uuid4().hex[:8]}"
    env = _entorno(tmp_path, canal)
    carpeta_real = os.path.join(str(tmp_path), "LeptonSupress")
    os.makedirs(carpeta_real)
    real = os.path.join(carpeta_real, "config.json")
    contrato.guardar_config(contrato.Config(modo=contrato.MODO_RUIDO), real)
    with open(real, "rb") as f:
        antes = f.read()
    marca = os.path.getmtime(real)

    app_demo = subprocess.Popen([sys.executable, "-m", "lepton_supress", "--simulado"],
                                env=env, cwd=RAIZ_PROYECTO,
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    try:
        sonda = InstanciaUnica(canal)
        assert esperar(lambda: sonda.hay_otra(200) or app_demo.poll() is not None, 60)
        assert app_demo.poll() is None, app_demo.stderr.read()
        r = subprocess.run([sys.executable, "-m", "lepton_supress", "--salir"],
                           env=env, cwd=RAIZ_PROYECTO, capture_output=True, text=True, timeout=60)
        assert r.returncode == 0
        assert app_demo.wait(timeout=15) == 0
    finally:
        _terminar(app_demo)
    with open(real, "rb") as f:
        assert f.read() == antes                      # la real quedó igual
    assert os.path.getmtime(real) == marca
    assert not os.path.exists(os.path.join(carpeta_real, "ventana.json"))
    assert os.path.exists(os.path.join(carpeta_real, "simulado", "config_simulado.json"))


def test_cartel_de_demostracion_solo_en_simulado(qapp, ruta_cfg):
    from lepton_supress.ui.ventana import VentanaPrincipal
    demo = VentanaPrincipal(simulado.ServicioSimulado(), ruta_config=ruta_cfg,
                            usar_bandeja=False, demostracion=True)
    normal = VentanaPrincipal(simulado.ServicioSimulado(), ruta_config=ruta_cfg,
                              usar_bandeja=False)
    try:
        demo.show()
        normal.show()
        assert not demo.aviso_demo.isHidden()
        assert demo.aviso_demo.titulo.text() == "DEMOSTRACIÓN: no usa tu micrófono."
        assert "inventados" in demo.aviso_demo.texto.text()
        assert demo.windowTitle() == "Lepton Supress (demostración)"
        assert normal.aviso_demo.isHidden()
        assert normal.windowTitle() == "Lepton Supress"
    finally:
        demo.salir()
        normal.salir()
