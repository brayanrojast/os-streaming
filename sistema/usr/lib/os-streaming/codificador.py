"""Comprueba qué codificador funciona de verdad: codifica, decodifica y mira la imagen resultante."""
import json, os, pathlib, re, shutil, subprocess, sys, time

SALIDA = pathlib.Path(os.environ.get("RUNTIME_DIRECTORY", "/run/os-codificador"))


def correr(orden, tiempo):
    try:
        r = subprocess.run(orden, capture_output=True, text=True, timeout=tiempo)
        return r.returncode == 0, r.stdout + r.stderr
    except (subprocess.TimeoutExpired, OSError) as e:
        return False, str(e)


def medir(cadena, ancho, alto, cuadros, limite):
    """Cuadros por segundo reales de un codificador, o 0 si el vídeo no se puede decodificar o sale vacío."""
    archivo = SALIDA / "prueba.h264"
    base = f"videotestsrc num-buffers={{n}} pattern=smpte ! video/x-raw,format=NV12,width={ancho},height={alto},framerate=30/1"
    fin = f"{cadena} ! h264parse ! video/x-h264,stream-format=byte-stream ! filesink location={archivo}"
    archivo.unlink(missing_ok=True)
    t0 = time.monotonic()
    ok, texto = correr(["gst-launch-1.0", "-q", *f"{base.format(n=2)} ! {fin}".split()], limite)
    arranque = time.monotonic() - t0
    if not ok:
        return 0, texto.strip().splitlines()[-1][:200] if texto.strip() else "no arrancó"
    t0 = time.monotonic()
    ok, texto = correr(["gst-launch-1.0", "-q", *f"{base.format(n=cuadros)} ! {fin}".split()], limite)
    fps = cuadros / max(0.05, time.monotonic() - t0 - arranque)
    if not ok:
        return 0, "se detuvo a mitad de la prueba"
    ok, texto = correr(["ffmpeg", "-hide_banner", "-nostdin", "-i", str(archivo), "-vf", "signalstats,metadata=print",
                        "-f", "null", "-"], 20)
    archivo.unlink(missing_ok=True)
    brillos = [float(x) for x in re.findall(r"signalstats\.YAVG=([\d.]+)", texto)]
    colores = [float(x) for x in re.findall(r"signalstats\.SATAVG=([\d.]+)", texto)]
    if not ok or len(brillos) < cuadros * 0.9:
        return 0, f"solo se recuperaron {len(brillos)} de {cuadros} cuadros"
    # Las barras de color tienen brillo y saturación medios: una imagen negra, verde lisa o gris no pasa
    if not 60 < sum(brillos) / len(brillos) < 170 or sum(colores) / max(1, len(colores)) < 20:
        return 0, "la imagen codificada salió dañada"
    return round(fps), "correcto"


def decidir(va720, va1080, x264, ultra, nucleos, ram_mb):
    """Perfil según lo medido. La mezcla también gasta CPU: 1080p solo con holgura de GPU, núcleos y RAM."""
    if va720 >= 60:
        if va1080 >= 90 and nucleos >= 4 and ram_mb >= 6000:
            return dict(codificador="vah264enc", ancho=1920, alto=1080, fps=30, kbps=6000, preset="")
        return dict(codificador="vah264enc", ancho=1280, alto=720, fps=30, kbps=4500, preset="")
    if x264 >= 90:
        return dict(codificador="x264enc", ancho=1280, alto=720, fps=30, kbps=4500, preset="veryfast")
    if ultra >= 75:
        return dict(codificador="x264enc", ancho=1280, alto=720, fps=30, kbps=4500, preset="ultrafast")
    return dict(codificador="x264enc", ancho=854, alto=480, fps=30, kbps=2000, preset="ultrafast")


def main():
    detalle, va720, va1080 = {}, 0, 0
    if list(pathlib.Path("/dev/dri").glob("renderD*")):
        va720, detalle["vah264enc_720"] = medir("vah264enc bitrate=4500", 1280, 720, 120, 12)
        if va720 >= 60:
            va1080, detalle["vah264enc_1080"] = medir("vah264enc bitrate=6000", 1920, 1080, 120, 12)
    else:
        detalle["vah264enc_720"] = "este equipo no tiene aceleración de vídeo disponible"
    x264, detalle["x264_veryfast"] = medir("x264enc speed-preset=veryfast tune=zerolatency bitrate=4500", 1280, 720, 90, 12)
    ultra = x264
    if x264 < 90:
        ultra, detalle["x264_ultrafast"] = medir("x264enc speed-preset=ultrafast tune=zerolatency bitrate=4500", 1280, 720, 90, 12)
    ram = int(re.search(r"MemTotal:\s+(\d+)", open("/proc/meminfo").read())[1]) // 1024
    p = decidir(va720, va1080, x264, ultra, os.cpu_count() or 1, ram)
    p.update(fps_medidos={"va720": va720, "va1080": va1080, "x264_veryfast": x264, "x264_ultrafast": ultra},
             detalle=detalle, nucleos=os.cpu_count(), ram_mb=ram)
    (SALIDA / "codificador.json").write_text(json.dumps(p, ensure_ascii=False))
    (SALIDA / "codificador.env").write_text(
        f"OS_CODIFICADOR={p['codificador']}\nOS_ANCHO={p['ancho']}\nOS_ALTO={p['alto']}\nOS_FPS={p['fps']}\n"
        f"OS_BITRATE_KBPS={p['kbps']}\nOS_X264_PRESET={p['preset'] or 'veryfast'}\n")
    for n in ("codificador.json", "codificador.env"):
        os.chmod(SALIDA / n, 0o644)
    print(json.dumps(p, ensure_ascii=False))


if __name__ == "__main__":
    sys.exit(main())
