# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Juan Mathews Rebello Santos
"""O login do Discord por QR Code — o protocolo oficial de login remoto.

Como funciona (remote auth do Discord):
1. O app abre um WebSocket em wss://remote-auth-gateway.discord.gg/?v=2.
2. Gera um par de chaves RSA-2048 e envia a publica com um nonce.
3. O servidor responde um nonce cifrado; o app devolve o proof dele
   (SHA-256 dos primeiros 32 bytes XOR com o restante do nonce).
4. O servidor devolve o fingerprint; o app monta o QR Code com
   https://discord.com/ra/<fingerprint> e mostra na janela nativa.
5. O usuario escaneia o QR com o Discord do celular e confirma.
6. O servidor envia o ticket; o app troca o ticket pelo token na API
   de login do Discord e devolve o token ao dialogo.

SEM webview em nenhum momento: tudo e WebSocket + RSA + QR desenhado
na janela nativa (wx).
"""
import asyncio
import base64
import hashlib
import json
import logging
import threading
import uuid

import wx

log = logging.getLogger("aurora_social.discord")

GATEWAY = "wss://remote-auth-gateway.discord.gg/?v=2"
URL_TICKET = "https://discord.com/api/v9/auth/login"


def gerar_chaves():
    """(privada, publica em PEM) — RSA-2048 para o handshake."""
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import rsa
    chave = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    publica = chave.public_key().public_bytes(
        serialization.Encoding.PEM,
        serialization.PublicFormat.SubjectPublicKeyInfo)
    return chave, publica.decode("utf-8")


def calcular_proof(nonce_b64: str, chave) -> str:
    """O proof do nonce: o Discord manda um nonce cifrado com a chave
    publica; o cliente decifra, tira os primeiros 32 bytes, faz o
    SHA-256 deles e faz XOR byte a byte com os bytes seguintes do
    nonce decifrado, devolvendo em base64."""
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.asymmetric import padding
    bruto = base64.b64decode(nonce_b64)
    decifrado = chave.decrypt(bruto, padding.PKCS1v15())
    prefixo, resto = decifrado[:32], decifrado[32:]
    resumo = hashlib.sha256(prefixo).digest()
    prova = bytes(a ^ b for a, b in zip(resumo, resto))
    return base64.b64encode(prova).decode("utf-8")


def decifrar_payload(payload_b64: str, chave) -> str:
    """O payload do usuario cifrado com a chave publica -> JSON."""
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
        nonce = str(uuid.uuid4())
        cabecalhos = {
            "User-Agent": ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                           "AppleWebKit/537.36 (KHTML, like Gecko) "
                           "Chrome/131.0.0.0 Safari/537.36"),
            "Accept-Language": "en-US,en;q=0.9",
        }
        async with aiohttp.ClientSession(headers=cabecalhos) as sessao:
            async with sessao.ws_connect(
                    GATEWAY, origin="https://discord.com",
                    timeout=aiohttp.ClientWSTimeout(ws_receive=30)) as ws:
                oi = json.loads((await ws.receive()).data)
                intervalo = oi.get("heartbeat_interval", 30_000) / 1000.0
                tarefa = asyncio.create_task(
                    self._batendo(ws, intervalo))
                try:
                    await ws.send_json({"op": "init", "nonce": nonce,
                                        "public_key": publica})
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
                                "proof": calcular_proof(
                                    pacote["encrypted_nonce"], chave)})
                        elif op == "pending_remote_init":
                            url = ("https://discord.com/ra/%s"
                                   % pacote["fingerprint"])
                            self.ao_qr(gerar_qr_imagem(url))
                            self.ao_status("Escaneie o QR Code com o "
                                           "aplicativo do Discord no "
                                           "celular e toque em Entrar.")
                        elif op == "pending_ticket":
                            try:
                                dados = json.loads(decifrar_payload(
                                    pacote["encrypted_user_payload"],
                                    chave))
                                log.info("QR: usuario %s confirmou",
                                         dados.get("user_id"))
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
                    await self._trocar_ticket_por_token(sessao, ticket)
                finally:
                    tarefa.cancel()

    async def _batendo(self, ws, intervalo):
        while True:
            await asyncio.sleep(intervalo)
            try:
                await ws.send_json({"op": "heartbeat"})
            except Exception:
                return

    async def _trocar_ticket_por_token(self, sessao, ticket):
        self.ao_status("Obtendo o acesso da conta...")
        async with sessao.post(URL_TICKET,
                               json={"ticket": ticket}) as resposta:
            dados = await resposta.json(content_type=None)
        token = dados.get("token") or ""
        if not token:
            log.warning("QR: login sem token: %s", list(dados))
            self.ao_status("O Discord nao devolveu o acesso. Cole o "
                           "token na outra aba.")
            return
        self.token = token
        self.ao_status("Conectado! Carregando os servidores...")
        self.ao_qr(None)          # fecha o dialogo com sucesso
