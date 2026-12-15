"""
Diálogo "Probar escuchándome" (modo prueba).

Sirve para probar la limpieza en una PC sin micrófono virtual: el usuario
elige por qué salida real escucharse (auriculares). No se preselecciona
ninguna salida, para no mandar el sonido a parlantes sin querer (acople).
"""

from __future__ import annotations

import re
from typing import Optional

from PySide6.QtWidgets import (QButtonGroup, QDialog, QHBoxLayout, QLabel,
                               QPushButton, QRadioButton, QVBoxLayout, QWidget)

from lepton_supress.contrato import Dispositivos
from lepton_supress.ui import estilo

TITULO = "Probar escuchándome"
EXPLICACION = ("Elegí por dónde querés escucharte. Vas a oír tu voz con un "
               "pequeño retraso: es normal.")
ADVERTENCIA = ("Usá auriculares: con parlantes se produce acople (un pitido).")
SIN_SALIDAS = ("No encontramos auriculares ni parlantes. Conectá tus "
               "auriculares y volvé a intentar.")
BOTON_ACEPTAR = "Empezar a escucharme"
# Si "Limpiar lo que escucho" está prendido, su parlante de paso no se ofrece
# (está silenciado y por ahí llega la llamada).
NOTA_PASO = ("«{nombre}» no aparece porque es el parlante elegido en Meet o Zoiper para "
             "«Limpiar lo que escucho».")
ANCHO = 440


# Por las dudas, además de la marca `cable_virtual` del servicio, se reconoce
# el cable por el nombre ("CABLE Input", "CABLE In 16ch", "VB-Audio ...").
_PATRON_CABLE = re.compile(r"^\s*CABLE|VB-Audio", re.IGNORECASE)


def es_cable(disp) -> bool:
    """¿Esta salida es (un lado de) el micrófono virtual?"""
    return bool(disp.cable_virtual) or bool(_PATRON_CABLE.search(disp.nombre or ""))         or bool(_PATRON_CABLE.search(disp.nombre_corto or ""))


def salidas_reales(d: Optional[Dispositivos]) -> list:
    """Salidas a las que uno se puede escuchar: nunca el cable virtual, ni (desde la
    1.2.1) los aparatos virtuales de otros programas (Krisp, NVIDIA Broadcast...),
    porque por ahí uno no se escucha."""
    if d is None:
        return []
    return [s for s in d.salidas if not es_cable(s) and not s.virtual_de_terceros]


class DialogoProbar(QDialog):
    """Elegir la salida para el modo prueba. `salida_elegida` queda al aceptar."""

    def __init__(self, dispositivos: Optional[Dispositivos],
                 parent: Optional[QWidget] = None, excluir: Optional[str] = None):
        super().__init__(parent)
        self.setWindowTitle(f"{TITULO} - Lepton Supress")
        self.setFixedWidth(ANCHO)
        self.salida_elegida: Optional[str] = None
        capa = QVBoxLayout(self)
        capa.setContentsMargins(18, 16, 18, 16)
        capa.setSpacing(10)

        titulo = QLabel(TITULO)
        f = titulo.font()
        f.setBold(True)
        f.setPointSizeF(f.pointSizeF() + 4)
        titulo.setFont(f)
        capa.addWidget(titulo)
        explicacion = QLabel(EXPLICACION)
        explicacion.setWordWrap(True)
        capa.addWidget(explicacion)
        advertencia = QLabel(ADVERTENCIA)
        advertencia.setWordWrap(True)
        fondo, borde, texto = estilo.AVISO_ALERTA
        advertencia.setStyleSheet(
            f"background: {fondo}; border: 1px solid {borde}; color: {texto};"
            f" border-radius: 6px; padding: 8px; font-weight: 600;")
        capa.addWidget(advertencia)

        self.grupo = QButtonGroup(self)
        self.opciones = []
        lista = salidas_reales(dispositivos)
        self.nota_paso = None
        if excluir:
            from lepton_supress.contrato import buscar_nombre
            quitar = buscar_nombre([d.nombre for d in lista], excluir)
            if quitar is not None:
                corto = next((d.nombre_corto or d.nombre for d in lista if d.nombre == quitar), quitar)
                lista = [d for d in lista if d.nombre != quitar]
                self.nota_paso = QLabel(NOTA_PASO.format(nombre=corto))
                self.nota_paso.setWordWrap(True)
                self.nota_paso.setObjectName("suave")
        for disp in lista:
            texto = disp.nombre_corto or disp.nombre
            r = QRadioButton(texto)
            r.setToolTip(disp.nombre)
            r.setProperty("nombre", disp.nombre)
            self.grupo.addButton(r)
            self.opciones.append(r)
            capa.addWidget(r)
        if not lista:
            vacio = QLabel(SIN_SALIDAS)
            vacio.setWordWrap(True)
            capa.addWidget(vacio)
        if self.nota_paso is not None:
            capa.addWidget(self.nota_paso)

        fila = QHBoxLayout()
        fila.addStretch(1)
        self.boton_cancelar = QPushButton("Cancelar")
        self.boton_cancelar.clicked.connect(self.reject)
        self.boton_aceptar = QPushButton(BOTON_ACEPTAR)
        self.boton_aceptar.setObjectName("principal")
        self.boton_aceptar.setEnabled(False)      # hasta que elija una salida
        self.boton_aceptar.clicked.connect(self._aceptar)
        fila.addWidget(self.boton_cancelar)
        fila.addWidget(self.boton_aceptar)
        capa.addLayout(fila)
        self.grupo.buttonToggled.connect(
            lambda *_: self.boton_aceptar.setEnabled(self.grupo.checkedButton() is not None))
        capa.activate()
        if capa.hasHeightForWidth():
            self.resize(ANCHO, capa.totalHeightForWidth(ANCHO))

    def elegir(self, nombre: str) -> bool:
        """Marca la opción con ese nombre (para las pruebas)."""
        for r in self.opciones:
            if r.property("nombre") == nombre:
                r.setChecked(True)
                return True
        return False

    def _aceptar(self) -> None:
        b = self.grupo.checkedButton()
        if b is None:
            return
        self.salida_elegida = b.property("nombre")
        self.accept()
