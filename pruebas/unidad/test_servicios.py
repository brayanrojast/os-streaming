"""Panel y administrador reales hablando por HTTP y por el socket, con órdenes simuladas."""
import base
import http.client, json, os, pathlib, threading, unittest
from unittest import mock
import admin, comun, panel

PUERTO = 18801
panel.PUERTO, panel.ORIGEN = PUERTO, f"http://127.0.0.1:{PUERTO}"


class Servicios(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.pedidas = []
        falsas = {k: (lambda k: lambda d: cls.pedidas.append((k, d)) or {"hecho": k})(k) for k in admin.ORDENES}
        def rompe(_):
            raise RuntimeError("clave-secreta-123")
        falsas["diagnostico"] = rompe
        grupo = mock.Mock(gr_gid=os.getgid())
        for p in (mock.patch.object(admin, "ORDENES", falsas), mock.patch.object(admin.grp, "getgrnam", lambda _: grupo),
                  mock.patch.object(admin.os, "chown", lambda *_: None), mock.patch.object(comun, "UID_PANEL", os.getuid())):
            p.start(); cls.addClassCleanup(p.stop)
        threading.Thread(target=admin.servir, daemon=True).start()
        s = panel.Servidor(("127.0.0.1", PUERTO), panel.Peticion)
        threading.Thread(target=s.serve_forever, daemon=True).start(); cls.addClassCleanup(s.shutdown)
        cls.bien = {"Host": f"127.0.0.1:{PUERTO}", "Origin": panel.ORIGEN, "Content-Type": "application/json", "X-OS-Ficha": panel.FICHA}

    def pedir(self, metodo, ruta, cuerpo=None, **cab):
        c = http.client.HTTPConnection("127.0.0.1", PUERTO, timeout=10)
        c.request(metodo, ruta, cuerpo, cab); r = c.getresponse(); d = r.read(); c.close()
        return r, d

    def test_orden_normal(self):
        r, d = self.pedir("POST", "/api/orden", json.dumps({"orden": "red", "datos": {"a": 1}}), **self.bien)
        self.assertEqual((r.status, json.loads(d)), (200, {"ok": {"hecho": "red"}}))

    def test_orden_fuera_de_lista(self):
        for o in ("sh", "__import__", "", "ORDENES"):
            r, d = self.pedir("POST", "/api/orden", json.dumps({"orden": o}), **self.bien)
            self.assertEqual((r.status, json.loads(d)["error"]), (409, "Orden no permitida."))

    def test_otras_paginas_rechazadas(self):
        antes = len(self.pedidas); cuerpo = json.dumps({"orden": "apagar"})
        for cambio in ({"Origin": "http://127.0.0.1:8800"}, {"Origin": "https://malo.example"}, {"Origin": "null"}, {"Host": "malo.example"},
                       {"Host": f"localhost:{PUERTO}"}, {"X-OS-Ficha": "x"}, {"X-OS-Ficha": "ñ".encode("latin1").decode("latin1")},
                       {"Content-Type": "text/plain"}, {"Sec-Fetch-Site": "same-site"}, {"Sec-Fetch-Site": "cross-site"}):
            with self.subTest(cambio):
                self.assertEqual(self.pedir("POST", "/api/orden", cuerpo, **{**self.bien, **cambio})[0].status, 403)
        sin = {k: v for k, v in self.bien.items() if k != "Origin"}
        self.assertEqual(self.pedir("POST", "/api/orden", cuerpo, **sin)[0].status, 403)
        self.assertEqual(self.pedir("GET", "/", **{"Host": "malo.example"})[0].status, 403)
        self.assertEqual(self.pedir("GET", "/", **{"Sec-Fetch-Site": "same-site"})[0].status, 403)
        self.assertEqual(len(self.pedidas), antes)

    def test_archivos_y_cabeceras(self):
        h = {"Host": self.bien["Host"]}
        r, d = self.pedir("GET", "/", **h)
        self.assertIn(panel.FICHA.encode(), d); self.assertIn("frame-ancestors 'none'", r.getheader("Content-Security-Policy"))
        for ruta in ("/../panel.py", "/web/app.js", "/%2e%2e/admin.py", "/api/otra"):
            self.assertEqual(self.pedir("GET", ruta, **h)[0].status, 404)
        self.assertEqual(json.loads(self.pedir("GET", "/salud", **h)[1]), {"estado": "ok", "pantalla": False})
        d = json.loads(self.pedir("GET", "/api/resumen", **h)[1])
        self.assertFalse(d["asistente"])

    def test_error_interno_no_filtra(self):
        with mock.patch("builtins.print") as p:
            r, d = self.pedir("POST", "/api/orden", json.dumps({"orden": "diagnostico"}), **self.bien)
        self.assertEqual(r.status, 409); self.assertNotIn(b"secreta", d); self.assertNotIn("secreta", str(p.call_args_list))

    def test_cuerpo_enorme(self):
        self.assertEqual(self.pedir("POST", "/api/orden", "x" * 40000, **self.bien)[0].status, 403)

    def test_enlaces_iphone(self):
        import urllib.parse as u
        l = u.parse_qs(u.urlparse(panel.enlace_iphone("larix", "192.168.1.9", 2, None)).query)
        self.assertEqual((l["conn[][url]"], l["enc[vid][res]"]), (["srt://192.168.1.9:9002"], ["1920x1080"]))
        m = json.loads(u.unquote(panel.enlace_iphone("moblin", "192.168.1.9", 4, None).split("?", 1)[1]))
        self.assertEqual(m["streams"][0]["url"], "srt://192.168.1.9:9004")

    def test_socket_rechaza_otro_usuario(self):
        import socket
        with mock.patch.object(comun, "UID_PANEL", 99999), mock.patch.object(admin.struct, "unpack", lambda *_: (1, 1234, 1)):
            s = socket.socket(socket.AF_UNIX); s.connect(os.environ["OS_SOCKET"])
            try:
                s.sendall(b'{"orden":"red"}\n')
                self.assertEqual(s.recv(100), b"")
            except (ConnectionResetError, BrokenPipeError):   # también es un rechazo: cerró antes de leer
                pass
            finally:
                s.close()


if __name__ == "__main__":
    unittest.main()
