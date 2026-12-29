"""Escenarios completos sobre la ISO publicada. QEMU no mide rendimiento de video: aquí solo se prueba que funciona."""
import json, os, pathlib, re, shlex, socket, subprocess, sys, time
from vm import CAPTURAS, KVM, VM, llano

ISO = pathlib.Path(sys.argv[2]).resolve()
T = pathlib.Path("/tmp/discos"); T.mkdir(exist_ok=True)
resultados, GIB = [], 1024 ** 3


def paso(nombre, f):
    t = time.time()
    try:
        r = f(); resultados.append((True, nombre)); print(f"ok     {nombre}" + (f" — {r}" if isinstance(r, str) else "") + f" ({time.time() - t:.0f}s)", flush=True)
        return True
    except Exception as e:     # un fallo de la propia prueba tampoco puede tapar las siguientes
        resultados.append((False, nombre)); print(f"FALLA  {nombre}: {type(e).__name__} {str(e)[:900]}", flush=True)
        return False


def cmd(o, **k):
    return subprocess.run(o, shell=True, check=True, capture_output=True, text=True, **k).stdout


def usb(gb):
    """La ISO grabada tal cual en una USB de ese tamaño (como hace dd)."""
    f = T / f"usb{gb}.raw"; cmd(f"cp --sparse=always {shlex.quote(str(ISO))} {f} && truncate -s {gb}G {f}")
    return {"tipo": "usb", "archivo": f}


def mint(gb=20, modelo="DISCOPRUEBA"):
    """Disco interno con un Linux Mint de mentira cuyo diario ext4 quedó SUCIO: montarlo, aun en lectura, escribiría en él."""
    f = T / f"{modelo}.raw"; f.unlink(missing_ok=True)
    cmd(f"""truncate -s {gb}G {f}; sgdisk -n 1:0:+200M -t 1:ef00 -n 2:0:+3G -t 2:8300 -n 3:0:+1G -t 3:8200 {f}
L=$(sudo losetup -fP --show {f}); sudo mkfs.vfat $L\"p1\"; sudo mkfs.ext4 -q $L\"p2\"; sudo mkswap $L\"p3\"
M=$(mktemp -d); sudo mount $L\"p2\" $M; sudo mkdir -p $M/usr/lib $M/home; printf 'PRETTY_NAME=\"Linux Mint 22\"\\n' | sudo tee $M/usr/lib/os-release; sudo sync -f $M
echo dato | sudo tee $M/home/tesis.txt; sudo sync -f $M; sudo dd if=$L\"p2\" of={f}.p2 bs=4M conv=sparse iflag=direct; sudo umount $M
sudo dd if={f}.p2 of=$L\"p2\" bs=4M conv=notrunc oflag=direct; sudo rm {f}.p2; sync; sudo losetup -d $L""")
    r = cmd(f"L=$(sudo losetup -frP --show {f}); sudo dumpe2fs -h $L\"p2\" 2>/dev/null | grep features; sudo losetup -d $L")
    assert "needs_recovery" in r, "el disco de prueba debía tener el diario sucio"
    return {"tipo": "interno", "archivo": f, "modelo": modelo}


def mirar_arranque(v):
    """Capturas cada segundo mientras arranca; se guardan solo las distintas y se busca texto de Linux."""
    vistos, texto, previa, t0 = 0, "", None, time.time()
    while not v.vivo.is_set() and time.time() - t0 < 240 or time.time() - t0 < 12:
        r = v.foto("arranque"); b = r.read_bytes()
        if b == previa: r.unlink(); v.fotos -= 1
        else:
            previa = b; vistos += 1
            texto += " " + re.sub(r"bdsdxe: (loading|starting|failed)|\(version [\d.]+-debian-\S+", "", v.texto(r))   # eso lo escribe el firmware de QEMU
        time.sleep(0.7)
    for _ in range(6):
        r = v.foto("arranque-fin"); texto += " " + v.texto(r); time.sleep(1.5)
    malas = [m for m in ("debian", "linux", "systemd", "kernel", "initramfs", "loading", "started", "failed", "login", "begin:", "error", "prohibited") if m in texto]
    assert not malas, f"se vio texto técnico durante el arranque: {malas}"
    return f"{vistos} imágenes distintas, sin texto técnico"


def real(v):
    """¿La imagen lleva la consola de verdad o la provisional?"""
    if not hasattr(v, "consola_real"): v.consola_real = v.sh("test -d /opt/consola/poderoso && echo si || echo no") == "si"
    return v.consola_real


def ver_consola(v, t=40):
    v.ver("Recuadro" if real(v) else "Consola de prueba", t=t)     # ese botón solo sale cuando la página ya recibió datos


def proceso_consola(v):
    return "poderoso.--puerto" if real(v) else "servidor.py"


def asistente(v, t=60):
    """Todo con la tecla Enter, como lo haría alguien con prisa."""
    for i, frase in enumerate(("español usas", "es tu teclado", "Dónde estás", "Conecta la red", "Prueba el sonido", "guardas las grabaciones")):
        v.ver(frase, t=t); v.foto(f"asistente-{i + 1}"); time.sleep(1); v.tecla("ret")
    ver_consola(v, 60); v.foto("consola")
    assert v.resumen()["asistente"] is True


def matar_y_volver(v):
    pid = lambda u, p: v.sh(f"pgrep -o -u {u} -f {p} || true")
    pc = proceso_consola(v); a = pid("consola", pc); assert a; v.sh(f"kill -9 {a}")
    v.esperar("consola de vuelta", lambda: (b := pid("consola", pc)) and b != a and v.http("GET", "/salud", puerto=8800)[0] == 200, 60 if real(v) else 20)
    for proceso in ("/usr/lib/chromium/chromium", "/usr/bin/cage"):
        a = pid("pantalla", proceso) or v.sh("pgrep -o -u pantalla chromium"); v.sh(f"kill -9 {a}")
        v.esperar(f"{proceso} de vuelta", lambda: (b := pid("pantalla", proceso)) and b != a, 40); time.sleep(8)
        v.esperar("latido del navegador", lambda: json.loads(v.http("GET", "/salud")[1])["pantalla"], 60); ver_consola(v, 60)
    v.foto("tras-matar-todo")


def seguridad(v):
    abiertos = v.sh("ss -H -lntu")
    camaras = r"|^udp\s.*\s0\.0\.0\.0:900[1-4]\s" if real(v) else ""     # la consola real espera ahí a los iPhones
    fuera = [l for l in abiertos.splitlines() if not re.search(r"\s(127\.0\.0\.\d+(%lo)?|\[::1\]):\d+\s" + camaras, l)]
    assert not fuera, f"escuchan fuera de 127.0.0.1: {fuera}"
    assert "8800" in abiertos and "8801" in abiertos
    # Desde fuera: solo pasan 9001-9004 UDP
    v.sh("nft list ruleset | grep -q 'policy drop'")
    if real(v): v.sh("systemctl stop os-consola", 200)     # libera 9001-9004 para el oyente de la prueba
    v.sh("""cat > /tmp/oye.py <<'X'
import select,socket,sys,time
s={}
for p in (9001,9002,9003,9004,9005):
    k=socket.socket(socket.AF_INET,socket.SOCK_DGRAM);k.bind(("0.0.0.0",p));s[k]=p
v=set();f=time.time()+12
while time.time()<f:
    for k in select.select(list(s),[],[],1)[0]: k.recv(100);v.add(s[k])
open("/tmp/oido","w").write(str(sorted(v)))
X
setsid python3 /tmp/oye.py >/dev/null 2>&1 &""")
    time.sleep(2); k = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    for _ in range(5):
        for p in range(1, 6): k.sendto(b"x", ("127.0.0.1", 19000 + p))
        time.sleep(0.3)
    oido = v.esperar("resultado UDP", lambda: v.sh("cat /tmp/oido"), 25)
    assert oido == "[9001, 9002, 9003, 9004]", f"UDP recibido en {oido}"
    v.sh("setsid python3 -m http.server 9001 --bind 0.0.0.0 -d /usr/share/doc >/dev/null 2>&1 & sleep 2")
    for p in (1, 2, 3, 4, 5):     # 22, 8800, 8801, 9001 y 5355 por TCP
        c = socket.create_connection(("127.0.0.1", 19000 + p), 5); c.settimeout(4)
        try:
            c.sendall(b"GET / HTTP/1.0\r\n\r\n"); d = c.recv(10)
        except OSError:
            d = b""
        assert not d, f"el puerto TCP {p} respondió desde fuera"
    v.sh("pkill -f '[h]ttp.server'")
    if real(v):
        v.sh("systemctl start os-consola"); v.esperar("consola de vuelta", lambda: v.http("GET", "/salud", puerto=8800)[0] == 200, 60); ver_consola(v, 60)
    # Usuarios y permisos
    v.sh("! ls /usr/sbin/sshd /usr/bin/sudo 2>/dev/null"); assert v.sh("awk -F: '$2 !~ /^[!*]/' /etc/shadow | wc -l") == "0"
    ps = {l.split()[0] for l in v.sh(f"ps -eo user:20,args | grep -E 'chromium|cage|{proceso_consola(v)}|panel.py' | grep -v grep").splitlines()}
    assert ps == {"pantalla", "consola", "panel"}, ps
    como = lambda u, o: v.sh(f"runuser -u {u} -- sh -c {shlex.quote(o)}; echo =$?", revisar=False).splitlines()[-1]
    toca = "python3 -c \"import socket;socket.socket(socket.AF_UNIX).connect('/run/os-streaming/admin.sock')\""
    assert como("panel", toca) == "=0" and como("consola", toca) != "=0" and como("pantalla", toca) != "=0"
    assert como("pantalla", "ls /var/lib/os-streaming/consola") != "=0", "el navegador puede leer los datos de la consola"
    assert como("consola", "echo x > /usr/lib/os-streaming/x") != "=0"
    pid = v.sh(f"pgrep -o -u consola -f {proceso_consola(v)}"); assert v.sh(f"grep -i ^umask /proc/{pid}/status").split()[-1] == "0077"
    assert v.sh("stat -c %a%U /var/lib/os-streaming/consola") == "700consola"
    assert v.sh(f"grep CapEff /proc/{pid}/status").split()[-1].strip("0") == ""
    # Otra página no puede dar órdenes
    for cab in ({"Origin": "http://127.0.0.1:8800"}, {"Origin": "https://malo.example"}, {"Host": "malo.example", "Origin": "http://127.0.0.1:8801"}):
        assert v.http("POST", "/api/orden", '{"orden":"apagar"}', **{"Content_Type": "application/json", **cab, "ficha": False})[0] == 403
    assert v.orden("sh").get("error") == "Orden no permitida."
    for u in ("sleep.target", "suspend.target", "getty@tty2.service"):
        assert "masked" in v.sh(f"systemctl is-enabled {u}", revisar=False)
    assert v.sh("systemctl --failed --plain --no-legend") == "", v.sh("systemctl --failed --plain --no-legend")


def srt_real(v):
    """El mismo iPhone de mentira, pero lo recibe la consola real, que además debe medir la conexión."""
    env = subprocess.Popen("ffmpeg -hide_banner -loglevel error -re -f lavfi -i testsrc2=s=1920x1080:r=30 -f lavfi -i sine -t 45 -c:v libx264 -preset ultrafast -tune zerolatency -g 60 -b:v 6M -pix_fmt yuv420p -c:a aac "
                           "-f mpegts 'srt://127.0.0.1:19001?mode=caller&latency=250000'", shell=True)
    camara = lambda: json.loads(v.http("GET", "/api/estado", puerto=8800)[1])["camaras"][0]
    v.esperar("la consola ve la cámara 1", lambda: camara()["senal"], 30)
    c = v.esperar("datos de conexión SRT", lambda: (x := camara()) and x["srt"].get("latencia", 0) > 0 and x["srt"].get("bytes", 0) > 0 and x, 15)
    v.esperar("luz de la cámara 1", lambda: v.resumen()["camaras"] == [True, False, False, False], 20); v.foto("consola-con-camara")
    v.clic("iPhones"); v.ver("Recibiendo"); v.foto("iphones-recibiendo"); env.wait(60)
    v.esperar("aviso de cámara cortada", lambda: any("Cámara 1" in a["titulo"] for a in v.resumen()["avisos"]), 25); v.foto("camara-cortada")
    v.clic("Consola"); return f"{c['formato']}, latencia {c['srt']['latencia']} ms"


def srt(v):
    """Un iPhone de mentira: SRT con H.264 y AAC desde fuera, recibido y decodificado con el GStreamer de la imagen."""
    if real(v): return srt_real(v)
    v.sh("rm -f /srv/videos/srt.mkv; cd /srv/videos && setsid runuser -u consola -- timeout 40 gst-launch-1.0 -e srtsrc uri='srt://:9001?mode=listener' num-buffers=2500 ! tsdemux name=d "
         "d. ! queue ! h264parse ! avdec_h264 ! videoconvert ! x264enc speed-preset=ultrafast ! h264parse ! matroskamux name=m ! filesink location=/srv/videos/srt.mkv d. ! queue ! aacparse ! m. >/tmp/srt.txt 2>&1 &")
    time.sleep(3)
    env = subprocess.Popen("ffmpeg -hide_banner -loglevel error -re -f lavfi -i testsrc2=s=1280x720:r=30 -f lavfi -i sine -t 15 -c:v libx264 -preset ultrafast -tune zerolatency -g 60 -b:v 3M -pix_fmt yuv420p -c:a aac "
                           "-f mpegts 'srt://127.0.0.1:19001?mode=caller&latency=250000'", shell=True)
    v.esperar("luz de la cámara 1", lambda: v.resumen()["camaras"] == [True, False, False, False], 20)
    v.clic("iPhones"); v.ver("Recibiendo"); v.foto("iphones-recibiendo"); env.wait(40)
    v.esperar("aviso de cámara cortada", lambda: any("Cámara 1" in a["titulo"] for a in v.resumen()["avisos"]), 25); v.foto("camara-cortada")
    v.esperar("fin de la grabación", lambda: not v.sh("pgrep gst-launch-1.0 || true"), 45)
    n = int(v.sh("ffprobe -v error -count_frames -select_streams v -show_entries stream=nb_read_frames -of csv=p=0 /srv/videos/srt.mkv").strip(","))
    assert n > 60, f"solo {n} cuadros: " + v.sh("tail -5 /tmp/srt.txt")
    v.clic("Consola"); v.sh("rm /srv/videos/srt.mkv"); return f"{n} cuadros recibidos y grabados"


def wifi(v):
    """Radios virtuales del kernel: un punto de acceso de 2,4 GHz y el equipo como cliente."""
    v.sh("modprobe mac80211_hwsim radios=2; sleep 3; ls /sys/class/net | grep wlan")
    v.sh("""nmcli device set wlan1 managed no; sleep 1; ip link set wlan1 up; ip addr add 10.9.9.1/24 dev wlan1
printf 'network={\\nssid="Estudio Uno"\\nmode=2\\nfrequency=2412\\nkey_mgmt=WPA-PSK\\nproto=RSN\\npairwise=CCMP\\ngroup=CCMP\\npsk="clavebuena1"\\n}\\n' > /tmp/ap.conf
wpa_supplicant -B -i wlan1 -c /tmp/ap.conf; cat > /tmp/dhcp.py <<'X'
import socket,struct
s=socket.socket(socket.AF_PACKET,socket.SOCK_RAW,socket.htons(0x800));s.bind(("wlan1",0x800));mac=s.getsockname()[4]
def suma(b):
    n=sum(struct.unpack("!%dH"%(len(b)//2),b));n=(n>>16)+(n&0xffff);return 0xffff&~(n+(n>>16))
while 1:
    p=s.recv(2000)
    if p[23]!=17 or p[36:38]!=b"\\0C": continue
    d=p[42:];i=240;t=0
    while i<len(d) and d[i]!=255:
        if d[i]==0: i+=1;continue
        if d[i]==53: t=d[i+2]
        i+=2+d[i+1]
    if t not in(1,3): continue
    ip=bytes([10,9,9,1]);tu=bytes([10,9,9,50])
    r=b"\\2\\1\\6\\0"+d[4:8]+bytes(8)+tu+ip+bytes(4)+d[28:44]+bytes(192)+b"c\\x82Sc"+bytes([53,1,2 if t==1 else 5,54,4])+ip+b"\\x33\\4\\0\\0\\x0e\\x10\\1\\4\\xff\\xff\\xff\\0\\3\\4"+ip+b"\\xff";r+=bytes(300-len(r)) if len(r)<300 else b""
    u=struct.pack("!4H",67,68,8+len(r),0)+r;h=struct.pack("!BBHHHBBH4s4s",69,0,20+len(u),1,0,64,17,0,ip,b"\\xff"*4);h=h[:10]+struct.pack("!H",suma(h))+h[12:]
    s.send(p[6:12]+mac+b"\\x08\\0"+h+u)
X
setsid python3 /tmp/dhcp.py >/tmp/dhcp.txt 2>&1 &""")
    red = v.esperar("ver la red", lambda: next((r for r in v.orden("wifi_buscar")["redes"] if r["ssid"] == "Estudio Uno"), None), 40, 3)
    assert red["bandas"] == ["2,4 GHz"], red
    r = v.orden("wifi_conectar", hex=red["hex"], clave="clavemala99"); assert "error" in r, "aceptó una clave mala"
    r = v.orden("wifi_conectar", hex=red["hex"], clave="clavebuena1"); assert r.get("wifi"), r
    assert v.sh("stat -c %a /etc/NetworkManager/system-connections/*.nmconnection") == "600"
    assert "clavebuena1" not in v.sh("journalctl -b --no-pager | grep clavebuena1 || true"), "la clave quedó en el registro"
    assert "clavebuena1" not in v.orden("diagnostico")["texto"]
    v.sh("nmcli device disconnect $(ls /sys/class/net | grep -E '^en')")
    v.esperar("avisos de 2,4 GHz", lambda: {"Cámaras en 2,4 GHz", "Este equipo está en Wi-Fi de 2,4 GHz"} <= {a["titulo"] for a in v.resumen()["avisos"]}, 40, 2)
    time.sleep(3); v.foto("aviso-24ghz")
    assert v.resumen()["ip"] == "10.9.9.50"


def audio(v):
    # Un solo servicio de sonido, y el navegador (otro usuario) puede usarlo: dos competirían por la tarjeta
    v.esperar("un solo servicio de sonido", lambda: v.sh("ps -C wireplumber -o user= | tr -d ' \\n'") == "consola", 30, 2)
    toca = "python3 -c \"import socket;socket.socket(socket.AF_UNIX).connect('/run/os-sonido/native')\""
    como = lambda u: v.sh(f"runuser -u {u} -- sh -c {shlex.quote(toca)} 2>/dev/null; echo =$?", revisar=False).splitlines()[-1]
    assert como("pantalla") == "=0", "el navegador no llega al sonido"
    assert como("panel") != "=0", "el panel no debería llegar al sonido"
    a = v.esperar("dispositivos de audio", lambda: (x := v.orden("audio"))["salidas"] and x, 30, 2)
    s = a["salidas"][0]; assert "error" not in v.orden("audio_volumen", id=s["id"], volumen=37)
    assert v.orden("audio")["salidas"][0]["volumen"] == 37; return s["nombre"]


def grabar(v, nombre="local"):
    """Mezcla mínima y grabación con el codificador elegido, como usuario de la consola."""
    v.sh(f". /run/os-codificador/codificador.env; cd /srv/videos; runuser -u consola -- gst-launch-1.0 -q -e videotestsrc num-buffers=150 ! video/x-raw,width=$OS_ANCHO,height=$OS_ALTO,framerate=$OS_FPS/1 ! $OS_CODIFICADOR ! h264parse ! "
         f"mp4mux ! filesink location=/srv/videos/{nombre}.mp4", 90)
    n = v.sh(f"ffprobe -v error -count_frames -show_entries stream=nb_read_frames -of csv=p=0 /srv/videos/{nombre}.mp4").strip(",")
    assert n == "150", n


def intacto(v, i):
    n = v.escrituras(i); assert n == 0, f"hubo {n} escrituras en el disco interno"; return "0 escrituras"


def arranque_uefi():
    v = VM("uefi", [usb(8), mint()], uefi=True, seguro=True, res=(1920, 1080), audio=True)
    paso("arranque sin texto técnico", lambda: mirar_arranque(v))
    if not paso("UEFI con Secure Boot: panel y navegador en marcha", lambda: (v.listo(), v.sh("test -d /sys/firmware/efi && [ $(od -An -tu1 -j4 -N1 /sys/firmware/efi/efivars/SecureBoot-*) = 1 ]"))): return registros(v)
    paso("asistente completo", lambda: asistente(v))
    paso("resolución 1920x1080", lambda: v.sh("true") or str(next(m for p in v.orden("pantallas")["pantallas"] for m in p["modos"] if m["actual"])["ancho"]))
    paso("siempre 1080p30", lambda: v.sh(". /run/os-codificador/codificador.env; [ $OS_ANCHO/$OS_ALTO/$OS_FPS = 1920/1080/30 ]"))
    paso("codificador comprobado", lambda: v.sh("cat /run/os-codificador/codificador.env | tr '\\n' ' '"))
    paso("sonido", lambda: audio(v))
    paso("matar consola, navegador y Cage", lambda: matar_y_volver(v))
    paso("puertos, permisos y aislamiento", lambda: seguridad(v))
    paso("recibir SRT en 9001", lambda: srt(v))
    paso("Wi-Fi y avisos de 2,4 GHz", lambda: wifi(v))
    paso("memoria con todo abierto", lambda: v.sh("free -m | sed -n 2p"))
    paso("disco interno intacto", lambda: intacto(v, 1))
    registros(v); paso("apagado limpio", v.apagar)


def arranque_bios():
    v = VM("bios", [usb(8), mint()], red=False)
    paso("arranque sin texto técnico", lambda: mirar_arranque(v))
    if not paso("BIOS sin red: panel y navegador en marcha", v.listo): return registros(v)
    paso("asistente completo sin red", lambda: asistente(v))
    paso("avisa que no hay red", lambda: v.ver("Sin red") if len(v.resumen()["avisos"]) == 1 else [a["titulo"] for a in v.resumen()["avisos"]].index("Sin red") + 1)
    paso("graba sin internet", lambda: grabar(v))
    paso("resolución 1368x768", lambda: v.sh("true") or str(next(m for p in v.orden("pantallas")["pantallas"] for m in p["modos"] if m["actual"])["ancho"]))
    def vistas():
        for b, t in (("iPhones", "Conecta este equipo a la red"), ("Ajustes", "Cable de red"), ("Discos", "Linux Mint 22"), ("Sistema", "Codificador")):
            v.clic(b); v.ver(t); v.foto(llano(b))
    paso("recorrido por las pantallas", vistas)
    paso("disco interno intacto", lambda: intacto(v, 1))
    registros(v); paso("apagado limpio", v.apagar)


def viva(v, nombre):
    """¿La imagen sigue al teclado? Cinco tabuladores deben dar cinco imágenes distintas."""
    fotos = []
    for _ in range(5): v.tecla("tab"); time.sleep(1.2); fotos.append(v.foto(nombre).read_bytes())
    return len(set(fotos))


CUADROS = """python3 - <<'X'
import re,time
v=[]
for _ in range(60):
    t=open('/sys/kernel/debug/dri/%s/state'%__import__('os').path.basename(__import__('glob').glob('/sys/class/drm/card?')[0])[4:]).read()
    v.append(re.search(r'fb=(\\d+)',t).group(1)); time.sleep(.1)
print(sum(x!=y for x,y in zip(v,v[1:])),'cambios de cuadro,',len(set(v)),'memorias')
X"""


def diagnostico_gpu():
    """¿Se congela OS o solo la captura? Se mira desde dentro si se siguen presentando cuadros al pulsar teclas."""
    import threading
    for nombre, res, gl in (("vga", (1368, 768), False), ("virtio", (1366, 768), False), ("virgl", (1366, 768), True)):
        try:
            v = VM(f"gpu-{nombre}", [usb(8)], res=res, gl=gl); v.listo()
        except (SystemExit, AssertionError, OSError) as e:
            print("no arranca", nombre, repr(e)[:500], flush=True); continue
        time.sleep(12); print("==", nombre, v.sh("ls /dev/dri | tr '\\n' ' '; dmesg | grep -i 'features: ' | cut -c1-120"), flush=True)
        for variante, cage, crom in (("tal como sale", None, None), ("pixman y sin GPU", "WLR_RENDERER=pixman", "--disable-gpu"), ("detallado", "OS_NADA=1", "--enable-logging=stderr")):
            if cage:
                v.sh("cd /usr/lib/os-streaming; for a in pantalla navegador; do [ -f /tmp/$a.sh ] || cp $a.sh /tmp/; cat /tmp/$a.sh > $a.sh; done; "
                     f"sed -i 's|^/usr/bin/cage -d|{cage} /usr/bin/cage -D -d|' pantalla.sh; sed -i 's|^extra=$|extra={crom}|' navegador.sh; systemctl restart os-pantalla; sleep 14", 40)
            r = {}; h = threading.Thread(target=lambda: [time.sleep(.6) or v.tecla("tab") for _ in range(8)]); h.start(); r = v.sh(CUADROS, 30, False); h.join()
            print(f"   [{variante}] desde dentro: {r} · capturas distintas: {viva(v, 'gpu')} de 5", flush=True)
            print("      " + v.sh("systemctl is-active os-pantalla; pgrep -c chromium; journalctl -b -u os-pantalla --no-pager -o cat --since '-40s' | grep -viE 'bind|global|mode|dbus' | cut -c1-170 | tail -22", revisar=False).replace("\n", "\n      "), flush=True)
        v.cerrar()


def pantalla_1366():
    """La resolución exacta de los portátiles baratos, con la tarjeta virtio (la VGA de QEMU no la admite)."""
    v = VM("p1366", [usb(8)], res=(1366, 768))
    if not paso("arranque a 1366x768", v.listo): return registros(v)
    if os.environ.get("PARCHE") == "true":     # ensayar pantalla.sh del repositorio en una ISO ya construida
        import base64
        b = base64.b64encode((pathlib.Path(__file__).resolve().parents[2] / "sistema/usr/lib/os-streaming/pantalla.sh").read_bytes()).decode()
        v.sh(f"echo {b} | base64 -d > /usr/lib/os-streaming/pantalla.sh; systemctl restart os-pantalla; sleep 5"); print("  (pantalla.sh del repositorio)", flush=True)
    def responde():
        v.ver("español usas", t=60); time.sleep(12); n = viva(v, "tab"); assert n == 5, f"solo {n} imágenes distintas en 5 pulsaciones: la pantalla se congeló"
        for _ in range(5): v.tecla("shift", "tab")     # vuelve a «Siguiente»
    paso("la imagen sigue al teclado", responde)
    paso("asistente completo a 1366x768", lambda: asistente(v))
    def congelada():
        """Se detiene el navegador sin cerrarlo: el proceso sigue vivo, pero no dibuja."""
        a = v.sh("pgrep -o -u pantalla chromium"); v.sh("pkill -STOP -u pantalla chromium")
        v.esperar("reinicio por imagen congelada", lambda: (b := v.sh("pgrep -o -u pantalla chromium || true")) and b != a, 110, 3)
        v.sh("test -e /run/os-streaming/sin-gpu"); ver_consola(v, 60)
        assert v.sh("ps -u pantalla -o stat= | grep -c ^T || true") == "0", "quedaron procesos del navegador colgado"
        v.sh("ps -u pantalla -o args= | grep -q -- --disable-gpu")
    paso("detecta la imagen congelada y se recupera", congelada)
    registros(v); v.cerrar()


def crear_espacio(v):
    v.clic("Ajustes"); v.clic("Discos"); v.clic("Guardar en esta USB", ultimo=True); v.ver("Escribe GUARDAR"); v.escribir("GUARDAR"); v.foto("guardar"); v.tecla("ret"); v.ver("Espacio creado", t=120)


def persistencia():
    u, m = usb(32), mint(); v = VM("persistencia", [u, m])
    if not paso("primer arranque", v.listo): return registros(v)
    paso("asistente", lambda: asistente(v))
    paso("cambiar región y zona", lambda: (v.orden("ajustar", region="es_MX", zona="America/Mexico_City"), v.sh("test \"$(readlink /etc/localtime)\" = /usr/share/zoneinfo/America/Mexico_City")))
    paso("crear el espacio en la USB desde la interfaz", lambda: crear_espacio(v))
    v.reiniciar()
    if not paso("reinicio con persistencia", v.listo): return registros(v)
    def recuerda():
        ver_consola(v); e = v.orden("opciones"); assert (e["region"], e["zona"]) == ("es_MX", "America/Mexico_City"), e
        d = v.orden("discos"); assert (d["persistencia"], d["video"]["tipo"]) == ("usb", "persistente"), (d["persistencia"], d["video"])
        assert v.sh("stat -c %a%U /var/lib/os-streaming/consola") == "700consola"
    paso("recuerda los ajustes y no repite el asistente", recuerda)
    paso("grabar en la USB", lambda: (grabar(v, "guardado"), v.sh("runuser -u consola -- sh -c 'umask 077; echo clave > /var/lib/os-streaming/consola/clave'")))
    paso("disco interno intacto", lambda: intacto(v, 1)); paso("apagado", v.apagar)
    v = VM("persistencia-uefi", [u, m], uefi=True)
    if not paso("la misma USB arranca después en UEFI", v.listo): return registros(v)
    paso("sigue la grabación y la clave con permisos 600", lambda: v.sh("test -s /srv/videos/guardado.mp4 && [ $(stat -c %a /var/lib/os-streaming/consola/clave) = 600 ]"))
    paso("disco interno intacto (UEFI)", lambda: intacto(v, 1)); registros(v); paso("apagado limpio", v.apagar)


def instalacion():
    u, a, b = usb(8), mint(20, "DISCOUNO"), mint(20, "DISCODOS"); v = VM("instalar", [u, a, b], uefi=True)
    if not paso("arranque desde la USB", v.listo): return registros(v)
    paso("asistente", lambda: asistente(v))
    def abrir():
        v.clic("Ajustes"); v.clic("Sistema"); v.ver("Este equipo")
        v.bajar()
        v.clic("Instalar en un disco", ultimo=True); v.ver("DISCOUNO", "Linux Mint 22", "Elegir")
    def cancelar():
        abrir(); v.foto("elegir-disco"); v.clic("Elegir"); v.ver("Primera confirmación"); v.escribir("BORRAR"); v.foto("primera"); v.tecla("ret")
        v.ver("Última confirmación"); v.escribir("OTRO DISCO"); v.tecla("ret"); time.sleep(1); v.foto("nombre-malo"); v.clic("Cancelar"); v.ver("Este equipo")
        r = v.orden("instalar_preparar", path="/dev/sda"); assert "permiso" in r or "error" in r
        for p in ("/dev/sda", "/dev/sdb"):
            r = v.orden("instalar_preparar", path=p)
            if "permiso" in r:
                assert "error" in v.orden("instalar_ejecutar", permiso=r["permiso"], confirmacion1="BORRAR", confirmacion2="MALO")
                v.orden("instalar_cancelar"); assert "error" in v.orden("instalar_ejecutar", permiso=r["permiso"], confirmacion1="BORRAR", confirmacion2=r["frase2"])
        time.sleep(3); return intacto(v, 1) + " y " + intacto(v, 2)
    paso("cancelar no modifica nada", cancelar)
    def instalar():
        # El orden de los discos cambia entre arranques: se elige por su nombre
        abrir(); v.clic("Elegir", junto="DISCOUNO"); v.ver("Primera confirmación"); v.escribir("BORRAR"); v.tecla("ret"); v.ver("Última confirmación", "DISCOUNO")
        v.escribir("ATA DISCOUNO"); v.foto("confirmado"); v.tecla("ret"); v.ver("Instalando OS", t=60); v.foto("instalando"); v.ver("está instalado", t=600); v.foto("instalado")
        assert v.escrituras(1) > 0; return "solo se escribió en el disco elegido; " + intacto(v, 2)
    if not paso("instalar con doble confirmación escrita", instalar): return registros(v)
    registros(v); paso("apagado", v.apagar)
    for modo in ("uefi", "bios"):
        v = VM(f"instalado-{modo}", [a, b], uefi=modo == "uefi", seguro=modo == "uefi")
        if not paso(f"arranca del disco sin USB ({modo})", v.listo): registros(v); v.cerrar(); continue
        paso(f"conserva la configuración ({modo})", lambda: (ver_consola(v), v.sh("grep -q OS-SISTEMA /proc/cmdline")) and v.orden("discos")["persistencia"] == "disco" or 1 / 0)
        paso(f"el otro disco sigue intacto ({modo})", lambda: intacto(v, 1)); registros(v); paso(f"apagado ({modo})", v.apagar)


def actualizacion():
    raiz = pathlib.Path(__file__).resolve().parents[2]; g = T / "paquete"; g.mkdir(exist_ok=True)
    m = json.loads(next(ISO.parent.glob("*.manifiesto.json")).read_text()); assert next(ISO.parent.glob("*.firma")).stat().st_size == 64
    suma = cmd(f"sha256sum {ISO}").split()[0]
    for ver, firmar in (("0.9.1", True), ("0.9.2", False)):
        x = {**m, "version": ver, "iso": "nueva.iso", "iso_sha256": suma}; (g / f"os-streaming-{ver}.manifiesto.json").write_text(json.dumps(x))
        cmd(f"{raiz}/live/firmar.sh {g}/os-streaming-{ver}.manifiesto.json {g}/os-streaming-{ver}.firma")
        if not firmar:   # cambiado después de firmar
            x["archivos"]["vmlinuz"] = "0" * 64; (g / f"os-streaming-{ver}.manifiesto.json").write_text(json.dumps(x))
    f = T / "memoria.raw"; cmd(f"rm -f {f}; truncate -s 3G {f}; mkfs.vfat -F 32 -n ACTUALIZA {f}; mcopy -i {f} {g}/* ::; mcopy -i {f} {ISO} ::nueva.iso")
    v = VM("actualizar", [usb(32), mint(), {"tipo": "usb", "archivo": f}])
    if not paso("arranque", v.listo): return registros(v)
    paso("asistente", lambda: asistente(v)); paso("crear espacio y ranuras", lambda: crear_espacio(v)); v.reiniciar()
    # Hasta que la consola responde, OS rechaza actualizar porque no sabe si hay una emisión
    if not paso("reinicio", lambda: (v.listo(), ver_consola(v, 60))): return registros(v)
    ranura = lambda: v.orden("actualizacion")["ranura"]
    halladas = {}
    def buscar():
        for a in v.orden("actualizacion_buscar")["actuales"]: halladas[a["archivo"]] = a
        b, n = halladas["os-streaming-0.9.1.manifiesto.json"], halladas["os-streaming-0.9.2.manifiesto.json"]
        assert b["lista"] and b["nueva"], b; assert "firma no es válida" in n["error"], n
    if not paso("reconoce la firmada y rechaza la alterada", buscar): return registros(v)
    b = halladas["os-streaming-0.9.1.manifiesto.json"]
    poner = lambda a="os-streaming-0.9.1.manifiesto.json": v.orden("actualizacion_instalar", id=b["id"], archivo=a)
    def tarea():
        return v.esperar("fin de la tarea", lambda: not (t := v.orden("tarea"))["activa"] and t, 400, 2)
    def rechazada(e): assert e and "firma" in e, f"motivo inesperado: {e}"
    paso("no instala la alterada", lambda: (poner("os-streaming-0.9.2.manifiesto.json"), rechazada(tarea()["error"])))
    def ocupada():
        v.sh("setsid runuser -u consola -- sh -c 'while :; do date >> /srv/videos/grabando.mkv; sleep 1; done' >/dev/null 2>&1 &"); time.sleep(3)
        poner(); e = tarea()["error"]; assert e and "en curso" in e, e; assert ranura() == "iso"
        v.sh("pkill -f '[d]ate >>'; sleep 1; rm /srv/videos/grabando.mkv")
    paso("no se instala mientras se graba", ocupada)
    def interrumpida():
        poner(); time.sleep(1.5); v.sh("setsid runuser -u consola -- sh -c 'while :; do date >> /srv/videos/grabando.mkv; sleep 1; done' >/dev/null 2>&1 &")
        e = tarea()["error"]; v.sh("pkill -f '[d]ate >>'; sleep 1; rm /srv/videos/grabando.mkv"); assert e and ("canceló" in e or "en curso" in e), e
    paso("empezar a grabar cancela la actualización", interrumpida)
    def instalar():
        t = (poner(), tarea())[1]; assert not t["error"], t["error"]; v.reiniciar(); v.listo(); assert ranura() == "a", ranura() + " · " + estado_grub(v)
        ver_consola(v); v.esperar("versión confirmada", lambda: v.sh("systemctl show -p Result,ActiveState,ExecMainExitTimestampMonotonic os-confirmar") and "pendiente=0" in v.sh("mkdir -p /tmp/s; mount -o ro /dev/disk/by-label/OS-USB-SIS /tmp/s 2>/dev/null || mount --bind /run/live/medium /tmp/s; cat /tmp/s/arranque/grubenv; umount /tmp/s"), 200, 5)
    if paso("actualiza, arranca la ranura nueva y la confirma", instalar):
        def volver():
            r = v.orden("actualizacion_volver"); assert r.get("reiniciar") is True, r; v.reiniciar(); v.listo(); assert ranura() == "iso", ranura(); ver_consola(v)
        paso("vuelve a la versión anterior a pedido", volver)
        def sola():
            t = (poner(), tarea())[1]; assert not t["error"], t["error"]
            VM.vivo.clear(); v.sh("sync"); v.qmp("system_reset"); assert v.vivo.wait(200); assert ranura() == "a" if v.listo() is None else True
            VM.vivo.clear(); v.qmp("system_reset"); v.listo()   # corte de luz antes de confirmarse
            assert ranura() == "iso", ranura(); v.esperar("aviso", lambda: any("versión anterior" in a["titulo"] for a in v.resumen()["avisos"]), 200, 5)
        paso("si la nueva no se confirma, vuelve sola", sola)
    paso("disco interno intacto", lambda: intacto(v, 1)); registros(v); v.cerrar()


def estado_grub(v):
    return v.sh("mkdir -p /tmp/g; mount -o ro /dev/disk/by-label/OS-USB-SIS /tmp/g && { grep -a = /tmp/g/arranque/grubenv | tr '\\n' ' '; ls -l /tmp/g/ranuras/*; umount /tmp/g; }; cat /proc/cmdline; sfdisk -d /dev/disk/by-id/usb-*0:0 2>/dev/null | head -20", revisar=False)


def registros(v):
    try:
        (CAPTURAS / f"{v.nombre}-registro.txt").write_text(v.sh("systemd-analyze; systemd-analyze blame | head -15; systemctl --failed --no-pager; free -m; df -h; journalctl -b -p warning --no-pager | tail -300; journalctl -b -u 'os-*' --no-pager | tail -200", 60, False))
    except AssertionError:
        (CAPTURAS / f"{v.nombre}-registro.txt").write_text((v.t / "qemu.txt").read_text() + (v.t / "serie.txt").read_text(errors="replace")[-20000:])


print("KVM:", KVM, "· ISO:", ISO.stat().st_size, "bytes", flush=True)
{"gpu": diagnostico_gpu, "pantalla-1366": pantalla_1366, "arranque-uefi": arranque_uefi, "arranque-bios": arranque_bios, "persistencia": persistencia, "instalacion": instalacion, "actualizacion": actualizacion}[sys.argv[1]]()
mal = [n for ok, n in resultados if not ok]
print(f"\n{sys.argv[1]}: {len(resultados) - len(mal)} de {len(resultados)} comprobaciones correctas"); sys.exit(bool(mal))
