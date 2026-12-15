"""
Ventana principal de Lepton Supress.

Todo lo que se le pide al servicio de audio pasa por el PuenteServicio (hilo
aparte), así la ventana nunca se congela.

Regla (decisión del coordinador): mientras la app está abierta y hay micrófono
virtual, el servicio está SIEMPRE andando, para que la llamada nunca quede
muda. El interruptor solo decide si la voz se limpia (modo elegido) o pasa
tal cual (MODO_APAGADO, con aplicar()). Solo "Salir" hace detener() y cerrar().
En Config.modo se guarda siempre el modo elegido, nunca "apagado".

"Modo prueba: escucharme": si la salida elegida es una salida real (no el
micrófono virtual), el usuario se escucha por ahí. Sirve para probar en una PC
sin micrófono virtual: en ese caso también habilita el interruptor.

Arranque con Windows (`arranque_bandeja=True`, parámetro --bandeja): la ventana
no se muestra. Como al prender la PC el sonido puede tardar en aparecer, si
falta el micrófono o el micrófono virtual (o el servicio no logra arrancar) se
reintenta en silencio cada pocos segundos durante hasta un minuto antes de
mostrar el problema. Es la ÚNICA excepción a "nunca se reintenta solo".
En esa espera también se espera al micrófono elegido (por ejemplo unos
auriculares USB o Bluetooth que Windows muestra unos segundos más tarde); si
no aparece a tiempo, se arranca con otro y se avisa con un globo.

Volver solo al micrófono elegido: si el servicio anda con otro micrófono
porque el elegido no estaba conectado al abrirlo, la ventana pide la lista de
dispositivos cada pocos segundos (solo mientras dure eso) y, cuando el elegido
aparece, le pide al servicio reabrir() para pasarse a él. No se hace durante
una calibración ni con la prueba "escucharme" (se espera a que terminen). La
elección guardada (Config.microfono) nunca se cambia sola.

"Limpiar lo que escucho" (solo si se le pasa un `servicio_llamada`; ver
ui/llamada.py y lepton_supress/llamada): tarjeta propia debajo de la del
micrófono, con su ítem en la bandeja. Es independiente del micrófono (otro
proceso). Al tocar "Salir" con esa función prendida, o mientras se limpia el
micrófono hacia el micrófono virtual, se avisa antes (un solo aviso, con
"Cancelar"); cerrar la ventana con la X no avisa (sigue en la bandeja).

Desde la 1.2.1 el modo prueba se muestra como alerta (cartel naranja, estado
«Modo prueba» y el ícono de la bandeja con aviso), no sobrevive a cerrar la app
(al abrir, la salida vuelve a "Automático") y la lista "Salida" ya no ofrece
los aparatos virtuales de otros programas.

Actualizaciones (solo si se le pasa un `actualizador`; ver ui/actualizar.py y
actualizaciones.py): un rato después de abrir (con --bandeja, después de la
espera inicial) y después una vez cada 24 horas, revisa en un hilo aparte si hay
una versión nueva. Si la hay, avisa SIN ventanas emergentes: un cartel en la
ventana, un ítem en el menú de la bandeja y un globo (como mucho uno por día por
versión). Si la revisión automática falla, no se muestra nada y se reintenta en
una hora. La casilla "Avisarme cuando haya una versión nueva" la apaga; el botón
"Buscar actualizaciones" de la Ayuda anda siempre.
"""

from __future__ import annotations

import json
import os
import re
import time
from dataclasses import replace
from typing import Optional

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtGui import QBrush, QColor, QGuiApplication
from PySide6.QtWidgets import (QButtonGroup, QCheckBox, QComboBox, QFrame,
                               QGridLayout, QHBoxLayout, QLabel, QMessageBox, QPushButton,
                               QRadioButton, QScrollArea, QSizePolicy, QSlider,
                               QToolButton, QVBoxLayout, QWidget)

from lepton_supress import contrato
from lepton_supress.contrato import (MODO_APAGADO, MODO_RUIDO, MODO_RUIDO_Y_VOCES,
                                     MOTOR_CALIDAD, MOTOR_LIVIANO, NOMBRE_APP,
                                     Config, Dispositivo, Dispositivos, Estado)
from lepton_supress import actualizaciones
from lepton_supress.ui import actualizar, estilo, inicio_windows, renombrar
from lepton_supress.ui.ayuda import DialogoAyuda, PanelConexion
from lepton_supress.ui.calibracion import SEGUNDOS, AsistenteCalibracion
from lepton_supress.ui.icono import crear_icono, dibujar
from lepton_supress.ui.probar import DialogoProbar, es_cable
from lepton_supress.ui.puente import PuenteServicio
from lepton_supress.ui.widgets import Aviso, Interruptor, Medidor, Punto, Tarjeta

ANCHO = 470            # ancho de la ventana (en píxeles lógicos; Windows los escala)

# Sensibilidad: el control va de 0 a 10 dB en pasos de 0,5.
SENS_MIN_DB = 0.0
SENS_MAX_DB = 10.0
SENS_PASO_DB = 0.5

MICROFONO_VIRTUAL_POR_DEFECTO = "CABLE Output"


def nombre_microfono_virtual(d: Optional[Dispositivos]) -> str:
    """Cómo se llama en Windows el micrófono virtual (lo que se elige en Meet/Zoom).

    Puede estar renombrado (por ejemplo «Lepton Supress»); si el servicio no lo
    sabe, se usa el nombre de fábrica «CABLE Output».
    """
    nombre = getattr(d, "nombre_microfono_virtual", None) if d is not None else None
    return nombre or MICROFONO_VIRTUAL_POR_DEFECTO


def explicacion_limpiando(d: Optional[Dispositivos]) -> str:
    return f"En la llamada, elegí «{nombre_microfono_virtual(d)}» como micrófono."


# Situaciones que se muestran: (texto, color, explicación)
SITUACIONES = {
    "apagado": ("Apagado", estilo.GRIS,
                "Prendé el interruptor para empezar a limpiar tu micrófono."),
    "pasa": ("Apagado: tu voz pasa sin limpiar", estilo.GRIS,
             "Prendé el interruptor para limpiarla."),
    "preparando": ("Preparando…", estilo.AMBAR,
                   "Tarda unos segundos. Mientras tanto, tu voz pasa sin limpiar."),
    "limpiando": ("Limpiando", estilo.VERDE,
                  explicacion_limpiando(None)),
    "sin_limpiar": ("Sin limpiar", estilo.NARANJA,
                    "Tu voz está saliendo sin limpiar. Mirá el aviso de abajo."),
    "error": ("Error", estilo.ROJO, "Mirá el aviso de abajo."),
    # Solo al arrancar con Windows, mientras se espera que aparezca el sonido.
    "buscando": ("Buscando el micrófono…", estilo.AMBAR,
                 "Windows todavía está preparando el sonido. Tarda unos segundos."),
}
# Texto corto para el ícono de la bandeja (al pasar el mouse).
TEXTO_BANDEJA = {
    "apagado": "Apagado",
    "pasa": "Apagado (tu voz pasa sin limpiar)",
    "buscando": "Buscando el micrófono…",
    "preparando": "Preparando…",
    "limpiando": "Limpiando",
    "sin_limpiar": "Tu voz sale sin limpiar",
    "error": "Hay un problema",
}

# Arranque con Windows: cuánto se espera a que aparezca el sonido y cada cuánto se reintenta.
SEGUNDOS_ESPERA_INICIO = 60.0
PAUSA_REINTENTO = 5.0

GLOBO_PROBLEMA = "Lepton Supress no puede limpiar tu micrófono"
GLOBO_SIN_CABLE = ("Falta instalar el micrófono virtual. Abrí Lepton Supress "
                   "para ver cómo.")
GLOBO_SIN_MICROFONO = ("No encontré ningún micrófono. Conectá uno y abrí "
                       "Lepton Supress.")

# Volver solo al micrófono elegido. Listar los dispositivos tarda unos 20 a
# 35 ms (medido en la PC de desarrollo) y se hace en el hilo del puente, así
# que cada 4 s no se nota ni en la ventana ni en los medidores.
INTERVALO_BUSCAR_MICROFONO = 4.0
# Si el servicio no logra pasarse al elegido aunque la lista lo muestre, se
# reintenta hasta esta cantidad de veces por cada lista distinta (cada intento
# corta el audio un instante; así no se corta una y otra vez).
INTENTOS_VOLVER = 3
GLOBO_OTRO_MICROFONO_TITULO = "Lepton Supress está usando otro micrófono"
GLOBO_OTRO_MICROFONO = ("No encontré tu micrófono «{elegido}». Mientras tanto uso "
                        "«{en_uso}». Cuando lo conectes, vuelvo a usarlo solo.")

# Cartel para ponerle «Lepton Supress» al micrófono virtual.
RENOMBRAR_TITULO = "El micrófono virtual todavía se llama «{actual}»."
RENOMBRAR_TEXTO = ("Para que en las llamadas aparezca como «Lepton Supress», tocá "
                   "el botón. Windows va a pedir permiso de administrador.")
RENOMBRAR_BOTON = "Ponerle «Lepton Supress»"
RENOMBRAR_AHORA_NO = "Ahora no"
RENOMBRAR_ESPERANDO = "Esperando el permiso de Windows…"
RENOMBRAR_LISTO_TITULO = "Listo: ahora se llama «Lepton Supress»."
RENOMBRAR_LISTO_TEXTO = "Cerrá y volvé a abrir Meet, Zoom o Teams para que lo vean."
RENOMBRAR_LISTO_BOTON = "Entendido"
RENOMBRAR_CANCELADO = ("No se cambió el nombre porque Windows no dio el permiso. "
                       "Podés probar de nuevo cuando quieras.")
RENOMBRAR_FALLO = ("No se pudo cambiar el nombre. Podés probar de nuevo; mientras "
                   "tanto, en las llamadas elegí «{actual}».")
RENOMBRAR_NO_EXISTE = ("No encontré el programa que cambia el nombre. Volvé a "
                       "ejecutar «Instalar Lepton Supress».")

INICIO_TEXTO = "Abrir Lepton Supress al prender la computadora"
INICIO_DESACTIVADO_WINDOWS = ("Está desactivado desde el Administrador de tareas "
                              "de Windows. Marcalo para volver a activarlo.")
INICIO_DEMO = "No disponible en la demostración."
INICIO_ERROR = "No se pudo cambiar esta opción. Probá de nuevo."
# Textos del modo prueba (la salida es una salida real, no el micrófono virtual).
# Desde la 1.2.1 nunca dice "Limpiando" en verde: la llamada NO recibe la voz.
SITUACIONES_PRUEBA = {
    "pasa": ("Apagado: te escuchás sin limpiar", estilo.GRIS,
             "Prendé el interruptor para comparar con tu voz limpia."),
    "limpiando": ("Modo prueba", estilo.NARANJA, "Te estás escuchando con la voz limpia."),
    "apagado": ("Apagado", estilo.GRIS, "Prendé el interruptor para escucharte con la voz limpia."),
}
TITULO_DEMO = "DEMOSTRACIÓN: no usa tu micrófono."
TEXTO_DEMO = ("Los medidores son inventados. Para limpiar tu micrófono de verdad, "
              "abrí Lepton Supress normalmente.")

# Cartel de alerta del modo prueba (la voz limpia sale por otro lado, no por el micrófono virtual).
PRUEBA_TITULO = "Tu voz limpia NO está yendo a las llamadas"
PRUEBA_TEXTO = ("Ahora sale por «{salida}». En Meet o Zoiper no te van a escuchar por "
                "«{virtual}».")
PRUEBA_ESCUCHANDOTE = ("Te estás escuchando por ahí: usá auriculares (con parlantes se produce "
                       "acople, un pitido).")
PRUEBA_BOTON = "Volver al micrófono virtual"
# Ícono de la bandeja en modo prueba (variante "aviso", como cuando la voz sale sin limpiar).
TEXTO_BANDEJA_PRUEBA = "Modo prueba: la llamada no recibe tu voz"

# Nombre que se usa en los textos para el micrófono virtual cuando todavía no se sabe
# cómo se llama en esta PC (es el que le pone el instalador).
NOMBRE_VIRTUAL_TEXTOS = "Lepton Supress"

# Lista "Salida" (Opciones avanzadas).
SALIDA_CABLE = "Micrófono virtual «{nombre}» (recomendado)"
SALIDA_CABLE_OTRA = "{corto} (otra entrada del micrófono virtual)"

AYUDA_MICROFONO = ("Elegí tu micrófono de verdad (por ejemplo tus auriculares). «{virtual}» no "
                   "aparece acá: ese es el que elegís en Meet o Zoiper.")

# "Salir" (menú de la bandeja) mientras se limpia el micrófono hacia el micrófono virtual.
SALIR_MICROFONO = ("Si salís, en Meet o Zoiper no te van a escuchar por «{virtual}» hasta que "
                   "vuelvas a abrirlo.")

EXPLICACION_SIN_CABLE = ("Primero hay que instalar el micrófono virtual "
                         "(mirá abajo).")

TEXTO_SIN_LIMPIAR = ("La limpieza tuvo un problema y tu voz sale tal cual, sin "
                     "limpiar. Probá apagar y volver a encender.")

TIP_TERCEROS = ("Es un dispositivo virtual de otro programa (por ejemplo Krisp "
                "o NVIDIA Broadcast). No se recomienda: elegí tu micrófono real, "
                "Lepton Supress ya se encarga de limpiarlo.")

# Actualizaciones: cuándo se revisa (segundos).
DEMORA_PRIMERA_REVISION = 60.0     # después de abrir (con --bandeja, después de la espera inicial)
INTERVALO_REVISION = 24 * 3600.0   # después, una vez por día
REINTENTO_REVISION = 3600.0        # si la revisión automática falló (sin internet, etc.)
TIC_ACTUALIZACIONES = 3600.0       # cada cuánto se mira si ya toca revisar o volver a avisar

NOTA_SALIDA_PASO = ("«{nombre}» es el parlante elegido en Meet o Zoiper para «Limpiar lo que "
                    "escucho»: no se puede usar también acá. Apagá «Limpiar lo que escucho» o "
                    "elegí otra salida.")

AVISO_BANDEJA_TITULO = "Lepton Supress sigue abierto"
AVISO_BANDEJA_TEXTO = ("Cerraste la ventana, pero Lepton Supress sigue "
                       "funcionando junto al reloj. Para abrirlo o salir, "
                       "hacé clic en su ícono.")


def calcular_situacion(encendido: bool, andando: bool, e: Optional[Estado]) -> str:
    """Decide qué mostrar: apagado, pasa, preparando, limpiando, sin_limpiar o error.

    `encendido`: el interruptor. `andando`: el servicio fue iniciado y no se
    detuvo solo.
    """
    if e is not None and e.error:
        return "error"
    if not andando:
        return "apagado"
    if not encendido:
        return "pasa" if (e is not None and e.activo) else "apagado"
    if e is None or e.cargando:
        return "preparando"
    if e.activo:
        return "sin_limpiar" if e.pasando_sin_limpiar else "limpiando"
    return "preparando"   # se pidió y todavía no arrancó


def nombre_visible(nombre: str) -> str:
    """Nombre corto de un micrófono que no está en la lista (para los avisos):
    lo de adentro del paréntesis, sin el número que Windows les pone a los USB.
    'Micrófono de auriculares (3- Jabra EVOLVE 20)' -> 'Jabra EVOLVE 20'."""
    nombre = " ".join(str(nombre).split())
    m = re.match(r"^.*?\((.*)\)\s*$", nombre)
    if not m:
        return nombre
    return re.sub(r"^\d+-\s*", "", m.group(1)).strip() or nombre


def _numero(x: float, decimales: int = 1) -> str:
    """Número con coma decimal, como se escribe en Argentina."""
    return f"{x:.{decimales}f}".replace(".", ",")


class ComboDispositivos(QComboBox):
    """Selector que avisa cuando se va a desplegar (para refrescar la lista)."""

    por_desplegar = Signal()

    def showPopup(self) -> None:
        self.por_desplegar.emit()
        super().showPopup()


class VentanaPrincipal(QWidget):
    """La ventana de Lepton Supress."""

    terminado = Signal()    # se emite al terminar de salir (para cerrar la app)

    def __init__(self, servicio, ruta_config: Optional[str] = None,
                 usar_bandeja: bool = True, segundos_calibracion: float = SEGUNDOS,
                 intervalo_estado: Optional[float] = None,
                 intervalo_dispositivos: Optional[float] = None,
                 demostracion: bool = False, arranque_bandeja: bool = False,
                 segundos_espera_inicio: float = SEGUNDOS_ESPERA_INICIO,
                 pausa_reintento: float = PAUSA_REINTENTO,
                 intervalo_buscar_microfono: float = INTERVALO_BUSCAR_MICROFONO,
                 reloj=time.monotonic, actualizador=None,
                 demora_actualizaciones: Optional[float] = None,
                 tic_actualizaciones: float = TIC_ACTUALIZACIONES,
                 reloj_actualizaciones=time.time, servicio_llamada=None,
                 intervalo_buscar_llamada: Optional[float] = None):
        super().__init__()
        self.bandeja = None
        # "Limpiar lo que escucho" (la tarjeta se arma en _armar si hay servicio).
        self._servicio_llamada = servicio_llamada
        self._intervalo_estado = intervalo_estado
        self._intervalo_buscar_llamada = intervalo_buscar_llamada
        self.tarjeta_llamada = None
        self.dialogo_salir: Optional[QMessageBox] = None
        # Reloj de la espera del arranque con Windows (las pruebas le pasan uno falso).
        self._reloj = reloj
        # Demostración (--simulado): cartel permanente y título distinto, para
        # que nadie la confunda con la app real.
        self.demostracion = demostracion
        self.ruta_config = ruta_config
        self.segundos_calibracion = segundos_calibracion
        self.cfg = contrato.cargar_config(ruta_config)
        if self.cfg.modo == MODO_APAGADO:      # la ventana enciende/apaga con el interruptor
            self.cfg.modo = MODO_RUIDO
        self.cfg.sensibilidad_db = max(SENS_MIN_DB, min(SENS_MAX_DB, float(self.cfg.sensibilidad_db)))
        # El modo prueba no sobrevive a cerrar la app (desde la 1.2.1): si la salida guardada
        # no es el micrófono virtual, se vuelve a "Automático (el micrófono virtual)" y se
        # guarda así. (Si el cable no está instalado, se ve el aviso de siempre.)
        salida_reseteada = bool(self.cfg.salida) and not es_cable(
            Dispositivo(self.cfg.salida, self.cfg.salida))
        if salida_reseteada:
            self.cfg.salida = None

        # El interruptor arranca prendido si está marcado "Empezar a limpiar al abrir".
        self.encendido = bool(self.cfg.activar_al_abrir)
        self.andando = False           # el servicio está iniciado (y no se detuvo solo)
        self._ya_arranco = False       # el arranque automático se hace una sola vez
        self._minimo_estado = 0        # se ignoran fotos de estado anteriores a este pedido
        self.estado: Optional[Estado] = None
        self.dispositivos: Optional[Dispositivos] = None
        self.situacion = "apagado"
        self.asistente: Optional[AsistenteCalibracion] = None
        self.dialogo_ayuda: Optional[DialogoAyuda] = None
        self.dialogo_probar: Optional[DialogoProbar] = None
        self._saliendo = False
        self._firma_micros = None
        self._firma_salidas = None
        self.ultimo_fallo: Optional[str] = None
        self._ultimo_globo: Optional[str] = None

        # Arranque con Windows (--bandeja): espera silenciosa a que aparezca el sonido.
        self.arranque_bandeja = arranque_bandeja
        self._espera_hasta = (self._reloj() + segundos_espera_inicio) if arranque_bandeja else 0.0
        self._pausa_reintento = pausa_reintento
        self.buscando = False            # esperando en silencio (solo con arranque_bandeja)
        self._reintento_de: Optional[str] = None
        self._globo_inicio_mostrado = False
        self._temporizador_reintento = QTimer(self)
        self._temporizador_reintento.setSingleShot(True)
        self._temporizador_reintento.timeout.connect(self._reintentar_en_silencio)

        # Volver solo al micrófono elegido (ver el comentario del principio).
        self._numero_estado = 0          # número de pedido de la última foto aceptada
        self._minimo_revision = 0        # fotos anteriores a este pedido no sirven para decidir
        self._volver_firma = None        # lista de micrófonos del último intento de volver
        self._volver_intentos = 0
        self._globo_otro_pendiente = False   # arranque con Windows sin el elegido: avisar
        self._temporizador_volver = QTimer(self)
        self._temporizador_volver.setInterval(int(intervalo_buscar_microfono * 1000))
        self._temporizador_volver.timeout.connect(self.actualizar_dispositivos)

        # Ponerle «Lepton Supress» al micrófono virtual (solo con el clic del usuario).
        self.renombrador = renombrar.Renombrador(self)
        self.renombrador.terminado.connect(self._renombrado)
        self._renombrar_listo = False

        # Actualizaciones (ver el comentario del principio).
        self.actualizador = actualizador
        self._reloj_actualizaciones = reloj_actualizaciones
        self.disponible: Optional[actualizaciones.Nueva] = None   # versión nueva encontrada
        self.dialogo_actualizacion: Optional[actualizar.DialogoActualizacion] = None
        self._proxima_revision = 0.0          # (reloj_actualizaciones) cuándo toca revisar
        self._revision_habilitada = False     # pasó la demora inicial
        self.revisor = actualizar.Revisor(self)
        self.revisor.terminado.connect(self._revision_terminada)
        self._temporizador_primera_revision = QTimer(self)
        self._temporizador_primera_revision.setSingleShot(True)
        self._temporizador_primera_revision.timeout.connect(self._habilitar_revision)
        self._tic_actualizaciones = QTimer(self)
        self._tic_actualizaciones.setInterval(int(tic_actualizaciones * 1000))
        self._tic_actualizaciones.timeout.connect(self._tic_revision)

        app = QGuiApplication.instance()
        if app is not None:
            estilo.aplicar_tema_claro(app)    # igual con Windows en tema oscuro

        self.setObjectName("raiz")
        self.setWindowTitle(f"{NOMBRE_APP} (demostración)" if demostracion else NOMBRE_APP)
        self.setWindowIcon(crear_icono("normal"))
        self._armar()
        if salida_reseteada:
            self._guardar()

        kwargs = {}
        if intervalo_estado is not None:
            kwargs["intervalo_estado"] = intervalo_estado
        if intervalo_dispositivos is not None:
            kwargs["intervalo_dispositivos"] = intervalo_dispositivos
        self.puente = PuenteServicio(servicio, self, **kwargs)
        self.puente.estado_nuevo.connect(self._al_estado)
        self.puente.dispositivos_nuevos.connect(self._al_dispositivos)
        self.puente.fallo.connect(self._al_fallo)
        self.puente.arrancar()

        self.bandeja = None
        if usar_bandeja:
            from lepton_supress.ui.bandeja import Bandeja
            self.bandeja = Bandeja(self, demostracion=demostracion)
            self.bandeja.pedir_abrir.connect(self.mostrar_ventana)
            self.bandeja.pedir_alternar.connect(self.alternar)
            self.bandeja.pedir_microfono.connect(self.elegir_microfono)
            self.bandeja.pedir_actualizar.connect(self.actualizar_dispositivos)
            self.bandeja.pedir_modo.connect(self.elegir_modo)
            self.bandeja.pedir_salir.connect(self.pedir_salir_usuario)
            self.bandeja.pedir_alternar_llamada.connect(self.alternar_llamada)
            self.bandeja.pedir_nueva_version.connect(self.abrir_actualizacion)
            self.bandeja.poner_modo(self.cfg.modo)
            self._bandeja_microfonos()
            self._bandeja_llamada()
            self.bandeja.mostrar()

        self._refrescar_inicio()
        self._actualizar_situacion()
        self._ajustar_alto()

        # Revisión automática de actualizaciones (nunca en la demostración).
        if self.actualizador is not None and not self.demostracion:
            if demora_actualizaciones is None:
                demora_actualizaciones = DEMORA_PRIMERA_REVISION + (
                    segundos_espera_inicio if arranque_bandeja else 0.0)
            self._temporizador_primera_revision.start(int(max(0.0, demora_actualizaciones) * 1000))

    # ==================================================================
    # Armado de la ventana
    # ==================================================================
    def _armar(self) -> None:
        exterior = QVBoxLayout(self)
        exterior.setContentsMargins(0, 0, 0, 0)
        exterior.setSpacing(0)

        # --- Cabecera: banda con los colores del logo de Lepton Sistemas ---
        self.cabecera = QWidget()
        self.cabecera.setObjectName("cabecera")
        self.cabecera.setAttribute(Qt.WA_StyledBackground, True)
        enc = QHBoxLayout(self.cabecera)
        enc.setContentsMargins(16, 10, 16, 10)
        enc.setSpacing(10)
        logo = QLabel()
        # Dibujado a la resolución real de la pantalla (nítido al 125 % y 150 %).
        relacion = max(1.0, self.devicePixelRatioF())
        emblema = dibujar(int(round(36 * relacion)), "emblema")
        emblema.setDevicePixelRatio(relacion)
        logo.setPixmap(emblema)
        logo.setFixedSize(36, 36)
        nombres = QVBoxLayout()
        nombres.setSpacing(0)
        nombre = QLabel(NOMBRE_APP)
        f = nombre.font()
        f.setPointSizeF(f.pointSizeF() + 4)
        f.setBold(True)
        nombre.setFont(f)
        de_lepton = QLabel("de Lepton Sistemas")
        de_lepton.setObjectName("cabeceraSuave")
        nombres.addWidget(nombre)
        nombres.addWidget(de_lepton)
        self.boton_ayuda = QPushButton("Ayuda")
        self.boton_ayuda.setToolTip("Cómo conectar Lepton Supress con Meet, Zoom, Teams o Zoiper")
        self.boton_ayuda.clicked.connect(self.abrir_ayuda)
        enc.addWidget(logo, 0, Qt.AlignVCenter)
        enc.addLayout(nombres)
        enc.addStretch(1)
        enc.addWidget(self.boton_ayuda, 0, Qt.AlignVCenter)
        exterior.addWidget(self.cabecera)

        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.scroll.setFrameShape(QFrame.NoFrame)
        exterior.addWidget(self.scroll)

        self.contenido = QWidget()
        self.contenido.setObjectName("raiz")
        self.scroll.setWidget(self.contenido)
        capa = QVBoxLayout(self.contenido)
        capa.setContentsMargins(16, 14, 16, 16)
        capa.setSpacing(10)

        # --- Cartel de demostración (solo con --simulado) --------------
        self.aviso_demo = Aviso("demo")
        capa.addWidget(self.aviso_demo)
        if self.demostracion:
            self.aviso_demo.mostrar(TITULO_DEMO, TEXTO_DEMO)

        # --- Interruptor y estado -------------------------------------
        t = Tarjeta()
        fila = QHBoxLayout()
        fila.setSpacing(14)
        self.interruptor = Interruptor()
        self.interruptor.setAccessibleName("Limpiar mi micrófono")
        self.interruptor.clicked.connect(self._interruptor_tocado)
        fila.addWidget(self.interruptor, 0, Qt.AlignVCenter)
        col = QVBoxLayout()
        col.setSpacing(2)
        titulo = QLabel("Limpiar mi micrófono")
        f = titulo.font()
        f.setPointSizeF(f.pointSizeF() + 3)
        f.setBold(True)
        titulo.setFont(f)
        titulo.setCursor(Qt.PointingHandCursor)
        titulo.mousePressEvent = lambda _e: self.interruptor.click()
        col.addWidget(titulo)
        fila_estado = QHBoxLayout()
        fila_estado.setSpacing(6)
        self.punto_estado = Punto()
        self.etiqueta_estado = QLabel()
        f = self.etiqueta_estado.font()
        f.setPointSizeF(f.pointSizeF() + 2)
        f.setBold(True)
        self.etiqueta_estado.setFont(f)
        fila_estado.addWidget(self.punto_estado, 0, Qt.AlignVCenter)
        fila_estado.addWidget(self.etiqueta_estado)
        fila_estado.addStretch(1)
        col.addLayout(fila_estado)
        fila.addLayout(col, 1)
        t.capa.addLayout(fila)
        self.explicacion = QLabel()
        self.explicacion.setWordWrap(True)
        self.explicacion.setObjectName("suave")
        t.capa.addWidget(self.explicacion)

        # Medidores (dentro de la misma tarjeta, para que la ventana sea chica).
        linea = QFrame()
        linea.setFrameShape(QFrame.HLine)
        linea.setStyleSheet(f"color: {estilo.BORDE};")
        t.capa.addWidget(linea)
        grilla = QGridLayout()
        grilla.setHorizontalSpacing(12)
        grilla.setVerticalSpacing(6)
        self.medidor_entrada = Medidor()
        self.medidor_salida = Medidor()
        grilla.addWidget(QLabel("Tu micrófono"), 0, 0)
        grilla.addWidget(self.medidor_entrada, 0, 1)
        self.titulo_salida = QLabel("Lo que se envía a la llamada")
        grilla.addWidget(self.titulo_salida, 1, 0)
        grilla.addWidget(self.medidor_salida, 1, 1)
        self.fila_compuerta = QWidget()
        fila = QHBoxLayout(self.fila_compuerta)
        fila.setContentsMargins(0, 0, 0, 0)
        fila.setSpacing(6)
        self.punto_compuerta = Punto(diametro=12)
        self.etiqueta_compuerta = QLabel()
        self.etiqueta_compuerta.setWordWrap(True)
        fila.addWidget(self.punto_compuerta, 0, Qt.AlignVCenter)
        fila.addWidget(self.etiqueta_compuerta, 1)
        self.titulo_compuerta = QLabel("Paso de voz")
        grilla.addWidget(self.titulo_compuerta, 2, 0)
        grilla.addWidget(self.fila_compuerta, 2, 1)
        grilla.setColumnStretch(1, 1)
        t.capa.addLayout(grilla)

        # Acceso permanente al modo prueba (en modo prueba lo reemplaza el cartel azul).
        self.fila_probar = QWidget()
        fp = QHBoxLayout(self.fila_probar)
        fp.setContentsMargins(0, 2, 0, 0)
        fp.setSpacing(8)
        pregunta = QLabel("¿Querés escuchar cómo queda?")
        pregunta.setObjectName("suave")
        self.boton_probar = QPushButton("Probar escuchándome")
        self.boton_probar.setObjectName("enlace")
        self.boton_probar.setCursor(Qt.PointingHandCursor)
        self.boton_probar.clicked.connect(self.abrir_probar)
        fp.addWidget(pregunta)
        fp.addWidget(self.boton_probar)
        fp.addStretch(1)
        t.capa.addWidget(self.fila_probar)
        capa.addWidget(t)

        # --- Avisos ---------------------------------------------------
        self.aviso_error = Aviso("error")
        self.aviso_sin_limpiar = Aviso("alerta")
        self.aviso_servicio = Aviso("error")
        self.aviso_info = Aviso("info")       # Estado.aviso: anda, pero hay algo que contar
        self.aviso_prueba = Aviso("alerta")   # modo prueba (cartel permanente, naranja)
        self.aviso_prueba.accion.connect(self.dejar_de_escucharme)
        capa.addWidget(self.aviso_error)
        capa.addWidget(self.aviso_sin_limpiar)
        capa.addWidget(self.aviso_servicio)
        capa.addWidget(self.aviso_info)
        capa.addWidget(self.aviso_prueba)
        self.aviso_renombrar = Aviso("info")
        self.aviso_renombrar.accion.connect(self._renombrar_tocado)
        self.aviso_renombrar.accion_secundaria.connect(self._renombrar_ahora_no)
        capa.addWidget(self.aviso_renombrar)
        self.aviso_actualizacion = Aviso("info")       # hay una versión nueva
        self.aviso_actualizacion.accion.connect(self.abrir_actualizacion)
        capa.addWidget(self.aviso_actualizacion)

        self.panel_conexion = PanelConexion(falta_cable=True)
        self.panel_conexion.setVisible(False)
        self.panel_conexion.probar_escuchandome.connect(self.abrir_probar)
        capa.addWidget(self.panel_conexion)

        # --- Limpiar lo que escucho (lo que llega de la llamada) ------
        if self._servicio_llamada is not None:
            from lepton_supress.ui.llamada import TarjetaLlamada
            kw = {} if self._intervalo_buscar_llamada is None else {
                "intervalo_buscar": self._intervalo_buscar_llamada}
            self.tarjeta_llamada = TarjetaLlamada(self, self._servicio_llamada,
                                                  intervalo_estado=self._intervalo_estado, **kw)
            self.tarjeta_llamada.cambio.connect(self._bandeja_llamada)
            capa.addWidget(self.tarjeta_llamada)

        # --- Qué limpiar ----------------------------------------------
        t = Tarjeta("Qué limpiar de tu micrófono")
        self.grupo_modo = QButtonGroup(self)
        self.radio_ruido = QRadioButton("Solo ruido")
        self.radio_voces = QRadioButton("Ruido y voces de fondo")
        self.grupo_modo.addButton(self.radio_ruido)
        self.grupo_modo.addButton(self.radio_voces)
        t.capa.addWidget(self.radio_ruido)
        t.capa.addWidget(self._sangria(QLabel(
            "Saca ruidos como teclado, ventilador, tránsito y música.")))
        t.capa.addWidget(self.radio_voces)
        t.capa.addWidget(self._sangria(QLabel(
            "También apaga las voces de otras personas. Necesita calibrar tu "
            "voz y funciona bien solo con auriculares con micrófono.")))
        self.radio_ruido.toggled.connect(lambda on: on and self.cambiar_modo(MODO_RUIDO))
        self.radio_voces.toggled.connect(lambda on: on and self.cambiar_modo(MODO_RUIDO_Y_VOCES))

        # Sub-panel de la voz (solo con "Ruido y voces de fondo").
        self.panel_voz = QWidget()
        pv = QVBoxLayout(self.panel_voz)
        pv.setContentsMargins(0, 6, 0, 0)
        pv.setSpacing(8)
        linea = QFrame()
        linea.setFrameShape(QFrame.HLine)
        linea.setStyleSheet(f"color: {estilo.BORDE};")
        pv.addWidget(linea)
        fila = QHBoxLayout()
        self.etiqueta_calibracion = QLabel()
        self.etiqueta_calibracion.setWordWrap(True)
        self.boton_calibrar = QPushButton("Calibrar mi voz")
        self.boton_calibrar.clicked.connect(self.abrir_calibracion)
        fila.addWidget(self.etiqueta_calibracion, 1)
        fila.addWidget(self.boton_calibrar, 0, Qt.AlignVCenter)
        pv.addLayout(fila)

        self.panel_sensibilidad = QWidget()
        ps = QVBoxLayout(self.panel_sensibilidad)
        ps.setContentsMargins(0, 4, 0, 0)
        ps.setSpacing(4)
        ps.addWidget(QLabel("Cuánto cortar las voces de fondo"))
        self.sensibilidad = QSlider(Qt.Horizontal)
        pasos = int(round((SENS_MAX_DB - SENS_MIN_DB) / SENS_PASO_DB))
        self.sensibilidad.setRange(0, pasos)
        self.sensibilidad.setPageStep(2)
        self.sensibilidad.setAccessibleName("Cuánto cortar las voces de fondo")
        ps.addWidget(self.sensibilidad)
        extremos = QHBoxLayout()
        izq = QLabel("Corta más")
        izq.setObjectName("suave")
        der = QLabel("Deja pasar más")
        der.setObjectName("suave")
        extremos.addWidget(izq)
        extremos.addStretch(1)
        extremos.addWidget(der)
        ps.addLayout(extremos)
        consejo = QLabel("Si se corta tu propia voz, movelo hacia «Deja pasar más». "
                         "Si se cuelan voces de otros, hacia «Corta más».")
        consejo.setWordWrap(True)
        consejo.setObjectName("suave")
        ps.addWidget(consejo)
        pv.addWidget(self.panel_sensibilidad)
        t.capa.addWidget(self.panel_voz)
        self._temporizador_sens = QTimer(self)
        self._temporizador_sens.setSingleShot(True)
        self._temporizador_sens.setInterval(300)
        self._temporizador_sens.timeout.connect(self._guardar_y_aplicar)
        self.sensibilidad.valueChanged.connect(self._sensibilidad_movida)
        capa.addWidget(t)

        # --- Ajustes --------------------------------------------------
        t = Tarjeta("Ajustes")
        fila = QHBoxLayout()
        fila.addWidget(QLabel("Micrófono"))
        fila.addStretch(1)
        self.boton_actualizar = QPushButton("Actualizar lista")
        self.boton_actualizar.setToolTip("Volver a buscar micrófonos (por ejemplo, "
                                         "si recién conectaste unos auriculares)")
        self.boton_actualizar.clicked.connect(self.actualizar_dispositivos)
        fila.addWidget(self.boton_actualizar)
        t.capa.addLayout(fila)
        self.combo_micro = ComboDispositivos()
        self.combo_micro.por_desplegar.connect(self.actualizar_dispositivos)
        self.combo_micro.setAccessibleName("Micrófono")
        self.combo_micro.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.combo_micro.setMinimumContentsLength(20)
        self.combo_micro.activated.connect(self._micro_elegido)
        t.capa.addWidget(self.combo_micro)
        self.ayuda_microfono = QLabel(AYUDA_MICROFONO.format(virtual=NOMBRE_VIRTUAL_TEXTOS))
        self.ayuda_microfono.setWordWrap(True)
        self.ayuda_microfono.setObjectName("suave")
        t.capa.addWidget(self.ayuda_microfono)
        self.check_al_abrir = QCheckBox("Empezar a limpiar al abrir Lepton Supress")
        self.check_al_abrir.toggled.connect(self._al_abrir_cambiado)
        t.capa.addWidget(self.check_al_abrir)
        self.check_inicio = QCheckBox(INICIO_TEXTO)
        self.check_inicio.toggled.connect(self._inicio_cambiado)
        t.capa.addWidget(self.check_inicio)
        self.nota_inicio = self._sangria(QLabel())
        self.nota_inicio.setVisible(False)
        t.capa.addWidget(self.nota_inicio)
        self.check_actualizaciones = QCheckBox(actualizar.CASILLA)
        self.check_actualizaciones.toggled.connect(self._avisar_actualizaciones_cambiado)
        t.capa.addWidget(self.check_actualizaciones)

        self.boton_avanzadas = QToolButton()
        self.boton_avanzadas.setObjectName("plegable")
        self.boton_avanzadas.setText("Opciones avanzadas")
        self.boton_avanzadas.setCheckable(True)
        self.boton_avanzadas.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
        self.boton_avanzadas.setArrowType(Qt.RightArrow)
        self.boton_avanzadas.toggled.connect(self.mostrar_avanzadas)
        t.capa.addWidget(self.boton_avanzadas)

        self.avanzadas = QWidget()
        pa = QVBoxLayout(self.avanzadas)
        pa.setContentsMargins(0, 0, 0, 0)
        pa.setSpacing(6)
        pa.addWidget(QLabel("Salida (adonde se manda tu voz limpia)"))
        self.combo_salida = ComboDispositivos()
        self.combo_salida.por_desplegar.connect(self.actualizar_dispositivos)
        self.combo_salida.setAccessibleName("Salida")
        self.combo_salida.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.combo_salida.setMinimumContentsLength(20)
        self.combo_salida.activated.connect(self._salida_elegida)
        pa.addWidget(self.combo_salida)
        self.nota_salida = QLabel()
        self.nota_salida.setWordWrap(True)
        self.nota_salida.setStyleSheet(f"color: {estilo.AVISO_ERROR[2]};")
        self.nota_salida.setVisible(False)
        pa.addWidget(self.nota_salida)
        pa.addWidget(QLabel("Motor de limpieza"))
        self.combo_motor = QComboBox()
        self.combo_motor.setAccessibleName("Motor de limpieza")
        self.combo_motor.addItem("Mejor calidad", MOTOR_CALIDAD)
        self.combo_motor.addItem("Liviano (para PCs más lentas)", MOTOR_LIVIANO)
        self.combo_motor.activated.connect(self._motor_elegido)
        pa.addWidget(self.combo_motor)
        self.etiqueta_tecnica = QLabel()
        self.etiqueta_tecnica.setObjectName("tecnico")
        self.etiqueta_tecnica.setWordWrap(True)
        f = self.etiqueta_tecnica.font()
        f.setPointSizeF(max(7.0, f.pointSizeF() - 1))
        self.etiqueta_tecnica.setFont(f)
        pa.addWidget(self.etiqueta_tecnica)
        self.avanzadas.setVisible(False)
        t.capa.addWidget(self.avanzadas)
        capa.addWidget(t)
        capa.addStretch(1)

        # Conexiones de los avisos.
        self.aviso_sin_limpiar.accion.connect(self.reiniciar_limpieza)
        self.aviso_error.accion.connect(self.reintentar)

        self._cargar_controles()
        self.setFixedWidth(ANCHO)

    def _sangria(self, etiqueta: QLabel) -> QLabel:
        etiqueta.setWordWrap(True)
        etiqueta.setObjectName("suave")
        etiqueta.setContentsMargins(26, 0, 0, 4)
        return etiqueta

    def _cargar_controles(self) -> None:
        """Pone los controles según la configuración (sin disparar cambios)."""
        for w in (self.radio_ruido, self.radio_voces, self.sensibilidad,
                  self.check_al_abrir, self.combo_motor, self.check_actualizaciones):
            w.blockSignals(True)
        self.radio_voces.setChecked(self.cfg.modo == MODO_RUIDO_Y_VOCES)
        self.radio_ruido.setChecked(self.cfg.modo != MODO_RUIDO_Y_VOCES)
        self.sensibilidad.setValue(int(round((self.cfg.sensibilidad_db - SENS_MIN_DB) / SENS_PASO_DB)))
        self.check_al_abrir.setChecked(bool(self.cfg.activar_al_abrir))
        self.interruptor.setChecked(self.encendido)
        self.combo_motor.setCurrentIndex(max(0, self.combo_motor.findData(self.cfg.motor)))
        self.check_actualizaciones.setChecked(bool(self.cfg.avisar_actualizaciones))
        for w in (self.radio_ruido, self.radio_voces, self.sensibilidad,
                  self.check_al_abrir, self.combo_motor, self.check_actualizaciones):
            w.blockSignals(False)
        self._llenar_micros()
        self._llenar_salidas()
        self._actualizar_panel_voz()

    # ==================================================================
    # Tamaño de la ventana
    # ==================================================================
    def _ajustar_alto(self) -> None:
        """Ajusta el alto al contenido, sin pasarse de la pantalla."""
        capa = self.contenido.layout()
        capa.activate()
        if capa.hasHeightForWidth():
            alto = capa.totalHeightForWidth(ANCHO)
        else:
            alto = capa.totalSizeHint().height()
        alto += 2 + self.cabecera.sizeHint().height()
        pantalla = self.screen() or QGuiApplication.primaryScreen()
        if pantalla is not None:
            alto = min(alto, int(pantalla.availableGeometry().height() * 0.92))
        self.resize(ANCHO, alto)

    def _ajustar_luego(self) -> None:
        QTimer.singleShot(0, self._ajustar_alto)

    def _visible(self, w: QWidget, si: bool) -> None:
        if w.isHidden() == si:
            w.setVisible(si)
            self._ajustar_luego()

    # ==================================================================
    # Encender / apagar
    # ==================================================================
    def _interruptor_tocado(self) -> None:
        if self.interruptor.isChecked():
            self.encender()
        else:
            self.apagar()

    @property
    def hay_cable(self) -> Optional[bool]:
        """True / False según la última lista de dispositivos; None si todavía no llegó."""
        return None if self.dispositivos is None else bool(self.dispositivos.hay_cable_virtual)

    def salida_de_prueba(self):
        """El Dispositivo de salida real elegido a mano (modo prueba), o None."""
        if not self.cfg.salida or self.dispositivos is None:
            return None
        for d in self.dispositivos.salidas:
            if d.nombre == self.cfg.salida and not es_cable(d):
                return d
        return None

    @property
    def modo_prueba(self) -> bool:
        return self.salida_de_prueba() is not None

    def nombre_virtual_textos(self) -> str:
        """Cómo nombrar al micrófono virtual en los textos nuevos: el nombre real en esta PC
        si se sabe (normalmente «Lepton Supress»); si no, «Lepton Supress»."""
        d = self.dispositivos
        nombre = getattr(d, "nombre_microfono_virtual", None) if (
            d is not None and d.hay_cable_virtual) else None
        return nombre or NOMBRE_VIRTUAL_TEXTOS

    @property
    def puede_funcionar(self) -> Optional[bool]:
        """Hay adónde mandar la voz: micrófono virtual o una salida de prueba."""
        if self.dispositivos is None:
            return None
        return bool(self.dispositivos.hay_cable_virtual) or self.modo_prueba

    def cfg_servicio(self) -> Config:
        """Copia de la configuración para el servicio: con el interruptor
        apagado, el modo va como MODO_APAGADO (la voz pasa tal cual)."""
        return replace(self.cfg, modo=self.cfg.modo if self.encendido else MODO_APAGADO)

    def _pedido(self, numero: int) -> None:
        """Desde este pedido en adelante valen las fotos de estado."""
        self._minimo_estado = numero
        self.estado = None

    def arrancar_servicio(self) -> None:
        """Inicia el servicio (si hay micrófono virtual o modo prueba)."""
        if self._saliendo or self.puede_funcionar is not True:
            return
        self._ya_arranco = True
        self.andando = True
        self.aviso_servicio.ocultar()
        self._pedido(self.puente.iniciar(self.cfg_servicio()))
        self._actualizar_situacion()

    def reintentar(self) -> None:
        """Botón "Reintentar" del aviso de error (nunca se reintenta solo)."""
        self.arrancar_servicio()

    def encender(self) -> None:
        if self._saliendo or self.puede_funcionar is False:
            return
        self.encendido = True
        self.interruptor.setChecked(True)
        if self.andando:
            self._pedido(self.puente.aplicar(self.cfg_servicio()))
        elif self.puede_funcionar:
            self.arrancar_servicio()      # estaba detenido (por ejemplo, tras un error)
        self._actualizar_situacion()

    def apagar(self) -> None:
        self.encendido = False
        self.interruptor.setChecked(False)
        if self.andando:
            self._pedido(self.puente.aplicar(self.cfg_servicio()))
        self._actualizar_situacion()

    def alternar(self) -> None:
        if self.encendido:
            self.apagar()
        else:
            self.encender()

    def reiniciar_limpieza(self) -> None:
        """Botón "Volver a encender" cuando el motor falló: reinicia el servicio."""
        if self.andando:
            self.puente.detener()
            self.andando = False
        self.arrancar_servicio()

    # ==================================================================
    # Opciones
    # ==================================================================
    def cambiar_modo(self, modo: str) -> None:
        if modo == self.cfg.modo:
            return
        self.cfg.modo = modo
        self._actualizar_panel_voz()
        self._guardar_y_aplicar()
        if self.bandeja is not None:
            self.bandeja.poner_modo(modo)
        if modo == MODO_RUIDO_Y_VOCES and self.cfg.nivel_voz_dbfs is None:
            # Se ofrece calibrar (se puede responder "Ahora no").
            self.mostrar_ventana()
            self.abrir_calibracion()

    def elegir_modo(self, modo: str) -> None:
        """Elegir "Qué limpiar" desde afuera (bandeja): igual que tocar la opción."""
        boton = self.radio_voces if modo == MODO_RUIDO_Y_VOCES else self.radio_ruido
        if boton.isChecked():
            if self.bandeja is not None:
                self.bandeja.poner_modo(self.cfg.modo)
            return
        boton.setChecked(True)     # dispara cambiar_modo, como un clic

    def _actualizar_panel_voz(self) -> None:
        voces = self.cfg.modo == MODO_RUIDO_Y_VOCES
        calibrada = self.cfg.nivel_voz_dbfs is not None
        if calibrada:
            self.etiqueta_calibracion.setText("Tu voz está calibrada.")
            self.etiqueta_calibracion.setStyleSheet(f"color: {estilo.VERDE}; font-weight: 600;")
            self.boton_calibrar.setText("Volver a calibrar")
            self.boton_calibrar.setObjectName("")
        else:
            self.etiqueta_calibracion.setText(
                "Todavía no calibraste tu voz. Hasta que lo hagas, solo se "
                "saca el ruido.")
            self.etiqueta_calibracion.setStyleSheet(f"color: {estilo.AVISO_ALERTA[2]};")
            self.boton_calibrar.setText("Calibrar mi voz")
            self.boton_calibrar.setObjectName("principal")
        # Reaplicar el estilo porque cambió el nombre del botón.
        self.boton_calibrar.style().unpolish(self.boton_calibrar)
        self.boton_calibrar.style().polish(self.boton_calibrar)
        self.panel_sensibilidad.setVisible(calibrada)
        self._visible(self.panel_voz, voces)
        self.titulo_compuerta.setVisible(voces)
        self._visible(self.fila_compuerta, voces)
        self._ajustar_luego()

    def _sensibilidad_movida(self, valor: int) -> None:
        self.cfg.sensibilidad_db = SENS_MIN_DB + valor * SENS_PASO_DB
        self._temporizador_sens.start()   # espera a que se suelte para no mandar de más

    def _al_abrir_cambiado(self, valor: bool) -> None:
        self.cfg.activar_al_abrir = bool(valor)
        self._guardar()

    def _micro_elegido(self, indice: int) -> None:
        self.elegir_microfono(self.combo_micro.itemData(indice))

    def elegir_microfono(self, nombre: Optional[str]) -> None:
        """Cambia el micrófono (None = el de Windows). La usan la lista de la
        ventana y el menú de la bandeja: guarda, aplica y sincroniza los dos."""
        self.cfg.microfono = nombre or None
        self._firma_micros = None
        self._llenar_micros()
        self._bandeja_microfonos()
        self._guardar_y_aplicar()
        self._actualizar_situacion()

    # ------------------------------------------------------------------
    # Inicio con Windows
    # ------------------------------------------------------------------
    def _refrescar_inicio(self) -> None:
        """Muestra el estado REAL del inicio automático (lo que dice el registro)."""
        instalada = inicio_windows.esta_instalada()
        nota = None
        try:
            estado = inicio_windows.leer()
        except (OSError, RuntimeError) as exc:
            estado = inicio_windows.EstadoInicio()
            self.nota_inicio.setToolTip(repr(exc))
            nota = INICIO_ERROR
        self.check_inicio.blockSignals(True)
        self.check_inicio.setChecked(estado.activo)
        self.check_inicio.blockSignals(False)
        self.check_inicio.setEnabled(instalada and not self.demostracion)
        if self.demostracion:
            nota = INICIO_DEMO
        elif not instalada:
            nota = inicio_windows.NO_INSTALADA
        elif estado.desactivado_por_windows and nota is None:
            nota = INICIO_DESACTIVADO_WINDOWS
        self._poner_nota_inicio(nota)
        if self.cfg.iniciar_con_windows != estado.activo:
            self.cfg.iniciar_con_windows = estado.activo
            if not self.demostracion:
                self._guardar()

    def _poner_nota_inicio(self, nota: Optional[str]) -> None:
        if nota:
            self.nota_inicio.setText(nota)
        if self.nota_inicio.isHidden() == bool(nota):
            self.nota_inicio.setVisible(bool(nota))
            self._ajustar_luego()

    def _inicio_cambiado(self, valor: bool) -> None:
        if self.demostracion:
            return
        error = None
        try:
            if valor:
                inicio_windows.activar()
            else:
                inicio_windows.desactivar()
        except (inicio_windows.InicioNoDisponible, OSError, RuntimeError) as exc:
            error = exc
        self._refrescar_inicio()
        if error is not None:
            self.nota_inicio.setToolTip(repr(error))
            self._poner_nota_inicio(str(error) if isinstance(
                error, inicio_windows.InicioNoDisponible) else INICIO_ERROR)

    def _salida_elegida(self, indice: int) -> None:
        salida = self.combo_salida.itemData(indice)
        paso = self.tarjeta_llamada.paso_en_uso() if self.tarjeta_llamada is not None else None
        if salida and paso and contrato.buscar_nombre([salida], paso) is not None:
            # El parlante de paso de "Limpiar lo que escucho" no puede ser también esta salida.
            self._firma_salidas = None
            self._llenar_salidas()              # vuelve a mostrar la que estaba
            self.nota_salida.setText(NOTA_SALIDA_PASO.format(
                nombre=nombre_visible(salida)))
            self._visible(self.nota_salida, True)
            return
        self._visible(self.nota_salida, False)
        self.cambiar_salida(salida)

    def cambiar_salida(self, salida: Optional[str]) -> None:
        """Cambia la salida (None = Automático) y reacomoda todo."""
        self.cfg.salida = salida
        self._firma_salidas = None
        self._llenar_salidas()
        self._guardar_y_aplicar()
        self._reacomodar()

    # ------------------------------------------------------------------
    # Modo prueba
    # ------------------------------------------------------------------
    def abrir_probar(self) -> DialogoProbar:
        if self.dialogo_probar is not None:
            self.dialogo_probar.raise_()
            return self.dialogo_probar
        if self.dialogo_ayuda is not None and self.dialogo_ayuda.isVisible():
            self.dialogo_ayuda.close()
        excluir = self.tarjeta_llamada.paso_en_uso() if self.tarjeta_llamada is not None else None
        self.dialogo_probar = DialogoProbar(self.dispositivos, self, excluir=excluir)
        self.dialogo_probar.accepted.connect(self._probar_aceptado)
        self.dialogo_probar.finished.connect(self._probar_cerrado)
        self.dialogo_probar.open()
        return self.dialogo_probar

    def _probar_aceptado(self) -> None:
        if self.dialogo_probar is not None and self.dialogo_probar.salida_elegida:
            # Guarda la salida; el interruptor queda habilitado pero no se enciende solo.
            self.cambiar_salida(self.dialogo_probar.salida_elegida)

    def _probar_cerrado(self, _r: int) -> None:
        if self.dialogo_probar is not None:
            self.dialogo_probar.deleteLater()
        self.dialogo_probar = None
        self._vigilar_microfono_elegido()     # si se esperaba a que termine

    def dejar_de_escucharme(self) -> None:
        """Sale del modo prueba: la salida vuelve a "Automático"."""
        self.cambiar_salida(None)

    # ------------------------------------------------------------------
    # Ponerle «Lepton Supress» al micrófono virtual
    # ------------------------------------------------------------------
    def _nombre_virtual_actual(self) -> str:
        return nombre_microfono_virtual(self.dispositivos)

    def _intentar_renombrar_en_silencio(self) -> None:
        """Una sola vez por instalación: el ayudante SIN administrador y sin
        ventana, en segundo plano. Si sale bien no se muestra nada."""
        d = self.dispositivos
        if self.demostracion or d is None or not d.hay_cable_virtual                 or self.renombrador.ocupado:
            return
        if getattr(d, "nombre_microfono_virtual", None) != renombrar.NOMBRE_DE_FABRICA:
            return
        ruta = renombrar.ruta_ayudante()
        if ruta is None or self._leer_ventana_json().get("renombrar_intentado") == ruta:
            return
        self._guardar_ventana_json(renombrar_intentado=ruta)
        self.renombrador.lanzar(elevado=False)

    def ofrecer_renombrar(self) -> bool:
        """¿Corresponde mostrar el cartel? Solo si el intento sin administrador
        dijo "acceso denegado", y además: instalada, con cable virtual que
        todavía no se llama «Lepton Supress», con el ayudante presente, no en
        la demostración y sin un "Ahora no" anterior."""
        d = self.dispositivos
        if self.demostracion or d is None or not d.hay_cable_virtual:
            return False
        if getattr(d, "nombre_microfono_virtual", None) == renombrar.NOMBRE_DESEADO:
            return False
        datos = self._leer_ventana_json()
        if datos.get("renombrar_ahora_no") or not datos.get("renombrar_necesita_permiso"):
            return False
        return renombrar.ruta_ayudante() is not None

    def _revisar_renombrar(self) -> None:
        if self._renombrar_listo or self.renombrador.ocupado:
            return          # se está mostrando el resultado o esperando el permiso
        if self.ofrecer_renombrar():
            titulo = RENOMBRAR_TITULO.format(actual=self._nombre_virtual_actual())
            if self.aviso_renombrar.isHidden() or self.aviso_renombrar.titulo.text() != titulo:
                self.aviso_renombrar.mostrar(titulo, RENOMBRAR_TEXTO, RENOMBRAR_BOTON,
                                             RENOMBRAR_AHORA_NO)
                self._ajustar_luego()
        elif not self.aviso_renombrar.isHidden():
            self.aviso_renombrar.ocultar()
            self._ajustar_luego()

    def _renombrar_tocado(self) -> None:
        if self._renombrar_listo:          # botón "Entendido"
            self._renombrar_listo = False
            self.aviso_renombrar.ocultar()
            self._ajustar_luego()
            self._revisar_renombrar()
            return
        if not self.renombrador.lanzar(elevado=True):     # solo con este clic se pide permiso
            return
        self.aviso_renombrar.texto.setText(RENOMBRAR_ESPERANDO)
        self.aviso_renombrar.boton.setEnabled(False)
        self.aviso_renombrar.boton_secundario.setEnabled(False)

    def _renombrar_ahora_no(self) -> None:
        self._guardar_ventana_json(renombrar_ahora_no=True)
        self.aviso_renombrar.ocultar()
        self._ajustar_luego()

    def _renombrado(self, resultado: str, elevado: bool) -> None:
        if self._saliendo:
            return
        if not elevado:
            # Intento silencioso: se anota el resultado y no se molesta salvo
            # que haga falta el permiso de administrador.
            self._guardar_ventana_json(renombrar_resultado=resultado)
            if resultado == renombrar.LISTO:
                self.actualizar_dispositivos()
            elif resultado == renombrar.DENEGADO:
                self._guardar_ventana_json(renombrar_necesita_permiso=True)
                self._revisar_renombrar()
            return
        self.aviso_renombrar.boton.setEnabled(True)
        self.aviso_renombrar.boton_secundario.setEnabled(True)
        if resultado == renombrar.LISTO:
            self._renombrar_listo = True
            self.aviso_renombrar.mostrar(RENOMBRAR_LISTO_TITULO, RENOMBRAR_LISTO_TEXTO,
                                         RENOMBRAR_LISTO_BOTON)
            self.actualizar_dispositivos()     # para que aparezca el nombre nuevo
        else:
            texto = {renombrar.CANCELADO: RENOMBRAR_CANCELADO,
                     renombrar.NO_EXISTE: RENOMBRAR_NO_EXISTE}.get(
                resultado, RENOMBRAR_FALLO.format(actual=self._nombre_virtual_actual()))
            self.aviso_renombrar.mostrar(
                RENOMBRAR_TITULO.format(actual=self._nombre_virtual_actual()), texto,
                RENOMBRAR_BOTON, RENOMBRAR_AHORA_NO)
        self._ajustar_luego()

    def _motor_elegido(self, indice: int) -> None:
        self.cfg.motor = self.combo_motor.itemData(indice)
        self._guardar_y_aplicar()

    def mostrar_avanzadas(self, si: bool) -> None:
        if self.boton_avanzadas.isChecked() != si:
            self.boton_avanzadas.setChecked(si)   # vuelve a entrar por la señal
            return
        self.boton_avanzadas.setArrowType(Qt.DownArrow if si else Qt.RightArrow)
        self._visible(self.avanzadas, si)

    def _guardar(self) -> bool:
        try:
            contrato.guardar_config(self.cfg, self.ruta_config)
            return True
        except OSError as exc:
            self.aviso_servicio.mostrar(
                "No se pudo guardar la configuración",
                "Los cambios valen mientras Lepton Supress siga abierto.")
            self.aviso_servicio.setToolTip(repr(exc))
            self._ajustar_luego()
            return False

    def _guardar_y_aplicar(self) -> None:
        self._guardar()
        if self.andando:
            # Hasta que llegue una foto posterior, no se sabe qué micrófono usa.
            self._minimo_revision = self.puente.aplicar(self.cfg_servicio())

    # ==================================================================
    # Calibración
    # ==================================================================
    def abrir_calibracion(self) -> AsistenteCalibracion:
        if self.asistente is not None:
            self.asistente.raise_()
            self.asistente.activateWindow()
            return self.asistente
        self.asistente = AsistenteCalibracion(self.puente, replace(self.cfg), self,
                                              segundos=self.segundos_calibracion)
        self.asistente.calibrado.connect(self._al_calibrado)
        self.asistente.finished.connect(self._asistente_cerrado)
        self.asistente.open()
        # Mientras dure la calibración no se puede pedir otra.
        self.boton_calibrar.setEnabled(False)
        return self.asistente

    def _asistente_cerrado(self, _r: int) -> None:
        if self.asistente is not None:
            self.asistente.deleteLater()
        self.asistente = None
        self.boton_calibrar.setEnabled(True)
        self._vigilar_microfono_elegido()     # si se esperaba a que termine

    def _al_calibrado(self, nivel: float) -> None:
        self.cfg.nivel_voz_dbfs = float(nivel)
        self._actualizar_panel_voz()
        self._guardar_y_aplicar()

    def actualizar_dispositivos(self) -> None:
        """Pide de nuevo la lista de micrófonos y salidas (no bloquea)."""
        self.puente.pedir_dispositivos()

    # ==================================================================
    # Ayuda
    # ==================================================================
    def abrir_ayuda(self) -> DialogoAyuda:
        falta = self.dispositivos is not None and not self.dispositivos.hay_cable_virtual
        if self.dialogo_ayuda is None:
            self.dialogo_ayuda = DialogoAyuda(self, falta_cable=falta,
                                              buscar=self.actualizador is not None)
            self.dialogo_ayuda.panel.probar_escuchandome.connect(self.abrir_probar)
            self.dialogo_ayuda.buscar_actualizaciones.connect(self.buscar_actualizaciones)
        self.dialogo_ayuda.panel.poner_microfono_virtual(
            getattr(self.dispositivos, "nombre_microfono_virtual", None))
        self.dialogo_ayuda.panel.poner_falta_cable(falta, self.modo_prueba)
        self.dialogo_ayuda.show()
        self.dialogo_ayuda.raise_()
        self.dialogo_ayuda.activateWindow()
        return self.dialogo_ayuda

    # ==================================================================
    # Lo que llega del servicio
    # ==================================================================
    def _al_estado(self, e: Estado, numero: int = 0) -> None:
        if self._saliendo or numero < self._minimo_estado:
            return     # foto vieja, anterior al último pedido
        self.estado = e
        self._numero_estado = numero
        if self.andando and e.error and not e.activo and not e.cargando:
            self.andando = False      # el servicio se detuvo solo
            if self.arranque_bandeja and self._en_espera_inicio():
                self._programar_reintento("servicio")    # recién prendida la PC: en silencio
            else:
                self._dejar_de_buscar()
        elif e.activo and self._reintento_de == "servicio":
            self._dejar_de_buscar()
        self._actualizar_situacion()
        self._vigilar_microfono_elegido()
        activo = e.activo and self.andando
        # Los medidores se mueven siempre que pasa audio (también apagado).
        if activo:
            self.medidor_entrada.poner_db(e.nivel_entrada_db)
            self.medidor_salida.poner_db(e.nivel_salida_db)
        else:
            self.medidor_entrada.vaciar()
            self.medidor_salida.vaciar()
        compuerta = e.compuerta_abierta if (activo and self.encendido) else None
        if compuerta is None:
            self.punto_compuerta.poner_color(estilo.PUNTO_EN_ESPERA)
            self.etiqueta_compuerta.setText("En espera")
            self.etiqueta_compuerta.setStyleSheet(f"color: {estilo.TEXTO_SUAVE};")
        elif compuerta:
            self.punto_compuerta.poner_color(estilo.VERDE)
            self.etiqueta_compuerta.setText("Abierto: pasa tu voz")
            self.etiqueta_compuerta.setStyleSheet(f"color: {estilo.VERDE}; font-weight: 600;")
        else:
            self.punto_compuerta.poner_color(estilo.GRIS)
            self.etiqueta_compuerta.setText("Cerrado: se silencia el fondo")
            self.etiqueta_compuerta.setStyleSheet(f"color: {estilo.TEXTO};")
        if activo:
            self.etiqueta_tecnica.setText(
                f"Datos técnicos: {_numero(e.ms_por_cuadro)} ms de proceso por "
                f"cuadro · {e.cuadros_perdidos} cuadros perdidos · "
                f"{_numero(e.latencia_ms, 0)} ms de retraso total")
        else:
            self.etiqueta_tecnica.setText("Datos técnicos: disponibles mientras limpia.")

    def _al_dispositivos(self, d: Dispositivos) -> None:
        if self._saliendo:
            return
        self.dispositivos = d
        self._llenar_micros()
        self._llenar_salidas()
        self._bandeja_microfonos()
        self._reacomodar()
        self._intentar_volver()

    # ------------------------------------------------------------------
    # Volver solo al micrófono elegido
    # ------------------------------------------------------------------
    def _elegido_a_buscar(self) -> Optional[str]:
        """El micrófono elegido a mano, o None si es "Automático" (o si por una
        configuración vieja es el micrófono virtual, que nunca se usa)."""
        nombre = self.cfg.microfono
        if not nombre or es_cable(Dispositivo(nombre, nombre)):
            return None
        return nombre

    def _elegido_en_lista(self) -> bool:
        """¿La última lista de dispositivos muestra el micrófono elegido?"""
        nombre = self._elegido_a_buscar()
        return nombre is not None and contrato.buscar_nombre(
            [m.nombre for m in self._microfonos_reales()], nombre) is not None

    def usando_otro_microfono(self) -> bool:
        """¿El servicio anda con otro micrófono porque el elegido no estaba
        conectado al abrirlo? (Según una foto de estado posterior al último pedido.)"""
        elegido = self._elegido_a_buscar()
        e = self.estado
        if (elegido is None or not self.andando or e is None or not e.activo
                or not e.microfono or self._numero_estado < self._minimo_revision):
            return False
        return contrato.buscar_nombre([e.microfono], elegido) is None

    def _volver_en_espera(self) -> bool:
        """Durante una calibración o la prueba "escucharme" no se cambia de micrófono."""
        return (self.asistente is not None or self.dialogo_probar is not None
                or self.modo_prueba)

    def _vigilar_microfono_elegido(self) -> None:
        """Prende o apaga la revisión periódica de la lista (y el globo del arranque)."""
        if self._saliendo or self._numero_estado < self._minimo_revision:
            return      # todavía no se sabe qué micrófono quedó en uso
        otro = self.usando_otro_microfono()
        if self._globo_otro_pendiente and self.estado is not None and self.estado.activo:
            self._globo_otro_pendiente = False
            if otro:
                self._globo(GLOBO_OTRO_MICROFONO_TITULO, GLOBO_OTRO_MICROFONO.format(
                    elegido=nombre_visible(self.cfg.microfono),
                    en_uso=self.microfono_en_uso() or nombre_visible(self.estado.microfono)),
                    problema=False)
        if otro and not self._volver_en_espera():
            if not self._temporizador_volver.isActive():
                self._temporizador_volver.start()
        else:
            self._temporizador_volver.stop()
        if not otro:
            self._volver_firma = None
            self._volver_intentos = 0

    def _intentar_volver(self) -> None:
        """Con una lista nueva: si el elegido apareció, se le pide al servicio pasarse a él."""
        if (self._saliendo or not self.usando_otro_microfono() or self._volver_en_espera()
                or not self._elegido_en_lista()):
            return
        firma = tuple(sorted(m.nombre for m in self._microfonos_reales()))
        if firma != self._volver_firma:
            self._volver_firma, self._volver_intentos = firma, 0
        if self._volver_intentos >= INTENTOS_VOLVER:
            return
        self._volver_intentos += 1
        self._minimo_revision = self.puente.reabrir(self.cfg_servicio())

    # ------------------------------------------------------------------
    # Arranque con Windows: espera silenciosa
    # ------------------------------------------------------------------
    def _en_espera_inicio(self) -> bool:
        return self._reloj() < self._espera_hasta

    def _microfonos_reales(self) -> list:
        if self.dispositivos is None:
            return []
        return [m for m in self.dispositivos.microfonos if not es_cable(m)]

    def _programar_reintento(self, que: str) -> None:
        self.buscando = True
        self._reintento_de = que
        restante = self._espera_hasta - self._reloj()
        segundos = max(0.05, min(self._pausa_reintento, restante + 0.05))
        self._temporizador_reintento.start(int(segundos * 1000))

    def _dejar_de_buscar(self) -> None:
        self.buscando = False
        self._reintento_de = None
        self._temporizador_reintento.stop()

    def _reintentar_en_silencio(self) -> None:
        if self._saliendo:
            return
        if self._reintento_de == "dispositivos":
            self.actualizar_dispositivos()     # al llegar la lista se vuelve a evaluar
        elif self._reintento_de == "servicio":
            self.arrancar_servicio()

    def _globo(self, titulo: str, texto: str, problema: bool = True) -> None:
        """Globo de la bandeja, solo si la ventana no está a la vista (una vez por texto)."""
        if self.bandeja is None or self.isVisible() or texto == self._ultimo_globo:
            return
        self._ultimo_globo = texto
        self.bandeja.mensaje(titulo, texto, problema=problema)

    def _reacomodar(self) -> None:
        """Ajusta paneles, interruptor y servicio según dispositivos y salida."""
        d = self.dispositivos
        if d is None:
            return
        if self.arranque_bandeja and not self._ya_arranco:
            hay_sonido = bool(self.puede_funcionar) and bool(self._microfonos_reales())
            # También se espera al micrófono elegido (si no es "Automático"):
            # auriculares USB o Bluetooth aparecen unos segundos más tarde.
            falta_elegido = self._elegido_a_buscar() is not None and not self._elegido_en_lista()
            listos = hay_sonido and not falta_elegido
            if not listos and self._en_espera_inicio():
                self._programar_reintento("dispositivos")
                self._actualizar_situacion()
                return
            if self._reintento_de == "dispositivos":
                self._dejar_de_buscar()
            if not hay_sonido and not self._globo_inicio_mostrado:
                self._globo_inicio_mostrado = True
                self._globo(GLOBO_PROBLEMA, GLOBO_SIN_CABLE if not self.puede_funcionar
                            else GLOBO_SIN_MICROFONO)
            elif falta_elegido:
                # Se arranca con otro; el globo sale cuando el servicio diga cuál usa.
                self._globo_otro_pendiente = True
        falta = not d.hay_cable_virtual
        prueba = self.modo_prueba
        nombre_virtual = getattr(d, "nombre_microfono_virtual", None)
        self._visible(self.panel_conexion, falta)
        self.panel_conexion.poner_microfono_virtual(nombre_virtual)
        self.panel_conexion.poner_falta_cable(falta, prueba)
        if self.dialogo_ayuda is not None:
            self.dialogo_ayuda.panel.poner_microfono_virtual(nombre_virtual)
            self.dialogo_ayuda.panel.poner_falta_cable(falta, prueba)
        self._visible(self.fila_probar, not prueba)
        virtual = self.nombre_virtual_textos()
        self.ayuda_microfono.setText(AYUDA_MICROFONO.format(virtual=virtual))
        if prueba:
            salida = self.salida_de_prueba()
            texto = PRUEBA_TEXTO.format(salida=salida.nombre_corto or salida.nombre,
                                        virtual=virtual)
            self.aviso_prueba.mostrar(PRUEBA_TITULO, f"{texto}\n{PRUEBA_ESCUCHANDOTE}",
                                      PRUEBA_BOTON)
            self._ajustar_luego()
        elif not self.aviso_prueba.isHidden():
            self.aviso_prueba.ocultar()
            self._ajustar_luego()
        self.titulo_salida.setText("Lo que escuchás" if prueba else "Lo que se envía a la llamada")
        self._intentar_renombrar_en_silencio()
        self._revisar_renombrar()
        puede = bool(self.puede_funcionar)
        # Sin micrófono virtual ni salida de prueba, el interruptor no arranca nada.
        self.interruptor.setEnabled(puede)
        if not puede:
            if self.andando:          # por ejemplo, dejó de escucharse sin cable
                self.andando = False
                self._pedido(self.puente.detener())
            if self.encendido:
                self.encendido = False
                self.interruptor.setChecked(False)
        elif not self._ya_arranco or (falta and not self.andando and self._por_prueba_pendiente()):
            self.arrancar_servicio()
        self._actualizar_situacion()

    def _por_prueba_pendiente(self) -> bool:
        """Arranca al entrar a modo prueba sin cable (salvo que haya un error a la vista)."""
        return self.estado is None or not self.estado.error

    def _al_fallo(self, mensaje: str, detalle: str) -> None:
        if self._saliendo:
            return
        self.ultimo_fallo = detalle
        self.aviso_servicio.mostrar("Problema con el servicio de audio", mensaje)
        self.aviso_servicio.setToolTip(detalle)
        self._ajustar_luego()

    # ------------------------------------------------------------------
    def _actualizar_situacion(self) -> None:
        sit = "buscando" if self.buscando else calcular_situacion(
            self.encendido, self.andando, self.estado)
        texto, color, explicacion = SITUACIONES[sit]
        if self.modo_prueba and sit in SITUACIONES_PRUEBA:
            texto, color, explicacion = SITUACIONES_PRUEBA[sit]
        elif sit == "apagado" and self.hay_cable is False:
            explicacion = EXPLICACION_SIN_CABLE
        elif sit == "limpiando" and not self.modo_prueba:
            explicacion = explicacion_limpiando(self.dispositivos)
        self.situacion = sit
        self.etiqueta_estado.setText(texto)
        self.etiqueta_estado.setStyleSheet(f"color: {color};")
        self.punto_estado.poner_color(color)
        self.explicacion.setText(explicacion)

        e = None if self.buscando else self.estado     # buscando: el error todavía no se muestra
        if e is not None and e.error and sit == "error":
            self._globo(GLOBO_PROBLEMA, e.error)
        if e is not None and e.error:
            if self.aviso_error.isHidden() or self.aviso_error.texto.text() != e.error:
                self.aviso_error.mostrar("Hay un problema", e.error,
                                         None if self.andando else "Reintentar")
                self._ajustar_luego()
        elif not self.aviso_error.isHidden():
            self.aviso_error.ocultar()
            self._ajustar_luego()

        aviso = e.aviso if (e is not None and self.andando) else None
        if aviso:
            if self.aviso_info.isHidden() or self.aviso_info.texto.text() != aviso:
                self.aviso_info.mostrar("Para tener en cuenta", aviso)
                self._ajustar_luego()
        elif not self.aviso_info.isHidden():
            self.aviso_info.ocultar()
            self._ajustar_luego()

        sin_limpiar = sit == "sin_limpiar"
        if sin_limpiar and self.aviso_sin_limpiar.isHidden():
            self.aviso_sin_limpiar.mostrar("Tu voz está saliendo sin limpiar",
                                           TEXTO_SIN_LIMPIAR, "Volver a encender")
            self._ajustar_luego()
        elif not sin_limpiar and not self.aviso_sin_limpiar.isHidden():
            self.aviso_sin_limpiar.ocultar()
            self._ajustar_luego()

        if self.bandeja is not None:
            sit_bandeja, texto_bandeja = sit, TEXTO_BANDEJA.get(sit, texto)
            if self.modo_prueba and sit not in ("error", "buscando"):
                # La voz no va a las llamadas: el ícono no puede quedar "limpiando" en verde.
                sit_bandeja, texto_bandeja = "prueba", TEXTO_BANDEJA_PRUEBA
            self.bandeja.poner_situacion(sit_bandeja, self.encendido, texto_bandeja,
                                         self.microfono_en_uso(),
                                         puede_encender=bool(self.puede_funcionar))

    def microfono_en_uso(self) -> Optional[str]:
        """Nombre corto del micrófono que se usa (o se va a usar), para la bandeja."""
        nombre = None
        if self.estado is not None and self.estado.activo and self.estado.microfono:
            nombre = self.estado.microfono
        elif self.cfg.microfono:
            nombre = self.cfg.microfono
        lista = self._microfonos_reales()
        if nombre is None:
            pred = next((m for m in lista if m.predeterminado), None)
            return (pred.nombre_corto or pred.nombre) if pred else None
        encontrado = contrato.buscar_nombre([m.nombre for m in lista], nombre)   # misma regla que el servicio
        for m in lista:
            if m.nombre == encontrado:
                return m.nombre_corto or m.nombre
        return nombre

    def _bandeja_microfonos(self) -> None:
        if self.bandeja is not None:
            self.bandeja.poner_microfonos(self._microfonos_reales(), self.cfg.microfono,
                                          TIP_TERCEROS)

    # ------------------------------------------------------------------
    def _llenar_combo(self, combo: QComboBox, lista, elegido: Optional[str],
                      texto_auto: str, texto_de=None) -> None:
        """`texto_de(disp)`: texto especial para mostrar (o None = el de siempre)."""
        combo.blockSignals(True)
        combo.clear()
        combo.addItem(texto_auto, None)
        nombres = set()
        for disp in lista:
            texto = (texto_de(disp) if texto_de is not None else None) \
                or disp.nombre_corto or disp.nombre
            if disp.virtual_de_terceros:
                texto += " (no recomendado)"
            combo.addItem(texto, disp.nombre)
            i = combo.count() - 1
            tip = disp.nombre
            if disp.virtual_de_terceros:
                tip = f"{disp.nombre}\n{TIP_TERCEROS}"
                combo.setItemData(i, QBrush(QColor(estilo.TEXTO_SUAVE)), Qt.ForegroundRole)
            combo.setItemData(i, tip, Qt.ToolTipRole)
            nombres.add(disp.nombre)
        # El elegido se busca con la misma regla que el servicio (contrato.buscar_nombre):
        # si Windows le cambió el número al USB ("3- Jabra" -> "4- Jabra"), se marca el que
        # se encontró. La elección guardada no se cambia (solo si la persona elige otro).
        encontrado = contrato.buscar_nombre(list(nombres), elegido) if elegido else None
        if elegido and encontrado is None:
            combo.addItem(f"{elegido} (no conectado)", elegido)
            encontrado = elegido
        indice = combo.findData(encontrado) if encontrado else 0
        combo.setCurrentIndex(max(0, indice))
        combo.blockSignals(False)

    def _llenar_micros(self) -> None:
        # El micrófono virtual ("CABLE Output") no se ofrece: grabaría lo que manda la app.
        lista = self._microfonos_reales()
        firma = (tuple((d.nombre, d.nombre_corto, d.virtual_de_terceros) for d in lista),
                 self.cfg.microfono)
        if firma == self._firma_micros:
            return
        self._firma_micros = firma
        self._llenar_combo(self.combo_micro, lista, self.cfg.microfono,
                           "Automático (el que usa Windows)")

    def _llenar_salidas(self) -> None:
        # Los aparatos virtuales de otros programas (Krisp, NVIDIA Broadcast...) no se
        # ofrecen (desde la 1.2.1): para escucharse no sirven y la llamada no recibiría la voz.
        lista = [d for d in (self.dispositivos.salidas if self.dispositivos else [])
                 if not d.virtual_de_terceros]
        virtual = self.nombre_virtual_textos()
        firma = (tuple((d.nombre, d.nombre_corto, d.cable_virtual) for d in lista),
                 self.cfg.salida, virtual)
        if firma == self._firma_salidas:
            return
        self._firma_salidas = firma
        # El cable: con el nombre que se ve en Meet o Zoiper. "CABLE Input" es la entrada
        # principal (la que usa "Automático"); otra (por ejemplo "CABLE In 16ch") se aclara.
        principal = next((d for d in lista if d.cable_virtual
                          and re.search(r"\bCABLE Input\b", d.nombre, re.IGNORECASE)), None)
        if principal is None:
            principal = next((d for d in lista if d.cable_virtual), None)

        def texto_de(d):
            if not d.cable_virtual:
                return None
            if d is principal:
                return SALIDA_CABLE.format(nombre=virtual)
            return SALIDA_CABLE_OTRA.format(corto=d.nombre_corto or d.nombre)

        self._llenar_combo(self.combo_salida, lista, self.cfg.salida,
                           "Automático (el micrófono virtual)", texto_de)

    # ==================================================================
    # Ventana, bandeja y salida
    # ==================================================================
    def mostrar_ventana(self) -> None:
        if self._saliendo:
            return
        self._refrescar_inicio()     # por si lo cambiaron desde el Administrador de tareas
        self.showNormal()
        self.raise_()
        self.activateWindow()

    def _ruta_ventana_json(self) -> str:
        base = os.path.dirname(self.ruta_config) if self.ruta_config else contrato.carpeta_datos()
        return os.path.join(base, "ventana.json")

    def _leer_ventana_json(self) -> dict:
        try:
            with open(self._ruta_ventana_json(), encoding="utf-8") as f:
                datos = json.load(f)
            return datos if isinstance(datos, dict) else {}
        except (OSError, ValueError):
            return {}

    def _guardar_ventana_json(self, **cambios) -> None:
        """Agrega datos a ventana.json sin perder los que ya tenía (escritura de una vez)."""
        datos = self._leer_ventana_json()
        datos.update(cambios)
        ruta = self._ruta_ventana_json()
        try:
            with open(ruta + ".tmp", "w", encoding="utf-8") as f:
                json.dump(datos, f)
            os.replace(ruta + ".tmp", ruta)
        except OSError:
            pass

    def _ya_se_aviso_bandeja(self) -> bool:
        return bool(self._leer_ventana_json().get("aviso_bandeja_mostrado"))

    def _marcar_aviso_bandeja(self) -> None:
        self._guardar_ventana_json(aviso_bandeja_mostrado=True)

    # ==================================================================
    # Actualizaciones
    # ==================================================================
    def _ahora(self) -> float:
        return float(self._reloj_actualizaciones())

    def _habilitar_revision(self) -> None:
        """Pasó la demora inicial: desde ahora se revisa (y cada hora se mira si toca)."""
        if self._saliendo:
            return
        self._revision_habilitada = True
        self._tic_actualizaciones.start()
        self._tic_revision()

    def _tic_revision(self) -> None:
        if self._saliendo or self.actualizador is None:
            return
        if (self.cfg.avisar_actualizaciones and self._revision_habilitada
                and self._ahora() >= self._proxima_revision and not self.revisor.ocupado):
            self.revisor.revisar(self.actualizador, manual=False)
        self._poner_avisos_actualizacion()

    def buscar_actualizaciones(self) -> None:
        """Botón "Buscar actualizaciones" de la Ayuda: contesta siempre."""
        if self._saliendo or self.actualizador is None:
            return
        if self.dialogo_ayuda is not None:
            self.dialogo_ayuda.poner_busqueda(actualizar.BUSCANDO, buscando=True)
        self.revisor.revisar(self.actualizador, manual=True)

    def _revision_terminada(self, resultado) -> None:
        manual = self.revisor.tomar_manual()
        if self._saliendo:
            return
        ahora = self._ahora()
        if resultado.estado == actualizaciones.ERROR:
            # Automática: silencio total, se reintenta en una hora.
            self._proxima_revision = ahora + REINTENTO_REVISION
            if manual and self.dialogo_ayuda is not None:
                self.dialogo_ayuda.poner_busqueda(actualizar.NO_PUDE)
            return
        self._proxima_revision = ahora + INTERVALO_REVISION
        self.disponible = resultado.nueva if resultado.estado == actualizaciones.NUEVA else None
        self._poner_avisos_actualizacion()
        if manual:
            if self.disponible is not None:
                if self.dialogo_ayuda is not None:
                    self.dialogo_ayuda.poner_busqueda(
                        actualizar.HAY_NUEVA.format(version=self.disponible.version))
                self.abrir_actualizacion()     # el manual la ofrece siempre
            elif self.dialogo_ayuda is not None:
                self.dialogo_ayuda.poner_busqueda(
                    actualizar.YA_ESTA.format(version=self.actualizador.instalada))

    def _poner_avisos_actualizacion(self) -> None:
        """Cartel en la ventana, ítem de la bandeja y globo, según las reglas de
        actualizaciones.mostrar_* (casilla, "Más tarde" y "No avisarme de esta versión")."""
        nueva = self.disponible
        estado = self._leer_ventana_json() if nueva is not None else {}
        activado = bool(self.cfg.avisar_actualizaciones)
        ahora = self._ahora()
        version = nueva.version if nueva is not None else ""
        cartel = nueva is not None and actualizaciones.mostrar_cartel(estado, version, activado, ahora)
        if cartel:
            titulo = actualizar.CARTEL_TITULO.format(version=version)
            if self.aviso_actualizacion.isHidden() or self.aviso_actualizacion.titulo.text() != titulo:
                self.aviso_actualizacion.mostrar(titulo, actualizar.CARTEL_TEXTO, actualizar.CARTEL_BOTON)
                self._ajustar_luego()
        elif not self.aviso_actualizacion.isHidden():
            self.aviso_actualizacion.ocultar()
            self._ajustar_luego()
        if self.bandeja is None:
            return
        en_bandeja = nueva is not None and actualizaciones.mostrar_en_bandeja(estado, version, activado)
        self.bandeja.poner_nueva_version(actualizar.BANDEJA_ITEM.format(version=version)
                                         if en_bandeja else None)
        # Globo: solo con la ventana escondida (si está a la vista, ya se ve el cartel).
        if (nueva is not None and not self.isVisible()
                and actualizaciones.mostrar_globo(estado, version, activado, ahora)):
            self._guardar_ventana_json(**{actualizaciones.CLAVE_GLOBO: {"version": version, "cuando": ahora}})
            self.bandeja.mensaje_actualizacion(actualizar.GLOBO_TITULO,
                                               actualizar.GLOBO_TEXTO.format(version=version))

    def abrir_actualizacion(self) -> Optional[actualizar.DialogoActualizacion]:
        """Abre el diálogo "Hay una versión nueva" (desde el cartel, la bandeja,
        el globo o "Buscar actualizaciones")."""
        if self._saliendo or self.disponible is None or self.actualizador is None:
            return None
        self.mostrar_ventana()
        if self.dialogo_actualizacion is not None:
            self.dialogo_actualizacion.raise_()
            self.dialogo_actualizacion.activateWindow()
            return self.dialogo_actualizacion
        d = actualizar.DialogoActualizacion(self.disponible, self.actualizador,
                                            self.actualizador.puede_actualizar(), self)
        d.mas_tarde.connect(self._actualizacion_mas_tarde)
        d.no_avisar.connect(self._actualizacion_no_avisar)
        d.finished.connect(self._actualizacion_cerrada)
        self.dialogo_actualizacion = d
        d.open()
        return d

    def _actualizacion_mas_tarde(self) -> None:
        if self.disponible is not None:
            self._guardar_ventana_json(**{actualizaciones.CLAVE_MAS_TARDE: {
                "version": self.disponible.version,
                "hasta": self._ahora() + actualizaciones.UN_DIA_S}})
        self._poner_avisos_actualizacion()

    def _actualizacion_no_avisar(self) -> None:
        if self.disponible is not None:
            self._guardar_ventana_json(**{actualizaciones.CLAVE_OMITIDA: self.disponible.version})
        self._poner_avisos_actualizacion()

    def _actualizacion_cerrada(self, _r: int) -> None:
        if self.dialogo_actualizacion is not None:
            self.dialogo_actualizacion.deleteLater()
        self.dialogo_actualizacion = None

    def _avisar_actualizaciones_cambiado(self, valor: bool) -> None:
        self.cfg.avisar_actualizaciones = bool(valor)
        self._guardar()
        if valor:
            self._tic_revision()          # si ya pasó la demora inicial, revisa ahora
        else:
            self._poner_avisos_actualizacion()

    def closeEvent(self, evento) -> None:
        if self._saliendo or self.bandeja is None:
            evento.accept()
            if not self._saliendo:
                self.salir()
            return
        # Cerrar la ventana la deja en la bandeja.
        evento.ignore()
        self.hide()
        if not self._ya_se_aviso_bandeja():
            self.bandeja.mensaje(AVISO_BANDEJA_TITULO, AVISO_BANDEJA_TEXTO)
            self._marcar_aviso_bandeja()

    # ------------------------------------------------------------------
    # Limpiar lo que escucho
    # ------------------------------------------------------------------
    def alternar_llamada(self) -> None:
        """Ítem "Limpiar lo que escucho" de la bandeja: igual que tocar su interruptor."""
        if self.tarjeta_llamada is not None and not self._saliendo:
            self.tarjeta_llamada.alternar()
            self._bandeja_llamada()

    def _bandeja_llamada(self) -> None:
        if self.bandeja is not None:
            t = self.tarjeta_llamada
            self.bandeja.poner_llamada(t is not None and t.prendida, visible=t is not None,
                                       texto=t.texto_bandeja() if t is not None else None)

    def limpiando_hacia_el_virtual(self) -> bool:
        """¿Se está limpiando el micrófono y mandándolo al micrófono virtual? (Si se sale,
        en las llamadas dejan de escuchar a la persona.)"""
        return (self.encendido and self.andando and bool(self.hay_cable)
                and not self.modo_prueba)

    def texto_salir(self) -> Optional[str]:
        """Aviso de "Salir" (None = no hace falta avisar): micrófono, llamada o las dos cosas."""
        partes = []
        if self.limpiando_hacia_el_virtual():
            partes.append(SALIR_MICROFONO.format(virtual=self.nombre_virtual_textos()))
        t = self.tarjeta_llamada
        if t is not None and t.necesita_aviso_salir():
            partes.append(t.texto_salir())
        return "\n\n".join(partes) or None

    def pedir_salir_usuario(self) -> None:
        """"Salir" del menú de la bandeja. Si se está limpiando el micrófono hacia el
        micrófono virtual o "Limpiar lo que escucho" está prendido, primero avisa (un solo
        aviso con las dos cosas) y deja cancelar. Cerrar con la X o el cierre desde afuera
        (instalador, --salir) no preguntan."""
        if self._saliendo:
            return
        texto = self.texto_salir()
        if texto is None:
            self.salir()
            return
        if self.dialogo_salir is not None:
            self.dialogo_salir.raise_()
            self.dialogo_salir.activateWindow()
            return
        from lepton_supress.ui.llamada import SALIR_NO, SALIR_SI, SALIR_TITULO
        caja = QMessageBox(QMessageBox.Warning, SALIR_TITULO, texto,
                           QMessageBox.NoButton, self if self.isVisible() else None)
        caja.setWindowTitle(SALIR_TITULO)
        caja.setWindowIcon(crear_icono("normal"))
        si = caja.addButton(SALIR_SI, QMessageBox.AcceptRole)
        no = caja.addButton(SALIR_NO, QMessageBox.RejectRole)
        caja.setDefaultButton(no)
        caja.setEscapeButton(no)
        caja.boton_si, caja.boton_no = si, no
        caja.finished.connect(lambda _r: self._salir_respondido(caja.clickedButton() is si))
        self.dialogo_salir = caja
        caja.open()

    def _salir_respondido(self, salir: bool) -> None:
        caja, self.dialogo_salir = self.dialogo_salir, None
        if caja is not None:
            caja.deleteLater()
        if salir:
            self.salir()

    def salir(self) -> None:
        """Detiene la limpieza, cierra el servicio y avisa que terminó."""
        if self._saliendo:
            return
        self._saliendo = True
        if self.dialogo_salir is not None:
            self.dialogo_salir.done(0)
        self._temporizador_sens.stop()
        self._temporizador_reintento.stop()
        self._temporizador_volver.stop()
        self._temporizador_primera_revision.stop()
        self._tic_actualizaciones.stop()
        if self.dialogo_actualizacion is not None:
            self.dialogo_actualizacion.reject()      # si estaba bajando, se cancela
        if self.asistente is not None:
            self.asistente.grabando = False
            self.asistente.done(0)
        if self.dialogo_ayuda is not None:
            self.dialogo_ayuda.close()
        self._guardar()
        if self.tarjeta_llamada is not None:
            # Primero la llamada: el parlante de paso vuelve a quedar como estaba.
            self.tarjeta_llamada.cerrar()
        self.puente.detener()
        self.puente.cerrar(espera=5.0)
        if self.bandeja is not None:
            self.bandeja.ocultar()
        self.hide()
        self.terminado.emit()
