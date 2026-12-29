"""Panel y consola provisional reales con un administrador de mentira. Para ver y probar la interfaz sin ISO."""
import json, os, pathlib, socketserver, subprocess, sys, tempfile, threading, time
RAIZ = pathlib.Path(__file__).resolve().parents[2]
T = pathlib.Path(tempfile.mkdtemp(prefix="os-sim-"))
(T / "videos").mkdir(); (T / "estado").mkdir()
E = dict(os.environ, OS_ESTADO=str(T / "estado"), OS_CORRE=str(T), OS_VIDEOS=str(T / "videos"), OS_SOCKET=str(T / "s"),
         OBS_DATOS=str(T), OBS_VIDEOS=str(T / "videos"), OS_CODIFICADOR="vah264enc", PYTHONDONTWRITEBYTECODE="1")
os.environ.update(E); sys.dont_write_bytecode = True
sys.path.insert(0, str(RAIZ / "sistema/usr/lib/os-streaming"))
import comun, sistema
from comun import Fallo
GB = 10 ** 9
MINT = dict(path="/dev/sda", nombre="sda", tamano=1000 * GB, solo_lectura=False, marca="ATA WDC WD10EZEX", serie="WD-1", externo=False, arranque=False,
            montado=False, partes=[dict(id="efi1", nombre="sda1", path="/dev/sda1", tamano=GB // 2, fs="vfat", etiqueta=None, contenido="Arranque del equipo (EFI)", sistema=None, montado=False, sirve=False),
                                   dict(id="mint-1", nombre="sda2", path="/dev/sda2", tamano=999 * GB, fs="ext4", etiqueta=None, contenido="Datos de Linux (ext4)", sistema="Linux Mint 22", montado=False, sirve=True)])
USB = dict(path="/dev/sdb", nombre="sdb", tamano=32 * GB, solo_lectura=False, marca="Kingston DataTraveler", serie="K1", externo=True, arranque=True, montado=True, partes=[])
EXT = dict(path="/dev/sdc", nombre="sdc", tamano=2000 * GB, solo_lectura=False, marca="Seagate Expansion", serie="S2", externo=True, arranque=False, montado=False,
           partes=[dict(id="ext-1", nombre="sdc1", path="/dev/sdc1", tamano=2000 * GB, fs="exfat", etiqueta="GRABACIONES", contenido="Datos", sistema=None, montado=False, sirve=True)])
WIFI = [dict(ssid="Estudio", hex="45", senal=82, senal_uso=82, bandas=["2,4 GHz", "5 GHz"], seguridad="WPA2", en_uso=False, banda=None),
        dict(ssid="<b>Vecino</b> con un nombre largísimo", hex="46", senal=41, bandas=["2,4 GHz"], seguridad="WPA2", en_uso=False, banda=None)]
S = dict(red=True, paquetes=[0] * 4, vol=70, tarea=None, pedidas=[], modo="1920x1080@60.000")


def red(d=None):
    ip = "192.168.1.40" if S["red"] else None
    return dict(equipos=[dict(nombre="enp3s0", tipo="ethernet", conectado=S["red"], estado="connected" if S["red"] else "unavailable", ip=ip, conexion="u1", metodo="auto"),
                         dict(nombre="wlp2s0", tipo="wifi", conectado=False, estado="disconnected", ip=None, conexion="", metodo="auto")],
                wifi=next((w for w in WIFI if w["en_uso"]), None), redes=WIFI, ip=ip, hay_wifi=True, guardadas=[])


def conectar(d):
    if d.get("clave") != "correcta1":
        raise Fallo("La clave no es correcta.")
    WIFI[0].update(en_uso=True, banda="2,4 GHz")
    return red()


def audio(d=None):
    return dict(disponible=True, salidas=[dict(id=50, nombre="Audio interno, salida analógica", volumen=S["vol"], silencio=False, elegido=True), dict(id=51, nombre="HDMI / DisplayPort", volumen=100, silencio=False, elegido=False)],
                entradas=[dict(id=60, nombre="Micrófono USB", volumen=80, silencio=False, elegido=True)])


def discos(d=None):
    return dict(discos=[MINT, USB, EXT], video=comun.leer_estado()["video"], persistencia=None, video_total=6 * 10 ** 8, video_libre=5 * 10 ** 8)


def elegir(d):
    if d.get("id") == "mint-1" and d.get("acepto_interno") is not True:
        raise Fallo("Es un disco interno del equipo.")
    comun.guardar_estado(video={"tipo": "disco", "id": d["id"], "nombre": "x"}); return {}


def comprobar(d):
    if (d["confirmacion1"], d["confirmacion2"]) != ("BORRAR", "ATA WDC WD10EZEX"):
        raise Fallo("El nombre del disco no coincide. No se borró nada.")
    S["tarea"] = time.time(); return {}


def tarea(d):
    p = min(1, (time.time() - (S["tarea"] or 0)) / 3)
    return dict(nombre="instalar", activa=p < 1, hecho=int(p * 100), total=100, error=None, resultado={})


def camaras(d):
    S["paquetes"][0] += 900
    return dict(paquetes=list(S["paquetes"]))


def pantallas(d=None):
    if d and d.get("modo"): S["modo"] = d["modo"]
    return dict(pantallas=[dict(nombre="HDMI-A-1", marca="LG 24MP59G", activa=True, escala=1, modos=[dict(modo=m, ancho=a, alto=b, hz=60, actual=m == S["modo"])
                for m, a, b in (("1920x1080@60.000", 1920, 1080), ("1366x768@59.790", 1366, 768))])])


ORDENES = dict(opciones=sistema.opciones, ajustar=lambda d: comun.guardar_estado(**d) and {"reinicia_pantalla": False}, asistente=sistema.asistente, red=red, wifi_buscar=red,
               wifi_conectar=conectar, camaras=camaras, audio=audio, audio_volumen=lambda d: S.update(vol=d["volumen"]) or audio(), audio_elegir=audio, audio_silencio=audio, audio_probar=lambda d: {},
               discos=discos, video_elegir=elegir, pantallas=pantallas, pantalla_cambiar=pantallas, pantallas_reaplicar=lambda d: {}, tarea=tarea,
               actualizacion=lambda d: dict(version="0.1.0", ranura="iso", anterior=None, actualizable=False), actualizacion_buscar=lambda d: dict(actuales=[]),
               diagnostico=lambda d: dict(texto="OS 0.1.0\n== Equipo ==\nsimulado"), instalar_discos=lambda d: dict(discos=[{**MINT, "impedimento": None}, {**USB, "impedimento": "Es la USB desde la que estás trabajando."}]),
               instalar_preparar=lambda d: dict(disco=MINT, permiso="p", frase1="BORRAR", frase2="ATA WDC WD10EZEX"), instalar_ejecutar=comprobar, instalar_cancelar=lambda d: {},
               reiniciar=lambda d: {}, apagar=lambda d: {}, _sin_red=lambda d: S.update(red=False) or {}, _pedidas=lambda d: S["pedidas"])


class A(socketserver.StreamRequestHandler):
    def handle(self):
        p = json.loads(self.rfile.readline())
        if p["orden"] not in ("camaras", "red", "tarea"): S["pedidas"].append(p["orden"])
        try: r = {"ok": ORDENES[p["orden"]](p["datos"])}
        except Fallo as e: r = {"error": str(e)}
        self.wfile.write(json.dumps(r).encode() + b"\n")


class U(socketserver.ThreadingUnixStreamServer):
    daemon_threads = True


threading.Thread(target=U(str(T / "s"), A).serve_forever, daemon=True).start()
hijos = [subprocess.Popen([sys.executable, str(RAIZ / "sistema/usr/lib/os-streaming/panel.py")], env=E), subprocess.Popen([sys.executable, str(RAIZ / "consola-prueba/servidor.py")], env=E)]
try:
    sys.stdin.read()      # termina cuando quien lo abrió cierra la entrada
finally:
    for h in hijos: h.terminate()
