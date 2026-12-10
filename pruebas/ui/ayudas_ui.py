"""Ayudas de las pruebas de la ventana (nombre único para no chocar con
los conftest.py de otras carpetas de pruebas)."""

import time

from PySide6.QtWidgets import QApplication


def esperar(condicion, segundos=5.0, paso=0.01):
    """Procesa eventos de Qt hasta que `condicion()` sea verdadera."""
    limite = time.monotonic() + segundos
    while time.monotonic() < limite:
        QApplication.processEvents()
        if condicion():
            return True
        time.sleep(paso)
    QApplication.processEvents()
    return bool(condicion())


def paleta_oscura_roja():
    """Paleta como la que Qt recibe de Windows 11 en tema oscuro con acento rojo."""
    from PySide6.QtGui import QColor, QPalette
    p = QPalette()
    for rol, c in [(QPalette.Window, "#202020"), (QPalette.WindowText, "#FFFFFF"),
                   (QPalette.Base, "#2B2B2B"), (QPalette.AlternateBase, "#333333"),
                   (QPalette.Text, "#FFFFFF"), (QPalette.Button, "#2D2D2D"),
                   (QPalette.ButtonText, "#FFFFFF"), (QPalette.Highlight, "#E81123"),
                   (QPalette.HighlightedText, "#FFFFFF"), (QPalette.ToolTipBase, "#2B2B2B"),
                   (QPalette.ToolTipText, "#FFFFFF"), (QPalette.Light, "#3C3C3C"),
                   (QPalette.Midlight, "#333333"), (QPalette.Mid, "#2A2A2A"),
                   (QPalette.Dark, "#101010"), (QPalette.Shadow, "#000000"),
                   (QPalette.Accent, "#E81123")]:
        p.setColor(rol, QColor(c))
    return p
