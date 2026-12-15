"""
Ícono en la bandeja del sistema (junto al reloj de Windows) y su menú.

Menú (clic derecho):
    Abrir Lepton Supress
    Limpiar mi micrófono            (tildable)
    Limpiar lo que escucho          (tildable; lo que llega de la llamada)
    Mi micrófono  >  Automático (el que usa Windows) / cada micrófono real /
                     Actualizar lista
    Qué limpiar de mi voz  >  Solo ruido / Ruido y voces de fondo
    Actualizar a la versión X…      (solo si hay una versión nueva para avisar)
    Salir

La bandeja no decide nada: avisa con señales y la ventana hace lo mismo que
haría con sus propios controles (así todo queda sincronizado).
"""

from __future__ import annotations

from typing import Optional

from PySide6.QtCore import QObject, Signal
from PySide6.QtGui import QAction, QActionGroup
from PySide6.QtWidgets import QMenu, QSystemTrayIcon

from lepton_supress.contrato import MODO_RUIDO, MODO_RUIDO_Y_VOCES, NOMBRE_APP, buscar_nombre
from lepton_supress.ui.icono import VARIANTES, crear_icono

TEXTO_AUTOMATICO = "Automático (el que usa Windows)"
LARGO_TOOLTIP = 127     # Windows corta el texto del ícono en 127 caracteres

# Qué ícono va en cada situación de la ventana.
VARIANTE_DE = {
    "apagado": "apagado",
    "pasa": "apagado",
    "buscando": "normal",
    "preparando": "normal",
    "limpiando": "limpiando",
    "sin_limpiar": "aviso",
    "error": "error",
    "prueba": "aviso",      # modo prueba: la voz limpia no va a las llamadas
}


def es_cable_microfono(disp) -> bool:
    """¿Es el lado micrófono del cable virtual ("CABLE Output")? No se ofrece."""
    from lepton_supress.ui.probar import es_cable
    return es_cable(disp)


class Bandeja(QObject):
    """Ícono con menú. Emite pedidos; la ventana los atiende."""

    pedir_abrir = Signal()
    pedir_alternar = Signal()
    pedir_alternar_llamada = Signal()   # "Limpiar lo que escucho"
    pedir_microfono = Signal(object)    # nombre del micrófono, o None = Automático
    pedir_actualizar = Signal()         # volver a buscar micrófonos
    pedir_modo = Signal(str)            # MODO_RUIDO o MODO_RUIDO_Y_VOCES
    pedir_salir = Signal()
    pedir_nueva_version = Signal()      # ver la versión nueva (ítem del menú o clic en su globo)

    def __init__(self, parent: Optional[QObject] = None, demostracion: bool = False):
        super().__init__(parent)
        self.nombre = f"{NOMBRE_APP} (demostración)" if demostracion else NOMBRE_APP
        self._iconos = {v: crear_icono(v) for v in VARIANTES}
        self.icono = QSystemTrayIcon(self._iconos["apagado"], self)
        self.menu = QMenu()
        self.menu.setToolTipsVisible(True)

        self.accion_abrir = QAction("Abrir Lepton Supress", self.menu)
        self.accion_abrir.triggered.connect(self.pedir_abrir.emit)
        self.accion_alternar = QAction("Limpiar mi micrófono", self.menu)
        self.accion_alternar.setCheckable(True)
        self.accion_alternar.triggered.connect(lambda _c: self.pedir_alternar.emit())
        self.accion_llamada = QAction("Limpiar lo que escucho", self.menu)
        self.accion_llamada.setCheckable(True)
        self.accion_llamada.triggered.connect(lambda _c: self.pedir_alternar_llamada.emit())

        # Submenú Micrófono (se rearma cuando llega la lista).
        self.menu_microfono = QMenu("Mi micrófono", self.menu)
        self.menu_microfono.setToolTipsVisible(True)
        self.grupo_microfono = QActionGroup(self.menu_microfono)
        self.grupo_microfono.setExclusive(True)
        # Dueña: la bandeja (no el submenú), así no se borra al rearmar la lista.
        self.accion_actualizar = QAction("Actualizar lista", self)
        self.accion_actualizar.triggered.connect(self.pedir_actualizar.emit)
        self.acciones_microfono: list = []
        self._firma_microfonos = None

        # Submenú Qué limpiar.
        self.menu_modo = QMenu("Qué limpiar de mi voz", self.menu)
        grupo_modo = QActionGroup(self.menu_modo)
        grupo_modo.setExclusive(True)
        self.accion_ruido = QAction("Solo ruido", self.menu_modo)
        self.accion_voces = QAction("Ruido y voces de fondo", self.menu_modo)
        for accion, modo in ((self.accion_ruido, MODO_RUIDO),
                             (self.accion_voces, MODO_RUIDO_Y_VOCES)):
            accion.setCheckable(True)
            grupo_modo.addAction(accion)
            accion.triggered.connect(lambda _c, m=modo: self.pedir_modo.emit(m))
            self.menu_modo.addAction(accion)

        # Versión nueva: se agrega al menú solo cuando hay una para avisar.
        self.accion_nueva_version = QAction("", self)
        self.accion_nueva_version.triggered.connect(self.pedir_nueva_version.emit)

        self.accion_salir = QAction("Salir", self.menu)
        self.accion_salir.triggered.connect(self.pedir_salir.emit)

        self.menu.addAction(self.accion_abrir)
        self.menu.addSeparator()
        self.menu.addAction(self.accion_alternar)
        self.menu.addMenu(self.menu_microfono)
        self.menu.addMenu(self.menu_modo)
        self.menu.addSeparator()
        self.menu.addAction(self.accion_salir)
        # Al abrir el menú (o el submenú) se pide la lista de nuevo, sin esperar.
        self.menu.aboutToShow.connect(self.pedir_actualizar.emit)

        self.icono.setContextMenu(self.menu)
        self.icono.activated.connect(self._activado)
        self.icono.messageClicked.connect(self._globo_tocado)
        self.tipo_ultimo_globo = ""
        self.variante = "apagado"
        self._tip_microfono = ""          # texto del ícono: parte del micrófono
        self._tip_llamada: Optional[str] = None   # y de "Limpiar lo que escucho"
        self.poner_microfonos([], None)
        self.poner_situacion("apagado", False)
        self.poner_llamada(False, visible=False)

    # ------------------------------------------------------------------
    def _activado(self, motivo) -> None:
        # Clic izquierdo o doble clic sobre el ícono: abrir la ventana.
        if motivo in (QSystemTrayIcon.Trigger, QSystemTrayIcon.DoubleClick):
            self.pedir_abrir.emit()

    def _globo_tocado(self) -> None:
        if self.tipo_ultimo_globo == "actualizacion":
            self.pedir_nueva_version.emit()

    def poner_nueva_version(self, texto: Optional[str]) -> None:
        """Muestra (con ese texto) u oculta el ítem "Actualizar a la versión X…"."""
        esta = self.accion_nueva_version in self.menu.actions()
        if texto:
            self.accion_nueva_version.setText(texto)
            if not esta:
                self.menu.insertAction(self.accion_salir, self.accion_nueva_version)
        elif esta:
            self.menu.removeAction(self.accion_nueva_version)

    def poner_situacion(self, situacion: str, encendido: bool, texto: Optional[str] = None,
                        microfono: Optional[str] = None, puede_encender: bool = True) -> None:
        """Cambia ícono, texto al pasar el mouse y el tilde de "Limpiar mi micrófono"."""
        variante = VARIANTE_DE.get(situacion, "apagado")
        if variante != self.variante:
            self.icono.setIcon(self._iconos[variante])
            self.variante = variante
        tip = f"{self.nombre} — {texto or situacion}"
        if microfono:
            tip += f" · {microfono}"
        self._tip_microfono = tip
        self._poner_tip()
        self.accion_alternar.setChecked(bool(encendido))
        self.accion_alternar.setEnabled(bool(puede_encender) or bool(encendido))

    def _poner_tip(self) -> None:
        """Texto del ícono: lo del micrófono y, si está la función, lo que se escucha."""
        tip = self._tip_microfono
        if self._tip_llamada:
            tip += f" · {self._tip_llamada}"
        if len(tip) > LARGO_TOOLTIP:
            tip = tip[:LARGO_TOOLTIP - 1] + "…"
        self.icono.setToolTip(tip)

    def poner_llamada(self, prendido: bool, visible: bool = True,
                      texto: Optional[str] = None) -> None:
        """Tilde de "Limpiar lo que escucho" (fuera del menú si la app no tiene esa función).
        `texto`: su estado para el texto del ícono (por ejemplo «Lo que escucho: limpiando»)."""
        esta = self.accion_llamada in self.menu.actions()
        if visible and not esta:
            self.menu.insertAction(self.menu_microfono.menuAction(), self.accion_llamada)
        elif not visible and esta:
            self.menu.removeAction(self.accion_llamada)
        self.accion_llamada.setChecked(bool(prendido))
        nuevo = texto if visible else None
        if nuevo != self._tip_llamada:
            self._tip_llamada = nuevo
            self._poner_tip()

    def poner_modo(self, modo: str) -> None:
        (self.accion_voces if modo == MODO_RUIDO_Y_VOCES else self.accion_ruido).setChecked(True)

    def poner_microfonos(self, microfonos, elegido: Optional[str],
                         texto_terceros: str = "") -> None:
        """Rearma el submenú Micrófono: Automático + micrófonos reales (sin el cable)."""
        lista = [d for d in (microfonos or []) if not es_cable_microfono(d)]
        firma = (tuple((d.nombre, d.nombre_corto, d.virtual_de_terceros) for d in lista), elegido)
        if firma == self._firma_microfonos:
            return
        self._firma_microfonos = firma
        for accion in self.acciones_microfono:
            self.grupo_microfono.removeAction(accion)
            accion.deleteLater()
        self.acciones_microfono = []
        for accion in list(self.menu_microfono.actions()):
            self.menu_microfono.removeAction(accion)     # sin borrar "Actualizar lista"

        def agregar(texto: str, nombre: Optional[str], tip: str = "") -> QAction:
            accion = QAction(texto, self)
            accion.setCheckable(True)
            accion.setData(nombre)
            if tip:
                accion.setToolTip(tip)
            accion.triggered.connect(lambda _c, n=nombre: self.pedir_microfono.emit(n))
            self.grupo_microfono.addAction(accion)
            self.menu_microfono.addAction(accion)
            self.acciones_microfono.append(accion)
            return accion

        # El elegido se busca con la misma regla que el servicio (contrato.buscar_nombre):
        # si Windows le cambió el número al USB ("3- Jabra" -> "4- Jabra"), se tilda el
        # que se encontró. La elección guardada no se cambia (solo con un clic).
        encontrado = buscar_nombre([d.nombre for d in lista], elegido) if elegido else None
        agregar(TEXTO_AUTOMATICO, None).setChecked(elegido is None)
        for d in lista:
            texto = d.nombre_corto or d.nombre
            tip = d.nombre
            if d.virtual_de_terceros:
                texto += " (no recomendado)"
                tip = f"{d.nombre}\n{texto_terceros}" if texto_terceros else d.nombre
            agregar(texto, d.nombre, tip).setChecked(encontrado is not None and d.nombre == encontrado)
        if elegido and encontrado is None:
            agregar(f"{elegido} (no conectado)", elegido).setChecked(True)
        self.menu_microfono.addSeparator()
        self.menu_microfono.addAction(self.accion_actualizar)

    def microfono_tildado(self) -> Optional[str]:
        for accion in self.acciones_microfono:
            if accion.isChecked():
                return accion.data()
        return None

    # ------------------------------------------------------------------
    def mostrar(self) -> None:
        self.icono.show()

    def ocultar(self) -> None:
        self.icono.hide()

    def mensaje(self, titulo: str, texto: str, problema: bool = False) -> None:
        self.tipo_ultimo_globo = ""
        icono = self._iconos["error" if problema else "normal"]
        self.icono.showMessage(titulo, texto, icono, 8000)

    def mensaje_actualizacion(self, titulo: str, texto: str) -> None:
        """Globo de versión nueva: si se le hace clic, se abre el diálogo."""
        self.mensaje(titulo, texto, problema=False)
        self.tipo_ultimo_globo = "actualizacion"
