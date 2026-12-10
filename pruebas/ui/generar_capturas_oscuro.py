"""
Capturas con Windows en TEMA OSCURO simulado (paleta oscura con acento rojo,
como la que Qt recibe de Windows 11 oscuro). Sirven para comprobar que la app
igual se ve con su diseño claro. Sin ventanas reales (offscreen).

Uso:
    .venv\\Scripts\\python.exe pruebas\\ui\\generar_capturas_oscuro.py [escala]
"""

import os
import sys
import tempfile
import time

ESCALA = sys.argv[1] if len(sys.argv) > 1 else "1"
RAIZ = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
sys.path.insert(0, RAIZ)
sys.path.insert(0, os.path.dirname(__file__))
temporal = tempfile.mkdtemp(prefix="lepton_capturas_oscuro_")
with open(os.path.join(temporal, "pantalla.json"), "w") as f:
    f.write('{"screens":[{"name":"pantalla","x":0,"y":0,"width":1920,'
            '"height":1032,"logicalDpi":96,"logicalBaseDpi":96,"dpr":1}]}')
os.environ["QT_QPA_PLATFORM"] = "offscreen:configfile=pantalla.json"
os.environ["QT_SCALE_FACTOR"] = ESCALA
os.environ.setdefault("QT_QPA_FONTDIR", os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts"))
os.environ["APPDATA"] = temporal
os.environ["LEPTON_SUPRESS_REGISTRO_PRUEBAS"] = "Software\LeptonSupress_pruebas\capturas"

from PySide6.QtCore import QPoint  # noqa: E402
from PySide6.QtGui import QFont  # noqa: E402
from PySide6.QtWidgets import QApplication, QMessageBox  # noqa: E402

from ayudas_ui import paleta_oscura_roja  # noqa: E402
from lepton_supress import contrato  # noqa: E402
from lepton_supress.ui.simulado import ServicioSimulado  # noqa: E402
from lepton_supress.ui.ventana import VentanaPrincipal  # noqa: E402

CARPETA = os.path.join(os.path.dirname(__file__), "capturas")
os.makedirs(CARPETA, exist_ok=True)
SUFIJO = {"1": "100", "1.25": "125", "1.5": "150"}.get(ESCALA, ESCALA.replace(".", "_"))

_cwd = os.getcwd()
os.chdir(temporal)
app = QApplication(sys.argv[:1])
os.chdir(_cwd)
app.setFont(QFont("Segoe UI", 9))
# Lo que hace Windows en tema oscuro: estilo y paleta oscura con acento rojo.
app.setPalette(paleta_oscura_roja())
ventanas = []


def esperar(cond, segundos=6.0):
    limite = time.monotonic() + segundos
    while time.monotonic() < limite:
        app.processEvents()
        if cond():
            return True
        time.sleep(0.01)
    return cond()


def guardar(widget, nombre):
    esperar(lambda: False, 0.2)
    ruta = os.path.join(CARPETA, f"tema_oscuro_{nombre}_{SUFIJO}.png")
    widget.grab().save(ruta)
    print("captura:", ruta)


def ventana(escenario="normal", cfg=None, bandeja=False):
    ruta = os.path.join(temporal, f"cfg_{len(ventanas)}.json")
    if cfg is not None:
        contrato.guardar_config(cfg, ruta)
    s = ServicioSimulado(escenario=escenario, segundos_carga=0.3, factor_tiempo=0.05)
    v = VentanaPrincipal(s, ruta_config=ruta, usar_bandeja=bandeja, intervalo_estado=0.05)
    v.show()
    esperar(lambda: v.dispositivos is not None)
    ventanas.append(v)
    return v


# Ventana principal con voces de fondo calibradas y avanzadas abiertas.
v = ventana(cfg=contrato.Config(modo=contrato.MODO_RUIDO_Y_VOCES, nivel_voz_dbfs=-24.5))
v.encender()
esperar(lambda: v.situacion == "limpiando")
v.mostrar_avanzadas(True)
guardar(v, "01_principal")
v.combo_micro.showPopup()
guardar(v.combo_micro.view().window(), "03_lista_desplegada")
v.combo_micro.hidePopup()

# Sin micrófono virtual: interruptor deshabilitado, panel y ayuda.
v = ventana("sin_cable")
guardar(v, "04_sin_cable_deshabilitado")
guardar(v.abrir_ayuda(), "05_ayuda")
d = v.abrir_probar()
d.elegir("Auriculares (Jabra Evolve2 30)")
guardar(d, "06_probar_escuchandome")
d.reject()

# Calibración.
v = ventana()
a = v.abrir_calibracion()
guardar(a, "07_calibracion")
a.done(0)

# Menú de la bandeja y mensaje de error de arranque.
v = ventana(bandeja=True)
b = v.bandeja
b.menu.popup(QPoint(20, 20))
guardar(b.menu, "08_menu_bandeja")
b.menu_microfono.popup(QPoint(20 + b.menu.width(), 60))
guardar(b.menu_microfono, "08b_menu_bandeja_microfono")
b.menu_microfono.hide()
b.menu.hide()
caja = QMessageBox(QMessageBox.Critical, "Lepton Supress", "No se pudo abrir Lepton Supress")
caja.show()
guardar(caja, "09_mensaje")
caja.close()

for v in ventanas:
    v.salir()
app.processEvents()
print("listo")
