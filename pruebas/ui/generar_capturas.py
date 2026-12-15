"""
Genera capturas PNG de la ventana en sus estados importantes, SIN abrir
ventanas en el escritorio (Qt dibuja en memoria con QT_QPA_PLATFORM=offscreen).

Uso:
    .venv\\Scripts\\python.exe pruebas\\ui\\generar_capturas.py [escala]

`escala` simula el escalado de Windows: 1 (100 %), 1.25 (125 %), 1.5 (150 %).
Las capturas quedan en pruebas\\ui\\capturas\\.
"""

import os
import sys
import tempfile
import time

ESCALA = sys.argv[1] if len(sys.argv) > 1 else "1"
RAIZ = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
sys.path.insert(0, RAIZ)
temporal = tempfile.mkdtemp(prefix="lepton_capturas_")
# Nada de tocar el inicio automático real (las capturas solo leen, pero por las dudas).
os.environ["LEPTON_SUPRESS_REGISTRO_PRUEBAS"] = "Software\LeptonSupress_pruebas\capturas"
os.environ["APPDATA"] = temporal

# Pantalla simulada: 1920 x 1080 menos la barra de tareas (48 px).
# (El parámetro configfile no acepta "C:" en la ruta, por eso se usa relativa.)
with open(os.path.join(temporal, "pantalla.json"), "w") as f:
    f.write('{"screens":[{"name":"pantalla","x":0,"y":0,"width":1920,'
            '"height":1032,"logicalDpi":96,"logicalBaseDpi":96,"dpr":1}]}')
os.environ["QT_QPA_PLATFORM"] = "offscreen:configfile=pantalla.json"
os.environ["QT_SCALE_FACTOR"] = ESCALA
# Las fuentes de Windows (solo se leen; offscreen no las encuentra solo).
os.environ.setdefault("QT_QPA_FONTDIR", os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts"))

from PySide6.QtCore import QPoint, Qt  # noqa: E402
from PySide6.QtGui import QColor, QFont, QPainter, QPixmap  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from lepton_supress import contrato  # noqa: E402
from lepton_supress.ui import estilo  # noqa: E402
from lepton_supress.ui.icono import dibujar  # noqa: E402
from lepton_supress.llamada.simulado import ServicioLlamadaSimulado  # noqa: E402
from lepton_supress.ui.simulado import ServicioSimulado  # noqa: E402
from lepton_supress.ui.ventana import VentanaPrincipal  # noqa: E402

CARPETA = os.path.join(os.path.dirname(__file__), "capturas")
os.makedirs(CARPETA, exist_ok=True)
SUFIJO = {"1": "100", "1.25": "125", "1.5": "150"}.get(ESCALA, ESCALA.replace(".", "_"))

_cwd = os.getcwd()
os.chdir(temporal)
app = QApplication(sys.argv[:1])
os.chdir(_cwd)
app.setStyle("Fusion")
app.setStyleSheet(estilo.HOJA)
app.setFont(QFont("Segoe UI", 9))    # la fuente normal de Windows
ventanas = []


def esperar(cond, segundos=6.0):
    limite = time.monotonic() + segundos
    while time.monotonic() < limite:
        app.processEvents()
        if cond():
            return True
        time.sleep(0.01)
    return cond()


def pausa(segundos):
    esperar(lambda: False, segundos)


class ActualizadorFalso:
    """Sin red: contesta siempre lo mismo (para las capturas de actualizaciones y de la Ayuda)."""

    def __init__(self, nueva=None):
        from lepton_supress import actualizaciones
        from lepton_supress.version import __version__
        self.instalada = __version__
        self.resultado = (actualizaciones.Resultado(actualizaciones.NUEVA, nueva) if nueva
                          else actualizaciones.Resultado(actualizaciones.AL_DIA))

    def revisar(self):
        return self.resultado

    def puede_actualizar(self):
        return True


def version_nueva_de_ejemplo():
    """Una versión inventada, más nueva que la actual, para mostrar el aviso en la guía."""
    import json as _json
    from lepton_supress import actualizaciones
    from lepton_supress.version import __version__
    a, b, c = actualizaciones.version_tupla(__version__)
    nueva = f"{a}.{b + 1}.0"
    datos = {"formato": 1, "versiones": [{
        "version": nueva, "fecha": "2027-01-15",
        "novedades": ["Mejoramos la limpieza del ruido de teclado.",
                      "Arreglamos detalles en los avisos."],
        "url": f"{actualizaciones.PREFIJO_DESCARGA}v{nueva}/LeptonSupress-Actualizacion-{nueva}.exe",
        "tamano": 230_000_000, "sha256": "0" * 64}]}
    return actualizaciones.buscar_nueva(
        actualizaciones.leer_informacion(_json.dumps(datos).encode()), __version__)


def ventana(escenario="normal", cfg=None, demostracion=False, bandeja=False,
            arranque_bandeja=False, actualizador=None, llamada=None, **kw):
    ruta = os.path.join(temporal, f"cfg_{len(ventanas)}.json")
    if cfg is not None:
        contrato.guardar_config(cfg, ruta)
    opciones = dict(segundos_carga=0.3, segundos_hasta_falla=0.3, factor_tiempo=0.05)
    opciones.update(kw)
    s = ServicioSimulado(escenario=escenario, **opciones)
    v = VentanaPrincipal(s, ruta_config=ruta, usar_bandeja=bandeja,
                         intervalo_estado=0.05, demostracion=demostracion,
                         arranque_bandeja=arranque_bandeja,
                         actualizador=actualizador, demora_actualizaciones=0.0,
                         # "Limpiar lo que escucho" con aparatos simulados (como en la app real,
                         # la tarjeta está siempre).
                         servicio_llamada=llamada or ServicioLlamadaSimulado())
    if v.bandeja is not None:
        v.bandeja.mensaje = lambda *a, **k: None    # sin globos en las capturas
    v.show()
    esperar(lambda: v.dispositivos is not None)
    pausa(0.2)
    ventanas.append(v)
    return v


def guardar(widget, nombre):
    app.processEvents()
    pausa(0.15)
    ruta = os.path.join(CARPETA, f"{nombre}_{SUFIJO}.png")
    widget.grab().save(ruta)
    print("captura:", ruta, widget.size().width(), "x", widget.size().height())


calibrado = contrato.Config(modo=contrato.MODO_RUIDO_Y_VOCES, nivel_voz_dbfs=-24.5)

# 1. Apagado: el servicio anda y la voz pasa sin limpiar
v = ventana()
esperar(lambda: v.situacion == "pasa" and v.medidor_salida.valor > 0)
guardar(v, "01_apagado")

# 2. Preparando
v = ventana(segundos_carga=60)
v.encender()
esperar(lambda: v.situacion == "preparando" and v.estado is not None)
guardar(v, "02_preparando")

# 3. Limpiando (con voces de fondo y calibración, para ver el paso de voz).
#    Micrófono virtual renombrado a «Lepton Supress», como lo quiere el dueño.
#    Como en una instalación de verdad: la casilla «Abrir Lepton Supress al prender la
#    computadora» se ve marcada y habilitada (solo se simula la LECTURA; no se toca el registro).
from lepton_supress.ui import inicio_windows as _iw  # noqa: E402
_iw_instalada, _iw_leer = _iw.esta_instalada, _iw.leer
_iw.esta_instalada = lambda: True
_iw.leer = lambda: _iw.EstadoInicio(registrado=True, comando="LeptonSupress.exe")
v = ventana(cfg=calibrado, nombre_virtual="Lepton Supress")
v.encender()
esperar(lambda: v.situacion == "limpiando")
esperar(lambda: v.estado is not None and v.estado.compuerta_abierta is True)
esperar(lambda: v.tarjeta_llamada.salidas is not None)
v.tarjeta_llamada.mostrar_aparatos(False)     # como queda con los aparatos ya elegidos
pausa(0.3)
guardar(v, "03_limpiando")
_iw.esta_instalada, _iw.leer = _iw_instalada, _iw_leer

# 4. Error al iniciar
v = ventana("error_inicio")
esperar(lambda: v.situacion == "error")
guardar(v, "04_error")

# 5. Sin micrófono virtual
v = ventana("sin_cable")
guardar(v, "05_sin_cable_virtual")
guardar(v.panel_conexion, "05b_panel_conexion_completo")

# 6. Motor caído: la voz sale sin limpiar
v = ventana("motor_caido")
v.encender()
esperar(lambda: v.situacion == "sin_limpiar")
guardar(v, "06_sin_limpiar")

# 7. Micrófono desconectado
v = ventana("desconectado")
v.encender()
esperar(lambda: v.situacion == "error")
guardar(v, "07_desconectado")

# 7b. Aviso (sigue funcionando, pero hay algo que contar)
v = ventana(cfg=contrato.Config(microfono="Micrófono viejo USB"))
v.encender()
esperar(lambda: v.situacion == "limpiando" and not v.aviso_info.isHidden())
guardar(v, "07b_aviso")

# 8. Calibración: elegir voces sin calibrar, intro, en curso y resultado
v = ventana()
v.radio_voces.click()
esperar(lambda: v.asistente is not None and v.asistente.isVisible())
guardar(v, "08a_voces_sin_calibrar")
a = v.asistente
guardar(a, "08b_calibracion_intro")
a.segundos = 20.0
v.puente.servicio.factor_tiempo = 0.15     # 3 segundos en total
a.boton_empezar.click()
esperar(lambda: a.barra.value() >= 40)
guardar(a, "08c_calibracion_en_curso")
esperar(lambda: a.paginas.currentIndex() == 2, 10)
guardar(a, "08d_calibracion_lista")
a.boton_terminar.click()
esperar(lambda: v.asistente is None)
guardar(v, "08e_voz_calibrada")

v = ventana("sin_voz")
v.radio_voces.click()
esperar(lambda: v.asistente is not None)
a = v.asistente
a.boton_empezar.click()
esperar(lambda: a.paginas.currentIndex() == 3, 10)
guardar(a, "08f_calibracion_error")
a.boton_cerrar.click()

# 9. Opciones avanzadas abiertas, limpiando
v = ventana()
v.encender()
esperar(lambda: v.situacion == "limpiando")
v.mostrar_avanzadas(True)
pausa(0.3)
guardar(v, "09_avanzadas")
v.combo_micro.showPopup()
pausa(0.2)
popup = v.combo_micro.view().window()
guardar(popup, "09b_lista_microfonos")
v.combo_micro.hidePopup()

# 10. Ayuda (con el botón "Buscar actualizaciones")
v = ventana(actualizador=ActualizadorFalso())
d = v.abrir_ayuda()
guardar(d, "10_ayuda")

# 11. Modo prueba sin micrófono virtual: diálogo, apagado y limpiando
v = ventana("sin_cable")
d = v.abrir_probar()
guardar(d, "11_probar_dialogo")
d.elegir("Auriculares (Jabra Evolve2 30)")
d.boton_aceptar.click()
esperar(lambda: v.situacion == "pasa" and v.medidor_salida.valor > 0)
v.scroll.verticalScrollBar().setValue(0)
guardar(v, "12_modo_prueba_apagado")
v.encender()
esperar(lambda: v.situacion == "limpiando")
guardar(v, "13_modo_prueba_limpiando")

# 14. Demostración (--simulado): cartel violeta y título distinto
v = ventana(demostracion=True)
esperar(lambda: v.situacion == "pasa")
guardar(v, "14_demostracion")

# 15. Menú de la bandeja con el submenú Micrófono abierto
v = ventana(bandeja=True)
v.encender()
esperar(lambda: v.situacion == "limpiando")
v.elegir_microfono("Micrófono de auriculares (Jabra Evolve2 30)")
menu = v.bandeja.menu
menu.popup(QPoint(20, 20))
pausa(0.2)
guardar(menu, "15_bandeja_menu")
menu.setActiveAction(menu.actions()[[a.menu() for a in menu.actions()].index(v.bandeja.menu_microfono)])
v.bandeja.menu_microfono.popup(QPoint(20 + menu.width(), 60))
pausa(0.2)
guardar(v.bandeja.menu_microfono, "15b_bandeja_microfono")
v.bandeja.menu_microfono.hide()
v.bandeja.menu_modo.popup(QPoint(20 + menu.width(), 90))
pausa(0.2)
guardar(v.bandeja.menu_modo, "15c_bandeja_que_limpiar")
v.bandeja.menu_modo.hide()
menu.hide()
with open(os.path.join(CARPETA, f"15d_bandeja_texto_{SUFIJO}.txt"), "w", encoding="utf-8") as f:
    f.write(v.bandeja.icono.toolTip() + "\n")

# 16. Arranque con Windows esperando el sonido (la ventana se muestra solo para la captura)
v = ventana("sonido_tarde", bandeja=True, arranque_bandeja=True, listas_vacias=1000)
esperar(lambda: v.situacion == "buscando")
guardar(v, "16_buscando_microfono")

# 17. Cartel para ponerle «Lepton Supress» al micrófono virtual (instalación
#     simulada; el ayudante es falso: NUNCA se pide elevación de verdad).
from lepton_supress.ui import inicio_windows, renombrar  # noqa: E402
_inst = os.path.join(temporal, "instalacion")
os.makedirs(os.path.join(_inst, "admin"), exist_ok=True)
open(os.path.join(_inst, "admin", "LeptonSupressAdmin.exe"), "wb").close()
inicio_windows.ejecutable_instalado = lambda: os.path.join(_inst, "python", "LeptonSupress.exe")
# Sin elevar contesta "acceso denegado" (así aparece el cartel); con el botón, listo.
renombrar.ejecutar_ayudante = lambda exe, parametros, elevado: (
    renombrar.LISTO if elevado else renombrar.DENEGADO)
v = ventana()
esperar(lambda: not v.aviso_renombrar.isHidden())
guardar(v, "17_renombrar_microfono")
v.aviso_renombrar.boton.click()
esperar(lambda: v.aviso_renombrar.titulo.text().startswith("Listo"))
guardar(v.aviso_renombrar, "17b_renombrar_listo")

# 18. Actualizaciones: cartel en la ventana, diálogo "Qué trae", ítem de la bandeja y la Ayuda
#     después de "Buscar actualizaciones" (todo con un actualizador falso: nada de red).
v = ventana(bandeja=True, actualizador=ActualizadorFalso(version_nueva_de_ejemplo()))
esperar(lambda: not v.aviso_actualizacion.isHidden())
v.scroll.verticalScrollBar().setValue(0)
guardar(v, "18_actualizacion_cartel")
guardar(v.aviso_actualizacion, "18a_actualizacion_cartel_solo")
d = v.abrir_actualizacion()
esperar(lambda: d.isVisible())
guardar(d, "18b_actualizacion_dialogo")
d.reject()
menu = v.bandeja.menu
menu.popup(QPoint(20, 20))
pausa(0.2)
guardar(menu, "18c_bandeja_actualizar")
menu.hide()
v = ventana(actualizador=ActualizadorFalso())
d = v.abrir_ayuda()
d.boton_buscar.click()
esperar(lambda: d.resultado_busqueda.text().startswith("Ya tenés"))
guardar(d, "18d_ayuda_ya_tenes_la_ultima")

# 19. Limpiar lo que escucho (aparatos simulados: nada de audio real)
v = ventana(bandeja=True)
t = v.tarjeta_llamada
esperar(lambda: t.salidas is not None)
guardar(t, "19_llamada_apagada")          # la primera vez: el plegable viene abierto
t.prender()
esperar(lambda: t.situacion == "limpiando")
pausa(0.5)
guardar(t, "19b_llamada_limpiando")       # prendida: "para cambiar de aparato, primero apagá"
t.mostrar_aparatos(False)
pausa(0.3)
guardar(t, "19g_llamada_plegada")
t.mostrar_avanzadas(True)
pausa(0.5)
guardar(t, "19c_llamada_avanzadas")
t.mostrar_avanzadas(False)
menu = v.bandeja.menu
menu.popup(QPoint(20, 20))
pausa(0.2)
guardar(menu, "19d_bandeja_llamada")
menu.hide()
v.bandeja.pedir_salir.emit()
esperar(lambda: v.dialogo_salir is not None)
v.dialogo_salir.show()
pausa(0.3)
guardar(v.dialogo_salir, "19e_llamada_salir")
v.dialogo_salir.boton_no.click()
t.puente.cliente.desconectar("Auriculares (Jabra EVOLVE 20)")
esperar(lambda: t.situacion == "esperando")
guardar(t, "19f_llamada_esperando")

# Íconos: tamaño real (sobre barra oscura y clara) y agrandados para mirarlos.
if SUFIJO == "100":
    from lepton_supress.ui.icono import VARIANTES
    for t in (16, 32, 256):
        for fondo, nombre in (("#202020", "oscuro"), ("#F3F3F3", "claro")):
            hoja = QPixmap(len(VARIANTES) * (t + 12) + 12, t + 24)
            hoja.fill(QColor(fondo))
            p = QPainter(hoja)
            for i, variante in enumerate(VARIANTES):
                p.drawPixmap(12 + i * (t + 12), 12, dibujar(t, variante))
            p.end()
            hoja.save(os.path.join(CARPETA, f"iconos_{t}_{nombre}.png"))
            if t < 256:
                hoja.scaled(hoja.width() * 6, hoja.height() * 6, Qt.IgnoreAspectRatio,
                            Qt.FastTransformation).save(
                    os.path.join(CARPETA, f"iconos_{t}_{nombre}_ampliado.png"))
    for variante in VARIANTES + ("emblema",):
        dibujar(256, variante).save(os.path.join(CARPETA, f"icono_{variante}.png"))

for v in ventanas:
    v.salir()
app.processEvents()
print("listo")
