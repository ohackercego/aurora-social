"""Teste automatizado das capacidades do menu por serviço.

Percorre TODOS os itens que dependem do serviço da conta em foco
(CAPACIDADES_DO_MENU, em interface/janela.py) e avalia, contra as classes
dos provedores reais, o que fica escondido no menu quando a conta em foco é
Discord, Signal, WhatsApp ou Telegram. É o que sustenta a regra: com o
Discord ou o Signal selecionado, some do menu o que esses serviços não
sabem fazer (enquete, status, localização, contatos no celular, chamada,
busca global etc.).
"""
import inspect

import pytest

from aurora_social.interface import janela
from aurora_social.interface.janela import (CAPACIDADES_DO_MENU,
                                            item_do_menu_permitido)
from aurora_social.provedores import discord, signal, telegram, whatsapp

CLASSES = {
    "discord": discord.ProvedorDiscord,
    "signal": signal.ProvedorSignal,
    "telegram": telegram.ProvedorTelegram,
    "whatsapp": whatsapp.ProvedorWhatsApp,
}


def escondidos(servico):
    cls = CLASSES[servico]
    return {chave for chave in CAPACIDADES_DO_MENU
            if not item_do_menu_permitido(chave, cls, servico)}


def test_todas_as_chaves_registradas_existem_no_menu():
    """Nenhum item do mapa é fantasma: a chave tem de estar em _criar_menus."""
    fonte = inspect.getsource(janela.Janela._criar_menus)
    for chave in CAPACIDADES_DO_MENU:
        assert ('"%s"' % chave) in fonte, chave


def test_sem_conta_o_menu_fica_completo():
    for chave in CAPACIDADES_DO_MENU:
        assert item_do_menu_permitido(chave, None, None), chave


def test_discord_esconde_o_que_e_de_outros_servicos():
    e = escondidos("discord")
    for chave in ("nova_enquete", "postar_status", "enviar_local",
                  "enviar_contatos", "agendar", "ver_agendadas",
                  "busca_global", "busca_canais", "buscar_faltam",
                  "novo_grupo", "novo_canal", "nova_comunidade",
                  "novo_topico", "meta_ai", "entrar_por_link",
                  "bloquear_pessoa", "bloqueados", "ver_enquete",
                  "comentarios", "chat_de_voz", "chamada_link_criar",
                  "chamada_link_entrar", "ligar_video", "ligar_gravar",
                  "nova_chamada_video", "chamada_tela",
                  "recompartilhar_status"):
        assert chave in e, "o Discord não faz %s e o item ficou no menu" % (
            chave,)
    # o Discord faz: chamada de voz, fixar uma mensagem, comandos de robô
    for chave in ("ligar", "nova_chamada", "fixar_msg", "comandos_robo"):
        assert chave not in e, "o Discord faz %s e o item sumiu" % (chave,)


def test_signal_esconde_tudo_que_depende_de_outro_servico():
    assert escondidos("signal") == set(CAPACIDADES_DO_MENU)


def test_telegram_mantem_o_que_e_dele():
    e = escondidos("telegram")
    for chave in ("meta_ai", "busca_canais", "buscar_faltam",
                  "chamada_link_criar", "chamada_link_entrar",
                  "recompartilhar_status"):
        assert chave in e, chave
    for chave in ("nova_enquete", "postar_status", "enviar_local",
                  "enviar_contatos", "agendar", "busca_global",
                  "novo_grupo", "novo_canal", "novo_topico",
                  "bloquear_pessoa", "ver_enquete", "comentarios",
                  "fixar_msg", "ligar", "chat_de_voz",
                  "comandos_robo", "nova_chamada"):
        assert chave not in e, chave


def test_whatsapp_mantem_o_que_e_dele():
    e = escondidos("whatsapp")
    for chave in ("busca_global", "comandos_robo"):
        assert chave in e, chave
    for chave in ("nova_enquete", "postar_status", "enviar_local",
                  "enviar_contatos", "agendar", "meta_ai", "novo_grupo",
                  "novo_canal", "nova_comunidade", "buscar_faltam",
                  "bloquear_pessoa", "ver_enquete", "fixar_msg", "ligar",
                  "ligar_video", "ligar_gravar", "entrar_por_link",
                  "recompartilhar_status", "chamada_link_criar"):
        assert chave not in e, chave
