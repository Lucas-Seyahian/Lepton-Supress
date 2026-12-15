"""
Instructivo "Cómo conectar Lepton Supress con Meet, Zoom, Teams o Zoiper".

Se usa de dos formas: como panel dentro de la ventana (cuando falta el
micrófono virtual) y como ventanita de ayuda (botón "Ayuda", que además tiene
un bloque corto de "Limpiar lo que escucho" con el botón "Abrir la guía
completa" (si el PDF está instalado) y el bloque "Acerca de" con el logo de
Lepton Sistemas, la versión y el botón "Buscar actualizaciones").

El micrófono virtual (VB-CABLE) lo instala el instalador de Lepton Supress. La
app en sí no descarga ni instala nada: solo explica y ofrece abrir la página
oficial de VB-CABLE en el navegador, como alternativa manual.

El micrófono virtual puede estar renombrado en Windows (por ejemplo
«Lepton Supress»): los textos usan el nombre real cuando se conoce y, si no,
«CABLE Output».
"""

from __future__ import annotations

import os
from typing import Optional

from PySide6.QtCore import Qt, QUrl, Signal
from PySide6.QtGui import QDesktopServices, QPixmap
from PySide6.QtWidgets import (QDialog, QDialogButtonBox, QHBoxLayout, QLabel,
                               QPushButton, QVBoxLayout, QWidget)

from lepton_supress.contrato import NOMBRE_APP
from lepton_supress.ui import estilo
from lepton_supress.ui.widgets import Tarjeta
from lepton_supress.version import __version__

URL_VB_CABLE = "https://vb-audio.com/Cable/"

TITULO = "Cómo conectar Lepton Supress con Meet, Zoom, Teams o Zoiper"

# Bloque corto de "Limpiar lo que escucho" y acceso a la guía en PDF (solo en la ventanita de Ayuda).
LLAMADA_TITULO = "Limpiar lo que escucho:"
LLAMADA_TEXTO = ("en Meet o Zoiper elegí como parlante el que dice la tarjeta; la llamada te "
                 "llega limpia a tus auriculares.")
BOTON_GUIA = "Abrir la guía completa"
NOMBRE_GUIA = "Guía de Lepton Supress.pdf"

INTRO = ("Lepton Supress limpia tu voz y la entrega a un «micrófono virtual». "
         "Meet, Zoom o Teams toman tu voz limpia desde ahí.")

FALTA = "En esta PC todavía no está instalado el micrófono virtual."

# Cuando todavía no se sabe cómo se llama (por ejemplo, falta instalarlo).
NOMBRE_SIN_INSTALAR = "el micrófono que se llama «Lepton Supress» (o «CABLE Output»)"
NOMBRE_DE_FABRICA = "CABLE Output"

PASO_INSTALAR = ("El micrófono virtual se instala con el instalador de Lepton "
                 "Supress. Si en esta PC falta, volvé a ejecutar «Instalar "
                 "Lepton Supress» (Windows va a pedir permiso de administrador). "
                 "Después de instalarlo hay que reiniciar la computadora.")
PASO_ENCENDER = "Abrir Lepton Supress y encender «Limpiar mi micrófono»."
PASO_ELEGIR = ("En Meet, Zoom o Teams, entrar a la configuración de audio y elegir "
               "como micrófono {nombre}.")

EN_USO = ("Mientras Lepton Supress está abierto, usa tu micrófono para pasar "
          "tu voz a la llamada (por eso Windows muestra el ícono de micrófono "
          "en uso). Si lo cerrás con «Salir», Meet, Zoom o Teams dejan de "
          "recibir tu voz por {nombre}: ahí hay que volver a elegir tu "
          "micrófono normal en la app de llamadas.")

# Texto de licencia pedido por el coordinador (obligatorio, visible en Ayuda).
LICENCIA = ("VB-CABLE es un producto de VB-Audio (www.vb-cable.com). VB-CABLE is "
            "a donationware, all participations are welcome.")
LICENCIA_EMPRESAS = "En empresas, VB-Audio pide una licencia por computadora."

MANUAL = (f"Si preferís instalarlo a mano, la página oficial es "
          f"<a href=\"{URL_VB_CABLE}\">{URL_VB_CABLE}</a>. El botón solo abre "
          f"esa página en tu navegador.")

BOTON = "Abrir la página de VB-CABLE"

PROBAR_TITULO = "¿Querés probar cómo limpia sin instalar nada?"
PROBAR_TEXTO = ("Podés escucharte por tus auriculares y comparar tu voz con y "
                "sin limpieza. Las llamadas no reciben tu voz así: es solo para probar.")
PROBAR_BOTON = "Probar escuchándome"

ACERCA_DE = f"{NOMBRE_APP} es un producto de Lepton Sistemas."
VERSION = f"Versión {__version__}"


def nombre_para_textos(nombre_virtual: Optional[str], falta_cable: bool) -> str:
    """Cómo nombrar al micrófono virtual en los textos (con comillas)."""
    if falta_cable:
        return NOMBRE_SIN_INSTALAR
    return f"«{nombre_virtual or NOMBRE_DE_FABRICA}»"


def ruta_logo_lepton() -> Optional[str]:
    """Logo original de Lepton Sistemas (recursos/), o None si no está."""
    raiz = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    ruta = os.path.join(raiz, "recursos", "lepton_sistemas_logo.png")
    return ruta if os.path.isfile(ruta) else None


def etiqueta_logo_lepton(parent: Optional[QWidget] = None) -> Optional[QLabel]:
    """El logo en su tamaño natural en píxeles de pantalla: nunca se agranda
    (con el escalado de Windows al 125 % o 150 % se ve un poco más chico)."""
    ruta = ruta_logo_lepton()
    if ruta is None:
        return None
    pm = QPixmap(ruta)
    if pm.isNull():
        return None
    etiqueta = QLabel(parent)
    etiqueta.setObjectName("logoLepton")
    etiqueta.setAlignment(Qt.AlignCenter)
    etiqueta.setAccessibleName("Lepton Sistemas")

    def poner():
        relacion = max(1.0, etiqueta.devicePixelRatioF())
        copia = QPixmap(pm)
        copia.setDevicePixelRatio(relacion)
        etiqueta.setPixmap(copia)

    poner()
    etiqueta.poner_logo = poner     # se vuelve a llamar al mostrarse (por la pantalla real)
    return etiqueta


def ruta_guia() -> Optional[str]:
    """La guía en PDF: la instalada (al lado de app\\, en la carpeta del programa) o, al
    correr desde el proyecto, la de guia\\. None si no está (entonces no hay botón)."""
    raiz = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    for ruta in (os.path.join(os.path.dirname(raiz), NOMBRE_GUIA),     # instalada
                 os.path.join(raiz, "guia", NOMBRE_GUIA)):              # proyecto
        if os.path.isfile(ruta):
            return ruta
    return None


def abrir_enlace(url: str) -> None:
    """Abre la página en el navegador. (Las pruebas la reemplazan.)"""
    QDesktopServices.openUrl(QUrl(url))


def abrir_archivo(ruta: str) -> None:
    """Abre un archivo con el programa de Windows (el PDF de la guía). (Las pruebas la reemplazan.)"""
    QDesktopServices.openUrl(QUrl.fromLocalFile(ruta))


def _abrir_guia() -> None:
    import lepton_supress.ui.ayuda as m
    ruta = m.ruta_guia()
    if ruta:
        m.abrir_archivo(ruta)


def _abrir(url: str) -> None:
    # Se busca la función en el módulo al momento del clic para poder reemplazarla.
    import lepton_supress.ui.ayuda as m
    m.abrir_enlace(url)


class PanelConexion(Tarjeta):
    """Panel con los pasos para conectar con la app de llamadas."""

    probar_escuchandome = Signal()     # el usuario quiere el modo prueba

    def __init__(self, falta_cable: bool = False, parent: Optional[QWidget] = None):
        super().__init__(TITULO, parent)
        self.setObjectName("tarjeta")
        self._falta = falta_cable
        self._nombre_virtual: Optional[str] = None
        fuente = self.titulo.font()
        fuente.setPointSizeF(fuente.pointSizeF() + 1)
        self.titulo.setFont(fuente)
        self.titulo.setWordWrap(True)

        self.falta = QLabel(FALTA)
        self.falta.setWordWrap(True)
        self.falta.setStyleSheet(f"color: {estilo.AVISO_ALERTA[2]}; font-weight: 600;")
        self.capa.addWidget(self.falta)

        intro = QLabel(INTRO)
        intro.setWordWrap(True)
        self.capa.addWidget(intro)

        self.pasos = []
        for i, paso in enumerate((PASO_INSTALAR, PASO_ENCENDER, PASO_ELEGIR), start=1):
            fila = QHBoxLayout()
            fila.setSpacing(8)
            numero = QLabel(str(i))
            numero.setAlignment(Qt.AlignCenter)
            numero.setFixedSize(24, 24)
            numero.setObjectName("numeroPaso")
            texto = QLabel(paso)
            texto.setWordWrap(True)
            fila.addWidget(numero, 0, Qt.AlignTop)
            fila.addWidget(texto, 1)
            self.capa.addLayout(fila)
            self.pasos.append(texto)

        self.en_uso = QLabel()
        self.en_uso.setWordWrap(True)
        self.en_uso.setStyleSheet(f"color: {estilo.AVISO_INFO[2]}; font-weight: 600;")
        self.capa.addWidget(self.en_uso)

        # Licencia de VB-CABLE (texto obligatorio) y la alternativa manual.
        self.licencia = QLabel(f"{LICENCIA}<br>{LICENCIA_EMPRESAS}<br><br>{MANUAL}")
        self.licencia.setWordWrap(True)
        self.licencia.setTextFormat(Qt.RichText)
        self.licencia.setOpenExternalLinks(False)
        self.licencia.linkActivated.connect(_abrir)
        self.licencia.setStyleSheet(
            f"background: {estilo.FONDO}; border-radius: 6px; padding: 8px;")
        self.capa.addWidget(self.licencia)

        self.boton = QPushButton(BOTON)
        self.boton.clicked.connect(lambda: _abrir(URL_VB_CABLE))
        fila_boton = QHBoxLayout()
        fila_boton.addStretch(1)
        fila_boton.addWidget(self.boton)
        self.capa.addLayout(fila_boton)

        # Bloque "modo prueba" (solo cuando falta el micrófono virtual).
        self.bloque_probar = QWidget()
        bp = QVBoxLayout(self.bloque_probar)
        bp.setContentsMargins(0, 6, 0, 0)
        bp.setSpacing(6)
        linea = QLabel()
        linea.setFixedHeight(1)
        linea.setStyleSheet(f"background: {estilo.BORDE};")
        bp.addWidget(linea)
        t = QLabel(PROBAR_TITULO)
        t.setWordWrap(True)
        t.setStyleSheet("font-weight: 600;")
        bp.addWidget(t)
        tx = QLabel(PROBAR_TEXTO)
        tx.setWordWrap(True)
        bp.addWidget(tx)
        self.boton_probar = QPushButton(PROBAR_BOTON)
        self.boton_probar.clicked.connect(self.probar_escuchandome.emit)
        fila_probar = QHBoxLayout()
        fila_probar.addStretch(1)
        fila_probar.addWidget(self.boton_probar)
        bp.addLayout(fila_probar)
        self.capa.addWidget(self.bloque_probar)
        self.capa.addStretch(1)     # el espacio sobrante va abajo, no entre los pasos
        self.poner_falta_cable(falta_cable)

    def poner_falta_cable(self, falta: bool, en_prueba: bool = False) -> None:
        self._falta = falta
        self.falta.setVisible(falta)
        # Si ya está en modo prueba, la salida está en el cartel de la ventana.
        self.bloque_probar.setVisible(falta and not en_prueba)
        self._poner_textos()

    def poner_microfono_virtual(self, nombre: Optional[str]) -> None:
        """Nombre real del micrófono virtual en Windows (None = no se sabe)."""
        self._nombre_virtual = nombre
        self._poner_textos()

    def _poner_textos(self) -> None:
        nombre = nombre_para_textos(self._nombre_virtual, self._falta)
        self.pasos[2].setText(PASO_ELEGIR.format(nombre=nombre))
        self.en_uso.setText(EN_USO.format(nombre=nombre))


class DialogoAyuda(QDialog):
    """Ventanita de ayuda con el mismo instructivo y "Acerca de".

    Con `buscar=True`, "Acerca de" tiene el botón "Buscar actualizaciones" (avisa
    con la señal `buscar_actualizaciones`; la ventana principal hace la búsqueda y
    contesta con `poner_busqueda`)."""

    buscar_actualizaciones = Signal()

    def __init__(self, parent: Optional[QWidget] = None, falta_cable: bool = False,
                 buscar: bool = False):
        super().__init__(parent)
        self.setWindowTitle("Ayuda - Lepton Supress")
        capa = QVBoxLayout(self)
        capa.setContentsMargins(14, 14, 14, 14)
        self.panel = PanelConexion(falta_cable=falta_cable)
        capa.addWidget(self.panel)

        # "Limpiar lo que escucho" en dos líneas y la guía completa (si está instalada).
        mas = Tarjeta()
        self.texto_llamada = QLabel(f"<b>{LLAMADA_TITULO}</b> {LLAMADA_TEXTO}")
        self.texto_llamada.setTextFormat(Qt.RichText)
        self.texto_llamada.setWordWrap(True)
        mas.capa.addWidget(self.texto_llamada)
        self.boton_guia = QPushButton(BOTON_GUIA)
        self.boton_guia.clicked.connect(_abrir_guia)
        self.boton_guia.setVisible(ruta_guia() is not None)
        fila_guia = QHBoxLayout()
        fila_guia.addStretch(1)
        fila_guia.addWidget(self.boton_guia)
        mas.capa.addLayout(fila_guia)
        capa.addWidget(mas)

        # Acerca de: logo original de Lepton Sistemas (sin agrandar).
        acerca = Tarjeta("Acerca de")
        self.logo = etiqueta_logo_lepton()
        if self.logo is not None:
            acerca.capa.addWidget(self.logo)
        texto = QLabel(ACERCA_DE)
        texto.setWordWrap(True)
        texto.setAlignment(Qt.AlignCenter)
        acerca.capa.addWidget(texto)
        self.version = QLabel(VERSION)
        self.version.setObjectName("version")
        self.version.setAlignment(Qt.AlignCenter)
        self.version.setTextInteractionFlags(Qt.TextSelectableByMouse)   # se puede copiar
        acerca.capa.addWidget(self.version)
        # Buscar actualizaciones (junto a la versión).
        from lepton_supress.ui.actualizar import BOTON_BUSCAR
        self.boton_buscar = QPushButton(BOTON_BUSCAR)
        self.boton_buscar.clicked.connect(self.buscar_actualizaciones.emit)
        fila_buscar = QHBoxLayout()
        fila_buscar.addStretch(1)
        fila_buscar.addWidget(self.boton_buscar)
        fila_buscar.addStretch(1)
        acerca.capa.addLayout(fila_buscar)
        self.resultado_busqueda = QLabel()
        self.resultado_busqueda.setObjectName("resultadoBusqueda")
        self.resultado_busqueda.setWordWrap(True)
        self.resultado_busqueda.setAlignment(Qt.AlignCenter)
        self.resultado_busqueda.setVisible(False)
        acerca.capa.addWidget(self.resultado_busqueda)
        self.boton_buscar.setVisible(buscar)
        capa.addWidget(acerca)

        botones = QDialogButtonBox(QDialogButtonBox.Close)
        botones.button(QDialogButtonBox.Close).setText("Cerrar")
        botones.rejected.connect(self.reject)
        capa.addWidget(botones)
        # Ancho fijo y alto justo para el texto (sin espacio vacío abajo).
        self.setFixedWidth(460)
        self._ajustar()

    def poner_busqueda(self, texto: str, buscando: bool = False) -> None:
        """Muestra el resultado de "Buscar actualizaciones" (o "Buscando…")."""
        self.resultado_busqueda.setText(texto)
        self.resultado_busqueda.setVisible(bool(texto))
        self.boton_buscar.setEnabled(not buscando)
        self._ajustar()

    def _ajustar(self) -> None:
        capa = self.layout()
        capa.activate()
        if capa.hasHeightForWidth():
            self.resize(460, capa.totalHeightForWidth(460))

    def showEvent(self, evento) -> None:
        if self.logo is not None:
            self.logo.poner_logo()
        super().showEvent(evento)
