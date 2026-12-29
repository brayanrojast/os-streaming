"""Rutas, estado guardado y utilidades compartidas."""
import json, os, pathlib, subprocess, time, urllib.error, urllib.request

ESTADO = pathlib.Path(os.environ.get("OS_ESTADO", "/var/lib/os-streaming"))
CORRE = pathlib.Path(os.environ.get("OS_CORRE", "/run/os-streaming"))
VIDEOS = pathlib.Path(os.environ.get("OS_VIDEOS", "/srv/videos"))
MEDIO = pathlib.Path("/run/live/medium")
VERSION_ARCHIVO = pathlib.Path(__file__).with_name("version")
UID_CONSOLA, UID_PANTALLA, UID_PANEL = 971, 972, 973
SALUD = "http://127.0.0.1:8800/salud"
PUERTOS = (9001, 9002, 9003, 9004)

INICIAL = {"asistente": False, "paso": 0, "region": "es_CO", "teclado": "latam",
           "zona": "America/Bogota", "video": {"tipo": "memoria"}, "salidas": {}}


class Fallo(Exception):
    """Error con un mensaje pensado para mostrarse al usuario."""


def version():
    try:
        return VERSION_ARCHIVO.read_text().strip()
    except OSError:
        return "0.0.0-desarrollo"


def ejecutar(*orden, entrada=None, tiempo=30, revisar=True, entorno=None):
    try:
        r = subprocess.run([str(x) for x in orden], input=entrada, capture_output=True, text=True,
                           timeout=tiempo, env={"PATH": "/usr/sbin:/usr/bin:/sbin:/bin", "LC_ALL": "C.UTF-8",
                                                **(entorno or {})})
    except subprocess.TimeoutExpired:
        raise Fallo(f"El sistema tardó demasiado en responder ({orden[0]}).")
    except FileNotFoundError:
        raise Fallo(f"Falta el programa {orden[0]}.")
    if revisar and r.returncode:
        detalle = (r.stderr or r.stdout).strip().splitlines()
        raise Fallo(f"{os.path.basename(str(orden[0]))}: {detalle[-1] if detalle else 'error ' + str(r.returncode)}")
    return r.stdout


def leer_estado():
    datos = dict(INICIAL)
    try:
        datos.update(json.loads((ESTADO / "sistema.json").read_text()))
    except (OSError, ValueError):
        pass
    return datos


def guardar_estado(**cambios):
    datos = leer_estado()
    datos.update(cambios)
    escribir(ESTADO / "sistema.json", json.dumps(datos, ensure_ascii=False, indent=1), 0o644)
    return datos


def escribir(ruta, texto, modo=0o600):
    """Escritura atómica: un corte de luz deja el archivo viejo o el nuevo, nunca medio."""
    ruta = pathlib.Path(ruta)
    ruta.parent.mkdir(parents=True, exist_ok=True)
    tmp = ruta.with_name(f".{ruta.name}.tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as f:
        f.write(texto)
        f.flush()
        os.fsync(f.fileno())
    os.chmod(tmp, modo)
    os.replace(tmp, ruta)


def _archivo_creciendo():
    ahora = time.time()
    try:
        for i, ruta in enumerate(VIDEOS.rglob("*")):
            if i > 5000:
                break
            if ruta.is_file() and ahora - ruta.stat().st_mtime < 12:
                return True
    except OSError:
        pass
    return False


def actividad():
    """Qué está haciendo la consola. 'ocupada' es True, False o None (no se puede saber)."""
    r = {"responde": False, "transmitiendo": None, "grabando": None, "camaras": None}
    try:
        try:
            x = urllib.request.build_opener(urllib.request.ProxyHandler({})).open(SALUD, timeout=2)
        except urllib.error.HTTPError as e:   # un 503 también dice si está transmitiendo
            x = e
        with x:
            r["responde"] = x.status == 200
            try:
                d = json.loads(x.read(65536))
            except ValueError:
                d = {}
            if isinstance(d, dict):
                for k in ("transmitiendo", "grabando"):
                    if isinstance(d.get(k), bool):
                        r[k] = d[k]
                if isinstance(d.get("camaras"), list):
                    r["camaras"] = d["camaras"][:4]
    except OSError:
        pass
    if _archivo_creciendo():
        r["grabando"] = True
    if r["transmitiendo"] or r["grabando"]:
        r["ocupada"] = True
    elif r["transmitiendo"] is False and r["grabando"] is False:
        r["ocupada"] = False
    else:
        r["ocupada"] = None
    return r


def exigir_libre(accion):
    a = actividad()
    if a["ocupada"]:
        raise Fallo(f"Hay una transmisión o grabación en curso. {accion} tendrá que esperar.")
    if a["ocupada"] is None:
        raise Fallo("La consola no informa si está transmitiendo o grabando. "
                    f"Por seguridad no se permite: {accion.lower()}.")
