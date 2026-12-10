"""Ponerle «Lepton Supress» al micrófono virtual.

Primero un intento silencioso SIN administrador (una vez por instalación);
solo si contesta "acceso denegado" aparece el cartel con el botón que pide
permiso. Nunca se ejecuta el ayudante real ni se pide elevación: la función
que lo lanza se reemplaza por una falsa (y conftest prohíbe la real).
"""

import json
import os
import time

import pytest
from PySide6.QtWidgets import QApplication

from lepton_supress.ui import inicio_windows, renombrar, simulado
from lepton_supress.ui import ventana as modulo

from ayudas_ui import esperar

PARAMS = '--renombrar-microfono "Lepton Supress"'


@pytest.fixture
def instalada(monkeypatch, tmp_path):
    """Simula una instalación con el ayudante presente."""
    inst = tmp_path / "instalacion"
    exe = inst / "python" / "LeptonSupress.exe"
    ayudante = inst / "admin" / "LeptonSupressAdmin.exe"
    ayudante.parent.mkdir(parents=True)
    ayudante.write_bytes(b"")
    monkeypatch.setattr(inicio_windows, "ejecutable_instalado", lambda: str(exe))
    return ayudante


@pytest.fixture
def ayudante_falso(monkeypatch):
    """Ayudante falso. `silencioso` / `elevado`: lo que contesta en cada caso."""
    estado = {"silencioso": renombrar.LISTO, "elevado": renombrar.LISTO,
              "demora": 0.0, "servicio": None, "llamadas": []}

    def falso(exe, parametros, elevado):
        estado["llamadas"].append((exe, parametros, elevado))
        time.sleep(estado["demora"])
        resultado = estado["elevado" if elevado else "silencioso"]
        if isinstance(resultado, Exception):
            raise resultado
        if resultado == renombrar.LISTO and estado["servicio"] is not None:
            estado["servicio"].nombre_virtual = "Lepton Supress"
        return resultado

    monkeypatch.setattr(renombrar, "ejecutar_ayudante", falso)
    return estado


def _ventana(ruta_cfg, escenario="normal", **kw):
    from lepton_supress.ui.ventana import VentanaPrincipal
    opciones = {k: kw.pop(k) for k in list(kw) if k in ("nombre_virtual",)}
    s = simulado.ServicioSimulado(escenario, segundos_carga=0.2, **opciones)
    v = VentanaPrincipal(s, ruta_config=ruta_cfg, usar_bandeja=False,
                         intervalo_estado=0.05, **kw)
    v.show()
    assert esperar(lambda: v.dispositivos is not None)
    return v, s


def _json(ruta_cfg):
    with open(os.path.join(os.path.dirname(ruta_cfg), "ventana.json"), encoding="utf-8") as f:
        return json.load(f)


def _denegado(ruta_cfg, ayudante_falso):
    """Ventana en la que el intento silencioso contestó "acceso denegado"."""
    ayudante_falso["silencioso"] = renombrar.DENEGADO
    v, s = _ventana(ruta_cfg)
    assert esperar(lambda: not v.aviso_renombrar.isHidden())
    return v, s


# ----------------------------------------------------------------------
# Intento silencioso
# ----------------------------------------------------------------------
def test_codigos_del_ayudante():
    assert [renombrar.resultado_de_codigo(c) for c in (0, 1, 2, 3, 4, 99)] == [
        renombrar.LISTO, renombrar.FALLO, renombrar.SIN_MICROFONO, renombrar.DENEGADO,
        renombrar.FALLO, renombrar.FALLO]


def test_lanzador_sin_elevar_lee_el_codigo(tmp_path, monkeypatch):
    """La función real, sin elevar, con un ayudante de mentira (un .cmd)."""
    import lepton_supress.ui.renombrar as m
    monkeypatch.undo()     # se usa la función real (no se eleva: elevado=False)
    real = m.ejecutar_ayudante
    for codigo, esperado in ((0, m.LISTO), (3, m.DENEGADO), (2, m.SIN_MICROFONO)):
        falso = tmp_path / f"ayudante_{codigo}.cmd"
        falso.write_text(f"@exit /b {codigo}\r\n", encoding="ascii")
        assert real(str(falso), PARAMS, False) == esperado
    assert real(str(tmp_path / "no_existe.exe"), PARAMS, False) == m.FALLO


def test_exito_silencioso_sin_cartel_y_una_sola_vez(qapp, ruta_cfg, instalada, ayudante_falso):
    ayudante_falso["demora"] = 0.5     # da tiempo a conectar el servicio simulado
    v, s = _ventana(ruta_cfg)
    ayudante_falso["servicio"] = s
    try:
        assert esperar(lambda: ayudante_falso["llamadas"])
        assert ayudante_falso["llamadas"] == [(str(instalada), PARAMS, False)]   # sin elevar
        assert esperar(lambda: v.dispositivos.nombre_microfono_virtual == "Lepton Supress")
        assert v.aviso_renombrar.isHidden()
        datos = _json(ruta_cfg)
        assert datos["renombrar_intentado"] == str(instalada)
        assert datos["renombrar_resultado"] == renombrar.LISTO
    finally:
        v.salir()
    # Otra vez abierta (aunque siguiera «CABLE Output»): no se repite.
    v, s = _ventana(ruta_cfg)
    try:
        esperar(lambda: False, 0.3)
        assert len(ayudante_falso["llamadas"]) == 1
    finally:
        v.salir()


@pytest.mark.parametrize("resultado", [renombrar.SIN_MICROFONO, renombrar.FALLO,
                                       OSError("no arrancó")])
def test_otras_respuestas_no_molestan_ni_reintentan(qapp, ruta_cfg, instalada,
                                                    ayudante_falso, resultado):
    ayudante_falso["silencioso"] = resultado
    v, s = _ventana(ruta_cfg)
    try:
        assert esperar(lambda: ayudante_falso["llamadas"])
        esperar(lambda: False, 0.4)
        assert v.aviso_renombrar.isHidden()
        v.actualizar_dispositivos()
        esperar(lambda: False, 0.3)
        assert len(ayudante_falso["llamadas"]) == 1
        assert _json(ruta_cfg)["renombrar_resultado"] == (
            resultado if isinstance(resultado, str) else renombrar.FALLO)
    finally:
        v.salir()


def test_tambien_al_arrancar_con_bandeja_y_sin_elevar(qapp, ruta_cfg, instalada, ayudante_falso):
    ayudante_falso["silencioso"] = renombrar.DENEGADO
    v, s = _ventana(ruta_cfg, arranque_bandeja=True)
    try:
        assert esperar(lambda: ayudante_falso["llamadas"])
        esperar(lambda: False, 0.4)
        assert [c[2] for c in ayudante_falso["llamadas"]] == [False]   # nunca elevado solo
    finally:
        v.salir()


# ----------------------------------------------------------------------
# Cartel (solo tras "acceso denegado")
# ----------------------------------------------------------------------
def test_cartel_textos_tras_acceso_denegado(qapp, ruta_cfg, instalada, ayudante_falso):
    v, s = _denegado(ruta_cfg, ayudante_falso)
    try:
        a = v.aviso_renombrar
        assert a.tipo == "info"
        assert a.titulo.text() == "El micrófono virtual todavía se llama «CABLE Output»."
        assert a.texto.text() == ("Para que en las llamadas aparezca como «Lepton Supress», "
                                  "tocá el botón. Windows va a pedir permiso de administrador.")
        assert a.boton.text() == "Ponerle «Lepton Supress»"
        assert a.boton_secundario.text() == "Ahora no"
        esperar(lambda: False, 0.3)
        assert [c[2] for c in ayudante_falso["llamadas"]] == [False]   # sin clic, no se eleva
    finally:
        v.salir()


def test_boton_eleva_y_queda_listo(qapp, ruta_cfg, instalada, ayudante_falso):
    v, s = _denegado(ruta_cfg, ayudante_falso)
    ayudante_falso["servicio"] = s
    try:
        antes = sum(1 for c in s.llamadas if c[0] == "listar_dispositivos")
        v.aviso_renombrar.boton.click()
        assert esperar(lambda: v.aviso_renombrar.titulo.text() == modulo.RENOMBRAR_LISTO_TITULO)
        assert ayudante_falso["llamadas"][-1] == (str(instalada), PARAMS, True)
        assert v.aviso_renombrar.titulo.text() == "Listo: ahora se llama «Lepton Supress»."
        assert v.aviso_renombrar.texto.text() == ("Cerrá y volvé a abrir Meet, Zoom o Teams "
                                                  "para que lo vean.")
        assert esperar(lambda: sum(1 for c in s.llamadas if c[0] == "listar_dispositivos") > antes)
        assert esperar(lambda: v.dispositivos.nombre_microfono_virtual == "Lepton Supress")
        assert not v.aviso_renombrar.isHidden()          # el "Listo" queda hasta "Entendido"
        v.aviso_renombrar.boton.click()
        assert v.aviso_renombrar.isHidden()
        assert len(ayudante_falso["llamadas"]) == 2
    finally:
        v.salir()


@pytest.mark.parametrize("resultado,texto", [
    (renombrar.CANCELADO, modulo.RENOMBRAR_CANCELADO),
    (renombrar.FALLO, modulo.RENOMBRAR_FALLO.format(actual="CABLE Output")),
    (OSError("se rompió"), modulo.RENOMBRAR_FALLO.format(actual="CABLE Output")),
])
def test_cancelado_o_falla_el_cartel_queda(qapp, ruta_cfg, instalada, ayudante_falso,
                                           resultado, texto):
    ayudante_falso["elevado"] = resultado
    v, s = _denegado(ruta_cfg, ayudante_falso)
    try:
        v.aviso_renombrar.boton.click()
        assert esperar(lambda: v.aviso_renombrar.texto.text() == texto)
        assert not v.aviso_renombrar.isHidden()
        assert v.aviso_renombrar.boton.isEnabled() and v.aviso_renombrar.boton.isVisible()
        assert v.aviso_renombrar.titulo.text().startswith("El micrófono virtual todavía")
    finally:
        v.salir()


def test_si_desaparece_el_ayudante(qapp, ruta_cfg, instalada, ayudante_falso):
    v, s = _denegado(ruta_cfg, ayudante_falso)
    try:
        os.remove(instalada)
        v.aviso_renombrar.boton.click()
        assert esperar(lambda: v.aviso_renombrar.texto.text() == modulo.RENOMBRAR_NO_EXISTE)
        assert [c[2] for c in ayudante_falso["llamadas"]] == [False]
    finally:
        v.salir()


def test_no_traba_la_ventana_mientras_espera(qapp, ruta_cfg, instalada, ayudante_falso):
    v, s = _denegado(ruta_cfg, ayudante_falso)
    ayudante_falso["demora"] = 1.0
    try:
        t0 = time.monotonic()
        v.aviso_renombrar.boton.click()
        QApplication.processEvents()
        assert time.monotonic() - t0 < 0.3
        assert v.aviso_renombrar.texto.text() == "Esperando el permiso de Windows…"
        assert not v.aviso_renombrar.boton.isEnabled()
        v.aviso_renombrar.boton.click()                  # deshabilitado: no lanza otro
        assert esperar(lambda: v.aviso_renombrar.titulo.text() == modulo.RENOMBRAR_LISTO_TITULO, 5)
        assert [c[2] for c in ayudante_falso["llamadas"]] == [False, True]
    finally:
        v.salir()


def test_ahora_no_se_recuerda(qapp, ruta_cfg, instalada, ayudante_falso):
    ventana_json = os.path.join(os.path.dirname(ruta_cfg), "ventana.json")
    with open(ventana_json, "w", encoding="utf-8") as f:
        json.dump({"aviso_bandeja_mostrado": True}, f)
    v, s = _denegado(ruta_cfg, ayudante_falso)
    try:
        v.aviso_renombrar.boton_secundario.click()
        assert v.aviso_renombrar.isHidden()
    finally:
        v.salir()
    datos = _json(ruta_cfg)
    assert datos["aviso_bandeja_mostrado"] is True       # no se pisa lo que había
    assert datos["renombrar_ahora_no"] is True
    v, s = _ventana(ruta_cfg)
    try:
        esperar(lambda: False, 0.3)
        assert v.aviso_renombrar.isHidden()
        assert len(ayudante_falso["llamadas"]) == 1      # tampoco se repite el intento
    finally:
        v.salir()


@pytest.mark.parametrize("caso", ["demostracion", "no_instalada", "sin_cable",
                                  "ya_se_llama", "otro_nombre", "sin_ayudante"])
def test_cuando_no_se_intenta_ni_se_muestra(qapp, ruta_cfg, monkeypatch, tmp_path,
                                            ayudante_falso, caso):
    ayudante_falso["silencioso"] = renombrar.DENEGADO
    exe = tmp_path / "inst" / "python" / "LeptonSupress.exe"
    ayudante = tmp_path / "inst" / "admin" / "LeptonSupressAdmin.exe"
    if caso != "sin_ayudante":
        ayudante.parent.mkdir(parents=True)
        ayudante.write_bytes(b"")
    if caso != "no_instalada":
        monkeypatch.setattr(inicio_windows, "ejecutable_instalado", lambda: str(exe))
    kw = {}
    escenario = "normal"
    if caso == "demostracion":
        kw["demostracion"] = True
    elif caso == "sin_cable":
        escenario = "sin_cable"
    elif caso == "ya_se_llama":
        kw["nombre_virtual"] = "Lepton Supress"
    elif caso == "otro_nombre":
        kw["nombre_virtual"] = "Micrófono de la oficina"    # nombre propio: no se toca
    v, s = _ventana(ruta_cfg, escenario, **kw)
    try:
        esperar(lambda: False, 0.4)
        assert v.aviso_renombrar.isHidden(), caso
        assert ayudante_falso["llamadas"] == [], caso
    finally:
        v.salir()


def test_ruta_del_ayudante(monkeypatch, tmp_path):
    monkeypatch.setattr(inicio_windows, "ejecutable_instalado", lambda: None)
    assert renombrar.ruta_ayudante() is None
    exe = tmp_path / "LS" / "python" / "LeptonSupress.exe"
    monkeypatch.setattr(inicio_windows, "ejecutable_instalado", lambda: str(exe))
    assert renombrar.ruta_ayudante() is None             # todavía no existe
    ayudante = tmp_path / "LS" / "admin" / "LeptonSupressAdmin.exe"
    ayudante.parent.mkdir(parents=True)
    ayudante.write_bytes(b"")
    assert renombrar.ruta_ayudante() == str(ayudante)
