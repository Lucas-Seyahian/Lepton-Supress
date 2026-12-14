"""Pruebas de: el micrófono elegido no estaba al abrir (por ejemplo, recién
prendida la PC) y aparece después.

  - Arranque con Windows (--bandeja): se espera al elegido durante la espera
    silenciosa; si no llega, se arranca con otro y se avisa UNA vez con un globo.
  - En cualquier arranque: mientras se usa otro porque el elegido falta, se
    mira la lista cada pocos segundos y, cuando aparece, se vuelve a él solo.
  - La elección guardada nunca se pierde.

Se usa el servicio simulado y, en las dos últimas, el núcleo REAL del servicio
(en el mismo proceso) con el backend falso de pruebas/audio.
"""

import os
import sys

import pytest

from lepton_supress import contrato
from lepton_supress.contrato import Config
from lepton_supress.ui import simulado
from lepton_supress.ui import ventana as modulo

from ayudas_ui import esperar

AQUI = os.path.dirname(os.path.abspath(__file__))
CARPETA_AUDIO = os.path.join(AQUI, "..", "audio")
if CARPETA_AUDIO not in sys.path:
    sys.path.insert(0, CARPETA_AUDIO)

import falsos_audio as F  # noqa: E402

JABRA = simulado.JABRA
PC = simulado.MICROFONO_PC
TEXTO_VUELVE = "vuelvo a usarlo solo"


def _ventana(qapp, ruta_cfg, microfono=JABRA, ausentes=(JABRA,), bandeja=True,
             escenario="normal", servicio=None, guardar=True, **kw):
    """Ventana con `microfono` guardado (guardar=False: usa la configuración que ya hay)."""
    from lepton_supress.ui.ventana import VentanaPrincipal
    if guardar:
        contrato.guardar_config(Config(microfono=microfono), ruta_cfg)
    s = servicio or simulado.ServicioSimulado(escenario, segundos_carga=0.2,
                                              factor_tiempo=0.02,
                                              microfonos_ausentes=ausentes)
    kw.setdefault("intervalo_buscar_microfono", 0.1)
    v = VentanaPrincipal(s, ruta_config=ruta_cfg, usar_bandeja=bandeja,
                         intervalo_estado=0.05, **kw)
    if v.bandeja is not None:
        v.globos = []
        v.bandeja.mensaje = lambda t, x, problema=False: v.globos.append((t, x, problema))
    return v, s


class RelojFalso:
    """Reloj de la espera del arranque con Windows que solo avanza cuando la prueba lo
    pide: así no depende de lo rápida que esté la PC."""

    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t

    def avanzar(self, segundos):
        self.t += segundos


def _cuantas(s, nombre):
    return sum(1 for c in s.llamadas if c[0] == nombre)


def _usando(v, nombre):
    return v.estado is not None and v.estado.activo and v.estado.microfono == nombre


def _textos_bandeja(v):
    return [a.text() for a in v.bandeja.acciones_microfono]


# ----------------------------------------------------------------------
# Volver solo (cualquier arranque)
# ----------------------------------------------------------------------
def test_vuelve_solo_al_microfono_elegido_cuando_aparece(qapp, ruta_cfg):
    v, s = _ventana(qapp, ruta_cfg)
    try:
        assert esperar(lambda: _usando(v, PC))
        # Mientras falta: aviso en la ventana, "(no conectado)" en la lista y en la bandeja.
        assert esperar(lambda: not v.aviso_info.isHidden())
        assert TEXTO_VUELVE in v.aviso_info.texto.text()
        assert "Mientras tanto uso «Micrófono de la PC»" in v.aviso_info.texto.text()
        assert v.combo_micro.currentData() == JABRA
        assert v.combo_micro.currentText() == f"{JABRA} (no conectado)"
        assert v.bandeja.microfono_tildado() == JABRA
        assert f"{JABRA} (no conectado)" in _textos_bandeja(v)
        assert "Micrófono de la PC" in v.bandeja.icono.toolTip()     # el que se usa de verdad
        # Revisa la lista cada tanto (y nada más).
        assert v._temporizador_volver.isActive()
        n = _cuantas(s, "listar_dispositivos")
        assert esperar(lambda: _cuantas(s, "listar_dispositivos") >= n + 2, 3)
        assert _cuantas(s, "reabrir") == 0

        s.microfonos_ausentes.clear()                   # se conectan los auriculares
        assert esperar(lambda: _usando(v, JABRA), 5)
        assert _cuantas(s, "reabrir") == 1
        assert esperar(lambda: v.aviso_info.isHidden())
        assert v.combo_micro.currentData() == JABRA
        assert v.combo_micro.currentText() == "Auriculares Jabra"
        assert v.bandeja.microfono_tildado() == JABRA
        assert not any("no conectado" in t for t in _textos_bandeja(v))
        assert esperar(lambda: "Auriculares Jabra" in v.bandeja.icono.toolTip())
        # Encontrado: se deja de revisar la lista.
        assert not v._temporizador_volver.isActive()
        n = _cuantas(s, "listar_dispositivos")
        esperar(lambda: False, 0.6)
        assert _cuantas(s, "listar_dispositivos") == n
        assert v.cfg.microfono == JABRA
        assert contrato.cargar_config(ruta_cfg).microfono == JABRA
    finally:
        v.salir()


def test_el_elegido_se_conserva_al_salir_y_volver_a_abrir(qapp, ruta_cfg):
    """Se sale de la app con el micrófono guardado desconectado (como al apagar
    la PC) y se vuelve a abrir: el guardado sigue siendo el mismo."""
    v, s = _ventana(qapp, ruta_cfg)
    assert esperar(lambda: _usando(v, PC))
    v.salir()
    assert contrato.cargar_config(ruta_cfg).microfono == JABRA
    v2, s2 = _ventana(qapp, ruta_cfg, guardar=False, servicio=simulado.ServicioSimulado(
        segundos_carga=0.2, microfonos_ausentes=(JABRA,)))
    try:
        assert v2.cfg.microfono == JABRA
        assert esperar(lambda: _usando(v2, PC))
        assert v2.combo_micro.currentText() == f"{JABRA} (no conectado)"
        assert all(c[1].microfono == JABRA for c in s2.llamadas if c[0] in ("iniciar", "aplicar"))
        assert contrato.cargar_config(ruta_cfg).microfono == JABRA
        s2.microfonos_ausentes.clear()
        assert esperar(lambda: _usando(v2, JABRA), 5)
    finally:
        v2.salir()
    assert contrato.cargar_config(ruta_cfg).microfono == JABRA


def test_no_vuelve_si_mientras_tanto_se_elige_otro_a_mano(qapp, ruta_cfg):
    v, s = _ventana(qapp, ruta_cfg)
    try:
        assert esperar(lambda: _usando(v, PC))
        v.elegir_microfono(PC)                          # elige otro a mano
        assert esperar(lambda: not v._temporizador_volver.isActive())
        s.microfonos_ausentes.clear()
        v.actualizar_dispositivos()
        esperar(lambda: False, 0.6)
        assert _cuantas(s, "reabrir") == 0 and _usando(v, PC)
        assert contrato.cargar_config(ruta_cfg).microfono == PC
    finally:
        v.salir()


def test_automatico_no_revisa_ni_reabre(qapp, ruta_cfg):
    v, s = _ventana(qapp, ruta_cfg, microfono=None)
    try:
        assert esperar(lambda: _usando(v, PC))
        n = _cuantas(s, "listar_dispositivos")
        esperar(lambda: False, 0.6)
        assert not v._temporizador_volver.isActive()
        assert _cuantas(s, "listar_dispositivos") == n and _cuantas(s, "reabrir") == 0
    finally:
        v.salir()


def test_espera_a_que_termine_la_calibracion(qapp, ruta_cfg):
    v, s = _ventana(qapp, ruta_cfg)
    try:
        assert esperar(lambda: _usando(v, PC))
        a = v.abrir_calibracion()
        assert esperar(lambda: not v._temporizador_volver.isActive())
        s.microfonos_ausentes.clear()
        v.actualizar_dispositivos()
        assert esperar(lambda: any(m.nombre == JABRA for m in v.dispositivos.microfonos))
        esperar(lambda: False, 0.6)
        assert _cuantas(s, "reabrir") == 0 and _usando(v, PC)
        a.reject()                                      # se cierra la calibración
        assert esperar(lambda: _usando(v, JABRA), 5)
    finally:
        v.salir()


def test_espera_a_que_termine_la_prueba_escuchandome(qapp, ruta_cfg):
    v, s = _ventana(qapp, ruta_cfg)
    try:
        assert esperar(lambda: _usando(v, PC))
        v.cambiar_salida("Auriculares (Jabra Evolve2 30)")    # modo prueba
        assert v.modo_prueba
        assert esperar(lambda: not v._temporizador_volver.isActive())
        s.microfonos_ausentes.clear()
        v.actualizar_dispositivos()
        esperar(lambda: False, 0.6)
        assert _cuantas(s, "reabrir") == 0 and _usando(v, PC)
        v.dejar_de_escucharme()
        assert esperar(lambda: _usando(v, JABRA), 5)
    finally:
        v.salir()


# ----------------------------------------------------------------------
# Arranque con Windows (--bandeja)
# ----------------------------------------------------------------------
def test_arranque_bandeja_espera_al_microfono_elegido(qapp, ruta_cfg):
    # La espera de 10 s no se termina nunca en esta prueba (reloj detenido).
    v, s = _ventana(qapp, ruta_cfg, arranque_bandeja=True, segundos_espera_inicio=10,
                    pausa_reintento=0.1, reloj=RelojFalso())
    try:
        assert esperar(lambda: v.dispositivos is not None, 30)
        esperar(lambda: False, 0.4)
        assert v.situacion == "buscando" and _cuantas(s, "iniciar") == 0
        assert "Buscando el micrófono" in v.bandeja.icono.toolTip()
        s.microfonos_ausentes.clear()                   # Windows termina de mostrar los auriculares
        assert esperar(lambda: _usando(v, JABRA), 30)
        assert _cuantas(s, "iniciar") == 1 and _cuantas(s, "reabrir") == 0
        assert v.globos == [] and not v.isVisible()
    finally:
        v.salir()


def test_arranque_bandeja_sin_el_elegido_arranca_con_otro_y_avisa_una_vez(qapp, ruta_cfg):
    reloj = RelojFalso()
    v, s = _ventana(qapp, ruta_cfg, arranque_bandeja=True, segundos_espera_inicio=1.0,
                    pausa_reintento=0.1, reloj=reloj)
    try:
        assert esperar(lambda: _cuantas(s, "listar_dispositivos") >= 2, 30)
        reloj.avanzar(1.0)                              # se terminó la espera de 1 s
        assert esperar(lambda: _usando(v, PC), 30)
        assert esperar(lambda: v.globos, 30)
        texto = modulo.GLOBO_OTRO_MICROFONO.format(elegido="Jabra Evolve2 30",
                                                   en_uso="Micrófono de la PC")
        assert v.globos == [(modulo.GLOBO_OTRO_MICROFONO_TITULO, texto, False)]
        assert texto == ("No encontré tu micrófono «Jabra Evolve2 30». Mientras tanto uso "
                         "«Micrófono de la PC». Cuando lo conectes, vuelvo a usarlo solo.")
        esperar(lambda: False, 0.5)
        assert len(v.globos) == 1                       # una sola vez
        s.microfonos_ausentes.clear()
        assert esperar(lambda: _usando(v, JABRA), 30)   # y después vuelve solo
        assert len(v.globos) == 1
        assert contrato.cargar_config(ruta_cfg).microfono == JABRA
    finally:
        v.salir()


# ----------------------------------------------------------------------
# Con el núcleo real del servicio (mismo proceso, backend falso)
# ----------------------------------------------------------------------
class ServicioConNucleo:
    """Cumple el contrato con el NucleoServicio real y el backend falso, sin
    proceso aparte (como el trabajador, pero acá mismo)."""

    def __init__(self, backend):
        from lepton_supress.audio.servicio import NucleoServicio
        self.backend = backend
        self.nucleo = NucleoServicio(backend, F.fabrica_ganancia, F.medir_rms)
        self.llamadas = []

    def listar_dispositivos(self):
        from lepton_supress.audio.dispositivos import listar_dispositivos
        self.llamadas.append(("listar_dispositivos",))
        return listar_dispositivos(self.backend.leer_dispositivos)

    def iniciar(self, cfg):
        self.llamadas.append(("iniciar", cfg))
        self.nucleo.iniciar(cfg)

    def detener(self):
        self.nucleo.detener()

    def aplicar(self, cfg):
        self.llamadas.append(("aplicar", cfg))
        self.nucleo.aplicar(cfg)

    def reabrir(self, cfg):
        self.llamadas.append(("reabrir", cfg))
        self.nucleo.reabrir(cfg)

    def estado(self):
        self.nucleo.vigilar()
        return self.nucleo.foto()

    def calibrar(self, cfg, segundos=20.0, al_progreso=None, al_terminar=None):
        pass

    def cerrar(self):
        self.nucleo.cerrar()


@pytest.mark.parametrize("arranque_bandeja", [False, True])
def test_con_el_nucleo_real_termina_usando_el_elegido(qapp, ruta_cfg, arranque_bandeja):
    """El problema reportado, de punta a punta: el Jabra guardado no está al
    abrir y aparece después. Antes del arreglo se quedaba en el micrófono de la PC."""
    s = ServicioConNucleo(F.BackendFalso(ausentes=(F.JABRA_MIC,)))
    v, _ = _ventana(qapp, ruta_cfg, microfono=F.JABRA_MIC, servicio=s,
                    arranque_bandeja=arranque_bandeja, segundos_espera_inicio=10,
                    pausa_reintento=0.2, intervalo_buscar_microfono=0.2,
                    reloj=RelojFalso())      # la espera de 10 s no se termina en esta prueba
    try:
        if arranque_bandeja:
            assert esperar(lambda: v.situacion == "buscando", 30)
            esperar(lambda: False, 0.4)
            assert s.backend.aperturas == []            # espera en silencio
        else:
            assert esperar(lambda: _usando(v, F.REALTEK_MIC), 30)
        s.backend.ausentes.clear()                      # Windows muestra los auriculares
        assert esperar(lambda: _usando(v, F.JABRA_MIC), 30)
        e = v.estado
        assert e.aviso is None and e.error is None
        assert contrato.cargar_config(ruta_cfg).microfono == F.JABRA_MIC
        if arranque_bandeja:
            # Esperó al Jabra: lo abrió directamente, sin pasar por otro.
            assert [a[0] for a in s.backend.aperturas] == [27]
        else:
            assert [a[0] for a in s.backend.aperturas] == [29, 27]
            assert s.nucleo.segundos_ultima_reapertura < 0.5
        assert s.backend.puentes_abiertos == 1
    finally:
        v.salir()
