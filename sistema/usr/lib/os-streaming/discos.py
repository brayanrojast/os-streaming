"""Discos: listar sin tocar, elegir dónde grabar y crear espacio persistente en la USB."""
import json, os, pathlib, re, shutil, time
import comun
from comun import Fallo, ejecutar, exigir_libre, guardar_estado, leer_estado

LINUX = "0FC63DAF-8483-4772-8E79-3D69D8477DE4"
MONTABLES = {"ext4", "ext3", "xfs", "btrfs", "exfat", "vfat", "ntfs"}
PROPIAS = {"OS-VIVO", "OS-PERSIST", "OS-USB-SIS", "OS-SISTEMA", "OS-DATOS", "OS-EFI"}
DESTINO = pathlib.Path("/run/os-streaming/grabacion")
GIB = 1024 ** 3


def _lsblk():
    return json.loads(ejecutar("lsblk", "-J", "-b", "-o",
                               "NAME,PATH,TYPE,SIZE,MODEL,VENDOR,SERIAL,TRAN,RM,RO,HOTPLUG,FSTYPE,LABEL,UUID,"
                               "PARTTYPENAME,MOUNTPOINTS"))["blockdevices"]


def dispositivo_de(punto):
    """Disco físico que hay detrás de un punto de montaje, atravesando el loop del medio de arranque."""
    try:
        origen = ejecutar("findmnt", "-n", "-o", "SOURCE", "--mountpoint", punto).strip().splitlines()[0]
        origen = origen.split("[")[0]
        if origen.startswith("/dev/loop"):
            origen = pathlib.Path(f"/sys/block/{origen[5:]}/loop/backing_file").read_text().strip()
        padre = ejecutar("lsblk", "-n", "-o", "PKNAME", origen).strip().splitlines()
        return f"/dev/{padre[0]}" if padre and padre[0] else origen
    except (Fallo, OSError, IndexError):
        return None


def disco_arranque():
    return dispositivo_de("/run/live/medium")


def _sistema_en(part):
    """Nombre del sistema instalado, leído con debugfs en modo solo lectura: no monta la partición."""
    if part["fstype"] not in ("ext4", "ext3"):
        return None
    for ruta in ("/usr/lib/os-release", "/etc/os-release"):
        try:
            texto = ejecutar("debugfs", "-c", "-R", f"cat {ruta}", part["path"], tiempo=8, revisar=False)
        except Fallo:
            return None
        m = re.search(r'^PRETTY_NAME="?([^"\n]+)', texto, re.M)
        if m:
            return m[1][:60]
    return None


def _describir(p):
    fs, tipo = p.get("fstype") or "", (p.get("parttypename") or "")
    if fs == "crypto_LUKS":
        return "Partición cifrada (Linux)"
    if fs == "BitLocker":
        return "Windows cifrado (BitLocker)"
    if "EFI" in tipo:
        return "Arranque del equipo (EFI)"
    if fs == "ntfs":
        return "Windows / datos NTFS"
    if fs == "swap":
        return "Memoria de intercambio de Linux"
    if fs in ("LVM2_member", "linux_raid_member"):
        return "Volumen de Linux (LVM/RAID)"
    if fs in ("vfat", "exfat"):
        return "Datos (memoria o cámara)"
    if fs:
        return f"Datos de Linux ({fs})"
    return "Sin formato reconocible"


def listar(datos=None):
    arranque, estado = disco_arranque(), leer_estado()
    salida = []
    for d in _lsblk():
        if d["type"] != "disk" or not d["size"] or d["name"].startswith(("zram", "ram", "fd")):
            continue
        partes, montado = [], False
        for p in d.get("children") or ([d] if d.get("fstype") else []):
            puntos = [m for m in (p.get("mountpoints") or []) if m]
            montado = montado or bool(puntos)
            partes.append({"id": p.get("uuid"), "nombre": p["name"], "path": p["path"], "tamano": p["size"],
                           "fs": p.get("fstype"), "etiqueta": p.get("label"), "contenido": _describir(p),
                           "sistema": _sistema_en(p), "montado": bool(puntos),
                           "sirve": bool(p.get("uuid")) and p.get("fstype") in MONTABLES and not p.get("ro")
                           and p.get("label") not in PROPIAS and "EFI" not in (p.get("parttypename") or "")})
        externo = d.get("tran") == "usb" or bool(d.get("rm")) or bool(d.get("hotplug"))
        salida.append({"path": d["path"], "nombre": d["name"], "tamano": d["size"], "solo_lectura": bool(d["ro"]),
                       "marca": " ".join(x.strip() for x in (d.get("vendor") or "", d.get("model") or "") if x.strip())
                       or "Disco sin nombre", "serie": (d.get("serial") or "").strip(),
                       "externo": externo, "arranque": d["path"] == arranque, "montado": montado, "partes": partes})
    return {"discos": salida, "video": estado["video"], "persistencia": persistencia(), **espacio()}


def persistencia():
    """'usb', 'disco' o None según de dónde salen los datos guardados."""
    try:
        origen = ejecutar("findmnt", "-n", "-o", "SOURCE", "--mountpoint", "/var/lib/os-streaming").strip().split("[")[0]
        etiqueta = ejecutar("lsblk", "-n", "-d", "-o", "LABEL", origen).strip()
        return {"OS-PERSIST": "usb", "OS-DATOS": "disco"}.get(etiqueta)
    except Fallo:
        return None


def espacio():
    try:
        u = shutil.disk_usage(comun.VIDEOS)
        return {"video_total": u.total, "video_libre": u.free}
    except OSError:
        return {"video_total": 0, "video_libre": 0}


def _montado(punto):
    return any(l.split()[1] == str(punto) for l in open("/proc/self/mounts"))


def _soltar_video():
    while _montado(comun.VIDEOS) and not _base_persistente():
        ejecutar("umount", comun.VIDEOS)
    if _montado(DESTINO):
        ejecutar("umount", DESTINO)


def _base_persistente():
    """¿Lo que se ve ahora en /srv/videos es la carpeta persistente (y no un disco puesto encima)?"""
    origen = ejecutar("findmnt", "-n", "-o", "SOURCE", "--mountpoint", comun.VIDEOS, revisar=False).strip().splitlines()
    if not origen:
        return False
    etiqueta = ejecutar("lsblk", "-n", "-d", "-o", "LABEL", origen[-1].split("[")[0], revisar=False).strip()
    return etiqueta in ("OS-PERSIST", "OS-DATOS")


def montar_memoria():
    """Sin disco: tope fijo para que una grabación llena no deje sin RAM a la transmisión."""
    if not _montado(comun.VIDEOS):
        ejecutar("mount", "-t", "tmpfs", "-o", f"size=15%,mode=0755,uid={comun.UID_CONSOLA},gid={comun.UID_CONSOLA},"
                 "nosuid,nodev,noexec", "tmpfs", comun.VIDEOS)


def montar_disco(uuid):
    nodo = f"/dev/disk/by-uuid/{uuid}"
    if not os.path.exists(nodo):
        raise Fallo("Ese disco ya no está conectado.")
    fs = ejecutar("lsblk", "-n", "-d", "-o", "FSTYPE", nodo).strip()
    if fs not in MONTABLES:
        raise Fallo("Ese formato de disco no sirve para grabar.")
    opciones = "rw,nosuid,nodev,noexec,noatime"
    if fs in ("exfat", "vfat", "ntfs"):
        opciones += f",uid={comun.UID_CONSOLA},gid={comun.UID_CONSOLA},umask=022"
    DESTINO.mkdir(parents=True, exist_ok=True)
    try:
        ejecutar("mount", "-t", "ntfs3" if fs == "ntfs" else fs, "-o", opciones, nodo, DESTINO)
    except Fallo:
        raise Fallo("No se pudo abrir el disco para grabar. Si viene de Windows, apágalo allí por completo "
                    "(sin inicio rápido) y vuelve a probar.")
    try:
        carpeta = DESTINO / "OS-Grabaciones"
        carpeta.mkdir(exist_ok=True)
        if fs in ("ext4", "ext3", "xfs", "btrfs"):
            if carpeta.is_symlink():
                raise Fallo("La carpeta OS-Grabaciones del disco es un enlace; bórrala y vuelve a probar.")
            os.chown(carpeta, comun.UID_CONSOLA, comun.UID_CONSOLA)
        ejecutar("mount", "--bind", carpeta, comun.VIDEOS)
    except (Fallo, OSError) as e:
        ejecutar("umount", DESTINO, revisar=False)
        raise e if isinstance(e, Fallo) else Fallo("El disco no permite escribir.")


def elegir_video(datos):
    """El usuario pide grabar en un sitio. Un disco interno exige además su confirmación explícita."""
    tipo = datos.get("tipo")
    if comun.actividad()["ocupada"]:
        raise Fallo("Hay una transmisión o grabación en curso. Termínala antes de cambiar de disco.")
    if tipo == "disco":
        uuid = datos.get("id")
        if not isinstance(uuid, str) or not re.fullmatch(r"[0-9A-Za-z-]{4,40}", uuid):
            raise Fallo("Disco no válido.")
        info = listar()
        disco, parte = next(((d, p) for d in info["discos"] for p in d["partes"] if p["id"] == uuid), (None, None))
        if not parte or not parte["sirve"]:
            raise Fallo("Ese disco no sirve para grabar.")
        if not disco["externo"] and datos.get("acepto_interno") is not True:
            raise Fallo("Es un disco interno del equipo: confirma que quieres guardar ahí las grabaciones.")
        ejecutar("systemctl", "stop", "os-consola.service", tiempo=40)
        try:
            _soltar_video()
            montar_disco(uuid)
        except Fallo:
            montar_memoria()
            guardar_estado(video={"tipo": "persistente" if persistencia() else "memoria"})
            raise
        finally:
            ejecutar("systemctl", "--no-block", "start", "os-consola.service")
        video = {"tipo": "disco", "id": uuid, "nombre": parte["etiqueta"] or disco["marca"]}
    elif tipo in ("persistente", "memoria"):
        if tipo == "persistente" and not persistencia():
            raise Fallo("Todavía no hay espacio guardado en esta USB.")
        ejecutar("systemctl", "stop", "os-consola.service", tiempo=40)
        try:
            _soltar_video()
            montar_memoria()
        finally:
            ejecutar("systemctl", "--no-block", "start", "os-consola.service")
        video = {"tipo": "persistente" if persistencia() else "memoria"}
    else:
        raise Fallo("Opción no válida.")
    guardar_estado(video=video)
    return {"video": video, **espacio()}


def al_arrancar():
    video = leer_estado()["video"]
    if video.get("tipo") == "disco":
        for _ in range(16):
            if os.path.exists(f"/dev/disk/by-uuid/{video.get('id')}"):
                break
            time.sleep(0.5)
        try:
            montar_disco(video["id"])
            return
        except Fallo as e:
            print("Disco de grabación no disponible:", e, flush=True)
    montar_memoria()


CONF_PERSISTENCIA = ("/var/lib/os-streaming bind,source=estado\n"
                     "/etc/NetworkManager/system-connections bind,source=redes\n"
                     "/srv/videos bind,source=videos\n")


def formatear(nodo, etiqueta):
    # Opciones clásicas de ext4 para que GRUB pueda leer y escribir su archivo de entorno
    ejecutar("mkfs.ext4", "-q", "-F", "-m", "0", "-L", etiqueta, "-O", "^metadata_csum_seed,^orphan_file,^64bit",
             nodo, tiempo=600)


def preparar_datos(nodo):
    """Deja la partición de datos lista y copia los ajustes de esta sesión para no repetir el asistente."""
    punto = pathlib.Path("/run/os-streaming/nuevo-datos")
    punto.mkdir(parents=True, exist_ok=True)
    ejecutar("mount", "-t", "ext4", "-o", "nosuid,nodev", nodo, punto)
    try:
        ejecutar("cp", "-a", "/var/lib/os-streaming", punto / "estado")
        ejecutar("cp", "-a", "/etc/NetworkManager/system-connections", punto / "redes")
        (punto / "videos").mkdir(exist_ok=True)
        os.chown(punto / "videos", comun.UID_CONSOLA, comun.UID_CONSOLA)
        ruta = punto / "estado" / "sistema.json"
        datos = leer_estado()
        if datos["video"].get("tipo") == "memoria":
            datos["video"] = {"tipo": "persistente"}
        comun.escribir(ruta, json.dumps(datos, ensure_ascii=False, indent=1), 0o644)
        comun.escribir(punto / "persistence.conf", CONF_PERSISTENCIA, 0o644)
        ejecutar("sync", "-f", punto, tiempo=300)
    finally:
        ejecutar("umount", punto, tiempo=300)


def crear_persistencia(datos):
    """Usa el espacio libre que queda en la USB de arranque. No toca ningún otro disco."""
    if datos.get("confirmacion") != "GUARDAR":
        raise Fallo("Escribe GUARDAR para confirmar.")
    if persistencia():
        raise Fallo("Esta USB ya guarda los cambios.")
    exigir_libre("Crear el espacio en la USB")
    disco = disco_arranque()
    info = next((d for d in listar()["discos"] if d["path"] == disco), None)
    if not info or info["solo_lectura"]:
        raise Fallo("El sistema no arrancó desde una USB en la que se pueda escribir.")
    if any(p["etiqueta"] == "OS-SISTEMA" for p in info["partes"]):
        raise Fallo("El sistema está instalado en disco: ya guarda los cambios.")
    tabla = [l for l in ejecutar("sfdisk", "-d", disco).splitlines() if not l.startswith("last-lba")]
    if any('name="OS-PERSIST"' in l for l in tabla):
        raise Fallo("La USB ya tiene el espacio creado. Reinicia para empezar a usarlo.")
    if "label: gpt" not in tabla:
        raise Fallo("La USB no fue grabada con la imagen completa del sistema.")
    partes = [l for l in tabla if l.startswith("/dev/")]
    fin = max(int(re.search(r"start=\s*(\d+)", l)[1]) + int(re.search(r"size=\s*(\d+)", l)[1]) for l in partes) * 512
    libre = info["tamano"] - fin
    if libre < 2 * GIB:
        raise Fallo("La USB no tiene al menos 2 GB libres después del sistema.")
    # Con sitio suficiente se reservan también las ranuras de actualización
    con_ranuras = libre >= 9 * GIB
    if con_ranuras:
        tabla.append(f'size={5 * GIB // 512}, type={LINUX}, name="OS-USB-SIS"')
    tabla.append(f'type={LINUX}, name="OS-PERSIST"')
    ejecutar("sfdisk", "--no-reread", "--no-tell-kernel", disco, entrada="\n".join(tabla) + "\n")
    ejecutar("partx", "--update", disco, revisar=False)
    ejecutar("udevadm", "settle", tiempo=20, revisar=False)
    sep = "p" if disco[-1].isdigit() else ""
    primero = len(partes) + 1
    if con_ranuras:
        import actualizador
        sis = f"{disco}{sep}{primero}"
        formatear(sis, "OS-USB-SIS")
        actualizador.preparar_ranuras(sis, "iso")
        primero += 1
    nodo = f"{disco}{sep}{primero}"
    formatear(nodo, "OS-PERSIST")
    preparar_datos(nodo)
    return {"reiniciar": True}
