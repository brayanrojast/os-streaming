#!/usr/bin/env python3
"""Emite un video ya codificado a YouTube y mide cortes y ritmo. Reenvía sin codificar, para no cargar este equipo:
prueba la red y la recepción de YouTube, NO el rendimiento de la consola.
Uso: probar-youtube.py ARCHIVO SEGUNDOS --clave-libre   (o --local para ensayar contra un receptor en 127.0.0.1)
La clave se lee de secretos/youtube.clave y nunca va en los argumentos, que cualquiera puede ver con ps."""
import os, pathlib, re, subprocess, sys, tempfile, time

RAIZ = pathlib.Path(__file__).resolve().parents[1]
CLAVE = (RAIZ / "secretos/youtube.clave").read_text().strip()
local = "--local" in sys.argv
if not local and "--clave-libre" not in sys.argv:
    sys.exit("Falta confirmar que nadie más usa la clave: añade --clave-libre solo tras comprobarlo.")


def ocupada():
    """¿Hay ya una emisión RTMP saliendo de este equipo, en cualquier contenedor?"""
    vistos = set()
    for d in pathlib.Path("/proc").glob("[0-9]*"):
        try:
            ns = os.readlink(d / "ns/net")
            if ns in vistos: continue
            vistos.add(ns)
            for f in ("tcp", "tcp6"):
                for l in (d / "net" / f).read_text().splitlines()[1:]:
                    x = l.split()
                    if x[3] == "01" and int(x[2].split(":")[1], 16) in (1935, 1936): return True
        except OSError:
            continue
    return False


if not local and ocupada(): sys.exit("Ya hay una emisión RTMP saliendo de este equipo: no me conecto.")
archivo, dura = sys.argv[1], int(sys.argv[2])
destino = "rtmp://127.0.0.1:19351/live2" if local else "rtmps://a.rtmps.youtube.com:443/live2"
with tempfile.TemporaryDirectory() as t:
    p = pathlib.Path(t) / "destino.ffpreset"; p.touch(0o600); p.write_text(f"rtmp_playpath={'ensayo' if local else CLAVE}\n")
    inicio = time.time()
    r = subprocess.Popen(["ffmpeg", "-hide_banner", "-loglevel", "warning", "-nostdin", "-progress", "pipe:1", "-re", "-stream_loop", "-1", "-i", archivo,
                          "-t", str(dura), "-c", "copy", "-fpre", str(p), "-f", "flv", "-flvflags", "no_duration_filesize", destino],
                         stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    peor = cuadros = seg = 0; avisos = []; ultimo = inicio
    for l in r.stdout:
        l = l.strip().replace(CLAVE, "[CLAVE]"); m = re.match(r"(\w+)=\s*(.*)$", l)
        if m and m[1] == "frame": cuadros = int(m[2])
        elif m and m[1] == "out_time_us" and m[2].isdigit(): seg = int(m[2]) / 1e6
        elif m and m[1] == "progress":
            peor = max(peor, time.time() - ultimo); ultimo = time.time()
        elif not m and l: avisos.append(l)
    cod = r.wait()
real = time.time() - inicio
print(f"código {cod} · {seg:.1f} s de video en {real:.1f} s · {cuadros} cuadros · mayor pausa entre informes {peor:.2f} s · {len(avisos)} avisos")
print("\n".join(sorted(set(avisos))[:12]))
sys.exit(cod or seg < dura - 2 or real > dura + 8)
