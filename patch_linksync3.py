# Python: tratamento dos eventos history_* (link-and-sync) no signal.py
# - no "linked": dispara import_history
# - history_recipient/history_chat: mapa temporario
# - history_item: salva mensagem no banco (sem publicar cada uma)
# - history_done: publica ConversasAtualizadas e loga
p = r"C:\Users\azure\Downloads\signal\Aurora Social\aurora_social\provedores\signal.py"
s = open(p, encoding="utf-8").read()

# 1. no linked: disparar o import do historico depois do start_receive
old = '''            self._enviar_cmd({"cmd": "start_receive"})
            self.atualizar_conversas()'''
new = '''            self._enviar_cmd({"cmd": "start_receive"})
            self.atualizar_conversas()
            # link-and-sync: pede o archive de historico que o celular preparou
            # no pareamento (se o celular suportou). Sem isso, so chegam
            # mensagens novas a partir do pareamento.
            self._hist_recipientes = {}
            self._hist_chats = {}
            self._enviar_cmd({"cmd": "import_history", "timeout_secs": 600})'''
assert old in s, "linked anchor"
s = s.replace(old, new, 1)

# 2. handlers antes do "message" (mesmo elif chain) — inserir depois do bloco groups
old = '''        elif tipo == "groups":
            self._grupos = evento.get("items", [])
            self._publicar_conversas()'''
new = '''        elif tipo == "groups":
            self._grupos = evento.get("items", [])
            self._publicar_conversas()
        elif tipo == "history_recipient":
            # mapa recipient_id -> dados (usado pelos history_item)
            self._hist_recipientes[evento.get("id")] = {
                "aci": evento.get("aci"),
                "e164": evento.get("e164"),
                "grupo": evento.get("grupo_master_key_hex"),
                "nome": evento.get("nome") or "",
            }
        elif tipo == "history_chat":
            self._hist_chats[evento.get("id")] = evento.get("recipient_id")
        elif tipo == "history_item":
            self._hist_item(evento)
        elif tipo == "history_status":
            log.info("historico Signal: %s %s", evento.get("fase"),
                     evento.get("detalhe") or "")
        elif tipo == "history_done":
            n = evento.get("itens", 0)
            if evento.get("erro"):
                log.warning("historico Signal falhou: %s", evento["erro"])
            else:
                log.info("historico Signal importado: %s itens", n)
            try:
                self.banco.salvar_conversas([])
            except Exception:
                pass
            self.atualizar_conversas()'''
assert old in s, "groups anchor"
s = s.replace(old, new, 1)

# 3. metodo _hist_item (antes do baixar_arquivo)
old = '''    def _comando_bloqueante(self, payload, timeout=180):'''
new = '''    def _hist_item(self, evento):
        """Salva uma mensagem vinda do archive de historico no banco."""
        try:
            chat_id = evento.get("chat_id")
            rid = self._hist_chats.get(chat_id)
            dest = self._hist_recipientes.get(rid, {})
            cid = dest.get("grupo") or dest.get("aci") or ""
            if not cid:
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
                extras = json.dumps({
                    "cdn_id": a.get("cdn_id"),
                    "cdn_key": a.get("cdn_key"),
                    "cdn_number": a.get("cdn_number"),
                    "key_hex": a.get("key_b64", ""),
                    "digest_hex": a.get("digest_b64", ""),
                    "size": a.get("size", 0),
                    "file_name": a.get("file_name"),
                    "content_type": a.get("content_type", ""),
                }, ensure_ascii=False)
            if not texto and not anexos:
                return
            eh_grupo = bool(dest.get("grupo"))
            autor = ""
            if not evento.get("outgoing"):
                aid = evento.get("author_id")
                autor = (self._hist_recipientes.get(aid, {}).get("aci")
                         or dest.get("aci") or "")
            msg = Mensagem(
                conta_id=self.conta.id,
                conversa_id=cid,
                id=str(ts_ms),
                autor=autor,
                minha=bool(evento.get("outgoing")),
                data=ts_ms / 1000.0,
                tipo=tipo,
                texto=texto,
                nome_arquivo=nome_arquivo,
                tamanho=int(anexos[0].get("size", 0)) if anexos else 0,
                extras=extras,
            )
            self.banco.salvar_conversas([
                Conversa(conta_id=self.conta.id, id=cid,
                         nome=dest.get("nome") or cid, servico="signal",
                         tipo="grupo" if eh_grupo else "privada",
                         data=ts_ms / 1000.0)])
            self.banco.salvar_mensagens([msg])
        except Exception:
            log.exception("falha ao importar item de historico")

    def _comando_bloqueante(self, payload, timeout=180):'''
assert old in s, "bloqueante anchor"
s = s.replace(old, new, 1)

open(p, "w", encoding="utf-8").write(s)
print("signal.py: eventos history_* tratados")
