# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Juan Mathews Rebello Santos
"""O login do Discord por QR Code — o protocolo oficial de login remoto.

Como funciona (remote auth v=2 do Discord):
1. O app abre um WebSocket em wss://remote-auth-gateway.discord.gg/?v=2
   com Origin https://discord.com (sem origin o gateway responde 403).
2. Gera um par de chaves RSA-2048 e envia encoded_public_key (base64 do
   DER SubjectPublicKeyInfo) no init — sem campo nonce.
3. O servidor responde um nonce cifrado com OAEP-SHA256; o app devolve o
   proof dele: SHA-256 do nonce cru, em base64url sem padding.
4. O servidor devolve o fingerprint; o app monta o QR Code com
   https://discord.com/ra/<fingerprint> e mostra na janela nativa.
   (O fingerprint e o base64url do SHA-256 do DER da chave publica.)
5. O usuario escaneia o QR com o Discord do celular e confirma.
6. O servidor envia o ticket; o app troca o ticket pelo token em
   POST /api/v9/users/@me/remote-auth/login — a resposta vem com
   encrypted_token, decifrado com a chave privada (OAEP-SHA256).

SEM webview em nenhum momento: tudo e WebSocket + RSA + QR desenhado
na janela nativa (wx).
"""
import asyncio
import base64
import hashlib
import json
import logging
import threading

import wx

log = logging.getLogger("aurora_social.discord")

GATEWAY = "wss://remote-auth-gateway.discord.gg/?v=2"
URL_TICKET = "https://discord.com/api/v9/users/@me/remote-auth/login"


def gerar_chaves():
    """(privada, encoded_public_key) — RSA-2048; encoded = base64 do DER."""
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import rsa
    chave = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    der = chave.public_key().public_bytes(
        serialization.Encoding.DER,
        serialization.PublicFormat.SubjectPublicKeyInfo)
    return chave, base64.b64encode(der).decode("utf-8")


def _base64url_nopad(brutos: bytes) -> str:
    return base64.urlsafe_b64encode(brutos).decode("utf-8").rstrip("=")


def calcular_nonce_proof(nonce_b64: str, chave) -> str:
    """O proof do nonce (v=2): o Discord manda um nonce cifrado com a
    chave publica (OAEP-SHA256); o cliente decifra e devolve o SHA-256
    do nonce cru, em base64url sem padding."""
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.asymmetric import padding
    decifrado = chave.decrypt(
        base64.b64decode(nonce_b64),
        padding.OAEP(mgf=padding.MGF1(algorithm=hashes.SHA256()),
                     algorithm=hashes.SHA256(), label=None))
    return _base64url_nopad(hashlib.sha256(decifrado).digest())


def _digest_da_chave(publica_b64: str) -> str:
    """O fingerprint que o gateway deveria mandar: base64url do SHA-256
    do DER da chave publica (o cliente oficial confere; nos so logamos)."""
    return _base64url_nopad(hashlib.sha256(base64.b64decode(publica_b64)).digest())


def decifrar_payload(payload_b64: str, chave) -> str:
    """O payload do usuario cifrado com a chave publica -> texto."""
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.asymmetric import padding
    bruto = base64.b64decode(payload_b64)
    decifrado = chave.decrypt(bruto, padding.OAEP(
        mgf=padding.MGF1(algorithm=hashes.SHA256()),
        algorithm=hashes.SHA256(), label=None))
    return decifrado.decode("utf-8")


def gerar_qr_imagem(conteudo: str):
    """A imagem PNG do QR (bytes) para o conteudo; None sem a lib."""
    try:
        import qrcode
    except ImportError:
        return None
    import io
    qr = qrcode.QRCode(box_size=8, border=2)
    qr.add_data(conteudo)
    qr.make(fit=True)
    foto = qr.make_image(fill_color="black", back_color="white")
    buffer = io.BytesIO()
    foto.save(buffer, format="PNG")
    return buffer.getvalue()


class LoginQrDiscord:
    """A sessao de login por QR: roda o protocolo numa thread e avisa
    o dialogo por callbacks (a imagem do QR, o status, o token)."""

    def __init__(self, ao_qr, ao_status):
        self.ao_qr = ao_qr              # callback(imagem_png: bytes|None)
        self.ao_status = ao_status      # callback(texto: str)
        self.token = ""
        self._thread = threading.Thread(target=self._rodar, daemon=True,
                                        name="discord-qr-login")
        self._parar = threading.Event()
        self._thread.start()

    def cancelar(self):
        self._parar.set()

    def _rodar(self):
        try:
            asyncio.run(self._protocolo())
        except Exception as e:
            if not self._parar.is_set():
                log.exception("erro no login por QR do Discord")
                self.ao_status("Falhou o login por QR: %s. Cole o token "
                               "na outra aba." % e)

    async def _protocolo(self):
        import aiohttp
        chave, publica = gerar_chaves()
        digest_esperado = _digest_da_chave(publica)
        cabecalhos = {
            "User-Agent": ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                           "AppleWebKit/537.36 (KHTML, like Gecko) "
                           "Chrome/131.0.0.0 Safari/537.36"),
            "Accept-Language": "en-US,en;q=0.9",
        }
        async with aiohttp.ClientSession(headers=cabecalhos) as sessao:
            # O intervalo do heartbeat passa de 41 s, entao o timeout de
            # recebimento tem de ficar maior que ele — com 30 s o ack do
            # heartbeat chegava depois do timeout e matava a espera.
            async with sessao.ws_connect(
                    GATEWAY, origin="https://discord.com",
                    timeout=aiohttp.ClientWSTimeout(ws_receive=60)) as ws:
                oi = json.loads((await ws.receive()).data)
                intervalo = oi.get("heartbeat_interval", 41_250) / 1000.0
                tarefa = asyncio.create_task(
                    self._batendo(ws, intervalo))
                try:
                    await ws.send_json({"op": "init",
                                        "encoded_public_key": publica})
                    self.ao_status("Esperando o Discord...")

                    ticket = ""
                    while not self._parar.is_set():
                        pacote = await ws.receive()
                        if not isinstance(pacote.data, (str, bytes)):
                            # O fechamento do gateway chega com o codigo em
                            # .data como int/None — json.loads nesse valor
                            # estourava o "the JSON object must be str,
                            # bytes or bytearray, not int" que o usuario via.
                            raise RuntimeError(
                                "o gateway fechou a conexão (%s). "
                                "Toque em ESCANEAR QR de novo."
                                % pacote.data)
                        pacote = json.loads(pacote.data)
                        if isinstance(pacote, int):
                            # Resposta do heartbeat: o gateway devolve apenas
                            # o numero do ping ("42") — nao e um pacote de
                            # protocolo, segue o loop.
                            continue
                        op = pacote.get("op")
                        if op == "nonce_proof":
                            await ws.send_json({
                                "op": "nonce_proof",
                                "proof": calcular_nonce_proof(
                                    pacote["encrypted_nonce"], chave)})
                        elif op == "pending_remote_init":
                            if pacote["fingerprint"] != digest_esperado:
                                log.warning("QR: fingerprint divergente do "
                                            "digest da chave (%s)",
                                            pacote["fingerprint"])
                            else:
                                log.info("QR: fingerprint confere com a "
                                         "chave")
                            url = ("https://discord.com/ra/%s"
                                   % pacote["fingerprint"])
                            self.ao_qr(gerar_qr_imagem(url))
                            self.ao_status("Escaneie o QR Code com o "
                                           "aplicativo do Discord no "
                                           "celular e toque em Entrar.")
                        elif op == "pending_ticket":
                            try:
                                partes = decifrar_payload(
                                    pacote["encrypted_user_payload"],
                                    chave).split(":")
                                if len(partes) >= 4:
                                    log.info("QR: usuario %s confirmou "
                                             "(id %s)", partes[3], partes[0])
                            except Exception:
                                log.exception("QR: payload do usuario")
                            self.ao_status("Confirmado no celular. "
                                           "Entrando...")
                        elif op == "pending_login":
                            ticket = pacote.get("ticket", "")
                            break
                        elif op == "cancel":
                            self.ao_status("O login foi cancelado no "
                                           "celular. Toque em Escanear "
                                           "de novo.")
                            return
                    tarefa.cancel()
                    if not ticket:
                        return
                    await self._trocar_ticket_por_token(sessao, ticket,
                                                        chave)
                finally:
                    tarefa.cancel()

    async def _batendo(self, ws, intervalo):
        while True:
            await asyncio.sleep(intervalo)
            try:
                await ws.send_json({"op": "heartbeat"})
            except Exception:
                return

    async def _trocar_ticket_por_token(self, sessao, ticket, chave):
        self.ao_status("Obtendo o acesso da conta...")
        # Cabecalhos do cliente web de login: sem eles o motor de risco do
        # Discord pede captcha no login remoto (captcha_key/sitekey/rqdata).
        propriedades = json.dumps({
            "os": "Windows",
            "browser": "Chrome",
            "device": "",
            "system_locale": "pt-BR",
            "browser_version": "131.0.0.0",
            "browser_user_agent": ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                                   "AppleWebKit/537.36 (KHTML, like Gecko) "
                                   "Chrome/131.0.0.0 Safari/537.36"),
            "os_version": "10.0.0",
            "referrer": "https://discord.com/",
            "referring_domain": "discord.com",
            "referrer_current": "",
            "referring_domain_current": "",
            "release_channel": "stable",
            "client_build_number": 0,
            "client_event_source": None,
        }, separators=(",", ":"))
        cabecalhos = {
            "X-Super-Properties": base64.b64encode(
                propriedades.encode("utf-8")).decode("utf-8"),
            "X-Discord-Locale": "pt-BR",
            "X-Discord-Timezone": "America/Sao_Paulo",
            "Origin": "https://discord.com",
            "Referer": "https://discord.com/",
        }
        dados = {}
        token_cifrado = ""
        for base in ("https://discord.com/api/v9",
                     "https://discord.com/api/v10"):
            async with sessao.post(base + "/users/@me/remote-auth/login",
                                   json={"ticket": ticket},
                                   headers=cabecalhos) as resposta:
                dados = await resposta.json(content_type=None)
                if resposta.status != 200:
                    log.warning("QR: POST %s -> HTTP %s: %s", base,
                                resposta.status, str(dados)[:300])
            if isinstance(dados, dict):
                token_cifrado = dados.get("encrypted_token") or ""
                if token_cifrado:
                    break
                if "captcha_key" in dados:
                    log.warning("QR: o Discord pediu captcha na troca do "
                                "ticket (servico %s, sitekey %s, sessao %s, "
                                "rqdata %d bytes)",
                                dados.get("captcha_service"),
                                dados.get("captcha_sitekey"),
                                dados.get("captcha_session_id"),
                                len(str(dados.get("captcha_rqdata") or "")))
        if not token_cifrado:
            if isinstance(dados, dict) and "captcha_key" in dados:
                self.ao_status("O Discord pediu um captcha para liberar o "
                               "acesso. Cole o token na outra aba.")
            log.warning("QR: login sem token cifrado: %s", list(dados or {}))
            self.ao_status("O Discord nao devolveu o acesso. Cole o "
                           "token na outra aba.")
            return
        self.token = decifrar_payload(token_cifrado, chave)
        self.ao_status("Conectado! Carregando os servidores...")
        self.ao_qr(None)          # fecha o dialogo com sucesso
