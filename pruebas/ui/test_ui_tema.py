"""La ventana se ve con su diseño claro aunque Windows esté en tema oscuro."""

from PySide6.QtCore import Qt
from PySide6.QtGui import QPalette
from PySide6.QtWidgets import QApplication

from ayudas_ui import esperar, paleta_oscura_roja
from lepton_supress.ui import estilo


def _luz_media(imagen, x0, y0, x1, y1):
    total, n = 0, 0
    for y in range(y0, y1):
        for x in range(x0, x1):
            total += imagen.pixelColor(x, y).lightness()
            n += 1
    return total / max(1, n)


def _pixeles_oscuros(imagen, x0, y0, x1, y1, umbral=110):
    return sum(1 for y in range(y0, y1) for x in range(x0, x1)
               if imagen.pixelColor(x, y).lightness() < umbral)


def test_tema_oscuro_de_windows_no_cambia_el_diseno(qapp, crear_ventana):
    # Condición oscura: lo que Qt recibe de Windows 11 oscuro con acento rojo.
    qapp.setStyle("Windows")
    qapp.setPalette(paleta_oscura_roja())
    if hasattr(qapp.styleHints(), "setColorScheme"):
        qapp.styleHints().setColorScheme(Qt.ColorScheme.Dark)
    try:
        v, s = crear_ventana()
        v.show()
        v.mostrar_avanzadas(True)
        assert esperar(lambda: v.dispositivos is not None)
        esperar(lambda: False, 0.2)

        # Listas desplegables: fondo claro y texto oscuro (paleta y píxeles).
        for combo in (v.combo_micro, v.combo_salida, v.combo_motor):
            pal = combo.palette()
            assert pal.color(QPalette.Base).lightness() > 200
            assert pal.color(QPalette.Button).lightness() > 200
            assert pal.color(QPalette.Text).lightness() < 80
            assert pal.color(QPalette.ButtonText).lightness() < 80
            img = combo.grab().toImage()
            w, h = img.width(), img.height()
            assert _luz_media(img, 3, 3, w - 30, h - 3) > 200, combo.accessibleName()
            assert _pixeles_oscuros(img, 3, 3, w - 30, h - 3) > 10   # hay texto oscuro
        # La lista desplegada también es clara.
        vista = v.combo_micro.view()
        assert vista.palette().color(QPalette.Base).lightness() > 200
        assert vista.palette().color(QPalette.Text).lightness() < 80

        # Botones de opción: el elegido y el no elegido se distinguen.
        assert v.radio_ruido.isChecked() and not v.radio_voces.isChecked()
        lado = v.radio_ruido.height()
        elegido = v.radio_ruido.grab().toImage()
        no_elegido = v.radio_voces.grab().toImage()
        c = lado // 2
        centro_si = _luz_media(elegido, c - 2, c - 2, c + 2, c + 2)
        centro_no = _luz_media(no_elegido, c - 2, c - 2, c + 2, c + 2)
        assert centro_no > 200                   # no elegido: círculo claro, vacío
        assert centro_si < centro_no - 80        # elegido: punto oscuro en el medio
        # Ni rojos: el indicador no usa el acento del sistema.
        for img in (elegido, no_elegido):
            for y in range(lado):
                for x in range(lado):
                    col = img.pixelColor(x, y)
                    assert not (col.red() > 180 and col.green() < 80 and col.blue() < 80)

        # Casilla sin marcar: clara por dentro.
        caja = v.check_al_abrir.grab().toImage()
        lc = v.check_al_abrir.height() // 2
        assert _luz_media(caja, lc - 2, lc - 2, lc + 2, lc + 2) > 200

        # Fondo de la ventana, deslizador y avisos con la paleta clara.
        assert v.palette().color(QPalette.Window).lightness() > 200
        assert v.sensibilidad.palette().color(QPalette.Button).lightness() > 200
        assert qapp.palette().color(QPalette.ToolTipBase).lightness() > 200
        assert qapp.palette().color(QPalette.Highlight).name().lower() == estilo.ACENTO.lower()
    finally:
        estilo.aplicar_tema_claro(qapp)
        if hasattr(qapp.styleHints(), "unsetColorScheme"):
            qapp.styleHints().unsetColorScheme()


def test_paleta_clara_completa():
    """Todos los colores fijados: un cambio de tema no tiene nada que completar."""
    p = estilo.paleta_clara()
    for rol in (QPalette.Window, QPalette.Base, QPalette.Button, QPalette.ToolTipBase):
        assert p.color(QPalette.Active, rol).lightness() > 200
        assert p.color(QPalette.Inactive, rol).lightness() > 200
    for rol in (QPalette.WindowText, QPalette.Text, QPalette.ButtonText, QPalette.ToolTipText):
        assert p.color(QPalette.Active, rol).lightness() < 80
    assert p.color(QPalette.Disabled, QPalette.Text).lightness() > 100   # gris
