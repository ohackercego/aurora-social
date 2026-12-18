# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Juan Mathews Rebello Santos
"""Motor de chamada do navegador, controlado pelo Aurora Social.

O Meet e o Teams não expõem mídia em API oficial: a chamada é a página real
deles, que faz áudio/vídeo por WebRTC. Aqui a página roda num Chrome real
com a janela FORA DA TELA (o usuário não vê) e os botões do Aurora falam com
ela pelo Chrome DevTools Protocol (CDP): o mesmo caminho que os projetos de
automação do Meet usam (procurar botões por aria-label e clicar).

Sem dependência nova: o websocket do CDP é feito com o `aiohttp` que o
projeto já usa, em uma thread própria deste motor.

Aviso de acessibilidade: quando a janela esconde, o áudio da chamada é o do
Chrome; o microfone e a saída seguem os padrões do sistema (configurados na
chamada). Se o Chrome não estiver instalado, cai no navegador padrão sem
controle de botões (só abre a página).
"""
import asyncio
import json
import logging
import os
import shutil
import subprocess
import threading
import time
import urllib.request

log = logging.getLogger("aurora_social.nucleo.chamada_navegador")

# Botões por aria-label/role do Meet e do Teams (o texto muda com o idioma):
# cada ação tenta vários marcadores, no português e no inglês.
BOTOES = {
    "microfone": ("microfone", "microphone", "mute", "unmute"),
    "camera": ("câmera", "camera"),
    "tela": ("apresentar", "share screen", "present"),
    "levantar_mao": ("levantar a mão", "raise hand", "lower hand", "abaixar a mão"),
    "chat": ("chat", "bate-papo"),
    "legendas": ("legendas", "captions"),
    "participantes": ("participantes", "people", "attendees"),
    "sair": ("sair da chamada", "leave call", "sair"),
}

AVISO_AUTOMACAO = (
    "A chamada roda no navegador, com a janela oculta e os botões "
    "controlados pelo Aurora Social. O Google e a Microsoft podem mudar os "
    "botões da página a qualquer momento; quando isso acontecer, a página "
    "continua aberta e você pode mostrá-la com o atalho de mostrar a janela."
)


def _chrome():
    """Caminho do Chrome/Edge instalado (o CDP precisa de um Chromium)."""
    candidatos = [
        r"C:\Program Files\Google\Chrome\Application\chrome.exe",
        r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
        r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
    ]
    for c in candidatos:
        if os.path.isfile(c):
            return c
    return shutil.which("chrome") or shutil.which("msedge") or ""


class MotorNavegador:
    """Uma chamada = um Chrome oculto + uma aba com o Meet/Teams."""

    def __init__(self, pasta_perfil="", porta=None):
        self.perfil = pasta_perfil or os.path.join(
            os.path.expanduser("~"), ".aurora_social", "chrome-chamada")
        self.porta = porta or 0
        self._proc = None
        self._loop = None
        self._thread = None
        self._ws = None
        self._sessao = None
        self._id_alvo = None
        self._proximo_id = 0
        self._pendentes = {}        # id do pedido -> future da resposta
        self._eventos = []          # eventos do CDP já recebidos
        self._lock = threading.Lock()

    # ------------------------------------------------------------ ciclo
    def abrir(self, url, timeout=25):
        """Sobe o Chrome oculto e abre [url]. Devolve True se o CDP conectou."""
        binario = _chrome()
        if not binario:
            log.warning("nenhum Chrome/Edge achado: abrindo no navegador padrão")
            import webbrowser
            webbrowser.open(url)
            return False
        import socket
        if not self.porta:
            with socket.socket() as s:
                s.bind(("127.0.0.1", 0))
                self.porta = s.getsockname()[1]
        os.makedirs(self.perfil, exist_ok=True)
        # Se a porta ja esta no ar (uma janela do Teams ja aberta), so conecta
        # nela: subir outro Chrome no mesmo perfil duplicaria a janela.
        ja_aberto = self._esperar_cdp(2)
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        if ja_aberto:
            # A janela existe, mas pode estar sem a aba do Teams (ou em
            # branco): abre a URL nela pela interface de abas do CDP.
            self._abrir_aba(url)
        else:
            args = [
                binario,
                "--remote-debugging-port=%d" % self.porta,
                "--user-data-dir=" + self.perfil,
                "--no-first-run", "--no-default-browser-check",
                # janela fora da tela: a chamada roda sem o usuário ver
                "--window-position=-32000,-32000",
                "--window-size=800,600",
                "--autoplay-policy=no-user-gesture-required",
                url,
            ]
            self._proc = subprocess.Popen(args, creationflags=flags,
                                         stdout=subprocess.DEVNULL,
                                         stderr=subprocess.DEVNULL)
        self._loop = asyncio.new_event_loop()
        self._thread = threading.Thread(target=self._loop.run_forever,
                                       name="chamada-cdp", daemon=True)
        self._thread.start()
        ok = ja_aberto or self._esperar_cdp(timeout)
        if ok:
            self.abaixar(url)
        return ok

    def _abrir_aba(self, url):
        """Abre [url] numa aba nova pela interface de abas do CDP (PUT)."""
        import urllib.parse
        try:
            req = urllib.request.Request(
                "http://127.0.0.1:%d/json/new?%s"
                % (self.porta, urllib.parse.quote(url, safe="")),
                method="PUT")
            urllib.request.urlopen(req, timeout=10).read()
            return True
        except Exception as exc:               # noqa: BLE001
            log.warning("CDP não abriu a aba: %s", exc)
            return False

    def _esperar_cdp(self, timeout):
        fim = time.time() + timeout
        while time.time() < fim:
            try:
                with urllib.request.urlopen(
                        "http://127.0.0.1:%d/json/version" % self.porta,
                        timeout=1) as r:
                    if json.loads(r.read().decode()):
                        return True
            except Exception:                  # noqa: BLE001
                time.sleep(0.4)
        return False

    def abaixar(self, url):
        """Escolhe a aba da chamada e conecta no websocket do CDP."""
        try:
            with urllib.request.urlopen(
                    "http://127.0.0.1:%d/json/list" % self.porta,
                    timeout=5) as r:
                abas = json.loads(r.read().decode())
        except Exception as exc:               # noqa: BLE001
            log.warning("CDP sem lista de abas: %s", exc)
            return False
        alvo = next((a for a in abas if a.get("type") == "page"), None)
        if alvo is None:
            return False
        self._id_alvo = alvo.get("id")
        futuro = asyncio.run_coroutine_threadsafe(
            self._conectar(alvo["webSocketDebuggerUrl"]), self._loop)
        try:
            return futuro.result(timeout=15)
        except Exception as exc:               # noqa: BLE001
            log.warning("CDP não conectou: %s", exc)
            return False

    async def _conectar(self, url):
        import aiohttp
        self._sessao = aiohttp.ClientSession()
        self._ws = await self._sessao.ws_connect(url, heartbeat=20)
        asyncio.ensure_future(self._ler())
        await self._enviar("Runtime.enable")
        await self._enviar("Page.enable")
        return True

    async def _ler(self):
        try:
            async for msg in self._ws:
                if msg.type.name != "TEXT":
                    continue
                try:
                    dados = json.loads(msg.data)
                except ValueError:
                    continue
                i = dados.get("id")
                futuro = self._pendentes.get(i) if i is not None else None
                if futuro is not None:
                    if not futuro.done():
                        futuro.set_result(dados.get("result"))
                else:
                    self._eventos.append(dados)
        except Exception:                      # noqa: BLE001
            pass

    async def _enviar(self, metodo, params=None):
        """Pede algo ao CDP e espera a resposta daquele id (via future).

        O await devolve o controle ao laço, então o _ler roda e resolve o
        future: é o websocket de ida e volta, sem travar a thread.
        """
        if self._ws is None:
            return None
        self._proximo_id += 1
        i = self._proximo_id
        futuro = asyncio.get_running_loop().create_future()
        self._pendentes[i] = futuro
        try:
            await self._ws.send_json({"id": i, "method": metodo,
                                      "params": params or {}})
            return await asyncio.wait_for(futuro, timeout=10)
        except asyncio.TimeoutError:
            log.warning("CDP %s sem resposta em 10s", metodo)
            return None
        finally:
            self._pendentes.pop(i, None)

    def executar_js(self, expressao, espera=10):
        """Roda JavaScript na aba da chamada e devolve o resultado."""
        if not self._ws or not self._loop:
            return None
        coro = self._enviar("Runtime.evaluate", {
            "expression": expressao, "returnByValue": True,
            "awaitPromise": True})
        try:
            resultado = asyncio.run_coroutine_threadsafe(
                coro, self._loop).result(timeout=espera)
        except Exception as exc:               # noqa: BLE001
            log.warning("JS na chamada falhou: %s", exc)
            return None
        if not resultado:
            return None
        return (resultado.get("result") or {}).get("value")

    # ------------------------------------------------- entrada de verdade
    def digitar_texto(self, texto, espera=10):
        """Digita no elemento em foco como um teclado de verdade.

        `Input.insertText` insere o texto no campo focado pelo mesmo caminho
        do teclado (não um evento JS), e é o que o Teams aceita.
        """
        if not self._ws or not self._loop:
            return False
        coro = self._enviar("Input.insertText", {"text": texto})
        try:
            return asyncio.run_coroutine_threadsafe(
                coro, self._loop).result(timeout=espera) is not None
        except Exception as exc:               # noqa: BLE001
            log.warning("insertText falhou: %s", exc)
            return False

    def pressionar_tecla(self, tecla="Enter", espera=10):
        """Pressiona uma tecla de verdade pelo CDP (keyDown + keyUp).

        O Teams ignora KeyboardEvent de JavaScript; a tecla pelo protocolo
        é o que um teclado físico manda.
        """
        if not self._ws or not self._loop:
            return False
        codigos = {"Enter": (13, "Enter", "\r"), "Escape": (27, "Escape", ""),
                   "Tab": (9, "Tab", "")}
        vk, code, texto = codigos.get(tecla, (13, tecla, ""))
        base = {"key": tecla, "code": code, "windowsVirtualKeyCode": vk,
                "nativeVirtualKeyCode": vk}

        async def enviar():
            await self._enviar("Input.dispatchKeyEvent",
                               dict(base, type="keyDown", text=texto or None))
            await self._enviar("Input.dispatchKeyEvent",
                               dict(base, type="keyUp"))
            return True

        try:
            return asyncio.run_coroutine_threadsafe(
                enviar(), self._loop).result(timeout=espera)
        except Exception as exc:               # noqa: BLE001
            log.warning("tecla %s falhou: %s", tecla, exc)
            return False

    # ------------------------------------------------------------ ações
    def clicar(self, acao):
        """Clica o botão da [acao] (microfone, tela, mão...) pelo aria-label."""
        marcadores = BOTOES.get(acao)
        if not marcadores:
            return False
        js = """
        (() => {
          const ms = %s.map(m => m.toLowerCase());
          const els = [...document.querySelectorAll(
              'button,[role=button],[aria-label],[data-tooltip]')];
          for (const el of els) {
            const rot = ((el.getAttribute('aria-label') || '') + ' ' +
                         (el.getAttribute('data-tooltip') || '') + ' ' +
                         (el.getAttribute('title') || '') + ' ' +
                         (el.textContent || '')).toLowerCase();
            if (ms.some(m => rot.includes(m))) { el.click(); return rot.trim(); }
          }
          return '';
        })()
        """ % (json.dumps(list(marcadores)),)
        return bool(self.executar_js(js))

    def estado_botoes(self):
        """Rótulos dos botões visíveis (para diagnóstico)."""
        js = """
        [...document.querySelectorAll('button[aria-label],[role=button][aria-label]')]
          .map(e => e.getAttribute('aria-label')).filter(Boolean).slice(0, 40)
        """
        return self.executar_js(js) or []

    def mostrar(self):
        """Traz a janela do Chrome de volta para a tela."""
        if self._proc is None:
            return
        js = """
        window.focus();
        document.title
        """
        self.executar_js(js)
        # reposiciona a janela do Chrome (CDP Browser.setWindowBounds)
        try:
            self.executar_js(
                "window.moveTo(80, 80); window.resizeTo(900, 700);")
        except Exception:                      # noqa: BLE001
            pass

    def fechar(self):
        try:
            if self._loop and self._ws:
                futuro = asyncio.run_coroutine_threadsafe(self._fechar_ws(),
                                                         self._loop)
                futuro.result(timeout=5)
        except Exception:                      # noqa: BLE001
            pass
        try:
            if self._proc and self._proc.poll() is None:
                self._proc.terminate()
                try:
                    self._proc.wait(timeout=4)
                except subprocess.TimeoutExpired:
                    self._proc.kill()
        except Exception:                      # noqa: BLE001
            pass
        try:
            if self._loop:
                self._loop.call_soon_threadsafe(self._loop.stop)
        except Exception:                      # noqa: BLE001
            pass

    async def _fechar_ws(self):
        if self._ws:
            await self._ws.close()
        if self._sessao:
            await self._sessao.close()
