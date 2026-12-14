p = r'C:\Users\azure\Downloads\signal\Aurora Social\aurora_social\provedores\signal.py'
s = open(p, encoding='utf-8').read()

# 1. extras no Mensagem recebida
old_msg = '''            msg = Mensagem(
                conta_id=self.conta.id,
                conversa_id=cid,
                id=str(evento.get("timestamp", "")),
                autor=evento.get("sender", ""),
                minha=sinc,
                data=float(ts),
                tipo=tipo,
                texto=evento.get("body") or "",
                nome_arquivo=nome_arquivo,
            )'''
new_msg = '''            extras_midia = ""
            if anexos:
                a = anexos[0]
                extras_midia = json.dumps({
                    "cdn_id": a.get("cdn_id"),
                    "cdn_key": a.get("cdn_key"),
                    "cdn_number": a.get("cdn_number"),
                    "key_hex": a.get("key_b64", ""),
                    "digest_hex": a.get("digest_b64", ""),
                    "size": a.get("size", 0),
                    "file_name": a.get("file_name"),
                    "content_type": a.get("content_type", ""),
                }, ensure_ascii=False)
            msg = Mensagem(
                conta_id=self.conta.id,
                conversa_id=cid,
                id=str(evento.get("timestamp", "")),
                autor=evento.get("sender", ""),
                minha=sinc,
                data=float(ts),
                tipo=tipo,
                texto=evento.get("body") or "",
                nome_arquivo=nome_arquivo,
                tamanho=int(anexos[0].get("size", 0)) if anexos else 0,
                extras=extras_midia,
            )'''
assert old_msg in s, 'msg anchor'
s = s.replace(old_msg, new_msg, 1)

# 2. import do json (se falta)
if 'import json' not in s:
    s = s.replace('import time', 'import json\nimport time', 1)

# 3. baixar_arquivo: achar o fim da classe ProvedorSignal? Colocar apos o ultimo metodo.
#    Inserir antes de 'def enviar_digitacao' ou qualquer metodo existente conhecido.
anchor_baixar = '    def enviar_digitacao'
if anchor_baixar not in s:
    anchor_baixar = '    def enviar_texto'
assert anchor_baixar in s, 'metodo anchor'
metodo = '''    def baixar_arquivo(self, msg, base, progresso, cancelado):
        """Baixa o anexo via presage-bridge (GetAttachment) e devolve o caminho."""
        if not msg.extras:
            raise ErroMidia("Esta mensagem não tem anexo baixável.")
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
                    "key_hex": dados.get("key_hex", ""),
                    "digest_hex": dados.get("digest_hex", ""),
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
        progresso(100)
        return caminho

'''
s = s.replace(anchor_baixar, metodo + anchor_baixar, 1)

# 4. imports que o metodo usa
if 'from pathlib import Path' not in s:
    s = s.replace('import json\nimport time', 'import json\nimport time\nfrom pathlib import Path', 1)
open(p, 'w', encoding='utf-8').write(s)
print('signal.py: extras + baixar_arquivo ok')
