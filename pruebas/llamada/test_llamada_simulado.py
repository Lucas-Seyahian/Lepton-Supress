"""
Los aparatos simulados y las redes de seguridad de las pruebas:
  - LEPTON_SUPRESS_LLAMADA_PRUEBAS solo vale JUNTO con la variable de pruebas
    del registro (igual de estricto que LEPTON_SUPRESS_ACTUALIZACION_PRUEBAS);
  - LEPTON_SUPRESS_SIN_AUDIO_REAL=1 hace fallar el acceso real a la placa y al volumen.
"""

import pytest

from lepton_supress.llamada import simulado as S
from lepton_supress.llamada.dispositivos import (TipoSalida, salidas_para_auriculares,
                                                 salidas_para_paso, sugerir_auriculares,
                                                 sugerir_paso)
from lepton_supress.ui import inicio_windows

REG = inicio_windows.VARIABLE_PRUEBAS
PREFIJO = inicio_windows.PREFIJO_PRUEBAS


@pytest.mark.parametrize("entorno,esperado", [
    ({}, False),
    ({S.VARIABLE_PRUEBAS: "1"}, False),                                   # sola no vale
    ({S.VARIABLE_PRUEBAS: "1", REG: PREFIJO + "abc123"}, True),
    ({S.VARIABLE_PRUEBAS: "1", REG: PREFIJO}, False),                     # sin subclave propia
    ({S.VARIABLE_PRUEBAS: "1", REG: r"Software\Microsoft\Windows\CurrentVersion\Run"}, False),
    ({S.VARIABLE_PRUEBAS: "1", REG: "Software\\Otra\\" + "x"}, False),
    ({S.VARIABLE_PRUEBAS: "si", REG: PREFIJO + "abc123"}, False),
    ({S.VARIABLE_PRUEBAS: "0", REG: PREFIJO + "abc123"}, False),
    ({REG: PREFIJO + "abc123"}, False),
])
def test_modo_pruebas_es_estricto(entorno, esperado):
    assert S.modo_pruebas(entorno) is esperado


def test_prohibir_audio_real(monkeypatch):
    monkeypatch.setenv(S.VARIABLE_SIN_AUDIO_REAL, "1")
    with pytest.raises(RuntimeError):
        S.prohibir_audio_real("la placa de sonido")
    monkeypatch.delenv(S.VARIABLE_SIN_AUDIO_REAL)
    S.prohibir_audio_real("la placa de sonido")          # sin la variable no hace nada


def test_backend_y_volumen_reales_fallan_con_la_variable(monkeypatch):
    """Aunque se saque la guardia del conftest, la variable sola ya los frena
    (es lo que protege al proceso lanzado y a la app instalada de prueba)."""
    from lepton_supress.llamada.backend_wasapi import BackendWasapi
    from lepton_supress.llamada.silencio import ApiVolumenWindows
    # Se vuelve a poner el __init__ original (la guardia del conftest lo había reemplazado);
    # el resto de las protecciones (APPDATA temporal, etc.) siguen puestas.
    originales = {(obj, nombre): valor for obj, nombre, valor in monkeypatch._setattr}
    for clase in (BackendWasapi, ApiVolumenWindows):
        monkeypatch.setattr(clase, "__init__", originales[(clase, "__init__")])
    monkeypatch.setenv(S.VARIABLE_SIN_AUDIO_REAL, "1")
    with pytest.raises(RuntimeError, match="SIN_AUDIO_REAL"):
        BackendWasapi()
    with pytest.raises(RuntimeError, match="SIN_AUDIO_REAL"):
        ApiVolumenWindows()


def test_salidas_simuladas_tienen_tipo_y_sugerencias_razonables():
    servicio = S.ServicioLlamadaSimulado()
    salidas = servicio.listar_salidas()
    assert all(isinstance(s.tipo, TipoSalida) for s in salidas)
    assert sugerir_paso(salidas).nombre == S.PARLANTES
    paso = sugerir_paso(salidas)
    assert sugerir_auriculares(salidas, paso).nombre == S.AURICULARES
    assert S.CABLE not in [s.nombre for s in salidas_para_paso(salidas)]
    assert S.CABLE not in [s.nombre for s in salidas_para_auriculares(salidas, paso)]
    servicio.cerrar()


def test_servicio_simulado_igual_interfaz_que_el_cliente():
    from lepton_supress.llamada.cliente import ClienteLlamada
    for nombre in ("listar_salidas", "prender", "apagar", "cambiar_motor", "poner_sin_limpiar",
                   "volver_a_silenciar", "estado", "cerrar", "prendido"):
        assert hasattr(ClienteLlamada, nombre) and hasattr(S.ServicioLlamadaSimulado, nombre)


def test_servicio_simulado_valida_como_el_de_verdad():
    s = S.ServicioLlamadaSimulado()
    s.prender(S.AURICULARES, S.AURICULARES)
    assert s.estado().error and not s.estado().activo
    s.prender(S.PARLANTES, S.AURICULARES)
    assert s.estado().activo
    s.desconectar(S.AURICULARES)
    e = s.estado()
    assert not e.activo and e.corte == "auriculares"
