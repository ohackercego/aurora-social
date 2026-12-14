# -*- mode: python ; coding: utf-8 -*-
# O programa (pasta com Aurora Social.exe). Gerado por ferramentas/empacotar.py.
import os
from PyInstaller.utils.hooks import collect_all, collect_submodules

RAIZ = os.path.abspath(os.path.join(SPECPATH, "..", ".."))

datas = [(os.path.join(RAIZ, "aurora_social", "ajuda"), "aurora_social/ajuda"),
         (os.path.join(RAIZ, "aurora_social", "sons"), "aurora_social/sons"),
         (os.path.join(RAIZ, "aurora_social", "imagens"), "aurora_social/imagens"),
         # o Signal fala com o Signal-Server pelo binario proprio (modulo
         # signal), junto com as DLLs que ele carrega (OpenSSL e runtime)
         (os.path.join(RAIZ, "aurora_social", "provedores", "bin",
                       "presage-bridge.exe"),
          "aurora_social/provedores/bin"),
         (os.path.join(RAIZ, "aurora_social", "provedores", "bin",
                       "libcrypto-4-x64.dll"),
          "aurora_social/provedores/bin"),
         (os.path.join(RAIZ, "aurora_social", "provedores", "bin",
                       "VCRUNTIME140.dll"),
          "aurora_social/provedores/bin")]
ICONE = os.path.join(RAIZ, "aurora_social", "imagens", "aurora_social.ico")
binaries = []
hiddenimports = []
hiddenimports += collect_submodules("telethon")
hiddenimports += collect_submodules("hachoir")
hiddenimports += collect_submodules("aurora_social")
for pacote in ("neonize", "magic", "pyzipper", "accessible_output2", "cv2",
               "emoji", "av", "livekit", "truststore",
               # fala pelo JAWS (objeto COM FreedomSci.JawsApi)
               "comtypes",
               # Windows Hello da protecao ao entrar
               "winrt"):
    d, b, h = collect_all(pacote)
    datas += d
    binaries += b
    hiddenimports += h
hiddenimports += collect_submodules(
    "Cryptodome", filter=lambda n: "SelfTest" not in n)
# os aplicativos de robo: o wx carrega estas DLLs sozinho, em tempo de execucao
hiddenimports.append("wx.html2")
import wx
# o wx carrega estas DLLs sozinho, em tempo de execucao; nem toda versao do
# wxPython traz todas (o build nao pode morrer por uma que falta)
_bin_wx = [os.path.join(os.path.dirname(wx.__file__), nome)
           for nome in ("WebView2Loader.dll",
                        "wxmsw333u_webview_vc140_x64.dll")]
binaries += [(caminho, "wx") for caminho in _bin_wx
             if os.path.exists(caminho)]

a = Analysis(
    [os.path.join(SPECPATH, "iniciar.py")],
    pathex=[RAIZ], binaries=binaries, datas=datas,
    hiddenimports=hiddenimports, hookspath=[], hooksconfig={},
    runtime_hooks=[], excludes=[],
    # arquivos soltos (nao um PYZ unico): o instalador separa por modulo
    noarchive=True, optimize=0)
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name="Aurora Social",
          debug=False, bootloader_ignore_signals=False, strip=False,
          upx=False, console=False, disable_windowed_traceback=False,
          icon=ICONE, version=os.environ.get("AURORA_SOCIAL_VERSAO"))
coll = COLLECT(exe, a.binaries, a.datas, strip=False, upx=False,
               upx_exclude=[], name="Aurora Social")
