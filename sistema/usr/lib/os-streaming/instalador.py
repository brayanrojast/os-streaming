"""Instalar en un disco: nada se escribe hasta tener las dos confirmaciones exactas."""
import os, pathlib, re, secrets, shutil, time
import actualizador, comun, discos
from comun import Fallo, ejecutar, exigir_libre

COMPARTIDO = pathlib.Path("/usr/share/os-streaming")
GIB = 1024 ** 3
MINIMO = 16 * GIB
_pendiente = {}


def _frase(d):
    """Segunda confirmación: el nombre del disco tal como se ve en pantalla, para obligar a mirarlo."""
    return re.sub(r"\s+", " ", d["marca"] if d["marca"] != "Disco sin nombre" else d["nombre"]).strip().upper()


def _apto(d):
    if d["arranque"]:
        return "Es la USB desde la que estás trabajando."
    if d["solo_lectura"]:
        return "Está protegido contra escritura."
    if d["montado"]:
        return "Está en uso (por ejemplo, para grabar)."
    if d["tamano"] < MINIMO:
        return "Necesita al menos 16 GB."
    return None


def candidatos(_=None):
    return {"discos": [{**d, "impedimento": _apto(d)} for d in discos.listar()["discos"]]}


def preparar(datos):
    """Primer paso: solo lee. Devuelve lo que habrá que escribir y un permiso de un solo uso."""
    exigir_libre("Instalar en disco")
    d = next((x for x in candidatos()["discos"] if x["path"] == datos.get("path")), None)
    if not d or d["impedimento"]:
        raise Fallo(d["impedimento"] if d else "Ese disco ya no está conectado.")
    _pendiente.clear()
    _pendiente.update(permiso=secrets.token_hex(16), disco=d["path"], serie=d["serie"], tamano=d["tamano"],
                      frase=_frase(d), vence=time.monotonic() + 600)
    return {"disco": d, "permiso": _pendiente["permiso"], "frase1": "BORRAR", "frase2": _pendiente["frase"]}


def cancelar(_=None):
    _pendiente.clear()
    return {}


def comprobar(datos):
    p = dict(_pendiente)
    if not p or not secrets.compare_digest(str(datos.get("permiso", "")), p["permiso"]) or time.monotonic() > p["vence"]:
        raise Fallo("La confirmación venció. Empieza de nuevo.")
    if datos.get("confirmacion1") != "BORRAR":
        raise Fallo("La primera confirmación no coincide: escribe BORRAR en mayúsculas.")
    if re.sub(r"\s+", " ", str(datos.get("confirmacion2", ""))).strip().upper() != p["frase"]:
        raise Fallo("El nombre del disco no coincide. No se borró nada.")
    exigir_libre("Instalar en disco")
    d = next((x for x in candidatos()["discos"] if x["path"] == p["disco"]), None)
    if not d or d["serie"] != p["serie"] or d["tamano"] != p["tamano"] or d["impedimento"]:
        raise Fallo("El disco cambió desde que lo elegiste. No se borró nada.")
    _pendiente.clear()
    return d


def instalar(d, avance):
    disco = d["path"]
    sep = "p" if disco[-1].isdigit() else ""
    parte = lambda n: f"{disco}{sep}{n}"
    vivo = comun.MEDIO / "live"
    if not vivo.is_dir():  # se está trabajando desde una ranura de la USB
        vivo = comun.MEDIO / "ranuras" / actualizador.ranura_actual()
    origen = {}
    for a in actualizador.ARCHIVOS:
        origen[a] = vivo / a
        if not origen[a].is_file():
            raise Fallo("No se encuentra el sistema en la USB de arranque.")
    total = sum(x.stat().st_size for x in origen.values())
    avance(0, total)
    ejecutar("wipefs", "-a", "-q", disco)
    ejecutar("sgdisk", "--zap-all", disco, revisar=False)
    ejecutar("sgdisk", "-n", "1:0:+1M", "-t", "1:ef02", "-n", "2:0:+256M", "-t", "2:ef00",
             "-n", "3:0:+6G", "-t", "3:8300", "-c", "3:OS-SISTEMA", "-n", "4:0:0", "-t", "4:8300", "-c", "4:OS-DATOS", disco)
    ejecutar("partx", "--update", disco, revisar=False)
    ejecutar("udevadm", "settle", tiempo=20, revisar=False)
    for _ in range(40):
        if os.path.exists(parte(4)):
            break
        time.sleep(0.25)
    ejecutar("mkfs.vfat", "-F", "32", "-n", "OS-EFI", parte(2))
    discos.formatear(parte(3), "OS-SISTEMA")
    discos.formatear(parte(4), "OS-DATOS")
    actualizador.preparar_ranuras(parte(3), "a")
    raiz = pathlib.Path("/run/os-streaming/instalar")
    raiz.mkdir(parents=True, exist_ok=True)
    ejecutar("mount", "-t", "ext4", parte(3), raiz)
    try:
        base = 0
        for a, o in origen.items():
            destino = raiz / "ranuras" / "a" / a
            h = actualizador._copiar(o, destino, avance, base, total, libre=False)
            if actualizador._copiar(destino, None, lambda *_: None, 0, 1, libre=False) != h:
                raise Fallo("El disco no guardó bien los datos: puede estar dañado.")
            base += o.stat().st_size
        comun.escribir(raiz / "ranuras" / "a" / "version", comun.version() + "\n", 0o644)
        grub = raiz / "arranque" / "grub"
        ejecutar("grub-install", "--target=i386-pc", f"--boot-directory={raiz}/arranque", "--no-floppy", disco,
                 tiempo=180)
        comun.escribir(grub / "grub.cfg", (COMPARTIDO / "grub-disco.cfg").read_text(), 0o644)
        (grub / "fonts").mkdir(exist_ok=True); shutil.copy("/usr/share/grub/unicode.pf2", grub / "fonts" / "unicode.pf2")
        shutil.copy(COMPARTIDO / "arranque.png", grub / "arranque.png")
        esp = raiz / "esp"
        esp.mkdir()
        ejecutar("mount", "-t", "vfat", parte(2), esp)
        try:
            # Ruta genérica: no hace falta escribir en la memoria del firmware
            (esp / "EFI" / "BOOT").mkdir(parents=True)
            (esp / "EFI" / "debian").mkdir()
            shutil.copy("/usr/lib/shim/shimx64.efi.signed", esp / "EFI/BOOT/BOOTX64.EFI")
            shutil.copy("/usr/lib/grub/x86_64-efi-signed/grubx64.efi.signed", esp / "EFI/BOOT/grubx64.efi")
            if os.path.exists("/usr/lib/shim/mmx64.efi.signed"):
                shutil.copy("/usr/lib/shim/mmx64.efi.signed", esp / "EFI/BOOT/mmx64.efi")
            (esp / "EFI/debian/grub.cfg").write_text(
                "search --no-floppy --label OS-SISTEMA --set=root\nset prefix=($root)/arranque/grub\n"
                "configfile $prefix/grub.cfg\n")
            ejecutar("sync", "-f", esp)
        finally:
            ejecutar("umount", esp, tiempo=120)
        esp.rmdir()
        ejecutar("sync", "-f", raiz, tiempo=600)
    finally:
        ejecutar("umount", raiz, tiempo=600)
    discos.preparar_datos(parte(4))
    avance(total, total)
    return {"instalado": True, "reiniciar": True}
