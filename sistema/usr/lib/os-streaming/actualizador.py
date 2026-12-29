"""Actualizaciones firmadas con dos ranuras: la versión en uso nunca se sobrescribe."""
import hashlib, json, os, pathlib, re, shutil
import comun, discos
from comun import Fallo, ejecutar, exigir_libre

CLAVE = pathlib.Path(__file__).with_name("actualizacion.pub")
ARCHIVOS = ("vmlinuz", "initrd.img", "filesystem.squashfs")
MIB = 1024 * 1024


def ranura_actual():
    m = re.search(r"live-media-path=/ranuras/([ab])\b", open("/proc/cmdline").read())
    return m[1] if m else "iso"


# --- archivo de entorno de GRUB (1024 bytes exactos) -----------------------------------------
def leer_entorno(ruta):
    d = {}
    for linea in pathlib.Path(ruta).read_text().splitlines():
        if "=" in linea and not linea.startswith("#"):
            k, v = linea.split("=", 1)
            d[k] = v
    return d


def escribir_entorno(ruta, datos):
    texto = "# GRUB Environment Block\n" + "".join(f"{k}={v}\n" for k, v in datos.items())
    if len(texto) > 1024:
        raise Fallo("Entorno de arranque demasiado grande.")
    # Se escribe en el mismo sitio: GRUB modifica los bloques ya existentes del archivo
    fd = os.open(ruta, os.O_RDWR | os.O_CREAT, 0o644)
    with os.fdopen(fd, "r+b") as f:
        f.write(texto.ljust(1024, "#").encode())
        f.flush()
        os.fsync(f.fileno())


# --- partición de ranuras --------------------------------------------------------------------
class Ranuras:
    """Abre en escritura la partición de ranuras de ESTE medio de arranque y la devuelve a solo lectura."""
    def __enter__(self):
        disco = discos.disco_arranque()
        parte = next((p for d in discos._lsblk() if d["path"] == disco for p in d.get("children") or []
                      if p.get("label") in ("OS-USB-SIS", "OS-SISTEMA")), None)
        if not parte:
            raise Fallo("Esta USB no tiene ranuras de actualización. Hace falta una USB de 16 GB o más con el "
                        "espacio guardado creado, o grabar de nuevo la USB con la versión nueva.")
        self.propia = not any(m for m in parte.get("mountpoints") or [])
        if self.propia:
            self.raiz = pathlib.Path("/run/os-streaming/ranuras")
            self.raiz.mkdir(parents=True, exist_ok=True)
            ejecutar("mount", "-t", "ext4", "-o", "nosuid,nodev,noexec", parte["path"], self.raiz)
        else:
            self.raiz = comun.MEDIO
            ejecutar("mount", "-o", "remount,rw", self.raiz)
        self.entorno = self.raiz / "arranque" / "grubenv"
        return self

    def __exit__(self, *_):
        ejecutar("sync", "-f", self.raiz, tiempo=300, revisar=False)
        if self.propia:
            ejecutar("umount", self.raiz, tiempo=300, revisar=False)
        else:
            ejecutar("mount", "-o", "remount,ro", self.raiz, tiempo=300, revisar=False)


def preparar_ranuras(nodo, inicial):
    punto = pathlib.Path("/run/os-streaming/nuevo-sis")
    punto.mkdir(parents=True, exist_ok=True)
    ejecutar("mount", "-t", "ext4", nodo, punto)
    try:
        (punto / "arranque").mkdir(exist_ok=True)
        for r in "ab":
            (punto / "ranuras" / r).mkdir(parents=True, exist_ok=True)
        escribir_entorno(punto / "arranque" / "grubenv", {"ranura": inicial, "anterior": "", "pendiente": "0"})
    finally:
        ejecutar("umount", punto, tiempo=300)


# --- verificación ----------------------------------------------------------------------------
def numero(v):
    if not re.fullmatch(r"\d{1,4}\.\d{1,4}\.\d{1,4}", v or ""):
        raise Fallo("Número de versión no válido.")
    return tuple(map(int, v.split(".")))


def verificar(manifiesto: bytes, firma: bytes):
    tmp = pathlib.Path("/run/os-streaming/firma")
    shutil.rmtree(tmp, ignore_errors=True)
    tmp.mkdir(parents=True, mode=0o700)
    try:
        (tmp / "m").write_bytes(manifiesto)
        (tmp / "f").write_bytes(firma)
        try:
            ejecutar("openssl", "pkeyutl", "-verify", "-pubin", "-inkey", CLAVE, "-rawin", "-in", tmp / "m",
                     "-sigfile", tmp / "f")
        except Fallo:
            raise Fallo("La firma no es válida: este archivo no lo publicó OS o fue modificado. No se instaló nada.")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    d = json.loads(manifiesto)
    numero(d["version"])
    if set(d["archivos"]) != set(ARCHIVOS):
        raise Fallo("El manifiesto de la actualización está incompleto.")
    return d


def _copiar(origen, destino, avance, base, total, libre=True):
    h, hecho, vuelta = hashlib.sha256(), 0, 0
    salida = open(destino, "wb") if destino else None
    try:
        with open(origen, "rb") as e:
            while bloque := e.read(4 * MIB):
                h.update(bloque)
                if salida:
                    salida.write(bloque)
                hecho += len(bloque)
                vuelta += 1
                if vuelta % 16 == 0:
                    avance(base + hecho, total)
                    if libre and comun.actividad()["ocupada"] is not False:
                        raise Fallo("Empezó una transmisión o grabación: la actualización se canceló sin cambiar nada.")
        if salida:
            salida.flush()
            os.fsync(salida.fileno())
    finally:
        if salida:
            salida.close()
    return h.hexdigest()


def externos():
    """Particiones de memorias externas, nunca de discos internos ni de la USB de arranque."""
    for d in discos.listar()["discos"]:
        if d["externo"] and not d["arranque"]:
            for p in d["partes"]:
                if p["sirve"]:
                    yield p


class Montada:
    def __init__(self, parte):
        self.nodo, self.fs = parte["path"], parte["fs"]
        self.raiz = pathlib.Path("/run/os-streaming/origen")

    def __enter__(self):
        self.raiz.mkdir(parents=True, exist_ok=True)
        ejecutar("mount", "-t", "ntfs3" if self.fs == "ntfs" else self.fs, "-o", "ro,nosuid,nodev,noexec",
                 self.nodo, self.raiz)
        return self.raiz

    def __exit__(self, *_):
        ejecutar("umount", self.raiz, revisar=False)


def buscar(_=None):
    halladas = []
    for p in externos():
        try:
            with Montada(p) as raiz:
                for m in sorted(raiz.glob("os-streaming-*.manifiesto.json"))[:10]:
                    firma, iso = m.with_name(m.name.replace(".manifiesto.json", ".firma")), None
                    try:
                        d = verificar(m.read_bytes()[:65536], firma.read_bytes()[:4096])
                        iso = raiz / d["iso"]
                        halladas.append({"id": p["id"], "archivo": m.name, "version": d["version"],
                                         "lista": "/" not in d["iso"] and iso.is_file(),
                                         "nueva": numero(d["version"]) > numero(comun.version())})
                    except (Fallo, OSError, ValueError, KeyError) as e:
                        halladas.append({"id": p["id"], "archivo": m.name, "error": str(e) if isinstance(e, Fallo)
                                         else "Falta el archivo .firma o está dañado."})
        except Fallo:
            continue
    return {"actuales": halladas, **situacion()}


def situacion():
    r = {"version": comun.version(), "ranura": ranura_actual(), "anterior": None, "actualizable": False}
    try:
        disco = discos.disco_arranque()
        r["actualizable"] = any(p.get("label") in ("OS-USB-SIS", "OS-SISTEMA") for d in discos._lsblk()
                                if d["path"] == disco for p in d.get("children") or [])
    except Fallo:
        pass
    r["anterior"] = comun.leer_estado().get("version_anterior")
    return r


def instalar(datos, avance):
    exigir_libre("Actualizar")
    nombre = str(datos.get("archivo", ""))
    if not re.fullmatch(r"os-streaming-[0-9A-Za-z._-]+\.manifiesto\.json", nombre):
        raise Fallo("Archivo no válido.")
    parte = next((p for p in externos() if p["id"] == datos.get("id")), None)
    if not parte:
        raise Fallo("La memoria con la actualización ya no está conectada.")
    iso_montada = pathlib.Path("/run/os-streaming/iso")
    with Montada(parte) as raiz:
        m = raiz / nombre
        d = verificar(m.read_bytes()[:65536], (raiz / nombre.replace(".manifiesto.json", ".firma")).read_bytes()[:4096])
        if numero(d["version"]) <= numero(comun.version()):
            raise Fallo(f"Ya tienes la versión {comun.version()}. Para regresar usa «Volver a la versión anterior».")
        iso = raiz / d["iso"]
        if "/" in d["iso"] or iso.is_symlink() or not iso.is_file():
            raise Fallo("Falta la imagen .iso junto a la firma.")
        tam = iso.stat().st_size
        if _copiar(iso, None, avance, 0, tam * 2) != d["iso_sha256"]:
            raise Fallo("La imagen está dañada o incompleta. Vuelve a copiarla en la memoria.")
        iso_montada.mkdir(parents=True, exist_ok=True)
        ejecutar("mount", "-t", "iso9660", "-o", "loop,ro,nosuid,nodev,noexec", iso, iso_montada)
        try:
            with Ranuras() as r:
                actual = ranura_actual()
                destino = "b" if actual == "a" else "a"
                carpeta = r.raiz / "ranuras" / destino
                entorno = leer_entorno(r.entorno)
                # Mientras se copia, GRUB no debe ofrecer la ranura a medio escribir
                if entorno.get("anterior") == destino:
                    entorno["anterior"] = ""
                    escribir_entorno(r.entorno, entorno)
                shutil.rmtree(carpeta, ignore_errors=True)
                carpeta.mkdir(parents=True)
                base = tam
                for a in ARCHIVOS:
                    origen = iso_montada / "live" / a
                    if _copiar(origen, carpeta / a, avance, base, tam * 2) != d["archivos"][a]:
                        shutil.rmtree(carpeta, ignore_errors=True)
                        raise Fallo("La copia no coincide con lo firmado. No se cambió la versión en uso.")
                    base += origen.stat().st_size
                comun.escribir(carpeta / "version", d["version"] + "\n", 0o644)
                ejecutar("sync", "-f", r.raiz, tiempo=300)
                exigir_libre("Actualizar")
                escribir_entorno(r.entorno, {"ranura": destino, "anterior": actual, "pendiente": "1"})
        finally:
            ejecutar("umount", iso_montada, revisar=False)
    comun.guardar_estado(version_anterior=comun.version(), version_pendiente=d["version"])
    return {"version": d["version"], "reiniciar": True}


def volver(_=None):
    exigir_libre("Volver a la versión anterior")
    with Ranuras() as r:
        e = leer_entorno(r.entorno)
        # Si la nueva aún no arrancó, volver es simplemente cancelar el cambio
        actual = ranura_actual()
        otra = e.get("anterior") if e.get("ranura") == actual else actual
        if otra not in ("a", "b", "iso"):
            raise Fallo("No hay una versión anterior guardada.")
        escribir_entorno(r.entorno, {"ranura": otra, "anterior": e.get("ranura", ""), "pendiente": "0"})
    comun.guardar_estado(version_anterior=comun.version(), version_pendiente=None)
    return {"reiniciar": otra != actual}


def confirmar():
    """La versión nueva se da por buena solo cuando panel, consola y pantalla llevan un minuto funcionando."""
    try:
        with Ranuras() as r:
            e = leer_entorno(r.entorno)
            pendiente, fallida = e.get("pendiente"), e.get("fallida") == "1"
            if pendiente not in ("0", None) or fallida:
                escribir_entorno(r.entorno, {"ranura": e.get("ranura", ""), "anterior": e.get("anterior", ""),
                                             "pendiente": "0"})
    except Fallo:
        return  # USB sin ranuras: no hay nada que confirmar
    comun.guardar_estado(version_pendiente=None, actualizacion_fallida=fallida)
