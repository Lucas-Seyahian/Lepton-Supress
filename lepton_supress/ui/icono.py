"""
Ícono de Lepton Supress, dibujado con vectores (sin imágenes agrandadas).

Idea: el emblema de Lepton Sistemas (círculo blanco con rayas horizontales
sobre azul Lepton) con un micrófono en el centro. Las rayas no tocan el
micrófono: queda en un "halo" blanco limpio, como la voz sin ruido alrededor.

En tamaños chicos (24 px o menos) se dibuja sin rayas, solo círculo blanco y
micrófono marcados, para que se lea en la bandeja de Windows.

Variantes:
    normal      cuadrado azul (ícono del programa; también "preparando")
    limpiando   azul + marca verde abajo a la derecha
    apagado     cuadrado gris (la voz pasa sin limpiar)
    aviso       azul + marca ámbar con "!" (la voz sale sin limpiar)
    error       azul + marca roja con "!"
    emblema     solo el círculo con el micrófono, sin cuadrado (para la cabecera)
"""

from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import (QBrush, QColor, QIcon, QLinearGradient, QPainter,
                           QPainterPath, QPainterPathStroker, QPen, QPixmap)

from lepton_supress.ui import estilo

VARIANTES = ("normal", "limpiando", "apagado", "aviso", "error")
MARCAS = {
    "limpiando": estilo.ICONO_MARCA_LIMPIANDO,
    "aviso": estilo.ICONO_MARCA_AVISO,
    "error": estilo.ICONO_MARCA_ERROR,
}

TAMANOS = (16, 20, 24, 32, 40, 48, 64, 128, 256)


def _microfono(s: float, grosor: float) -> QPainterPath:
    """Silueta del micrófono (cápsula + soporte + pie) en la grilla de 64."""
    cuerpo = QPainterPath()
    cuerpo.addRoundedRect(QRectF(25.5 * s, 13 * s, 13 * s, 24 * s), 6.5 * s, 6.5 * s)
    soporte = QPainterPath()
    soporte.moveTo(QPointF(19.5 * s, 29 * s))
    soporte.cubicTo(QPointF(19.5 * s, 46.5 * s), QPointF(44.5 * s, 46.5 * s),
                    QPointF(44.5 * s, 29 * s))
    soporte.moveTo(QPointF(32 * s, 42.5 * s))
    soporte.lineTo(QPointF(32 * s, 49.5 * s))
    soporte.moveTo(QPointF(25 * s, 50 * s))
    soporte.lineTo(QPointF(39 * s, 50 * s))
    trazo = QPainterPathStroker()
    trazo.setWidth(grosor)
    trazo.setCapStyle(Qt.RoundCap)
    trazo.setJoinStyle(Qt.RoundJoin)
    return cuerpo.united(trazo.createStroke(soporte)).simplified()


def _emblema(tamano: int, s: float, color_micro: str, cx: float = 32, cy: float = 32,
             radio: float = 25) -> QPixmap:
    """Círculo blanco con rayas (huecos transparentes) y el micrófono encima."""
    pm = QPixmap(tamano, tamano)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing, True)
    p.setPen(Qt.NoPen)
    p.setBrush(QColor(estilo.ICONO_EMBLEMA))
    circulo = QRectF((cx - radio) * s, (cy - radio) * s, 2 * radio * s, 2 * radio * s)
    p.drawEllipse(circulo)

    grosor = max(1.25, 3.8 * s)
    micro = _microfono(s, grosor)

    # Rayas horizontales (como el emblema del logo), solo si hay lugar.
    if tamano >= 28:
        paso = 5.6 if tamano >= 44 else 7.5      # en la grilla de 64
        alto = 2.4 if tamano >= 44 else 3.0
        rayas = QPainterPath()
        y = cy - radio + paso * 0.8
        while y < cy + radio - 1:
            rayas.addRect(QRectF(0, y * s, tamano, alto * s))
            y += paso
        recorte = QPainterPath()
        recorte.addEllipse(circulo)
        halo = QPainterPathStroker()
        halo.setWidth(11 * s)
        halo.setJoinStyle(Qt.RoundJoin)
        zona_limpia = micro.united(halo.createStroke(micro))
        rayas = rayas.intersected(recorte).subtracted(zona_limpia)
        p.setCompositionMode(QPainter.CompositionMode_Clear)
        p.drawPath(rayas)
        p.setCompositionMode(QPainter.CompositionMode_SourceOver)

    p.setBrush(QColor(color_micro))
    p.drawPath(micro)
    p.end()
    return pm


def _marca(p: QPainter, s: float, color: str, exclamacion: bool, tamano: int) -> None:
    """Circulito de estado abajo a la derecha (con borde blanco para que se separe)."""
    # En tamaños chicos la marca es más grande, para que se vea en la bandeja.
    cx, cy, r = (47.0, 47.0, 14.0) if tamano <= 24 else (48.5, 48.5, 12.5)
    p.setPen(Qt.NoPen)
    p.setBrush(QColor(estilo.ICONO_MARCA_BORDE))
    p.drawEllipse(QPointF(cx * s, cy * s), (r + 2.5) * s, (r + 2.5) * s)
    p.setBrush(QColor(color))
    p.drawEllipse(QPointF(cx * s, cy * s), r * s, r * s)
    if exclamacion and tamano >= 24:
        p.setBrush(QColor(estilo.ICONO_MARCA_BORDE))
        p.drawRoundedRect(QRectF((cx - 1.9) * s, (cy - 8) * s, 3.8 * s, 10 * s), 1.9 * s, 1.9 * s)
        p.drawEllipse(QPointF(cx * s, (cy + 6) * s), 2.1 * s, 2.1 * s)


def dibujar(tamano: int, variante: str = "normal") -> QPixmap:
    """Dibuja el ícono en un cuadrado de `tamano` píxeles."""
    s = tamano / 64.0   # todo se dibuja en una grilla de 64 x 64
    if variante == "emblema":
        return _emblema(tamano, s, estilo.ICONO_MICROFONO, radio=31)

    pm = QPixmap(tamano, tamano)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing, True)

    apagado = variante == "apagado"
    desde, hasta = estilo.ICONO_FONDO_APAGADO if apagado else estilo.ICONO_FONDO
    degrade = QLinearGradient(QPointF(0, 0), QPointF(tamano, tamano))
    degrade.setColorAt(0.0, QColor(desde))
    degrade.setColorAt(1.0, QColor(hasta))
    p.setPen(Qt.NoPen)
    p.setBrush(QBrush(degrade))
    margen = 1 if tamano <= 24 else 2
    p.drawRoundedRect(QRectF(margen * s, margen * s, (64 - 2 * margen) * s,
                             (64 - 2 * margen) * s), 13 * s, 13 * s)

    color_micro = estilo.ICONO_MICROFONO_APAGADO if apagado else estilo.ICONO_MICROFONO
    radio = 27.5 if tamano <= 24 else 25
    p.drawPixmap(0, 0, _emblema(tamano, s, color_micro, radio=radio))

    if variante in MARCAS:
        _marca(p, s, MARCAS[variante], variante in ("aviso", "error"), tamano)
    p.end()
    return pm


def crear_icono(variante: str = "normal") -> QIcon:
    icono = QIcon()
    for t in TAMANOS:
        icono.addPixmap(dibujar(t, variante))
    return icono
