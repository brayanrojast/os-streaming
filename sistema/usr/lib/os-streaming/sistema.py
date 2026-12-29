"""Región, teclado, hora, energía y diagnóstico."""
import json, os, pathlib, re, time
import comun
from comun import CORRE, Fallo, actividad, ejecutar, escribir, guardar_estado, leer_estado

REGIONES = {"es_CO": "Español (Colombia)", "es_MX": "Español (México)", "es_AR": "Español (Argentina)",
            "es_CL": "Español (Chile)", "es_PE": "Español (Perú)", "es_VE": "Español (Venezuela)",
            "es_EC": "Español (Ecuador)", "es_US": "Español (Estados Unidos)", "es_ES": "Español (España)"}
TECLADOS = {"latam": ("Latinoamericano", "latam", ""), "es": ("Español (España)", "es", ""),
            "us": ("Inglés (EE. UU.)", "us", ""), "us-intl": ("Inglés internacional", "us", "intl"),
            "br": ("Portugués (Brasil)", "br", "")}
ZONEINFO = pathlib.Path("/usr/share/zoneinfo")


def zonas():
    try:
        lineas = (ZONEINFO / "zone1970.tab").read_text().splitlines()
    except OSError:
        return ["America/Bogota"]
    # tzdata une zonas iguales (Quito, Caracas…): zone.tab conserva los nombres por país
    try:
        lineas += (ZONEINFO / "zone.tab").read_text().splitlines()
    except OSError:
        pass
    return sorted({l.split("\t")[2] for l in lineas if l and not l.startswith("#")})


def aplicar(estado):
    region = estado["region"] if estado["region"] in REGIONES else "es_CO"
    _, dist, variante = TECLADOS.get(estado["teclado"], TECLADOS["latam"])
    escribir(CORRE / "entorno", f"LANG={region}.UTF-8\nLC_MESSAGES={region}.UTF-8\nTZ=:/etc/localtime\n", 0o644)
    escribir(CORRE / "teclado", f"XKB_DEFAULT_LAYOUT={dist}\nXKB_DEFAULT_VARIANT={variante}\n", 0o644)
    if estado["zona"] in zonas():
        nuevo = pathlib.Path("/etc/.localtime.nuevo")
        nuevo.unlink(missing_ok=True)
        nuevo.symlink_to(ZONEINFO / estado["zona"])
        os.replace(nuevo, "/etc/localtime")
        escribir("/etc/timezone", estado["zona"] + "\n", 0o644)


def opciones(_=None):
    e = leer_estado()
    return {"regiones": REGIONES, "teclados": {k: v[0] for k, v in TECLADOS.items()}, "zonas": zonas(),
            "region": e["region"], "teclado": e["teclado"], "zona": e["zona"], "hora": time.strftime("%H:%M")}


def ajustar(datos):
    e, cambios = leer_estado(), {}
    for clave, validos in (("region", REGIONES), ("teclado", TECLADOS), ("zona", zonas())):
        if clave in datos:
            if datos[clave] not in validos:
                raise Fallo("Opción no válida.")
            if datos[clave] != e[clave]:
                cambios[clave] = datos[clave]
    if "teclado" in cambios and actividad()["ocupada"]:
        raise Fallo("Cambiar el teclado reinicia la pantalla. Hazlo cuando termine la transmisión.")
    if cambios:
        aplicar(guardar_estado(**cambios))
        if "zona" in cambios:
            time.tzset()
    # Cage solo lee el teclado al abrirse; el idioma puede esperar al próximo arranque
    reinicia = "teclado" in cambios
    if reinicia:
        ejecutar("systemd-run", "--on-active=1", "--quiet", "--collect", "systemctl", "restart", "os-pantalla.service")
    return {"reinicia_pantalla": reinicia}


def asistente(datos):
    paso = datos.get("paso")
    if datos.get("terminado") is True:
        guardar_estado(asistente=True, paso=0)
    elif isinstance(paso, int) and 0 <= paso <= 6:
        guardar_estado(asistente=False, paso=paso)
    else:
        raise Fallo("Paso no válido.")
    return {}


def _energia(datos, orden):
    a = actividad()
    if a["ocupada"] is not False and datos.get("aunque_ocupada") is not True:
        raise Fallo("Hay una transmisión o grabación en curso." if a["ocupada"] else
                    "La consola no informa si está transmitiendo o grabando.")
    ejecutar("systemctl", "--no-block", orden)
    return {}


def reiniciar(datos):
    return _energia(datos, "reboot")


def apagar(datos):
    return _energia(datos, "poweroff")


def reiniciar_consola(datos):
    if actividad()["ocupada"] and datos.get("aunque_ocupada") is not True:
        raise Fallo("Hay una transmisión o grabación en curso.")
    ejecutar("systemctl", "--no-block", "restart", "os-consola.service")
    return {}


def reiniciar_pantalla(d=None):
    if (d or {}).get("sin_gpu") is True:
        comun.escribir(pathlib.Path("/run/os-streaming/sin-gpu"), "", 0o644)
    ejecutar("systemctl", "--no-block", "restart", "os-pantalla.service")
    return {}


def ocultar(texto):
    """Quita direcciones de emisión y todo lo que parezca una clave."""
    texto = re.sub(r"\b(rtmps?|rtmpe|srt|rist|https?|rtsps?|whip)://\S+", r"\1://[oculto]", texto, flags=re.I)
    texto = re.sub(r"(?i)\b(clave|contrase\w*|pass\w*|psk|key|token|secret\w*|streamid)(\s*[=:]\s*)\S+", r"\1\2[oculto]", texto)
    return re.sub(r"\b(?=[A-Za-z0-9_-]*\d)(?=[A-Za-z0-9_-]*[A-Za-z])[A-Za-z0-9_-]{16,}\b", "[oculto]", texto)


def diagnostico(_=None):
    """Informe de texto para soporte. No incluye el registro de la consola: podría contener claves."""
    partes = [f"OS {comun.version()} · {time.strftime('%Y-%m-%d %H:%M %Z')}"]
    for titulo, orden in (("Equipo", ("lscpu",)), ("Memoria", ("free", "-m")), ("Gráficos y red", ("lspci", "-k")),
                          ("Aceleración de vídeo", ("runuser", "-u", "consola", "--", "vainfo", "--display", "drm")),
                          ("Servicios", ("systemctl", "--no-pager", "--plain", "list-units", "os-*", "--all")),
                          ("Fallos", ("systemctl", "--no-pager", "--plain", "--failed")),
                          ("Disco", ("df", "-h", "/srv/videos", "/var/lib/os-streaming")),
                          ("Avisos del sistema", ("journalctl", "-b", "-p", "warning", "-n", "150", "--no-pager", "-o",
                                                  "short-monotonic", "_TRANSPORT=kernel", "+", "_SYSTEMD_UNIT=os-admin.service",
                                                  "+", "_SYSTEMD_UNIT=os-panel.service", "+", "_SYSTEMD_UNIT=os-pantalla.service"))):
        partes.append(f"\n== {titulo} ==\n" + ejecutar(*orden, tiempo=12, revisar=False).strip())
    try:
        partes.append("\n== Codificador ==\n" + open("/run/os-codificador/codificador.json").read())
    except OSError:
        pass
    return {"texto": ocultar("\n".join(partes))[:200000]}


def confirmar_salud():
    """Espera a que panel, consola y pantalla lleven 40 s seguidos en pie."""
    import urllib.request
    seguidos, limite = 0, time.monotonic() + 280
    while time.monotonic() < limite:
        bien = actividad()["responde"]
        try:
            with urllib.request.urlopen("http://127.0.0.1:8801/salud", timeout=2) as r:
                bien = bien and r.status == 200 and json.loads(r.read()).get("pantalla") is True
        except (OSError, ValueError):
            bien = False
        seguidos = seguidos + 1 if bien else 0
        if seguidos >= 20:
            return True
        time.sleep(2)
    return False
