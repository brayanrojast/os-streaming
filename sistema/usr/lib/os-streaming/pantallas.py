"""Pantallas conectadas, a través de Cage (wlr-randr)."""
import json, re
import comun
from comun import Fallo, ejecutar, guardar_estado, leer_estado


def _randr(*orden):
    return ejecutar("runuser", "-u", "pantalla", "--", "env", f"XDG_RUNTIME_DIR=/run/user/{comun.UID_PANTALLA}",
                    "WAYLAND_DISPLAY=wayland-0", "wlr-randr", *orden, tiempo=8)


def estado(_=None):
    try:
        datos = json.loads(_randr("--json"))
    except (Fallo, ValueError):
        return {"pantallas": []}
    salida = []
    for s in datos:
        vistos, modos = set(), []
        for m in sorted(s.get("modes", []), key=lambda m: (-m["width"] * m["height"], -m["refresh"])):
            clave = (m["width"], m["height"], round(m["refresh"]))
            if clave not in vistos and m["width"] >= 1024:
                vistos.add(clave)
                modos.append({"modo": f"{m['width']}x{m['height']}@{m['refresh']:.3f}", "ancho": m["width"],
                              "alto": m["height"], "hz": round(m["refresh"]), "actual": bool(m.get("current"))})
        salida.append({"nombre": s["name"], "marca": " ".join(x for x in (s.get("make"), s.get("model")) if x and x != "Unknown")
                       or s["name"], "activa": s.get("enabled", True), "escala": s.get("scale", 1), "modos": modos[:24]})
    return {"pantallas": salida}


def cambiar(datos):
    nombre, modo, escala = datos.get("nombre"), datos.get("modo"), datos.get("escala")
    p = next((x for x in estado()["pantallas"] if x["nombre"] == nombre), None)
    if not p:
        raise Fallo("Esa pantalla ya no está conectada.")
    orden = ["--output", nombre]
    if modo is not None:
        if modo not in [m["modo"] for m in p["modos"]]:
            raise Fallo("La pantalla no admite esa resolución.")
        orden += ["--mode", modo + "Hz"]
    if escala is not None:
        if escala not in (1, 1.25, 1.5, 2):
            raise Fallo("Tamaño no válido.")
        orden += ["--scale", str(escala)]
    if len(orden) == 2:
        raise Fallo("Nada que cambiar.")
    _randr(*orden)
    s = leer_estado()["salidas"]
    s[nombre] = {**s.get(nombre, {}), **{k: v for k, v in (("modo", modo), ("escala", escala)) if v is not None}}
    guardar_estado(salidas=s)
    return estado()


def reaplicar():
    """Tras reiniciar la pantalla, vuelve a poner lo que el usuario eligió."""
    guardadas = leer_estado()["salidas"]
    for p in estado()["pantallas"] if guardadas else []:
        g = guardadas.get(p["nombre"])
        if not g:
            continue
        orden = ["--output", p["nombre"]]
        if g.get("modo") in [m["modo"] for m in p["modos"]]:
            orden += ["--mode", g["modo"] + "Hz"]
        if g.get("escala") in (1, 1.25, 1.5, 2):
            orden += ["--scale", str(g["escala"])]
        if len(orden) > 2:
            _randr(*orden)
