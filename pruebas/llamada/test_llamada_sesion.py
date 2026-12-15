"""Sesión completa: prender/apagar con silencio, avisos e informe (todo FALSO)."""

import os

import numpy as np

from falsos_llamada import (AIRPODS, JABRA, REALTEK, ApiVolumenFalsa, BackendFalso, CadenaFalsa,
                            FabricaFalsa, buscar, esperar, salidas_tipicas, tono)
from lepton_supress.contrato import MOTOR_LIVIANO
from lepton_supress.llamada import informe
from lepton_supress.llamada.sesion import SesionLlamada


def _sesion(tmp_path, api=None, cadena=None):
    b = BackendFalso(salidas_tipicas())
    api = api if api is not None else ApiVolumenFalsa({s.nombre: False for s in b.salidas})
    s = SesionLlamada(b, api, fabrica_cadena=FabricaFalsa(cadena or CadenaFalsa()),
                      ruta_marca=str(tmp_path / "marca.json"), usar_mmcss=False)
    s.actualizar_salidas()
    return b, api, s


def test_prender_silencia_y_apagar_restaura(tmp_path):
    b, api, s = _sesion(tmp_path)
    paso, aur = buscar(b.salidas, REALTEK), buscar(b.salidas, JABRA)
    assert s.sugerencia_paso().nombre == REALTEK
    assert s.prender(paso, aur, MOTOR_LIVIANO) is None
    assert api.estados[REALTEK] is True and api.estados[JABRA] is False
    assert esperar(lambda: not s.revisar().preparando)
    assert s.apagar() is None
    assert api.estados[REALTEK] is False
    assert not s.camino.activo


def test_no_prende_con_el_mismo_aparato_y_no_silencia_nada(tmp_path):
    b, api, s = _sesion(tmp_path)
    r = buscar(b.salidas, REALTEK)
    msg = s.prender(r, r)
    assert msg and "mismo aparato" in msg
    assert api.cambios == []


def test_si_no_puede_silenciar_sigue_pero_avisa(tmp_path):
    b, api, s = _sesion(tmp_path, api=ApiVolumenFalsa({}, falla_poner=True))
    assert s.prender(buscar(b.salidas, REALTEK), buscar(b.salidas, JABRA)) is None
    m = s.revisar()
    assert m.activo
    avisos = s.avisos(m)
    assert any("No pude silenciar" in a for a in avisos)
    s.apagar()


def test_sin_control_de_volumen_avisa(tmp_path):
    b = BackendFalso(salidas_tipicas())
    s = SesionLlamada(b, None, fabrica_cadena=FabricaFalsa(), usar_mmcss=False)
    s.actualizar_salidas()
    assert s.prender(buscar(b.salidas, REALTEK), buscar(b.salidas, JABRA)) is None
    assert any("No pude silenciar" in a for a in s.avisos(s.revisar()))
    s.cerrar()


def test_avisa_si_le_sacan_el_silencio_y_lo_vuelve_a_silenciar(tmp_path):
    b, api, s = _sesion(tmp_path)
    s.prender(buscar(b.salidas, REALTEK), buscar(b.salidas, JABRA))
    s.revisar_silencio()
    assert not s.silencio_quitado
    api.estados[REALTEK] = False                 # alguien lo tocó en Windows
    s.revisar_silencio()
    assert s.silencio_quitado
    assert any("Se volvió a activar el sonido" in a for a in s.avisos(s.revisar()))
    assert s.volver_a_silenciar() is None
    assert api.estados[REALTEK] is True and not s.silencio_quitado
    s.apagar()
    assert api.estados[REALTEK] is False


def test_aviso_si_el_paso_es_la_salida_principal(tmp_path):
    b, api, s = _sesion(tmp_path)
    s.prender(buscar(b.salidas, AIRPODS), buscar(b.salidas, JABRA))
    assert any("salida principal de Windows" in a for a in s.avisos(s.revisar()))
    s.apagar()


def test_si_se_desconectan_los_auriculares_se_apaga_y_restaura(tmp_path):
    b, api, s = _sesion(tmp_path)
    s.prender(buscar(b.salidas, REALTEK), buscar(b.salidas, JABRA))
    b.salida.roto = True
    m = s.revisar()
    assert not m.activo
    assert "Se cortó el sonido" in s.error
    assert api.estados[REALTEK] is False


def test_si_el_paso_desaparece_y_vuelve_al_apagar_no_queda_mudo(tmp_path):
    """Caso 1 (1.2.1), por la sesión entera: el parlante de paso desaparece con la función
    prendida, vuelve y se prende sola en el mismo proceso; al apagar tiene que volver a sonar."""
    b, api, s = _sesion(tmp_path)
    paso, aur = buscar(b.salidas, REALTEK), buscar(b.salidas, JABRA)
    assert s.prender(paso, aur) is None
    assert api.estados[REALTEK] is True
    b.captura.roto = True                    # se cortó la escucha del parlante...
    del api.estados[REALTEK]                 # ...porque desapareció de Windows
    m = s.revisar()
    assert not m.activo and "No pude sacarle el silencio" in s.error
    assert os.path.exists(tmp_path / "marca.json")
    api.estados[REALTEK] = True              # vuelve, todavía silenciado por Lepton Supress
    assert s.prender(paso, aur) is None      # se prende sola (mismo proceso)
    assert s.apagar() is None
    assert api.estados[REALTEK] is False
    assert not os.path.exists(tmp_path / "marca.json")


def test_cerrar_restaura_y_cierra_el_backend(tmp_path):
    b, api, s = _sesion(tmp_path)
    s.prender(buscar(b.salidas, REALTEK), buscar(b.salidas, JABRA))
    s.cerrar()
    assert api.estados[REALTEK] is False and b.cerrado


def test_informe_sin_audio_ni_datos_personales(tmp_path, appdata_temporal):
    b, api, s = _sesion(tmp_path)
    s.prender(buscar(b.salidas, REALTEK), buscar(b.salidas, AIRPODS))
    assert esperar(lambda: not s.revisar().preparando)
    senal = tono(440, 0.05, 48000, 2)
    for i in range(0, len(senal), 480):
        b.empujar(senal[i:i + 480])
    assert esperar(lambda: s.camino.cuadros_procesados >= 5)
    ruta = s.guardar_informe()
    s.apagar()
    # quedó en %APPDATA%\LeptonSupress\llamada\ultimo_informe.txt
    assert ruta == os.path.join(str(appdata_temporal), "LeptonSupress", "llamada",
                                "ultimo_informe.txt")
    with open(ruta, encoding="utf-8-sig") as f:
        texto = f.read()
    assert "Fulano" not in texto and "Mengano" not in texto
    assert "AirPods Pro de [nombre]" in texto
    assert REALTEK in texto
    assert str(appdata_temporal) not in texto and "Users" not in texto
    assert "48000 Hz, 2 canales, float32" in texto
    assert "retraso estimado total" in texto
    # nada que parezca audio: el informe es corto y solo texto
    assert len(texto) < 20000
    assert not any(ord(ch) < 9 for ch in texto)
    # informe con la función apagada: usa las medidas del final
    texto2 = informe.armar_texto(s.datos_informe(), s.eventos)
    assert "Medidas (al apagar)" in texto2
    assert "Fulano" not in texto2


def test_anonimizar():
    assert informe.anonimizar("Auriculares (AirPods Pro de Juan Pérez - Find My)") == \
        "Auriculares (AirPods Pro de [nombre] - Find My)"
    assert informe.anonimizar("Headphones (Juan's AirPods)") == "Headphones ([nombre]'s AirPods)"
    assert informe.anonimizar("Micrófono de los auriculares (Jabra)") == \
        "Micrófono de los auriculares (Jabra)"
    assert informe.anonimizar("Altavoces (Realtek(R) Audio)") == "Altavoces (Realtek(R) Audio)"
    assert "[usuario]" in informe.anonimizar(r"C:\Users\alguien\AppData")


def test_medidores_con_motor_real_de_mentira(tmp_path):
    """El nivel de salida refleja lo que hizo el motor (0,5 = -6 dB)."""
    b, api, s = _sesion(tmp_path, cadena=CadenaFalsa(factor=0.5))
    s.prender(buscar(b.salidas, REALTEK), buscar(b.salidas, JABRA))
    assert esperar(lambda: not s.revisar().preparando)
    bloque = np.full((480, 2), 0.2, np.float32)
    b.empujar(bloque)
    assert esperar(lambda: s.camino.cuadros_procesados >= 1)
    m = s.revisar()
    assert abs((m.nivel_entrada_db - m.nivel_salida_db) - 6.0) < 0.2
    s.apagar()


def test_tipos_de_windows_van_a_la_sugerencia_y_al_informe(tmp_path):
    from falsos_llamada import MONITOR, PROPIEDADES_TIPICAS
    b = BackendFalso(salidas_tipicas())
    api = ApiVolumenFalsa({x.nombre: False for x in b.salidas}, propiedades=PROPIEDADES_TIPICAS)
    s = SesionLlamada(b, api, fabrica_cadena=FabricaFalsa(), ruta_marca=str(tmp_path / "m.json"),
                      usar_mmcss=False)
    s.actualizar_salidas()
    assert buscar(s.salidas, REALTEK).tipo.forma == 1
    assert s.sugerencia_paso().nombre == REALTEK
    texto = informe.armar_texto(s.datos_informe(), s.eventos)
    assert "tipo detectado: parlantes · interna de la PC" in texto
    assert "tipo detectado: auriculares con micrófono · externa" in texto
    assert "cómo se eligió: por tipo (parlantes internos de la PC)" in texto
    assert f"sugerido: {REALTEK}" in texto
    assert MONITOR in texto and "Fulano" not in texto


def test_si_no_se_pueden_leer_los_tipos_usa_descarte(tmp_path):
    b, api, s = _sesion(tmp_path)              # la API falsa no tiene propiedades
    assert all(x.tipo is None for x in s.salidas)
    assert s.sugerencia_paso().nombre == REALTEK
    texto = informe.armar_texto(s.datos_informe(), s.eventos)
    assert "por descarte de nombres" in texto
    assert "No se pudo leer el tipo de las salidas" in texto