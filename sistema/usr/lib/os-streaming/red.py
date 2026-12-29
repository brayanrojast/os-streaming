"""Wi-Fi y Ethernet con NetworkManager. Las claves nunca pasan por la línea de órdenes ni por registros."""
import json, os, pathlib, re, uuid as _uuid
from comun import Fallo, ejecutar, escribir

CONEXIONES = pathlib.Path("/etc/NetworkManager/system-connections")


def _campos(linea):
    return [c.replace("\\:", ":").replace("\\\\", "\\") for c in re.split(r"(?<!\\):", linea)]


def banda(mhz):
    return "2,4 GHz" if mhz < 3000 else "5 GHz" if mhz < 5925 else "6 GHz"


def _redes(rescan="no"):
    # SSID en hexadecimal: puede contener cualquier byte
    texto = ejecutar("nmcli", "-t", "-f", "IN-USE,SSID-HEX,FREQ,SIGNAL,SECURITY", "device", "wifi", "list",
                     "--rescan", rescan, tiempo=25, revisar=False)
    grupos = {}
    for linea in texto.splitlines():
        c = _campos(linea)
        if len(c) < 5 or not c[1]:
            continue
        try:
            nombre = bytes.fromhex(c[1]).decode("utf-8", "replace")
            mhz, senal = int(c[2].split()[0]), int(c[3])
        except ValueError:
            continue
        g = grupos.setdefault(c[1], {"ssid": nombre, "hex": c[1], "senal": 0, "bandas": [], "seguridad": c[4],
                                     "en_uso": False, "banda": None})
        if banda(mhz) not in g["bandas"]:
            g["bandas"].append(banda(mhz))
        if c[0].strip() == "*":
            g.update(en_uso=True, banda=banda(mhz), senal_uso=senal)
        g["senal"] = max(g["senal"], senal)
    return sorted(grupos.values(), key=lambda g: (not g["en_uso"], -g["senal"]))


def _guardadas():
    r = []
    for linea in ejecutar("nmcli", "-t", "-f", "UUID,TYPE,NAME", "connection", "show", revisar=False).splitlines():
        c = _campos(linea)
        if len(c) >= 3 and c[1] == "802-11-wireless":
            r.append({"uuid": c[0], "ssid": c[2]})
    return r


def estado(_=None):
    ips = {}
    for i in json.loads(ejecutar("ip", "-j", "addr") or "[]"):
        ips[i["ifname"]] = [a["local"] for a in i.get("addr_info", []) if a["family"] == "inet" and a["scope"] == "global"]
    equipos = []
    for linea in ejecutar("nmcli", "-t", "-f", "DEVICE,TYPE,STATE,CON-UUID", "device", revisar=False).splitlines():
        c = _campos(linea)
        if len(c) < 4 or c[1] not in ("ethernet", "wifi"):
            continue
        metodo = "auto"
        if c[1] == "ethernet" and c[3]:
            metodo = ejecutar("nmcli", "-g", "ipv4.method", "connection", "show", c[3], revisar=False).strip() or "auto"
        equipos.append({"nombre": c[0], "tipo": c[1], "conectado": c[2] == "connected", "estado": c[2],
                        "ip": (ips.get(c[0]) or [None])[0], "conexion": c[3], "metodo": metodo})
    equipos.sort(key=lambda e: (not (e["conectado"] and e["ip"]), e["tipo"] != "ethernet"))
    redes = _redes() if any(e["tipo"] == "wifi" for e in equipos) else []
    return {"equipos": equipos, "wifi": next((r for r in redes if r["en_uso"]), None), "redes": redes,
            "ip": next((e["ip"] for e in equipos if e["ip"]), None),
            "hay_wifi": any(e["tipo"] == "wifi" for e in equipos)}


def buscar(_=None):
    return {"redes": _redes("yes"), "guardadas": _guardadas()}


def _escapar(v):
    """Valor de un archivo keyfile de GLib."""
    v = v.replace("\\", "\\\\")
    return re.sub(r"^ ", r"\\s", v)


def perfil_wifi(uuid, ssid: bytes, nombre, clave, seguridad, oculta):
    lineas = ["[connection]", f"id={_escapar(nombre)}", f"uuid={uuid}", "type=wifi", "",
              "[wifi]", "mode=infrastructure", "ssid=" + "".join(f"{b};" for b in ssid)]
    if oculta:
        lineas.append("hidden=true")
    if clave:
        solo_sae = "WPA3" in seguridad and "WPA2" not in seguridad and "WPA1" not in seguridad
        lineas += ["", "[wifi-security]", f"key-mgmt={'sae' if solo_sae else 'wpa-psk'}", f"psk={_escapar(clave)}"]
    return "\n".join(lineas + ["", "[ipv4]", "method=auto", "", "[ipv6]", "method=auto", ""])


def conectar(datos):
    try:
        ssid = bytes.fromhex(datos["hex"]) if datos.get("hex") else str(datos.get("ssid", "")).encode()
    except ValueError:
        raise Fallo("Red no válida.")
    clave, oculta = str(datos.get("clave") or ""), not datos.get("hex")
    if not 1 <= len(ssid) <= 32 or b"\x00" in ssid:
        raise Fallo("El nombre de la red no es válido.")
    if clave and not (re.fullmatch(r"[\x20-\x7e]{8,63}", clave) or re.fullmatch(r"[0-9a-fA-F]{64}", clave)):
        raise Fallo("La clave del Wi-Fi debe tener entre 8 y 63 caracteres.")
    red = next((r for r in _redes() if bytes.fromhex(r["hex"]) == ssid), None)
    seguridad = red["seguridad"] if red else ("WPA2" if clave else "")
    if "802.1X" in seguridad:
        raise Fallo("Las redes de empresa (con usuario y contraseña) aún no son compatibles.")
    if seguridad and not clave:
        raise Fallo("Esta red necesita clave.")
    nombre = re.sub(r"[\x00-\x1f\x7f]", "?", ssid.decode("utf-8", "replace"))
    viejas = [g["uuid"] for g in _guardadas() if g["ssid"] == nombre]
    uid = str(_uuid.uuid4())
    ruta = CONEXIONES / f"{uid}.nmconnection"
    escribir(ruta, perfil_wifi(uid, ssid, nombre, clave, seguridad, oculta), 0o600)
    try:
        ejecutar("nmcli", "connection", "load", ruta)
        ejecutar("nmcli", "--wait", "35", "connection", "up", "uuid", uid, tiempo=45)
    except Fallo as e:
        ejecutar("nmcli", "connection", "delete", "uuid", uid, revisar=False)
        ruta.unlink(missing_ok=True)
        t = str(e).lower()
        if "secret" in t or "802-11-wireless-security" in t:
            raise Fallo("La clave no es correcta.")
        if "ip" in t and "config" in t:
            raise Fallo("La red aceptó la clave pero no entregó una dirección. Reinicia el router y prueba otra vez.")
        raise Fallo("No se pudo conectar. Revisa la clave y que el equipo esté cerca del router.")
    for v in viejas:
        ejecutar("nmcli", "connection", "delete", "uuid", v, revisar=False)
    return estado()


def olvidar(datos):
    uid = str(datos.get("uuid", ""))
    if uid not in [g["uuid"] for g in _guardadas()]:
        raise Fallo("Esa red no está guardada.")
    ejecutar("nmcli", "connection", "delete", "uuid", uid)
    return {"guardadas": _guardadas()}


def ethernet(datos):
    import ipaddress
    equipo = next((e for e in estado()["equipos"] if e["tipo"] == "ethernet" and e["nombre"] == datos.get("equipo")), None)
    if not equipo or not equipo["conexion"]:
        raise Fallo("El cable de red no está conectado.")
    if datos.get("metodo") == "manual":
        try:
            i = ipaddress.IPv4Interface(str(datos.get("ip", "")))
            p = ipaddress.IPv4Address(str(datos.get("puerta", "")))
            if i.network.prefixlen in (0, 32) or p not in i.network:
                raise ValueError
        except ValueError:
            raise Fallo("Escribe la dirección como 192.168.1.50/24 y la puerta de enlace de esa misma red.")
        cambios = ["ipv4.method", "manual", "ipv4.addresses", str(i), "ipv4.gateway", str(p), "ipv4.dns", str(p)]
    elif datos.get("metodo") == "auto":
        cambios = ["ipv4.method", "auto", "ipv4.addresses", "", "ipv4.gateway", "", "ipv4.dns", ""]
    else:
        raise Fallo("Opción no válida.")
    ejecutar("nmcli", "connection", "modify", "uuid", equipo["conexion"], *cambios)
    ejecutar("nmcli", "--wait", "25", "connection", "up", "uuid", equipo["conexion"], tiempo=35)
    return estado()


def camaras():
    """Paquetes recibidos por puerto SRT, contados por el firewall: funciona aunque la consola no informe."""
    try:
        d = json.loads(ejecutar("nft", "-j", "list", "counters", "table", "inet", "os"))
        c = {x["counter"]["name"]: x["counter"]["packets"] for x in d["nftables"] if "counter" in x}
        return [c.get(f"cam{i}", 0) for i in range(1, 5)]
    except (Fallo, ValueError, KeyError):
        return [0, 0, 0, 0]
