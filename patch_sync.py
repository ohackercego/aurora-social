p = r'C:\Users\azure\Downloads\signal\Aurora Social\aurora_social\provedores\signal.py'
s = open(p, encoding='utf-8').read()
old = '''            if sinc and evento.get("sender", "") == self._meu_uuid:
                log.info("mensagem minha de outro aparelho, ja registrada "
                         "pelo sent: ignorada")
                return'''
new = '''            if sinc and evento.get("sender", "") == self._meu_uuid:
                corpo_sync = (evento.get("body") or "").strip()
                if not corpo_sync and not evento.get("attachments"):
                    return  # sync de protocolo (sem conteudo)
                # mensagem minha enviada de OUTRO aparelho (celular): tem que
                # aparecer aqui. Se veio do Aurora Social mesmo, o texto ja existe
                # (evento sent) - dedup por texto+conversa nos ultimos 90s
                recentes = self.banco.mensagens(self.conta.id, cid, limite=30)
                ts_limite = float(ts) - 90
                for existente in recentes:
                    if (existente.minha and existente.texto.strip() == corpo_sync
                            and float(existente.data) >= ts_limite):
                        log.info("sync meu duplicado do sent local: ignorado")
                        return
                log.info("mensagem minha de outro aparelho: registrando")
                sinc = True  # minha=True no Mensagem abaixo'''
assert old in s, 'filtro anchor'
s = s.replace(old, new, 1)
open(p, 'w', encoding='utf-8').write(s)
print('filtro sync corrigido')
