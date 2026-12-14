"""Ventana de prueba en modo sin pantalla (offscreen), con todo FALSO."""

import os

from falsos_llamada import (AIRPODS, CABLE, JABRA, NVIDIA, REALTEK, ApiVolumenFalsa, BackendFalso,
                            CadenaFalsa, FabricaFalsa, esperar, salidas_tipicas)
from lepton_supress.contrato import MOTOR_CALIDAD, MOTOR_LIVIANO
from lepton_supress.llamada import ventana as V
from lepton_supress.llamada.sesion import SesionLlamada


def _ventana(tmp_path, qapp, api=None, salidas=None):
    b = BackendFalso(salidas if salidas is not None else salidas_tipicas())
    api = api if api is not None else ApiVolumenFalsa({s.nombre: False for s in b.salidas})
    fab = FabricaFalsa(CadenaFalsa())
    s = SesionLlamada(b, api, fabrica_cadena=fab, ruta_marca=str(tmp_path / "marca.json"),
                      usar_mmcss=False)
    v = V.VentanaPrueba(s)
    v.show()
    qapp.processEvents()
    return b, api, fab, s, v


def _items(combo):
    return [combo.itemData(i) for i in range(combo.count())]


def test_titulo_listas_y_pasos(tmp_path, qapp):
    b, api, fab, s, v = _ventana(tmp_path, qapp)
    assert v.windowTitle() == "Lepton Supress – Prueba: limpiar lo que escucho"
    assert v.combo_paso.currentData() == REALTEK                  # sugiere los internos
    assert CABLE not in _items(v.combo_paso) and NVIDIA not in _items(v.combo_paso)
    aur = _items(v.combo_aur)
    assert REALTEK not in aur and CABLE not in aur and NVIDIA not in aur
    assert v.combo_aur.currentData() == AIRPODS                   # la predeterminada
    assert "1) En Meet o Zoiper elegí como parlante «Altavoces (Realtek(R) Audio)»." in v.lbl_pasos.text()
    assert "3) Si no escuchás nada, apagá el interruptor" in v.lbl_pasos.text()
    assert v.lbl_estado.text() == V.E_APAGADO
    v.close()


def test_cambiar_el_paso_saca_ese_aparato_de_los_auriculares(tmp_path, qapp):
    b, api, fab, s, v = _ventana(tmp_path, qapp)
    v.combo_paso.setCurrentIndex(v.combo_paso.findData(JABRA))
    assert JABRA not in _items(v.combo_aur)
    assert REALTEK in _items(v.combo_aur)
    assert f"«{JABRA}»" in v.lbl_pasos.text()
    v.close()


def test_prender_apagar_y_cerrar_restaura_el_silencio(tmp_path, qapp):
    b, api, fab, s, v = _ventana(tmp_path, qapp)
    v.combo_aur.setCurrentIndex(v.combo_aur.findData(JABRA))
    v.radio_liviano.setChecked(True)
    v.interruptor.setChecked(True)            # setChecked emite toggled
    assert s.camino.activo
    assert api.estados[REALTEK] is True
    assert not v.combo_paso.isEnabled() and not v.combo_aur.isEnabled()
    assert esperar(lambda: (v._refrescar(), not s.camino.medidas().preparando)[1])
    v._refrescar()
    assert v.lbl_estado.text() == V.E_LIMPIANDO
    assert fab.pedidos[-1][1] == MOTOR_LIVIANO
    assert "no (es normal si nadie está hablando" in v.lbl_llega.text()
    # comparar sin limpiar
    v.chk_sin_limpiar.setChecked(True)
    v._refrescar()
    assert v.lbl_estado.text() == V.E_SIN_LIMPIAR
    assert s.camino.sin_limpiar
    # apagar
    v.interruptor.setChecked(False)
    assert not s.camino.activo and api.estados[REALTEK] is False
    assert v.combo_paso.isEnabled()
    # prender de nuevo y cerrar la ventana: todo vuelve a como estaba
    v.interruptor.setChecked(True)
    assert api.estados[REALTEK] is True
    v.close()
    assert api.estados[REALTEK] is False and b.cerrado and not s.camino.activo


def test_motor_se_puede_cambiar_prendido(tmp_path, qapp):
    b, api, fab, s, v = _ventana(tmp_path, qapp)
    assert v.motor_elegido() == MOTOR_CALIDAD
    v.interruptor.setChecked(True)
    v.radio_liviano.setChecked(True)
    assert esperar(lambda: len(fab.pedidos) >= 2)
    assert [p[1] for p in fab.pedidos[:2]] == [MOTOR_CALIDAD, MOTOR_LIVIANO]
    v.close()


def test_error_al_abrir_vuelve_el_interruptor_y_avisa(tmp_path, qapp):
    b, api, fab, s, v = _ventana(tmp_path, qapp)
    b.falla_salida = "ocupado por otro programa"
    v.interruptor.setChecked(True)
    assert not v.interruptor.isChecked()
    assert v.aviso_error.isVisible()
    assert "No pude abrir tus auriculares" in v.aviso_error.texto.text()
    assert api.cambios == []
    v.close()


def test_sin_parlante_de_paso_no_prende(tmp_path, qapp):
    salidas = [s for s in salidas_tipicas() if s.nombre in (JABRA,)]
    b, api, fab, s, v = _ventana(tmp_path, qapp, salidas=salidas)
    v.combo_paso.setCurrentIndex(-1)
    v.interruptor.setChecked(True)
    assert not v.interruptor.isChecked() and not s.camino.activo
    assert "Elegí el parlante de paso." in v.aviso_error.texto.text()
    v.close()


def test_aviso_cuando_le_sacan_el_silencio(tmp_path, qapp):
    b, api, fab, s, v = _ventana(tmp_path, qapp)
    v.interruptor.setChecked(True)
    api.estados[REALTEK] = False
    v._revisar_silencio()
    v._refrescar()
    assert v.aviso_alerta.isVisible()
    assert "le sacó el silencio" in v.aviso_alerta.texto.text()
    assert v.aviso_alerta.boton.text() == V.T_SILENCIAR_DE_NUEVO
    v.aviso_alerta.boton.click()
    assert api.estados[REALTEK] is True
    v.close()


def test_guardar_informe_muestra_donde_quedo(tmp_path, qapp, appdata_temporal):
    b, api, fab, s, v = _ventana(tmp_path, qapp)
    ruta = v.guardar_informe()
    assert ruta and os.path.exists(ruta)
    assert ruta.startswith(str(appdata_temporal))
    assert v.lbl_informe.text() == f"Quedó en: {ruta}"
    v.close()


def test_restaura_al_abrir_si_quedo_pendiente(tmp_path, qapp):
    from lepton_supress.llamada.silencio import GuardiaSilencio
    api = ApiVolumenFalsa({REALTEK: False, JABRA: False})
    GuardiaSilencio(api, str(tmp_path / "marca.json")).silenciar(REALTEK)   # "se cayó"
    b, api, fab, s, v = _ventana(tmp_path, qapp, api=api)
    assert api.estados[REALTEK] is False
    assert v.aviso_info.isVisible() and "devolví el sonido" in v.aviso_info.titulo.text()
    v.close()


def test_sin_sugerencia_clara_la_persona_elige(tmp_path, qapp):
    from falsos_llamada import MONITOR, PROPIEDADES_TIPICAS, prop
    props = {**PROPIEDADES_TIPICAS, MONITOR: prop(1, True)}      # dos parlantes internos
    b = BackendFalso(salidas_tipicas())
    api = ApiVolumenFalsa({x.nombre: False for x in b.salidas}, propiedades=props)
    s = SesionLlamada(b, api, fabrica_cadena=FabricaFalsa(CadenaFalsa()),
                      ruta_marca=str(tmp_path / "marca.json"), usar_mmcss=False)
    v = V.VentanaPrueba(s)
    v.show()
    qapp.processEvents()
    assert v.combo_paso.currentIndex() == -1
    assert v.combo_paso.placeholderText() == V.T_ELEGI
    assert v.lbl_sin_sugerencia.isVisible()
    assert V.T_SIN_PASO in v.lbl_pasos.text()
    assert "Realtek" not in v.lbl_pasos.text()
    i = v.combo_paso.findData(REALTEK)
    assert v.combo_paso.itemData(i, V.Qt.ToolTipRole).startswith("parlantes · interna de la PC")
    v.combo_paso.setCurrentIndex(i)
    assert f"«{REALTEK}»" in v.lbl_pasos.text()
    v.close()