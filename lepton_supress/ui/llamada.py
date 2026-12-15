"""
Tarjeta "Limpiar lo que escucho" de la ventana principal.

Limpia lo que LLEGA de la llamada (la voz de la otra persona): Meet o Zoiper
mandan la llamada al "parlante de paso" (los parlantes de la computadora, que
quedan silenciados mientras esto está prendido); Lepton Supress la escucha,
le saca el ruido de fondo y la manda a "Mis auriculares". El audio corre en un
proceso aparte (lepton_supress/llamada/trabajador.py); esta tarjeta le habla
por el PuenteLlamada (hilo aparte), así nunca se congela.

Reglas (decisiones del coordinador):
  - Apagado de fábrica. Si la persona la deja prendida, se prende sola al abrir
    (también al prender la computadora, después de la espera silenciosa).
  - Parlante de paso y auriculares nunca el mismo aparato, ni el micrófono
    virtual, ni un aparato virtual de otro programa (llamada/dispositivos.py).
    Además el parlante de paso nunca puede ser la salida de "Probar
    escuchándome" al mismo tiempo (ver problema_cruzado).
  - Si se desconectan los auriculares (o el parlante de paso), se apaga sola,
    avisa, y cuando vuelven a aparecer sigue sola. La elección guardada no se
    cambia sola.
  - Lo técnico (motor, "Escuchar sin limpiar", números) va en "Opciones avanzadas".
  - Desde la 1.2.1, los pasos y las dos listas van en el plegable «Elegir parlante y
    auriculares», que se abre solo si faltan elegir los aparatos o hay un problema con
    ellos. En pantalla el parlante de paso se llama «Parlante que elegís en Meet o
    Zoiper» (en el código sigue siendo "paso").
"""

from __future__ import annotations

from typing import List, Optional

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtWidgets import (QCheckBox, QComboBox, QFrame, QGridLayout, QHBoxLayout,
                               QLabel, QPushButton, QToolButton, QVBoxLayout, QWidget)

from lepton_supress.contrato import MOTOR_CALIDAD, MOTOR_LIVIANO, buscar_nombre
from lepton_supress.llamada import estado as E
from lepton_supress.llamada.dispositivos import (Salida, describir_tipo, nombre_corto,
                                                 salidas_para_auriculares, salidas_para_paso,
                                                 sugerir_auriculares, sugerir_paso, validar)
from lepton_supress.llamada.estado import EstadoLlamada
from lepton_supress.ui import estilo
from lepton_supress.ui.puente_llamada import PuenteLlamada
from lepton_supress.ui.widgets import Aviso, Interruptor, Medidor, Punto, Tarjeta

# ---------------------------------------------------------------------------- textos
TITULO = "Limpiar lo que escucho"
T_LLEGA = "Lo que llega de la llamada"
# En el código se sigue llamando "paso" (parlante de paso); en pantalla, desde la 1.2.1:
T_PASO = "Parlante que elegís en Meet o Zoiper"
T_PASO_AYUDA = ("Elegí este mismo nombre como parlante (salida de audio) en Meet o Zoiper. "
                "Mientras esto esté prendido no va a sonar: la llamada te llega limpia a "
                "tus auriculares.")
T_AURICULARES = "Dónde escuchás la llamada limpia (tus auriculares)"
T_AURICULARES_CORTO = "tus auriculares"     # en los textos, si todavía no hay nada elegido
T_APARATOS = "Elegir parlante y auriculares"   # plegable con los pasos y las dos listas
T_ELEGI = "Elegí de la lista…"
T_SIN_SUGERENCIA = ("No pude saber solo cuáles son los parlantes de la computadora: elegilos "
                    "de la lista (al pasar el mouse por cada uno dice qué tipo de aparato es).")
T_ACTUALIZAR = "Actualizar lista"
T_ACTUALIZAR_AYUDA = "Volver a buscar parlantes y auriculares (por ejemplo, si recién los conectaste)"
T_NO_CONECTADO = "{nombre} (no conectado)"
T_PASOS = ("1) En Meet o Zoiper, elegí «{paso}» como parlante.\n"
           "2) Prendé «Limpiar lo que escucho».\n"
           "3) Escuchás la llamada en tus auriculares, sin el ruido de fondo.")
T_SIN_PASO = "el parlante elegido en Meet o Zoiper"
T_SOLO_RUIDO = ("Saca el ruido de fondo de la otra persona. Si del otro lado hablan otras "
                "personas, se las sigue escuchando.")
T_CAMBIAR_APAGADO = "Para cambiar de aparato, primero apagá «Limpiar lo que escucho»."
T_AVANZADAS = "Opciones avanzadas"
T_MOTOR = "Motor de limpieza"
T_CALIDAD = "Mejor calidad"
T_LIVIANO = "Liviano (para PCs más lentas)"
T_SIN_LIMPIAR = "Escuchar sin limpiar (para comparar)"
T_SILENCIAR = "Silenciarlo de nuevo"
T_REINTENTAR = "Reintentar"
T_ENTENDIDO = "Entendido"
T_TECNICO_APAGADO = "Datos técnicos: disponibles mientras limpia."

SITUACIONES = {
    "apagado": ("Apagado", estilo.GRIS,
                "Prendelo para escuchar las llamadas sin el ruido de fondo de la otra persona."),
    "preparando": ("Preparando…", estilo.AMBAR,
                   "Tarda unos segundos. Mientras tanto, escuchás la llamada sin limpiar."),
    "limpiando": ("Limpiando", estilo.VERDE, "La llamada te llega limpia a «{aur}»."),
    "comparar": ("Sin limpiar (para comparar)", estilo.NARANJA,
                 "Escuchás la llamada tal cual llega. Para volver a limpiarla, destildá "
                 "«Escuchar sin limpiar» en Opciones avanzadas."),
    "sin_limpiar": ("Sin limpiar", estilo.NARANJA,
                    "La llamada te llega sin limpiar. Mirá el aviso de abajo."),
    "esperando": ("Esperando tus auriculares…", estilo.AMBAR,
                  "Conectá «{aur}». Mientras tanto, la llamada se escucha por «{paso}». "
                  "Cuando los conectes, sigo solo."),
    "esperando_paso": ("Esperando el parlante elegido en Meet o Zoiper…", estilo.AMBAR,
                       "No encuentro «{paso}». Cuando aparezca, sigo solo."),
    "error": ("Error", estilo.ROJO, "Mirá el aviso de abajo."),
}
TEXTO_BANDEJA = {
    "apagado": "Apagado", "preparando": "Preparando…", "limpiando": "Limpiando",
    "comparar": "Sin limpiar (para comparar)", "sin_limpiar": "Sin limpiar",
    "esperando": "Esperando tus auriculares", "esperando_paso": "Esperando el parlante",
    "error": "Hay un problema",
}
# Se suma al texto del ícono de la bandeja (al pasar el mouse).
BANDEJA_PREFIJO = "Lo que escucho: "

ERROR_TITULO = "No se pudo prender «Limpiar lo que escucho»"
ALERTA_TITULO = "Para tener en cuenta"
INFO_TITULO = "Limpiar lo que escucho"

CRUZADO = ("«{nombre}» se está usando para «Probar escuchándome». Elegí otro parlante, "
           "o tocá «Volver al micrófono virtual» arriba.")

GLOBO_DESCONECTADO_TITULO = "Se desconectaron tus auriculares"
GLOBO_DESCONECTADO = ("Mientras tanto, la llamada se escucha por «{paso}». Cuando vuelvas a "
                      "conectar «{aur}», sigo limpiándola solo.")
GLOBO_FALTAN_TITULO = "No encuentro tus auriculares"
GLOBO_FALTAN = ("«{aur}» no está conectado: la llamada se escucha por «{paso}». Cuando lo "
                "conectes, empiezo a limpiarla solo.")
GLOBO_ERROR_TITULO = "Lepton Supress no puede limpiar lo que escuchás"

# Salir con la función prendida (decisión del coordinador: avisar, con opción de cancelar).
# La ventana arma un solo aviso si también se está limpiando el micrófono.
SALIR_TITULO = "¿Salir de Lepton Supress?"
SALIR_TEXTO = ("«Limpiar lo que escucho» está prendido. Si salís, las llamadas se van a escuchar "
               "por «{paso}» (los parlantes de la computadora, en voz alta), no por tus "
               "auriculares. Para evitarlo, en Meet o Zoiper elegí tus auriculares como parlante.")
SALIR_SI = "Salir igual"
SALIR_NO = "Cancelar"

INTERVALO_BUSCAR = 4.0      # mientras se espera que vuelva un aparato (como el micrófono)
INTENTOS_POR_LISTA = 3      # reintentos automáticos por cada lista de aparatos distinta


def _numero(x: float, decimales: int = 1) -> str:
    return f"{x:.{decimales}f}".replace(".", ",")


class TarjetaLlamada(Tarjeta):
    """La tarjeta y su lógica. `ventana` es la VentanaPrincipal (cfg, guardar, globos...)."""

    cambio = Signal()       # cambió lo que hay que mostrar en la bandeja

    def __init__(self, ventana, servicio, intervalo_estado: Optional[float] = None,
                 intervalo_buscar: float = INTERVALO_BUSCAR):
        super().__init__()
        self.v = ventana
        self.salidas: Optional[List[Salida]] = None
        self.estado: Optional[EstadoLlamada] = None
        self.situacion = "apagado"
        self.sin_limpiar = False             # "Escuchar sin limpiar": no se guarda
        self._minimo = 0                     # se ignoran fotos anteriores a este pedido
        self._pidiendo = False               # se pidió prender y todavía no se sabe cómo salió
        self._cerrada = False
        self._firma_intentos = None
        self._intentos = 0
        self._info_cerrada: Optional[str] = None
        self._problema_local: Optional[str] = None
        self._corte_avisado: Optional[str] = None
        self._globo_error: Optional[str] = None
        self._llenando = False
        self._armar()
        kw = {} if intervalo_estado is None else {"intervalo_estado": intervalo_estado}
        self.puente = PuenteLlamada(servicio, self, **kw)
        self.puente.estado_nuevo.connect(self._al_estado)
        self.puente.salidas_nuevas.connect(self._al_salidas)
        self.puente.fallo.connect(self._al_fallo)
        self._buscar = QTimer(self)
        self._buscar.setInterval(int(intervalo_buscar * 1000))
        self._buscar.timeout.connect(self.actualizar_salidas)
        self._cargar()
        # Al abrir: si de una vez anterior quedó un parlante silenciado (por ejemplo, se apagó
        # la computadora con esto prendido), se le devuelve el sonido. Va primero en la cola
        # del puente (hilo aparte): no traba la ventana y pasa antes de cualquier "prender".
        self.puente.restaurar_pendiente()
        self.puente.arrancar()

    # ================================================================ armado
    def _armar(self) -> None:
        fila = QHBoxLayout()
        fila.setSpacing(14)
        self.interruptor = Interruptor()
        self.interruptor.setAccessibleName(TITULO)
        self.interruptor.clicked.connect(self._interruptor_tocado)
        fila.addWidget(self.interruptor, 0, Qt.AlignVCenter)
        col = QVBoxLayout()
        col.setSpacing(2)
        titulo = QLabel(TITULO)
        f = titulo.font()
        f.setPointSizeF(f.pointSizeF() + 3)
        f.setBold(True)
        titulo.setFont(f)
        titulo.setCursor(Qt.PointingHandCursor)
        titulo.mousePressEvent = lambda _e: self.interruptor.click()
        col.addWidget(titulo)
        fe = QHBoxLayout()
        fe.setSpacing(6)
        self.punto = Punto()
        self.etiqueta_estado = QLabel()
        f = self.etiqueta_estado.font()
        f.setPointSizeF(f.pointSizeF() + 2)
        f.setBold(True)
        self.etiqueta_estado.setFont(f)
        self.etiqueta_estado.setWordWrap(True)
        fe.addWidget(self.punto, 0, Qt.AlignVCenter)
        fe.addWidget(self.etiqueta_estado, 1)
        col.addLayout(fe)
        fila.addLayout(col, 1)
        self.capa.addLayout(fila)
        self.explicacion = QLabel()
        self.explicacion.setWordWrap(True)
        self.explicacion.setObjectName("suave")
        self.capa.addWidget(self.explicacion)

        g = QGridLayout()
        g.setHorizontalSpacing(12)
        self.medidor = Medidor()
        g.addWidget(QLabel(T_LLEGA), 0, 0)
        g.addWidget(self.medidor, 0, 1)
        g.setColumnStretch(1, 1)
        self.capa.addLayout(g)

        # Avisos de la función (dentro de la tarjeta, para que queden al lado de lo suyo).
        self.aviso_error = Aviso("error")
        self.aviso_error.accion.connect(self.reintentar)
        self.aviso_alerta = Aviso("alerta")
        self.aviso_alerta.accion.connect(self.puente_silenciar)
        self.aviso_info = Aviso("info")
        self.aviso_info.accion.connect(self._cerrar_info)
        for a in (self.aviso_error, self.aviso_alerta, self.aviso_info):
            self.capa.addWidget(a)

        linea = QFrame()
        linea.setFrameShape(QFrame.HLine)
        linea.setStyleSheet(f"color: {estilo.BORDE};")
        self.capa.addWidget(linea)

        # Plegable con los pasos y las dos listas (para que la ventana no sea tan larga).
        # Viene abierto solo si faltan elegir los aparatos o hay un problema con ellos.
        self.boton_aparatos = QToolButton()
        self.boton_aparatos.setObjectName("plegable")
        self.boton_aparatos.setText(T_APARATOS)
        self.boton_aparatos.setCheckable(True)
        self.boton_aparatos.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
        self.boton_aparatos.setArrowType(Qt.RightArrow)
        self.boton_aparatos.toggled.connect(self.mostrar_aparatos)
        self.capa.addWidget(self.boton_aparatos)
        self.aparatos = QWidget()
        pa = QVBoxLayout(self.aparatos)
        pa.setContentsMargins(0, 0, 0, 0)
        pa.setSpacing(8)

        self.etiqueta_pasos = QLabel()
        self.etiqueta_pasos.setWordWrap(True)
        pa.addWidget(self.etiqueta_pasos)

        # Con la función prendida las listas están bloqueadas: se dice a la vista por qué.
        self.etiqueta_bloqueado = QLabel(T_CAMBIAR_APAGADO)
        self.etiqueta_bloqueado.setWordWrap(True)
        self.etiqueta_bloqueado.setStyleSheet(f"color: {estilo.AVISO_INFO[2]}; font-weight: 600;")
        self.etiqueta_bloqueado.setVisible(False)
        pa.addWidget(self.etiqueta_bloqueado)

        fila = QHBoxLayout()
        titulo_paso = QLabel(T_PASO)
        titulo_paso.setWordWrap(True)
        fila.addWidget(titulo_paso, 1)
        self.boton_actualizar = QPushButton(T_ACTUALIZAR)
        self.boton_actualizar.setToolTip(T_ACTUALIZAR_AYUDA)
        self.boton_actualizar.clicked.connect(self.actualizar_salidas)
        fila.addWidget(self.boton_actualizar, 0, Qt.AlignVCenter)
        pa.addLayout(fila)
        self.combo_paso = QComboBox()
        self.combo_paso.setAccessibleName(T_PASO)
        self.combo_paso.setPlaceholderText(T_ELEGI)
        self.combo_paso.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.combo_paso.setMinimumContentsLength(20)
        self.combo_paso.activated.connect(self._paso_elegido)
        pa.addWidget(self.combo_paso)
        ayuda = QLabel(T_PASO_AYUDA)
        ayuda.setObjectName("suave")
        ayuda.setWordWrap(True)
        pa.addWidget(ayuda)
        self.etiqueta_sin_sugerencia = QLabel(T_SIN_SUGERENCIA)
        self.etiqueta_sin_sugerencia.setWordWrap(True)
        self.etiqueta_sin_sugerencia.setStyleSheet(f"color: {estilo.AVISO_ALERTA[2]};")
        self.etiqueta_sin_sugerencia.setVisible(False)
        pa.addWidget(self.etiqueta_sin_sugerencia)
        titulo_aur = QLabel(T_AURICULARES)
        titulo_aur.setWordWrap(True)
        pa.addWidget(titulo_aur)
        self.combo_aur = QComboBox()
        self.combo_aur.setAccessibleName(T_AURICULARES)
        self.combo_aur.setPlaceholderText(T_ELEGI)
        self.combo_aur.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.combo_aur.setMinimumContentsLength(20)
        self.combo_aur.activated.connect(self._aur_elegido)
        pa.addWidget(self.combo_aur)
        nota = QLabel(T_SOLO_RUIDO)
        nota.setObjectName("suave")
        nota.setWordWrap(True)
        pa.addWidget(nota)
        self.aparatos.setVisible(False)
        self.capa.addWidget(self.aparatos)
        self._motivo_abrir: Optional[str] = None   # por qué se abrió solo el plegable

        self.boton_avanzadas = QToolButton()
        self.boton_avanzadas.setObjectName("plegable")
        self.boton_avanzadas.setText(T_AVANZADAS)
        self.boton_avanzadas.setCheckable(True)
        self.boton_avanzadas.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
        self.boton_avanzadas.setArrowType(Qt.RightArrow)
        self.boton_avanzadas.toggled.connect(self.mostrar_avanzadas)
        self.capa.addWidget(self.boton_avanzadas)
        self.avanzadas = QWidget()
        pa = QVBoxLayout(self.avanzadas)
        pa.setContentsMargins(0, 0, 0, 0)
        pa.setSpacing(6)
        pa.addWidget(QLabel(T_MOTOR))
        self.combo_motor = QComboBox()
        self.combo_motor.setAccessibleName(T_MOTOR)
        self.combo_motor.addItem(T_CALIDAD, MOTOR_CALIDAD)
        self.combo_motor.addItem(T_LIVIANO, MOTOR_LIVIANO)
        self.combo_motor.activated.connect(self._motor_elegido)
        pa.addWidget(self.combo_motor)
        self.check_sin_limpiar = QCheckBox(T_SIN_LIMPIAR)
        self.check_sin_limpiar.toggled.connect(self._sin_limpiar_cambiado)
        pa.addWidget(self.check_sin_limpiar)
        self.etiqueta_tecnica = QLabel(T_TECNICO_APAGADO)
        self.etiqueta_tecnica.setObjectName("tecnico")
        self.etiqueta_tecnica.setWordWrap(True)
        f = self.etiqueta_tecnica.font()
        f.setPointSizeF(max(7.0, f.pointSizeF() - 1))
        self.etiqueta_tecnica.setFont(f)
        pa.addWidget(self.etiqueta_tecnica)
        self.avanzadas.setVisible(False)
        self.capa.addWidget(self.avanzadas)

    def _cargar(self) -> None:
        cfg = self.v.cfg
        self.interruptor.setChecked(bool(cfg.llamada_activa))
        self.combo_motor.blockSignals(True)
        self.combo_motor.setCurrentIndex(max(0, self.combo_motor.findData(cfg.llamada_motor)))
        self.combo_motor.blockSignals(False)
        self._llenar()
        self._mostrar()

    # ================================================================ datos
    @property
    def prendida(self) -> bool:
        """Lo que eligió la persona (el interruptor), ande o no ande en este momento."""
        return bool(self.v.cfg.llamada_activa)

    @property
    def andando(self) -> bool:
        return self.estado is not None and self.estado.activo

    def _salida(self, nombre: Optional[str]) -> Optional[Salida]:
        if not nombre or not self.salidas:
            return None
        encontrado = buscar_nombre([s.nombre for s in self.salidas], nombre)
        return next((s for s in self.salidas if s.nombre == encontrado), None)

    def paso_elegido(self) -> Optional[str]:
        """Nombre del parlante de paso elegido (o sugerido, si todavía no eligió)."""
        return self.combo_paso.currentData() if self.combo_paso.currentIndex() >= 0 else None

    def auriculares_elegidos(self) -> Optional[str]:
        return self.combo_aur.currentData() if self.combo_aur.currentIndex() >= 0 else None

    def paso_en_uso(self) -> Optional[str]:
        """El parlante de paso que NO puede usarse para "Probar escuchándome" (o None)."""
        if not self.prendida:
            return None
        if self.estado is not None and self.estado.paso:
            return self.estado.paso
        return self.v.cfg.llamada_paso or self.paso_elegido()

    def problema_cruzado(self, paso: Optional[str]) -> Optional[str]:
        """El parlante de paso no puede ser la salida de "Probar escuchándome"."""
        prueba = self.v.salida_de_prueba()
        if prueba is None or not paso:
            return None
        if buscar_nombre([prueba.nombre], paso) is None:
            return None
        return CRUZADO.format(nombre=prueba.nombre_corto or prueba.nombre)

    def _problema(self, paso: Optional[str], aur: Optional[str]) -> Optional[str]:
        s_paso, s_aur = self._salida(paso), self._salida(aur)
        if paso and s_paso is None or aur and s_aur is None:
            return None             # falta un aparato: eso no es un error, se espera
        return validar(s_paso, s_aur) or self.problema_cruzado(paso)

    # ================================================================ listas
    def actualizar_salidas(self) -> None:
        self.puente.pedir_salidas()

    def _al_salidas(self, salidas) -> None:
        if self._cerrada:
            return
        self.salidas = list(salidas)
        self._llenar()
        self._quizas_prender()
        self._mostrar()

    def _llenar_combo(self, combo: QComboBox, opciones: List[Salida], elegido: Optional[str]) -> None:
        combo.blockSignals(True)
        combo.clear()
        for s in opciones:
            # Nombre completo de Windows: es el mismo que aparece en Meet y en Zoiper.
            combo.addItem(s.nombre, s.nombre)
            combo.setItemData(combo.count() - 1, f"{s.nombre}\n{describir_tipo(s)}", Qt.ToolTipRole)
        encontrado = buscar_nombre([s.nombre for s in opciones], elegido) if elegido else None
        if elegido and encontrado is None:
            combo.addItem(T_NO_CONECTADO.format(nombre=elegido), elegido)
            combo.setItemData(combo.count() - 1, elegido, Qt.ToolTipRole)
            encontrado = elegido
        combo.setCurrentIndex(combo.findData(encontrado) if encontrado else -1)
        combo.blockSignals(False)

    def _llenar(self) -> None:
        cfg = self.v.cfg
        lista = self.salidas or []
        self._llenando = True
        try:
            sug = sugerir_paso(lista) if lista else None
            paso = cfg.llamada_paso or (sug.nombre if sug else None)
            self._llenar_combo(self.combo_paso, salidas_para_paso(lista), paso)
            s_paso = self._salida(self.paso_elegido())
            aur = cfg.llamada_auriculares
            if not aur:
                s = sugerir_auriculares(lista, s_paso) if lista else None
                aur = s.nombre if s else None
            self._llenar_combo(self.combo_aur, salidas_para_auriculares(lista, s_paso), aur)
            self.etiqueta_sin_sugerencia.setVisible(
                bool(lista) and not cfg.llamada_paso and sug is None
                and bool(salidas_para_paso(lista)))
        finally:
            self._llenando = False
        self._poner_pasos()

    def _poner_pasos(self) -> None:
        paso = self.paso_elegido()
        self.etiqueta_pasos.setText(T_PASOS.format(paso=paso if paso else T_SIN_PASO))

    def _paso_elegido(self, _i: int) -> None:
        self.v.cfg.llamada_paso = self.paso_elegido()
        # Los auriculares se vuelven a ofrecer sin el parlante de paso elegido.
        if self.v.cfg.llamada_auriculares and buscar_nombre(
                [self.v.cfg.llamada_paso or ""], self.v.cfg.llamada_auriculares):
            self.v.cfg.llamada_auriculares = None
        self._llenar()
        self.v.cfg.llamada_auriculares = self.auriculares_elegidos()
        self._problema_local = None
        self.v._guardar()
        self._mostrar()

    def _aur_elegido(self, _i: int) -> None:
        self.v.cfg.llamada_auriculares = self.auriculares_elegidos()
        if not self.v.cfg.llamada_paso:
            self.v.cfg.llamada_paso = self.paso_elegido()
        self._problema_local = None
        self.v._guardar()
        self._mostrar()

    # ================================================================ prender / apagar
    def _interruptor_tocado(self) -> None:
        if self.interruptor.isChecked():
            self.prender()
        else:
            self.apagar()

    def alternar(self) -> None:
        if self.prendida:
            self.apagar()
        else:
            self.prender()

    def prender(self) -> bool:
        """Lo que pasa al tocar el interruptor (o el menú de la bandeja). True si se pidió."""
        if self._cerrada or self.v._saliendo:
            return False
        paso, aur = self.paso_elegido(), self.auriculares_elegidos()
        problema = validar(self._salida(paso), self._salida(aur)) if (
            self._salida(paso) or not paso) and (self._salida(aur) or not aur) else None
        problema = problema or self.problema_cruzado(paso)
        if self.salidas is None:
            problema = problema or "Todavía estoy buscando los aparatos de sonido. Probá de nuevo en un momento."
        if problema:
            self._problema_local = problema
            self.interruptor.setChecked(False)
            self._mostrar()
            self.v._globo(ERROR_TITULO, problema)
            return False
        cfg = self.v.cfg
        cfg.llamada_activa = True
        cfg.llamada_paso, cfg.llamada_auriculares = paso, aur
        self.v._guardar()
        self._problema_local = None
        self._info_cerrada = None
        self._globo_error = None
        self._firma_intentos, self._intentos = None, 0
        self._pedir_prender()
        return True

    def _pedir_prender(self) -> None:
        cfg = self.v.cfg
        self._pidiendo = True
        self._corte_avisado = None
        self._minimo = self.puente.prender(cfg.llamada_paso, cfg.llamada_auriculares,
                                           cfg.llamada_motor, self.sin_limpiar)
        self.interruptor.setChecked(True)
        self._mostrar()

    def apagar(self) -> None:
        cfg = self.v.cfg
        cfg.llamada_activa = False
        self.v._guardar()
        self._buscar.stop()
        self._pidiendo = False
        self._problema_local = None
        self._info_cerrada = None
        self.interruptor.setChecked(False)
        self._minimo = self.puente.apagar()
        self.estado = None
        self._mostrar()

    def reintentar(self) -> None:
        """Botón "Reintentar" del aviso de error."""
        if self.prendida:
            self._firma_intentos, self._intentos = None, 0
            self._pedir_prender()
        else:
            self.prender()

    def puente_silenciar(self) -> None:
        self.puente.volver_a_silenciar()

    def _cerrar_info(self) -> None:
        self._info_cerrada = self.aviso_info.texto.text()
        self.aviso_info.ocultar()
        self.v._ajustar_luego()

    def _motor_elegido(self, i: int) -> None:
        self.v.cfg.llamada_motor = self.combo_motor.itemData(i)
        self.v._guardar()
        if self.prendida:
            self.puente.cambiar_motor(self.v.cfg.llamada_motor)

    def _sin_limpiar_cambiado(self, valor: bool) -> None:
        self.sin_limpiar = bool(valor)
        if self.prendida:
            self.puente.poner_sin_limpiar(self.sin_limpiar)
        self._mostrar()

    def mostrar_avanzadas(self, si: bool) -> None:
        if self.boton_avanzadas.isChecked() != si:
            self.boton_avanzadas.setChecked(si)
            return
        self.boton_avanzadas.setArrowType(Qt.DownArrow if si else Qt.RightArrow)
        self.v._visible(self.avanzadas, si)

    def mostrar_aparatos(self, si: bool) -> None:
        """Abre o cierra el plegable «Elegir parlante y auriculares»."""
        if self.boton_aparatos.isChecked() != si:
            self.boton_aparatos.setChecked(si)
            return
        self.boton_aparatos.setArrowType(Qt.DownArrow if si else Qt.RightArrow)
        self.v._visible(self.aparatos, si)

    def motivo_para_abrir_aparatos(self) -> Optional[str]:
        """Por qué hay que mostrar las listas (o None si no hace falta): todavía no se
        eligieron los aparatos, o hay un problema con ellos (no están, o no se pueden usar)."""
        cfg = self.v.cfg
        if self._problema_local or self.situacion == "error":
            return "problema"
        if self.situacion in ("esperando", "esperando_paso"):
            return "falta"
        if self.salidas is None:
            return None             # todavía no llegó la lista: no se sabe
        if not cfg.llamada_paso or not cfg.llamada_auriculares:
            return "sin_elegir"
        if self._salida(cfg.llamada_paso) is None or self._salida(cfg.llamada_auriculares) is None:
            return "falta"
        return None

    def _abrir_aparatos_si_hace_falta(self) -> None:
        """Lo abre solo cuando aparece un motivo nuevo (si la persona lo cierra, no insiste)."""
        motivo = self.motivo_para_abrir_aparatos()
        if motivo is not None and motivo != self._motivo_abrir:
            self.mostrar_aparatos(True)
        self._motivo_abrir = motivo

    # ================================================================ volver solo
    def _puede_arrancar_solo(self) -> bool:
        """¿Ya se puede avisar que falta un aparato? Con --bandeja (al prender la
        computadora), durante la espera silenciosa del micrófono NO: los auriculares
        USB o Bluetooth aparecen unos segundos más tarde. Mientras tanto se sigue
        buscando en silencio y, si aparecen, se prende sola sin avisar nada."""
        v = self.v
        return not v.arranque_bandeja or not v._en_espera_inicio()

    def _quizas_prender(self) -> None:
        """Si la persona la dejó prendida y no anda: prende (al abrir) o sigue (al volver un aparato)."""
        if not self.prendida or self._cerrada or self.v._saliendo or self.salidas is None:
            return
        if self._pidiendo or self.andando:
            return
        e = self.estado
        if e is not None and e.error and not e.corte:
            return          # un error de verdad: no se reintenta solo (botón "Reintentar")
        cfg = self.v.cfg
        faltan = [n for n in (cfg.llamada_paso, cfg.llamada_auriculares) if self._salida(n) is None]
        if faltan:
            self._esperar()
            return
        problema = self._problema(cfg.llamada_paso, cfg.llamada_auriculares)
        if problema:
            self._problema_local = problema
            self._buscar.stop()
            self._mostrar()
            return
        firma = tuple(sorted(s.nombre for s in self.salidas))
        if firma != self._firma_intentos:
            self._firma_intentos, self._intentos = firma, 0
        if self._intentos >= INTENTOS_POR_LISTA:
            return
        self._intentos += 1
        self._buscar.stop()
        self._pedir_prender()

    def _esperar(self) -> None:
        if not self._buscar.isActive():
            self._buscar.start()
        self._mostrar()

    # ================================================================ lo que llega
    def _al_estado(self, e: EstadoLlamada, numero: int) -> None:
        if self._cerrada or numero < self._minimo:
            return
        anterior = self.estado
        self.estado = e
        if self._pidiendo and (e.activo or e.error or e.corte):
            self._pidiendo = False
        if e.activo:
            self._buscar.stop()
        elif (self.prendida and not self._pidiendo and not e.corte and not e.error
              and not self._problema_local and self.salidas is not None
              and not self._buscar.isActive()):
            self._quizas_prender()           # por ejemplo: terminó la espera del arranque
        elif self.prendida and e.corte and not self._pidiendo:
            # Falta o se desconectó un aparato: se espera a que vuelva.
            if anterior is not None and anterior.activo:
                self.actualizar_salidas()
            self._esperar()
        self._mostrar()

    def _al_fallo(self, mensaje: str, detalle: str) -> None:
        if self._cerrada:
            return
        self._problema_local = mensaje
        self.aviso_error.setToolTip(detalle)
        self._mostrar()

    # ================================================================ mostrar
    def _nombres(self):
        cfg = self.v.cfg
        e = self.estado
        paso = (e.paso if e and e.paso else None) or cfg.llamada_paso or self.paso_elegido()
        aur = (e.auriculares if e and e.auriculares else None) or cfg.llamada_auriculares \
            or self.auriculares_elegidos()
        # El parlante de paso con su nombre completo: es el que se ve en Meet y en Zoiper.
        return (paso if paso else T_SIN_PASO,
                nombre_corto(aur) if aur else T_AURICULARES_CORTO)

    def calcular_situacion(self) -> str:
        e = self.estado
        if self._problema_local:
            return "error"          # también apagada: se explica por qué no se prendió
        if not self.prendida:
            return "apagado"
        if e is not None and e.activo:
            if e.sin_limpiar_pedido:
                return "comparar"
            if e.preparando:
                return "preparando"
            return "sin_limpiar" if e.pasando_sin_limpiar else "limpiando"
        if self._pidiendo or (e is not None and e.arrancando):
            return "preparando"
        espera = "esperando" if self._puede_arrancar_solo() else "preparando"
        espera_paso = "esperando_paso" if self._puede_arrancar_solo() else "preparando"
        if e is not None and e.corte in (E.CORTE_AURICULARES, E.CORTE_FALTA_AURICULARES):
            return espera
        if e is not None and e.corte in (E.CORTE_PASO, E.CORTE_FALTA_PASO):
            return espera_paso
        if e is not None and e.error:
            return "error"
        if self.salidas is not None:
            cfg = self.v.cfg
            if cfg.llamada_auriculares and self._salida(cfg.llamada_auriculares) is None:
                return espera
            if cfg.llamada_paso and self._salida(cfg.llamada_paso) is None:
                return espera_paso
        return "preparando"

    def _mostrar(self) -> None:
        sit = self.calcular_situacion()
        cambio = sit != self.situacion
        self.situacion = sit
        paso, aur = self._nombres()
        texto, color, explicacion = SITUACIONES[sit]
        self.etiqueta_estado.setText(texto)
        self.etiqueta_estado.setStyleSheet(f"color: {color};")
        self.punto.poner_color(color)
        self.explicacion.setText(explicacion.format(paso=paso, aur=aur))
        if self.interruptor.isChecked() != self.prendida:
            self.interruptor.setChecked(self.prendida)
        e = self.estado
        activo = e is not None and e.activo
        if activo and e.llega_audio:
            self.medidor.poner_db(e.nivel_entrada_db)
        else:
            self.medidor.vaciar()
        # Con la función prendida no se cambia de aparato (hay que apagarla antes).
        bloqueado = self.prendida
        for w in (self.combo_paso, self.combo_aur, self.boton_actualizar):
            w.setEnabled(not bloqueado)
            w.setToolTip(T_CAMBIAR_APAGADO if bloqueado else
                         (T_ACTUALIZAR_AYUDA if w is self.boton_actualizar else ""))
        if self.etiqueta_bloqueado.isHidden() == bloqueado:
            self.etiqueta_bloqueado.setVisible(bloqueado)
            self.v._ajustar_luego()
        self._poner_pasos()
        self._abrir_aparatos_si_hace_falta()

        # Avisos.
        error = self._problema_local or (e.error if (e is not None and sit == "error") else None)
        if not error and e is not None and not self.prendida and e.error and not e.corte:
            error = e.error       # por ejemplo: al apagar no se pudo devolver el sonido
        self._poner_aviso(self.aviso_error, ERROR_TITULO if sit == "error" else ALERTA_TITULO,
                          error, T_REINTENTAR if (error and self.prendida and sit == "error") else None)
        avisos = list(e.avisos) if (activo and e.avisos) else []
        self._poner_aviso(self.aviso_alerta, ALERTA_TITULO, "\n".join(avisos) or None,
                          T_SILENCIAR if (activo and e.silencio_quitado) else None)
        info = e.aviso_info if e is not None else None
        if info == self._info_cerrada:
            info = None
        self._poner_aviso(self.aviso_info, INFO_TITULO, info, T_ENTENDIDO if info else None)

        if activo:
            if e.sin_limpiar_pedido:
                motor = "motor sin usar (escuchando sin limpiar)"
            elif e.cuadros_medidos:
                motor = f"{_numero(e.ms_mediana)} ms de proceso por cuadro (peor: {_numero(e.ms_peor)} ms)"
            else:
                motor = "motor todavía sin medir"
            self.etiqueta_tecnica.setText(
                f"Datos técnicos: {motor} · {_numero(e.latencia_ms, 0)} ms de retraso total · "
                f"{e.cortes} cortes · {e.perdidos} perdidos · {e.recortes} ajustes de reloj · "
                f"{e.atrasados} cuadros sin limpiar por atraso")
        else:
            self.etiqueta_tecnica.setText(T_TECNICO_APAGADO)

        # Globos (solo con la ventana escondida; la ventana no repite el mismo texto).
        if sit == "esperando" and self.prendida and self._corte_avisado != sit:
            self._corte_avisado = sit
            if e is not None and e.corte == E.CORTE_AURICULARES:
                self.v._globo(GLOBO_DESCONECTADO_TITULO, GLOBO_DESCONECTADO.format(paso=paso, aur=aur))
            else:
                self.v._globo(GLOBO_FALTAN_TITULO, GLOBO_FALTAN.format(paso=paso, aur=aur))
        elif sit == "error" and error and error != self._globo_error:
            self._globo_error = error
            self.v._globo(GLOBO_ERROR_TITULO, error)
        if sit in ("limpiando", "comparar", "sin_limpiar"):
            self._corte_avisado = None
        if cambio:
            self.cambio.emit()

    def _poner_aviso(self, aviso: Aviso, titulo: str, texto: Optional[str],
                     boton: Optional[str] = None) -> None:
        if texto:
            if (aviso.isHidden() or aviso.texto.text() != texto or aviso.titulo.text() != titulo
                    or aviso.boton.isVisible() != bool(boton) and not aviso.isHidden()):
                aviso.mostrar(titulo, texto, boton)
                self.v._ajustar_luego()
        elif not aviso.isHidden():
            aviso.ocultar()
            self.v._ajustar_luego()

    # ================================================================ salir
    def necesita_aviso_salir(self) -> bool:
        """¿Avisar antes de salir? Si está prendida y andando (o arrancando)."""
        return self.prendida and (self.andando or self._pidiendo)

    def texto_salir(self) -> str:
        return SALIR_TEXTO.format(paso=self._nombres()[0])

    def texto_bandeja(self) -> str:
        """Para el texto del ícono de la bandeja: «Lo que escucho: limpiando», etc."""
        texto = TEXTO_BANDEJA.get(self.situacion, self.situacion)
        return BANDEJA_PREFIJO + texto[:1].lower() + texto[1:]

    def cerrar(self, espera: float = 8.0) -> None:
        """Al salir: apaga (el parlante de paso vuelve a como estaba). La elección guardada queda."""
        if self._cerrada:
            return
        self._cerrada = True
        self._buscar.stop()
        self.puente.cerrar(espera=espera)
