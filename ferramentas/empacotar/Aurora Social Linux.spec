# -*- mode: python ; coding: utf-8 -*-
# Versão Linux do spec do programa: só o que existe no Linux.
# (O spec do Windows fica em ferramentas/empacotar/Aurora Social.spec.)
import os

from PyInstaller.utils.hooks import collect_all, collect_submodules

RAIZ = os.path.abspath(os.path.join(SPECPATH, "..", ".."))

datas = [(os.path.join(RAIZ, "aurora_social", "ajuda"), "aurora_social/ajuda"),
         (os.path.join(RAIZ, "aurora_social", "sons"), "aurora_social/sons"),
         (os.path.join(RAIZ, "aurora_social", "imagens"), "aurora_social/imagens")]
# No Windows o spec embute o presage-bridge.exe, as DLLs do OpenSSL e as do
# Windows Hello/JAWS; nada disso existe no Linux (a fala vai pelo
# speech-dispatcher e o Signal usa o binário da sua própria instalação).
ICONE = os.path.join(RAIZ, "aurora_social", "imagens", "aurora_social.ico")
binaries = []
hiddenimports = []
hiddenimports += collect_submodules("telethon")
hiddenimports += collect_submodules("aurora_social")
for pacote in ("neonize", "magic", "pyzipper", "cv2", "emoji", "av",
               "truststore"):
    try:
        d, b, h = collect_all(pacote)
    except Exception:
        continue
    datas += d
    binaries += b
    hiddenimports += h
hiddenimports += collect_submodules(
    "Cryptodome", filter=lambda n: "SelfTest" not in n)
hiddenimports.append("wx.html2")

a = Analysis(
    [os.path.join(SPECPATH, "iniciar.py")],
    pathex=[RAIZ], binaries=binaries, datas=datas,
    hiddenimports=hiddenimports, hookspath=[], hooksconfig={},
    runtime_hooks=[], excludes=[],
    noarchive=True, optimize=0)
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True,
          name="aurora-social", debug=False, bootloader_ignore_signals=False,
          strip=False, upx=False, console=False)
coll = COLLECT(exe, a.binaries, a.datas, strip=False, upx=False,
               upx_exclude=[], name="aurora-social")
