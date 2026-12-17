"""Opcao "Juntar as conversas do mesmo contato": a mesma pessoa que fala com
duas contas do WhatsApp (a pessoal e a Business, por exemplo) aparece numa
conversa so, com as mensagens das duas contas em ordem de hora.

So se juntam conversas individuais do WhatsApp cujo endereco e um telefone
(@s.whatsapp.net) igual. O endereco @lid nao conta: sem o telefone nao ha
como ter certeza de que e a mesma pessoa, e juntar a pessoa errada e pior do
que deixar de juntar."""
import dataclasses

from aurora_social.nucleo.nova_mensagem import _digitos


def _candidata(c, servico_da_conta):
    return (c.tipo == "privada" and not c.arquivada and not c.trancada
            and "#" not in c.id and c.id.endswith("@s.whatsapp.net")
            and servico_da_conta(c.conta_id) == "whatsapp")


def agrupar(conversas, servico_da_conta):
    """{chave da principal: [conversas irmas]}. A principal e sempre a da
    conta de menor id: a escolha nao muda quando chega mensagem, e a conversa
    aberta continua sendo a mesma."""
    por_telefone = {}
    for c in conversas:
        if _candidata(c, servico_da_conta):
            digitos = _digitos(c.id, "")
            if digitos:
                por_telefone.setdefault(digitos, []).append(c)
    grupos = {}
    for lista in por_telefone.values():
        contas = {c.conta_id for c in lista}
        if len(contas) < 2:
            continue
        lista.sort(key=lambda c: c.conta_id)
        principal, irmas = lista[0], lista[1:]
        grupos[principal.chave] = irmas
    return grupos


def item_da_lista(principal, irmas):
    """A conversa que a lista mostra: a principal com a soma das nao lidas, a
    data da mais recente e o silencio so se todas estao silenciadas. E uma
    copia, so para a tela: a conversa de verdade nao muda."""
    todas = [principal, *irmas]
    return dataclasses.replace(
        principal,
        nao_lidas=sum(c.nao_lidas for c in todas),
        data=max(c.data for c in todas),
        citacoes=sum(min(c.citacoes, c.nao_lidas) for c in todas),
        fixada=any(c.fixada for c in todas),
        silenciada_ate=principal.silenciada_ate
        if all(c.silenciada() for c in todas) else 0)
