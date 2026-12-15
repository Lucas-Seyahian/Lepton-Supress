"""Pruebas de la ventana de Lepton Supress con el servicio simulado."""

import json
import os
import threading
import time

import pytest
from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QAbstractButton, QLabel

from lepton_supress import contrato
from lepton_supress.contrato import (MODO_APAGADO, MODO_RUIDO, MODO_RUIDO_Y_VOCES,
                                     MOTOR_LIVIANO,
                                     Config, Estado)
from lepton_supress.ui import ayuda, simulado
from lepton_supress.ui.calibracion import (PAG_ERROR, PAG_GRABANDO, PAG_LISTO,
                                           AsistenteCalibracion)
from lepton_supress.ui.ventana import calcular_situacion

from ayudas_ui import esperar


def nombres_llamadas(servicio):
    return [c[0] for c in servicio.llamadas]


def visible(ventana, widget):
    return not widget.isHidden() and widget.isVisibleTo(ventana)


# ----------------------------------------------------------------------
# Encender / apagar
# ----------------------------------------------------------------------
def test_al_abrir_el_servicio_anda_y_la_voz_pasa_sin_limpiar(crear_ventana, ruta_cfg):
    v, s = crear_ventana()
    v.show()
    assert esperar(lambda: "iniciar" in nombres_llamadas(s))
    inicio = [c for c in s.llamadas if c[0] == "iniciar"][0]
    assert inicio[1].modo == MODO_APAGADO          # barato: no carga motor
    assert not v.interruptor.isChecked()
    assert esperar(lambda: v.situacion == "pasa")
    assert v.etiqueta_estado.text() == "Apagado: tu voz pasa sin limpiar"
    assert not visible(v, v.aviso_sin_limpiar)     # no es el aviso naranja de falla
    assert not visible(v, v.aviso_error)
    assert esperar(lambda: v.medidor_salida.valor > 0)   # el audio pasa


def test_encender_y_apagar_usa_aplicar_y_no_detiene(crear_ventana, ruta_cfg):
    v, s = crear_ventana()
    v.show()
    assert esperar(lambda: v.situacion == "pasa")

    v.interruptor.click()
    assert v.encendido and v.interruptor.isChecked()
    assert esperar(lambda: any(c[0] == "aplicar" and c[1].modo == MODO_RUIDO
                               for c in s.llamadas))
    assert esperar(lambda: v.situacion == "limpiando")
    assert v.etiqueta_estado.text() == "Limpiando"

    v.interruptor.click()
    assert not v.encendido
    assert esperar(lambda: s.llamadas[-1][0] == "aplicar"
                   and s.llamadas[-1][1].modo == MODO_APAGADO)
    assert esperar(lambda: v.situacion == "pasa")
    assert "detener" not in nombres_llamadas(s)
    assert nombres_llamadas(s).count("iniciar") == 1
    # En la configuración queda el modo elegido, nunca "apagado".
    v.radio_voces.setChecked(True)
    if v.asistente is not None:
        v.asistente.done(0)
    assert contrato.cargar_config(ruta_cfg).modo == MODO_RUIDO_Y_VOCES
    assert esperar(lambda: s.llamadas[-1][0] == "aplicar")
    assert s.llamadas[-1][1].modo == MODO_APAGADO     # al servicio: apagado (interruptor)


def test_empezar_a_limpiar_al_abrir(crear_ventana, ruta_cfg):
    contrato.guardar_config(Config(activar_al_abrir=True), ruta_cfg)
    v, s = crear_ventana()
    assert v.interruptor.isChecked()
    assert esperar(lambda: "iniciar" in nombres_llamadas(s))
    assert [c for c in s.llamadas if c[0] == "iniciar"][0][1].modo == MODO_RUIDO
    assert esperar(lambda: v.situacion == "limpiando")


def test_sin_cable_el_interruptor_no_arranca_nada(crear_ventana, ruta_cfg):
    contrato.guardar_config(Config(activar_al_abrir=True), ruta_cfg)
    v, s = crear_ventana("sin_cable")
    v.show()
    assert esperar(lambda: v.dispositivos is not None)
    assert not v.interruptor.isEnabled()
    assert not v.interruptor.isChecked()
    v.encender()
    esperar(lambda: False, 0.3)
    assert "iniciar" not in nombres_llamadas(s)
    assert v.situacion == "apagado"
    assert "instalar el micrófono virtual" in v.explicacion.text()


def test_muestra_preparando_mientras_carga(crear_ventana):
    v, s = crear_ventana(segundos_carga=30)
    v.encender()
    assert esperar(lambda: v.estado is not None and v.estado.cargando)
    assert v.estado.activo                      # como el real: activo pero cargando
    assert v.situacion == "preparando"
    assert v.etiqueta_estado.text() == "Preparando…"


def test_calcular_situacion():
    assert calcular_situacion(False, False, None) == "apagado"
    assert calcular_situacion(False, True, None) == "apagado"
    assert calcular_situacion(False, True, Estado(activo=True)) == "pasa"
    assert calcular_situacion(True, True, None) == "preparando"
    assert calcular_situacion(True, True, Estado(cargando=True)) == "preparando"
    # El servicio real queda activo enseguida pero sigue cargando unos segundos.
    assert calcular_situacion(True, True, Estado(activo=True, cargando=True)) == "preparando"
    assert calcular_situacion(True, True, Estado(activo=True)) == "limpiando"
    assert calcular_situacion(True, True, Estado(activo=True, pasando_sin_limpiar=True)) == "sin_limpiar"
    # pasando_sin_limpiar con el interruptor apagado NO es el aviso de falla.
    assert calcular_situacion(False, True, Estado(activo=True, pasando_sin_limpiar=True)) == "pasa"
    assert calcular_situacion(True, True, Estado(error="x")) == "error"
    assert calcular_situacion(False, False, Estado(error="x")) == "error"
    assert calcular_situacion(True, False, None) == "apagado"


# ----------------------------------------------------------------------
# Modo
# ----------------------------------------------------------------------
def test_cambio_de_modo_guarda_y_aplica(crear_ventana, ruta_cfg):
    contrato.guardar_config(Config(nivel_voz_dbfs=-25.0), ruta_cfg)
    v, s = crear_ventana()
    v.encender()
    assert esperar(lambda: v.situacion == "limpiando")
    assert not visible(v, v.panel_voz)

    v.radio_voces.click()
    assert v.cfg.modo == MODO_RUIDO_Y_VOCES
    assert v.asistente is None          # ya estaba calibrada: no hace falta ofrecer
    assert visible(v, v.panel_voz)
    assert contrato.cargar_config(ruta_cfg).modo == MODO_RUIDO_Y_VOCES
    assert esperar(lambda: any(c[0] == "aplicar" and c[1].modo == MODO_RUIDO_Y_VOCES
                               for c in s.llamadas))
    # El indicador de paso de voz aparece y se mueve.
    assert esperar(lambda: v.etiqueta_compuerta.text().startswith(("Abierto", "Cerrado")))

    v.radio_ruido.click()
    assert v.cfg.modo == MODO_RUIDO
    assert not visible(v, v.panel_voz)
    assert contrato.cargar_config(ruta_cfg).modo == MODO_RUIDO


def test_elegir_voces_sin_calibrar_ofrece_calibrar(crear_ventana):
    v, s = crear_ventana()
    v.show()
    v.radio_voces.click()
    assert v.asistente is not None and v.asistente.isVisible()
    assert "Todavía no calibraste" in v.etiqueta_calibracion.text()
    assert v.boton_calibrar.text() == "Calibrar mi voz"
    v.asistente.boton_ahora_no.click()
    assert esperar(lambda: v.asistente is None)
    assert v.cfg.modo == MODO_RUIDO_Y_VOCES     # el modo queda elegido
    assert not visible(v, v.panel_sensibilidad)


# ----------------------------------------------------------------------
# Calibración
# ----------------------------------------------------------------------
def test_flujo_de_calibracion(crear_ventana, ruta_cfg):
    v, s = crear_ventana()
    v.show()
    a = v.abrir_calibracion()
    progresos = []
    v.puente.calibracion_progreso.connect(lambda f: progresos.append(f))
    a.boton_empezar.click()
    assert a.paginas.currentIndex() == PAG_GRABANDO
    assert esperar(lambda: a.paginas.currentIndex() == PAG_LISTO, 10)
    assert a.barra.value() == 100
    assert len(progresos) >= 5 and progresos == sorted(progresos)
    assert v.cfg.nivel_voz_dbfs == pytest.approx(-24.5)
    assert contrato.cargar_config(ruta_cfg).nivel_voz_dbfs == pytest.approx(-24.5)
    a.boton_terminar.click()
    assert esperar(lambda: v.asistente is None)
    assert v.boton_calibrar.text() == "Volver a calibrar"
    assert "calibrada" in v.etiqueta_calibracion.text()


def test_calibracion_sin_voz_muestra_error_y_permite_reintentar(crear_ventana):
    v, s = crear_ventana("sin_voz")
    a = v.abrir_calibracion()
    a.boton_empezar.click()
    assert esperar(lambda: a.paginas.currentIndex() == PAG_ERROR, 10)
    assert a.texto_error.text() == simulado.ERROR_SIN_VOZ
    assert v.cfg.nivel_voz_dbfs is None
    a.boton_reintentar.click()
    assert a.paginas.currentIndex() == PAG_GRABANDO
    assert esperar(lambda: a.paginas.currentIndex() == PAG_ERROR, 10)
    assert nombres_llamadas(s).count("calibrar") == 2


def test_calibracion_no_se_cierra_mientras_graba(crear_ventana):
    v, s = crear_ventana(factor_tiempo=0.2)
    v.show()
    a = v.abrir_calibracion()
    a.boton_empezar.click()
    a.reject()
    a.close()
    assert a.isVisible() and a.grabando
    assert esperar(lambda: a.paginas.currentIndex() == PAG_LISTO, 10)


def test_calibracion_sin_respuesta_avisa_error(crear_ventana, monkeypatch):
    v, s = crear_ventana()
    monkeypatch.setattr(s, "calibrar", lambda *a, **k: None)   # nunca avisa nada
    a = AsistenteCalibracion(v.puente, v.cfg, v, segundos=0.1, espera_maxima=0.3)
    a.empezar()
    assert esperar(lambda: a.paginas.currentIndex() == PAG_ERROR, 3)
    assert "no terminó" in a.texto_error.text()
    a.done(0)


def test_avisos_de_calibracion_llegan_en_el_hilo_de_la_ventana(crear_ventana, monkeypatch):
    hilos = []
    original = AsistenteCalibracion._progreso

    def espia(self, f):
        hilos.append(threading.get_ident())
        original(self, f)

    monkeypatch.setattr(AsistenteCalibracion, "_progreso", espia)
    v, s = crear_ventana()
    a = v.abrir_calibracion()
    a.empezar()
    assert esperar(lambda: a.paginas.currentIndex() == PAG_LISTO, 10)
    assert hilos and set(hilos) == {threading.get_ident()}
    # Y el simulado de verdad avisó desde otro hilo.
    assert s._hilo_calibracion.ident != threading.get_ident()


# ----------------------------------------------------------------------
# Errores del servicio -> avisos visibles
# ----------------------------------------------------------------------
def test_error_al_iniciar_muestra_aviso_y_reintentar(crear_ventana):
    v, s = crear_ventana("error_inicio")
    v.show()
    assert esperar(lambda: v.situacion == "error")
    assert v.etiqueta_estado.text() == "Error"
    assert visible(v, v.aviso_error)
    assert v.aviso_error.texto.text() == simulado.ERROR_INICIO
    assert visible(v, v.aviso_error.boton) and v.aviso_error.boton.text() == "Reintentar"
    esperar(lambda: False, 0.8)
    assert nombres_llamadas(s).count("iniciar") == 1     # no reintenta solo
    v.aviso_error.boton.click()
    assert esperar(lambda: nombres_llamadas(s).count("iniciar") == 2)


def test_microfono_desconectado_muestra_aviso_y_reintentar(crear_ventana):
    v, s = crear_ventana("desconectado")
    v.show()
    v.encender()
    assert esperar(lambda: v.situacion == "limpiando")
    assert esperar(lambda: v.situacion == "error")
    assert not v.andando                                  # se detuvo solo
    assert visible(v, v.aviso_error)
    assert v.aviso_error.texto.text() == simulado.ERROR_DESCONECTADO
    assert v.aviso_error.boton.text() == "Reintentar"
    esperar(lambda: False, 0.8)
    assert nombres_llamadas(s).count("iniciar") == 1     # no reintenta en bucle
    v.aviso_error.boton.click()
    assert esperar(lambda: v.situacion == "limpiando")   # foto vieja con error ignorada
    assert not visible(v, v.aviso_error)
    assert nombres_llamadas(s).count("iniciar") == 2


def test_motor_caido_avisa_que_sale_sin_limpiar(crear_ventana):
    v, s = crear_ventana("motor_caido")
    v.show()
    v.encender()
    assert esperar(lambda: v.situacion == "sin_limpiar")
    assert visible(v, v.aviso_sin_limpiar)
    assert v.aviso_sin_limpiar.titulo.text() == "Tu voz está saliendo sin limpiar"
    # El botón "Volver a encender" reinicia.
    antes = nombres_llamadas(s).count("iniciar")
    v.aviso_sin_limpiar.boton.click()
    assert esperar(lambda: nombres_llamadas(s).count("iniciar") == antes + 1)


def test_sin_cable_virtual_muestra_instructivo(crear_ventana, monkeypatch):
    abiertos = []
    monkeypatch.setattr(ayuda, "abrir_enlace", lambda url: abiertos.append(url))
    v, s = crear_ventana("sin_cable")
    v.show()
    assert esperar(lambda: v.dispositivos is not None)
    assert visible(v, v.panel_conexion)
    textos = " ".join(l.text() for l in v.panel_conexion.findChildren(QLabel))
    assert "Cómo conectar Lepton Supress con Meet, Zoom, Teams o Zoiper" in textos
    assert "VB-Audio" in textos and "donationware" in textos
    assert "https://vb-audio.com/Cable/" in textos
    # Antes de instalarlo se nombran los dos nombres posibles del micrófono virtual.
    assert "el micrófono que se llama «Lepton Supress» (o «CABLE Output»)" in textos
    assert "instalador de Lepton Supress" in textos and "administrador" in textos
    assert "En empresas, VB-Audio pide una licencia por computadora." in textos
    assert "VB-CABLE is a donationware, all participations are welcome." in textos
    assert ayuda.EN_USO.format(nombre=ayuda.NOMBRE_SIN_INSTALAR) in textos
    assert visible(v, v.panel_conexion.falta)
    v.panel_conexion.boton.click()
    assert abiertos == ["https://vb-audio.com/Cable/"]


def test_con_cable_virtual_no_muestra_instructivo(crear_ventana):
    v, s = crear_ventana()
    v.show()
    assert esperar(lambda: v.dispositivos is not None)
    assert not visible(v, v.panel_conexion)


def test_ayuda_siempre_disponible(crear_ventana, monkeypatch):
    abiertos = []
    monkeypatch.setattr(ayuda, "abrir_enlace", lambda url: abiertos.append(url))
    v, s = crear_ventana()
    v.show()
    v.boton_ayuda.click()
    d = v.dialogo_ayuda
    assert d is not None and d.isVisible()
    assert d.panel.titulo.text() == ayuda.TITULO
    d.panel.licencia.linkActivated.emit(ayuda.URL_VB_CABLE)
    assert abiertos == [ayuda.URL_VB_CABLE]
    d.close()


def test_ayuda_con_lo_que_escucho_y_la_guia(crear_ventana, monkeypatch, tmp_path):
    pdf = tmp_path / ayuda.NOMBRE_GUIA
    pdf.write_bytes(b"%PDF-1.4")
    abiertos = []
    monkeypatch.setattr(ayuda, "ruta_guia", lambda: str(pdf))
    monkeypatch.setattr(ayuda, "abrir_archivo", lambda ruta: abiertos.append(ruta))
    v, s = crear_ventana()
    v.show()
    v.boton_ayuda.click()
    d = v.dialogo_ayuda
    assert d.panel.titulo.text() == "Cómo conectar Lepton Supress con Meet, Zoom, Teams o Zoiper"
    assert "Limpiar lo que escucho:" in d.texto_llamada.text()
    assert "en Meet o Zoiper elegí como parlante el que dice la tarjeta" in d.texto_llamada.text()
    assert d.boton_guia.text() == "Abrir la guía completa" and visible(d, d.boton_guia)
    d.boton_guia.click()
    assert abiertos == [str(pdf)]
    d.close()


def test_ayuda_sin_guia_no_muestra_el_boton(crear_ventana, monkeypatch):
    monkeypatch.setattr(ayuda, "ruta_guia", lambda: None)
    v, s = crear_ventana()
    v.show()
    v.boton_ayuda.click()
    d = v.dialogo_ayuda
    assert not d.boton_guia.isVisibleTo(d)
    d.close()


def test_ruta_de_la_guia_instalada_o_del_proyecto():
    import os
    ruta = ayuda.ruta_guia()
    raiz = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(ayuda.__file__))))
    esperada = os.path.join(raiz, "guia", ayuda.NOMBRE_GUIA)
    assert ruta == (esperada if os.path.isfile(esperada) else None)


class ServicioQueFalla(simulado.ServicioSimulado):
    def iniciar(self, cfg):
        raise RuntimeError("se cayó el proceso de audio")


def test_excepcion_del_servicio_muestra_aviso(crear_ventana, qapp, ruta_cfg):
    from lepton_supress.ui.ventana import VentanaPrincipal
    s = ServicioQueFalla(segundos_carga=0.1)
    v = VentanaPrincipal(s, ruta_config=ruta_cfg, usar_bandeja=False, intervalo_estado=0.05)
    try:
        v.show()
        v.encender()
        assert esperar(lambda: visible(v, v.aviso_servicio))
        assert "servicio de audio" in v.aviso_servicio.titulo.text()
        assert "se cayó" in v.ultimo_fallo
    finally:
        v.salir()


# ----------------------------------------------------------------------
# Dispositivos
# ----------------------------------------------------------------------
def test_lista_de_microfonos_y_eleccion(crear_ventana, ruta_cfg):
    v, s = crear_ventana()
    assert esperar(lambda: v.combo_micro.count() > 1)
    textos = [v.combo_micro.itemText(i) for i in range(v.combo_micro.count())]
    assert textos[0].startswith("Automático")
    assert "NVIDIA Broadcast (no recomendado)" in textos
    assert "Krisp Microphone (no recomendado)" in textos
    assert "Auriculares Jabra" in textos
    salidas = [v.combo_salida.itemText(i) for i in range(v.combo_salida.count())]
    # El cable con el nombre que se elige en Meet o Zoiper; la otra entrada, aclarada.
    assert "Micrófono virtual «CABLE Output» (recomendado)" in salidas
    assert "CABLE In 16ch (otra entrada del micrófono virtual)" in salidas
    # Los aparatos virtuales de otros programas ya no se ofrecen como salida.
    assert not any("Krisp" in x for x in salidas)
    # Debajo de la lista de micrófonos se explica que el virtual no aparece ahí.
    assert v.ayuda_microfono.text() == (
        "Elegí tu micrófono de verdad (por ejemplo tus auriculares). «CABLE Output» no "
        "aparece acá: ese es el que elegís en Meet o Zoiper.")

    v.encender()
    i = textos.index("Auriculares Jabra")
    v.combo_micro.setCurrentIndex(i)
    v.combo_micro.activated.emit(i)
    nombre = "Micrófono de auriculares (Jabra Evolve2 30)"
    assert v.cfg.microfono == nombre
    assert contrato.cargar_config(ruta_cfg).microfono == nombre
    assert esperar(lambda: any(c[0] == "aplicar" and c[1].microfono == nombre
                               for c in s.llamadas))
    # Al refrescar la lista no se pierde la elección.
    v.actualizar_dispositivos()
    assert esperar(lambda: nombres_llamadas(s).count("listar_dispositivos") >= 2)
    esperar(lambda: False, 0.2)
    assert v.combo_micro.currentData() == nombre


def test_dispositivos_se_piden_solo_cuando_hace_falta(crear_ventana):
    v, s = crear_ventana()
    v.show()
    assert esperar(lambda: v.dispositivos is not None)
    esperar(lambda: False, 0.8)
    assert nombres_llamadas(s).count("listar_dispositivos") == 1   # solo al abrir
    v.boton_actualizar.click()
    assert esperar(lambda: nombres_llamadas(s).count("listar_dispositivos") == 2)
    v.combo_micro.showPopup()
    assert esperar(lambda: nombres_llamadas(s).count("listar_dispositivos") == 3)
    v.combo_micro.hidePopup()
    v.mostrar_avanzadas(True)
    v.combo_salida.showPopup()
    assert esperar(lambda: nombres_llamadas(s).count("listar_dispositivos") == 4)
    v.combo_salida.hidePopup()


def test_aviso_del_servicio_se_muestra_y_se_va(crear_ventana, ruta_cfg):
    contrato.guardar_config(Config(microfono="Micrófono viejo USB"), ruta_cfg)
    v, s = crear_ventana()
    v.show()
    v.encender()
    assert esperar(lambda: visible(v, v.aviso_info))
    assert "No encontré tu micrófono" in v.aviso_info.texto.text()
    assert v.aviso_info.tipo == "info"              # menos alarmante que un error
    assert esperar(lambda: v.situacion == "limpiando")   # sigue funcionando
    assert not visible(v, v.aviso_error)
    # Elegir "Automático": el aviso vuelve a None y se saca.
    v.combo_micro.setCurrentIndex(0)
    v.combo_micro.activated.emit(0)
    assert esperar(lambda: not visible(v, v.aviso_info))


def test_boton_calibrar_deshabilitado_mientras_calibra(crear_ventana, ruta_cfg):
    contrato.guardar_config(Config(modo=MODO_RUIDO_Y_VOCES), ruta_cfg)
    v, s = crear_ventana(factor_tiempo=0.05)
    v.show()
    assert v.boton_calibrar.isEnabled()
    a = v.abrir_calibracion()
    assert not v.boton_calibrar.isEnabled()
    a.empezar()
    assert esperar(lambda: a.paginas.currentIndex() == PAG_LISTO, 10)
    a.boton_terminar.click()
    assert esperar(lambda: v.asistente is None)
    assert v.boton_calibrar.isEnabled()
    assert nombres_llamadas(s).count("calibrar") == 1


def test_microfono_guardado_que_no_esta_conectado(crear_ventana, ruta_cfg):
    contrato.guardar_config(Config(microfono="Micrófono viejo USB"), ruta_cfg)
    v, s = crear_ventana()
    assert esperar(lambda: v.combo_micro.count() > 1)
    assert v.combo_micro.currentText() == "Micrófono viejo USB (no conectado)"


# ----------------------------------------------------------------------
# Configuración
# ----------------------------------------------------------------------
def test_configuracion_se_guarda_y_se_carga(crear_ventana, ruta_cfg, appdata_temporal):
    contrato.guardar_config(Config(modo=MODO_RUIDO_Y_VOCES, nivel_voz_dbfs=-30.0), ruta_cfg)
    v, s = crear_ventana()
    i = v.combo_motor.findData(MOTOR_LIVIANO)
    v.combo_motor.setCurrentIndex(i)
    v.combo_motor.activated.emit(i)
    v.check_al_abrir.setChecked(True)
    v.sensibilidad.setValue(12)            # 6 dB
    assert esperar(lambda: contrato.cargar_config(ruta_cfg).sensibilidad_db == 6.0, 2)

    guardada = contrato.cargar_config(ruta_cfg)
    assert guardada.motor == MOTOR_LIVIANO
    assert guardada.activar_al_abrir is True
    assert guardada.modo == MODO_RUIDO_Y_VOCES
    assert guardada.nivel_voz_dbfs == -30.0

    # Una ventana nueva arranca con lo guardado.
    v2, s2 = crear_ventana()
    assert v2.combo_motor.currentData() == MOTOR_LIVIANO
    assert v2.check_al_abrir.isChecked()
    assert v2.radio_voces.isChecked()
    assert v2.sensibilidad.value() == 12
    assert v2.boton_calibrar.text() == "Volver a calibrar"
    # No se tocó la carpeta de datos por defecto.
    assert not os.path.exists(os.path.join(str(appdata_temporal), "LeptonSupress", "config.json"))


def test_configuracion_rota_arranca_con_la_de_fabrica(crear_ventana, ruta_cfg):
    with open(ruta_cfg, "w", encoding="utf-8") as f:
        f.write("{esto no es json")
    v, s = crear_ventana()
    assert v.cfg == Config()
    assert v.radio_ruido.isChecked()


def test_sensibilidad_extremos(crear_ventana):
    v, s = crear_ventana()
    v.sensibilidad.setValue(v.sensibilidad.minimum())
    assert v.cfg.sensibilidad_db == 0.0
    v.sensibilidad.setValue(v.sensibilidad.maximum())
    assert v.cfg.sensibilidad_db == 10.0


# ----------------------------------------------------------------------
# Que no se congele
# ----------------------------------------------------------------------
def test_ventana_no_se_congela_con_servicio_lento(crear_ventana):
    v, s = crear_ventana("lento", demora_metodos=1.5)
    ticks = []
    reloj = QTimer()
    reloj.timeout.connect(lambda: ticks.append(time.monotonic()))
    reloj.start(20)
    t0 = time.monotonic()
    v.encender()
    v.radio_voces.setChecked(True)
    assert v.asistente is not None
    v.asistente.done(0)
    v.apagar()
    assert time.monotonic() - t0 < 0.5      # los pedidos no esperan al servicio
    esperar(lambda: False, 1.5)
    reloj.stop()
    huecos = [b - a for a, b in zip(ticks, ticks[1:])]
    assert len(ticks) > 30
    assert max(huecos) < 0.3                # la ventana siguió respondiendo


# ----------------------------------------------------------------------
# Salida
# ----------------------------------------------------------------------
def test_salir_detiene_y_cierra_el_servicio(crear_ventana):
    v, s = crear_ventana()
    v.encender()
    assert esperar(lambda: v.situacion == "limpiando")
    terminado = []
    v.terminado.connect(lambda: terminado.append(True))
    v.salir()
    assert terminado == [True]
    nombres = nombres_llamadas(s)
    assert nombres[-2:] == ["detener", "cerrar"]
    assert s.cerrado
    assert not v.puente.vivo
    v.salir()     # dos veces no rompe nada
    assert nombres_llamadas(s).count("cerrar") == 1


# ----------------------------------------------------------------------
# Textos
# ----------------------------------------------------------------------
PROHIBIDAS = ("frame", "bypass", "gate", "dbfs", "voz" + "limpia")


def test_textos_principales_sin_jerga(crear_ventana):
    v, s = crear_ventana("motor_caido")
    v.encender()
    v.radio_voces.setChecked(True)
    esperar(lambda: v.situacion == "sin_limpiar")
    textos = []
    for w in v.findChildren(QLabel) + v.findChildren(QAbstractButton):
        textos.append(w.text())
        textos.append(w.toolTip())
    if v.asistente is not None:
        for w in v.asistente.findChildren(QLabel) + v.asistente.findChildren(QAbstractButton):
            textos.append(w.text())
        v.asistente.done(0)
    todo = " ".join(textos).lower()
    for palabra in PROHIBIDAS:
        assert palabra not in todo, palabra


def test_nombre_viejo_no_aparece_en_ningun_archivo():
    raiz = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
    lugares = [os.path.join(raiz, "lepton_supress", "ui"), os.path.join(raiz, "pruebas", "ui"),
               os.path.join(raiz, "recursos")]
    archivos = [os.path.join(raiz, "lepton_supress", "app.py"),
                os.path.join(raiz, "lepton_supress", "__main__.py")]
    for lugar in lugares:
        for base, _dirs, nombres in os.walk(lugar):
            archivos += [os.path.join(base, n) for n in nombres if n.endswith((".py", ".json", ".txt"))]
    viejo = "Voz" + "Limpia"
    for a in archivos:
        with open(a, encoding="utf-8", errors="ignore") as f:
            assert viejo.lower() not in f.read().lower(), a


# ----------------------------------------------------------------------
# Modo prueba: escucharme (probar sin micrófono virtual)
# ----------------------------------------------------------------------
JABRA = "Auriculares (Jabra Evolve2 30)"


def test_modo_prueba_sin_micrófono_virtual(crear_ventana, ruta_cfg):
    v, s = crear_ventana("sin_cable")
    v.show()
    assert esperar(lambda: v.dispositivos is not None)
    assert not v.interruptor.isEnabled()
    assert visible(v, v.panel_conexion.bloque_probar)
    assert not visible(v, v.aviso_prueba)

    v.panel_conexion.boton_probar.click()
    d = v.dialogo_probar
    assert d is not None and d.isVisible()
    textos = [r.text() for r in d.opciones]
    assert "Auriculares Jabra" in textos and "Altavoces de la PC" in textos
    assert not any("Krisp" in t for t in textos)           # nada virtual de otros programas
    assert all(not r.isChecked() for r in d.opciones)      # nada preseleccionado
    assert not d.boton_aceptar.isEnabled()
    textos_dialogo = " ".join(l.text() for l in d.findChildren(QLabel))
    assert "auriculares" in textos_dialogo and "acople" in textos_dialogo
    assert "retraso" in textos_dialogo
    assert d.elegir(JABRA)
    d.boton_aceptar.click()
    assert esperar(lambda: v.dialogo_probar is None)

    assert v.cfg.salida == JABRA
    assert contrato.cargar_config(ruta_cfg).salida == JABRA
    assert v.modo_prueba
    assert v.interruptor.isEnabled() and not v.interruptor.isChecked()   # no se enciende solo
    assert esperar(lambda: "iniciar" in nombres_llamadas(s))
    inicio = [c for c in s.llamadas if c[0] == "iniciar"][0][1]
    assert inicio.modo == MODO_APAGADO and inicio.salida == JABRA
    assert visible(v, v.aviso_prueba)
    # Cartel de ALERTA (naranja): la voz limpia no va a las llamadas.
    assert v.aviso_prueba.tipo == "alerta"
    assert v.aviso_prueba.titulo.text() == "Tu voz limpia NO está yendo a las llamadas"
    assert v.aviso_prueba.texto.text().startswith(
        "Ahora sale por «Auriculares Jabra». En Meet o Zoiper no te van a escuchar por "
        "«Lepton Supress».")
    assert "acople" in v.aviso_prueba.texto.text()
    assert v.aviso_prueba.boton.text() == "Volver al micrófono virtual"
    assert not visible(v, v.panel_conexion.bloque_probar)
    assert esperar(lambda: v.situacion == "pasa")
    assert v.etiqueta_estado.text() == "Apagado: te escuchás sin limpiar"

    v.interruptor.click()
    assert esperar(lambda: v.situacion == "limpiando")
    # Nunca "Limpiando" en verde en modo prueba.
    assert v.etiqueta_estado.text() == "Modo prueba"
    assert "CABLE Output" not in v.explicacion.text()
    assert "voz limpia" in v.explicacion.text()

    # Volver al micrófono virtual: vuelve a "Automático" y, sin cable, se detiene.
    v.aviso_prueba.boton.click()
    assert v.cfg.salida is None
    assert contrato.cargar_config(ruta_cfg).salida is None
    assert esperar(lambda: "detener" in nombres_llamadas(s))
    assert not v.interruptor.isEnabled() and not v.interruptor.isChecked()
    assert not visible(v, v.aviso_prueba)
    assert visible(v, v.panel_conexion.bloque_probar)
    assert esperar(lambda: v.situacion == "apagado")


def test_modo_prueba_con_micrófono_virtual_desde_avanzadas(crear_ventana):
    v, s = crear_ventana()
    v.show()
    assert esperar(lambda: v.situacion == "pasa")
    assert v.etiqueta_estado.text() == "Apagado: tu voz pasa sin limpiar"
    v.mostrar_avanzadas(True)
    i = v.combo_salida.findData(JABRA)
    assert i > 0
    v.combo_salida.setCurrentIndex(i)
    v.combo_salida.activated.emit(i)
    assert v.modo_prueba and visible(v, v.aviso_prueba)
    assert esperar(lambda: s.llamadas[-1][0] == "aplicar" and s.llamadas[-1][1].salida == JABRA)
    assert esperar(lambda: v.etiqueta_estado.text() == "Apagado: te escuchás sin limpiar")
    v.encender()
    assert esperar(lambda: v.situacion == "limpiando")
    assert "CABLE Output" not in v.explicacion.text()

    v.aviso_prueba.boton.click()
    assert v.cfg.salida is None and v.combo_salida.currentIndex() == 0
    assert esperar(lambda: s.llamadas[-1][0] == "aplicar" and s.llamadas[-1][1].salida is None)
    assert "detener" not in nombres_llamadas(s)              # con cable sigue andando
    assert not visible(v, v.aviso_prueba)
    assert esperar(lambda: "CABLE Output" in v.explicacion.text())


def test_probar_cancelar_no_cambia_nada(crear_ventana):
    v, s = crear_ventana("sin_cable")
    assert esperar(lambda: v.dispositivos is not None)
    d = v.abrir_probar()
    d.boton_cancelar.click()
    assert esperar(lambda: v.dialogo_probar is None)
    assert v.cfg.salida is None
    esperar(lambda: False, 0.3)
    assert "iniciar" not in nombres_llamadas(s)
    assert not v.interruptor.isEnabled()


def test_probar_desde_la_ayuda(crear_ventana):
    v, s = crear_ventana("sin_cable")
    v.show()
    assert esperar(lambda: v.dispositivos is not None)
    a = v.abrir_ayuda()
    assert visible(a, a.panel.bloque_probar)
    a.panel.boton_probar.click()
    assert v.dialogo_probar is not None
    v.dialogo_probar.reject()


def test_modo_prueba_no_sobrevive_a_cerrar_la_app(crear_ventana, ruta_cfg):
    """Desde la 1.2.1: si quedó guardada una salida que no es el micrófono virtual, al
    abrir se vuelve a "Automático" (y se guarda). Sin cable, se ve el aviso de siempre."""
    contrato.guardar_config(Config(salida=JABRA), ruta_cfg)
    v, s = crear_ventana("sin_cable")
    assert v.cfg.salida is None and not v.modo_prueba
    assert contrato.cargar_config(ruta_cfg).salida is None
    assert esperar(lambda: v.dispositivos is not None)
    esperar(lambda: False, 0.3)
    assert "iniciar" not in nombres_llamadas(s)
    assert not v.interruptor.isEnabled()


def test_salida_guardada_al_cable_se_respeta_al_abrir(crear_ventana, ruta_cfg):
    cable = "CABLE In 16ch (VB-Audio Virtual Cable)"
    contrato.guardar_config(Config(salida=cable), ruta_cfg)
    v, s = crear_ventana()
    assert v.cfg.salida == cable
    assert contrato.cargar_config(ruta_cfg).salida == cable


def test_probar_escuchandome_siempre_disponible_con_cable(crear_ventana):
    """Ida y vuelta completa desde el acceso de la tarjeta principal, con cable."""
    v, s = crear_ventana()
    v.show()
    assert esperar(lambda: v.situacion == "pasa")
    assert visible(v, v.fila_probar)
    assert not visible(v, v.panel_conexion)          # con cable no hay panel

    v.boton_probar.click()
    d = v.dialogo_probar
    assert d is not None
    textos = [r.text() for r in d.opciones]
    assert not any("CABLE" in t for t in textos)     # ni "CABLE Input" ni "CABLE In 16ch"
    assert "Auriculares Jabra" in textos
    d.elegir(JABRA)
    d.boton_aceptar.click()
    assert esperar(lambda: v.dialogo_probar is None)
    assert v.modo_prueba and visible(v, v.aviso_prueba)
    assert not visible(v, v.fila_probar)
    assert esperar(lambda: s.llamadas[-1][0] == "aplicar" and s.llamadas[-1][1].salida == JABRA)

    v.aviso_prueba.boton.click()
    assert v.cfg.salida is None
    assert esperar(lambda: s.llamadas[-1][0] == "aplicar" and s.llamadas[-1][1].salida is None)
    assert v.andando and "detener" not in nombres_llamadas(s)
    assert visible(v, v.fila_probar) and not visible(v, v.aviso_prueba)
    assert esperar(lambda: v.situacion == "pasa")
    assert v.etiqueta_estado.text() == "Apagado: tu voz pasa sin limpiar"


def test_el_cable_nunca_aparece_para_escucharse():
    from lepton_supress.contrato import Dispositivo, Dispositivos
    from lepton_supress.ui.probar import salidas_reales
    d = Dispositivos(salidas=[
        Dispositivo("CABLE Input (VB-Audio Virtual Cable)", "CABLE Input", cable_virtual=True),
        # Aunque el servicio no lo marcara como cable, se reconoce por el nombre.
        Dispositivo("CABLE In 16ch (VB-Audio Virtual Cable)", "CABLE In 16ch"),
        Dispositivo("Auriculares (Jabra Evolve2 30)", "Auriculares Jabra"),
    ], hay_cable_virtual=True)
    assert [x.nombre_corto for x in salidas_reales(d)] == ["Auriculares Jabra"]
