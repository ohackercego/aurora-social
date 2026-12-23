import ctypes, os, sys
# congelado (onefile): __file__ vive na pasta temporaria de extracao, entao o
# diretorio do executavel real e o primeiro lugar a procurar a lib
aqui = os.path.dirname(os.path.abspath(sys.executable if getattr(sys, "frozen", False) else __file__))
cand = [os.path.join(aqui, "libprism.so"),
        os.path.join(os.path.dirname(os.path.abspath(__file__)), "libprism.so"),
        os.path.expanduser("~/work/prism-linux-test/lib/libprism.so")]
caminho = next((c for c in cand if os.path.isfile(c)), None)
if caminho is None:
    print("SEM_LIB", flush=True); sys.exit(2)
lib = ctypes.CDLL(caminho, mode=ctypes.RTLD_GLOBAL)
class Cfg(ctypes.Structure):
    _fields_ = [("x", ctypes.c_ubyte*128)]
lib.prism_config_init.restype = Cfg; lib.prism_config_init.argtypes = []
lib.prism_init.restype = ctypes.c_void_p; lib.prism_init.argtypes = [ctypes.POINTER(Cfg)]
lib.prism_registry_create_best.restype = ctypes.c_void_p; lib.prism_registry_create_best.argtypes = [ctypes.c_void_p]
lib.prism_backend_initialize.restype = ctypes.c_int; lib.prism_backend_initialize.argtypes = [ctypes.c_void_p]
lib.prism_backend_speak.restype = ctypes.c_int; lib.prism_backend_speak.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_bool]
lib.prism_backend_stop.restype = ctypes.c_int; lib.prism_backend_stop.argtypes = [ctypes.c_void_p]
cfg = lib.prism_config_init()
ctx = lib.prism_init(ctypes.byref(cfg))
if not ctx:
    print("SEM_CTX", flush=True); sys.exit(3)
b = lib.prism_registry_create_best(ctx)
if not b:
    print("SEM_BACKEND", flush=True); sys.exit(4)
rc = lib.prism_backend_initialize(b)
print("INIT_RC", rc, flush=True)
# le comandos da stdin: linhas "FALAR\t<interromper 0/1>\t<texto>" ou "PARAR"/"SAIR"
import sys as _s
for linha in _s.stdin:
    linha = linha.rstrip("\n")
    if linha == "SAIR":
        break
    if linha == "PARAR":
        lib.prism_backend_stop(b)
        print("PARADO", flush=True)
        continue
    if linha.startswith("FALAR\t"):
        _, inter, texto = linha.split("\t", 2)
        rcs = lib.prism_backend_speak(b, texto.encode("utf-8"), inter == "1")
        print("FALOU", rcs, flush=True)
print("FIM", flush=True)
