# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Juan Mathews Rebello Santos
"""Provedor Signal usando o binário presage-bridge (baseado em whisperfish/presage)."""

import json
import logging
import os
import subprocess
import threading
import time
from pathlib import Path

from aurora_social.nucleo import eventos as ev
from aurora_social.nucleo import modelos
from aurora_social.nucleo.modelos import Conversa, Mensagem
from aurora_social.midia import armazem
from aurora_social.provedores.base import ErroMidia, DownloadCancelado, Provedor

log = logging.getLogger("aurora_social.provedores.signal")


def _hex_normalizado(valor):
    """O bridge espera HEX; extras gravadas antes do fix guardaram base64.

    Aceita as duas formas: se for hex par, devolve igual; senão decodifica
    base64 e devolve hex. Sem isso o bridge recebia base64 no campo hex,
    decifrava lixo e o Signal recusava com
    "attachment sha256 checksum did not match".
    """
    import base64 as _b64
    v = (valor or "").strip()
    if not v:
        return ""
    if len(v) % 2 == 0 and all(c in "0123456789abcdefABCDEF" for c in v):
        return v.lower()
    try:
        return _b64.b64decode(v + "=" * (-len(v) % 4), validate=False).hex()
    except Exception:
        return v


def _extensao_por_conteudo(caminho):
    """Corrige a extensão pelo conteúdo real do arquivo.

    A voz do Signal vem em AAC (ADTS), não em ogg/opus: com o nome .ogg o
    tocador recusa. Lê os primeiros bytes e renomeia quando reconhece.
    """
    try:
        with open(caminho, "rb") as f:
            ini = f.read(12)
    except OSError:
        return caminho
    ext = ""
    if ini.startswith(b"OggS"):
        ext = ".ogg"
    elif ini[:2] in (b"\xff\xf1", b"\xff\xf9", b"\xff\xfb", b"\xff\xf3"):
        ext = ".aac" if ini[1] in (0xF1, 0xF9) else ".mp3"
    elif ini[4:8] == b"ftyp":
        ext = ".m4a"
    elif ini.startswith(b"ID3"):
        ext = ".mp3"
    elif ini.startswith(b"RIFF") and ini[8:12] == b"WAVE":
        ext = ".wav"
    if not ext:
        return caminho
    base, velha = os.path.splitext(caminho)
    if velha.lower() == ext:
        return caminho
    novo = base + ext
    try:
        os.replace(caminho, novo)
    except OSError:
        return caminho
    return novo


def _encontrar_binario():
    """Localiza o presage-bridge empacotado ou compilado, em qualquer sistema.

    No Windows o binário é `presage-bridge.exe`; no Linux é `presage-bridge`
    (sem extensão). A lista mantém os dois nomes para usar o bundle correto
    de cada plataforma.
    """
    base = Path(__file__).resolve().parent
    nomes = (["presage-bridge.exe", "presage-bridge"] if os.name == "nt"
             else ["presage-bridge", "presage-bridge.exe"])
    raiz = Path(__file__).resolve().parents[3]
    candidatos = []
    for nome in nomes:
        candidatos += [
            base / "bin" / nome,
            base / nome,
            raiz / "presage" / "target" / "release" / nome,
            raiz / "presage" / "target" / "debug" / nome,
        ]
    for c in candidatos:
        if c.is_file():
            return str(c)
    # fallback: deixa o erro de processo dizer qual binário faltou
    return nomes[0]


class ProvedorSignal(Provedor):
    """Implementação do protocolo Signal via presage-bridge (JSON-lines)."""

    PODE_REAGIR = True

    def __init__(self, conta, barramento, banco, pedir=None, pasta_sessoes=""):
        super().__init__(conta, barramento, banco, pedir)
        self.pasta_sessoes = pasta_sessoes or "."
        self._proc = None
        self._thread_leitura = None
        self._lock_escrita = threading.Lock()
        self._rodando = False
        self._contatos = []
        self._grupos = []
        # aci/uuid -> nome conhecido (agenda do Signal + membros de grupo)
        self._nomes = {}
        self._resposta_download = {"ev": None, "payload": None}
        self._meu_uuid = ""
        self._ultimo_destino = {}

    def _enviar_cmd(self, payload):
        proc = self._proc
        if not proc or proc.poll() is not None or not proc.stdin:
            return False
        linha = json.dumps(payload, ensure_ascii=False) + "\n"
        with self._lock_escrita:
            try:
                proc.stdin.write(linha)
                proc.stdin.flush()
                return True
            except OSError as exc:
                log.warning("erro ao enviar comando ao presage-bridge: %s", exc)
                return False

    def iniciar(self):
        if self._rodando:
            return
        os.makedirs(self.pasta_sessoes, exist_ok=True)
        # um banco por conta: o presage guarda as credenciais do dispositivo
        db_path = os.path.join(self.pasta_sessoes,
                               "signal-%s.db3" % self.conta.id)
        binario = _encontrar_binario()
        log.info("iniciando presage-bridge: %s --db %s", binario, db_path)

        creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        try:
            self._proc = subprocess.Popen(
                [binario, "--db", db_path],
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                encoding="utf-8",
                bufsize=1,
                creationflags=creationflags,
            )
        except OSError as exc:
            log.error("falha ao iniciar presage-bridge: %s", exc)
            self.barramento.publicar(ev.EstadoConta(self.conta.id, ev.ERRO, str(exc)))
            return

        self._rodando = True
        self._thread_leitura = threading.Thread(
            target=self._loop_leitura,
            name=f"signal-{self.conta.id}",
            daemon=True,
        )
        self._thread_leitura.start()
        if self._proc and self._proc.stderr:
            threading.Thread(target=self._loop_stderr, daemon=True).start()
        self._enviar_cmd({"cmd": "status"})

    def parar(self):
        self._rodando = False
        proc = self._proc
        self._proc = None
        if proc and proc.poll() is None:
            try:
                proc.terminate()
                proc.wait(timeout=3)
            except Exception:
                proc.kill()

    def _loop_stderr(self):
        proc = self._proc
        if not proc or not proc.stderr:
            return
        try:
            for linha in proc.stderr:
                if linha.strip():
                    log.info("bridge stderr: %s", linha.strip()[:300])
        except Exception:
            pass

    def _loop_leitura(self):
        proc = self._proc
        if not proc or not proc.stdout:
            return
        try:
            for linha in proc.stdout:
                if not self._rodando:
                    break
                linha = linha.strip()
                if not linha:
                    continue
                try:
                    evento = json.loads(linha)
                except json.JSONDecodeError:
                    log.debug("saída não-JSON do bridge: %s", linha)
                    continue
                self._tratar_evento(evento)
        except Exception:
            # o bridge morreu ou o pipe quebrou no meio da leitura: sem isto
            # a exceção sobe na thread e derruba o processo inteiro
            if self._rodando:
                log.exception("leitura do presage-bridge interrompida")
        log.info("leitura do presage-bridge encerrada (bridge saiu ou parou)")
        if self._rodando:
            self.barramento.publicar(ev.EstadoConta(
                self.conta.id, ev.PRECISA_LOGIN, "bridge encerrado"))

    def _tratar_evento(self, evento):
        tipo = evento.get("event")
        pend = getattr(self, "_resposta_download", None)
        if tipo in ("attachment_saved", "error") and pend and pend.get("ev") \
                and not pend["ev"].is_set():
            pend["payload"] = evento
            pend["ev"].set()
            return
        if tipo == "status":
            if evento.get("uuid"):
                self._meu_uuid = evento["uuid"]
            if evento.get("registered"):
                uuid = evento.get("uuid", "")
                self.barramento.publicar(ev.EstadoConta(self.conta.id, ev.CONECTADA))
                self.barramento.publicar(ev.ContaPronta(self.conta.id, uuid or "Signal", ""))
                self._enviar_cmd({"cmd": "start_receive"})
                self.atualizar_conversas()
            else:
                self._enviar_cmd({"cmd": "link_device", "device_name": "Aurora Social"})
        elif tipo == "qr":
            url = evento.get("url", "")
            log.info("QR Code Signal gerado para conta %s", self.conta.id)
            self.barramento.publicar(ev.QrPareamento(self.conta.id, url))
        elif tipo == "linked":
            uuid = evento.get("uuid", "")
            self._meu_uuid = uuid
            self.barramento.publicar(ev.EstadoConta(self.conta.id, ev.CONECTADA))
            self.barramento.publicar(ev.ContaPronta(self.conta.id, uuid or "Signal", ""))
            self._enviar_cmd({"cmd": "start_receive"})
            self.atualizar_conversas()
            # link-and-sync: pede o archive de historico que o celular preparou
            # no pareamento (se o celular suportou). Sem isso, so chegam
            # mensagens novas a partir do pareamento.
            self._hist_recipientes = {}
            self._hist_chats = {}
            self._hist_pendentes = []
            self._hist_recebidos = 0
            self._hist_salvos = 0
            self._enviar_cmd({"cmd": "import_history", "timeout_secs": 600})
        elif tipo == "contacts":
            self._contatos = evento.get("items", [])
            self._guardar_contatos(self._contatos)
            self._publicar_conversas()
        elif tipo == "groups":
            self._grupos = evento.get("items", []) or []
            for g in self._grupos:
                for m in g.get("membros") or []:
                    aci = (m.get("aci") or "").strip().lower()
                    nome = (m.get("nome") or "").strip()
                    if aci and nome and nome != m.get("aci"):
                        self._nomes[aci] = nome
            self._consertar_autores()
            self._publicar_conversas()
        elif tipo == "history_recipient":
            # mapa recipient_id -> dados (usado pelos history_item)
            if not hasattr(self, "_hist_recipientes"):
                self._hist_recipientes = {}
                self._hist_chats = {}
            self._hist_recipientes[evento.get("id")] = {
                "aci": evento.get("aci"),
                "e164": evento.get("e164"),
                "grupo": evento.get("grupo_master_key_hex"),
                "nome": evento.get("nome") or "",
            }
            aci = (evento.get("aci") or "").strip().lower()
            nome = (evento.get("nome") or "").strip()
            if aci and nome:
                self._nomes[aci] = nome
        elif tipo == "history_chat":
            self._hist_chats[evento.get("id")] = evento.get("recipient_id")
            # o archive nao garante a ordem: o frame do chat pode vir DEPOIS
            # das mensagens dele. Guardadas antes, eram DESCARTADAS (relato
            # de 10/12: faltavam mensagens de alguns dias nos grupos).
            pendentes = getattr(self, "_hist_pendentes", None)
            if pendentes:
                ficam = []
                for ev_item in pendentes:
                    if ev_item.get("chat_id") == evento.get("id"):
                        self._hist_item(ev_item)
                    else:
                        ficam.append(ev_item)
                self._hist_pendentes = ficam
        elif tipo == "history_item":
            if self._hist_chats.get(evento.get("chat_id")) is None:
                if not hasattr(self, "_hist_pendentes"):
                    self._hist_pendentes = []
                self._hist_pendentes.append(evento)
                return
            self._hist_item(evento)
        elif tipo == "history_status":
            log.info("historico Signal: %s %s", evento.get("fase"),
                     evento.get("detalhe") or "")
        elif tipo == "history_done":
            n = evento.get("itens", 0)
            # o que sobrou na espera do frame do chat: tenta de novo agora
            pendentes = getattr(self, "_hist_pendentes", [])
            for ev_item in list(pendentes):
                if self._hist_chats.get(ev_item.get("chat_id")) is not None:
                    self._hist_item(ev_item)
                    pendentes.remove(ev_item)
            if pendentes:
                log.warning("historico: %d mensagens sem conversa (%s)",
                            len(pendentes),
                            sorted({e.get("chat_id") for e in pendentes}))
            self._hist_pendentes = []
            if evento.get("erro"):
                log.warning("historico Signal falhou: %s", evento["erro"])
            else:
                log.info("historico Signal importado: %s itens (recebidos %s, "
                         "salvos %s)", n,
                         getattr(self, "_hist_recebidos", n),
                         getattr(self, "_hist_salvos", 0))
            try:
                self.banco.salvar_conversas([])
            except Exception:
                pass
            self.atualizar_conversas()
        elif tipo == "message":
            cid = evento.get("group_key_hex") or evento.get("sender", "")
            ts = int(evento.get("timestamp", 0)) // 1000
            sinc = bool(evento.get("is_sync", False))
            log.info("mensagem recebida: conversa=%s autor=%s sinc=%s txt=%r",
                     (cid or "")[:16], (evento.get("sender") or "")[:12],
                     sinc, (evento.get("body") or "")[:40])
            # mensagens sincronizadas de outro dispositivo meu (enviadas do
            # Aurora Social mesmo) ja entram pelo evento "sent": sem elas aqui
            # aparecem duplicadas na conversa
            if sinc and evento.get("sender", "") == self._meu_uuid:
                corpo_sync = (evento.get("body") or "").strip()
                if not corpo_sync and not evento.get("attachments"):
                    return  # sync de protocolo (sem conteudo)
                # mensagem minha enviada de OUTRO aparelho (celular): tem que
                # aparecer aqui. Se veio do Aurora Social mesmo, o texto ja existe
                # (evento sent) - dedup por texto+conversa nos ultimos 10min
                # (o relogio do celular pode diferir do daqui).
                # Midia sem legenda tem texto vazio: comparar por texto
                # casaria dois audios diferentes e o segundo era DESCARTADO
                # (relato de 10/12: audio mandado do celular nao aparecia).
                if corpo_sync:
                    recentes = self.banco.mensagens(self.conta.id, cid,
                                                    limite=40)
                    ts_limite = float(ts) - 600
                    for existente in recentes:
                        if (existente.minha
                                and (existente.texto or "").strip() == corpo_sync
                                and float(existente.data) >= ts_limite):
                            log.info("sync meu duplicado do sent local: ignorado")
                            return
                else:
                    ja = None
                    try:
                        ja = self.banco.mensagem(
                            self.conta.id, cid,
                            str(evento.get("timestamp", "")))
                    except Exception:
                        ja = None
                    if ja is not None:
                        log.info("sync de midia ja guardada: ignorado")
                        return
                # veio do proprio Aurora Social: e a confirmacao do envio local
                confirmacao_local = bool(
                    self._ultimo_destino.get("texto", "").strip() == corpo_sync
                    and self._ultimo_destino.get("conversa_id") == cid)
                if confirmacao_local:
                    log.info("sync confirmou o envio local: %s", corpo_sync[:30])
                else:
                    log.info("mensagem minha de outro aparelho: registrando")
                sinc = True  # minha=True no Mensagem abaixo
            else:
                confirmacao_local = False
            # a pessoa apagou a mensagem no celular (ou em outro aparelho)
            alvo_apagada = evento.get("delete_target")
            if alvo_apagada:
                self.barramento.publicar(ev.MensagemApagadaNoCelular(
                    self.conta.id, cid, str(alvo_apagada)))
                return
            # reacao de outro aparelho/pessoa: atualiza a mensagem alvo
            reacao = evento.get("reaction")
            if reacao:
                alvo = str(reacao.get("target_timestamp", 0))
                emoji = "" if reacao.get("remove") else reacao.get("emoji", "")
                msg_alvo = self.banco.mensagem(self.conta.id, cid, alvo)
                if msg_alvo is not None:
                    quem_id = (evento.get("sender", "") or "").strip()
                    minha = bool(quem_id and self._meu_uuid and
                                 quem_id.lower() == self._meu_uuid.lower())
                    quem = "Você" if minha else self._nome_por_aci(quem_id)
                    reacoes = [y for y in modelos.extras_de(msg_alvo)["reacoes"]
                               if (y.get("id") or "").lower() != quem_id.lower()]
                    if emoji:
                        reacoes.append({"id": quem_id, "quem": quem,
                                        "emoji": emoji, "minha": minha})
                    modelos.atualizar_extras(msg_alvo, reacoes=reacoes)
                    self.banco.salvar_mensagens([msg_alvo])
                    self.barramento.publicar(ev.MensagemAtualizada(
                        self.conta.id, cid, msg_alvo, "reacao", quem, emoji))
                return
            # anexos: foto/voz/audio/documento pelo content_type
            anexos = evento.get("attachments") or []
            # evento sem conteúdo nem anexo (recibo, digitação, protocolo):
            # não vira mensagem vazia na conversa (era o que enchia a
            # conversa fantasma a cada 2 minutos)
            if not (evento.get("body") or "").strip() and not anexos:
                log.info("Signal: evento sem conteúdo ignorado (conversa=%s)",
                         (cid or "")[:16])
                return
            tipo = modelos.TEXTO
            nome_arquivo = ""
            if anexos:
                a = anexos[0]
                ct = (a.get("content_type") or "").lower()
                nome_arquivo = a.get("file_name") or ""
                # o flag de nota de voz vem no evento (voice: true)
                if a.get("voice"):
                    tipo = modelos.VOZ
                elif "image" in ct:
                    tipo = modelos.FOTO
                elif "voice" in ct:
                    tipo = modelos.VOZ
                elif "audio" in ct:
                    tipo = modelos.AUDIO
                else:
                    tipo = modelos.DOCUMENTO
            extras_midia = ""
            if anexos:
                a = anexos[0]
                extras_midia = json.dumps({
                    "cdn_id": a.get("cdn_id"),
                    "cdn_key": a.get("cdn_key"),
                    "cdn_number": a.get("cdn_number"),
                    "key_hex": _hex_normalizado(a.get("key_b64", "")),
                    "digest_hex": _hex_normalizado(a.get("digest_b64", "")),
                    "size": a.get("size", 0),
                    "file_name": a.get("file_name"),
                    "content_type": a.get("content_type", ""),
                }, ensure_ascii=False)
            autor_exibicao = self._nome_por_aci(evento.get("sender", ""))
            msg = Mensagem(
                conta_id=self.conta.id,
                conversa_id=cid,
                id=str(evento.get("timestamp", "")),
                autor=autor_exibicao,
                remetente=(evento.get("sender", "") or ""),
                minha=sinc,
                data=float(ts),
                tipo=tipo,
                texto=evento.get("body") or "",
                nome_arquivo=nome_arquivo,
                tamanho=int(anexos[0].get("size", 0)) if anexos else 0,
                extras=extras_midia,
                resposta_a=(str(evento.get("quote_timestamp"))
                            if evento.get("quote_timestamp") else ""),
            )
            conv = Conversa(conta_id=self.conta.id, id=cid,
                            nome=self._nome_da_conversa(cid), servico="signal",
                            tipo="grupo" if len(cid) == 64 else "privada",
                            data=float(ts))
            if not msg.minha:
                conv.nao_lidas += 1
            self.banco.salvar_conversas([conv])
            self.banco.salvar_mensagens([msg])
            self.barramento.publicar(ev.MensagemNova(
                msg, conversa=conv, silenciosa=confirmacao_local,
                enviada_daqui=confirmacao_local))
        elif tipo == "sent":
            # confirmacao do bridge: a mensagem enviada pelo Aurora Social saiu.
            ts = evento.get("timestamp", 0)
            pendente = getattr(self, "_pendente_anexo", None)
            if pendente:
                self._pendente_anexo = None
                msg = Mensagem(
                    conta_id=self.conta.id,
                    conversa_id=pendente["conversa_id"],
                    id=str(ts),
                    autor=self.conta.id,
                    minha=True,
                    data=float(ts) / 1000.0,
                    tipo=pendente["tipo"],
                    texto=pendente["legenda"],
                    segundos=pendente["segundos"],
                    nome_arquivo=pendente["nome"],
                    tamanho=pendente["tamanho"],
                )
                if msg.conversa_id:
                    conv = Conversa(
                        conta_id=self.conta.id, id=msg.conversa_id,
                        nome=self._nome_da_conversa(msg.conversa_id),
                        servico="signal",
                        tipo="grupo" if len(msg.conversa_id) == 64 else "privada",
                        data=float(ts) / 1000.0)
                    self.banco.salvar_conversas([conv])
                    self.banco.salvar_mensagens([msg])
                    if pendente.get("caminho"):
                        try:
                            guardado = armazem.guardar_enviada(
                                msg, pendente["caminho"],
                                mover=pendente.get("temporario", False))
                            self.banco.registrar_midia(
                                msg.conta_id, msg.conversa_id, msg.id,
                                msg.tipo, guardado,
                                os.path.getsize(guardado), time.time())
                        except Exception:
                            log.exception("guardar midia enviada")
                    self.barramento.publicar(ev.MensagemNova(
                        msg, conversa=conv, enviada_daqui=True))
                return
            # sem pendencia (ex.: reacao): nao inventa mensagem de texto
            if not self._ultimo_destino.get("texto"):
                return
            # a sincronia do celular pode chegar antes do "sent": nesse caso
            # a mensagem ja esta guardada e nao se cria outra igual
            if self._ja_guardada(self._ultimo_destino.get("conversa_id", ""),
                                 self._ultimo_destino.get("texto", "")):
                log.info("sent: mensagem ja veio pelo sync; sem duplicar")
                return
            msg = Mensagem(
                conta_id=self.conta.id,
                conversa_id=self._ultimo_destino.get("conversa_id", ""),
                id=str(ts),
                autor=self.conta.id,
                minha=True,
                data=float(ts) / 1000.0,
                tipo=modelos.TEXTO,
                texto=self._ultimo_destino.get("texto", ""),
                resposta_a=self._ultimo_destino.get("resposta_a", ""),
            )
            if msg.conversa_id:
                conv = Conversa(
                    conta_id=self.conta.id, id=msg.conversa_id,
                    nome=self._nome_da_conversa(msg.conversa_id),
                    servico="signal",
                    tipo="grupo" if len(msg.conversa_id) == 64 else "privada",
                    data=float(ts) / 1000.0)
                self.banco.salvar_conversas([conv])
                self.banco.salvar_mensagens([msg])
                # enviada_daqui=True: a janela tira o "enviando" e fala
                # "Enviado: <texto>" (mesmo fluxo do WhatsApp/Telegram)
                self.barramento.publicar(ev.MensagemNova(
                    msg, conversa=conv, enviada_daqui=True))
        elif tipo == "error":
            mensagem = evento.get("message", "")
            log.warning("erro presage-bridge: %s", mensagem)
            pend = getattr(self, "_pendente_anexo", None)
            if pend and mensagem.startswith(("send_attachment",
                                             "upload_attachment")):
                self._pendente_anexo = None
                self.barramento.publicar(ev.EnvioFalhou(
                    self.conta.id, pend["conversa_id"], pend["nome"],
                    mensagem, devolver_texto=False, tipo=pend["tipo"],
                    nome_arquivo=pend["nome"]))
            # o QR do Signal expira em ~60 s (libsignal não o renova sozinho);
            # quando o link falha por expiração, pede um QR novo imediatamente
            if "link failed" in mensagem and not evento.get("registered"):
                log.info("QR expirou - pedindo novo link_device")
                self._enviar_cmd({"cmd": "link_device",
                                  "device_name": "Aurora Social"})

    def _publicar_conversas(self):
        # a lista vem da agenda/grupos, mas o "data" (ultima mensagem), as nao
        # lidas e a fixacao sao do banco: sem isso a conversa do grupo voltava
        # com data 0 e caia para o fim da lista mesmo tendo a mensagem mais
        # recente (relato de 10/12)
        salvas = {}
        try:
            salvas = {c.id: c for c in self.banco.conversas(self.conta.id)}
        except Exception:
            salvas = {}

        def com_salvas(cid, nome, tipo):
            antiga = salvas.get(cid)
            return Conversa(
                conta_id=self.conta.id, id=cid, nome=nome, servico="signal",
                tipo=tipo,
                data=antiga.data if antiga else 0.0,
                nao_lidas=antiga.nao_lidas if antiga else 0,
                fixada=antiga.fixada if antiga else False,
                silenciada_ate=antiga.silenciada_ate if antiga else 0.0,
                lidas_ate=antiga.lidas_ate if antiga else 0)

        conversas = []
        for c in self._contatos:
            uid = c["uuid"]
            conversas.append(com_salvas(
                uid, c.get("name") or c.get("phone") or uid, "privada"))
        for g in self._grupos:
            conversas.append(com_salvas(
                g["key_hex"], g.get("title") or g["key_hex"], "grupo"))
        self.barramento.publicar(ev.ConversasAtualizadas(self.conta.id, conversas))

    def atualizar_conversas(self):
        self._enviar_cmd({"cmd": "list_contacts"})
        self._enviar_cmd({"cmd": "list_groups"})

    def carregar_mensagens(self, conversa_id, limite=50):
        self.barramento.publicar(ev.MensagensCarregadas(self.conta.id, conversa_id, []))

    def _hist_item(self, evento):
        """Salva uma mensagem vinda do archive de historico no banco."""
        self._hist_recebidos = getattr(self, "_hist_recebidos", 0) + 1
        try:
            chat_id = evento.get("chat_id")
            rid = self._hist_chats.get(chat_id)
            dest = self._hist_recipientes.get(rid, {})
            cid = dest.get("grupo") or dest.get("aci") or ""
            if not cid:
                log.info("historico: item sem conversa (chat %s)", chat_id)
                return
            ts_ms = int(evento.get("date_sent", 0))
            texto = evento.get("texto") or ""
            anexos = evento.get("anexos") or []
            tipo = modelos.TEXTO
            nome_arquivo = ""
            extras = ""
            if anexos:
                a = anexos[0]
                ct = (a.get("content_type") or "").lower()
                nome_arquivo = a.get("file_name") or ""
                if a.get("voice") or "voice" in ct:
                    tipo = modelos.VOZ
                elif "audio" in ct:
                    tipo = modelos.AUDIO
                elif "image" in ct:
                    tipo = modelos.FOTO
                else:
                    tipo = modelos.DOCUMENTO
                if tipo in (modelos.VOZ, modelos.AUDIO) and \
                        nome_arquivo.startswith("voz-"):
                    nome_arquivo = ""
                extras = json.dumps({
                    "cdn_id": a.get("cdn_id"),
                    "cdn_key": a.get("cdn_key"),
                    "cdn_number": a.get("cdn_number"),
                    "key_hex": _hex_normalizado(a.get("key_b64", "")),
                    "digest_hex": _hex_normalizado(a.get("digest_b64", "")),
                    "size": a.get("size", 0),
                    "file_name": a.get("file_name"),
                    "content_type": a.get("content_type", ""),
                }, ensure_ascii=False)
            if not texto and not anexos:
                return
            eh_grupo = bool(dest.get("grupo"))
            autor = ""
            remetente = ""
            if not evento.get("outgoing"):
                aid = evento.get("author_id")
                remetente = (self._hist_recipientes.get(aid, {}).get("aci")
                             or dest.get("aci") or "")
                autor = self._nome_por_aci(remetente)
            msg = Mensagem(
                conta_id=self.conta.id,
                conversa_id=cid,
                id=str(ts_ms),
                autor=autor,
                remetente=remetente,
                minha=bool(evento.get("outgoing")),
                data=ts_ms / 1000.0,
                tipo=tipo,
                texto=texto,
                nome_arquivo=nome_arquivo,
                tamanho=int(anexos[0].get("size", 0)) if anexos else 0,
                extras=extras,
                resposta_a=(str(evento.get("quote_timestamp"))
                            if evento.get("quote_timestamp") else ""),
            )
            self.banco.salvar_conversas([
                Conversa(conta_id=self.conta.id, id=cid,
                         nome=dest.get("nome") or cid, servico="signal",
                         tipo="grupo" if eh_grupo else "privada",
                         data=ts_ms / 1000.0)])
            self.banco.salvar_mensagens([msg])
            self._hist_salvos = getattr(self, "_hist_salvos", 0) + 1
        except Exception:
            log.exception("falha ao importar item de historico")

    def _ja_guardada(self, conversa_id, texto, janela=600.0):
        """True se a mensagem (minha, mesmo texto) ja esta no banco — a
        sincronia do celular pode chegar antes da confirmacao do bridge."""
        alvo = (texto or "").strip()
        if not conversa_id or not alvo:
            return False
        try:
            recentes = self.banco.mensagens(self.conta.id, conversa_id,
                                            limite=40)
        except Exception:
            return False
        agora = time.time()
        for x in recentes:
            if (x.minha and (x.texto or "").strip() == alvo
                    and abs(agora - float(x.data)) <= janela):
                return True
        return False

    def _nome_da_conversa(self, cid):
        """Título do grupo ou nome do contato; o id cru só se nada souber."""
        alvo = (cid or "").lower()
        for g in self._grupos:
            if (g.get("key_hex") or "").lower() == alvo:
                return g.get("title") or cid
        if cid and len(cid) != 64:
            return self._nome_por_aci(cid)
        return cid

    def _nome_por_aci(self, aci):
        """Nome de exibição de um ACI: agenda do Aurora Social, agenda do Signal
        (contatos e membros de grupo) ou o próprio ACI se nada souber."""
        a = (aci or "").strip()
        if not a:
            return ""
        try:
            nome = self.banco.nome_de_contato(self.conta.id, a)
        except Exception:
            nome = ""
        return nome or self._nomes.get(a.lower()) or a

    def _consertar_autores(self):
        """Nas mensagens já gravadas, troca o ACI cru pelo nome (grupos)."""
        try:
            contatos = self.banco.contatos(self.conta.id)
        except Exception:
            return
        pares = {uid: nome for (_c, uid, nome, _t) in contatos if uid and nome}
        pares.update(self._nomes)
        mudou = 0
        for uid, nome in pares.items():
            try:
                mudou += self.banco.renomear_autor_por_id(self.conta.id, uid,
                                                          nome)
                mudou += self.banco.renomear_conversa_por_id(self.conta.id,
                                                             uid, nome)
            except Exception:
                log.exception("renomear autor %s", uid)
        if mudou:
            log.info("autores corrigidos nas mensagens guardadas: %s", mudou)

    def _guardar_contatos(self, contatos):
        """Grava na agenda do Aurora Social os nomes que o Signal já conhece.

        Não sobrescreve nome que a pessoa tenha posto à mão e respeita a
        lista de contatos removidos. Sem isso, quem não está na agenda
        aparece como UUID cru na conversa e nas menções.
        """
        try:
            removidos = set(self.banco.contatos_removidos(self.conta.id))
        except Exception:
            removidos = set()
        for c in contatos or []:
            uid = (c.get("uuid") or "").strip()
            nome = (c.get("name") or "").strip()
            if not uid or not nome:
                continue
            self._nomes[uid.lower()] = nome
            if uid in removidos:
                continue
            try:
                if not self.banco.nome_de_contato(self.conta.id, uid):
                    self.banco.salvar_contato(self.conta.id, uid, nome,
                                              c.get("phone") or "")
            except Exception:
                log.exception("contato do Signal nao salvo: %s", uid)
        self._consertar_autores()

    def nome_de_participante(self, participante_id):
        """Nome de quem aparece num recibo ou como autor no grupo."""
        p = (participante_id or "").strip()
        if not p:
            return ""
        try:
            nome = self.banco.nome_de_contato(self.conta.id, p)
        except Exception:
            nome = ""
        if nome:
            return nome
        return self._nomes.get(p.lower(), "")

    def detalhes_do_grupo(self, conversa_id):
        """Membros do grupo (com nome) para as menções com @ e detalhes."""
        alvo = (conversa_id or "").lower()
        for g in self._grupos:
            if (g.get("key_hex") or "").lower() != alvo:
                continue
            participantes = []
            for m in g.get("membros") or []:
                aci = (m.get("aci") or "").strip()
                if not aci:
                    continue
                nome = (m.get("nome") or "").strip() or aci
                participantes.append({
                    "id": aci,
                    "nome": nome,
                    "telefone": m.get("e164") or "",
                    "admin": False,
                    "dono": False,
                    "eu": bool(self._meu_uuid and aci.lower() ==
                               self._meu_uuid.lower()),
                })
            return {"nome": g.get("title") or "",
                    "participantes": participantes}
        return None

    def _comando_bloqueante(self, payload, timeout=180):
        """Manda um comando ao bridge e espera o evento de resposta dele.
        O reply (attachment_saved/error) chega pelo _tratar_evento, que
        grava em self._resposta_download e seta o Event daqui."""
        ev = threading.Event()
        self._resposta_download = {"ev": ev, "payload": None}
        if not self._enviar_cmd(payload):
            return None
        ev.wait(timeout)
        return self._resposta_download.get("payload")

    def baixar_arquivo(self, msg, base, progresso, cancelado):
        """Baixa o anexo via presage-bridge (GetAttachment) e devolve o caminho."""
        if not msg.extras:
            raise ErroMidia("Mídia recebida antes da atualização — peça para enviarem de novo (o Signal apaga o arquivo do servidor em algumas semanas).")
        try:
            dados = json.loads(msg.extras)
        except ValueError:
            raise ErroMidia("Anexo sem dados de download.")
        if not dados.get("key_hex"):
            raise ErroMidia("Anexo antigo: baixe de novo a mensagem (sem dados de download).")
        ext = armazem.extensao(dados.get("content_type", ""), msg.tipo,
                               msg.nome_arquivo)
        caminho = armazem.com_extensao(base, ext)
        pasta = str(Path(caminho).parent)
        comandos = {"cmd": "get_attachment",
                    "cdn_id": dados.get("cdn_id"),
                    "cdn_key": dados.get("cdn_key"),
                    "cdn_number": dados.get("cdn_number"),
                    "key_hex": _hex_normalizado(dados.get("key_hex", "")),
                    "digest_hex": _hex_normalizado(dados.get("digest_hex", "")),
                    "size": dados.get("size"),
                    "file_name": Path(caminho).name,
                    "destino": pasta}
        progresso(5)
        resp = self._comando_bloqueante(comandos, timeout=180)
        if cancelado():
            raise DownloadCancelado()
        if not resp or resp.get("event") != "attachment_saved":
            motivo = (resp or {}).get("message", "bridge não respondeu")
            raise ErroMidia("Falha ao baixar do Signal: %s" % motivo)
        salvo = resp.get("path", "")
        if not salvo or not os.path.exists(salvo):
            raise ErroMidia("Download sumiu após salvar.")
        if os.path.abspath(salvo) != os.path.abspath(caminho):
            os.replace(salvo, caminho)
        caminho = _extensao_por_conteudo(caminho)
        progresso(100)
        return caminho

    def enviar_texto(self, conversa_id, texto, resposta_a="", mencoes=None,
                     encaminhada=False):
        # guardado pra construir a mensagem local quando o bridge mandar Sent
        self._ultimo_destino = {"conversa_id": conversa_id, "texto": texto,
                                "resposta_a": resposta_a or ""}
        # resposta (citação): o Signal precisa do id citado e do ACI de quem
        # escreveu. O autor sai do remetente (ACI) guardado com a mensagem.
        quote_ts = None
        quote_author = None
        if resposta_a and str(resposta_a).isdigit():
            try:
                alvo = self.banco.mensagem(self.conta.id, conversa_id,
                                           str(resposta_a))
            except Exception:
                alvo = None
            if alvo is not None:
                quote_ts = int(resposta_a)
                if alvo.minha:
                    quote_author = self._meu_uuid or ""
                else:
                    quote_author = (alvo.remetente or "").strip()
        eh_grupo = len(conversa_id) == 64 and all(
            c in "0123456789abcdefABCDEF" for c in conversa_id
        )
        if eh_grupo:
            ok = self._enviar_cmd({
                "cmd": "send_group_text",
                "group_key_hex": conversa_id,
                "body": texto,
                "quote_timestamp": quote_ts,
                "quote_author": quote_author,
            })
        else:
            ok = self._enviar_cmd({
                "cmd": "send_text",
                "recipient": conversa_id,
                "body": texto,
                "quote_timestamp": quote_ts,
                "quote_author": quote_author,
            })
        if not ok:
            self.barramento.publicar(ev.EnvioFalhou(self.conta.id, conversa_id, texto, "bridge offline"))

    def marcar_como_lida(self, conversa_id, timestamps=None):
        try:
            self.banco.atualizar_conversa(self.conta.id, conversa_id,
                                          nao_lidas=0)
            self._publicar_conversas()
        except Exception:
            log.exception("erro ao zerar nao lidas do Signal local")
        if timestamps:
            self._enviar_cmd({
                "cmd": "send_receipt",
                "recipient": conversa_id,
                "timestamps": [int(t) for t in timestamps],
            })

    def apagar_mensagem(self, mensagem, para_todos=False):
        if para_todos and mensagem.id.isdigit():
            self._enviar_cmd({
                "cmd": "delete_message",
                "recipient": mensagem.conversa_id,
                "target_timestamp": int(mensagem.id),
            })

    def editar_mensagem(self, mensagem, novo_texto):
        if mensagem.id.isdigit():
            self._enviar_cmd({
                "cmd": "edit_message",
                "recipient": mensagem.conversa_id,
                "target_timestamp": int(mensagem.id),
                "new_body": novo_texto,
            })

    def enviar_arquivo(self, conversa_id, anexo, legenda="", resposta_a="",
                       mencoes=None, encaminhada=False):
        caminho = getattr(anexo, "caminho", None) or str(anexo)
        tipo = getattr(anexo, "mime", None)
        # guardado para o evento `sent` confirmar a mídia: a janela tira o
        # "enviando" e mostra a mensagem com o tipo e o nome certos
        self._pendente_anexo = {
            "conversa_id": conversa_id,
            "tipo": getattr(anexo, "tipo", modelos.DOCUMENTO),
            # voz/audio: o nome do arquivo gravado (voz-123.ogg) nao diz nada
            # a quem le; a linha mostra "mensagem de voz, 82 KB"
            "nome": ("" if getattr(anexo, "tipo", "") in (modelos.VOZ,
                                                         modelos.AUDIO)
                     else (getattr(anexo, "nome", "")
                           or os.path.basename(caminho))),
            "tamanho": getattr(anexo, "tamanho", 0),
            "segundos": getattr(anexo, "segundos", 0),
            "legenda": legenda or "",
            "caminho": caminho,
            "temporario": bool(getattr(anexo, "temporario", False)),
        }
        ok = self._enviar_cmd({
            "cmd": "send_attachment",
            "recipient": conversa_id,
            "file_path": caminho,
            "content_type": tipo,
            "caption": legenda or None,
            "voice": (getattr(anexo, "tipo", "") == modelos.VOZ),
        })
        if not ok:
            self.barramento.publicar(ev.EnvioFalhou(
                self.conta.id, conversa_id,
                getattr(anexo, "nome", "") or os.path.basename(caminho),
                "bridge offline"))

    def reagir_mensagem(self, conversa_id, autor, timestamp, emoji, remover=False):
        self._enviar_cmd({
            "cmd": "send_reaction",
            "recipient": conversa_id,
            "target_author": autor,
            "target_timestamp": int(timestamp),
            "emoji": emoji,
            "remove": bool(remover),
        })
        # o Signal não devolve a própria reação como mensagem nova: sem
        # aplicar aqui, ela nunca apareceria na conversa.
        try:
            x = self.banco.mensagem(self.conta.id, conversa_id,
                                    str(timestamp))
        except Exception:
            x = None
        if x is not None:
            eu = (self._meu_uuid or "eu").lower()
            reacoes = [y for y in modelos.extras_de(x)["reacoes"]
                       if (y.get("id") or "").lower() != eu]
            if emoji and not remover:
                reacoes.append({"id": self._meu_uuid or "eu", "quem": "Você",
                                "emoji": emoji, "minha": True})
            modelos.atualizar_extras(x, reacoes=reacoes)
            self.banco.salvar_mensagens([x])
            self.barramento.publicar(ev.MensagemAtualizada(
                self.conta.id, conversa_id, x, "reacao", "Você", emoji))

    def reagir(self, msg, emoji):
        """Reage (ou tira a reação, com emoji vazio) à mensagem."""
        autor = (msg.remetente or msg.autor or "").strip()
        if not autor:
            autor = self._meu_uuid or ""
        self.reagir_mensagem(msg.conversa_id, autor, msg.id, emoji,
                             remover=not emoji)

    def enviar_digitando(self, conversa_id, digitando=True):
        self._enviar_cmd({
            "cmd": "send_typing",
            "recipient": conversa_id,
            "started": bool(digitando),
        })

    def sincronizar_contatos(self):
        self._enviar_cmd({"cmd": "sync_contacts"})

    def listar_dispositivos(self):
        self._enviar_cmd({"cmd": "devices"})

    def buscar_usuario(self, username):
        self._enviar_cmd({"cmd": "lookup_username", "username": username})

    def whoami(self):
        self._enviar_cmd({"cmd": "whoami"})
