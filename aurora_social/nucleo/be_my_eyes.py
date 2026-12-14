# SPDX-License-Identifier: GPL-3.0-or-later
"""Descrever uma imagem com o Be My Eyes (o aplicativo da Microsoft Store).

O Be My Eyes do Windows registra a abertura de imagens JPG e PNG. O Aurora Social
abre uma cópia temporária da imagem por essa associação e o próprio Be My Eyes
a descreve e fala. Nada é enviado por aqui: não há API nem chave, e a
resposta fica na janela do Be My Eyes."""
import logging
import os
import re
import shutil
import sys
import threading
import time

log = logging.getLogger(__name__)

PREFIXO = "be-my-eyes-"
APAGAR_DEPOIS = 10 * 60  # segundos: tempo de sobra para o Be My Eyes ler
LADO_MIN = 1280          # imagem pequena e ampliada ate aqui
MAX_AMPLIACAO = 4
DIRETAS = (".jpg", ".jpeg", ".png")


def classe_de_abrir():
    """O nome da classe de abertura de imagens que o Be My Eyes registra, ou
    "" quando ele nao esta instalado (ou nao e o Windows)."""
    if sys.platform != "win32":
        return ""
    try:
        import winreg
        raiz = r"Software\Classes"
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                            raiz + r"\.jpg\OpenWithProgids") as k:
            progids = set()
            i = 0
            while True:
                try:
                    progids.add(winreg.EnumValue(k, i)[0])
                    i += 1
                except OSError:
                    break
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, raiz) as k:
            i = 0
            while True:
                try:
                    nome = winreg.EnumKey(k, i)
                    i += 1
                except OSError:
                    break
                if not nome.startswith("AppX") or nome not in progids:
                    continue
                try:
                    with winreg.OpenKey(
                            winreg.HKEY_CURRENT_USER,
                            "%s\\%s\\Application" % (raiz, nome)) as a:
                        modelo = winreg.QueryValueEx(a, "AppUserModelID")[0]
                except OSError:
                    continue
                if str(modelo).startswith("BeMyEyes.BeMyEyes_"):
                    return nome
    except OSError:
        return ""
    except Exception:
        log.exception("procura do Be My Eyes")
    return ""


def instalado():
    return bool(classe_de_abrir())


def preparar(origem, pasta):
    """Copia a imagem para a pasta temporaria num formato que o Be My Eyes
    abre (JPG ou PNG). Imagem pequena e ampliada. Devolve o caminho."""
    os.makedirs(pasta, exist_ok=True)
    limpar_antigos(pasta)
    ext = os.path.splitext(origem)[1].lower()
    base = "%s%d-%s" % (PREFIXO, int(time.time() * 1000), os.urandom(2).hex())
    try:
        from PIL import Image
        with Image.open(origem) as im:
            im.seek(0)
            w, h = im.size
            lado = max(w, h)
            precisa = lado < LADO_MIN or ext not in DIRETAS
            if not precisa:
                destino = os.path.join(pasta, base + ext)
                shutil.copyfile(origem, destino)
                return destino
            if lado < LADO_MIN:
                f = min(MAX_AMPLIACAO, LADO_MIN / lado)
                im = im.convert("RGBA" if im.mode in ("RGBA", "LA", "P")
                                else "RGB").resize(
                    (max(2, round(w * f)), max(2, round(h * f))),
                    Image.LANCZOS)
            if im.mode in ("RGBA", "LA", "P"):
                im = im.convert("RGBA")
                fundo = Image.new("RGB", im.size, (255, 255, 255))
                fundo.paste(im, mask=im.split()[3])
                im = fundo
            else:
                im = im.convert("RGB")
            destino = os.path.join(pasta, base + ".jpg")
            im.save(destino, "JPEG", quality=92)
            return destino
    except Exception:
        log.exception("preparo da imagem para o Be My Eyes")
        if ext in DIRETAS:
            destino = os.path.join(pasta, base + ext)
            shutil.copyfile(origem, destino)
            return destino
        raise


def limpar_antigos(pasta):
    try:
        agora = time.time()
        for nome in os.listdir(pasta):
            if not nome.startswith(PREFIXO):
                continue
            c = os.path.join(pasta, nome)
            try:
                if agora - os.path.getmtime(c) > APAGAR_DEPOIS:
                    os.remove(c)
            except OSError:
                pass
    except OSError:
        pass


def apagar_depois(arquivo):
    def apagar():
        try:
            os.remove(arquivo)
        except OSError:
            pass
    t = threading.Timer(APAGAR_DEPOIS, apagar)
    t.daemon = True
    t.start()


# Le a janela do Be My Eyes pela automacao de interface do Windows (o
# PowerShell 5.1 que acompanha o sistema; nada a instalar). Imprime PRONTO
# depois de anotar o que a janela ja mostra (para nao confundir com uma
# conversa antiga) e, no fim, uma linha JSON {"texto": ...}.
_LEITOR = r'''
param([int]$Limite, [double]$Estavel, [int]$Fechar)
$ErrorActionPreference = "SilentlyContinue"
[Console]::OutputEncoding = New-Object System.Text.UTF8Encoding($false)
Add-Type -AssemblyName UIAutomationClient, UIAutomationTypes
$AE = [System.Windows.Automation.AutomationElement]
function Respostas {
    $r = @()
    $ids = @(Get-Process BeMyEyes | ForEach-Object { $_.Id })
    $raiz = $AE::RootElement
    foreach ($j in $raiz.FindAll("Children",
            [System.Windows.Automation.Condition]::TrueCondition)) {
        if ($ids -notcontains $j.Current.ProcessId) { continue }
        $tipo = [System.Windows.Automation.ControlType]::ListItem
        $c = New-Object System.Windows.Automation.PropertyCondition(
            $AE::ControlTypeProperty, $tipo)
        foreach ($e in $j.FindAll("Descendants", $c)) {
            if ($e.Current.Name -match "^.*?, Be My AI, (?s)(.*)$") {
                $r += ,@($j, $Matches[1].Trim())
            }
        }
    }
    return ,$r
}
# JSON so com ASCII (\uXXXX): a codificacao do console nao estraga os acentos
function Saida($t) {
    $j = @{ texto = $t } | ConvertTo-Json -Compress
    [regex]::Replace($j, "[^\x00-\x7F]", {
        param($m) ("\u{0:x4}" -f [int][char]$m.Value) })
}
$antes = @{}
foreach ($p in (Respostas)) { $antes[$p[1]] = 1 }
"PRONTO"
$fim = (Get-Date).AddSeconds($Limite)
$ultimo = ""; $desde = Get-Date; $janela = $null
while ((Get-Date) -lt $fim) {
    Start-Sleep -Milliseconds 700
    $novo = $null
    foreach ($p in (Respostas)) {
        if (-not $antes.ContainsKey($p[1]) -and $p[1].Length -gt 0) {
            $novo = $p
        }
    }
    if ($novo -eq $null) { continue }
    if ($novo[1] -ne $ultimo) { $ultimo = $novo[1]; $desde = Get-Date; continue }
    if (((Get-Date) - $desde).TotalSeconds -ge $Estavel) {
        if ($Fechar) {
            $w = $novo[0].GetCurrentPattern(
                [System.Windows.Automation.WindowPattern]::Pattern)
            $w.Close()
        }
        Saida $ultimo
        exit 0
    }
}
Saida ""
'''


def iniciar_leitura(limite=120, estavel=3.0, fechar=False):
    """Comeca a vigiar a janela do Be My Eyes. Devolve o processo, ja
    pronto (chame abrir() DEPOIS), ou None se nao puder. Depois, ler_resposta."""
    if sys.platform != "win32":
        return None
    import subprocess
    try:
        proc = subprocess.Popen(
            ["powershell.exe", "-NoProfile", "-NonInteractive",
             "-ExecutionPolicy", "Bypass", "-Command",
             "& ([scriptblock]::Create([Console]::In.ReadToEnd())) "
             "-Limite %d -Estavel %s -Fechar %d" % (
                 limite, str(estavel).replace(",", "."), 1 if fechar else 0)],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL, creationflags=0x08000000)  # sem janela
        proc.stdin.write(_LEITOR.encode("utf-8"))
        proc.stdin.close()
        pronto = proc.stdout.readline()
        if b"PRONTO" not in pronto:
            proc.kill()
            return None
        return proc
    except Exception:
        log.exception("leitura do Be My Eyes")
        return None


def ler_resposta(proc):
    """Espera a descricao terminar de aparecer. Devolve o texto ou ""."""
    import json
    try:
        saida = proc.stdout.read()
        proc.wait(timeout=5)
        for linha in saida.decode("utf-8", "replace").splitlines():
            linha = linha.strip()
            if linha.startswith("{"):
                texto = str(json.loads(linha).get("texto") or "").strip()
                # a janela junta os paragrafos sem espaco: "verde.A imagem"
                return re.sub(r"([.!?])(?=[A-ZÀ-ÝÇ])", r"\1 ", texto)
    except Exception:
        log.exception("leitura do Be My Eyes")
    return ""


def abrir(arquivo, classe=None):
    """Abre a imagem no Be My Eyes. True se o Windows aceitou."""
    classe = classe or classe_de_abrir()
    if not classe:
        raise FileNotFoundError("O Be My Eyes não está instalado.")
    import ctypes
    from ctypes import wintypes

    class SEI(ctypes.Structure):
        _fields_ = [
            ("cbSize", wintypes.DWORD), ("fMask", wintypes.ULONG),
            ("hwnd", wintypes.HWND), ("lpVerb", wintypes.LPCWSTR),
            ("lpFile", wintypes.LPCWSTR), ("lpParameters", wintypes.LPCWSTR),
            ("lpDirectory", wintypes.LPCWSTR), ("nShow", ctypes.c_int),
            ("hInstApp", wintypes.HINSTANCE), ("lpIDList", ctypes.c_void_p),
            ("lpClass", wintypes.LPCWSTR), ("hkeyClass", wintypes.HKEY),
            ("dwHotKey", wintypes.DWORD), ("hIcon", wintypes.HANDLE),
            ("hProcess", wintypes.HANDLE)]
    i = SEI()
    i.cbSize = ctypes.sizeof(SEI)
    i.fMask = 0x1  # SEE_MASK_CLASSNAME
    i.lpVerb = "open"
    i.lpFile = os.path.abspath(arquivo)  # caminho relativo o Windows recusa
    i.lpClass = classe
    i.nShow = 1
    return bool(ctypes.windll.shell32.ShellExecuteExW(ctypes.byref(i)))
