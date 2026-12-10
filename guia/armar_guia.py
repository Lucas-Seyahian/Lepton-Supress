"""
Arma "Guía de Lepton Supress.pdf" a partir de guia.html.

    C:\\CoWork\\LeptonSupress\\.venv\\Scripts\\python.exe guia\\armar_guia.py
    ... armar_guia.py --revisar CARPETA    (además guarda cada página como PNG en CARPETA)

- Las capturas se leen directamente de ..\\pruebas\\ui\\capturas\\ (las referencia guia.html):
  si se regeneran con los mismos nombres, alcanza con volver a correr este script.
- Usa QtWebEngine (Chromium) de PySide6, sin abrir ventanas (QT_QPA_PLATFORM=offscreen).
- No instala nada ni toca nada fuera de esta carpeta (salvo la carpeta de --revisar).
"""

from __future__ import annotations

import argparse
import os
import re
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

AQUI = os.path.dirname(os.path.abspath(__file__))
FUENTE = os.path.join(AQUI, "guia.html")
SALIDA = os.path.join(AQUI, "Guía de Lepton Supress.pdf")
MARGEN_MM = (16, 15, 16, 15)   # izquierda, arriba, derecha, abajo
ESPERA_MAXIMA_S = 90


def revisar_fuente() -> list[str]:
    """Avisa imágenes que faltan, puntos VERIFICAR / COMPLETAR y el nombre viejo."""
    with open(FUENTE, encoding="utf-8") as f:
        html = f.read()
    problemas = []
    for src in re.findall(r'<img[^>]+src="([^"]+)"', html):
        ruta = os.path.normpath(os.path.join(AQUI, src))
        if not os.path.isfile(ruta):
            problemas.append(f"FALTA la imagen: {ruta}")
    if re.search("voz" + "limpia", html, re.IGNORECASE):
        problemas.append("Aparece el nombre viejo de la app: hay que sacarlo.")
    n_verificar = html.count("VERIFICAR")
    n_completar = html.count("[COMPLETAR")
    print(f"Puntos VERIFICAR en la fuente: {n_verificar}")
    print(f"Puntos [COMPLETAR] en la fuente: {n_completar}")
    return problemas


def armar(revisar: str | None) -> int:
    from PySide6.QtCore import QMarginsF, QTimer, QUrl
    from PySide6.QtGui import QPageLayout, QPageSize
    from PySide6.QtWidgets import QApplication
    from PySide6.QtWebEngineCore import QWebEnginePage

    app = QApplication.instance() or QApplication(sys.argv[:1])
    pagina = QWebEnginePage()
    resultado = {"ok": False, "motivo": "no terminó a tiempo"}
    temporal = SALIDA + ".tmp"

    def al_cargar(ok: bool) -> None:
        if not ok:
            resultado["motivo"] = "no se pudo cargar guia.html"
            app.quit()
            return
        izq, arr, der, aba = MARGEN_MM
        layout = QPageLayout(QPageSize(QPageSize.A4), QPageLayout.Portrait,
                             QMarginsF(izq, arr, der, aba), QPageLayout.Millimeter)
        # Pequeña espera para que terminen de decodificarse las imágenes.
        QTimer.singleShot(500, lambda: pagina.printToPdf(temporal, layout))

    def al_imprimir(_ruta: str, ok: bool) -> None:
        resultado["ok"] = ok
        resultado["motivo"] = "" if ok else "falló la impresión a PDF"
        app.quit()

    pagina.loadFinished.connect(al_cargar)
    pagina.pdfPrintingFinished.connect(al_imprimir)
    pagina.load(QUrl.fromLocalFile(FUENTE))
    QTimer.singleShot(ESPERA_MAXIMA_S * 1000, app.quit)
    app.exec()
    pagina.deleteLater()

    if not resultado["ok"]:
        if os.path.exists(temporal):
            os.remove(temporal)
        print("ERROR:", resultado["motivo"])
        return 1
    os.replace(temporal, SALIDA)
    paginas = contar_y_revisar(SALIDA, revisar)
    print(f"Listo: {SALIDA} ({paginas} páginas)")
    return 0


def contar_y_revisar(pdf: str, carpeta: str | None) -> int:
    """Cuenta las páginas y, si se pide, las guarda como PNG para mirarlas."""
    from PySide6.QtCore import QSize
    from PySide6.QtPdf import QPdfDocument

    doc = QPdfDocument()
    doc.load(pdf)
    n = doc.pageCount()
    if carpeta:
        os.makedirs(carpeta, exist_ok=True)
        for i in range(n):
            tam = doc.pagePointSize(i)
            escala = 110 / 72          # ~110 ppp: alcanza para revisar a ojo
            img = doc.render(i, QSize(int(tam.width() * escala), int(tam.height() * escala)))
            img.save(os.path.join(carpeta, f"pagina_{i + 1:02d}.png"))
        print(f"Páginas guardadas como imagen en: {carpeta}")
    doc.close()
    return n


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--revisar", metavar="CARPETA",
                    help="guardar cada página del PDF como PNG en esta carpeta")
    args = ap.parse_args()
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    problemas = revisar_fuente()
    for p in problemas:
        print("AVISO:", p)
    if any(p.startswith("FALTA") for p in problemas):
        print("No se arma el PDF hasta que estén todas las imágenes.")
        return 1
    return armar(args.revisar)


if __name__ == "__main__":
    sys.exit(main())
