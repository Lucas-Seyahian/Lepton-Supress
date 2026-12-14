"""La parte de "Limpiar lo que escucho" en el Diagnóstico de Lepton Supress."""

from lepton_supress.contrato import Config
from lepton_supress.llamada import informe
from lepton_supress.llamada import simulado as S


def test_texto_del_diagnostico_con_tipo_sugerencia_eleccion_e_informe():
    salidas = S.ServicioLlamadaSimulado().listar_salidas()
    salidas.append(S.salidas_simuladas()[0].__class__(9, "Auriculares (AirPods Pro de Juan Pérez)",
                                                       2, 48000, 19, 2, 48000))
    cfg = Config(llamada_activa=True, llamada_paso=S.PARLANTES,
                 llamada_auriculares="Auriculares (AirPods Pro de Juan Pérez)")
    texto = informe.texto_diagnostico(salidas, cfg, "Lepton Supress - Limpiar lo que escucho\nlínea 2")
    assert "LIMPIAR LO QUE ESCUCHO" in texto
    assert f"- {S.PARLANTES}: parlantes · interna de la PC" in texto
    assert f"- {S.AURICULARES}: auriculares · externa" in texto
    assert "Sugerencia de la app -> parlante de paso: " + S.PARLANTES in texto
    assert "prendido: sí" in texto
    assert "Juan" not in texto and "Pérez" not in texto      # sin datos personales
    assert "[nombre]" in texto
    assert "| línea 2" in texto
    assert "CABLE Input (VB-Audio Virtual Cable)" in texto and "no sirve de parlante de paso" in texto


def test_texto_del_diagnostico_sin_informe_ni_lista():
    texto = informe.texto_diagnostico([], Config(), None, error_lista="no hay (prueba)")
    assert "No se pudieron leer las salidas: no hay (prueba)" in texto
    assert "Todavía no hay informe" in texto
    assert "prendido: no" in texto


def test_seccion_del_diagnostico_no_toca_aparatos_reales(appdata_temporal):
    """En las pruebas la placa real está prohibida: la sección lo cuenta y sigue."""
    from lepton_supress.audio import diagnostico
    texto = diagnostico.seccion_llamada()
    assert "No se pudieron leer las salidas" in texto
    assert "Todavía no hay informe" in texto
    informe.guardar_ultimo("Lepton Supress - Limpiar lo que escucho\nmedidas")
    assert "| medidas" in diagnostico.seccion_llamada()
