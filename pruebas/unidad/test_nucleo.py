import base  # noqa: F401  (primero: prepara rutas)
import hashlib, json, subprocess, time, unittest
from unittest import mock
import actualizador, admin, codificador, comun, discos, instalador, panel, red, sistema
from comun import Fallo

GIB = 1024 ** 3
DISCO = dict(path="/dev/sda", nombre="sda", tamano=500 * GIB, solo_lectura=False, marca="ATA  Samsung SSD", serie="S1",
             externo=False, arranque=False, montado=False, partes=[])
LIBRE = {"responde": True, "transmitiendo": False, "grabando": False, "camaras": None, "ocupada": False}


def prohibido(*a, **k):
    raise AssertionError(f"orden real inesperada: {a}")


class Salud(unittest.TestCase):
    def test_503_tambien_dice_si_transmite(self):
        import http.server
        import threading

        class P(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                self.send_response(503); self.end_headers(); self.wfile.write(b'{"transmitiendo":true,"grabando":false}')

            def log_message(self, *_): pass
        s = http.server.HTTPServer(("127.0.0.1", 0), P); threading.Thread(target=s.handle_request, daemon=True).start()
        with mock.patch.object(comun, "SALUD", f"http://127.0.0.1:{s.server_port}/salud"), mock.patch.object(comun, "_archivo_creciendo", lambda: False):
            a = comun.actividad()
        s.server_close()
        self.assertEqual((a["responde"], a["transmitiendo"], a["ocupada"]), (False, True, True))


class Aislada(unittest.TestCase):
    def setUp(self):
        for m in (comun, actualizador, admin, discos, instalador, red, sistema):
            if hasattr(m, "ejecutar"):
                p = mock.patch.object(m, "ejecutar", prohibido); p.start(); self.addCleanup(p.stop)


class Instalador(Aislada):
    def preparar(self, disco=None):
        d = {**DISCO, **(disco or {})}
        for p in (mock.patch.object(discos, "listar", lambda *_: {"discos": [d]}), mock.patch.object(comun, "actividad", lambda: dict(LIBRE))):
            p.start(); self.addCleanup(p.stop)
        return d

    def test_doble_confirmacion(self):
        self.preparar()
        r = instalador.preparar({"path": "/dev/sda"})
        self.assertEqual((r["frase1"], r["frase2"]), ("BORRAR", "ATA SAMSUNG SSD"))
        bien = dict(permiso=r["permiso"], confirmacion1="BORRAR", confirmacion2="ATA Samsung SSD")
        for mala in ({"confirmacion1": "borrar"}, {"confirmacion2": "SAMSUNG"}, {"confirmacion2": ""}, {"permiso": "x"}, {"confirmacion1": None}):
            with self.assertRaises(Fallo):
                instalador.comprobar({**bien, **mala})
        self.assertEqual(instalador.comprobar(bien)["path"], "/dev/sda")
        with self.assertRaises(Fallo):          # el permiso es de un solo uso
            instalador.comprobar(bien)

    def test_cancelar_invalida(self):
        self.preparar()
        r = instalador.preparar({"path": "/dev/sda"}); instalador.cancelar()
        with self.assertRaises(Fallo):
            instalador.comprobar(dict(permiso=r["permiso"], confirmacion1="BORRAR", confirmacion2=r["frase2"]))

    def test_discos_prohibidos(self):
        for malo in ({"arranque": True}, {"montado": True}, {"solo_lectura": True}, {"tamano": 8 * GIB}):
            with self.subTest(malo):
                self.preparar(malo)
                with self.assertRaises(Fallo):
                    instalador.preparar({"path": "/dev/sda"})

    def test_disco_cambiado(self):
        d = self.preparar(); r = instalador.preparar({"path": "/dev/sda"}); d["serie"] = "OTRA"
        with self.assertRaises(Fallo):
            instalador.comprobar(dict(permiso=r["permiso"], confirmacion1="BORRAR", confirmacion2=r["frase2"]))


class Firmas(unittest.TestCase):
    def setUp(self):
        self.d = base.TMP / "llaves"; self.d.mkdir(exist_ok=True)
        k = self.d / "k.pem"
        subprocess.run(["openssl", "genpkey", "-algorithm", "ed25519", "-out", k], check=True, capture_output=True)
        subprocess.run(["openssl", "pkey", "-in", k, "-pubout", "-out", self.d / "k.pub"], check=True)
        self.m = json.dumps({"version": "0.2.0", "iso": "x.iso", "iso_sha256": "0", "archivos": {a: "0" for a in actualizador.ARCHIVOS}}).encode()
        (self.d / "m").write_bytes(self.m)
        subprocess.run(["openssl", "pkeyutl", "-sign", "-inkey", k, "-rawin", "-in", self.d / "m", "-out", self.d / "f"], check=True)
        real = lambda *o, **k: comun.ejecutar(*o, **k)
        for p in (mock.patch.object(actualizador, "CLAVE", self.d / "k.pub"), mock.patch.object(actualizador, "pathlib", mock.Mock(Path=lambda *_: base.TMP / "firma"))):
            p.start(); self.addCleanup(p.stop)

    def test_valida_y_alterada(self):
        f = (self.d / "f").read_bytes()
        self.assertEqual(actualizador.verificar(self.m, f)["version"], "0.2.0")
        with self.assertRaises(Fallo):
            actualizador.verificar(self.m.replace(b"0.2.0", b"0.3.0"), f)
        with self.assertRaises(Fallo):
            actualizador.verificar(self.m, bytes(64))

    def test_clave_publicada(self):
        self.assertIn("PUBLIC KEY", (base.RAIZ / "actualizacion.pub").read_text())


class Actualizar(Aislada):
    def test_entorno_grub(self):
        r = base.TMP / "grubenv"
        actualizador.escribir_entorno(r, {"ranura": "a", "anterior": "", "pendiente": "0"})
        self.assertEqual(r.stat().st_size, 1024)
        self.assertTrue(r.read_bytes().startswith(b"# GRUB Environment Block\n"))
        self.assertEqual(actualizador.leer_entorno(r), {"ranura": "a", "anterior": "", "pendiente": "0"})
        actualizador.escribir_entorno(r, {"ranura": "b"})
        self.assertEqual((r.stat().st_size, actualizador.leer_entorno(r)), (1024, {"ranura": "b"}))

    def test_se_cancela_si_empieza_a_transmitir(self):
        o = base.TMP / "grande"; o.write_bytes(bytes(80 * 1024 * 1024)); d = base.TMP / "destino"
        for ocupada in (True, None):
            with mock.patch.object(comun, "actividad", lambda: {"ocupada": ocupada}), self.assertRaises(Fallo):
                actualizador._copiar(o, d, lambda *_: None, 0, 1)
        with mock.patch.object(comun, "actividad", lambda: {"ocupada": False}):
            self.assertEqual(actualizador._copiar(o, d, lambda *_: None, 0, 1), hashlib.sha256(o.read_bytes()).hexdigest())

    def test_no_instala_ocupado_ni_sin_saberlo(self):
        for ocupada in (True, None):
            with mock.patch.object(comun, "actividad", lambda: {"ocupada": ocupada}), self.assertRaises(Fallo):
                actualizador.instalar({"archivo": "x", "id": "y"}, None)

    def test_versiones(self):
        self.assertLess(actualizador.numero("0.9.0"), actualizador.numero("0.10.0"))
        for v in ("1.0", "1.0.0; rm", "", None, "a.b.c"):
            with self.assertRaises(Fallo):
                actualizador.numero(v)


class Discos(Aislada):
    def test_interno_exige_permiso(self):
        parte = dict(id="abcd-1234", sirve=True, etiqueta="Mint", path="/dev/sda2")
        with mock.patch.object(discos, "listar", lambda *_: {"discos": [{**DISCO, "partes": [parte]}]}), mock.patch.object(comun, "actividad", lambda: dict(LIBRE)):
            for extra in ({}, {"acepto_interno": "si"}, {"acepto_interno": False}):
                with self.assertRaisesRegex(Fallo, "interno"):
                    discos.elegir_video({"tipo": "disco", "id": "abcd-1234", **extra})

    def test_id_malicioso(self):
        with mock.patch.object(comun, "actividad", lambda: dict(LIBRE)):
            for i in ("../../sda1", "a b", "", "$(x)", None):
                with self.assertRaises(Fallo):
                    discos.elegir_video({"tipo": "disco", "id": i})

    def test_persistencia_exige_palabra(self):
        with self.assertRaises(Fallo):
            discos.crear_persistencia({"confirmacion": "guardar"})


class Wifi(Aislada):
    def test_perfil_escapado(self):
        import configparser
        t = red.perfil_wifi("u", "Café; [x]\n".encode(), "Café; [x]?", " cla\\ve;con=cosas", "WPA2", False)
        c = configparser.RawConfigParser(); c.read_string(t)
        self.assertEqual(c["wifi"]["ssid"], "".join(f"{b};" for b in "Café; [x]\n".encode()))
        self.assertEqual(c["wifi-security"]["psk"], "\\scla\\\\ve;con=cosas")
        self.assertEqual(c["wifi-security"]["key-mgmt"], "wpa-psk")
        self.assertIn("key-mgmt=sae", red.perfil_wifi("u", b"x", "x", "12345678", "WPA3", False))

    def test_lista_y_bandas(self):
        texto = "*:43617361:2437 MHz:80:WPA2\n :43617361:5180 MHz:60:WPA2\n :4F747261:2412 MHz:30:\n ::2412 MHz:30:\n"
        with mock.patch.object(red, "ejecutar", lambda *a, **k: texto):
            r = red._redes()
        self.assertEqual([(x["ssid"], x["bandas"], x["en_uso"]) for x in r], [("Casa", ["2,4 GHz", "5 GHz"], True), ("Otra", ["2,4 GHz"], False)])
        self.assertEqual(r[0]["banda"], "2,4 GHz")

    def test_claves_invalidas(self):
        with mock.patch.object(red, "_redes", lambda *_: []), mock.patch.object(red, "_guardadas", lambda: []):
            for d in ({"ssid": "x", "clave": "corta"}, {"ssid": "x" * 33}, {"ssid": "x", "clave": "con\nsalto123"}, {"hex": "zz"}, {}):
                with self.assertRaises(Fallo):
                    red.conectar(d)


class Privacidad(unittest.TestCase):
    def test_diagnostico_sin_claves(self):
        t = sistema.ocultar("rtmp://a.rtmp.youtube.com/live2/ab12-cd34-ef56-gh78 psk=secreta1 srt://1.2.3.4:9001?passphrase=hola "
                            "clave: miclave stream live_123456789_AbCdEfGhIjKl fin")
        for secreto in ("ab12", "secreta1", "hola", "miclave", "AbCdEf", "1.2.3.4"):
            self.assertNotIn(secreto, t)
        self.assertTrue(t.endswith("fin"))

    def test_permisos(self):
        comun.escribir(base.TMP / "clave", "x")
        self.assertEqual((base.TMP / "clave").stat().st_mode & 0o777, 0o600)


class Avisos(unittest.TestCase):
    def avisos(self, **k):
        v = mock.Mock(consola={"responde": True}, sin_consola=time.monotonic(), camaras=[{"activa": False, "vista": 0, "corte": 0} for _ in range(4)],
                      red={"ip": "192.168.1.2", "wifi": None, "equipos": []}, discos={"libre": 50e9})
        for a, b in k.get("v", {}).items():
            setattr(v, a, b)
        e = {"asistente": True, "video": {"tipo": k.get("video", "disco")}}
        return [a["titulo"] for a in panel.avisos(v, e, k.get("temp"))]

    def test_casos(self):
        w = dict(ssid="Casa", banda="2,4 GHz", bandas=["2,4 GHz"], senal_uso=35)
        self.assertEqual(self.avisos(), [])
        self.assertEqual(self.avisos(v={"red": {"ip": "1", "wifi": w, "equipos": []}}), ["Este equipo está en Wi-Fi de 2,4 GHz", "Señal Wi-Fi débil", "Cámaras en 2,4 GHz"])
        self.assertEqual(self.avisos(v={"discos": {"libre": 3e9}}), ["Poco espacio para grabar"])
        self.assertEqual(self.avisos(v={"discos": {"libre": 5e8}}), ["Disco casi lleno"])
        self.assertEqual(self.avisos(v={"red": {"ip": None}}), ["Sin red"])
        self.assertEqual(self.avisos(temp=97), ["Equipo caliente: 97 °C"])
        self.assertEqual(self.avisos(video="memoria"), ["Las grabaciones están en memoria"])


class Codificador(unittest.TestCase):
    def test_decision(self):
        d = codificador.decidir
        self.assertEqual((d(200, {})["codificador"], d(200, {})["justo"], d(50, {})["justo"]), ("vah264enc", False, True))
        self.assertEqual(d(0, {"veryfast": 120})["preset"], "veryfast")
        self.assertEqual(d(20, {"veryfast": 60, "superfast": 95})["preset"], "superfast")
        lento = d(0, {"veryfast": 10, "superfast": 15, "ultrafast": 20})
        self.assertEqual((lento["codificador"], lento["preset"], lento["justo"]), ("x264enc", "ultrafast", True))
        for p in (d(200, {}), d(0, {"veryfast": 120}), lento, d(0, {})):    # nunca baja de 1080p30
            self.assertEqual((p["ancho"], p["alto"], p["fps"]), (1920, 1080, 30))

    def test_aviso_si_va_justo(self):
        with mock.patch.object(panel, "codificador", lambda: {"justo": True}):
            self.assertEqual(Avisos.avisos(self), ["Este equipo va justo para 1080p30"])


if __name__ == "__main__":
    unittest.main()
