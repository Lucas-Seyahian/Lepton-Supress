"""Listado y elección de dispositivos con listas simuladas (sin placa de sonido)."""

from lepton_supress.audio.dispositivos import (MENSAJE_FALTA_CABLE, DispositivoCrudo,
                                               armar_listado, elegir_microfono, elegir_salida,
                                               nombre_corto)
from falsos_audio import (AIRPODS_MIC, AIRPODS_SAL, CABLE_IN, CABLE_OUT, JABRA_MIC, NVIDIA_MIC,
                          NVIDIA_SAL, REALTEK_MIC, REALTEK_SAL, SYNCMASTER, lista_esta_pc)


def _por_nombre(lista):
    return {d.nombre: d for d in lista}


def test_listado_esta_pc_sin_cable():
    ls = armar_listado(lista_esta_pc())
    mics = _por_nombre(ls.microfonos)
    sals = _por_nombre(ls.salidas)
    assert len(ls.microfonos) == 4 and len(ls.salidas) == 5
    assert ls.hay_cable_virtual is False
    assert mics[NVIDIA_MIC].virtual_de_terceros and mics[NVIDIA_MIC].predeterminado
    assert sals[NVIDIA_SAL].virtual_de_terceros
    assert not mics[JABRA_MIC].virtual_de_terceros and not mics[JABRA_MIC].cable_virtual
    assert mics[JABRA_MIC].nombre_corto == "Jabra EVOLVE 20 MS"
    assert sals[SYNCMASTER].nombre_corto == "SyncMaster"
    assert sals[AIRPODS_SAL].predeterminado


def test_listado_con_cable():
    ls = armar_listado(lista_esta_pc(con_cable=True))
    assert ls.hay_cable_virtual
    assert _por_nombre(ls.salidas)[CABLE_IN].cable_virtual
    assert _por_nombre(ls.microfonos)[CABLE_OUT].cable_virtual
    assert not _por_nombre(ls.salidas)[CABLE_IN].virtual_de_terceros


def test_sin_duplicados_ni_loopback():
    crudos = lista_esta_pc() + [
        DispositivoCrudo(40, REALTEK_MIC, 2, 0),                       # repetido
        DispositivoCrudo(41, "Altavoces (Realtek(R) Audio) [Loopback]", 2, 0),
    ]
    ls = armar_listado(crudos)
    nombres = [d.nombre for d in ls.microfonos]
    assert nombres.count(REALTEK_MIC) == 1
    assert not any("Loopback" in n for n in nombres)


def test_krisp_es_de_terceros():
    crudos = [DispositivoCrudo(1, "Micrófono (Krisp Microphone)", 1, 0, pred_entrada=True),
              DispositivoCrudo(2, REALTEK_MIC, 2, 0)]
    ls = armar_listado(crudos)
    assert ls.microfonos[0].virtual_de_terceros
    assert elegir_microfono(crudos, None).dispositivo.nombre == REALTEK_MIC


# ---------------------------------------------------------------- micrófono
def test_mic_predeterminado_nvidia_se_saltea():
    e = elegir_microfono(lista_esta_pc(), None)
    assert e.dispositivo.nombre == JABRA_MIC and e.aviso is None and e.error is None


def test_mic_predeterminado_fisico_se_respeta():
    e = elegir_microfono(lista_esta_pc(pred_mic=REALTEK_MIC), None)
    assert e.dispositivo.nombre == REALTEK_MIC


def test_mic_sin_jabra_no_elige_airpods_manos_libres():
    e = elegir_microfono(lista_esta_pc(sin=(JABRA_MIC,)), None)
    assert e.dispositivo.nombre == REALTEK_MIC


def test_mic_solo_airpods_se_usa_si_no_hay_otro():
    e = elegir_microfono(lista_esta_pc(sin=(JABRA_MIC, REALTEK_MIC)), None)
    assert e.dispositivo.nombre == AIRPODS_MIC


def test_mic_predeterminado_cable_se_saltea():
    e = elegir_microfono(lista_esta_pc(con_cable=True, pred_mic=CABLE_OUT), None)
    assert e.dispositivo.nombre == JABRA_MIC


def test_mic_cable_output_nunca_aunque_lo_pidan():
    e = elegir_microfono(lista_esta_pc(con_cable=True), CABLE_OUT)
    assert e.dispositivo.nombre == JABRA_MIC
    assert e.aviso and "virtual" in e.aviso


def test_mic_elegido_a_mano_se_respeta_aunque_sea_de_terceros():
    assert elegir_microfono(lista_esta_pc(), NVIDIA_MIC).dispositivo.nombre == NVIDIA_MIC
    assert elegir_microfono(lista_esta_pc(), REALTEK_MIC).dispositivo.nombre == REALTEK_MIC


def test_mic_guardado_desenchufado_cae_a_regla_y_avisa():
    e = elegir_microfono(lista_esta_pc(sin=(JABRA_MIC,)), JABRA_MIC)
    assert e.dispositivo.nombre == REALTEK_MIC
    assert "Jabra EVOLVE 20 MS" in e.aviso


def test_mic_usb_con_otro_numero_se_encuentra():
    crudos = [c for c in lista_esta_pc() if c.nombre != JABRA_MIC]
    crudos.append(DispositivoCrudo(50, JABRA_MIC.replace("3- ", "4- "), 2, 0))
    e = elegir_microfono(crudos, JABRA_MIC)
    assert e.dispositivo.indice == 50 and e.aviso is None


def test_sin_microfonos():
    e = elegir_microfono([DispositivoCrudo(1, REALTEK_SAL, 0, 2)], None)
    assert e.dispositivo is None and e.error


def test_solo_virtual_de_terceros():
    crudos = [DispositivoCrudo(1, NVIDIA_MIC, 2, 0, pred_entrada=True)]
    e = elegir_microfono(crudos, None)
    assert e.dispositivo.nombre == NVIDIA_MIC and e.aviso


# ---------------------------------------------------------------- salida
def test_salida_none_sin_cable_no_arranca():
    e = elegir_salida(lista_esta_pc(), None)
    assert e.dispositivo is None and e.error == MENSAJE_FALTA_CABLE


def test_salida_none_con_cable_usa_cable_input():
    e = elegir_salida(lista_esta_pc(con_cable=True), None)
    assert e.dispositivo.nombre == CABLE_IN


def test_salida_elegida_a_mano_se_respeta():
    e = elegir_salida(lista_esta_pc(), REALTEK_SAL)
    assert e.dispositivo.nombre == REALTEK_SAL and e.error is None


def test_salida_guardada_desaparecida_con_cable():
    e = elegir_salida(lista_esta_pc(con_cable=True), "Auriculares (Otro)")
    assert e.dispositivo.nombre == CABLE_IN and e.aviso


def test_salida_guardada_desaparecida_sin_cable_no_cae_a_parlantes():
    e = elegir_salida(lista_esta_pc(), "Auriculares (Otro)")
    assert e.dispositivo is None and "VB-CABLE" in e.error


def test_nombre_corto_varios():
    assert nombre_corto("Micrófono (Realtek(R) Audio)") == "Realtek(R) Audio"
    assert nombre_corto("CABLE Input (VB-Audio Virtual Cable)") == "CABLE Input"
    assert nombre_corto("Sin parentesis") == "Sin parentesis"


# ---------------------------------------------------------------- cable renombrado
def _con(*extra):
    """Lista de esta PC (sin cable) + los dispositivos del cable que se pasen."""
    return lista_esta_pc() + [DispositivoCrudo(100 + i, n, e, s)
                              for i, (n, e, s) in enumerate(extra)]


VARIANTES = [
    # (lado reproducción, lado micrófono, nombre corto esperado del micrófono)
    ("CABLE Input (VB-Audio Virtual Cable)", "CABLE Output (VB-Audio Virtual Cable)",
     "CABLE Output"),
    ("CABLE Input (VB-Audio Virtual Cable)", "Lepton Supress (VB-Audio Virtual Cable)",
     "Lepton Supress"),
    ("Lepton Supress salida (VB-Audio Virtual Cable)", "Lepton Supress (VB-Audio Virtual Cable)",
     "Lepton Supress"),
    ("CABLE In 16ch (VB-Audio Virtual Cable)", "CABLE Output (VB-Audio Virtual Cable)",
     "CABLE Output"),
    ("CABLE Input (2- VB-Audio Virtual Cable)", "Lepton Supress (2- VB-Audio Virtual Cable)",
     "Lepton Supress"),
    ("Altavoces (VB-Audio Virtual Cable)", "Micrófono (VB-Audio Virtual Cable)", "Micrófono"),
]


import pytest  # noqa: E402


@pytest.mark.parametrize("sal,mic,corto", VARIANTES)
def test_cable_renombrado_se_detecta_y_se_usa(sal, mic, corto):
    crudos = _con((sal, 0, 8), (mic, 8, 0))
    ls = armar_listado(crudos)
    assert ls.hay_cable_virtual
    assert _por_nombre(ls.salidas)[sal].cable_virtual
    assert not _por_nombre(ls.salidas)[sal].virtual_de_terceros
    assert _por_nombre(ls.microfonos)[mic].cable_virtual
    assert ls.nombre_microfono_virtual == corto
    assert _por_nombre(ls.microfonos)[mic].nombre_corto == corto
    # salida automática: el cable; micrófono: nunca el lado micrófono del cable
    assert elegir_salida(crudos, None).dispositivo.nombre == sal
    assert elegir_microfono(crudos, None).dispositivo.nombre == JABRA_MIC
    e = elegir_microfono(crudos, mic)
    assert e.dispositivo.nombre == JABRA_MIC and e.aviso
    # aunque fuera el predeterminado de Windows
    crudos_pred = [DispositivoCrudo(c.indice, c.nombre, c.entradas, c.salidas, c.frecuencia_hz,
                                    pred_entrada=(c.nombre == mic)) for c in crudos]
    assert elegir_microfono(crudos_pred, None).dispositivo.nombre == JABRA_MIC


def test_sin_cable_no_hay_nombre_virtual():
    ls = armar_listado(lista_esta_pc())
    assert ls.hay_cable_virtual is False and ls.nombre_microfono_virtual is None


def test_nombre_virtual_con_dos_cables_toma_el_del_mismo_driver():
    crudos = _con(("CABLE Input (VB-Audio Virtual Cable)", 0, 8),
                  ("Lepton Supress (VB-Audio Virtual Cable)", 8, 0),
                  ("CABLE-A Output (VB-Audio Virtual Cable A)", 8, 0))
    assert armar_listado(crudos).nombre_microfono_virtual == "Lepton Supress"


def test_nombre_corto_del_cable_es_lo_de_afuera():
    assert nombre_corto("Lepton Supress (VB-Audio Virtual Cable)") == "Lepton Supress"
    assert nombre_corto("CABLE Output (VB-Audio Virtual Cable)") == "CABLE Output"
    assert nombre_corto("Micrófono (2- VB-Audio Virtual Cable)") == "Micrófono"


def test_salida_automatica_con_cable_renombrado_en_el_nucleo():
    import falsos_audio as F
    from lepton_supress.contrato import Config
    from lepton_supress.audio.servicio import NucleoServicio

    class BackendRenombrado(F.BackendFalso):
        def leer_dispositivos(self, refrescar=True):
            return _con(("Lepton Supress salida (VB-Audio Virtual Cable)", 0, 8),
                        ("Lepton Supress (VB-Audio Virtual Cable)", 8, 0))
    n = NucleoServicio(BackendRenombrado(), F.fabrica_nula, F.medir_rms)
    try:
        n.iniciar(Config())
        e = n.foto()
        assert e.activo and e.salida == "Lepton Supress salida (VB-Audio Virtual Cable)"
        assert e.microfono == JABRA_MIC and e.error is None
    finally:
        n.cerrar()
