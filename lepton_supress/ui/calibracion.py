"""
Asistente "Calibrar mi voz".

Pasos: explicación -> leer un texto en voz alta (~20 s, con barra de progreso)
-> resultado (listo, o error si no se detectó voz).

El servicio avisa el progreso desde otro hilo; el puente lo convierte en
señales de Qt, así que acá todo llega en el hilo de la ventana.
"""

from __future__ import annotations

from typing import Optional

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtWidgets import (QDialog, QHBoxLayout, QLabel, QProgressBar,
                               QPushButton, QStackedWidget, QVBoxLayout, QWidget)

from lepton_supress.contrato import Config
from lepton_supress.ui import estilo

SEGUNDOS = 20.0
ANCHO = 480
MARGEN_ESPERA = 30.0   # si el resultado no llega en SEGUNDOS + esto, se avisa error

TEXTO_PARA_LEER = (
    "Hola, estoy probando el micrófono para que mis llamadas se escuchen "
    "claras. Hoy es un día tranquilo en la oficina: revisé el correo, preparé "
    "un café y ordené los papeles del escritorio. Más tarde tengo una reunión "
    "con el equipo para repasar los pedidos de la semana. Si me escuchan bien, "
    "sigo leyendo con calma hasta que se complete la barra."
)

ERROR_SIN_RESPUESTA = ("La calibración no terminó. Probá de nuevo en un "
                       "momento.")

PAG_INTRO, PAG_GRABANDO, PAG_LISTO, PAG_ERROR = range(4)


def _etiqueta(texto: str, negrita: bool = False, mas: float = 0.0,
              suave: bool = False) -> QLabel:
    l = QLabel(texto)
    l.setWordWrap(True)
    f = l.font()
    if negrita:
        f.setBold(True)
    if mas:
        f.setPointSizeF(f.pointSizeF() + mas)
    l.setFont(f)
    if suave:
        l.setObjectName("suave")
    return l


class AsistenteCalibracion(QDialog):
    """Ventanita que guía la calibración de la voz."""

    calibrado = Signal(float)    # nivel de voz medido (dBFS)

    def __init__(self, puente, cfg: Config, parent: Optional[QWidget] = None,
                 segundos: float = SEGUNDOS, espera_maxima: Optional[float] = None):
        super().__init__(parent)
        self.puente = puente
        self.cfg = cfg
        self.segundos = segundos
        self.espera_maxima = espera_maxima if espera_maxima is not None else segundos + MARGEN_ESPERA
        self.grabando = False
        self.nivel: Optional[float] = None
        self.error: Optional[str] = None

        self.setWindowTitle("Calibrar mi voz - Lepton Supress")
        self.setFixedWidth(ANCHO)
        capa = QVBoxLayout(self)
        capa.setContentsMargins(18, 16, 18, 16)
        self.paginas = QStackedWidget()
        capa.addWidget(self.paginas)
        self.paginas.addWidget(self._pagina_intro())
        self.paginas.addWidget(self._pagina_grabando())
        self.paginas.addWidget(self._pagina_listo())
        self.paginas.addWidget(self._pagina_error())

        self._vigia = QTimer(self)
        self._vigia.setSingleShot(True)
        self._vigia.timeout.connect(self._sin_respuesta)

        self._ir_a(PAG_INTRO)
        puente.calibracion_progreso.connect(self._progreso)
        puente.calibracion_terminada.connect(self._terminada)

    # ------------------------------------------------------------------
    def _botonera(self, *botones: QPushButton) -> QHBoxLayout:
        fila = QHBoxLayout()
        fila.addStretch(1)
        for b in botones:
            fila.addWidget(b)
        return fila

    def _pagina_intro(self) -> QWidget:
        w = QWidget()
        c = QVBoxLayout(w)
        c.setContentsMargins(0, 0, 0, 0)
        c.setSpacing(10)
        c.addWidget(_etiqueta("Calibrar mi voz", negrita=True, mas=4))
        c.addWidget(_etiqueta(
            "Para sacar las voces de fondo, Lepton Supress necesita conocer "
            "tu voz. Tarda unos 20 segundos."))
        pasos = ("1.  Ponete los auriculares con micrófono.",
                 "2.  Vas a leer en voz alta un texto corto.",
                 "3.  Hablá normal, como en una llamada.")
        for p in pasos:
            c.addWidget(_etiqueta(p))
        c.addStretch(1)
        self.boton_ahora_no = QPushButton("Ahora no")
        self.boton_ahora_no.clicked.connect(self.reject)
        self.boton_empezar = QPushButton("Empezar")
        self.boton_empezar.setObjectName("principal")
        self.boton_empezar.setDefault(True)
        self.boton_empezar.clicked.connect(self.empezar)
        c.addLayout(self._botonera(self.boton_ahora_no, self.boton_empezar))
        return w

    def _pagina_grabando(self) -> QWidget:
        w = QWidget()
        c = QVBoxLayout(w)
        c.setContentsMargins(0, 0, 0, 0)
        c.setSpacing(10)
        c.addWidget(_etiqueta("Leé este texto en voz alta:", negrita=True, mas=2))
        texto = _etiqueta(TEXTO_PARA_LEER, mas=2)
        texto.setStyleSheet(
            f"background: {estilo.TARJETA}; border: 1px solid {estilo.BORDE};"
            f" border-radius: 8px; padding: 12px;")
        c.addWidget(texto)
        self.barra = QProgressBar()
        self.barra.setRange(0, 100)
        self.barra.setValue(0)
        self.barra.setFormat("%p %")
        c.addWidget(self.barra)
        self.aviso_grabando = _etiqueta(
            "Escuchando… seguí leyendo hasta que se complete la barra.", suave=True)
        c.addWidget(self.aviso_grabando)
        return w

    def _pagina_listo(self) -> QWidget:
        w = QWidget()
        c = QVBoxLayout(w)
        c.setContentsMargins(0, 0, 0, 0)
        c.setSpacing(10)
        titulo = _etiqueta("¡Listo! Tu voz quedó calibrada.", negrita=True, mas=4)
        titulo.setStyleSheet(f"color: {estilo.VERDE};")
        c.addWidget(titulo)
        c.addWidget(_etiqueta(
            "Ahora Lepton Supress puede distinguir tu voz de las voces de "
            "fondo. Si cambiás de auriculares o de lugar, podés volver a "
            "calibrar cuando quieras."))
        c.addStretch(1)
        self.boton_terminar = QPushButton("Terminar")
        self.boton_terminar.setObjectName("principal")
        self.boton_terminar.clicked.connect(self.accept)
        c.addLayout(self._botonera(self.boton_terminar))
        return w

    def _pagina_error(self) -> QWidget:
        w = QWidget()
        c = QVBoxLayout(w)
        c.setContentsMargins(0, 0, 0, 0)
        c.setSpacing(10)
        titulo = _etiqueta("No se pudo calibrar", negrita=True, mas=4)
        titulo.setStyleSheet(f"color: {estilo.ROJO};")
        c.addWidget(titulo)
        self.texto_error = _etiqueta("")
        c.addWidget(self.texto_error)
        c.addStretch(1)
        self.boton_cerrar = QPushButton("Cerrar")
        self.boton_cerrar.clicked.connect(self.reject)
        self.boton_reintentar = QPushButton("Probar de nuevo")
        self.boton_reintentar.setObjectName("principal")
        self.boton_reintentar.clicked.connect(self.empezar)
        c.addLayout(self._botonera(self.boton_cerrar, self.boton_reintentar))
        return w

    # ------------------------------------------------------------------
    def _ir_a(self, indice: int) -> None:
        """Cambia de paso y ajusta el alto para que no se corte ningún texto."""
        self.paginas.setCurrentIndex(indice)
        capa = self.layout()
        m = capa.contentsMargins()
        ancho_util = ANCHO - m.left() - m.right()
        pagina = self.paginas.currentWidget().layout()
        pagina.activate()
        alto = pagina.totalHeightForWidth(ancho_util) if pagina.hasHeightForWidth()             else pagina.totalSizeHint().height()
        self.setFixedHeight(alto + m.top() + m.bottom())

    def empezar(self) -> None:
        self.grabando = True
        self.nivel = None
        self.error = None
        self.barra.setValue(0)
        self._ir_a(PAG_GRABANDO)
        self.puente.calibrar(self.cfg, self.segundos)
        self._vigia.start(int(self.espera_maxima * 1000))

    def _progreso(self, fraccion: float) -> None:
        if self.grabando:
            self.barra.setValue(int(round(max(0.0, min(1.0, fraccion)) * 100)))

    def _terminada(self, nivel, error) -> None:
        if not self.grabando:
            return
        self.grabando = False
        self._vigia.stop()
        if nivel is not None and error is None:
            self.nivel = float(nivel)
            self.barra.setValue(100)
            self._ir_a(PAG_LISTO)
            self.calibrado.emit(self.nivel)
        else:
            self.error = error or ERROR_SIN_RESPUESTA
            self.texto_error.setText(self.error)
            self._ir_a(PAG_ERROR)

    def _sin_respuesta(self) -> None:
        self._terminada(None, ERROR_SIN_RESPUESTA)

    # Mientras graba no se puede cerrar (la grabación no se puede cancelar).
    def reject(self) -> None:
        if self.grabando:
            return
        super().reject()

    def closeEvent(self, evento) -> None:
        if self.grabando:
            evento.ignore()
            return
        super().closeEvent(evento)

    def done(self, r: int) -> None:
        try:
            self.puente.calibracion_progreso.disconnect(self._progreso)
            self.puente.calibracion_terminada.disconnect(self._terminada)
        except (RuntimeError, TypeError):
            pass
        super().done(r)
