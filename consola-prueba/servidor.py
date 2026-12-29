import html, json, os
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

DATOS, VIDEOS = os.environ.get("OBS_DATOS", "."), os.environ.get("OBS_VIDEOS", ".")
PAGINA = """<!doctype html><html lang="es"><meta charset="utf-8"><title>Consola de prueba</title>
<style>body{{margin:0;height:100vh;display:grid;place-content:center;gap:.6rem;background:#101110;color:#efece2;
font:18px B612,"DejaVu Sans",sans-serif;text-align:center}}h1{{margin:0;font-size:2.6rem}}p{{margin:0;color:#a9aa9f}}</style>
<h1>Consola de prueba</h1><p>Aquí irá la consola de producción. El resto del sistema ya funciona.</p>
<p>Video: {codificador} a {alto}p · Grabaciones en {videos}</p></html>"""


class P(BaseHTTPRequestHandler):
    def log_message(self, *_):
        pass

    def do_GET(self):
        if self.headers.get("Host") != "127.0.0.1:8800":
            return self.responder(403, "text/plain", "")
        if self.path == "/salud":
            return self.responder(200, "application/json", json.dumps(
                {"estado": "ok", "consola": "prueba", "transmitiendo": False, "grabando": False}))
        if self.path == "/":
            return self.responder(200, "text/html", PAGINA.format(
                codificador=html.escape(os.environ.get("OS_CODIFICADOR", "sin comprobar")),
                alto=html.escape(os.environ.get("OS_ALTO", "1080")), videos=html.escape(VIDEOS)))
        self.responder(404, "text/plain", "")

    def responder(self, codigo, tipo, texto):
        cuerpo = texto.encode()
        self.send_response(codigo)
        self.send_header("Content-Type", tipo + "; charset=utf-8")
        self.send_header("Content-Length", str(len(cuerpo)))
        self.end_headers()
        self.wfile.write(cuerpo)


# Comprueba que las carpetas del contrato existen y se pueden escribir
for carpeta in (DATOS, VIDEOS):
    if not os.access(carpeta, os.W_OK):
        print("No se puede escribir en", carpeta, flush=True)
ThreadingHTTPServer(("127.0.0.1", 8800), P).serve_forever()
