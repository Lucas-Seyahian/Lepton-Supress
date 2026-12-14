"""Servidor HTTP de prueba que escucha SOLO en 127.0.0.1 (esta PC). Las pruebas de
actualizaciones lo usan en lugar de internet. Se cierra con `cerrar()` (o `with`)."""

import os
import shutil
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


class ServidorLocal:
    """`rutas`: {"/camino": (código, cuerpo, encabezados_extra)}; el cuerpo son bytes o
    la ruta (os.PathLike) de un archivo, que se manda de a pedazos.
    Opciones por ruta (en encabezados_extra, se sacan antes de mandar):
      "_cortar_en": manda solo esos bytes del cuerpo y corta la conexión.
      "_largo": Content-Length que se anuncia (por defecto, el largo real).
    `pedidos` guarda (camino, encabezados recibidos) de cada pedido."""

    def __init__(self, rutas=None):
        self.rutas = dict(rutas or {})
        self.pedidos = []
        dueno = self

        class Manejador(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, *a):      # sin mensajes en la consola
                pass

            def do_GET(self):
                dueno.pedidos.append((self.path, dict(self.headers)))
                codigo, cuerpo, extra = dueno.rutas.get(self.path, (404, b"no encontrado", {}))
                extra = dict(extra)
                cortar = extra.pop("_cortar_en", None)
                archivo = cuerpo if isinstance(cuerpo, os.PathLike) else None
                largo = extra.pop("_largo", os.path.getsize(archivo) if archivo else len(cuerpo))
                self.send_response(codigo)
                for k, v in extra.items():
                    self.send_header(k, v)
                self.send_header("Content-Length", str(largo))
                self.send_header("Connection", "close")
                self.end_headers()
                try:
                    if archivo:
                        with open(archivo, "rb") as f:
                            shutil.copyfileobj(f, self.wfile, 1 << 20)
                    else:
                        self.wfile.write(cuerpo if cortar is None else cuerpo[:cortar])
                    self.wfile.flush()
                except OSError:
                    pass
                self.close_connection = True

        self.servidor = ThreadingHTTPServer(("127.0.0.1", 0), Manejador)
        self.servidor.daemon_threads = True
        self.puerto = self.servidor.server_address[1]
        self.base = f"http://127.0.0.1:{self.puerto}/"
        self.hilo = threading.Thread(target=self.servidor.serve_forever, daemon=True)
        self.hilo.start()

    def cerrar(self):
        self.servidor.shutdown()
        self.servidor.server_close()
        self.hilo.join(5)

    def __enter__(self):
        return self

    def __exit__(self, *a):
        self.cerrar()
