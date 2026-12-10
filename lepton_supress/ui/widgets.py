"""Piezas visuales propias: interruptor grande, medidor de nivel y avisos."""

from __future__ import annotations

from typing import Optional

from PySide6.QtCore import (Property, QEasingCurve, QPropertyAnimation, QRectF,
                            QSize, Qt, Signal)
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import (QAbstractButton, QFrame, QHBoxLayout, QLabel,
                               QPushButton, QSizePolicy, QVBoxLayout, QWidget)

from lepton_supress.ui import estilo


class Tarjeta(QFrame):
    """Recuadro blanco con borde suave, con título opcional."""

    def __init__(self, titulo: Optional[str] = None, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.setObjectName("tarjeta")
        self.capa = QVBoxLayout(self)
        self.capa.setContentsMargins(14, 12, 14, 12)
        self.capa.setSpacing(8)
        self.titulo = None
        if titulo:
            self.titulo = QLabel(titulo)
            self.titulo.setObjectName("tituloTarjeta")
            self.capa.addWidget(self.titulo)


class Interruptor(QAbstractButton):
    """Interruptor grande de encendido/apagado (tipo deslizable)."""

    def __init__(self, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.setCheckable(True)
        self.setCursor(Qt.PointingHandCursor)
        self.setFocusPolicy(Qt.StrongFocus)
        self._pos = 0.0   # 0 = apagado, 1 = encendido (para la animación)
        self._anim = QPropertyAnimation(self, b"posicion", self)
        self._anim.setDuration(140)
        self._anim.setEasingCurve(QEasingCurve.InOutQuad)
        self.toggled.connect(self._animar)

    def sizeHint(self) -> QSize:
        return QSize(68, 36)

    def minimumSizeHint(self) -> QSize:
        return self.sizeHint()

    def _get_pos(self) -> float:
        return self._pos

    def _set_pos(self, v: float) -> None:
        self._pos = v
        self.update()

    posicion = Property(float, _get_pos, _set_pos)

    def _animar(self, encendido: bool) -> None:
        self._anim.stop()
        self._anim.setStartValue(self._pos)
        self._anim.setEndValue(1.0 if encendido else 0.0)
        self._anim.start()

    def setChecked(self, valor: bool) -> None:  # sin animación cuando lo cambia el código
        super().setChecked(valor)
        self._anim.stop()
        self._pos = 1.0 if valor else 0.0
        self.update()

    def paintEvent(self, _evento) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        r = QRectF(self.rect()).adjusted(2, 2, -2, -2)
        alto = r.height()
        apagado = QColor(estilo.INTERRUPTOR_APAGADO)
        encendido = QColor(estilo.INTERRUPTOR_ENCENDIDO)
        if not self.isEnabled():
            apagado = encendido = QColor(estilo.INTERRUPTOR_DESHABILITADO)
        # Mezcla de colores según la posición.
        c = QColor(
            int(apagado.red() + (encendido.red() - apagado.red()) * self._pos),
            int(apagado.green() + (encendido.green() - apagado.green()) * self._pos),
            int(apagado.blue() + (encendido.blue() - apagado.blue()) * self._pos),
        )
        p.setPen(Qt.NoPen)
        p.setBrush(c)
        p.drawRoundedRect(r, alto / 2, alto / 2)
        if self.hasFocus():
            p.setPen(QPen(QColor(estilo.ACENTO), 2))
            p.setBrush(Qt.NoBrush)
            p.drawRoundedRect(QRectF(self.rect()).adjusted(1, 1, -1, -1),
                              (alto + 2) / 2, (alto + 2) / 2)
        # Perilla.
        margen = 3
        d = alto - 2 * margen
        x = r.left() + margen + (r.width() - d - 2 * margen) * self._pos
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(estilo.BLANCO))
        p.drawEllipse(QRectF(x, r.top() + margen, d, d))
        p.end()


class Medidor(QWidget):
    """Barra horizontal que muestra un nivel de sonido (en dB, -60 a 0)."""

    MINIMO_DB = -60.0

    def __init__(self, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self._valor = 0.0   # 0..1
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.setMinimumWidth(120)

    def sizeHint(self) -> QSize:
        return QSize(200, 12)

    def poner_db(self, db: float) -> None:
        nuevo = (max(self.MINIMO_DB, min(0.0, db)) - self.MINIMO_DB) / -self.MINIMO_DB
        # Sube de golpe y baja suave, para que no tiemble.
        if nuevo >= self._valor:
            self._valor = nuevo
        else:
            self._valor = max(nuevo, self._valor - 0.08)
        self.update()

    def vaciar(self) -> None:
        """Baja a cero de golpe (cuando no pasa audio)."""
        self._valor = 0.0
        self.update()

    @property
    def valor(self) -> float:
        return self._valor

    def paintEvent(self, _evento) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        r = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        rad = r.height() / 2
        p.setPen(QPen(QColor(estilo.BORDE), 1))
        p.setBrush(QColor(estilo.MEDIDOR_FONDO))
        p.drawRoundedRect(r, rad, rad)
        if self._valor > 0.005:
            ancho = max(r.height(), r.width() * self._valor)
            color = QColor(estilo.MEDIDOR_NIVEL)
            if self._valor > 0.95:      # cerca del máximo: se está saturando
                color = QColor(estilo.MEDIDOR_SATURADO)
            p.setPen(Qt.NoPen)
            p.setBrush(color)
            p.drawRoundedRect(QRectF(r.left(), r.top(), ancho, r.height()), rad, rad)
        p.end()


class Punto(QWidget):
    """Circulito de color (para el estado)."""

    def __init__(self, color: str = estilo.GRIS, diametro: int = 14,
                 parent: Optional[QWidget] = None):
        super().__init__(parent)
        self._color = QColor(color)
        self.setFixedSize(diametro, diametro)

    def poner_color(self, color: str) -> None:
        self._color = QColor(color)
        self.update()

    def paintEvent(self, _evento) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        p.setPen(Qt.NoPen)
        p.setBrush(self._color)
        p.drawEllipse(QRectF(self.rect()).adjusted(1, 1, -1, -1))
        p.end()


class Aviso(QFrame):
    """Cartel de aviso con color (error, alerta o información) y botón opcional."""

    accion = Signal()
    accion_secundaria = Signal()

    def __init__(self, tipo: str = "error", parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.setObjectName("aviso")
        capa = QHBoxLayout(self)
        capa.setContentsMargins(12, 10, 12, 10)
        capa.setSpacing(10)
        textos = QVBoxLayout()
        textos.setSpacing(2)
        self.titulo = QLabel()
        self.titulo.setWordWrap(True)
        fuente = self.titulo.font()
        fuente.setBold(True)
        self.titulo.setFont(fuente)
        self.texto = QLabel()
        self.texto.setWordWrap(True)
        self.texto.setTextInteractionFlags(Qt.TextSelectableByMouse)
        textos.addWidget(self.titulo)
        textos.addWidget(self.texto)
        capa.addLayout(textos, 1)
        self.boton = QPushButton()
        self.boton.setVisible(False)
        self.boton.clicked.connect(self.accion.emit)
        self.boton_secundario = QPushButton()
        self.boton_secundario.setVisible(False)
        self.boton_secundario.clicked.connect(self.accion_secundaria.emit)
        # Con dos botones van uno abajo del otro, a la derecha.
        botones = QVBoxLayout()
        botones.setSpacing(6)
        botones.addWidget(self.boton)
        botones.addWidget(self.boton_secundario)
        capa.addLayout(botones)
        self.poner_tipo(tipo)
        self.setVisible(False)

    def poner_tipo(self, tipo: str) -> None:
        self.tipo = tipo
        fondo, borde, texto = {
            "error": estilo.AVISO_ERROR,
            "alerta": estilo.AVISO_ALERTA,
            "info": estilo.AVISO_INFO,
            "demo": estilo.AVISO_DEMO,
        }[tipo]
        self.setStyleSheet(
            f"QFrame#aviso {{ background: {fondo}; border: 1px solid {borde};"
            f" border-radius: 8px; }}"
            f" QFrame#aviso QLabel {{ color: {texto}; background: transparent; }}")

    def mostrar(self, titulo: str, texto: str = "", boton: Optional[str] = None,
                boton_secundario: Optional[str] = None) -> None:
        self.titulo.setText(titulo)
        self.texto.setText(texto)
        self.texto.setVisible(bool(texto))
        for b, t in ((self.boton, boton), (self.boton_secundario, boton_secundario)):
            b.setVisible(bool(t))
            if t:
                b.setText(t)
        self.setVisible(True)

    def ocultar(self) -> None:
        self.setVisible(False)
