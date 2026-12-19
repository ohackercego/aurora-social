# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Juan Mathews Rebello Santos
"""Ritmo do encaminhamento em lote.

O WhatsApp restringe contas que mandam muitas mensagens em rajada (um usuario
foi restrito depois de encaminhar cerca de 400). A Meta nao publica limites;
estes valores seguem o que o proprio WhatsApp aceita ao encaminhar: muitas
mensagens para UMA conversa passam bem, mas uma mensagem para VARIAS conversas
parece spam. Nada e recusado: os primeiros envios saem logo, com uma pausa
curta, e o que passar disso fica numa fila e sai aos poucos. Ficam fixos aqui,
num so lugar.
"""
import random
from dataclasses import dataclass

WHATSAPP = "whatsapp"
WA_RAPIDOS = 50                 # mensagens por conversa que saem logo
WA_CONVERSAS_RAPIDAS = 5        # conversas que recebem logo (varias de uma vez)
WA_PAUSA = (2.0, 5.0)           # segundos entre envios rapidos
WA_PAUSA_LENTA = (10.0, 20.0)   # o que passa dos limites: cerca de 4 por minuto
OUTRO_PAUSA = (0.5, 1.5)        # Telegram: o servidor ja manda esperar


def rapida(indice_conversa, indice_item):
    """Se o envio sai logo. `indice_conversa`: posicao da conversa entre as
    do WhatsApp escolhidas; `indice_item`: posicao da mensagem."""
    return indice_conversa < WA_CONVERSAS_RAPIDAS and indice_item < WA_RAPIDOS


@dataclass
class Plano:
    confirmar: str = ""         # pergunta, se precisa de confirmacao
    envios_whatsapp: int = 0
    envios_total: int = 0
    na_fila: int = 0            # os que esperam, saindo devagar


def avaliar(n_itens, destinos):
    """`destinos`: lista de (servico, e_status) dos escolhidos. Cada conversa
    recebe todos os itens; cada status tambem publica todos."""
    n_wa = sum(1 for s, _status in destinos if s == WHATSAPP)
    wa = n_wa * n_itens
    rapidos = sum(1 for c in range(n_wa) for i in range(n_itens)
                  if rapida(c, i))
    p = Plano(envios_whatsapp=wa, envios_total=len(destinos) * n_itens,
              na_fila=wa - rapidos)
    if p.na_fila:
        p.confirmar = (
            "Isso são %d envios pelo WhatsApp. Para não fazer o WhatsApp "
            "restringir a sua conta, saem logo, com uma pausa de poucos "
            "segundos, até %d mensagens por conversa e para até %d conversas "
            "por vez (%d envios). Os outros %d ficam numa fila e saem "
            "devagar, cerca de 4 por minuto. No total levam cerca de %s. "
            "Mantenha o Aurora Social aberto (pode ficar em segundo plano). "
            "Continuar?" % (wa, WA_RAPIDOS, WA_CONVERSAS_RAPIDAS, rapidos,
                            p.na_fila, duracao_estimada(rapidos, p.na_fila)))
    return p


def pausa(servico, rapido=True, rng=random):
    """Segundos de espera depois de um envio deste servico; `rapido`: se o
    proximo envio e dos que saem logo."""
    if servico != WHATSAPP:
        a, b = OUTRO_PAUSA
    elif rapido:
        a, b = WA_PAUSA
    else:
        a, b = WA_PAUSA_LENTA
    return rng.uniform(a, b)


def duracao_estimada(rapidos, lentos):
    """Texto para a pessoa: cerca de quanto tempo levam esses envios do
    WhatsApp."""
    segundos = rapidos * sum(WA_PAUSA) / 2 + lentos * sum(WA_PAUSA_LENTA) / 2
    minutos = max(1, round(segundos / 60))
    if minutos == 1:
        return "1 minuto"
    if minutos < 90:
        return "%d minutos" % minutos
    return "%s horas" % ("%.1f" % (minutos / 60)).replace(".", ",")
