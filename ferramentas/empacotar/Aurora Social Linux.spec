# -*- mode: python ; coding: utf-8 -*-
# Versão Linux do spec do programa: só o que existe no Linux.
# (O spec do Windows fica em ferramentas/empacotar/Aurora Social.spec.)
import os

from PyInstaller.utils.hooks import collect_all, collect_submodules

RAIZ = os.path.abspath(os.path.join(SPECPATH, "..", ".."))

datas = [(os.path.join(RAIZ, "aurora_social", "ajuda"), "aurora_social/ajuda"),
         (os.path.join(RAIZ, "aurora_social", "sons"), "aurora_social/sons"),
         (os.path.join(RAIZ, "aurora_social", "imagens"), "aurora_social/imagens"),
         # Signal: o mesmo bridge do Windows, compilado para Linux (ELF).
         (os.path.join(RAIZ, "aurora_social", "provedores", "bin",
                       "presage-bridge"),
          "aurora_social/provedores/bin"),
         (os.path.join(RAIZ, "aurora_social", "provedores", "bin",
                       "libprism.so"),
          "aurora_social/provedores/bin"),
         # Worker isolado do Prism + libs irmaas (subprocesso, nao o wx):
         # sem elas o backend Orca/SpeechDispatcher nao carrega.
         (os.path.join(RAIZ, "aurora_social", "provedores", "bin",
                       "prism_worker.py"),
          "aurora_social/provedores/bin"),
         # o mesmo worker COMPILADO (binario avulso): no pacote
         # congelado e ele quem roda -- nunca o .py via sys.executable.
         (os.path.join(RAIZ, "aurora_social", "provedores", "bin",
                       "prism_worker"),
          "aurora_social/provedores/bin"),
         (os.path.join(RAIZ, "aurora_social", "provedores", "bin",
                       "libSRAL.so"),
          "aurora_social/provedores/bin"),
         (os.path.join(RAIZ, "aurora_social", "provedores", "bin",
                       "libSpeechCore.so"),
          "aurora_social/provedores/bin"),
         (os.path.join(RAIZ, "aurora_social", "provedores", "bin",
                       "libUniversalSpeech.so"),
          "aurora_social/provedores/bin"),
         (os.path.join(RAIZ, "aurora_social", "provedores", "bin",
                       "libtolk.so"),
          "aurora_social/provedores/bin"),
         # libmagic: o banco de assinaturas é lido por neonize/MediaType para
         # classificar a nota de voz; sem ele o upload sobe como documento e
         # o celular nao baixa/toca o audio.
         ("/usr/share/misc/magic.mgc", "magic/libmagic")]
# No Windows o spec embute o presage-bridge.exe, as DLLs do OpenSSL e as do
# Windows Hello/JAWS; no Linux o bridge e o ELF acima e a fala vai pelo
# Prism (SDK libprism.so, backend Orca/Speech Dispatcher).
ICONE = os.path.join(RAIZ, "aurora_social", "imagens", "aurora_social.ico")
binaries = []
hiddenimports = []
hiddenimports += collect_submodules("telethon")
hiddenimports += collect_submodules("aurora_social")
for pacote in ("neonize", "magic", "pyzipper", "cv2", "emoji", "av",
               "truststore", "pytgcalls", "discord", "livekit",
               "sounddevice", "soundcard"):
    try:
        d, b, h = collect_all(pacote)
    except Exception:
        continue
    datas += d
    binaries += b
    hiddenimports += h
# O motor da chamada do WhatsApp (Call*) mora na DLL do neonize; sem o
# collect_all dele a chamada nem aparece. O mesmo vale para o py-tgcalls
# (Telegram), o discord.py-self (voz do Discord) e o livekit (eco).
hiddenimports += collect_submodules("pytgcalls")
hiddenimports += collect_submodules("discord")
hiddenimports += collect_submodules("livekit")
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
