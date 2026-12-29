"""Prepara un entorno aislado: ninguna prueba ejecuta órdenes reales del sistema."""
import os, pathlib, sys, tempfile
TMP = pathlib.Path(tempfile.mkdtemp(prefix="os-prueba-"))
os.environ.update(OS_ESTADO=str(TMP / "estado"), OS_CORRE=str(TMP / "corre"), OS_VIDEOS=str(TMP / "videos"),
                  OS_SOCKET=str(TMP / "corre/admin.sock"))
for d in ("estado", "corre", "videos"):
    (TMP / d).mkdir()
RAIZ = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(RAIZ / "sistema/usr/lib/os-streaming"))
sys.dont_write_bytecode = True
