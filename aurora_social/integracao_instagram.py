# SPDX-License-Identifier: GPL-3.0-or-later
"""Ponte para o módulo Instagram (preparada, desligada).

O módulo roda separado em C:\\Users\\azure\\Downloads\\instagram-modulo.
Quando ele for movido para dentro do Aurora, basta descomentar o registro
em `instalar_modulo()` e chamar `abrir_painel(janela)` no menu Novo/Conta.
"""
import logging

log = logging.getLogger("aurora_social.integracao.instagram")

MODULO_DISPONIVEL = False   # ligar quando o pacote estiver no repo do Aurora


def abrir_painel(janela, provedor=None):
    """Abre o PainelInstagram com o barramento da janela do Aurora."""
    if not MODULO_DISPONIVEL:
        log.info("módulo Instagram ainda separado; não integrado")
        return None
    try:
        from instagram_modulo.interface import PainelInstagram
    except ImportError as exc:
        log.warning("módulo Instagram indisponível: %s", exc)
        return None
    painel = PainelInstagram(janela.barramento, provedor=provedor)
    painel.Show()
    return painel


def registrar_modulo():
    """Adiciona a conta Instagram ao catálogo de módulos do Aurora."""
    if not MODULO_DISPONIVEL:
        return False
    from aurora_social.nucleo import modulos
    modulos.MODULOS = tuple(modulos.MODULOS) + (
        modulos.Modulo(
            "instagram", "Instagram",
            "Conversar pelo Instagram: mensagens, feed, reels e stories.",
            (), ("instagram_modulo",), "",
            ("aiograpi",)),
    )
    modulos._POR_CODIGO = {m.codigo: m for m in modulos.MODULOS}
    return True
