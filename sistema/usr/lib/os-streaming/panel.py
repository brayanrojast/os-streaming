"""Interfaz del sistema. Corre sin privilegios y escucha solo en 127.0.0.1."""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import glob, json, pathlib, secrets, socket, subprocess, threading, time, traceback, urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import comun

PUERTO = int(os.environ.get("OS_PUERTO", "8801"))
ORIGEN = f"http://127.0.0.1:{PUERTO}"
WEB = pathlib.Path(__file__).with_name("web")
SOCKET = os.environ.get("OS_SOCKET", "/run/os-streaming/admin.sock")
FICHA = secrets.token_urlsafe(32)
TIPOS = {"/": ("index.html", "text/html"), "/estilo.css": ("estilo.css", "text/css"),
         "/app.js": ("app.js", "text/javascript"), "/marca.svg": ("marca.svg", "image/svg+xml")}
CABECERAS = {
    "Content-Security-Policy": "default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self' data:; "
    "connect-src 'self'; frame-src http://127.0.0.1:8800; frame-ancestors 'none'; base-uri 'none'; form-action 'none'",
    "X-Content-Type-Options": "nosniff", "Referrer-Policy": "no-referrer", "Cache-Control": "no-store",
    "Cross-Origin-Resource-Policy": "same-origin", "X-Frame-Options": "DENY"}


def pedir(orden, datos=None, tiempo=90):
    """Una petición al servicio de administrador."""
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as s:
        s.settimeout(tiempo)
        s.connect(SOCKET)
        s.sendall(json.dumps({"orden": orden, "datos": datos or {}}).encode() + b"\n")
        r = b""
        while not r.endswith(b"\n"):
            t = s.recv(262144)
            if not t:
                break
            r += t
    return json.loads(r or b'{"error": "El sistema no respondi\\u00f3."}')


class Vigia(threading.Thread):
    """Reúne el estado cada pocos segundos para que la interfaz solo tenga que leerlo."""
    def __init__(self):
        super().__init__(daemon=True)
        self.cerrojo = threading.Lock()
        self.red, self.discos, self.consola = {}, {}, {"responde": False, "ocupada": None}
        self.paquetes, self.camaras = None, [{"activa": False, "vista": 0, "corte": 0} for _ in range(4)]
        self.latido, self.sin_consola, self.cpu, self._antes = 0, time.monotonic(), 0, None
        self.nueva_pantalla, self.desde = False, time.monotonic()

    def run(self):
        n = 0
        while True:
            for cada, f in ((1, self._camaras), (2, self._consola), (5, self._red), (5, self._espacio), (1, self._cpu),
                            (1, self._pantalla)):
                if n % cada == 0:
                    try:
                        f()
                    except Exception as e:
                        if n % 60 == 0:
                            print("Vigía:", f.__name__, type(e).__name__, flush=True)
            n += 1
            time.sleep(2)

    def _camaras(self):
        p, ahora = pedir("camaras", tiempo=5)["ok"]["paquetes"], time.monotonic()
        if self.paquetes:
            for c, antes, despues in zip(self.camaras, self.paquetes, p):
                # Un vídeo son cientos de paquetes por segundo; un par sueltos no son una cámara
                if despues - antes > 20:
                    c.update(activa=True, vista=ahora, corte=0)
                elif c["activa"] and ahora - c["vista"] > 4:
                    c.update(activa=False, corte=ahora)
        self.paquetes = p

    def _consola(self):
        self.consola = comun.actividad()
        if self.consola["responde"]:
            self.sin_consola = time.monotonic()

    def _red(self):
        self.red = pedir("red", tiempo=30).get("ok", self.red)

    def _espacio(self):
        u = os.statvfs(comun.VIDEOS)
        self.discos = {"libre": u.f_bavail * u.f_frsize, "total": u.f_blocks * u.f_frsize}

    def _cpu(self):
        v = [int(x) for x in open("/proc/stat").readline().split()[1:9]]
        if self._antes:
            d = [a - b for a, b in zip(v, self._antes)]
            self.cpu = round(100 * (1 - (d[3] + d[4]) / max(1, sum(d))))
        self._antes = v

    def _pantalla(self):
        ahora = time.monotonic()
        if self.nueva_pantalla:
            self.nueva_pantalla = False
            pedir("pantallas_reaplicar", tiempo=20)
        # Imagen congelada: el proceso sigue vivo pero no presenta cuadros. systemd no lo vería. Al reiniciarla se deja de
        # usar la gráfica, que es la causa probable. La consola va aparte: ni la grabación ni la emisión se cortan.
        # El latido solo llega si se dibuja, así que con el monitor apagado o desconectado no dice nada.
        if not monitor():
            self.desde = ahora; self.latido = self.latido and ahora
        elif ahora - (self.latido or self.desde) > (60 if self.latido else 120):
            self.latido, self.desde = 0, ahora
            print("La pantalla dejó de responder: se reinicia sin usar la gráfica.", flush=True)
            pedir("reiniciar_pantalla", {"sin_gpu": True}, tiempo=10)


def monitor():
    """¿Hay algún monitor conectado y encendido por el sistema?"""
    for r in glob.glob("/sys/class/drm/card*-*/status"):
        try:
            if open(r).read().strip() == "connected" and open(os.path.dirname(r) + "/enabled").read().strip() == "enabled":
                return True
        except OSError:
            pass
    return False


def temperatura():
    t = []
    for ruta in glob.glob("/sys/class/hwmon/hwmon*/name"):
        try:
            if open(ruta).read().strip() in ("coretemp", "k10temp", "zenpower"):
                t += [int(open(x).read()) / 1000 for x in glob.glob(os.path.dirname(ruta) + "/temp*_input")]
        except (OSError, ValueError):
            pass
    return round(max(t)) if t else None


def codificador():
    try:
        return json.loads(pathlib.Path("/run/os-codificador/codificador.json").read_text())
    except (OSError, ValueError):
        return None


def avisos(v, estado, temp):
    a = []
    def poner(nivel, titulo, texto, ir=None):
        a.append({"nivel": nivel, "titulo": titulo, "texto": texto, "ir": ir})
    ahora = time.monotonic()
    if not v.consola["responde"] and ahora - v.sin_consola > 25:
        poner("rojo", "La consola no responde", "Si no vuelve sola en un minuto, reiníciala desde Ajustes › Sistema.", "sistema")
    for i, c in enumerate(v.camaras, 1):
        if c["corte"] and ahora - c["corte"] < 60:
            poner("rojo", f"Cámara {i} sin señal", "Dejó de enviar video. Revisa que la app siga abierta y el iPhone cerca del router.", "iphones")
    if v.red and not v.red.get("ip"):
        poner("ambar", "Sin red", "Puedes mezclar y grabar. Para usar iPhones o transmitir, conecta el cable o el Wi-Fi.", "red")
    w = v.red.get("wifi")
    cable = any(e["tipo"] == "ethernet" and e["conectado"] and e["ip"] for e in v.red.get("equipos", []))
    if w and not cable:
        if w.get("banda") == "2,4 GHz":
            poner("ambar", "Este equipo está en Wi-Fi de 2,4 GHz", "El video de los iPhones puede cortarse. Usa cable de red"
                  + (" o la banda de 5 GHz de esta red." if len(w["bandas"]) > 1 else " o una red de 5 GHz."), "red")
        if w.get("senal_uso", 100) < 50:
            poner("ambar", "Señal Wi-Fi débil", f"Llega al {w['senal_uso']} %. Acerca el equipo al router o usa cable.", "red")
    if w and w["bandas"] == ["2,4 GHz"]:
        poner("ambar", "Cámaras en 2,4 GHz", f"La red «{w['ssid']}» solo se ve en 2,4 GHz: los iPhones conectados a ella "
              "también usan esa banda. Pásalos a una red de 5 GHz.", "iphones")
    libre, memoria = v.discos.get("libre"), estado["video"].get("tipo") == "memoria"
    if memoria and estado["asistente"]:
        poner("ambar", "Las grabaciones están en memoria", "Se pierden al apagar y caben pocos minutos. Elige un disco para grabar.", "discos")
    elif libre is not None and libre < 1e9:
        poner("rojo", "Disco casi lleno", "Queda menos de 1 GB para grabar.", "discos")
    elif libre is not None and libre < 5e9:
        poner("ambar", "Poco espacio para grabar", f"Quedan {libre / 1e9:.1f} GB, unos {int(libre / 34e6)} minutos.".replace(".", ",", 1), "discos")
    if temp and temp >= 85:
        poner("rojo" if temp >= 95 else "ambar", f"Equipo caliente: {temp} °C", "Despeja la ventilación; si sigue subiendo, el video irá a saltos.")
    if (codificador() or {}).get("justo"):
        poner("ambar", "Este equipo va justo para 1080p30", "Haz una prueba larga antes de salir al aire. Si la imagen va a saltos, usa menos cámaras.", "sistema")
    if estado.get("actualizacion_fallida"):
        poner("ambar", "Se volvió a la versión anterior", "La actualización no arrancó bien, así que el equipo regresó solo a la que funcionaba.", "sistema")
    return sorted(a, key=lambda x: x["nivel"] != "rojo")


def enlace_iphone(app, ip, camara, codif):
    """Direcciones que abren la app del iPhone ya configurada."""
    url = f"srt://{ip}:{9000 + camara}"
    if app == "larix":
        campos = [("conn[][url]", url), ("conn[][name]", f"OS Camara {camara}"), ("conn[][overwrite]", "on"),
                  ("conn[][mode]", "va"), ("conn[][srtmode]", "c"), ("conn[][srtlatency]", "250"),
                  ("enc[vid][res]", "1920x1080"), ("enc[vid][fps]", "30"), ("enc[vid][bitrate]", "6000"),
                  ("enc[vid][format]", "avc"), ("enc[vid][keyframe]", "2"), ("enc[vid][orientation]", "landscape")]
        return "larix://set/v1?" + "&".join(f"{k}={urllib.parse.quote(v, safe='')}" for k, v in campos)
    if app == "moblin":
        blob = {"streams": [{"name": f"OS Camara {camara}", "url": url, "selected": True, "video": {
            "resolution": "1920x1080", "fps": 30, "bitrate": 6000000, "codec": "H.264/AVC"}, "srt": {"latency": 250}}]}
        return "moblin://?" + urllib.parse.quote(json.dumps(blob, separators=(",", ":")), safe="")
    return url


class Peticion(BaseHTTPRequestHandler):
    server_version, sys_version, protocol_version, timeout = "OS", "", "HTTP/1.1", 20

    def log_message(self, *_):
        pass

    def _responder(self, codigo, cuerpo, tipo="application/json"):
        if not isinstance(cuerpo, bytes):
            cuerpo = json.dumps(cuerpo, ensure_ascii=False).encode()
        self.send_response(codigo)
        self.send_header("Content-Type", tipo + "; charset=utf-8")
        self.send_header("Content-Length", str(len(cuerpo)))
        for k, v in CABECERAS.items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(cuerpo)

    def _permitido(self, escribir):
        """Rechaza otros nombres de host (DNS rebinding) y cualquier petición nacida en otra página."""
        if self.headers.get("Host") != f"127.0.0.1:{PUERTO}":
            return False
        if self.headers.get("Origin", ORIGEN) != ORIGEN:
            return False
        if self.headers.get("Sec-Fetch-Site", "none") not in ("same-origin", "none"):
            return False
        if escribir:
            return (self.headers.get("Origin") == ORIGEN
                    and self.headers.get("Content-Type", "").split(";")[0] == "application/json"
                    and secrets.compare_digest(self.headers.get("X-OS-Ficha", "").encode(), FICHA.encode()))
        return True

    def do_GET(self):
        if not self._permitido(False):
            return self._responder(403, {"error": "Petición rechazada."})
        ruta, _, consulta = self.path.partition("?")
        if ruta in TIPOS:
            nombre, tipo = TIPOS[ruta]
            cuerpo = (WEB / nombre).read_bytes()
            if ruta == "/":
                cuerpo = cuerpo.replace(b"{{FICHA}}", FICHA.encode())
            return self._responder(200, cuerpo, tipo)
        if ruta == "/salud":
            return self._responder(200, {"estado": "ok", "pantalla": bool(VIGIA.latido) and time.monotonic() - VIGIA.latido < 20})
        if ruta == "/api/resumen":
            return self._responder(200, self._resumen())
        if ruta == "/api/qr":
            return self._qr(urllib.parse.parse_qs(consulta))
        self._responder(404, {"error": "No existe."})

    def _resumen(self):
        v, estado, temp = VIGIA, comun.leer_estado(), temperatura()
        return {"version": comun.version(), "asistente": estado["asistente"], "paso": estado["paso"],
                "ip": v.red.get("ip"), "wifi": v.red.get("wifi"), "camaras": [c["activa"] for c in v.camaras],
                "consola": v.consola, "disco": v.discos, "video": estado["video"], "cpu": v.cpu, "temperatura": temp,
                "codificador": codificador(), "hora": time.strftime("%H:%M"), "avisos": avisos(v, estado, temp),
                "version_pendiente": estado.get("version_pendiente")}

    def _qr(self, q):
        app, camara, ip = q.get("app", [""])[0], q.get("camara", [""])[0], VIGIA.red.get("ip")
        if app not in ("larix", "moblin", "srt") or camara not in ("1", "2", "3", "4"):
            return self._responder(400, {"error": "Cámara no válida."})
        if not ip:
            return self._responder(409, {"error": "Sin red."})
        r = subprocess.run(["qrencode", "-t", "SVG", "--svg-path", "-l", "L", "-m", "3", "-o", "-"],
                           input=enlace_iphone(app, ip, int(camara), codificador()).encode(), capture_output=True, timeout=5)
        self._responder(200 if r.returncode == 0 else 500, r.stdout, "image/svg+xml")

    def do_POST(self):
        largo = self.headers.get("Content-Length", "")
        if not self._permitido(True) or not largo.isdigit() or int(largo) > 32768:
            self.close_connection = True
            return self._responder(403, {"error": "Petición rechazada."})
        cuerpo = self.rfile.read(int(largo))
        if self.path == "/api/latido":
            if not VIGIA.latido:
                VIGIA.nueva_pantalla = True
            VIGIA.latido = time.monotonic()
            return self._responder(200, {})
        if self.path != "/api/orden":
            return self._responder(404, {"error": "No existe."})
        try:
            p = json.loads(cuerpo)
            r = pedir(str(p["orden"]), p.get("datos") or {})
        except (ValueError, KeyError, TypeError):
            return self._responder(400, {"error": "Petición mal formada."})
        except OSError:
            return self._responder(503, {"error": "El servicio del sistema se está reiniciando. Prueba otra vez."})
        self._responder(200 if "ok" in r else 409, r)


class Servidor(ThreadingHTTPServer):
    daemon_threads, allow_reuse_address = True, True

    def handle_error(self, *_):
        if not isinstance(sys.exc_info()[1], OSError):
            t = traceback.extract_tb(sys.exc_info()[2])[-1]
            print(f"Error {sys.exc_info()[0].__name__} en {t.filename}:{t.lineno}", flush=True)


VIGIA = Vigia()
if __name__ == "__main__":
    VIGIA.start()
    Servidor(("127.0.0.1", PUERTO), Peticion).serve_forever()
