# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Juan Mathews Rebello Santos
"""Contatos online: quem esta conectado agora e o aviso "fulano ficou online".

O WhatsApp nao avisa a conexao de todo mundo de uma vez: e preciso assinar a
presenca de cada pessoa (o provedor faz isso aos poucos) e juntar as
respostas. Aqui ficam so as regras, sem wxPython e sem rede: que pessoas
verificar, o registro de quem esta online e os textos falados.
"""

ORIGENS = (
    ("conversas", "Pessoas com quem tenho conversa iniciada"),
    ("salvos", "Só os meus contatos salvos"),
    ("grupos", "Só as pessoas dos meus grupos"),
    ("tudo", "Tudo: conversas e pessoas dos grupos"),
)
ORIGEM_PADRAO = "conversas"

# 0 = todas, das mais recentes as mais antigas
QUANTIDADES = (30, 50, 100, 150, 200, 300, 500, 0)
QUANTIDADE_PADRAO = 50

AVISOS = (
    ("nao", "Não avisar"),
    ("aberta", "Só da conversa aberta"),
    ("todas", "De todas as pessoas verificadas"),
)
AVISO_PADRAO = "nao"

# o aviso de "ficou online" acompanha so as pessoas mais recentes
LIMITE_DO_AVISO = 40
# a lista e refeita ao entrar na aba se a ultima verificacao ficou velha
VALIDADE_S = 600
# o que fica de pausa entre uma assinatura e outra (nao martelar o servidor)
PAUSA_ENTRE_PESSOAS_S = 0.15
# depois da ultima assinatura, as respostas ainda estao a caminho
ESPERA_FINAL_S = 3


def origem_valida(valor):
    return valor if valor in dict(ORIGENS) else ORIGEM_PADRAO


def aviso_valido(valor):
    return valor if valor in dict(AVISOS) else AVISO_PADRAO


def quantidade_valida(valor):
    return valor if valor in QUANTIDADES else QUANTIDADE_PADRAO


def usa_conversas(origem):
    return origem in ("conversas", "salvos", "tudo")


def usa_grupos(origem):
    return origem in ("grupos", "tudo")


def chave_texto(chave):
    """(conta, conversa) como guardado nas opcoes."""
    return "%s|%s" % chave


def ignorada(lista, chave):
    """A pessoa foi tirada do rastreamento de Contatos online?"""
    return chave_texto(chave) in (lista or ())


def alternar_ignorada(lista, chave):
    """A lista nova, com a pessoa tirada ou posta de volta."""
    texto = chave_texto(chave)
    atual = [x for x in (lista or ()) if x != texto]
    if len(atual) == len(lista or ()):
        atual.append(texto)
    return atual


def _pessoa_verificavel(c):
    """A conversa e com uma pessoa que o servico sabe dizer se esta online:
    numero do WhatsApp ou usuario (id numerico) do Telegram."""
    if getattr(c, "servico", "whatsapp") == "telegram":
        return c.id.isdigit()
    return c.id.endswith("@s.whatsapp.net")


def escolher_conversas(conversas, origem, quantidade, salvos=(),
                       com_trancadas=False):
    """Ids das conversas com uma pessoa (privadas) cuja conexao verificar.
    `conversas`: objetos com id, tipo, data, fixada, arquivada, trancada e
    servico; `salvos`: ids dos contatos salvos (origem "salvos"); `quantidade`
    0 = todas. As arquivadas entram; as trancadas so com `com_trancadas`. As fixadas entram sempre e nao contam no limite; as demais
    vao das mais recentes as mais antigas."""
    if not usa_conversas(origem):
        return []
    elegiveis = [c for c in conversas
                 if c.tipo == "privada"
                 and (com_trancadas or not c.trancada)
                 and "#" not in c.id
                 and _pessoa_verificavel(c)
                 and (origem != "salvos" or c.id in set(salvos))]
    fixadas = [c for c in elegiveis if c.fixada]
    outras = sorted((c for c in elegiveis if not c.fixada),
                    key=lambda c: -c.data)
    if quantidade:
        outras = outras[:quantidade]
    return [c.id for c in sorted(fixadas, key=lambda c: -c.data)
            + outras]


def escolher_de_grupos(candidatos, ja_na_lista, quantidade):
    """`candidatos`: [(id, nome, nome do grupo)] das pessoas dos grupos, na
    ordem em que o provedor as achou. Tira quem ja tem conversa na lista (essas
    saem da origem "conversas") e quem se repete; respeita a quantidade (0 =
    todas)."""
    ja = set(ja_na_lista)
    vistos, saida = set(), []
    for id_, nome, grupo in candidatos:
        if id_ in ja or id_ in vistos:
            continue
        vistos.add(id_)
        saida.append((id_, nome, grupo))
        if quantidade and len(saida) >= quantidade:
            break
    return saida


def nome_do_contato(nome, grupo=""):
    """Como a pessoa aparece: de um grupo, diz de qual."""
    return "%s (do grupo %s)" % (nome, grupo) if grupo else nome


VALIDADE_ULTIMA_S = 1800     # por quanto tempo a resposta guardada vale


class Registro:
    """Quem esta online e quem nao esta, por (conta, conversa)."""

    def __init__(self):
        self._estados = {}       # chave -> ("online" | "offline", quando)
        self._ultimas = {}       # chave -> (ev.Presenca, instante)

    def mudar(self, chave, estado, quando=0.0):
        """Anota o estado. Devolve o anterior ("online", "offline" ou None se
        a pessoa ainda nao tinha sido vista)."""
        antes = self._estados.get(chave)
        self._estados[chave] = (estado, quando)
        return antes[0] if antes else None

    def estado(self, chave):
        item = self._estados.get(chave)
        return item[0] if item else None

    def lembrar(self, chave, evento, agora):
        """Guarda a ultima resposta de presenca inteira da pessoa: o servidor
        so responde de novo quando algo muda, e com a conta ja disponivel
        (verificacao de contatos online) abrir a conversa nao traria
        resposta nenhuma para o titulo da janela."""
        self._ultimas[chave] = (evento, agora)

    def ultimo(self, chave, agora, validade_s=VALIDADE_ULTIMA_S):
        """A ultima resposta guardada, se ainda recente; senao None."""
        item = self._ultimas.get(chave)
        if item is None or agora - item[1] > validade_s:
            return None
        return item[0]

    def online(self):
        return {k for k, (e, _) in self._estados.items() if e == "online"}

    def esquecer_conta(self, conta_id):
        for k in [k for k in self._estados if k[0] == conta_id]:
            del self._estados[k]
        for k in [k for k in self._ultimas if k[0] == conta_id]:
            del self._ultimas[k]

    def limpar(self):
        self._estados.clear()
        self._ultimas.clear()


def deve_avisar(modo, anterior, varrendo, aberta):
    """Falar "fulano ficou online"? `anterior`: o estado de antes (None se a
    pessoa ainda nao tinha sido vista); `varrendo`: a verificacao inicial
    esta em andamento (quem ja estava online nao e novidade); `aberta`: a
    pessoa e a da conversa aberta."""
    if modo == "nao" or anterior == "online":
        return False
    if anterior is None and varrendo:
        return False
    return modo == "todas" or (modo == "aberta" and aberta)


def deve_avisar_saida(modo, anterior, aberta):
    """Falar "fulano saiu do online"? So de quem estava online (`anterior`),
    para as mesmas pessoas que o aviso de "ficou online" acompanha."""
    if modo == "nao" or anterior != "online":
        return False
    return modo == "todas" or (modo == "aberta" and aberta)


def texto_aviso(nome):
    return "%s ficou online." % nome


def texto_aviso_saida(nome):
    return "%s saiu do online." % nome


def texto_resumo(n):
    if n <= 0:
        return "Lista atualizada: ninguém online"
    if n == 1:
        return "Lista atualizada: 1 contato online"
    return "Lista atualizada: %d contatos online" % n


def titulo_da_aba(n):
    return "Contatos online (%d)" % n


def texto_progresso(porcentagem):
    return "Verificando: %d por cento" % porcentagem


def marcos(antes, depois, total):
    """Porcentagens que valem uma fala (25, 50, 75) cruzadas ao ir de `antes`
    a `depois` pessoas verificadas, de `total`."""
    if total <= 0:
        return []
    a, d = antes * 100 // total, depois * 100 // total
    return [p for p in (25, 50, 75) if a < p <= d]


def texto_fantasma():
    return ("Só dá para ver quem está online se você também aparecer online. "
            "Desligue o modo fantasma, ou \"Mostrar status de presença\", nas "
            "Configurações.")
