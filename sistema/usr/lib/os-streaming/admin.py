"""Servicio de administrador: ejecuta únicamente las órdenes de ORDENES, pedidas por el panel."""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import grp, json, socket, struct, threading, traceback
import actualizador, audio, comun, discos, instalador, pantallas, red, sistema
from comun import CORRE, Fallo

SOCKET = CORRE / "admin.sock"
_exclusivo = threading.Lock()   # cambios de disco y de sistema: de uno en uno
_tarea = {"nombre": None, "activa": False, "hecho": 0, "total": 0, "error": None, "resultado": None}


def tarea_estado(_=None):
    return dict(_tarea)


def _lanzar(nombre, funcion, *args):
    if not _exclusivo.acquire(blocking=False):
        raise Fallo("Ya hay otra operación de disco en marcha.")
    _tarea.update(nombre=nombre, activa=True, hecho=0, total=0, error=None, resultado=None)

    def avance(hecho, total):
        _tarea.update(hecho=hecho, total=total)

    def correr():
        try:
            _tarea["resultado"] = funcion(*args, avance)
        except Fallo as e:
            _tarea["error"] = str(e)
        except Exception:
            traceback.print_exc()
            _tarea["error"] = "Error inesperado. La versión que estás usando no cambió."
        finally:
            _tarea["activa"] = False
            _exclusivo.release()
    threading.Thread(target=correr, daemon=True).start()
    return dict(_tarea)


def _a_solas(funcion):
    def f(datos):
        if not _exclusivo.acquire(blocking=False):
            raise Fallo("Hay una operación de disco en marcha. Espera a que termine.")
        try:
            return funcion(datos)
        finally:
            _exclusivo.release()
    return f


def _instalar_en_disco(datos):
    return _lanzar("instalar", instalador.instalar, instalador.comprobar(datos))


# Lista cerrada. Lo que no está aquí no se puede pedir.
ORDENES = {
    "opciones": sistema.opciones, "ajustar": sistema.ajustar, "asistente": sistema.asistente,
    "reiniciar": _a_solas(sistema.reiniciar), "apagar": _a_solas(sistema.apagar),
    "reiniciar_consola": sistema.reiniciar_consola, "reiniciar_pantalla": sistema.reiniciar_pantalla,
    "diagnostico": sistema.diagnostico,
    "red": red.estado, "wifi_buscar": red.buscar, "wifi_conectar": red.conectar, "wifi_olvidar": red.olvidar,
    "ethernet": red.ethernet, "camaras": lambda _: {"paquetes": red.camaras()},
    "audio": audio.estado, "audio_volumen": audio.volumen, "audio_silencio": audio.silencio,
    "audio_elegir": audio.elegir, "audio_probar": audio.probar,
    "pantallas": pantallas.estado, "pantalla_cambiar": pantallas.cambiar,
    "pantallas_reaplicar": lambda _: pantallas.reaplicar() or {},
    "discos": discos.listar, "video_elegir": _a_solas(discos.elegir_video),
    "persistencia_crear": _a_solas(discos.crear_persistencia),
    "actualizacion": lambda _: actualizador.situacion(), "actualizacion_buscar": _a_solas(actualizador.buscar),
    "actualizacion_instalar": lambda d: _lanzar("actualizar", actualizador.instalar, d),
    "actualizacion_volver": _a_solas(actualizador.volver),
    "instalar_discos": instalador.candidatos, "instalar_preparar": instalador.preparar,
    "instalar_cancelar": instalador.cancelar, "instalar_ejecutar": _instalar_en_disco,
    "tarea": tarea_estado,
}


def atender(con):
    with con:
        con.settimeout(10)
        _, uid, _ = struct.unpack("3i", con.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, 12))
        if uid not in (0, comun.UID_PANEL):
            return
        datos = b""
        try:
            while not datos.endswith(b"\n"):
                trozo = con.recv(65536)
                if not trozo or len(datos) > 65536:
                    return
                datos += trozo
            p = json.loads(datos)
            orden = ORDENES.get(p.get("orden")) if isinstance(p, dict) and isinstance(p.get("orden"), str) else None
            if not orden or not isinstance(p.get("datos", {}), dict):
                r = {"error": "Orden no permitida."}
            else:
                r = {"ok": orden(p.get("datos", {}))}
        except Fallo as e:
            r = {"error": str(e)}
        except (ValueError, OSError) as e:
            print("Petición no atendida:", type(e).__name__, flush=True)
            r = {"error": "No se pudo completar."}
        except Exception as e:
            # Solo el lugar del error: el contenido de la petición puede llevar claves
            t = traceback.extract_tb(e.__traceback__)[-1]
            print(f"Error interno {type(e).__name__} en {t.filename}:{t.lineno}", flush=True)
            r = {"error": "Error interno del sistema."}
        try:
            con.settimeout(10)
            con.sendall(json.dumps(r, ensure_ascii=False).encode() + b"\n")
        except OSError:
            pass


def servir():
    CORRE.mkdir(parents=True, exist_ok=True)
    SOCKET.unlink(missing_ok=True)
    s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    s.bind(str(SOCKET))
    os.chown(SOCKET, 0, grp.getgrnam("os-admin").gr_gid)
    os.chmod(SOCKET, 0o660)
    s.listen(32)
    while True:
        con, _ = s.accept()
        threading.Thread(target=atender, args=(con,), daemon=True).start()


def arranque():
    estado = comun.leer_estado()
    try:
        sistema.aplicar(estado)
    except (Fallo, OSError) as e:
        print("Ajustes no aplicados:", e, flush=True)
    discos.al_arrancar()


if __name__ == "__main__":
    os.umask(0o077)
    if "--arranque" in sys.argv:
        arranque()
    elif "--confirmar" in sys.argv:
        if sistema.confirmar_salud():
            actualizador.confirmar()
        else:
            print("El sistema no llegó a estar sano: no se confirma esta versión.", flush=True)
            sys.exit(1)
    else:
        servir()
