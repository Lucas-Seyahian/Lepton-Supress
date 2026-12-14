"""
Arranque de Lepton Supress.

    python -m lepton_supress               -> con el servicio de audio real
    python -m lepton_supress --simulado    -> con el servicio simulado (pruebas)
    python -m lepton_supress --simulado --escenario sin_cable
    python -m lepton_supress --salir       -> cierra la instancia abierta (para el instalador)
    python -m lepton_supress --bandeja     -> arranca solo en la bandeja, sin ventana
                                              (así lo abre Windows al prender la PC)
    python -m lepton_supress --inicio-automatico si|no|estado
                                           -> activa, saca o consulta el inicio con
                                              Windows (para el instalador). Escribe
                                              "si" o "no"; 0 = bien, 1 = no se pudo.
    python -m lepton_supress --version     -> escribe "Lepton Supress N.N.N" y termina
                                              (no abre ventana ni audio)

Si el servicio real no se puede cargar, se muestra un error claro y la app
termina (NO se usa el simulado en silencio).
"""

from __future__ import annotations

import argparse
import sys
import traceback
from typing import Optional, Tuple

ERROR_SERVICIO_TITULO = "No se pudo abrir Lepton Supress"
ERROR_SERVICIO_TEXTO = ("No se pudo cargar el servicio de audio de Lepton "
                        "Supress, así que no se puede limpiar el micrófono.\n\n"
                        "Avisale a la persona encargada de las computadoras.")


def leer_argumentos(argv):
    from lepton_supress.ui.simulado import ESCENARIOS
    p = argparse.ArgumentParser(prog="lepton_supress", add_help=True)
    p.add_argument("--simulado", action="store_true",
                   help="usar el servicio de audio simulado (para pruebas)")
    p.add_argument("--escenario", default="normal", choices=ESCENARIOS,
                   help="escenario del servicio simulado")
    p.add_argument("--salir", action="store_true",
                   help="cerrar la Lepton Supress abierta (si hay) y terminar")
    p.add_argument("--bandeja", action="store_true",
                   help="arrancar sin mostrar la ventana, solo con el ícono junto al reloj")
    p.add_argument("--inicio-automatico", choices=("si", "no", "estado"), default=None,
                   help="activar, sacar o consultar el inicio automático con Windows")
    p.add_argument("--version", action="store_true",
                   help="mostrar la versión y terminar (se atiende en main, antes que todo)")
    args, _resto = p.parse_known_args(argv)   # el resto queda para Qt
    return args


def ruta_config_para(simulado: bool):
    """Archivo de configuración a usar.

    La demostración (--simulado) NUNCA lee ni escribe la configuración real:
    usa `simulado/config_simulado.json` dentro de la carpeta de datos (y su
    `ventana.json` queda en esa misma subcarpeta). None = la real.
    """
    if not simulado:
        return None
    import os

    from lepton_supress.contrato import carpeta_datos
    carpeta = os.path.join(carpeta_datos(), "simulado")
    os.makedirs(carpeta, exist_ok=True)
    return os.path.join(carpeta, "config_simulado.json")


def crear_servicio(simulado: bool, escenario: str = "normal") -> Tuple[Optional[object], Optional[str]]:
    """Devuelve (servicio, None) o (None, detalle_del_error)."""
    if simulado:
        from lepton_supress.ui.simulado import ServicioSimulado
        return ServicioSimulado(escenario=escenario), None
    try:
        from lepton_supress.audio import ClienteServicio
        return ClienteServicio(), None
    except Exception:
        return None, traceback.format_exc()


def crear_servicio_llamada(simulado: bool):
    """Lo que usa la tarjeta "Limpiar lo que escucho" (None = sin esa función).

    En la demostración, aparatos simulados (sin proceso ni audio). En la app
    instalada de PRUEBA (ver llamada/simulado.py: LEPTON_SUPRESS_LLAMADA_PRUEBAS
    junto con la variable de pruebas del registro), el proceso de verdad pero con
    aparatos y volumen simulados, y su propia marca de silencio. Si no, el real.
    """
    try:
        from lepton_supress.llamada import simulado as llamada_simulada
        if simulado:
            return llamada_simulada.ServicioLlamadaSimulado()
        from lepton_supress.llamada.cliente import ClienteLlamada
        if llamada_simulada.modo_pruebas():
            import os

            from lepton_supress.llamada.informe import carpeta_llamada
            return ClienteLlamada(fabrica_backend=llamada_simulada.fabrica_backend_simulado,
                                  fabrica_api=llamada_simulada.fabrica_api_simulada,
                                  ruta_marca=os.path.join(carpeta_llamada(),
                                                          "silencio_pendiente_simulado.json"))
        return ClienteLlamada()
    except Exception:  # noqa: BLE001 - sin esta función, el micrófono anda igual
        traceback.print_exc()
        return None


def limpiar_descargas_viejas_en_segundo_plano() -> None:
    """Al abrir: borra las carpetas temporales de actualizaciones anteriores
    (LeptonSupress-actualizacion-* en TEMP). Si alguna no se puede borrar (por
    ejemplo, el instalador sigue abierto), se deja para la próxima."""
    import threading

    from lepton_supress import actualizaciones

    def trabajo():
        try:
            actualizaciones.limpiar_descargas_viejas()
        except Exception:  # noqa: BLE001
            pass
    threading.Thread(target=trabajo, name="limpiar-descargas", daemon=True).start()


ESPERA_SALIR_S = 10.0


def salir_de_la_abierta(espera_s: float = ESPERA_SALIR_S) -> int:
    """`--salir`: cierra la instancia abierta sin abrir ventana ni servicio.

    0 = no había ninguna o se cerró; 1 = no se pudo cerrar a tiempo.
    """
    from PySide6.QtCore import QCoreApplication

    from lepton_supress.ui.instancia import InstanciaUnica

    _app = QCoreApplication.instance() or QCoreApplication(["lepton_supress"])
    resultado = InstanciaUnica().pedir_salir(espera_s)
    return 1 if resultado is False else 0


def texto_version() -> str:
    from lepton_supress.version import __version__
    return f"Lepton Supress {__version__}"


def main(argv=None) -> int:
    argv = list(sys.argv if argv is None else argv)
    # --version se atiende antes que todo: no carga Qt, ni el audio, ni nada pesado.
    if "--version" in argv[1:]:
        print(texto_version(), flush=True)
        return 0
    args = leer_argumentos(argv[1:])
    if args.salir:
        return salir_de_la_abierta()
    if args.inicio_automatico:
        from lepton_supress.ui.inicio_windows import linea_de_comandos
        return linea_de_comandos(args.inicio_automatico)

    from PySide6.QtWidgets import QApplication, QMessageBox

    from lepton_supress.contrato import NOMBRE_APP
    from lepton_supress.ui import estilo
    from lepton_supress.ui.icono import crear_icono
    from lepton_supress.ui.instancia import InstanciaUnica

    app = QApplication.instance() or QApplication(argv)
    app.setApplicationName(NOMBRE_APP)
    app.setApplicationDisplayName(NOMBRE_APP)
    # Diseño claro fijo: no depende del tema oscuro ni del color de acento de Windows.
    estilo.aplicar_tema_claro(app)
    app.setWindowIcon(crear_icono("normal"))
    # La app sigue viva en la bandeja aunque se cierre la ventana.
    app.setQuitOnLastWindowClosed(False)

    # Una sola instancia: si ya hay otra abierta, se le pide que se muestre.
    instancia = InstanciaUnica()
    if args.bandeja:
        if instancia.hay_otra():       # ya está abierta: no se molesta a nadie
            return 0
    elif instancia.avisar_a_la_otra():
        return 0
    instancia.escuchar()

    servicio, error = crear_servicio(args.simulado, args.escenario)
    if servicio is None:
        caja = QMessageBox(QMessageBox.Critical, ERROR_SERVICIO_TITULO, ERROR_SERVICIO_TEXTO)
        caja.setWindowTitle(NOMBRE_APP)
        caja.setDetailedText(error or "")
        caja.exec()
        instancia.cerrar()
        return 1

    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QSystemTrayIcon

    from lepton_supress.actualizaciones import Actualizador
    from lepton_supress.ui.ventana import VentanaPrincipal

    limpiar_descargas_viejas_en_segundo_plano()
    hay_bandeja = QSystemTrayIcon.isSystemTrayAvailable()
    # Sin bandeja no se puede arrancar escondida: se muestra la ventana.
    solo_bandeja = args.bandeja and hay_bandeja
    ventana = VentanaPrincipal(servicio,
                               ruta_config=ruta_config_para(args.simulado),
                               usar_bandeja=hay_bandeja,
                               demostracion=args.simulado,
                               arranque_bandeja=solo_bandeja,
                               # Avisos de versión nueva (en la demostración no revisa sola).
                               actualizador=Actualizador.para_la_app(),
                               servicio_llamada=crear_servicio_llamada(args.simulado))
    instancia.pedido_mostrar.connect(ventana.mostrar_ventana)
    # "salir" desde afuera (instalador): igual que "Salir" de la bandeja. Se
    # encola para contestar primero el "ok" y salir después.
    instancia.pedido_salir.connect(ventana.salir, Qt.QueuedConnection)
    ventana.terminado.connect(app.quit)
    if not solo_bandeja:
        ventana.show()
    # El servicio arranca solo cuando llega la lista de dispositivos (si hay
    # micrófono virtual); "Empezar a limpiar al abrir" lo maneja la ventana.
    codigo = app.exec()
    ventana.salir()          # por si se terminó por otro camino (no hace nada si ya salió)
    instancia.cerrar()
    return codigo
