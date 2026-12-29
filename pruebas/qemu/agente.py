# Vive solo dentro de la máquina virtual de prueba: QEMU lo entrega como credencial de systemd.
import json, subprocess, time
while True:
    try:
        f = open("/dev/virtio-ports/os.prueba", "r+b", buffering=0); break
    except OSError:
        time.sleep(0.5)
f.write(b'{"listo":1}\n')
b = b""
while True:
    c = f.read(65536)
    if not c:
        time.sleep(0.2); continue
    b += c
    while b"\n" in b:
        l, b = b.split(b"\n", 1)
        try:
            p = json.loads(l)
        except ValueError:
            continue
        try:
            r = subprocess.run(["sh", "-c", p["o"]], capture_output=True, timeout=p["t"])
            s = {"n": p["n"], "c": r.returncode, "s": (r.stdout + r.stderr)[-60000:].decode("utf8", "replace")}
        except subprocess.TimeoutExpired:
            s = {"n": p["n"], "c": 124, "s": "tiempo agotado"}
        d = json.dumps(s).encode() + b"\n"
        while d:
            d = d[f.write(d):]
