"""
Ventana de PRUEBA: "Lepton Supress – Prueba: limpiar lo que escucho".

Se abre con:  .venv\\Scripts\\pythonw.exe -m lepton_supress.llamada
(o con el lanzador "Probar limpieza de la llamada.cmd").

Es un proceso APARTE de la app principal: no usa su configuración, ni su canal
de instancia única, ni su servicio de audio. Usa el mismo estilo (colores y
piezas de lepton_supress/ui) para que se vea igual.
"""

from __future__ import annotations

import os
import sys
from typing import List, Optional

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (QApplication, QButtonGroup, QCheckBox, QComboBox, QGridLayout,
                               QHBoxLayout, QLabel, QPushButton, QRadioButton, QVBoxLayout,
                               QWidget)

from lepton_supress.contrato import MOTOR_CALIDAD, MOTOR_LIVIANO
from lepton_supress.llamada.dispositivos import Salida, describir_tipo, validar
from lepton_supress.llamada.sesion import SesionLlamada
from lepton_supress.ui import estilo
from lepton_supress.ui.widgets import Aviso, Interruptor, Medidor, Punto, Tarjeta

def _coma(x: float) -> str:
    return f"{x:.1f}".replace(".", ",")


TITULO = "Lepton Supress – Prueba: limpiar lo que escucho"

T_PASOS = ("1) En Meet o Zoiper elegí como parlante «{paso}».\n"
           "2) Prendé el interruptor.\n"
           "3) Si no escuchás nada, apagá el interruptor y volvé a elegir tus auriculares "
           "en Meet o Zoiper.")
T_SIN_PASO = "(elegí el parlante de paso abajo)"
T_PARLANTE_PASO = "Parlante de paso"
T_PARLANTE_PASO_AYUDA = ("Es el que elegís en Meet o Zoiper. Mientras esto está prendido, "
                         "queda silenciado: la llamada la escuchás en tus auriculares.")
T_ELEGI = "Elegí de la lista…"
T_SIN_SUGERENCIA = ("No pude saber solo cuáles son los parlantes de la computadora: elegilos "
                    "de la lista (al pasar el mouse por cada uno dice qué tipo de aparato es).")
T_AURICULARES = "Mis auriculares"
T_ACTUALIZAR = "Actualizar lista"
T_INTERRUPTOR = "Limpiar lo que escucho"
T_SIN_LIMPIAR = "Escuchar sin limpiar (para comparar)"
T_MOTOR = "Motor"
T_CALIDAD = "Calidad"
T_LIVIANO = "Liviano"
T_LLEGA = "Lo que llega de la llamada"
T_ESCUCHAS = "Lo que escuchás"
T_GUARDAR = "Guardar informe"
T_CAMBIAR_APAGADO = "Para cambiar de aparato, primero apagá el interruptor."
T_SILENCIAR_DE_NUEVO = "Silenciarlo de nuevo"

E_APAGADO = "Apagado"
E_PREPARANDO = "Preparando la limpieza… (mientras tanto escuchás sin limpiar)"
E_LIMPIANDO = "Prendido: estás escuchando la llamada limpia"
E_SIN_LIMPIAR = "Prendido: estás escuchando la llamada SIN limpiar"
E_PROBLEMA = "Prendido, pero pasa SIN limpiar (ver aviso)"


class VentanaPrueba(QWidget):
    def __init__(self, sesion: SesionLlamada, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.sesion = sesion
        self.setObjectName("raiz")
        self.setWindowTitle(TITULO)
        self.setMinimumWidth(560)
        self._cambiando = False
        self._cerrada = False
        self._armar()
        self._timer = QTimer(self)
        self._timer.setInterval(100)
        self._timer.timeout.connect(self._refrescar)
        self._timer_silencio = QTimer(self)
        self._timer_silencio.setInterval(1000)
        self._timer_silencio.timeout.connect(self._revisar_silencio)
        self._timer.start()
        self._timer_silencio.start()
        msg = self.sesion.restaurar_pendiente()
        if msg:
            self.aviso_info.mostrar(msg)
        self.actualizar_lista()
        self._refrescar()

    # ================================================================ armado
    def _armar(self) -> None:
        capa = QVBoxLayout(self)
        capa.setContentsMargins(0, 0, 0, 12)
        capa.setSpacing(10)

        cabecera = QWidget()
        cabecera.setObjectName("cabecera")
        cc = QVBoxLayout(cabecera)
        cc.setContentsMargins(16, 12, 16, 12)
        t = QLabel("Prueba: limpiar lo que escucho")
        f = t.font()
        f.setPointSize(f.pointSize() + 4)
        f.setBold(True)
        t.setFont(f)
        s = QLabel("Lepton Supress · versión de prueba, no es la función final")
        s.setObjectName("cabeceraSuave")
        cc.addWidget(t)
        cc.addWidget(s)
        capa.addWidget(cabecera)

        cuerpo = QVBoxLayout()
        cuerpo.setContentsMargins(14, 0, 14, 0)
        cuerpo.setSpacing(10)
        capa.addLayout(cuerpo)

        # Pasos
        tarjeta_pasos = Tarjeta("Cómo se usa")
        self.lbl_pasos = QLabel()
        self.lbl_pasos.setWordWrap(True)
        tarjeta_pasos.capa.addWidget(self.lbl_pasos)
        cuerpo.addWidget(tarjeta_pasos)

        # Aparatos
        tarjeta_aparatos = Tarjeta()
        g = QGridLayout()
        g.setHorizontalSpacing(10)
        g.setVerticalSpacing(6)
        g.addWidget(QLabel(T_PARLANTE_PASO), 0, 0)
        self.combo_paso = QComboBox()
        self.combo_paso.setPlaceholderText(T_ELEGI)
        g.addWidget(self.combo_paso, 0, 1)
        ayuda = QLabel(T_PARLANTE_PASO_AYUDA)
        ayuda.setObjectName("suave")
        ayuda.setWordWrap(True)
        g.addWidget(ayuda, 1, 1)
        self.lbl_sin_sugerencia = QLabel(T_SIN_SUGERENCIA)
        self.lbl_sin_sugerencia.setWordWrap(True)
        self.lbl_sin_sugerencia.setVisible(False)
        g.addWidget(self.lbl_sin_sugerencia, 2, 1)
        g.addWidget(QLabel(T_AURICULARES), 3, 0)
        self.combo_aur = QComboBox()
        g.addWidget(self.combo_aur, 3, 1)
        g.setColumnStretch(1, 1)
        tarjeta_aparatos.capa.addLayout(g)
        fila = QHBoxLayout()
        fila.addStretch(1)
        self.btn_actualizar = QPushButton(T_ACTUALIZAR)
        fila.addWidget(self.btn_actualizar)
        tarjeta_aparatos.capa.addLayout(fila)
        cuerpo.addWidget(tarjeta_aparatos)

        # Interruptor y opciones
        tarjeta_control = Tarjeta()
        fila = QHBoxLayout()
        self.interruptor = Interruptor()
        self.interruptor.setAccessibleName(T_INTERRUPTOR)
        fila.addWidget(self.interruptor)
        col = QVBoxLayout()
        lbl = QLabel(T_INTERRUPTOR)
        lbl.setObjectName("tituloTarjeta")
        col.addWidget(lbl)
        fila_estado = QHBoxLayout()
        self.punto = Punto(estilo.GRIS)
        self.lbl_estado = QLabel(E_APAGADO)
        self.lbl_estado.setWordWrap(True)
        fila_estado.addWidget(self.punto)
        fila_estado.addWidget(self.lbl_estado, 1)
        col.addLayout(fila_estado)
        fila.addLayout(col, 1)
        tarjeta_control.capa.addLayout(fila)
        self.chk_sin_limpiar = QCheckBox(T_SIN_LIMPIAR)
        tarjeta_control.capa.addWidget(self.chk_sin_limpiar)
        fila_motor = QHBoxLayout()
        fila_motor.addWidget(QLabel(T_MOTOR + ":"))
        self.radio_calidad = QRadioButton(T_CALIDAD)
        self.radio_liviano = QRadioButton(T_LIVIANO)
        self.radio_calidad.setChecked(True)
        self._grupo_motor = QButtonGroup(self)
        self._grupo_motor.addButton(self.radio_calidad)
        self._grupo_motor.addButton(self.radio_liviano)
        fila_motor.addWidget(self.radio_calidad)
        fila_motor.addWidget(self.radio_liviano)
        fila_motor.addStretch(1)
        tarjeta_control.capa.addLayout(fila_motor)
        cuerpo.addWidget(tarjeta_control)

        # Avisos
        self.aviso_error = Aviso("error")
        self.aviso_alerta = Aviso("alerta")
        self.aviso_info = Aviso("info")
        for a in (self.aviso_error, self.aviso_alerta, self.aviso_info):
            cuerpo.addWidget(a)

        # Medidas
        tarjeta_medidas = Tarjeta("Medidas")
        gm = QGridLayout()
        gm.setHorizontalSpacing(10)
        gm.addWidget(QLabel(T_LLEGA), 0, 0)
        self.medidor_entrada = Medidor()
        gm.addWidget(self.medidor_entrada, 0, 1)
        gm.addWidget(QLabel(T_ESCUCHAS), 1, 0)
        self.medidor_salida = Medidor()
        gm.addWidget(self.medidor_salida, 1, 1)
        gm.setColumnStretch(1, 1)
        tarjeta_medidas.capa.addLayout(gm)
        self.lbl_llega = QLabel()
        self.lbl_motor_ms = QLabel()
        self.lbl_retraso = QLabel()
        self.lbl_cortes = QLabel()
        for l in (self.lbl_llega, self.lbl_motor_ms, self.lbl_retraso, self.lbl_cortes):
            l.setWordWrap(True)
            tarjeta_medidas.capa.addWidget(l)
        cuerpo.addWidget(tarjeta_medidas)

        # Informe
        fila = QHBoxLayout()
        self.btn_informe = QPushButton(T_GUARDAR)
        self.btn_informe.setObjectName("principal")
        fila.addWidget(self.btn_informe)
        self.lbl_informe = QLabel()
        self.lbl_informe.setObjectName("suave")
        self.lbl_informe.setWordWrap(True)
        self.lbl_informe.setTextInteractionFlags(Qt.TextSelectableByMouse)
        fila.addWidget(self.lbl_informe, 1)
        cuerpo.addLayout(fila)
        cuerpo.addStretch(1)

        # Conexiones
        self.btn_actualizar.clicked.connect(self.actualizar_lista)
        self.combo_paso.currentIndexChanged.connect(self._paso_cambiado)
        self.combo_aur.currentIndexChanged.connect(self._aur_cambiado)
        self.interruptor.toggled.connect(self._interruptor_cambiado)
        self.chk_sin_limpiar.toggled.connect(self.sesion.poner_sin_limpiar)
        self.radio_calidad.toggled.connect(self._motor_cambiado)
        self.btn_informe.clicked.connect(self.guardar_informe)
        self.aviso_alerta.accion.connect(self._silenciar_de_nuevo)

    # ================================================================ listas
    def _buscar(self, nombre: Optional[str]) -> Optional[Salida]:
        return next((s for s in self.sesion.salidas if s.nombre == nombre), None)

    @property
    def paso(self) -> Optional[Salida]:
        return self._buscar(self.combo_paso.currentData())

    @property
    def auriculares(self) -> Optional[Salida]:
        return self._buscar(self.combo_aur.currentData())

    @staticmethod
    def _llenar(combo: QComboBox, opciones: List[Salida], elegido: Optional[str]) -> None:
        # Nombre completo de Windows: es el mismo que aparece en Meet y en Zoiper.
        combo.clear()
        for s in opciones:
            combo.addItem(s.nombre, s.nombre)
            combo.setItemData(combo.count() - 1, describir_tipo(s), Qt.ToolTipRole)
        i = combo.findData(elegido) if elegido else -1
        combo.setCurrentIndex(i if i >= 0 else (0 if combo.count() else -1))

    def actualizar_lista(self) -> None:
        if self.sesion.camino.activo:
            return
        paso_antes = self.combo_paso.currentData()
        aur_antes = self.combo_aur.currentData()
        try:
            self.sesion.actualizar_salidas()
        except Exception as e:  # noqa: BLE001
            self.aviso_error.mostrar("No pude leer los aparatos de sonido de Windows.", str(e))
            return
        self._cambiando = True
        try:
            sug = self.sesion.sugerencia_paso()
            self._llenar(self.combo_paso, self.sesion.opciones_paso(),
                         paso_antes or (sug.nombre if sug else None))
            if not paso_antes and sug is None and self.combo_paso.count():
                self.combo_paso.setCurrentIndex(-1)   # sin sugerencia clara: que elija la persona
            self.lbl_sin_sugerencia.setVisible(sug is None and self.combo_paso.count() > 0)
            self._llenar_auriculares(aur_antes)
        finally:
            self._cambiando = False
        self._actualizar_pasos()

    def _llenar_auriculares(self, elegido: Optional[str]) -> None:
        paso = self.paso
        if not elegido:
            sug = self.sesion.sugerencia_auriculares(paso)
            elegido = sug.nombre if sug else None
        self._llenar(self.combo_aur, self.sesion.opciones_auriculares(paso), elegido)

    def _paso_cambiado(self, _i) -> None:
        if self._cambiando:
            return
        self._cambiando = True
        try:
            self._llenar_auriculares(self.combo_aur.currentData())
        finally:
            self._cambiando = False
        self._actualizar_pasos()

    def _aur_cambiado(self, _i) -> None:
        if not self._cambiando:
            self._actualizar_pasos()

    def _actualizar_pasos(self) -> None:
        paso = self.paso
        self.lbl_pasos.setText(T_PASOS.format(paso=paso.nombre if paso else T_SIN_PASO))

    # ================================================================ acciones
    def motor_elegido(self) -> str:
        return MOTOR_CALIDAD if self.radio_calidad.isChecked() else MOTOR_LIVIANO

    def _interruptor_cambiado(self, prendido: bool) -> None:
        if self._cambiando:
            return
        if prendido:
            self.aviso_error.ocultar()
            problema = validar(self.paso, self.auriculares)
            if problema is None:
                problema = self.sesion.prender(self.paso, self.auriculares, self.motor_elegido(),
                                               self.chk_sin_limpiar.isChecked())
            if problema:
                self._poner_interruptor(False)
                self.aviso_error.mostrar("No se pudo prender.", problema)
        else:
            aviso = self.sesion.apagar()
            if aviso:
                self.aviso_error.mostrar("Atención", aviso)
        self._bloquear_aparatos(self.sesion.camino.activo)
        self._refrescar()

    def _poner_interruptor(self, valor: bool) -> None:
        self._cambiando = True
        try:
            self.interruptor.setChecked(valor)
        finally:
            self._cambiando = False

    def _bloquear_aparatos(self, activo: bool) -> None:
        for w in (self.combo_paso, self.combo_aur, self.btn_actualizar):
            w.setEnabled(not activo)
            w.setToolTip(T_CAMBIAR_APAGADO if activo else "")

    def _motor_cambiado(self, _v) -> None:
        self.sesion.cambiar_motor(self.motor_elegido())

    def _silenciar_de_nuevo(self) -> None:
        aviso = self.sesion.volver_a_silenciar()
        if aviso:
            self.aviso_error.mostrar("Atención", aviso)

    def guardar_informe(self) -> Optional[str]:
        try:
            ruta = self.sesion.guardar_informe()
        except Exception as e:  # noqa: BLE001
            self.lbl_informe.setText(f"No se pudo guardar el informe: {e}")
            return None
        self.lbl_informe.setText(f"Quedó en: {ruta}")
        return ruta

    # ================================================================ refresco
    def _revisar_silencio(self) -> None:
        try:
            self.sesion.revisar_silencio()
        except Exception:
            pass

    def _refrescar(self) -> None:
        m = self.sesion.revisar()
        if not m.activo and self.interruptor.isChecked():
            # Se apagó solo (se desconectó algo).
            self._poner_interruptor(False)
            self._bloquear_aparatos(False)
            if self.sesion.error:
                self.aviso_error.mostrar("Se apagó.", self.sesion.error)
        # Estado
        if not m.activo:
            texto, color = E_APAGADO, estilo.GRIS
        elif m.sin_limpiar_pedido:
            texto, color = E_SIN_LIMPIAR, estilo.NARANJA
        elif m.preparando:
            texto, color = E_PREPARANDO, estilo.AMBAR
        elif m.pasando_sin_limpiar:
            texto, color = E_PROBLEMA, estilo.NARANJA
        else:
            texto, color = E_LIMPIANDO, estilo.VERDE
        self.lbl_estado.setText(texto)
        self.punto.poner_color(color)
        # Avisos
        avisos = self.sesion.avisos(m)
        if avisos:
            boton = T_SILENCIAR_DE_NUEVO if self.sesion.silencio_quitado else None
            self.aviso_alerta.mostrar("Atención", "\n".join(avisos), boton=boton)
        else:
            self.aviso_alerta.ocultar()
        # Medidores
        if m.activo and m.llega_audio:
            self.medidor_entrada.poner_db(m.nivel_entrada_db)
            self.medidor_salida.poner_db(m.nivel_salida_db)
        else:
            self.medidor_entrada.vaciar()
            self.medidor_salida.vaciar()
        if not m.activo:
            self.lbl_llega.setText("Llega audio: — (apagado)")
            self.lbl_motor_ms.setText("Motor: —")
            self.lbl_retraso.setText("Retraso estimado: —")
            self.lbl_cortes.setText(f"Cortes: {m.cortes} · Perdidos: {m.perdidos}")
            return
        self.lbl_llega.setText(
            "Llega audio: sí" if m.llega_audio else
            "Llega audio: no (es normal si nadie está hablando o no hay una llamada)")
        if m.sin_limpiar_pedido:
            self.lbl_motor_ms.setText("Motor: sin usar (escuchando sin limpiar)")
        elif m.cuadros_medidos:
            self.lbl_motor_ms.setText(f"Motor: tarda {_coma(m.ms_mediana)} ms por cada 10 ms de "
                                      f"audio (lo típico) · el peor reciente: "
                                      f"{_coma(m.ms_peor)} ms")
        else:
            self.lbl_motor_ms.setText("Motor: todavía sin medir")
        self.lbl_retraso.setText(f"Retraso estimado: {m.latencia_ms:.0f} ms")
        self.lbl_cortes.setText(
            f"Cortes: {m.cortes} · Perdidos: {m.perdidos} · Ajustes de reloj: {m.recortes} · "
            f"Sin limpiar por atraso: {m.atrasados}")

    # ================================================================ cierre
    def closeEvent(self, evento) -> None:
        self.apagar_todo()
        super().closeEvent(evento)

    def apagar_todo(self) -> None:
        if self._cerrada:
            return
        self._cerrada = True
        self._timer.stop()
        self._timer_silencio.stop()
        try:
            self.sesion.cerrar()
        except Exception:
            pass


# ============================================================================
# Arranque
# ============================================================================
def main(argv=None) -> int:
    import atexit

    from PySide6.QtCore import QLockFile
    from PySide6.QtWidgets import QMessageBox

    from lepton_supress.audio import rendimiento
    from lepton_supress.llamada.informe import carpeta_prueba
    from lepton_supress.ui.icono import crear_icono

    argv = list(sys.argv if argv is None else argv)
    app = QApplication.instance() or QApplication(argv)
    app.setApplicationName("Lepton Supress - Prueba llamada")
    estilo.aplicar_tema_claro(app)
    app.setWindowIcon(crear_icono("normal"))

    # Una sola ventana de prueba a la vez (dos se pelearían por el silencio).
    candado = QLockFile(os.path.join(carpeta_prueba(), "ventana.lock"))
    candado.setStaleLockTime(0)
    if not candado.tryLock(100):
        QMessageBox.information(None, TITULO, "La ventana de prueba ya está abierta.")
        return 0

    # Mismo cuidado de tiempos que el servicio del micrófono: sin freno de
    # energía de Windows y con prioridad un poco más alta (solo este proceso).
    try:
        info = rendimiento.preparar_proceso("above_normal", True)
    except Exception as e:  # noqa: BLE001
        info = {"error": str(e)}

    try:
        from lepton_supress.llamada.backend_wasapi import BackendWasapi
        backend = BackendWasapi()
    except Exception as e:  # noqa: BLE001
        QMessageBox.critical(None, TITULO, "No se pudo cargar la librería de audio para "
                             f"escuchar la llamada.\n\n(Detalle técnico: {e})")
        candado.unlock()
        return 1
    try:
        from lepton_supress.llamada.silencio import ApiVolumenWindows
        api = ApiVolumenWindows()
    except Exception:  # noqa: BLE001
        api = None

    sesion = SesionLlamada(backend, api)
    sesion.info_proceso = info
    ventana = VentanaPrueba(sesion)
    atexit.register(ventana.apagar_todo)        # por si se sale por otro camino
    ventana.resize(600, 820)
    ventana.show()
    codigo = app.exec()
    ventana.apagar_todo()
    candado.unlock()
    return codigo
