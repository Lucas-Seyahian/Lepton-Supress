"""
Tarjeta "Limpiar lo que escucho" de la ventana principal (ui/llamada.py).

Todo con el servicio SIMULADO de la llamada (llamada/simulado.py): ni proceso,
ni placa de sonido, ni volumen reales.
"""

import json

import pytest
from PySide6.QtWidgets import QApplication, QMessageBox

from ayudas_ui import esperar
from lepton_supress import contrato
from lepton_supress.llamada import simulado as LS
from lepton_supress.llamada.simulado import AURICULARES, CABLE, PARLANTES
from lepton_supress.ui import llamada as L
from lepton_supress.ui import simulado


class RelojFalso:
    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t

    def avanzar(self, segundos):
        self.t += segundos


@pytest.fixture
def abrir(qapp, ruta_cfg):
    from lepton_supress.ui.ventana import VentanaPrincipal
    creadas = []

    def fabrica(cfg=None, bandeja=False, servicio_llamada=None, **kw):
        if cfg is not None:
            with open(ruta_cfg, "w", encoding="utf-8") as f:
                json.dump(cfg, f)
        s = simulado.ServicioSimulado("normal", segundos_carga=0.2, segundos_hasta_falla=0.2,
                                      factor_tiempo=0.02)
        ll = servicio_llamada or LS.ServicioLlamadaSimulado()
        v = VentanaPrincipal(s, ruta_config=ruta_cfg, usar_bandeja=bandeja, intervalo_estado=0.05,
                             servicio_llamada=ll, intervalo_buscar_llamada=0.1, **kw)
        v.globos = []
        if v.bandeja is not None:
            v.bandeja.mensaje = lambda t, x, problema=False: v.globos.append((t, x, problema))
        creadas.append(v)
        return v, ll

    yield fabrica
    for v in creadas:
        v.salir()
        v.deleteLater()
    QApplication.processEvents()


def _cfg(ruta):
    return contrato.cargar_config(ruta)


def _prenderes(ll):
    return [o for o in ll.ordenes if o[0] == "prender"]


# ----------------------------------------------------------------------
# Lo básico
# ----------------------------------------------------------------------
def test_sin_servicio_de_llamada_no_hay_tarjeta(crear_ventana):
    v, _s = crear_ventana()
    assert v.tarjeta_llamada is None


def test_apagada_de_fabrica_con_sugerencias(abrir, ruta_cfg):
    v, ll = abrir()
    t = v.tarjeta_llamada
    assert esperar(lambda: t.salidas is not None)
    assert not t.interruptor.isChecked()
    assert t.situacion == "apagado"
    assert t.etiqueta_estado.text() == "Apagado"
    assert t.paso_elegido() == PARLANTES
    assert t.auriculares_elegidos() == AURICULARES
    assert f"elegí «{PARLANTES}» como parlante" in t.etiqueta_pasos.text()
    # El micrófono virtual nunca se ofrece (ni de paso ni de auriculares).
    for combo in (t.combo_paso, t.combo_aur):
        assert CABLE not in [combo.itemData(i) for i in range(combo.count())]
    assert _prenderes(ll) == []
    assert _cfg(ruta_cfg).llamada_activa is False


def test_tarjeta_debajo_de_la_del_microfono_con_avanzadas_plegadas(abrir):
    v, _ll = abrir()
    t = v.tarjeta_llamada
    capa = t.parentWidget().layout()
    assert capa.indexOf(t) > capa.indexOf(v.panel_conexion)
    assert not t.avanzadas.isVisibleTo(t)
    t.mostrar_avanzadas(True)
    assert t.avanzadas.isVisibleTo(t)


def test_prender_y_apagar(abrir, ruta_cfg):
    v, ll = abrir()
    t = v.tarjeta_llamada
    assert esperar(lambda: t.salidas is not None)
    t.interruptor.click()
    assert esperar(lambda: _prenderes(ll) == [("prender", PARLANTES, AURICULARES, "calidad", False)])
    assert esperar(lambda: t.situacion == "limpiando")
    assert t.etiqueta_estado.text() == "Limpiando"
    assert "Jabra EVOLVE 20" in t.explicacion.text()
    assert not t.combo_paso.isEnabled() and not t.combo_aur.isEnabled()
    assert t.combo_paso.toolTip() == L.T_CAMBIAR_APAGADO
    cfg = _cfg(ruta_cfg)
    assert (cfg.llamada_activa, cfg.llamada_paso, cfg.llamada_auriculares) == \
        (True, PARLANTES, AURICULARES)
    t.interruptor.click()
    assert esperar(lambda: ll.ordenes[-1] == ("apagar",))
    assert esperar(lambda: t.situacion == "apagado")
    assert t.combo_paso.isEnabled()
    cfg = _cfg(ruta_cfg)
    assert cfg.llamada_activa is False and cfg.llamada_paso == PARLANTES   # la elección queda


def test_el_microfono_no_se_entera(abrir):
    """Prender y apagar lo que escucho no le manda nada al servicio del micrófono."""
    v, ll = abrir()
    t = v.tarjeta_llamada
    assert esperar(lambda: t.salidas is not None and v.dispositivos is not None)
    servicio = v.puente.servicio if hasattr(v.puente, "servicio") else v.puente._servicio
    esperar(lambda: False, 0.3)
    antes = [c[0] for c in servicio.llamadas if c[0] not in ("estado", "listar_dispositivos")]
    t.prender()
    assert esperar(lambda: t.situacion == "limpiando")
    t.apagar()
    esperar(lambda: False, 0.3)
    assert [c[0] for c in servicio.llamadas
            if c[0] not in ("estado", "listar_dispositivos")] == antes


def test_se_prende_sola_al_abrir_si_la_dejo_prendida(abrir):
    v, ll = abrir({"llamada_activa": True, "llamada_paso": PARLANTES,
                   "llamada_auriculares": AURICULARES, "llamada_motor": "liviano"})
    t = v.tarjeta_llamada
    assert t.interruptor.isChecked()
    assert esperar(lambda: t.situacion == "limpiando")
    assert _prenderes(ll) == [("prender", PARLANTES, AURICULARES, "liviano", False)]
    assert t.combo_motor.currentData() == "liviano"


def test_config_vieja_sin_los_campos_nuevos(tmp_path):
    ruta = tmp_path / "vieja.json"
    ruta.write_text(json.dumps({"microfono": None, "modo": "ruido", "motor": "liviano"}),
                    encoding="utf-8")
    cfg = contrato.cargar_config(str(ruta))
    assert (cfg.llamada_activa, cfg.llamada_paso, cfg.llamada_auriculares, cfg.llamada_motor) == \
        (False, None, None, contrato.MOTOR_CALIDAD)
    ruta.write_text(json.dumps({"llamada_activa": "si", "llamada_paso": "",
                                "llamada_auriculares": 3, "llamada_motor": "otro"}),
                    encoding="utf-8")
    cfg = contrato.cargar_config(str(ruta))
    assert (cfg.llamada_activa, cfg.llamada_paso, cfg.llamada_auriculares, cfg.llamada_motor) == \
        (False, None, None, contrato.MOTOR_CALIDAD)


def test_elegir_otro_parlante_de_paso_y_auriculares(abrir, ruta_cfg):
    v, ll = abrir()
    t = v.tarjeta_llamada
    assert esperar(lambda: t.salidas is not None)
    i = t.combo_paso.findData(LS.MONITOR)
    assert i >= 0
    t.combo_paso.setCurrentIndex(i)
    t.combo_paso.activated.emit(i)
    assert _cfg(ruta_cfg).llamada_paso == LS.MONITOR
    assert LS.MONITOR not in [t.combo_aur.itemData(k) for k in range(t.combo_aur.count())]
    assert f"«{LS.MONITOR}»" in t.etiqueta_pasos.text()


def test_actualizar_lista(abrir):
    v, ll = abrir()
    t = v.tarjeta_llamada
    assert esperar(lambda: t.salidas is not None)
    n = ll.listados
    t.boton_actualizar.click()
    assert esperar(lambda: ll.listados > n)


# ----------------------------------------------------------------------
# Aparatos que se desconectan
# ----------------------------------------------------------------------
def test_se_desconectan_los_auriculares_y_vuelve_sola(abrir, ruta_cfg):
    v, ll = abrir({"llamada_activa": True, "llamada_paso": PARLANTES,
                   "llamada_auriculares": AURICULARES}, bandeja=True)
    t = v.tarjeta_llamada
    assert esperar(lambda: t.situacion == "limpiando")
    jabra = next(s for s in ll.salidas if s.nombre == AURICULARES)
    ll.desconectar(AURICULARES, "auriculares")
    assert esperar(lambda: t.situacion == "esperando")
    assert "Esperando tus auriculares" in t.etiqueta_estado.text()
    assert t.interruptor.isChecked()                     # sigue "prendida" (lo que eligió)
    assert v.globos and v.globos[-1][0] == L.GLOBO_DESCONECTADO_TITULO
    n = len(_prenderes(ll))
    esperar(lambda: False, 0.4)
    assert len(_prenderes(ll)) == n                      # sin los auriculares no insiste
    ll.conectar(jabra)
    assert esperar(lambda: t.situacion == "limpiando", 5)
    cfg = _cfg(ruta_cfg)
    assert (cfg.llamada_activa, cfg.llamada_paso, cfg.llamada_auriculares) == \
        (True, PARLANTES, AURICULARES)                   # la elección no cambió


def test_si_al_abrir_faltan_los_auriculares_espera_y_arranca_cuando_aparecen(abrir):
    ll = LS.ServicioLlamadaSimulado()
    jabra = next(s for s in ll.salidas if s.nombre == AURICULARES)
    ll.desconectar(AURICULARES)
    v, _ = abrir({"llamada_activa": True, "llamada_paso": PARLANTES,
                  "llamada_auriculares": AURICULARES}, servicio_llamada=ll)
    t = v.tarjeta_llamada
    assert esperar(lambda: t.situacion == "esperando")
    assert t.combo_aur.currentText() == L.T_NO_CONECTADO.format(nombre=AURICULARES)
    assert _prenderes(ll) == []
    ll.conectar(jabra)
    assert esperar(lambda: t.situacion == "limpiando", 5)


def test_con_bandeja_durante_la_espera_del_arranque_no_avisa(abrir):
    ll = LS.ServicioLlamadaSimulado()
    jabra = next(s for s in ll.salidas if s.nombre == AURICULARES)
    ll.desconectar(AURICULARES)
    reloj = RelojFalso()
    v, _ = abrir({"llamada_activa": True, "llamada_paso": PARLANTES,
                  "llamada_auriculares": AURICULARES}, bandeja=True, servicio_llamada=ll,
                 arranque_bandeja=True, segundos_espera_inicio=10, reloj=reloj)
    t = v.tarjeta_llamada
    assert esperar(lambda: t.salidas is not None)
    esperar(lambda: False, 0.3)
    assert t.situacion == "preparando" and v.globos == []
    reloj.avanzar(10)                    # terminó la espera: ahora sí avisa
    assert esperar(lambda: t.situacion == "esperando", 5)
    assert v.globos and v.globos[-1][0] == L.GLOBO_FALTAN_TITULO
    ll.conectar(jabra)
    assert esperar(lambda: t.situacion == "limpiando", 5)


def test_con_bandeja_si_estan_los_aparatos_arranca_durante_la_espera(abrir):
    reloj = RelojFalso()
    v, ll = abrir({"llamada_activa": True, "llamada_paso": PARLANTES,
                   "llamada_auriculares": AURICULARES}, bandeja=True,
                  arranque_bandeja=True, segundos_espera_inicio=10, reloj=reloj)
    t = v.tarjeta_llamada
    assert esperar(lambda: t.situacion == "limpiando")
    assert v.globos == [] and not v.isVisible()


# ----------------------------------------------------------------------
# Errores
# ----------------------------------------------------------------------
def test_error_con_reintentar(abrir):
    ll = LS.ServicioLlamadaSimulado()
    ll.error_al_prender = "No se pudo (prueba)."
    v, _ = abrir(servicio_llamada=ll)
    t = v.tarjeta_llamada
    assert esperar(lambda: t.salidas is not None)
    t.prender()
    assert esperar(lambda: t.situacion == "error")
    assert t.aviso_error.isVisibleTo(t)
    assert t.aviso_error.texto.text() == "No se pudo (prueba)."
    assert t.aviso_error.boton.text() == L.T_REINTENTAR
    n = len(_prenderes(ll))
    esperar(lambda: False, 0.4)
    assert len(_prenderes(ll)) == n                      # un error de verdad no se reintenta solo
    ll.error_al_prender = None
    t.aviso_error.boton.click()
    assert esperar(lambda: t.situacion == "limpiando")
    assert not t.aviso_error.isVisibleTo(t)


def test_mismo_aparato_no_se_puede(abrir):
    v, ll = abrir({"llamada_paso": AURICULARES, "llamada_auriculares": AURICULARES})
    t = v.tarjeta_llamada
    assert esperar(lambda: t.salidas is not None)
    # La lista de auriculares ya no ofrece el parlante de paso (queda "elegido" igual: se avisa).
    assert t.prender() is False
    assert _prenderes(ll) == []
    assert t.situacion == "error" and t.aviso_error.texto.text()
    assert not t.interruptor.isChecked()


def test_avisos_y_silenciar_de_nuevo(abrir):
    v, ll = abrir()
    t = v.tarjeta_llamada
    assert esperar(lambda: t.salidas is not None)
    t.prender()
    ll.avisos = ["Alguien le subió el volumen."]
    ll.silencio_quitado = True
    assert esperar(lambda: t.aviso_alerta.isVisibleTo(t))
    assert t.aviso_alerta.boton.text() == L.T_SILENCIAR
    t.aviso_alerta.boton.click()
    assert esperar(lambda: ("silenciar",) in ll.ordenes)


def test_aviso_de_caida_se_puede_cerrar(abrir):
    v, ll = abrir()
    t = v.tarjeta_llamada
    assert esperar(lambda: t.salidas is not None)
    t.prender()
    ll.aviso_info = "La parte que limpia lo que escuchás se cerró de golpe y la volví a abrir."
    assert esperar(lambda: t.aviso_info.isVisibleTo(t))
    t.aviso_info.boton.click()
    esperar(lambda: False, 0.3)
    assert not t.aviso_info.isVisibleTo(t)


# ----------------------------------------------------------------------
# Opciones avanzadas
# ----------------------------------------------------------------------
def test_motor_se_guarda_y_sin_limpiar_no(abrir, ruta_cfg):
    v, ll = abrir()
    t = v.tarjeta_llamada
    assert esperar(lambda: t.salidas is not None)
    t.prender()
    assert esperar(lambda: t.situacion == "limpiando")
    i = t.combo_motor.findData("liviano")
    t.combo_motor.setCurrentIndex(i)
    t.combo_motor.activated.emit(i)
    assert esperar(lambda: ("motor", "liviano") in ll.ordenes)
    assert _cfg(ruta_cfg).llamada_motor == "liviano"
    t.check_sin_limpiar.setChecked(True)
    assert esperar(lambda: ("sin_limpiar", True) in ll.ordenes)
    assert esperar(lambda: t.situacion == "comparar")
    assert "Datos técnicos" in t.etiqueta_tecnica.text()
    cfg = json.load(open(ruta_cfg, encoding="utf-8"))
    assert "sin_limpiar" not in json.dumps(cfg)


def test_datos_tecnicos_mientras_limpia(abrir):
    v, ll = abrir()
    t = v.tarjeta_llamada
    assert esperar(lambda: t.salidas is not None)
    assert t.etiqueta_tecnica.text() == L.T_TECNICO_APAGADO
    t.prender()
    assert esperar(lambda: "ms de proceso por cuadro" in t.etiqueta_tecnica.text())
    assert "3,9" in t.etiqueta_tecnica.text()


# ----------------------------------------------------------------------
# Reglas cruzadas con "Probar escuchándome"
# ----------------------------------------------------------------------
PARLANTES_MIC = "Altavoces (Realtek(R) Audio)"     # la misma salida en el servicio del micrófono


def test_el_paso_no_puede_ser_la_salida_de_probar_escuchandome(abrir):
    v, ll = abrir()
    t = v.tarjeta_llamada
    assert esperar(lambda: t.salidas is not None and v.dispositivos is not None)
    i = v.combo_salida.findData(PARLANTES_MIC)        # modo prueba (no se guarda al cerrar)
    v.combo_salida.setCurrentIndex(i)
    v.combo_salida.activated.emit(i)
    assert v.modo_prueba
    assert t.prender() is False
    assert _prenderes(ll) == []
    assert "Probar escuchándome" in t.aviso_error.texto.text()
    assert "Volver al micrófono virtual" in t.aviso_error.texto.text()


def test_con_la_llamada_prendida_probar_no_ofrece_el_paso(abrir):
    v, ll = abrir()
    t = v.tarjeta_llamada
    assert esperar(lambda: t.salidas is not None and v.dispositivos is not None)
    t.prender()
    assert esperar(lambda: t.situacion == "limpiando")
    d = v.abrir_probar()
    try:
        assert d.nota_paso is not None
        assert PARLANTES_MIC not in [r.property("nombre") for r in d.opciones]
    finally:
        d.reject()


def test_con_la_llamada_prendida_no_se_puede_elegir_el_paso_como_salida(abrir):
    v, ll = abrir()
    t = v.tarjeta_llamada
    assert esperar(lambda: t.salidas is not None and v.dispositivos is not None)
    t.prender()
    assert esperar(lambda: t.situacion == "limpiando")
    i = v.combo_salida.findData(PARLANTES_MIC)
    assert i >= 0
    v.combo_salida.setCurrentIndex(i)
    v.combo_salida.activated.emit(i)
    assert v.cfg.salida != PARLANTES_MIC
    assert not v.nota_salida.isHidden()


# ----------------------------------------------------------------------
# Bandeja y salir
# ----------------------------------------------------------------------
def test_item_de_la_bandeja(abrir, ruta_cfg):
    v, ll = abrir(bandeja=True)
    t = v.tarjeta_llamada
    assert esperar(lambda: t.salidas is not None)
    textos = [a.text() for a in v.bandeja.menu.actions() if a.text()]
    assert L.TITULO in textos
    assert textos.index(L.TITULO) < textos.index("Mi micrófono")
    accion = v.bandeja.accion_llamada
    assert accion.isCheckable() and not accion.isChecked()
    accion.trigger()
    assert esperar(lambda: t.situacion == "limpiando")
    assert accion.isChecked() and t.interruptor.isChecked()
    accion.trigger()
    assert esperar(lambda: t.situacion == "apagado")
    assert not accion.isChecked()
    assert _cfg(ruta_cfg).llamada_activa is False


def test_salir_con_la_llamada_prendida_avisa_y_se_puede_cancelar(abrir, ruta_cfg):
    v, ll = abrir(bandeja=True)
    t = v.tarjeta_llamada
    assert esperar(lambda: t.salidas is not None)
    t.prender()
    assert esperar(lambda: t.situacion == "limpiando")
    v.bandeja.pedir_salir.emit()
    caja = v.dialogo_salir
    assert caja is not None and not v._saliendo
    assert caja.windowTitle() == L.SALIR_TITULO
    assert f"«{PARLANTES}»" in caja.text()
    assert caja.boton_si.text() == L.SALIR_SI and caja.boton_no.text() == L.SALIR_NO
    caja.boton_no.click()
    assert esperar(lambda: v.dialogo_salir is None)
    assert not v._saliendo and t.situacion == "limpiando"
    v.bandeja.pedir_salir.emit()
    terminado = []
    v.terminado.connect(lambda: terminado.append(True))
    v.dialogo_salir.boton_si.click()
    assert esperar(lambda: terminado)
    assert ll.cerrado
    assert _cfg(ruta_cfg).llamada_activa is True       # al volver a abrir, se prende sola


def test_salir_con_la_llamada_apagada_no_pregunta(abrir):
    v, ll = abrir(bandeja=True)
    terminado = []
    v.terminado.connect(lambda: terminado.append(True))
    v.bandeja.pedir_salir.emit()
    assert v.dialogo_salir is None
    assert esperar(lambda: terminado)


def test_cerrar_la_ventana_con_la_x_no_pregunta(abrir):
    v, ll = abrir(bandeja=True)
    t = v.tarjeta_llamada
    assert esperar(lambda: t.salidas is not None)
    t.prender()
    assert esperar(lambda: t.situacion == "limpiando")
    v.show()
    v.close()
    assert v.dialogo_salir is None and not v._saliendo
    assert t.situacion == "limpiando"


def test_salir_desde_afuera_no_pregunta(abrir):
    """El instalador cierra la app con --salir: ahí no puede haber preguntas."""
    v, ll = abrir(bandeja=True)
    t = v.tarjeta_llamada
    assert esperar(lambda: t.salidas is not None)
    t.prender()
    assert esperar(lambda: t.situacion == "limpiando")
    v.salir()
    assert v.dialogo_salir is None and ll.cerrado


def test_salir_avisa_tambien_si_se_limpia_el_microfono(abrir):
    """Con el micrófono limpiando hacia el micrófono virtual, "Salir" avisa; con las dos
    funciones prendidas, un solo aviso con los dos textos."""
    v, ll = abrir(bandeja=True)
    t = v.tarjeta_llamada
    assert esperar(lambda: t.salidas is not None and v.dispositivos is not None)
    v.encender()
    assert esperar(lambda: v.situacion == "limpiando")
    v.bandeja.pedir_salir.emit()
    caja = v.dialogo_salir
    assert caja is not None
    assert caja.text() == ("Si salís, en Meet o Zoiper no te van a escuchar por «CABLE Output» "
                           "hasta que vuelvas a abrirlo.")
    assert caja.boton_si.text() == "Salir igual" and caja.boton_no.text() == "Cancelar"
    caja.boton_no.click()
    assert esperar(lambda: v.dialogo_salir is None)
    t.prender()
    assert esperar(lambda: t.situacion == "limpiando")
    v.bandeja.pedir_salir.emit()
    caja = v.dialogo_salir
    partes = caja.text().split("\n\n")
    assert len(partes) == 2
    assert partes[0].startswith("Si salís, en Meet o Zoiper")
    assert partes[1] == L.SALIR_TEXTO.format(paso=PARLANTES)
    caja.boton_no.click()
    assert esperar(lambda: v.dialogo_salir is None)


def test_al_abrir_pide_devolver_el_sonido_pendiente_antes_de_prender(abrir):
    v, ll = abrir({"llamada_activa": True, "llamada_paso": PARLANTES,
                   "llamada_auriculares": AURICULARES})
    t = v.tarjeta_llamada
    assert esperar(lambda: t.situacion == "limpiando")
    assert ("restaurar",) in ll.ordenes
    assert ll.ordenes.index(("restaurar",)) < ll.ordenes.index(_prenderes(ll)[0])


def test_plegable_de_aparatos(abrir):
    # Sin aparatos elegidos todavía: viene abierto.
    v, ll = abrir()
    t = v.tarjeta_llamada
    assert esperar(lambda: t.salidas is not None)
    assert t.boton_aparatos.text() == "Elegir parlante y auriculares"
    assert t.aparatos.isVisibleTo(t)
    assert t.combo_paso.isVisibleTo(t) and t.etiqueta_pasos.isVisibleTo(t)
    # Prendida: el aviso de que hay que apagar para cambiar se ve, no solo al pasar el mouse.
    t.prender()
    assert esperar(lambda: t.situacion == "limpiando")
    assert t.etiqueta_bloqueado.isVisibleTo(t)
    assert t.etiqueta_bloqueado.text() == ("Para cambiar de aparato, primero apagá «Limpiar lo "
                                           "que escucho».")
    # El interruptor, el estado y el medidor siguen afuera del plegable.
    for w in (t.interruptor, t.etiqueta_estado):
        assert not t.aparatos.isAncestorOf(w)
    t.mostrar_aparatos(False)
    esperar(lambda: False, 0.3)
    assert not t.aparatos.isVisibleTo(t)          # si la persona lo cierra, no insiste
    t.apagar()
    assert esperar(lambda: t.situacion == "apagado")
    assert not t.etiqueta_bloqueado.isVisibleTo(t)


def test_plegable_cerrado_si_los_aparatos_estan_bien(abrir):
    v, ll = abrir({"llamada_paso": PARLANTES, "llamada_auriculares": AURICULARES})
    t = v.tarjeta_llamada
    assert esperar(lambda: t.salidas is not None)
    esperar(lambda: False, 0.3)
    assert not t.aparatos.isVisibleTo(t)
    t.mostrar_aparatos(True)
    assert t.aparatos.isVisibleTo(t)


def test_plegable_se_abre_si_falta_un_aparato(abrir):
    ll = LS.ServicioLlamadaSimulado()
    ll.desconectar(AURICULARES)
    v, _ = abrir({"llamada_activa": True, "llamada_paso": PARLANTES,
                  "llamada_auriculares": AURICULARES}, servicio_llamada=ll)
    t = v.tarjeta_llamada
    assert esperar(lambda: t.situacion == "esperando")
    assert t.aparatos.isVisibleTo(t)


def test_texto_del_icono_de_la_bandeja_con_lo_que_escucho(abrir):
    v, ll = abrir(bandeja=True)
    t = v.tarjeta_llamada
    assert esperar(lambda: t.salidas is not None)
    assert esperar(lambda: v.bandeja.icono.toolTip().endswith(" · Lo que escucho: apagado"))
    t.prender()
    assert esperar(lambda: v.bandeja.icono.toolTip().endswith(" · Lo que escucho: limpiando"))
    assert len(v.bandeja.icono.toolTip()) <= 127


def test_textos_de_la_tarjeta():
    assert L.T_PASO == "Parlante que elegís en Meet o Zoiper"
    assert L.T_AURICULARES == "Dónde escuchás la llamada limpia (tus auriculares)"
    assert L.T_PASO_AYUDA == (
        "Elegí este mismo nombre como parlante (salida de audio) en Meet o Zoiper. Mientras "
        "esto esté prendido no va a sonar: la llamada te llega limpia a tus auriculares.")


def test_el_nombre_viejo_no_aparece_en_la_funcion_nueva():
    import inspect
    from lepton_supress.llamada import cliente, estado, trabajador
    from lepton_supress.ui import puente_llamada
    viejo = ("Voz" + "Limpia").lower()
    for modulo in (L, cliente, estado, trabajador, puente_llamada, LS):
        assert viejo not in inspect.getsource(modulo).lower(), modulo.__name__


# ----------------------------------------------------------------------
# app.py
# ----------------------------------------------------------------------
def test_app_elige_el_servicio_de_la_llamada(monkeypatch, registro_de_pruebas):
    from lepton_supress import app
    from lepton_supress.llamada.cliente import ClienteLlamada
    s = app.crear_servicio_llamada(simulado=True)
    assert isinstance(s, LS.ServicioLlamadaSimulado)
    # App instalada de PRUEBA: proceso de verdad pero con aparatos simulados y marca propia.
    monkeypatch.setenv(LS.VARIABLE_PRUEBAS, "1")
    s = app.crear_servicio_llamada(simulado=False)
    assert isinstance(s, ClienteLlamada)
    assert s._opciones.fabrica_backend is LS.fabrica_backend_simulado
    assert s._opciones.fabrica_api is LS.fabrica_api_simulada
    assert s._opciones.ruta_marca.endswith("silencio_pendiente_simulado.json")
    # Sin la variable del registro, la de la llamada sola no vale: el de verdad.
    monkeypatch.delenv("LEPTON_SUPRESS_REGISTRO_PRUEBAS")
    s = app.crear_servicio_llamada(simulado=False)
    assert isinstance(s, ClienteLlamada)
    assert s._opciones.fabrica_backend is None and s._opciones.fabrica_api is None
    s.cerrar()


def test_app_al_abrir_borra_descargas_viejas(temp_propio):
    import os
    from lepton_supress import actualizaciones, app
    vieja = temp_propio / (actualizaciones.PREFIJO_CARPETA + "abc")
    vieja.mkdir()
    (vieja / "LeptonSupress-Actualizacion-1.1.0.exe").write_bytes(b"x")
    otra = temp_propio / "otra-cosa"
    otra.mkdir()
    app.limpiar_descargas_viejas_en_segundo_plano()
    assert esperar(lambda: not vieja.exists(), 5)
    assert otra.exists()
    assert os.path.isdir(temp_propio)
