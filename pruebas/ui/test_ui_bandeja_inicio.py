"""Pruebas de: ícono y colores de Lepton, menú de la bandeja (cambiar el
micrófono), inicio automático con Windows y arranque con --bandeja.

El inicio automático se prueba en una subclave TEMPORAL de pruebas del
registro (ver conftest.registro_de_pruebas); nunca en la clave Run real.
"""

import os
import re
import subprocess
import sys
import uuid
import winreg

import pytest
from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication, QSystemTrayIcon

from lepton_supress import contrato
from lepton_supress.contrato import MODO_RUIDO, MODO_RUIDO_Y_VOCES
from lepton_supress.ui import estilo, inicio_windows, simulado
from lepton_supress.ui.icono import VARIANTES, dibujar

from ayudas_ui import esperar

RAIZ = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
CARPETA_UI = os.path.join(RAIZ, "lepton_supress", "ui")


class RelojFalso:
    """Reloj de la espera del arranque con Windows que solo avanza cuando la prueba
    lo pide: así las pruebas no dependen de lo rápida que esté la PC."""

    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t

    def avanzar(self, segundos):
        self.t += segundos


def _listados(s):
    return sum(1 for c in s.llamadas if c[0] == "listar_dispositivos")


def _iniciados(s):
    return sum(1 for c in s.llamadas if c[0] == "iniciar")


def _ventana(qapp, ruta_cfg, escenario="normal", bandeja=True, **kw):
    from lepton_supress.ui.ventana import VentanaPrincipal
    opciones = {k: kw.pop(k) for k in list(kw) if k in ("nombre_virtual", "listas_vacias")}
    s = simulado.ServicioSimulado(escenario, segundos_carga=0.2, segundos_hasta_falla=0.2,
                                  factor_tiempo=0.02, **opciones)
    v = VentanaPrincipal(s, ruta_config=ruta_cfg, usar_bandeja=bandeja,
                         intervalo_estado=0.05, **kw)
    if v.bandeja is not None:
        v.globos = []
        v.bandeja.mensaje = lambda t, x, problema=False: v.globos.append((t, x, problema))
    return v, s


# ----------------------------------------------------------------------
# Ícono
# ----------------------------------------------------------------------
def _colores(pm):
    img = pm.toImage()
    return [img.pixelColor(x, y) for y in range(img.height()) for x in range(img.width())]


def _hay(colores, cond):
    return sum(1 for c in colores if c.alpha() > 200 and cond(c))


def test_variantes_del_icono_se_distinguen_a_16_px(qapp):
    verde = lambda c: c.green() > 140 and c.red() < 90 and c.blue() < 120      # noqa: E731
    rojo = lambda c: c.red() > 170 and c.green() < 80 and c.blue() < 80        # noqa: E731
    ambar = lambda c: c.red() > 190 and 120 < c.green() < 190 and c.blue() < 60  # noqa: E731
    azul = lambda c: c.blue() > 80 and c.red() < 30                            # noqa: E731
    cols = {v: _colores(dibujar(16, v)) for v in VARIANTES}
    assert _hay(cols["limpiando"], verde) >= 6
    assert _hay(cols["error"], rojo) >= 6
    assert _hay(cols["aviso"], ambar) >= 6
    for v in ("normal", "apagado"):
        assert _hay(cols[v], verde) == _hay(cols[v], rojo) == _hay(cols[v], ambar) == 0
    assert _hay(cols["normal"], azul) > 40          # azul Lepton
    assert _hay(cols["apagado"], azul) == 0         # gris: se nota apagado
    # Todas las medidas se dibujan (nada vacío).
    for t in (16, 20, 24, 32, 48, 256):
        for v in VARIANTES:
            img = dibujar(t, v).toImage()
            assert img.pixelColor(t // 2, t // 2).alpha() == 255, (t, v)


def test_ico_tiene_todas_las_medidas(qapp):
    from PySide6.QtGui import QImageReader
    r = QImageReader(os.path.join(RAIZ, "recursos", "icono.ico"))
    assert r.imageCount() >= 6


# ----------------------------------------------------------------------
# Colores: un solo lugar y contraste AA
# ----------------------------------------------------------------------
def test_no_hay_colores_sueltos_fuera_de_estilo():
    patron = re.compile(r"#[0-9A-Fa-f]{6}\b|QColor\(\s*\"[a-z]+\"|Qt\.(white|black)\b")
    malos = []
    for nombre in os.listdir(CARPETA_UI):
        if nombre.endswith(".py") and nombre != "estilo.py":
            with open(os.path.join(CARPETA_UI, nombre), encoding="utf-8") as f:
                for n, linea in enumerate(f, 1):
                    if patron.search(linea):
                        malos.append(f"{nombre}:{n}: {linea.strip()}")
    assert not malos, "\n".join(malos)


def _luminancia(h):
    h = h.lstrip("#")
    c = [int(h[i:i + 2], 16) / 255 for i in (0, 2, 4)]
    c = [x / 12.92 if x <= 0.03928 else ((x + 0.055) / 1.055) ** 2.4 for x in c]
    return 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2]


def _contraste(a, b):
    la, lb = sorted([_luminancia(a), _luminancia(b)], reverse=True)
    return (la + 0.05) / (lb + 0.05)


def test_contraste_aa_de_los_textos():
    pares = [
        (estilo.TEXTO, estilo.FONDO), (estilo.TEXTO, estilo.TARJETA),
        (estilo.TEXTO_SUAVE, estilo.FONDO), (estilo.TEXTO_SUAVE, estilo.TARJETA),
        (estilo.ACENTO, estilo.TARJETA), (estilo.ACENTO, estilo.FONDO),
        (estilo.BLANCO, estilo.ACENTO), (estilo.BLANCO, estilo.ACENTO_OSCURO),
        (estilo.CABECERA_TEXTO, estilo.CABECERA_HASTA),
        (estilo.CABECERA_TEXTO_SUAVE, estilo.CABECERA_HASTA),
        (estilo.MARINO, estilo.TARJETA),
        (estilo.VERDE, estilo.TARJETA), (estilo.AMBAR, estilo.TARJETA),
        (estilo.NARANJA, estilo.TARJETA), (estilo.ROJO, estilo.TARJETA),
        (estilo.GRIS, estilo.TARJETA),
    ]
    for fondo, borde, texto in (estilo.AVISO_ERROR, estilo.AVISO_ALERTA,
                                estilo.AVISO_INFO, estilo.AVISO_DEMO):
        pares.append((texto, fondo))
    for texto, fondo in pares:
        assert _contraste(texto, fondo) >= 4.5, (texto, fondo)


def test_paleta_de_lepton_en_la_interfaz():
    assert estilo.ACENTO == estilo.AZUL_LEPTON == "#035B9A"
    assert estilo.MARINO == "#00355F"
    assert estilo.INTERRUPTOR_ENCENDIDO == estilo.AZUL_LEPTON
    assert estilo.VERDE != estilo.ACENTO           # verde queda para "limpiando"
    assert estilo.AVISO_DEMO[1] not in (estilo.ACENTO, estilo.MARINO)   # demo inconfundible


# ----------------------------------------------------------------------
# Menú de la bandeja
# ----------------------------------------------------------------------
def _textos(menu):
    return [a.text() for a in menu.actions() if not a.isSeparator()]


def test_menu_de_la_bandeja_textos(qapp, ruta_cfg):
    v, s = _ventana(qapp, ruta_cfg)
    try:
        assert esperar(lambda: v.dispositivos is not None)
        b = v.bandeja
        assert _textos(b.menu) == ["Abrir Lepton Supress", "Limpiar mi micrófono",
                                   "Mi micrófono", "Qué limpiar de mi voz", "Salir"]
        assert b.accion_alternar.isCheckable()
        assert esperar(lambda: len(b.acciones_microfono) > 1)
        assert _textos(b.menu_microfono) == [
            "Automático (el que usa Windows)", "Micrófono de la PC", "Auriculares Jabra",
            "NVIDIA Broadcast (no recomendado)", "Krisp Microphone (no recomendado)",
            "Actualizar lista"]
        assert _textos(b.menu_modo) == ["Solo ruido", "Ruido y voces de fondo"]
        assert b.accion_ruido.isChecked()
        assert b.microfono_tildado() is None          # Automático
        assert b.acciones_microfono[0].isChecked()
    finally:
        v.salir()


def test_el_cable_virtual_no_aparece_como_microfono(qapp, ruta_cfg):
    v, s = _ventana(qapp, ruta_cfg, nombre_virtual="Lepton Supress")
    try:
        assert esperar(lambda: v.dispositivos is not None)
        # El servicio sí lo lista (renombrado), pero ni la bandeja ni la ventana lo ofrecen.
        assert any(m.cable_virtual for m in v.dispositivos.microfonos)
        en_bandeja = " ".join(_textos(v.bandeja.menu_microfono))
        en_ventana = [v.combo_micro.itemText(i) for i in range(v.combo_micro.count())]
        for texto in [en_bandeja] + en_ventana:
            assert "VB-Audio" not in texto and "CABLE" not in texto
        assert "Lepton Supress" not in en_bandeja
    finally:
        v.salir()


def test_elegir_microfono_desde_la_bandeja_igual_que_en_la_ventana(qapp, ruta_cfg):
    v, s = _ventana(qapp, ruta_cfg)
    try:
        assert esperar(lambda: len(v.bandeja.acciones_microfono) > 1)
        v.encender()
        assert esperar(lambda: v.situacion == "limpiando")
        jabra = "Micrófono de auriculares (Jabra Evolve2 30)"
        accion = next(a for a in v.bandeja.acciones_microfono if a.data() == jabra)
        accion.trigger()
        # Guarda, aplica y la ventana queda sincronizada.
        assert v.cfg.microfono == jabra
        assert contrato.cargar_config(ruta_cfg).microfono == jabra
        assert v.combo_micro.currentData() == jabra
        assert esperar(lambda: any(c[0] == "aplicar" and c[1].microfono == jabra
                                   for c in s.llamadas))
        assert v.bandeja.microfono_tildado() == jabra
        assert esperar(lambda: "Auriculares Jabra" in v.bandeja.icono.toolTip())
        assert v.bandeja.icono.toolTip() == "Lepton Supress — Limpiando · Auriculares Jabra"

        # Al revés: elegir en la ventana tilda en la bandeja.
        i = v.combo_micro.findData(None)
        v.combo_micro.setCurrentIndex(i)
        v.combo_micro.activated.emit(i)
        assert v.cfg.microfono is None
        assert v.bandeja.microfono_tildado() is None
        assert v.bandeja.acciones_microfono[0].isChecked()
    finally:
        v.salir()


def test_abrir_el_menu_refresca_la_lista_sin_trabar(qapp, ruta_cfg):
    v, s = _ventana(qapp, ruta_cfg)
    try:
        assert esperar(lambda: v.dispositivos is not None)
        antes = sum(1 for c in s.llamadas if c[0] == "listar_dispositivos")
        v.bandeja.menu.aboutToShow.emit()
        assert esperar(lambda: sum(1 for c in s.llamadas if c[0] == "listar_dispositivos") > antes)
        antes = sum(1 for c in s.llamadas if c[0] == "listar_dispositivos")
        v.bandeja.accion_actualizar.trigger()
        assert esperar(lambda: sum(1 for c in s.llamadas if c[0] == "listar_dispositivos") > antes)
    finally:
        v.salir()


def test_lista_lenta_no_traba_el_menu(qapp, ruta_cfg):
    v, s = _ventana(qapp, ruta_cfg, escenario="lento")
    # Cada pedido al servicio tarda 3 s: si el menú esperara la lista, tardaría eso.
    # (Margen amplio para una PC cargada: menos de la mitad.)
    s.demora_metodos = 3.0
    try:
        import time
        t0 = time.monotonic()
        v.bandeja.menu.aboutToShow.emit()
        QApplication.processEvents()
        assert time.monotonic() - t0 < 1.5
    finally:
        v.salir()


def test_que_limpiar_desde_la_bandeja(qapp, ruta_cfg):
    v, s = _ventana(qapp, ruta_cfg)
    try:
        assert esperar(lambda: v.dispositivos is not None)
        assert not v.isVisible()
        # Sin calibrar: abre la ventana en la calibración.
        v.bandeja.accion_voces.trigger()
        assert v.cfg.modo == MODO_RUIDO_Y_VOCES
        assert v.radio_voces.isChecked()
        assert v.isVisible()
        assert v.asistente is not None
        v.asistente.reject()
        assert esperar(lambda: v.asistente is None)
        v.bandeja.accion_ruido.trigger()
        assert v.cfg.modo == MODO_RUIDO and v.radio_ruido.isChecked()
        assert contrato.cargar_config(ruta_cfg).modo == MODO_RUIDO
        # Elegir en la ventana tilda en la bandeja.
        v.radio_voces.click()
        assert v.bandeja.accion_voces.isChecked()
    finally:
        v.salir()


def test_texto_de_la_bandeja_y_iconos_por_situacion(qapp, ruta_cfg):
    v, s = _ventana(qapp, ruta_cfg, escenario="motor_caido")
    try:
        assert esperar(lambda: v.situacion == "pasa")
        assert v.bandeja.variante == "apagado"
        assert v.bandeja.icono.toolTip() == ("Lepton Supress — Apagado (tu voz pasa sin "
                                             "limpiar) · Micrófono de la PC")
        v.encender()
        assert esperar(lambda: v.situacion == "sin_limpiar", 5)
        assert v.bandeja.variante == "aviso"
    finally:
        v.salir()
    v, s = _ventana(qapp, ruta_cfg, escenario="sin_cable")
    try:
        assert esperar(lambda: v.dispositivos is not None)
        # Sin micrófono virtual no se puede tildar "Limpiar mi micrófono".
        assert not v.bandeja.accion_alternar.isEnabled()
    finally:
        v.salir()


def test_nombre_real_del_microfono_virtual_en_los_textos(qapp, ruta_cfg):
    v, s = _ventana(qapp, ruta_cfg, nombre_virtual="Lepton Supress", bandeja=False)
    try:
        v.encender()
        assert esperar(lambda: v.situacion == "limpiando")
        assert v.explicacion.text() == "En la llamada, elegí «Lepton Supress» como micrófono."
        d = v.abrir_ayuda()
        assert "elegir como micrófono «Lepton Supress»." in d.panel.pasos[2].text()
        assert "«Lepton Supress»" in d.panel.en_uso.text()
        d.close()
    finally:
        v.salir()
    v, s = _ventana(qapp, ruta_cfg, bandeja=False)      # sin renombrar
    try:
        v.encender()
        assert esperar(lambda: v.situacion == "limpiando")
        assert v.explicacion.text() == "En la llamada, elegí «CABLE Output» como micrófono."
    finally:
        v.salir()


# ----------------------------------------------------------------------
# Inicio automático con Windows (registro de PRUEBAS)
# ----------------------------------------------------------------------
def _valor_de_pruebas(base, clave, nombre="LeptonSupress"):
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, base + "\\" + clave) as k:
            return winreg.QueryValueEx(k, nombre)[0]
    except FileNotFoundError:
        return None


def _marcar_desactivado_por_windows(base):
    with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, base + "\\StartupApproved\\Run", 0,
                            winreg.KEY_SET_VALUE) as k:
        winreg.SetValueEx(k, "LeptonSupress", 0, winreg.REG_BINARY, bytes([3] + [0] * 11))


def test_las_pruebas_no_usan_la_clave_real(registro_de_pruebas):
    run, aprobado = inicio_windows.claves()
    assert run == registro_de_pruebas + "\\Run"
    assert "CurrentVersion" not in run and "CurrentVersion" not in aprobado


def test_proteccion_contra_claves_que_no_son_de_pruebas(monkeypatch):
    for malo in (r"Software\Microsoft\Windows\CurrentVersion", r"Software\LeptonSupress_pruebas"):
        monkeypatch.setenv(inicio_windows.VARIABLE_PRUEBAS, malo)
        with pytest.raises(RuntimeError):
            inicio_windows.claves()


def test_activar_y_desactivar(registro_de_pruebas, tmp_path):
    exe = str(tmp_path / "Program Files con espacios" / "python" / "LeptonSupress.exe")
    assert not inicio_windows.leer().activo
    estado = inicio_windows.activar(exe)
    assert estado.activo
    assert _valor_de_pruebas(registro_de_pruebas, "Run") == \
        f'"{exe}" -m lepton_supress --bandeja'
    # Desactivado desde el Administrador de tareas: se respeta.
    _marcar_desactivado_por_windows(registro_de_pruebas)
    estado = inicio_windows.leer()
    assert estado.registrado and estado.desactivado_por_windows and not estado.activo
    # Activar de nuevo desde la app saca esa marca.
    assert inicio_windows.activar(exe).activo
    assert _valor_de_pruebas(registro_de_pruebas, "StartupApproved\\Run") is None
    estado = inicio_windows.desactivar()
    assert not estado.registrado
    assert _valor_de_pruebas(registro_de_pruebas, "Run") is None


def test_activar_sin_instalacion_no_hace_nada(registro_de_pruebas):
    assert not inicio_windows.esta_instalada()        # corre desde el .venv de desarrollo
    with pytest.raises(inicio_windows.InicioNoDisponible):
        inicio_windows.activar()
    assert _valor_de_pruebas(registro_de_pruebas, "Run") is None


def test_criterio_de_instalada(monkeypatch, tmp_path):
    import lepton_supress
    exe = tmp_path / "LeptonSupress" / "python" / "LeptonSupress.exe"
    exe.parent.mkdir(parents=True)
    exe.write_bytes(b"")
    paquete = tmp_path / "LeptonSupress" / "app" / "lepton_supress" / "__init__.py"
    monkeypatch.setattr(sys, "executable", str(exe))
    monkeypatch.setattr(lepton_supress, "__file__", str(paquete))
    assert inicio_windows.ejecutable_instalado() == str(exe)
    # El código en otro lado (por ejemplo, el de desarrollo): no.
    monkeypatch.setattr(lepton_supress, "__file__", str(tmp_path / "otro" / "lepton_supress" / "__init__.py"))
    assert not inicio_windows.esta_instalada()
    # Otro nombre de programa (python.exe): no.
    monkeypatch.setattr(lepton_supress, "__file__", str(paquete))
    py = exe.parent / "python.exe"
    py.write_bytes(b"")
    monkeypatch.setattr(sys, "executable", str(py))
    assert not inicio_windows.esta_instalada()


def test_casilla_de_inicio_en_la_ventana(qapp, ruta_cfg, monkeypatch, tmp_path,
                                         registro_de_pruebas):
    from lepton_supress.ui import ventana as modulo
    v, s = _ventana(qapp, ruta_cfg, bandeja=False)
    try:
        v.show()
        # Desde desarrollo: deshabilitada y con la explicación.
        assert v.check_inicio.text() == "Abrir Lepton Supress al prender la computadora"
        assert not v.check_inicio.isEnabled() and not v.check_inicio.isChecked()
        assert v.nota_inicio.isVisible()
        assert v.nota_inicio.text() == "Disponible cuando Lepton Supress está instalado."
    finally:
        v.salir()

    exe = str(tmp_path / "python" / "LeptonSupress.exe")
    monkeypatch.setattr(inicio_windows, "ejecutable_instalado", lambda: exe)
    v, s = _ventana(qapp, ruta_cfg, bandeja=False)
    try:
        v.show()
        assert v.check_inicio.isEnabled() and not v.nota_inicio.isVisible()
        v.check_inicio.click()
        assert v.check_inicio.isChecked()
        assert inicio_windows.leer().activo
        assert contrato.cargar_config(ruta_cfg).iniciar_con_windows is True
        # Lo desactivan desde el Administrador de tareas: al volver a mostrarla se refleja.
        _marcar_desactivado_por_windows(registro_de_pruebas)
        v.mostrar_ventana()
        assert not v.check_inicio.isChecked()
        assert v.nota_inicio.text() == modulo.INICIO_DESACTIVADO_WINDOWS
        assert contrato.cargar_config(ruta_cfg).iniciar_con_windows is False
        v.check_inicio.click()                        # el usuario lo vuelve a activar
        assert inicio_windows.leer().activo and v.check_inicio.isChecked()
        v.check_inicio.click()
        assert not inicio_windows.leer().registrado
    finally:
        v.salir()


def test_config_vieja_sin_el_campo(tmp_path):
    ruta = tmp_path / "vieja.json"
    ruta.write_text('{"modo": "ruido", "activar_al_abrir": true}', encoding="utf-8")
    cfg = contrato.cargar_config(str(ruta))
    assert cfg.iniciar_con_windows is False and cfg.activar_al_abrir is True
    ruta.write_text('{"iniciar_con_windows": "quizas"}', encoding="utf-8")
    assert contrato.cargar_config(str(ruta)).iniciar_con_windows is False


def test_demostracion_no_toca_el_inicio(qapp, ruta_cfg, monkeypatch, tmp_path):
    monkeypatch.setattr(inicio_windows, "ejecutable_instalado",
                        lambda: str(tmp_path / "LeptonSupress.exe"))
    v, s = _ventana(qapp, ruta_cfg, bandeja=False, demostracion=True)
    try:
        v.show()
        assert not v.check_inicio.isEnabled()
        assert v.nota_inicio.text() == "No disponible en la demostración."
    finally:
        v.salir()


# ----------------------------------------------------------------------
# Línea de comandos para el instalador
# ----------------------------------------------------------------------
def _correr(args, env_extra, tmp_path):
    env = dict(os.environ)
    env.update(env_extra)
    env["QT_QPA_PLATFORM"] = "offscreen"
    env["APPDATA"] = str(tmp_path)
    env["PYTHONPATH"] = RAIZ
    from lepton_supress.ui.instancia import VARIABLE_CANAL
    env[VARIABLE_CANAL] = f"LSPrueba-{uuid.uuid4().hex[:8]}"
    return subprocess.run([sys.executable, "-m", "lepton_supress"] + args, env=env,
                          cwd=RAIZ, capture_output=True, text=True, timeout=60)


def test_inicio_automatico_por_linea_de_comandos(registro_de_pruebas, tmp_path):
    env = {inicio_windows.VARIABLE_PRUEBAS: registro_de_pruebas}
    r = _correr(["--inicio-automatico", "estado"], env, tmp_path)
    assert (r.returncode, r.stdout.strip()) == (0, "no"), r.stderr
    # Desde desarrollo no se puede activar (no está instalada): 1 y el motivo.
    r = _correr(["--inicio-automatico", "si"], env, tmp_path)
    assert r.returncode == 1 and r.stdout.startswith("no (Disponible cuando"), r.stderr
    assert _valor_de_pruebas(registro_de_pruebas, "Run") is None
    # Con un valor ya puesto, "estado" lo ve y "no" lo saca.
    inicio_windows.activar(str(tmp_path / "LeptonSupress.exe"))
    r = _correr(["--inicio-automatico", "estado"], env, tmp_path)
    assert (r.returncode, r.stdout.strip()) == (0, "si")
    r = _correr(["--inicio-automatico", "no"], env, tmp_path)
    assert (r.returncode, r.stdout.strip()) == (0, "no")
    assert _valor_de_pruebas(registro_de_pruebas, "Run") is None
    # No abrió la app (ni ventana ni servicio): ni siquiera creó su carpeta de datos.
    assert not os.path.exists(os.path.join(str(tmp_path), "LeptonSupress"))


def test_inicio_automatico_si_instalada(registro_de_pruebas, monkeypatch, tmp_path, capsys):
    from lepton_supress import app
    exe = str(tmp_path / "python" / "LeptonSupress.exe")
    monkeypatch.setattr(inicio_windows, "ejecutable_instalado", lambda: exe)
    assert app.main(["lepton_supress", "--inicio-automatico", "si"]) == 0
    assert capsys.readouterr().out.strip() == "si"
    assert _valor_de_pruebas(registro_de_pruebas, "Run") == f'"{exe}" -m lepton_supress --bandeja'
    assert app.main(["lepton_supress", "--inicio-automatico", "no"]) == 0
    assert _valor_de_pruebas(registro_de_pruebas, "Run") is None


def test_la_clave_run_real_no_tiene_nada_de_lepton():
    """
    Solo LEE la clave real: las pruebas no dejaron nada registrado.

    Si en esta PC la app está instalada de verdad (con el instalador), su propio
    inicio automático es legítimo y no cuenta: apunta a la carpeta de instalación.
    Cualquier otra cosa nuestra (el .venv del proyecto, una carpeta temporal) sí.
    """
    instalada = os.path.join(os.path.expanduser("~"), "AppData", "Local", "Programs",
                             "LeptonSupress").lower() + os.sep
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, inicio_windows.CLAVE_RUN) as k:
        nombres = []
        i = 0
        while True:
            try:
                nombre, valor, _tipo = winreg.EnumValue(k, i)
            except OSError:
                break
            nombres.append((nombre, str(valor)))
            i += 1
    nuestros = [n for n in nombres
                if (n[0] == inicio_windows.NOMBRE_VALOR
                    or "leptonsupress" in n[1].lower() or "lepton_supress" in n[1].lower())
                and instalada not in n[1].lower()]
    assert not nuestros


# ----------------------------------------------------------------------
# Arranque con --bandeja
# ----------------------------------------------------------------------
def test_arranque_bandeja_espera_el_sonido_en_silencio(qapp, ruta_cfg):
    # El reloj de la espera no avanza: la espera de 10 s no se termina nunca en esta prueba.
    v, s = _ventana(qapp, ruta_cfg, escenario="sonido_tarde", listas_vacias=2,
                    arranque_bandeja=True, segundos_espera_inicio=10, pausa_reintento=0.1,
                    reloj=RelojFalso())
    try:
        assert esperar(lambda: v.dispositivos is not None, 30)
        assert v.situacion == "buscando"
        assert "Buscando el micrófono" in v.bandeja.icono.toolTip()
        assert not any(c[0] == "iniciar" for c in s.llamadas)
        # Aparece el sonido: arranca solo, sin globos.
        assert esperar(lambda: v.situacion == "pasa", 30)
        assert _listados(s) >= 3
        assert v.globos == []
        assert not v.isVisible()
    finally:
        v.salir()


def test_arranque_bandeja_sin_cable_avisa_al_final(qapp, ruta_cfg):
    reloj = RelojFalso()
    v, s = _ventana(qapp, ruta_cfg, escenario="sin_cable", arranque_bandeja=True,
                    segundos_espera_inicio=3.0, pausa_reintento=0.1, reloj=reloj)
    try:
        assert esperar(lambda: v.dispositivos is not None, 30)
        assert v.situacion == "buscando" and v.globos == []
        # Mientras dura la espera, reintenta en silencio.
        assert esperar(lambda: _listados(s) >= 3, 30)
        assert v.situacion == "buscando" and v.globos == []
        reloj.avanzar(3.0)          # se terminó la espera de 3 s
        assert esperar(lambda: v.globos, 30)
        from lepton_supress.ui import ventana as modulo
        assert v.globos == [(modulo.GLOBO_PROBLEMA, modulo.GLOBO_SIN_CABLE, True)]
        assert v.situacion == "apagado"
        assert _listados(s) >= 3
    finally:
        v.salir()


def test_arranque_bandeja_reintenta_el_servicio_y_despues_muestra_el_error(qapp, ruta_cfg):
    reloj = RelojFalso()
    v, s = _ventana(qapp, ruta_cfg, escenario="error_inicio", arranque_bandeja=True,
                    segundos_espera_inicio=3.0, pausa_reintento=0.1, reloj=reloj)
    try:
        assert esperar(lambda: any(c[0] == "iniciar" for c in s.llamadas), 30)
        # Mientras dura la espera, reintenta el servicio en silencio.
        assert esperar(lambda: _iniciados(s) >= 3, 30)
        reloj.avanzar(3.0)          # se terminó la espera de 3 s
        assert esperar(lambda: v.situacion == "error", 30)
        assert _iniciados(s) >= 3
        assert v.globos and v.globos[-1][1] == simulado.ERROR_INICIO
        n = _iniciados(s)
        esperar(lambda: False, 0.5)
        assert _iniciados(s) == n     # ya no reintenta
    finally:
        v.salir()


def test_sin_bandeja_no_hay_reintento_automatico(qapp, ruta_cfg):
    v, s = _ventana(qapp, ruta_cfg, escenario="error_inicio", pausa_reintento=0.1)
    try:
        assert esperar(lambda: v.situacion == "error")
        esperar(lambda: False, 0.6)
        assert sum(1 for c in s.llamadas if c[0] == "iniciar") == 1
    finally:
        v.salir()


def test_main_bandeja_no_muestra_la_ventana(qapp, monkeypatch):
    from lepton_supress import app
    from lepton_supress.ui import instancia
    from lepton_supress.ui.ventana import VentanaPrincipal
    monkeypatch.setattr(instancia, "nombre_canal", lambda: f"LSPrueba-{uuid.uuid4().hex[:8]}")
    monkeypatch.setattr(QSystemTrayIcon, "isSystemTrayAvailable", staticmethod(lambda: True))
    visto = []

    def mirar():
        for w in QApplication.topLevelWidgets():
            if isinstance(w, VentanaPrincipal) and not w._saliendo:
                visto.append((w.isVisible(), w.arranque_bandeja, w.bandeja is not None))
                w.salir()
                return
        QTimer.singleShot(50, mirar)

    QTimer.singleShot(300, mirar)
    assert app.main(["lepton_supress", "--simulado", "--bandeja"]) == 0
    assert visto == [(False, True, True)]


def test_main_bandeja_con_otra_abierta_no_la_molesta(qapp, monkeypatch):
    from lepton_supress import app
    from lepton_supress.ui import instancia
    nombre = f"LSPrueba-{uuid.uuid4().hex[:8]}"
    monkeypatch.setattr(instancia, "nombre_canal", lambda: nombre)
    abierta = instancia.InstanciaUnica(nombre)
    assert abierta.escuchar()
    pedidos = []
    abierta.pedido_mostrar.connect(lambda: pedidos.append(True))
    try:
        assert app.main(["lepton_supress", "--simulado", "--bandeja"]) == 0
        esperar(lambda: False, 0.3)
        assert pedidos == []
    finally:
        abierta.cerrar()
