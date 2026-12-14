"""
Avisos y diálogo de actualización de Lepton Supress (la parte de la ventana).

La lógica (leer el actualizacion.json, bajar, verificar, abrir el instalador)
está en lepton_supress\\actualizaciones.py. Acá:

  - Revisor: hace la revisión en un hilo aparte (nunca traba la ventana ni el
    audio) y avisa el resultado con una señal de Qt.
  - DialogoActualizacion: "Hay una versión nueva" con "Qué trae" y los tres
    botones (Actualizar ahora / Más tarde / No avisarme de esta versión). Al
    actualizar, baja el instalador en un hilo aparte mostrando el progreso (con
    "Cancelar"), lo verifica y lo abre en modo actualización.

Nunca se actualiza sin que la persona toque "Actualizar ahora".
"""

from __future__ import annotations

import html
import threading
from typing import Optional

from PySide6.QtCore import QObject, Qt, Signal
from PySide6.QtWidgets import (QDialog, QHBoxLayout, QLabel, QProgressBar,
                               QPushButton, QStackedWidget, QVBoxLayout, QWidget)

from lepton_supress import actualizaciones
from lepton_supress.ui import estilo

# --- Textos (sin jerga) --------------------------------------------------------
GLOBO_TITULO = "Hay una versión nueva de Lepton Supress"
GLOBO_TEXTO = "Ya está la versión {version}. Hacé clic acá para ver qué trae."

CARTEL_TITULO = "Hay una versión nueva de Lepton Supress: la {version}"
CARTEL_TEXTO = "Podés ver qué trae y actualizar cuando quieras. Tu configuración se mantiene."
CARTEL_BOTON = "Ver qué trae"

BANDEJA_ITEM = "Actualizar a la versión {version}…"

CASILLA = "Avisarme cuando haya una versión nueva"

BOTON_BUSCAR = "Buscar actualizaciones"
BUSCANDO = "Buscando…"
YA_ESTA = "Ya tenés la última versión ({version})."
HAY_NUEVA = "Hay una versión nueva: la {version}."
NO_PUDE = "No pude revisar. Fijate si hay internet y probá de nuevo."

DIALOGO_TITULO_VENTANA = "Versión nueva - Lepton Supress"
DIALOGO_TITULO = "Hay una versión nueva de Lepton Supress"
DIALOGO_VERSIONES = "Versión nueva: {nueva}. La que tenés ahora: {instalada}."
QUE_TRAE = "Qué trae"
EN_LA_VERSION = "En la versión {version}:"
NOTA_ACTUALIZAR = ("Al actualizar, Lepton Supress se cierra un momento y se vuelve a abrir "
                   "sola. Tu configuración se mantiene. Mejor no hacerlo en medio de una llamada.")
NO_INSTALADA = ("Esta copia de Lepton Supress no se instaló con el instalador, así que "
                "no se puede actualizar sola.")
BOTON_ACTUALIZAR = "Actualizar ahora"
BOTON_MAS_TARDE = "Más tarde"
BOTON_NO_AVISAR = "No avisarme de esta versión"

BAJANDO = "Bajando la actualización…"
BAJADO_DE = "{bajado} de {total} MB"
REVISANDO = "Revisando que la descarga esté completa…"
BOTON_CANCELAR = "Cancelar"
LISTO = ("Listo: se abrió el instalador. Lepton Supress se va a cerrar y en un momento "
         "se vuelve a abrir sola, ya actualizada.")
BOTON_CERRAR = "Cerrar"

ANCHO = 460

# Elecciones del diálogo.
ELIGIO_ACTUALIZAR = "actualizar"
ELIGIO_MAS_TARDE = "mas_tarde"
ELIGIO_NO_AVISAR = "no_avisar"


def _mb(n: int) -> str:
    return f"{n / 1048576:.0f}"


def texto_novedades(nueva: actualizaciones.Nueva) -> str:
    """Las novedades en HTML simple (escapadas: vienen de internet).
    Si se saltearon versiones, van todas, la más nueva arriba."""
    partes = []
    varias = len(nueva.novedades) > 1
    for version, frases in nueva.novedades:
        if varias:
            partes.append(f"<p style='margin:6px 0 2px 0'><b>{html.escape(EN_LA_VERSION.format(version=version))}</b></p>")
        items = "".join(f"<li>{html.escape(f)}</li>" for f in frases)
        partes.append(f"<ul style='margin-top:2px; margin-bottom:2px; -qt-list-indent:1'>{items}</ul>")
    return "".join(partes)


class Revisor(QObject):
    """Revisa en un hilo aparte. Avisa con `terminado(resultado)`; después,
    `tomar_manual()` dice si la pidió alguien con el botón "Buscar actualizaciones"."""

    terminado = Signal(object)

    def __init__(self, parent: Optional[QObject] = None):
        super().__init__(parent)
        self.ocupado = False
        self._manual = False
        self.terminado.connect(self._liberar)

    def revisar(self, actualizador, manual: bool) -> None:
        """Si ya hay una revisión en curso, su resultado vale también para esta."""
        self._manual = self._manual or manual
        if self.ocupado:
            return
        self.ocupado = True

        def trabajo():
            try:
                resultado = actualizador.revisar()
            except Exception as exc:          # nunca debería pasar: revisar() no lanza
                resultado = actualizaciones.Resultado(actualizaciones.ERROR, detalle=repr(exc))
            self.terminado.emit(resultado)       # llega a la ventana por la cola de Qt

        threading.Thread(target=trabajo, name="lepton-actualizaciones", daemon=True).start()

    def _liberar(self, _resultado) -> None:
        self.ocupado = False

    def tomar_manual(self) -> bool:
        """¿Alguien pidió esta revisión con el botón? (y se olvida el pedido)."""
        manual, self._manual = self._manual, False
        return manual


class _Descarga(QObject):
    """Baja, verifica y abre el instalador en un hilo aparte."""

    progreso = Signal(int, int)
    revisando = Signal()
    terminado = Signal(bool, str)       # (salió bien, mensaje si salió mal)

    def __init__(self, actualizador, publicada, parent: Optional[QObject] = None):
        super().__init__(parent)
        self.actualizador = actualizador
        self.publicada = publicada
        self.cancelado = threading.Event()
        self._ultimo = -1

    def empezar(self) -> None:
        threading.Thread(target=self._trabajo, name="lepton-descarga", daemon=True).start()

    def _avance(self, bajado: int, total: int) -> None:
        por_mil = int(bajado * 1000 / max(1, total))
        if por_mil != self._ultimo:          # no inundar la ventana de señales
            self._ultimo = por_mil
            self.progreso.emit(bajado, total)

    def _trabajo(self) -> None:
        try:
            ruta = self.actualizador.descargar(self.publicada, self._avance, self.cancelado)
            if self.cancelado.is_set():
                raise actualizaciones.ErrorDescarga(actualizaciones.DESCARGA_CANCELADA)
            self.revisando.emit()
            self.actualizador.lanzar(ruta, self.publicada)
        except actualizaciones.ErrorDescarga as exc:
            self.terminado.emit(False, exc.mensaje)
            return
        except Exception:
            self.terminado.emit(False, actualizaciones.NO_SE_PUDO_ABRIR)
            return
        self.terminado.emit(True, "")


class DialogoActualizacion(QDialog):
    """Diálogo "Hay una versión nueva". `eleccion` dice qué tocó la persona."""

    mas_tarde = Signal()
    no_avisar = Signal()

    def __init__(self, nueva: actualizaciones.Nueva, actualizador,
                 puede_actualizar: bool, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.nueva = nueva
        self.actualizador = actualizador
        self.puede_actualizar = puede_actualizar
        self.eleccion: Optional[str] = None
        self.descarga: Optional[_Descarga] = None
        self.salio_bien: Optional[bool] = None
        self.setWindowTitle(DIALOGO_TITULO_VENTANA)
        self.setFixedWidth(ANCHO)
        capa = QVBoxLayout(self)
        capa.setContentsMargins(18, 16, 18, 16)
        capa.setSpacing(10)
        self.paginas = QStackedWidget()
        capa.addWidget(self.paginas)
        self.paginas.addWidget(self._pagina_info())
        self.paginas.addWidget(self._pagina_descarga())
        self.paginas.addWidget(self._pagina_final())
        self._ajustar()

    # ------------------------------------------------------------------
    def _pagina_info(self) -> QWidget:
        p = QWidget()
        c = QVBoxLayout(p)
        c.setContentsMargins(0, 0, 0, 0)
        c.setSpacing(8)
        titulo = QLabel(DIALOGO_TITULO)
        titulo.setWordWrap(True)
        f = titulo.font()
        f.setBold(True)
        f.setPointSizeF(f.pointSizeF() + 4)
        titulo.setFont(f)
        c.addWidget(titulo)
        self.versiones = QLabel(DIALOGO_VERSIONES.format(
            nueva=self.nueva.version, instalada=self.actualizador.instalada))
        self.versiones.setWordWrap(True)
        c.addWidget(self.versiones)
        que = QLabel(QUE_TRAE)
        que.setObjectName("tituloTarjeta")
        c.addWidget(que)
        self.novedades = QLabel(texto_novedades(self.nueva))
        self.novedades.setTextFormat(Qt.RichText)
        self.novedades.setWordWrap(True)
        self.novedades.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.novedades.setOpenExternalLinks(False)
        c.addWidget(self.novedades)
        self.nota = QLabel(NOTA_ACTUALIZAR if self.puede_actualizar else NO_INSTALADA)
        self.nota.setWordWrap(True)
        fondo, borde, texto = estilo.AVISO_INFO if self.puede_actualizar else estilo.AVISO_ALERTA
        self.nota.setStyleSheet(f"background: {fondo}; border: 1px solid {borde}; color: {texto};"
                                f" border-radius: 6px; padding: 8px;")
        c.addWidget(self.nota)
        fila = QHBoxLayout()
        fila.setSpacing(8)
        self.boton_no_avisar = QPushButton(BOTON_NO_AVISAR)
        self.boton_no_avisar.clicked.connect(self._no_avisar)
        self.boton_mas_tarde = QPushButton(BOTON_MAS_TARDE)
        self.boton_mas_tarde.clicked.connect(self._mas_tarde)
        self.boton_actualizar = QPushButton(BOTON_ACTUALIZAR)
        self.boton_actualizar.setObjectName("principal")
        self.boton_actualizar.clicked.connect(self.actualizar_ahora)
        self.boton_actualizar.setVisible(self.puede_actualizar)
        fila.addWidget(self.boton_no_avisar)
        fila.addStretch(1)
        fila.addWidget(self.boton_mas_tarde)
        fila.addWidget(self.boton_actualizar)
        c.addLayout(fila)
        if self.puede_actualizar:
            self.boton_actualizar.setDefault(True)
        else:
            self.boton_mas_tarde.setDefault(True)
        return p

    def _pagina_descarga(self) -> QWidget:
        p = QWidget()
        c = QVBoxLayout(p)
        c.setContentsMargins(0, 0, 0, 0)
        c.setSpacing(8)
        self.etiqueta_descarga = QLabel(BAJANDO)
        self.etiqueta_descarga.setWordWrap(True)
        f = self.etiqueta_descarga.font()
        f.setBold(True)
        self.etiqueta_descarga.setFont(f)
        c.addWidget(self.etiqueta_descarga)
        self.barra = QProgressBar()
        self.barra.setRange(0, 1000)
        self.barra.setTextVisible(False)
        c.addWidget(self.barra)
        self.cuanto = QLabel(BAJADO_DE.format(bajado=0, total=_mb(self.nueva.publicada.tamano)))
        self.cuanto.setObjectName("suave")
        c.addWidget(self.cuanto)
        fila = QHBoxLayout()
        fila.addStretch(1)
        self.boton_cancelar = QPushButton(BOTON_CANCELAR)
        self.boton_cancelar.clicked.connect(self.cancelar)
        fila.addWidget(self.boton_cancelar)
        c.addLayout(fila)
        c.addStretch(1)
        return p

    def _pagina_final(self) -> QWidget:
        p = QWidget()
        c = QVBoxLayout(p)
        c.setContentsMargins(0, 0, 0, 0)
        c.setSpacing(10)
        self.etiqueta_final = QLabel()
        self.etiqueta_final.setWordWrap(True)
        c.addWidget(self.etiqueta_final)
        fila = QHBoxLayout()
        fila.addStretch(1)
        self.boton_cerrar = QPushButton(BOTON_CERRAR)
        self.boton_cerrar.clicked.connect(self.accept)
        fila.addWidget(self.boton_cerrar)
        c.addLayout(fila)
        c.addStretch(1)
        return p

    def _ajustar(self) -> None:
        capa = self.layout()
        capa.activate()
        if capa.hasHeightForWidth():
            self.resize(ANCHO, capa.totalHeightForWidth(ANCHO))

    # ------------------------------------------------------------------
    def _mas_tarde(self) -> None:
        self.eleccion = ELIGIO_MAS_TARDE
        self.mas_tarde.emit()
        self.reject()

    def _no_avisar(self) -> None:
        self.eleccion = ELIGIO_NO_AVISAR
        self.no_avisar.emit()
        self.reject()

    def actualizar_ahora(self) -> None:
        """Solo con el clic de la persona: baja, verifica y abre el instalador."""
        if not self.puede_actualizar or self.descarga is not None:
            return
        self.eleccion = ELIGIO_ACTUALIZAR
        self.paginas.setCurrentIndex(1)
        self.descarga = _Descarga(self.actualizador, self.nueva.publicada, self)
        self.descarga.progreso.connect(self._progreso)
        self.descarga.revisando.connect(self._revisando)
        self.descarga.terminado.connect(self._terminado)
        self.descarga.empezar()

    def _progreso(self, bajado: int, total: int) -> None:
        self.barra.setValue(int(bajado * 1000 / max(1, total)))
        self.cuanto.setText(BAJADO_DE.format(bajado=_mb(bajado), total=_mb(total)))

    def _revisando(self) -> None:
        self.etiqueta_descarga.setText(REVISANDO)
        self.boton_cancelar.setEnabled(False)

    def _terminado(self, bien: bool, mensaje: str) -> None:
        self.salio_bien = bien
        if not bien and mensaje == actualizaciones.DESCARGA_CANCELADA:
            self.reject()
            return
        self.etiqueta_final.setText(LISTO if bien else mensaje)
        self.paginas.setCurrentIndex(2)

    def cancelar(self) -> None:
        if self.descarga is not None:
            self.descarga.cancelado.set()
        self.boton_cancelar.setEnabled(False)

    def reject(self) -> None:
        # Cerrar la ventanita durante la descarga la cancela (no queda nada a medias).
        if self.descarga is not None and self.salio_bien is None:
            self.descarga.cancelado.set()
        super().reject()
