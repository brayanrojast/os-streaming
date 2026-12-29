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


ANCHO, ALTO, FPS, KBPS = 1920, 1080, 30, 6000   # Fijo a petición del dueño: nunca se baja la resolución


def decidir(va, x264):
    """Codificador según lo medido a 1080p. La calidad no cambia: si el equipo va justo, se avisa.
    va: cuadros por segundo de la gráfica. x264: {ajuste: cuadros por segundo}, del mejor al más ligero."""
    p = dict(ancho=ANCHO, alto=ALTO, fps=FPS, kbps=KBPS)
    if va >= 45:
        return dict(p, codificador="vah264enc", preset="", fps_medido=va, justo=va < 60)
    # La mezcla y los iPhones también gastan procesador: hace falta el triple de lo que se emite
    preset = next((k for k, v in x264.items() if v >= 90), "ultrafast")
    return dict(p, codificador="x264enc", preset=preset, fps_medido=x264.get(preset, 0), justo=x264.get(preset, 0) < 90)


def main():
    detalle, va, x264 = {}, 0, {}
    if list(pathlib.Path("/dev/dri").glob("renderD*")):
        va, detalle["vah264enc"] = medir(f"vah264enc bitrate={KBPS}", ANCHO, ALTO, 90, 12)
    else:
        detalle["vah264enc"] = "este equipo no tiene aceleración de vídeo disponible"
    if va < 45:
        for ajuste in ("veryfast", "superfast", "ultrafast"):
            x264[ajuste], detalle[f"x264_{ajuste}"] = medir(f"x264enc speed-preset={ajuste} tune=zerolatency bitrate={KBPS}", ANCHO, ALTO, 90, 12)
            if x264[ajuste] >= 90:
                break
    ram = int(re.search(r"MemTotal:\s+(\d+)", open("/proc/meminfo").read())[1]) // 1024
    p = decidir(va, x264)
    p.update(detalle=detalle, nucleos=os.cpu_count(), ram_mb=ram)
    (SALIDA / "codificador.json").write_text(json.dumps(p, ensure_ascii=False))
    (SALIDA / "codificador.env").write_text(
        f"OS_CODIFICADOR={p['codificador']}\nOS_ANCHO={p['ancho']}\nOS_ALTO={p['alto']}\nOS_FPS={p['fps']}\n"
        f"OS_BITRATE_KBPS={p['kbps']}\nOS_X264_PRESET={p['preset'] or 'veryfast'}\n")
    for n in ("codificador.json", "codificador.env"):
        os.chmod(SALIDA / n, 0o644)
    print(json.dumps(p, ensure_ascii=False))


if __name__ == "__main__":
    sys.exit(main())
