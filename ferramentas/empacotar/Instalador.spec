# -*- mode: python ; coding: utf-8 -*-
# O instalador de um arquivo so (Aurora Social.exe das Releases), com o
# Aurora Social.zip dentro. Gerado por ferramentas/empacotar.py, que passa o zip
# em AURORA_SOCIAL_PACOTE.
import os

RAIZ = os.path.abspath(os.path.join(SPECPATH, "..", ".."))
PACOTE = os.environ["AURORA_SOCIAL_PACOTE"]

a = Analysis(
    [os.path.join(SPECPATH, "instalar.py")],
    pathex=[RAIZ], binaries=[],
    datas=[(PACOTE, "."),
           (os.path.join(RAIZ, "aurora_social", "ajuda"), "aurora_social/ajuda"),
           (os.path.join(RAIZ, "aurora_social", "imagens"), "aurora_social/imagens")],
    hiddenimports=["aurora_social.instalador", "aurora_social.interface.instalacao",
                   "aurora_social.interface.backup", "aurora_social.interface.guia",
                   "aurora_social.nucleo.instalacao",
                   "aurora_social.nucleo.atualizador", "aurora_social.nucleo.paginas",
                   "aurora_social.nucleo.copia_oficial",
                   "aurora_social.nucleo.backup", "pyzipper"],
    hookspath=[], hooksconfig={}, runtime_hooks=[],
    excludes=["telethon", "neonize", "cv2", "numpy", "soundfile", "sounddevice",
              "PIL", "emoji", "tkinter"],
    noarchive=False, optimize=0)
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, a.binaries, a.datas, [], name="Aurora Social",
          debug=False, bootloader_ignore_signals=False, strip=False,
          upx=False, runtime_tmpdir=None, console=False,
          disable_windowed_traceback=False,
          icon=os.path.join(RAIZ, "aurora_social", "imagens", "aurora_social.ico"),
          version=os.environ.get("AURORA_SOCIAL_VERSAO"))
