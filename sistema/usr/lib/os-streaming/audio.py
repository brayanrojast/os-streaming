"""Volumen y dispositivos de PipeWire, que corre dentro de la sesión del usuario 'consola'."""
import json, re
import comun
from comun import Fallo, ejecutar


def _wp(*orden, **k):
    return ejecutar("runuser", "-u", "consola", "--", "env", f"XDG_RUNTIME_DIR=/run/user/{comun.UID_CONSOLA}",
                    "HOME=/var/lib/os-streaming/consola-hogar", *orden, tiempo=8, **k)


def estado(_=None):
    try:
        objetos = json.loads(_wp("pw-dump"))
    except (Fallo, ValueError):
        return {"disponible": False, "salidas": [], "entradas": []}
    defecto = {}
    for o in objetos:
        for m in o.get("metadata") or []:
            if m.get("key") in ("default.audio.sink", "default.audio.source") and isinstance(m.get("value"), dict):
                defecto[m["key"]] = m["value"].get("name")
    r = {"disponible": True, "salidas": [], "entradas": []}
    for o in objetos:
        p = (o.get("info") or {}).get("props") or {}
        clase = p.get("media.class")
        if clase not in ("Audio/Sink", "Audio/Source") or p.get("node.name") == "auto_null":
            continue
        m = re.search(r"([\d.]+)( \[MUTED\])?", _wp("wpctl", "get-volume", str(o["id"]), revisar=False))
        r["salidas" if clase == "Audio/Sink" else "entradas"].append({
            "id": o["id"], "nombre": p.get("node.description") or p.get("node.name"),
            "volumen": round(float(m[1]) * 100) if m else 0, "silencio": bool(m and m[2]),
            "elegido": defecto.get("default.audio.sink" if clase == "Audio/Sink" else "default.audio.source")
            == p.get("node.name")})
    return r


def _existente(datos):
    e = estado()
    nodo = next((n for n in e["salidas"] + e["entradas"] if n["id"] == datos.get("id")), None)
    if not nodo:
        raise Fallo("Ese dispositivo de audio ya no está conectado.")
    return str(nodo["id"])


def volumen(datos):
    v = datos.get("volumen")
    if not isinstance(v, int) or isinstance(v, bool) or not 0 <= v <= 100:
        raise Fallo("Volumen no válido.")
    _wp("wpctl", "set-volume", _existente(datos), f"{v / 100:.2f}")
    return estado()


def silencio(datos):
    _wp("wpctl", "set-mute", _existente(datos), "1" if datos.get("silencio") is True else "0")
    return estado()


def elegir(datos):
    _wp("wpctl", "set-default", _existente(datos))
    return estado()


def probar(datos):
    """Tono suave de un segundo por la salida indicada."""
    _wp("sh", "-c", 'exec gst-launch-1.0 -q audiotestsrc num-buffers=47 freq=660 volume=0.25 ! '
        'audio/x-raw,rate=48000,channels=2 ! pipewiresink target-object="$1"', "sh", _existente(datos), revisar=False)
    return {}
