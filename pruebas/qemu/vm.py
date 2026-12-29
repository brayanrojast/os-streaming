"""Una máquina virtual con la ISO tal como se publica: pantalla, teclado, ratón, red y contador de escrituras."""
import base64, difflib, json, os, pathlib, queue, re, shlex, shutil, socket, subprocess, threading, time, unicodedata
from PIL import Image, ImageOps

AQUI = pathlib.Path(__file__).resolve().parent
CAPTURAS = AQUI.parents[1] / "capturas" / "qemu"
KVM = os.access("/dev/kvm", os.W_OK)
LENTO = 1 if KVM else 7
UNIDAD = """[Unit]
Description=prueba
DefaultDependencies=no
[Service]
ImportCredential=agente
ExecStart=/usr/bin/python3 -I %d/agente
Restart=always
OOMScoreAdjust=-900
"""


def llano(t):
    return "".join(c for c in unicodedata.normalize("NFD", t) if not unicodedata.combining(c)).lower()


class VM:
    def __init__(self, nombre, discos, uefi=False, seguro=False, red=True, res=(1368, 768), audio=False, gl=False):
        self.nombre, self.t = nombre, pathlib.Path(f"/tmp/vm-{nombre}")
        shutil.rmtree(self.t, ignore_errors=True); self.t.mkdir()
        CAPTURAS.mkdir(parents=True, exist_ok=True)
        self.n, self.res, self.respuestas, self.fotos = 0, res, queue.Queue(), 0
        cred = lambda k, v: f"io.systemd.credential.binary:{k}={base64.b64encode(v.encode()).decode()}"
        orden = ["qemu-system-x86_64", "-machine", f"q35,smbios-entry-point-type=64,smm={'on' if seguro else 'off'},accel={'kvm' if KVM else 'tcg'}",
                 "-cpu", "host" if KVM else "max", "-m", "4096", "-smp", "2", "-display", "egl-headless" if gl else "none", "-vga", "none",
                 # La VGA de QEMU recorta el ancho a múltiplos de 8 y a 1366 deja la imagen inclinada
                 "-device", f"virtio-vga{'-gl' if gl else ''},edid=on,xres={res[0]},yres={res[1]}" if res[0] % 8 else f"VGA,edid=on,xres={res[0]},yres={res[1]},vgamem_mb=32", "-device", "qemu-xhci,id=x", "-device", "usb-tablet,bus=x.0", "-device", "usb-kbd,bus=x.0",
                 "-qmp", f"unix:{self.t}/qmp,server=on,wait=off", "-serial", f"file:{self.t}/serie.txt",
                 "-device", "virtio-serial-pci", "-chardev", f"socket,id=ag,path={self.t}/ag,server=on,wait=off", "-device", "virtserialport,chardev=ag,name=os.prueba"]
        for i, (k, v) in enumerate((("agente", (AQUI / "agente.py").read_text()), ("systemd.extra-unit.prueba.service", UNIDAD),
                                    ("systemd.unit-dropin.sysinit.target", "[Unit]\nWants=prueba.service\n"))):
            (self.t / f"c{i}").write_text(cred(k, v)); orden += ["-smbios", f"type=11,path={self.t}/c{i}"]
        if uefi:
            shutil.copy("/usr/share/OVMF/OVMF_VARS_4M.ms.fd" if seguro else "/usr/share/OVMF/OVMF_VARS_4M.fd", self.t / "vars.fd")
            orden += ["-drive", f"if=pflash,format=raw,readonly=on,file=/usr/share/OVMF/OVMF_CODE_4M{'.secboot' if seguro else ''}.fd", "-drive", f"if=pflash,format=raw,file={self.t}/vars.fd"]
            if seguro:
                orden += ["-global", "driver=cfi.pflash01,property=secure,value=on"]
        for i, d in enumerate(discos):
            orden += ["-drive", f"if=none,id=d{i},format=raw,cache=unsafe,discard=unmap,file={d['archivo']}"]
            arr = f",bootindex={i + 1}"
            if d["tipo"] == "usb":
                orden += ["-device", f"usb-storage,bus=x.0,drive=d{i},removable=on,serial=USB{i}{arr}"]
            else:
                orden += ["-device", f"ide-hd,bus=ide.{i},drive=d{i},model={d['modelo']},serial=INT{i}{arr}"]
        if red:
            fwd = ",".join(f"hostfwd=udp:127.0.0.1:{19000 + p}-:{9000 + p},hostfwd=tcp:127.0.0.1:{19000 + p}-:{q}" for p, q in ((1, 22), (2, 8800), (3, 8801), (4, 9001), (5, 5355)))
            orden += ["-netdev", f"user,id=n,{fwd}", "-device", "e1000e,netdev=n"]
        else:
            orden += ["-nic", "none"]
        if audio:
            orden += ["-audiodev", "none,id=au", "-device", "ich9-intel-hda", "-device", "hda-duplex,audiodev=au"]
        self.p = subprocess.Popen(orden, stderr=open(self.t / "qemu.txt", "w"))
        self.q = self._unir("qmp"); self.qf = self.q.makefile("r"); self.qf.readline(); self.qmp("qmp_capabilities")
        self.ag = self._unir("ag"); threading.Thread(target=self._leer, daemon=True).start()

    def _unir(self, n):
        for _ in range(100):
            if self.p.poll() is not None:
                raise SystemExit("QEMU no arrancó: " + (self.t / "qemu.txt").read_text())
            try:
                s = socket.socket(socket.AF_UNIX); s.connect(str(self.t / n)); return s
            except OSError:
                time.sleep(0.1)
        raise SystemExit("QEMU no responde")

    def _leer(self):
        for l in self.ag.makefile("r", encoding="utf8", errors="replace"):
            try:
                d = json.loads(l)
            except ValueError:
                continue
            if "listo" in d:
                self.vivo.set()
            else:
                self.respuestas.put(d)

    vivo = threading.Event()   # una sola máquina a la vez

    def qmp(self, orden, **a):
        self.q.sendall(json.dumps({"execute": orden, "arguments": a}).encode() + b"\n")
        while True:
            r = json.loads(self.qf.readline())
            if "return" in r: return r["return"]
            if "error" in r: raise RuntimeError(r["error"])

    # --- dentro del sistema
    def sh(self, orden, t=60, revisar=True):
        self.n += 1; n = self.n; fin = time.time() + t * LENTO + 5
        self.ag.sendall(json.dumps({"n": n, "o": orden, "t": t * LENTO}).encode() + b"\n")
        while True:
            try:
                r = self.respuestas.get(timeout=max(0.1, fin - time.time()))
            except queue.Empty:
                raise AssertionError(f"sin respuesta a: {orden[:120]}")
            if r["n"] == n:
                if revisar and r["c"]:
                    raise AssertionError(f"«{orden[:160]}» devolvió {r['c']}: {r['s'][-600:]}")
                return r["s"].strip()

    def esperar(self, que, f, t=60, cada=1):
        fin = time.time() + t * LENTO; ultimo = None
        while time.time() < fin:
            try:
                r = f()
                if r: return r
            except AssertionError as e:
                ultimo = e
            time.sleep(cada)
        self.foto("agotado"); raise AssertionError(f"no ocurrió: {que} ({ultimo or ''})")

    def http(self, metodo, ruta, cuerpo=None, puerto=8801, **cab):
        """Petición desde dentro, como la haría el navegador."""
        g = ("import http.client,json,re,sys\np=json.loads(sys.argv[1])\n"
             "def q(m,r,b,h):\n c=http.client.HTTPConnection('127.0.0.1',p['puerto'],timeout=100);c.request(m,r,b,h);x=c.getresponse();return x.status,x.read().decode()\n"
             "h=p['cab']\nif p['ficha']:\n h['X-OS-Ficha']=re.search('os-ficha\" content=\"([^\"]+)',q('GET','/',None,{})[1])[1]\n"
             "print(json.dumps(q(p['m'],p['r'],p['b'],h)))")
        origen = {"Origin": "http://127.0.0.1:8801", "Content-Type": "application/json"} if metodo == "POST" and "ficha" not in cab else {}
        ficha = metodo == "POST" and cab.pop("ficha", True)
        d = {"m": metodo, "r": ruta, "b": cuerpo, "puerto": puerto, "ficha": ficha, "cab": {**origen, **{k.replace("_", "-"): v for k, v in cab.items()}}}
        e, t = json.loads(self.sh(f"python3 -I -c {shlex.quote(g)} {shlex.quote(json.dumps(d))}", 110).splitlines()[-1])
        return e, t

    def orden(self, nombre, **datos):
        e, t = self.http("POST", "/api/orden", json.dumps({"orden": nombre, "datos": datos}))
        r = json.loads(t)
        return r["ok"] if e == 200 else r

    def resumen(self):
        return json.loads(self.http("GET", "/api/resumen")[1])

    def listo(self, t=240):
        """Agente, panel y navegador en marcha."""
        if not self.vivo.wait(t * LENTO):
            self.foto("sin-arrancar"); raise AssertionError("el sistema no arrancó")
        self.esperar("panel y navegador", lambda: json.loads(self.http("GET", "/salud")[1])["pantalla"], 120, 2)

    def reiniciar(self, orden="reiniciar"):
        VM.vivo.clear(); self.orden(orden, aunque_ocupada=True)

    def apagar(self):
        self.orden("apagar", aunque_ocupada=True)
        try:
            self.p.wait(90 * LENTO)
        except subprocess.TimeoutExpired:
            self.foto("no-apaga"); self.cerrar(); raise AssertionError("no se apagó")
        VM.vivo.clear()

    def cerrar(self):
        if self.p.poll() is None:
            self.p.kill(); self.p.wait()
        VM.vivo.clear()

    # --- pantalla, teclado y ratón
    def foto(self, n):
        self.fotos += 1; r = CAPTURAS / f"{self.nombre}-{self.fotos:02d}-{n}.png"
        self.qmp("screendump", filename=str(r), format="png"); return r

    def leer(self, ruta=None):
        """Palabras visibles con su posición (OCR). Se lee en claro y en negativo: hay teclas encendidas y apagadas."""
        ruta = ruta or self.foto("lectura"); im = Image.open(ruta).convert("L"); im = im.resize((im.width * 2, im.height * 2), Image.LANCZOS); todo = []
        # Las pestañas de arriba se leen además aparte y más grandes: entre tanto texto, el OCR se las salta
        barra = im.crop((0, 0, im.width // 2, max(92, im.height // 20))); barra = barra.resize((barra.width * 3 // 2, barra.height * 3 // 2), Image.LANCZOS)
        for k, x, e, modo in ((2, barra, 3, "7"), (0, im, 2, "11"), (1, ImageOps.invert(im), 2, "11")):
            f = self.t / f"o{k}.png"; x.save(f)
            r = subprocess.run(["tesseract", str(f), "-", "-l", "spa", "--psm", modo, "tsv"], capture_output=True, text=True).stdout
            for l in r.splitlines()[1:]:
                c = l.split("\t")
                if len(c) == 12 and c[11].strip():
                    todo.append((llano(c[11]), int(c[6]) // e, int(c[7]) // e, int(c[8]) // e, int(c[9]) // e, (k, c[2], c[3], c[4])))
        return todo

    def texto(self, ruta=None):
        return " ".join(p[0] for p in self.leer(ruta))

    def ver(self, *frases, t=40):
        def f():
            x = self.texto(); return all(llano(w) in x for fr in frases for w in fr.split())
        return self.esperar(f"en pantalla: {frases}", f, t, 1.5)

    def clic(self, frase, t=30, ultimo=False, junto=None):
        meta = llano(frase).split()
        limpio = lambda x: re.sub(r"[^\w]", "", x)
        def f():
            p = [a for a in self.leer() if limpio(a[0])]; h = []
            if junto:   # el botón que está a la altura de ese texto
                y = next((a[2] for a in p if limpio(a[0]) == llano(junto)), None)
                if y is None: return None
            for a in p:     # palabras seguidas en el mismo renglón, según su posición y no según los bloques del OCR
                g = [a]
                for m in meta[1:]:
                    u = g[-1]; c = [b for b in p if b[5][0] == a[5][0] and abs(b[2] + b[4] / 2 - u[2] - u[4] / 2) < 9 and -3 < b[1] - u[1] - u[3] < 22]
                    if not c: break
                    g.append(min(c, key=lambda b: b[1]))
                if len(g) == len(meta) and difflib.SequenceMatcher(None, "".join(limpio(x[0]) for x in g), "".join(map(limpio, meta))).ratio() > (0.87 if len(meta) > 1 else 0.999):
                    h.append(((g[0][1] + g[-1][1] + g[-1][3]) // 2, g[0][2] + g[0][4] // 2))
            return h and (min(h, key=lambda c: abs(c[1] - y)) if junto else max(h, key=lambda c: c[1]) if ultimo else h[0])
        x, y = self.esperar(f"botón «{frase}»", f, t, 1.5)
        im = Image.open(sorted(CAPTURAS.glob(f"{self.nombre}-*"))[-1])
        pos = [{"type": "abs", "data": {"axis": a, "value": int(v * 32767 / m)}} for a, v, m in (("x", x, im.width), ("y", y, im.height))]
        self.qmp("input-send-event", events=pos); time.sleep(0.3)
        for abajo in (True, False):
            self.qmp("input-send-event", events=[{"type": "btn", "data": {"button": "left", "down": abajo}}]); time.sleep(0.1)
        time.sleep(0.6 * LENTO)

    def bajar(self):
        """Rueda del ratón sobre el contenido, no sobre el menú lateral."""
        self.qmp("input-send-event", events=[{"type": "abs", "data": {"axis": a, "value": v}} for a, v in (("x", 20000), ("y", 20000))]); time.sleep(0.3)
        for _ in range(15):
            for d in (True, False): self.qmp("input-send-event", events=[{"type": "btn", "data": {"button": "wheel-down", "down": d}}])
        time.sleep(1.2)

    def tecla(self, *k):
        self.qmp("send-key", keys=[{"type": "qcode", "data": x} for x in k]); time.sleep(0.12)

    def escribir(self, t):
        for c in t:
            self.tecla(*(["shift"] if c.isupper() else []), "spc" if c == " " else c.lower())

    def escrituras(self, i):
        d = next(x for x in self.qmp("query-blockstats") if x.get("qdev", "").endswith(f"d{i}") or x["device"] == f"d{i}")
        return d["stats"]["wr_operations"] + d["stats"].get("unmap_operations", 0)
