"""
Colores y hoja de estilo de la ventana. ÚNICO lugar con colores de la app.

Paleta sacada del logo de Lepton Sistemas (medida en los píxeles de
recursos_marca/lepton_logo_original.png):
    azul marino  #00355F  (borde izquierdo de la banda del logo)
    azul Lepton  #035B9A  (borde derecho de la banda del logo)
    blanco       (el emblema y las letras)

Reglas:
  - Fondo claro siempre. Textos con contraste AA (4,5:1 o más) sobre su fondo.
  - Azul Lepton = marca y "lo que elegís" (botones, enlaces, interruptor,
    medidores, deslizador, foco).
  - Los colores de SIGNIFICADO no cambian: verde = está limpiando,
    ámbar/naranja = aviso, rojo = error, violeta = demostración.
"""

# ----------------------------------------------------------------------------
# Marca (del logo)
# ----------------------------------------------------------------------------
MARINO = "#00355F"
AZUL_LEPTON = "#035B9A"
BLANCO = "#FFFFFF"

# ----------------------------------------------------------------------------
# Interfaz
# ----------------------------------------------------------------------------
FONDO = "#F1F4F8"           # gris azulado muy claro
TARJETA = BLANCO
BORDE = "#C9D5E1"
TEXTO = "#16222E"           # 14,6:1 sobre FONDO
TEXTO_SUAVE = "#4A5867"     # 6,6:1 sobre FONDO
TEXTO_DESHABILITADO = "#8A96A3"
ACENTO = AZUL_LEPTON        # 7,1:1 sobre blanco
ACENTO_OSCURO = MARINO      # 12,5:1 sobre blanco (hover / presionado)
ACENTO_SUAVE = "#E8F0F8"    # fondos suaves de la marca
BOTON_HOVER = "#EAF0F6"
BOTON_PRESIONADO = "#DCE5EF"
BOTON_DESHABILITADO = "#F4F6F9"
ALTERNADO = "#F6F8FB"

# Cabecera (banda como la del logo) y su texto.
CABECERA_DESDE = MARINO
CABECERA_HASTA = AZUL_LEPTON
CABECERA_TEXTO = BLANCO
CABECERA_TEXTO_SUAVE = "#C5D6E8"    # 4,8:1 sobre el azul Lepton

# Piezas propias.
INTERRUPTOR_ENCENDIDO = AZUL_LEPTON   # la elección del usuario (el verde es "limpiando")
INTERRUPTOR_APAGADO = TEXTO_DESHABILITADO
INTERRUPTOR_DESHABILITADO = BORDE
MEDIDOR_FONDO = "#E7ECF2"
MEDIDOR_NIVEL = AZUL_LEPTON
MEDIDOR_SATURADO = "#BC4C00"
PUNTO_EN_ESPERA = BORDE

# ----------------------------------------------------------------------------
# Significado (no se cambian por la marca)
# ----------------------------------------------------------------------------
VERDE = "#1A7F37"     # limpiando
AMBAR = "#9A6700"     # preparando
NARANJA = "#BC4C00"   # sin limpiar (aviso)
ROJO = "#CF222E"      # error
GRIS = "#66727F"      # apagado (4,9:1 sobre blanco)

# Avisos: (fondo, borde, texto)
AVISO_ERROR = ("#FFEBE9", "#FF8182", "#82071E")
AVISO_ALERTA = ("#FFF1E5", "#FB8F44", "#762C00")
AVISO_INFO = (ACENTO_SUAVE, "#7DA3C9", MARINO)
AVISO_DEMO = ("#FBEFFF", "#8250DF", "#512A97")    # violeta: no se confunde con nada

# Ícono (bandeja y programa).
ICONO_FONDO = (MARINO, AZUL_LEPTON)          # degradé del cuadrado
ICONO_FONDO_APAGADO = ("#4F5964", "#7A8591")
ICONO_EMBLEMA = BLANCO
ICONO_MICROFONO = MARINO
ICONO_MICROFONO_APAGADO = "#4F5964"
ICONO_MARCA_LIMPIANDO = "#2DA44E"
ICONO_MARCA_AVISO = "#E3A008"
ICONO_MARCA_ERROR = ROJO
ICONO_MARCA_BORDE = BLANCO

HOJA = f"""
QWidget#raiz, QDialog {{
    background: {FONDO};
}}
QWidget {{
    color: {TEXTO};
}}
QWidget#cabecera {{
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
                                stop:0 {CABECERA_DESDE}, stop:1 {CABECERA_HASTA});
}}
QWidget#cabecera QLabel {{
    color: {CABECERA_TEXTO};
    background: transparent;
}}
QWidget#cabecera QLabel#cabeceraSuave {{
    color: {CABECERA_TEXTO_SUAVE};
}}
QWidget#cabecera QPushButton {{
    background: transparent;
    color: {CABECERA_TEXTO};
    border: 1px solid {CABECERA_TEXTO_SUAVE};
    border-radius: 6px;
    padding: 5px 12px;
    font-weight: 600;
}}
QWidget#cabecera QPushButton:hover {{
    background: {MARINO};
    border: 1px solid {CABECERA_TEXTO};
}}
QWidget#cabecera QPushButton:focus {{
    border: 2px solid {CABECERA_TEXTO};
}}
QFrame#tarjeta {{
    background: {TARJETA};
    border: 1px solid {BORDE};
    border-radius: 8px;
}}
QLabel#tituloTarjeta {{
    font-weight: 600;
    color: {MARINO};
}}
QLabel#suave {{
    color: {TEXTO_SUAVE};
}}
QLabel#tecnico {{
    color: {TEXTO_SUAVE};
}}
QLabel#numeroPaso {{
    background: {ACENTO};
    color: {BLANCO};
    border-radius: 12px;
    font-weight: 700;
}}
QFrame#separador {{
    color: {BORDE};
}}
QPushButton {{
    background: {TARJETA};
    border: 1px solid {BORDE};
    border-radius: 6px;
    padding: 5px 12px;
}}
QPushButton:hover {{
    background: {BOTON_HOVER};
}}
QPushButton:pressed {{
    background: {BOTON_PRESIONADO};
}}
QPushButton:focus {{
    border: 2px solid {ACENTO};
}}
QPushButton#principal {{
    background: {ACENTO};
    color: {BLANCO};
    border: 1px solid {ACENTO_OSCURO};
    font-weight: 600;
}}
QPushButton#principal:hover, QPushButton#principal:pressed {{
    background: {ACENTO_OSCURO};
}}
QPushButton:disabled {{
    color: {TEXTO_DESHABILITADO};
    background: {BOTON_DESHABILITADO};
}}
QPushButton#enlace {{
    background: transparent;
    border: none;
    color: {ACENTO};
    text-decoration: underline;
    padding: 2px 0px;
    font-weight: 600;
}}
QPushButton#enlace:hover {{
    color: {ACENTO_OSCURO};
}}
QPushButton#enlace:focus {{
    border: none;
    color: {ACENTO_OSCURO};
}}
QToolButton#plegable {{
    border: none;
    font-weight: 600;
    padding: 4px 0px;
    color: {TEXTO};
}}
QToolButton#plegable:hover {{
    color: {ACENTO};
}}
QProgressBar {{
    border: 1px solid {BORDE};
    border-radius: 6px;
    background: {MEDIDOR_FONDO};
    text-align: center;
    min-height: 18px;
}}
QProgressBar::chunk {{
    background: {ACENTO};
    border-radius: 5px;
}}
QRadioButton, QCheckBox {{
    spacing: 8px;
}}
QScrollArea {{
    border: none;
    background: transparent;
}}
QToolTip {{
    color: {TEXTO};
    background: {TARJETA};
    border: 1px solid {BORDE};
    padding: 4px;
}}
"""


# ----------------------------------------------------------------------------
# Tema claro fijo
# ----------------------------------------------------------------------------
# La ventana se diseñó clara. Si Windows está en tema oscuro (o con otro color
# de acento), Qt le pasa a la app una paleta oscura y los controles sin estilo
# propio (listas desplegables, botones de opción, casillas, deslizador, menús)
# quedan oscuros o del color del sistema. Para que se vea SIEMPRE igual:
#   1. estilo Fusion (dibuja todo con la paleta de la app, no con el tema);
#   2. paleta clara completa, con TODOS los colores fijados (así un cambio de
#      tema de Windows no tiene nada que completar);
#   3. se le pide a Qt el esquema de color claro (QStyleHints.setColorScheme,
#      Qt 6.8 o más; donde la plataforma no lo soporta no hace nada);
#   4. si igual cambia el esquema mientras la app está abierta, se vuelve a
#      poner la paleta clara.

def paleta_clara():
    from PySide6.QtGui import QColor, QPalette

    p = QPalette()
    colores = {
        QPalette.Window: FONDO,
        QPalette.WindowText: TEXTO,
        QPalette.Base: TARJETA,
        QPalette.AlternateBase: ALTERNADO,
        QPalette.ToolTipBase: TARJETA,
        QPalette.ToolTipText: TEXTO,
        QPalette.PlaceholderText: TEXTO_SUAVE,
        QPalette.Text: TEXTO,
        QPalette.Button: TARJETA,
        QPalette.ButtonText: TEXTO,
        QPalette.BrightText: BLANCO,
        QPalette.Light: BLANCO,
        QPalette.Midlight: BOTON_PRESIONADO,
        QPalette.Mid: BORDE,
        QPalette.Dark: TEXTO_DESHABILITADO,
        QPalette.Shadow: GRIS,
        QPalette.Highlight: ACENTO,
        QPalette.HighlightedText: BLANCO,
        QPalette.Link: ACENTO,
        QPalette.LinkVisited: ACENTO_OSCURO,
        QPalette.Accent: ACENTO,
    }
    for grupo in (QPalette.Active, QPalette.Inactive, QPalette.Disabled):
        for rol, color in colores.items():
            p.setColor(grupo, rol, QColor(color))
    # Deshabilitado: texto gris y fondos apagados.
    for rol, color in {QPalette.WindowText: TEXTO_DESHABILITADO,
                       QPalette.Text: TEXTO_DESHABILITADO,
                       QPalette.ButtonText: TEXTO_DESHABILITADO,
                       QPalette.Base: BOTON_DESHABILITADO,
                       QPalette.Button: BOTON_DESHABILITADO,
                       QPalette.Highlight: TEXTO_DESHABILITADO,
                       QPalette.Accent: TEXTO_DESHABILITADO}.items():
        p.setColor(QPalette.Disabled, rol, QColor(color))
    return p


def aplicar_tema_claro(app) -> None:
    """Deja la app con el diseño claro, sin importar el tema de Windows."""
    from PySide6.QtCore import Qt

    # Siempre se vuelve a poner: con hoja de estilo, app.style() no dice su nombre.
    app.setStyle("Fusion")
    hints = app.styleHints()
    if hasattr(hints, "setColorScheme"):
        hints.setColorScheme(Qt.ColorScheme.Light)
    app.setPalette(paleta_clara())
    app.setStyleSheet(HOJA)
    if not app.property("lepton_tema_claro"):
        app.setProperty("lepton_tema_claro", True)
        if hasattr(hints, "colorSchemeChanged"):
            hints.colorSchemeChanged.connect(lambda *_: app.setPalette(paleta_clara()))
