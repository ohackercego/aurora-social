# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Juan Mathews Rebello Santos
"""Janela principal: conversas, mensagens e caixa de digitacao.

So conversa com o resto do app pelo gerenciador de contas (pedidos) e pelos
eventos (respostas). O registro grava acoes e focos, nunca o texto das
mensagens.
"""
import logging
import os
import shutil
import subprocess
import sys
import threading
import types
import time
from datetime import datetime, timedelta
import traceback
from types import SimpleNamespace
import webbrowser

import wx

from aurora_social import (NOME, PAGINA_DO_PROJETO, VERSAO,
                      config)
from aurora_social.acessibilidade.fala import (Fala, intervalo_do_tom_de_chamada,
                                          INTERVALO_TOQUE_MS,
                                          PAUSA_ENTRE_TOQUES_MS, bipe,
                                          definir_sem_cortar, definir_sons,
                                          definir_volume,
                                          definir_tom_de_chamada,
                                          duracao_do_som)
from aurora_social.interface import colagem, dialogos, robos, visualizadores
from aurora_social.interface.dialogo_meet import DialogoMeet
from aurora_social.interface import salvar as ui_salvar
from aurora_social.nucleo import agendamento as ag_nucleo
from aurora_social.nucleo import copia_oficial, localizacao, saude_dados, silenciados
from aurora_social.nucleo import links_externos, links_recebidos, resumo_midias
from aurora_social.nucleo import uso
from aurora_social.nucleo import uso_chamadas
from aurora_social.nucleo import ritmo_de_envio as ritmo
from aurora_social.nucleo.links_externos import motivo_de_nao_achar
from aurora_social.interface import emojis as ui_emojis
from aurora_social.interface.chat_de_voz import DialogoChatDeVoz
from aurora_social.interface.convidar import DialogoConvidar
from aurora_social.interface import enquete as ui_enquete
from aurora_social.interface import nova_enquete as ui_nova_enquete
from aurora_social.interface import ortografia as ui_ortografia
from aurora_social.interface import teclas as ui_teclas
from aurora_social.interface.guia import mostrar_guia
from aurora_social.interface.progresso import JanelaDeProgresso
from aurora_social.interface.publicar_status import DialogoPublicarStatus
from aurora_social.interface.detalhes import ControleDetalhes, ControleRecibos
from aurora_social.interface.chamada import DialogoChamada
from aurora_social.interface.busca import DialogoBusca
from aurora_social.interface.busca_canais import DialogoBuscaDeCanais
from aurora_social.interface.busca_global import DialogoBuscaGlobal
from aurora_social.nucleo import busca as busca_nucleo
from aurora_social.nucleo import filtros_personalizados as filtros_nucleo
from aurora_social.nucleo import pastas as pastas_nucleo
from aurora_social.nucleo import busca_global as busca_global_nucleo
from aurora_social.interface import dispositivos as ui_dispositivos
from aurora_social.midia import armazem
from aurora_social.midia import dispositivos
from aurora_social.midia import eco as midia_eco
from aurora_social.midia import envio
from aurora_social.midia import prioridade
from aurora_social.midia import velocidade as vel
from aurora_social.midia.gravador import (LONGA_PARA_CODIFICAR_NA_HORA, MICROFONE,
                                     SOM_E_MICROFONE, SOM_INTERNO,
                                     ErroGravacao, Gravador, gravando_agora,
                                     parar_em_segundo_plano)
from aurora_social.interface.localizacao import DialogoLocalizacao
from aurora_social.provedores.base import APAGAR_PENDENTE
from aurora_social.midia.reprodutor import (FormatoNaoSuportado, Reprodutor,
                                       formatar_tempo)
from aurora_social.nucleo import chamadas as ch
from aurora_social.nucleo import chat_de_voz as cv
from aurora_social.provedores.base import ErroMidia, ErroPerfil, ErroPrivacidade
from aurora_social.nucleo import atualizacao
from aurora_social.nucleo import atualizador
from aurora_social.nucleo import inicializacao
from aurora_social.nucleo import modulos
from aurora_social.nucleo import atalhos as nucleo_atalhos
from aurora_social.nucleo import treinamento
from aurora_social.nucleo import mencoes as nucleo_mencoes
from aurora_social.nucleo import aparencia
from aurora_social.nucleo.ia import catalogo as cat_ia
from aurora_social.nucleo.ia import cofre as cofre_ia
from aurora_social.nucleo.ia import prompts as prompts_ia
from aurora_social.nucleo.ia.cabecalho_de_bot import sem_cabecalho_de_idiomas
from aurora_social.nucleo.ia import servico as servico_ia
from aurora_social.nucleo.ia import provedores as prov_ia
from aurora_social.nucleo.ia import limites as limites_ia
from aurora_social.nucleo.ia.provedores import ErroIA
from aurora_social.nucleo import backup
from aurora_social.nucleo import be_my_eyes
from aurora_social.nucleo import codigo_secreto
from aurora_social.nucleo import lista_conversas as lista_conv_nucleo
from aurora_social.nucleo import contas_juntas
from aurora_social.nucleo import online as online_nucleo
from aurora_social.nucleo import lista_mensagens as lista_msg_nucleo
from aurora_social.nucleo import threads as threads_nucleo
from aurora_social.nucleo import depuracao
from aurora_social.nucleo import trazer_contatos
from aurora_social.nucleo import grupo as ng
from aurora_social.interface import segundo_plano
from aurora_social.nucleo import encaminhar as enc
from aurora_social.nucleo import publicar_status as ps_nucleo
from aurora_social.nucleo import eventos as ev
from aurora_social.nucleo import exportar
from aurora_social.nucleo import instalacao
from aurora_social.nucleo import limpeza
from aurora_social.nucleo import modelos as m
from aurora_social.nucleo import ortografia
from aurora_social.nucleo import pacotes_de_som
from aurora_social.nucleo import previa_links
from aurora_social.nucleo import paginas
from aurora_social.nucleo.midias import TEXTO_LIMPA

log = logging.getLogger("aurora_social.janela")

# reações da chamada por link (o WhatsApp aceita qualquer emoji)
REACOES_DA_CHAMADA = (("👍", "curti"), ("❤️", "coração"), ("😂", "risada"),
                      ("😮", "surpresa"), ("😢", "tristeza"),
                      ("🙏", "obrigado"), ("👏", "palmas"), ("🎉", "festa"))

INTERVALO_VIGIA_TRANCADAS_MS = 1000

# Itens de menu que so existem com um modulo instalado: chave -> modulos dos
# quais ao menos UM precisa estar instalado.
_CHAMADAS_DE_QUALQUER = ("chamadas_whatsapp", "chamadas_telegram")
ITENS_POR_MODULO = {}
for _chaves, _precisa in (
        (("nova_chamada", "nova_chamada_video", "ligar", "ligar_video",
          "chamada_camera", "chamada_tela", "chamada_som_pc",
          "chamada_janela", "chamada_mudo", "chamada_tempo",
          "chamada_desligar", "ver_chamadas"), _CHAMADAS_DE_QUALQUER),
        # so o WhatsApp tem chamada por link, sala, mao levantada e grupo
        (("chamada_link_entrar", "chamada_link_criar",
          "chamada_link_criar_video", "chamada_sala", "chamada_aprovacao",
          "chamada_reagir", "chamada_mao", "chamada_maos",
          "chamada_video_de", "chamada_historico", "chamada_adicionar",
          "chamada_gravar", "chamada_atender_gravar", "ligar_gravar"),
         ("chamadas_whatsapp",)),
        (("chat_de_voz", "chat_de_voz_iniciar", "chat_de_voz_quem",
          "chat_de_voz_sair"), ("chamadas_telegram",))):
    for _c in _chaves:
        ITENS_POR_MODULO[_c] = _precisa

MARCADOR = "marcador"
# maximo de caracteres de uma mensagem de texto, por servico (so o Telegram
# recusa o que passa disso; o WhatsApp aceita ~65 mil, sem limite na caixa)
LIMITE_DE_TEXTO = {"telegram": 4096}
LIMITE_DE_LEGENDA = {"telegram": 1024}


def dividir_texto(texto, limite):
    """Parte o texto em pedacos de ate `limite` caracteres, cortando de
    preferencia numa quebra de linha, depois num fim de frase ou espaco; sem
    nenhum, corta seco. Nenhum caractere se perde (so os espacos da emenda)."""
    partes = []
    resto = texto.strip()
    while len(resto) > limite:
        janela = resto[:limite]
        corte = janela.rfind("\n")
        if corte < limite // 2:
            corte = max(janela.rfind(". "), janela.rfind("! "),
                        janela.rfind("? "))
            corte = corte + 1 if corte >= limite // 2 else -1
        if corte < limite // 2:
            corte = janela.rfind(" ")
        if corte < limite // 2:
            corte = limite
        partes.append(resto[:corte].strip())
        resto = resto[corte:].strip()
    if resto:
        partes.append(resto)
    return partes
ATALHOS_GLOBAIS = ("mostrar_janela", "atender_global", "recusar_global",
                   "atender_gravar_global")
ROTULO_GLOBAL = {"mostrar_janela": "chamar o Aurora Social",
                 "atender_global": "atender a chamada",
                 "recusar_global": "recusar ou desligar a chamada",
                 "atender_gravar_global": "atender e gravar a chamada"}
TEXTO_SEM_CONVERSA = "Nenhuma conversa aberta. Aperte Enter numa conversa."
TEXTO_SEM_MENSAGENS = "Esta conversa ainda não tem mensagens."
TEXTO_SOMENTE_LEITURA = ("Esta conversa é somente leitura: você não pode "
                         "escrever nela.")
TEXTO_CARREGANDO = "Carregando mensagens..."
TEXTO_FILTRO_VAZIO = "Nenhuma conversa neste filtro."
# De quantos em quantos ms o som de uma chamada repete: o tom de quem liga
# segue o do telefone (1 s de tom e 4 s de silencio)
TEXTO_SEM_CONTAS ="Nenhuma conversa ainda. Aperte Alt e use Novo, Nova conta, no " \
                   "menu, para adicionar uma conta do Telegram ou do WhatsApp."
MINUTOS_PARA_TENTAR_DE_NOVO = 5  # busca de versao com a pessoa ocupada
MAX_BOTOES_MIDIA = 4     # abrir, baixar/salvar, copiar, IA
MAX_BOTOES_ACAO = 30     # botoes de resposta que cabem na ordem de Tab
MENSAGENS_DE_CONTEXTO = 12   # final da conversa que vai junto ao redigir com a IA
MAXIMO_RESUMO = 300      # mensagens da conversa que o resumo com IA le
MAX_BOTOES_LINK = 12     # links e botoes de endereco, tambem na ordem de Tab
LIMITE_ROTULO_LINK = 80  # caracteres do rotulo de um botao de link
SEGUNDOS_PARA_AVISAR_QUEDA = 10   # queda mais curta que isso so vai ao log
SEGUNDOS_VOZ_NO_STATUS = 60   # o limite do WhatsApp para voz no status

AJUDA_INICIO = """\
ESTRUTURA DA JANELA
Sem conversa aberta, só a lista de Conversas aparece. Enter abre a conversa e
leva você à lista de Mensagens; Esc fecha a conversa. Com a conversa aberta, a caixa
para escrever fica logo abaixo das mensagens.

"""

AJUDA_OUTRAS_TECLAS = """\
OUTRAS TECLAS (estas não mudam)
End: ir para o fim da lista (Home: para o início)
Control Espaço (nas listas de conversas e de mensagens): ligar o modo de
seleção e marcar o item em foco; depois, Espaço marca ou desmarca os outros,
a tecla Menu mostra as ações para todos os marcados e Esc desfaz tudo; os
atalhos de apagar, fixar, encaminhar e copiar também valem para todos os
marcados
Control V na caixa de digitar: colar arquivos ou imagens copiados, que
são enviados com o Enter; o texto da caixa vira a legenda
Tab (na mensagem): vai aos botões de resposta e depois aos links, botões
de endereço e pessoas mencionadas; Espaço ou Enter abre
Tecla Aplicativos ou Shift F10: menu da mensagem selecionada

"""

AJUDA_FIM = """\
NA LISTA DE CONVERSAS
Setas: percorrem as conversas (cada uma é lida com o número de não lidas).
Enter: abre a conversa e leva o foco para as mensagens: para o item "Início
das mensagens não lidas", se houver não lidas, ou para a última mensagem.

NA LISTA DE MENSAGENS
Esc: fecha a conversa e volta para a lista de conversas.
Enter: numa mensagem com foto, vídeo, áudio, voz ou documento, abre a mídia
(toca o áudio e o vídeo), mesmo com link na legenda. Numa mensagem só de
texto, abre o texto numa caixa somente leitura, com os botões Copiar texto e
Fechar (Esc também fecha). Alt Enter mostra os detalhes de qualquer mensagem.
Esc cancela um download.

NO LEITOR DE ÁUDIO E VÍDEO
Espaço: tocar ou pausar. Seta para a direita e para a esquerda: avançar e
voltar 5 segundos (com Shift, 30). Home: voltar ao início. + e -: mais
rápido e mais lento. Esc: fechar.

NA CAIXA DE DIGITAÇÃO
Enter e Control Enter: enviam (a tecla de enviar muda em Configurações,
Atalhos; em Mensagens dá para o Enter só quebrar a linha). Shift Enter: nova
linha. Esc: cancela a
resposta, se houver, esconde a caixa e volta para as mensagens.
Depois do botão Enviar há três botões: Anexar e enviar arquivo, Gravar do
microfone e Gravar som do computador. O texto da caixa vai como legenda do arquivo.

MENU
Aperte Alt para abrir o Menu. Ele tem submenus (Novo, Ir para, Mensagens,
Conversas, Contatos, Chamadas, Mídias, Exibir, Ferramentas e Ajuda): use a seta
para a direita para entrar e a seta para a esquerda para voltar. F1 abre o guia de uso completo.

EXIBIÇÃO
Escolha como cada mensagem é lida (autor e hora primeiro, conteúdo primeiro
ou autor só quando muda) e ligue ou desligue o som e a fala das mensagens
novas.
"""


def texto_da_ajuda(registro):
    """O texto de Teclas de atalho: a estrutura da janela, as teclas fixas e o
    resto da ajuda. Os atalhos em uso agora ficam numa lista a parte, montada
    na hora (nucleo.atalhos.lista_dos_atalhos)."""
    return (AJUDA_INICIO + "ATALHOS EM USO\nA lista logo depois deste texto "
            "traz os atalhos de agora, com o que você mudou. Enter ou Espaço "
            "numa função a executa. O botão Personalizar atalhos abre "
            "Configurações, Atalhos.\n\n" + AJUDA_OUTRAS_TECLAS + AJUDA_FIM)


TEXTO_PERGUNTA_USO = (
    "Quer ajudar a melhorar o Aurora Social compartilhando informações de uso com "
    "o desenvolvedor? É opcional.\n\n"
    "O que é enviado, no máximo uma vez por dia: a versão do programa e do "
    "Windows, o leitor de tela, quantas contas de cada serviço, uma faixa da "
    "quantidade de conversas, os recursos experimentais ligados, o tempo que "
    "o programa levou para abrir e para atualizar as conversas, e o nome e o "
    "tempo das ações que demoraram ou deram erro, e quantas vezes a janela "
    "ficou sem responder por mais de 0,2 s (só a contagem e o pior tempo). "
    "Também vão dados técnicos: "
    "quedas de conexão e a causa, quantos avisos e erros o registro teve (só "
    "a contagem por módulo), se o banco de conversas estava inteiro ao abrir "
    "e a faixa do tamanho dele, se a vez anterior terminou sem fechar e as "
    "versões do Python e das bibliotecas. Também vai uma amostra, de até 10 "
    "por dia, das chamadas que você fez ou recebeu: se foi voz, vídeo ou "
    "grupo, como terminou, quanto demorou, o codec, a plataforma e a versão "
    "do WhatsApp de quem ligou. Serve para achar o que fica lento ou falha "
    "em outros computadores.\n\n"
    "O que nunca é enviado: mensagens, nomes, telefones, ids de conversa e "
    "de chamada, arquivos, textos de erro e registros (logs). O identificador é sorteado "
    "e não tem ligação com suas contas.\n\n"
    "Enquanto você não decidir, nada é enviado. Esc deixa para depois: a "
    "pergunta volta numa versão futura. Não compartilhar encerra o assunto. "
    "Dá para mudar quando quiser em Configurações, Avançado, Compartilhar "
    "informações de uso. Em Ajuda, Ver o que o compartilhamento de uso envia, "
    "você vê o texto exato.")

LIMITE_LENTO_S = 0.2     # tratador que demora mais que isso vai para o registro


def seguro(funcao):
    """Registra qualquer erro de um tratador, sem derrubar a janela, e avisa
    no registro os que demoram (a janela fica parada enquanto eles rodam: e o
    que o leitor de tela sente como "pensando")."""
    def interno(*args, **kwargs):
        inicio = time.perf_counter()
        espera = uso.espera_acumulada()
        try:
            return funcao(*args, **kwargs)
        except Exception:
            log.error("erro em %s:\n%s", funcao.__name__,
                      traceback.format_exc())
            uso.registrar_erro(funcao.__name__)
        finally:
            # sem o tempo em que um menu ou uma janela ficou aberta
            # esperando a pessoa
            gasto = uso.tempo_de_trabalho(inicio, espera)
            if gasto > LIMITE_LENTO_S:
                log.warning("lento: %s demorou %.2f s", funcao.__name__,
                            gasto)
                uso.registrar_lento(funcao.__name__, gasto)
    interno.__name__ = funcao.__name__
    return interno


_espera_contada = False


def _contar_espera_da_pessoa():
    """Menus de contexto e janelas modais só voltam quando a pessoa escolhe:
    esse tempo não é do programa e sai da medida dos tratadores (uso.py).
    Troca os métodos do wx uma única vez, para valer em todo o programa."""
    global _espera_contada
    if _espera_contada:
        return
    _espera_contada = True

    def envolver(original):
        def com_espera(self, *args, **kwargs):
            with uso.esperando():
                return original(self, *args, **kwargs)
        com_espera._conta_espera = True
        com_espera.__name__ = getattr(original, "__name__", "espera")
        return com_espera
    for classe, metodo in ((getattr(wx, "Dialog", None), "ShowModal"),
                           (getattr(wx, "Window", None), "PopupMenu")):
        original = getattr(classe, metodo, None)
        if original is not None:
            setattr(classe, metodo, envolver(original))
    for nome in ("MessageBox", "GetTextFromUser", "GetPasswordFromUser",
                 "GetSingleChoice", "GetSingleChoiceIndex",
                 "GetNumberFromUser"):
        original = getattr(wx, nome, None)
        if original is None:
            continue

        def funcao(*args, __o=original, **kwargs):
            with uso.esperando():
                return __o(*args, **kwargs)
        funcao.__name__ = nome
        setattr(wx, nome, funcao)


class RelogioDePulso(wx.Timer):
    """Bate na thread da janela; o atraso das batidas é o tempo que a janela
    ficou sem responder (uso.Pulso)."""
    def __init__(self):
        super().__init__()
        self._pulso = uso.Pulso()

    def Notify(self):
        try:
            atraso = self._pulso.bater()
            if atraso:
                log.warning("janela travada por %.2f s", atraso)
        except Exception:
            pass

    def iniciar(self):
        self._pulso = uso.Pulso()
        self.Start(int(uso.PULSO_S * 1000))


def emoji_falado(simbolo):
    """"polegar para cima" no lugar do emoji, para o leitor de tela."""
    from aurora_social.nucleo import emojis
    return emojis.nome_de(simbolo)


class ListaDeTextos(wx.ListCtrl):
    """Lista de uma coluna com a mesma interface de um wx.ListBox.

    O ListBox faz o NVDA falar o item em foco duas vezes ao chegar nele;
    o ListCtrl de uma coluna, como nas configuracoes, fala uma so vez.

    E uma lista VIRTUAL: os textos ficam em `itens` e o controle so pede o
    texto das linhas que aparecem. Com milhares de conversas, inserir uma a
    uma num ListCtrl comum levava varios segundos (7 s com 4.000 conversas)
    e o NVDA ficava processando cada insercao; na virtual e instantaneo."""

    def __init__(self, pai, name=""):
        super().__init__(pai, name=name, style=wx.LC_REPORT
                         | wx.LC_SINGLE_SEL | wx.LC_NO_HEADER
                         | wx.LC_VIRTUAL)
        self.itens = []
        self.InsertColumn(0, "", width=300)
        self.Bind(wx.EVT_SIZE, self._ao_redimensionar)

    def OnGetItemText(self, i, coluna):
        return self.itens[i] if 0 <= i < len(self.itens) else ""

    def _ao_redimensionar(self, evt):
        self.SetColumnWidth(0, max(self.GetClientSize().width - 4, 100))
        evt.Skip()

    def GetCount(self):
        return len(self.itens)

    def GetItemCount(self):
        return len(self.itens)

    def GetString(self, i):
        return self.itens[i]

    def SetString(self, i, texto):
        self.itens[i] = texto
        self.RefreshItem(i)

    def Append(self, texto):
        self.itens.append(texto)
        self.SetItemCount(len(self.itens))

    def Delete(self, i):
        del self.itens[i]
        self.SetItemCount(len(self.itens))
        self.Refresh()

    def Set(self, textos):
        self.itens = list(textos)
        self.SetItemCount(len(self.itens))
        self.Refresh()

    def Atualizar(self, textos):
        """Troca os textos de uma vez (so redesenha o que mudou). Mexer uma
        linha por vez (Append/Delete) custa ~1 ms cada com milhares de
        conversas: trocar o filtro levava varios segundos."""
        novos, antigos = list(textos), self.itens
        self.itens = novos
        if len(novos) != len(antigos):
            self.SetItemCount(len(novos))
            self.Refresh()
        else:
            for k, texto in enumerate(novos):
                if antigos[k] != texto:
                    self.RefreshItem(k)

    def GetSelection(self):
        return self.GetFirstSelected()

    def SetSelection(self, i):
        antes = self.GetFirstSelected()
        if 0 <= antes < len(self.itens) and antes != i:
            self.Select(antes, False)
        self.Select(i)
        self.Focus(i)
        self.EnsureVisible(i)

    def HitTest(self, ponto):
        return super().HitTest(ponto)[0]


class _ContasParaContatos:
    """O que o gerenciador de contatos precisa saber das contas."""

    def __init__(self, janela):
        self.j = janela

    def lista(self):
        return [(d["id"], d["servico"], d.get("nome") or d["id"])
                for d in self.j.cfg.contas()]

    def provedor(self, conta_id):
        return self.j.contas.provedores.get(conta_id)


class _IaParaConfig:
    """O que a janela de configuracoes precisa dos provedores de IA."""

    def __init__(self, janela):
        self.j = janela

    def tem(self, provedor):
        return self.j._ia_tem(provedor)

    def modelo(self, provedor):
        return (self.j.cfg.get("ia_modelos") or {}).get(provedor, "")

    def abrir(self, url):
        dialogos.abrir_link(url)

    def lista_de_modelos(self, provedor):
        """Os modelos que o provedor ofereceu da ultima vez que foram
        pedidos."""
        return list((self.j.cfg.get("ia_lista_modelos") or {}).get(
            provedor, []))

    def url_personalizada(self):
        return self.j.cfg.get("ia_url_personalizada") or ""

    def _com_url(self, provedor, url):
        """No provedor personalizado, vale o endereco digitado na janela
        durante o pedido (e o guardado volta depois). Devolve o erro, se o
        endereco nao serve."""
        if provedor != cat_ia.PERSONALIZADO:
            return ""
        if not prov_ia.definir_url_personalizada(url):
            return ("O endereço precisa começar com https:// (ou http:// "
                    "para este computador, como o Ollama) e não pode ter "
                    "usuário, senha nem parâmetros.")
        return ""

    def _voltar_url(self, provedor):
        if provedor == cat_ia.PERSONALIZADO:
            prov_ia.definir_url_personalizada(self.url_personalizada())

    def obter_modelos(self, provedor, chave, url=""):
        """(True, [modelos]) ou (False, texto do erro); guarda a lista."""
        chave = chave.strip() or self.j.cofre_ia.obter(provedor)
        if provedor == cat_ia.PERSONALIZADO and not chave:
            chave = prov_ia.SEM_CHAVE
        erro = self._com_url(provedor, url)
        if erro:
            return False, erro
        try:
            lista = servico_ia.listar_modelos(provedor, chave)
        except ErroIA as e:
            return False, e.texto
        except Exception:
            log.exception("lista de modelos")
            return False, "Não consegui obter a lista de modelos."
        finally:
            self._voltar_url(provedor)
        listas = dict(self.j.cfg.get("ia_lista_modelos") or {})
        listas[provedor] = lista
        self.j.cfg.set("ia_lista_modelos", listas)
        return True, lista

    def testar(self, provedor, chave, modelo, url=""):
        """(ok, texto) de um pedido minimo; usa a chave digitada ou, se o
        campo esta vazio, a guardada."""
        chave = chave.strip() or self.j.cofre_ia.obter(provedor)
        if provedor == cat_ia.PERSONALIZADO and not chave:
            chave = prov_ia.SEM_CHAVE      # servidor que nao pede chave
        if not chave:
            return False, "Digite uma chave para testar."
        modelo = modelo.strip() or cat_ia.PROVEDORES[provedor].modelo
        erro = self._com_url(provedor, url)
        if erro:
            return False, erro
        try:
            servico_ia.testar(provedor, chave, modelo)
        except ErroIA as e:
            return False, e.texto
        except Exception:
            log.exception("teste do provedor de IA")
            return False, "O teste falhou."
        finally:
            self._voltar_url(provedor)
        return True, "%s respondeu: a chave e o modelo funcionam." % \
            cat_ia.PROVEDORES[provedor].nome


class _PrivacidadeParaConfig:
    """O que a janela de configuracoes precisa para mostrar a privacidade
    da conta do WhatsApp."""

    def __init__(self, janela):
        self.j = janela

    def contas(self):
        """[(conta_id, rotulo, servico)] das contas conectadas."""
        achadas = []
        for d in self.j.cfg.contas():
            p = self.j.contas.provedores.get(d["id"])
            if d.get("servico") in ("whatsapp", "telegram") and \
                    p is not None and \
                    self.j.estados.get(d["id"]) == ev.CONECTADA:
                servico = m.SERVICOS.get(d["servico"], "")
                achadas.append((d["id"], "%s, %s" % (
                    d.get("nome") or d.get("telefone") or d["id"], servico),
                    d["servico"]))
        return achadas

    def ler(self, conta_id):
        from aurora_social.nucleo import privacidade_conta as pw
        p = self.j.contas.provedores.get(conta_id)
        if p is None:
            return None
        valores = p.privacidade()
        status = p.privacidade_status()
        return {"valores": valores,
                "servico": self.j.contas.servico(conta_id),
                "status": pw.texto_status(*status) if status else ""}


class _ServicoDoApp:
    """O que a janela de um aplicativo de robo pede ao Telegram."""

    def __init__(self, janela, prov, conversa_id):
        self.janela, self.prov, self.conversa_id = janela, prov, conversa_id

    def compartilhar_telefone(self):
        return self.prov.compartilhar_telefone(self.conversa_id)

    def pagar(self, slug, fim):
        robos.pagar(self.janela, self.prov, self.conversa_id, slug=slug,
                    ao_fim=fim)

    def buscar_inline(self, consulta):
        conv = self.janela.indice.get((self.prov.conta.id, self.conversa_id))
        if conv is not None:
            robos.buscar_inline(self.janela, self.prov, conv, self.conversa_id,
                                consulta)

    def enviar_dados(self, rotulo, dados):
        self.prov.enviar_dados_do_app(self.conversa_id, rotulo, dados)

    def metodo(self, nome, params):
        return self.prov.metodo_do_app(self.conversa_id, nome, params)

    def pedir_escrita(self):
        return self.prov.permitir_escrita_do_robo(self.conversa_id)


def _id_mais_antigo(novo, atual):
    """True se o id `novo` e menor que o `atual` (ids numericos, como os do
    Telegram, que crescem na ordem das mensagens). Outros ids: False."""
    try:
        return int(novo) < int(atual)
    except (TypeError, ValueError):
        return False


def _chave_em_texto(conversa):
    """"conta|conversa": a chave guardada na ordem das fixadas."""
    return "%s|%s" % conversa.chave


class FilaDeIA:
    """Uma midia por vez: a proxima so comeca quando a anterior termina.

    `acabou` tambem atende ao download cancelado ou com erro, que nao passa
    pelo _ia_pronto.
    """

    def __init__(self, mensagens, ao_andar, ao_fim):
        self.mensagens = list(mensagens)
        self.total = len(self.mensagens)
        self.feitas = 0
        self.falhas = 0
        self.atual = None
        self.cancelada = False
        self.ao_andar = ao_andar
        self.ao_fim = ao_fim

    def contem(self, chave):
        return any(x.chave == chave for x in self.mensagens)

    def proxima(self):
        """Guarda e devolve a proxima mensagem, se houver."""
        if self.cancelada or self.atual is not None or \
                self.feitas >= self.total:
            return None
        self.atual = self.mensagens[self.feitas]
        return self.atual

    def acabou(self, falha=False):
        if self.cancelada or self.atual is None:
            return
        self.atual = None
        self.feitas += 1
        self.falhas += 1 if falha else 0
        self.ao_andar(self.feitas, self.total)
        if self.feitas >= self.total:
            self.ao_fim(self.falhas)

    def cancelar(self):
        self.cancelada = True
        self.atual = None


# Serviços em que o menu é reduzido (só Discord e Signal escondem o que não
# sabem fazer; Telegram e WhatsApp mantêm o menu sempre completo).
# Teams e Meet entregam pela API só uma parte das ações (sem chat ao vivo
# pela API, sem envio de texto no Meet), então entram na lista reduzida.
SERVICOS_MENU_REDUZIDO = ("discord", "signal", "teams", "meet")

# Itens do menu que dependem do serviço da conta em foco: chave do item ->
# regra. O que não está aqui é geral (vale para qualquer conta).
#   ("attr", "NOME")       -> o provedor precisa ter NOME verdadeiro
#   ("cria", "grupo")      -> "grupo" precisa estar em prov.CRIA
#   ("servico", ("x",..))  -> só nestes serviços
CAPACIDADES_DO_MENU = {
    # Novo
    "nova_chamada": ("attr", "suporta_chamadas"),
    "nova_chamada_video": ("attr", "suporta_video"),
    "meta_ai": ("servico", ("whatsapp",)),
    "nova_enquete": ("attr", "PODE_CRIAR_ENQUETE"),
    "postar_status": ("attr", "PODE_PUBLICAR_STATUS"),
    "novo_grupo": ("cria", "grupo"),
    "novo_topico": ("attr", "PODE_CRIAR_TOPICO"),
    "novo_canal": ("cria", "canal"),
    "nova_comunidade": ("cria", "comunidade"),
    "entrar_por_link": ("attr", "ENTRA_POR_LINK"),
    # Contatos
    "bloqueados": ("attr", "PODE_BLOQUEAR"),
    "bloquear_pessoa": ("attr", "PODE_BLOQUEAR"),
    # Conversas
    "comandos_robo": ("attr", "COMANDOS_DO_ROBO"),
    # Busca
    "busca_global": ("attr", "suporta_busca_global"),
    "busca_canais": ("attr", "suporta_busca_de_canais"),
    "buscar_faltam": ("servico", ("whatsapp",)),
    # Mensagens
    "ver_enquete": ("attr", "PODE_VOTAR"),
    "comentarios": ("attr", "PODE_COMENTAR"),
    "enviar_local": ("attr", "PODE_ENVIAR_LOCALIZACAO"),
    "enviar_contatos": ("attr", "PODE_ENVIAR_CONTATOS"),
    "agendar": ("attr", "PODE_AGENDAR"),
    "ver_agendadas": ("attr", "PODE_AGENDAR"),
    "recompartilhar_status": ("attr", "PODE_RECOMPARTILHAR_STATUS"),
    "fixar_msg": ("attr", "PODE_FIXAR"),
    # Chamadas
    "ligar": ("attr", "suporta_chamadas"),
    "ligar_video": ("attr", "suporta_video"),
    "ligar_gravar": ("attr", "suporta_gravar"),
    "chat_de_voz": ("attr", "suporta_chat_de_voz"),
    "chat_de_voz_iniciar": ("attr", "suporta_chat_de_voz"),
    "chat_de_voz_quem": ("attr", "suporta_chat_de_voz"),
    "chat_de_voz_sair": ("attr", "suporta_chat_de_voz"),
    "chamada_adicionar": ("attr", "suporta_adicionar_na_chamada"),
    "chamada_link_criar": ("attr", "suporta_chamada_por_link"),
    "chamada_link_criar_video": ("attr", "suporta_chamada_por_link"),
    "chamada_link_entrar": ("attr", "suporta_chamada_por_link"),
    "chamada_gravar": ("attr", "suporta_gravar"),
    "chamada_atender_gravar": ("attr", "suporta_gravar"),
    "chamada_camera": ("attr", "suporta_video"),
    "chamada_tela": ("attr", "suporta_tela"),
    "chamada_som_pc": ("attr", "suporta_som_pc"),
}


def item_do_menu_permitido(chave, prov, servico, regras=None):
    """False quando o serviço da conta em foco não sabe fazer a ação do
    item do menu (o item some do menu); True quando sabe ou é geral.
    Só o Discord e o Signal têm menu reduzido: no Telegram e no WhatsApp
    o menu fica sempre completo (nada é escondido)."""
    if servico not in SERVICOS_MENU_REDUZIDO:
        return True
    regra = (CAPACIDADES_DO_MENU if regras is None else regras).get(chave)
    if regra is None or prov is None:
        return True
    tipo, valor = regra
    if tipo == "servico":
        return servico in valor
    try:
        if tipo == "cria":
            return valor in (getattr(prov, "CRIA", ()) or ())
        v = getattr(prov, valor, False)
        if callable(v):
            v = v()
        return bool(v)
    except Exception:
        return False


class Janela(wx.Frame):
    def __init__(self, cfg, banco, barramento):
        super().__init__(None, title=NOME, size=(1000, 700))
        try:
            from aurora_social.interface import bandeja
            self.SetIcon(bandeja.icone_do_app())
        except Exception:             # sem icone, so fica o padrao do Windows
            pass
        from aurora_social.nucleo import grupo as ng
        ng.limpar_fotos_temporarias()      # sobras de uma vez que nao fechou
        self.cfg = cfg
        m.definir_meu_nome(cfg.get("como_me_chamar"))
        m.definir_ocultar_telefone(cfg.get("ocultar_telefone_sem_nome"))
        ui_salvar.definir_cfg(cfg)
        self.banco = banco
        self.contas = None            # definido por quem cria a janela
        self.midias = None            # gerente de downloads (idem)
        self.fala = Fala()
        pacotes_de_som.migrar_antigos(cfg)
        pacotes_de_som.migrar_liga_desliga(cfg)
        pacotes_de_som.migrar_tipos_de_conversa(cfg)
        self._carregar_sons()
        self._carregar_limites_ia()
        self._migrar_bots_para_as_listas()
        m.definir_modo_previa(cfg.get("previa_links"))
        self._carregar_previa_de_links()
        self.conversas = []           # as do filtro, pela ultima mensagem
        self.busca = ""               # texto do campo de busca de conversas
        self._sem_whatsapp = ""       # motivo do ultimo telefone nao achado
        self.trancadas_liberadas = False   # codigo secreto digitado agora
        self._atividade = time.monotonic()   # ultima tecla apertada
        self._vigia_trancadas = False       # o relogio das trancadas roda
        self._tipos_atuais = m.tipos_visiveis(
            False, bool(cfg.get("online_lista")))
        self._buscando = False        # evita tratar a limpeza do campo
        self.filtro_tipo = self._filtro_tipo_salvo(cfg)
        self.filtro_conta = cfg.get("filtro_conta") or m.CONTA_TODAS
        self._opcoes_conta = []       # (valor, rotulo) da caixa de contas
        # terceira caixa: pastas do Telegram / listas do WhatsApp da conta
        # unica escolhida (nucleo/pastas.py)
        self.filtro_pasta = ""
        self._opcoes_pasta = []       # (valor, rotulo) da caixa de pastas
        self._pastas_ids = {}         # pasta -> ids das conversas
        self._conta_pasta = None      # conta a que a caixa se refere
        # filtros personalizados (nucleo/filtros_personalizados.py)
        self.filtros_pers = filtros_nucleo.normalizar(
            cfg.get("filtros_personalizados"))
        self.filtro_pers_id = cfg.get("filtro_personalizado") or ""
        self._chaves_conv = []        # chave de cada item da lista
        self._rotulos_conv = []       # texto de cada item da lista
        # rajadas (fila do WhatsApp ao abrir): a lista e refeita uma vez por
        # intervalo, nao a cada mensagem ou recibo (ver _refazer_lista_logo)
        self._lista_refeita_em = 0.0
        self._lista_agendada = False
        self._conversas_pendentes = {}    # conta -> ConversasAtualizadas
        self._novas_na_espera = set()     # chaves vindas por mensagem nova
        self._acoes_enviadas = []     # respostas de botao esperando resultado
        self._acompanhando = None     # (chave, id, janela) da localizacao
        self._links_esperando = []    # links de fora: esperam a conta conectar
        self._tentativas_de_link = 0
        dialogos.abrir_por_dentro = self._abrir_link_por_dentro
        self.rascunhos = {}           # texto nao enviado de cada conversa
        self.indice = {}              # chave -> Conversa
        # comunidades do WhatsApp agrupadas na lista (so na memoria, refeitas
        # a cada _ordenar): item da comunidade e seus grupos
        self._comunidades = {}        # chave da comunidade -> Conversa
        self._membros = {}            # chave da comunidade -> [Conversa]
        self._ocultas = set()         # chaves dos grupos dentro delas
        # a mesma pessoa em duas contas do WhatsApp, numa conversa so (so na
        # memoria, refeita a cada _ordenar)
        self._irmas = {}              # chave da principal -> [Conversa irmas]
        self._irma_de = {}            # chave da irma -> chave da principal
        self._item_junto = {}         # chave da principal -> copia para a tela
        self._previa_de = {}          # chave da principal -> chave da previa
        self._conta_do_envio = None   # (chave, conta_id, quando): escolha recente
        self.previas = {}      # chave -> (data, trecho, autor, estado da ultima)
        self._previa_ids = {}  # chave -> id da mensagem da previa (desempate)
        self._previas_lidas = False   # as do banco ja foram lidas?
        self.reacoes_novas = {}       # chave -> reacoes novas as minhas msgs
        self.quem_reagiu = {}         # chave -> [(quem, emoji)] dessas reacoes
        self.cache = {}             # chave da conversa -> [Mensagem]
        self._janelas = {}            # chave -> mensagens mantidas, se a pessoa
                                      # subiu alem do "por vez" com Home
        self._buscando_antigas = set()  # chaves com pedido em andamento
        self.atual = None             # chave da conversa aberta
        self.marcador_n = 0           # nao lidas ao abrir a conversa
        self.marcador_id = None       # id da 1a nao lida (quando conhecido)
        self._formas_cache = {}       # (conta, remetente) -> enderecos dele
        self._filtro_autor = None     # {"nome", "formas", "minha"}: so as dele
        self._thread = None           # id da raiz da thread aberta
        self._respostas_das_raizes = {}   # raiz -> respostas (so com threads)
        self.esperando_servidor = False
        self.selecao_automatica = True
        self._itens_msgs = []         # texto de cada item da lista
        self.alvo_inicial = None      # ponto guardado da conversa aberta
        self.volta_para = []          # ids de onde a pessoa pulou (Esc volta)
        self.carga_inicial = False
        self.aguardando_foco = False  # esperando o servico para dar o foco
        self.mapa = [None]            # por item da lista: msg id, MARCADOR...
        self.resposta_a = None
        self.mencoes = []             # quem foi mencionado (@) na caixa
        self._membros_grupo = {}      # chave da conversa -> lista de membros
        self._carregando_membros = None
        self.cofre_ia = cofre_ia.Cofre(
            os.path.join(config.pasta_dados(), "ia_chaves.json"))
        prov_ia.definir_url_personalizada(
            self.cfg.get("ia_url_personalizada"))
        # a IA roda em outra thread: o que ela aprende dos limites e gravado
        # na thread da janela
        limites_ia.carregar(
            self.cfg.get("ia_limites_aprendidos"),
            lambda d: wx.CallAfter(self.cfg.set, "ia_limites_aprendidos", d))
        self._ocultas = []        # [(nome, janela)] escondidas pela pessoa
        self._ia_pendentes = {}   # chave da mensagem -> esperando o download
        self._bme_pendentes = {}  # idem, para o Be My Eyes
        self._copia_pendente = {}  # chave -> mensagem a copiar ao baixar
        self._ia_ocupadas = set()  # mensagens que a IA esta processando
        self._lote_resumo = None   # midias sendo processadas para um resumo
        self._fila_ia = None      # fila manual de transcricao/descricao
        self._ia_do_lote = set()   # as dele: sem fala a cada uma
        self._ia_canceladas = set()  # esperavam a vez e nao devem mais sair
        self._ia_texto_ocupada = False     # redigir, resumir, corrigir
        self._ia_vagas = threading.Semaphore(2)    # pedidos automaticos
        self.avisos_de_chamada = {}   # (conta, chamada) -> janela de aviso
        self.espera_de_chamada = None  # segunda chamada tocando (experimental)
        self._encaminhando = False     # encaminhamento em lote em andamento
        self._fila_enc = []            # envios esperando a vez (so na memoria)
        self._enc = {}
        self._ultima_busca = None     # criterios da busca por criterios
        self._quadro_de_video_pendente = False
        self.presenca = None      # ev.Presenca (online / visto) da aberta
        self.online_do_grupo = None   # quantos membros do grupo aberto online
        self.digitando = None     # (ev.Presenca, expira) da conversa aberta
        self.online = online_nucleo.Registro()    # quem esta conectado
        self._online_set = frozenset()     # chaves online, para os filtros
        self._online_extras = {}   # chave -> Conversa (pessoas dos grupos)
        self._online_varrendo = {}  # conta -> verificando agora
        self._online_ultima = {}    # conta -> monotonic da ultima verificacao
        self._online_ultima_aviso = {}   # idem, do acompanhamento do aviso
        self._online_feitas = {}    # conta -> pessoas verificadas
        self._online_falar = False  # a pessoa pediu a lista: falar o andamento
        self._online_refresco = None  # CallLater da lista, para juntar rajadas
        self.editando = None     # mensagem minha que esta sendo editada
        self._rascunho_da_edicao = ""
        self._escrita_liberada = True   # a conversa aberta aceita mensagens
        self._caiu = set()        # contas que cairam (som de reconectada)
        self._leitura_pendente = set()   # chegou com a janela sem foco: a
        # conta ainda nao foi avisada de que foi lida
        self._texto_adiado = False    # linha de mensagem esperando a selecao sair
        self._queda_avisada = set()   # quedas que passaram do prazo e tocaram
        self._quedas = {}         # conta -> numero da queda em andamento
        self._quem_cache = {}     # quem enviou, p/ mensagens sem autor
        self._de_grupo = {}       # resposta em particular -> msg do grupo
        # modo de selecao (Control Espaco): marcas em varias conversas ou
        # mensagens para agir de uma vez pelo menu de contexto
        self.modo_conv, self.marc_conv = False, set()    # chaves de conversa
        self.modo_msg, self.marc_msg = False, set()      # ids de mensagem
        self._salvando = None     # a conversa sendo salva num .zip
        self.anexos = []          # midias coladas na caixa, a enviar com o Enter
        self.locais = 0               # contador de mensagens "enviando"
        # local-N -> o que foi mandado, para tentar de novo se falhar
        self._anexos_locais = {}
        self._lotes = {}   # chave -> [enviados, com erro] da fila de arquivos
        self.sincronia = {}           # conta_id -> (percentual, quando)
        self.audio = None             # (chave, Reprodutor) tocando sem janela
        self.interrompidas = {}       # conta_id -> % em que a sincronia parou
        self.progresso_midias = {}    # chave da midia -> percentual
        self.abrindo = None           # chave da midia que abre ao baixar
        self.abrindo_abrir = True     # False: so baixar, sem abrir
        self.progresso_falado = 0
        self._barras = {}             # chave -> JanelaDeProgresso aberta
        self._inicio_progresso = {}   # chave -> quando o avanco comecou
        self.progresso_envios = {}    # (conta, conversa) -> % do envio
        self._envio_falado = {}       # idem: ultimo marco falado
        self.estados = {}             # conta_id -> estado
        self.pareamentos = {}         # conta_id -> DialogoPareamento
        # telefone do ultimo codigo pedido e o que refazer sozinho quando a
        # conexao fechou antes do pedido (conta_id -> telefone)
        self._telefone_do_codigo = {}
        self._regerar_codigo = {}
        self.pareamento_recusado = set()
        self._migrar_estilo_antigo(cfg)
        self._proximo_chave = None    # audio que toca em sequencia
        self._seq_tocados = 0         # audios da sequencia atual, apos o 1o
        self.chamada = None           # nucleo.chamadas.Chamada em curso
        # motor da chamada no navegador (Meet/Teams): Chrome oculto + CDP.
        # Um só para a sessão; a página da chamada fica nele.
        self.motor_navegador = None
        self._toque_ultima_interacao = time.monotonic()
        self.dlg_chamada = None       # DialogoChamada aberto
        self.em_andamento = {}        # (conta, grupo) -> id da chamada em
        #                               grupo do WhatsApp que ainda dura
        self.chat_voz = None          # nucleo.chat_de_voz.ChatDeVoz em curso
        self.dlg_chat_voz = None      # DialogoChatDeVoz aberto
        self.vozes = {}               # (conta, conversa) -> ao_vivo: tem chat
        #                               de voz ou live em andamento
        self._gravacao_rapida = None  # {"gravador", "origem"} gravando por atalho
        self._tempo_gravacao_titulo = None   # (segundos, pausada) no titulo
        _contar_espera_da_pessoa()
        self._pulso = RelogioDePulso()     # mede as travadas da janela
        wx.CallAfter(self._pulso.iniciar)  # só com o laço de eventos rodando
        self._timer_titulo_gravacao = wx.Timer(self)
        self.Bind(wx.EVT_TIMER, self._tick_titulo_gravacao)
        # relógio da árvore do Discord: não lidas/menções e quem está nas
        # salas de voz, em tempo real, sem refazer a árvore
        try:
            self._relogio_arvore = wx.Timer(self)
            self.Bind(wx.EVT_TIMER, self._tic_arvore_discord,
                      self._relogio_arvore)
            self._relogio_arvore.Start(4000)
        except Exception:
            self._relogio_arvore = None
        self._busca_global_volta = None   # {"estado", "chave"}: Esc volta a ela
        self._bandeja = None          # icone da area de notificacao
        self._saindo = False          # True: fechar e sair de verdade
        self.vigiar_o_fim = None      # chamada ao fechar, ver __main__
        self._fechando_modais = False
        self._windows_ate = 0.0       # o Windows pediu para encerrar a sessao
        self._fora_do_alttab = False  # em segundo plano: so na barra de tarefas
        self._espera_de_versao = None   # temporizador da busca periodica
        self._bancos_alertados = set()  # bancos ja avisados como danificados
        self._copia_conferida = None    # ver copia_oficial; None: ainda nao
        self._trava_da_copia = threading.Lock()
        self._versao_ja_avisada = ""    # nao repete a janela a cada consulta
        self._versao_pendente = None    # achada em segundo plano: mostra na volta
        # atalhos que valem em qualquer programa (RegisterHotKey), cada um
        # com o seu id: funcao -> id
        self._treinando = False       # modo de treinamento do teclado
        self._ids_globais = {
            chave: (wx.NewIdRef().GetId() if hasattr(wx, "NewIdRef")
                    else 9001 + n)
            for n, chave in enumerate(ATALHOS_GLOBAIS)}
        # funcoes que aceitam atalho (os itens de menu e outras) e o que a
        # pessoa mudou; os rotulos sem atalho de cada item ficam em
        # _base_menu e o atalho entra na hora (ver _atualizar_atalhos)
        self.atalhos = nucleo_atalhos.Registro(cfg.get("atalhos") or {})
        self._base_menu = {}
        self._menu_do_item = {}
        self._criar_menus()
        # decidido uma vez ao abrir: trocar de lista com a janela aberta
        # confundiria o leitor de tela
        self.modo_exibicao = aparencia.modo(cfg.get("modo_exibicao"))
        log.info("modo de exibição: %s", self.modo_exibicao)
        self._criar_controles()
        self._rotular_controles()
        self._sincronizar_filtros_personalizados()
        self.CreateStatusBar()
        self._aplicar_letra()
        self.Bind(wx.EVT_CLOSE, self._ao_fechar)
        if hasattr(wx, "EVT_CHILD_FOCUS"):
            self.Bind(wx.EVT_CHILD_FOCUS, self._ajustar_tabela_de_atalhos)
        if hasattr(wx, "EVT_HOTKEY"):
            self.Bind(wx.EVT_HOTKEY, self._ao_atalho_global)
        self._atualizar_bandeja()
        self._registrar_atalho_global()
        if hasattr(wx, "EVT_ICONIZE"):      # minimizar esconde as trancadas
            self.Bind(wx.EVT_ICONIZE, self._ao_minimizar)
        if hasattr(wx, "EVT_ACTIVATE"):
            self.Bind(wx.EVT_ACTIVATE, self._ao_ativar)
        self.Bind(wx.EVT_CHAR_HOOK, self._char_hook)
        barramento.ouvir(self._ao_evento)
        self.lista_msgs.Set([TEXTO_SEM_CONVERSA])
        self.Centre()

    # ============================================================ montagem
    def _criar_menus(self):
        barra = wx.MenuBar()
        self.itens = {}

        def item(menu, chave, rotulo, tipo="normal"):
            # o atalho do rotulo e o padrao; o que vale (e aparece) e posto
            # por _atualizar_atalhos, que le o que a pessoa escolheu
            base, _, padrao = rotulo.partition("\t")
            if tipo == "check":
                it = menu.AppendCheckItem(wx.ID_ANY, base)
            elif tipo == "radio":
                it = menu.AppendRadioItem(wx.ID_ANY, base)
            else:
                it = menu.Append(wx.ID_ANY, base)
            self.itens[chave] = it
            self._base_menu[chave] = base
            self._menu_do_item[chave] = menu
            self._padrao_menu[chave] = padrao
            return it

        self._padrao_menu = {}

        # Menu vertical: uma unica entrada na barra, aberta pelo Alt, com as
        # secoes como submenus (seta para a direita), na ordem: Novo, Ir para,
        # Mensagens, Conversas, Busca, Contatos, Chamadas, Midias, Exibir,
        # Ferramentas e Ajuda. E um menu nativo: o NVDA le como qualquer outro.
        raiz = wx.Menu()

        m_novo = wx.Menu()
        item(m_novo, "nova_msg", "Nova &mensagem...\tCtrl+N")
        item(m_novo, "nova_chamada", "Nova &chamada...")
        item(m_novo, "nova_chamada_video", "Nova chamada de &vídeo...")
        item(m_novo, "meta_ai", "Conversa com a Meta &AI")
        item(m_novo, "nova_enquete", "Nova &enquete...")
        item(m_novo, "novo_contato", "Novo c&ontato...")
        item(m_novo, "postar_status", "Novo &status ou história...\t"
                                      "Ctrl+Shift+U")
        item(m_novo, "adicionar_conta", "Nova co&nta...")
        item(m_novo, "novo_grupo", "Novo &grupo...")
        item(m_novo, "novo_topico", "Novo &tópico no grupo...")
        item(m_novo, "novo_canal", "Novo c&anal...")
        item(m_novo, "nova_comunidade", "Nova comuni&dade...")
        item(m_novo, "entrar_por_link", "Entrar em um grupo por &link...")

        m_ir = wx.Menu()
        item(m_ir, "ir_conv", "Ir para a lista de &conversas\tAlt+1")
        item(m_ir, "ir_msgs", "Ir para a lista de &mensagens\tAlt+3")
        item(m_ir, "ir_caixa", "Ir para o campo &editável\tCtrl+E")
        item(m_ir, "ir_filtro_conta",
             "Ir para o filtro de &serviço ou conta\tAlt+4")
        item(m_ir, "ir_filtro_tipo",
             "Ir para o f&iltro de tipo de conversa\tAlt+5")
        item(m_ir, "ir_pasta", "Ir para a caixa de pastas ou &listas\tAlt+6")
        m_tipos = wx.Menu()
        for valor, rotulo in m.FILTROS_TIPO:
            item(m_tipos, "tipo_" + valor, rotulo)
        m_ir.AppendSubMenu(m_tipos, "&Tipo de conversa")
        item(m_ir, "ir_respondida", "Ir para a mensagem respondi&da")
        item(m_ir, "ir_citacao_proxima",
             "Próxima menção ou res&posta a mim")
        item(m_ir, "ir_citacao_anterior",
             "Menção ou resposta a mim an&terior")
        item(m_ir, "ir_navegador", "Ir para o &navegador interno")
        item(m_ir, "mostrar_oculta",
             "Mostrar a janela &oculta\tCtrl+Shift+O")

        m_ctt = wx.Menu()
        item(m_ctt, "contatos", "&Gerenciar contatos...")
        item(m_ctt, "salvar_pessoa",
             "&Salvar a pessoa desta conversa como contato...")
        item(m_ctt, "salvar_autor",
             "Salvar quem enviou a &mensagem como contato...")
        m_ctt.AppendSeparator()
        item(m_ctt, "bloqueados", "Contatos &bloqueados...")
        item(m_ctt, "bloquear_pessoa",
             "Bloquear ou &desbloquear a pessoa desta conversa...")

        m_conv = wx.Menu()
        item(m_conv, "nao_lidas", "Mensagens &não lidas (marcador ou próxima "
                                  "conversa)\tAlt+2")
        item(m_conv, "marcar_lida", "Marcar a conversa como &lida")
        m_conv.AppendSeparator()
        item(m_conv, "abrir_conv", "&Abrir a conversa selecionada")
        item(m_conv, "arquivar", "Ar&quivar ou desarquivar a conversa")
        item(m_conv, "salvar_conv", "Sal&var o conteúdo da conversa...")
        item(m_conv, "detalhes_conv", "Detalhes da con&versa..." + chr(9) +
             "Ctrl+I")
        item(m_conv, "comandos_robo", "Comandos do ro&bô...")
        item(m_conv, "fixar", "&Fixar ou desafixar a conversa")
        item(m_conv, "silenciar", "Sile&nciar ou reativar o som da conversa")
        item(m_conv, "limpar_conversa",
             "Lim&par a conversa (aqui e no celular)")
        item(m_conv, "atualizar", "A&tualizar a lista de conversas\tF5")

        m_busca = wx.Menu()
        item(m_busca, "buscar_conv", "Bus&car conversa\tCtrl+F")
        item(m_busca, "busca_criterios", "Busca por crit&érios...")
        item(m_busca, "busca_global", "Busca &global no Telegram...")
        item(m_busca, "busca_canais", "Buscar canais do &WhatsApp...")
        item(m_busca, "buscar_faltam",
             "Buscar mensagens que &faltam no celular")

        m_msg = wx.Menu()
        item(m_msg, "ver_enquete", "Ver e votar na enquete...")
        item(m_msg, "comentarios", "Ver os comentários do post...")
        item(m_msg, "enviar_msg", "Enviar a mensagem digitada\tCtrl+Enter")
        item(m_msg, "enviar_local", "Enviar a minha &localização...")
        item(m_msg, "enviar_contatos", "Enviar con&tatos...")
        item(m_msg, "agendar", "Agen&dar a mensagem digitada...	Ctrl+Shift+P")
        item(m_msg, "ver_agendadas", "Mensagens agen&dadas...")
        m_msg.AppendSeparator()
        item(m_msg, "responder_particular", "Responder em &particular")
        item(m_msg, "responder", "&Responder\tCtrl+Shift+R")
        item(m_msg, "copiar", "&Copiar texto\tCtrl+C")
        item(m_msg, "copiar_conteudo",
             "Copiar a mídia ou escolher o que copiar...\tCtrl+Shift+C")
        item(m_msg, "copiar_ia", "Copiar a transcrição ou descrição")
        item(m_msg, "transcrever_descrever",
             "Transcrever o áudio ou descrever a mídia selecionada")
        item(m_msg, "detalhes", "&Detalhes\tAlt+Enter")
        item(m_msg, "editar_msg", "Edi&tar mensagem	F2")
        item(m_msg, "reagir", "Re&agir à mensagem...\tCtrl+Shift+G")
        item(m_msg, "inserir_emoji", "Inserir e&moji...\tCtrl+.")
        item(m_msg, "ortografia", "&Verificar ortografia da mensagem\tF7")
        item(m_msg, "encaminhar", "&Encaminhar...	Ctrl+Shift+E")
        item(m_msg, "recompartilhar_status", "Recompartilhar o status...")
        item(m_msg, "favoritar_msg",
             "&Favoritar ou desfavoritar a mensagem\tCtrl+Shift+F")
        item(m_msg, "fixar_msg", "Fi&xar ou desafixar a mensagem")
        m_ia = wx.Menu()
        item(m_ia, "ia_corrigir", "&Corrigir o texto digitado")
        item(m_ia, "ia_redigir",
             "&Redigir a mensagem a partir do que digitei")
        item(m_ia, "ia_redigir_tom",
             "Redigir com um &tom à escolha...")
        item(m_ia, "ia_traduzir", "&Traduzir o texto digitado...")
        item(m_ia, "ia_traduzir_msg", "Traduzir a mensagem sele&cionada...")
        item(m_ia, "ia_resumir_msg", "Resumir a &mensagem selecionada...")
        item(m_ia, "ia_resumir_conv", "Resumir a c&onversa...")
        item(m_ia, "ia_resumir_nao_lidas", "Resumir as mensagens &não lidas")
        m_msg.AppendSubMenu(m_ia, "Inteligência a&rtificial")
        item(m_msg, "apagar_msg", "&Apagar mensagem...")
        m_msg.AppendSeparator()
        item(m_msg, "abrir_midia", "&Abrir mídia\tCtrl+O")
        item(m_msg, "baixar_midia", "&Baixar mídia sem abrir\tCtrl+B")
        item(m_msg, "salvar_midia", "Salvar a mídia em um ar&quivo...")

        m_cham = wx.Menu()
        item(m_cham, "ligar", "&Ligar para esta conversa\tCtrl+Shift+L")
        item(m_cham, "ligar_video", "Ligar com &vídeo")
        item(m_cham, "ligar_gravar",
             "Ligar e gravar a conversa desde o &início")
        item(m_cham, "chamada_atender_gravar",
             "Atender e &gravar a chamada que está tocando")
        item(m_cham, "chamada_gravar",
             "Gravar ou parar de gravar a c&hamada\tCtrl+Shift+Y")
        item(m_cham, "chamada_camera", "Ligar ou desligar a &câmera")
        item(m_cham, "chamada_tela",
             "Compartilhar ou parar de compartilhar a &tela")
        item(m_cham, "chamada_som_pc",
             "Compartilhar ou parar de compartilhar o so&m do computador")
        item(m_cham, "chamada_janela",
             "Mostrar a &janela da chamada\tCtrl+Shift+J")
        item(m_cham, "chamada_mudo",
             "&Silenciar ou ativar o microfone\tCtrl+Shift+K")
        item(m_cham, "chamada_tempo", "&Falar há quanto tempo a chamada dura")
        item(m_cham, "chamada_desligar", "&Desligar\tCtrl+Shift+H")
        m_cham.AppendSeparator()
        item(m_cham, "chamada_link_entrar",
             "Entrar em chamada por lin&k... (experimental)")
        item(m_cham, "chamada_link_criar",
             "Criar link de c&hamada de voz (experimental)")
        item(m_cham, "chamada_link_criar_video",
             "Criar link de chamada de víd&eo (experimental)")
        m_cham.AppendSeparator()
        # Chamada no navegador (Meet/Teams): a página roda oculta e estes
        # itens clicam os botões dela (websocket do CDP).
        item(m_cham, "chamada_nav_microfone", "Chamada do navegador: &microfone")
        item(m_cham, "chamada_nav_camera", "Chamada do navegador: &câmera")
        item(m_cham, "chamada_nav_tela", "Chamada do navegador: compar&tilhar tela")
        item(m_cham, "chamada_nav_mao", "Chamada do navegador: &mão levantada")
        item(m_cham, "chamada_nav_chat", "Chamada do navegador: &chat")
        item(m_cham, "chamada_nav_legendas", "Chamada do navegador: l&egendas")
        item(m_cham, "chamada_nav_participantes", "Chamada do navegador: &participantes")
        item(m_cham, "chamada_nav_mostrar", "Chamada do navegador: &mostrar a janela")
        item(m_cham, "chamada_nav_encerrar", "Chamada do navegador: encerr&ar")
        item(m_cham, "chamada_sala",
             "&Sala de espera da chamada por link... (experimental)")
        item(m_cham, "chamada_aprovacao",
             "Exigir aprovação para entrar pelo lin&k (liga ou desliga)")
        item(m_cham, "chamada_reagir",
             "&Reagir na chamada por link...")
        item(m_cham, "chamada_mao",
             "Levantar ou baixar a &mão na chamada por link")
        item(m_cham, "chamada_maos",
             "Dizer quem está com a mão levantada na chamada por link")
        item(m_cham, "chamada_video_de",
             "Escolher de quem ver o &vídeo na chamada por link...")
        item(m_cham, "chamada_historico",
             "Ver o histórico da chamada por link...")
        item(m_cham, "chat_de_voz",
             "&Entrar no chat de voz ou live desta conversa (experimental)")
        item(m_cham, "chamada_adicionar",
             "&Adicionar participantes à chamada (experimental)")
        item(m_cham, "chat_de_voz_iniciar",
             "&Iniciar um chat de voz nesta conversa (experimental)")
        item(m_cham, "chat_de_voz_quem",
             "Dizer &quem está falando no chat de voz")
        item(m_cham, "chat_de_voz_sair", "Sair do &chat de voz")
        item(m_cham, "ver_chamadas", "Ver o &histórico de chamadas...")

        m_mid = wx.Menu()
        m_baixar = wx.Menu()
        for valor, nome in next(o for o in config.OPCOES
                                if o.chave == "midias_baixar").escolhas:
            it = item(m_baixar, "baixar_" + valor, nome, "radio")
            self.Bind(wx.EVT_MENU,
                      lambda e, v=valor: self._mudar_baixar(v), it)
        m_mid.AppendSubMenu(m_baixar, "&Quando baixar as mídias")
        m_mid.AppendSeparator()
        item(m_mid, "anexar", "&Anexar e enviar arquivo como "
                              "documento...\tCtrl+Shift+A")
        item(m_mid, "gravar_mic", "Gravar nota de voz (começa; apertar de "
                                  "novo envia)\tCtrl+Shift+M")
        item(m_mid, "gravar_som", "Gravar o &som do computador (começa; "
                                  "apertar de novo envia)\tCtrl+Shift+S")
        item(m_mid, "gravar_som_mic", "Gravar o som do computador e o "
                                      "microfone (começa; apertar de novo "
                                      "envia)\tCtrl+Shift+B")
        item(m_mid, "gravar_pausa",
             "Pausar ou continuar a gravação por atalho")
        item(m_mid, "gravar_descartar",
             "Descartar a gravação por atalho (sem enviar)")
        item(m_mid, "gravar_tempo",
             "Falar o tempo da gravação em andamento")
        item(m_mid, "gravar_mic_janela",
             "Gravar nota de voz em uma &janela...")
        item(m_mid, "gravar_som_janela",
             "Gravar o som do computador em uma ja&nela...")
        m_mid.AppendSeparator()
        item(m_mid, "dispositivos_som",
             "&Dispositivos de som (saída e microfone)...")
        item(m_mid, "audio_janela",
             "Ao tocar um áudio: só tocar ou abrir o &player...")
        item(m_mid, "audio_sequencia",
             "&Sequência de áudios...")
        item(m_mid, "audio_voltar", "Voltar &5 segundos no áudio\t"
                                    "Ctrl+Shift+Left")
        item(m_mid, "audio_avancar", "Avançar 5 s&egundos no áudio\t"
                                     "Ctrl+Shift+Right")
        item(m_mid, "audio_voltar_mais", "Voltar 30 segundos no áudio\t"
                                         "Ctrl+Shift+PgUp")
        item(m_mid, "audio_avancar_mais", "Avançar 30 segundos no áudio\t"
                                          "Ctrl+Shift+PgDn")
        item(m_mid, "vel_mais", "Áudio mais &rápido\tCtrl+Shift+Up")
        item(m_mid, "vel_menos", "Áudio mais le&nto\tCtrl+Shift+Down")
        item(m_mid, "vel_normal", "&Velocidade normal do áudio\tCtrl+Shift+0")
        item(m_mid, "vel_escolher", "&Escolher a velocidade do áudio...")
        item(m_mid, "vel_passo",
             "Quanto a velocidade muda a cada &vez...")
        item(m_mid, "volume_mais",
             "Aumentar o volume das mensagens de voz em 5%")
        item(m_mid, "volume_menos",
             "Diminuir o volume das mensagens de voz em 5%")
        item(m_mid, "midias_limite",
             "&Tamanho máximo do download automático...")
        item(m_mid, "midias_confirmar",
             "Perguntar antes de baixar arquivos &grandes...")
        item(m_mid, "midias_espaco", "Ver quanto &espaço as mídias ocupam")
        item(m_mid, "midias_limpar",
             "Apagar as mídias já bai&xadas do computador...")

        m_exib = wx.Menu()
        m_lista = wx.Menu()
        for chave_lc, rotulo_lc in lista_conv_nucleo.ITENS:
            item(m_lista, "lista_" + chave_lc, rotulo_lc, "check")
        m_lista.AppendSeparator()
        item(m_lista, "lista_ordem", "&Ordem das informações...")
        item(m_lista, "lista_padrao", "&Restaurar o padrão")
        m_exib.AppendSubMenu(m_lista, "&Lista de conversas")
        m_lista_msg = wx.Menu()
        for chave_lm, rotulo_lm in lista_msg_nucleo.ITENS:
            item(m_lista_msg, "listam_" + chave_lm, rotulo_lm, "check")
        m_lista_msg.AppendSeparator()
        item(m_lista_msg, "listam_so_quando_muda",
             "Nome de quem enviou só &quando muda", "check")
        item(m_lista_msg, "listam_ordem", "&Ordem das informações...")
        item(m_lista_msg, "listam_padrao", "&Restaurar o padrão")
        m_exib.AppendSubMenu(m_lista_msg, "Lista de mensa&gens")
        m_exib.AppendSeparator()
        rotulos = {o.chave: o.rotulo for o in config.OPCOES}
        for chave in ("falar_novas", "falar_novas_outras_conversas",
                      "falar_novas_fora_do_aurora_social", "confirmar_envio",
                      "falar_reacoes"):
            item(m_exib, chave, rotulos[chave], "check")

        m_dep = wx.Menu()
        item(m_dep, "dep_msg", "Depurar esta &mensagem\tCtrl+Shift+D")
        item(m_dep, "dep_conv", "Depurar esta &conversa")
        m_dep.AppendSeparator()
        item(m_dep, "depuracao", "&Modo de depuração (guardar a estrutura "
                                 "das mensagens novas)", "check")
        item(m_dep, "log_detalhado", "&Registro técnico detalhado do "
                                     "WhatsApp (vale na próxima abertura)",
             "check")

        m_aj = wx.Menu()
        item(m_aj, "guia", "&Guia de uso\tF1")
        item(m_aj, "ajuda", "&Teclas de atalho\tShift+F1")
        item(m_aj, "treinamento", "T&reinamento do teclado\tCtrl+F1")
        item(m_aj, "novidades", "&Novidades desta versão")
        item(m_aj, "pagina_projeto", "&Página do projeto na internet")
        item(m_aj, "colaborar", "Colaborar &financeiramente...")
        item(m_aj, "feedback", "&Feedback: relatar um problema ou sugerir "
                               "algo...")
        item(m_aj, "atualizacoes", "&Verificar atualizações...")
        item(m_aj, "uso_dados", "Ver o que o compartilhamento de &uso envia...")
        item(m_aj, "exportar_logs", "E&xportar logs...")
        item(m_aj, "logs", "Abrir a pasta de &logs")
        item(m_aj, "pasta_sons", "Abrir a pasta de s&ons")
        m_aj.AppendSubMenu(m_dep, "&Depurar")
        item(m_aj, "sobre", "&Sobre o %s" % NOME)

        m_fer = wx.Menu()
        item(m_fer, "gerenciar_contas", "&Gerenciar contas...")
        item(m_fer, "reconectar", "Reco&nectar as contas")
        item(m_fer, "editar_perfil", "Editar o &meu perfil...")
        m_fer.AppendSeparator()
        item(m_fer, "backup", "Fazer &backup...")
        item(m_fer, "restaurar_backup", "&Restaurar backup...")
        item(m_fer, "configuracoes", "C&onfigurações...\tCtrl+,")
        m_fer.AppendSeparator()
        item(m_fer, "instalar", "&Instalar o %s neste computador..." % NOME)
        item(m_fer, "criar_portatil", "Criar cópia &portátil...")
        item(m_fer, "desinstalar", "&Desinstalar o %s..." % NOME)
        m_fer.AppendSeparator()
        item(m_fer, "discord_marcar_lidos",
             "&Marcar tudo como lido no Discord...")
        item(m_fer, "discord_sair_servidores",
             "S&air de servidores do Discord...")
        m_fer.AppendSeparator()
        item(m_fer, "abrir_atalhos", "Personalizar os &atalhos...")
        item(m_fer, "esconder_janela",
             "&Minimizar a janela e continuar em segundo plano")
        item(m_fer, "reiniciar", "Reiniciar o Tele&Zapp")
        item(m_fer, "sair", "&Sair\tCtrl+Q")

        self._esconder_itens_de_modulos(m_cham)
        menus_da_barra = ((m_novo, "&Novo"), (m_ir, "&Ir para"),
                                (m_msg, "&Mensagens"), (m_conv, "C&onversas"),
                                (m_busca, "&Busca"), (m_ctt, "Conta&tos"), (m_cham, "C&hamadas"),
                                (m_mid, "Mí&dias"), (m_exib, "&Exibir"),
                                (m_fer, "&Ferramentas"), (m_aj, "A&juda"))
        for submenu, rotulo in menus_da_barra:
            if submenu is m_cham and m_cham.GetMenuItemCount() == 0:
                continue          # nenhum modulo de chamadas instalado
            raiz.AppendSubMenu(submenu, rotulo)
        barra.Append(raiz, "Menu")        # Alt sozinho ja abre; Alt M fica livre
        self.SetMenuBar(barra)
        # guarda a ordem dos itens de cada menu para esconder/reexibir
        # conforme a conta em foco (Discord/Signal x WhatsApp/Telegram)
        self._menus_originais = []
        itens_por_id = {it.GetId(): chave
                        for chave, it in self.itens.items()}
        self._menus_originais.append(
            (raiz, self._registrar_menu_original(raiz, itens_por_id)))
        self._aplicar_capacidades_do_menu()
        categorias = {m_novo: "Novo", m_ir: "Ir para",
                      m_msg: "Mensagens", m_conv: "Conversas",
                      m_busca: "Busca", m_ctt: "Contatos", m_cham: "Chamadas",
                      m_mid: "Mídias", m_exib: "Exibir",
                      m_fer: "Ferramentas", m_aj: "Ajuda", m_dep: "Ajuda",
                      m_baixar: "Mídias", m_tipos: "Ir para"}
        # nos grupos de opcoes o nome do item sozinho nao diz do que se trata
        grupos = {m_baixar: "Quando baixar as mídias",
                  m_tipos: "Tipo de conversa"}
        for chave, it in self.itens.items():
            grupo = grupos.get(self._menu_do_item[chave])
            self.atalhos.registrar(
                chave, (grupo + ": " if grupo else "") + self._base_menu[chave],
                categorias.get(self._menu_do_item[chave], "Menu"),
                self._padrao_menu[chave])
        # atalhos de dentro do navegador interno (a janela dele os le daqui)
        self.atalhos.registrar(
            "navegador_copiar_link", "Copiar o link da página atual (dentro "
            "do navegador interno)", "Navegador interno", "")
        self.atalhos.registrar(
            "navegador_endereco", "Ir para um endereço (dentro do navegador "
            "interno)", "Navegador interno", "")
        self.atalhos.registrar(
            "mostrar_janela", "Chamar o Aurora Social quando ele está em segundo "
            "plano (atalho global)", "Geral", "")
        self.atalhos.registrar(
            "atender_global", "Atender a chamada que está tocando (atalho "
            "global, vale em qualquer programa)", "Chamadas", "")
        self.atalhos.registrar(
            "recusar_global", "Recusar a chamada que está tocando ou desligar "
            "a chamada em andamento (atalho global, vale em qualquer "
            "programa)", "Chamadas", "")
        self.atalhos.registrar(
            "atender_gravar_global", "Atender e já gravar a chamada que está "
            "tocando (atalho global, vale em qualquer programa)", "Chamadas",
            "")
        self._atualizar_atalhos()

        ligacoes = {
            "adicionar_conta": lambda e: self._adicionar_conta_pelo_menu(),
            "gerenciar_contas": lambda e: self._gerenciar_contas(),
            "editar_perfil": lambda e: self._editar_perfil(),
            "reconectar": lambda e: self._reconectar(),
            "ir_filtro_conta": lambda e: self._ir_filtro_conta(),
            "ir_filtro_tipo": lambda e: self._ir_filtro_tipo(),
            "ir_pasta": lambda e: self._ir_pasta(),
            "buscar_conv": lambda e: self._ir_para(self.campo_busca, ""),
            "busca_criterios": lambda e: self._busca_por_criterios(),
            "busca_global": lambda e: self._busca_global(),
            "busca_canais": lambda e: self._busca_canais(),
            "ver_chamadas": lambda e: self._ver_chamadas(),
            "contatos": lambda e: self._gerenciar_contatos(),
            "salvar_pessoa": lambda e: self._salvar_pessoa(),
            "salvar_conv": lambda e: self._salvar_conversa(),
            "detalhes_conv": lambda e: self._detalhes_da_conversa(),
            "comandos_robo": lambda e: self._comandos_do_robo(),
            "salvar_autor": lambda e: self._salvar_autor(),
            "lista_nome": lambda e: self._alternar_item_da_lista("nome"),
            "lista_servico": lambda e: self._alternar_item_da_lista(
                "servico"),
            "lista_nao_lidas": lambda e: self._alternar_item_da_lista(
                "nao_lidas"),
            "lista_autor": lambda e: self._alternar_item_da_lista("autor"),
            "lista_previa": lambda e: self._alternar_item_da_lista("previa"),
            "lista_estado": lambda e: self._alternar_item_da_lista("estado"),
            "lista_reacoes": lambda e: self._alternar_item_da_lista(
                "reacoes"),
            "lista_quem_reagiu": lambda e: self._alternar_item_da_lista(
                "quem_reagiu"),
            "lista_ordem": lambda e: self._ordem_da_lista(),
            **{"listam_" + c: (lambda e, c=c: self._alternar_item_da_lista_msgs(
                c)) for c in lista_msg_nucleo.CHAVES},
            "listam_so_quando_muda": lambda e: self._alternar_so_quando_muda(),
            "listam_ordem": lambda e: self._ordem_da_lista_msgs(),
            "listam_padrao": lambda e: self._aplicar_opcao(
                "lista_mensagens", lista_msg_nucleo.padrao()),
            "lista_padrao": lambda e: self._aplicar_opcao(
                "lista_conversas", lista_conv_nucleo.padrao()),
            "bloqueados": lambda e: self._contatos_bloqueados(),
            "bloquear_pessoa": lambda e: self._bloquear_pessoa(),
            "exportar_logs": lambda e: self._exportar_logs(),
            "logs": lambda e: self._abrir_logs(),
            "pasta_sons": lambda e: self._abrir_pasta("sons"),
            "sair": lambda e: self._sair(),
            "esconder_janela": lambda e: self._esconder_na_bandeja(),
            "configuracoes": lambda e: self._configuracoes(),
            "backup": lambda e: self._fazer_backup(),
            "restaurar_backup": lambda e: self._restaurar_backup(),
            "ir_conv": lambda e: self._ir_para(self.lista_conv, "conversas"),
            "ir_msgs": lambda e: self._ir_para(self.lista_msgs, "mensagens"),
            "ir_caixa": lambda e: self._mostrar_caixa(),
            "enviar_msg": lambda e: self._enviar_texto(),
            "nova_msg": lambda e: self._nova_mensagem(),
            "nova_chamada": lambda e: self._nova_chamada(),
            "nova_chamada_video": lambda e: self._nova_chamada(video=True),
            "meta_ai": lambda e: self._conversa_com_meta_ai(),
            "novo_contato": lambda e: self._novo_contato(),
            "novo_grupo": lambda e: self._nova_conversa("grupo"),
            "novo_topico": lambda e: self._novo_topico(),
            "novo_canal": lambda e: self._nova_conversa("canal"),
            "nova_comunidade": lambda e: self._nova_conversa("comunidade"),
            "entrar_por_link": lambda e: self._entrar_por_link(),
            "ver_enquete": lambda e: self._abrir_enquete(),
            "nova_enquete": lambda e: self._nova_enquete(),
            "enviar_local": lambda e: self._enviar_minha_localizacao(),
            "enviar_contatos": lambda e: self._enviar_contatos(),
            "agendar": lambda e: self._agendar_mensagem(),
            "ver_agendadas": lambda e: self._ver_agendadas(),
            "abrir_conv": lambda e: self._abrir_selecionada_na_lista(),
            "marcar_lida": lambda e: self._marcar_conversa_lida(),
            "arquivar": lambda e: self._arquivar_conversa(),
            "buscar_faltam": lambda e: self._buscar_mensagens_que_faltam(),
            "limpar_conversa": lambda e: self._limpar_conversa_do_menu(),
            "fixar": lambda e: self._fixar_conversa(),
            "silenciar": lambda e: self._silenciar_conversa(),
            "nao_lidas": lambda e: self._ir_nao_lidas(),
            "atualizar": lambda e: self._atualizar_conversas(),
            "responder": lambda e: self._responder(),
            "responder_particular": lambda e: self._responder_em_particular(),
            "comentarios": lambda e: self._ver_comentarios(),
            "copiar": lambda e: self._copiar(),
            "copiar_conteudo": lambda e: self._copiar_o_conteudo(),
            "copiar_ia": lambda e: self._copiar_texto_ia(),
            "transcrever_descrever": lambda e: self._transcrever_descrever(),
            "encaminhar": lambda e: self._encaminhar(),
            "recompartilhar_status": lambda e: self._recompartilhar_status(),
            "editar_msg": lambda e: self._editar_mensagem(),
            "reagir": lambda e: self._reagir(),
            "postar_status": lambda e: self._postar_status(),
            "inserir_emoji": lambda e: self._inserir_emoji(),
            "ortografia": lambda e: self._verificar_ortografia(),
            "ir_navegador": lambda e: self._ir_para_navegador(),
            "ir_respondida": lambda e: self._ir_para_respondida(),
            "ir_citacao_proxima": lambda e: self._ir_para_citacao(True),
            "ir_citacao_anterior": lambda e: self._ir_para_citacao(False),
            "detalhes": lambda e: self._detalhes(),
            "apagar_msg": lambda e: self._apagar_mensagem(),
            "favoritar_msg": lambda e: self._favoritar_mensagem(),
            "fixar_msg": lambda e: self._fixar_mensagem(),
            "dep_msg": lambda e: self._depurar_mensagem(),
            "dep_conv": lambda e: self._depurar_conversa(),
            "ajuda": lambda e: self._teclas_de_atalho(),
            "treinamento": lambda e: self._treinamento_do_teclado(),
            "anexar": lambda e: self._anexar_arquivo(),
            "gravar_mic": lambda e: self._gravar_rapido(MICROFONE),
            "gravar_som": lambda e: self._gravar_rapido(SOM_INTERNO),
            "gravar_som_mic": lambda e: self._gravar_rapido(SOM_E_MICROFONE),
            "dispositivos_som": lambda e: self._escolher_dispositivos(),
            "ia_corrigir": lambda e: self._ia_corrigir(),
            "ia_redigir": lambda e: self._ia_redigir(),
            "ia_redigir_tom": lambda e: self._ia_redigir(escolher_tom=True),
            "ia_traduzir": lambda e: self._ia_traduzir_caixa(),
            "ia_traduzir_msg": lambda e: self._ia_traduzir_mensagem(),
            "ia_resumir_nao_lidas": lambda e: self._ia_resumir_nao_lidas(),
            "ia_resumir_msg": lambda e: self._ia_resumir_mensagem(),
            "ia_resumir_conv": lambda e: self._ia_resumir_conversa(),
            "gravar_pausa": lambda e: self._pausar_gravacao_rapida(),
            "gravar_descartar": lambda e: self._descartar_gravacao_rapida(),
            "gravar_tempo": lambda e: self._falar_tempo_da_gravacao(),
            "abrir_atalhos": lambda e: self._configuracoes("Atalhos"),
            "gravar_mic_janela": lambda e: self._gravar(MICROFONE),
            "gravar_som_janela": lambda e: self._gravar(SOM_INTERNO),
            "ligar": lambda e: self._ligar(),
            "ligar_video": lambda e: self._ligar(video=True),
            "ligar_gravar": lambda e: self._ligar(gravar=True),
            "chamada_atender_gravar": lambda e: self._atender_gravando(),
            "chamada_gravar": lambda e: self._alternar_gravacao_da_chamada(),
            "chamada_camera": lambda e: self._alternar_camera(),
            "chamada_tela": lambda e: self._alternar_tela(),
            "chamada_som_pc": lambda e: self._alternar_som_pc(),
            "chamada_janela": lambda e: self._mostrar_chamada(),
            "mostrar_oculta": lambda e: self._mostrar_oculta(),
            "chamada_mudo": lambda e: self._alternar_mudo(),
            "chamada_tempo": lambda e: self._falar_tempo_da_chamada(),
            "chamada_desligar": lambda e: self._desligar_chamada(),
            "chat_de_voz": lambda e: self._entrar_chat_de_voz(),
            "chamada_adicionar": lambda e: self._adicionar_participantes(),
            "chamada_link_entrar": lambda e: self._entrar_em_chamada_por_link(),
            "chamada_link_criar": lambda e: self._criar_link_de_chamada(),
            "chamada_nav_microfone": lambda e: self._nav_clicar("microfone"),
            "chamada_nav_camera": lambda e: self._nav_clicar("camera"),
            "chamada_nav_tela": lambda e: self._nav_clicar("tela"),
            "chamada_nav_mao": lambda e: self._nav_clicar("levantar_mao"),
            "chamada_nav_chat": lambda e: self._nav_clicar("chat"),
            "chamada_nav_legendas": lambda e: self._nav_clicar("legendas"),
            "chamada_nav_participantes": lambda e: self._nav_clicar("participantes"),
            "chamada_nav_mostrar": lambda e: self._nav_mostrar(),
            "chamada_nav_encerrar": lambda e: self._nav_encerrar(),
            "chamada_sala": lambda e: self._sala_de_espera_da_chamada(),
            "chamada_aprovacao": lambda e: self._alternar_aprovacao(),
            "chamada_reagir": lambda e: self._reagir_na_chamada(),
            "chamada_mao": lambda e: self._alternar_mao_na_chamada(),
            "chamada_maos": lambda e: self._falar_maos_levantadas(),
            "chamada_video_de": lambda e: self._escolher_video_da_chamada(),
            "chamada_historico": lambda e: self._ver_historico_da_chamada(),
            "chamada_link_criar_video":
                lambda e: self._criar_link_de_chamada(video=True),
            "chat_de_voz_iniciar": lambda e: self._iniciar_chat_de_voz(),
            "chat_de_voz_quem": lambda e: self._quem_fala_no_chat_de_voz(),
            "chat_de_voz_sair": lambda e: self._sair_chat_de_voz(),
            "abrir_midia": lambda e: self._abrir_midia(),
            "baixar_midia": lambda e: self._abrir_midia(abrir=False),
            "salvar_midia": lambda e: self._salvar_midia(),
            "audio_janela": lambda e: self._escolher_opcao("audio_janela"),
            "audio_sequencia": lambda e: self._escolher_opcao(
                "audio_sequencia"),
            "audio_voltar": lambda e: self._pular_audio(-5),
            "audio_avancar": lambda e: self._pular_audio(5),
            "audio_voltar_mais": lambda e: self._pular_audio(-30),
            "audio_avancar_mais": lambda e: self._pular_audio(30),
            "vel_mais": lambda e: self._mudar_velocidade(+1),
            "vel_menos": lambda e: self._mudar_velocidade(-1),
            "vel_normal": lambda e: self._aplicar_velocidade(1.0),
            "vel_escolher": lambda e: self._escolher_velocidade(),
            "vel_passo": lambda e: self._escolher_passo(),
            "volume_mais": lambda e: self._mudar_volume(+5),
            "volume_menos": lambda e: self._mudar_volume(-5),
            "midias_limite": lambda e: self._escolher_opcao(
                "midias_limite_auto_mb"),
            "midias_confirmar": lambda e: self._escolher_opcao(
                "midias_confirmar_mb"),
            "midias_espaco": lambda e: self._espaco_midias(),
            "midias_limpar": lambda e: self._limpar_midias(),
            "guia": lambda e: mostrar_guia(self),
            "novidades": lambda e: self._abrir_pagina("novidades.html"),
            "pagina_projeto": lambda e: self._abrir_na_internet(
                PAGINA_DO_PROJETO),
            "colaborar": lambda e: self._colaborar(),
            "feedback": lambda e: self._feedback(),
            "uso_dados": lambda e: self._ver_uso(),
            "atualizacoes": lambda e: self._verificar_atualizacoes(),
            "instalar": lambda e: self._instalar(),
            "criar_portatil": lambda e: self._criar_portatil(),
            "discord_marcar_lidos": lambda e: self._ferramenta_discord_marcar_lidos(),
            "discord_sair_servidores": lambda e: self._ferramenta_discord_sair_servidores(),
            "desinstalar": lambda e: self._desinstalar(),
            "reiniciar": lambda e: self._reiniciar(),
            "sobre": lambda e: self._sobre(),
        }
        for valor, _ in m.FILTROS_TIPO:
            ligacoes["tipo_" + valor] =                 lambda e, valor=valor: self._ir_para_tipo(valor)
        for chave, tratador in ligacoes.items():
            self.Bind(wx.EVT_MENU, seguro(tratador), self.itens[chave])
        self._ajustar_menu_por_contas()
        dispositivos.definir(*self._dispositivos_da_chamada()[:2],
                             notificacao=self.cfg.get("notificacao_saida")
                             or "")
        self.banco.depuracao = bool(self.cfg.get("depuracao"))
        self.itens["depuracao"].Check(self.banco.depuracao)
        self.Bind(wx.EVT_MENU,
                  lambda e: self._modo_depuracao(e.IsChecked()),
                  self.itens["depuracao"])
        self.itens["log_detalhado"].Check(
            bool(self.cfg.get("log_detalhado_whatsapp")))
        self.Bind(wx.EVT_MENU,
                  lambda e: self._log_detalhado(e.IsChecked()),
                  self.itens["log_detalhado"])
        for chave in ("falar_novas", "falar_novas_outras_conversas",
                      "falar_novas_fora_do_aurora_social", "confirmar_envio",
                      "falar_reacoes"):
            self.itens[chave].Check(bool(self.cfg.get(chave)))
            self.Bind(wx.EVT_MENU,
                      lambda e, k=chave: self._opcao(k, e.IsChecked()),
                      self.itens[chave])
        self.itens.get("baixar_" + str(self.cfg.get("midias_baixar")),
                       self.itens["baixar_demanda"]).Check(True)

    # --------------------------------------------------- atalhos na tela
    def _teclas_de_atalho(self):
        """Shift F1: o guia de teclas e, numa lista, os atalhos em uso agora.
        Enter ou Espaco numa funcao da lista a executa (depois de fechar a
        janela); o botao leva a Configuracoes, Atalhos."""
        lista = nucleo_atalhos.lista_dos_atalhos(self.atalhos)
        pedido = []

        def executar(i, dlg):
            chave = lista[i][0]
            it = self.itens.get(chave)
            if it is None:
                self.fala.falar("Este atalho vale fora da janela e não "
                                "pode ser executado daqui.", interromper=True)
                return
            if not it.IsEnabled():
                self.fala.falar("Esta função não está disponível agora.",
                                interromper=True)
                return
            pedido.append(("executar", chave))
            dlg.EndModal(wx.ID_OK)

        def personalizar(dlg):
            pedido.append(("personalizar", ""))
            dlg.EndModal(wx.ID_OK)

        dialogos.mostrar_texto(
            self, "Teclas de atalho", texto_da_ajuda(self.atalhos),
            "Teclas de atalho",
            botoes_extra=[("&Personalizar atalhos", personalizar)],
            comandos=("Atalhos em uso (%d). Enter ou Espaço executa a "
                      "função" % len(lista), [t for _, t in lista], executar))
        if not pedido:
            return
        quem, chave = pedido[0]
        if quem == "personalizar":
            wx.CallAfter(self._configuracoes, "Atalhos")
        else:
            wx.CallAfter(self._executar_item_do_menu, chave)

    def _treinamento_do_teclado(self):
        """Control F1: liga ou desliga o treinamento. Ligado, cada tecla
        apertada so diz o que faz (nada e executado); Control F1 ou Esc
        sai. A tabela de atalhos fica vazia enquanto isso, para o Windows
        nao executar a funcao antes de a janela ouvir a tecla."""
        self._treinando = not self._treinando
        if hasattr(wx, "AcceleratorTable"):
            if self._treinando:
                self.SetAcceleratorTable(wx.AcceleratorTable())
            else:
                self._tabela_em_uso = None
                self._ajustar_tabela_de_atalhos()
        if self._treinando:
            self.fala.falar(
                "Treinamento do teclado ligado. Aperte uma combinação de "
                "teclas para ouvir o que ela faz; nada será executado. "
                "Control F1 ou Esc sai.", interromper=True)
        else:
            self.fala.falar("Treinamento do teclado desligado.",
                            interromper=True)

    def _tecla_do_treinamento(self, evt):
        """Uma tecla com o treinamento ligado: fala o que ela faz e nao
        deixa a janela agir. Control F1 e Esc saem."""
        canon = ui_teclas.combinacao_do_evento(evt)
        if canon and canon in ("Esc", "Ctrl+F1",
                               self.atalhos.efetivo("treinamento")):
            self._treinamento_do_teclado()
            return
        if canon is None:
            k = evt.GetKeyCode()
            if k == getattr(wx, "WXK_WINDOWS_MENU", None):
                texto = "Tecla Aplicativos: Abre o menu de contexto do item " \
                    "em foco"
            elif evt.GetUnicodeKey() > 32 and not (
                    evt.ControlDown() or evt.AltDown()):
                texto = "Escreve %s no campo de texto em foco" % chr(
                    evt.GetUnicodeKey())
            else:
                return              # so um modificador, ou tecla desconhecida
            self.fala.falar(texto, interromper=True)
            return
        foco = self.FindFocus()
        contexto = (treinamento.CONVERSAS if foco is self.lista_conv else
                    treinamento.MENSAGENS if foco is self.lista_msgs else
                    treinamento.CAIXA if foco is self.caixa else
                    treinamento.OUTRO)
        texto, chave = treinamento.descricao(
            canon, self.atalhos, contexto,
            enter_envia=bool(self.cfg.get("enter_envia")),
            editavel=self._foco_editavel())
        it = self.itens.get(chave) if chave else None
        if it is not None and not it.IsEnabled():
            texto += " (não está disponível agora)"
        self.fala.falar("%s: %s" % (nucleo_atalhos.texto_falado(canon),
                                    texto), interromper=True)

    def _executar_item_do_menu(self, chave):
        """Faz o que o item de menu faz, como se tivesse sido escolhido."""
        it = self.itens.get(chave)
        if it is None or not it.IsEnabled():
            return
        evento = wx.CommandEvent(wx.wxEVT_MENU, it.GetId())
        if it.IsCheckable():
            novo = not it.IsChecked()
            it.Check(novo)
            evento.SetInt(int(novo))
        evento.SetEventObject(self)
        self.ProcessEvent(evento)

    def _mostrar_atalhos(self):
        return bool(self.cfg.get("mostrar_atalhos"))

    def _atualizar_atalhos(self):
        """Poe em cada item de menu o atalho que vale. Os atalhos sempre valem
        por uma tabela de aceleracao da janela; com a opcao de mostrar ligada
        o nome do atalho, em portugues, tambem vai no nome do item."""
        mostrar = self._mostrar_atalhos()
        entradas, de_edicao = [], []
        for chave, it in self.itens.items():
            canon = self.atalhos.efetivo(chave)
            base = self._base_menu[chave]
            nome = nucleo_atalhos.exibir(canon)
            if not (mostrar and canon):
                sufixo = ""
            elif nucleo_atalhos.no_fim_do_texto(canon):
                sufixo = " (%s)" % nome      # o wx nao entende "Seta para..."
            else:
                sufixo = "\t" + nome
            it.SetItemLabel(base + sufixo)
            if canon and hasattr(wx, "AcceleratorEntry"):
                entrada = ui_teclas.entrada_de_aceleracao(canon, it.GetId())
                entradas.append(entrada)
                if nucleo_atalhos.e_de_edicao(canon):
                    de_edicao.append(entrada)
        # duas tabelas: a completa e, para quando o foco esta num campo de
        # texto editavel, uma sem as teclas de edicao do Windows
        self._tabela_toda = entradas
        self._tabela_editando = [e for e in entradas
                                 if not any(e is x for x in de_edicao)]
        self._tabela_em_uso = None
        self._ajustar_tabela_de_atalhos()

    def _foco_editavel(self):
        """True se o foco esta num campo de texto em que se pode escrever."""
        foco = self.FindFocus()
        tipo = getattr(wx, "TextCtrl", None)
        if tipo is None or not isinstance(foco, tipo):
            return False
        try:
            return bool(foco.IsEditable())
        except Exception:
            return True

    def _ajustar_tabela_de_atalhos(self, evt=None):
        """Troca a tabela de atalhos conforme o foco: num campo editavel as
        teclas de edicao vao para o campo, nao para o atalho do Aurora Social."""
        if evt is not None:
            evt.Skip()
        if not hasattr(wx, "AcceleratorTable") or \
                not hasattr(self, "_tabela_toda") or self._treinando:
            return
        editando = self._foco_editavel()
        if self._tabela_em_uso == editando:
            return
        self._tabela_em_uso = editando
        self.SetAcceleratorTable(wx.AcceleratorTable(
            self._tabela_editando if editando else self._tabela_toda))

    def _rotular_controles(self):
        """Escreve o atalho no nome dos botoes e rotulos que tem uma funcao
        com atalho (se a opcao estiver ligada)."""
        mostrar = self._mostrar_atalhos()
        for controle, base, chave, fixo in self._controles_atalho:
            canon = fixo or self.atalhos.efetivo(chave) if chave or fixo \
                else ""
            if chave == "enviar_msg" and self.cfg.get("enter_envia"):
                canon = "Enter"
            controle.SetLabel(base + (
                " (%s)" % nucleo_atalhos.exibir(canon) if mostrar and canon
                else ""))

    def _aplicar_atalhos(self, personalizados):
        """Guarda o que a pessoa escolheu e poe nos menus e nos controles."""
        self.cfg.set("atalhos", dict(personalizados))
        self.atalhos.definir_personalizados(personalizados)
        self._atualizar_atalhos()
        self._rotular_controles()
        self._registrar_atalho_global()

    def _registrar_atalho_global(self):
        """(Re)liga os atalhos que valem de qualquer lugar: chamar o
        Aurora Social, atender e recusar a chamada que toca."""
        if not hasattr(self, "RegisterHotKey"):
            return
        for chave, id_ in self._ids_globais.items():
            try:
                self.UnregisterHotKey(id_)
            except Exception:
                pass
            canon = self.atalhos.efetivo(chave)
            if not canon:
                continue
            par = ui_teclas.para_atalho_global(canon)
            if par is not None and self.RegisterHotKey(id_, *par):
                log.info("atalho global %s registrado (%s)", canon, chave)
            else:
                log.warning("atalho global %s nao registrado", canon)
                bipe("erro")
                self.fala.falar(
                    "Não consegui reservar o atalho %s para %s: outro "
                    "programa já o usa. Escolha outro em Configurações, "
                    "Atalhos." % (nucleo_atalhos.texto_falado(canon),
                                  ROTULO_GLOBAL[chave]),
                    interromper=True)

    def _ao_atalho_global(self, evt):
        """Um atalho global foi apertado, em qualquer programa."""
        chave = next((c for c, i in self._ids_globais.items()
                      if i == evt.GetId()), "mostrar_janela")
        try:
            log.info("atalho global apertado (%s): janela visivel=%s "
                     "minimizada=%s", chave, self.IsShown(),
                     self.IsIconized())
        except Exception:
            log.info("atalho global apertado (%s)", chave)
        if chave == "mostrar_janela":
            self._mostrar_da_bandeja()
            return
        if self.espera_de_chamada is not None:
            # segunda chamada tocando: atender troca de chamada e recusar
            # recusa so a nova (nunca desliga a atual sem querer)
            if chave in ("atender_global", "atender_gravar_global"):
                self._aceitar_chamada_em_espera()
            else:
                self._recusar_chamada_em_espera()
            return
        c = self.chamada
        if chave in ("atender_global", "atender_gravar_global"):
            if c is None or c.estado != ch.TOCANDO:
                self.fala.falar("Nenhuma chamada tocando.", interromper=True)
                return
            self._atender_chamada(gravar=chave == "atender_gravar_global")
        elif c is None or not c.ativa:
            self.fala.falar("Nenhuma chamada em andamento.",
                            interromper=True)
        else:
            self._desligar_chamada()      # recusa se toca, desliga se nao

    def _atualizar_bandeja(self):
        """Cria ou tira o icone da area de notificacao conforme a opcao de
        continuar em segundo plano."""
        quer = bool(self.cfg.get("segundo_plano"))
        if quer and self._bandeja is None:
            from aurora_social.interface import bandeja
            self._bandeja = bandeja.criar(self)
        elif not quer and self._bandeja is not None and self.IsShown():
            self._tirar_bandeja()

    def _tirar_bandeja(self):
        b, self._bandeja = self._bandeja, None
        if b is not None:
            try:
                b.RemoveIcon()
                b.Destroy()
            except Exception:
                pass

    def _esconder_na_bandeja(self):
        """Minimiza a janela para a barra de tarefas; o programa segue
        rodando. Cria o icone se for preciso, para sempre haver um jeito de
        voltar."""
        if self._bandeja is None:
            from aurora_social.interface import bandeja
            self._bandeja = bandeja.criar(self)
        if self._bandeja is None:
            self.fala.falar("Este Windows não tem a área de notificação "
                            "para esconder a janela.", interromper=True)
            return
        atalho = self.atalhos.efetivo("mostrar_janela")
        bipe("escondido")
        self.Iconize(True)
        self._tirar_do_alttab()
        self.fala.falar(
            "O Aurora Social continua em segundo plano. Para voltar, %s." % (
                "aperte %s" % nucleo_atalhos.texto_falado(atalho) if atalho
                else "use a barra de tarefas ou o ícone da área de "
                     "notificação"),
            interromper=True)

    def _tirar_do_alttab(self):
        """Em segundo plano a janela fica na barra de tarefas, mas nao no
        Alt+Tab: so volta pela barra de tarefas, pelo icone da area de
        notificacao ou pelo atalho global."""
        pegar = getattr(self, "GetHandle", None)
        if pegar is not None:
            self._fora_do_alttab = segundo_plano.tirar_do_alttab(pegar())

    def _voltar_ao_alttab(self):
        if self._fora_do_alttab:
            self._fora_do_alttab = False
            segundo_plano.voltar_ao_alttab(self.GetHandle())

    def _mostrar_da_bandeja(self):
        """Traz a janela de volta, de onde ela estiver (escondida,
        minimizada ou atras de outras)."""
        self._voltar_ao_alttab()
        if not self.IsShown():
            self.Show()
        if self.IsIconized():
            self.Iconize(False)
        self.Raise()
        bipe("voltou")
        self.fala.falar("Aurora Social", interromper=True)
        self._mostrar_versao_pendente()

    def _aplicar_letra(self, mudou=False):
        """Poe o tamanho de letra escolhido em todos os controles da janela.
        No normal, ao abrir, nao mexe em nada: a janela fica como sempre."""
        porcento = self.cfg.get("tamanho_letra")
        if not mudou and aparencia.tamanho_da_letra(1, porcento) == 1:
            return
        base = wx.SystemSettings.GetFont(wx.SYS_DEFAULT_GUI_FONT)
        fonte = wx.Font(base)
        fonte.SetFractionalPointSize(aparencia.tamanho_da_letra(
            base.GetFractionalPointSize(), porcento))

        def aplicar(controle):
            controle.SetFont(fonte)
            for filho in controle.GetChildren():
                aplicar(filho)
        self.Freeze()
        try:
            aplicar(self)
            self.painel.Layout()
            self.Layout()
        finally:
            self.Thaw()

    def _sair(self):
        """Encerra de verdade, mesmo com a opcao de segundo plano ligada."""
        self._saindo = True
        self.Close()

    def _criar_controles(self):
        painel = wx.Panel(self)
        self.painel = painel
        rot_cx_conta = wx.StaticText(painel, label="Serviço ou conta")
        self.cx_conta = wx.Choice(painel, name="Serviço ou conta")
        rot_cx_tipo = wx.StaticText(painel, label="Tipo de conversa")
        self.cx_tipo = wx.Choice(
            painel, choices=[r for _, r in self._tipos_atuais],
            name="Tipo de conversa")
        self.cx_tipo.SetSelection(self._indice_tipo())
        self.rot_cx_pasta = wx.StaticText(painel, label="Pasta")
        self.cx_pasta = wx.Choice(painel, name="Pasta")
        self.rot_cx_pasta.Show(False)
        self.cx_pasta.Show(False)
        rot_cx_filtro = wx.StaticText(painel, label="Filtro")
        self.cx_filtro = wx.Choice(painel, name="Filtro")
        self._rot_filtros = (rot_cx_conta, rot_cx_tipo, rot_cx_filtro)
        rot_busca = wx.StaticText(painel, label="Buscar conversa")
        self.campo_busca = wx.TextCtrl(painel, name="Buscar conversa",
                                       style=wx.TE_PROCESS_ENTER)
        self.campo_busca.Bind(wx.EVT_TEXT, seguro(self._ao_busca))
        self.campo_busca.Bind(
            wx.EVT_TEXT_ENTER,
            seguro(lambda e: self._busca_pronta()))
        # Sair logo depois da busca (e antes da lista, na ordem de Tab), como
        # na maioria dos programas; sem tecla de acesso, porque Alt abre o
        # Menu. O item Sair de Ferramentas e Control Q continuam valendo.
        self.botao_busca = wx.Button(painel, label="Busca por critérios")
        self.botao_busca.Bind(wx.EVT_BUTTON,
                              seguro(lambda e: self._busca_por_criterios()))
        self.botao_sair = wx.Button(painel, label="Sair")
        self.botao_sair.Bind(wx.EVT_BUTTON, seguro(lambda e: self._sair()))
        self.cx_conta.Bind(wx.EVT_CHOICE, seguro(self._ao_filtro_conta))
        self.cx_tipo.Bind(wx.EVT_CHOICE, seguro(self._ao_filtro_tipo))
        self.cx_pasta.Bind(wx.EVT_CHOICE, seguro(self._ao_filtro_pasta))
        self.cx_filtro.Bind(wx.EVT_CHOICE, seguro(self._ao_filtro_pers))
        rot_conv = wx.StaticText(painel, label="Conversas")
        self.lista_conv = ListaDeTextos(painel, name="Conversas")
        self.botao_perfil_discord = wx.Button(
            painel, label="Perfil do Discord")
        self.botao_perfil_discord.Bind(wx.EVT_BUTTON,
                                       seguro(self._perfil_discord))
        self.arvore_discord = wx.TreeCtrl(painel, size=(280, 0),
                                          style=wx.TR_HAS_BUTTONS
                                          | wx.TR_HIDE_ROOT,
                                          name="Discord")
        self.arvore_discord.Bind(wx.EVT_TREE_ITEM_ACTIVATED,
                                 seguro(self._abrir_do_arvore_discord))
        self.arvore_discord.Bind(wx.EVT_TREE_SEL_CHANGED,
                                 seguro(self._selecionado_do_arvore_discord))
        self.arvore_discord.Bind(wx.EVT_TREE_ITEM_MENU,
                                 seguro(self._menu_do_arvore_discord))
        # --- Teams: radio alterna o filtro e a árvore mostra só aquele;
        #     a lista de mensagens fica ao lado ---
        self.radio_teams_equipes = wx.RadioButton(
            painel, label="&Equipes e canais", style=wx.RB_GROUP,
            name="Filtro do Teams")
        self.radio_teams_conversas = wx.RadioButton(
            painel, label="Con&versas", name="Filtro do Teams")
        self.arvore_teams = wx.TreeCtrl(painel, size=(280, 0),
                                       style=wx.TR_HAS_BUTTONS | wx.TR_HIDE_ROOT,
                                       name="Teams")
        self.arvore_teams.Bind(wx.EVT_TREE_ITEM_ACTIVATED,
                              seguro(self._abrir_do_arvore_teams))
        self.arvore_teams.Bind(wx.EVT_TREE_ITEM_MENU,
                              seguro(self._menu_do_arvore_teams))
        self.radio_teams_equipes.Bind(wx.EVT_RADIOBUTTON,
                                     seguro(self._popular_arvore_teams))
        self.radio_teams_conversas.Bind(wx.EVT_RADIOBUTTON,
                                       seguro(self._popular_arvore_teams))
        # --- Meet: reuniões (spaces) com as ações num menu próprio ---
        self.rot_meet = wx.StaticText(painel, label="Reuniões do Meet")
        self.arvore_meet = wx.TreeCtrl(painel, size=(280, 0),
                                      style=wx.TR_HAS_BUTTONS | wx.TR_HIDE_ROOT,
                                      name="Reuniões do Meet")
        self.arvore_meet.Bind(wx.EVT_TREE_ITEM_ACTIVATED,
                             seguro(self._abrir_do_arvore_meet))
        self.arvore_meet.Bind(wx.EVT_TREE_ITEM_MENU,
                             seguro(self._menu_do_arvore_meet))
        self.botao_meet_criar = wx.Button(painel, label="Criar reunião")
        self.botao_meet_entrar = wx.Button(painel, label="Entrar pelo link")
        self.botao_meet_atualizar = wx.Button(painel, label="Atualizar reuniões")
        for b, fn in ((self.botao_meet_criar, self._meet_criar),
                      (self.botao_meet_entrar, self._meet_entrar),
                      (self.botao_meet_atualizar, self._meet_atualizar)):
            b.Bind(wx.EVT_BUTTON, seguro(fn))
        self.rot_msgs = wx.StaticText(painel, label="Mensagens")
        if self.modo_exibicao == aparencia.VISUAL:
            from aurora_social.interface.lista_visual import ListaVisual
            self.lista_msgs = ListaVisual(painel, name="Mensagens")
        else:
            self.lista_msgs = wx.ListBox(
                painel, style=wx.LB_SINGLE | wx.LB_HSCROLL, name="Mensagens")
        # acoes da midia da mensagem selecionada (abrir, baixar, copiar,
        # IA): os primeiros na ordem de Tab depois da lista
        self.botoes_midia, self._midia_atual = [], []
        for i in range(MAX_BOTOES_MIDIA):
            b = wx.Button(painel, label="Mídia")
            b.Show(False)
            b.Bind(wx.EVT_BUTTON,
                   seguro(lambda e, k=i: self._tocar_botao_midia(k)))
            self.botoes_midia.append(b)
        # botoes de resposta da mensagem selecionada: controles de verdade,
        # criados aqui para ficarem na ordem de Tab logo depois da lista
        # (so aparecem quando a mensagem selecionada tem botoes ou opcoes)
        self.botoes_acao, self._acoes_atuais = [], []
        self._msg_das_acoes, self._botoes_chave = None, None
        for i in range(MAX_BOTOES_ACAO):
            b = wx.Button(painel, label="Botão")
            b.Show(False)
            b.Bind(wx.EVT_BUTTON, seguro(lambda e, k=i: self._tocar_botao(k)))
            self.botoes_acao.append(b)
        # links do texto ou da legenda e botoes de endereco: mesma ideia,
        # logo depois dos botoes de resposta
        self.botoes_link, self._links_atuais = [], []
        for i in range(MAX_BOTOES_LINK):
            b = wx.Button(painel, label="Link")
            b.Show(False)
            b.Bind(wx.EVT_BUTTON,
                   seguro(lambda e, k=i: self._abrir_botao_link(k)))
            self.botoes_link.append(b)
        # pessoas mencionadas: um botao cada, depois dos links; Enter abre a
        # conversa com a pessoa
        self.botoes_mencao, self._mencoes_atuais = [], []
        for i in range(MAX_BOTOES_LINK):
            b = wx.Button(painel, label="Pessoa")
            b.Show(False)
            b.Bind(wx.EVT_BUTTON,
                   seguro(lambda e, k=i: self._abrir_botao_mencao(k)))
            self.botoes_mencao.append(b)
        self.rot_caixa =wx.StaticText(painel, label="Digite sua mensagem")
        # TE_PROCESS_ENTER: o Enter chega ao controle (o leitor de tela o ve e
        # fecha a palavra digitada) e o envio sai do EVT_TEXT_ENTER
        self.caixa = wx.TextCtrl(painel,
                                 style=wx.TE_MULTILINE | wx.TE_PROCESS_ENTER,
                                 name="Digite sua mensagem")
        self.botao_enviar = wx.Button(painel, label="Enviar")
        self.botao_agendar = wx.Button(painel, label="Agendar envio")
        # sem tecla de acesso: Alt abre o Menu e as letras ja estao em uso
        self.botao_anexar = wx.Button(painel, label="Anexar e enviar arquivo")
        self.botao_chamada = wx.Button(painel, label="Iniciar chamada")
        self.botao_mic = wx.Button(painel, label="Gravar do microfone")
        self.botao_som = wx.Button(painel, label="Gravar som do computador")
        self.botoes_envio = (self.botao_enviar, self.botao_agendar,
                             self.botao_anexar, self.botao_chamada,
                             self.botao_mic, self.botao_som)
        # (controle, nome sem atalho, funcao, atalho fixo)
        self._controles_atalho = [
            (rot_cx_conta, "Serviço ou conta", "ir_filtro_conta", ""),
            (rot_cx_tipo, "Tipo de conversa", "ir_filtro_tipo", ""),
            (self.rot_cx_pasta, "Pasta", "ir_pasta", ""),
            (rot_cx_filtro, "Filtro", "ir_filtro_conta", ""),
            (rot_busca, "Buscar conversa", "buscar_conv", ""),
            (self.botao_busca, "Busca por critérios", "busca_criterios", ""),
            (self.botao_sair, "Sair", "sair", ""),
            (rot_conv, "Conversas", "ir_conv", ""),
            (self.botao_enviar, "Enviar", "enviar_msg", ""),
            (self.botao_agendar, "Agendar envio", "agendar", ""),
            (self.botao_anexar, "Anexar e enviar arquivo", "anexar", ""),
            (self.botao_chamada, "Iniciar chamada", "ligar", ""),
            (self.botao_mic, "Gravar do microfone", "gravar_mic", ""),
            (self.botao_som, "Gravar som do computador", "gravar_som", ""),
        ]

        esq = wx.BoxSizer(wx.VERTICAL)
        esq.Add(rot_cx_conta, 0, wx.BOTTOM, 2)
        esq.Add(self.cx_conta, 0, wx.EXPAND | wx.BOTTOM, 6)
        esq.Add(rot_cx_tipo, 0, wx.BOTTOM, 2)
        esq.Add(self.cx_tipo, 0, wx.EXPAND | wx.BOTTOM, 6)
        esq.Add(self.rot_cx_pasta, 0, wx.BOTTOM, 2)
        esq.Add(self.cx_pasta, 0, wx.EXPAND | wx.BOTTOM, 6)
        esq.Add(rot_cx_filtro, 0, wx.BOTTOM, 2)
        esq.Add(self.cx_filtro, 0, wx.EXPAND | wx.BOTTOM, 6)
        esq.Add(rot_busca, 0, wx.BOTTOM, 2)
        esq.Add(self.campo_busca, 0, wx.EXPAND | wx.BOTTOM, 6)
        esq.Add(self.botao_busca, 0, wx.BOTTOM, 6)
        esq.Add(self.botao_sair, 0, wx.BOTTOM, 6)
        esq.Add(rot_conv, 0, wx.BOTTOM, 4)
        esq.Add(self.lista_conv, 1, wx.EXPAND)
        esq.Add(self.botao_perfil_discord, 0, wx.EXPAND | wx.BOTTOM, 4)
        esq.Add(self.arvore_discord, 1, wx.EXPAND)
        self.arvore_discord.Hide()
        self.botao_perfil_discord.Hide()
        esq.Add(self.radio_teams_equipes, 0, wx.BOTTOM, 2)
        esq.Add(self.radio_teams_conversas, 0, wx.BOTTOM, 4)
        esq.Add(self.arvore_teams, 1, wx.EXPAND)
        self.radio_teams_equipes.Hide()
        self.radio_teams_conversas.Hide()
        self.arvore_teams.Hide()
        esq.Add(self.rot_meet, 0, wx.TOP | wx.BOTTOM, 4)
        esq.Add(self.arvore_meet, 1, wx.EXPAND)
        for b in (self.botao_meet_criar, self.botao_meet_entrar,
                  self.botao_meet_atualizar):
            esq.Add(b, 0, wx.EXPAND | wx.BOTTOM, 4)
        self.rot_meet.Hide()
        self.arvore_meet.Hide()
        self.botao_meet_criar.Hide()
        self.botao_meet_entrar.Hide()
        self.botao_meet_atualizar.Hide()
        dir_ = wx.BoxSizer(wx.VERTICAL)
        dir_.Add(self.rot_msgs, 0, wx.BOTTOM, 4)
        dir_.Add(self.lista_msgs, 3, wx.EXPAND)
        # uma linha so, na ordem de Tab (midia, resposta, links, pessoas), com
        # a altura de um botao sempre reservada: quando a mensagem seguinte
        # tem outros botoes (ou nenhum), a lista de mensagens nao muda de
        # tamanho. Mudar o tamanho da lista em foco fazia o JAWS falar de novo
        # a janela e a posicao do item (ex.: da mensagem de voz para a
        # seguinte, sem botoes).
        self.linha_botoes = wx.WrapSizer(wx.HORIZONTAL)
        # espacador de altura fixa: mantem a linha com a altura de um botao
        # (medido com o wx real: a lista fica do mesmo tamanho com 0, 2 ou 6
        # botoes visiveis; SetMinSize na linha nao segurava)
        self.linha_botoes.Add(1, self.botoes_midia[0].GetBestSize().height)
        for b in (self.botoes_midia + self.botoes_acao + self.botoes_link
                  + self.botoes_mencao):
            self.linha_botoes.Add(b, 0, wx.RIGHT, 6)
        dir_.Add(self.linha_botoes, 0, wx.TOP, 4)
        dir_.Add(self.rot_caixa, 0, wx.TOP | wx.BOTTOM, 4)
        dir_.Add(self.caixa, 1, wx.EXPAND)
        linha_envio = wx.WrapSizer(wx.HORIZONTAL)
        for b in self.botoes_envio:
            linha_envio.Add(b, 0, wx.RIGHT, 6)
        dir_.Add(linha_envio, 0, wx.TOP, 6)
        raiz = wx.BoxSizer(wx.HORIZONTAL)
        raiz.Add(esq, 1, wx.EXPAND | wx.ALL, 8)
        raiz.Add(dir_, 2, wx.EXPAND | wx.ALL, 8)
        painel.SetSizer(raiz)

        self.lista_conv.Bind(wx.EVT_LIST_ITEM_ACTIVATED,
                             seguro(lambda e: self._abrir_selecionada_na_lista()))
        self.lista_conv.Bind(wx.EVT_KEY_DOWN,
                             seguro(self._tecla_conversas_discord))
        self._aberta_da_arvore = False
        self.lista_conv.Bind(wx.EVT_CONTEXT_MENU, seguro(self._menu_conversa))
        self.lista_msgs.Bind(wx.EVT_CONTEXT_MENU, seguro(self._menu_mensagem))
        self.lista_msgs.Bind(wx.EVT_KEY_DOWN, self._tecla_mensagens)
        self.lista_msgs.Bind(wx.EVT_CHAR, self._digitou_na_lista)
        self.lista_conv.Bind(wx.EVT_CHAR, self._digitou_na_lista)
        self.lista_msgs.Bind(wx.EVT_LISTBOX, seguro(self._ao_selecionar))
        self.lista_msgs.Bind(wx.EVT_KILL_FOCUS, seguro(self._ao_sair_da_lista))
        self.caixa.Bind(wx.EVT_TEXT_PASTE, self._ao_colar)
        self.caixa.Bind(wx.EVT_TEXT_MAXLEN, self._limite_da_caixa_atingido)
        self.caixa.Bind(wx.EVT_TEXT_ENTER,
                        seguro(lambda e: self._enter_na_caixa()))
        self.caixa.Bind(wx.EVT_KEY_DOWN, self._tecla_caixa)
        self.caixa.Bind(wx.EVT_CHAR, self._char_caixa)
        self.botao_enviar.Bind(wx.EVT_BUTTON,
                               seguro(lambda e: self._enviar_texto()))
        self.botao_agendar.Bind(wx.EVT_BUTTON,
                                seguro(lambda e: self._agendar_mensagem()))
        self.botao_anexar.Bind(wx.EVT_BUTTON,
                               seguro(lambda e: self._anexar_arquivo()))
        self.botao_chamada.Bind(wx.EVT_BUTTON,
                                seguro(lambda e: self._iniciar_chamada()))
        self.botao_mic.Bind(wx.EVT_BUTTON,
                            seguro(lambda e: self._gravar(MICROFONE)))
        self.botao_som.Bind(wx.EVT_BUTTON,
                            seguro(lambda e: self._gravar(SOM_INTERNO)))
        self._mostrar_conversa(False, False)

    def _mostrar_conversa(self, mensagens, escrever):
        """Sem conversa aberta so a lista de conversas aparece; com a
        conversa aberta aparecem as mensagens e a caixa de digitar."""
        for w in (self.rot_msgs, self.lista_msgs):
            w.Show(mensagens)
        for w in (self.rot_caixa, self.caixa) + self.botoes_envio:
            w.Show(escrever)
        # chamada de voz so com uma pessoa: em grupo e canal o botao vira
        # "Entrar no chat de voz" (recurso experimental, ligado nas
        # configuracoes) ou some, para o Tab nao parar num botao inutil
        conv = self.indice.get(self.atual) if self.atual is not None             else None
        if conv is not None and conv.tipo != "privada":
            rotulo = self._rotulo_do_botao_de_grupo(conv)
            if rotulo:
                self.botao_chamada.SetLabel(rotulo)
            self.botao_chamada.Show(bool(mensagens and rotulo))
        else:
            self.botao_chamada.SetLabel("Iniciar chamada")
        if not mensagens:
            self._botoes_chave = None
            for b in self._botoes_de_contexto():
                b.Show(False)
        self.painel.Layout()

    def _botoes_de_contexto(self):
        """Os botoes entre a lista de mensagens e a caixa de digitar."""
        return (self.botoes_midia + self.botoes_acao + self.botoes_link
                + self.botoes_mencao)

    def _acoes_da_mensagem(self, x):
        """Botoes da mensagem: os guardados e, no WhatsApp, o de entrar nos
        links de convite do texto ou da previa (vale tambem para mensagens
        que chegaram antes de o botao existir)."""
        acoes = [a for a in m.extras_de(x)["acoes"]
                 if a.get("tipo") != "robo_ocultar_teclado"]
        if self.contas.servico(x.conta_id) != "whatsapp":
            return acoes
        extras = m.extras_de(x)
        vistos = {a.get("codigo") for a in acoes if a.get("tipo") == "entrar"}
        textos = [x.texto or "", (extras["previa"] or {}).get("url", "")]
        textos += [u for u, _ in extras["links"]]
        return acoes + ng.entradas_de_links(" ".join(textos), vistos)

    @staticmethod
    def _sem_links_de_convite(links, acoes):
        """Tira da lista os links de convite que ja tem botao de entrar:
        abrir o link so levaria ao navegador, e o botao entra pelo Aurora Social."""
        codigos = [a["codigo"] for a in acoes
                   if a.get("tipo") == "entrar" and a.get("codigo")]
        return [l for l in links
                if not any(c in " ".join(map(str, l)) for c in codigos)]

    def _atualizar_botoes(self):
        """Mostra, logo depois da lista, um botao para cada botao/opcao da
        mensagem selecionada (Tab vai de um ao outro). Nao mexe no foco, a
        nao ser que o botao focado deixe de existir."""
        x = self._mensagem_selecionada() if self.atual else None
        ver = self.cfg.get
        midia = self._acoes_de_midia(x)[:MAX_BOTOES_MIDIA] \
            if x and ver("botoes_midia") else []
        acoes = self._acoes_da_mensagem(x)[:MAX_BOTOES_ACAO] if x else []
        links = self._sem_links_de_convite(m.itens_de_link(x), acoes)[
            :MAX_BOTOES_LINK] if x and ver("botoes_links") else []
        if not ver("botoes_resposta"):
            acoes = []
        mencoes = [dict(p) for p in m.extras_de(x)["mencoes"]
                   ][:MAX_BOTOES_LINK] if x and ver("botoes_pessoas") else []
        rotulos_mencao = [dialogos.rotulo_mencao(p) for p in mencoes]
        # o que cada botao faz muda a cada mensagem; os botoes na tela (e o
        # Layout, que redimensiona a lista) so mudam quando o conjunto
        # visivel muda. Mexer neles a cada seta fazia o JAWS falar de novo a
        # janela e a posicao do item.
        self._acoes_atuais, self._msg_das_acoes = acoes, x
        self._midia_atual = midia
        self._links_atuais = links
        self._mencoes_atuais = mencoes
        chave = (tuple(r for r, _ in midia),
                 tuple(a.get("rotulo", "") for a in acoes),
                 tuple(links), tuple(rotulos_mencao))
        if chave == self._botoes_chave:
            return
        self._botoes_chave = chave
        perdeu_foco = False
        for i, b in enumerate(self.botoes_midia):
            if i < len(midia):
                b.SetLabel(midia[i][0].replace("&", "&&"))
                b.Show(True)
            else:
                perdeu_foco = perdeu_foco or b.HasFocus()
                b.Show(False)
        for i, b in enumerate(self.botoes_acao):
            if i < len(acoes):
                b.SetLabel((acoes[i].get("rotulo") or "Botão")
                           .replace("&", "&&"))
                b.Show(True)
            else:
                perdeu_foco = perdeu_foco or b.HasFocus()
                b.Show(False)
        for i, b in enumerate(self.botoes_link):
            if i < len(links):
                rotulo = links[i][0]
                if len(rotulo) > LIMITE_ROTULO_LINK:
                    rotulo = rotulo[:LIMITE_ROTULO_LINK - 1] + "…"
                b.SetLabel(rotulo.replace("&", "&&"))
                b.Show(True)
            else:
                perdeu_foco = perdeu_foco or b.HasFocus()
                b.Show(False)
        for i, b in enumerate(self.botoes_mencao):
            if i < len(mencoes):
                # sem id nem @usuario nao ha conversa a abrir (contato que
                # nao esta no servico): so a informacao
                abre = mencoes[i].get("id") or mencoes[i].get("usuario")
                b.SetLabel((("Iniciar conversa com " if abre else
                             "Contato sem conversa possível: ")
                            + rotulos_mencao[i]).replace("&", "&&"))
                b.Show(True)
            else:
                perdeu_foco = perdeu_foco or b.HasFocus()
                b.Show(False)
        if perdeu_foco:
            self.lista_msgs.SetFocus()
        self.painel.Layout()

    def _acoes_de_midia(self, x):
        """[(rotulo, funcao)] da midia da mensagem, para os botoes depois da
        lista e os detalhes: abrir ou reproduzir, baixar ou salvar, copiar e
        a inteligencia artificial (sem o "de novo", que fica no menu)."""
        acoes = self._opcoes_midia(x)
        if acoes and self.audio is not None and self.audio[0] == x.chave                 and not self.audio[1].terminou:
            # este audio e o que esta tocando: o botao pausa (ou continua),
            # como o Enter na mesma mensagem, em vez de recomecar
            acoes[0] = ("Pausar" if self.audio[1].tocando else "Continuar",
                        acoes[0][1])
        if acoes:
            acoes.append(("Copiar " + m.NOMES_TIPOS[x.tipo],
                          lambda: self._copiar_conteudo(x, "midia", "")))
        return acoes + self._opcoes_ia(x)[:1]

    @seguro
    def _tocar_botao_midia(self, i):
        if 0 <= i < len(self._midia_atual):
            self._midia_atual[i][1]()

    @seguro
    def _abrir_botao_mencao(self, i):
        if 0 <= i < len(self._mencoes_atuais) and self._msg_das_acoes:
            self._abrir_conversa_da_mencao(self._msg_das_acoes,
                                           self._mencoes_atuais[i])

    @seguro
    def _abrir_botao_link(self, i):
        if 0 <= i < len(self._links_atuais):
            url = self._links_atuais[i][1]
            self._abrir_endereco(url)

    @seguro
    def _tocar_botao(self, i):
        if 0 <= i < len(self._acoes_atuais) and self._msg_das_acoes:
            self._tocar_acao(self._msg_das_acoes, self._acoes_atuais[i])

    def _status_da_conversa(self):
        """"digitando", "online" ou "visto por último ..." da conversa
        aberta; "" se desligado ou se o servico nao informou."""
        if not self.cfg.get("status_no_titulo"):
            return ""
        if self.digitando is not None:
            p, expira = self.digitando
            if time.time() < expira:
                return m.texto_presenca(p.estado, quem=p.quem)
            self.digitando = None
        p = self.presenca
        if p is None:
            return ""
        try:
            return m.texto_presenca(p.estado, p.quando, p.aprox)
        except Exception:
            # o titulo nunca pode derrubar o que a pessoa pediu (tocar,
            # baixar, transcrever): sem status, so o nome
            log.exception("não consegui montar o status da conversa")
            return ""

    # ------------------------------------------------ contatos online
    def _online_atual(self):
        """A lista mostra o tipo Contatos online."""
        return self.filtro_tipo == "online" and not self._filtro_pers_vale()

    def _provedores_de_presenca(self):
        return [(cid, p) for cid, p in list(self.contas.provedores.items())
                if getattr(p, "PRESENCA_DE_CONTATOS", False)
                and self.estados.get(cid) == ev.CONECTADA] \
            if self.contas else []

    def _verificar_online(self, falar=False, aviso=False):
        """Pergunta ao WhatsApp, aos poucos, quem esta online. `aviso`: o
        acompanhamento do "ficou online" (as pessoas mais recentes), que nao
        mexe na lista nem fala o andamento."""
        origem = "conversas" if aviso else online_nucleo.origem_valida(
            self.cfg.get("online_origem"))
        quantidade = online_nucleo.LIMITE_DO_AVISO if aviso else \
            online_nucleo.quantidade_valida(self.cfg.get("online_quantidade"))
        validade = 60 if aviso else online_nucleo.VALIDADE_S
        marcas = self._online_ultima_aviso if aviso else self._online_ultima
        agora = time.monotonic()
        comecou = False
        for conta_id, p in self._provedores_de_presenca():
            if self._online_varrendo.get(conta_id):
                continue
            ultima = marcas.get(conta_id)
            if ultima is not None and agora - ultima < validade:
                continue
            marcas[conta_id] = agora
            comecou = True
            self._iniciar_verificacao(conta_id, p, origem, quantidade,
                                      falar and not aviso)
        if falar and not comecou:
            self._online_resumo()

    def _iniciar_verificacao(self, conta_id, p, origem, quantidade, falar):
        ignorados = self.cfg.get("online_ignorados")
        conversas = [c for c in self.indice.values()
                     if c.conta_id == conta_id
                     and not online_nucleo.ignorada(ignorados, c.chave)]
        salvos = p.contatos_salvos_ids() if origem == "salvos" else ()
        ids = online_nucleo.escolher_conversas(conversas, origem,
                                               quantidade, salvos,
                                               self._trancadas_no_online())
        self._online_varrendo[conta_id] = True
        self._online_feitas[conta_id] = 0
        if falar:
            self._online_falar = True
        if not online_nucleo.usa_grupos(origem):
            self._online_extras = {k: v for k, v in
                                   self._online_extras.items()
                                   if k[0] != conta_id}
            p.verificar_presenca(ids)
            return

        def trabalho():
            try:
                candidatos = p.pessoas_dos_grupos()
            except Exception:
                log.exception("não consegui ler as pessoas dos grupos")
                candidatos = []
            wx.CallAfter(self._online_grupos_prontos, conta_id, p, ids,
                         candidatos, quantidade)
        threading.Thread(target=trabalho, daemon=True,
                         name="pessoas-dos-grupos").start()

    def _online_grupos_prontos(self, conta_id, p, ids, candidatos,
                               quantidade):
        if not self:
            return
        ja = {c.id for c in self.indice.values() if c.conta_id == conta_id}
        novos = online_nucleo.escolher_de_grupos(candidatos, ja, quantidade)
        self._online_extras = {k: v for k, v in self._online_extras.items()
                               if k[0] != conta_id}
        for id_, nome, grupo in novos:
            c = m.Conversa(conta_id, id_, online_nucleo.nome_do_contato(
                nome, grupo), servico="whatsapp", tipo="privada")
            self._online_extras[c.chave] = c
        p.verificar_presenca(ids + [i for i, _, _ in novos])

    def _ev_progresso_presenca(self, e):
        if e.concluida:
            self._online_varrendo.pop(e.conta_id, None)
            self._online_feitas.pop(e.conta_id, None)
            if self._online_atual():
                self._ordenar()
                self._preencher_conversas()
            if self._online_falar and not self._online_varrendo:
                self._online_falar = False
                self._online_resumo()
            return
        antes = self._online_feitas.get(e.conta_id, 0)
        self._online_feitas[e.conta_id] = e.feitas
        if self._online_falar:
            for pct in online_nucleo.marcos(antes, e.feitas, e.total):
                self.fala.falar(online_nucleo.texto_progresso(pct),
                                interromper=True)

    def _online_resumo(self):
        n = len(self.conversas) if self._online_atual() else \
            len(self._online_set)
        self.fala.falar(online_nucleo.texto_resumo(n), interromper=True)

    def _refazer_lista_online(self):
        """Refaz a lista de contatos online; varias respostas seguidas viram
        uma atualizacao so."""
        if self._online_refresco is not None:
            return
        def refazer():
            self._online_refresco = None
            if self and self._online_atual():
                self._ordenar()
                self._preencher_conversas()
        self._online_refresco = wx.CallLater(300, refazer)

    def _registrar_online(self, e):
        chave = (e.conta_id, e.conversa_id)
        if online_nucleo.ignorada(self.cfg.get("online_ignorados"), chave):
            # fora do rastreio de Contatos online; o titulo da janela nao
            # passa por aqui
            if self.online.estado(chave) is not None:
                self.online.mudar(chave, "offline", e.quando)
                self._online_set = frozenset(self.online.online())
                if self._online_atual():
                    self._refazer_lista_online()
            return
        antes = self.online.mudar(chave, e.estado, e.quando)
        if e.estado == "online" and online_nucleo.deve_avisar(
                online_nucleo.aviso_valido(self.cfg.get("online_avisar")),
                antes, bool(self._online_varrendo.get(e.conta_id)),
                chave == self.atual):
            conv = self.indice.get(chave) or self._online_extras.get(chave)
            if conv is not None and conv.nome and                     not self._avisos_calados():
                self.fala.falar(online_nucleo.texto_aviso(conv.nome))
        elif e.estado == "offline" and self.cfg.get("online_avisar_saida") \
                and online_nucleo.deve_avisar_saida(
                    online_nucleo.aviso_valido(self.cfg.get("online_avisar")),
                    antes, chave == self.atual):
            conv = self.indice.get(chave) or self._online_extras.get(chave)
            if conv is not None and conv.nome and                     not self._avisos_calados():
                self.fala.falar(online_nucleo.texto_aviso_saida(conv.nome))
        if antes != e.estado:
            self._online_set = frozenset(self.online.online())
            if self._online_atual():
                self._refazer_lista_online()

    @seguro
    def _online_janela(self, em_uso):
        """A janela entrou ou saiu de uso: com o aviso ligado, a conta so
        aparece online enquanto ela esta em uso."""
        if online_nucleo.aviso_valido(self.cfg.get("online_avisar")) != \
                "todas":
            return
        for _, p in self._provedores_de_presenca():
            p.janela_em_uso(em_uso)
        if em_uso:
            self._verificar_online(aviso=True)

    def _abrir_extra_online(self, conv):
        """Pessoa de um grupo, sem conversa ainda: cria a conversa."""
        if conv.chave in self.indice or \
                conv.chave not in self._online_extras:
            return conv
        return self._adotar_conversa_do_servidor(conv)

    def _ev_presenca(self, e):
        if e.estado in ("online", "offline"):
            self._registrar_online(e)
            self.online.lembrar((e.conta_id, e.conversa_id), e,
                                time.monotonic())
        if (e.conta_id, e.conversa_id) != self.atual or \
                not self.cfg.get("status_no_titulo"):
            return
        if e.estado in ("digitando", "gravando", "enviando"):
            # o servico so avisa quando comeca e quando para: se o "parou"
            # se perder, o aviso some sozinho
            self.digitando = (e, time.time() + 10)
            wx.CallLater(10500, self._atualizar_titulo)
        elif e.estado == "parou":
            self.digitando = None
        else:
            self.presenca = e
        self._atualizar_titulo()

    def _ev_online_do_grupo(self, e):
        if (e.conta_id, e.conversa_id) != self.atual or \
                not self.cfg.get("status_no_titulo"):
            return
        self.online_do_grupo = e.online
        self._atualizar_titulo()

    def _atualizar_titulo(self):
        """Titulo da janela: conversa aberta e o que esta em andamento
        (sincronia do historico, downloads de midia). Sem nada disso, quantas
        conversas tem nao lidas."""
        base = NOME
        conv = self.indice.get(self.atual) if self.atual else None
        if conv is not None:
            base = "%s: %s" % (NOME, conv.nome)
            status = self._status_da_conversa()
            if self.online_do_grupo is not None and conv.tipo == "grupo" \
                    and self.cfg.get("status_no_titulo"):
                status = ", ".join(x for x in (
                    status, "%d online" % self.online_do_grupo) if x)
            if getattr(conv, "temporaria_s", 0):
                status = ", ".join(x for x in (status, "mensagens "
                                   "temporárias: %s" % m.texto_periodo(
                                       conv.temporaria_s, conv.servico)) if x)
            if status:
                base += " (%s)" % status
        extras = []
        agora = time.time()
        for cid, (pct, quando) in list(self.sincronia.items()):
            if agora - quando > 90:      # o celular parou de mandar
                del self.sincronia[cid]
                continue
            servico = m.SERVICOS.get(self.contas.servico(cid), "") \
                if self.contas else ""
            extras.append("%s sincronizando %d%%" % (servico, pct))
        for cid, pct in self.interrompidas.items():
            servico = m.SERVICOS.get(self.contas.servico(cid), "") \
                if self.contas else ""
            extras.append("%s sincronia interrompida em %d%%" % (servico,
                                                                  pct))
        if self._salvando is not None:
            extras.append(self._titulo_salvando())
        envios = list(self.progresso_envios.values())
        if len(envios) == 1:
            extras.append("enviando mídia %d%%" % envios[0])
        elif len(envios) > 1:
            extras.append("enviando %d mídias" % len(envios))
        n = len(self.progresso_midias)
        if n == 1:
            pct = next(iter(self.progresso_midias.values()))
            extras.append("baixando mídia %d%%" % pct if pct > 0
                          else "baixando mídia")
        elif n > 1:
            extras.append("baixando %d mídias" % n)
        if self._tempo_gravacao_titulo is not None:
            segundos, pausada = self._tempo_gravacao_titulo
            extras.append("%s %d segundos" % (
                "pausado" if pausada else "gravando", segundos))
        if conv is None and not extras:
            n = self._conversas_nao_lidas()
            if n:
                base += " (%d)" % n
        titulo = base + (" - " + ", ".join(extras) if extras else "")
        if titulo != self.GetTitle():
            self.SetTitle(titulo)

    def _conversas_nao_lidas(self):
        """As mesmas conversas do filtro Nao lidas, em todas as contas."""
        return sum(1 for c in self.indice.values() if "#" not in c.id and
                   m.passa_filtro(c, "nao_lidas"))

    # ============================================================== inicio
    def comecar(self):
        """Mostra as conversas guardadas e liga as contas."""
        for dados in self.cfg.contas():
            self._juntar_conversas(dados["id"], self.banco.conversas(
                dados["id"]))
        self._sincronizar_menu_da_lista()
        self._sincronizar_menu_da_lista_msgs()
        self._carregar_previas()
        self._preencher_conversas()
        self.contas.iniciar_salvas()
        if not self.cfg.contas():
            self.lista_conv.Set([TEXTO_SEM_CONTAS])
            wx.CallLater(400, self._oferecer_primeira_conta)
        # a lista de conversas sempre abre no topo, com o foco nela; onde a
        # pessoa parou fica guardado dentro de cada conversa (posicao)
        self.lista_conv.SetFocus()
        if self.lista_conv.GetCount():
            self.lista_conv.SetSelection(0)
        log.info("fala direta pelo NVDA: %s", self.fala.ativa())
        self._apagar_expiradas()
        wx.CallLater(5000, self._conferir_agendadas)
        wx.CallLater(30000, self._conferir_pedidos_de_entrada)
        threading.Thread(target=self._conferir_copia_ao_abrir, daemon=True,
                         name="conferir-copia").start()
        saude_dados.ao_falhar = lambda onde, detalhe: wx.CallAfter(
            self._alertar_banco, "lendo " + onde, detalhe)
        threading.Thread(target=self._conferir_dados_ao_abrir, daemon=True,
                         name="conferir-dados").start()
        if self.cfg.get("verificar_atualizacoes"):
            wx.CallLater(8000, lambda: self._verificar_atualizacoes(False))
        self._agendar_busca_de_versao()
        uso.registrar_tempo("abertura", time.time() - uso.INICIO)
        uso.instalar_contador_de_registro()
        uso_chamadas.instalar()
        if self.cfg.get("compartilhar_uso"):
            # soma o que a vez anterior deixou (so existiam na memoria)
            uso.carregar_pendente()
        # a pergunta vem logo, antes de a pessoa entrar nas conversas; o
        # envio (sem tela) espera as contas conectarem
        wx.CallLater(300, self._perguntar_uso)
        wx.CallLater(20000, self._enviar_uso)

    def _dados_de_uso(self):
        leitor = getattr(self.fala, "leitor", "") or ""
        return uso.montar(self.cfg, len(self.indice), leitor)

    @seguro
    def _ver_uso(self):
        dialogos.mostrar_texto(self, "O que o compartilhamento de uso envia",
                               uso.texto_para_ver(self._dados_de_uso()),
                               "Informações de uso")

    @seguro
    def _perguntar_uso(self):
        """Logo ao abrir (com contas ja cadastradas, para nao atrapalhar o
        primeiro uso). Volta a cada versao nova (no minimo 7 dias depois)
        para quem saiu com Esc; quem tocou em Nao compartilhar nao e mais
        perguntado."""
        if not self.cfg.contas() or not uso.devo_perguntar(self.cfg):
            return
        resposta = dialogos.perguntar_uso(self, TEXTO_PERGUNTA_USO,
                                          self._ver_uso)
        uso.registrar_pergunta(self.cfg, resposta)
        if resposta == "sim":
            self.fala.falar("Compartilhamento de uso ligado. Para mudar, "
                            "Configurações, Interface.")
            self._enviar_uso()

    @seguro
    def _enviar_uso(self):
        uso.iniciar_gravacao(self.cfg)    # (so com a caixa marcada)
        if uso.devido(self.cfg):
            uso.enviar_em_segundo_plano(self.cfg, self._dados_de_uso())

    @seguro
    def _oferecer_primeira_conta(self):
        self._escolher_servico_e_adicionar(
            "Bem-vindo ao %s. Ainda não há nenhuma conta. Escolha qual "
            "adicionar agora, ou cancele para fazer isso depois pelo menu "
            "(tecla Alt), em Novo, Nova conta." % NOME)

    # itens do menu que so fazem sentido com uma conta do servico:
    # chave -> (servico, chave do item logo acima, para voltar ao lugar)
    ITENS_POR_SERVICO = {"meta_ai": ("whatsapp", "nova_chamada_video"),
                         "busca_global": ("telegram", "busca_criterios"),
                         "busca_canais": ("whatsapp", "busca_criterios")}

    # itens que so existem com um modulo instalado (os modulos nao mudam com
    # o programa aberto, entao saem uma vez, ao montar o menu). Cada valor e
    # a lista de modulos de que ao menos UM precisa estar instalado.
    ITENS_POR_MODULO = ITENS_POR_MODULO

    def _esconder_itens_de_modulos(self, m_cham):
        for chave, precisa in self.ITENS_POR_MODULO.items():
            if any(modulos.instalado(c) for c in precisa):
                continue
            item, menu = self.itens[chave], self._menu_do_item[chave]
            if menu.FindItemById(item.GetId()) is not None:
                menu.Remove(item)
        # sobram separadores soltos (no comeco, no fim ou em fila)
        itens = list(m_cham.GetMenuItems())
        anterior_separador = True
        for it in itens:
            if it.IsSeparator():
                if anterior_separador:
                    m_cham.Remove(it)
                anterior_separador = True
            else:
                anterior_separador = False
        sobra = list(m_cham.GetMenuItems())
        if sobra and sobra[-1].IsSeparator():
            m_cham.Remove(sobra[-1])

    def _ajustar_menu_por_contas(self):
        """Tira do menu o que e de um servico sem conta cadastrada (a Meta AI
        sem WhatsApp) e poe de volta, no mesmo lugar, quando a conta
        aparece."""
        servicos = {d.get("servico") for d in self.cfg.contas()
                    if d.get("ativa", True) is not False
                    and modulos.instalado(d.get("servico"))}
        for chave, (servico, acima) in self.ITENS_POR_SERVICO.items():
            item, menu = self.itens[chave], self._menu_do_item[chave]
            presente = menu.FindItemById(item.GetId()) is not None
            if servico in servicos and not presente:
                ids = [i.GetId() for i in menu.GetMenuItems()]
                ancora = self.itens[acima].GetId()
                if ancora not in ids:      # a chamada de video saiu do menu
                    ancora = self.itens["nova_msg"].GetId()
                menu.Insert(ids.index(ancora) + 1, item)
            elif servico not in servicos and presente:
                menu.Remove(item)

    @seguro
    def _adicionar_conta_pelo_menu(self):
        self._escolher_servico_e_adicionar(
            "Escolha o serviço da conta que quer adicionar.")

    def _escolher_servico_e_adicionar(self, texto):
        """Janela para escolher o servico; depois, a tela de dados dele."""
        servicos = [s for s in ("telegram", "whatsapp", "signal", "discord",
                                "teams", "meet")
                    if modulos.instalado(s)]
        if not servicos:
            wx.MessageBox("Nenhum serviço está instalado. Para adicionar "
                          "uma conta, execute o instalador do Aurora Social de "
                          "novo e marque o módulo WhatsApp ou o Telegram.",
                          NOME, wx.OK | wx.ICON_WARNING, self)
            return
        if len(servicos) == 1:
            self.adicionar_conta(servicos[0])
            return
        dlg = wx.SingleChoiceDialog(self, texto, "Adicionar conta",
                                    [m.SERVICOS[x] for x in servicos])
        try:
            if dlg.ShowModal() != wx.ID_OK:
                return
            servico = servicos[dlg.GetSelection()]
        finally:
            dlg.Destroy()
        self.adicionar_conta(servico)

    @seguro
    def adicionar_conta(self, servico):
        if servico == "meet":
            # O Meet não usa telefone: pede o client id OAuth (do Google
            # Cloud) e já abre o login do Google no navegador.
            dlg = DialogoMeet(self)
            try:
                if dlg.ShowModal() != wx.ID_OK:
                    return
                client_id, client_secret, escopos = (dlg.client_id,
                                                     dlg.client_secret,
                                                     dlg.escopos)
            finally:
                dlg.Destroy()
            dados = {"id": "meet-%s" % __import__("uuid").uuid4().hex[:8],
                     "servico": "meet"}
            if client_id:
                dados["client_id"] = client_id
            if client_secret:
                dados["client_secret"] = client_secret
            if escopos:
                dados["escopos"] = escopos
            self.cfg.salvar_conta(dados)
            self.contas.ativar(dados["id"]) if hasattr(self.contas, "ativar") else None
            self._ajustar_menu_por_contas()
            self.fala.falar(
                "Conta do Meet criada. O login do Google abre no navegador "
                "quando a conta conectar.", interromper=True)
            return
        if servico == "teams":
            escolha = self._teams_login()
            if escolha is None:
                return
            modo, client_id = escolha
            # institucional: o client id (app do Entra) vai para a conta e o
            # OAuth de código de dispositivo abre na janela
            if not client_id:
                wx.MessageBox(
                    "Informe o id do aplicativo (client id) do Entra para "
                    "entrar com a conta institucional.", NOME,
                    wx.OK | wx.ICON_WARNING, self)
                return
            antes = set(self.contas.provedores)
            if not self.contas.adicionar("teams"):
                wx.MessageBox("Não foi possível criar a conta do Teams.",
                              NOME, wx.OK | wx.ICON_WARNING, self)
                return
            novas = set(self.contas.provedores) - antes
            p = self.contas.provedor(next(iter(novas))) if novas else None
            if p is not None:
                for d in self.cfg.contas():
                    if d.get("servico") == "teams" and "pessoal" not in str(d.get("id")):
                        self.cfg.salvar_conta({**d, "client_id": client_id})
                        break
                p.graph.client_id = client_id
            self._ajustar_menu_por_contas()
            self._teams_rodar(
                "Entrar no Teams (conta institucional)",
                lambda: "siga as instruções no navegador que abriu"
                if p is not None and p.iniciar_sessao() else "não entrou")
            return

        token = ""
        if servico == "discord":
            from aurora_social.interface.discord_login import                 DialogoLoginDiscord
            dlg = DialogoLoginDiscord(self)
            resultado = dlg.ShowModal()
            token = dlg.token
            dlg.Destroy()
            if resultado != wx.ID_OK or not token:
                return
        sugestao = self._telefone_sugerido()
        historico = "recentes"
        if servico == "whatsapp":
            historico = self._escolher_historico()
            if historico is None:
                return
        antes = set(self.contas.provedores)
        if not self.contas.adicionar(servico, sugestao, historico,
                                     token=token):
            wx.MessageBox("Não foi possível adicionar a conta: faltam "
                          "as credenciais do aplicativo para o Telegram, "
                          "ou a pasta de dados da conta não pôde ser "
                          "criada.", NOME, wx.OK | wx.ICON_WARNING, self)
            return
        self._ajustar_menu_por_contas()
        self.SetStatusText("Conectando ao %s..." % m.SERVICOS[servico])
        if servico == "whatsapp":
            for conta_id in set(self.contas.provedores) - antes:
                self._limpar_codigo_trancadas()
                self._abrir_pareamento(conta_id, sugestao)

    def _telefone_sugerido(self):
        """O numero da conta ja usada (Telegram) ou o dos testes."""
        for dados in self.cfg.contas():
            if dados.get("telefone"):
                return dados["telefone"]
        return config.telefone_dos_testes()

    def _escolher_historico(self):
        from aurora_social.provedores.whatsapp import OPCOES_HISTORICO
        return dialogos.escolher_historico(self, OPCOES_HISTORICO)

    @seguro
    def _parear_whatsapp_de_novo(self, conta_id):
        historico = self._escolher_historico()
        if historico is None:
            return
        self.pareamento_recusado.discard(conta_id)
        if self.contas.parear_de_novo(conta_id, historico):
            self._limpar_codigo_trancadas()
            self._abrir_pareamento(conta_id, self._telefone_sugerido())

    def _nome_da_conta(self, dados):
        return dados.get("nome") or dados.get("telefone") or dados["id"]

    def _itens_de_contas(self):
        """[(id, rotulo, ativa)] das contas, para Gerenciar contas."""
        return [(c["id"], "%s, %s" % (self._nome_da_conta(c),
                                      m.SERVICOS.get(c.get("servico"), "")),
                 c.get("ativa", True) is not False)
                for c in self.cfg.contas()]

    @seguro
    def _gerenciar_contas(self):
        """Lista de contas com caixa de marcar (ativada ou desativada)
        e, com a conta em foco, os botoes Nova conta, Excluir e
        Renomear."""
        if not self.cfg.contas():
            self.fala.falar("Não há contas. Use Novo, Nova conta.")
            return
        from aurora_social.interface.gerenciar_contas import DialogoContas
        dlg = DialogoContas(self, self._itens_de_contas, self._marcar_conta,
                            self._excluir_conta_id, self._renomear_conta_id,
                            self._adicionar_conta_pelo_menu,
                            dados=(self.cfg.get("contas_em_pastas"),
                                   self.cfg.get("contas_pasta") or ""))
        try:
            dlg.ShowModal()
            mudou = self._salvar_dados_das_contas(dlg.valores())
        finally:
            dlg.Destroy()
        if mudou:
            self._oferecer_reinicio(
                "Onde ficam os dados das contas só muda quando o %s abre "
                "de novo." % NOME)
        # A conta em foco pode ter sido excluída: devolve o foco à janela.
        self.lista_conv.SetFocus()

    def _salvar_dados_das_contas(self, valores):
        """Guarda a caixa de separar os dados por conta e a pasta escolhida
        (Gerenciar contas). True se algo mudou (so vale ao reabrir). Uma
        pasta que nao da para criar nao e guardada."""
        if valores is None:
            return False
        separar, pasta = bool(valores[0]), valores[1]
        if separar and pasta:
            try:
                os.makedirs(pasta, exist_ok=True)
            except OSError as erro:
                log.warning("pasta das contas recusada (%r): %s", pasta, erro)
                wx.MessageBox("Não consegui usar a pasta %s: %s. A pasta "
                              "dos dados das contas não foi mudada." % (
                                  pasta, erro), NOME, wx.OK | wx.ICON_WARNING,
                              self)
                pasta = self.cfg.get("contas_pasta") or ""
        mudou = False
        for chave, valor in (("contas_em_pastas", separar),
                             ("contas_pasta", pasta)):
            if self.cfg.get(chave) != valor:
                self.cfg.set(chave, valor)
                log.info("configuração mudada: %s = %r", chave, valor)
                mudou = True
        return mudou

    def _marcar_conta(self, conta_id, ativa):
        """Liga ou desliga uma conta e diz o que aconteceu."""
        dados = next((c for c in self.cfg.contas() if c["id"] == conta_id),
                     None)
        if dados is None:
            return False
        nome = self._nome_da_conta(dados)
        if ativa:
            mudou = self.contas.ativar(conta_id)
            texto = "%s ativada, conectando." % nome
        else:
            mudou = self.contas.desativar(conta_id)
            texto = "%s desativada." % nome
        self._atualizar_caixa_conta()
        self._ajustar_menu_por_contas()
        self.fala.falar(texto if mudou else "Não consegui mudar %s." % nome,
                        interromper=True)
        return bool(mudou)

    def _renomear_conta_id(self, conta_id, nome=None):
        """Pede um nome para a conta (se `nome` nao vier) e o grava. True se
        mudou."""
        dados = next((c for c in self.cfg.contas() if c["id"] == conta_id),
                     None)
        if dados is None:
            return False
        if nome is None:
            dlg = dialogos.DialogoCampos(
                self, "Renomear a conta", "Escolha o nome que esta conta "
                "terá no Aurora Social. Deixe em branco para voltar ao nome do "
                "serviço.", [("Nome da conta", self._nome_da_conta(dados),
                              False)])
            try:
                if dlg.ShowModal() != wx.ID_OK:
                    return False
                nome = dlg.valores()[0]
            finally:
                dlg.Destroy()
        if not self.contas.renomear(conta_id, nome):
            return False
        self._atualizar_caixa_conta()
        novo_nome = self.contas.nome(conta_id)
        self.fala.falar("Conta renomeada para %s." % novo_nome,
                        interromper=True)
        return True

    @seguro
    def _excluir_conta_id(self, conta_id):
        """Pergunta e remove a conta do Aurora Social (as conversas e mensagens
        guardadas dela neste computador). True se removeu."""
        dados = next((c for c in self.cfg.contas() if c["id"] == conta_id),
                     None)
        if dados is None:
            return False
        nome = "%s, %s" % (self._nome_da_conta(dados),
                           m.SERVICOS.get(dados.get("servico"), ""))
        r = wx.MessageBox(
            "Excluir a conta %s? As conversas e mensagens guardadas dela "
            "neste computador serão apagadas. A conta continua existindo no "
            "celular." % nome, "Excluir uma conta",
            wx.YES_NO | wx.NO_DEFAULT | wx.ICON_QUESTION, self)
        if r != wx.YES:
            return False
        self.contas.remover(conta_id)
        self._ajustar_menu_por_contas()
        for chave in [k for k in self.indice if k[0] == conta_id]:
            del self.indice[chave]
            self.cache.pop(chave, None)
        if self.atual and self.atual[0] == conta_id:
            self.atual = None
            self.lista_msgs.Set([TEXTO_SEM_CONVERSA])
            self._mostrar_conversa(False, False)
            self._atualizar_titulo()
        self.estados.pop(conta_id, None)
        self._ordenar()
        if self.conversas:
            self._preencher_conversas()
        else:
            self._chaves_conv = []
            self._rotulos_conv = []
            self.lista_conv.Set([TEXTO_SEM_CONTAS])
        self._atualizar_caixa_conta()
        self.fala.falar("Conta excluída.", interromper=True)
        return True

    # --------------------------------------------------- pareamento WhatsApp
    def _abrir_pareamento(self, conta_id, telefone=""):
        dlg = self.pareamentos.get(conta_id)
        if dlg:
            return dlg

        def gerar(telefone):
            self._telefone_do_codigo[conta_id] = telefone
            p = self.contas.provedor(conta_id)
            if p is not None:
                p.pedir_codigo_pareamento(telefone)
        provedor = self.contas.provedor(conta_id) if self.contas else None
        servico = getattr(getattr(provedor, "conta", None), "servico",
                          "WhatsApp")
        dlg = dialogos.DialogoPareamento(
            self, self.fala.falar, gerar,
            lambda: self._pareamento_cancelado(conta_id), telefone, bipe,
            lambda: self._reiniciar_pareamento(conta_id),
            servico=servico)
        self.pareamentos[conta_id] = dlg
        dlg.Show()
        dlg.Raise()
        log.info("janela de pareamento aberta")
        return dlg

    def _pareamento_cancelado(self, conta_id):
        self.pareamentos.pop(conta_id, None)
        if self.contas.cancelar_nova(conta_id):
            self.fala.falar("Conexão do WhatsApp cancelada.")
        else:
            # conta salva desconectada: nao reabrir sozinho
            self.pareamento_recusado.add(conta_id)
        log.info("pareamento fechado sem concluir")

    def _ev_qr(self, e):
        if e.conta_id in self.pareamento_recusado:
            return
        dlg = self._abrir_pareamento(e.conta_id)
        dlg.mostrar_qr(e.codigo)
        telefone = self._regerar_codigo.pop(e.conta_id, None)
        if telefone:
            # a conexao foi refeita por falta dela: o QR novo mostra que
            # voltou, e o codigo que a pessoa tinha pedido sai agora
            p = self.contas.provedor(e.conta_id)
            if p is not None:
                dlg.retomar_codigo()
                p.pedir_codigo_pareamento(telefone)

    def _reiniciar_pareamento(self, conta_id):
        """Recomeca a conexao do WhatsApp que esta pareando (fora da janela,
        porque parar a anterior pode levar alguns segundos)."""
        dlg = self.pareamentos.get(conta_id)
        if dlg:
            dlg.reiniciou()

        def trabalho():
            self.contas.reiniciar_pareamento(conta_id)
        threading.Thread(target=trabalho, daemon=True,
                         name="reiniciar-pareamento").start()

    def _ev_pareamento_falhou(self, e):
        dlg = self.pareamentos.get(e.conta_id)
        if dlg is None:
            return
        if e.metodo == "qr_expirou":
            # o WhatsApp parou de mandar QR: pede outro, sem contar como
            # recusa. Com um codigo ja gerado nao mexe (e o que a pessoa
            # esta digitando no celular).
            if dlg.codigo_gerado:
                return
            dlg.renovacoes = getattr(dlg, "renovacoes", 0) + 1
            na_tela_do_qr = getattr(dlg, "pagina", "") == "qr"
            if dlg.renovacoes > 5:
                if na_tela_do_qr:
                    dlg.avisar("O QR Code venceu várias vezes. Feche esta "
                               "janela e tente de novo quando puder "
                               "escanear.")
                return
            if na_tela_do_qr:
                dlg.avisar("O QR Code venceu. Estou pedindo um novo: aguarde "
                           "alguns segundos.")
            self._reiniciar_pareamento(e.conta_id)
            return
        if e.metodo == "sem_conexao":
            # nao e o WhatsApp recusando: a conexao fechou sozinha (o QR so
            # dura uns 2 min e 40 s). Refaz e gera o codigo na sequencia.
            dlg.reconexoes = getattr(dlg, "reconexoes", 0) + 1
            if dlg.reconexoes > 2:
                dlg.avisar("Não consegui reconectar ao WhatsApp. Confira a "
                           "internet, feche esta janela e tente de novo.")
                return
            self._regerar_codigo[e.conta_id] =                 self._telefone_do_codigo.get(e.conta_id, "")
            dlg.avisar("A conexão com o WhatsApp tinha fechado, porque o "
                       "tempo de espera acabou. Estou reconectando e gero o "
                       "código sozinho: aguarde alguns segundos.")
            self._reiniciar_pareamento(e.conta_id)
            return
        dlg.falhas += 1
        bipe("erro")
        if dlg.falhas > 3:
            self.fala.falar("O WhatsApp recusou o pareamento de novo. Feche "
                            "esta janela e tente mais tarde.",
                            interromper=True)
            return
        if e.metodo == "codigo":
            dlg.avisar("O celular não aceitou o código. Estou refazendo a "
                       "conexão: confira o número, gere um código novo e "
                       "digite-o no celular assim que aparecer.")
        else:
            dlg.avisar("O WhatsApp recusou o QR Code. Estou refazendo a "
                       "conexão: um QR Code novo chega em alguns segundos.")
        self._reiniciar_pareamento(e.conta_id)

    def _ev_codigo(self, e):
        dlg = self.pareamentos.get(e.conta_id)
        if dlg:
            dlg.mostrar_codigo(e.codigo, e.erro)

    def obter_credenciais_telegram(self):
        """Usada pelo gerenciador de contas (na thread da janela)."""
        cred = config.credenciais_telegram(self.cfg)
        if cred is not None:
            return cred
        cred = dialogos.pedir_credenciais_telegram(
            self, config.credenciais_validas)
        if cred is not None:
            self.cfg.dados["telegram_api_id"] = cred[0]
            self.cfg.dados["telegram_api_hash"] = cred[1]
            self.cfg.salvar()
        return cred

    def pedir(self, conta, etapa, erro):
        """Chamada na thread do provedor: mostra o pedido de login na janela
        e espera a resposta."""
        resultado = {}
        pronto = threading.Event()

        def mostrar():
            try:
                self.Raise()
                valor = conta.telefone if etapa == "telefone" else ""
                resultado["v"] = dialogos.pedir_login(
                    self, m.SERVICOS.get(conta.servico, conta.servico),
                    etapa, erro, valor)
            except Exception:
                log.exception("erro no pedido de login")
            finally:
                pronto.set()
        wx.CallAfter(mostrar)
        pronto.wait()
        log.info("pedido de login (%s): %s", etapa,
                 "cancelado" if resultado.get("v") is None else "respondido")
        return resultado.get("v")

    # ============================================================= eventos
    def _ao_evento(self, e):
        tratador = {
            ev.EstadoConta: self._ev_estado,
            ev.ContaPronta: self._ev_conta_pronta,
            ev.ConversasAtualizadas: self._ev_conversas,
            ev.ConversaApagadaNoCelular: self._ev_conversa_apagada,
            ev.ConversaLimpaNoCelular: self._ev_conversa_limpa,
            ev.AutoresAtualizados: self._ev_autores_atualizados,
            ev.MensagemApagadaNoCelular: self._ev_mensagem_apagada,
            ev.MensagensCarregadas: self._ev_mensagens,
            ev.MaisAntigas: self._ev_mais_antigas,
            ev.MensagemNova: self._ev_nova,
            ev.EnvioFalhou: self._ev_falha,
            ev.LeituraConfirmada: self._ev_leitura,
            ev.Aviso: self._ev_aviso,
            ev.EstadosMensagens: self._ev_estados_mensagens,
            ev.QrPareamento: self._ev_qr,
            ev.CodigoPareamento: self._ev_codigo,
            ev.PareamentoFalhou: self._ev_pareamento_falhou,
            ev.Presenca: self._ev_presenca,
            ev.OnlineDoGrupo: self._ev_online_do_grupo,
            ev.ProgressoPresenca: self._ev_progresso_presenca,
            ev.ChamadaWhatsApp: self._ev_chamada_whatsapp,
            ev.ChamadaEmEspera: self._ev_chamada_em_espera,
            ev.SincronizacaoConcluida: self._ev_sincronia,
            ev.ProgressoSincronia: self._ev_progresso_sincronia,
            ev.ProgressoMidia: self._ev_progresso_midia,
            ev.ProgressoEnvio: self._ev_progresso_envio,
            ev.MidiaBaixada: self._ev_midia_baixada,
            ev.EstadoChamada: self._ev_chamada,
            ev.GravacaoDeChamada: self._gravacao_de_chamada_pronta,
            ev.EstadoChatDeVoz: self._ev_chat_de_voz,
            ev.ChamadaEmAndamento: self._ev_chamada_em_andamento,
            ev.ResultadoDeConvites: self._ev_resultado_de_convites,
            ev.ChatDeVozAtivo: self._ev_chat_de_voz_ativo,
            ev.MensagemAtualizada: self._ev_atualizada,
        }.get(type(e))
        if tratador is not None and self:
            tratador(e)

    def _ev_estado(self, e):
        antes = self.estados.get(e.conta_id)
        self.estados[e.conta_id] = e.estado
        log.info("conta %s: estado %s -> %s", e.conta_id, antes, e.estado)
        nome = self.contas.nome(e.conta_id) if self.contas else e.conta_id
        self.SetStatusText("%s: %s" % (nome, e.estado))
        if e.estado == ev.CONECTADA and hasattr(self, "arvore_discord") \
                and self.arvore_discord.IsShown():
            # a conta reconectou: a árvore repinta com os servidores novos
            self._ajustar_vista_discord()
        servico = m.SERVICOS.get(self.contas.servico(e.conta_id), "") \
            if self.contas else ""
        if antes == ev.CONECTADA and e.estado != ev.CONECTADA and \
                e.estado != ev.PRECISA_LOGIN:
            # queda curta (o servidor fecha a conexao e ela volta em ~1 s)
            # nao avisa: o som e a fala so vem se passar do prazo
            self._caiu.add(e.conta_id)
            self._queda_avisada.discard(e.conta_id)
            uso.contar("quedas", (self.contas.servico(e.conta_id)
                                  if self.contas else "") or "outro")
            numero =self._quedas.get(e.conta_id, 0) + 1
            self._quedas[e.conta_id] = numero
            wx.CallLater(SEGUNDOS_PARA_AVISAR_QUEDA * 1000,
                         self._avisar_queda_longa, e.conta_id, numero)
        if e.estado == ev.CONECTADA and antes != ev.CONECTADA:
            avisar = True
            if e.conta_id in self._caiu:
                self._caiu.discard(e.conta_id)
                avisar = e.conta_id in self._queda_avisada
                self._queda_avisada.discard(e.conta_id)
                if avisar:
                    bipe("reconectada")
            self._queda_avisada.discard(e.conta_id)
            if avisar:
                self.fala.falar("%s conectado." % servico)
            self._trazer_contatos_da_conta(e.conta_id)
            # as capacidades (chamada etc.) podem ficar prontas depois da
            # conexão: reavalia o menu daqui a pouco
            self._menu_capacidade_vista = None
            wx.CallLater(4000, self._reavaliar_capacidades_do_menu)
            self.online.esquecer_conta(e.conta_id)
            self._online_ultima.pop(e.conta_id, None)
            self._online_ultima_aviso.pop(e.conta_id, None)
            if self.IsActive():
                wx.CallLater(3000, self._online_janela, True)
            if self.interrompidas.pop(e.conta_id, None) is not None:
                self._atualizar_titulo()
        elif e.estado == ev.PRECISA_LOGIN:
            self._queda_avisada.add(e.conta_id)   # a fala ja avisou
            self.fala.falar("%s: %s." % (servico, e.detalhe or e.estado))
            if e.detalhe == "desconectada pelo celular":
                wx.CallAfter(self._oferecer_parear_de_novo, e.conta_id)

    @seguro
    def _avisar_queda_longa(self, conta_id, numero):
        """Passou o prazo e a conta continua fora: toca o som de desconectada.
        Se ela voltou, ou caiu de novo (outro numero), nao faz nada."""
        if self._quedas.get(conta_id) != numero or \
                conta_id not in self._caiu or \
                self.estados.get(conta_id) in (ev.CONECTADA,
                                               ev.PRECISA_LOGIN):
            return
        self._queda_avisada.add(conta_id)
        bipe("desconectada")

    def _grupos_das_contas(self):
        """[(conta_id, id, nome)] dos grupos de que as contas conectadas
        participam, tenham ou nao conversa guardada (um grupo sem mensagem
        recebida ainda nao esta na lista). Guarda o resultado por 2 minutos,
        porque pergunta ao servico."""
        achados = []
        cache = self.__dict__.setdefault("_cache_grupos", {})
        for d in self.cfg.contas():
            cid = d["id"]
            prov = self.contas.provedor(cid) if self.contas else None
            if prov is None or self.estados.get(cid) != ev.CONECTADA:
                continue
            quando, lista = cache.get(cid, (0, None))
            if lista is None or time.time() - quando > 120:
                try:
                    lista = list(prov.grupos_da_conta())
                except Exception:
                    log.exception("lista de grupos da conta")
                    lista = []
                cache[cid] = (time.time(), lista)
            achados.extend((cid, gid, nome) for gid, nome in lista)
        return achados

    def _trazer_contatos_da_conta(self, conta_id):
        """Com a opcao ligada, copia para a agenda os contatos da conta que
        acabou de conectar. A agenda do WhatsApp chega logo depois de
        conectar, por isso espera um pouco; a leitura e feita fora da tela e
        a gravacao volta para ela."""
        if not self.cfg.get("trazer_contatos_ao_abrir") or not self.contas:
            return

        def ler():
            prov = self.contas.provedores.get(conta_id)
            achados = trazer_contatos.ler(prov)
            if achados:
                wx.CallAfter(gravar, achados)

        @seguro
        def gravar(achados):
            if trazer_contatos.salvar(self.banco, conta_id, achados):
                self._renomear_pelos_contatos()

        wx.CallLater(8000, lambda: threading.Thread(
            target=ler, name="trazer-contatos", daemon=True).start())

    @seguro
    def _oferecer_parear_de_novo(self, conta_id):
        r = wx.MessageBox(
            "O WhatsApp desconectou a conta %s: ela foi removida dos "
            "aparelhos conectados do celular, ou ficou muito tempo sem uso. "
            "Quer conectar de novo agora? As conversas guardadas continuam."
            % self.contas.nome(conta_id), NOME,
            wx.YES_NO | wx.ICON_QUESTION, self)
        if r == wx.YES:
            self._parear_whatsapp_de_novo(conta_id)

    def _ev_conta_pronta(self, e):
        self.SetStatusText("Conta pronta: %s" % e.nome)
        self.pareamento_recusado.discard(e.conta_id)
        dlg = self.pareamentos.pop(e.conta_id, None)
        if dlg:
            dlg.concluir()
            bipe("conectado")
            servico = next((d.get("servico", "whatsapp") for d in
                            self.cfg.contas() if d["id"] == e.conta_id),
                           "whatsapp")
            nome_servico = m.SERVICOS.get(servico, servico)
            self.fala.falar("%s conectado. As conversas chegam em alguns "
                            "segundos." % nome_servico, interromper=True)
            self.lista_conv.SetFocus()

    # Intervalo minimo entre duas vezes de refazer a lista de conversas.
    # Cada vez custa proporcional ao numero de conversas (consultas ao banco,
    # ordenar, montar os rotulos, e o leitor de tela recebe cada item
    # trocado); a fila do WhatsApp ao abrir traz centenas de mensagens e
    # recibos de uma vez, e refazer a cada um deixava a janela sem responder.
    INTERVALO_DA_LISTA = 0.5

    def _em_rajada(self):
        """True se a lista foi refeita ha menos de INTERVALO_DA_LISTA."""
        return time.monotonic() - self._lista_refeita_em < \
            self.INTERVALO_DA_LISTA

    def _agendar_lista(self):
        if not self._lista_agendada:
            self._lista_agendada = True
            wx.CallLater(int(self.INTERVALO_DA_LISTA * 1000),
                         self._lista_agendada_chegou)

    @seguro
    def _lista_agendada_chegou(self):
        self._lista_agendada = False
        pendentes, self._conversas_pendentes = self._conversas_pendentes, {}
        # conversas que chegaram por mensagem depois do aviso adiado: o aviso
        # e mais velho que elas e nao pode tira-las da lista
        manter, self._novas_na_espera = self._novas_na_espera, set()
        for e in pendentes.values():
            self._aplicar_conversas(e, manter)
        if pendentes:
            self._lista_refeita_em = time.monotonic()
        else:
            self._refazer_lista()

    def _refazer_lista(self):
        self._ordenar()
        self._preencher_conversas()
        self._lista_refeita_em = time.monotonic()
        # a árvore do Discord acompanha em tempo real: os rótulos de não
        # lidas/menções são atualizados no lugar (sem refazer a árvore)
        try:
            self._atualizar_rotulos_arvore_discord()
        except Exception:
            pass

    def _refazer_lista_logo(self):
        """Refaz a lista agora ou, numa rajada, uma vez so daqui a pouco."""
        if self._lista_agendada or self._em_rajada():
            self._agendar_lista()
        else:
            self._refazer_lista()

    def _ev_conversas(self, e):
        # cada aviso traz a lista inteira da conta: numa rajada, so o ultimo
        # de cada conta importa
        if self._lista_agendada or self._em_rajada():
            self._conversas_pendentes[e.conta_id] = e
            self._agendar_lista()
            return
        self._aplicar_conversas(e)
        self._lista_refeita_em = time.monotonic()

    def _aplicar_conversas(self, e, manter=()):
        self._juntar_conversas(e.conta_id, e.conversas, manter)
        self._preencher_conversas()
        self._ajustar_vista_discord()
        self._ajustar_vista_teams()
        self._ajustar_vista_meet()
        self._conferir_previas_velhas(e)
        conv = self.indice.get(self.atual) if self.atual else None
        if conv is not None and e.conta_id == conv.conta_id and \
                self.rot_msgs.GetLabel() != "Mensagens de " + conv.nome:
            # a conversa aberta mudou de nome (ex.: grupo renomeado)
            self.rot_msgs.SetLabel("Mensagens de " + conv.nome)
            self._atualizar_titulo()
        if conv is not None and e.conta_id == conv.conta_id and                 self._escrita_liberada != (not conv.somente_leitura):
            # o servico mudou quem pode escrever na conversa aberta
            self._escrita_liberada = not conv.somente_leitura
            foco_na_caixa = self.FindFocus() is self.caixa
            self._mostrar_conversa(True, self._escrita_liberada)
            if foco_na_caixa and not self._escrita_liberada:
                self.lista_msgs.SetFocus()
            self.fala.falar("Agora você pode escrever nesta conversa."
                            if self._escrita_liberada else
                            TEXTO_SOMENTE_LEITURA, interromper=True)

    def _conferir_previas_velhas(self, e):
        """Telegram: a conversa chegou com data mais nova que o trecho
        guardado (mensagens de quando o Aurora Social estava fechado, que o
        provedor acabou de gravar): le o trecho de novo do banco. No maximo
        uma vez a cada 30 s, para nao pesar quando a ultima mensagem nao tem
        trecho (aviso de servico)."""
        if not self._previas_lidas:
            return
        velha = any(
            c.servico == "telegram" and c.chave in self.previas
            and c.data > self.previas[c.chave][0] + 1 for c in e.conversas)
        agora = time.monotonic()
        if velha and agora - getattr(self, "_previas_conferidas_em", 0) > 30:
            self._previas_conferidas_em = agora
            log.info("trecho mais velho que a conversa no Telegram: "
                     "lendo de novo")
            self._carregar_previas(refazer=True)

    def _juntar_conversas(self, conta_id, conversas, manter=()):
        aberta = self.atual
        # listas de transmissao nao aceitam envio: nao entram na lista
        conversas = [c for c in conversas
                     if not c.id.endswith("@broadcast")
                     and not self.banco.conversa_apagada(c)]
        antigas_locais = []
        for c in conversas:
            if c.tipo == "privada":
                c.nome = self.banco.nome_de_contato(
                    c.conta_id, c.id) or c.nome
            if c.chave == aberta:
                c.nao_lidas = 0   # a pessoa esta lendo esta conversa
            if list(c.chave) in (self.cfg.get("trancadas_locais") or []):
                c.trancada = False    # tranca feita aqui, de versao anterior
                antigas_locais.append(c)
            self.indice[c.chave] = c
        if antigas_locais:     # a tranca so vale pelo celular: limpa as de antes
            self.banco.salvar_conversas(antigas_locais)
            self.cfg.set("trancadas_locais", [])
        novas = {c.chave for c in conversas}
        for chave in [k for k in self.indice
                      if k[0] == conta_id and k not in novas and k != aberta
                      and k not in manter]:
            del self.indice[chave]
        self._ordenar()

    def _topicos_de(self, conv):
        """Conversas dos topicos de um grupo com topicos (Telegram), as
        fixadas e mais recentes primeiro; vazio nas outras conversas."""
        if conv.chave in self._membros:
            return self._membros[conv.chave]
        prefixo = conv.id + "#"
        return sorted((c for c in self.indice.values()
                       if c.conta_id == conv.conta_id
                       and c.id.startswith(prefixo)
                       and not c.id[len(prefixo):].startswith("c")),
                      key=lambda c: (not c.fixada, -c.data))

    def _escolher_topico(self, conv):
        """Grupo com topicos: pergunta qual abrir e devolve a conversa dele
        (None se a pessoa desistir). As demais voltam como estao."""
        topicos = self._topicos_de(conv)
        if not topicos:
            return conv
        da_comunidade = conv.chave in self._membros
        rotulos = [("Avisos" if da_comunidade and t.nome.startswith(
            "Avisos - ") else t.nome.split(" › ", 1)[-1]) + (
            ", %d não lidas" % t.nao_lidas if t.nao_lidas > 1 else
            ", 1 não lida" if t.nao_lidas == 1 else "") for t in topicos]
        dlg = wx.SingleChoiceDialog(
            self, "Escolha o grupo de %s." % conv.nome if da_comunidade
            else "Escolha o tópico de %s." % conv.nome,
            "Grupos da comunidade" if da_comunidade else "Tópicos", rotulos)
        try:
            if dlg.ShowModal() != wx.ID_OK:
                return None
            return topicos[dlg.GetSelection()]
        finally:
            dlg.Destroy()

    def _ordenar(self):
        self._atualizar_caixa_conta()
        self._atualizar_caixa_pasta()
        # o grupo com topicos mostra os nao lidas de todos. Uma passada so:
        # procurar os topicos de cada conversa entre todas (_topicos_de) era
        # quadratico e, chamado a cada mensagem, travava a janela com
        # milhares de conversas num computador lento
        topicos = {}
        for c in self.indice.values():
            if "#" in c.id:
                pai = (c.conta_id, c.id.split("#", 1)[0])
                topicos[pai] = topicos.get(pai, 0) + c.nao_lidas
        if topicos:
            for c in self.indice.values():
                soma = topicos.get((c.conta_id, c.id))
                if soma is not None and "#" not in c.id:
                    c.nao_lidas = soma
        favoritas = self.banco.conversas_com_favoritas() \
            if self._precisa_das_favoritas() and self.banco else ()
        posicoes = self._posicoes_das_fixadas() \
            if self.cfg.get("manter_posicao_fixadas") else None
        self._online_set = frozenset(self.online.online())
        self._agrupar_comunidades()
        self._juntar_contas()
        if self._online_atual():
            # contatos online: em ordem alfabetica, e tambem as pessoas dos
            # grupos que ainda nao tem conversa
            candidatas = list(self.indice.values()) + [
                c for k, c in self._online_extras.items()
                if k not in self.indice]
            self.conversas = sorted(
                (c for c in candidatas
                 if "#" not in c.id and (
                     c.chave == self.atual
                     or self._passa_nos_filtros(c, favoritas))),
                key=lambda c: m._sem_acento(c.nome))
            self._atualizar_titulo()
            return
        self.conversas = sorted(
            (self._item_junto.get(c.chave, c)
             for c in (*self.indice.values(), *self._comunidades.values())
             if "#" not in c.id and c.chave not in self._ocultas and (
                 c.chave == self.atual
                 or self._passa_nos_filtros(
                     self._item_junto.get(c.chave, c), favoritas))),
            key=lambda c: (not c.fixada, posicoes.get(_chave_em_texto(c), 0)
                           if posicoes is not None and c.fixada else -c.data))
        self._atualizar_titulo()

    def _juntar_contas(self):
        """Opcao "Juntar numa so conversa as mensagens da mesma pessoa em
        contas diferentes": a conversa da conta de menor id fica na lista e
        as das outras contas saem dela (entram em `_ocultas`). Com busca, nas
        arquivadas e nas trancadas, ficam soltas. So na memoria."""
        self._irmas, self._irma_de = {}, {}
        self._item_junto, self._previa_de = {}, {}
        if not self.cfg.get("juntar_contas_do_mesmo_contato") or \
                self.busca or self._online_atual() or self.contas is None:
            return
        grupos = contas_juntas.agrupar(self.indice.values(),
                                       self.contas.servico)
        for chave, irmas in grupos.items():
            principal = self.indice[chave]
            self._irmas[chave] = irmas
            self._item_junto[chave] = contas_juntas.item_da_lista(
                principal, irmas)
            recente = max([principal, *irmas], key=lambda c: c.data)
            self._previa_de[chave] = recente.chave
            for c in irmas:
                self._irma_de[c.chave] = chave
                self._ocultas.add(c.chave)

    def _canon(self, chave):
        """A chave da conversa que guarda as mensagens de `chave` na tela: a
        principal, se a conversa foi juntada com outras; senao, ela mesma."""
        return self._irma_de.get(chave, chave)

    def _eh_a_aberta(self, chave):
        """A conversa `chave` e a aberta (ou esta juntada com a aberta)?"""
        return self.atual is not None and self._canon(chave) == self.atual

    def _chaves_juntas(self, chave):
        """As chaves de todas as conversas que a tela mostra juntas com
        `chave` (so ela mesma quando nao ha junta)."""
        principal = self._canon(chave)
        return [principal] + [c.chave for c in self._irmas.get(principal, [])]

    def _agrupar_comunidades(self):
        """Opcao "Agrupar os grupos de uma comunidade": os grupos da mesma
        comunidade do WhatsApp (ao menos dois) saem da lista e entram num item
        so, com a soma das nao lidas. O item existe so aqui, na memoria.
        Com busca, nas arquivadas e nas trancadas, ficam soltos."""
        self._comunidades, self._membros, self._ocultas = {}, {}, set()
        if not self.cfg.get("agrupar_comunidades") or self.busca or \
                self._online_atual():
            return
        grupos = {}
        for c in self.indice.values():
            if c.comunidade_pai and not c.arquivada and not c.trancada \
                    and "#" not in c.id:
                grupos.setdefault((c.conta_id, c.comunidade_pai),
                                  []).append(c)
        for chave, filhos in grupos.items():
            if len(filhos) < 2 or chave in self.indice:
                continue
            filhos.sort(key=lambda c: (not c.nome.startswith("Avisos - "),
                                       not c.fixada, -c.data))
            recente = max(filhos, key=lambda c: c.data)
            nome = next((c.comunidade_nome for c in filhos
                         if c.comunidade_nome), "") or "Comunidade"
            item = m.Conversa(
                chave[0], chave[1], nome, filhos[0].servico, "grupo",
                nao_lidas=sum(c.nao_lidas for c in filhos),
                data=recente.data, comunidade=True,
                citacoes=sum(min(c.citacoes, c.nao_lidas) for c in filhos),
                silenciada_ate=-1 if all(c.silenciada() for c in filhos)
                else 0)
            self._comunidades[chave] = item
            self._membros[chave] = filhos
            self._ocultas.update(c.chave for c in filhos)
            if recente.chave in self.previas:
                self.previas[item.chave] = self.previas[recente.chave]

    def _posicoes_das_fixadas(self):
        """{"conta|conversa": posicao} das conversas fixadas, na ordem
        guardada (opcao "Manter a posicao das conversas fixadas"). A ordem de
        partida e a que a lista tem; a fixada nova entra no primeiro lugar; a
        desafixada sai. Quem ainda nao foi carregado (outra conta abrindo)
        mantem o lugar."""
        guardada = [x for x in (self.cfg.get("ordem_das_fixadas") or [])
                    if isinstance(x, str)]
        todas = {_chave_em_texto(c): c for c in self.indice.values()
                 if "#" not in c.id}
        fixadas = {k: c for k, c in todas.items() if c.fixada}
        ordem = [k for k in guardada if k in fixadas or k not in todas]
        novas = sorted((k for k in fixadas if k not in ordem),
                       key=lambda k: -fixadas[k].data)
        ordem = (novas + ordem)[:500]
        if ordem != guardada:
            self.cfg.set("ordem_das_fixadas", ordem)
        return {k: i for i, k in enumerate(ordem)}

    # ------------------------------------------- lista de conversas
    def _lista_em_uso(self):
        return lista_conv_nucleo.normalizar(self.cfg.get("lista_conversas"))

    def _rotulo_da_conversa(self, c, em_uso=None):
        """A linha da conversa, com as informacoes e a ordem escolhidas.
        em_uso: a lista ja normalizada (quem monta milhares de linhas passa
        uma vez so, em vez de normalizar a cada conversa)."""
        if em_uso is None:
            em_uso = self._lista_em_uso()
        if self._online_atual():
            return "%s, %s" % (c.nome, "online" if self.online.estado(
                c.chave) == "online" else "offline")
        _, trecho, autor, estado = self.previas.get(
            self._previa_de.get(c.chave, c.chave), (0, "", "", ""))
        voz = ""
        if c.chave in self.vozes and \
                self.cfg.get("chat_de_voz_avisar_inicio"):
            voz = cv.marca_na_lista(self.vozes[c.chave])
        return lista_conv_nucleo.rotulo(
            c, em_uso, trecho,
            self.reacoes_novas.get(c.chave, 0),
            self.quem_reagiu.get(c.chave, ()), autor, estado, voz)

    def _atualizar_previa_se_for_a_ultima(self, chave, msg):
        """A mensagem mudou (editada, apagada...): se era a ultima da
        conversa, o trecho acompanha."""
        antes = self.previas.get(chave)
        if antes is None or msg.data != antes[0]:
            return False
        return self._atualizar_previa(chave, msg)

    def _atualizar_previa(self, chave, msg):
        """Guarda o trecho da mensagem se ela e a mais nova da conversa.
        Devolve True se o trecho mudou."""
        if msg is None:
            return False
        antes = self.previas.get(chave)
        if antes is not None and msg.data < antes[0]:
            log.info("previa mantida: mensagem %s (data %s) mais velha que a "
                     "atual (data %s)", msg.id, msg.data, antes[0])
            return False
        if antes is not None and msg.data == antes[0] and \
                _id_mais_antigo(msg.id, self._previa_ids.get(chave)):
            log.info("previa mantida: mensagem %s empata a data %s com a "
                     "atual %s e e mais antiga", msg.id, msg.data,
                     self._previa_ids.get(chave))
            # a data vem em segundos inteiros: um robo que responde na hora
            # empata com a mensagem enviada daqui, e a que chegou depois
            # (mas e mais antiga) nao pode tomar o lugar da mais nova
            return False
        self._previa_ids[chave] = msg.id
        conv = self.indice.get(chave)
        grupo = conv is not None and conv.tipo == "grupo"
        quem = self._quem_enviou(msg) if grupo else ""
        trecho = lista_conv_nucleo.previa_da_mensagem(msg, grupo)
        autor = lista_conv_nucleo.autor_da_mensagem(msg, grupo, quem)
        estado = lista_conv_nucleo.estado_da_mensagem(msg)
        if antes is not None and antes[1:] == (trecho, autor, estado):
            return False
        self.previas[chave] = (msg.data, trecho, autor, estado)
        return True

    def _refazer_previa(self, chave):
        """Recalcula o trecho da conversa pelo que esta guardado: a ultima
        mensagem que sobrou e visivel (sem ela, a conversa fica sem trecho).
        Devolve True se o trecho mudou."""
        if not self._previas_lidas:
            return False       # ainda nao leu as do banco: a leitura pega
        antes = self.previas.pop(chave, None)
        self._previa_ids.pop(chave, None)
        for x in reversed(self.banco.mensagens(chave[0], chave[1], 50)):
            if not self._escondida(x):
                self._atualizar_previa(chave, x)
                break
        return antes != self.previas.get(chave)

    def _carregar_previas(self, refazer=False):
        """Le do banco, em segundo plano, a ultima mensagem de cada conversa
        (so quando a lista mostra o trecho)."""
        if (self._previas_lidas and not refazer) or not {
                "previa", "autor", "estado"} & set(
                lista_conv_nucleo.ativos(self._lista_em_uso())):
            return
        self._previas_lidas = True
        inicio = time.time()

        def trabalho():
            try:
                ultimas = self.banco.ultimas_mensagens()
            except Exception:
                log.exception("ler a última mensagem de cada conversa")
                ultimas = {}
            wx.CallAfter(self._previas_prontas, ultimas,
                         inicio if refazer else None)
        threading.Thread(target=trabalho, daemon=True,
                         name="previas-conversas").start()

    @seguro
    def _previas_prontas(self, ultimas, completo_ate=None):
        """completo_ate: leitura que confere tudo (F5, depois da sincronia):
        o trecho guardado de antes dela que o banco nao confirma sai, para
        nao ficar mensagem que ja nao existe."""
        if completo_ate is not None:
            for chave, (data, *_) in list(self.previas.items()):
                if data <= completo_ate and (
                        chave not in ultimas
                        or ultimas[chave].data != data):
                    del self.previas[chave]
        for chave, msg in ultimas.items():
            if self._escondida(msg):
                self._silenciados_mudaram(chave)
            else:
                self._atualizar_previa(chave, msg)
        self._preencher_conversas()

    def _sincronizar_menu_da_lista(self):
        """Marca no menu Exibir o que a lista de conversas mostra."""
        ocultos = self._lista_em_uso()["ocultos"]
        for chave in lista_conv_nucleo.CHAVES:
            it = self.itens.get("lista_" + chave)
            if it is not None:
                it.Check(chave not in ocultos)

    @seguro
    def _alternar_item_da_lista(self, chave):
        novo, ativado = lista_conv_nucleo.alternar(
            self.cfg.get("lista_conversas"), chave)
        if ativado is None:
            self._sincronizar_menu_da_lista()     # o item volta marcado
            self.fala.falar(lista_conv_nucleo.MENSAGEM_DO_MINIMO,
                            interromper=True)
            return
        self._aplicar_opcao("lista_conversas", novo)
        self.fala.falar("%s: %s." % (
            lista_conv_nucleo.ROTULOS[chave],
            "ativado" if ativado else "desativado"), interromper=True)

    @seguro
    def _ordem_da_lista(self):
        from aurora_social.interface.lista_conversas import DialogoListaConversas
        dlg = DialogoListaConversas(
            self, self._lista_em_uso,
            lambda v: self._aplicar_opcao("lista_conversas", v), self.fala)
        try:
            dlg.ShowModal()
        finally:
            dlg.Destroy()

    # -------------------------------------------- lista de mensagens
    def _lista_msgs_em_uso(self):
        return lista_msg_nucleo.normalizar(self.cfg.get("lista_mensagens"))

    def _migrar_estilo_antigo(self, cfg):
        """Quem escolhera um estilo em "Como cada mensagem e lida" (a opcao
        foi trocada pela lista de mensagens) fica com a linha que tinha."""
        if "lista_mensagens" in getattr(cfg, "dados", {}):
            return
        estilo = cfg.get("estilo")
        if estilo in (2, 3):
            cfg.set("lista_mensagens", lista_msg_nucleo.do_estilo(estilo))

    def _sincronizar_menu_da_lista_msgs(self):
        """Marca no menu Exibir o que a lista de mensagens mostra."""
        it = self.itens.get("listam_so_quando_muda")
        if it is not None:
            it.Check(lista_msg_nucleo.so_quando_muda(
                self.cfg.get("lista_mensagens")))
        ocultos = self._lista_msgs_em_uso()["ocultos"]
        for chave in lista_msg_nucleo.CHAVES:
            it = self.itens.get("listam_" + chave)
            if it is not None:
                it.Check(chave not in ocultos)

    @seguro
    def _alternar_item_da_lista_msgs(self, chave):
        novo, ativado = lista_msg_nucleo.alternar(
            self.cfg.get("lista_mensagens"), chave)
        if ativado is None:
            self._sincronizar_menu_da_lista_msgs()   # o item volta marcado
            self.fala.falar(lista_msg_nucleo.MENSAGEM_DO_MINIMO,
                            interromper=True)
            return
        self._aplicar_opcao("lista_mensagens", novo)
        self.fala.falar("%s: %s." % (
            lista_msg_nucleo.ROTULOS[chave],
            "ativado" if ativado else "desativado"), interromper=True)

    @seguro
    def _alternar_so_quando_muda(self):
        ligado = not lista_msg_nucleo.so_quando_muda(
            self.cfg.get("lista_mensagens"))
        self._aplicar_opcao("lista_mensagens",
                            lista_msg_nucleo.definir_so_quando_muda(
                                self.cfg.get("lista_mensagens"), ligado))
        self.fala.falar("Nome de quem enviou só quando muda: %s." % (
            "ativado" if ligado else "desativado"), interromper=True)

    @seguro
    def _ordem_da_lista_msgs(self):
        from aurora_social.interface.lista_conversas import DialogoListaConversas
        dlg = DialogoListaConversas(
            self, self._lista_msgs_em_uso,
            lambda v: self._aplicar_opcao("lista_mensagens", v), self.fala,
            nucleo=lista_msg_nucleo, titulo="Lista de mensagens",
            explicacao="O que cada mensagem mostra na lista de uma conversa "
                       "e em que ordem. Pelo menos um item fica ativado.")
        try:
            dlg.ShowModal()
        finally:
            dlg.Destroy()

    def _preencher_conversas(self):
        """Refaz a lista mantendo a conversa selecionada (por chave)."""
        if not self.conversas:
            if self.indice and self._chaves_conv != []:
                # ha conversas, mas nenhuma passa no filtro
                self._chaves_conv, self._rotulos_conv = [], []
                self.lista_conv.Set([TEXTO_FILTRO_VAZIO])
            return
        i = self.lista_conv.GetSelection()
        antes = None
        if 0 <= i < len(self._chaves_conv):
            antes = self._chaves_conv[i]
        chaves = [c.chave for c in self.conversas]
        em_uso = self._lista_em_uso()
        rotulos = [self._com_marca(self._rotulo_da_conversa(c, em_uso),
                                   c.chave in self.marc_conv)
                   for c in self.conversas]
        if chaves == self._chaves_conv and \
                rotulos == self._rotulos_conv:
            return      # nada mudou: mexer na lista faz o NVDA repetir o foco
        # Atualiza a lista no lugar, sem limpar e refazer tudo: o NVDA repete
        # o nome da conversa em foco sempre que a lista e recriada ou a
        # selecao e reposta.
        lista = self.lista_conv
        if lista.GetCount() != len(self._rotulos_conv):
            lista.Set(rotulos)          # lista com texto de aviso
            self._chaves_conv, self._rotulos_conv = chaves, rotulos
            lista.SetSelection(chaves.index(antes)
                               if antes in chaves else 0)
            return
        lista.Atualizar(rotulos)
        self._chaves_conv, self._rotulos_conv = chaves, rotulos
        alvo = (chaves.index(antes) if antes in chaves
                else min(max(i, 0), len(chaves) - 1))
        if lista.GetSelection() != alvo:
            lista.SetSelection(alvo)

    def _ev_mensagens(self, e):
        chave = (e.conta_id, e.conversa_id)
        lista = self._mesclar(chave, e.mensagens)
        if chave != self.atual:
            return
        primeira = self.esperando_servidor
        if self.esperando_servidor:
            self.esperando_servidor = False
            if self.marcador_n > 0:
                recebidas = [x for x in lista if not x.minha]
                n = min(self.marcador_n, len(recebidas))
                self.marcador_id = recebidas[-n].id if n else None
        inicial = primeira or self.carga_inicial or self.mapa == [None]
        self.carga_inicial = False
        destino = None
        if self.selecao_automatica and inicial:
            # so na primeira carga da conversa recem-aberta
            destino = self._destino_inicial()
        self._preencher_mensagens(destino)
        if primeira and self.alvo_inicial and \
                self.alvo_inicial not in self.mapa:
            self.fala.falar("Não achei o ponto em que você parou; abri no "
                            "%s." % ("marcador de não lidas"
                                     if self.marcador_id else "fim"))
        if primeira and not getattr(self, "_aberta_da_arvore", False):
            self._dar_foco_as_mensagens()

    @staticmethod
    def _filtro_tipo_salvo(cfg):
        valor = cfg.get("filtro_conversas")
        if valor == "trancadas" and cfg.get("trancadas_exigir_codigo"):
            return "todas"        # so com o codigo, a cada abertura
        if valor == "online":
            return "todas"        # depende de uma verificacao feita na hora
        return valor if valor in dict(m.FILTROS_TIPO) else "todas"

    def _trancadas_visiveis(self):
        return self.trancadas_liberadas or \
            not self.cfg.get("trancadas_exigir_codigo")

    def _trancadas_no_online(self):
        """As pessoas das conversas trancadas entram em Contatos online:
        com as trancadas a vista ou com a opcao que as inclui."""
        return self._trancadas_visiveis() or \
            bool(self.cfg.get("online_trancadas"))

    def _pedir_codigo_trancadas(self):
        dlg = wx.PasswordEntryDialog(
            self, "Esta conversa é trancada. Digite o código secreto das "
            "conversas trancadas:", "Conversa trancada")
        try:
            if dlg.ShowModal() != wx.ID_OK:
                return None
            return dlg.GetValue().strip()
        finally:
            dlg.Destroy()

    def _liberar_para_conversa(self, conv):
        """Conversa trancada, ainda escondida (so apareceu em Contatos
        online): pede o codigo. Certo, as trancadas ficam liberadas como se
        o codigo tivesse sido digitado na busca, sem trocar de tipo.
        Devolve se pode seguir."""
        if conv is None or not conv.trancada \
                or not self.cfg.get("trancadas_exigir_codigo") \
                or self.trancadas_liberadas:
            return True
        dados = self.cfg.get("codigo_trancadas")
        if not dados:
            self.fala.falar("Esta conversa é trancada e não há código "
                            "secreto definido. Defina um em Configurações, "
                            "Privacidade.", interromper=True)
            return False
        texto = self._pedir_codigo_trancadas()
        if texto is None:
            return False
        if not (codigo_secreto.pode_ser_codigo(texto)
                and codigo_secreto.confere(texto, dados)):
            self.fala.falar("Código incorreto.", interromper=True)
            return False
        self.trancadas_liberadas = True
        self._atividade = time.monotonic()
        self._iniciar_vigia_trancadas()
        self._montar_tipos()
        self.cx_tipo.SetSelection(self._indice_tipo())
        return True

    def _indice_tipo(self):
        return [v for v, _ in self._tipos_atuais].index(self.filtro_tipo)

    def _montar_tipos(self):
        """Refaz a caixa de tipos: Trancadas so entra no fim quando
        liberada (codigo digitado) ou quando a opcao permite."""
        tipos = m.tipos_visiveis(self._trancadas_visiveis(),
                                 bool(self.cfg.get("online_lista")))
        if tipos == self._tipos_atuais:
            return
        self._tipos_atuais = tipos
        if self.filtro_tipo not in dict(tipos):
            self.filtro_tipo = "todas"
        self.cx_tipo.Set([r for _, r in tipos])
        self.cx_tipo.SetSelection(self._indice_tipo())

    # ===================================================== modo de selecao
    @staticmethod
    def _com_marca(texto, marcada):
        return ("Marcada: " + texto) if marcada else texto

    def _marcadas_conv(self):
        """Conversas marcadas que aparecem na lista, na ordem dela."""
        return [self.indice[k] for k in self._chaves_conv
                if k in self.marc_conv and k in self.indice]

    def _marcadas_msg(self):
        return [x for x in self._mensagens_atuais()
                if x.id in self.marc_msg and not x.id.startswith("local-")]

    def _alternar_marca(self, lista):
        """Control Espaco liga o modo de selecao e marca o item em foco;
        no modo, Espaco marca ou desmarca o item em foco."""
        if lista is self.lista_conv:
            conv = self._conversa_selecionada()
            if conv is None:
                return
            novo = not self.modo_conv
            self.modo_conv = True
            marcas, chave = self.marc_conv, conv.chave
        else:
            x = self._mensagem_selecionada()
            if x is None or x.id.startswith("local-"):
                if x is not None:
                    self.fala.falar("Esta mensagem ainda está sendo enviada.")
                return
            novo = not self.modo_msg
            self.modo_msg = True
            marcas, chave = self.marc_msg, x.id
        marcada = chave not in marcas
        marcas.add(chave) if marcada else marcas.discard(chave)
        if lista is self.lista_conv:
            self._preencher_conversas()
        else:
            self._preencher_mensagens()
        n = len(marcas)
        texto = ("Marcada" if marcada else "Desmarcada") + ", " + (
            "nenhuma marcada" if n == 0 else
            "1 marcada" if n == 1 else "%d marcadas" % n) + "."
        if novo:
            texto = ("Modo de seleção. " + texto + " Espaço marca ou "
                     "desmarca, a tecla Menu mostra as ações e Esc sai.")
        self.fala.falar(texto, interromper=True)

    def _marcaveis(self, lista):
        """O que a lista mostra e pode ser marcado."""
        if lista is self.lista_conv:
            return [k for k in self._chaves_conv if k in self.indice]
        return [i for i in self.mapa if isinstance(i, str) and i != MARCADOR
                and not i.startswith("local-")]

    def _marcar_todas(self, lista):
        """Marca tudo o que a lista mostra; com tudo marcado, desmarca."""
        conversas = lista is self.lista_conv
        marcas = self.marc_conv if conversas else self.marc_msg
        todas = set(self._marcaveis(lista))
        if todas and todas <= marcas:
            marcas.clear()
            texto = "Nenhuma marcada."
        else:
            marcas |= todas
            n = len(marcas)
            texto = "1 marcada." if n == 1 else "%d marcadas." % n
            if not conversas:
                texto += (" Só entram as mensagens que estão na lista; para "
                          "incluir as anteriores, traga-as com Home.")
        if conversas:
            self._preencher_conversas()
        else:
            self._preencher_mensagens()
        self.fala.falar(texto, interromper=True)

    def _sair_selecao(self, lista, falar=True):
        """Esc no modo de selecao: desfaz as marcas e sai do modo."""
        if lista is self.lista_conv:
            self.modo_conv, self.marc_conv = False, set()
            self._preencher_conversas()
        else:
            self.modo_msg, self.marc_msg = False, set()
            self._preencher_mensagens()
        if falar:
            self.fala.falar("Seleção desfeita.", interromper=True)

    def _menu_em_massa(self, lista, pos, opcoes):
        menu = wx.Menu()
        for rotulo, tratador in opcoes:
            it = menu.Append(wx.ID_ANY, rotulo)
            self.Bind(wx.EVT_MENU, seguro(lambda e, t=tratador: t()), it)
        if pos == wx.DefaultPosition:
            lista.PopupMenu(menu, wx.Point(20, 20))
        else:
            lista.PopupMenu(menu, lista.ScreenToClient(pos))
        menu.Destroy()

    @staticmethod
    def _plural(n, um, varios):
        return "%d %s" % (n, um if n == 1 else varios)

    def _opcao_marcar_todas(self, lista, marcas):
        tudo = set(self._marcaveis(lista)) <= marcas
        return ("Desmarcar todas\tCtrl+A" if tudo
                else "Marcar todas\tCtrl+A",
                lambda: self._marcar_todas(lista))

    def _opcoes_em_massa_conv(self):
        convs = self._marcadas_conv()
        n = self._plural(len(convs), "conversa", "conversas")
        return [
            self._opcao_marcar_todas(self.lista_conv, self.marc_conv),
            ("Marcar %s como %s" % (n, "lida" if len(convs) == 1 else "lidas"),
             lambda: self._massa_conversas("lidas")),
            ("%s %s" % ("Desarquivar" if all(c.arquivada for c in convs)
                        else "Arquivar", n),
             lambda: self._massa_conversas("arquivar")),
            ("%s %s" % ("Desafixar" if all(c.fixada for c in convs)
                        else "Fixar", n),
             lambda: self._massa_conversas("fixar")),
            ("%s %s" % ("Reativar o som de" if all(
                c.silenciada() for c in convs) else "Silenciar", n),
             lambda: self._massa_conversas("silenciar")),
            ("Limpar %s (aqui e no celular)" % n,
             lambda: self._massa_conversas("limpar")),
            ("Apagar %s..." % n, lambda: self._massa_conversas("apagar")),
            ("Desfazer a seleção",
             lambda: self._sair_selecao(self.lista_conv))]

    def _opcoes_em_massa_msg(self):
        msgs = self._marcadas_msg()
        n = self._plural(len(msgs), "mensagem", "mensagens")
        fav = all(m.extras_de(x)["favorita"] for x in msgs)
        return [
            self._opcao_marcar_todas(self.lista_msgs, self.marc_msg),
            ("%s %s" % ("Desfavoritar" if fav else "Favoritar", n),
             lambda: self._massa_mensagens("favoritar")),
            ("Copiar o texto de %s" % n,
             lambda: self._massa_mensagens("copiar")),
            ("Encaminhar %s..." % n,
             lambda: self._massa_mensagens("encaminhar")),
            ("Transcrever ou descrever %s" % n,
             lambda: self._transcrever_marcadas(exigir_foco=False)),
            ("Apagar %s..." % n, lambda: self._massa_mensagens("apagar")),
            ("Desfazer a seleção",
             lambda: self._sair_selecao(self.lista_msgs))]

    def _massa_conversas(self, acao):
        """Executa nas conversas marcadas, de uma vez, o que o menu de
        contexto do modo de selecao oferece."""
        convs = self._marcadas_conv()
        if not convs:
            return
        n = len(convs)
        quantas = self._plural(n, "conversa", "conversas")
        if acao == "lidas":
            com_nao_lidas = [c for c in convs if c.nao_lidas]
            for c in com_nao_lidas:
                self._avisar_leitura(c)
            texto = ("%s %s." % (self._plural(
                len(com_nao_lidas), "conversa", "conversas"),
                "marcada como lida" if len(com_nao_lidas) == 1
                else "marcadas como lidas")) if com_nao_lidas else \
                "Nenhuma das conversas tinha mensagens não lidas."
        elif acao == "arquivar":
            arquivar = not all(c.arquivada for c in convs)
            so_aqui = False
            for c in convs:
                prov = self.contas.provedor(c.conta_id)
                try:
                    if not (prov and prov.arquivar_conversa(c.id, arquivar)):
                        so_aqui = True
                except Exception:
                    log.exception("erro ao arquivar na conta")
                    so_aqui = True
                c.arquivada = arquivar
                if arquivar and self.contas.servico(c.conta_id) == "whatsapp":
                    c.fixada = False  # no WhatsApp arquivar desafixa
            texto = "%s %s%s." % (
                quantas, "arquivadas" if arquivar else "desarquivadas",
                ", algumas só no Aurora Social" if so_aqui else "")
        elif acao == "fixar":
            fixar = not all(c.fixada for c in convs)
            if fixar and not self._confirmar_limite_de_fixadas(convs):
                self.fala.falar("Não fixei.", interromper=True)
                return
            for c in convs:
                self._aplicar_fixar(c, fixar)
            texto = "%s %s." % (quantas, "fixadas" if fixar else "desafixadas")
        elif acao == "silenciar":
            silenciar = not all(c.silenciada() for c in convs)
            segundos = 0
            if silenciar:
                dlg = wx.SingleChoiceDialog(
                    self, "Silenciar %s por quanto tempo?" % quantas,
                    "Silenciar", [r for r, _ in self.DURACOES_SILENCIO])
                try:
                    if dlg.ShowModal() != wx.ID_OK:
                        return
                    segundos = self.DURACOES_SILENCIO[dlg.GetSelection()][1]
                finally:
                    dlg.Destroy()
            for c in convs:
                c.silenciada_ate = (time.time() + segundos if segundos
                                    else -1.0) if silenciar else 0.0
                self._avisar_conta(
                    c, lambda p, c=c: p.silenciar_conversa(
                        c.id, silenciar, segundos),
                    "O serviço não aceitou. A mudança ficou só no Aurora Social.")
            texto = "%s %s." % (quantas, "silenciadas" if silenciar
                                else "com o som reativado")
        elif acao == "limpar":
            self._limpar_varias_conversas(convs, quantas)
            self._sair_selecao(self.lista_conv, falar=False)
            return
        else:
            if not self._apagar_varias_conversas(convs, quantas):
                return
            self._sair_selecao(self.lista_conv, falar=False)
            return
        if acao == "arquivar" and self.atual in {
                c.chave for c in convs}:
            self._fechar_conversa()
        self.banco.salvar_conversas(convs)
        self._sair_selecao(self.lista_conv, falar=False)
        self._montar_tipos()
        self._ordenar()
        self._preencher_conversas()
        self.fala.falar(texto, interromper=True)

    def _apagar_varias_conversas(self, convs, quantas):
        """Uma pergunta so para todas; False se a pessoa desistiu."""
        perguntou, escolha = self._escolher_sobre_favoritas(
            [c.chave for c in convs], "apagar")
        if escolha is None:
            return False
        if perguntou and escolha:  # manter as favoritas: limpa em vez de apagar
            self._executar_limpeza_varias(convs, quantas, True)
            return True
        provs = {c.chave: self.contas.provedor(c.conta_id) for c in convs}
        no_celular = any(
            p and getattr(p, "APAGA_NA_CONTA", False) and
            self.estados.get(c.conta_id) == ev.CONECTADA
            for c, p in ((c, provs[c.chave]) for c in convs))
        onde = self._onde_tambem(convs)
        texto = ("Apagar %s? As mensagens e as mídias delas serão apagadas "
                 "deste computador. Elas só voltam se chegar uma mensagem "
                 "nova." % quantas)
        if self._sem_pergunta("confirmar_apagar_conversas"):
            no_celular = False
            para_todos = False
        elif no_celular:
            dlg = wx.MessageDialog(
                self, texto + " Quer apagar também %s?" % onde,
                "Apagar conversas",
                wx.YES_NO | wx.CANCEL | wx.CANCEL_DEFAULT | wx.ICON_QUESTION)
            dlg.SetYesNoCancelLabels("Apagar aqui e %s" % onde,
                                     "Apagar só aqui", "Cancelar")
            try:
                r = dlg.ShowModal()
            finally:
                dlg.Destroy()
            if r == wx.ID_CANCEL:
                return False
            no_celular = r == wx.ID_YES
            if no_celular and not self._lembrar_celular(convs=convs):
                return False
            para_todos = (self._perguntar_para_todos(convs)
                         if no_celular else False)
        else:
            r = wx.MessageBox(texto + " A conta não é afetada.",
                              "Apagar conversas",
                              wx.YES_NO | wx.NO_DEFAULT | wx.ICON_QUESTION,
                              self)
            if r != wx.YES:
                return False
            para_todos = False
        for c in convs:
            prov = provs[c.chave]
            celular = no_celular and prov and getattr(
                prov, "APAGA_NA_CONTA", False) and                 self.estados.get(c.conta_id) == ev.CONECTADA
            ultima = None
            if celular:
                guardadas = self.banco.mensagens(c.conta_id, c.id, 1)
                ultima = guardadas[-1] if guardadas else None
            self._remover_conversa_local(c)
            if celular:
                threading.Thread(
                    target=self._apagar_no_celular,
                    args=(prov, c, ultima, para_todos),
                    daemon=True, name="apagar-no-celular").start()
        self.fala.falar("%s apagadas. Elas só voltam com uma mensagem nova."
                        % quantas.capitalize(), interromper=True)
        return True

    def _massa_mensagens(self, acao):
        msgs = self._marcadas_msg()
        if not msgs:
            return
        quantas = self._plural(len(msgs), "mensagem", "mensagens")
        if acao == "favoritar":
            favorita = not all(m.extras_de(x)["favorita"] for x in msgs)
            for x in msgs:
                m.atualizar_extras(x, favorita=favorita)
                prov = self.contas.provedor(x.conta_id)                     if self.contas else None
                if prov is not None and getattr(prov, "FAVORITA_NA_CONTA",
                                                False):
                    self._avisar_conta(
                        x, lambda p, x=x: p.favoritar_mensagem(x, favorita),
                        "O serviço não aceitou. A marca ficou só no "
                        "Aurora Social.")
            self.banco.salvar_mensagens(msgs)
            texto = "%s %s." % (quantas.capitalize(), (
                "favoritada" if len(msgs) == 1 else "favoritadas")
                if favorita else (
                "desfavoritada" if len(msgs) == 1 else "desfavoritadas"))
        elif acao == "encaminhar":
            self._sair_selecao(self.lista_msgs, falar=False)
            self._encaminhar(msgs)
            return
        elif acao == "copiar":
            partes = []
            for x in msgs:
                quem = m.meu_nome() if x.minha else (
                    x.autor or self._quem_enviou(x) or "Desconhecido")
                partes.append("%s: %s" % (quem, x.texto or m.conteudo(x)))
            self._sair_selecao(self.lista_msgs, falar=False)
            self._copiar_texto("\n".join(partes))
            return
        else:
            if not self._apagar_varias_mensagens(msgs, quantas):
                return
            self._sair_selecao(self.lista_msgs, falar=False)
            return
        self._sair_selecao(self.lista_msgs, falar=False)
        self.fala.falar(texto, interromper=True)

    def _apagar_varias_mensagens(self, msgs, quantas):
        """Uma pergunta so para todas; False se a pessoa desistiu."""
        def na_conta(x):
            prov = self.contas.provedor(x.conta_id) if self.contas else None
            return prov if prov is not None and \
                self.estados.get(x.conta_id) == ev.CONECTADA else None
        minhas_na_conta = any(x.minha and na_conta(x) for x in msgs)
        para_todos = False
        if self._sem_pergunta("confirmar_apagar_mensagens"):
            pass
        elif minhas_na_conta:
            dlg = wx.MessageDialog(
                self, "Apagar %s? Elas somem daqui e do celular. No WhatsApp, "
                "deixe-o aberto no celular para apagar junto." % quantas,
                "Apagar mensagens",
                wx.YES_NO | wx.CANCEL | wx.CANCEL_DEFAULT | wx.ICON_QUESTION)
            dlg.SetYesNoCancelLabels(
                "Apagar as minhas para todos", "Apagar só para mim",
                "Cancelar")
            try:
                r = dlg.ShowModal()
            finally:
                dlg.Destroy()
            if r == wx.ID_CANCEL:
                return False
            para_todos = r == wx.ID_YES
        else:
            r = wx.MessageBox(
                "Apagar %s? Elas somem daqui e, se a conta estiver "
                "conectada, da conta também. No WhatsApp, deixe-o aberto no "
                "celular para apagar junto." % quantas,
                "Apagar mensagens",
                wx.YES_NO | wx.NO_DEFAULT | wx.ICON_QUESTION, self)
            if r != wx.YES:
                return False
        # Daqui: o banco numa transacao e a lista refeita uma vez. Antes era
        # uma de cada vez, e cada uma refazia a lista inteira: 1517 mensagens
        # de um canal deixaram a janela sem responder por minutos.
        chaves = {(x.conta_id, x.conversa_id, x.id) for x in msgs}
        limpeza.apagar_mensagens(self.banco, chaves)
        self._tirar_da_memoria(chaves)
        # Na conta: uma thread so, em lote, nao uma thread por mensagem
        por_conta = {}
        for x in msgs:
            prov = na_conta(x)
            if prov is not None:
                por_conta.setdefault(x.conta_id, (prov, []))[1].append(x)
        if por_conta:
            threading.Thread(target=self._apagar_lote_na_conta,
                             args=(list(por_conta.values()), para_todos),
                             daemon=True, name="apagar-mensagens").start()
        log.info("apagadas aqui: %d mensagens (%d contas avisadas)",
                 len(chaves), len(por_conta))
        self.fala.falar("%s apagadas." % quantas.capitalize(),
                        interromper=True)
        return True

    def _apagar_lote_na_conta(self, lotes, para_todos):
        recusadas = 0
        for prov, mensagens in lotes:
            try:
                _, _, r = prov.apagar_lote(mensagens, para_todos)
            except Exception:
                log.exception("erro ao apagar as mensagens na conta")
                r = len(mensagens)
            recusadas += r
        if recusadas:
            wx.CallAfter(lambda: self.fala.falar(
                "Não consegui apagar %s na conta. Elas foram apagadas só "
                "aqui." % ("1 mensagem" if recusadas == 1 else
                           "%d mensagens" % recusadas), interromper=True))

    def _conversa_em_foco(self):
        conv = self.indice.get(self.atual) if self.atual else None
        if conv is None:
            i = self.lista_conv.GetSelection()
            if 0 <= i < len(self._chaves_conv):
                conv = self.indice.get(self._chaves_conv[i])
        return conv

    def _avisar_leitura(self, conv):
        """Tira as nao lidas da conversa aqui e avisa a conta, que manda a
        confirmacao de leitura como se a pessoa tivesse aberto a conversa."""
        prov = self.contas.provedor(conv.conta_id)
        try:
            if prov is not None:
                prov.marcar_como_lida(conv.id)
        except Exception:
            log.exception("erro ao marcar como lida na conta")
        conv.nao_lidas = 0
        for topico in self._topicos_de(conv):
            # grupo com topicos: a conta le todos; aqui tambem, senao a
            # soma dos topicos devolve as nao lidas ao grupo
            topico.nao_lidas = 0

    def _em_massa_conv(self, acao, conv):
        """Atalho ou menu de uma conversa, com a lista de conversas em foco e
        conversas marcadas no modo de selecao: vale para todas as marcadas."""
        if conv is not None or not self.modo_conv or \
                self.FindFocus() is not self.lista_conv or \
                not self._marcadas_conv():
            return False
        self._massa_conversas(acao)
        return True

    def _em_massa_msg(self, acao, x=None):
        """O mesmo para as mensagens marcadas na lista de mensagens."""
        if x is not None or not self.modo_msg or \
                self.FindFocus() is not self.lista_msgs or \
                not self._marcadas_msg():
            return False
        self._massa_mensagens(acao)
        return True

    def _marcar_conversa_lida(self, conv=None):
        """Marca como lida a conversa em foco (ou a do menu de contexto) sem
        abri-la."""
        if self._em_massa_conv("lidas", conv):
            return
        conv = conv or self._conversa_em_foco()
        if conv is None:
            i = self.lista_conv.GetSelection()
            pai = self._comunidades.get(self._chaves_conv[i]) \
                if 0 <= i < len(self._chaves_conv) else None
            if pai is not None:
                lidos = [f for f in self._membros[pai.chave] if f.nao_lidas]
                for filho in lidos:
                    self._avisar_leitura(filho)
                    self._depois_de_mudar_conversa(filho)
                self.fala.falar("Grupos da comunidade marcados como lidos."
                                if lidos else "Esta comunidade não tem "
                                "mensagens não lidas.", interromper=True)
                return
            self.fala.falar("Nenhuma conversa selecionada.")
            return
        if not conv.nao_lidas:
            self.fala.falar("Esta conversa não tem mensagens não lidas.",
                            interromper=True)
            return
        self._avisar_leitura(conv)
        self._depois_de_mudar_conversa(conv)
        self.fala.falar("Conversa marcada como lida.", interromper=True)

    def _buscar_mensagens_que_faltam(self, conv=None):
        """Pede ao celular as mensagens recentes da conversa que podem nao
        ter chegado; o resultado vem num aviso falado."""
        conv = conv or self._conversa_em_foco()
        if conv is None:
            self.fala.falar("Nenhuma conversa selecionada.")
            return
        prov = self.contas.provedor(conv.conta_id)
        erro = prov.buscar_mensagens_que_faltam(conv.id) if prov else \
            "A conta não está disponível."
        self.fala.falar(erro or "Pedi as mensagens ao celular; aviso quando "
                                "chegarem.", interromper=True)

    def _arquivar_conversa(self, conv=None):
        """Arquiva a conversa em foco, ou a tira dos arquivados. A conta
        tambem e avisada (no WhatsApp, pelo aviso de estado `archive`)."""
        if self._em_massa_conv("arquivar", conv):
            return
        conv = conv or self._conversa_em_foco()
        if conv is None:
            self.fala.falar("Nenhuma conversa selecionada.")
            return
        arquivar = not conv.arquivada
        prov = self.contas.provedor(conv.conta_id)
        na_conta = False
        try:
            na_conta = bool(prov and prov.arquivar_conversa(conv.id, arquivar))
        except Exception:
            log.exception("erro ao arquivar na conta")
        conv.arquivada = arquivar
        if arquivar and self.contas.servico(conv.conta_id) == "whatsapp":
            conv.fixada = False       # no WhatsApp arquivar desafixa
        self.banco.salvar_conversas([conv])
        if self.atual == conv.chave:
            self._fechar_conversa()
        self._ordenar()
        self._preencher_conversas()
        self.fala.falar("%s%s." % (
            "Conversa arquivada" if arquivar else "Conversa desarquivada",
            "" if na_conta else ", só no Aurora Social"), interromper=True)

    def _depois_de_mudar_conversa(self, conv):
        self.banco.salvar_conversas([conv])
        self._ordenar()
        self._preencher_conversas()

    def _avisar_conta(self, conv, acao, texto_falha):
        """Conta o que mudou ao servico sem travar a janela; se ele nao
        aceitar, diz que a mudanca ficou so no Aurora Social."""
        prov = self.contas.provedor(conv.conta_id)
        if prov is None:
            return

        def avisar():
            try:
                ok = bool(acao(prov))
            except Exception:
                log.exception("erro ao avisar a conta")
                ok = False
            if not ok:
                wx.CallAfter(lambda: self.fala.falar(texto_falha))
        threading.Thread(target=avisar, daemon=True,
                         name="avisar-conta").start()

    def _aplicar_fixar(self, conv, fixar):
        """Fixa ou desafixa e avisa o servico. Fixar uma arquivada tambem a
        desarquiva: senao ela seguiria fora do topo da lista. Devolve se
        desarquivou."""
        desarquivar = fixar and conv.arquivada
        conv.fixada = fixar
        if desarquivar:
            conv.arquivada = False

        def avisar(p):
            ok = not desarquivar or p.arquivar_conversa(conv.id, False)
            return p.fixar_conversa(conv.id, fixar) and ok
        self._avisar_conta(
            conv, avisar,
            "O serviço não aceitou. A mudança ficou só no Aurora Social.")
        return desarquivar

    MAX_CONVERSAS_FIXADAS_WHATSAPP = 3

    def _passa_do_limite_de_fixadas(self, convs):
        """True se fixar `convs` deixa alguma conta do WhatsApp com mais de
        3 conversas fixadas: o WhatsApp so aceita 3 e desfixa a mais
        antiga."""
        por_conta = {}
        for c in convs:
            if c.servico == "whatsapp" and not c.fixada:
                por_conta.setdefault(c.conta_id, set()).add(c.chave)
        for conta, novas in por_conta.items():
            ja = sum(1 for c in self.indice.values()
                     if c.conta_id == conta and c.fixada
                     and c.servico == "whatsapp" and c.chave not in novas)
            if ja + len(novas) > self.MAX_CONVERSAS_FIXADAS_WHATSAPP:
                return True
        return False

    def _confirmar_limite_de_fixadas(self, convs):
        """Pergunta antes de fixar alem do limite do WhatsApp. True segue."""
        if not self._passa_do_limite_de_fixadas(convs):
            return True
        log.info("fixar: limite de 3 do WhatsApp, pergunta aberta")
        r = wx.MessageBox(
            "O WhatsApp só permite 3 conversas fixadas, e já há 3 "
            "(ou esta escolha passa de 3). Se continuar, o WhatsApp "
            "desafixa a fixada mais antiga. Quer fixar mesmo assim?",
            "Limite de conversas fixadas",
            wx.YES_NO | wx.NO_DEFAULT | wx.ICON_WARNING, self)
        log.info("fixar: limite respondido (%s)",
                 "sim" if r == wx.YES else "não")
        return r == wx.YES

    def _fixar_conversa(self, conv=None):
        """Fixa a conversa no topo da lista, ou a desafixa; o servico e
        avisado."""
        if self._em_massa_conv("fixar", conv):
            return
        conv = conv or self._conversa_em_foco()
        if conv is None:
            self.fala.falar("Nenhuma conversa selecionada.")
            return
        fixar = not conv.fixada
        if fixar and not self._confirmar_limite_de_fixadas([conv]):
            self.fala.falar("Não fixei.", interromper=True)
            return
        desarquivou = self._aplicar_fixar(conv, fixar)
        self._depois_de_mudar_conversa(conv)
        self.fala.falar("Conversa fixada e desarquivada." if desarquivou
                        else "Conversa fixada." if fixar
                        else "Conversa desafixada.", interromper=True)

    def _trancar_conversa(self, conv=None):
        """Tranca a conversa do WhatsApp no celular (ela sai da lista comum e
        passa a aparecer em Trancadas) ou a destranca."""
        conv = conv or self._conversa_em_foco()
        if conv is None:
            self.fala.falar("Nenhuma conversa selecionada.")
            return
        if self.contas.servico(conv.conta_id) != "whatsapp":
            self.fala.falar("Só as conversas do WhatsApp podem ser "
                            "trancadas.", interromper=True)
            return
        trancar = not conv.trancada
        conv.trancada = trancar
        if trancar and self.atual == conv.chave:
            self._fechar_conversa()
        self._depois_de_mudar_conversa(conv)
        self._avisar_conta(
            conv, lambda p: p.trancar_conversa(conv.id, trancar),
            "O serviço não aceitou. A mudança ficou só no Aurora Social.")
        self.fala.falar("Conversa trancada." if trancar
                        else "Conversa destrancada.", interromper=True)

    DURACOES_SILENCIO = (("8 horas", 8 * 3600), ("1 semana", 7 * 86400),
                         ("Sempre", 0))

    def _silenciar_conversa(self, conv=None):
        """Silencia a conversa (8 horas, 1 semana ou sempre) ou reativa o
        som. Conversa silenciada nao avisa mensagens novas."""
        if self._em_massa_conv("silenciar", conv):
            return
        conv = conv or self._conversa_em_foco()
        if conv is None:
            self.fala.falar("Nenhuma conversa selecionada.")
            return
        segundos = 0
        silenciar = not conv.silenciada()
        if silenciar:
            dlg = wx.SingleChoiceDialog(
                self, "Silenciar a conversa com %s por quanto tempo?" %
                conv.nome, "Silenciar",
                [r for r, _ in self.DURACOES_SILENCIO])
            try:
                if dlg.ShowModal() != wx.ID_OK:
                    return
                segundos = self.DURACOES_SILENCIO[dlg.GetSelection()][1]
            finally:
                dlg.Destroy()
        conv.silenciada_ate = (time.time() + segundos if segundos else -1.0) \
            if silenciar else 0.0
        self._depois_de_mudar_conversa(conv)
        self._avisar_conta(
            conv, lambda p: p.silenciar_conversa(conv.id, silenciar, segundos),
            "O serviço não aceitou. A mudança ficou só no Aurora Social.")
        self.fala.falar("Conversa silenciada." if silenciar
                        else "Som da conversa reativado.", interromper=True)

    def _apagar_conversa(self, conv=None):
        """Apaga a conversa e tudo dela neste computador. Fica registrada
        como apagada: so volta com mensagem nova, ou com novo pareamento."""
        if self._em_massa_conv("apagar", conv):
            return
        conv = conv or self._conversa_em_foco()
        if conv is None:
            self.fala.falar("Nenhuma conversa selecionada.")
            return
        prov = self.contas.provedor(conv.conta_id)
        if conv.tipo == "grupo":
            pode_sair = bool(prov and getattr(prov, "SAI_DE_GRUPO", False)
                             and self.estados.get(conv.conta_id)
                             == ev.CONECTADA)
            acao = dialogos.escolher_acao_grupo(self, conv.nome, pode_sair)
            if acao is None:
                return
            if acao == "limpar":
                self._limpar_conversa(conv)
                return
            celular = False
            para_todos = False
            if acao == "sair_apagar":
                perguntou, escolha = self._escolher_sobre_favoritas(
                    [conv.chave], "apagar")
                if escolha is None:
                    return
                if perguntou and escolha:   # manter: limpa, so sai do grupo
                    self._executar_limpeza(conv, True)
                    self._sair_do_grupo(conv, prov, False, False)
                    return
                onde = self._onde_tambem([conv])
                celular = self._perguntar_celular(
                    conv, "Sair do grupo %s e apagar a conversa daqui. Quer "
                    "apagar a conversa também %s?" % (conv.nome, onde),
                    "Sair e apagar", "Sair e apagar aqui e %s" % onde,
                    "Sair e apagar só aqui")
                if celular is None:
                    return
                if celular:
                    para_todos = self._perguntar_para_todos([conv])
            if acao in ("sair", "sair_apagar"):
                self._sair_do_grupo(conv, prov, acao == "sair_apagar",
                                    celular, para_todos)
                return
        perguntou, escolha = self._escolher_sobre_favoritas([conv.chave],
                                                             "apagar")
        if escolha is None:
            return
        if perguntou and escolha:   # manter as favoritas: limpa em vez de apagar
            self._executar_limpeza(conv, True)
            return
        no_celular = bool(prov and getattr(prov, "APAGA_NA_CONTA", False) and
                          conv.tipo != "status" and
                          self.estados.get(conv.conta_id) == ev.CONECTADA)
        onde = self._onde_tambem([conv])
        texto = ("Apagar a conversa com %s? As mensagens e as mídias dela "
                 "serão apagadas deste computador. Ela só volta se chegar "
                 "uma mensagem nova." % conv.nome)
        if self._sem_pergunta("confirmar_apagar_conversas"):
            no_celular = False
            para_todos = False
        elif no_celular:
            dlg = wx.MessageDialog(
                self, texto + " Quer apagar também %s?" % onde,
                "Apagar conversa",
                wx.YES_NO | wx.CANCEL | wx.CANCEL_DEFAULT | wx.ICON_QUESTION)
            dlg.SetYesNoCancelLabels("Apagar aqui e %s" % onde,
                                     "Apagar só aqui", "Cancelar")
            try:
                r = dlg.ShowModal()
            finally:
                dlg.Destroy()
            if r == wx.ID_CANCEL:
                return
            no_celular = r == wx.ID_YES
            if no_celular and not self._lembrar_celular(convs=[conv]):
                return
            if no_celular and conv.tipo == "grupo":
                r = wx.MessageBox(
                    "Apagar também no celular fará você sair do grupo %s. "
                    "Quer continuar?" % conv.nome, "Atenção",
                    wx.YES_NO | wx.NO_DEFAULT | wx.ICON_WARNING, self)
                if r != wx.YES:
                    return
            para_todos = (self._perguntar_para_todos([conv])
                         if no_celular else False)
        else:
            r = wx.MessageBox(
                texto + " A conta não é afetada.", "Apagar conversa",
                wx.YES_NO | wx.NO_DEFAULT | wx.ICON_QUESTION, self)
            if r != wx.YES:
                return
            para_todos = False
        ultima = None
        if no_celular:
            guardadas = self.banco.mensagens(conv.conta_id, conv.id, 1)
            ultima = guardadas[-1] if guardadas else None
        self._remover_conversa_local(conv)
        if no_celular:
            self.fala.falar("Conversa apagada aqui. Apagando no celular...",
                            interromper=True)
            threading.Thread(
                target=self._apagar_no_celular,
                args=(prov, conv, ultima, para_todos),
                daemon=True, name="apagar-no-celular").start()
        else:
            self.fala.falar("Conversa apagada. Ela só volta com uma "
                            "mensagem nova.", interromper=True)

    def _pode_no_celular(self, conta_id):
        prov = self.contas.provedor(conta_id) if self.contas else None
        return bool(prov and getattr(prov, "APAGA_NA_CONTA", False) and
                    self.estados.get(conta_id) == ev.CONECTADA)

    def _sem_pergunta(self, chave):
        """A pessoa desligou esta pergunta (Configuracoes, Interface,
        Confirmacoes)? Nas de apagar, sem a pergunta vale a escolha que
        menos apaga: so para mim, so aqui."""
        if not dialogos.confirmacao_desligada(chave, self.cfg):
            return False
        log.info("confirmação desligada (%s): seguindo sem perguntar", chave)
        return True

    def _onde_tambem(self, convs):
        """'no celular' (so contas do WhatsApp), 'na conta do Telegram' (so
        Telegram) ou 'na conta' (mistura dos dois): o que dizer na pergunta
        de limpar/apagar tambem no servico. O Telegram guarda tudo no
        servidor, entao "na conta" vale para todos os aparelhos ligados a
        ela, nao so "o celular"."""
        servicos = {c.servico for c in convs}
        if servicos == {"telegram"}:
            return "na conta do Telegram"
        if servicos == {"whatsapp"}:
            return "no celular"
        return "na conta"

    def _perguntar_para_todos(self, convs, dono=None):
        """Depois de escolher apagar/limpar tambem na conta: perguntar se
        tambem para quem mais esta na conversa (so quando algum dos servicos
        envolvidos deixa, via APAGA_PARA_TODOS). Nao tem volta, por isso
        pergunta sempre, mesmo com as confirmacoes desligadas."""
        if not any(getattr(self.contas.provedor(c.conta_id),
                           "APAGA_PARA_TODOS", False) for c in convs):
            return False
        aviso = ("Quer que também saia do lado de quem mais está na "
                 "conversa? Não tem volta." if len(convs) == 1 else
                 "Quer que também saiam do lado de quem mais está nas "
                 "conversas? Não tem volta.")
        if any(c.tipo == "grupo" for c in convs):
            aviso += (" Só funciona nos grupos e canais em que você for "
                      "administrador; nos outros, sai só da sua conta.")
        log.info("apagar/limpar: pergunta de 'para todos' aberta")
        r = wx.MessageBox(aviso, "Apagar também para todos",
                          wx.YES_NO | wx.NO_DEFAULT | wx.ICON_WARNING,
                          dono or self)
        log.info("apagar/limpar: 'para todos' respondido (%s)",
                 "sim" if r == wx.YES else "não")
        return r == wx.YES

    def _kw_para_todos(self, prov, para_todos):
        """kwargs para apagar_conversa/limpar_conversa: so manda para_todos
        aos servicos que aceitam o parametro (APAGA_PARA_TODOS)."""
        if getattr(prov, "APAGA_PARA_TODOS", False):
            return {"para_todos": para_todos}
        return {}

    def _lembrar_celular(self, dono=None, convs=None):
        """Quem escolheu apagar tambem na conta: no WhatsApp, so funciona de
        verdade com o celular aberto na tela; o Telegram guarda tudo no
        servidor e nao precisa disso. False se a pessoa desistiu. `dono`: o
        dialogo aberto que pergunta (a caixa precisa ser dele, senao abre
        atras e fica sem foco). `convs`: as conversas envolvidas, para saber
        se alguma e do WhatsApp (sem nenhuma, pula o aviso)."""
        if convs is not None and not any(c.servico == "whatsapp"
                                         for c in convs):
            return True
        if self._sem_pergunta("confirmar_aviso_celular"):
            return True
        log.info("apagar: aviso do celular aberto")
        segue = wx.MessageBox(
            "Abra o WhatsApp no celular e deixe-o aberto na tela: assim ele "
            "apaga junto. Quando estiver aberto, escolha OK.",
            "Apagar no celular", wx.OK | wx.CANCEL | wx.ICON_INFORMATION,
            dono or self) != wx.CANCEL
        log.info("apagar: aviso do celular respondido (%s)",
                 "OK" if segue else "cancelar")
        return segue

    def _perguntar_celular(self, conv, texto, titulo, com_celular, so_aqui):
        """True (tambem no celular), False (so aqui) ou None (desistiu). Sem
        como apagar la, nem pergunta."""
        if not self._pode_no_celular(conv.conta_id):
            return False
        dlg = wx.MessageDialog(
            self, texto, titulo,
            wx.YES_NO | wx.CANCEL | wx.CANCEL_DEFAULT | wx.ICON_QUESTION)
        dlg.SetYesNoCancelLabels(com_celular, so_aqui, "Cancelar")
        try:
            r = dlg.ShowModal()
        finally:
            dlg.Destroy()
        if r == wx.ID_CANCEL or (r == wx.ID_YES and
                                 not self._lembrar_celular(convs=[conv])):
            return None
        return r == wx.ID_YES

    def _ultima_guardada(self, conv):
        guardadas = self.banco.mensagens(conv.conta_id, conv.id, 1)
        return guardadas[-1] if guardadas else None

    def _escolher_sobre_favoritas(self, chaves, verbo):
        """Com "Manter as mensagens favoritas ao limpar a conversa" ligada,
        se alguma das conversas (conta_id, id) tiver mensagem favorita,
        pergunta o que fazer com elas ao limpar/apagar — mesmo com a
        pergunta normal desligada ("sem pergunta"). Devolve (perguntou,
        escolha): `escolha` e True (manter), False (apagar tudo) ou None
        (desistiu); `perguntou` diz se a pergunta chegou a aparecer (sem
        favoritas na jogada, ou com a opção desligada, nada e perguntado e
        `escolha` vem o padrão da opção, so para servir de filtro em quem
        limpa; quem apaga a conversa inteira deve olhar `perguntou` antes de
        decidir redirecionar para uma limpeza)."""
        manter_padrao = bool(self.cfg.get("limpar_manter_favoritas"))
        chaves = list(chaves)
        if not manter_padrao or \
                not (self.banco.conversas_com_favoritas() & set(chaves)):
            return False, manter_padrao
        texto = ("Alguma das conversas marcadas tem mensagens favoritas."
                 if len(chaves) > 1 else "Esta conversa tem mensagens "
                 "favoritas.")
        dlg = wx.MessageDialog(
            self, "%s O que fazer com elas ao %s?" % (texto, verbo),
            "Mensagens favoritas",
            wx.YES_NO | wx.CANCEL | wx.CANCEL_DEFAULT | wx.ICON_WARNING)
        dlg.SetYesNoCancelLabels("Manter as favoritas", "Apagar tudo",
                                 "Cancelar")
        try:
            r = dlg.ShowModal()
        finally:
            dlg.Destroy()
        if r == wx.ID_CANCEL:
            return True, None
        return True, r == wx.ID_YES

    def _limpar_conversa(self, conv):
        """Apaga as mensagens e as mídias da conversa neste computador e, se a
        pessoa quiser, no celular, mas deixa a conversa na lista. Com
        mensagem favorita na conversa, pergunta antes se quer manter as
        favoritas ou apagar tudo. O que e limpo nao volta por historico."""
        _, manter_favoritas = self._escolher_sobre_favoritas([conv.chave],
                                                              "limpar")
        if manter_favoritas is None:
            return
        self._executar_limpeza(conv, manter_favoritas)

    def _executar_limpeza(self, conv, manter_favoritas):
        """A limpeza de verdade, depois de decidido o que fazer com as
        favoritas (`_escolher_sobre_favoritas`, ou direto pela opção)."""
        sel = limpeza.selecionar(self.banco, limpeza.Filtros(
            o_que=limpeza.MENSAGENS, conta_id=conv.conta_id,
            conversa_id=conv.id, manter_favoritas=manter_favoritas))
        if not sel.quantidade:
            self.fala.falar("A conversa já está vazia.", interromper=True)
            return
        if self._sem_pergunta("confirmar_limpar_conversa"):
            # sem pergunta: aqui e tambem na conta, se a conta deixa
            celular = self._pode_no_celular(conv.conta_id)
            if celular and not self._lembrar_celular(convs=[conv]):
                return
        else:
            onde = self._onde_tambem([conv])
            celular = self._perguntar_celular(
                conv, "Limpar a conversa %s? As mensagens e as mídias saem "
                "deste computador. Quer limpar também %s?" % (conv.nome,
                                                               onde),
                "Limpar conversa", "Limpar aqui e %s" % onde,
                "Limpar só aqui")
        if celular is None:
            return
        para_todos = self._perguntar_para_todos([conv]) if celular else False
        ultima = self._ultima_guardada(conv) if celular else None
        feitos, liberados, falhas = limpeza.apagar(self.banco, sel)
        self._ao_limpar(sel)
        self._sem_nao_lidas_apos_limpar(conv)
        if celular:
            threading.Thread(
                target=self._limpar_no_celular,
                args=(self.contas.provedor(conv.conta_id), conv, ultima,
                     para_todos, manter_favoritas),
                daemon=True, name="limpar-no-celular").start()
        texto = "Conversa limpa: %d mensagens apagadas" % feitos
        if liberados:
            texto += ", %s liberados" % m.tamanho_legivel(liberados)
        texto += ". O grupo continua na lista."
        if falhas:
            texto += " %d não puderam ser apagadas (talvez em uso)." % falhas
        self.fala.falar(texto, interromper=True)

    def _sem_nao_lidas_apos_limpar(self, conv):
        """Conversa limpa nao tem o que ler: zera as nao lidas e as citacoes
        aqui (e avisa a conta) e atualiza a linha da lista na hora, sem
        esperar a pessoa abrir a conversa."""
        if conv.nao_lidas or conv.citacoes:
            self._avisar_leitura(conv)
            conv.citacoes = 0
        self.reacoes_novas.pop(conv.chave, None)
        self.quem_reagiu.pop(conv.chave, None)
        self._refazer_lista_logo()

    def _limpar_conversa_do_menu(self, conv=None):
        """Menu Conversas, Limpar a conversa (aqui e no celular): a conversa
        em foco, ou as marcadas no modo de selecao."""
        if self._em_massa_conv("limpar", conv):
            return
        conv = conv or self._conversa_em_foco()
        if conv is None:
            self.fala.falar("Nenhuma conversa selecionada.")
            return
        self._limpar_conversa(conv)

    def _limpar_varias_conversas(self, convs, quantas):
        """Limpa as conversas marcadas com uma pergunta so (ou nenhuma, com a
        confirmacao desligada). As conversas continuam na lista."""
        _, manter_favoritas = self._escolher_sobre_favoritas(
            [c.chave for c in convs], "limpar")
        if manter_favoritas is None:
            return
        self._executar_limpeza_varias(convs, quantas, manter_favoritas)

    def _executar_limpeza_varias(self, convs, quantas, manter_favoritas):
        """A limpeza em lote de verdade, depois de decidido o que fazer com
        as favoritas."""
        selecoes = []
        for c in convs:
            sel = limpeza.selecionar(self.banco, limpeza.Filtros(
                o_que=limpeza.MENSAGENS, conta_id=c.conta_id,
                conversa_id=c.id, manter_favoritas=manter_favoritas))
            if sel.quantidade:
                selecoes.append((c, sel))
        if not selecoes:
            self.fala.falar("As conversas já estão vazias.", interromper=True)
            return
        convs_sel = [c for c, _ in selecoes]
        no_celular = any(self._pode_no_celular(c.conta_id) for c in convs_sel)
        onde = self._onde_tambem(convs_sel)
        texto = ("Limpar %s? As mensagens e as mídias saem deste "
                 "computador e as conversas continuam na lista." % quantas)
        para_todos = False
        if self._sem_pergunta("confirmar_limpar_conversa"):
            if no_celular and not self._lembrar_celular(convs=convs_sel):
                return
            if no_celular:
                para_todos = self._perguntar_para_todos(convs_sel)
        elif no_celular:
            dlg = wx.MessageDialog(
                self, texto + " Quer limpar também %s?" % onde,
                "Limpar conversas",
                wx.YES_NO | wx.CANCEL | wx.CANCEL_DEFAULT | wx.ICON_QUESTION)
            dlg.SetYesNoCancelLabels("Limpar aqui e %s" % onde,
                                     "Limpar só aqui", "Cancelar")
            try:
                r = dlg.ShowModal()
            finally:
                dlg.Destroy()
            if r == wx.ID_CANCEL:
                return
            no_celular = r == wx.ID_YES
            if no_celular and not self._lembrar_celular(convs=convs_sel):
                return
            if no_celular:
                para_todos = self._perguntar_para_todos(convs_sel)
        elif wx.MessageBox(texto, "Limpar conversas",
                           wx.YES_NO | wx.NO_DEFAULT | wx.ICON_QUESTION,
                           self) != wx.YES:
            return
        total = 0
        for c, sel in selecoes:
            celular = no_celular and self._pode_no_celular(c.conta_id)
            ultima = self._ultima_guardada(c) if celular else None
            feitos, _, _ = limpeza.apagar(self.banco, sel)
            self._ao_limpar(sel)
            self._sem_nao_lidas_apos_limpar(c)
            total += feitos
            if celular:
                threading.Thread(
                    target=self._limpar_no_celular,
                    args=(self.contas.provedor(c.conta_id), c, ultima,
                         para_todos, manter_favoritas),
                    daemon=True, name="limpar-no-celular").start()
        self.fala.falar("%s limpadas: %d mensagens apagadas%s." % (
            self._plural(len(selecoes), "conversa", "conversas"), total,
            ", também %s" % onde if no_celular else ""), interromper=True)

    def _limpar_no_celular(self, prov, conv, ultima, para_todos=False,
                           manter_favoritas=False):
        kw = self._kw_para_todos(prov, para_todos)
        if manter_favoritas and getattr(prov, "LIMPA_MANTENDO_FAVORITAS",
                                        False):
            kw["manter_favoritas"] = True
        ok = prov.limpar_conversa(conv.id, ultima, **kw)
        onde = self._onde_tambem([conv])
        if para_todos:
            onde += " para quem mais está na conversa"
        wx.CallAfter(lambda: self.fala.falar(
            "Conversa limpa também %s." % onde if ok else
            "Não consegui limpar a conversa %s. Ela foi limpa só "
            "aqui." % onde))

    def _sair_do_grupo(self, conv, prov, apagar, celular=False,
                       para_todos=False):
        """Tira a conta do grupo, num thread, e so depois (se deu certo e
        `apagar`) tira a conversa da lista."""
        if prov is None or not getattr(prov, "SAI_DE_GRUPO", False) or \
                self.estados.get(conv.conta_id) != ev.CONECTADA:
            bipe("erro")
            self.fala.falar("Para sair do grupo a conta precisa estar "
                            "conectada.", interromper=True)
            return
        self.fala.falar("Saindo do grupo %s..." % conv.nome, interromper=True)

        def trabalho():
            try:
                ok = bool(prov.sair_do_grupo(conv.id))
            except Exception:
                log.exception("erro ao sair do grupo")
                ok = False
            wx.CallAfter(self._saiu_do_grupo, conv, apagar, ok, prov,
                         celular, para_todos)
        threading.Thread(target=trabalho, daemon=True,
                         name="sair-do-grupo").start()

    def _saiu_do_grupo(self, conv, apagar, ok, prov=None, celular=False,
                       para_todos=False):
        if not ok:
            bipe("erro")
            self.fala.falar("Não consegui sair do grupo %s. Nada foi "
                            "apagado." % conv.nome, interromper=True)
            return
        ultima = self._ultima_guardada(conv) if celular else None
        if apagar and conv.chave in self.indice:
            self._remover_conversa_local(conv)
        self.fala.falar("Você saiu do grupo %s%s." % (
            conv.nome, " e a conversa saiu da lista" if apagar else ""),
            interromper=True)
        if apagar and celular:
            threading.Thread(
                target=self._apagar_no_celular,
                args=(prov, conv, ultima, para_todos),
                daemon=True, name="apagar-no-celular").start()

    def _apagar_no_celular(self, prov, conv, ultima, para_todos=False):
        ok = prov.apagar_conversa(conv.id, ultima,
                                  **self._kw_para_todos(prov, para_todos))
        onde = self._onde_tambem([conv])
        if para_todos:
            onde += " para quem mais está na conversa"
        wx.CallAfter(lambda: self.fala.falar(
            "Conversa apagada também %s." % onde if ok else
            "Não consegui apagar a conversa %s. Ela foi apagada só "
            "aqui." % onde, interromper=True))

    def _favoritar_mensagem(self, x=None):
        """Marca a mensagem como favorita, ou tira a marca. Favoritas nao
        entram na limpeza; no WhatsApp a conta tambem e avisada."""
        if self._em_massa_msg("favoritar", x):
            return
        if x is None:
            x = self._mensagem_selecionada()
        if x is None:
            return
        if x.id.startswith("local-"):
            self.fala.falar("Esta mensagem ainda está sendo enviada.")
            return
        favorita = not m.extras_de(x)["favorita"]
        m.atualizar_extras(x, favorita=favorita)
        self.banco.salvar_mensagens([x])
        self._preencher_mensagens()
        if self._precisa_das_favoritas():
            self._aplicar_filtros(falar=False)
        prov = self.contas.provedor(x.conta_id) if self.contas else None
        if prov is not None and getattr(prov, "FAVORITA_NA_CONTA", False):
            self._avisar_conta(
                x, lambda p: p.favoritar_mensagem(x, favorita),
                "O serviço não aceitou. A marca ficou só no Aurora Social.")
        self.fala.falar("Mensagem favoritada." if favorita
                        else "Mensagem desfavoritada.", interromper=True)

    def _fixar_mensagem(self, x=None):
        """Fixa a mensagem na conversa, para todos, ou desafixa. O servico
        confirma depois (ver _ev_atualizada)."""
        if x is None:
            x = self._mensagem_selecionada()
        if x is None:
            return
        if x.id.startswith("local-"):
            self.fala.falar("Esta mensagem ainda está sendo enviada.")
            return
        prov = self.contas.provedor(x.conta_id) if self.contas else None
        if prov is None or not getattr(prov, "PODE_FIXAR", False):
            self.fala.falar("Este serviço não fixa mensagens.",
                            interromper=True)
            return
        fixar = not m.fixada_agora(x)
        segundos = 0
        duracoes = getattr(prov, "DURACOES_FIXAR", ())
        if fixar and duracoes:
            # a dona e a janela aberta, se houver: ver _salvar_logs
            segundos = dialogos.escolher_duracao_fixar(
                wx.GetActiveWindow() or self, duracoes)
            if segundos is None:
                return
        prov.fixar_mensagem(x, fixar, segundos)

    # ======================================================= encaminhar
    def _baixar_audios_de_figurinhas(self, msgs, todas):
        """Figurinhas com som a encaminhar: baixa o audio embutido de cada uma
        (so as que ainda nao o tem) e segue com o encaminhamento. Se algum nao
        puder ser baixado, a figurinha vai so com a imagem."""
        def trabalho():
            falhou = 0
            for x in msgs:
                prov = self.contas.provedor(x.conta_id) if self.contas else None
                try:
                    if prov is None:
                        raise ErroMidia("sem conta")
                    prov.baixar_audio_da_figurinha(x, lambda: False)
                except Exception as e:
                    falhou += 1
                    log.info("áudio da figurinha (encaminhar): %s",
                             type(e).__name__)

            def seguir():
                if falhou:
                    self.fala.falar(
                        "O áudio de %s não pôde ser baixado; %s só com a "
                        "imagem." % (
                            "uma figurinha" if falhou == 1 else
                            "%d figurinhas" % falhou,
                            "ela vai" if falhou == 1 else "elas vão"))
                self._encaminhar(todas, audios=True)
            wx.CallAfter(seguir)
        threading.Thread(target=trabalho, daemon=True,
                         name="figurinha-audio-enc").start()

    def _encaminhar(self, msgs=None, audios=False):
        """Reenvia a mensagem selecionada (ou as marcadas) para as conversas
        que a pessoa escolher, de qualquer conta conectada. Midia so sai se
        ja foi baixada."""
        from aurora_social.interface import encaminhar as je
        if msgs is None and self.modo_msg and \
                self.FindFocus() is self.lista_msgs and self._marcadas_msg():
            msgs = self._marcadas_msg()
            self._sair_selecao(self.lista_msgs, falar=False)
        if msgs is None:
            x = self._mensagem_selecionada()
            msgs = [x] if x is not None else []
        msgs = [x for x in msgs if not x.id.startswith("local-")]
        if not msgs:
            self.fala.falar("Selecione uma mensagem.")
            return
        if not audios:
            sem_audio = [x for x in msgs if enc.tem_audio_embutido(x)
                         and not armazem.audio_baixado(x)
                         and self._caminho_da_midia(x)
                         and not m.extras_de(x)["apagada"]]
            if sem_audio:
                self.fala.falar("Baixando o áudio de %s..." % (
                    "uma figurinha" if len(sem_audio) == 1 else
                    "%d figurinhas" % len(sem_audio)), interromper=True)
                self._baixar_audios_de_figurinhas(sem_audio, msgs)
                return
        itens, pulados = [], []
        for x in sorted(msgs, key=lambda y: y.data):
            item, motivo = enc.preparar(
                x, self._caminho_da_midia,
                com_ia=bool(self.cfg.get("ia_ao_encaminhar")),
                caminho_do_audio=armazem.audio_baixado)
            if item is None:
                pulados.append(motivo)
            else:
                itens.append(item)
        if not itens:
            bipe("erro")
            texto = "Nada para encaminhar: %s." % "; ".join(sorted(
                set(pulados)))
            self.fala.falar(texto, interromper=True)
            wx.MessageBox(texto, NOME, wx.OK | wx.ICON_WARNING, self)
            return
        nomes_contas = {d["id"]: d.get("nome") or d.get("telefone") or d["id"]
                        for d in self.cfg.contas()}
        varias = len(nomes_contas) > 1
        conectada = (lambda cid: self.estados.get(cid) == ev.CONECTADA and
                     self.contas.provedor(cid) is not None)
        conversas, contatos = list(self.indice.values()), self.banco.contatos()
        grupos = self._grupos_das_contas()
        contas_status = [d["id"] for d in self.cfg.contas() if getattr(
            self.contas.provedor(d["id"]), "PODE_PUBLICAR_STATUS", False)]
        destinos = enc.destinos(conversas, contatos, conectada,
                                trancadas=self.trancadas_liberadas,
                                grupos=grupos, contas_status=contas_status)
        if not destinos:
            self.fala.falar("Nenhuma conversa de conta conectada para "
                            "receber.", interromper=True)
            return

        def rotulo(d):
            partes = [d[2]]
            if enc.eh_status(d):
                partes.append("publicar como status")
            if d[3] == "grupo":
                partes.append("grupo")
            if varias:
                partes.append(nomes_contas.get(d[0], d[0]) + ", " + m.SERVICOS.get(
                    self.contas.servico(d[0]), ""))
            return ", ".join(partes)
        resumo = ("1 mensagem" if len(itens) == 1 else
                  "%d mensagens" % len(itens))
        if pulados:
            resumo += " (%d não pode ser encaminhada: %s)" % (
                len(pulados), "; ".join(sorted(set(pulados))))
        dlg = je.DialogoEncaminhar(
            self, destinos, rotulo, resumo,
            enc.categorias(conversas, contatos, grupos),
            data_de=lambda d: getattr(self.indice.get((d[0], d[1])),
                                      "data", None))
        try:
            if dlg.ShowModal() != wx.ID_OK:
                return
            escolhidos = dlg.escolhidos()
        finally:
            dlg.Destroy()
        plano = ritmo.avaliar(len(itens), [
            (self.contas.servico(d[0]), enc.eh_status((d[0], d[1])))
            for d in escolhidos])
        if plano.confirmar:
            r = wx.MessageBox(plano.confirmar, "Encaminhar",
                              wx.YES_NO | wx.NO_DEFAULT | wx.ICON_QUESTION,
                              self)
            if r != wx.YES:
                return
        status = [d for d in escolhidos if enc.eh_status(d)]
        if status:
            # publicar e visivel a quem ve os meus status: confirmar antes
            r = wx.MessageBox(
                "Publicar %s como status (%s)? Quem vê os seus status vai ver "
                "o conteúdo. Cada mensagem vira um status, e o que não cabe "
                "no status é pulado." % (
                    "1 mensagem" if len(itens) == 1 else
                    "%d mensagens" % len(itens),
                    ", ".join(nomes_contas.get(d[0], d[0]) for d in status)),
                "Encaminhar para o status",
                wx.YES_NO | wx.NO_DEFAULT | wx.ICON_QUESTION, self)
            if r != wx.YES:
                escolhidos = [d for d in escolhidos if not enc.eh_status(d)]
                if not escolhidos:
                    return
        tarefas = []        # (servico, funcao que envia) na ordem de envio
        for conta_id, conversa_id, nome, tipo in escolhidos:
            prov = self.contas.provedor(conta_id)
            servico = self.contas.servico(conta_id)
            if prov is None:
                tarefas.append((servico, lambda n=len(itens): ("falha", n)))
                continue
            if enc.eh_status((conta_id, conversa_id)):
                for item in itens:
                    tarefas.append((servico, lambda prov=prov, servico=servico,
                                    item=item: self._status_de_um_item(
                                        prov, servico, item)))
                continue
            if (conta_id, conversa_id) not in self.indice:
                conv = m.Conversa(conta_id, conversa_id, nome,
                                  servico,
                                  "grupo" if tipo == "grupo" else "privada",
                                  data=time.time())
                self.indice[(conta_id, conversa_id)] = conv
                self._ordenar()
                self._preencher_conversas()
            for item in itens:
                tarefas.append((servico, lambda prov=prov, cid=conversa_id,
                                item=item: self._enviar_um_item(
                                    prov, cid, item)))
        self._executar_encaminhamento(tarefas, len(escolhidos), pulados)

    def _enviar_um_item(self, prov, conversa_id, item):
        rotulo = bool(self.cfg.get("rotulo_encaminhada"))
        try:
            conta = getattr(getattr(prov, "conta", None), "id", None)
            if rotulo and item.origem and conta == item.origem[0] and \
                    not item.legenda_ia and \
                    getattr(prov, "PODE_ENCAMINHAR_ORIGINAL", False) and \
                    "#" not in conversa_id and "#" not in item.origem[1]:
                # mesma conta do Telegram: encaminha de verdade
                prov.encaminhar_original(conversa_id, item.origem[1],
                                         item.origem[2])
            elif item.tipo == "texto":
                prov.enviar_texto(conversa_id, item.texto,
                                  encaminhada=rotulo)
            else:
                try:
                    anexo = envio.preparar(
                        item.caminho, voz=item.tipo_midia == m.VOZ,
                        nome=item.nome_arquivo)
                except envio.ErroEnvio:
                    if item.tipo_midia != m.VOZ:
                        raise
                    # voz que nao e Ogg/Opus: segue como arquivo
                    anexo = envio.preparar(item.caminho,
                                           nome=item.nome_arquivo)
                if item.tipo_midia == m.FIGURINHA and getattr(
                        prov, "PODE_ENVIAR_FIGURINHA", False):
                    anexo = envio.como_figurinha(
                        anexo, item.caminho_audio, item.segundos_audio)
                prov.enviar_arquivo(conversa_id, anexo,
                                    item.texto or item.legenda_ia,
                                    encaminhada=rotulo)
            return "ok", None
        except Exception as e:
            log.warning("encaminhar falhou: %r", e)
            return "falha", None

    def _status_de_um_item(self, prov, servico, item):
        ok, falhas, pulados = self._encaminhar_para_status(prov, servico,
                                                           [item])
        if pulados:
            return "pulado", pulados[0]
        return ("ok", None) if ok else ("falha", None)

    def _executar_encaminhamento(self, tarefas, n_conversas, pulados):
        """Poe os envios na fila e os solta um a um, com pausa entre eles
        (ritmo_de_envio): os primeiros saem logo e o resto aos poucos, para o
        WhatsApp nao restringir a conta. A janela segue livre. Outro
        encaminhamento durante este entra no fim da mesma fila. A fila fica
        so na memoria: sair do programa a descarta (antes, ele pergunta)."""
        if not tarefas:
            return
        self._fila_enc.extend(tarefas)
        if self._encaminhando:
            self._enc["conversas"] += n_conversas
            self._enc["pulados"].extend(pulados)
            self.fala.falar("%d envios acrescentados à fila. Faltam %d." % (
                len(tarefas), len(self._fila_enc)), interromper=True)
            return
        self._encaminhando = True
        self._enc = {"ok": 0, "falha": 0, "wa": 0, "conversas": n_conversas,
                     "pulados": list(pulados), "devagar": False}
        wa = sum(1 for s, _ in tarefas if s == ritmo.WHATSAPP)
        if wa > ritmo.WA_RAPIDOS:
            self.fala.falar(
                "Encaminhando %d envios: %d saem logo e os outros ficam numa "
                "fila, saindo devagar, em cerca de %s. Pode continuar usando "
                "o Aurora Social." % (len(tarefas), ritmo.WA_RAPIDOS,
                                 ritmo.duracao_estimada(wa)),
                interromper=True)
        self._passo_do_encaminhamento()

    def _terminar_encaminhamento(self):
        e = self._enc
        self._encaminhando = False
        texto = "%s para %s." % (
            "Encaminhando %d envios" % e["ok"] if e["ok"] != 1 else
            "Encaminhando 1 envio",
            "1 conversa" if e["conversas"] == 1 else
            "%d conversas" % e["conversas"])
        if e["devagar"]:
            texto = "Encaminhamento concluído: %d envios." % e["ok"]
        if e["falha"]:
            texto += " %d não puderam ser enviados." % e["falha"]
        if e["pulados"]:
            texto += " Não foram encaminhadas: %s." % "; ".join(sorted(
                set(e["pulados"])))
        self.fala.falar(texto, interromper=True)

    def _passo_do_encaminhamento(self):
        """Solta o proximo da fila; se ha pausa, agenda o seguinte."""
        e = self._enc
        while True:
            if not self._fila_enc:
                self._terminar_encaminhamento()
                return
            servico, tarefa = self._fila_enc.pop(0)
            resultado, extra = tarefa()
            if resultado == "pulado":
                e["pulados"].append(extra)
            elif resultado == "falha" and extra:
                e["falha"] += extra              # conta sem provedor: todos
            else:
                e[resultado] += 1
            if servico == ritmo.WHATSAPP and resultado == "ok":
                e["wa"] += 1
                if e["wa"] == ritmo.WA_RAPIDOS and self._fila_enc:
                    self.fala.falar(
                        "Os primeiros %d saíram. Faltam %d, que saem "
                        "devagar." % (ritmo.WA_RAPIDOS, len(self._fila_enc)),
                        interromper=True)
                elif e["wa"] > ritmo.WA_RAPIDOS and e["wa"] % 50 == 0 \
                        and self._fila_enc:
                    self.fala.falar("Faltam %d envios." % len(self._fila_enc))
            if not self._fila_enc:
                self._terminar_encaminhamento()
                return
            espera = ritmo.pausa(servico, e["wa"])
            if espera < 0.05:
                continue
            e["devagar"] = True
            try:
                wx.CallLater(int(espera * 1000),
                             self._passo_do_encaminhamento)
            except Exception:
                self._encaminhando = False
            return

    def _encaminhar_para_status(self, prov, servico, itens):
        """Publica cada item como status ou historia. -> (publicados, falhas,
        [motivo dos pulados])."""
        ok = falhas = 0
        pulados = []
        for item in itens:
            motivo = enc.para_status(item, servico)
            if motivo:
                pulados.append(motivo)
                continue
            try:
                anexo = None
                if item.tipo == "arquivo":
                    anexo = envio.preparar(
                        item.caminho, voz=item.tipo_midia == m.VOZ)
                prov.publicar_status(item.texto, anexo)
                ok += 1
            except Exception as e:
                log.warning("encaminhar para o status falhou: %r", e)
                falhas += 1
        return ok, falhas, pulados

    def _caminho_da_midia(self, x):
        if self.midias is None or self.banco.foi_limpa(
                x.conta_id, x.conversa_id, x.id):
            return None
        return self.midias.caminho(x)

    def _apagar_mensagem(self, x=None):
        """Apaga a mensagem selecionada aqui e na conta (para todos, quando
        e minha e a pessoa escolhe, ou so para mim). Nao volta por historico
        nem por nova leitura."""
        if self._em_massa_msg("apagar", x):
            return
        if x is None:
            x = self._mensagem_selecionada()
        if x is None:
            return
        if x.id.startswith("local-"):
            self.fala.falar("Esta mensagem ainda está sendo enviada.")
            return
        prov = self.contas.provedor(x.conta_id) if self.contas else None
        na_conta = prov is not None and \
            self.estados.get(x.conta_id) == ev.CONECTADA
        para_todos = False
        if self._sem_pergunta("confirmar_apagar_mensagens"):
            pass
        elif na_conta and x.minha:
            dlg = wx.MessageDialog(
                self, "Apagar esta mensagem? Ela some daqui e do celular. No "
                "WhatsApp, deixe-o aberto no celular para apagar junto.",
                "Apagar mensagem",
                wx.YES_NO | wx.CANCEL | wx.CANCEL_DEFAULT | wx.ICON_QUESTION)
            dlg.SetYesNoCancelLabels("Apagar para todos", "Apagar só para mim",
                                     "Cancelar")
            log.info("apagar mensagem: pergunta aberta (minha)")
            try:
                r = dlg.ShowModal()
            finally:
                dlg.Destroy()
            log.info("apagar mensagem: resposta %s", {
                wx.ID_YES: "para todos", wx.ID_NO: "só para mim"}.get(
                r, "cancelar"))
            if r == wx.ID_CANCEL:
                return
            para_todos = r == wx.ID_YES
        else:
            log.info("apagar mensagem: pergunta aberta")
            r = wx.MessageBox(
                "Apagar esta mensagem?" + (
                    " Ela some daqui e do celular. No WhatsApp, deixe-o aberto "
                    "no celular para apagar junto." if na_conta else
                    " A conta não está conectada: ela some só daqui."),
                "Apagar mensagem",
                wx.YES_NO | wx.NO_DEFAULT | wx.ICON_QUESTION, self)
            log.info("apagar mensagem: resposta %s",
                     "sim" if r == wx.YES else "não")
            if r != wx.YES:
                return
        self._remover_mensagem_local(x.conta_id, x.conversa_id, x.id)
        log.info("apagar mensagem: apagada aqui")
        if na_conta:
            threading.Thread(
                target=self._apagar_na_conta, args=(prov, x, para_todos),
                daemon=True, name="apagar-mensagem").start()
        self.fala.falar("Mensagem apagada.", interromper=True)

    def _apagar_na_conta(self, prov, x, para_todos):
        try:
            ok = prov.apagar_mensagem(x, para_todos)
        except Exception:
            log.exception("erro ao apagar a mensagem na conta")
            ok = False
        if ok == APAGAR_PENDENTE:
            wx.CallAfter(lambda: self.fala.falar(
                "Apagada aqui. No celular ficou pendente: abra o WhatsApp no "
                "celular e deixe-o aberto por um minuto. O Aurora Social tenta de "
                "novo sozinho.", interromper=True))
        elif not ok:
            wx.CallAfter(lambda: self.fala.falar(
                "Não consegui apagar a mensagem na conta. Ela foi apagada só "
                "aqui.", interromper=True))

    def _remover_mensagem_local(self, conta_id, conversa_id, mensagem_id):
        limpeza.apagar_mensagem(self.banco, conta_id, conversa_id,
                                mensagem_id)
        self._tirar_da_memoria({(conta_id, conversa_id, mensagem_id)})

    def _ev_mensagem_apagada(self, e):
        """Mensagem apagada no celular: some daqui tambem."""
        aberta = (e.conta_id, e.conversa_id) == self.atual
        self._remover_mensagem_local(e.conta_id, e.conversa_id,
                                     e.mensagem_id)
        if aberta:
            self._avisar_apagada_no_celular(mensagens=1)

    # Exclusoes feitas no celular chegam uma a uma (e, ao abrir, todas as de
    # quando o Aurora Social estava fechado, de uma vez): um aviso so, depois que
    # param de chegar. Pedido do Wesley: ouvia a frase uma vez por exclusao.
    ESPERA_AVISO_APAGADAS_MS = 1500

    def _avisar_apagada_no_celular(self, mensagens=0, conversa=None):
        pend = getattr(self, "_apagadas_pendentes", None)
        if pend is None:
            pend = self._apagadas_pendentes = {"mensagens": 0,
                                               "conversas": []}
            wx.CallLater(self.ESPERA_AVISO_APAGADAS_MS,
                         self._falar_apagadas_no_celular)
        pend["mensagens"] += mensagens
        if conversa:
            pend["conversas"].append(conversa)

    @seguro
    def _falar_apagadas_no_celular(self):
        pend, self._apagadas_pendentes = \
            getattr(self, "_apagadas_pendentes", None), None
        if not pend:
            return
        texto = texto_apagadas_no_celular(pend["mensagens"],
                                          pend["conversas"])
        if texto:
            self.fala.falar(texto, interromper=True)

    def _ev_autores_atualizados(self, e):
        """O servico achou o nome de gente que aparecia sem nome no grupo."""
        for lista in self.cache.values():
            for y in lista:
                if y.conta_id == e.conta_id and y.conversa_id == \
                        e.conversa_id and not y.minha and not y.autor and \
                        y.remetente in e.nomes:
                    y.autor = e.nomes[y.remetente]
        self._quem_cache.clear()
        if self.atual == (e.conta_id, e.conversa_id):
            self._preencher_mensagens()

    def _ev_conversa_apagada(self, e):
        """Conversa apagada no celular: apaga aqui tambem, a menos que ja
        tenha mensagem mais nova que o aviso (ela voltou a ser usada)."""
        conv = self.indice.get((e.conta_id, e.conversa_id))
        if conv is None or (e.data and conv.data > e.data + 5):
            log.info("conversa apagada no celular (%s): ignorada, %s",
                     e.conversa_id, "não está na lista" if conv is None
                     else "tem mensagem mais nova que o aviso")
            return
        self._remover_conversa_local(conv)
        self._avisar_apagada_no_celular(conversa=conv.nome)

    def _ev_conversa_limpa(self, e):
        """Conversa limpa no celular: as mensagens saem daqui tambem (as
        mais novas que o aviso ficam) e a conversa continua na lista, sem
        prévia e sem não lidas."""
        sel = limpeza.selecionar(self.banco, limpeza.Filtros(
            o_que=limpeza.MENSAGENS, conta_id=e.conta_id,
            conversa_id=e.conversa_id,
            manter_favoritas=bool(self.cfg.get("limpar_manter_favoritas"))))
        if e.data:
            sel.itens = [x for x in sel.itens if x[5] <= e.data + 5]
        conv = self.indice.get((e.conta_id, e.conversa_id))
        if conv is not None and not (e.data and conv.data > e.data + 5):
            conv.nao_lidas = 0
            conv.citacoes = 0
        if not sel.quantidade:
            self._refazer_previa((e.conta_id, e.conversa_id))
            self._refazer_lista_logo()
            return
        limpeza.apagar(self.banco, sel)
        self._ao_limpar(sel)
        self._refazer_lista_logo()
        self._avisar_limpa_no_celular(conv.nome if conv else "uma conversa")

    def _avisar_limpa_no_celular(self, nome):
        pend = getattr(self, "_limpas_pendentes", None)
        if pend is None:
            pend = self._limpas_pendentes = []
            wx.CallLater(self.ESPERA_AVISO_APAGADAS_MS,
                         self._falar_limpas_no_celular)
        pend.append(nome)

    @seguro
    def _falar_limpas_no_celular(self):
        nomes, self._limpas_pendentes =             getattr(self, "_limpas_pendentes", None), None
        if not nomes:
            return
        self.fala.falar(
            "A conversa com %s foi limpa no celular e também aqui." %
            nomes[0] if len(nomes) == 1 else
            "%d conversas foram limpas no celular e também aqui." %
            len(nomes), interromper=True)

    def _remover_conversa_local(self, conv):
        chave = conv.chave
        if self.atual == chave:
            self._fechar_conversa()
        for linha in self.banco.todas_midias():
            if (linha[0], linha[1]) == chave:
                try:
                    os.remove(linha[4])
                except OSError:
                    pass
        armazem.apagar_conversa(*chave)
        self.banco.apagar_conversa(chave[0], chave[1], conv.data)
        self.indice.pop(chave, None)
        self.cache.pop(chave, None)
        self.rascunhos.pop(chave, None)
        locais = [k for k in (self.cfg.get("trancadas_locais") or [])
                  if tuple(k) != chave]
        self.cfg.set("trancadas_locais", locais)
        self._montar_tipos()
        self._ordenar()
        self._preencher_conversas()

    def _atualizar_caixa_conta(self):
        """Mantem a caixa de contas em dia: todas, cada servico que tem
        conta e, onde um servico tem mais de uma, cada conta."""
        opcoes = m.opcoes_de_conta(
            [(d["id"], d["servico"], (d.get("nome") or d["id"]) + (
                " (desativada)" if d.get("ativa", True) is False else ""))
             for d in self.cfg.contas()])
        if opcoes == self._opcoes_conta:
            return
        self._opcoes_conta = opcoes
        valores = [v for v, _ in opcoes]
        if self.filtro_conta not in valores:
            self.filtro_conta = m.CONTA_TODAS
        self.cx_conta.Set([r for _, r in opcoes])
        self.cx_conta.SetSelection(valores.index(self.filtro_conta))

    # ------------------------------------------- pastas e listas
    def _atualizar_caixa_pasta(self):
        """A terceira caixa: so aparece quando o filtro de contas aponta para
        uma conta so (conta escolhida, ou servico com uma unica conta) e ela
        tem pastas (Telegram) ou listas (WhatsApp)."""
        cid, pastas, servico = None, [], ""
        motivo = ("Os filtros personalizados estão ativados; a caixa de "
                  "pastas e listas não está na tela.")
        if self.contas is not None:
            ligado = bool(self.cfg.get("listas_do_whatsapp"))
            for d in self.cfg.contas():
                outro = self.contas.provedor(d["id"]) \
                    if d["servico"] == "whatsapp" else None
                if outro is not None and hasattr(outro, "ativar_listas"):
                    outro.ativar_listas(ligado)
        if not self._filtros_em_uso() and self.contas is not None:
            contas = [(d["id"], d["servico"]) for d in self.cfg.contas()]
            cid = pastas_nucleo.conta_unica(self.filtro_conta, contas)
            prov = self.contas.provedor(cid) if cid else None
            servico = dict(contas).get(cid, "")
            if cid is None:
                motivo = ("A caixa de pastas e listas só aparece com uma "
                          "conta escolhida, ou um serviço que tenha uma só "
                          "conta. Escolha uma na caixa de serviço ou conta.")
            elif servico == "whatsapp" and                     not self.cfg.get("listas_do_whatsapp"):
                motivo = ("As listas do WhatsApp estão desligadas. Ligue em "
                          "Configurações, Interface.")
            else:
                motivo = ("Esta conta do %s não tem %s." % (
                    "WhatsApp" if servico == "whatsapp" else "Telegram",
                    "listas" if servico == "whatsapp" else "pastas"))
            if prov is not None:
                pastas = prov.pastas() if hasattr(prov, "pastas") else []
        self._motivo_sem_pasta = motivo
        if not pastas:
            cid = None
        self._conta_pasta = cid
        self._pastas_ids = {i: c for i, _n, c in pastas}
        opcoes = [(pastas_nucleo.TODAS, pastas_nucleo.ROTULO_TODAS.get(
            servico, "Todas"))] + [(i, n) for i, n, _c in pastas]             if pastas else []
        valores = [v for v, _ in opcoes]
        salvo = (self.cfg.get("filtro_pasta") or {}).get(cid, "")             if cid else ""
        self.filtro_pasta = salvo if salvo in valores else ""
        rotulo = pastas_nucleo.ROTULOS.get(servico, "Pasta")
        if opcoes != self._opcoes_pasta:
            self._opcoes_pasta = opcoes
            self.cx_pasta.Set([r for _, r in opcoes])
        if opcoes:
            self.cx_pasta.SetSelection(valores.index(self.filtro_pasta))
        if self.rot_cx_pasta.GetLabel() != rotulo:
            self.rot_cx_pasta.SetLabel(rotulo)
            self.cx_pasta.SetName(rotulo)
        if self.cx_pasta.IsShown() != bool(opcoes):
            self.rot_cx_pasta.Show(bool(opcoes))
            self.cx_pasta.Show(bool(opcoes))
            self.painel.Layout()

    @seguro
    def _ir_pasta(self):
        """Alt+6: leva o foco a caixa de pastas (Telegram) ou listas
        (WhatsApp); sem a caixa na tela, diz por que."""
        self._atualizar_caixa_pasta()
        if self.cx_pasta.IsShown():
            self._ir_para(self.cx_pasta, "")
        else:
            bipe("erro")
            self.fala.falar(self._motivo_sem_pasta, interromper=True)

    def _ao_filtro_pasta(self, evento=None):
        i = self.cx_pasta.GetSelection()
        if 0 <= i < len(self._opcoes_pasta) and self._conta_pasta:
            self._limpar_busca()
            self.filtro_pasta = self._opcoes_pasta[i][0]
            salvas = dict(self.cfg.get("filtro_pasta") or {})
            salvas[self._conta_pasta] = self.filtro_pasta
            self.cfg.set("filtro_pasta", salvas)
            self._aplicar_filtros(falar=False)
            if self.cfg.get("falar_quantas_no_filtro"):
                self.fala.falar("%s, %s" % (
                    self._opcoes_pasta[i][1], self._resumo_filtro()),
                    interromper=True)

    # ------------------------------------------- filtros personalizados
    def _filtros_em_uso(self):
        """Caixa de ativar marcada e pelo menos um filtro criado."""
        return filtros_nucleo.em_uso(self.filtros_pers)

    def _filtro_pers_atual(self):
        if not self._filtros_em_uso():
            return None
        return filtros_nucleo.achar(self.filtros_pers, self.filtro_pers_id)

    def _filtro_pers_vale(self):
        """O filtro personalizado manda na lista. Nas trancadas (codigo
        digitado) valem o tipo e a conta de sempre."""
        return (self._filtro_pers_atual() is not None
                and self.filtro_tipo != "trancadas")

    def _passa_nos_filtros(self, c, favoritas):
        if self._filtro_pers_vale():
            return filtros_nucleo.passa(c, self._filtro_pers_atual(),
                                        self.busca, favoritas)
        if not m.passa_filtro(c, self.filtro_tipo, self.filtro_conta,
                              self.busca, favoritas, self._online_set,
                              self._trancadas_no_online()):
            return False
        if self.filtro_pasta and c.conta_id == self._conta_pasta:
            return pastas_nucleo.passa(c.id, self.filtro_pasta,
                                       self._pastas_ids)
        return True

    def _precisa_das_favoritas(self):
        if self._filtro_pers_vale():
            return filtros_nucleo.usa_favoritas(self._filtro_pers_atual())
        return self.filtro_tipo == "favoritas"

    def _sincronizar_filtros_personalizados(self):
        """Com os filtros em uso, as caixas de servico, conta e tipo saem
        da tela e entra a caixa Filtro (so quando ha mais de um filtro)."""
        em_uso = self._filtros_em_uso()
        lista = self.filtros_pers["lista"] if em_uso else []
        if em_uso:
            atual = filtros_nucleo.achar(self.filtros_pers,
                                         self.filtro_pers_id)
            self.filtro_pers_id = atual["id"]
            nomes = [f["nome"] for f in lista]
            if nomes != [self.cx_filtro.GetString(i)
                         for i in range(self.cx_filtro.GetCount())]:
                self.cx_filtro.Set(nomes)
            self.cx_filtro.SetSelection(
                [f["id"] for f in lista].index(self.filtro_pers_id))
        rot_conta, rot_tipo, rot_filtro = self._rot_filtros
        for parte in (rot_conta, self.cx_conta, rot_tipo, self.cx_tipo):
            parte.Show(not em_uso)
        for parte in (rot_filtro, self.cx_filtro):
            parte.Show(em_uso and len(lista) > 1)
        self.painel.Layout()
        self._atualizar_caixa_pasta()

    def _ao_filtro_pers(self, evento=None):
        i = self.cx_filtro.GetSelection()
        lista = self.filtros_pers["lista"]
        if 0 <= i < len(lista):
            self._limpar_busca()
            self.filtro_pers_id = lista[i]["id"]
            self.cfg.set("filtro_personalizado", self.filtro_pers_id)
            # trocar de filtro tira das trancadas: com os filtros
            # personalizados a caixa de tipos nao esta na tela, e esse era o
            # unico jeito de sair delas
            self._esconder_trancadas(falar=False)
            self._aplicar_filtros(
                falar=bool(self.cfg.get("falar_quantas_no_filtro")))

    def _ir_filtro_conta(self):
        """Alt+4: a caixa de servico ou conta; com filtros personalizados,
        a caixa Filtro (ou, com um so, o nome dele)."""
        if not self._filtros_em_uso():
            self._ir_para(self.cx_conta, "")
        elif len(self.filtros_pers["lista"]) > 1:
            self._ir_para(self.cx_filtro, "")
        else:
            self.fala.falar("Filtro: %s." % self._filtro_pers_atual()["nome"],
                            interromper=True)

    def _ir_filtro_tipo(self):
        if not self._filtros_em_uso():
            self._ir_para(self.cx_tipo, "")
        else:
            self.fala.falar("Os filtros personalizados estão ativados.",
                            interromper=True)

    def _aplicar_filtros_personalizados(self, valor):
        """Veio de Configuracoes, Interface, Filtros."""
        self.filtros_pers = filtros_nucleo.normalizar(valor)
        self.cfg.set("filtros_personalizados", self.filtros_pers)
        self._sincronizar_filtros_personalizados()
        self._ordenar()
        self._preencher_conversas()

    def _resumo_filtro(self):
        n = len(self._chaves_conv)
        if self._filtro_pers_vale():
            return ("Nenhuma conversa" if n == 0 else
                    "1 conversa" if n == 1 else "%d conversas" % n)
        return "%s. %s" % (
            dict(self._opcoes_conta).get(self.filtro_conta, ""),
            "Nenhuma conversa" if n == 0 else
            "1 conversa" if n == 1 else "%d conversas" % n)

    def _conta_discord_da_vista(self):
        """A conta do Discord apontada pelo filtro atual: (id, provedor),
        ou (None, None) quando o filtro não é uma conta só do Discord."""
        if self.contas is None:
            return None, None
        contas = [(d["id"], d["servico"]) for d in self.cfg.contas()]
        cid = pastas_nucleo.conta_unica(self.filtro_conta, contas)
        if not cid or dict(contas).get(cid) != "discord":
            return None, None
        try:
            prov = self.contas.provedor(cid)
        except Exception:
            prov = None
        return cid, prov

    # ------------------------------------------- capacidades do menu por conta
    def _conta_e_servico_da_vista(self):
        """(conta_id, serviço) da conta em foco: a única do filtro de conta
        ou, sem filtro de conta, a da conversa aberta; (None, None) quando
        não dá para saber (filtro 'todas')."""
        if self.contas is None:
            return None, None
        contas = [(d["id"], d["servico"]) for d in self.cfg.contas()]
        cid = pastas_nucleo.conta_unica(self.filtro_conta, contas)
        if not cid and self.atual:
            cid = self.atual[0]
        if not cid:
            return None, None
        return cid, dict(contas).get(cid)

    def _registrar_menu_original(self, menu, itens_por_id):
        """A árvore dos itens de um menu, na ordem em que foram montados:
        [("item", wx.MenuItem, chave) | ("sep", wx.MenuItem, None) |
         ("sub", wx.MenuItem, [itens])]."""
        entradas = []
        for it in menu.GetMenuItems():
            sub = it.GetSubMenu()
            if sub is not None:
                entradas.append(("sub", it,
                                 self._registrar_menu_original(sub,
                                                               itens_por_id)))
            elif it.IsSeparator():
                entradas.append(("sep", it, None))
            else:
                entradas.append(("item", it, itens_por_id.get(it.GetId())))
        return entradas

    def _menu_tem_visivel(self, entradas, permitido):
        for tipo, _it, extra in entradas:
            if tipo == "item" and permitido(extra):
                return True
            if tipo == "sub" and self._menu_tem_visivel(extra, permitido):
                return True
        return False

    def _aplicar_menu(self, menu, entradas, permitido):
        """Tira do menu de verdade os itens não permitidos e recoloca os
        permitidos na ordem original (mesmos objetos: os atalhos e as
        ligações continuam valendo)."""
        for it in list(menu.GetMenuItems()):
            menu.Remove(it)
        pendente = None            # separador aguardando algo depois
        for tipo, it, extra in entradas:
            if tipo == "sub":
                if not self._menu_tem_visivel(extra, permitido):
                    continue
                self._aplicar_menu(it.GetSubMenu(), extra, permitido)
                menu.Append(it)
                pendente = None
            elif tipo == "sep":
                if pendente is None:
                    menu.Append(it)
                    pendente = it
            else:
                if permitido(extra):
                    menu.Append(it)
                    pendente = None
        if pendente is not None:
            menu.Remove(pendente)      # separador sobrando no fim

    def _reavaliar_capacidades_do_menu(self):
        """Recalcula o que fica escondido no menu (chamada logo depois de
        conectar: as capacidades podem ter ficado prontas nesse meio-tempo)."""
        self._menu_capacidade_vista = None
        self._aplicar_capacidades_do_menu()

    def _aplicar_capacidades_do_menu(self):
        """Com a conta do Discord ou do Signal em foco, some do menu o que
        esses serviços não fazem (enquete, status, localização, contatos no
        celular, chamada, busca global etc.); na conta do WhatsApp/Telegram
        volta tudo. Sem conta única ('todas'), o menu fica completo."""
        registro = getattr(self, "_menus_originais", None)
        if not registro:
            return
        cid, servico = self._conta_e_servico_da_vista()
        if getattr(self, "_menu_capacidade_vista", "?") == (cid, servico):
            return
        try:
            prov = self.contas.provedor(cid) if cid and self.contas \
                else None
        except Exception:
            prov = None
        self._menu_capacidade_vista = (cid, servico)
        self._conta_dos_menus = cid
        permitido = lambda chave: item_do_menu_permitido(chave, prov,
                                                         servico)
        for menu, entradas in registro:
            try:
                self._aplicar_menu(menu, entradas, permitido)
            except Exception:
                log.exception("capacidade dos menus")
        log.info("menus: %d itens especiais fora para %s (%s)",
                 sum(1 for ch in CAPACIDADES_DO_MENU if not permitido(ch)),
                 servico or "todas as contas", cid or "-")

    def _rotulo_servidor_discord(self, cid, gid, g):
        """A linha do servidor na árvore: 'Nome (3 não lidas, 2 menções em
        2 canais)'."""
        nao_lidas = 0
        citacoes = 0
        canais_com_mencao = 0
        for canal in g.get("canais") or []:
            conv = self.indice.get((cid, canal["id"]))
            if conv is not None:
                nao_lidas += conv.nao_lidas or 0
                cit = getattr(conv, "citacoes", 0) or 0
                citacoes += cit
                if cit:
                    canais_com_mencao += 1
        rotulo = g.get("nome", "")
        partes = []
        if nao_lidas:
            partes.append("%d não lidas" % nao_lidas)
        if citacoes:
            if canais_com_mencao > 1:
                partes.append("%d menções em %d canais" % (citacoes,
                                                           canais_com_mencao))
            else:
                partes.append("%d %s" % (citacoes,
                                         "menção" if citacoes == 1
                                         else "menções"))
        if partes:
            rotulo += " (%s)" % ", ".join(partes)
        return rotulo

    def _rotulo_canal_discord(self, canal, conv, salas=None):
        """A linha do canal: texto com 'leitura,' quando só leitura, voz com
        pode falar/só ouvir + quantos estão na sala agora, e no fim as não
        lidas e menções."""
        if canal["tipo"] == "texto":
            rotulo = "# %s" % canal["nome"]
            if conv is not None and conv.somente_leitura:
                rotulo = "leitura, %s" % rotulo
        else:
            rotulo = "🔊 %s, %s" % (
                canal["nome"],
                "pode falar" if canal.get("pode_falar") else "só ouvir")
            gente = (salas or {}).get(canal["id"], [])
            if gente:
                rotulo += ", %d %s na sala" % (
                    len(gente), "pessoa" if len(gente) == 1
                    else "pessoas")
        if conv is not None:
            if conv.nao_lidas:
                rotulo += " (%d não lidas" % conv.nao_lidas
                if getattr(conv, "citacoes", 0):
                    rotulo += ", %d %s" % (
                        conv.citacoes, "menção" if conv.citacoes == 1
                        else "menções")
                rotulo += ")"
            elif getattr(conv, "citacoes", 0):
                rotulo += " (%d %s)" % (
                    conv.citacoes, "menção" if conv.citacoes == 1
                    else "menções")
        return rotulo

    def _tic_arvore_discord(self, evt=None):
        """Relógio (4 s): atualiza os rótulos da árvore do Discord — não
        lidas, menções e quem está nas salas de voz."""
        try:
            self._atualizar_rotulos_arvore_discord()
        except Exception:
            pass

    def _atualizar_rotulos_arvore_discord(self):
        """Atualiza NO LUGAR os rótulos da árvore do Discord (não lidas e
        menções), sem refazer a árvore: preserva a seleção e o que está
        expandido. Chamada a cada atualização da lista."""
        arv = getattr(self, "arvore_discord", None)
        if arv is None:
            return
        try:
            if not arv.IsShown():
                return
        except Exception:
            return
        raiz = arv.GetRootItem()
        if not raiz or not raiz.IsOk():
            return
        servidor, cookie = arv.GetFirstChild(raiz)
        while servidor and servidor.IsOk():
            d = arv.GetItemData(servidor)
            if d and d.get("tipo") == "servidor":
                cid = d.get("conta_id")
                gid = d.get("guild_id")
                try:
                    prov = self.contas.provedor(cid)
                except Exception:
                    prov = None
                g = (getattr(prov, "_guilds", {}) or {}).get(gid) \
                    if prov is not None else None
                if g is not None:
                    try:
                        servidor.SetItemText(self._rotulo_servidor_discord(
                            cid, gid, g))
                    except Exception:
                        pass
                    try:
                        salas = prov.quem_esta_na_sala(gid)
                    except Exception:
                        salas = {}
                    canais_por_id = {c["id"]: c for c in g.get("canais") or []}
                    canal_item, c2 = arv.GetFirstChild(servidor)
                    while canal_item and canal_item.IsOk():
                        dc = arv.GetItemData(canal_item)
                        if dc and dc.get("canal"):
                            canal = canais_por_id.get(dc["canal"])
                            if canal is not None:
                                try:
                                    canal_item.SetItemText(
                                        self._rotulo_canal_discord(
                                            canal,
                                            self.indice.get((cid,
                                                             canal["id"])),
                                            salas))
                                except Exception:
                                    pass
                                if canal["tipo"] == "voz":
                                    alvo = [(uid, nome_m) for uid, nome_m
                                            in salas.get(canal["id"], [])]
                                    atuais = []
                                    filho, cf = arv.GetFirstChild(canal_item)
                                    while filho and filho.IsOk():
                                        atuais.append(arv.GetItemText(filho))
                                        filho, cf = arv.GetNextChild(canal_item,
                                                                     cf)
                                    if atuais != [n for _u, n in alvo]:
                                        filhos = []
                                        f = None
                                        cf2 = None
                                        f, cf2 = arv.GetFirstChild(canal_item)
                                        while f and f.IsOk():
                                            filhos.append(f)
                                            f, cf2 = arv.GetNextChild(
                                                canal_item, cf2)
                                        for f in filhos:
                                            arv.Delete(f)
                                        for uid, nome_m in alvo:
                                            novo_f = arv.AppendItem(
                                                canal_item, nome_m)
                                            arv.SetItemData(novo_f, {
                                                "conta_id": cid,
                                                "tipo": "membro",
                                                "user_id": uid,
                                                "guild_id": gid,
                                                "nome": nome_m})
                        canal_item, c2 = arv.GetNextChild(servidor, c2)
            servidor, cookie = arv.GetNextChild(raiz, cookie)
        # ramo das DMs: a conversa com a mensagem mais recente vai para o
        # topo da lista (em tempo real), preservando a seleção
        ramo, cr = arv.GetFirstChild(raiz)
        while ramo and ramo.IsOk():
            dr = arv.GetItemData(ramo)
            if dr and dr.get("tipo") == "dm_ramo":
                cid_dm = dr.get("conta_id")
                filhos = []
                f, cf = arv.GetFirstChild(ramo)
                while f and f.IsOk():
                    filhos.append(f)
                    f, cf = arv.GetNextChild(ramo, cf)
                if len(filhos) > 1:
                    def _data_dm(item):
                        dd = arv.GetItemData(item) or {}
                        c = self.indice.get((cid_dm, dd.get("canal")))
                        return getattr(c, "data", 0) or 0
                    ordenados = sorted(filhos, key=_data_dm, reverse=True)
                    if ordenados != filhos:
                        sel = arv.GetSelection()
                        sel_canal = None
                        if sel and sel.IsOk():
                            sd = arv.GetItemData(sel)
                            if sd and sd.get("tipo") == "dm":
                                sel_canal = sd.get("canal")
                        pares = [(arv.GetItemText(f),
                                  dict(arv.GetItemData(f) or {}))
                                 for f in ordenados]
                        for f in filhos:
                            arv.Delete(f)
                        for rot, dado in pares:
                            novo = arv.AppendItem(ramo, rot)
                            arv.SetItemData(novo, dado)
                            if sel_canal and dado.get("canal") == sel_canal:
                                arv.SelectItem(novo)
                break
            ramo, cr = arv.GetNextChild(raiz, cr)

    def _ferramenta_discord_marcar_lidos(self):
        """Ferramentas: marca como lidas TODAS as conversas do Discord
        (canais dos servidores e DMs) pelo ack-bulk."""
        cid, prov = self._conta_discord_da_vista()
        if prov is None:
            self.fala.falar("Conecte uma conta do Discord primeiro.",
                            interromper=True)
            return
        self.fala.falar("Marcando tudo como lido no Discord...",
                        interromper=True)

        def trabalho():
            try:
                feitos = prov.marcar_tudo_como_lido()
            except Exception:
                log.error("marcar tudo como lido:\n%s",
                          traceback.format_exc())
                feitos = 0
            try:
                prov.atualizar_conversas()
            except Exception:
                pass
            wx.CallAfter(self.fala.falar,
                         "%d canais marcados como lidos." % feitos,
                         interromper=True)
        threading.Thread(target=trabalho, daemon=True,
                         name="discord-marcar-lidos").start()

    def _ferramenta_discord_sair_servidores(self):
        """Ferramentas: escolher (em caixinhas) de quais servidores sair;
        sai em sequência com pausa e atualiza a lista."""
        cid, prov = self._conta_discord_da_vista()
        if prov is None:
            self.fala.falar("Conecte uma conta do Discord primeiro.",
                            interromper=True)
            return
        guilds = sorted((getattr(prov, "_guilds", {}) or {}).items(),
                        key=lambda kv: (kv[1].get("nome") or "").lower())
        if not guilds:
            self.fala.falar("Nenhum servidor encontrado.", interromper=True)
            return
        dlg = wx.Dialog(self, title="Sair de servidores do Discord",
                        size=(520, 560))
        painel = wx.Panel(dlg)
        lay = wx.BoxSizer(wx.VERTICAL)
        lay.Add(wx.StaticText(
            painel, label="Marque os servidores que quer deixar e clique "
            "em Sair dos marcados."), 0, wx.ALL, 10)
        botoes = wx.BoxSizer(wx.HORIZONTAL)
        b_todos = wx.Button(painel, label="Marcar todos")
        b_nenhum = wx.Button(painel, label="Desmarcar todos")
        b_sair = wx.Button(painel, label="Sair dos marcados")
        b_fechar = wx.Button(painel, label="Fechar")
        for b in (b_todos, b_nenhum, b_sair, b_fechar):
            botoes.Add(b, 0, wx.RIGHT, 6)
        lay.Add(botoes, 0, wx.LEFT | wx.BOTTOM, 10)
        caixas = []
        for gid, g in guilds:
            cb = wx.CheckBox(painel, label=g.get("nome") or gid)
            caixas.append((cb, gid, g))
            lay.Add(cb, 0, wx.LEFT | wx.RIGHT | wx.BOTTOM, 8)
        painel.SetSizer(lay)
        b_todos.Bind(wx.EVT_BUTTON, lambda e: [cb.SetValue(True)
                                               for cb, _g, _d in caixas])
        b_nenhum.Bind(wx.EVT_BUTTON, lambda e: [cb.SetValue(False)
                                                for cb, _g, _d in caixas])

        def sair(e):
            marcados = [gid for cb, gid, _g in caixas if cb.GetValue()]
            if not marcados:
                self.fala.falar("Marque pelo menos um servidor.",
                                interromper=True)
                return
            if wx.MessageBox(
                    "Sair de %d servidor(es)?" % len(marcados),
                    "Sair de servidores",
                    wx.YES_NO | wx.NO_DEFAULT | wx.ICON_QUESTION,
                    dlg) != wx.YES:
                return
            dlg.Close()
            self.fala.falar("Saindo de %d servidores..." % len(marcados),
                            interromper=True)

            def trabalho():
                try:
                    feitos = prov.sair_de_servidores(marcados)
                except Exception:
                    log.error("sair de servidores:\n%s",
                              traceback.format_exc())
                    feitos = []
                try:
                    prov.atualizar_conversas()
                except Exception:
                    pass
                wx.CallAfter(self.fala.falar,
                             "Saí de %d servidores." % len(feitos),
                             interromper=True)
            threading.Thread(target=trabalho, daemon=True,
                             name="discord-sair-servidores").start()
        b_sair.Bind(wx.EVT_BUTTON, sair)
        b_fechar.Bind(wx.EVT_BUTTON, lambda e: dlg.Close())
        dlg.Centre()
        try:
            dlg.ShowModal()
        finally:
            dlg.Destroy()

    def _ajustar_vista_discord(self):
        """Com a conta do Discord escolhida, a árvore de servidores e
        canais substitui a lista de conversas (as DMs entram num ramo
        próprio); nos outros filtros, a lista volta. O ramo DM pode pôr a
        lista de conversas de volta (`_vista_discord_manual`)."""
        if not hasattr(self, "arvore_discord"):
            return
        cid, prov = self._conta_discord_da_vista()
        if prov is not None:
            if getattr(self, "_vista_discord_manual", "") == "lista":
                self.arvore_discord.Hide()
                self.botao_perfil_discord.Hide()
                self.lista_conv.Show()
                return
            if not self.arvore_discord.IsShown():
                self.lista_conv.Hide()
                self.arvore_discord.Show()
                self.botao_perfil_discord.Show()
                try:
                    nome_perfil = (prov.meu_perfil() or {}).get("nome", "")
                except Exception:
                    nome_perfil = ""
                self.botao_perfil_discord.SetLabel(
                    "Perfil: %s" % nome_perfil if nome_perfil
                    else "Perfil do Discord")
                self.Layout()
                self.fala.falar("Árvore do Discord.", interromper=True)
            self._popular_arvore_discord(cid, prov)
            return
        if self.arvore_discord.IsShown():
            self.arvore_discord.Hide()
            self.botao_perfil_discord.Hide()
            self.lista_conv.Show()
            self.Layout()

    def _popular_arvore_discord(self, cid, prov):
        """A árvore: um ramo por servidor com os canais, o ramo das
        mensagens diretas e, configurável, o ramo de membros; a contagem de
        não lidas vem da conversa."""
        arv = self.arvore_discord
        arv.DeleteAllItems()
        raiz = arv.AddRoot("Discord")
        guilds = getattr(prov, "_guilds", {}) or {}
        for gid, g in sorted(guilds.items(),
                             key=lambda x: x[1]["nome"].lower()):
            servidor = arv.AppendItem(raiz,
                                      self._rotulo_servidor_discord(cid, gid,
                                                                    g))
            arv.SetItemData(servidor, {"conta_id": cid, "tipo": "servidor",
                                       "guild_id": gid, "nome": g["nome"]})
            try:
                salas = prov.quem_esta_na_sala(gid)
            except Exception:
                salas = {}
            for canal in g["canais"]:
                conv = self.indice.get((cid, canal["id"]))
                item = arv.AppendItem(
                    servidor,
                    self._rotulo_canal_discord(canal, conv, salas))
                arv.SetItemData(item, {"conta_id": cid,
                                       "canal": canal["id"],
                                       "nome": canal["nome"],
                                       "tipo": canal["tipo"],
                                       "guild_id": gid,
                                       "pode_falar":
                                           canal.get("pode_falar", False)})
                if canal["tipo"] == "voz":
                    for uid, nome_m in salas.get(canal["id"], []):
                        filho = arv.AppendItem(item, nome_m)
                        arv.SetItemData(filho, {
                            "conta_id": cid, "tipo": "membro",
                            "user_id": uid, "guild_id": gid,
                            "nome": nome_m})
            if self.cfg.get("discord_mostrar_membros"):
                # a lista de membros NÃO fica na árvore (o dono pediu para
                # tirar): abre pelo menu de aplicações do servidor, numa
                # janela própria com o menu de ações do membro
                pass
        dms = []
        try:
            dms = [c for c in self.banco.conversas(cid)
                   if c.tipo == "privada"]
        except Exception:
            dms = []
        if dms:
            ramo = arv.AppendItem(raiz, "Mensagens diretas")
            arv.SetItemData(ramo, {"conta_id": cid, "tipo": "dm_ramo",
                                   "nome": "Mensagens diretas"})
            for c in sorted(dms, key=lambda x: -x.data):
                rotulo = c.nome
                if c.nao_lidas:
                    rotulo += " (%d)" % c.nao_lidas
                item = arv.AppendItem(ramo, rotulo)
                arv.SetItemData(item, {"conta_id": cid, "canal": c.id,
                                       "nome": c.nome, "tipo": "dm"})
        # tudo recolhido, como o dono pediu: os servidores e as DMs abrem
        # no Enter (ou na seta para a direita), um de cada vez
        try:
            arv.CollapseAll()
        except Exception:
            pass

    def _selecionado_do_arvore_discord(self, evento):
        """A seta andou na árvore: canal de texto abre na hora (a lista de
        mensagens aparece sem precisar clicar); canal de voz só anuncia —
        só o Enter entra."""
        dados = self.arvore_discord.GetItemData(evento.GetItem())
        if dados is None:
            return
        if dados["tipo"] not in ("texto", "dm_ramo", "membro"):
            pode = "pode falar" if dados.get("pode_falar") else "só ouvir"
            self.fala.falar("%s, %s." % (dados["nome"], pode),
                            interromper=True)
            return
        if dados["tipo"] not in ("texto", "dm"):
            if dados["tipo"] == "voz":
                try:
                    prov_sala = self.contas.provedor(dados["conta_id"])
                except Exception:
                    prov_sala = None
                pode = "pode falar" if dados.get("pode_falar") else "só ouvir"
                gente = []
                if prov_sala is not None:
                    try:
                        salas = prov_sala.quem_esta_na_sala(
                            dados.get("guild_id", ""))
                        gente = salas.get(dados["canal"], [])
                    except Exception:
                        gente = []
                if gente:
                    self.fala.falar(
                        "%s, %s, %d na sala: %s." % (
                            dados["nome"], pode, len(gente),
                            ", ".join(n for _, n in gente[:5])),
                        interromper=True)
                else:
                    self.fala.falar("%s, %s, sala vazia." % (
                        dados["nome"], pode), interromper=True)
                return
            self.fala.falar(dados["nome"], interromper=True)
            return
        self._aberta_da_arvore = True
        conv = self.indice.get((dados["conta_id"], dados["canal"]))
        if conv is None:
            try:
                conv = next(c for c in self.banco.conversas(dados["conta_id"])
                            if c.id == dados["canal"])
            except StopIteration:
                return
        self._abrir_conversa(conv)

    def _voltar_a_arvore_discord(self, evento=None):
        """Da lista de conversas de volta à árvore (só com a conta do
        Discord escolhida). Devolve True se voltou."""
        if not hasattr(self, "arvore_discord"):
            return False
        cid, prov = self._conta_discord_da_vista()
        if prov is None:
            return False
        self._vista_discord_manual = ""
        self.lista_conv.Hide()
        self.arvore_discord.Show()
        self.botao_perfil_discord.Show()
        self.Layout()
        self.fala.falar("Árvore do Discord.", interromper=True)
        return True

    def _tecla_conversas_discord(self, evento):
        """Escape na lista de conversas com o Discord escolhido: volta à
        árvore (os outros filtros continuam sem efeito)."""
        if evento.GetKeyCode() == wx.WXK_ESCAPE and \
                self._voltar_a_arvore_discord():
            return
        evento.Skip()

    def _abrir_do_arvore_discord(self, evento):
        """Abriu um canal de texto (ou DM) na árvore: abre a conversa;
        num canal de voz: entra na sala."""
        dados = self.arvore_discord.GetItemData(evento.GetItem())
        if dados is None:
            return
        if dados.get("tipo") == "dm_ramo":
            # o ramo das mensagens diretas volta à lista de conversas
            # padrão (a árvore reaparece ao escolher o Discord de novo
            # na caixa de serviço ou conta)
            self._vista_discord_manual = "lista"
            self.arvore_discord.Hide()
            self.botao_perfil_discord.Hide()
            self.lista_conv.Show()
            self.Layout()
            self.fala.falar("Lista de conversas do Discord. Aperte Escape "
                            "para voltar à árvore.", interromper=True)
            return
        if dados.get("tipo") == "membro":
            self._abrir_dm_discord(dados)
            return
        if dados.get("tipo") == "servidor" or \
                dados.get("tipo") == "categoria":
            try:
                arv = self.arvore_discord
                arv.Expand(dados.get("_item") or arv.GetSelection())
            except Exception:
                pass
            self.fala.falar(dados["nome"], interromper=True)
            return
        if dados.get("canal") is None:
            return
        conta_id = dados["conta_id"]
        if dados["tipo"] == "voz":
            try:
                prov = self.contas.provedor(conta_id)
            except Exception:
                prov = None
            if prov is None:
                return
            if wx.MessageBox("Entrar no canal de voz %s?" % dados["nome"],
                             "Discord", wx.YES_NO | wx.ICON_QUESTION,
                             self) != wx.YES:
                return
            microfone, saida = self._dispositivos_da_chamada()[:2]
            prov.ligar(dados["canal"], microfone, saida)
            return
        conv = self.indice.get((conta_id, dados["canal"]))
        if conv is None:
            try:
                conv = next(c for c in self.banco.conversas(conta_id)
                            if c.id == dados["canal"])
            except StopIteration:
                return
        self._aberta_da_arvore = True
        self._abrir_conversa(conv)

    # ----------------- aplicações do servidor, membros e perfil ----------
    def _menu_do_arvore_discord(self, evento):
        """O menu de aplicações da árvore: ações do servidor, dos membros
        e (no canal) o silenciamento rápido."""
        item = evento.GetItem() if hasattr(evento, "GetItem") else None
        if item is None:
            item = self.arvore_discord.GetSelection()
        if item is None or not item.IsOk():
            return
        dados = self.arvore_discord.GetItemData(item)
        if dados is None:
            return
        tipo = dados.get("tipo")
        if tipo == "servidor":
            self._menu_servidor_discord(dados)
        elif tipo == "membro":
            self._menu_membro_discord(dados)
        elif tipo in ("texto", "dm", "categoria"):
            self._menu_canal_discord(dados)

    def _silenciar_todos_discord(self, dados):
        cid, prov = self._conta_discord_da_vista()
        if prov is None:
            return
        self.fala.falar("Silenciando todos os servidores...", interromper=True)

        def trabalho():
            try:
                feitos = prov.silenciar_todos_os_servidores()
            except Exception:
                log.error("silenciar todos:\n%s", traceback.format_exc())
                feitos = 0
            wx.CallAfter(self.fala.falar, "%d servidores silenciados." % feitos,
                         interromper=True)
        threading.Thread(target=trabalho, daemon=True,
                         name="discord-silenciar-todos").start()

    def _menu_servidor_discord(self, dados):
        """As aplicações do servidor: TODAS as ações permitidas pela conta
        — leitura, notificação, apelido, convite, canal, cargo, edição,
        listas (banidos, convites, auditoria), estatísticas e sair (você
        sai; o servidor não é apagado — e para o dono o item some)."""
        cid, prov = self._conta_discord_da_vista()
        if prov is None:
            return
        gid = dados["guild_id"]
        permissoes = prov.permissoes_do_servidor(gid)
        menu = wx.Menu()
        it = menu.Append(wx.ID_ANY, "Marcar tudo como lido")
        self.Bind(wx.EVT_MENU, seguro(lambda e:
                                      self._ack_servidor_discord(dados)), it)
        try:
            mudo = prov.silenciado_servidor(gid)
        except Exception:
            mudo = False
        rotulo_sil = ("Reativar o som do servidor" if mudo
                      else "Silenciar o servidor")
        it = menu.Append(wx.ID_ANY, rotulo_sil)
        self.Bind(wx.EVT_MENU, seguro(lambda e, s=not mudo:
                                      self._silenciar_servidor_discord(
                                          dados, s)), it)
        sub = wx.Menu()
        try:
            atual = prov.notificacao_servidor(gid)
        except Exception:
            atual = ""
        for nivel, rotulo in (("todas", "Todas as mensagens"),
                              ("mencoes", "Só menções"),
                              ("nenhuma", "Nenhuma")):
            marca = "✓ " if atual == nivel else ""
            it_n = sub.Append(wx.ID_ANY, marca + rotulo)
            self.Bind(wx.EVT_MENU, seguro(
                lambda e, n=nivel: self._notificacao_servidor_discord(
                    dados, n)), it_n)
        menu.AppendSubMenu(sub, "Nível de notificação")
        menu.AppendSeparator()
        if permissoes.get("create_instant_invite"):
            it = menu.Append(wx.ID_ANY, "Criar convite...")
            self.Bind(wx.EVT_MENU, seguro(lambda e:
                                          self._convite_servidor_discord(
                                              dados)), it)
        if permissoes.get("change_nickname"):
            it = menu.Append(wx.ID_ANY, "Definir meu apelido...")
            self.Bind(wx.EVT_MENU, seguro(lambda e:
                                          self._apelido_servidor_discord(
                                              dados)), it)
        menu.AppendSeparator()
        if permissoes.get("manage_channels"):
            it = menu.Append(wx.ID_ANY, "Criar canal...")
            self.Bind(wx.EVT_MENU, seguro(lambda e:
                                          self._criar_canal_discord(dados)),
                      it)
        if permissoes.get("manage_roles"):
            it = menu.Append(wx.ID_ANY, "Criar cargo...")
            self.Bind(wx.EVT_MENU, seguro(lambda e:
                                          self._criar_cargo_discord(dados)),
                      it)
        if permissoes.get("manage_guild"):
            it = menu.Append(wx.ID_ANY, "Editar o servidor...")
            self.Bind(wx.EVT_MENU, seguro(lambda e:
                                          self._editar_servidor_discord(
                                              dados)), it)
            it = menu.Append(wx.ID_ANY, "Convites ativos...")
            self.Bind(wx.EVT_MENU, seguro(lambda e:
                                          self._convites_do_servidor_discord(
                                              dados)), it)
        if permissoes.get("ban_members"):
            it = menu.Append(wx.ID_ANY, "Lista de banidos...")
            self.Bind(wx.EVT_MENU, seguro(lambda e:
                                          self._banidos_do_servidor_discord(
                                              dados)), it)
        if permissoes.get("view_audit_log"):
            it = menu.Append(wx.ID_ANY, "Auditoria...")
            self.Bind(wx.EVT_MENU, seguro(lambda e:
                                          self._auditoria_do_servidor_discord(
                                              dados)), it)
        menu.AppendSeparator()
        if self.cfg.get("discord_mostrar_membros"):
            it = menu.Append(wx.ID_ANY, "Membros do servidor...")
            self.Bind(wx.EVT_MENU, seguro(lambda e:
                                          self._membros_do_servidor_discord(
                                              dados)), it)
        it = menu.Append(wx.ID_ANY, "Estatísticas do servidor...")
        self.Bind(wx.EVT_MENU, seguro(lambda e:
                                      self._estatisticas_do_servidor_discord(
                                          dados)), it)
        if not prov.e_dono_do_servidor(gid):
            it = menu.Append(wx.ID_ANY, "Sair do servidor...")
            self.Bind(wx.EVT_MENU, seguro(lambda e:
                                          self._sair_do_servidor_discord(
                                              dados)), it)
        self.PopupMenu(menu)
        menu.Destroy()

    def _menu_canal_discord(self, dados):
        """O menu do canal: ler, silenciar, fixadas, convite, editar e
        apagar (as duas últimas só com permissão)."""
        cid, prov = self._conta_discord_da_vista()
        if prov is None:
            return
        permissoes = prov.permissoes_do_servidor(
            prov._guild_do_canal(dados["canal"]))
        menu = wx.Menu()
        it = menu.Append(wx.ID_ANY, "Marcar como lido")
        self.Bind(wx.EVT_MENU, seguro(lambda e:
                                      self._ler_canal_discord(dados)), it)
        conv = self.indice.get((cid, dados["canal"]))
        mudo = bool(conv is not None and conv.silenciada())
        rotulo = ("Reativar o som do canal" if mudo
                  else "Silenciar o canal")
        it = menu.Append(wx.ID_ANY, rotulo)
        self.Bind(wx.EVT_MENU, seguro(lambda e: self._silenciar_canal_discord(
            dados, not mudo)), it)
        it = menu.Append(wx.ID_ANY, "Ver as fixadas...")
        self.Bind(wx.EVT_MENU, seguro(lambda e: self._fixadas_canal_discord(
            dados)), it)
        if permissoes.get("create_instant_invite"):
            it = menu.Append(wx.ID_ANY, "Criar convite...")
            self.Bind(wx.EVT_MENU, seguro(lambda e:
                                          self._convite_canal_discord(dados)),
                      it)
        if permissoes.get("manage_channels"):
            it = menu.Append(wx.ID_ANY, "Editar o canal...")
            self.Bind(wx.EVT_MENU, seguro(lambda e:
                                          self._editar_canal_discord(dados)),
                      it)
            it = menu.Append(wx.ID_ANY, "Apagar o canal...")
            self.Bind(wx.EVT_MENU, seguro(lambda e:
                                          self._apagar_canal_discord(dados)),
                      it)
        self.PopupMenu(menu)
        menu.Destroy()

    def _timeout_membro_discord(self, dados, minutos):
        cid, prov = self._conta_discord_da_vista()
        if prov is None:
            return
        if minutos and not wx.MessageBox(
                "Silenciar %s por %d minutos?" % (dados["nome"], minutos),
                "Discord", wx.YES_NO | wx.ICON_QUESTION, self) == wx.YES:
            return
        ok = prov.timeout_do_membro(dados["guild_id"], dados["user_id"],
                                    minutos)
        self.fala.falar("Silêncio aplicado." if ok and minutos else
                        ("Silêncio removido." if ok else
                         "Não consegui mudar o silêncio do membro."),
                        interromper=True)

    def _menu_membro_discord(self, dados, pai=None):
        """O menu do membro: conversa direta, perfil, menção e — só com a
        permissão do servidor — expulsar e banir. O popup aparece na
        janela ativa (a lista de membros, quando é dela que veio)."""
        cid, prov = self._conta_discord_da_vista()
        if prov is None:
            return
        pai = pai or self
        permissoes = prov.permissoes_do_servidor(dados["guild_id"])
        menu = wx.Menu()

        def item(rotulo, tratador):
            """Os itens ficam ligados NO MENU: o popup pode aparecer em
            qualquer janela (a lista de membros, por exemplo) e os eventos
            seguem até aqui."""
            it = menu.Append(wx.ID_ANY, rotulo)
            menu.Bind(wx.EVT_MENU, seguro(lambda e, t=tratador: t()), it)
            return it

        item("Conversa direta", lambda: self._abrir_dm_discord(dados))
        item("Ver o perfil...", lambda: self._perfil_membro_discord(dados))
        item("Mencionar", lambda: self._mencionar_membro_discord(dados))
        if permissoes.get("moderate_members"):
            item("Silenciar por 10 minutos...",
                 lambda: self._timeout_membro_discord(dados, 10))
            item("Silenciar por 1 hora...",
                 lambda: self._timeout_membro_discord(dados, 60))
            item("Remover o silêncio do membro",
                 lambda: self._timeout_membro_discord(dados, 0))
        if permissoes.get("kick_members"):
            item("Expulsar do servidor...",
                 lambda: self._expulsar_do_servidor_discord(dados))
        if permissoes.get("ban_members"):
            item("Banir do servidor...",
                 lambda: self._banir_do_servidor_discord(dados))
        if prov.quem_esta_na_sala(dados["guild_id"]):
            em_sala = any(
                uid == dados["user_id"]
                for gente_sala in prov.quem_esta_na_sala(
                    dados["guild_id"]).values()
                for uid, _nome in gente_sala)
            if em_sala:
                item("Desconectar da sala de voz...",
                     lambda: self._desconectar_da_sala_discord(dados))
        pai.PopupMenu(menu)
        menu.Destroy()

    def _desconectar_da_sala_discord(self, dados):
        cid, prov = self._conta_discord_da_vista()
        if prov is None:
            return
        if wx.MessageBox("Desconectar %s da sala de voz?" % dados["nome"],
                         "Discord", wx.YES_NO | wx.ICON_QUESTION,
                         None) != wx.YES:
            return
        ok = prov.desconectar_da_sala(dados["guild_id"], dados["user_id"])
        self.fala.falar("Desconectei %s da sala." % dados["nome"] if ok
                        else "Não consegui desconectar %s." % dados["nome"],
                        interromper=True)

    def _ack_servidor_discord(self, dados):
        cid, prov = self._conta_discord_da_vista()
        if prov is None:
            return
        ok = prov.marcar_servidor_lido(dados["guild_id"])
        self.fala.falar("Tudo lido." if ok else
                        "Não consegui marcar como lido.", interromper=True)

    def _notificacao_servidor_discord(self, dados, nivel):
        cid, prov = self._conta_discord_da_vista()
        if prov is None:
            return
        ok = prov.definir_notificacao_servidor(dados["guild_id"], nivel)
        rotulos = {"todas": "todas as mensagens", "mencoes": "só menções",
                   "nenhuma": "nenhuma"}
        self.fala.falar("Notificações: %s." % rotulos.get(nivel, nivel)
                        if ok else "Não consegui mudar as notificações.",
                        interromper=True)

    def _convite_servidor_discord(self, dados):
        cid, prov = self._conta_discord_da_vista()
        if prov is None:
            return
        convs = [c for c in (prov._guilds.get(dados["guild_id"], {})
                             or {}).get("canais", [])
                 if c["tipo"] == "texto"]
        if not convs:
            wx.MessageBox("Sem canal de texto para criar o convite.",
                          "Discord", wx.OK | wx.ICON_WARNING, self)
            return
        link = prov.criar_convite(convs[0]["id"])
        if link:
            wx.MessageBox("Convite criado:\n%s" % link, "Discord",
                          wx.OK | wx.ICON_INFORMATION, self)
        else:
            wx.MessageBox("Não consegui criar o convite.", "Discord",
                          wx.OK | wx.ICON_WARNING, self)

    def _apelido_servidor_discord(self, dados):
        cid, prov = self._conta_discord_da_vista()
        if prov is None:
            return
        dialogo = wx.TextEntryDialog(
            self, "Seu apelido no servidor %s:" % dados["nome"], "Apelido",
            "")
        if dialogo.ShowModal() != wx.ID_OK:
            return
        nick = dialogo.GetValue().strip()
        ok = prov.definir_apelido(dados["guild_id"], nick)
        self.fala.falar("Apelido definido." if ok else
                        "Não consegui definir o apelido.", interromper=True)

    def _criar_canal_discord(self, dados):
        cid, prov = self._conta_discord_da_vista()
        if prov is None:
            return
        dlg = wx.Dialog(None, title="Criar canal em %s" % dados["nome"],
                        style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER,
                        size=(520, 560))
        lay = wx.BoxSizer(wx.VERTICAL)
        lay.Add(wx.StaticText(dlg, label="Nome do canal:"), 0, wx.ALL, 8)
        cx_nome = wx.TextCtrl(dlg, name="Nome do canal")
        lay.Add(cx_nome, 0, wx.EXPAND | wx.LEFT | wx.RIGHT, 8)
        lay.Add(wx.StaticText(dlg, label="Tipo do canal:"), 0, wx.ALL, 8)
        tipos = ["Texto", "Voz", "Anúncios", "Palco", "Fórum"]
        ch_tipo = wx.Choice(dlg, choices=tipos, name="Tipo do canal")
        ch_tipo.SetSelection(0)
        lay.Add(ch_tipo, 0, wx.EXPAND | wx.LEFT | wx.RIGHT, 8)
        lay.Add(wx.StaticText(dlg, label="Tópico do canal (opcional):"), 0,
                wx.ALL, 8)
        cx_topico = wx.TextCtrl(dlg, name="Tópico do canal")
        lay.Add(cx_topico, 0, wx.EXPAND | wx.LEFT | wx.RIGHT, 8)
        categorias = ["Sem categoria"] + [
            c["nome"] for c in prov.categorias_do_servidor(
                dados["guild_id"]) or []]
        lay.Add(wx.StaticText(dlg, label="Categoria:"), 0, wx.ALL, 8)
        ch_cat = wx.Choice(dlg, choices=categorias, name="Categoria")
        ch_cat.SetSelection(0)
        lay.Add(ch_cat, 0, wx.EXPAND | wx.LEFT | wx.RIGHT, 8)
        cb_nsfw = wx.CheckBox(dlg, label="Idade restrita (NSFW)")
        lay.Add(cb_nsfw, 0, wx.ALL, 8)
        cb_privado = wx.CheckBox(dlg, label="Privado (só quem tem "
                                 "permissão vê)")
        lay.Add(cb_privado, 0, wx.ALL, 8)
        botoes = wx.BoxSizer(wx.HORIZONTAL)
        b_ok = wx.Button(dlg, label="&Criar o canal")
        b_cancel = wx.Button(dlg, label="&Cancelar")
        botoes.Add(b_ok, 0, wx.RIGHT, 6)
        botoes.Add(b_cancel, 0, wx.RIGHT, 6)
        lay.Add(botoes, 0, wx.ALL, 8)
        dlg.SetSizer(lay)
        cx_nome.SetFocus()

        def confirmar(e=None):
            nome = cx_nome.GetValue().strip()
            if not nome:
                self.fala.falar("Dê um nome ao canal.", interromper=True)
                return
            tipo = ("texto", "voz", "anuncio", "palco",
                    "forum")[ch_tipo.GetSelection()]
            k = ch_cat.GetSelection()
            categoria = None
            if k > 0:
                cats = prov.categorias_do_servidor(dados["guild_id"]) or []
                if k - 1 < len(cats):
                    categoria = cats[k - 1]["id"]
            dlg.Destroy()
            ok = prov.criar_canal_no_servidor(
                dados["guild_id"], nome, tipo, topico=cx_topico.GetValue()
                .strip(), categoria=categoria, nsfw=cb_nsfw.GetValue(),
                privado=cb_privado.GetValue())
            self.fala.falar("Canal criado." if ok else
                            "Não consegui criar o canal.", interromper=True)
            if ok:
                prov.atualizar_conversas()
                self._aplicar_filtros(falar=False)
        b_ok.Bind(wx.EVT_BUTTON, confirmar)
        b_cancel.Bind(wx.EVT_BUTTON, lambda e: dlg.Destroy())
        dlg.Bind(wx.EVT_CHAR_HOOK,
                 lambda e: (confirmar() if e.GetKeyCode() == wx.WXK_RETURN
                            else (dlg.Destroy() if e.GetKeyCode() ==
                                  wx.WXK_ESCAPE else e.Skip())))
        dlg.Show()

    def _criar_cargo_discord(self, dados):
        cid, prov = self._conta_discord_da_vista()
        if prov is None:
            return
        dlg = wx.Dialog(None, title="Criar cargo em %s" % dados["nome"],
                        style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER,
                        size=(520, 620))
        lay = wx.BoxSizer(wx.VERTICAL)
        lay.Add(wx.StaticText(dlg, label="Nome do cargo:"), 0, wx.ALL, 8)
        cx_nome = wx.TextCtrl(dlg, name="Nome do cargo")
        lay.Add(cx_nome, 0, wx.EXPAND | wx.LEFT | wx.RIGHT, 8)
        lay.Add(wx.StaticText(dlg, label="Cor do cargo:"), 0, wx.ALL, 8)
        cores = ["Sem cor (cinza)", "Vermelho", "Laranja", "Amarelo",
                 "Verde", "Azul", "Roxo", "Rosa"]
        ch_cor = wx.Choice(dlg, choices=cores, name="Cor do cargo")
        ch_cor.SetSelection(0)
        lay.Add(ch_cor, 0, wx.EXPAND | wx.LEFT | wx.RIGHT, 8)
        cb_hoist = wx.CheckBox(dlg, label="Aparecer separado dos outros "
                               "membros")
        lay.Add(cb_hoist, 0, wx.ALL, 8)
        cb_mention = wx.CheckBox(dlg, label="Qualquer pessoa pode mencionar "
                                 "este cargo")
        lay.Add(cb_mention, 0, wx.ALL, 8)
        lay.Add(wx.StaticText(dlg, label="Permissões do cargo:"), 0, wx.ALL,
                8)
        PERMS = (("Administrador", "administrator"),
                 ("Gerenciar o servidor", "manage_guild"),
                 ("Gerenciar cargos", "manage_roles"),
                 ("Gerenciar canais", "manage_channels"),
                 ("Gerenciar mensagens", "manage_messages"),
                 ("Expulsar membros", "kick_members"),
                 ("Banir membros", "ban_members"),
                 ("Silenciar membros", "moderate_members"),
                 ("Ver os logs de auditoria", "view_audit_log"),
                 ("Mencionar todos", "mention_everyone"),
                 ("Conectar em salas de voz", "connect"),
                 ("Falar em salas de voz", "speak"),
                 ("Mover membros de sala", "move_members"))
        checks = []
        for rotulo_p, chave in PERMS:
            cb = wx.CheckBox(dlg, label=rotulo_p)
            lay.Add(cb, 0, wx.LEFT | wx.RIGHT, 12)
            checks.append((cb, chave))
        lay.Add(wx.StaticText(dlg, label="Enter no Criar confirma, "
                              "Escape cancela."), 0, wx.ALL, 8)
        botoes = wx.BoxSizer(wx.HORIZONTAL)
        b_ok = wx.Button(dlg, label="&Criar o cargo")
        b_cancel = wx.Button(dlg, label="&Cancelar")
        botoes.Add(b_ok, 0, wx.RIGHT, 6)
        botoes.Add(b_cancel, 0, wx.RIGHT, 6)
        lay.Add(botoes, 0, wx.ALL, 8)
        dlg.SetSizer(lay)
        cx_nome.SetFocus()

        def confirmar(e=None):
            nome = cx_nome.GetValue().strip()
            if not nome:
                self.fala.falar("Dê um nome ao cargo.", interromper=True)
                return
            cor = (None, "#ED4245", "#EE7F2D", "#FEE75C", "#57F287",
                   "#5865F2", "#EB459E", "#F47FFF")[ch_cor.GetSelection()]
            permissoes_novas = {k for cb, k in checks if cb.GetValue()}
            dlg.Destroy()
            ok = prov.criar_cargo_no_servidor(
                dados["guild_id"], nome, cor=cor,
                hoist=cb_hoist.GetValue(), mentionable=cb_mention.GetValue(),
                permissoes=permissoes_novas)
            self.fala.falar("Cargo criado." if ok else
                            "Não consegui criar o cargo.", interromper=True)
        b_ok.Bind(wx.EVT_BUTTON, confirmar)
        b_cancel.Bind(wx.EVT_BUTTON, lambda e: dlg.Destroy())
        dlg.Bind(wx.EVT_CHAR_HOOK,
                 lambda e: (confirmar() if e.GetKeyCode() == wx.WXK_RETURN
                            else (dlg.Destroy() if e.GetKeyCode() ==
                                  wx.WXK_ESCAPE else e.Skip())))
        dlg.Show()

    def _editar_servidor_discord(self, dados):
        cid, prov = self._conta_discord_da_vista()
        if prov is None:
            return
        guild = prov._guild_obj(dados["guild_id"])
        dlg = wx.Dialog(None, title="Editar o servidor %s" % dados["nome"],
                        style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER,
                        size=(520, 480))
        lay = wx.BoxSizer(wx.VERTICAL)
        lay.Add(wx.StaticText(dlg, label="Nome do servidor:"), 0, wx.ALL, 8)
        cx_nome = wx.TextCtrl(dlg, value=dados["nome"],
                              name="Nome do servidor")
        lay.Add(cx_nome, 0, wx.EXPAND | wx.LEFT | wx.RIGHT, 8)
        lay.Add(wx.StaticText(dlg, label="Descrição do servidor:"), 0,
                wx.ALL, 8)
        cx_desc = wx.TextCtrl(dlg, value=getattr(guild, "description", "")
                              or "", name="Descrição do servidor")
        lay.Add(cx_desc, 0, wx.EXPAND | wx.LEFT | wx.RIGHT, 8)
        lay.Add(wx.StaticText(dlg, label="Nível de verificação (para "
                              "entrar):"), 0, wx.ALL, 8)
        verificacoes = ["Nenhuma", "Precisa ter conta há 5 minutos",
                        "Precisa estar no servidor há 10 minutos",
                        "Precisa ter celular verificado",
                        "Precisa ter celular e e-mail verificados"]
        ch_ver = wx.Choice(dlg, choices=verificacoes,
                           name="Nível de verificação")
        try:
            ch_ver.SetSelection(int(getattr(guild, "verification_level", 0)
                                    or 0))
        except Exception:
            ch_ver.SetSelection(0)
        lay.Add(ch_ver, 0, wx.EXPAND | wx.LEFT | wx.RIGHT, 8)
        lay.Add(wx.StaticText(dlg, label="Filtro de conteúdo explícito:"),
                0, wx.ALL, 8)
        filtros = ["Não verificar mensagens",
                   "Verificar mensagens de quem não tem cargo",
                   "Verificar as mensagens de todo mundo"]
        ch_filtro = wx.Choice(dlg, choices=filtros,
                              name="Filtro de conteúdo")
        try:
            ch_filtro.SetSelection(int(getattr(guild,
                                               "explicit_content_filter", 0)
                                       or 0))
        except Exception:
            ch_filtro.SetSelection(0)
        lay.Add(ch_filtro, 0, wx.EXPAND | wx.LEFT | wx.RIGHT, 8)
        botoes = wx.BoxSizer(wx.HORIZONTAL)
        b_ok = wx.Button(dlg, label="&Salvar")
        b_cancel = wx.Button(dlg, label="&Cancelar")
        botoes.Add(b_ok, 0, wx.RIGHT, 6)
        botoes.Add(b_cancel, 0, wx.RIGHT, 6)
        lay.Add(botoes, 0, wx.ALL, 8)
        dlg.SetSizer(lay)
        cx_nome.SetFocus()

        def confirmar(e=None):
            nome = cx_nome.GetValue().strip()
            descricao = cx_desc.GetValue().strip()
            if not nome:
                self.fala.falar("O servidor precisa de um nome.",
                                interromper=True)
                return
            dlg.Destroy()
            ok = prov.editar_servidor(
                dados["guild_id"], nome=nome, descricao=descricao,
                verificacao=ch_ver.GetSelection(),
                filtro_conteudo=ch_filtro.GetSelection())
            self.fala.falar("Servidor editado." if ok else
                            "Não consegui editar o servidor.",
                            interromper=True)
            if ok:
                prov.atualizar_conversas()
                self._aplicar_filtros(falar=False)
        b_ok.Bind(wx.EVT_BUTTON, confirmar)
        b_cancel.Bind(wx.EVT_BUTTON, lambda e: dlg.Destroy())
        dlg.Bind(wx.EVT_CHAR_HOOK,
                 lambda e: (confirmar() if e.GetKeyCode() == wx.WXK_RETURN
                            else (dlg.Destroy() if e.GetKeyCode() ==
                                  wx.WXK_ESCAPE else e.Skip())))
        dlg.Show()

    def _convites_do_servidor_discord(self, dados):
        cid, prov = self._conta_discord_da_vista()
        if prov is None:
            return
        convites = prov.convites_do_servidor(dados["guild_id"])
        if convites is None:
            wx.MessageBox("Não consegui ler os convites.", "Discord",
                          wx.OK | wx.ICON_WARNING, self)
            return
        linhas = ["Convites ativos em %s" % dados["nome"], ""]
        if not convites:
            linhas.append("(nenhum convite ativo)")
        for i in convites:
            linhas.append("https://discord.gg/%s — canal %s, usos %s"
                          % (i["codigo"], i["canal"], i["usos"]))
        self._caixa_de_leitura_discord("Convites do servidor", linhas)

    def _banidos_do_servidor_discord(self, dados):
        cid, prov = self._conta_discord_da_vista()
        if prov is None:
            return
        banidos = prov.banidos_do_servidor(dados["guild_id"])
        if banidos is None:
            wx.MessageBox("Não consegui ler os banidos.", "Discord",
                          wx.OK | wx.ICON_WARNING, self)
            return
        linhas = ["Banidos de %s" % dados["nome"], ""]
        if not banidos:
            linhas.append("(nenhum banido)")
        for b in banidos:
            linhas.append("%s (%s)%s" % (
                b["nome"], b["id"],
                " — %s" % b["motivo"] if b["motivo"] else ""))
        self._caixa_de_leitura_discord("Banidos do servidor", linhas)

    def _auditoria_do_servidor_discord(self, dados):
        cid, prov = self._conta_discord_da_vista()
        if prov is None:
            return
        eventos = prov.auditoria_do_servidor(dados["guild_id"])
        if eventos is None:
            wx.MessageBox("Não consegui ler a auditoria.", "Discord",
                          wx.OK | wx.ICON_WARNING, self)
            return
        if not eventos:
            wx.MessageBox("(sem eventos na auditoria)", "Discord",
                          wx.OK | wx.ICON_INFORMATION, self)
            return
        itens = []
        for e in eventos:
            linha_e = "%s — por %s" % (e["acao"], e["quem"] or "?")
            if e["alvo"] and e["alvo"] != "None":
                linha_e += ", alvo %s" % e["alvo"]
            if e.get("mudancas"):
                linha_e += " (%s)" % e["mudancas"]
            if e.get("motivo"):
                linha_e += " — motivo: %s" % e["motivo"]
            itens.append(linha_e)
        self._lista_de_leitura_discord(
            "Auditoria de %s (%d mais recentes)" % (dados["nome"],
                                                    len(itens)), itens)

    def _lista_de_leitura_discord(self, titulo, itens):
        """Uma LISTA navegável (setas falam cada item, Escape fecha) para
        as leituras longas do Discord: auditoria, banidos, convites."""
        dlg = wx.Dialog(None, title=titulo,
                        style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER,
                        size=(560, 540))
        lay = wx.BoxSizer(wx.VERTICAL)
        lay.Add(wx.StaticText(dlg, label="Setas navegam a lista, Escape "
                              "fecha."), 0, wx.ALL, 10)
        caixa = wx.ListBox(dlg, choices=[], style=wx.LB_NEEDED_SB,
                           name=titulo)
        for item in itens:
            caixa.Append(item)
        lay.Add(caixa, 1, wx.EXPAND | wx.LEFT | wx.RIGHT | wx.BOTTOM, 10)
        dlg.SetSizer(lay)
        dlg.Bind(wx.EVT_CHAR_HOOK,
                 lambda e: (dlg.Close() if e.GetKeyCode() == wx.WXK_ESCAPE
                            else e.Skip()))
        dlg.Show()
        caixa.SetFocus()

    def _membros_do_servidor_discord(self, dados):
        """A lista de membros do servidor numa janela PRÓPRIA e interativa:
        setas navegam, Enter abre a conversa direta e aplicações (ou o
        botão direito) abre o menu de ações do membro."""
        cid, prov = self._conta_discord_da_vista()
        if prov is None:
            return
        membros = prov.membros_do_servidor(dados["guild_id"]) or []
        self._dados_janela_membros = {"nome": dados["nome"],
                                      "guild_id": dados["guild_id"]}
        if not membros:
            self.fala.falar("Nenhum membro recebido do gateway ainda.",
                            interromper=True)
            return
        existente = getattr(self, "_janela_membros_discord", None)
        if existente is not None:
            try:
                existente.Destroy()
            except Exception:
                pass
        dlg = wx.Dialog(None, title="Membros de %s (%d)"
                        % (dados["nome"], len(membros)),
                        style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER,
                        size=(480, 560))
        lay = wx.BoxSizer(wx.VERTICAL)
        lay.Add(wx.StaticText(dlg, label="Setas navegam, Enter abre a "
                              "conversa direta, aplicações abre as ações "
                              "do membro, Escape fecha."), 0, wx.ALL, 10)
        botoes = wx.BoxSizer(wx.HORIZONTAL)

        def refiltrar(modo):
            caixa.Clear()
            visiveis.clear()
            for mem in membros:
                online = mem.get("status", "") in ("online", "dnd", "idle")
                if modo == "online" and not online:
                    continue
                if modo == "offline" and online:
                    continue
                rotulo_m = mem["nome"]
                if mem.get("cargo"):
                    rotulo_m = "%s: %s" % (mem["cargo"], rotulo_m)
                if mem.get("bot"):
                    rotulo_m += " [bot]"
                caixa.Append(rotulo_m)
                visiveis.append(mem)
            caixa.SetSelection(0)

        visiveis = []
        for rotulo_b, modo in (("Todos", "todos"), ("Somente online",
                                                    "online"),
                               ("Somente offline", "offline")):
            b = wx.Button(dlg, label=rotulo_b)
            botoes.Add(b, 0, wx.RIGHT, 6)
            b.Bind(wx.EVT_BUTTON, lambda e, m=modo: refiltrar(m))
        b_fechar = wx.Button(dlg, label="Fechar")
        b_fechar.Bind(wx.EVT_BUTTON, lambda e: dlg.Close())
        botoes.Add(b_fechar, 0, wx.RIGHT, 6)
        lay.Add(botoes, 0, wx.LEFT | wx.BOTTOM, 10)
        caixa = wx.ListBox(dlg, choices=[], style=wx.LB_NEEDED_SB,
                           name="Membros do servidor")
        lay.Add(caixa, 1, wx.EXPAND | wx.LEFT | wx.RIGHT | wx.BOTTOM, 10)
        dlg.SetSizer(lay)
        self._janela_membros_discord = dlg

        def membro_selecionado():
            k = caixa.GetSelection()
            if k == wx.NOT_FOUND or k >= len(visiveis):
                return None
            mem = visiveis[k]
            return {"conta_id": cid, "tipo": "membro",
                    "user_id": mem["id"], "guild_id": dados["guild_id"],
                    "nome": mem["nome"]}

        def abrir_dm(e=None):
            m = membro_selecionado()
            if m is None:
                self.fala.falar("Escolha um membro primeiro.",
                                interromper=True)
                return
            self.fala.falar("Abrindo a conversa direta com %s." % m["nome"],
                            interromper=True)
            self._abrir_dm_discord(m)
        dlg.Bind(wx.EVT_CHAR_HOOK,
                 lambda e: (abrir_dm() if e.GetKeyCode() == wx.WXK_RETURN
                            else (dlg.Close() if e.GetKeyCode() ==
                                  wx.WXK_ESCAPE else e.Skip())))
        caixa.Bind(wx.EVT_LISTBOX_DCLICK, abrir_dm)
        caixa.Bind(wx.EVT_CONTEXT_MENU,
                   lambda e: (lambda m: self._menu_membro_discord(m, pai=caixa)
                              if m is not None else
                              self.fala.falar("Escolha um membro primeiro.",
                                              interromper=True))(
                                  membro_selecionado()))
        refiltrar("todos")
        dlg.Show()
        caixa.SetFocus()

    def _ler_canal_discord(self, dados):
        cid, prov = self._conta_discord_da_vista()
        if prov is None:
            return
        prov.marcar_como_lida(dados["canal"])
        conv = self.indice.get((cid, dados["canal"]))
        if conv is not None:
            conv.nao_lidas = 0
            self.banco.salvar_conversas([conv])
        self._aplicar_filtros(falar=False)

    def _fixadas_canal_discord(self, dados):
        cid, prov = self._conta_discord_da_vista()
        if prov is None:
            return
        fixadas = prov.fixadas_do_canal(dados["canal"])
        if fixadas is None:
            wx.MessageBox("Não consegui ler as mensagens fixadas.",
                          "Discord", wx.OK | wx.ICON_WARNING, self)
            return
        linhas = ["Mensagens fixadas em %s" % dados["nome"], ""]
        if not fixadas:
            linhas.append("(nenhuma fixada)")
        for mid, autor, texto in fixadas:
            linhas.append("%s: %s" % (autor or "?",
                                      texto or "(mídia)"))
        self._caixa_de_leitura_discord("Fixadas — %s" % dados["nome"],
                                       linhas)

    def _convite_canal_discord(self, dados):
        cid, prov = self._conta_discord_da_vista()
        if prov is None:
            return
        dlg = wx.SingleChoiceDialog(
            self, "Convite para %s: quanto tempo vale?" % dados["nome"],
            "Criar convite",
            ["30 minutos", "1 hora", "6 horas", "1 dia", "7 dias",
             "Nunca expira"])
        if dlg.ShowModal() != wx.ID_OK:
            return
        max_age = (1800, 3600, 21600, 86400, 604800,
                   0)[dlg.GetSelection()]
        dlg.Destroy()
        dlg = wx.SingleChoiceDialog(
            self, "Quantos usos o convite aceita?", "Criar convite",
            ["1 uso", "5 usos", "10 usos", "25 usos", "100 usos",
             "Ilimitado"])
        if dlg.ShowModal() != wx.ID_OK:
            return
        max_uses = (1, 5, 10, 25, 100, 0)[dlg.GetSelection()]
        dlg.Destroy()
        temporario = wx.MessageBox(
            "Quem entrar por este convite é expulso do servidor quando "
            "sair (entrada temporária)?", "Criar convite",
            wx.YES_NO | wx.ICON_QUESTION, self) == wx.YES
        link = prov.criar_convite(dados["canal"], max_age=max_age,
                                  max_uses=max_uses, temporary=temporario)
        if link:
            wx.MessageBox("Convite criado:\n%s" % link, "Discord",
                          wx.OK | wx.ICON_INFORMATION, self)
        else:
            wx.MessageBox("Não consegui criar o convite.", "Discord",
                          wx.OK | wx.ICON_WARNING, self)

    def _editar_canal_discord(self, dados):
        cid, prov = self._conta_discord_da_vista()
        if prov is None:
            return
        dialogo = wx.TextEntryDialog(
            self, "Novo nome do canal:", "Editar o canal", dados["nome"])
        if dialogo.ShowModal() != wx.ID_OK:
            return
        nome = dialogo.GetValue().strip()
        if not nome:
            return
        ok = prov.editar_canal(dados["canal"], nome)
        self.fala.falar("Canal editado." if ok else
                        "Não consegui editar o canal.", interromper=True)
        if ok:
            prov.atualizar_conversas()
            self._aplicar_filtros(falar=False)

    def _apagar_canal_discord(self, dados):
        if wx.MessageBox("Apagar o canal %s? Esta ação não se desfaz."
                         % dados["nome"], "Discord", wx.YES_NO
                         | wx.ICON_WARNING, self) != wx.YES:
            return
        cid, prov = self._conta_discord_da_vista()
        if prov is None:
            return
        ok = prov.apagar_canal(dados["canal"])
        self.fala.falar("Canal apagado." if ok else
                        "Não consegui apagar o canal.", interromper=True)
        if ok:
            prov.atualizar_conversas()
            self._aplicar_filtros(falar=False)

    def _perfil_membro_discord(self, dados):
        cid, prov = self._conta_discord_da_vista()
        if prov is None:
            return
        perfil = prov.perfil_do_membro(dados["guild_id"], dados["user_id"])
        if perfil is None:
            wx.MessageBox("Não consegui ler o perfil do membro.", "Discord",
                          wx.OK | wx.ICON_WARNING, self)
            return
        linhas = ["Perfil de %s" % perfil["nome"], ""]
        for rotulo, chave in (("Nome", "nome"), ("Id", "id"),
                              ("Cargos", "cargos"),
                              ("Entrou em", "entrou_em"),
                              ("Bot", "bot")):
            if perfil.get(chave) not in (None, ""):
                linhas.append("%s: %s" % (rotulo, perfil[chave]))
        self._caixa_de_leitura_discord("Perfil do membro", linhas)

    def _mencionar_membro_discord(self, dados):
        """Mencionar: vai para o PRINCIPAL canal de texto do servidor
        (o primeiro onde a conta pode escrever) e põe a menção <@id> na
        caixa, pronta para enviar."""
        cid, prov = self._conta_discord_da_vista()
        if prov is None:
            return
        guilds = getattr(prov, "_guilds", {}) or {}
        g = guilds.get(dados["guild_id"]) or {}
        alvo = None
        for canal in g.get("canais") or []:
            if canal["tipo"] == "texto" and canal.get("posso_enviar", True):
                alvo = canal
                break
        if alvo is None:
            for canal in g.get("canais") or []:
                if canal["tipo"] == "texto":
                    alvo = canal
                    break
        if alvo is None:
            self.fala.falar("Este servidor não tem canal de texto.",
                            interromper=True)
            return
        conv = self.indice.get((cid, alvo["id"]))
        if conv is None:
            try:
                conv = next(c for c in self.banco.conversas(cid)
                            if c.id == alvo["id"])
            except StopIteration:
                conv = None
        if conv is None:
            self.fala.falar("Não achei a conversa de #%s." % alvo["nome"],
                            interromper=True)
            return
        self._abrir_conversa(conv)
        # o nome como o Discord mostraria ("@fulano"), não o <@id> cru
        nome_men = (dados.get("nome") or "").strip()
        self.caixa.AppendText(("@%s " % nome_men) if nome_men else "")
        self.caixa.SetFocus()
        self.fala.falar("Menção de %s na caixa de #%s." % (dados["nome"],
                                                           alvo["nome"]),
                        interromper=True)

    def _silenciar_servidor_discord(self, dados, silenciar):
        cid, prov = self._conta_discord_da_vista()
        if prov is None:
            return
        ok = prov.silenciar_servidor(dados["guild_id"], silenciar)
        self.fala.falar("Servidor %s." % ("silenciado" if ok and silenciar
                                          else "com o som reativado" if ok
                                          else "sem mudança"), interromper=True)
        self._aplicar_filtros(falar=False)

    def _silenciar_canal_discord(self, dados, silenciar):
        cid, prov = self._conta_discord_da_vista()
        if prov is None:
            return
        ok = prov.silenciar_conversa(dados["canal"], silenciar, 0)
        conv = self.indice.get((cid, dados["canal"]))
        if conv is not None:
            conv.silenciada_ate = (-1.0 if silenciar else 0.0)
            self.banco.salvar_conversas([conv])
        self.fala.falar("Canal %s." % ("silenciado" if ok and silenciar
                                       else "com o som reativado" if ok
                                       else "sem mudança no Discord; ficou "
                                       "só no Aurora Social"),
                        interromper=True)
        self._aplicar_filtros(falar=False)

    def _estatisticas_do_servidor_discord(self, dados):
        cid, prov = self._conta_discord_da_vista()
        if prov is None:
            return
        st = prov.estatisticas_do_servidor(dados["guild_id"])
        if st is None:
            wx.MessageBox("Não consegui ler as estatísticas do servidor.",
                          "Discord", wx.OK | wx.ICON_WARNING, self)
            return
        linhas = ["Estatísticas de %s" % st["nome"], ""]
        for rotulo, chave in (("Membros", "membros"),
                              ("Canais de texto", "canais_texto"),
                              ("Canais de voz", "canais_voz"),
                              ("Cargos", "cargos"), ("Dono", "dono"),
                              ("Criado em", "criado_em"),
                              ("Descrição", "descricao")):
            if st.get(chave) not in (None, ""):
                linhas.append("%s: %s" % (rotulo, st[chave]))
        self._caixa_de_leitura_discord(
            "Estatísticas — %s" % st["nome"], linhas)

    def _sair_do_servidor_discord(self, dados):
        if wx.MessageBox("Sair do servidor %s? Esta ação não se desfaz."
                         % dados["nome"], "Discord", wx.YES_NO
                         | wx.ICON_WARNING, self) != wx.YES:
            return
        cid, prov = self._conta_discord_da_vista()
        if prov is None:
            return
        ok = prov.sair_do_servidor(dados["guild_id"])
        self.fala.falar("Saí do servidor." if ok else
                        "Não consegui sair do servidor.", interromper=True)
        if ok:
            try:
                prov.atualizar_conversas()
            except Exception:
                log.exception("erro ao recarregar após sair")
            self._aplicar_filtros(falar=False)

    def _abrir_dm_discord(self, dados):
        """Abre (ou acha) a conversa direta com o membro."""
        cid, prov = self._conta_discord_da_vista()
        if prov is None:
            return
        ok, conv_id, nome = prov.abrir_dm_com(dados["user_id"])
        if not ok:
            self.fala.falar("Não consegui abrir a conversa direta com %s."
                            % dados["nome"], interromper=True)
            return
        conv = self.indice.get((cid, conv_id))
        if conv is None:
            try:
                conv = next(c for c in self.banco.conversas(cid)
                            if c.id == conv_id)
            except StopIteration:
                from aurora_social.nucleo import modelos
                conv = modelos.Conversa(conta_id=cid, id=conv_id, nome=nome,
                                        servico="discord", tipo="privada")
                self.indice[(cid, conv_id)] = conv
        self._abrir_conversa(conv)

    def _expulsar_do_servidor_discord(self, dados):
        cid, prov = self._conta_discord_da_vista()
        if prov is None:
            return
        if wx.MessageBox("Expulsar %s do servidor %s?" % (dados["nome"],
                                                          dados.get("guild",
                                                                    "")),
                         "Discord", wx.YES_NO | wx.ICON_WARNING,
                         None) != wx.YES:
            return
        ok = prov.expulsar_do_servidor(dados["guild_id"], dados["user_id"])
        self.fala.falar("Expulsei %s." % dados["nome"] if ok else
                        "Não consegui expulsar %s." % dados["nome"],
                        interromper=True)
        if ok:
            self._reabrir_membros_discord(dados)

    def _banir_do_servidor_discord(self, dados):
        cid, prov = self._conta_discord_da_vista()
        if prov is None:
            return
        if wx.MessageBox("Banir %s do servidor? Esta ação é permanente."
                         % dados["nome"], "Discord", wx.YES_NO
                         | wx.ICON_WARNING, None) != wx.YES:
            return
        ok = prov.banir_do_servidor(dados["guild_id"], dados["user_id"])
        self.fala.falar("Bani %s." % dados["nome"] if ok else
                        "Não consegui banir %s." % dados["nome"],
                        interromper=True)
        if ok:
            self._reabrir_membros_discord(dados)

    def _reabrir_membros_discord(self, dados):
        """A lista de membros aberta se refaz na hora depois de expulsar/
        banir (sem F5): o provedor já tirou o membro do cache."""
        dlg = getattr(self, "_janela_membros_discord", None)
        if dlg is None:
            return
        servidor = getattr(self, "_dados_janela_membros", None) or dados
        try:
            dlg.Destroy()
        except Exception:
            pass
        self._membros_do_servidor_discord(servidor)

    def _perfil_discord(self, evento=None):
        """A caixa de leitura do perfil da conta do Discord: as informações
        estruturadas e o estado das configurações do Discord."""
        cid, prov = self._conta_discord_da_vista()
        if prov is None:
            return
        try:
            perfil = prov.meu_perfil() or {}
        except Exception:
            perfil = {}
        linhas = ["Perfil da conta do Discord", ""]
        for rotulo, chave in (("Nome", "nome"), ("Usuário", "usuario"),
                              ("Id", "id"), ("Criado em", "criado_em"),
                              ("Servidores", "servidores"),
                              ("Canais de texto", "canais_texto"),
                              ("Mensagens diretas", "conversas_diretas")):
            if perfil.get(chave) not in (None, ""):
                linhas.append("%s: %s" % (rotulo, perfil[chave]))
        linhas.append("")
        linhas.append("Configurações do Discord")
        linhas.append("(Ferramentas > Configurações > Discord)")
        for chave, rotulo in (("discord_sincronizar_lidas",
                               "Sincronizar as não lidas"),
                              ("discord_sincronizar_silenciados",
                               "Puxar os silenciados"),
                              ("discord_mostrar_membros",
                               "Mostrar a lista de membros")):
            linhas.append("%s: %s" % (rotulo,
                                      "sim" if self.cfg.get(chave)
                                      else "não"))
        self._caixa_de_leitura_discord("Perfil do Discord", linhas)

    def _caixa_de_leitura_discord(self, titulo, linhas):
        """A caixa somente leitura (perfil, estatísticas): o texto inteiro
        numa caixa que o leitor de tela lê como campo só de leitura."""
        dlg = wx.Dialog(self, title=titulo, size=(560, 480))
        painel = wx.Panel(dlg)
        sizer = wx.BoxSizer(wx.VERTICAL)
        caixa = wx.TextCtrl(painel, size=(-1, 400),
                            style=wx.TE_MULTILINE | wx.TE_READONLY)
        caixa.SetValue("\n".join(linhas))
        sizer.Add(caixa, 1, wx.EXPAND | wx.ALL, 10)
        fechar = wx.Button(painel, wx.ID_OK, "Fechar")
        fechar.SetDefault()
        fechar.Bind(wx.EVT_BUTTON, lambda e: dlg.EndModal(wx.ID_OK))
        sizer.Add(fechar, 0, wx.ALIGN_RIGHT | wx.ALL, 8)
        painel.SetSizer(sizer)
        dlg.ShowModal()
        dlg.Destroy()

    def _aplicar_filtros(self, falar=True):
        self._ordenar()
        self._preencher_conversas()
        self._ajustar_vista_discord()
        self._ajustar_vista_teams()
        self._ajustar_vista_meet()
        if self._online_atual():
            # pergunta ao WhatsApp quem esta online: fala o andamento e, no
            # fim, "Lista atualizada: N contatos online"
            self._verificar_online(falar=falar)
            return
        if falar:
            nome = (self._filtro_pers_atual()["nome"]
                    if self._filtro_pers_vale()
                    else dict(m.FILTROS_TIPO)[self.filtro_tipo])
            self.fala.falar("%s, %s" % (nome, self._resumo_filtro()),
                            interromper=True)

    def _limpar_busca(self):
        """Esvazia o campo de busca de conversas. False se ja estava vazio
        (o Esc entao nao tem mais o que fazer); a lista nao e refeita aqui."""
        if not self.busca and not self.campo_busca.GetValue():
            return False
        self._buscando = True
        try:
            self.campo_busca.SetValue("")
        finally:
            self._buscando = False
        self.busca = ""
        return True

    def _ao_filtro_conta(self, evento=None):
        i = self.cx_conta.GetSelection()
        if 0 <= i < len(self._opcoes_conta):
            self._limpar_busca()
            self.filtro_conta = self._opcoes_conta[i][0]
            self.cfg.set("filtro_conta", self.filtro_conta)
            self._aplicar_filtros(
                falar=bool(self.cfg.get("falar_quantas_no_filtro")))
            self._aplicar_capacidades_do_menu()

    def _ao_filtro_tipo(self, evento=None):
        i = self.cx_tipo.GetSelection()
        if 0 <= i < len(self._tipos_atuais):
            self._limpar_busca()
            self.filtro_tipo = self._tipos_atuais[i][0]
            self._guardar_filtro_tipo()
            self._esconder_se_saiu_das_trancadas()
            self._aplicar_filtros(
                falar=bool(self.cfg.get("falar_quantas_no_filtro")))

    def _ir_para_tipo(self, valor):
        """Escolhe o tipo direto e leva o foco para a lista de conversas."""
        if self._filtros_em_uso():
            self.fala.falar("Os filtros personalizados estão ativados. Use "
                            "a caixa Filtro.", interromper=True)
            return
        if valor not in dict(self._tipos_atuais):
            self.fala.falar("Contatos online está desligado em Configurações."
                            if valor == "online" else
                            "As conversas trancadas estão escondidas.",
                            interromper=True)
            return
        self._limpar_busca()
        self.filtro_tipo = valor
        self.cx_tipo.SetSelection(self._indice_tipo())
        self._guardar_filtro_tipo()
        self._esconder_se_saiu_das_trancadas()
        self.lista_conv.SetFocus()
        self._aplicar_filtros()

    def _sair_das_trancadas(self):
        """Esc na lista de conversas, com as trancadas na tela: elas somem
        na hora, sem depender da caixa de tipos (que nao existe com os
        filtros personalizados) e sem outro Esc para a busca."""
        self._limpar_busca()
        self._esconder_trancadas(falar=False)
        self.fala.falar("Saiu das conversas trancadas. %s" %
                        self._resumo_filtro(), interromper=True)

    def _esconder_se_saiu_das_trancadas(self):
        """Saiu do tipo Trancadas: elas somem de novo e so voltam quando o
        codigo for digitado outra vez na busca."""
        if self.trancadas_liberadas and self.filtro_tipo != "trancadas":
            self._esconder_trancadas(falar=False)

    def _guardar_filtro_tipo(self):
        # Trancadas nunca e lembrado: a cada abertura pede o codigo de novo
        if not (self.filtro_tipo == "trancadas"
                and self.cfg.get("trancadas_exigir_codigo")):
            self.cfg.set("filtro_conversas", self.filtro_tipo)

    # ------------------------------------------------- busca e trancadas
    def _ao_busca(self, evento=None):
        if self._buscando:
            return
        texto = self.campo_busca.GetValue().strip()
        dados = self.cfg.get("codigo_trancadas")
        if (self.cfg.get("trancadas_exigir_codigo")
                and not self.trancadas_liberadas
                and codigo_secreto.pode_ser_codigo(texto)
                and codigo_secreto.confere(texto, dados)):
            self._liberar_trancadas()
            return
        self.busca = texto
        self._aplicar_filtros(falar=False)

    def _app_ativo(self):
        """Alguma janela do Aurora Social esta na frente (a principal ou uma
        caixa de dialogo dele). Falso quando a pessoa foi para outro
        programa."""
        # wx.GetActiveWindow() so enxerga janelas do wx: caixas nativas do
        # Windows (TaskDialog da pergunta de ortografia, seletores de
        # arquivo) davam None e pareciam "saiu do programa". Vale o
        # processo dono da janela em primeiro plano.
        try:
            if wx.GetActiveWindow() is not None:
                return True
        except Exception:
            return True
        try:
            import ctypes
            from ctypes import wintypes
            u32 = ctypes.windll.user32
            hwnd = u32.GetForegroundWindow()
            if not hwnd:
                return False
            pid = wintypes.DWORD(0)
            u32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
            return pid.value == os.getpid()
        except Exception:
            return True

    def _vigiar_trancadas(self):
        """Com as trancadas a mostra, olha a cada segundo se a pessoa saiu
        da janela ou ficou parada tempo demais e, se sim, as esconde."""
        self._vigia_trancadas = False
        if not self.trancadas_liberadas:
            return
        saiu = bool(self.cfg.get("trancadas_esconder_ao_sair")) and             not self._app_ativo()
        minutos = int(self.cfg.get("trancadas_esconder_minutos") or 0)
        parada = minutos > 0 and             time.monotonic() - self._atividade >= minutos * 60
        if saiu or parada:
            log.info("trancadas escondidas sozinhas (%s)",
                     "saiu da janela" if saiu else "%d min parado" % minutos)
            self._esconder_trancadas(falar=False)
            if not saiu:
                self.fala.falar("Conversas trancadas escondidas.",
                                interromper=True)
            return
        self._iniciar_vigia_trancadas()

    def _iniciar_vigia_trancadas(self):
        if self._vigia_trancadas or not self.trancadas_liberadas:
            return
        self._vigia_trancadas = True
        wx.CallLater(INTERVALO_VIGIA_TRANCADAS_MS, self._vigiar_trancadas)

    def _ao_ativar(self, evento):
        """A janela voltou ao foco: o que chegou na conversa aberta enquanto
        ela estava sem foco passa a contar como lido, tambem no celular."""
        evento.Skip()
        self._online_janela(bool(evento.GetActive()))
        if evento.GetActive():
            self._avisar_leitura_pendente()

    def _avisar_leitura_pendente(self):
        if self.atual is None or self.atual not in self._leitura_pendente:
            return
        self._leitura_pendente.discard(self.atual)
        p = self.contas.provedor(self.atual[0]) if self.contas else None
        if p is not None and self.estados.get(self.atual[0]) == ev.CONECTADA:
            p.marcar_como_lida(self.atual[1])

    def _ao_minimizar(self, evento):
        evento.Skip()
        if evento.IsIconized():
            self._esconder_trancadas(falar=False)
        else:               # voltou pela barra de tarefas: volta ao Alt+Tab
            self._voltar_ao_alttab()
            self._mostrar_versao_pendente()

    def _busca_pronta(self):
        """Enter no campo de busca: fala o resultado e vai para a lista."""
        self.fala.falar(self._resumo_filtro(), interromper=True)
        if self._chaves_conv:
            self.lista_conv.SetFocus()

    def _liberar_trancadas(self):
        """Codigo certo: o campo volta a ficar vazio (o codigo nao fica na
        tela), Trancadas entra no fim da caixa de tipos e e escolhida."""
        self._buscando = True
        try:
            self.campo_busca.SetValue("")
        finally:
            self._buscando = False
        self.busca = ""
        self.trancadas_liberadas = True
        self._atividade = time.monotonic()
        self._iniciar_vigia_trancadas()
        self._montar_tipos()
        self.filtro_tipo = "trancadas"
        self.cx_tipo.SetSelection(self._indice_tipo())
        self._aplicar_filtros(falar=False)
        self.fala.falar("Conversas trancadas liberadas. %s" %
                        self._resumo_filtro(), interromper=True)

    def _esconder_trancadas(self, falar=True):
        """Volta a esconder as trancadas (precisa do codigo de novo)."""
        if not self.trancadas_liberadas:
            if falar:
                self.fala.falar("As conversas trancadas já estão escondidas.")
            return
        self.trancadas_liberadas = False
        conv = self.indice.get(self.atual) if self.atual else None
        if conv is not None and conv.trancada and \
                self.cfg.get("trancadas_exigir_codigo"):
            self._fechar_conversa()
        self._montar_tipos()
        self._aplicar_filtros(falar=False)
        if falar:
            self.fala.falar("Conversas trancadas escondidas.",
                            interromper=True)

    def _limpar_codigo_trancadas(self):
        """Novo pareamento do WhatsApp apaga o codigo secreto: e o unico
        jeito de recomecar se ele for esquecido. As trancadas continuam
        escondidas ate um codigo novo ser definido em Configuracoes."""
        if not self.cfg.get("codigo_trancadas"):
            return
        self.cfg.set("codigo_trancadas", None)
        self._esconder_trancadas(falar=False)
        self.fala.falar("O código secreto das conversas trancadas foi "
                        "apagado. Defina um novo em Configurações, "
                        "Privacidade.")

    def _mensagens_por_vez(self):
        return int(self.cfg.get("mensagens_por_vez"))

    def _limite_memoria(self, chave):
        """Mensagens mantidas na lista da conversa: o "por vez", ou mais, se a
        pessoa ja subiu com Home ou ha muitas nao lidas."""
        return max(self._janelas.get(chave, 0), self._mensagens_por_vez())

    def _mudou_mensagens_por_vez(self):
        """Vale ja: as listas guardadas voltam a ter esse tanto."""
        quantas = self._mensagens_por_vez()
        self._janelas.clear()
        for chave, lista in self.cache.items():
            self.cache[chave] = lista[-quantas:]
        if self.atual in self.cache:
            self._mesclar(self.atual, self._do_banco(self.atual, quantas))
            self._preencher_mensagens()

    @seguro
    def _mais_antigas(self):
        """Home na primeira da lista: traz as anteriores do banco; se la nao
        ha mais, pede ao servico. A selecao fica onde estava, e a seta para
        cima continua a leitura."""
        chave = self.atual
        if chave in self._buscando_antigas:
            self.fala.falar("Ainda estou buscando as mensagens mais antigas.",
                            interromper=True)
            return
        antes = len(self.cache.get(chave, []))
        por_vez = self._mensagens_por_vez()
        janela = max(self._limite_memoria(chave), antes)
        while True:
            janela += por_vez
            lidas = self._do_banco(chave, janela)
            self._janelas[chave] = janela
            novas = len(self._mesclar(chave, lidas)) - antes
            # as apagadas daqui continuam no banco, mas nao voltam a lista
            if novas > 0 or len(lidas) < janela:
                break
        if novas > 0:
            self._mostrar_mais_antigas(novas)
            return
        self._janelas[chave] = max(antes, por_vez)
        prov = self.contas.provedor(chave[0])
        if prov is None:
            self.fala.falar("A conta não está disponível.", interromper=True)
            return
        erro = prov.buscar_mais_antigas(chave[1], por_vez)
        if erro:
            self.fala.falar(erro, interromper=True)
            return
        self._buscando_antigas.add(chave)
        self.SetStatusText(prov.AVISO_MAIS_ANTIGAS)
        self.fala.falar(prov.AVISO_MAIS_ANTIGAS, interromper=True)

    def _mostrar_mais_antigas(self, novas):
        self._preencher_mensagens()
        self.fala.falar("%s." % (
            "1 mensagem anterior carregada" if novas == 1 else
            "%d mensagens anteriores carregadas" % novas), interromper=True)

    def _ev_mais_antigas(self, e):
        chave = (e.conta_id, e.conversa_id)
        self._buscando_antigas.discard(chave)
        chave = self._canon(chave)
        if not e.novas:
            if chave == self.atual:
                self.SetStatusText(e.texto)
                self.fala.falar(e.texto, interromper=True)
            return
        antes = len(self.cache.get(chave, []))
        self._janelas[chave] = antes + e.novas
        lidas = self._do_banco(chave, antes + e.novas)
        trazidas = len(self._mesclar(chave, lidas)) - antes
        if chave == self.atual:
            self.SetStatusText("")
            self._mostrar_mais_antigas(trazidas)

    def _do_banco(self, chave, limite):
        """As ultimas mensagens guardadas da conversa, e das conversas
        juntadas com ela (a mesma pessoa em outra conta), em ordem."""
        msgs = []
        for c in self._chaves_juntas(chave):
            msgs.extend(self.banco.mensagens(c[0], c[1], limite))
        return sorted(msgs, key=_ordem)[-limite:] if len(msgs) > limite             else msgs

    def _mesclar(self, chave, novas):
        """Junta mensagens ao cache da conversa, sem repetir, em ordem."""
        chave = self._canon(chave)
        velhas = self.cache.get(chave, [])
        atuais = {x.id: x for x in velhas}
        for x in novas:
            if self.banco.foi_limpa(x.conta_id, x.conversa_id,
                                    x.id) == "mensagem" or \
                    x.data <= (self.banco.apagada_ate(
                        x.conta_id, x.conversa_id) or -1):
                continue      # limpa, ou de conversa apagada: so volta com
                              # mensagem nova ou novo pareamento
            antiga = atuais.get(x.id)
            if antiga is not None and x.tipo != m.TEXTO and \
                    not m.extras_de(x)["ia"] and m.extras_de(antiga)["ia"]:
                # a transcricao/descricao e so local: nao some quando a
                # mensagem chega de novo do servico
                m.atualizar_extras(x, ia=m.extras_de(antiga)["ia"])
            atuais[x.id] = x
        lista = sorted(atuais.values(), key=_ordem)
        limite = self._limite_memoria(chave)
        if chave == self.atual and velhas:
            # na conversa aberta, a que chega nao tira do comeco as que ja
            # estao na lista: refazer a lista repoe a selecao e o leitor de
            # tela le de novo a mensagem em foco
            primeira = _ordem(velhas[0])
            limite = max(limite, sum(1 for x in lista
                                     if _ordem(x) >= primeira))
        self.cache[chave] = lista[-limite:]
        return self.cache[chave]

    def _ev_nova(self, e):
        msg = e.mensagem
        if self.banco.foi_limpa(msg.conta_id, msg.conversa_id,
                                msg.id) == "mensagem" or \
                msg.data <= (self.banco.apagada_ate(
                    msg.conta_id, msg.conversa_id) or -1):
            log.info("mensagem nova %s ignorada: ja limpa ou apagada",
                     msg.id)
            return
        chave = (msg.conta_id, msg.conversa_id)
        conv = e.conversa or self.indice.get(chave)
        if conv is None:
            conv = m.Conversa(msg.conta_id, msg.conversa_id, "Conversa nova",
                              data=msg.data)
        aberta = self._eh_a_aberta(chave)
        if aberta:
            conv.nao_lidas = 0
        self.indice[chave] = conv
        if self._conversas_pendentes:
            self._novas_na_espera.add(chave)
        m.alinhar_autores(conv, [msg])
        calada = self._escondida(msg)
        if calada and not aberta and not e.silenciosa and conv.nao_lidas:
            conv.nao_lidas -= 1
            self.banco.salvar_conversas([conv])
        if not calada:
            mudou = self._atualizar_previa(chave, msg)
            log.info("previa da lista: mensagem %s, data %s, trocou=%s, "
                     "previas lidas=%s", msg.id, msg.data, mudou,
                     self._previas_lidas)
        self._refazer_lista_logo()
        if e.enviada_daqui:
            self._fim_do_envio(chave)
            if self._acao_concluida(chave, msg.texto, True):
                self.fala.falar("Enviado: " + msg.texto, interromper=True)
            else:
                self._tirar_local(chave, msg.texto, msg.tipo,
                                  msg.nome_arquivo)
        self._mesclar(chave, [msg])
        if aberta:
            # nada tira a pessoa de onde ela esta por conta propria
            self._preencher_mensagens()
            if not msg.minha and self.IsActive():
                p = self.contas.provedor(msg.conta_id)
                if p is not None:
                    p.marcar_como_lida(msg.conversa_id)
            elif not msg.minha:
                self._leitura_pendente.add(chave)
        if calada and msg.tipo != m.AVISO_MEMBROS and not msg.minha and \
                self.cfg.get("apagar_dos_silenciados"):
            self._apagar_silenciadas([msg])        # em silencio, aqui e no celular
            return
        if msg.minha or e.silenciosa or calada or msg.tipo == m.AVISO_MEMBROS:
            return  # minha, da sincronia inicial ou silenciada: sem aviso
        self._ia_automatica(msg)
        self._previa_da_recebida(msg)
        log.info("mensagem nova (tipo %s, conversa aberta=%s)", msg.tipo,
                 aberta)
        if self._conversa_muda(conv, aberta):
            return        # arquivada ou trancada: sem som, fala nem aviso
        aviso = self._texto_do_aviso(msg, conv, aberta)
        if aberta and msg.id not in self.mapa and self._threads_ativas():
            aviso += " (em uma thread)"   # a lista nao a mostra agora
        proprio = (aberta and pacotes_de_som.arquivo_da_conversa(
            self.cfg, chave, "nova_aberta")) or \
            pacotes_de_som.arquivo_da_conversa(self.cfg, chave)
        servico = self._servico_da_conta(msg.conta_id)
        if self._avisos_calados():
            self.SetStatusText(aviso[:150])
            return        # gravando: nem som nem fala, e nada fica para depois
        if conv.silenciada():
            pass          # silenciada e aberta: sem som (a fala segue a opcao)
        elif conv.tipo == "grupo" and self._cita_voce(msg):
            bipe("mencao_ou_resposta", pacotes_de_som.arquivo_da_conversa(
                self.cfg, chave, "mencao_ou_resposta") or None,
                servico=servico)                      # no lugar do comum
        elif proprio:
            bipe("nova", proprio)               # escolhido nos detalhes
        else:
            bipe("nova_aberta" if aberta else
                 pacotes_de_som.evento_da_conversa(conv), servico=servico)
        if self._deve_falar_nova(aberta):
            self.fala.falar(aviso)
        self.SetStatusText(aviso[:150])

    def _avisos_calados(self):
        """Gravando voz, ou em chamada, com a opcao ligada: os avisos de
        mensagens, reacoes e votos nao tocam nem falam (e nao sao repostos
        depois), para nao entrar na gravacao nem no som compartilhado da
        chamada. Chamada e retorno da propria gravacao seguem."""
        if bool(self.cfg.get("calar_avisos_ao_gravar")) and                 gravando_agora():
            return True
        c = self.chamada
        return bool(self.cfg.get("calar_avisos_em_chamada") and c is not None
                    and c.estado in (ch.CONECTANDO, ch.EM_CHAMADA))

    def _servico_da_conta(self, conta_id):
        """whatsapp ou telegram (para o som de cada servico); "" se nao sei."""
        return (self.contas.servico(conta_id) or "") if self.contas else ""

    def _texto_do_aviso(self, msg, conv, aberta):
        """O aviso de mensagem nova, com o modelo do tipo da conversa
        (privada, grupo ou canal) escolhido em Configuracoes, Interface,
        Aviso falado de mensagem nova."""
        from aurora_social.nucleo import aviso_de_nova as an
        quem = self._quem_enviou(msg)
        partes = {"inicio": "Nova mensagem", "conversa": conv.nome,
                  "servico": m.SERVICOS.get(self.contas.servico(msg.conta_id)
                                            if self.contas else "", ""),
                  "conta": self._nome_da_conta_por_id(msg.conta_id)}
        for chave in ("autor", "hora", "conteudo"):
            partes[chave] = m.formatar(msg, m.ESTILO_AUTOR_PRIMEIRO,
                                       quem=quem, itens=[chave])
        return an.montar(self.cfg.get("aviso_nova"), partes, aberta,
                         tipo=getattr(conv, "tipo", an.TIPO_PADRAO))

    def _nome_da_conta_por_id(self, conta_id):
        for d in self.cfg.contas():
            if d["id"] == conta_id:
                return d.get("nome") or d.get("telefone") or ""
        return ""

    def _cita_voce(self, msg):
        """A mensagem de grupo me menciona ou responde a uma mensagem minha?"""
        if m.extras_de(msg)["citou_voce"]:
            return True
        if not msg.resposta_a:
            return False
        for x in self.cache.get(
                self._canon((msg.conta_id, msg.conversa_id)), []):
            if x.id == msg.resposta_a:
                return bool(x.minha)
        try:
            return any(x.minha for x in self.banco.mensagens_por_id(
                msg.conta_id, [msg.resposta_a], msg.conversa_id))
        except Exception:
            return False

    def _deve_falar_nova(self, aberta):
        """Fala a mensagem nova? Tres opcoes, uma por lugar: a conversa
        aberta, as outras conversas e fora do Aurora Social (janela sem foco).
        Nenhuma depende do som."""
        if not self.IsActive():
            return bool(self.cfg.get("falar_novas_fora_do_aurora_social"))
        if aberta:
            return bool(self.cfg.get("falar_novas"))
        return bool(self.cfg.get("falar_novas_outras_conversas"))

    def _ev_sincronia(self, e):
        # rede de segurança: confere os trechos com o banco depois de cada
        # sincronia (o que mudou com o Aurora Social fechado ou sem aviso)
        self._carregar_previas(refazer=True)
        if not e.quantas:
            return
        texto = ("1 mensagem nova chegou" if e.quantas == 1 else
                 "%d mensagens novas chegaram" % e.quantas) + \
            " no WhatsApp enquanto o Aurora Social estava fechado."
        log.info("sincronia: %d mensagens novas", e.quantas)
        if not self._avisos_calados():
            bipe("nova")
            if self._deve_falar_nova(False):
                self.fala.falar(texto)
        self.SetStatusText(texto)

    def _ev_falha(self, e):
        chave = (e.conta_id, e.conversa_id)
        self._fim_do_envio(chave)
        self._acao_concluida(chave, e.texto, False)
        achada = self._local_enviando(
            self.cache.get(self._canon(chave), []), e.texto,
            getattr(e, "tipo", m.TEXTO), getattr(e, "nome_arquivo", ""))
        if achada is not None:
            achada.estado = m.FALHOU
        if self._eh_a_aberta(chave):
            self._preencher_mensagens()
            if e.devolver_texto and not self.caixa.GetValue():
                self.caixa.SetValue(e.texto)
        bipe("falha_envio")
        if achada is not None and achada.tipo != m.TEXTO and (
                chave in self._lotes or self._midias_enviando(chave)):
            # numa fila de arquivos, quem falhou entra na contagem final
            self._lotes.setdefault(chave, [0, 0])[1] += 1
            self.SetStatusText("Não foi possível enviar: %s." % e.motivo)
            log.info("envio falhou (%s)", e.motivo)
            if not self._midias_enviando(chave):
                ok, erro = self._lotes.pop(chave)
                self.fala.falar(self._resumo_do_lote(ok, erro),
                                interromper=True)
            return
        texto = "Não foi possível enviar: %s." % e.motivo
        if self._eh_a_aberta(chave) and e.devolver_texto:
            texto += " O texto voltou para a caixa de digitação."
        elif self._pode_reenviar(achada):
            texto += (" Para tentar de novo, use Tentar enviar de novo no "
                      "menu de contexto da mensagem.")
        self.fala.falar(texto, interromper=True)
        self.SetStatusText(texto)
        log.info("envio falhou (%s)", e.motivo)

    def _ev_leitura(self, e):
        chave = (e.conta_id, e.conversa_id)
        conv = self.indice.get(chave)
        if conv is not None:
            conv.lidas_ate = max(conv.lidas_ate, e.ate_id)
        mudou = False
        for x in self.cache.get(self._canon(chave), []):
            if x.minha and x.estado == m.ENVIADA and x.id.isdigit() and \
                    int(x.id) <= e.ate_id:
                x.estado = m.LIDA
                mudou = True
        if mudou and self._eh_a_aberta(chave):
            self._preencher_mensagens()

    def _ev_estados_mensagens(self, e):
        chave = (e.conta_id, e.conversa_id)
        ids = set(e.ids)
        nivel = m.ORDEM_ESTADOS.get(e.estado, 0)
        mudou = False
        for x in self.cache.get(self._canon(chave), []):
            if x.minha and x.id in ids and \
                    m.ORDEM_ESTADOS.get(x.estado, 0) < nivel:
                x.estado = e.estado
                mudou = True
                # a lista de conversas mostra o estado da ultima
                if "estado" in lista_conv_nucleo.ativos(
                        self._lista_em_uso()) and \
                        self._atualizar_previa_se_for_a_ultima(chave, x):
                    self._preencher_conversas()
        if mudou and self._eh_a_aberta(chave):
            self._preencher_mensagens()

    @staticmethod
    def _conversa_muda(conv, aberta):
        """Conversa arquivada, trancada ou silenciada (e fechada): nao avisa
        nada."""
        return conv is not None and not aberta and \
            bool(conv.arquivada or conv.trancada or conv.silenciada())

    def _descartar_midia_apagada(self, msg):
        """O autor apagou a mensagem para todos: para o audio que toca dela e
        tira o arquivo baixado (a mensagem fica, marcada como apagada)."""
        if msg.tipo not in armazem.BAIXAVEIS:
            return
        if self.audio is not None and self.audio[0] == msg.chave:
            self._parar_audio(falar=False)
        try:
            limpeza.apagar_midia_da_mensagem(
                self.banco, msg.conta_id, msg.conversa_id, msg.id)
        except Exception:
            log.exception("erro ao tirar a mídia de uma mensagem apagada")

    def _ev_atualizada(self, e):
        """Reacao, edicao ou mensagem apagada pelo autor."""
        chave = (e.conta_id, e.conversa_id)
        dono = self._canon(chave)
        for i, x in enumerate(self.cache.get(dono, [])):
            if x.id == e.mensagem.id:
                self.cache[dono][i] = e.mensagem
                break
        if e.motivo == "localizacao":
            self._posicao_mudou(e.mensagem)
            return                # so a janela de acompanhar precisa saber
        _sil = self._silenciado(e.mensagem)
        if e.motivo == "fixada":
            log.info("atualizada fixada: id=%s quem=%r fixada=%s silenciada=%s "
                     "na_cache=%s aberta=%s", e.mensagem.id, e.quem,
                     m.fixada_agora(e.mensagem), _sil,
                     any(x.id == e.mensagem.id
                         for x in self.cache.get(chave, [])),
                     chave == self.atual)
        if _sil:
            # silenciada: sem som nem fala, mas a conversa aberta na tela
            # atualiza a linha (ex.: o "(fixada)" ao fixar) e a ação da
            # própria pessoa (fixar) sempre confirma
            if chave == self.atual:
                self._preencher_mensagens()
            if e.motivo == "fixada" and e.quem == "Você":
                self.fala.falar(
                    "Mensagem fixada." if m.fixada_agora(e.mensagem)
                    else "Mensagem desafixada.", interromper=True)
            return                # editada ou apagada: nada a dizer nem mostrar
        aberta = self._eh_a_aberta(chave)
        nova_reacao = e.motivo == "reacao" and e.mensagem.minha and \
            bool(e.emoji) and e.quem != "Você" and not aberta
        if nova_reacao:
            self.reacoes_novas[chave] = self.reacoes_novas.get(chave, 0) + 1
            quem = [p for p in self.quem_reagiu.get(chave, [])
                    if p[0] != e.quem]
            self.quem_reagiu[chave] = quem + [(e.quem, e.emoji)]
        if e.motivo == "apagada" and                 not m.extras_de(e.mensagem)["apagada_pelo_autor"]:
            self._descartar_midia_apagada(e.mensagem)
        if self._atualizar_previa_se_for_a_ultima(chave, e.mensagem) or (
                nova_reacao and {"reacoes", "quem_reagiu"} & set(
                    lista_conv_nucleo.ativos(self._lista_em_uso()))):
            self._preencher_conversas()
        if aberta:
            self._preencher_mensagens()
        conv = self.indice.get(chave)
        if self._conversa_muda(conv, aberta):
            return
        onde = conv.nome if conv else ""
        calados = self._avisos_calados()
        autor = m.meu_nome() if e.mensagem.minha else (
            e.mensagem.autor or "alguém")
        if e.motivo == "reacao":
            if e.mensagem.minha and e.emoji and e.quem != "Você" and                     not calados:
                bipe("reacao_recebida", pacotes_de_som.arquivo_da_conversa(
                    self.cfg, chave, "reacao_recebida") or None,
                    servico=self._servico_da_conta(e.mensagem.conta_id))
            if e.mensagem.minha and e.emoji and e.quem != "Você" and \
                    self.cfg.get("falar_reacoes") and not calados:
                self.fala.falar("%s reagiu com %s à sua mensagem: %s" % (
                    e.quem, e.emoji, m.citacao(e.mensagem)))
                self.SetStatusText("%s reagiu com %s" % (e.quem, e.emoji))
        elif e.motivo == "fixada":
            fixada = m.fixada_agora(e.mensagem)
            if e.quem == "Você":
                self.fala.falar("Mensagem fixada." if fixada
                                else "Mensagem desafixada.", interromper=True)
            else:
                self.SetStatusText("Mensagem %s em %s" % (
                    "fixada" if fixada else "desafixada", onde))
        elif e.motivo == "enquete":
            if e.quem == "Você":
                bipe("voto_enviado")
            elif e.mensagem.minha and e.quem:
                if not calados:
                    bipe("voto_enquete", pacotes_de_som.arquivo_da_conversa(
                        self.cfg, chave, "voto_enquete") or None,
                        servico=self._servico_da_conta(e.mensagem.conta_id))
                self.SetStatusText("%s votou na sua enquete" % e.quem)
        elif calados and e.motivo in ("editada", "apagada"):
            pass          # gravando: sem fala; o aviso fica so na barra
        elif aberta and e.motivo == "editada":
            self.fala.falar("%s editou uma mensagem." % autor)
        elif aberta and e.motivo == "apagada":
            self.fala.falar("%s apagou uma mensagem." % autor)
        elif e.motivo in ("editada", "apagada") and onde:
            self.SetStatusText("%s %s uma mensagem em %s" % (
                autor, "editou" if e.motivo == "editada" else "apagou",
                onde))

    # ========================================================== chamadas
    def _provedor_de_chamada(self, conta_id):
        p = self.contas.provedor(conta_id) if self.contas else None
        if p is not None and getattr(p, "suporta_chamadas", False):
            return p
        return None

    def _dispositivos_da_chamada(self):
        return (self.cfg.get("chamada_microfone") or "",
                self.cfg.get("chamada_saida") or "")

    @seguro
    def _ligar(self, video=False, gravar=False):
        if self.chamada is not None and self.chamada.ativa:
            self.fala.falar("Já há uma chamada em andamento.",
                            interromper=True)
            self._mostrar_chamada()
            return
        conv = self.indice.get(self.atual) if self.atual is not None \
            else self._conversa_selecionada()
        if conv is None:
            bipe("erro")
            self.fala.falar("Abra ou selecione uma conversa para ligar.",
                            interromper=True)
            return
        if gravar:
            p = self._provedor_de_chamada(conv.conta_id)
            if p is None or not getattr(p, "suporta_gravar", False) or \
                    conv.tipo != "privada":
                self.fala.falar("Esta conversa ainda não grava chamadas.",
                                interromper=True)
                return
        self._ligar_para(conv, video, gravar)

    def _iniciar_chamada(self):
        """O botao da conversa: pergunta se e audio ou video. O que nao da
        para ligar nao chega a perguntar: _ligar explica o motivo."""
        conv = self.indice.get(self.atual) if self.atual is not None else None
        p = self._provedor_de_chamada(conv.conta_id) if conv else None
        if p is None or conv.tipo != "privada" or \
                (self.chamada is not None and self.chamada.ativa):
            self._ligar()
            return
        tipo = dialogos.escolher_tipo_chamada(
            self, conv.nome, bool(getattr(p, "suporta_video", False)))
        if tipo:
            self._ligar_para(conv, tipo == "video")

    def _ligar_para(self, conv, video=False, gravar=False):
        """Liga para a conversa com uma pessoa, se a conta puder. `gravar`: a
        chamada comeca gravada."""
        if conv.tipo != "privada":
            if self._chat_de_voz_disponivel(conv):
                self._entrar_chat_de_voz(conv)
                return
            if self._chamada_em_grupo_disponivel(conv):
                self._ligar_para_grupo(conv, video)
                return
            bipe("erro")
            self.fala.falar("Só dá para ligar para uma conversa com uma "
                            "pessoa, não para grupos nem canais.",
                            interromper=True)
            return
        p = self._provedor_de_chamada(conv.conta_id)
        if p is None:
            bipe("erro")
            self.fala.falar("Esta conta ainda não faz chamadas de voz.",
                            interromper=True)
            return
        if self.estados.get(conv.conta_id) != ev.CONECTADA:
            bipe("erro")
            self.fala.falar("A conta não está conectada. Nada foi ligado.",
                            interromper=True)
            return
        mic, saida = self._dispositivos_da_chamada()
        if video:
            if not getattr(p, "suporta_video", False):
                bipe("erro")
                self.fala.falar("Esta conta ainda não faz chamadas de "
                                "vídeo.", interromper=True)
                return
            self._registrar_destino_de_video(p)
            log.info("ligando com vídeo (%s)", conv.conta_id)
            if gravar:
                p.gravar_ao_conectar(conv.id)
            p.ligar(conv.id, mic, saida, video=True,
                    camera=self.cfg.get("chamada_camera") or "")
            return
        log.info("ligando (%s)", conv.conta_id)
        if gravar:
            p.gravar_ao_conectar(conv.id)
        p.ligar(conv.id, mic, saida)

    def _ev_chamada_whatsapp(self, e):
        """Chamada do WhatsApp: o Aurora Social so avisa (a linha na conversa o
        provedor ja deixou). Janela com OK e Conversar; se a chamada acaba
        com a janela aberta, o texto muda."""
        chave = (e.conta_id, e.chamada_id)
        aviso = self.avisos_de_chamada.get(chave)
        if e.fase == "tocando":
            if not self.cfg.get("avisar_chamadas_whatsapp") or aviso:
                return
            bipe("toque", servico=self._servico_da_conta(e.conta_id))
            texto = ch.texto_do_aviso(e.nome, e.video)
            self.fala.falar(texto, interromper=True)

            def conversar():
                conv = self._garantir_conversa(e.conta_id, e.conversa_id,
                                               e.nome)
                self._abrir_conversa_de(conv)
            dlg = dialogos.DialogoAvisoDeChamada(self, texto, conversar)
            self.avisos_de_chamada[chave] = dlg
            dlg.Bind(wx.EVT_CLOSE, lambda ev_, k=chave, d=dlg:
                     self._fechou_aviso_de_chamada(k, d))
            dlg.Show()
            dlg.Raise()
            self.RequestUserAttention()
            return
        if aviso is None:
            return
        texto = ch.texto_do_fim(e.nome, e.video, e.fase, e.segundos)
        bipe("desligada", servico=self._servico_da_conta(e.conta_id))
        aviso.atualizar(texto)
        self.fala.falar(texto, interromper=True)

    def _fechou_aviso_de_chamada(self, chave, dlg):
        self.avisos_de_chamada.pop(chave, None)
        dlg.Destroy()

    # ---------------------------------------- segunda chamada (experimental)
    def _ev_chamada_em_espera(self, e):
        """Uma segunda chamada chegou com outra em andamento: avisa e deixa
        escolher entre Recusar e Encerrar e aceitar. Janela sem bloqueio."""
        atual = self.espera_de_chamada
        if e.fase == "tocando":
            if atual is not None:
                return
            texto = ch.texto_da_espera(e.nome, e.video)
            bipe("toque", servico=self._servico_da_conta(e.conta_id))
            self.fala.falar(texto, interromper=True)
            dlg = dialogos.DialogoChamadaEmEspera(
                self, texto, self._aceitar_chamada_em_espera,
                self._recusar_chamada_em_espera)
            self.espera_de_chamada = {
                "conta_id": e.conta_id, "conversa_id": e.conversa_id,
                "nome": e.nome, "video": e.video, "dlg": dlg}
            dlg.Bind(wx.EVT_CLOSE, lambda ev_, d=dlg:
                     self._fechou_chamada_em_espera(d))
            dlg.Show()
            dlg.Raise()
            self.RequestUserAttention()
            return
        if atual is None or (atual["conta_id"], atual["conversa_id"]) != \
                (e.conta_id, e.conversa_id):
            return
        texto = ch.texto_do_fim_da_espera(e.nome, e.video, e.fase)
        bipe("desligada", servico=self._servico_da_conta(e.conta_id))
        self.fala.falar(texto, interromper=True)
        atual["dlg"].atualizar(texto, acabou=True)
        self.espera_de_chamada = None

    def _fechou_chamada_em_espera(self, dlg):
        """Fechar a janela nao decide nada: a chamada segue em espera e os
        atalhos de atender e de recusar ainda valem. Se ja acabou, so
        destroi."""
        espera = self.espera_de_chamada
        if espera is not None and espera["dlg"] is dlg:
            self.fala.falar("A segunda chamada continua tocando. Atender "
                            "troca de chamada; recusar a recusa.",
                            interromper=True)
            dlg.Hide()
            return
        dlg.Destroy()

    def _limpar_chamada_em_espera(self):
        """A segunda chamada virou uma chamada comum: some a janela."""
        espera, self.espera_de_chamada = self.espera_de_chamada, None
        if espera is not None:
            espera["dlg"].Destroy()

    @seguro
    def _aceitar_chamada_em_espera(self):
        espera = self.espera_de_chamada
        p = self._provedor_de_chamada(espera["conta_id"]) if espera else None
        if p is None:
            return
        mic, saida = self._dispositivos_da_chamada()
        camera = None
        if espera["video"] and getattr(p, "suporta_video", False):
            self._registrar_destino_de_video(p)
            if self.cfg.get("video_camera_ao_atender"):
                camera = self.cfg.get("chamada_camera") or ""
        self._limpar_chamada_em_espera()
        self.fala.falar("Encerrando a chamada atual para atender %s." %
                        (espera["nome"] or "a nova chamada"),
                        interromper=True)
        p.aceitar_chamada_em_espera(espera["conversa_id"], mic, saida,
                                    camera)

    @seguro
    def _recusar_chamada_em_espera(self):
        espera = self.espera_de_chamada
        p = self._provedor_de_chamada(espera["conta_id"]) if espera else None
        if p is None:
            return
        p.recusar_chamada_em_espera(espera["conversa_id"])

    def _ev_chamada(self, e):
        espera = self.espera_de_chamada
        if espera is not None and e.estado != ch.ENCERRADA and \
                (e.conta_id, e.conversa_id) == (espera["conta_id"],
                                                espera["conversa_id"]):
            self._limpar_chamada_em_espera()
        c = self.chamada
        mesma = c is not None and c.ativa and \
            (c.conta_id, c.conversa_id) == (e.conta_id, e.conversa_id)
        if not mesma:
            if e.estado == ch.ENCERRADA:
                return          # fim de uma chamada que nao conhecemos
            if self.dlg_chamada is not None:
                self.dlg_chamada.fechar()
            c = self.chamada = ch.Chamada(
                e.conta_id, e.conversa_id, e.nome, e.entrante, e.estado,
                video=e.video, camera=e.camera,
                video_remoto=e.video_remoto, suporta_video=e.suporta_video,
                tela=e.tela, som_pc=e.som_pc, suporta_tela=e.suporta_tela,
                suporta_som_pc=e.suporta_som_pc, grupo=e.grupo,
                participantes=list(e.participantes),
                suporta_adicionar=e.suporta_adicionar,
                suporta_gravar=e.suporta_gravar, gravando=e.gravando,
                silencio=e.silencio,
                mudo=bool(e.mudo) if getattr(e, "mudo", None) is not None
                else False)
            mudou = True
        else:
            if e.nome and not c.nome:
                c.nome = e.nome
            mudou = c.aplicar(e.estado, e.motivo, e.erro)
            if getattr(e, "mudo", None) is not None and \
                    bool(e.mudo) != c.mudo:
                # o serviço informou o estado do microfone (ex.: silenciado
                # pela sala): o botão da janela acompanha
                c.mudo = bool(e.mudo)
                log.info("chamada: botão do microfone -> %s", c.mudo)
                self._atualizar_dialogo_chamada(c)
            antes = (c.video, c.camera, c.video_remoto)
            antes_pc = (c.tela, c.som_pc)
            mudou_video = c.aplicar_video(e.video, e.camera, e.video_remoto,
                                          e.suporta_video)
            mudou_pc = c.aplicar_compartilhamento(
                e.tela, e.som_pc, e.suporta_tela, e.suporta_som_pc)
            antes_gente = list(c.participantes)
            c.suporta_gravar = e.suporta_gravar
            if e.silencio != c.silencio:
                c.silencio = e.silencio
                self.fala.falar(ch.texto_do_silencio(c.nome) if c.silencio
                                else ch.FALA_AUDIO_VOLTOU, interromper=True)
                self._atualizar_dialogo_chamada(c)
            if e.gravando != c.gravando:
                c.gravando = e.gravando
                if c.gravando:
                    self.fala.falar(ch.fala_gravacao(True), interromper=True)
                    if self.cfg.get("chamada_gravar_bipes"):
                        bipe("chamada_gravando")
                self._atualizar_dialogo_chamada(c)
            c.grupo, c.suporta_adicionar = e.grupo, e.suporta_adicionar
            c.participantes = list(e.participantes)
            if c.participantes != antes_gente and not mudou:
                fala = ch.fala_da_lista(antes_gente, c.participantes)
                if fala and ch.conectados(c) <= ch.AVISOS_ATE and \
                        not (mudou_video or mudou_pc):
                    self.fala.falar(fala)
                if not (mudou_video or mudou_pc):
                    self._atualizar_dialogo_chamada(c)
                    return
            if (mudou_video or mudou_pc) and not mudou:
                # so o video ou o compartilhamento mudou: diz o que foi, sem
                # repetir o estado
                fala = " ".join(t for t in (
                    ch.fala_do_video(
                        antes, (c.video, c.camera, c.video_remoto), c.nome)
                    if mudou_video and not (
                        mudou_pc and c.tela != antes_pc[0]) else "",
                    ch.fala_compartilhamento(antes_pc, (c.tela, c.som_pc))
                    if mudou_pc else "") if t)
                if fala:
                    self.fala.falar(fala, interromper=True)
                self._atualizar_dialogo_chamada(c)
                return
        if not mudou:
            return
        log.info("chamada: %s %s", c.estado, c.motivo)
        if c.estado == ch.TOCANDO:
            self._vigiar_toque(c)
        # com a janela em segundo plano o Windows poderia atrasar o som
        prioridade.chamada_em_curso(c.ativa)
        a = ch.apresentar(c)
        self.SetStatusText(a.situacao)
        if c.estado == ch.CONECTANDO:
            self._anunciar_conexao(c, a.fala)
        elif c.estado == ch.TOCANDO and self._toque_sem_janela(c):
            # sem janela, "Enter atende" nao vale: diz o atalho
            canon = self.atalhos.efetivo("atender_global")
            rec = self.atalhos.efetivo("recusar_global")
            grav = self.atalhos.efetivo("atender_gravar_global")
            fala = a.situacao
            if canon:
                fala += " Para atender, %s." % nucleo_atalhos.texto_falado(
                    canon)
            if grav:
                fala += " Para atender e gravar, %s." % \
                    nucleo_atalhos.texto_falado(grav)
            if rec:
                fala += " Para recusar, %s." % nucleo_atalhos.texto_falado(rec)
            self.fala.falar(fala, interromper=True)
        else:
            self.fala.falar(a.fala, interromper=True)
        toque = a.som in ("toque", "chamando")
        if a.som:
            servico = self._servico_da_conta(c.conta_id)
            bipe(a.som, servico=servico)
            if toque:
                self._repetir_toque(c, c.estado, a.som, servico)
        self._atualizar_dialogo_chamada(c)
        if c.estado == ch.ENCERRADA:
            self.chamada = None

    def _anunciar_conexao(self, c, texto):
        """Atendida a chamada, o som leva alguns segundos para chegar. A fala
        vem um instante depois de o foco ir para o Desligar (o leitor de tela
        cala o que falava ao anunciar o foco) e se repete algumas vezes,
        para o silencio nao parecer que travou."""
        def ainda_conectando():
            return self.chamada is c and c.estado == ch.CONECTANDO

        def dizer():
            if ainda_conectando():
                self.fala.falar(texto, interromper=True)

        def lembrar(n):
            if not ainda_conectando():
                return
            self.fala.falar(ch.FALA_AINDA_CONECTANDO)
            if n < ch.LEMBRETES_AO_CONECTAR:
                wx.CallLater(ch.INTERVALO_DO_LEMBRETE_MS,
                             lambda: lembrar(n + 1))
        wx.CallLater(ch.ATRASO_DA_FALA_AO_ATENDER_MS, dizer)
        wx.CallLater(ch.ATRASO_DA_FALA_AO_ATENDER_MS
                     + ch.INTERVALO_DO_LEMBRETE_MS, lambda: lembrar(1))

    def _repetir_toque(self, c, estado, som, servico=""):
        """Repete o toque enquanto a chamada continua no mesmo estado, so
        depois de o som terminar (um arquivo escolhido pode ser longo). Uma so
        cadeia por chamada: atualizar a janela nao acrescenta outra repeticao."""
        anterior = getattr(self, "_timer_toque", None)
        if anterior is not None:
            anterior.Cancel()
        self._timer_toque = None

        def de_novo():
            self._timer_toque = None
            if self.chamada is c and c.estado == estado:
                bipe(som, servico=servico)
                self._repetir_toque(c, estado, som, servico)

        intervalo = (intervalo_do_tom_de_chamada() if som == "chamando"
                     else INTERVALO_TOQUE_MS)
        ms = max(intervalo, int(1000 * duracao_do_som(som, servico)
                                + PAUSA_ENTRE_TOQUES_MS))
        self._timer_toque = wx.CallLater(ms, de_novo)

    def _atualizar_dialogo_chamada(self, c):
        if self.dlg_chamada is not None and self.dlg_chamada.chamada is c:
            self.dlg_chamada.mostrar()
            if not c.ativa:
                if self.cfg.get("fechar_chamada_ao_encerrar"):
                    self.dlg_chamada.fechar()
                else:
                    self._reexibir(self.dlg_chamada)   # acabou: volta para fechar
            return
        if self._toque_sem_janela(c):
            return
        p = self._provedor_de_chamada(c.conta_id)
        mics, saidas = p.dispositivos_de_audio() if p is not None \
            else ([], [])
        mic, saida = self._dispositivos_da_chamada()
        com_video = bool(p is not None and getattr(p, "suporta_video", False))
        if com_video:
            self._registrar_destino_de_video(p)
        com_tela = bool(p is not None and getattr(p, "suporta_video", False)
                        and hasattr(p, "telas"))
        com_som_pc = bool(p is not None
                          and getattr(p, "suporta_som_pc", False))
        acoes = {
            "camera": self._alternar_camera,
            "trocar_camera": self._trocar_camera,
            "tela": self._alternar_tela,
            "trocar_tela": self._trocar_tela,
            "tela_com_som": self._tela_com_som,
            "som_pc": self._alternar_som_pc,
            "trocar_som_pc": self._trocar_som_pc,
            "atender": self._atender_chamada,
            "atender_gravar": self._atender_gravando,
            "gravar": self._alternar_gravacao_da_chamada,
            "recusar": self._desligar_chamada,
            "desligar": self._desligar_chamada,
            "silenciar": self._silenciar_chamada,
            "ensurdecer": self._alternar_ensurdecer,
            "tempo": self._falar_tempo_da_chamada,
            "menu_membro": self._menu_membro_da_chamada,
            "volume_membro": self._volume_membro_da_chamada,
            "permanecer": self._permanecer_na_chamada,
            "trocar": self._trocar_dispositivos,
            "adicionar": self._adicionar_participantes,
        }
        self.dlg_chamada = DialogoChamada(
            self, c, acoes, lambda t: self.fala.falar(t, interromper=True),
            mics, saidas, mic, saida, ao_fechar=self._chamada_fechada,
            ao_ocultar=lambda d: self._ocultar_janela(d, "Janela da chamada"),
            cameras=p.cameras() if com_video else (),
            camera=self.cfg.get("chamada_camera") or "",
            telas=[n for n, _ in p.telas()] if com_tela else (),
            tela=self.cfg.get("chamada_tela") or "",
            saidas_pc=p.saidas_do_computador() if com_som_pc else (),
            saida_pc=self.cfg.get("chamada_saida_pc") or "",
            tela_com_som=bool(self.cfg.get("chamada_tela_com_som")),
            cfg=self.cfg)
        self.dlg_chamada.ao_interagir = self._chamada_interagiu
        self.dlg_chamada.Show()
        if hasattr(self.dlg_chamada, "Raise"):
            self.dlg_chamada.Raise()

    def _toque_sem_janela(self, c):
        """Chamada recebida que ainda nao foi atendida, com a opcao de abrir a
        janela desmarcada e um atalho de atender escolhido: a janela fica
        fechada para o foco nao sair de onde a pessoa digita e a barra de
        espaco nao atender sem querer. Sem o atalho, a janela abre (e o unico
        jeito de atender)."""
        if self.cfg.get("chamada_janela_ao_tocar") or not c.entrante:
            return False
        if c.estado not in (ch.TOCANDO, ch.ENCERRADA):
            return False
        return bool(self.atalhos.efetivo("atender_global")
                    or self.atalhos.efetivo("atender_gravar_global"))

    def _chamada_fechada(self):
        self.dlg_chamada = None

    # ---- toque que nao acaba (atendida ou ignorada no celular)
    def _chamada_interagiu(self):
        self._toque_ultima_interacao = time.monotonic()

    def _vigiar_toque(self, c):
        """Chamada recebida tocando: a cada 5 s confere se passaram 90 s sem
        ninguem mexer na janela. Se sim, recusa; se o provedor nao avisar o
        fim, fecha a chamada aqui mesmo, para o WhatsApp voltar a receber."""
        self._toque_ultima_interacao = time.monotonic()

        def conferir():
            if self.chamada is not c or c.estado != ch.TOCANDO:
                return
            parado = time.monotonic() - self._toque_ultima_interacao
            if not ch.deve_recusar_por_inatividade(
                    c.estado, c.entrante, parado):
                wx.CallLater(5000, conferir)
                return
            log.info("chamada tocando ha %d s sem interacao: recusando",
                     int(parado))
            try:
                p = self._provedor_de_chamada(c.conta_id)
                if p is not None:
                    p.encerrar_chamada(c.conversa_id)
            except Exception:
                log.exception("recusa por inatividade falhou")
            wx.CallLater(ch.ESPERA_DO_FIM_FORCADO_MS, forcar)

        def forcar():
            if self.chamada is not c or c.estado == ch.ENCERRADA:
                return
            log.info("chamada sem aviso de fim apos recusar: fechando aqui")
            c.aplicar(ch.ENCERRADA, ch.RECUSADA)
            self.chamada = None
            prioridade.chamada_em_curso(False)
            self.SetStatusText("")
            if self.dlg_chamada is not None and self.dlg_chamada.chamada is c:
                self.dlg_chamada.fechar()
            self.fala.falar("Chamada recusada por falta de resposta.",
                            interromper=True)
        wx.CallLater(5000, conferir)

    # ---------------------- chamadas em grupo do WhatsApp (experimental)
    def _chamada_em_grupo_disponivel(self, conv):
        """Grupo do WhatsApp, com a caixa das chamadas em grupo marcada e a
        DLL sabendo ligar para grupos."""
        if conv is None or conv.tipo != "grupo":
            return False
        if not self.cfg.get("chamada_grupo_whatsapp"):
            return False
        p = self.contas.provedor(conv.conta_id) if self.contas else None
        return bool(p is not None
                    and getattr(p, "suporta_chamada_em_grupo", False))

    def _chamada_em_andamento_de(self, conv):
        """O id da chamada em grupo que ainda dura nesta conversa, ou ''."""
        if conv is None or not self.cfg.get("chamada_em_andamento_whatsapp"):
            return ""
        return self.em_andamento.get(conv.chave, "")

    def _rotulo_do_botao_de_grupo(self, conv):
        """O texto do botao de chamada numa conversa de grupo ou canal, ou ''
        se nao ha o que fazer (o botao some)."""
        if self._chat_de_voz_disponivel(conv):
            return "Entrar no chat de voz"
        if self._chamada_em_grupo_disponivel(conv):
            if self._chamada_em_andamento_de(conv):
                return "Entrar na chamada em andamento"
            return "Iniciar chamada em grupo"
        return ""

    def _atualizar_botao_de_chamada(self):
        conv = self.indice.get(self.atual) if self.atual is not None else None
        if conv is None or conv.tipo == "privada":
            return
        rotulo = self._rotulo_do_botao_de_grupo(conv)
        if rotulo and self.botao_chamada.GetLabel() != rotulo:
            self.botao_chamada.SetLabel(rotulo)
        mostrar = bool(rotulo) and self.lista_msgs.IsShown()
        if self.botao_chamada.IsShown() != mostrar:
            self.botao_chamada.Show(mostrar)
        self.painel.Layout()

    @seguro
    def _ligar_para_grupo(self, conv, video=False):
        """Liga para o grupo ou, se ha chamada em andamento, entra nela. Com
        `video` (e a caixa do video em grupo), a chamada leva a camera."""
        if self.estados.get(conv.conta_id) != ev.CONECTADA:
            bipe("erro")
            self.fala.falar("A conta não está conectada. Nada foi ligado.",
                            interromper=True)
            return
        p = self._provedor_de_chamada(conv.conta_id)
        mic, saida = self._dispositivos_da_chamada()
        video_em_grupo = bool(getattr(p, "suporta_video_em_grupo", False))
        if video and not video_em_grupo:
            bipe("erro")
            self.fala.falar(
                "Vídeo em chamada em grupo está desligado. Marque Vídeo nas "
                "chamadas em grupo do WhatsApp em Configurações, Recursos "
                "experimentais.", interromper=True)
            return
        camera = ((self.cfg.get("chamada_camera") or "")
                  if video_em_grupo else None)
        if video_em_grupo:
            self._registrar_destino_de_video(p)
        em_andamento = self._chamada_em_andamento_de(conv)
        if em_andamento:
            log.info("entrando na chamada em grupo em andamento (%s)",
                     conv.conta_id)
            self.fala.falar("Entrando na chamada em grupo de %s. %s" % (
                conv.nome, "Recurso experimental."), interromper=True)
            p.entrar_chamada_em_andamento(conv.id, em_andamento, mic, saida,
                                          camera if video else None)
            return
        log.info("ligando para um grupo (%s)%s", conv.conta_id,
                 " com vídeo" if video else "")
        if video:
            p.ligar(conv.id, mic, saida, video=True, camera=camera)
        else:
            p.ligar(conv.id, mic, saida)

    # ---------------------- chamadas por link do WhatsApp (experimental)
    def _contas_de_chamada_por_link(self):
        return [c for c in self._contas_do_servico("whatsapp") if getattr(
            self.contas.provedor(c[0]), "suporta_chamada_por_link", False)]

    def _contas_de_chamada_no_navegador(self):
        """Contas Meet/Teams conectadas que abrem a chamada no navegador."""
        achadas = []
        for servico in ("meet", "teams"):
            for c in self._contas_do_servico(servico):
                p = self.contas.provedor(c[0]) if self.contas else None
                if p is not None and getattr(p, "suporta_chamada_por_link", False):
                    achadas.append(c)
        return achadas

    def _conta_para_chamada_por_link(self):
        """(conta_id, provedor) ou (None, None), falando por que."""
        contas = self._contas_de_chamada_por_link()
        if not contas:
            # Meet/Teams abrem a chamada no navegador (motor oculto)
            contas = self._contas_de_chamada_no_navegador()
        if not contas:
            bipe("erro")
            self.fala.falar(
                "Nenhuma conta de Meet, Teams ou WhatsApp conectada abre "
                "chamada. Conecte uma em Configurações, Contas.",
                interromper=True)
            return None, None
        conta_id = contas[0][0]
        if len(contas) > 1:
            conta_id = self._escolher_da_lista(
                "Qual conta", "Usar qual conta?", contas, contas[0][0])
            if conta_id is None:
                return None, None
        return conta_id, self.contas.provedor(conta_id)

    # ------------------------------------------------- árvore do Teams
    def _conta_teams_da_vista(self):
        """(id, provedor) quando o filtro aponta para uma conta só do Teams."""
        if self.contas is None:
            return None, None
        contas = [(d["id"], d["servico"]) for d in self.cfg.contas()
                  if self.estados.get(d["id"]) == ev.CONECTADA]
        cid = pastas_nucleo.conta_unica(self.filtro_conta, contas)
        if not cid or dict(contas).get(cid) != "teams":
            return None, None
        try:
            prov = self.contas.provedor(cid)
        except Exception:                      # noqa: BLE001
            prov = None
        return cid, prov

    def _ajustar_vista_teams(self):
        """Com a conta do Teams em foco: rádio + árvore substituem a lista."""
        if not hasattr(self, "arvore_teams"):
            return
        cid, prov = self._conta_teams_da_vista()
        tem = cid is not None and prov is not None
        for c in (self.radio_teams_equipes, self.radio_teams_conversas):
            if c.IsShown() != tem:
                c.Show(tem)
        if self.arvore_teams.IsShown() != tem:
            self.arvore_teams.Show(tem)
            self.lista_conv.Show(not tem)
        self.Layout()
        if tem:
            self._popular_arvore_teams()

    def _popular_arvore_teams(self, evento=None):
        """A árvore mostra SÓ o filtro do rádio: equipes→canais, ou conversas."""
        arv = getattr(self, "arvore_teams", None)
        if arv is None or not arv.IsShown():
            return
        cid, prov = self._conta_teams_da_vista()
        if prov is None:
            return
        so_equipes = self.radio_teams_equipes.GetValue()
        arv.DeleteAllItems()
        raiz = arv.AddRoot("Teams")
        try:
            if so_equipes:
                for t in prov.equipes():
                    tid = t.get("id") or ""
                    ramo = arv.AppendItem(raiz,
                                          t.get("displayName") or tid or "Equipe")
                    arv.SetItemData(ramo, {"tipo": "equipe", "id": tid,
                                           "nome": t.get("displayName") or tid})
                    for ch in (prov.canais(tid) if tid else []):
                        canal = arv.AppendItem(
                            ramo, ch.get("displayName") or ch.get("id") or "Canal")
                        arv.SetItemData(canal, {
                            "tipo": "canal", "equipe": tid,
                            "id": ch.get("id") or "",
                            "nome": ch.get("displayName") or ""})
                    arv.Expand(ramo)
            else:
                for c in prov.chats():
                    cid_chat = str(c.get("id") or "")
                    nome = (c.get("topic") or c.get("title")
                            or c.get("displayName") or cid_chat)
                    item = arv.AppendItem(raiz, nome)
                    arv.SetItemData(item, {"tipo": "chat", "id": cid_chat,
                                           "nome": nome})
        except Exception as e:                 # noqa: BLE001
            log.warning("árvore do Teams: %s", e)

    def _abrir_do_arvore_teams(self, evento):
        arv = self.arvore_teams
        dados = arv.GetItemData(evento.GetItem())
        if not dados:
            return
        if dados.get("tipo") == "equipe":
            arv.Toggle(evento.GetItem())
            return
        conta_id = self._conta_teams_da_vista()[0]
        if dados.get("tipo") == "canal":
            conversa_id = "canal:%s:%s" % (dados["equipe"], dados["id"])
            nome = dados.get("nome") or conversa_id
        else:
            conversa_id = "chat:" + dados["id"]
            nome = dados.get("nome") or conversa_id
        conv = self.indice.get((conta_id, conversa_id)) or \
            self._garantir_conversa(conta_id, conversa_id, nome)
        self._abrir_conversa(conv)

    def _menu_do_arvore_teams(self, evento):
        """Botão direito: ações do item (abrir, abrir no navegador)."""
        item = evento.GetItem()
        dados = self.arvore_teams.GetItemData(item) or {}
        menu = wx.Menu()
        if dados.get("tipo") in ("canal", "chat"):
            it = menu.Append(wx.ID_ANY, "Abrir a conversa")
            self.Bind(wx.EVT_MENU, seguro(lambda e: self._abrir_do_arvore_teams(
                type("E", (), {"GetItem": lambda s, i=item: i})())), it)
            it = menu.Append(wx.ID_ANY, "Abrir no navegador")
            self.Bind(wx.EVT_MENU, seguro(lambda e: webbrowser.open(
                "https://teams.microsoft.com/")), it)
        elif dados.get("tipo") == "equipe":
            it = menu.Append(wx.ID_ANY, "Expandir ou recolher")
            self.Bind(wx.EVT_MENU,
                      seguro(lambda e: self.arvore_teams.Toggle(item)), it)
        else:
            menu.Destroy()
            return
        self.PopupMenu(menu)
        menu.Destroy()

    # ------------------------------------------------------- Microsoft Teams
    def _teams_login(self):
        """Diálogo de entrada no Teams. Devolve ('pessoal'|'institucional',
        client_id) ou None (cancelado)."""
        from aurora_social.interface.dialogo_teams import DialogoLoginTeams
        # o client id já salvo em alguma conta Teams aparece no campo
        atual = ""
        for d in self.cfg.contas():
            if d.get("servico") == "teams" and d.get("client_id"):
                atual = d["client_id"]
                break
        dlg = DialogoLoginTeams(self, client_id_atual=atual)
        try:
            escolha = dlg.ShowModal()
            modo, client_id = dlg.modo, dlg.client_id
        finally:
            dlg.Destroy()
        return (modo, client_id) if escolha == wx.ID_OK and modo else None

    def _provedor_teams(self, criar=False):
        """O provedor da conta Teams configurada ou, com [criar], de uma
        conta nova (o 'Entrar' tem que funcionar antes de qualquer conta)."""
        for dados in self.cfg.contas():
            if dados.get("servico") != "teams":
                continue
            p = self.contas.provedor(dados["id"]) if self.contas else None
            if p is not None:
                return p
        if criar and self.contas is not None:
            self.contas.adicionar("teams")
            for dados in self.cfg.contas():
                if dados.get("servico") == "teams":
                    p = self.contas.provedor(dados["id"])
                    if p is not None:
                        return p
        self.fala.falar("Não há conta do Teams configurada. Use Novo, "
                        "Nova conta, Microsoft Teams.", interromper=True)
        return None

    def _teams_rodar(self, rotulo, fn):
        """Roda [fn] fora da janela e fala o resultado (a CLI demora)."""
        self.fala.falar("%s..." % rotulo, interromper=True)

        def trabalho():
            try:
                resultado = fn()
            except Exception as e:             # noqa: BLE001
                resultado = "falhou: %s" % e
            wx.CallAfter(self.fala.falar, "%s: %s" % (rotulo, resultado),
                         True)
        threading.Thread(target=trabalho, daemon=True).start()

    def _teams_status(self):
        p = self._provedor_teams()
        if p is None:
            return
        def ler():
            s = p.status_da_sessao()
            d = p.diagnosticar_auth()
            partes = ["conta %s" % ("entrada" if s.get("authenticated") else "fora")]
            if s.get("profile"):
                partes.append("perfil %s" % s["profile"])
            if s.get("reason"):
                partes.append(s["reason"][:80])
            if d:
                partes.append("diagnóstico %s" % (d.get("status") or "lido"))
            return ", ".join(partes)
        self._teams_rodar("Status do Teams", ler)

    def _teams_entrar(self):
        p = self._provedor_teams(criar=True)
        if p is None:
            return
        # Duas entradas, porque são dois mundos: conta institucional pelo
        # Graph da CLI (work/school) e conta pessoal pela página do Teams.
        dlg = wx.MessageDialog(
            self, "Como entrar?\n\nSim: conta institucional (empresa ou "
            "escola).\nNão: conta pessoal (Teams Free).",
            "Entrar no Teams", wx.YES_NO | wx.CANCEL | wx.ICON_QUESTION)
        try:
            r = dlg.ShowModal()
        finally:
            dlg.Destroy()
        if r == wx.ID_CANCEL:
            return
        # institucional: a CLI abre o navegador sozinha e mostra o código
        self._teams_rodar(
            "Entrar no Teams (conta institucional)",
            lambda: "siga as instruções no navegador que abriu"
            if p.iniciar_sessao(device_code=False) else "não entrou")

    def _teams_sair(self):
        p = self._provedor_teams()
        if p is None:
            return
        self._teams_rodar("Sair do Teams",
                          lambda: "ok" if p.sair() else "não saiu")

    def _teams_perfis(self):
        p = self._provedor_teams()
        if p is None:
            return
        perfis = p.perfis()
        if not perfis:
            self.fala.falar("Nenhum perfil do Teams salvo.", interromper=True)
            return
        nomes = [str(x.get("name") or x) if isinstance(x, dict) else str(x)
                 for x in perfis]
        escolha = self._escolher_da_lista(
            "Perfis do Teams", "Qual perfil?", [n for n in nomes], nomes[0])
        if escolha is None:
            return
        self._teams_rodar("Usar o perfil %s" % escolha,
                          lambda: "ok" if p.trocar_perfil(escolha) else "falhou")

    def _teams_config(self):
        p = self._provedor_teams()
        if p is None:
            return
        s = p.status_da_sessao()
        self.fala.falar("Perfil %s, %s."
                        % (s.get("profile", "default"),
                           "autenticado" if s.get("authenticated") else "sem login"),
                        interromper=True)

    def _teams_capacidades(self):
        p = self._provedor_teams()
        if p is None:
            return
        def ler():
            d = p.diagnosticar_auth()
            if not d:
                return "sem diagnóstico (a CLI não respondeu)"
            return ", ".join("%s: %s" % (k, v) for k, v in list(d.items())[:6]
                             if not isinstance(v, (dict, list)))
        self._teams_rodar("Diagnóstico do Teams", ler)

    def _teams_equipes(self):
        p = self._provedor_teams()
        if p is None:
            return
        def ler():
            equipes = p.equipes()
            if not equipes:
                return "nenhuma equipe (entre na conta do Teams)"
            linhas = []
            for t in equipes[:8]:
                tid = t.get("id") or ""
                canais = p.canais(tid)[:4] if tid else []
                linhas.append("%s (%d canais: %s)" % (
                    t.get("displayName") or tid, len(canais),
                    ", ".join(c.get("displayName") or c.get("id") or ""
                              for c in canais)))
            return "; ".join(linhas)
        self._teams_rodar("Equipes", ler)

    def _teams_pessoas(self):
        p = self._provedor_teams()
        if p is None:
            return
        dlg = wx.TextEntryDialog(self, "Nome ou e-mail da pessoa:",
                                "Buscar pessoas")
        try:
            if dlg.ShowModal() != wx.ID_OK:
                return
            texto = dlg.GetValue()
        finally:
            dlg.Destroy()
        if not texto.strip():
            return
        def ler():
            achados = p.buscar_pessoas(texto)
            return "; ".join(a.get("displayName") or a.get("email") or ""
                             for a in achados[:8]) or "ninguém encontrado"
        self._teams_rodar("Buscar pessoas", ler)

    def _teams_chat_novo(self):
        p = self._provedor_teams()
        if p is None:
            return
        dlg = wx.TextEntryDialog(self, "E-mail ou nome exato da pessoa:",
                                "Abrir conversa no Teams")
        try:
            if dlg.ShowModal() != wx.ID_OK:
                return
            texto = dlg.GetValue()
        finally:
            dlg.Destroy()
        if not texto.strip():
            return
        self._teams_rodar(
            "Abrir conversa",
            lambda: "aberta" if p.criar_chat(texto) is not None else "falhou")

    def _teams_gravacoes(self):
        """Presença: a CLI nova expõe presence get/set (a antiga não tinha)."""
        p = self._provedor_teams()
        if p is None:
            return
        def ler():
            d = p.presenca()
            if not d:
                return "sem resposta (entre na conta do Teams)"
            return "%s (%s)" % (d.get("availability") or d.get("status") or "?",
                                d.get("activity") or "")
        self._teams_rodar("Sua presença", ler)

    def _teams_estado_envio(self):
        """Reuniões: lista as do usuário e o link de entrada de cada uma."""
        p = self._provedor_teams()
        if p is None:
            return
        def ler():
            reunioes = p.reunioes()
            if not reunioes:
                return "nenhuma reunião (entre na conta do Teams)"
            linhas = []
            for r in reunioes[:5]:
                mid = r.get("id") or ""
                link = p.link_da_reuniao(mid) if mid else ""
                linhas.append("%s%s" % (r.get("subject") or mid,
                                        (" (%s)" % link[:40]) if link else ""))
            return "; ".join(linhas)
        self._teams_rodar("Reuniões", ler)

    def _teams_instalar_cli(self):
        def instalar():
            from aurora_social.provedores.teams import ProvedorTeams
            achado = ProvedorTeams.instalar_cli()
            return ("instalada em %s" % achado) if achado else "não consegui instalar"
        self._teams_rodar("CLI do Teams", instalar)

    def _teams_criar_reuniao(self):
        """Cria reunião pela CLI e já abre o link na chamada do navegador."""
        p = self._provedor_teams()
        if p is None:
            return
        dlg = wx.TextEntryDialog(self, "Assunto da reunião:", "Criar reunião")
        try:
            if dlg.ShowModal() != wx.ID_OK:
                return
            assunto = dlg.GetValue()
        finally:
            dlg.Destroy()
        def trabalho():
            dados = p.criar_reuniao(assunto=assunto)
            if not isinstance(dados, dict):
                wx.CallAfter(self.fala.falar,
                             "Não consegui criar a reunião (confira o login).",
                             True)
                return
            link = dados.get("joinUrl") or ""
            wx.CallAfter(self._teams_reuniao_criada, link)
        threading.Thread(target=trabalho, daemon=True).start()

    def _teams_reuniao_criada(self, link):
        if not link:
            self.fala.falar("A reunião foi criada, mas sem link de entrada.",
                            interromper=True)
            return
        self.fala.falar("Reunião criada: %s" % link, interromper=True)
        # deixa o link pronto no "entrar por link" e abre na chamada oculta
        if self.motor_navegador is None:
            from aurora_social.nucleo.chamada_navegador import MotorNavegador
            self.motor_navegador = MotorNavegador()
        self.motor_navegador.abrir(link)

    def _teams_arquivos(self, acao):
        """Anexos de canal: listar, enviar ou baixar.

        Precisa de uma conta do Teams e de uma conversa de CANAL aberta
        (equipe e canal vêm do id `canal:<equipe>:<canal>`).
        """
        p = self._provedor_teams()
        if p is None:
            return
        conversa = self._conversa_em_foco()
        if conversa is None or not str(conversa.id).startswith("canal:"):
            self.fala.falar("Abra um canal do Teams primeiro (árvore em "
                            "Equipes e canais).", interromper=True)
            return
        _, equipe, canal = (conversa.id.split(":", 2) + ["", ""])[:3]
        if acao == "listar":
            def ler():
                arquivos = p.listar_arquivos(equipe, canal)
                if not arquivos:
                    return "nenhum arquivo no canal"
                return "; ".join("%s (%s)" % (a.get("name") or a.get("id"),
                                              a.get("id") or "")
                                 for a in arquivos[:10])
            self._teams_rodar("Arquivos do canal", ler)
            return
        if acao == "enviar":
            dlg = wx.FileDialog(self, "Arquivo para enviar ao canal",
                                wildcard="Todos os arquivos (*.*)|*.*",
                                style=wx.FD_OPEN | wx.FD_FILE_MUST_EXIST)
            try:
                if dlg.ShowModal() != wx.ID_OK:
                    return
                caminho = dlg.GetPath()
            finally:
                dlg.Destroy()
            self._teams_rodar(
                "Enviar arquivo",
                lambda: "enviado" if p.enviar_arquivo(equipe, canal, caminho)
                else "falhou")
            return
        # baixar: escolhe da lista do canal e pergunta o destino
        arquivos = p.listar_arquivos(equipe, canal)
        if not arquivos:
            self.fala.falar("Nenhum arquivo no canal.", interromper=True)
            return
        nomes = ["%s (%s)" % (a.get("name") or a.get("id"), a.get("id") or "")
                 for a in arquivos]
        escolha = self._escolher_da_lista("Baixar arquivo",
                                         "Qual arquivo?", nomes, nomes[0])
        if escolha is None:
            return
        indice = nomes.index(escolha)
        arquivo_id = arquivos[indice].get("id") or ""
        dlg = wx.DirDialog(self, "Pasta para salvar o arquivo")
        try:
            if dlg.ShowModal() != wx.ID_OK:
                return
            destino = dlg.GetPath()
        finally:
            dlg.Destroy()
        self._teams_rodar(
            "Baixar arquivo",
            lambda: "baixado em %s" % destino
            if p.baixar_arquivo(equipe, canal, arquivo_id, destino) else "falhou")

    def _teams_msg(self, acao):
        """Ação na mensagem selecionada da conversa em foco."""
        p = self._provedor_teams()
        if p is None:
            return
        conversa = self._conversa_em_foco()
        msg = self._mensagem_selecionada()
        if conversa is None or msg is None:
            self.fala.falar("Abra um canal ou conversa do Teams e selecione "
                            "uma mensagem primeiro.", interromper=True)
            return
        if acao == "responder":
            dlg = wx.TextEntryDialog(self, "Resposta:", "Responder à mensagem")
            try:
                if dlg.ShowModal() != wx.ID_OK:
                    return
                texto = dlg.GetValue()
            finally:
                dlg.Destroy()
            if texto.strip():
                self._teams_rodar(
                    "Responder",
                    lambda: "enviada" if p.responder(conversa.id, msg.id, texto)
                    is not None else "falhou")
            return
        if acao == "reagir":
            reacoes = ["like", "heart", "laugh", "surprised", "sad", "angry"]
            nome = self._escolher_da_lista("Reagir", "Qual reação?",
                                          reacoes, reacoes[0])
            if nome is None:
                return
            self._teams_rodar(
                "Reagir",
                lambda: "ok" if p.reagir(conversa.id, msg.id, nome) is not None
                else "falhou")
            return
        if acao == "editar":
            dlg = wx.TextEntryDialog(self, "Novo texto:", "Editar a mensagem",
                                     value=msg.texto or "")
            try:
                if dlg.ShowModal() != wx.ID_OK:
                    return
                texto = dlg.GetValue()
            finally:
                dlg.Destroy()
            if texto.strip():
                self._teams_rodar(
                    "Editar",
                    lambda: "ok" if p.editar_mensagem(conversa.id, msg.id, texto)
                    is not None else "falhou")
            return
        if acao == "apagar":
            dlg = wx.MessageDialog(self, "Apagar a mensagem selecionada?",
                                  "Apagar", wx.YES_NO | wx.ICON_WARNING)
            try:
                if dlg.ShowModal() != wx.ID_YES:
                    return
            finally:
                dlg.Destroy()
            self._teams_rodar(
                "Apagar", lambda: "apagada" if p.apagar_mensagem(msg) else "falhou")
            return
        if acao == "fixar":
            self._teams_rodar(
                "Fixar",
                lambda: "ok" if p.fixar_mensagem(conversa.id, msg.id)
                is not None else "falhou")
            return
        # anexos: lista e oferece baixar
        def trabalho():
            anexos = p.anexos_da_mensagem(conversa.id, msg.id)
            wx.CallAfter(self._teams_anexos_listados, p, conversa.id, msg.id,
                         anexos)
        threading.Thread(target=trabalho, daemon=True).start()

    def _teams_anexos_listados(self, p, conversa_id, msg_id, anexos):
        if not anexos:
            self.fala.falar("A mensagem não tem anexos.", interromper=True)
            return
        nomes = [a.get("name") or a.get("id") or "anexo" for a in anexos]
        escolha = self._escolher_da_lista("Anexos", "Qual anexo?",
                                         nomes, nomes[0])
        if escolha is None:
            return
        dlg = wx.DirDialog(self, "Pasta para salvar o anexo")
        try:
            if dlg.ShowModal() != wx.ID_OK:
                return
            destino = dlg.GetPath()
        finally:
            dlg.Destroy()
        self._teams_rodar(
            "Baixar anexo",
            lambda: "salvo em %s" % destino
            if p.baixar_anexo(conversa_id, msg_id, destino) else "falhou")

    def _teams_buscar(self, tipo):
        p = self._provedor_teams()
        if p is None:
            return
        dlg = wx.TextEntryDialog(self, "O que buscar:", "Buscar no Teams")
        try:
            if dlg.ShowModal() != wx.ID_OK:
                return
            texto = dlg.GetValue()
        finally:
            dlg.Destroy()
        if not texto.strip():
            return
        def ler():
            achados = (p.buscar_mensagens(texto) if tipo == "mensagens"
                       else p.buscar_equipes(texto))
            if not achados:
                return "nada encontrado"
            return "; ".join(str(a.get("subject") or a.get("displayName")
                                  or a.get("name") or a.get("id") or "")
                             for a in achados[:8])
        self._teams_rodar("Buscar %s" % tipo, ler)

    def _teams_tags(self):
        p = self._provedor_teams()
        if p is None:
            return
        equipe = ""
        conversa = self._conversa_em_foco()
        if conversa is not None and str(conversa.id).startswith("canal:"):
            equipe = conversa.id.split(":", 2)[1]
        if not equipe:
            self.fala.falar("Abra um canal do Teams primeiro.", interromper=True)
            return
        def ler():
            tags = p.tags(equipe)
            return "; ".join(t.get("displayName") or t.get("id") or ""
                             for t in tags[:10]) or "nenhuma tag"
        self._teams_rodar("Tags da equipe", ler)

    # ----------------------------------------------------- Google Meet
    def _conta_meet_da_vista(self):
        """(id, provedor) quando o filtro aponta para uma conta só do Meet."""
        if self.contas is None:
            return None, None
        contas = [(d["id"], d["servico"]) for d in self.cfg.contas()]
        cid = pastas_nucleo.conta_unica(self.filtro_conta, contas)
        if not cid or dict(contas).get(cid) != "meet":
            return None, None
        try:
            prov = self.contas.provedor(cid)
        except Exception:                      # noqa: BLE001
            prov = None
        return cid, prov

    def _ajustar_vista_meet(self):
        """Com a conta do Meet em foco: a árvore de reuniões aparece."""
        if not hasattr(self, "arvore_meet"):
            return
        cid, prov = self._conta_meet_da_vista()
        tem = cid is not None and prov is not None
        for c in (self.rot_meet, self.arvore_meet, self.botao_meet_criar,
                  self.botao_meet_entrar, self.botao_meet_atualizar):
            if c.IsShown() != tem:
                c.Show(tem)
        # a árvore de reuniões SUBSTITUI a lista de conversas (como a do
        # Discord e a do Teams): sem isso as duas aparecem ao mesmo tempo
        if self.lista_conv.IsShown() != (not tem):
            self.lista_conv.Show(not tem)
        self.Layout()
        if tem:
            self._popular_arvore_meet()

    def _popular_arvore_meet(self, evento=None):
        """As reuniões do histórico (conferenceRecords) na árvore do Meet."""
        arv = getattr(self, "arvore_meet", None)
        if arv is None or not arv.IsShown():
            return
        cid, prov = self._conta_meet_da_vista()
        if prov is None:
            return
        arv.DeleteAllItems()
        raiz = arv.AddRoot("Meet")
        try:
            dados = prov.historico(limite=25) or {}
        except Exception as e:                 # noqa: BLE001
            log.warning("árvore do Meet: %s", e)
            return
        for r in dados.get("conferenceRecords") or []:
            nome = r.get("name") or ""
            inicio = (r.get("startTime") or "")[:16].replace("T", " ")
            rot = "%s  (%s)" % (r.get("space") or nome, inicio)
            item = arv.AppendItem(raiz, rot)
            arv.SetItemData(item, {"tipo": "registro", "nome": nome,
                                   "space": r.get("space") or ""})

    def _abrir_do_arvore_meet(self, evento):
        dados = self.arvore_meet.GetItemData(evento.GetItem())
        if not dados:
            return
        if dados.get("tipo") == "registro":
            self._meet_mostrar_registro(dados)

    def _meet_mostrar_registro(self, dados):
        """A janela só de leitura com os detalhes da reunião escolhida.

        Lê pela API fora da janela: registro, participantes, sessões,
        gravações e transcrições; depois mostra tudo numa caixa que o
        usuário lê mas não edita.
        """
        cid, prov = self._conta_meet_da_vista()
        if prov is None:
            return
        nome = dados.get("nome") or ""

        def trabalho():
            linhas = []
            try:
                r = prov.registro(nome) or {}
                linhas.append("Reunião: %s" % (r.get("space") or nome))
                linhas.append("Início: %s" % (r.get("startTime") or "?"))
                linhas.append("Fim: %s" % (r.get("endTime") or "em andamento"))
                linhas.append("Código: %s" % (r.get("expireTime") or ""))
                participantes = ((prov.participantes(nome) or {})
                                 .get("participants") or [])
                linhas.append("")
                linhas.append("Participantes (%d):" % len(participantes))
                for x in participantes:
                    quem = (x.get("signedinUser") or x.get("anonymousUser")
                            or x.get("phoneUser") or {}).get("displayName") or "?"
                    linhas.append("  - %s  (%s a %s)" % (
                        quem, (x.get("earliestStartTime") or "")[:19],
                        (x.get("latestEndTime") or "")[:19]))
                g = ((prov.gravacoes(nome) or {}).get("recordings") or [])
                linhas.append("Gravações: %d" % len(g))
                t = ((prov.transcricoes(nome) or {}).get("transcripts") or [])
                linhas.append("Transcrições: %d" % len(t))
                for x in t[:3]:
                    tid = (x.get("name") or "").split("/")[-1]
                    entradas = ((prov.entradas_da_transcricao(nome, tid) or {})
                                .get("transcriptEntries") or [])
                    linhas.append("  transcrição %s: %d entradas" % (
                        tid[:12], len(entradas)))
                    for e in entradas[:5]:
                        linhas.append("     %s: %s" % (
                            e.get("participant") or "?",
                            (e.get("text") or "")[:80]))
            except Exception as e:             # noqa: BLE001
                linhas.append("Falhou ao ler: %s" % e)
            wx.CallAfter(self._meet_mostrar_caixa, nome, "\n".join(linhas))

        threading.Thread(target=trabalho, daemon=True).start()

    def _meet_mostrar_caixa(self, nome, texto):
        """Caixa somente leitura (o texto é copiável) com os detalhes."""
        dlg = wx.Dialog(self, title="Reunião do Meet: %s" % (nome or ""))
        sizer = wx.BoxSizer(wx.VERTICAL)
        caixa = wx.TextCtrl(dlg, value=texto,
                            style=wx.TE_MULTILINE | wx.TE_READONLY,
                            size=(560, 380))
        sizer.Add(caixa, 1, wx.ALL | wx.EXPAND, 12)
        botao = wx.Button(dlg, wx.ID_OK, "Fechar")
        sizer.Add(botao, 0, wx.ALL | wx.ALIGN_RIGHT, 12)
        botao.Bind(wx.EVT_BUTTON, lambda e: dlg.EndModal(wx.ID_OK))
        dlg.SetSizerAndFit(sizer)
        dlg.ShowModal()
        dlg.Destroy()

    def _menu_do_arvore_meet(self, evento):
        """Botão direito numa reunião: participantes, gravações, transcrições,
        entrar pelo link e encerrar."""
        item = evento.GetItem()
        dados = self.arvore_meet.GetItemData(item) or {}
        if dados.get("tipo") != "registro":
            return
        menu = wx.Menu()
        acoes = {
            menu.Append(wx.ID_ANY, "Ver os participantes"): lambda: self._meet_participantes(dados),
            menu.Append(wx.ID_ANY, "Ver as gravações"): lambda: self._meet_artefatos(dados, "gravacoes"),
            menu.Append(wx.ID_ANY, "Ver as transcrições"): lambda: self._meet_artefatos(dados, "transcricoes"),
            menu.Append(wx.ID_ANY, "Entrar na reunião pelo link"): lambda: self._meet_abrir(dados),
            menu.Append(wx.ID_ANY, "Encerrar a conferência ativa"): lambda: self._meet_encerrar(dados),
        }
        for it in acoes:
            self.Bind(wx.EVT_MENU, seguro(lambda e, f=acoes[it]: f()), it)
        self.PopupMenu(menu)
        menu.Destroy()

    def _meet_participantes(self, dados):
        cid, prov = self._conta_meet_da_vista()
        if prov is None:
            return
        def ler():
            conf = (dados["nome"] or "").split("/")[-1]
            itens = ((prov.participantes(conf) or {}).get("participants") or [])
            return "; ".join(
                ((x.get("signedinUser") or x.get("anonymousUser") or
                  x.get("phoneUser") or {}).get("displayName") or "?")
                for x in itens[:10]) or "ninguém registrado"
        self._teams_rodar("Participantes", ler)

    def _meet_artefatos(self, dados, tipo):
        cid, prov = self._conta_meet_da_vista()
        if prov is None:
            return
        def ler():
            conf = (dados["nome"] or "").split("/")[-1]
            if tipo == "gravacoes":
                itens = ((prov.gravacoes(conf) or {}).get("recordings") or [])
                return "%d gravação(ões)" % len(itens)
            itens = ((prov.transcricoes(conf) or {}).get("transcripts") or [])
            return "%d transcrição(ões)" % len(itens)
        self._teams_rodar("Artefatos da reunião", ler)

    def _meet_abrir(self, dados):
        cid, prov = self._conta_meet_da_vista()
        if prov is None:
            return
        conversa_id = "space:" + (dados.get("space") or "").split("/")[-1]
        link = prov.abrir_chamada(conversa_id)
        self.fala.falar("Abrindo %s na chamada." % link, interromper=True)

    def _meet_encerrar(self, dados):
        cid, prov = self._conta_meet_da_vista()
        if prov is None:
            return
        dlg = wx.MessageDialog(self, "Encerrar a conferência ativa desta reunião?",
                              "Encerrar", wx.YES_NO | wx.ICON_WARNING)
        try:
            if dlg.ShowModal() != wx.ID_YES:
                return
        finally:
            dlg.Destroy()
        def encerrar():
            # a API só encerra conferências ativas E de spaces criados pelo
            # app: sem uma, ela responde 400 (NO_ACTIVE_CONFERENCE) ou 403
            espaco = dados.get("space") or ""
            if prov.encerrar(espaco) is not None:
                return "encerrada"
            return ("não há conferência ativa nessa reunião, ou ela não foi "
                    "criada por este app (a API só encerra as do app)")
        self._teams_rodar("Encerrar a reunião", encerrar)

    def _meet_criar(self, evento=None):
        cid, prov = self._conta_meet_da_vista()
        if prov is None:
            return
        def trabalho():
            space = prov.criar_reuniao()
            wx.CallAfter(self._meet_reuniao_criada, space or {})
        threading.Thread(target=trabalho, daemon=True).start()

    def _meet_reuniao_criada(self, space):
        link = space.get("meetingUri") or ""
        if not link:
            self.fala.falar("Não consegui criar a reunião.", interromper=True)
            return
        self.fala.falar("Reunião criada: %s. Abrindo a sala." % link,
                        interromper=True)
        # criar reunião já entra na sala dela (o navegador oculto)
        cid, prov = self._conta_meet_da_vista()
        if prov is not None:
            prov.entrar_chamada_por_link(link)
        self._popular_arvore_meet()

    def _meet_entrar(self, evento=None):
        cid, prov = self._conta_meet_da_vista()
        if prov is None:
            return
        dlg = wx.TextEntryDialog(self, "Cole o link ou o código da reunião:",
                                "Entrar no Meet")
        try:
            if dlg.ShowModal() != wx.ID_OK:
                return
            texto = dlg.GetValue()
        finally:
            dlg.Destroy()
        if texto.strip():
            prov.entrar_chamada_por_link(texto)
            self.fala.falar("Abrindo a chamada no navegador oculto.",
                            interromper=True)

    def _meet_atualizar(self, evento=None):
        self._popular_arvore_meet()
        self.fala.falar("Lista de reuniões atualizada.", interromper=True)

    @seguro
    def _nav_clicar(self, acao):
        """Chamada no navegador (Meet/Teams): clica o botão da ação na aba
        oculta. O clique roda no motor (thread própria), nunca aqui."""
        motor = self.motor_navegador
        if motor is None or not getattr(motor, "_ws", None):
            bipe("erro")
            self.fala.falar("Não há chamada do navegador aberta.",
                            interromper=True)
            return
        feitos = motor.clicar(acao)
        if feitos:
            self.fala.falar("Botão de %s acionado." % acao.replace("_", " "),
                            interromper=True)
        else:
            bipe("erro")
            self.fala.falar("Não achei o botão de %s na página da chamada. "
                            "Os nomes dos botões podem ter mudado."
                            % acao.replace("_", " "), interromper=True)

    @seguro
    def _nav_mostrar(self):
        motor = self.motor_navegador
        if motor is None:
            self.fala.falar("Não há chamada do navegador aberta.",
                            interromper=True)
            return
        motor.mostrar()
        self.fala.falar("Mostrando a janela da chamada.", interromper=True)

    @seguro
    def _nav_encerrar(self):
        motor = self.motor_navegador
        if motor is None:
            self.fala.falar("Não há chamada do navegador aberta.",
                            interromper=True)
            return
        motor.fechar()
        self.motor_navegador = None
        self.fala.falar("Chamada encerrada.", interromper=True)

    @seguro
    def _entrar_em_chamada_por_link(self):
        """Menu Chamadas: pergunta o link da chamada e segue o mesmo caminho
        de abrir o link de uma mensagem.

        No Meet e no Teams a chamada é pelo navegador: o provedor sabe abrir
        o link (ou o código da reunião) direto.
        """
        conta_id, prov = self._conta_para_chamada_por_link()
        if prov is None:
            return
        if hasattr(prov, "entrar_chamada_por_link") and getattr(
                prov, "servico", "") in ("meet", "teams"):
            dlg = wx.TextEntryDialog(
                self, "Cole o link ou o código da reunião:",
                "Entrar em chamada por link")
            try:
                if dlg.ShowModal() != wx.ID_OK:
                    return
                texto = dlg.GetValue()
            finally:
                dlg.Destroy()
            if not texto.strip():
                return
            # o motor (Chrome oculto + websocket do CDP) nasce aqui, uma vez
            if self.motor_navegador is None:
                from aurora_social.nucleo.chamada_navegador import MotorNavegador
                self.motor_navegador = MotorNavegador()
                prov.motor = self.motor_navegador
            self.fala.falar("Abrindo a chamada no navegador.", interromper=True)
            prov.entrar_chamada_por_link(texto)
            self.fala.falar(
                "Chamada aberta. Os botões de microfone, tela e mão ficam no "
                "menu Chamadas.", interromper=True)
            return
        dlg = wx.TextEntryDialog(
            self, "Cole o link da chamada (call.whatsapp.com):",
            "Entrar em chamada por link")
        try:
            if dlg.ShowModal() != wx.ID_OK:
                return
            texto = dlg.GetValue()
        finally:
            dlg.Destroy()
        info = links_externos.interpretar(texto)
        if not info or info.get("acao") != "chamada":
            bipe("erro")
            self.fala.falar("Isso não parece um link de chamada do "
                            "WhatsApp.", interromper=True)
            return
        self._confirmar_chamada_por_link(
            conta_id, prov, info["codigo"], info["video"])

    def _confirmar_chamada_por_link(self, conta_id, prov, codigo, video):
        """Consulta o link (fora da janela) e, se a pessoa confirmar, entra."""
        if self.estados.get(conta_id) != ev.CONECTADA:
            bipe("erro")
            self.fala.falar("A conta não está conectada.", interromper=True)
            return
        self.fala.falar("Consultando o link da chamada...", interromper=True)

        def trabalho():
            try:
                dados, erro = prov.previa_da_chamada_por_link(codigo, video)
            except Exception:
                log.exception("prévia do link de chamada")
                dados, erro = {}, "Não consegui consultar o link."
            wx.CallAfter(self._perguntar_chamada_por_link, prov, codigo,
                         video, dados, erro)
        threading.Thread(target=trabalho, daemon=True,
                         name="previa-link-chamada").start()

    @seguro
    def _perguntar_chamada_por_link(self, prov, codigo, video, dados, erro):
        if erro:
            bipe("erro")
            self.fala.falar(erro, interromper=True)
            wx.MessageBox(erro, NOME, wx.OK | wx.ICON_WARNING, self)
            return
        partes = ["Entrar na chamada por link?"]
        if dados.get("video") or video:
            partes.append("É uma chamada de vídeo. A sua câmera começa "
                          "desligada.")
        if dados.get("approval") and not dados.get("admin"):
            partes.append("O anfitrião precisa aprovar a sua entrada.")
        pergunta = " ".join(partes)
        self.fala.falar(pergunta, interromper=True)
        if wx.MessageBox(pergunta, NOME, wx.YES_NO | wx.ICON_QUESTION,
                         self) != wx.YES:
            return
        mic, saida = self._dispositivos_da_chamada()
        self.fala.falar("Entrando na chamada por link. Recurso "
                        "experimental.", interromper=True)
        prov.entrar_chamada_por_link(codigo, bool(video), mic, saida)

    def _chamada_por_link_em_curso(self):
        """(chamada, provedor) da chamada por link em andamento; fala por que
        não, se não há."""
        c = self.chamada
        p = self._provedor_de_chamada(c.conta_id) if c else None
        if c is None or not c.ativa or p is None or \
                not str(c.conversa_id).startswith("link:"):
            self.fala.falar("Isso só vale dentro de uma chamada por link.",
                            interromper=True)
            return None, None
        return c, p

    @seguro
    def _sala_de_espera_da_chamada(self):
        """Quem espera para entrar na chamada por link: deixar entrar ou
        recusar."""
        c, p = self._chamada_por_link_em_curso()
        if c is None:
            return
        espera, anfitriao = p.sala_de_espera_da_chamada(c.conversa_id)
        if not anfitriao:
            self.fala.falar("Só quem administra o link vê a sala de espera.",
                            interromper=True)
            return
        if not espera:
            self.fala.falar("Não há ninguém esperando para entrar.",
                            interromper=True)
            return
        dono = self.dlg_chamada if self.dlg_chamada is not None and \
            self.dlg_chamada.IsShown() else self
        dlg = DialogoConvidar(
            dono, espera, "a chamada", "Sala de espera",
            "Quem está esperando para entrar em %s", "&Escolher")
        try:
            if dlg.ShowModal() != wx.ID_OK:
                return
            escolhidos = dlg.escolhidos()
        finally:
            dlg.Destroy()
        if not escolhidos:
            self.fala.falar("Ninguém foi marcado.", interromper=True)
            return
        r = wx.MessageBox(
            "Deixar entrar as %d pessoas marcadas? Sim deixa entrar, Não "
            "recusa." % len(escolhidos) if len(escolhidos) != 1 else
            "Deixar entrar a pessoa marcada? Sim deixa entrar, Não recusa.",
            NOME, wx.YES_NO | wx.CANCEL | wx.ICON_QUESTION, dono)
        if r == wx.CANCEL:
            return
        p.tratar_sala_de_espera(c.conversa_id, [a for a, _n in escolhidos],
                                r == wx.YES)

    @seguro
    def _alternar_aprovacao(self):
        c, p = self._chamada_por_link_em_curso()
        if c is None:
            return
        ligado = not p.aprovacao_para_entrar(c.conversa_id)
        p.exigir_aprovacao_na_chamada(c.conversa_id, ligado)

    @seguro
    def _reagir_na_chamada(self):
        c, p = self._chamada_por_link_em_curso()
        if c is None:
            return
        emoji = self._escolher_da_lista(
            "Reagir", "Reagir com:",
            [(e, "%s %s" % (e, n)) for e, n in REACOES_DA_CHAMADA], "👍")
        if emoji:
            p.reagir_na_chamada(c.conversa_id, emoji)

    @seguro
    def _falar_maos_levantadas(self):
        c, p = self._chamada_por_link_em_curso()
        if c is None:
            return
        nomes = p.maos_levantadas_na_chamada(c.conversa_id)
        if not nomes:
            self.fala.falar("Ninguém está com a mão levantada.",
                            interromper=True)
        else:
            self.fala.falar("Mão levantada: %s." % ", ".join(nomes),
                            interromper=True)

    @seguro
    def _escolher_video_da_chamada(self):
        """Ver só o vídeo de uma pessoa, ou voltar para a grade com todos."""
        c, p = self._chamada_por_link_em_curso()
        if c is None:
            return
        pessoas = p.participantes_com_video_na_chamada(c.conversa_id)
        if not pessoas:
            self.fala.falar("Ninguém mandou vídeo ainda.", interromper=True)
            return
        escolhas = [("", "Todos, em grade")] + pessoas
        quem = self._escolher_da_lista(
            "Vídeo", "Ver o vídeo de quem:", escolhas, "")
        if quem is None:
            return
        p.escolher_video_na_chamada(c.conversa_id, quem or None)
        self.fala.falar("Mostrando o vídeo de %s." % next(
            r for v, r in escolhas if v == quem).lower()
            if quem else "Mostrando todos, em grade.", interromper=True)

    @seguro
    def _ver_historico_da_chamada(self):
        c, p = self._chamada_por_link_em_curso()
        if c is None:
            return
        linhas = p.historico_da_chamada_por_link(c.conversa_id)
        if not linhas:
            self.fala.falar("Ainda não aconteceu nada na chamada.",
                            interromper=True)
            return
        self._escolher_da_lista(
            "Histórico da chamada", "O que aconteceu (mais recente por "
            "último):", [(i, t) for i, t in enumerate(linhas)],
            len(linhas) - 1)

    @seguro
    def _alternar_mao_na_chamada(self):
        c, p = self._chamada_por_link_em_curso()
        if c is None:
            return
        p.alternar_mao_na_chamada(c.conversa_id)

    @seguro
    def _criar_link_de_chamada(self, video=False):
        """Menu Chamadas: cria um link de chamada (de voz ou de vídeo) e o
        copia."""
        conta_id, prov = self._conta_para_chamada_por_link()
        if prov is None:
            return
        self.fala.falar("Criando o link da chamada...", interromper=True)

        def trabalho():
            try:
                link, erro = prov.criar_link_de_chamada(video)
            except Exception:
                log.exception("criar link de chamada")
                link, erro = "", "Não consegui criar o link de chamada."
            wx.CallAfter(self._link_de_chamada_criado, link, erro)
        threading.Thread(target=trabalho, daemon=True,
                         name="criar-link-chamada").start()

    @seguro
    def _link_de_chamada_criado(self, link, erro):
        if erro:
            bipe("erro")
            self.fala.falar(erro, interromper=True)
            return
        bipe("tarefa_pronta")
        self._copiar_texto(link, "Link da chamada criado e copiado. Cole "
                                 "onde quiser enviar.")

    def _ev_chamada_em_andamento(self, e):
        """Um convite de chamada em grupo chegou ou a chamada acabou: o botao
        da conversa do grupo passa a oferecer Entrar (ou volta a Iniciar)."""
        chave = (e.conta_id, e.conversa_id)
        if e.ativa:
            self.em_andamento[chave] = e.call_id
        else:
            self.em_andamento.pop(chave, None)
        self._atualizar_botao_de_chamada()

    @seguro
    def _adicionar_participantes(self):
        """Escolher quem convidar para a chamada em andamento."""
        c = self.chamada
        p = self._provedor_de_chamada(c.conta_id) if c else None
        if c is None or not c.ativa or c.estado != ch.EM_CHAMADA:
            self.fala.falar("Só dá para adicionar participantes com a "
                            "chamada em andamento.", interromper=True)
            return
        if p is None or not c.suporta_adicionar:
            self.fala.falar("Adicionar participantes não está disponível. "
                            "Marque a caixa em Configurações, Recursos "
                            "experimentais.", interromper=True)
            return
        self.fala.falar("Procurando quem convidar.", interromper=True)

        def trabalho():
            try:
                candidatos = p.candidatos_da_chamada(c.conversa_id)
            except Exception:
                log.exception("erro ao listar quem convidar")
                candidatos = []
            wx.CallAfter(self._mostrar_convites, c, p, candidatos)
        threading.Thread(target=trabalho, name="chamada-candidatos",
                         daemon=True).start()

    def _mostrar_convites(self, c, p, candidatos):
        if self.chamada is not c or not c.ativa:
            return
        if not candidatos:
            self.fala.falar("Não há ninguém para convidar.",
                            interromper=True)
            return
        dono = self.dlg_chamada if self.dlg_chamada is not None and \
            self.dlg_chamada.IsShown() else self
        dlg = DialogoConvidar(dono, candidatos, c.nome or "a chamada")
        try:
            if dlg.ShowModal() != wx.ID_OK:
                return
            escolhidos = dlg.escolhidos()
        finally:
            dlg.Destroy()
        if not escolhidos:
            self.fala.falar("Ninguém foi marcado.", interromper=True)
            return
        self.fala.falar("Convidando %d %s." % (
            len(escolhidos), "pessoa" if len(escolhidos) == 1 else "pessoas"),
            interromper=True)
        p.adicionar_participantes_chamada(c.conversa_id, escolhidos)

    def _ev_resultado_de_convites(self, e):
        self.fala.falar(ch.fala_dos_convites(list(e.resultados)),
                        interromper=True)

    # ----------------------------------- chat de voz e lives (experimental)
    def _chat_de_voz_disponivel(self, conv):
        """O botao e o menu valem em grupo ou canal do Telegram, com a caixa
        de Configuracoes, Recursos experimentais, marcada."""
        if conv is None or conv.tipo not in ("grupo", "canal"):
            return False
        if not self.cfg.get("chat_de_voz_telegram"):
            return False
        p = self.contas.provedor(conv.conta_id) if self.contas else None
        return bool(p is not None
                    and getattr(p, "suporta_chat_de_voz", False))

    def _provedor_de_chat_de_voz(self, conta_id):
        p = self.contas.provedor(conta_id) if self.contas else None
        if p is not None and getattr(p, "suporta_chat_de_voz", False):
            return p
        return None

    @seguro
    def _entrar_chat_de_voz(self, conv=None):
        if conv is None:
            conv = self.indice.get(self.atual) if self.atual is not None \
                else self._conversa_selecionada()
        if conv is None:
            self.fala.falar("Abra ou selecione uma conversa de grupo ou "
                            "canal do Telegram.", interromper=True)
            return
        if not self.cfg.get("chat_de_voz_telegram"):
            bipe("erro")
            self.fala.falar("O chat de voz é um recurso experimental. Para "
                            "usar, marque a caixa em Configurações, Recursos "
                            "experimentais.", interromper=True)
            return
        if not self._chat_de_voz_disponivel(conv):
            bipe("erro")
            self.fala.falar("O chat de voz só existe em grupos e canais do "
                            "Telegram.", interromper=True)
            return
        if self.estados.get(conv.conta_id) != ev.CONECTADA:
            bipe("erro")
            self.fala.falar("A conta não está conectada.", interromper=True)
            return
        if (self.chamada is not None and self.chamada.ativa) or \
                (self.chat_voz is not None and self.chat_voz.ativo):
            self.fala.falar("Já há uma chamada ou um chat de voz em "
                            "andamento.", interromper=True)
            if self.chat_voz is not None and self.chat_voz.ativo:
                self._reexibir(self.dlg_chat_voz)
            return
        p = self._provedor_de_chat_de_voz(conv.conta_id)
        mic, saida = self._dispositivos_da_chamada()
        log.info("chat de voz: pedindo para entrar (%s)", conv.conta_id)
        self.fala.falar("Procurando o chat de voz de %s. %s" % (
            conv.nome, cv.AVISO_EXPERIMENTAL), interromper=True)
        p.entrar_chat_de_voz(conv.id, mic, saida)

    @seguro
    def _sair_chat_de_voz(self):
        c = self.chat_voz
        p = self._provedor_de_chat_de_voz(c.conta_id) if c else None
        if c is None or not c.ativo or p is None:
            self.fala.falar("Nenhum chat de voz em andamento.",
                            interromper=True)
            return
        p.sair_chat_de_voz()

    @seguro
    def _mudo_do_chat_de_voz(self, mudo):
        c = self.chat_voz
        p = self._provedor_de_chat_de_voz(c.conta_id) if c else None
        if c is not None and p is not None and c.estado == cv.DENTRO:
            p.silenciar_chat_de_voz(mudo)

    @seguro
    def _mao_do_chat_de_voz(self, sim):
        c = self.chat_voz
        p = self._provedor_de_chat_de_voz(c.conta_id) if c else None
        if c is not None and p is not None and c.estado == cv.DENTRO:
            p.levantar_mao_chat_de_voz(sim)

    @seguro
    def _iniciar_chat_de_voz(self):
        """Cria um chat de voz onde nao ha nenhum. Avisa os membros, entao
        pergunta antes; so administradores podem."""
        conv = self.indice.get(self.atual) if self.atual is not None \
            else self._conversa_selecionada()
        if conv is None:
            self.fala.falar("Abra ou selecione uma conversa de grupo ou "
                            "canal do Telegram.", interromper=True)
            return
        if not self.cfg.get("chat_de_voz_iniciar"):
            bipe("erro")
            self.fala.falar("Para iniciar um chat de voz, marque a caixa em "
                            "Configurações, Recursos experimentais.",
                            interromper=True)
            return
        if not self._chat_de_voz_disponivel(conv):
            bipe("erro")
            self.fala.falar("Marque também a caixa do chat de voz em "
                            "Configurações, Recursos experimentais, e use um "
                            "grupo ou canal do Telegram.", interromper=True)
            return
        if self.estados.get(conv.conta_id) != ev.CONECTADA:
            bipe("erro")
            self.fala.falar("A conta não está conectada.", interromper=True)
            return
        if (self.chamada is not None and self.chamada.ativa) or \
                (self.chat_voz is not None and self.chat_voz.ativo):
            self.fala.falar("Já há uma chamada ou um chat de voz em "
                            "andamento.", interromper=True)
            return
        r = wx.MessageBox(
            "Iniciar um chat de voz em %s? Se ainda não houver um, ele será "
            "criado e os membros serão avisados. Só administradores podem "
            "iniciar. Recurso experimental." % conv.nome,
            "Iniciar chat de voz", wx.YES_NO | wx.NO_DEFAULT |
            wx.ICON_QUESTION, self)
        if r != wx.YES:
            self.fala.falar("Nada foi iniciado.", interromper=True)
            return
        p = self._provedor_de_chat_de_voz(conv.conta_id)
        mic, saida = self._dispositivos_da_chamada()
        log.info("chat de voz: pedindo para iniciar (%s)", conv.conta_id)
        self.fala.falar("Iniciando o chat de voz de %s." % conv.nome,
                        interromper=True)
        p.entrar_chat_de_voz(conv.id, mic, saida, True)

    def _chat_de_voz_que_fala(self):
        """O chat de voz em que da para mandar camera, tela e som, ou None
        (e diz por que)."""
        c = self.chat_voz
        if c is None or not c.ativo:
            self.fala.falar("Nenhum chat de voz em andamento.",
                            interromper=True)
            return None
        if c.estado != cv.DENTRO:
            self.fala.falar("Ainda não entrou.", interromper=True)
            return None
        if c.ouvinte:
            self.fala.falar("Em uma live você só ouve.", interromper=True)
            return None
        return c

    @seguro
    def _camera_do_chat_de_voz(self):
        c = self._chat_de_voz_que_fala()
        p = self._provedor_de_chat_de_voz(c.conta_id) if c else None
        if c is not None and p is not None:
            p.camera_chat_de_voz(not c.camera,
                                 self.cfg.get("chamada_camera") or "")

    @seguro
    def _trocar_camera_do_chat_de_voz(self, nome):
        self.cfg.set("chamada_camera", nome)
        c = self.chat_voz
        p = self._provedor_de_chat_de_voz(c.conta_id) if c else None
        if c is not None and p is not None and c.camera:
            p.camera_chat_de_voz(False)
            p.camera_chat_de_voz(True, nome)

    @seguro
    def _tela_do_chat_de_voz(self):
        c = self._chat_de_voz_que_fala()
        p = self._provedor_de_chat_de_voz(c.conta_id) if c else None
        if c is None or p is None:
            return
        if not c.suporta_tela:
            self.fala.falar("Esta conta ainda não compartilha a tela.",
                            interromper=True)
            return
        if c.tela:
            p.tela_chat_de_voz("parar")
        else:
            p.tela_chat_de_voz(
                "ligar", self.cfg.get("chamada_tela") or "",
                bool(self.cfg.get("chamada_tela_com_som")) and
                bool(c.suporta_som_pc))

    @seguro
    def _trocar_tela_do_chat_de_voz(self, nome):
        self.cfg.set("chamada_tela", nome)
        c = self.chat_voz
        p = self._provedor_de_chat_de_voz(c.conta_id) if c else None
        if c is not None and p is not None and c.tela:
            p.tela_chat_de_voz("trocar", nome)

    @seguro
    def _tela_com_som_do_chat_de_voz(self, marcada):
        self.cfg.set("chamada_tela_com_som", bool(marcada))
        c = self.chat_voz
        p = self._provedor_de_chat_de_voz(c.conta_id) if c else None
        if c is None or p is None or not c.ativo or not c.tela or \
                c.estado != cv.DENTRO or not c.suporta_som_pc:
            return
        if marcada and not c.som_pc:
            p.som_pc_chat_de_voz(True, self.cfg.get("chamada_saida_pc") or "")
        elif not marcada and c.som_pc:
            p.som_pc_chat_de_voz(False)

    @seguro
    def _som_pc_do_chat_de_voz(self):
        c = self._chat_de_voz_que_fala()
        p = self._provedor_de_chat_de_voz(c.conta_id) if c else None
        if c is None or p is None:
            return
        if not c.suporta_som_pc:
            self.fala.falar("Esta conta ainda não compartilha o som do "
                            "computador.", interromper=True)
            return
        p.som_pc_chat_de_voz(not c.som_pc,
                             self.cfg.get("chamada_saida_pc") or "")

    @seguro
    def _trocar_som_pc_do_chat_de_voz(self, nome):
        self.cfg.set("chamada_saida_pc", nome)
        c = self.chat_voz
        p = self._provedor_de_chat_de_voz(c.conta_id) if c else None
        if c is not None and p is not None and c.som_pc:
            p.som_pc_chat_de_voz(True, nome)

    @seguro
    def _quem_fala_no_chat_de_voz(self):
        c = self.chat_voz
        if c is None or not c.ativo or c.estado != cv.DENTRO:
            self.fala.falar("Nenhum chat de voz em andamento.",
                            interromper=True)
            return
        self.fala.falar(cv.quem_fala(c.participantes), interromper=True)

    def _ev_chat_de_voz_ativo(self, e):
        """Um chat de voz ou uma live comecou, acabou ou ja estava em
        andamento: a linha da conversa muda e, se comecou agora, fala."""
        if not self.cfg.get("chat_de_voz_avisar_inicio"):
            return
        chave = (e.conta_id, e.conversa_id)
        tinha = chave in self.vozes
        if e.ativo:
            self.vozes[chave] = bool(e.ao_vivo)
        else:
            self.vozes.pop(chave, None)
        conv = self.indice.get(chave)
        if conv is None:
            return
        if e.ativo and e.iniciou:
            log.info("chat de voz iniciado (%s)", e.conta_id)
            self.fala.falar(cv.texto_de_inicio(conv.nome, e.ao_vivo))
        if e.ativo != tinha or e.iniciou:
            self._preencher_conversas()

    @seguro
    def _tempo_no_chat_de_voz(self):
        c = self.chat_voz
        if c is None or not c.ativo:
            self.fala.falar("Nenhum chat de voz em andamento.",
                            interromper=True)
        elif c.estado != cv.DENTRO:
            self.fala.falar("Ainda não entrou.", interromper=True)
        else:
            self.fala.falar("Dentro há %s." % cv.falar_duracao(c.segundos()),
                            interromper=True)

    @seguro
    def _trocar_dispositivos_do_chat_de_voz(self, microfone, saida):
        if microfone:
            self.cfg.set("chamada_microfone", microfone)
        if saida:
            self.cfg.set("chamada_saida", saida)
        c = self.chat_voz
        p = self._provedor_de_chat_de_voz(c.conta_id) if c else None
        if c is not None and p is not None:
            p.trocar_dispositivos_chat_de_voz(microfone, saida)

    def _ev_chat_de_voz(self, e):
        c = self.chat_voz
        mesmo = c is not None and c.ativo and \
            (c.conta_id, c.conversa_id) == (e.conta_id, e.conversa_id)
        if not mesmo:
            if e.estado == cv.ENCERRADO:
                return
            if self.dlg_chat_voz is not None:
                self.dlg_chat_voz.fechar()
            c = self.chat_voz = cv.ChatDeVoz(e.conta_id, e.conversa_id,
                                             e.nome)
            antes = (c.mudo, c.mao)
            antes_m = (False, False, False)
            c.aplicar(e)
            mudou = True
        else:
            antes = (c.mudo, c.mao)
            antes_m = (c.camera, c.tela, c.som_pc)
            mudou = c.aplicar(e)
        if mudou:
            log.info("chat de voz: %s %s", c.estado, c.motivo)
            prioridade.chamada_em_curso(c.ativo)
            a = cv.apresentar(c)
            self.SetStatusText(a.titulo)
            self.fala.falar(a.fala, interromper=True)
            if a.som:
                bipe(a.som, servico=self._servico_da_conta(c.conta_id))
            self._atualizar_dialogo_chat_voz(c)
            if c.estado == cv.ENCERRADO:
                self.chat_voz = None
            return
        fala_m = cv.fala_do_que_mandamos(
            antes_m, (c.camera, c.tela, c.som_pc))
        if e.aviso:
            self.fala.falar(e.aviso)
        elif fala_m:
            self.fala.falar(fala_m, interromper=True)
        elif (c.mudo, c.mao) != antes:
            if c.mao != antes[1]:
                self.fala.falar(cv.fala_mao(c.mao), interromper=True)
            else:
                self.fala.falar(cv.fala_falar(c.mudo), interromper=True)
        self._atualizar_dialogo_chat_voz(c)

    def _atualizar_dialogo_chat_voz(self, c):
        if self.dlg_chat_voz is not None and self.dlg_chat_voz.chat is c:
            self.dlg_chat_voz.mostrar()
            if not c.ativo:
                self._reexibir(self.dlg_chat_voz)
            return
        p = self._provedor_de_chat_de_voz(c.conta_id)
        mics, saidas = p.dispositivos_de_audio() if p is not None \
            else ([], [])
        mic, saida = self._dispositivos_da_chamada()
        if p is not None and getattr(p, "suporta_video", False) and \
                self.cfg.get("chat_de_voz_video"):
            self._registrar_destino_de_video(p)
        acoes = {
            "sair": self._sair_chat_de_voz,
            "falar": self._mudo_do_chat_de_voz,
            "mao": self._mao_do_chat_de_voz,
            "quem": self._quem_fala_no_chat_de_voz,
            "camera": self._camera_do_chat_de_voz,
            "trocar_camera": self._trocar_camera_do_chat_de_voz,
            "tela": self._tela_do_chat_de_voz,
            "trocar_tela": self._trocar_tela_do_chat_de_voz,
            "tela_com_som": self._tela_com_som_do_chat_de_voz,
            "som_pc": self._som_pc_do_chat_de_voz,
            "trocar_som_pc": self._trocar_som_pc_do_chat_de_voz,
            "tempo": self._tempo_no_chat_de_voz,
            "trocar": self._trocar_dispositivos_do_chat_de_voz,
        }
        self.dlg_chat_voz = DialogoChatDeVoz(
            self, c, acoes, lambda t: self.fala.falar(t, interromper=True),
            mics, saidas, mic, saida,
            ao_fechar=self._chat_de_voz_fechado,
            ao_ocultar=lambda d: self._ocultar_janela(
                d, "Janela do chat de voz"),
            cameras=p.cameras() if p is not None and getattr(
                p, "suporta_video", False) else (),
            camera=self.cfg.get("chamada_camera") or "",
            telas=[n for n, _ in p.telas()] if p is not None and getattr(
                p, "suporta_video", False) and hasattr(p, "telas") else (),
            tela=self.cfg.get("chamada_tela") or "",
            saidas_pc=p.saidas_do_computador() if p is not None and getattr(
                p, "suporta_som_pc", False) else (),
            saida_pc=self.cfg.get("chamada_saida_pc") or "",
            tela_com_som=bool(self.cfg.get("chamada_tela_com_som")))
        self.dlg_chat_voz.Show()
        if hasattr(self.dlg_chat_voz, "Raise"):
            self.dlg_chat_voz.Raise()

    def _chat_de_voz_fechado(self):
        self.dlg_chat_voz = None

    # ------------------------------------------------------------- video
    def _registrar_destino_de_video(self, p):
        p.definir_destino_video(self._ao_quadro_de_video)

    def _ao_quadro_de_video(self, cid, largura, altura, rgb):
        """De outra thread: leva o quadro para a janela, descartando o que
        chegar enquanto o anterior ainda nao foi desenhado."""
        if self._quadro_de_video_pendente:
            return
        self._quadro_de_video_pendente = True
        wx.CallAfter(self._mostrar_quadro_de_video, largura, altura, rgb)

    def _mostrar_quadro_de_video(self, largura, altura, rgb):
        self._quadro_de_video_pendente = False
        if self.dlg_chamada is not None:
            self.dlg_chamada.mostrar_quadro(largura, altura, rgb)
        elif self.dlg_chat_voz is not None:
            self.dlg_chat_voz.mostrar_quadro(largura, altura, rgb)

    @seguro
    def _alternar_camera(self):
        c = self._chamada_em_curso()
        p = self._provedor_de_chamada(c.conta_id) if c else None
        if c is None or p is None or not getattr(p, "suporta_video", False):
            if c is not None:
                self.fala.falar("Esta conta ainda não faz chamadas de "
                                "vídeo.", interromper=True)
            return
        if c.estado != ch.EM_CHAMADA:
            self.fala.falar("A câmera só pode ser mudada durante a "
                            "conversa.", interromper=True)
            return
        if c.camera:
            p.desligar_camera(c.conversa_id)
        else:
            p.ligar_camera(c.conversa_id,
                           self.cfg.get("chamada_camera") or "")

    @seguro
    def _trocar_camera(self, nome):
        self.cfg.set("chamada_camera", nome)
        c = self.chamada
        p = self._provedor_de_chamada(c.conta_id) if c else None
        if c is not None and p is not None and c.camera:
            p.desligar_camera(c.conversa_id)
            p.ligar_camera(c.conversa_id, nome)

    @seguro
    def _alternar_tela(self):
        c = self._chamada_em_curso()
        p = self._provedor_de_chamada(c.conta_id) if c else None
        if c is None:
            return
        if p is None or not c.suporta_tela:
            self.fala.falar("Esta conta ainda não compartilha a tela.",
                            interromper=True)
            return
        if c.estado != ch.EM_CHAMADA:
            self.fala.falar("A tela só pode ser compartilhada durante a "
                            "conversa.", interromper=True)
            return
        if c.tela:
            p.parar_tela(c.conversa_id)
        else:
            p.compartilhar_tela(
                c.conversa_id, self.cfg.get("chamada_tela") or "",
                bool(self.cfg.get("chamada_tela_com_som")) and
                bool(c.suporta_som_pc))

    @seguro
    def _trocar_tela(self, nome):
        self.cfg.set("chamada_tela", nome)
        c = self.chamada
        p = self._provedor_de_chamada(c.conta_id) if c else None
        if c is not None and p is not None and c.tela:
            p.trocar_tela(c.conversa_id, nome)

    @seguro
    def _tela_com_som(self, marcada):
        """A caixa "compartilhar tambem o som" vale para as proximas telas
        e, com a tela sendo compartilhada agora, liga ou desliga o som na
        hora."""
        self.cfg.set("chamada_tela_com_som", bool(marcada))
        c = self.chamada
        p = self._provedor_de_chamada(c.conta_id) if c else None
        if c is None or p is None or not c.ativa or not c.tela                 or c.estado != ch.EM_CHAMADA or not c.suporta_som_pc:
            return
        if marcada and not c.som_pc:
            p.compartilhar_som(c.conversa_id,
                               self.cfg.get("chamada_saida_pc") or "")
        elif not marcada and c.som_pc:
            p.parar_som(c.conversa_id)

    @seguro
    def _alternar_som_pc(self):
        c = self._chamada_em_curso()
        p = self._provedor_de_chamada(c.conta_id) if c else None
        if c is None:
            return
        if p is None or not c.suporta_som_pc:
            self.fala.falar("Esta conta ainda não compartilha o som do "
                            "computador.", interromper=True)
            return
        if c.estado != ch.EM_CHAMADA:
            self.fala.falar("O som do computador só pode ser compartilhado "
                            "durante a conversa.", interromper=True)
            return
        if c.som_pc:
            p.parar_som(c.conversa_id)
        else:
            p.compartilhar_som(c.conversa_id,
                               self.cfg.get("chamada_saida_pc") or "")

    @seguro
    def _trocar_som_pc(self, nome):
        self.cfg.set("chamada_saida_pc", nome)
        c = self.chamada
        p = self._provedor_de_chamada(c.conta_id) if c else None
        if c is not None and p is not None and c.som_pc:
            p.compartilhar_som(c.conversa_id, nome)

    def _chamada_em_curso(self):
        if self.chamada is None or not self.chamada.ativa:
            self.fala.falar("Nenhuma chamada em andamento.",
                            interromper=True)
            return None
        return self.chamada

    @seguro
    def _mostrar_chamada(self):
        c = self._chamada_em_curso()
        if c is not None:
            self._atualizar_dialogo_chamada(c)
            self._reexibir(self.dlg_chamada)

    # ------------------------------------------- janelas que se escondem
    # A gravacao, a chamada e as barras de andamento tem o botao Ocultar:
    # a janela some e o que ela faz continua, para a pessoa seguir usando o
    # Aurora Social. Ctrl+Shift+O (Ir para, Mostrar a janela oculta) traz de volta.
    def _ocultar_janela(self, janela, nome):
        try:
            janela.Hide()
        except RuntimeError:
            return
        self._ocultas = [(n, w) for n, w in self._ocultas
                         if w is not janela] + [(nome, janela)]
        if janela is getattr(self, "_dlg_gravacao", None):
            try:
                tempo = janela.tempo_de_gravacao()
            except Exception:       # janela fechada enquanto escondia
                tempo = None
            self._ao_tempo_da_gravacao(tempo)
        try:
            self.Raise()
        except Exception:
            pass
        alvo = self.lista_msgs if self.atual is not None else self.lista_conv
        try:
            alvo.SetFocus()
        except Exception:
            pass
        atalho = nucleo_atalhos.texto_falado(
            self.atalhos.efetivo("mostrar_oculta"))
        self.fala.falar(
            "%s oculta; o que ela faz continua. Para voltar, %s." % (
                nome, ("use %s, ou o menu Ir para, Mostrar a janela oculta"
                       % atalho) if atalho != "sem atalho"
                else "use o menu Ir para, Mostrar a janela oculta"),
            interromper=True)

    def _ocultas_vivas(self):
        """As janelas escondidas que ainda existem e continuam escondidas
        (as que terminaram e fecharam saem da lista)."""
        vivas = []
        for nome, w in self._ocultas:
            try:
                if not w.IsShown():
                    vivas.append((nome, w))
            except RuntimeError:
                pass
        self._ocultas = vivas
        return vivas

    def _reexibir(self, janela):
        if janela is None:
            return
        try:
            janela.Show()
            janela.Raise()
            janela.SetFocus()
        except RuntimeError:
            return                       # a janela ja foi destruida
        except Exception:
            log.exception("mostrar a janela oculta")
        self._ocultas = [(n, w) for n, w in self._ocultas if w is not janela]
        if janela is getattr(self, "_dlg_gravacao", None):
            self._ao_tempo_da_gravacao(None)

    @seguro
    def _mostrar_oculta(self):
        vivas = self._ocultas_vivas()
        if not vivas:
            self.fala.falar("Nenhuma janela oculta.", interromper=True)
            return
        escolhida = vivas[-1]
        if len(vivas) > 1:
            dlg = wx.SingleChoiceDialog(
                self, "Qual janela mostrar?", "Janelas ocultas",
                [n for n, _ in vivas])
            try:
                if dlg.ShowModal() != wx.ID_OK:
                    return
                escolhida = vivas[dlg.GetSelection()]
            finally:
                dlg.Destroy()
        self._reexibir(escolhida[1])
        self.fala.falar("%s." % escolhida[0], interromper=True)

    @seguro
    def _atender_gravando(self):
        c = self.chamada
        if c is None or c.estado != ch.TOCANDO:
            self.fala.falar("Nenhuma chamada tocando.", interromper=True)
            return
        self._atender_chamada(gravar=True)

    @seguro
    def _alternar_gravacao_da_chamada(self):
        c = self._chamada_em_curso()
        p = self._provedor_de_chamada(c.conta_id) if c else None
        if c is None:
            return
        if p is None or not getattr(p, "suporta_gravar", False):
            self.fala.falar("Esta conta ainda não grava chamadas.",
                            interromper=True)
            return
        if c.estado not in (ch.CONECTANDO, ch.EM_CHAMADA):
            self.fala.falar("A gravação só começa depois que a chamada "
                            "conectar.", interromper=True)
            return
        p.gravar_chamada(c.conversa_id)

    @seguro
    def _gravacao_de_chamada_pronta(self, e):
        """Terminou de gravar uma chamada: diz onde o arquivo ficou."""
        if self.cfg.get("chamada_gravar_bipes"):
            bipe("chamada_gravada")
        if e.erro:
            self.fala.falar(e.erro)
            return
        self.fala.falar(ch.fala_gravacao_salva(e.caminho))

    @seguro
    def _atender_chamada(self, gravar=False):
        c = self.chamada
        p = self._provedor_de_chamada(c.conta_id) if c else None
        if c is None or p is None:
            return
        if gravar:
            if getattr(p, "suporta_gravar", False):
                p.gravar_ao_conectar(c.conversa_id)
            else:
                self.fala.falar("Esta conta ainda não grava chamadas.",
                                interromper=True)
        mic, saida = self._dispositivos_da_chamada()
        com_video = c.video and getattr(p, "suporta_video", False)
        if com_video:
            self._registrar_destino_de_video(p)
        try:
            log.info("atendendo a chamada: janela visivel=%s minimizada=%s "
                     "ativa=%s", self.IsShown(), self.IsIconized(),
                     self.IsActive())
        except Exception:
            pass
        if com_video:
            camera = (self.cfg.get("chamada_camera") or "") \
                if self.cfg.get("video_camera_ao_atender") else None
            p.atender_chamada(c.conversa_id, mic, saida, camera=camera)
            return
        p.atender_chamada(c.conversa_id, mic, saida)

    @seguro
    def _desligar_chamada(self):
        c = self._chamada_em_curso()
        p = self._provedor_de_chamada(c.conta_id) if c else None
        if p is not None:
            p.encerrar_chamada(c.conversa_id)

    @seguro
    def _permanecer_na_chamada(self):
        c = self.chamada
        p = self._provedor_de_chamada(c.conta_id) if c else None
        if c is None or p is None or not c.silencio:
            return
        p.permanecer_na_chamada(c.conversa_id)
        c.silencio = False
        self.fala.falar(ch.FALA_PERMANECENDO, interromper=True)
        self._atualizar_dialogo_chamada(c)

    def _silenciar_chamada(self, silenciar):
        c = self.chamada
        p = self._provedor_de_chamada(c.conta_id) if c else None
        if c is None or p is None or c.estado != ch.EM_CHAMADA:
            log.info("chamada: silenciar %s ignorado (estado=%s, prov=%s)",
                     silenciar, getattr(c, "estado", "?"), p is not None)
            return
        ok = p.silenciar_chamada(c.conversa_id, silenciar)
        log.info("chamada: silenciar=%s ok=%s dlg=%s", silenciar, ok,
                 self.dlg_chamada is not None)
        c.mudo = bool(silenciar)
        self.fala.falar(ch.fala_mudo(c.mudo), interromper=True)
        self._atualizar_dialogo_chamada(c)
        # o botão sempre acompanha (mesmo se o objeto do diálogo mudou)
        if self.dlg_chamada is not None:
            try:
                self.dlg_chamada.chamada.mudo = c.mudo
                self.dlg_chamada.mostrar()
            except Exception:
                pass

    @seguro
    def _alternar_mudo(self):
        c = self._chamada_em_curso()
        if c is None:
            return
        if c.estado != ch.EM_CHAMADA:
            self.fala.falar("O microfone só pode ser silenciado durante "
                            "a conversa.", interromper=True)
            return
        self._silenciar_chamada(not c.mudo)

    @seguro
    def _volume_membro_da_chamada(self, jid, nome, delta):
        """Seta esquerda/direita na lista da chamada: o volume de cada
        participante da sala (0 a 200%, passo 10%)."""
        c = self._chamada_em_curso()
        if c is None:
            return
        chave = (c.conta_id, c.conversa_id, str(jid))
        volumes = getattr(self, "_volumes_da_chamada", None)
        if volumes is None:
            volumes = self._volumes_da_chamada = {}
        atual = volumes.get(chave, 100)
        novo = max(0, min(200, atual + delta))
        volumes[chave] = novo
        self.fala.falar("Volume de %s: %d por cento." % (nome or "membro",
                                                          novo),
                        interromper=True)

    @seguro
    def _menu_membro_da_chamada(self, jid, nome):
        """Aplicações sobre um participante na lista da chamada (Discord):
        volume, silenciar na sala, desconectar e mover de sala."""
        c = self._chamada_em_curso()
        prov = self._provedor_de_chamada(c.conta_id) if c else None
        if c is None or prov is None or not c.conta_id.startswith("discord-"):
            return
        gid = prov._guild_do_canal(c.conversa_id)
        permissoes = prov.permissoes_do_servidor(gid) if gid else {}
        menu = wx.Menu()

        def item(rotulo, tratador):
            it = menu.Append(wx.ID_ANY, rotulo)
            menu.Bind(wx.EVT_MENU, seguro(lambda e, t=tratador: t()), it)

        item("Aumentar o volume de %s" % nome,
             lambda: self._volume_membro_da_chamada(jid, nome, 10))
        item("Diminuir o volume de %s" % nome,
             lambda: self._volume_membro_da_chamada(jid, nome, -10))
        if permissoes.get("mute_members"):
            item("Silenciar %s na sala" % nome,
                 lambda: self._silenciar_membro_da_sala(jid, nome, True))
            item("Reativar o microfone de %s" % nome,
                 lambda: self._silenciar_membro_da_sala(jid, nome, False))
        if permissoes.get("move_members"):
            item("Desconectar %s da sala" % nome,
                 lambda: self._desconectar_membro_da_sala(jid, nome))
            item("Mover %s para outra sala..." % nome,
                 lambda: self._mover_membro_da_sala(jid, nome))
        self.PopupMenu(menu)
        menu.Destroy()

    @seguro
    def _silenciar_membro_da_sala(self, jid, nome, mudo):
        c = self._chamada_em_curso()
        prov = self._provedor_de_chamada(c.conta_id) if c else None
        if c is None or prov is None:
            return
        gid = prov._guild_do_canal(c.conversa_id)
        ok = prov.silenciar_membro_na_sala(gid, jid, mudo)
        self.fala.falar(
            ("Microfone de %s silenciado na sala." % nome) if ok and mudo
            else ("Microfone de %s reativado." % nome) if ok
            else "Não consegui mudar o microfone de %s." % nome,
            interromper=True)

    @seguro
    def _desconectar_membro_da_sala(self, jid, nome):
        c = self._chamada_em_curso()
        prov = self._provedor_de_chamada(c.conta_id) if c else None
        if c is None or prov is None:
            return
        gid = prov._guild_do_canal(c.conversa_id)
        ok = prov.desconectar_da_sala(gid, jid)
        self.fala.falar("Desconectei %s da sala." % nome if ok else
                        "Não consegui desconectar %s." % nome,
                        interromper=True)

    @seguro
    def _mover_membro_da_sala(self, jid, nome):
        c = self._chamada_em_curso()
        prov = self._provedor_de_chamada(c.conta_id) if c else None
        if c is None or prov is None:
            return
        gid = prov._guild_do_canal(c.conversa_id)
        g = (getattr(prov, "_guilds", {}) or {}).get(gid) or {}
        salas = [canal for canal in g.get("canais") or []
                 if canal["tipo"] == "voz"]
        log.info("mover membro %s: conversa=%s gid=%r salas=%s",
                 nome, c.conversa_id, gid, [s["nome"] for s in salas])
        if not salas:
            self.fala.falar("Este servidor não tem salas de voz.",
                            interromper=True)
            return
        dlg = wx.SingleChoiceDialog(
            self, "Mover %s para qual sala?" % nome, "Mover de sala",
            [s["nome"] for s in salas])
        if dlg.ShowModal() != wx.ID_OK:
            dlg.Destroy()
            return
        escolhida = salas[dlg.GetSelection()]
        dlg.Destroy()
        ok = prov.mover_membro_de_sala(gid, jid, escolhida["id"])
        self.fala.falar("Movi %s para %s." % (nome, escolhida["nome"])
                        if ok else "Não consegui mover %s." % nome,
                        interromper=True)

    @seguro
    def _alternar_ensurdecer(self):
        """Alt+E: deixa de ouvir a sala (o microfone continua)."""
        c = self._chamada_em_curso()
        p = self._provedor_de_chamada(c.conta_id) if c else None
        if c is None or p is None or c.estado != ch.EM_CHAMADA:
            return
        novo = not getattr(c, "surdo", False)
        c.surdo = novo
        ok = p.ensurdecer_chamada(c.conversa_id, novo)
        self.fala.falar("Sem ouvir a sala." if ok and novo else
                        ("Ouvindo a sala de novo." if ok else
                         "Não consegui mudar o ouvir."), interromper=True)

    @seguro
    def _falar_tempo_da_chamada(self):
        c = self._chamada_em_curso()
        if c is None:
            return
        if c.estado != ch.EM_CHAMADA:
            self.fala.falar("A chamada ainda não começou.",
                            interromper=True)
            return
        self.fala.falar("Em chamada há %s." % ch.falar_duracao(c.segundos()),
                        interromper=True)

    @seguro
    def _escolher_dispositivos(self, dona=None):
        """Janela de dispositivos de som: vale para tocar, gravar e ligar.
        `dona` e a janela aberta por cima da qual ela nasce (Configuracoes)."""
        mic, saida = self._dispositivos_da_chamada()
        escolha = ui_dispositivos.escolher(
            dona or self, mic, saida, self.cfg.get("notificacao_saida") or "")
        if escolha is None:
            return
        mic, saida, aviso = escolha
        self._guardar_dispositivos(mic, saida, aviso)
        c = self.chamada
        p = self._provedor_de_chamada(c.conta_id) if c else None
        if p is not None and c.estado == ch.EM_CHAMADA:
            p.trocar_dispositivos(c.conversa_id, mic, saida)
        self.fala.falar("Dispositivos de som guardados. Saída: %s. "
                        "Microfone: %s. Sons de aviso: %s." % (
                            saida or "padrão do Windows",
                            mic or "padrão do Windows",
                            aviso or "padrão do Windows"),
                        interromper=True)

    def _guardar_dispositivos(self, microfone, saida, aviso=None):
        self.cfg.set("chamada_microfone", microfone)
        self.cfg.set("chamada_saida", saida)
        if aviso is not None:
            self.cfg.set("notificacao_saida", aviso)
        dispositivos.definir(microfone, saida,
                             self.cfg.get("notificacao_saida") or "")

    @seguro
    def _trocar_dispositivos(self, microfone, saida):
        # a janela da chamada so lista dispositivos de verdade (nunca vazio)
        if microfone:
            self.cfg.set("chamada_microfone", microfone)
        if saida:
            self.cfg.set("chamada_saida", saida)
        dispositivos.definir(*self._dispositivos_da_chamada())
        c = self.chamada
        p = self._provedor_de_chamada(c.conta_id) if c else None
        if p is not None and c.estado == ch.EM_CHAMADA:
            p.trocar_dispositivos(c.conversa_id, microfone, saida)
            self.fala.falar("Dispositivo trocado.", interromper=True)

    def _ev_aviso(self, e):
        self.SetStatusText(e.texto)
        if getattr(e, "falar", True):
            self.fala.falar(e.texto)
        if e.grave:
            wx.MessageBox(e.texto, NOME, wx.OK | wx.ICON_WARNING, self)

    # ============================================================ teclado
    def _char_hook(self, evt):
        """Enter e Esc tratados na janela: o ListBox nao entrega o Enter."""
        self._atividade = time.monotonic()
        try:
            if self._treinando:
                self._tecla_do_treinamento(evt)
                return              # nao passa adiante: nada e executado
            k = evt.GetKeyCode()
            foco = self.FindFocus()
            sem_mod = not (evt.AltDown() or evt.ControlDown()
                           or evt.ShiftDown())
            if k == wx.WXK_SPACE and not (evt.AltDown() or evt.ShiftDown()) \
                    and foco in (self.lista_conv, self.lista_msgs):
                modo = self.modo_conv if foco is self.lista_conv \
                    else self.modo_msg
                if evt.ControlDown() or modo:
                    self._alternar_marca(foco)
                    return
            if k == wx.WXK_SPACE and sem_mod and foco is self.lista_msgs:
                x = self._mensagem_selecionada()
                if x is not None and not x.id.startswith("local-") \
                        and x.tipo in armazem.BAIXAVEIS \
                        and self._espaco_na_midia(x):
                    return
            if k == ord("A") and evt.ControlDown() and not (
                    evt.AltDown() or evt.ShiftDown()) and (
                    (foco is self.lista_conv and self.modo_conv) or
                    (foco is self.lista_msgs and self.modo_msg)):
                self._marcar_todas(foco)
                return
            if k == wx.WXK_ESCAPE and self._gravacao_rapida is not None \
                    and not (evt.AltDown() or evt.ControlDown()):
                # descartar a gravacao: Esc ou Shift+Esc, conforme a opcao;
                # a outra forma nao faz nada (nem fecha a conversa, o que
                # descartaria a gravacao sem querer)
                com_shift = evt.ShiftDown()
                if com_shift == (self.cfg.get(
                        "gravar_comando_descartar") == "shift_esc"):
                    self._terminar_gravacao_rapida(enviar=False)
                return
            if k == wx.WXK_ESCAPE and sem_mod:
                if foco is self.lista_conv and self.modo_conv:
                    self._sair_selecao(self.lista_conv)
                    return
                if foco is self.lista_msgs and self.modo_msg:
                    self._sair_selecao(self.lista_msgs)
                    return
                if self.atual is not None and self.audio is not None and \
                        self._esc_para_o_audio_aqui(foco):
                    # o primeiro Esc so para o som; o seguinte faz o que
                    # seria feito aqui (sair da caixa, fechar a conversa,
                    # cancelar download etc.)
                    self._parar_audio()
                    return
                if foco is self.caixa or foco in self.botoes_envio:
                    self._sair_da_caixa()
                    return
                if foco is self.lista_msgs or \
                        foco in self._botoes_de_contexto():
                    # nos botoes depois da lista, o mesmo que na lista
                    if not self._cancelar_download() and \
                            not self._limpar_filtro_autor() and \
                            not self._fechar_thread() and \
                            not self._voltar_da_respondida():
                        self._esc_da_conversa()
                    return
                if foco in (self.lista_conv, self.campo_busca) and                         self.trancadas_liberadas and                         self.filtro_tipo == "trancadas":
                    self._sair_das_trancadas()
                    return
                # nada mais a cancelar: Esc limpa a busca de conversas
                if foco in (self.lista_conv, self.campo_busca) and \
                        self._limpar_busca():
                    self._aplicar_filtros(falar=False)
                    self.fala.falar("Busca limpa. %s" % self._resumo_filtro(),
                                    interromper=True)
                    return
            if k == wx.WXK_DELETE and sem_mod:
                if foco is self.lista_conv:
                    self._apagar_conversa()
                    return
                if foco is self.lista_msgs:
                    self._apagar_mensagem()
                    return
            if k in (wx.WXK_RETURN, wx.WXK_NUMPAD_ENTER) and sem_mod:
                if foco is self.lista_conv:
                    self._abrir_selecionada_na_lista()
                    return
                if foco is self.lista_msgs:
                    self._detalhes_ou_marcador()
                    return
                if foco is self.caixa:
                    # segue para a caixa, que envia pelo EVT_TEXT_ENTER
                    evt.Skip()
                    return
        except Exception:
            log.error("erro no teclado:\n%s", traceback.format_exc())
            return
        evt.Skip()

    def _limitar_a_caixa(self):
        """Poe na caixa o limite do servico da conversa aberta; no Telegram,
        escolhendo dividir, a caixa fica livre e o envio divide o texto."""
        servico = getattr(self, "_servico_da_caixa", "")
        limite = LIMITE_DE_TEXTO.get(servico, 0)
        if servico == "telegram" and \
                self.cfg.get("telegram_texto_longo") == "dividir":
            limite = 0
        self._limite_do_servico = limite
        self.caixa.SetMaxLength(limite)

    def _limite_da_caixa_atingido(self, evt):
        """A caixa chegou ao maximo do servico: avisa, em vez de ignorar as
        teclas em silencio."""
        limite = getattr(self, "_limite_do_servico", 0)
        if limite:
            bipe("erro")
            self.fala.falar("Limite de %d caracteres por mensagem atingido."
                            % limite, interromper=True)

    def _esc_para_o_audio_aqui(self, foco):
        """O Esc para o audio tocando sem janela neste foco? Depende da
        opcao: so na lista de mensagens (e nos botoes depois dela), em
        qualquer parte da janela, ou nunca. Valores antigos True/False
        valem como janela/nunca."""
        modo = self.cfg.get("esc_para_audio")
        if modo is True:
            modo = "janela"
        elif modo is False:
            modo = "nunca"
        if modo == "janela":
            return True
        if modo == "nunca":
            return False
        return foco is self.lista_msgs or foco in self._botoes_de_contexto()

    def _enter_na_caixa(self):
        """O Enter chegou ao controle (o leitor de tela o viu). Por padrao
        envia; sem a opcao, quebra a linha e so o Control Enter envia."""
        if self.cfg.get("enter_envia"):
            self._enviar_texto()
        else:
            self.caixa.WriteText("\n")

    def _tecla_de_enviar(self):
        """Como dizer a pessoa qual tecla envia a mensagem."""
        if self.cfg.get("enter_envia"):
            return "Enter"
        canon = self.atalhos.efetivo("enviar_msg")
        return nucleo_atalhos.texto_falado(canon) if canon \
            else "o botão Enviar"

    def _tecla_caixa(self, evt):
        """Enter com modificador na caixa. Se a combinacao e a tecla de
        enviar (Control Enter, de fabrica), envia: o campo de texto fica com
        a tecla antes da tabela de aceleracao da janela. As outras
        combinacoes com Shift ou Control quebram a linha, porque com
        TE_PROCESS_ENTER todo Enter viraria envio."""
        if evt.GetKeyCode() in (wx.WXK_RETURN, wx.WXK_NUMPAD_ENTER) and \
                (evt.ShiftDown() or evt.ControlDown()) and not evt.AltDown():
            canon = nucleo_atalhos.montar(evt.ControlDown(), False,
                                          evt.ShiftDown(), "Enter")
            if canon == self.atalhos.efetivo("enviar_msg"):
                self._enviar_texto()
            else:
                self.caixa.WriteText("\n")
            return
        evt.Skip()

    def _char_caixa(self, evt):
        """Um @ digitado no comeco ou depois de espaco, numa conversa de
        grupo, abre a lista de membros para mencionar."""
        evt.Skip()
        if evt.GetUnicodeKey() == ord("/"):
            self._barra_na_caixa()
            return
        if evt.GetUnicodeKey() == ord("#") and self.atual is not None and \
                self.editando is None and \
                self.atual[0].startswith("discord-"):
            conv = self.indice.get(self.atual)
            if conv is not None and conv.tipo == "grupo":
                pos = self.caixa.GetInsertionPoint()
                texto = self.caixa.GetValue()
                if pos == 0 or texto[pos - 1:pos].isspace():
                    wx.CallAfter(self._mencionar_canal, self.atual, pos)
            return
        if evt.GetUnicodeKey() != ord("@") or self.atual is None or \
                self.editando is not None:
            return
        conv = self.indice.get(self.atual)
        if conv is None or conv.tipo != "grupo":
            return
        pos = self.caixa.GetInsertionPoint()
        texto = self.caixa.GetValue()
        if pos > 0 and not texto[pos - 1:pos].isspace():
            return
        wx.CallAfter(self._mencionar, self.atual, pos)

    @seguro
    def _mencionar_canal(self, chave, pos):
        """O # digitado numa conversa do Discord abre a lista de canais do
        servidor para mencionar (a marca vira <#id>)."""
        try:
            prov = self.contas.provedor(chave[0])
        except Exception:
            prov = None
        if prov is None:
            return
        gid = getattr(prov, "_guild_do_canal", lambda c: None)(chave[1])
        canais = []
        if gid and hasattr(prov, "canais_do_servidor"):
            canais = prov.canais_do_servidor(gid) or []
        if not canais:
            self.fala.falar("Não consegui a lista de canais deste servidor.",
                            interromper=True)
            return
        gente = [{"id": c["id"], "nome": c["nome"]} for c in canais
                 if c.get("tipo") == "texto"]
        escolhido = dialogos.escolher_membro(self, gente)
        self.caixa.SetFocus()
        if escolhido is None:
            return
        self._escrever_mencao(pos, "<#%s> " % escolhido["id"])
        self.fala.falar("Mencionado o canal %s." % escolhido["nome"])

    @seguro
    def _mencionar(self, chave, pos):
        if chave != self.atual:
            return
        membros = self._membros_grupo.get(chave)
        if membros is None:
            prov = self.contas.provedor(chave[0])
            if prov is None or self.estados.get(chave[0]) != ev.CONECTADA \
                    or self._carregando_membros == chave:
                return
            self._carregando_membros = chave
            self.fala.falar("Carregando os membros do grupo.")

            def ler():
                try:
                    dados = prov.detalhes_do_grupo(chave[1]) or {}
                except Exception:
                    log.error("membros do grupo:\n%s", traceback.format_exc())
                    dados = {}
                gente = [x for x in dados.get("participantes", [])
                         if not x.get("eu")]
                wx.CallAfter(self._membros_chegaram, chave, pos, gente)
            threading.Thread(target=ler, daemon=True,
                             name="membros-do-grupo").start()
            return
        self._escolher_mencao(membros, pos)

    @seguro
    def _membros_chegaram(self, chave, pos, gente):
        self._carregando_membros = None
        if not gente:
            self.fala.falar("Não consegui a lista de membros deste grupo.",
                            interromper=True)
            return
        self._membros_grupo[chave] = gente
        if chave == self.atual:
            self._escolher_mencao(gente, pos)

    def _escolher_mencao(self, membros, pos):
        prov = self.contas.provedor(self.atual[0]) if self.contas else None
        if getattr(prov, "MENCIONA_TODOS", False):
            membros = [nucleo_mencoes.membro_todos()] + list(membros)
        escolhido = dialogos.escolher_membro(self, membros)
        self.caixa.SetFocus()
        if escolhido is None:
            return
        if escolhido.get("todos"):
            self._escrever_mencao(pos, nucleo_mencoes.TODOS_VISIVEL + " ")
            self.fala.falar("Mencionados todos do grupo.")
            return
        nome = escolhido["nome"]
        for outro in self.mencoes:
            if outro["nome"] == nome and outro["id"] != escolhido["id"]:
                nome += " " + (escolhido.get("telefone") or
                               escolhido["id"].split("@")[0][-4:])
                break
        men = {"id": escolhido["id"], "nome": nome,
               "usuario": escolhido.get("usuario", "")}
        if not any(x["id"] == men["id"] and x["nome"] == nome
                   for x in self.mencoes):
            self.mencoes.append(men)
        self._escrever_mencao(pos, "@" + nome + " ")
        self.fala.falar("Mencionado %s." % nome)

    def _escrever_mencao(self, pos, marca):
        """Poe a marca no lugar do @ digitado (ou onde esta o cursor)."""
        texto = self.caixa.GetValue()
        if texto[pos:pos + 1] == "@":
            self.caixa.Replace(pos, pos + 1, marca)
            self.caixa.SetInsertionPoint(pos + len(marca))
        else:
            self.caixa.WriteText(marca)

    def _digitou_na_lista(self, evt):
        """Caractere digitado numa lista: pula para o item com a inicial (o
        padrao do Windows) ou, se a pessoa preferir, vai ao campo de texto
        ao lado, levando o caractere junto."""
        try:
            lista = evt.GetEventObject()
            campo = self._campo_da_lista(lista)
            c = evt.GetUnicodeKey()
            if (campo is not None and c > 32 and c != wx.WXK_DELETE
                    and not (evt.ControlDown() or evt.AltDown())
                    and (lista_conv_nucleo.digitar(
                        self.cfg.get("lista_conversas"))
                         if lista is self.lista_conv
                         else lista_msg_nucleo.digitar(
                             self.cfg.get("lista_mensagens"))) == "campo"
                    and not (self.modo_conv if lista is self.lista_conv
                             else self.modo_msg)):
                campo.SetFocus()
                campo.WriteText(chr(c))
                return
        except Exception:
            log.error("erro ao digitar na lista:\n%s", traceback.format_exc())
        evt.Skip()

    def _campo_da_lista(self, lista):
        """O campo de texto que acompanha a lista, ou None."""
        if lista is self.lista_conv:
            return self.campo_busca
        if lista is self.lista_msgs and self.atual is not None                 and self.caixa.IsEnabled():
            return self.caixa
        return None

    def _tecla_mensagens(self, evt):
        if evt.GetKeyCode() == wx.WXK_HOME and self.atual is not None and \
                self.mapa != [None] and self.lista_msgs.GetSelection() == 0 \
                and not (evt.ShiftDown() or evt.ControlDown()):
            self.selecao_automatica = False
            self._mais_antigas()
            return
        # a pessoa mexeu na lista: nao mover a selecao sozinho
        if evt.GetKeyCode() in (wx.WXK_UP, wx.WXK_DOWN, wx.WXK_HOME,
                                wx.WXK_END, wx.WXK_PAGEUP, wx.WXK_PAGEDOWN):
            self.selecao_automatica = False
        evt.Skip()

    # =========================================================== conversas
    def _conversa_selecionada(self):
        i = self.lista_conv.GetSelection()
        if 0 <= i < len(self._chaves_conv):
            return self.indice.get(self._chaves_conv[i])
        return None

    @seguro
    def _abrir_selecionada_na_lista(self):
        self._aberta_da_arvore = False
        conv = self._conversa_selecionada()
        if conv is None:
            i = self.lista_conv.GetSelection()
            conv = self._comunidades.get(self._chaves_conv[i]) \
                if 0 <= i < len(self._chaves_conv) else None
            if conv is not None:
                self._abrir_conversa(conv)
                return
            extra = self._online_extras.get(self._chaves_conv[i]) \
                if 0 <= i < len(self._chaves_conv) else None
            if extra is None:
                self.fala.falar("Nenhuma conversa selecionada.")
                return
            conv = self._abrir_extra_online(extra)
        self._abrir_conversa(conv)

    def _alinhar_autores(self, conv, msgs):
        """Numa conversa com uma pessoa, todas as mensagens dela mostram o
        nome da conversa (o do contato salvo vale mais que o do perfil ou o
        telefone com que cada mensagem chegou), tambem no banco."""
        if m.alinhar_autores(conv, msgs):
            self.banco.renomear_autor_da_conversa(
                conv.conta_id, conv.id, m.nome_para_autor(conv))
            self._quem_cache.clear()

    def _abrir_conversa(self, conv):
        # conversa juntada com a de outra conta: abre a principal
        if conv.chave in self._irma_de:
            conv = self.indice.get(self._irma_de[conv.chave], conv)
        conv = self._escolher_topico(conv)
        if conv is None or not self._liberar_para_conversa(conv):
            return
        self._busca_global_volta = None
        self._filtro_autor = None
        self._thread = None
        self.atual = conv.chave
        self._aplicar_capacidades_do_menu()
        self.reacoes_novas.pop(conv.chave, None)
        self.quem_reagiu.pop(conv.chave, None)
        self.resposta_a = None
        self.mencoes = []
        self.editando = None
        self.modo_msg, self.marc_msg = False, set()
        self._quem_cache.clear()
        self._de_grupo.clear()
        self._descartar_anexos()
        irmas = self._irmas.get(conv.chave, [])
        nao_lidas = conv.nao_lidas + sum(c.nao_lidas for c in irmas)
        self.marcador_n = nao_lidas
        self.marcador_id = None
        self.selecao_automatica = True
        self.alvo_inicial = self.banco.posicao(conv.conta_id, conv.id)
        self.carga_inicial = True     # a 1a resposta do servico ainda e a abertura
        # no WhatsApp o historico e local e rapido; no Telegram cada 100
        # mensagens sao uma consulta ao servidor
        teto = config.MENSAGENS_POR_VEZ[1] if self.contas.servico(conv.conta_id) == \
            "whatsapp" else 1000
        if nao_lidas:
            # todas as nao lidas, para o marcador ficar no lugar certo
            self._janelas[conv.chave] = max(
                self._limite_memoria(conv.chave),
                min(teto, nao_lidas + 10))
        guardadas = self.banco.mensagens(
            conv.conta_id, conv.id, self._limite_memoria(conv.chave))
        lista = self._mesclar(conv.chave, guardadas)
        for irma in irmas:
            # as mensagens da mesma pessoa em outra conta, na mesma lista
            lista = self._mesclar(conv.chave, self.banco.mensagens(
                irma.conta_id, irma.id, self._limite_memoria(conv.chave)))
        self._alinhar_autores(conv, lista)
        if self.marcador_n > 0 or not lista:
            # o banco pode nao ter as mensagens mais novas: o marcador so e
            # posto quando o servidor responder
            self.esperando_servidor = True
        self.rot_msgs.SetLabel("Mensagens de " + conv.nome)
        self.rot_caixa.SetLabel("Escreva para " + conv.nome
                                if conv.nome else "Digite sua mensagem")
        # o Telegram recusa texto acima de 4096 caracteres: a caixa para ali
        # (o WhatsApp nao tem limite pratico; 0 = limite padrao do controle)
        self._servico_da_caixa = self.contas.servico(conv.conta_id)
        self._limitar_a_caixa()
        self.caixa.SetValue(self.rascunhos.get(conv.chave, ""))
        self._escrita_liberada = not conv.somente_leitura
        self._mostrar_conversa(True, self._escrita_liberada)
        self.presenca = self.digitando = self.online_do_grupo = None
        if self.cfg.get("status_no_titulo"):
            # a verificacao de contatos online ja pode ter assinado esta
            # pessoa: o servidor nao responde de novo, entao o titulo parte
            # do ultimo estado conhecido e muda quando chegar novidade
            self.presenca = self.online.ultimo(conv.chave, time.monotonic())
        self._atualizar_titulo()
        p = self.contas.provedor(conv.conta_id)
        if p is not None:
            if self.cfg.get("status_no_titulo"):
                p.observar_presenca(conv.id)
            if hasattr(p, "conversa_aberta"):
                p.conversa_aberta(conv.id)
            if conv.somente_leitura and \
                    not getattr(self, "_aberta_da_arvore", False):
                # navegando pela árvore do Discord o rótulo já diz
                # "leitura": falar de novo a cada seta é ruído
                self.fala.falar("Conversa somente leitura: você não pode "
                                "escrever nela.")
            p.carregar_mensagens(conv.id, min(
                teto, self._limite_memoria(conv.chave)))
            precisa = getattr(p, "precisa_de_leitura", lambda _c: False)
            if conv.nao_lidas or conv.chave in self._leitura_pendente or                     precisa(conv.id):
                self._leitura_pendente.discard(conv.chave)
                p.marcar_como_lida(conv.id)
        for irma in irmas:
            pi = self.contas.provedor(irma.conta_id)
            if pi is not None:
                pi.carregar_mensagens(irma.id, min(
                    teto, self._limite_memoria(conv.chave)))
                if irma.nao_lidas or irma.chave in self._leitura_pendente:
                    self._leitura_pendente.discard(irma.chave)
                    pi.marcar_como_lida(irma.id)
            irma.nao_lidas = 0
        conv.nao_lidas = 0
        if self.marcador_n <= 0:
            # com nao lidas, a lista de conversas so e refeita quando o foco
            # sair dela (_dar_foco_as_mensagens): o rotulo perde o "N nao
            # lidas" e o leitor de tela repetiria a conversa
            self._preencher_conversas()
        self._preencher_mensagens(self._destino_inicial())
        log.info("conversa aberta (%d no cache, %d não lidas)", len(lista),
                 self.marcador_n)
        if self.marcador_n > 0:
            # o foco espera o servico responder: assim o leitor de tela fala
            # uma vez so, no marcador de nao lidas
            self.aguardando_foco = True
            wx.CallLater(3000, self._dar_foco_as_mensagens, conv.chave)
        elif not getattr(self, "_aberta_da_arvore", False):
            # aberta pela árvore do Discord: o foco fica na árvore, onde a
            # pessoa está navegando
            self._foco_inicial().SetFocus()

    def _foco_inicial(self):
        """Onde o foco cai ao abrir uma conversa: a lista de mensagens ou, se
        a pessoa escolheu e a conversa deixa escrever, a caixa de digitar."""
        if self.cfg.get("foco_ao_abrir_conversa") == "caixa" and                 self._escrita_liberada:
            return self.caixa
        return self.lista_msgs

    def _dar_foco_as_mensagens(self, chave=None):
        """Leva o foco para as mensagens depois que a selecao esta no lugar
        certo (assim o leitor de tela fala uma vez so)."""
        if not self.aguardando_foco or self.atual is None or \
                (chave is not None and chave != self.atual):
            return
        self.aguardando_foco = False
        if self.FindFocus() in (self.lista_conv, None):
            self._foco_inicial().SetFocus()
        self._preencher_conversas()     # tira o "N nao lidas" do rotulo

    def _esc_da_conversa(self):
        """Esc na conversa. Dentro de um topico de grupo (Telegram), volta
        para a lista de topicos do grupo, sem sair dele; Esc ali fecha."""
        aberta = self.atual
        self._fechar_conversa()
        if aberta is None:
            return
        if "#" not in aberta[1]:
            # grupo de uma comunidade agrupada: volta a escolher o grupo
            filho = self.indice.get(aberta)
            pai = (aberta[0], filho.comunidade_pai) if filho else None
            if pai in self._comunidades and aberta in self._ocultas:
                self._abrir_conversa(self._comunidades[pai])
                if self.atual is None and pai in self._chaves_conv:
                    self.lista_conv.SetSelection(self._chaves_conv.index(pai))
            return
        grupo = (aberta[0], aberta[1].split("#")[0])
        conv = self.indice.get(grupo)
        if conv is None:
            return
        self._abrir_conversa(conv)
        if self.atual is None and grupo in self._chaves_conv:
            self.lista_conv.SetSelection(self._chaves_conv.index(grupo))

    def _fechar_conversa(self):
        """Esc na lista de mensagens: fecha a conversa e volta para a lista
        de conversas. Mensagens que chegarem depois contam como novas."""
        if self._gravacao_rapida is not None:
            self._terminar_gravacao_rapida(enviar=False)
        if self.atual in self._chaves_conv:
            self.lista_conv.SetSelection(self._chaves_conv.index(self.atual))
        if self.resposta_a is not None:
            self._cancelar_resposta()
        self._descartar_anexos()
        self._cancelar_edicao(falar=False)
        self.modo_msg, self.marc_msg = False, set()
        self._guardar_posicao()
        self.volta_para = []
        texto = self.caixa.GetValue()
        if texto.strip():
            self.rascunhos[self.atual] = texto
        else:
            self.rascunhos.pop(self.atual, None)
        self.caixa.Clear()
        self.marcador_id = None
        self.marcador_n = 0
        antes = self.atual
        volta = self._busca_global_volta
        self._busca_global_volta = None
        volta_ao_canal = getattr(self, "_comentarios_volta", None)
        self._comentarios_volta = None
        self.atual = None
        self.presenca = self.digitando = self.online_do_grupo = None
        pa = self.contas.provedor(antes[0]) if antes else None
        if pa is not None:
            pa.parar_presenca(antes[1])
        self._ordenar()               # com filtro, a conversa pode sair
        self._preencher_conversas()
        self.mapa = [None]
        self._itens_msgs = []
        self.rot_msgs.SetLabel("Mensagens")
        self.lista_msgs.Set([TEXTO_SEM_CONVERSA])
        self._mostrar_conversa(False, False)
        self._atualizar_titulo()
        self.lista_conv.SetFocus()
        if volta and volta["chave"] == antes:
            wx.CallAfter(self._busca_global, volta["estado"])
        elif volta_ao_canal and volta_ao_canal["chave"] == antes and \
                volta_ao_canal["canal"] is not None:
            wx.CallAfter(self._abrir_conversa_de, volta_ao_canal["canal"])

    def _somente_leitura(self):
        """A conversa aberta nao aceita mensagens da conta? Se sim, avisa."""
        conv = self.indice.get(self.atual) if self.atual else None
        if conv is not None and conv.somente_leitura:
            bipe("erro")
            self.fala.falar(TEXTO_SOMENTE_LEITURA, interromper=True)
            return True
        return False

    def _mostrar_caixa(self):
        if self.atual is None:
            self.fala.falar(TEXTO_SEM_CONVERSA)
            return
        if self._somente_leitura():
            return
        self.caixa.SetFocus()

    def _sair_da_caixa(self):
        """Esc na caixa: primeiro cancela a resposta em andamento; sem
        resposta, fecha a conversa (o rascunho fica guardado). Midias coladas
        esperando o envio saem antes de tudo."""
        if self.editando is not None:
            self._cancelar_edicao()
            return
        if self.anexos:
            self._descartar_anexos(True)
            return
        if self.resposta_a is not None:
            self._cancelar_resposta()
            return
        self._esc_da_conversa()

    def _proxima_nao_lida(self):
        n = len(self._chaves_conv)
        inicio = self.lista_conv.GetSelection() + 1
        for k in range(n):
            i = (inicio + k) % n
            conv = self.indice.get(self._chaves_conv[i]) or \
                self._comunidades.get(self._chaves_conv[i])
            if conv is not None and conv.nao_lidas > 0:
                self.lista_conv.SetSelection(i)
                self.lista_conv.SetFocus()
                return
        bipe("erro")
        self.fala.falar("Nenhuma conversa com mensagens não lidas.")

    # Quanto o F5 espera as contas antes de dizer que nao terminou
    ESPERA_ATUALIZAR_S = 30

    def _atualizar_conversas(self, avisar=True):
        """F5. Com `avisar`, fala no comeco e, quando todas as contas
        conectadas devolvem a lista, fala e toca o som de tarefa pronta."""
        self._carregar_previas(refazer=True)
        contas = [c for c in list(self.estados)
                  if self.contas.provedor(c) is not None
                  and self.estados[c] == ev.CONECTADA]
        if not avisar:
            for conta_id in contas:
                self.contas.provedor(conta_id).atualizar_conversas()
            return
        antes = getattr(self, "_f5", None)
        if antes is not None and antes["relogio"] is not None:
            antes["relogio"].Stop()
        rodada = self._f5 = {"faltam": set(contas), "falhas": 0,
                             "inicio": time.monotonic(), "relogio": None}
        self.fala.falar("Atualizando as conversas.")
        log.info("F5: atualizando as conversas de %d conta(s)", len(contas))
        for conta_id in contas:
            p = self.contas.provedor(conta_id)

            def pronto(ok=True, conta_id=conta_id):
                wx.CallAfter(self._conta_atualizada, rodada, conta_id, ok)
            avisando = getattr(p, "atualizar_conversas_avisando", None)
            if avisando is not None:
                avisando(pronto)
            else:
                p.atualizar_conversas()
                pronto()
        if not contas:
            wx.CallAfter(self._conversas_atualizadas, rodada)
        else:
            rodada["relogio"] = wx.CallLater(
                self.ESPERA_ATUALIZAR_S * 1000,
                self._conversas_atualizadas, rodada, True)

    @seguro
    def _conta_atualizada(self, rodada, conta_id, ok):
        if getattr(self, "_f5", None) is not rodada:
            return                      # de um F5 anterior, ja encerrado
        rodada["faltam"].discard(conta_id)
        if not ok:
            rodada["falhas"] += 1
        if not rodada["faltam"]:
            self._conversas_atualizadas(rodada)

    @seguro
    def _conversas_atualizadas(self, rodada, estourou=False):
        """O F5 terminou (ou o prazo acabou): fala e som."""
        if getattr(self, "_f5", None) is not rodada:
            return
        self._f5 = None
        if rodada["relogio"] is not None:
            rodada["relogio"].Stop()
        demorou = time.monotonic() - rodada["inicio"]
        if estourou or rodada["falhas"]:
            log.warning("F5: não terminou em todas as contas (%.1f s, "
                        "faltaram %d, falharam %d)", demorou,
                        len(rodada["faltam"]), rodada["falhas"])
            bipe("erro")
            self.fala.falar("A atualização das conversas não terminou em "
                            "todas as contas.", interromper=True)
            return
        log.info("F5: conversas atualizadas em %.1f s", demorou)
        uso.registrar_tempo("f5", demorou)
        bipe("tarefa_pronta")
        self.fala.falar("Conversas atualizadas.", interromper=True)

    def _reconectar(self):
        self.pareamento_recusado.clear()
        for dados in self.cfg.contas():
            if dados.get("ativa", True) is not False and \
                    self.estados.get(dados["id"]) != ev.CONECTADA:
                self.contas.reconectar(dados["id"])

    # ============================================================ mensagens
    def _mensagens_atuais(self):
        """As mensagens que a lista mostra: sem as de quem foi silenciado."""
        msgs = self.cache.get(self.atual, []) if self.atual else []
        if msgs and not (self.cfg.get("mostrar_avisos_de_membros") and
                         not silenciados.do_grupo(
                             self.cfg.get("participantes_silenciados"),
                             *self.atual)):
            msgs = [x for x in msgs if not self._escondida(x)]
        if self._filtro_autor is not None:
            msgs = [x for x in msgs if self._do_autor_filtrado(x)]
        return msgs

    def _do_autor_filtrado(self, x):
        """A mensagem e da pessoa do filtro "so as mensagens de..."?"""
        f = self._filtro_autor
        if x.minha or f["minha"]:
            return x.minha and f["minha"]
        if not x.remetente:
            return False
        if x.remetente in f["formas"]:
            return True
        chave = (x.conta_id, x.remetente)
        if chave not in self._formas_cache:
            self._formas_cache[chave] = self._formas_do_remetente(
                x.conta_id, x.remetente)
        return bool(self._formas_cache[chave] & f["formas"])

    def _pode_filtrar_autor(self, x):
        conv = self.indice.get((x.conta_id, x.conversa_id))
        return bool(conv and conv.tipo == "grupo" and
                    (x.minha or x.remetente) and
                    not x.id.startswith("local-"))

    def _filtrar_por_autor(self, x=None):
        """Menu da mensagem, Filtrar mensagens deste participante: a lista
        passa a mostrar so as mensagens dele neste grupo (as ja carregadas).
        Esc, ou Mostrar todas as mensagens, volta ao normal."""
        x = x or self._mensagem_selecionada()
        if x is None or not self._pode_filtrar_autor(x):
            return
        if x.minha:
            nome, formas = "você", set()
        else:
            nome = x.autor or self._quem_enviou(x) or x.remetente
            formas = self._formas_do_remetente(x.conta_id, x.remetente) |                 {x.remetente}
        self._filtro_autor = {"nome": nome, "formas": formas,
                              "minha": bool(x.minha)}
        self._preencher_mensagens(x.id)
        total = len(self._mensagens_atuais())
        self.fala.falar("Só mensagens de %s: %s. Esc mostra todas." % (
            nome, self._plural(total, "mensagem", "mensagens")),
            interromper=True)

    def _limpar_filtro_autor(self, falar=True):
        """Tira o filtro por participante. False se nao havia."""
        if self._filtro_autor is None:
            return False
        self._filtro_autor = None
        if self.atual is not None:
            antes = self._mensagem_selecionada()
            self._preencher_mensagens(antes.id if antes is not None else None)
            if falar:
                self.fala.falar("Todas as mensagens.", interromper=True)
        return True

    def _escondida(self, x):
        """De participante silenciado, ou aviso de membros que a pessoa nao
        quer ver."""
        if x.tipo == m.AVISO_MEMBROS:
            return not self.cfg.get("mostrar_avisos_de_membros")
        return self._silenciado(x)

    def _silenciado(self, x):
        """A mensagem e de um participante silenciado neste grupo? A pessoa
        pode aparecer por outro endereco do que quando foi silenciada."""
        if x.minha or not x.remetente:
            return False
        return self._remetente_silenciado(x.conta_id, x.conversa_id,
                                          x.remetente)

    def _remetente_silenciado(self, conta_id, conversa_id, remetente):
        formas = silenciados.formas_do_grupo(
            self.cfg.get("participantes_silenciados"), conta_id, conversa_id)
        if not formas:
            return False
        if remetente in formas:
            return True
        chave = (conta_id, remetente)
        if chave not in self._formas_cache:
            self._formas_cache[chave] = self._formas_do_remetente(
                conta_id, remetente)
        return bool(self._formas_cache[chave] & formas)

    def _formas_do_remetente(self, conta_id, remetente):
        prov = self.contas.provedor(conta_id) if self.contas else None
        ler = getattr(prov, "formas_do_endereco", None)
        return set(ler(remetente)) if ler else {remetente}

    def _pode_silenciar(self, x):
        conv = self.indice.get((x.conta_id, x.conversa_id))
        return bool(conv and conv.tipo == "grupo" and not x.minha
                    and x.remetente and not x.id.startswith("local-"))

    def _silenciar_participante(self, x=None):
        """Esconde as mensagens de quem enviou esta, so neste grupo e so neste
        computador. Os detalhes do grupo trazem a pessoa de volta."""
        x = x or self._mensagem_selecionada()
        if x is None or not self._pode_silenciar(x):
            return
        nome = x.autor or self._quem_enviou(x) or x.remetente
        apagar = False
        if self.cfg.get("apagar_dos_silenciados"):
            apagar = self._perguntar_apagar_silenciado(x, nome)
            if apagar is None:
                return
        self.cfg.set("participantes_silenciados", silenciados.com_participante(
            self.cfg.get("participantes_silenciados"), x.conta_id,
            x.conversa_id, x.remetente, nome,
            self._formas_do_remetente(x.conta_id, x.remetente)))
        self._silenciados_mudaram((x.conta_id, x.conversa_id))
        if apagar:
            self._apagar_antigas_do_silenciado(x.conta_id, x.conversa_id, nome)
            return
        self.fala.falar("%s silenciado neste grupo. Para voltar a ver as "
                        "mensagens, use Participantes silenciados nos "
                        "detalhes do grupo." % nome, interromper=True)

    def _perguntar_apagar_silenciado(self, x, nome):
        """True: silenciar e apagar; False: so silenciar; None: desistiu."""
        whats = self.contas.servico(x.conta_id) == "whatsapp" \
            if self.contas else False
        onde = ("Elas saem daqui e do celular (como \"apagar para mim\": os "
                "outros membros não ficam sabendo)." if whats else
                "Elas saem só daqui: no Telegram, apagar em grupo é para "
                "todos.")
        dlg = wx.MessageDialog(
            self, "Silenciar %s e apagar as mensagens dela, as de agora e "
            "as que chegarem depois? %s Não dá para desfazer." % (nome, onde),
            "Silenciar participante",
            wx.YES_NO | wx.CANCEL | wx.CANCEL_DEFAULT | wx.ICON_QUESTION)
        dlg.SetYesNoCancelLabels("Silenciar e apagar", "Só silenciar",
                                 "Cancelar")
        try:
            r = dlg.ShowModal()
        finally:
            dlg.Destroy()
        if r == wx.ID_CANCEL:
            return None
        return r == wx.ID_YES

    def _apagar_antigas_do_silenciado(self, conta_id, conversa_id, nome):
        """As que o banco guarda de quem acabou de ser silenciado (a leitura
        fica fora da janela: o grupo pode ter milhares)."""
        def trabalho():
            achadas = []
            try:
                for (_, _, mid, _, _, data, minha, rem) in \
                        self.banco.mensagens_para_limpar(conta_id,
                                                         conversa_id):
                    if minha or not rem or mid.startswith("local-"):
                        continue
                    if self._remetente_silenciado(conta_id, conversa_id, rem):
                        achadas.append(types.SimpleNamespace(
                            conta_id=conta_id, conversa_id=conversa_id,
                            id=mid, minha=False, data=data, remetente=rem))
            except Exception:
                log.exception("achar as mensagens do silenciado")
            wx.CallAfter(self._antigas_do_silenciado_prontas, achadas, nome)
        threading.Thread(target=trabalho, daemon=True,
                         name="achar-silenciadas").start()

    @seguro
    def _antigas_do_silenciado_prontas(self, achadas, nome):
        self._apagar_silenciadas(achadas)
        log.info("silenciado: %d mensagens apagadas", len(achadas))
        self.fala.falar(
            "%s silenciado neste grupo. %s apagadas." % (
                nome, self._plural(len(achadas), "mensagem", "mensagens")
                .capitalize()), interromper=True)

    def _apagar_silenciadas(self, msgs):
        """Apaga em silencio as mensagens de participantes silenciados: aqui
        e, no WhatsApp, no celular (so para mim, pela fila com pausas). No
        Telegram so aqui."""
        msgs = [x for x in msgs
                if not x.minha and not x.id.startswith("local-")]
        if not msgs:
            return
        chaves = {(x.conta_id, x.conversa_id, x.id) for x in msgs}
        limpeza.apagar_mensagens(self.banco, chaves)
        self._tirar_da_memoria(chaves)
        por_conta = {}
        for x in msgs:
            por_conta.setdefault(x.conta_id, []).append(
                (x.conversa_id, x.id, False, x.data, x.remetente))
        for conta_id, itens in por_conta.items():
            if not self.contas or self.contas.servico(conta_id) != "whatsapp":
                continue
            prov = self.contas.provedor(conta_id)
            if prov is not None:
                threading.Thread(
                    target=self._apagar_silenciadas_na_conta,
                    args=(prov, itens), daemon=True,
                    name="apagar-silenciadas").start()

    def _apagar_silenciadas_na_conta(self, prov, itens):
        try:
            prov.apagar_varias_mensagens(itens, False)
        except Exception:
            log.exception("apagar as mensagens do silenciado no celular")

    def _silenciados_mudaram(self, chave):
        self._formas_cache.clear()
        self._refazer_previa(chave)
        self._preencher_conversas()
        if chave == self.atual:
            self._preencher_mensagens()

    def _linha_formatada(self, x, anterior, itens_linha, so_quando_muda,
                         porid):
        """A linha de UMA mensagem na lista de mensagens (o log da linha
        fixada ajuda a ver se o '(fixada)' entrou no texto)."""
        linha = m.formatar(
            x, m.ESTILO_AUTOR_PRIMEIRO, anterior,
            quem=self._quem_enviou(x), itens=itens_linha,
            autor_so_quando_muda=so_quando_muda,
            respondida=self._original(x, porid)
            or self._resposta_de_grupo(x)
            or self._motivo_do_original_ausente(x)
            or None)
        if m.fixada_agora(x):
            log.info("linha fixada na lista: %r", linha)
        return linha

    def _preencher_mensagens(self, destino=None, adiar=None):
        """Refaz a lista. destino: MARCADOR, "ultima" ou None (mantem).
        adiar: id de uma mensagem cujo texto novo NAO entra agora na lista
        (so quando a selecao sair dela): trocar o texto do item em foco faz o
        NVDA ler a linha de novo, por cima do que se esta ouvindo."""
        if self.atual is None:
            return
        msgs, respostas = self._em_threads(self._mensagens_atuais())
        antes = self._chave_selecionada()
        # com todas: resposta a quem foi silenciado continua dizendo a quem
        todas = self.cache.get(self.atual, [])
        porid = {x.id: x for x in todas}
        marcador = self._marcador_visivel(msgs, todas)
        nao_lidas_thread = {}
        if respostas and self.marcador_id is not None:
            nao_lidas_thread = threads_nucleo.contar_nao_lidas(
                todas, threads_nucleo.nao_lidas(todas, self.marcador_id))
        itens, mapa = [], []
        anterior = None
        lista = self.cfg.get("lista_mensagens")
        itens_linha = lista_msg_nucleo.ativos(lista)
        so_quando_muda = lista_msg_nucleo.so_quando_muda(lista)
        visual = self.modo_exibicao == aparencia.VISUAL
        info = []          # no modo visual: (tipo, dia, estado) por item
        if visual:
            # o estado vai pequeno, fora do texto do balao
            itens_linha = [x for x in itens_linha if x != "estado"]
        m.definir_limite_citacao(self.cfg.get("citacao_tamanho"))
        for x in msgs:
            if marcador is not None and x.id == marcador:
                itens.append(m.texto_marcador(self.marcador_n))
                mapa.append(MARCADOR)
                info.append(("marcador", "", ""))
            if visual:
                info.append(("minha" if x.minha else "outra",
                             aparencia.rotulo_do_dia(x.data),
                             (x.estado or "") if x.minha else ""))
            texto = m.formatar(x, m.ESTILO_AUTOR_PRIMEIRO, anterior,
                               quem=self._quem_enviou(x), itens=itens_linha,
                               autor_so_quando_muda=so_quando_muda,
                               respondida=self._original(x, porid)
                               or self._resposta_de_grupo(x)
                               or self._motivo_do_original_ausente(x)
                               or None)
            if self._thread is None and x.id in respostas:
                texto += " (%s)" % threads_nucleo.rotulo(
                    respostas[x.id], nao_lidas_thread.get(x.id, 0))
            itens.append(self._com_marca(texto, x.id in self.marc_msg))
            mapa.append(x.id)
            anterior = x
        if not itens:
            itens = [TEXTO_CARREGANDO if self.esperando_servidor
                     else TEXTO_SEM_MENSAGENS]
            mapa = [None]
        velho_mapa, velhos = self.mapa, self._itens_msgs
        self.mapa = mapa
        self._itens_msgs = itens
        if visual:
            self.lista_msgs.definir_info(info)
        if destino is None and mapa[:len(velho_mapa)] == velho_mapa \
                and velho_mapa != [None] and \
                self.lista_msgs.GetCount() == len(velho_mapa):
            # so mudou o fim ou o texto de algum item: mexe so no que mudou
            # e nao toca na selecao (o leitor de tela nao anuncia nada)
            for k, (a, b) in enumerate(zip(velhos, itens)):
                if a != b:
                    if adiar is not None and mapa[k] == adiar:
                        itens[k] = a          # a lista ainda mostra o velho
                        self._texto_adiado = True
                        continue
                    self.lista_msgs.SetString(k, b)
            for texto in itens[len(velho_mapa):]:
                self.lista_msgs.Append(texto)
            self._atualizar_botoes()
            return
        i_antes = self.lista_msgs.GetSelection()
        # com a tela congelada o ListBox monta milhares de itens ~3x mais
        # rapido (sem redesenhar a cada item)
        self.lista_msgs.Freeze()
        try:
            self.lista_msgs.Set(itens)
        finally:
            self.lista_msgs.Thaw()
        sel = len(itens) - 1
        if destino == MARCADOR:
            if MARCADOR in mapa:
                sel = mapa.index(MARCADOR)
        elif destino not in (None, "ultima"):
            if destino in mapa:
                sel = mapa.index(destino)
            elif MARCADOR in mapa:
                sel = mapa.index(MARCADOR)
        elif destino is None:
            if antes in mapa:
                sel = mapa.index(antes)
            elif i_antes >= 0:
                sel = min(i_antes, len(itens) - 1)   # perto de onde estava
        self.lista_msgs.SetSelection(sel)
        self._atualizar_botoes()

    # ---- threads
    def _threads_ativas(self):
        conv = self.indice.get(self.atual) if self.atual else None
        return bool(self.cfg.get("conversas_em_threads") and conv is not None
                    and conv.tipo == "grupo")

    def _em_threads(self, msgs):
        """(mensagens que a lista mostra, {raiz: respostas}). Sem a opcao, ou
        fora de grupo, e tudo como esta."""
        if not self._threads_ativas():
            self._thread = None
            self._respostas_das_raizes = {}
            return msgs, {}
        visiveis, respostas = threads_nucleo.visiveis(msgs, self._thread)
        if self._thread is not None and self._thread not in respostas:
            self._thread = None      # a thread esvaziou ou a raiz sumiu
            visiveis, respostas = threads_nucleo.visiveis(msgs)
        self._respostas_das_raizes = respostas
        return visiveis, respostas

    def _abrir_thread_selecionada(self):
        """Enter numa raiz com respostas abre a thread. False se a mensagem
        selecionada nao e uma."""
        if self._thread is not None or not self._threads_ativas():
            return False
        x = self._mensagem_selecionada()
        if x is None or x.id not in self._respostas_das_raizes:
            return False
        self._abrir_thread(x)
        return True

    def _abrir_thread(self, x):
        n = self._respostas_das_raizes.get(x.id, 0)
        self._thread = x.id
        self._preencher_mensagens(x.id)
        self.selecao_automatica = False
        nome = "você" if x.minha else (self._quem_enviou(x) or x.autor
                                       or "mensagem")
        self.fala.falar("Thread de %s, %s. Esc volta ao grupo." % (
            nome, self._plural(n, "resposta", "respostas")),
            interromper=True)

    def _fechar_thread(self, falar=True):
        """Esc na thread: volta a lista do grupo, na raiz. False se nao havia
        thread aberta."""
        if self._thread is None:
            return False
        raiz = self._thread
        self._thread = None
        if self.atual is not None:
            self._preencher_mensagens(raiz)
            self.selecao_automatica = False
            if falar:
                self.fala.falar("Grupo.", interromper=True)
        return True

    def _expor_na_lista(self, id_):
        """Antes de ir a uma mensagem (busca, resposta, citacao): se ela esta
        numa thread que a lista nao mostra agora, abre essa thread. True se
        isso mudou o que a lista mostra."""
        if not self._threads_ativas():
            return False
        porid = {x.id: x for x in self._mensagens_atuais()}
        if id_ not in porid:
            return False
        raiz = threads_nucleo.raiz_de(porid[id_], porid)
        antes = self._thread
        if raiz == id_:
            if self._thread not in (None, id_):
                self._thread = None
        elif self._thread != raiz:
            self._thread = raiz
        return self._thread != antes

    def _marcador_visivel(self, msgs, todas):
        """A 1a nao lida pode ser de quem foi silenciado: vale a seguinte.
        Em threads, o marcador fica na 1a thread (na ordem da lista) com
        mensagem nao lida, ou na 1a nao lida da thread aberta."""
        if self.marcador_id is not None and self._threads_ativas():
            ids = threads_nucleo.nao_lidas(todas, self.marcador_id)
            raiz, primeira = threads_nucleo.raiz_com_nao_lida(
                self._mensagens_atuais(), ids, self._thread)
            alvo = raiz if self._thread is None else primeira
            return alvo if alvo in {x.id for x in msgs} else None
        if self.marcador_id is None or len(msgs) == len(todas):
            return self.marcador_id
        visiveis = {x.id for x in msgs}
        achou = False
        for x in todas:
            achou = achou or x.id == self.marcador_id
            if achou and x.id in visiveis:
                return x.id
        return None

    def _destino_inicial(self):
        """Onde a selecao cai ao abrir a conversa: no marcador, se ha nao
        lidas; senao no ponto em que a pessoa parou (ou no fim)."""
        alvo = self.alvo_inicial
        if self.marcador_n > 0:
            return MARCADOR      # com nao lidas, abre sempre no marcador
        if alvo == "":
            return "ultima"
        if alvo:
            return alvo      # se nao estiver na lista, cai no marcador/fim
        return MARCADOR if self.marcador_id else "ultima"

    def _guardar_posicao(self):
        """Grava onde a selecao esta (no fim da lista: ''), para reabrir a
        conversa no mesmo ponto."""
        if self.atual is None or self.mapa == [None]:
            return
        i = self.lista_msgs.GetSelection()
        if i < 0:
            return
        if i >= len(self.mapa) - 1:
            alvo = ""
        else:
            alvo = self.mapa[i]
            if alvo == MARCADOR:
                alvo = self.mapa[i + 1]
        try:
            self.banco.salvar_posicao(self.atual[0], self.atual[1], alvo or "")
        except Exception:
            log.exception("erro ao guardar a posição da conversa")

    def _ir_nao_lidas(self):
        """Alt 2: na lista de conversas, a proxima conversa com nao lidas;
        dentro da conversa, o marcador de mensagens nao lidas."""
        if self.FindFocus() is self.lista_conv or self.atual is None:
            self._proxima_nao_lida()
            return
        if MARCADOR in self.mapa:
            self.lista_msgs.SetSelection(self.mapa.index(MARCADOR))
            self.selecao_automatica = False
            self.lista_msgs.SetFocus()
            return
        if self._ir_thread_com_nao_lida():
            self.lista_msgs.SetFocus()
            return
        self.lista_msgs.SetFocus()
        bipe("erro")
        self.fala.falar("Nenhuma mensagem não lida nesta conversa.",
                        interromper=True)

    def _ir_thread_com_nao_lida(self):
        """Alt 2 sem marcador na lista (a thread aberta nao tem nao lidas):
        vai a 1a thread que tem. True se achou."""
        if self.marcador_id is None or not self._threads_ativas():
            return False
        todas = self.cache.get(self.atual, [])
        ids = threads_nucleo.nao_lidas(todas, self.marcador_id)
        raiz, primeira = threads_nucleo.raiz_com_nao_lida(
            self._mensagens_atuais(), ids)
        if raiz is None:
            return False
        self._thread = raiz if primeira != raiz else None
        self._preencher_mensagens(MARCADOR)
        self.selecao_automatica = False
        return True

    def _motivo_do_original_ausente(self, x):
        """Por que a mensagem respondida nao esta aqui, quando foi o proprio
        Aurora Social que a tirou (limpeza ou conversa apagada); '' se nao se
        sabe."""
        if not x.resposta_a or self.banco is None:
            return ""
        if self.banco.foi_limpa(x.conta_id, x.conversa_id, x.resposta_a):
            return "uma mensagem que foi limpa deste computador"
        if self.banco.apagada_ate(x.conta_id, x.conversa_id) is not None:
            return ("uma mensagem de antes de a conversa ser apagada deste "
                    "computador")
        return ""

    def _original(self, x, porid):
        """A mensagem que `x` responde: da lista ou, se ficou fora dela, do
        banco de dados."""
        if not x.resposta_a:
            return None
        o = porid.get(x.resposta_a)
        if o is None and self.banco is not None:
            o = self.banco.mensagem(x.conta_id, x.conversa_id, x.resposta_a)
            if o is not None:
                porid[o.id] = o
        return o

    def _original_de_grupo(self, x):
        """A mensagem de grupo que `x` (numa conversa com uma pessoa)
        responde em particular: o WhatsApp guarda o id dela, e ela mora na
        conversa do grupo. None se nao e esse caso ou nao esta guardada."""
        if not x.resposta_a or self.banco is None or self.contas is None:
            return None
        chave = (x.conta_id, x.conversa_id, x.resposta_a)
        if chave in self._de_grupo:
            return self._de_grupo[chave]
        achada = None
        conv = self.indice.get((x.conta_id, x.conversa_id))
        if conv is not None and conv.tipo == "privada" and                 self.contas.servico(x.conta_id) == "whatsapp":
            for y in self.banco.mensagens_por_id(x.conta_id, [x.resposta_a]):
                dono = self.indice.get((y.conta_id, y.conversa_id))
                if y.conversa_id != x.conversa_id and dono is not None                         and dono.tipo == "grupo":
                    achada = y
                    break
        self._de_grupo[chave] = achada
        return achada

    def _resposta_de_grupo(self, x):
        """Como a linha cita a mensagem do grupo: 'Ana, no grupo Turma:
        "texto"'. Vazio se `x` nao responde a mensagem de grupo."""
        o = self._original_de_grupo(x)
        if o is None:
            return ""
        grupo = self.indice[(o.conta_id, o.conversa_id)].nome
        quem = "você" if o.minha else (o.autor or "mensagem")
        return '%s, no grupo %s: "%s"' % (quem, grupo, m.citacao(o))

    def _chave_selecionada(self):
        i = self.lista_msgs.GetSelection()
        return self.mapa[i] if 0 <= i < len(self.mapa) else None

    def _selecionado_no_fim(self):
        return self.lista_msgs.GetSelection() >= self.lista_msgs.GetCount() - 1

    def _mensagem_selecionada(self):
        chave = self._chave_selecionada()
        for x in self._mensagens_atuais():
            if x.id == chave:
                return x
        return None

    def _detalhes_ou_marcador(self):
        if self._chave_selecionada() == MARCADOR:
            self.fala.falar("Marcador. As mensagens não lidas começam na "
                            "próxima.")
            return
        if self._abrir_thread_selecionada():
            return
        x = self._mensagem_selecionada()
        if x is not None and not x.id.startswith("local-"):
            if x.tipo in armazem.BAIXAVEIS:
                # mesmo com link na legenda: os links sao botoes (Tab)
                self._enter_na_midia(x)
                return
            self._mostrar_texto(x)
            return
        self._detalhes()

    ENTER_DA_MIDIA = {"audio": "enter_audio", "imagem": "enter_imagem",
                      "figurinha": "enter_imagem", "video": "enter_video",
                      "pdf": "enter_pdf"}

    def _espaco_na_midia(self, x):
        """Espaco numa midia (fora da selecao): faz o que a pessoa escolheu
        em "Espaço nas mídias". Devolve False quando a opcao e "nada", para
        a tecla seguir seu caminho."""
        opcao = self.ENTER_DA_MIDIA.get(self._genero_ia(x))
        if not opcao:
            return False
        acao = self.cfg.get(opcao.replace("enter_", "espaco_")) or "nada"
        if acao == "nada":
            return False
        self._enter_na_midia(x, acao)
        return True

    def _mostrar_legenda(self, x):
        if not (x.texto or "").strip():
            self.fala.falar("Esta mensagem não tem legenda.", interromper=True)
            return
        autor = "você" if x.minha else (x.autor or "mensagem")
        dialogos.mostrar_mensagem(self, "Legenda de %s" % autor, x.texto,
                                  self._copiar_texto)

    def _enter_na_midia(self, x, acao=None):
        """Enter numa midia faz o que a pessoa escolheu: abrir ou reproduzir,
        so baixar, ou transcrever/descrever (mostrando o texto se ja
        existe). O Espaco passa a acao ja escolhida em `acao`."""
        if acao is None:
            opcao = self.ENTER_DA_MIDIA.get(self._genero_ia(x))
            acao = (self.cfg.get(opcao) if opcao else "abrir") or "abrir"
        if acao == "legenda":
            self._mostrar_legenda(x)
        elif acao == "baixar":
            self._abrir_midia(False, x)
        elif acao == "ia":
            self._transcrever_descrever(x)
        else:
            self._abrir_midia(True, x)

    def _mostrar_texto(self, x):
        """Enter numa mensagem so de texto: o texto numa caixa somente
        leitura, com Copiar texto e Fechar (Esc fecha). Os detalhes seguem em
        Alt Enter."""
        if m.enquete_de(x):
            self._abrir_enquete(x)
            return
        autor = "você" if x.minha else (x.autor or "mensagem")
        dialogos.mostrar_mensagem(
            self, "Mensagem de %s" % autor, x.texto or m.conteudo(x),
            self._copiar_texto)

    def _enviar_minha_localizacao(self):
        """Envia onde o computador esta para a conversa aberta."""
        if self._so_texto_no_status():
            return
        destino = self._destino_do_envio()
        if destino is None:
            return
        _, conversa_id, prov = destino
        if not getattr(prov, "PODE_ENVIAR_LOCALIZACAO", False):
            self.fala.falar("Este serviço não envia localização.",
                            interromper=True)
            return
        robos.enviar_localizacao(self, prov, conversa_id)

    def _enviar_contatos(self):
        """Envia cartoes de contato para a conversa aberta."""
        if self._so_texto_no_status():
            return
        destino = self._destino_do_envio()
        if destino is None:
            return
        conta_id, conversa_id, prov = destino
        if not getattr(prov, "PODE_ENVIAR_CONTATOS", False):
            self.fala.falar("Este serviço não envia contatos.",
                            interromper=True)
            return
        from aurora_social.interface import contatos as ui_contatos
        from aurora_social.nucleo import enviar_contatos as ec
        conv = self.indice.get((conta_id, conversa_id))
        dlg = ui_contatos.DialogoEnviarContatos(
            self, ec.opcoes(self.banco.contatos()),
            conv.nome if conv else "esta conversa")
        try:
            if dlg.ShowModal() != wx.ID_OK:
                return
            escolhidos = dlg.escolhidos()
        finally:
            dlg.Destroy()
        prov.enviar_contatos(conversa_id, escolhidos)
        self.fala.falar("Enviando o contato." if len(escolhidos) == 1
                        else "Enviando %d contatos." % len(escolhidos),
                        interromper=True)

    def _agendar_mensagem(self):
        """Agenda o texto da caixa (ou o que se escrever na janela) para uma
        data e hora; o servidor envia na hora marcada, mesmo com o Aurora Social
        fechado."""
        if self._so_texto_no_status():
            return
        destino = self._destino_do_envio()
        if destino is None:
            return
        conta_id, conversa_id, prov = destino
        if not getattr(prov, "PODE_AGENDAR", False):
            self.fala.falar("Este serviço ainda não agenda mensagens.",
                            interromper=True)
            return
        if self.editando is not None:
            self.fala.falar("Termine a edição e tente de novo.",
                            interromper=True)
            return
        from aurora_social.interface.agendadas import DialogoAgendar
        conv = self.indice.get((conta_id, conversa_id))
        nome = conv.nome if conv else "esta conversa"
        local = bool(getattr(prov, "AGENDA_LOCAL", False))
        nativa = local and self._agenda_nativa_possivel(prov)
        anexos = list(self.anexos)
        resumo = ""
        if anexos:
            from collections import Counter
            tipos = Counter(m.NOMES_TIPOS.get(a.tipo, "mídia")
                            for a in anexos)
            resumo = ", ".join("%d %s" % (n, t) if n > 1 else t
                               for t, n in tipos.items())
        da_caixa = self.caixa.GetValue().strip()
        # com o texto ja na caixa (a legenda, no caso de midia) a janela so
        # o mostra; sem texto, ele se digita ali mesmo
        dlg = DialogoAgendar(self, nome, da_caixa, editar_texto=not da_caixa,
                             local=local, resumo=resumo, nativa=nativa,
                             falar=lambda t: self.fala.falar(
                                 t, interromper=True))
        try:
            if dlg.ShowModal() != wx.ID_OK:
                return
            texto, quando = dlg.escolhido()
        finally:
            dlg.Destroy()
        resposta = self.resposta_a.id if self.resposta_a else ""
        mencoes = list(self.mencoes) or None
        self.fala.falar("Agendando.", interromper=True)
        aceitam = [self._aceita_legenda(a.tipo) for a in anexos]

        def trabalho():
            feitos, usou_texto, ok, motivo = 0, False, True, ""
            try:
                for a, aceita in zip(anexos, aceitam):
                    legenda = texto if aceita and texto and \
                        not usou_texto else ""
                    ok, motivo = prov.agendar_arquivo(
                        conversa_id, a, legenda, quando, resposta,
                        mencoes if legenda else None)
                    if not ok:
                        break
                    feitos += 1
                    usou_texto = usou_texto or bool(legenda)
                if ok and texto and not usou_texto:
                    # sem legenda possivel (so audio no WhatsApp) ou sem
                    # anexos: o texto vai como mensagem, na mesma hora
                    ok, motivo = prov.agendar_texto(
                        conversa_id, texto, quando, resposta, mencoes)
                    usou_texto = ok
            except Exception:
                log.exception("agendar a mensagem")
                ok, motivo = False, "algo deu errado"
            fora = local and bool(getattr(prov, "agendamento_local", None)
                                  is None or prov.agendamento_local(
                                      quando, bool(feitos)))
            wx.CallAfter(self._agendou, ok, motivo, quando, texto,
                         (conta_id, conversa_id), fora, anexos[:feitos],
                         usou_texto)
        threading.Thread(target=trabalho, daemon=True,
                         name="agendar-mensagem").start()

    @seguro
    def _agendou(self, ok, motivo, quando, texto, chave, local=False,
                 feitos=(), usou_texto=True):
        """`feitos`: os anexos que ja foram agendados (saem da lista de
        anexos); `usou_texto`: o texto foi agendado, de legenda ou sozinho."""
        from aurora_social.nucleo import agendamento as ag
        if feitos:
            for a in feitos:
                if a in self.anexos:
                    self.anexos.remove(a)
            colagem.descartar(list(feitos))
            self._rotular_caixa()
        if not ok:
            bipe("erro")
            resto = "A mensagem continua na caixa."
            if feitos:
                resto = ("%d já ficou agendado; o restante continua na caixa "
                         "e nos anexos." % len(feitos))
            self.fala.falar("Não consegui agendar: %s. %s" % (motivo, resto),
                            interromper=True)
            return
        # o texto agendado sai da caixa, como se tivesse sido enviado
        if usou_texto and self.atual == chave and \
                self.caixa.GetValue().strip() == texto:
            self.caixa.Clear()
        if self.atual == chave:
            self.mencoes = []
            if self.resposta_a is not None:
                self.resposta_a = None
                self._rotular_caixa()
        total = len(feitos)
        quantas = "" if not total else " (%s)" % (
            "1 mídia" if total == 1 else "%d mídias" % total)
        self.fala.falar("Mensagem agendada para %s%s.%s" % (
            ag.descricao(quando, datetime.now()), quantas,
            " O Aurora Social precisa estar aberto e conectado nessa hora."
            if local else ""), interromper=True)

    def _conferir_agendadas(self, repetir=True):
        """Agenda propria (WhatsApp): envia o que chegou na hora e, do que
        passou da hora com o programa fechado ou sem conexao, pergunta o que
        fazer. Confere a cada 15 segundos."""
        try:
            for dados in self.cfg.contas():
                cid = dados["id"]
                prov = self.contas.provedor(cid) if self.contas else None
                if prov is None or not getattr(prov, "AGENDA_LOCAL", False) \
                        or self.estados.get(cid) != ev.CONECTADA:
                    continue
                prontas, atrasadas = prov.vencidas_da_agenda(
                    time.time(), ag_nucleo.TOLERANCIA_SEGUNDOS)
                for x in prontas:
                    prov.enviar_agendada(x["id"])
                if atrasadas:
                    self._perguntar_atrasadas(prov, atrasadas)
        except Exception:
            log.exception("erro ao conferir as mensagens agendadas")
        finally:
            if repetir:
                wx.CallLater(15000, self._conferir_agendadas)

    def _conferir_pedidos_de_entrada(self):
        """Avisa de pedidos de entrada esperando nos grupos do WhatsApp que a
        pessoa administra. Na primeira vez (ao abrir) diz o que ja esperava;
        depois, so os pedidos novos. A consulta roda fora da interface."""
        try:
            minutos = int(self.cfg.get("pedidos_de_entrada_intervalo") or 15)
        except (TypeError, ValueError):
            minutos = 15
        wx.CallLater(max(1, minutos) * 60 * 1000,
                     self._conferir_pedidos_de_entrada)
        if not self.cfg.get("avisar_pedidos_de_entrada"):
            self._pedidos_vistos = None      # ligar de novo recomeca
            return
        if getattr(self, "_conferindo_pedidos", False):
            return
        contas = []
        for dados in self.cfg.contas():
            prov = self.contas.provedor(dados["id"]) if self.contas else None
            if prov is not None and self.estados.get(dados["id"]) == \
                    ev.CONECTADA and dados.get("servico") == "whatsapp":
                contas.append((dados["id"], dados.get("nome") or "", prov))
        if not contas:
            return
        primeira = getattr(self, "_pedidos_vistos", None) is None
        vistos = self._pedidos_vistos = (
            {} if primeira else self._pedidos_vistos)
        self._conferindo_pedidos = True

        def trabalho():
            novos = []        # (nome do grupo, quantos novos)
            total = 0
            try:
                for cid, _nome, prov in contas:
                    for gid, nome in prov.grupos_que_administro():
                        ok, lista = prov.pedidos_de_entrada(gid)
                        if not ok:
                            continue
                        ids = {p["id"] for p in lista}
                        antes = vistos.get((cid, gid), set())
                        vistos[(cid, gid)] = ids
                        total += len(ids)
                        n = len(ids - antes)
                        if n:
                            novos.append((nome, n, len(ids), prov, gid))
                        time.sleep(0.5)
            except Exception:
                log.exception("conferir pedidos de entrada")
            finally:
                wx.CallAfter(self._pedidos_conferidos, novos, primeira)
        threading.Thread(target=trabalho, daemon=True,
                         name="conferir-pedidos").start()

    def _pedidos_conferidos(self, novos, primeira):
        self._conferindo_pedidos = False
        if not novos:
            return
        log.info("pedidos de entrada: %s", [x[:3] for x in novos])
        from aurora_social.interface.grupo_extras import (
            DialogoAvisoPedidos, texto_do_aviso_de_pedidos)
        texto = texto_do_aviso_de_pedidos(
            [(nome, n, tot) for nome, n, tot, _p, _g in novos], primeira)
        # janela de proposito intrusiva: quem administra o grupo precisa
        # decidir (ou adiar de caso pensado), nao so ouvir de passagem
        if getattr(self, "_aviso_de_pedidos_aberto", False):
            return
        self._aviso_de_pedidos_aberto = True
        try:
            if self.IsIconized() or not self.IsShown():
                self.Show()
                self.Iconize(False)
            self.Raise()
            aviso = DialogoAvisoPedidos(self, texto)
            try:
                aviso.ShowModal()
                ver = aviso.ver
            finally:
                aviso.Destroy()
            if not ver:
                return
            from aurora_social.interface.grupo_extras import DialogoPedidos
            for nome, _n, _tot, prov, gid in novos:
                dlg = DialogoPedidos(self, prov, gid, nome, self.fala)
                try:
                    dlg.ShowModal()
                finally:
                    dlg.Destroy()
        finally:
            self._aviso_de_pedidos_aberto = False

    def _perguntar_atrasadas(self, prov, atrasadas):
        """Sim envia agora, Nao descarta, Cancelar deixa na lista para ver
        depois (em Mensagens agendadas)."""
        primeira = atrasadas[0]
        conv = self.indice.get((prov.conta.id, primeira["conversa_id"]))
        quando = datetime.fromtimestamp(primeira["quando"])
        resumo = ag_nucleo.linha(primeira["texto"], quando, datetime.now(),
                                 limite=80)
        n = len(atrasadas)
        nome = conv.nome if conv else "uma conversa"
        r = wx.MessageBox(
            "%s passou da hora enquanto o Aurora Social estava fechado ou sem "
            "conexão. %s\n\nSim: enviar agora. Não: descartar. Cancelar: "
            "deixar na lista de Mensagens agendadas para decidir depois." % (
                "1 mensagem agendada" if n == 1 else
                "%d mensagens agendadas" % n,
                ("Para %s, %s" % (nome, resumo)) if n == 1 else
                ("A primeira, para %s: %s" % (nome, resumo))),
            "Mensagens agendadas atrasadas",
            wx.YES_NO | wx.CANCEL | wx.ICON_QUESTION, self)
        if r == wx.YES:
            for x in atrasadas:
                prov.enviar_agendada(x["id"])
            self.fala.falar("Enviando.", interromper=True)
        elif r == wx.NO:
            prov.descartar_agendadas([x["id"] for x in atrasadas])
            self.fala.falar("Descartadas.", interromper=True)
        else:
            self.fala.falar("Ficaram na lista de Mensagens agendadas.",
                            interromper=True)

    @staticmethod
    def _agenda_nativa_possivel(prov):
        """True se o provedor agenda no servidor para um horario comum."""
        f = getattr(prov, "agenda_nativa", None)
        return bool(f and f(datetime.now() + timedelta(minutes=20)))

    def _ver_agendadas(self):
        """Lista as agendadas da conversa aberta: mudar o horário e cancelar."""
        destino = self._destino_do_envio()
        if destino is None:
            return
        conta_id, conversa_id, prov = destino
        if not getattr(prov, "PODE_AGENDAR", False):
            self.fala.falar("Este serviço ainda não agenda mensagens.",
                            interromper=True)
            return
        from aurora_social.interface.agendadas import DialogoAgendadas
        conv = self.indice.get((conta_id, conversa_id))
        dlg = DialogoAgendadas(
            self, conv.nome if conv else "esta conversa",
            lambda: prov.agendadas(conversa_id),
            lambda x, quando: prov.mudar_horario_agendada(
                conversa_id, x["id"], quando),
            lambda x: prov.cancelar_agendadas(conversa_id, [x["id"]]),
            falar=lambda t: self.fala.falar(t, interromper=True),
            local=bool(getattr(prov, "AGENDA_LOCAL", False)),
            nativa=self._agenda_nativa_possivel(prov))
        try:
            dlg.ShowModal()
        finally:
            dlg.Destroy()

    def _grupo_com_topicos(self):
        """(conversa do grupo, provedor) do grupo com topicos em foco: o da
        conversa aberta (um topico dele) ou o selecionado na lista; None se
        nao ha."""
        candidatas = []
        if self.atual is not None:
            aberta = self.indice.get(self.atual)
            if aberta is not None:
                candidatas.append(aberta)
        sel = self._conversa_selecionada()
        if sel is not None:
            candidatas.append(sel)
        for conv in candidatas:
            chat = conv.id.partition("#")[0]
            grupo = self.indice.get((conv.conta_id, chat), conv)
            if "#" in conv.id or self._topicos_de(grupo):
                prov = self.contas.provedor(conv.conta_id) \
                    if self.contas else None
                if prov is not None and getattr(prov, "PODE_CRIAR_TOPICO",
                                                False):
                    return grupo, prov
        return None

    @seguro
    def _novo_topico(self):
        """Cria um topico no grupo com topicos do Telegram em foco (o grupo
        selecionado na lista ou o da conversa aberta)."""
        achado = self._grupo_com_topicos()
        if achado is None:
            self.fala.falar(
                "Selecione ou abra um grupo do Telegram dividido em "
                "tópicos.", interromper=True)
            return
        grupo, prov = achado
        dlg = wx.TextEntryDialog(
            self, "Nome do novo tópico em %s:" % grupo.nome,
            "Novo tópico")
        try:
            if dlg.ShowModal() != wx.ID_OK:
                return
            titulo = dlg.GetValue().strip()
        finally:
            dlg.Destroy()
        if not titulo:
            self.fala.falar("Escreva o nome do tópico.", interromper=True)
            return
        self.fala.falar("Criando o tópico.", interromper=True)

        def trabalho():
            ok, texto, cid = prov.criar_topico(grupo.id, titulo)
            wx.CallAfter(self._topico_criado, grupo, ok, texto, cid)
        threading.Thread(target=trabalho, daemon=True,
                         name="criar-topico").start()

    @seguro
    def _topico_criado(self, grupo, ok, texto, cid):
        if not ok:
            bipe("erro")
            self.fala.falar(texto or "Não consegui criar o tópico.",
                            interromper=True)
            return
        bipe("tarefa_pronta")
        conv = self.indice.get((grupo.conta_id, cid)) if cid else None
        if conv is not None:
            self.fala.falar("Tópico criado.", interromper=True)
            self._abrir_conversa_de(conv)
        else:
            self.fala.falar("Tópico criado. Ele aparece na lista de "
                            "tópicos do grupo.", interromper=True)

    def _nova_enquete(self):
        """Cria uma enquete na conversa aberta (WhatsApp e Telegram)."""
        if self._so_texto_no_status():
            return
        destino = self._destino_do_envio()
        if destino is None:
            return
        conta_id, conversa_id, prov = destino
        if not getattr(prov, "PODE_CRIAR_ENQUETE", False):
            self.fala.falar("Este serviço não cria enquetes.",
                            interromper=True)
            return
        servico = self.contas.servico(conta_id)
        avancada = bool(servico == "whatsapp" and getattr(
            prov, "PODE_ENQUETE_AVANCADA", False)
            and self.cfg.get("enquetes_avancadas_whatsapp"))
        if avancada:
            pedido = ui_nova_enquete.pedir_enquete(
                self, servico, self.fala, avancada=True)
        else:
            pedido = ui_nova_enquete.pedir_enquete(self, servico, self.fala)
        if pedido is None:
            self.caixa.SetFocus()
            return
        pergunta, opcoes, multipla, anonima = pedido[:4]
        if len(pedido) > 4 and pedido[4]:
            prov.criar_enquete(conversa_id, pergunta, opcoes, multipla,
                               anonima, avancada=pedido[4])
        else:
            prov.criar_enquete(conversa_id, pergunta, opcoes, multipla,
                               anonima)
        self.fala.falar("Criando a enquete.", interromper=True)
        self.caixa.SetFocus()

    def _abrir_enquete(self, x=None):
        """A janela da enquete: as opcoes com a contagem e, se o servico
        deixa e a conta esta conectada, o voto."""
        x = x or self._mensagem_selecionada()
        if x is None or not m.enquete_de(x):
            self.fala.falar("Esta mensagem não é uma enquete.",
                            interromper=True)
            return
        prov = self.contas.provedor(x.conta_id) if self.contas else None
        pode = bool(prov is not None and getattr(prov, "PODE_VOTAR", False)
                    and self.estados.get(x.conta_id) == ev.CONECTADA)

        def obter():
            return self.banco.mensagem(x.conta_id, x.conversa_id, x.id) or x
        if pode:
            prov.atualizar_enquete(x)         # o Telegram traz o resultado
        ui_enquete.abrir(
            self, obter, pode,
            (lambda escolhas: prov.votar_enquete(obter(), escolhas))
            if prov is not None else (lambda escolhas: None),
            (lambda: prov.atualizar_enquete(obter()))
            if prov is not None else (lambda: None), self.fala)

    def _copiar_texto(self, texto, aviso="Texto copiado."):
        if wx.TheClipboard.Open():
            try:
                wx.TheClipboard.SetData(wx.TextDataObject(texto))
                wx.TheClipboard.Flush()    # continua ali depois de fechar o app
            finally:
                wx.TheClipboard.Close()
        self.fala.falar(aviso)

    def _detalhes(self):
        x = self._mensagem_selecionada()
        if x is None:
            return
        conv = self.indice.get(self.atual)
        recibos = []
        if x.minha and self.banco is not None and not x.id.startswith("local-"):
            recibos = self.banco.recibos(x.conta_id, x.conversa_id, x.id)
        em_grupo = bool(conv is not None and conv.tipo == "grupo" and x.minha)
        # so o WhatsApp avisa quem recebeu, abriu e reproduziu em grupos
        contagens = self.contas.servico(x.conta_id) == "whatsapp"
        nomes = {}
        prov = self.contas.provedores.get(x.conta_id) if recibos else None
        for quem in {r[0] for r in recibos}:
            try:
                nome = prov.nome_de_participante(quem) if prov else ""
            except Exception:
                nome = ""
            if nome:
                nomes[quem] = nome
        midia = None
        if x.tipo in armazem.BAIXAVEIS and self.midias is not None:
            midia = "baixada" if self.midias.caminho(x) else "não baixada"
        extras = m.extras_de(x)
        acoes = self._acoes_da_mensagem(x)
        links = [tuple(l) for l in extras["links"]]
        vistos = {u for u, _ in links}
        links += [l for l in m.extrair_links(x.texto) if l[0] not in vistos]
        links = self._sem_links_de_convite(links, acoes)
        controle = None
        if em_grupo and contagens and recibos:
            controle = ControleRecibos(self, conv, recibos, nomes)
        # as acoes da midia, que tambem viram botoes depois da lista (ou nao,
        # conforme as configuracoes): fecham os detalhes e agem
        extra = list(controle.botoes()) if controle else []
        for rotulo_m, funcao in self._acoes_de_midia(x):
            extra.append((rotulo_m, lambda dlg, f=funcao: (
                dlg.EndModal(wx.ID_OK), wx.CallAfter(f))))
        pessoa = dialogos.mostrar_texto(
            self, "Detalhes da mensagem",
            m.detalhes(x, conv.nome if conv else "", recibos=recibos,
                       nomes=nomes, midia=midia, grupo=em_grupo,
                       contagens=contagens),
            "Detalhes e texto completo", links=links,
            botoes_extra=extra,
            botoes=[tuple(b) for b in extras["botoes"]],
            mencoes=extras["mencoes"],
            acoes=[(a.get("rotulo", ""), a.get("tipo") == "lista")
                   for a in acoes])
        if controle is not None and controle.abrir_conversa is not None:
            wx.CallAfter(self._abrir_conversa_de, controle.abrir_conversa)
        elif pessoa is not None and "_acao" in pessoa:
            wx.CallAfter(self._tocar_acao, x, acoes[pessoa["_acao"]])
        elif pessoa is not None:
            wx.CallAfter(self._abrir_conversa_da_mencao, x, pessoa)

    @seguro
    def _tocar_acao(self, x, acao):
        """Envia a resposta de um botao/opcao de uma mensagem, direto, sem
        confirmar. O resultado e falado quando chega: "Enviado" (a resposta
        aparece na conversa) ou o aviso de falha."""
        if acao.get("tipo") == localizacao.ACAO_VER:
            self._ver_localizacao(x, acao)
            return
        prov = self.contas.provedores.get(x.conta_id)
        if prov is None:
            bipe("erro")
            self.fala.falar("Esta conta não está disponível agora.")
            return
        if acao.get("tipo") == "entrar":
            self._entrar_no_grupo(x, acao, prov)
            return
        tipo = acao.get("tipo")
        if tipo == "robo_copiar":
            self._copiar_texto(acao.get("texto", ""))
            return
        if tipo == "formulario":
            self._abrir_formulario(x, acao, prov)
            return
        if tipo == "robo_indisponivel":
            bipe("erro")
            self.fala.falar("O Aurora Social não faz isso. Use o aplicativo "
                            "oficial do Telegram.")
            return
        if tipo == "robo_web":
            self._abrir_web_do_robo(x.conta_id, x.conversa_id,
                                    acao.get("url", ""), acao.get("robo", ""),
                                    nome=acao.get("rotulo", ""))
            return
        if tipo in robos.TRATADORES:
            robos.TRATADORES[tipo](self, x, acao, prov)
            return
        rotulo = acao.get("rotulo", "")
        self._acoes_enviadas.append((x.conta_id, x.conversa_id, rotulo))
        try:
            prov.responder_acao(x, acao)
        except NotImplementedError:
            self._acoes_enviadas.pop()
            bipe("erro")
            self.fala.falar("Este serviço ainda não responde a botões.")

    @seguro
    def _abrir_formulario(self, x, acao, prov):
        """Abre o formulario de uma empresa do WhatsApp: busca os dados fora
        da janela e depois abre a janela do formulario."""
        from aurora_social.interface import formulario_whatsapp as fw
        if not fw.disponivel():
            bipe("erro")
            self.fala.falar("Os formulários precisam do WebView2 do "
                            "Windows, que não está disponível.",
                            interromper=True)
            return
        self.fala.falar("Abrindo o formulário...", interromper=True)

        def trabalho():
            try:
                dados = prov.buscar_formulario(x, acao)
            except Exception as e:
                texto = str(e) if isinstance(e, RuntimeError) else                     "Não consegui abrir o formulário."
                log.info("formulário: %s", type(e).__name__)
                wx.CallAfter(lambda: (bipe("erro"), self.fala.falar(
                    texto, interromper=True)))
                return
            wx.CallAfter(self._mostrar_formulario, x, acao, prov, dados)
        threading.Thread(target=trabalho, daemon=True,
                         name="formulario-dados").start()

    @seguro
    def _mostrar_formulario(self, x, acao, prov, dados):
        from aurora_social.interface import formulario_whatsapp as fw
        janela = fw.JanelaFormulario(
            self, acao.get("rotulo") or "Formulário", dados,
            ao_completar=lambda payload: prov.responder_formulario(
                x, acao, payload),
            abrir_link=self._abrir_na_internet, falar=self.fala.falar)
        janela.Show()
        janela.Raise()

    @staticmethod
    def _acao_de_localizacao(x):
        return next((a for a in m.extras_de(x)["acoes"]
                     if a.get("tipo") == localizacao.ACAO_VER), None)

    def _ver_localizacao(self, x, acao):
        """Acompanha enquanto a janela estiver aberta. O botao pode ter sido
        montado antes da ultima posicao: vale a mensagem mais nova."""
        chave = (x.conta_id, x.conversa_id)
        nova = next((y for y in self.cache.get(chave, []) if y.id == x.id), x)
        dlg = DialogoLocalizacao(
            self, m.meu_nome() if x.minha else (x.autor or "alguém"),
            self._acao_de_localizacao(nova) or acao, self.fala.falar)
        self._acompanhando = (chave, x.id, dlg)
        try:
            dlg.ShowModal()
        finally:
            self._acompanhando = None
            dlg.Destroy()

    def _posicao_mudou(self, x):
        if self._acompanhando is None:
            return
        chave, mid, dlg = self._acompanhando
        acao = self._acao_de_localizacao(x)
        if (x.conta_id, x.conversa_id) == chave and x.id == mid and acao:
            dlg.atualizar(acao)

    # =========================================== inteligencia artificial
    ROTULOS_IA = {"audio": "Transcrever o áudio",
                  "imagem": "Descrever a imagem",
                  "figurinha": "Descrever a figurinha",
                  "video": "Descrever o vídeo",
                  "pdf": "Converter o PDF em texto acessível"}

    @staticmethod
    def _genero_ia(x):
        """O que a IA faz com a mensagem: audio, imagem, figurinha, video ou
        pdf; vazio se nada."""
        if x.id.startswith("local-") or m.extras_de(x)["apagada"]:
            return ""
        if x.tipo in (m.VOZ, m.AUDIO):
            return "audio"
        if x.tipo == m.FOTO:
            return "imagem"
        if x.tipo == m.FIGURINHA:
            return "figurinha"
        if x.tipo == m.VIDEO:
            return "video"
        if x.tipo == m.DOCUMENTO and (x.nome_arquivo or "").lower().endswith(
                ".pdf"):
            return "pdf"
        return ""

    ROTULOS_ABRIR = {m.VOZ: "Reproduzir a mensagem de voz",
                     m.AUDIO: "Reproduzir o áudio", m.VIDEO: "Reproduzir o vídeo",
                     m.FOTO: "Abrir a foto", m.FIGURINHA: "Abrir a figurinha",
                     m.DOCUMENTO: "Abrir o documento"}

    def _opcoes_midia(self, x):
        """Abrir ou reproduzir, baixar e salvar copia no menu de contexto,
        qualquer que seja o que o Enter faz na midia (Configuracoes, Midias)."""
        if x.tipo not in armazem.BAIXAVEIS or x.id.startswith("local-") or \
                m.extras_de(x)["apagada"] or self.midias is None:
            return []
        opcoes = [(self.ROTULOS_ABRIR.get(x.tipo, "Abrir a mídia"),
                   lambda: self._abrir_midia(True, x))]
        if self.midias.caminho(x):
            opcoes.append(("Salvar a mídia em um arquivo...", self._salvar_midia))
        else:
            opcoes.append(("Baixar a mídia sem abrir",
                           lambda: self._abrir_midia(False, x)))
        if x.tipo == m.FIGURINHA and x.segundos:
            opcoes.append(("Tocar o áudio da figurinha",
                           lambda: self._tocar_audio_da_figurinha(x)))
        return opcoes

    def _tocar_audio_da_figurinha(self, x=None):
        """Figurinha com som (novidade da Meta): baixa so o audio embutido,
        separado da imagem, e toca como qualquer audio curto."""
        if x is None:
            x = self._mensagem_selecionada()
        if x is None or x.tipo != m.FIGURINHA or not x.segundos or \
                x.id.startswith("local-"):
            return
        if m.extras_de(x)["apagada"]:
            bipe("erro")
            self.fala.falar("Esta mensagem foi apagada pelo autor.",
                            interromper=True)
            return
        if self.banco.foi_limpa(x.conta_id, x.conversa_id, x.id):
            bipe("erro")
            self.fala.falar(TEXTO_LIMPA, interromper=True)
            return
        provedor = self.contas.provedor(x.conta_id) if self.contas else None
        if provedor is None or not hasattr(provedor,
                                           "baixar_audio_da_figurinha"):
            bipe("erro")
            self.fala.falar("Não consegui tocar o áudio da figurinha.",
                            interromper=True)
            return
        self.fala.falar("Baixando o áudio da figurinha...", interromper=True)

        def trabalho():
            try:
                caminho = provedor.baixar_audio_da_figurinha(x, lambda: False)
            except Exception as e:
                texto = str(e) if isinstance(e, ErroMidia) else \
                    "Não consegui baixar o áudio da figurinha."
                log.info("áudio da figurinha: %s", type(e).__name__)
                wx.CallAfter(lambda: (bipe("erro"), self.fala.falar(
                    texto, interromper=True)))
                return
            wx.CallAfter(self._tocar_sem_janela, x, caminho)
        threading.Thread(target=trabalho, daemon=True,
                         name="figurinha-audio").start()

    def _transcrever_descrever(self, x=None):
        """Transcrever/Descrever: com mais de uma mensagem marcada, todas vao
        numa fila; com uma so, age na mensagem em foco."""
        if x is None:
            if self._transcrever_marcadas():
                return
            x = self._mensagem_selecionada()
        if x is None:
            self.fala.falar("Nenhuma mensagem selecionada.", interromper=True)
            return
        if not self._genero_ia(x):
            bipe("erro")
            self.fala.falar("Esta mensagem não tem áudio, imagem, vídeo, "
                            "figurinha nem PDF para transcrever ou descrever.",
                            interromper=True)
            return
        if m.extras_de(x)["ia"].get("texto"):
            self._ia_ver(x)
        else:
            self._ia_processar(x)

    def _transcrever_marcadas(self, exigir_foco=True):
        """Poem as mensagens marcadas numa fila, uma por vez. Devolve True se
        a acao foi tomada, mesmo quando nenhuma entrou na fila. O menu de
        selecao chama sem exigir foco: ele mesmo pode ter tirado o foco."""
        if not self.modo_msg or (exigir_foco and
                                 self.FindFocus() is not self.lista_msgs):
            return False
        marcadas = self._marcadas_msg()
        if len(marcadas) < 2:
            return False
        if self._fila_ia is not None:
            self.fala.falar("Ainda estou processando a fila anterior.",
                            interromper=True)
            return True
        if self._lote_resumo is not None:
            self.fala.falar("Aguarde as mídias do resumo.", interromper=True)
            return True
        ja, processar, fora, sem = [], [], [], []
        for y in marcadas:
            genero = self._genero_ia(y)
            if not genero:
                fora.append(y)
            elif m.extras_de(y)["ia"].get("texto"):
                ja.append(y)
            elif not self._ia_tem_provedor(genero):
                sem.append(y)
            else:
                processar.append(y)
        partes = ["%s na fila" % self._plural(
            len(processar), "mensagem", "mensagens")]
        if ja:
            partes.append("%s já %s texto" % (
                self._plural(len(ja), "mensagem", "mensagens"),
                "tinha" if len(ja) == 1 else "tinham"))
        if fora:
            partes.append("%s sem mídia" % self._plural(
                len(fora), "mensagem", "mensagens"))
        if sem:
            partes.append("%s sem provedor" % self._plural(
                len(sem), "mensagem", "mensagens"))
        self.fala.falar("; ".join(partes) + ".", interromper=True)
        # a conclusao de cada midia redesenha a lista: limpa as marcas antes
        self._sair_selecao(self.lista_msgs, falar=False)
        if not processar or not self._consentir_midias(processar):
            return True
        total = len(processar)

        def andou(feitas, total):
            self.SetStatusText("Processando mídias: %d de %d." %
                               (feitas, total))

        def fim(falhas):
            self._fila_ia = None
            self.SetStatusText("")
            feitas = total - falhas
            texto = "%d de %d processadas" % (feitas, total)
            if falhas:
                texto += "; " + ("1 falhou" if falhas == 1 else
                                 "%d falharam" % falhas)
            texto += "."
            self.fala.falar(texto, interromper=False)
            # uma unica janela no fim, em vez de uma por mensagem que falhou
            wx.MessageBox(texto, NOME, wx.OK | wx.ICON_INFORMATION, self)

        self._fila_ia = FilaDeIA(processar, andou, fim)
        self._iniciar_fila_ia()
        return True

    def _iniciar_fila_ia(self):
        """Inicia a proxima da fila. Se a atual foi recusada na hora (midia
        limpa, por exemplo), conta como falha e segue."""
        while self._fila_ia is not None:
            x = self._fila_ia.proxima()
            if x is None:
                return
            self._ia_processar(x)
            if x.chave in self._ia_ocupadas or x.chave in self._ia_pendentes:
                return
            self._fila_acabou(x.chave, True)

    def _fila_acabou(self, chave, falha=False):
        """Uma etapa da fila manual terminou: libera a proxima."""
        fila = self._fila_ia
        if fila is None or fila.atual is None or chave != fila.atual.chave:
            return
        fila.acabou(falha)
        if self._fila_ia is fila and fila.feitas < fila.total:
            self._iniciar_fila_ia()

    def _opcoes_ia(self, x):
        genero = self._genero_ia(x)
        if not genero:
            return []
        rotulo = self.ROTULOS_IA[genero]
        if m.extras_de(x)["ia"].get("texto"):
            itens = [("Ver a " + m.rotulo_da_ia(x), lambda: self._ia_ver(x)),
                     (rotulo + " de novo", lambda: self._ia_processar(x))]
        else:
            itens = [(rotulo, lambda: self._ia_processar(x))]
        if genero in ("imagem", "figurinha") and be_my_eyes.instalado():
            itens.append(("Descrever com o Be My Eyes",
                          lambda: self._bme_descrever(x)))
        return itens

    def _bme_descrever(self, x):
        """Abre a imagem no Be My Eyes, que a descreve e fala na janela dele.
        Baixa a midia antes, se preciso."""
        if x.tipo not in armazem.BAIXAVEIS or self.midias is None:
            return
        caminho = self.midias.caminho(x)
        if not caminho:
            if self.banco.foi_limpa(x.conta_id, x.conversa_id, x.id):
                bipe("erro")
                self.fala.falar(TEXTO_LIMPA, interromper=True)
                return
            self._bme_pendentes[x.chave] = x
            self.midias.baixar(x)
            self.fala.falar("Baixando a mídia primeiro.", interromper=True)
            return
        leitura = None
        try:
            if self.cfg.get("be_my_eyes_capturar"):
                leitura = be_my_eyes.iniciar_leitura(
                    fechar=bool(self.cfg.get("be_my_eyes_fechar")))
            pasta = os.path.join(config.pasta_temporaria(), "be-my-eyes")
            copia = be_my_eyes.preparar(caminho, pasta)
            if not be_my_eyes.abrir(copia):
                raise OSError("o Windows recusou abrir")
            be_my_eyes.apagar_depois(copia)
        except Exception:
            log.exception("Be My Eyes")
            if leitura is not None:
                leitura.kill()
            bipe("erro")
            self.fala.falar("Não consegui abrir a imagem no Be My Eyes.",
                            interromper=True)
            return
        if leitura is None:
            self.fala.falar("Imagem enviada ao Be My Eyes. A descrição "
                            "aparece na janela dele.", interromper=True)
            return
        self.fala.falar("Imagem enviada ao Be My Eyes. Vou trazer a "
                        "descrição para a mensagem.", interromper=True)
        genero = self._genero_ia(x) or "imagem"

        def esperar():
            texto = be_my_eyes.ler_resposta(leitura)
            wx.CallAfter(self._bme_resposta, x, genero, texto)
        threading.Thread(target=esperar, daemon=True,
                         name="bme-leitura").start()

    def _bme_resposta(self, x, genero, texto):
        if not texto:
            bipe("erro")
            self.fala.falar("Não consegui trazer a descrição do Be My Eyes. "
                            "Ela continua na janela dele.", interromper=True)
            return
        resultado = SimpleNamespace(texto=texto, provedor="Be My Eyes",
                                    modelo="", falhas=())
        self._ia_resultado(x, genero, resultado, "")

    def _ia_processar(self, x, auto=False):
        """Transcreve, descreve ou converte a midia da mensagem com os
        provedores da tarefa, na ordem que a pessoa escolheu (o proximo
        entra se um falhar); baixa a midia antes, se preciso. `auto`: veio
        de uma mensagem recebida; nada de janelas nem de pergunta, so o que
        ja foi autorizado."""
        genero = self._genero_ia(x)
        if not genero:
            return
        fila_atual = self._fila_ia
        em_fila = fila_atual is not None and fila_atual.contem(x.chave)
        tarefa = cat_ia.TAREFA_DO_GENERO[genero]
        ordens = self.cfg.get("ia_ordem") or {}
        ordem = [p for p in ordens.get(tarefa, [])
                 if cat_ia.aceita(p, genero)]
        externos = self._externos_do_genero(genero)
        if not ordem and not externos:
            if auto:
                return
            bipe("erro")
            self.fala.falar(
                "Marque e ordene os provedores para %s em Configurações, "
                "Inteligência artificial." %
                cat_ia.NOMES_DE_TAREFA[tarefa].lower(), interromper=True)
            self._configuracoes("Inteligência artificial")
            return
        com_chave = [p for p in ordem if self._ia_tem(p)]
        if not com_chave and not externos:
            if auto:
                return
            bipe("erro")
            self.fala.falar(
                "Nenhum dos provedores marcados tem chave. Digite a chave em "
                "Configurações, Inteligência artificial.", interromper=True)
            self._configuracoes("Inteligência artificial")
            return
        # a fala de um video e transcrita a parte, pelos provedores de voz,
        # quando o video vai por quadros
        com_chave_audio = []
        if genero == "video":
            com_chave_audio = [
                p for p in ordens.get(cat_ia.AUDIO, [])
                if cat_ia.aceita(p, "audio") and self._ia_tem(p)]
        if x.chave in self._ia_ocupadas:
            if not auto:
                self.fala.falar("Esta mensagem já está sendo processada.")
            return
        consentidos = self.cfg.get("ia_consentimento") or []
        novos = [p for p in dict.fromkeys(com_chave + com_chave_audio)
                 if p not in consentidos]
        if novos:
            if auto:
                self.SetStatusText("A IA automática espera você autorizar "
                                   "os provedores: use o menu da mensagem "
                                   "uma vez.")
                return
            nomes = ", ".join(cat_ia.PROVEDORES[p].nome for p in novos)
            r = wx.MessageBox(
                "Para isso o Aurora Social envia o arquivo (a voz, a imagem, o "
                "vídeo ou o PDF) para %s, serviço%s de terceiros, com a sua "
                "chave, na ordem escolhida. O que eles fazem com os dados "
                "depende da política de cada um (o botão de privacidade, em "
                "Configurações, abre a página). Continuar e lembrar esta "
                "escolha para %s?" % (nomes, "" if len(novos) == 1 else "s",
                                      nomes),
                "Enviar para a inteligência artificial",
                wx.YES_NO | wx.NO_DEFAULT | wx.ICON_QUESTION, self)
            if r != wx.YES:
                return
            self.cfg.set("ia_consentimento", list(consentidos) + novos)
        if x.tipo not in armazem.BAIXAVEIS or self.midias is None:
            return
        caminho = self.midias.caminho(x)
        if not caminho:
            if self.banco.foi_limpa(x.conta_id, x.conversa_id, x.id):
                if not auto:
                    bipe("erro")
                    self.fala.falar(TEXTO_LIMPA, interromper=True)
                return
            self._ia_pendentes[x.chave] = (x, auto)
            if auto:
                self.midias.baixar(x, automatica=True)
            else:
                self.midias.baixar(x)
            if not auto:
                self.fala.falar("Baixando a mídia primeiro.",
                                interromper=not em_fila)
            return
        modelos = dict(self.cfg.get("ia_modelos") or {})
        perfil = self.cfg.get("ia_perfil") or "medio"
        chaves = {p: self._ia_chave(p)
                  for p in com_chave + com_chave_audio}
        total = self._ordem_com_externos(genero, externos)
        self._ia_ocupadas.add(x.chave)
        if not auto:
            primeiro = total[0]
            self.fala.falar("Enviando para %s. Aviso quando terminar." %
                            (("o " + externos[primeiro].nome[0].lower() +
                              externos[primeiro].nome[1:]
                              if externos[primeiro].nome.startswith("Bot")
                              else "a " + externos[primeiro].nome)
                             if primeiro in externos else
                             cat_ia.PROVEDORES[primeiro].nome),
                            interromper=not em_fila)

        def trabalho():
            # as automaticas esperam a vez: um grupo cheio de audios nao
            # dispara dezenas de pedidos de uma vez
            if auto:
                self._ia_vagas.acquire()
            try:
                if x.chave in self._ia_canceladas:
                    r, erro = None, "Cancelada."
                else:
                    r, erro = servico_ia.executar_em_ordem(
                        genero, caminho, total, chaves.get, modelos,
                        perfil, ordem_audio=com_chave_audio,
                        externos=externos), None
            except ErroIA as e:
                r, erro = None, e.texto
            except Exception:
                log.exception("inteligência artificial")
                r, erro = None, "Algo deu errado ao falar com o provedor."
            finally:
                if auto:
                    self._ia_vagas.release()
            wx.CallAfter(self._ia_pronto, x, genero, r, erro, auto)
        threading.Thread(target=trabalho, daemon=True,
                         name="inteligencia-artificial").start()

    def _ia_descrever_arquivo(self, caminho, titulo):
        """Descreve uma imagem que nao e de mensagem (a foto de perfil) com os
        provedores de imagem, na ordem escolhida, depois de a pessoa
        autorizar o envio; o resultado vai na fala e numa janela."""
        genero = "imagem"
        tarefa = cat_ia.TAREFA_DO_GENERO[genero]
        ordem = [p for p in (self.cfg.get("ia_ordem") or {}).get(tarefa, [])
                 if cat_ia.aceita(p, genero)]
        com_chave = [p for p in ordem if self._ia_tem(p)]
        externos = self._externos_do_genero(genero)
        if not com_chave and not externos:
            bipe("erro")
            self.fala.falar(
                "Marque os provedores de imagem e digite a chave em "
                "Configurações, Inteligência artificial."
                if not ordem else
                "Nenhum dos provedores marcados tem chave. Digite a chave em "
                "Configurações, Inteligência artificial.", interromper=True)
            self._configuracoes("Inteligência artificial")
            return
        consentidos = self.cfg.get("ia_consentimento") or []
        novos = [p for p in com_chave if p not in consentidos]
        if novos:
            nomes = ", ".join(cat_ia.PROVEDORES[p].nome for p in novos)
            r = wx.MessageBox(
                "Para isso o Aurora Social envia a imagem para %s, serviço%s de "
                "terceiros, com a sua chave. O que eles fazem com os dados "
                "depende da política de cada um. Continuar e lembrar esta "
                "escolha para %s?" % (nomes, "" if len(novos) == 1 else "s",
                                      nomes),
                "Enviar para a inteligência artificial",
                wx.YES_NO | wx.NO_DEFAULT | wx.ICON_QUESTION, self)
            if r != wx.YES:
                return
            self.cfg.set("ia_consentimento", list(consentidos) + novos)
        modelos = dict(self.cfg.get("ia_modelos") or {})
        perfil = self.cfg.get("ia_perfil") or "medio"
        chaves = {p: self._ia_chave(p) for p in com_chave}
        total = self._ordem_com_externos(genero, externos)
        primeiro = total[0]
        self.fala.falar("Enviando para %s. Aviso quando terminar." %
                        (externos[primeiro].nome if primeiro in externos else
                         cat_ia.PROVEDORES[primeiro].nome),
                        interromper=True)

        def trabalho():
            try:
                r, erro = servico_ia.executar_em_ordem(
                    genero, caminho, total, chaves.get, modelos,
                    perfil, externos=externos), None
            except ErroIA as e:
                r, erro = None, e.texto
            except Exception:
                log.exception("inteligência artificial")
                r, erro = None, "Algo deu errado ao falar com o provedor."
            wx.CallAfter(self._ia_arquivo_pronto, titulo, r, erro)
        threading.Thread(target=trabalho, daemon=True,
                         name="inteligencia-artificial").start()

    @seguro
    def _ia_arquivo_pronto(self, titulo, resultado, erro):
        if erro:
            bipe("erro")
            self.fala.falar(erro, interromper=True)
            wx.MessageBox(erro, NOME, wx.OK | wx.ICON_WARNING, self)
            return
        bipe("tarefa_pronta")
        texto = "%s: %s" % (titulo, resultado.texto)
        self.fala.falar(texto, interromper=True)
        dialogos.mostrar_texto(self, titulo, resultado.texto, "Descrição")

    def _ia_pronto(self, x, genero, resultado, erro, auto=False):
        """Guarda o resultado e, havendo fila manual, libera a proxima."""
        try:
            self._ia_resultado(x, genero, resultado, erro, auto)
        finally:
            self._fila_acabou(x.chave, bool(erro))

    def _ia_resultado(self, x, genero, resultado, erro, auto=False):
        fila_atual = self._fila_ia
        em_fila = fila_atual is not None and fila_atual.contem(x.chave)
        self._ia_ocupadas.discard(x.chave)
        self._ia_canceladas.discard(x.chave)
        do_lote = x.chave in self._ia_do_lote
        self._ia_do_lote.discard(x.chave)
        if erro and do_lote:
            log.info("mídia do resumo não processada: %s", erro)
            self._midia_do_resumo_acabou(x.chave, True)
            return
        if erro:
            if auto:
                # sem janela nem fala: chegou sem a pessoa pedir
                log.info("IA automática falhou: %s", erro)
                self.SetStatusText(("Não consegui %s: %s" % (
                    "transcrever" if genero == "audio" else "descrever",
                    erro))[:150])
                return
            bipe("erro")
            self.fala.falar(erro, interromper=not em_fila)
            if not em_fila:
                wx.MessageBox(erro, NOME, wx.OK | wx.ICON_WARNING, self)
            return
        m.atualizar_extras(x, ia={
            "genero": genero, "texto": resultado.texto,
            "provedor": resultado.provedor, "modelo": resultado.modelo,
            "falhas": list(getattr(resultado, "falhas", ()) or ()),
            "quando": time.time()})
        self.banco.salvar_mensagens([x])
        for i, y in enumerate(self.cache.get((x.conta_id, x.conversa_id),
                                             [])):
            if y.id == x.id:
                self.cache[(x.conta_id, x.conversa_id)][i] = x
        if self.atual == (x.conta_id, x.conversa_id):
            self._preencher_mensagens()
        if do_lote:
            self._midia_do_resumo_acabou(x.chave)
            return
        # o texto inteiro, sem cortar: a linha da mensagem mostra so o comeco
        texto = resultado.texto
        if auto:
            conv = self.indice.get((x.conta_id, x.conversa_id))
            aberta = self.atual == (x.conta_id, x.conversa_id)
            onde = "" if aberta or conv is None else " em " + conv.nome
            aviso = "%s%s: %s" % (m.rotulo_da_ia(x).capitalize(), onde, texto)
            self.SetStatusText(aviso[:150])
            if not (conv is not None and self._conversa_muda(conv, aberta)):
                self.fala.falar(aviso)      # sem cortar o que esta falando
            return
        bipe("tarefa_pronta")
        if resultado.provedor == "Be My Eyes":
            # o Be My Eyes ja falou o texto pelo leitor de tela: so avisa que
            # a descricao esta na linha, para nao repetir
            self.fala.falar("Descrição na mensagem.", interromper=False)
            return
        if genero == "pdf" and not em_fila:
            self._ia_ver(x)
            return
        # na fila o PDF fala o texto: uma janela por item prenderia a sequencia
        self.fala.falar("%s: %s" % (m.rotulo_da_ia(x).capitalize(), texto),
                        interromper=not em_fila)

    # ---- redigir, resumir e corrigir textos
    def _ia_texto(self, operacao, texto, pronto, contexto="",
                  tom="natural", destino=prompts_ia.IDIOMA,
                  tarefa=cat_ia.TEXTO):
        """Manda o texto (e, ao redigir, o final da conversa como contexto)
        aos provedores da tarefa "texto", na ordem escolhida. `pronto(r)`
        roda na janela com o Resultado."""
        if not (texto or "").strip():
            bipe("erro")
            self.fala.falar("Não há texto para isso.", interromper=True)
            return
        if self._ia_texto_ocupada:
            self.fala.falar("Ainda estou esperando a resposta anterior.",
                            interromper=True)
            return
        ordem = [p for p in (self.cfg.get("ia_ordem") or {}).get(
            tarefa, []) if cat_ia.aceita(p, "texto")]
        if not ordem:
            bipe("erro")
            self.fala.falar(
                "Marque e ordene os provedores para %s em Configurações, "
                "Inteligência artificial." %
                cat_ia.NOMES_DE_TAREFA[tarefa].lower(),
                interromper=True)
            self._configuracoes("Inteligência artificial")
            return
        com_chave = [p for p in ordem if self._ia_tem(p)]
        if not com_chave:
            bipe("erro")
            self.fala.falar(
                "Nenhum dos provedores marcados tem chave. Digite a chave em "
                "Configurações, Inteligência artificial.", interromper=True)
            self._configuracoes("Inteligência artificial")
            return
        consentidos = self.cfg.get("ia_consentimento_texto") or []
        novos = [p for p in com_chave if p not in consentidos]
        if novos:
            nomes = ", ".join(cat_ia.PROVEDORES[p].nome for p in novos)
            r = wx.MessageBox(
                "Para isso o Aurora Social envia o texto (o que você digitou, a "
                "mensagem ou o final da conversa aberta) para %s, serviço%s "
                "de terceiros, com a sua chave, na ordem escolhida. O que "
                "eles fazem com os dados depende da política de cada um (o "
                "botão de privacidade, em Configurações, abre a página). "
                "Continuar e lembrar esta escolha para %s?" % (
                    nomes, "" if len(novos) == 1 else "s", nomes),
                "Enviar texto para a inteligência artificial",
                wx.YES_NO | wx.NO_DEFAULT | wx.ICON_QUESTION, self)
            if r != wx.YES:
                return
            self.cfg.set("ia_consentimento_texto", list(consentidos) + novos)
        modelos = dict(self.cfg.get("ia_modelos") or {})
        chaves = {p: self._ia_chave(p) for p in com_chave}
        self._ia_texto_ocupada = True
        self.fala.falar("Enviando para %s. Aviso quando terminar." %
                        cat_ia.PROVEDORES[com_chave[0]].nome,
                        interromper=True)

        def trabalho():
            try:
                r, erro = servico_ia.executar_texto_em_ordem(
                    operacao, texto, com_chave, chaves.get, modelos,
                    contexto, tom=tom, destino=destino), None
            except ErroIA as e:
                r, erro = None, e.texto
            except Exception:
                log.exception("inteligência artificial (texto)")
                r, erro = None, "Algo deu errado ao falar com o provedor."
            wx.CallAfter(self._ia_texto_pronto, r, erro, pronto)
        threading.Thread(target=trabalho, daemon=True,
                         name="inteligencia-artificial-texto").start()

    def _ia_texto_pronto(self, resultado, erro, pronto):
        self._ia_texto_ocupada = False
        if erro:
            bipe("erro")
            self.fala.falar(erro, interromper=True)
            wx.MessageBox(erro, NOME, wx.OK | wx.ICON_WARNING, self)
            return
        bipe("tarefa_pronta")
        pronto(resultado)

    def _ia_colocar_na_caixa(self, original, novo, aviso):
        """Troca o que estava digitado pelo texto novo (Control Z volta),
        a menos que a pessoa tenha mexido na caixa enquanto esperava."""
        if self.caixa.GetValue() != original:
            dialogos.mostrar_texto(
                self, "Texto da inteligência artificial",
                "Você mudou a caixa de mensagem enquanto eu esperava, então "
                "não troquei o que está lá. O texto pronto é:\n\n" + novo,
                "Texto pronto")
            return
        self.caixa.SelectAll()
        self.caixa.WriteText(novo)
        self.caixa.SetFocus()
        self.fala.falar("%s: %s. Control Z desfaz." % (aviso, novo),
                        interromper=True)

    @seguro
    def _ia_corrigir(self):
        original = self.caixa.GetValue()

        def pronto(r):
            if r.texto.strip() == original.strip():
                self.fala.falar("Não achei nada para corrigir.",
                                interromper=True)
                return
            self._ia_colocar_na_caixa(original, r.texto, "Texto corrigido")
        self._ia_texto(prompts_ia.CORRIGIR, original, pronto)

    def _escolher_da_lista(self, titulo, mensagem, escolhas, atual):
        """Lista curta de (valor, rotulo); devolve o valor ou None."""
        dlg = wx.SingleChoiceDialog(self, mensagem, titulo,
                                    [r for _, r in escolhas])
        try:
            dlg.SetSelection(next((n for n, (v, _) in enumerate(escolhas)
                                   if v == atual), 0))
            if dlg.ShowModal() != wx.ID_OK:
                return None
            return escolhas[dlg.GetSelection()][0]
        finally:
            dlg.Destroy()

    @seguro
    def _ia_redigir(self, escolher_tom=False):
        original = self.caixa.GetValue()
        tom = self.cfg.get("ia_tom") or "natural"
        if escolher_tom:
            if not original.strip():
                bipe("erro")
                self.fala.falar("Não há texto para isso.", interromper=True)
                return
            tom = self._escolher_da_lista(
                "Tom da mensagem", "Em que tom a IA deve escrever?",
                cat_ia.TONS, tom)
            if tom is None:
                return
        contexto = ""
        if self.atual is not None:
            conv = self.indice.get(self.atual)
            contexto = self._linhas_da_conversa(
                self._mensagens_atuais()[-MENSAGENS_DE_CONTEXTO:], conv)

        def pronto(r):
            self._ia_colocar_na_caixa(
                original, r.texto, "Rascunho na caixa, ainda não enviado")
        self._ia_texto(prompts_ia.REDIGIR, original, pronto, contexto,
                       tom=tom)

    def _idioma_de_traducao(self):
        """Pergunta o idioma de destino (lembra o ultimo) ou None."""
        escolhido = self._escolher_da_lista(
            "Traduzir para", "Traduzir para qual idioma?", cat_ia.IDIOMAS,
            self.cfg.get("ia_idioma_traducao"))
        if escolhido is not None:
            self.cfg.set("ia_idioma_traducao", escolhido)
        return escolhido

    def _bot_para_traduzir(self):
        """(provedor, @nome) do bot tradutor se ele esta marcado na lista
        de provedores de traducao, ha um @nome e uma conta do Telegram
        conectada; senao None."""
        from aurora_social.nucleo.ia import externos
        bot = (self.cfg.get("ia_bot_traducao_nome") or "").strip()
        marcado = externos.TRADUCAO in (self.cfg.get("ia_ordem") or {}).get(
            cat_ia.TRADUCAO, [])
        if not marcado or not bot:
            return None
        prov = self._conta_para_bot()
        if prov is None or not hasattr(prov, "perguntar_bot_texto"):
            return None
        return prov, bot

    def _traduzir_por_bot(self, texto, destino, pronto, senao):
        """Tenta traduzir pelo bot do Telegram. `destino` e o idioma (nome em
        ingles): o bot pede para escolher e o programa aperta o botao dele.
        True se o pedido saiu (o resultado chega a `pronto`; se o bot nao
        traduzir, `senao()` segue pelos provedores); False se nao ha bot a
        usar."""
        alvo = self._bot_para_traduzir()
        if alvo is None:
            return False
        prov, bot = alvo
        if self._ia_texto_ocupada:
            self.fala.falar("Ainda estou esperando a resposta anterior.",
                            interromper=True)
            return True
        self._ia_texto_ocupada = True
        nome = "@" + bot.lstrip("@")
        self.fala.falar("Enviando para o bot %s. Aviso quando terminar." %
                        nome, interromper=True)

        def trabalho():
            try:
                resposta, erro = prov.perguntar_bot_texto(
                    bot, texto, destino), ""
            except RuntimeError as e:
                resposta, erro = None, str(e)
            except Exception as e:
                log.exception("tradução pelo bot")
                resposta, erro = None, type(e).__name__
            wx.CallAfter(self._traduziu_por_bot, resposta, erro, pronto,
                         senao, nome)
        threading.Thread(target=trabalho, daemon=True,
                         name="traduzir-por-bot").start()
        return True

    @seguro
    def _traduziu_por_bot(self, resposta, erro, pronto, senao, nome):
        self._ia_texto_ocupada = False
        resposta = sem_cabecalho_de_idiomas(resposta.strip())             if resposta else resposta
        if resposta and resposta.strip():
            bipe("tarefa_pronta")
            pronto(SimpleNamespace(texto=resposta.strip(),
                                   provedor="Bot do Telegram"))
            return
        log.info("o bot tradutor não respondeu: %s", erro)
        self.fala.falar("O bot %s não traduziu (%s). Vou usar os provedores."
                        % (nome, erro or "sem resposta"), interromper=True)
        senao()

    @seguro
    def _ia_traduzir_caixa(self):
        original = self.caixa.GetValue()
        if not original.strip():
            bipe("erro")
            self.fala.falar("Não há texto para isso.", interromper=True)
            return

        destino = self._idioma_de_traducao()
        if destino is None:
            return

        def pronto(r):
            self._ia_colocar_na_caixa(original, r.texto, "Texto traduzido")

        def pelos_provedores():
            self._ia_texto(prompts_ia.TRADUZIR, original, pronto,
                           destino=destino, tarefa=cat_ia.TRADUCAO)
        if not self._traduzir_por_bot(original, destino, pronto,
                                      pelos_provedores):
            pelos_provedores()

    @seguro
    def _ia_traduzir_mensagem(self):
        x = self._mensagem_selecionada()
        texto = self._texto_para_ia(x)
        if not texto:
            bipe("erro")
            self.fala.falar("Selecione uma mensagem com texto para traduzir.",
                            interromper=True)
            return
        destino = self._idioma_de_traducao()
        if destino is None:
            return

        def pronto(r):
            dialogos.mostrar_texto(self, "Tradução da mensagem", r.texto,
                                   "Tradução")

        def pelos_provedores():
            self._ia_texto(prompts_ia.TRADUZIR, texto, pronto,
                           destino=destino, tarefa=cat_ia.TRADUCAO)
        if not self._traduzir_por_bot(texto, destino, pronto,
                                      pelos_provedores):
            pelos_provedores()

    def _texto_para_ia(self, x):
        """O texto de uma mensagem para a IA: o dela ou, numa mídia, o que a
        IA já escreveu sobre ela. Vazio se não há."""
        if x is None:
            return ""
        texto = x.texto if x.tipo == m.TEXTO else (
            m.extras_de(x)["ia"].get("texto") or x.texto)
        return (texto or "").strip()

    @seguro
    def _ia_resumir_nao_lidas(self):
        """Resume só as mensagens não lidas (as que chegaram depois do
        marcador), pedido pela pessoa."""
        if self.atual is None:
            self.fala.falar(TEXTO_SEM_CONVERSA, interromper=True)
            return
        conv = self.indice.get(self.atual)
        n = max(self.marcador_n or 0, getattr(conv, "nao_lidas", 0) or 0)
        if n <= 0:
            self.fala.falar("Não há mensagens não lidas nesta conversa.",
                            interromper=True)
            return
        self._resumir_mensagens(
            self._mensagens_atuais()[-min(n, MAXIMO_RESUMO):], conv,
            "Resumo das não lidas")

    def _linhas_da_conversa(self, msgs, conv):
        """As mensagens em texto para a IA; numa midia ja processada, vai
        tambem a transcricao ou a descricao inteira."""
        linhas = []
        for x in msgs:
            if x.id.startswith("local-"):
                continue
            linha = exportar.linha(x, autor=m.quem_enviou(
                x, conv, self._nome_do_remetente))
            ia = m.extras_de(x)["ia"].get("texto")
            if ia:
                linha += "\n    %s: %s" % (
                    m.rotulo_da_ia(x), ia.replace("\n", "\n    "))
            linhas.append(linha)
        return "\n".join(linhas)

    def _ia_tem_provedor(self, genero):
        """Ha provedor marcado e com chave para este genero?"""
        return bool(self._provedores_do_genero(genero)
                    or self._externos_do_genero(genero))

    def _provedores_do_genero(self, genero):
        ordem = (self.cfg.get("ia_ordem") or {}).get(
            cat_ia.TAREFA_DO_GENERO[genero], [])
        return [p for p in ordem if cat_ia.aceita(p, genero)
                and self._ia_tem(p)]

    def _resumir_mensagens(self, msgs, conv, titulo):
        """Resume as mensagens; se houver audio ou imagem sem texto da IA,
        pergunta antes se processa."""
        if self._lote_resumo is not None:
            self.fala.falar("Ainda estou processando as mídias do resumo "
                            "anterior.", interromper=True)
            return
        plano = resumo_midias.planejar(
            [x for x in msgs if not x.id.startswith("local-")],
            self._genero_ia, lambda x: bool(m.extras_de(x)["ia"].get("texto")),
            self._ia_tem_provedor)
        if plano.processar:
            escolha = self._perguntar_midias_do_resumo(plano)
            if escolha is None:
                return
            if escolha:
                self._processar_midias_do_resumo(msgs, conv, titulo, plano)
                return
            self._pedir_resumo(msgs, conv, titulo,
                               len(plano.processar) + len(plano.fora))
            return
        self._pedir_resumo(msgs, conv, titulo)

    def _perguntar_midias_do_resumo(self, plano):
        """True processa, False resume so o texto, None cancela."""
        texto = resumo_midias.pergunta(plano, self._genero_ia)
        self.fala.falar(texto, interromper=True)
        dlg = wx.MessageDialog(self, texto, "Resumir com as mídias",
                               wx.YES_NO | wx.CANCEL | wx.ICON_QUESTION)
        dlg.SetYesNoCancelLabels("Processar e resumir", "Resumir só o texto",
                                 "Cancelar")
        try:
            r = dlg.ShowModal()
        finally:
            dlg.Destroy()
        return {wx.ID_YES: True, wx.ID_NO: False}.get(r)

    def _consentir_midias(self, msgs):
        """A permissao de enviar midia aos provedores, de uma vez: uma por uma,
        a IA automatica nao pergunta."""
        generos = {self._genero_ia(x) for x in msgs}
        if "video" in generos:
            generos.add("audio")   # a fala do video vai pelos provedores de voz
        usados = [p for g in generos for p in self._provedores_do_genero(g)]
        consentidos = self.cfg.get("ia_consentimento") or []
        novos = [p for p in dict.fromkeys(usados) if p not in consentidos]
        if not novos:
            return True
        nomes = ", ".join(cat_ia.PROVEDORES[p].nome for p in novos)
        r = wx.MessageBox(
            "Para isso o Aurora Social envia as mídias para %s, "
            "serviço%s de terceiros, com a sua chave. O que eles fazem com os "
            "dados depende da política de cada um. Continuar e lembrar esta "
            "escolha para %s?" % (nomes, "" if len(novos) == 1 else "s", nomes),
            "Enviar para a inteligência artificial",
            wx.YES_NO | wx.NO_DEFAULT | wx.ICON_QUESTION, self)
        if r != wx.YES:
            return False
        self.cfg.set("ia_consentimento", list(consentidos) + novos)
        return True

    def _consentir_midias_do_resumo(self, plano):
        return self._consentir_midias(plano.processar)

    def _processar_midias_do_resumo(self, msgs, conv, titulo, plano):
        if not self._consentir_midias_do_resumo(plano):
            return
        from aurora_social.interface.progresso import JanelaDeProgresso
        janela = JanelaDeProgresso(
            self, titulo, "Processando as mídias para o resumo",
            ao_cancelar=lambda: self._cancelar_midias_do_resumo(janela),
            falar=lambda t: self.fala.falar(t, interromper=True))

        def andou(feitas, total):
            janela.atualizar(feitas * 100 / max(total, 1))

        def fim(falhas):
            self._lote_resumo = None
            janela.fechar()
            self._pedir_resumo(msgs, conv, titulo, falhas + len(plano.fora))
        chaves = [x.chave for x in plano.processar]
        self._lote_resumo = resumo_midias.LoteDeResumo(chaves, andou, fim)
        self._ia_do_lote.update(chaves)
        janela.mostrar()
        for x in plano.processar:
            self._ia_processar(x, True)
            # recusada na hora (ja limpa, por exemplo): nao ha o que esperar
            if x.chave not in self._ia_ocupadas and \
                    x.chave not in self._ia_pendentes:
                self._ia_do_lote.discard(x.chave)
                self._midia_do_resumo_acabou(x.chave, True)

    def _midia_do_resumo_acabou(self, chave, falha=False):
        if self._lote_resumo is not None:
            self._lote_resumo.acabou(chave, falha)

    def _cancelar_midias_do_resumo(self, janela):
        """Para o que ainda nao saiu. O que ja voltou fica guardado na mensagem
        e nao gasta de novo."""
        lote, self._lote_resumo = self._lote_resumo, None
        if lote is not None:
            lote.cancelar()
            for chave in lote.pendentes:
                if self._ia_pendentes.pop(chave, None) is not None:
                    self._ia_do_lote.discard(chave)
                    self.midias.cancelar(chave)
                else:           # ja esta na fila da IA: _ia_pronto limpa a marca
                    self._ia_canceladas.add(chave)
        janela.fechar()
        self.fala.falar("Resumo cancelado.", interromper=True)

    def _pedir_resumo(self, msgs, conv, titulo, de_fora=0):
        """Pede o resumo; `de_fora`: midias sem texto, avisadas junto dele."""
        aviso = resumo_midias.aviso_final(0, de_fora)

        def pronto(r):
            dialogos.mostrar_texto(
                self, titulo, r.texto + ("\n\n" + aviso if aviso else ""),
                "Resumo")
        self._ia_texto(prompts_ia.RESUMIR_CONVERSA,
                       self._linhas_da_conversa(msgs, conv), pronto)

    @seguro
    def _ia_resumir_mensagem(self):
        x = self._mensagem_selecionada()
        if x is None:
            self.fala.falar("Selecione uma mensagem para resumir.",
                            interromper=True)
            return
        texto = self._texto_para_ia(x)
        if not texto:
            bipe("erro")
            self.fala.falar("Esta mensagem não tem texto para resumir. Para "
                            "áudio, imagem, vídeo ou PDF, use o item de "
                            "transcrever ou descrever.", interromper=True)
            return

        def pronto(r):
            dialogos.mostrar_texto(self, "Resumo da mensagem", r.texto,
                                   "Resumo")
        self._ia_texto(prompts_ia.RESUMIR_MENSAGEM, texto, pronto)

    @seguro
    def _ia_resumir_conversa(self):
        if self.atual is None:
            self.fala.falar(TEXTO_SEM_CONVERSA, interromper=True)
            return
        conv = self.indice.get(self.atual)
        quantas = min(max(self.marcador_n or 0, MENSAGENS_DE_CONTEXTO * 4),
                      MAXIMO_RESUMO)
        self._resumir_mensagens(self._mensagens_atuais()[-quantas:], conv,
                                "Resumo da conversa")

    # ---- transcricao e descricao automaticas, conversa por conversa
    def _ia_auto_ligada(self, chave):
        return list(chave) in (self.cfg.get("ia_automatica_conversas") or [])

    def _alternar_ia_auto(self, conv):
        lista = [k for k in (self.cfg.get("ia_automatica_conversas") or [])
                 if k != list(conv.chave)]
        ligar = not self._ia_auto_ligada(conv.chave)
        if ligar:
            lista.append(list(conv.chave))
        self.cfg.set("ia_automatica_conversas", lista)
        if not ligar:
            self.fala.falar("Transcrição e descrição automáticas desligadas "
                            "em %s." % conv.nome, interromper=True)
            return
        self.fala.falar(
            "Transcrição e descrição automáticas ligadas em %s. Valem para "
            "as mensagens que chegarem daqui para frente, conforme as "
            "opções de Configurações, Inteligência artificial." % conv.nome,
            interromper=True)
        if not self.cfg.get("ia_ordem"):
            self.fala.falar("Falta marcar os provedores e digitar a chave em "
                            "Configurações, Inteligência artificial.")

    def _ia_automatica(self, msg):
        """Mensagem recebida numa conversa com a IA automatica ligada."""
        if not self._ia_auto_ligada((msg.conta_id, msg.conversa_id)):
            return
        genero = self._genero_ia(msg)
        if genero == "audio" and not self.cfg.get("ia_auto_audio"):
            return
        if genero in ("imagem", "figurinha") and \
                not self.cfg.get("ia_auto_imagem"):
            return
        if genero not in ("audio", "imagem", "figurinha") or \
                m.extras_de(msg)["ia"].get("texto"):
            return
        self._ia_processar(msg, auto=True)

    def _ia_ver(self, x):
        """O texto feito pela IA, numa caixa de leitura com Copiar e Salvar."""
        ia = m.extras_de(x)["ia"]
        if not ia.get("texto"):
            self.fala.falar("Esta mensagem ainda não tem texto da "
                            "inteligência artificial.")
            return
        rotulo = m.rotulo_da_ia(x)
        rodape = "\n\n(%s, %s)" % (ia.get("provedor", ""),
                                   ia.get("modelo", ""))
        if ia.get("falhas"):
            rodape += "\nAntes falharam: " + "; ".join(ia["falhas"]) + "."
        dialogos.mostrar_depuracao(
            self, rotulo.capitalize(), ia["texto"] + rodape,
            self._copiar_texto, self._salvar_texto_ia, rotulo.capitalize())

    def _salvar_texto_ia(self, texto):
        nome = time.strftime("aurora_social_texto_%Y%m%d_%H%M%S.txt")
        # a dona e a janela do texto, aberta: ver _salvar_logs
        caminho = ui_salvar.escolher(wx.GetActiveWindow() or self,
                                     "Salvar o texto", nome, "Texto|*.txt")
        if not caminho:
            return
        try:
            with open(caminho, "w", encoding="utf-8-sig") as f:
                f.write(texto)
        except OSError:
            bipe("erro")
            self.fala.falar("Não consegui salvar o arquivo.")
            return
        self.fala.falar("Texto salvo.")

    def _escolher_conta_para_grupo(self, contas):
        """[(id, nome)] -> o id da conta; pergunta qual se houver mais de
        uma; None se a pessoa desistir."""
        if len(contas) == 1:
            return contas[0][0]
        dlg = wx.SingleChoiceDialog(
            self, "Com qual conta entrar no grupo?", "Entrar em um grupo",
            [nome for _, nome in contas])
        try:
            if dlg.ShowModal() != wx.ID_OK:
                return None
            return contas[dlg.GetSelection()][0]
        finally:
            dlg.Destroy()

    def _entrar_por_link(self):
        """Menu Novo, Entrar em um grupo por link: pergunta o link de convite
        e segue o mesmo caminho do botao "Entrar no grupo" das mensagens."""
        from aurora_social.nucleo import grupo as ng
        contas = []
        for dados in self.cfg.contas():
            p = self.contas.provedor(dados["id"]) if self.contas else None
            if p is not None and getattr(p, "ENTRA_POR_LINK", False) and                     self.estados.get(dados["id"]) == ev.CONECTADA:
                contas.append((dados["id"], dados.get("nome") or dados.get(
                    "telefone") or dados["id"]))
        if not contas:
            bipe("erro")
            self.fala.falar("Nenhuma conta conectada entra em grupos por "
                            "link.", interromper=True)
            return
        conta_id = self._escolher_conta_para_grupo(contas)
        if conta_id is None:
            return
        dlg = wx.TextEntryDialog(
            self, "Cole o link de convite do grupo, da comunidade ou do canal:",
            "Entrar em um grupo por link")
        try:
            if dlg.ShowModal() != wx.ID_OK:
                return
            texto = dlg.GetValue()
        finally:
            dlg.Destroy()
        acao = ng.acao_do_link(texto)
        if not acao:
            bipe("erro")
            self.fala.falar("Isso não parece um link de convite de grupo "
                            "ou canal.", interromper=True)
            wx.MessageBox("Isso não parece um link de convite de grupo ou "
                          "canal.", NOME, wx.OK | wx.ICON_WARNING, self)
            return
        self._entrar_no_grupo(None, acao, self.contas.provedor(conta_id))

    def _entrar_no_grupo(self, x, acao, prov):
        """Botao "Entrar no grupo": mostra o que o convite diz e, se a pessoa
        confirmar, entra. As consultas ao servico rodam fora da janela."""
        self.fala.falar("Consultando o convite...", interromper=True)

        def trabalho():
            try:
                previa = prov.previa_do_convite(x, acao)
            except Exception:
                log.exception("prévia do convite")
                previa = {"erro": "Não consegui consultar o convite."}
            wx.CallAfter(self._confirmar_entrada, x, acao, prov, previa)
        threading.Thread(target=trabalho, daemon=True,
                         name="previa-convite").start()

    @seguro
    def _confirmar_entrada(self, x, acao, prov, previa):
        if previa.get("erro"):
            bipe("erro")
            self.fala.falar(previa["erro"], interromper=True)
            wx.MessageBox(previa["erro"], NOME, wx.OK | wx.ICON_WARNING, self)
            return
        if previa.get("pessoa"):
            # o botao era de um robo ou de uma pessoa (t.me/nome): abre a
            # conversa, como qualquer link de @usuario
            self._abrir_usuario_do_link(
                x.conta_id if x is not None else prov.conta.id, prov,
                links_externos.interpretar(
                    "https://t.me/" + acao["usuario"]), False)
            return
        if previa.get("ja_participa"):
            texto = "Você já está em %s." % previa["nome"]
            self.fala.falar(texto, interromper=True)
            wx.MessageBox(texto, NOME, wx.OK | wx.ICON_INFORMATION, self)
            return
        partes = ["Entrar %s %s?" % (
            {"canal": "no canal", "comunidade": "na comunidade"}.get(
                previa.get("tipo"), "em"), previa["nome"])]
        if previa.get("membros"):
            partes.append("%d %s." % (previa["membros"], "seguidores"
                                      if previa.get("tipo") == "canal"
                                      else "membros"))
        if previa.get("descricao"):
            partes.append("Descrição: %s" % previa["descricao"])
        pergunta = " ".join(partes)
        self.fala.falar(pergunta, interromper=True)
        r = dialogos.perguntar(
            "confirmar_grupos_e_canais", pergunta, "Entrar",
            wx.YES_NO | wx.ICON_QUESTION, self, self.cfg)
        if r != wx.YES:
            return
        self.fala.falar("Entrando...", interromper=True)

        def trabalho():
            try:
                ok, texto = prov.entrar_no_grupo(x, acao)
            except Exception:
                log.exception("entrar no grupo")
                ok, texto = False, "Não consegui entrar."
            wx.CallAfter(self._entrou_no_grupo, ok, texto, prov)
        threading.Thread(target=trabalho, daemon=True,
                         name="entrar-no-grupo").start()

    def _entrou_no_grupo(self, ok, texto, prov):
        bipe("tarefa_pronta" if ok else "erro")
        self.fala.falar(texto, interromper=True)
        wx.MessageBox(texto, NOME, wx.OK | (
            wx.ICON_INFORMATION if ok else wx.ICON_WARNING), self)
        if ok:
            try:
                prov.atualizar_conversas()
            except Exception:
                pass

    def _acao_concluida(self, chave, texto, sucesso):
        """Tira da lista de respostas de botao esperando resultado; True se
        era uma delas."""
        item = (chave[0], chave[1], texto)
        if item in self._acoes_enviadas:
            self._acoes_enviadas.remove(item)
            return True
        return False

    @seguro
    def _abrir_conversa_da_mencao(self, x, pessoa):
        """Abre (ou cria, vazia) a conversa com quem foi mencionado, no
        mesmo servico e na mesma conta da mensagem."""
        cid = pessoa.get("id")
        if not cid and pessoa.get("usuario"):
            # @usuário que não foi resolvido ao carregar a conversa: tenta
            # de novo agora, pelo caminho dos links (que diz o motivo da
            # falha e abre o robô, se for um)
            prov = self.contas.provedores.get(x.conta_id)
            info = links_externos.interpretar(
                "https://t.me/" + pessoa["usuario"])
            if prov is not None and info is not None:
                log.info("menção sem id: tentando resolver o @ de novo")
                self._abrir_usuario_do_link(x.conta_id, prov, info, False)
                return
        if not cid:
            bipe("erro")
            self.fala.falar("Não consegui localizar esta pessoa.",
                            interromper=True)
            return
        chave = (x.conta_id, cid)
        conv = self.indice.get(chave)
        if conv is None:
            nome = pessoa.get("nome") or (
                "@" + pessoa["usuario"] if pessoa.get("usuario") else "") \
                or pessoa.get("telefone") or "Contato"
            conv = m.Conversa(x.conta_id, cid, nome,
                              self.contas.servico(x.conta_id), "privada",
                              data=time.time())
            self.indice[chave] = conv
            self._ordenar()
            self._preencher_conversas()
        if self.atual is not None:
            self._fechar_conversa()
        self._abrir_conversa(conv)
        self.fala.falar("Conversa com %s." % conv.nome, interromper=True)

    @seguro
    def _nova_mensagem(self):
        """Escolhe a conta (so se houver mais de uma conectada) e a pessoa e
        abre a conversa com ela, onde a mensagem se escreve e se envia como
        qualquer outra."""
        from aurora_social.interface import contatos
        from aurora_social.nucleo import nova_mensagem as nm
        contas = [(d["id"], "%s, %s" % (
            d.get("nome") or d.get("telefone") or d["id"],
            m.SERVICOS.get(d.get("servico"), "")))
            for d in self.cfg.contas()
            if self.estados.get(d["id"]) == ev.CONECTADA
            and self.contas.provedor(d["id"]) is not None]
        if not contas:
            bipe("erro")
            self.fala.falar("Nenhuma conta conectada para enviar.",
                            interromper=True)
            return
        grupos_ids = set()

        def buscar(conta_id, texto, modo="tudo", ordem="alfabetica"):
            conversas = [c for c in self.indice.values()
                         if c.conta_id == conta_id]
            contatos_ = self.banco.contatos(conta_id)
            if modo == "grupos" or modo == "tudo":
                sem_conversa = [(g, n) for c_, g, n in
                                self._grupos_das_contas() if c_ == conta_id]
            else:
                sem_conversa = []
            pessoas = []
            if modo in ("tudo", "contatos", "conversas"):
                pessoas = nm.candidatos(
                    texto, contatos_ if modo != "conversas" else [],
                    conversas if modo != "contatos" else [])
                if self.cfg.get("ocultar_contatos_duplicados"):
                    pessoas = nm.sem_duplicados(
                        pessoas, lambda t: (conta_id, t[0], t[1], t[2]))
            grupos = []
            if modo in ("tudo", "conversas", "grupos"):
                grupos = nm.grupos_candidatos(
                    texto, conversas, sem_conversa,
                    so_com_conversa=modo == "conversas")
            grupos_ids.update(g[0] for g in grupos)

            def data_de(id_):
                c = self.indice.get((conta_id, id_))
                return c.data if c is not None else None
            return nm.ordenar(pessoas + grupos, ordem, data_de)
        escolha = contatos.dialogo_nova_mensagem(self, contas, buscar,
                                                 com_modo=True)
        if escolha is None:
            return
        conta_id, destino, pessoa = escolha
        if pessoa and pessoa[0] in grupos_ids:
            conv = self._garantir_conversa(conta_id, pessoa[0], pessoa[1],
                                           "grupo")
            if self.atual is not None and self.atual != conv.chave:
                self._fechar_conversa()
            self._abrir_conversa(conv)
            self._mostrar_caixa()
            return
        achado = pessoa or self._resolver_destino(conta_id, destino, nm)
        if achado is None:
            self._falar_nao_encontrei(destino)
            return
        conversa_id, nome = achado
        conv = self._garantir_conversa(conta_id, conversa_id, nome)
        if self.atual is not None and self.atual != conv.chave:
            self._fechar_conversa()
        self._abrir_conversa(conv)
        self._mostrar_caixa()          # a mensagem se escreve na conversa

    # A Meta AI do WhatsApp (o endereco novo dela; o antigo, 13135550002,
    # e o mesmo robo)
    META_AI = "867051314767696@bot"

    # O que se pede a Meta AI (ela le portugues; pedidos curtos)
    PEDIDOS_META_AI = {
        "audio": "Transcreva este áudio palavra por palavra, sem "
                 "comentários e sem resumir. Só a transcrição.",
        "imagem": "Descreva esta imagem em detalhes para uma pessoa cega: "
                  "o que aparece, as cores, as pessoas e todo texto escrito "
                  "nela.",
        "figurinha": "Descreva esta figurinha para uma pessoa cega, com o "
                     "texto escrito nela, se houver.",
        "quadros": "Estes são quadros de um vídeo, em ordem, da esquerda "
                   "para a direita e de cima para baixo. Descreva o vídeo "
                   "para uma pessoa cega.",
    }

    @seguro
    def _ia_tem(self, provedor):
        return self.cofre_ia.tem(provedor)

    def _ia_chave(self, provedor):
        return self.cofre_ia.obter(provedor)

    def _conta_para_meta_ai(self):
        """O provedor de uma conta do WhatsApp conectada, ou None."""
        if self.contas is None:
            return None
        for d in self.cfg.contas():
            if self.contas.servico(d["id"]) == "whatsapp" and \
                    self.estados.get(d["id"]) == ev.CONECTADA:
                p = self.contas.provedor(d["id"])
                if p is not None and hasattr(p, "perguntar_meta_ai"):
                    return p
        return None

    def _conta_para_bot(self):
        """O provedor de uma conta do Telegram conectada, ou None."""
        if self.contas is None:
            return None
        for d in self.cfg.contas():
            if self.contas.servico(d["id"]) == "telegram" and \
                    self.estados.get(d["id"]) == ev.CONECTADA:
                p = self.contas.provedor(d["id"])
                if p is not None and hasattr(p, "perguntar_bot"):
                    return p
        return None

    def _bot_telegram_para(self, genero):
        """O executor do bot do Telegram (roda fora da janela) se ha um @nome
        e uma conta do Telegram conectada; senao None. Quem o liga e estar
        marcado na lista de provedores."""
        bot = (self.cfg.get("ia_bot_nome") or "").strip()
        if not bot or \
                genero not in ("audio", "imagem", "figurinha", "video"):
            return None
        prov = self._conta_para_bot()
        if prov is None:
            return None

        def executar(midia, instrucoes, pergunta):
            ext = os.path.splitext(midia.nome)[1] or {
                "audio": ".ogg", "imagem": ".jpg", "figurinha": ".webp",
                "video": ".mp4"}.get(midia.genero, ".bin")
            caminho = os.path.join(config.pasta_temporaria(),
                                   "bot-ia-%d%s" % (time.time() * 1000, ext))
            with open(caminho, "wb") as f:
                f.write(midia.dados)
            try:
                return prov.perguntar_bot(bot, caminho,
                                          midia.genero == "audio")
            except RuntimeError as e:
                raise ErroIA("tempo" if "tempo" in str(e) else "provedor",
                             "Bot do Telegram: %s." % e)
            finally:
                try:
                    os.remove(caminho)
                except OSError:
                    pass
        executar.nome = "Bot do Telegram (%s)" % ("@" + bot.lstrip("@"))
        executar.video_inteiro = True
        return executar

    def _meta_ai_para(self, genero):
        """O executor da Meta AI (roda fora da janela) se o genero serve e ha
        uma conta do WhatsApp conectada; senao None. Quem a liga e estar
        marcada na lista de provedores."""
        if genero not in ("audio", "imagem", "figurinha", "video"):
            return None
        prov = self._conta_para_meta_ai()
        if prov is None:
            return None

        def executar(midia, instrucoes, pergunta):
            voz = midia.genero == "audio"
            tipo = "quadros" if midia.nome == "quadros.jpg" else midia.genero
            ext = os.path.splitext(midia.nome)[1] or {
                "audio": ".ogg", "imagem": ".jpg",
                "figurinha": ".webp"}.get(midia.genero, ".bin")
            caminho = os.path.join(config.pasta_temporaria(),
                                   "meta-ai-%d%s" % (time.time() * 1000, ext))
            with open(caminho, "wb") as f:
                f.write(midia.dados)
            try:
                return prov.perguntar_meta_ai(
                    caminho, voz, self.PEDIDOS_META_AI.get(
                        tipo, self.PEDIDOS_META_AI["imagem"]))
            except RuntimeError as e:
                raise ErroIA("tempo" if "tempo" in str(e) else "provedor",
                             "Meta AI: %s." % e)
            finally:
                try:
                    os.remove(caminho)
                except OSError:
                    pass
        executar.nome = "Meta AI"
        return executar

    def _bot_whatsapp_para(self, genero):
        """O executor do bot do WhatsApp (roda fora da janela) se ha um
        numero e uma conta do WhatsApp conectada; senao None. Quem o liga e
        estar marcado na lista de provedores."""
        numero = (self.cfg.get("ia_bot_whatsapp_numero") or "").strip()
        if not numero or \
                genero not in ("audio", "imagem", "figurinha", "video"):
            return None
        prov = self._conta_para_meta_ai()
        if prov is None or not hasattr(prov, "perguntar_bot"):
            return None

        def executar(midia, instrucoes, pergunta):
            ext = os.path.splitext(midia.nome)[1] or {
                "audio": ".ogg", "imagem": ".jpg", "figurinha": ".webp",
                "video": ".mp4"}.get(midia.genero, ".bin")
            caminho = os.path.join(config.pasta_temporaria(),
                                   "bot-wa-%d%s" % (time.time() * 1000, ext))
            with open(caminho, "wb") as f:
                f.write(midia.dados)
            try:
                return prov.perguntar_bot(numero, caminho,
                                          midia.genero == "audio")
            except RuntimeError as e:
                raise ErroIA("tempo" if "tempo" in str(e) else "provedor",
                             "Bot do WhatsApp: %s." % e)
            finally:
                try:
                    os.remove(caminho)
                except OSError:
                    pass
        executar.nome = "Bot do WhatsApp (%s)" % numero
        executar.video_inteiro = True
        return executar

    def _externos_do_genero(self, genero):
        """{chave: executor} dos bots que estao na lista de
        provedores deste tipo de conteudo e com conta para usar."""
        from aurora_social.nucleo.ia import externos
        tarefa = cat_ia.TAREFA_DO_GENERO[genero]
        ordem = (self.cfg.get("ia_ordem") or {}).get(tarefa, [])
        quem = {externos.TELEGRAM: self._bot_telegram_para,
                externos.WHATSAPP: self._bot_whatsapp_para,
                externos.META: self._meta_ai_para}
        achados = {}
        for chave in ordem:
            if chave in quem and chave not in achados:
                executor = quem[chave](genero)
                if executor is not None:
                    achados[chave] = executor
        return achados

    def _ordem_com_externos(self, genero, externos):
        """A ordem da lista deste conteudo: os provedores com chave e os
        externos que valem, cada um na sua posicao."""
        ordem = (self.cfg.get("ia_ordem") or {}).get(
            cat_ia.TAREFA_DO_GENERO[genero], [])
        return [p for p in ordem if p in externos or
                (cat_ia.aceita(p, genero) and self._ia_tem(p))]

    def _migrar_bots_para_as_listas(self):
        """Uma vez: quem ja usava os bots (antigas opcoes "Tentar primeiro
        por...", lidas do arquivo) os ganha nas listas, na frente, como
        antes."""
        from aurora_social.nucleo.ia import externos

        def ligado(c):
            return bool(self.cfg.dados.get(externos.OPCAO_LIGA[c]))
        if not self.cfg.get("ia_bots_nas_listas"):
            novo = externos.migrar(self.cfg.get("ia_ordem"), ligado)
            if novo is not None:
                self.cfg.set("ia_ordem", novo)
            self.cfg.set("ia_bots_nas_listas", True)
        if not self.cfg.get("ia_traducao_na_lista"):
            # a traducao ganha lista propria: leva o bot e os provedores de
            # texto que ja estavam ligados
            ordens = {t: list(v) for t, v in
                      (self.cfg.get("ia_ordem") or {}).items()}
            ordens[cat_ia.TEXTO] = [c for c in ordens.get(cat_ia.TEXTO, [])
                                    if c != externos.TRADUCAO]
            if not ordens.get(cat_ia.TRADUCAO):
                ordens[cat_ia.TRADUCAO] = list(ordens[cat_ia.TEXTO])
            novo = externos.migrar(ordens, ligado, (externos.TRADUCAO,))
            self.cfg.set("ia_ordem", {t: v for t, v in
                                      (novo or ordens).items() if v})
            self.cfg.set("ia_traducao_na_lista", True)

    def _conversa_com_meta_ai(self):
        """Abre (ou comeca) a conversa com a Meta AI numa conta do WhatsApp
        conectada; se houver mais de uma, pergunta qual."""
        contas = [(d["id"], d.get("nome") or d.get("telefone") or d["id"])
                  for d in self.cfg.contas()
                  if self.contas.servico(d["id"]) == "whatsapp"
                  and self.estados.get(d["id"]) == ev.CONECTADA
                  and self.contas.provedor(d["id"]) is not None]
        if not contas:
            bipe("erro")
            self.fala.falar("A Meta AI é do WhatsApp, e nenhuma conta do "
                            "WhatsApp está conectada.", interromper=True)
            return
        conta_id = contas[0][0]
        if len(contas) > 1:
            dlg = wx.SingleChoiceDialog(
                self, "Conversar com a Meta AI por qual conta?",
                "Conversa com a Meta AI", [r for _, r in contas])
            try:
                if dlg.ShowModal() != wx.ID_OK:
                    return
                conta_id = contas[dlg.GetSelection()][0]
            finally:
                dlg.Destroy()
        prov = self.contas.provedor(conta_id)
        # o numero da Meta AI muda a cada conversa: usa o que a conta ja
        # conhece (uma conversa @bot ou a ultima resposta) antes do fixo
        endereco = (prov.endereco_meta_ai()
                    if hasattr(prov, "endereco_meta_ai") else self.META_AI)
        conv = self._garantir_conversa(conta_id, endereco, "Meta AI")
        if self.atual is not None and self.atual != conv.chave:
            self._fechar_conversa()
        self._abrir_conversa(conv)
        self._mostrar_caixa()

    @seguro
    def _nova_chamada(self, video=False):
        """Liga para alguem sem abrir uma conversa antes: escolhe a conta
        (so se houver mais de uma que ligue) e a pessoa. Com video, so entram
        as contas que fazem chamada de video."""
        from aurora_social.interface import contatos
        from aurora_social.nucleo import nova_mensagem as nm
        if self.chamada is not None and self.chamada.ativa:
            self.fala.falar("Já há uma chamada em andamento.",
                            interromper=True)
            self._mostrar_chamada()
            return
        contas = [(d["id"], "%s, %s" % (
            d.get("nome") or d.get("telefone") or d["id"],
            m.SERVICOS.get(d.get("servico"), "")))
            for d in self.cfg.contas()
            if self.estados.get(d["id"]) == ev.CONECTADA
            and self._provedor_de_chamada(d["id"]) is not None
            and (not video or getattr(
                self._provedor_de_chamada(d["id"]), "suporta_video", False))]
        if not contas:
            bipe("erro")
            self.fala.falar("Nenhuma conta conectada faz chamadas de vídeo."
                            if video else
                            "Nenhuma conta conectada faz chamadas.",
                            interromper=True)
            return

        def buscar(conta_id, texto):
            achados = nm.candidatos(
                texto, self.banco.contatos(conta_id),
                [c for c in self.indice.values()
                 if c.conta_id == conta_id])
            if self.cfg.get("ocultar_contatos_duplicados"):
                achados = nm.sem_duplicados(
                    achados, lambda t: (conta_id, t[0], t[1], t[2]))
            return achados
        escolha = contatos.dialogo_nova_chamada(self, contas, buscar,
                                               video=video)
        if escolha is None:
            return
        conta_id, destino, pessoa = escolha
        achado = pessoa or self._resolver_destino(conta_id, destino, nm)
        if achado is None:
            self._falar_nao_encontrei(destino)
            return
        conversa_id, nome = achado
        self._ligar_para(self._garantir_conversa(conta_id, conversa_id, nome),
                         video)

    @seguro
    def _novo_contato(self):
        from aurora_social.interface import contatos
        achado = contatos.adicionar_contato(
            self, self.banco, _ContasParaContatos(self),
            lambda t: self.fala.falar(t, interromper=True))
        if achado is not None:
            self._renomear_pelos_contatos()
            self.fala.falar(achado[1], interromper=True)

    @seguro
    def _nova_conversa(self, tipo):
        """Novo grupo, canal ou comunidade: pergunta os dados e cria na conta
        escolhida; o servico responde fora da janela."""
        from aurora_social.interface.criar_conversa import DialogoCriarConversa
        from aurora_social.nucleo import criar_conversa as cc
        contas = []
        for dados in self.cfg.contas():
            p = self.contas.provedor(dados["id"]) if self.contas else None
            if p is not None and tipo in getattr(p, "CRIA", ()) and \
                    self.estados.get(dados["id"]) == ev.CONECTADA:
                servico = self.contas.servico(dados["id"])
                contas.append((dados["id"], "%s, %s" % (
                    dados.get("nome") or dados.get("telefone") or dados["id"],
                    m.SERVICOS.get(servico, servico)), servico))
        # a conta do filtro (ex.: Discord) manda: não cria em outra conta
        # (era o que fazia o "Novo grupo" cair no Telegram estando no
        # Discord); se ela não cria esse tipo, avisa e para
        if self.contas is not None:
            todas = [(d["id"], d["servico"]) for d in self.cfg.contas()]
            do_filtro = pastas_nucleo.conta_unica(self.filtro_conta, todas)
            if do_filtro:
                minhas = [c for c in contas if c[0] == do_filtro]
                if not minhas:
                    servico = dict(todas).get(do_filtro, "")
                    nome_servico = m.SERVICOS.get(servico, servico)
                    bipe("erro")
                    self.fala.falar(
                        "%s não cria %s por aqui." % (
                            nome_servico or "Esta conta",
                            cc.NOMES[tipo][1]), interromper=True)
                    return
                contas = minhas
        if not contas:
            bipe("erro")
            self.fala.falar("Nenhuma conta conectada cria %s." %
                            cc.NOMES[tipo][1], interromper=True)
            return
        dlg = DialogoCriarConversa(self, tipo, contas)
        try:
            if dlg.ShowModal() != wx.ID_OK:
                return
            conta_id, nome, descricao, gente, topicos = dlg.escolhido()
        finally:
            dlg.Destroy()
        prov = self.contas.provedor(conta_id)
        if prov is None:
            return
        self.fala.falar("Criando. Aviso quando terminar.", interromper=True)

        def trabalho():
            try:
                ok, texto, cid = prov.criar_conversa(
                    tipo, nome, descricao, gente, topicos)
            except Exception:
                log.exception("criar %s", tipo)
                ok, texto, cid = False, "Não consegui criar.", ""
            wx.CallAfter(self._conversa_criada, conta_id, tipo, nome, ok,
                         texto, cid)
        threading.Thread(target=trabalho, daemon=True,
                         name="criar-conversa").start()

    @seguro
    def _conversa_criada(self, conta_id, tipo, nome, ok, texto, cid):
        from aurora_social.nucleo import criar_conversa as cc
        if not ok:
            bipe("erro")
            self.fala.falar(texto, interromper=True)
            wx.MessageBox(texto, NOME, wx.OK | wx.ICON_WARNING, self)
            return
        bipe("tarefa_pronta")
        self.fala.falar(" ".join((cc.texto_pronto(tipo, nome), texto)).strip(),
                        interromper=True)
        conv = self.indice.get((conta_id, cid)) if cid else None
        if conv is not None:
            self._abrir_conversa_de(conv)

    def _resolver_destino(self, conta_id, destino, nm):
        """(conversa_id, nome) do destino digitado, pela agenda e pelas
        conversas da conta ou, para telefone e @usuario, pelo servico."""
        tipo = nm.tipo_de_destino(destino)
        prov = self.contas.provedor(conta_id)
        self._sem_whatsapp = ""
        if tipo == nm.NOME:
            achados = nm.candidatos(
                destino, self.banco.contatos(conta_id),
                [c for c in self.indice.values() if c.conta_id == conta_id])
            if len(achados) > 1:
                dlg = wx.SingleChoiceDialog(
                    self, "Há mais de uma pessoa com esse nome.",
                    "Para quem enviar",
                    [nm.rotulo(n, t) for _, n, t in achados])
                try:
                    if dlg.ShowModal() != wx.ID_OK:
                        return None
                    return achados[dlg.GetSelection()][:2]
                finally:
                    dlg.Destroy()
            return achados[0][:2] if achados else None
        if tipo == nm.TELEFONE:
            tel = m.normalizar_telefone(destino)
            conhecido = nm.candidatos(
                tel, self.banco.contatos(conta_id),
                [c for c in self.indice.values() if c.conta_id == conta_id])
            if conhecido:
                return conhecido[0][:2]
            id_, motivo = prov.confirmar_telefone(tel) if prov else ("", "")
            if id_:
                # a forma registrada pode ser outra (Brasil sem o 9)
                return id_, "+" + id_.split("@")[0]
            if motivo:
                self._sem_whatsapp = motivo
                return None
        return prov.resolver_destinatario(destino) if prov else None

    def _falar_nao_encontrei(self, destino):
        """O aviso quando _resolver_destino nao achou: o motivo certo se o
        servico garantiu que o telefone nao existe."""
        bipe("erro")
        if self._sem_whatsapp:
            texto = ("%s Confira o número: no Brasil, o app já tentou com e "
                     "sem o 9 depois do DDD." % self._sem_whatsapp)
            self._sem_whatsapp = ""
        else:
            texto = ("Não encontrei %s. Use o nome de um contato ou "
                     "conversa, um telefone no formato internacional (como "
                     "+55 51 99999 8888) ou um @usuário." % destino)
        self.fala.falar(texto, interromper=True)

    def _responder(self):
        x = self._mensagem_selecionada()
        if x is None or x.id.startswith("local-") or self._somente_leitura():
            return
        self.resposta_a = x
        autor = "você" if x.minha else (x.autor or "mensagem")
        self._rotular_caixa(autor)
        self.fala.falar("Respondendo a %s. Esc cancela a resposta." % autor)
        self._mostrar_caixa()

    def _pode_responder_em_particular(self, x):
        """Mensagem de outra pessoa num grupo, de um servico que sabe achar
        o telefone dela."""
        conv = self.indice.get((x.conta_id, x.conversa_id))
        prov = self.contas.provedor(x.conta_id) if self.contas else None
        return bool(conv is not None and conv.tipo == "grupo" and
                    not x.minha and x.remetente and prov is not None
                    and prov.pessoa_da_mensagem(x) is not None
                    and not x.id.startswith("local-"))

    def _pode_ver_comentarios(self, x):
        """Post de canal do Telegram que aceita comentarios?"""
        prov = self.contas.provedor(x.conta_id) if self.contas else None
        return bool(getattr(prov, "PODE_COMENTAR", False)
                    and m.extras_de(x)["comentavel"])

    @seguro
    def _ver_comentarios(self):
        """Abre, como uma conversa, os comentarios do post selecionado de um
        canal do Telegram. Esc volta ao canal."""
        x = self._mensagem_selecionada()
        if x is None:
            self.fala.falar("Selecione um post de canal.", interromper=True)
            return
        if not self._pode_ver_comentarios(x):
            self.fala.falar("Esta mensagem não tem comentários.",
                            interromper=True)
            return
        prov = self.contas.provedor(x.conta_id)
        canal = self.indice.get((x.conta_id, x.conversa_id))
        resumo = " ".join(m.conteudo(x).split())[:50]
        self.fala.falar("Abrindo os comentários...", interromper=True)

        def trabalho():
            try:
                ok, texto, conv = prov.comentarios_de(
                    x.conversa_id, x.id, resumo)
            except Exception:
                log.exception("comentarios do post")
                ok, texto, conv = False, "Não consegui abrir os " \
                    "comentários.", None
            wx.CallAfter(self._abrir_comentarios, ok, texto, conv, canal)
        threading.Thread(target=trabalho, daemon=True,
                         name="comentarios").start()

    def _abrir_comentarios(self, ok, texto, conv, canal):
        if not ok or conv is None:
            bipe("erro")
            self.fala.falar(texto, interromper=True)
            return
        self.indice[conv.chave] = conv
        self._abrir_conversa_de(conv)
        # Esc nos comentarios volta ao canal, nao a lista de conversas
        self._comentarios_volta = {"chave": conv.chave, "canal": canal}

    def _responder_em_particular(self, x=None):
        """Abre a conversa particular com quem enviou a mensagem do grupo e
        deixa a resposta pronta, citando essa mensagem."""
        if x is None:
            x = self._mensagem_selecionada()
        if x is None:
            self.fala.falar("Selecione uma mensagem.")
            return
        if not self._pode_responder_em_particular(x):
            self.fala.falar("Só dá para responder em particular a uma "
                            "mensagem de outra pessoa num grupo.")
            return
        prov = self.contas.provedor(x.conta_id)
        id_, telefone, _ = prov.pessoa_da_mensagem(x)
        chave = (x.conta_id, id_)
        conv = self.indice.get(chave)
        if conv is None:
            nome = self.banco.nome_de_contato(x.conta_id, id_) or (
                x.autor if x.autor and not x.autor.startswith("+") else
                telefone)
            conv = m.Conversa(x.conta_id, id_, nome,
                              self.contas.servico(x.conta_id), "privada",
                              data=time.time())
            self.indice[chave] = conv
            self._ordenar()
            self._preencher_conversas()
        if self.atual is not None:
            self._fechar_conversa()
        self._abrir_conversa(conv)
        self.resposta_a = x
        autor = x.autor or conv.nome or "mensagem"
        self._rotular_caixa(autor)
        self.fala.falar("Respondendo em particular a %s, na conversa com "
                        "%s. Esc cancela a resposta." % (autor, conv.nome),
                        interromper=True)
        self._mostrar_caixa()

    def _rotular_caixa(self, autor=None):
        """Rotulo da caixa de digitar: diz se e resposta e quantas midias
        coladas esperam o Enter."""
        if self.resposta_a is not None and autor is None:
            autor = "você" if self.resposta_a.minha else (
                self.resposta_a.autor or "mensagem")
        conv = self.indice.get(self.atual) if self.atual else None
        texto = ("Respondendo a %s. Digite sua resposta" % autor) \
            if autor else ("Escreva para %s" % conv.nome
                           if conv is not None and conv.nome
                           else "Digite sua mensagem")
        if self.editando is not None:
            texto = "Editando sua mensagem. %s salva e Esc cancela" % \
                self._tecla_de_enviar()
        if self.anexos:
            texto += ". %s, o texto vira legenda" % colagem.descricao(
                self.anexos)
        self.rot_caixa.SetLabel(texto)

    def _pode_editar(self, x):
        """Mensagem de texto minha, ainda dentro do prazo que o servico dá."""
        prov = self.contas.provedor(x.conta_id) if self.contas else None
        prazo = getattr(prov, "JANELA_EDICAO", 0) if prov else 0
        return bool(prazo and x.minha and x.tipo == m.TEXTO and x.texto and
                    not x.id.startswith("local-") and
                    not m.extras_de(x)["apagada"] and
                    self.estados.get(x.conta_id) == ev.CONECTADA and
                    time.time() - x.data <= prazo)

    def _editar_mensagem(self, x=None):
        """Poe o texto da mensagem na caixa para ser editado; Enter manda a
        edicao e Esc cancela."""
        if x is None:
            x = self._mensagem_selecionada()
        if x is None:
            self.fala.falar("Selecione uma mensagem.")
            return
        if not self._pode_editar(x):
            bipe("erro")
            self.fala.falar(
                "Só dá para editar mensagens de texto suas, enviadas há "
                "pouco tempo (15 minutos no WhatsApp, 48 horas no "
                "Telegram), com a conta conectada.", interromper=True)
            return
        if self._somente_leitura():
            return
        if self.editando is None:
            self._rascunho_da_edicao = self.caixa.GetValue()
        self.editando = x
        self.caixa.SetValue(x.texto)
        self._rotular_caixa()
        self.fala.falar("Editando a mensagem. %s salva, Esc cancela." %
                        self._tecla_de_enviar(), interromper=True)
        self.caixa.SetFocus()
        self.caixa.SetInsertionPointEnd()

    def _reagir(self, x=None):
        """Reage a mensagem selecionada: uma lista curta de emojis, com
        "Outro emoji..." para a busca completa e "Tirar a minha reação"."""
        if x is None:
            x = self._mensagem_selecionada()
        if x is None:
            log.info("reagir: nenhuma mensagem selecionada")
            self.fala.falar("Selecione uma mensagem.")
            return
        prov = self.contas.provedor(x.conta_id) if self.contas else None
        if prov is None or not getattr(prov, "PODE_REAGIR", False):
            log.info("reagir: provedor sem reacao (%s)",
                     type(prov).__name__ if prov else "sem provedor")
            self.fala.falar("Este serviço não aceita reações.")
            return
        if x.id.startswith("local-") or m.extras_de(x)["apagada"]:
            bipe("erro")
            self.fala.falar("Não dá para reagir a esta mensagem.",
                            interromper=True)
            return
        if self.estados.get(x.conta_id) != ev.CONECTADA:
            bipe("erro")
            self.fala.falar("A conta não está conectada.", interromper=True)
            return
        atual = m.minha_reacao(x)
        escolha = ui_emojis.escolher_reacao(self, atual, self.fala)
        if escolha == ui_emojis.OUTRO:
            escolha = ui_emojis.escolher_emoji(self, "Reagir com outro emoji",
                                            self.fala)
        if not escolha:
            log.info("reagir: cancelado na escolha do emoji")
            return
        if escolha == ui_emojis.TIRAR:
            escolha = ""
        elif escolha == atual:
            self.fala.falar("Você já reagiu com este emoji.")
            return
        log.info("reagir: mensagem=%s autor=%r emoji=%r", x.id,
                 x.remetente or x.autor, escolha)
        prov.reagir(x, escolha)
        self.fala.falar("Reação removida." if not escolha else
                        "Reagindo com %s." % emoji_falado(escolha),
                        interromper=True)

    def _inserir_emoji(self):
        """Escolhe um emoji pelo nome e o poe na caixa de digitar."""
        if self.atual is None:
            self.fala.falar(TEXTO_SEM_CONVERSA)
            return
        if self._somente_leitura():
            return
        simbolo = ui_emojis.escolher_emoji(self, fala=self.fala, varios=True)
        self.caixa.SetFocus()
        if not simbolo:
            return
        self.caixa.WriteText(simbolo)
        self.fala.falar("Emoji inserido: %s." % emoji_falado(simbolo),
                        interromper=True)

    def _corretor(self):
        """O corretor do idioma escolhido; None (com aviso) se o Windows
        nao tiver o dicionario."""
        idioma = self.cfg.get("ortografia_idioma") or "pt-BR"
        if getattr(self, "_corretor_ort", None) is None or                 self._corretor_ort.idioma != idioma:
            self._corretor_ort = ortografia.Corretor(idioma)
        if not self._corretor_ort.disponivel:
            bipe("erro")
            self.fala.falar(
                "O Windows não tem o dicionário %s. Instale o idioma em "
                "Configurações do Windows, Hora e idioma, ou escolha outro "
                "idioma do corretor nas configurações do Aurora Social." % idioma,
                interromper=True)
            return None
        return self._corretor_ort

    def _verificar_ortografia(self, ao_enviar=False):
        """Percorre os erros do texto da caixa. Devolve True se terminou a
        revisao (sem erro sobrando ou com todos tratados)."""
        if self.atual is None:
            self.fala.falar(TEXTO_SEM_CONVERSA)
            return False
        texto = self.caixa.GetValue()
        if not texto.strip():
            self.fala.falar("A caixa de digitar está vazia.",
                            interromper=True)
            return False
        corretor = self._corretor()
        if corretor is None:
            return False
        novo, mudou, fim = ui_ortografia.revisar(
            self, corretor, texto, self.fala.falar)
        if mudou:
            self.caixa.SetValue(novo)
            self.caixa.SetInsertionPointEnd()
        self.caixa.SetFocus()
        if fim and not ao_enviar:
            self.fala.falar("Ortografia verificada." if mudou or novo != texto
                            else "Nenhum erro de ortografia.",
                            interromper=True)
        return fim

    def _checar_antes_de_enviar(self, texto):
        """True se pode enviar. Com a opcao ligada e palavras com erro,
        pergunta se corrige antes ou envia assim mesmo."""
        if not self.cfg.get("ortografia_ao_enviar"):
            return True
        corretor = getattr(self, "_corretor_ort", None)
        idioma = self.cfg.get("ortografia_idioma") or "pt-BR"
        if corretor is None or corretor.idioma != idioma:
            corretor = self._corretor_ort = ortografia.Corretor(idioma)
        erros = corretor.verificar(texto) if corretor.disponivel else []
        if not erros:
            return True
        dlg = wx.MessageDialog(
            self, "O corretor achou %d palavra%s que pode estar errada: %s. "
            "Corrigir antes de enviar?" % (
                len(erros), "" if len(erros) == 1 else "s",
                ", ".join(e.palavra for e in erros[:5])),
            "Ortografia", wx.YES_NO | wx.CANCEL | wx.ICON_QUESTION)
        dlg.SetYesNoCancelLabels("&Corrigir", "&Enviar assim mesmo",
                                 "Ca&ncelar")
        try:
            r = dlg.ShowModal()
        finally:
            dlg.Destroy()
        if r == wx.ID_NO:
            return True
        if r == wx.ID_YES:
            self._verificar_ortografia(ao_enviar=True)
        self.caixa.SetFocus()
        return False

    def _cancelar_edicao(self, falar=True):
        if self.editando is None:
            return
        self.editando = None
        self.caixa.SetValue(self._rascunho_da_edicao)
        self._rascunho_da_edicao = ""
        self._rotular_caixa()
        if falar:
            self.fala.falar("Edição cancelada.")

    def _salvar_edicao(self):
        x = self.editando
        texto = self.caixa.GetValue().strip()
        if not texto:
            bipe("erro")
            self.fala.falar("A mensagem não pode ficar vazia. Para apagar, "
                            "use Apagar mensagem.", interromper=True)
            return
        if texto == x.texto:
            self._cancelar_edicao(falar=False)
            self.fala.falar("Nada mudou.", interromper=True)
            return
        if not self._pode_editar(x):
            self._cancelar_edicao(falar=False)
            bipe("erro")
            self.fala.falar("Já não dá mais para editar esta mensagem.",
                            interromper=True)
            return
        prov = self.contas.provedor(x.conta_id)
        self._cancelar_edicao(falar=False)
        prov.editar_mensagem(x, texto)
        self.fala.falar("Salvando a edição.", interromper=True)
        self.lista_msgs.SetFocus()

    def _cancelar_resposta(self):
        self.resposta_a = None
        self._rotular_caixa()
        self.fala.falar("Resposta cancelada.")

    def _copiar(self):
        if self._em_massa_msg("copiar"):
            return
        x = self._mensagem_selecionada()
        if x is None:
            return
        self._copiar_texto(x.texto or m.conteudo(x))

    @seguro
    def _copiar_o_conteudo(self):
        """Control Shift C: copia o que a mensagem tem (a midia, a legenda, o
        link...). Com um conteudo so, copia direto; com mais de um, abre a
        lista para escolher."""
        if self._em_massa_msg("copiar"):
            return
        x = self._mensagem_selecionada()
        if x is None:
            return
        itens = m.conteudos_copiaveis(x, MAX_BOTOES_LINK)
        if len(itens) == 1:
            tipo, _, valor = itens[0]
            self._copiar_conteudo(x, tipo, valor)
            return
        i = dialogos.escolher_o_que_copiar(self, [r for _, r, _ in itens])
        if i is not None:
            tipo, _, valor = itens[i]
            self._copiar_conteudo(x, tipo, valor)

    def _copiar_texto_ia(self, x=None):
        """Copia direto a transcrição, descrição ou texto do PDF que a IA fez
        da mensagem, sem abrir a caixa de leitura."""
        if x is None:
            x = self._mensagem_selecionada()
        if x is None:
            return
        rotulo = m.rotulo_da_ia(x)
        if not rotulo:
            bipe("erro")
            self.fala.falar("Esta mensagem não tem transcrição nem "
                            "descrição.", interromper=True)
            return
        self._copiar_texto(m.extras_de(x)["ia"]["texto"],
                           "%s copiada." % rotulo.capitalize())

    def _copiar_conteudo(self, x, tipo, valor):
        """Um item "Copiar ..." do menu da mensagem: o texto, o endereco ou o
        arquivo da midia (baixada na hora, se ainda nao estiver)."""
        if m.extras_de(x)["apagada"]:
            self._avisar_apagado("A mensagem foi apagada. Não há conteúdo "
                                 "para copiar.")
            return
        if tipo != "midia":
            self._copiar_texto(valor)
            return
        if self.midias is None or x.id.startswith("local-"):
            return
        if self.banco.foi_limpa(x.conta_id, x.conversa_id, x.id):
            self._avisar_apagado("O conteúdo foi apagado. " + TEXTO_LIMPA)
            return
        caminho = self.midias.caminho(x)
        if not caminho:
            # baixa agora (com a pergunta de tamanho, o andamento e o Esc de
            # sempre) e copia quando o download terminar
            self._copia_pendente[x.chave] = x
            self._abrir_midia(abrir=False, x=x)
            if self.abrindo != x.chave and not self.midias.baixando(x.chave):
                self._copia_pendente.pop(x.chave, None)   # desistiu ou falhou
            return
        dados = wx.DataObjectComposite()
        arquivos = wx.FileDataObject()
        # a copia colada leva o nome do arquivo, sem o codigo da mensagem
        arquivos.AddFile(armazem.copia_para_colar(x, caminho))
        dados.Add(arquivos, True)
        if x.tipo == m.FOTO:
            img = wx.Image()
            with wx.LogNull():
                ok = img.LoadFile(caminho)
            if ok:
                imagem = wx.BitmapDataObject(wx.Bitmap(img))
                dados.Add(imagem)
        if wx.TheClipboard.Open():
            try:
                wx.TheClipboard.SetData(dados)
                wx.TheClipboard.Flush()    # continua ali depois de fechar o app
            finally:
                wx.TheClipboard.Close()
            self.fala.falar("Mídia copiada.")
        else:
            bipe("erro")
            self.fala.falar("Não consegui usar a área de transferência.")

    def _avisar_apagado(self, texto):
        bipe("erro")
        self.fala.falar(texto, interromper=True)
        wx.MessageBox(texto, NOME, wx.OK | wx.ICON_INFORMATION, self)

    # ------------------------------------------------------------ depurar
    def _modo_depuracao(self, ligado):
        self.cfg.set("depuracao", bool(ligado))
        self.banco.depuracao = bool(ligado)
        if ligado:
            self.fala.falar("Modo de depuração ligado. As mensagens novas do "
                            "WhatsApp passam a ter a estrutura guardada.")
        else:
            self.banco.limpar_depuracao()
            self.fala.falar("Modo de depuração desligado. As estruturas "
                            "guardadas foram apagadas.")

    def _log_detalhado(self, ligado):
        self.cfg.set("log_detalhado_whatsapp", bool(ligado))
        self.fala.falar(
            "Registro técnico detalhado do WhatsApp %s. Vale na próxima "
            "abertura do Aurora Social; feche e abra o programa." % (
                "ligado" if ligado else "desligado"))

    def _area_de_transferencia(self, texto):
        if wx.TheClipboard.Open():
            try:
                wx.TheClipboard.SetData(wx.TextDataObject(texto))
                wx.TheClipboard.Flush()    # continua ali depois de fechar o app
            finally:
                wx.TheClipboard.Close()
        self.fala.falar("Texto de depuração copiado.")

    def _salvar_depuracao(self, texto):
        nome = time.strftime("aurora_social_depuracao_%Y%m%d_%H%M%S.txt")
        try:
            caminho = os.path.join(config.pasta_depuracao(), nome)
            with open(caminho, "w", encoding="utf-8") as f:
                f.write(texto)
        except OSError:
            bipe("erro")
            self.fala.falar("Não consegui salvar o arquivo.")
            return
        self.fala.falar("Salvo em " + caminho)

    def _depurar_mensagem(self):
        x = self._mensagem_selecionada()
        if x is None:
            self.fala.falar("Nenhuma mensagem selecionada.")
            return
        conv = self.indice.get((x.conta_id, x.conversa_id))
        recibos = self.banco.recibos(x.conta_id, x.conversa_id, x.id)
        texto = depuracao.texto_mensagem(
            x, conv, self.banco.depuracao_de(x.conta_id, x.conversa_id, x.id),
            recibos, VERSAO, bool(self.cfg.get("depuracao")))
        dialogos.mostrar_depuracao(
            self, "Depurar mensagem", texto, self._area_de_transferencia,
            self._salvar_depuracao)

    # ============================================================ contatos
    def _gerenciar_contatos(self):
        from aurora_social.interface import contatos
        dlg = contatos.GerenciadorContatos(
            self, self.banco, _ContasParaContatos(self),
            self._renomear_pelos_contatos,
            lambda t: self.fala.falar(t, interromper=True),
            ocultar_duplicados=bool(self.cfg.get("ocultar_contatos_duplicados")),
            ao_ocultar=lambda v: self.cfg.set(
                "ocultar_contatos_duplicados", bool(v)),
            trazer_ao_abrir=bool(self.cfg.get("trazer_contatos_ao_abrir")),
            ao_trazer_ao_abrir=lambda v: self.cfg.set(
                "trazer_contatos_ao_abrir", bool(v)))
        try:
            dlg.ShowModal()
        finally:
            dlg.Destroy()

    def _pode_bloquear(self, conta_id):
        prov = self.contas.provedor(conta_id) if self.contas else None
        return bool(prov is not None and getattr(prov, "PODE_BLOQUEAR", False))

    def _bloquear_pessoa(self, conv=None):
        """Bloqueia a pessoa da conversa (ou desbloqueia, se ja esta
        bloqueada), depois de perguntar."""
        from aurora_social.interface import bloqueados
        if conv is None:
            conv = self._conversa_privada_em_foco()
        if conv is None or conv.tipo != "privada":
            self.fala.falar("Selecione uma conversa com uma pessoa.")
            return
        if not self._pode_bloquear(conv.conta_id):
            self.fala.falar("Esta conta não bloqueia pessoas por aqui.")
            return
        bloqueados.alternar(
            self, self.contas.provedor(conv.conta_id), conv.id, conv.nome,
            lambda t: self.fala.falar(t, interromper=True))

    def _pessoa_para_bloquear(self):
        """Escolhe a conta (so se houver mais de uma que bloqueie) e a pessoa.
        Devolve (conta_id, conversa_id, nome) ou None."""
        from aurora_social.interface import contatos
        from aurora_social.nucleo import nova_mensagem as nm
        contas = [(d["id"], "%s, %s" % (
            d.get("nome") or d.get("telefone") or d["id"],
            m.SERVICOS.get(d.get("servico"), "")))
            for d in self.cfg.contas()
            if self.estados.get(d["id"]) == ev.CONECTADA
            and self._pode_bloquear(d["id"])]
        if not contas:
            bipe("erro")
            self.fala.falar("Nenhuma conta conectada bloqueia pessoas.",
                            interromper=True)
            return None

        def buscar(conta_id, texto):
            return [c for c in nm.candidatos(
                texto, self.banco.contatos(conta_id),
                [c for c in self.indice.values()
                 if c.conta_id == conta_id and c.tipo == "privada"])]
        escolha = contatos.dialogo_nova_mensagem(
            self, contas, buscar, "Bloquear contato")
        if escolha is None:
            return None
        conta_id, destino, pessoa = escolha
        achado = pessoa or self._resolver_destino(conta_id, destino, nm)
        if achado is None:
            self._falar_nao_encontrei(destino)
            return None
        return conta_id, achado[0], achado[1]

    # ============================================================= perfil
    @seguro
    def _editar_perfil(self):
        """Escolhe a conta (so se houver mais de uma que edite o perfil), le
        o perfil dela e abre a janela de edicao."""
        contas = [(d["id"], "%s, %s" % (
            d.get("nome") or d.get("telefone") or d["id"],
            m.SERVICOS.get(d.get("servico"), "")))
            for d in self.cfg.contas()
            if self.estados.get(d["id"]) == ev.CONECTADA
            and getattr(self.contas.provedor(d["id"]), "PODE_EDITAR_PERFIL",
                        False)]
        if not contas:
            bipe("erro")
            self.fala.falar("Nenhuma conta conectada edita o perfil.",
                            interromper=True)
            return
        conta_id = contas[0][0]
        if len(contas) > 1:
            dlg = wx.SingleChoiceDialog(
                self, "De qual conta é o perfil?", "Editar o meu perfil",
                [r for _, r in contas])
            try:
                if dlg.ShowModal() != wx.ID_OK:
                    return
                conta_id = contas[dlg.GetSelection()][0]
            finally:
                dlg.Destroy()
        prov = self.contas.provedor(conta_id)

        def ler():
            try:
                atual, erro = prov.meu_perfil(), ""
            except ErroPerfil as e:
                atual, erro = None, str(e)
            except Exception:
                log.exception("ler o perfil")
                atual, erro = None, "Não consegui ler o seu perfil."
            wx.CallAfter(self._perfil_lido, conta_id, atual, erro)
        self.fala.falar("Lendo o seu perfil.", interromper=True)
        threading.Thread(target=ler, daemon=True, name="ler-perfil").start()

    @seguro
    def _perfil_lido(self, conta_id, atual, erro):
        from aurora_social.interface import perfil as janela_perfil
        from aurora_social.nucleo import perfil as np_
        if atual is None:
            bipe("erro")
            self.fala.falar(erro, interromper=True)
            wx.MessageBox(erro, NOME, wx.OK | wx.ICON_WARNING, self)
            return
        prov = self.contas.provedor(conta_id)
        servico = self.contas.servico(conta_id)
        valores, foto, nome_da_foto = dict(atual), None, ""
        while True:
            dlg = janela_perfil.DialogoPerfil(
                self, "Editar o meu perfil, %s" % m.SERVICOS.get(servico, ""),
                servico, valores, prov.PERFIL_SOBRENOME, foto, nome_da_foto)
            try:
                if dlg.ShowModal() != wx.ID_OK:
                    return
                novos = dlg.valores()
                foto, nome_da_foto = dlg.foto, dlg.nome_da_foto
            finally:
                dlg.Destroy()
            mudadas = np_.mudancas(atual, novos)
            problema = np_.validar(servico, mudadas)
            if not problema:
                break
            bipe("erro")
            self.fala.falar(problema, interromper=True)
            wx.MessageBox(problema, "Editar o meu perfil",
                          wx.OK | wx.ICON_WARNING, self)
            valores = novos             # reabre com o que ela digitou
        if not mudadas and not foto:
            self.fala.falar("Nada mudou no perfil.", interromper=True)
            return

        def gravar():
            try:
                feitos, erros = prov.salvar_perfil(mudadas, foto)
                texto = np_.resumo(feitos, erros)
            except ErroPerfil as e:
                feitos, erros, texto = [], [("", str(e))], str(e)
            except Exception:
                log.exception("salvar o perfil")
                feitos, erros = [], [("", "")]
                texto = "Não consegui salvar o perfil."
            wx.CallAfter(self._perfil_salvo, texto, bool(erros))
        self.fala.falar("Salvando o perfil.", interromper=True)
        threading.Thread(target=gravar, daemon=True,
                         name="salvar-perfil").start()

    @seguro
    def _perfil_salvo(self, texto, com_erro):
        bipe("erro" if com_erro else "tarefa_pronta")
        self.fala.falar(texto, interromper=True)
        if com_erro:
            wx.MessageBox(texto, "Editar o meu perfil",
                          wx.OK | wx.ICON_WARNING, self)

    def _contatos_bloqueados(self):
        from aurora_social.interface import bloqueados
        dlg = bloqueados.GerenciadorBloqueados(
            self, _ContasParaContatos(self), self._pessoa_para_bloquear,
            lambda t: self.fala.falar(t, interromper=True))
        try:
            dlg.ShowModal()
        finally:
            dlg.Destroy()

    def _conversa_privada_em_foco(self):
        conv = self.indice.get(self.atual) if self.atual else None
        if conv is None:
            i = self.lista_conv.GetSelection()
            if 0 <= i < len(self._chaves_conv):
                conv = self.indice.get(self._chaves_conv[i])
        return conv if conv is not None and conv.tipo == "privada" else None

    def _nome_do_remetente(self, x):
        """Nome que a agenda ou as mensagens guardadas dao a quem enviou."""
        nome = self.banco.nome_de_contato(x.conta_id, x.remetente) or \
            self.banco.nome_do_remetente(x.conta_id, [x.remetente])
        if nome or not self.contas:
            return nome
        # o servico ainda pode saber (agenda, outro endereco da pessoa)
        prov = self.contas.provedor(x.conta_id)
        try:
            return prov.nome_de_participante(x.remetente) if prov else ""
        except Exception:
            return ""

    def _quem_enviou(self, x):
        """Quem enviou a mensagem, para a lista e a fala; so vale a pena
        quando ela nao traz o autor (por isso "" nos outros casos)."""
        if x.minha or x.autor:
            return ""
        chave = (x.conta_id, x.conversa_id, x.remetente)
        if chave not in self._quem_cache:
            self._quem_cache[chave] = m.quem_enviou(
                x, self.indice.get((x.conta_id, x.conversa_id)),
                self._nome_do_remetente)
        return self._quem_cache[chave]

    def _salvar_conversa(self, conv=None):
        """Salva num .zip o texto das mensagens guardadas e as midias ja
        baixadas da conversa (a do foco na lista ou a aberta)."""
        if conv is None:
            conv = self._conversa_selecionada()                 if self.FindFocus() is self.lista_conv else None
            if conv is None and self.atual is not None:
                conv = self.indice.get(self.atual)
            if conv is None:
                conv = self._conversa_selecionada()
        if conv is None:
            self.fala.falar("Selecione uma conversa.")
            return
        if self._salvando is not None:
            self.fala.falar(self._texto_ainda_salvando(), interromper=True)
            return
        caminho = dialogos.escolher_destino_zip(
            self, exportar.nome_sugerido(conv),
            self.cfg.get("pasta_exportar") or "")
        if not caminho:
            return
        self.cfg.set("pasta_exportar", os.path.dirname(caminho))
        self._salvando = {"nome": conv.nome, "feitas": 0, "total": 0}
        self._atualizar_titulo()

        def progresso(feitas, total):
            self._salvando.update(feitas=feitas, total=total)
            wx.CallAfter(self._atualizar_titulo)

        def da_midia(x):
            if x.tipo not in armazem.BAIXAVEIS or                     self.banco.foi_limpa(x.conta_id, x.conversa_id, x.id):
                return None
            reg = self.banco.midia(x.conta_id, x.conversa_id, x.id)
            return reg[0] if reg else None

        def trabalho():
            try:
                # a conversa pode ser enorme: ler fora da tela nao a trava
                mensagens = self.banco.mensagens(conv.conta_id, conv.id,
                                                 10 ** 9)
                self._salvando["total"] = len(mensagens)
                n, midias = exportar.gravar_zip(
                    caminho, conv, mensagens, da_midia, progresso,
                    nome_do_remetente=self._nome_do_remetente)
                texto = ("Conversa salva: %d mensagens e %d mídias em %s."
                         % (n, midias, caminho))
                grave = False
            except Exception as e:
                log.error("erro ao salvar a conversa:\n%s",
                          traceback.format_exc())
                texto = "Não consegui salvar a conversa: %s" % e
                grave = True
            wx.CallAfter(self._conversa_salva, texto, grave)

        def comecar():
            self.fala.falar("Preparando o conteúdo da conversa com %s para "
                            "salvar. Aviso quando terminar." % conv.nome,
                            interromper=True)
            threading.Thread(target=trabalho, daemon=True).start()
        # o leitor de tela anuncia o foco ao fechar o dialogo de arquivo, e
        # isso cortaria o aviso se ele saisse agora
        wx.CallLater(500, comecar)

    def _titulo_salvando(self):
        s = self._salvando
        texto = "preparando conversa com %s para salvar" % s["nome"]
        if s["feitas"]:
            texto += " %d%%" % (100 * s["feitas"] // s["total"])
        return texto

    def _texto_ainda_salvando(self):
        s = self._salvando
        texto = "Ainda preparando o conteúdo da conversa com %s" % s["nome"]
        if s["feitas"]:
            texto += ": %d de %d mensagens" % (s["feitas"], s["total"])
        return texto + "."

    def _conversa_salva(self, texto, grave):
        self._salvando = None
        self._atualizar_titulo()
        bipe("erro" if grave else "tarefa_pronta")
        self.fala.falar(texto, interromper=True)
        if grave:
            wx.MessageBox(texto, NOME, wx.OK | wx.ICON_WARNING, self)

    def _salvar_pessoa(self, conv=None):
        from aurora_social.interface import contatos
        if conv is None:
            conv = self._conversa_privada_em_foco()
        if conv is None or conv.tipo != "privada":
            self.fala.falar("Selecione uma conversa com uma pessoa.")
            return
        base = ("+" + conv.id.split("@")[0])             if conv.id.endswith("@s.whatsapp.net") else ""
        servico = m.SERVICOS.get(self.contas.servico(conv.conta_id), "")
        prov = self.contas.provedor(conv.conta_id)
        escolha = contatos.dialogo_salvar_pessoa(
            self, [(conv.conta_id, servico)], conv.nome, base,
            com_agenda=bool(getattr(prov, "ACEITA_CONTATOS", False)))
        if escolha is None:
            return
        nome, telefone, *resto = escolha
        na_agenda = bool(resto and resto[0])
        self.banco.salvar_contato(conv.conta_id, conv.id, nome,
                                  telefone or base)
        self._renomear_pelos_contatos()
        self.fala.falar("Contato %s salvo." % nome, interromper=True)
        contatos.avisar_conta(
            prov, conv.id, nome, telefone or base,
            lambda t: self.fala.falar(t), na_agenda)

    def _salvar_autor(self, x=None):
        """Salva como contato quem enviou a mensagem (a de um grupo, por
        exemplo): o nome vale nas mensagens dela e, no WhatsApp, a conta
        tambem passa a reconhece-lo."""
        from aurora_social.interface import contatos
        if x is None:
            x = self._mensagem_selecionada()
        if x is None:
            self.fala.falar("Selecione uma mensagem.")
            return
        prov = self.contas.provedor(x.conta_id) if self.contas else None
        pessoa = prov.pessoa_da_mensagem(x) if prov is not None else None
        if pessoa is None:
            self.fala.falar("Não achei o telefone de quem enviou esta "
                            "mensagem.")
            return
        id_, telefone, ids = pessoa
        nome = self.banco.nome_de_contato(x.conta_id, id_) or (
            x.autor if x.autor and not x.autor.startswith("+") else "")
        servico = m.SERVICOS.get(self.contas.servico(x.conta_id), "")
        escolha = contatos.dialogo_salvar_pessoa(
            self, [(x.conta_id, servico)], nome, telefone,
            com_agenda=bool(getattr(prov, "ACEITA_CONTATOS", False)))
        if escolha is None:
            return
        nome, tel, *resto = escolha
        na_agenda = bool(resto and resto[0])
        tel = tel or telefone
        self.banco.salvar_contato(x.conta_id, id_, nome, tel)
        self.banco.renomear_autor(x.conta_id, ids, nome)
        for lista in self.cache.values():
            for y in lista:
                if y.conta_id == x.conta_id and not y.minha and \
                        y.remetente in ids:
                    y.autor = nome
        self._renomear_pelos_contatos()
        if self.atual:
            self._preencher_mensagens()
        self.fala.falar("Contato %s salvo." % nome, interromper=True)
        contatos.avisar_conta(prov, id_, nome, tel,
                              lambda t: self.fala.falar(t), na_agenda)

    def _renomear_pelos_contatos(self):
        """Poe nas conversas com pessoas o nome da agenda e, onde a pessoa
        removeu o contato, pede os nomes de novo ao servico."""
        self._quem_cache.clear()
        mudou = []
        for c in self.indice.values():
            if c.tipo != "privada":
                continue
            nome = self.banco.nome_de_contato(c.conta_id, c.id)
            if nome and nome != c.nome:
                c.nome = nome
                mudou.append(c)
                self.banco.renomear_autor_da_conversa(c.conta_id, c.id, nome)
                m.alinhar_autores(c, self.cache.get(c.chave, []))
        if mudou:
            self.banco.salvar_conversas(mudou)
        self._ordenar()
        self._preencher_conversas()
        if self.atual in self.indice:
            self.rot_msgs.SetLabel("Mensagens de " + self.indice[self.atual].nome)
            self._atualizar_titulo()
        self._atualizar_conversas(avisar=False)

    def _depurar_conversa(self, conv=None):
        if conv is None:
            conv = self.indice.get(self.atual) if self.atual else None
        if conv is None:
            i = self.lista_conv.GetSelection()
            if 0 <= i < len(self._chaves_conv):
                conv = self.indice.get(self._chaves_conv[i])
        if conv is None:
            self.fala.falar("Nenhuma conversa selecionada.")
            return
        prov = self.contas.provedores.get(conv.conta_id)
        try:
            dados = prov.depurar_conversa(conv.id) if prov else {}
        except Exception:
            dados = {"erro": "o serviço não conseguiu informar"}
        msgs = self.banco.mensagens(conv.conta_id, conv.id, 500)
        texto = depuracao.texto_conversa(conv, msgs, dados, VERSAO)
        dialogos.mostrar_depuracao(
            self, "Depurar conversa", texto, self._area_de_transferencia,
            self._salvar_depuracao)

    def _ir_para_navegador(self):
        """Abre o navegador interno, ja pedindo o endereco a visitar."""
        from aurora_social.interface import navegador
        if not navegador.disponivel():
            self.fala.falar("O navegador interno não está disponível neste "
                            "computador.", interromper=True)
            return
        navegador.JanelaNavegador(None, "about:blank", pedir_endereco=True)

    def _ir_para_respondida(self):
        """Leva a selecao para a mensagem a que a selecionada responde."""
        x = self._mensagem_selecionada()
        if x is None:
            return
        if not x.resposta_a:
            self.fala.falar("Esta mensagem não é uma resposta.")
            return
        if x.resposta_a not in self.mapa:
            # fora da lista aberta: tenta trazer do banco de dados
            o = self.banco.mensagem(x.conta_id, x.conversa_id, x.resposta_a)
            if o is None and self._original_de_grupo(x) is not None:
                self._ir_para_mensagem_do_grupo(x)
                return
            if o is None:
                bipe("erro")
                motivo = self._motivo_do_original_ausente(x)
                self.fala.falar(
                    "A mensagem original foi %s." % (
                        "limpa deste computador"
                        if "limpa" in motivo else
                        "apagada deste computador junto com a conversa")
                    if motivo else
                    "A mensagem original não está guardada no Aurora Social.")
                return
            self._mesclar(self.atual, [o])
            self._expor_na_lista(o.id)
            self._preencher_mensagens(x.id)
        self.selecao_automatica = False
        self.volta_para.append(x.id)
        if x.resposta_a in self.mapa:
            self.lista_msgs.SetSelection(self.mapa.index(x.resposta_a))
        self.lista_msgs.SetFocus()

    def _ir_para_citacao(self, depois):
        """Leva a selecao a mensagem seguinte ou anterior que me menciona ou
        responde a uma minha; as fora da lista sao trazidas do banco."""
        chave = self.atual
        if chave is None:
            self.fala.falar(TEXTO_SEM_CONVERSA, interromper=True)
            return
        prov = self.contas.provedor(chave[0])
        meus = prov.meus_ids() if prov is not None else ()
        x = self._mensagem_selecionada()
        achadas = self.banco.mensagens_que_citam(chave[0], chave[1], meus)
        if x is not None:
            achadas = [y for y in achadas
                       if (_ordem(y) > _ordem(x)) == depois and y.id != x.id]
        for alvo in achadas if depois else reversed(achadas):
            if alvo.id not in self.mapa and not self._trazer_ate(alvo):
                return
            if alvo.id not in self.mapa and self._expor_na_lista(alvo.id):
                self._preencher_mensagens()
            if alvo.id in self.mapa:     # senao: de quem foi silenciado
                self.selecao_automatica = False
                if x is not None:
                    self.volta_para.append(x.id)
                self.lista_msgs.SetSelection(self.mapa.index(alvo.id))
                self.lista_msgs.SetFocus()
                return
        self.lista_msgs.SetFocus()
        bipe("erro")
        self.fala.falar("Nenhuma menção ou resposta a você %s desta." % (
            "depois" if depois else "antes"), interromper=True)

    def _trazer_ate(self, alvo):
        """Poe na lista as mensagens desde `alvo`, sem deixar buraco. False se
        forem demais para uma lista."""
        chave = self.atual
        quantas = self.banco.contar_desde(chave[0], chave[1], alvo.data)
        if quantas > config.MENSAGENS_POR_VEZ[1]:
            self.fala.falar(
                "A menção ou resposta está longe demais na conversa. Use a "
                "Busca por critérios.", interromper=True)
            return False
        self._janelas[chave] = max(self._limite_memoria(chave), quantas)
        self._mesclar(chave, self.banco.mensagens(chave[0], chave[1], quantas))
        self._preencher_mensagens()
        return True

    def _ir_para_mensagem_do_grupo(self, x):
        """Resposta em particular a uma mensagem de grupo: abre a conversa do
        grupo posicionada na mensagem respondida. Esc volta para a resposta."""
        o = self._original_de_grupo(x)
        grupo = self.indice.get((o.conta_id, o.conversa_id))
        origem = (x.conta_id, x.conversa_id)
        self._fechar_conversa()
        self._abrir_conversa(grupo)
        if self.atual != grupo.chave:
            return
        self._mostrar_mensagem(o)
        self.volta_para = [(origem, x.id)]

    def _mostrar_mensagem(self, o):
        """Poe a selecao da conversa aberta na mensagem `o`, trazendo-a do
        banco se estiver fora da lista, e deixa o foco nas mensagens."""
        if o.id not in self.mapa:
            self._mesclar(self.atual, [o])
        self._expor_na_lista(o.id)
        self.alvo_inicial = o.id
        self.marcador_id = None
        self._preencher_mensagens(o.id)
        self.selecao_automatica = False
        if o.id in self.mapa:
            self.lista_msgs.SetSelection(self.mapa.index(o.id))
        self.lista_msgs.SetFocus()

    def _voltar_da_respondida(self):
        """Esc depois de ir para a mensagem respondida: volta para a resposta
        de onde a pessoa saiu. False se nao ha para onde voltar."""
        while self.volta_para:
            id_ = self.volta_para.pop()
            if isinstance(id_, tuple):        # veio de outra conversa
                chave, mid = id_
                conv = self.indice.get(chave)
                x = self.banco.mensagem(chave[0], chave[1], mid)                     if conv is not None else None
                if x is None:
                    continue
                self._fechar_conversa()
                self._abrir_conversa(conv)
                if self.atual == conv.chave:
                    self._mostrar_mensagem(x)
                return True
            if id_ in self.mapa:
                self.lista_msgs.SetSelection(self.mapa.index(id_))
                return True
        return False

    def _opcoes_da_conversa(self, conv, com_abrir=True, com_detalhes=True):
        """Os itens do menu de contexto de uma conversa: [(rotulo, funcao)].
        Valem na lista principal e nas listas da janela de detalhes."""
        opcoes = []
        if com_abrir:
            opcoes.append(("Abrir", lambda: self._abrir_conversa_de(conv)))
        if conv.tipo == "status":
            # status: so abrir e apagar daqui (nao ha detalhes nem ajustes)
            opcoes.append(("Apagar status...",
                           lambda: self._apagar_conversa(conv)))
            return opcoes
        if com_detalhes:
            opcoes.append(({"grupo": "Detalhes do grupo",
                            "canal": "Detalhes do canal"}.get(
                                conv.tipo, "Detalhes da conversa"),
                           lambda: self._detalhes_da_conversa(conv)))
        if self._tem_comandos_do_robo(conv):
            opcoes.append(("Comandos do robô...",
                           lambda: self._comandos_do_robo(conv)))
        opcoes.append(("Marcar como lida",
                       lambda: self._marcar_conversa_lida(conv)))
        opcoes.append(("Desarquivar" if conv.arquivada else "Arquivar",
                       lambda: self._arquivar_conversa(conv)))
        opcoes.append(("Buscar mensagens que faltam no celular",
                       lambda: self._buscar_mensagens_que_faltam(conv)))
        opcoes.append(("Desafixar" if conv.fixada else "Fixar",
                       lambda: self._fixar_conversa(conv)))
        opcoes.append(("Reativar o som" if conv.silenciada() else "Silenciar",
                       lambda: self._silenciar_conversa(conv)))
        opcoes.append(("Salvar o conteúdo da conversa...",
                       lambda: self._salvar_conversa(conv)))
        opcoes.append((
            "Desligar a transcrição e descrição automáticas"
            if self._ia_auto_ligada(conv.chave) else
            "Ligar a transcrição e descrição automáticas",
            lambda: self._alternar_ia_auto(conv)))
        opcoes.append(("Limpar a conversa (aqui e no celular)",
                       lambda: self._limpar_conversa_do_menu(conv)))
        opcoes.append(("Apagar conversa...",
                       lambda: self._apagar_conversa(conv)))
        if conv.tipo == "privada":
            opcoes.append(("Salvar como contato...",
                           lambda: self._salvar_pessoa(conv)))
            if self._pode_bloquear(conv.conta_id):
                opcoes.append(("Bloquear ou desbloquear...",
                               lambda: self._bloquear_pessoa(conv)))
        if self.cfg.get("depuracao"):
            opcoes.append(("Depurar conversa",
                           lambda: self._depurar_conversa(conv)))
        return opcoes

    def _garantir_conversa(self, conta_id, id_, nome, tipo="privada"):
        """A conversa com esse id; se ainda nao existe, cria uma vazia na
        lista (como ao abrir a conversa de uma pessoa mencionada)."""
        chave = (conta_id, id_)
        conv = self.indice.get(chave)
        if conv is None:
            conv = m.Conversa(
                conta_id, id_, self.banco.nome_de_contato(conta_id, id_)
                or nome or id_, self.contas.servico(conta_id), tipo,
                data=time.time())
            self.indice[chave] = conv
            self._ordenar()
            self._preencher_conversas()
        return conv

    def _abrir_conversa_de(self, conv):
        """Abre a conversa vinda de outra janela (detalhes, membros...)."""
        if self.atual is not None and self.atual != conv.chave:
            self._fechar_conversa()
        self._abrir_conversa(conv)
        self.fala.falar("Conversa com %s." % conv.nome, interromper=True)

    @seguro
    def _ver_chamadas(self):
        """O historico de chamadas guardado (perdidas, recusadas, atendidas),
        das mais novas para as mais antigas, na busca por criterios ja
        pronta; escolher uma abre a conversa na chamada."""
        self._busca_por_criterios(busca_nucleo.Criterios(
            tipos_de_mensagem={"chamada"}), executar=True, guardar=False)

    @seguro
    def _busca_por_criterios(self, criterios=None, executar=False,
                             guardar=True):
        """Abre a busca por criterios nas mensagens guardadas; o resultado
        escolhido abre a conversa na mensagem. `criterios`: recomeca dali
        (e `executar` ja busca); `guardar`: lembra os criterios para a
        proxima vez."""
        contas = [(d["id"], self._nome_da_conta(d))
                  for d in self.cfg.contas()]
        dlg = DialogoBusca(
            self, self.banco, contas, self.trancadas_liberadas,
            criterios if criterios is not None else self._ultima_busca,
            falar=lambda t: self.fala.falar(t, interromper=True))
        achado = None
        try:
            if executar:
                dlg.buscar()
            r = dlg.ShowModal()
            if guardar and getattr(dlg, "criterios", None) is not None:
                self._ultima_busca = dlg.criterios
            if r == wx.ID_OK:
                achado = dlg.escolhido
        finally:
            dlg.Destroy()
        if achado is not None:
            self._ver_na_conversa(achado.mensagem)

    def _contas_com_busca_global(self):
        """[(id, nome)] das contas conectadas cujo servico busca no servidor."""
        achadas = []
        for d in self.cfg.contas():
            p = self.contas.provedor(d["id"]) if self.contas else None
            if p is not None and getattr(p, "suporta_busca_global", False)                     and self.estados.get(d["id"]) == ev.CONECTADA:
                achadas.append((d["id"], self._nome_da_conta(d)))
        return achadas

    def _contas_com_busca_de_canais(self):
        """[(id, nome)] das contas conectadas cujo servico busca canais."""
        achadas = []
        for d in self.cfg.contas():
            p = self.contas.provedor(d["id"]) if self.contas else None
            if p is not None and getattr(p, "suporta_busca_de_canais", False)                     and self.estados.get(d["id"]) == ev.CONECTADA:
                achadas.append((d["id"], self._nome_da_conta(d)))
        return achadas

    @seguro
    def _busca_canais(self):
        """Busca canais no diretorio do WhatsApp, inclusive os que a conta
        ainda nao segue; seguir um deles o poe na lista de conversas."""
        contas = self._contas_com_busca_de_canais()
        if not contas:
            bipe("erro")
            self.fala.falar("Nenhuma conta do WhatsApp conectada para buscar "
                            "canais.", interromper=True)
            return

        def buscar(conta_id, texto, categoria, visao, cursor=""):
            p = self.contas.provedor(conta_id)
            if p is None:
                raise RuntimeError("A conta não está conectada.")
            return p.buscar_canais(texto, categoria, visao, cursor=cursor)

        def seguir(conta_id, canal):
            p = self.contas.provedor(conta_id)
            if p is None:
                return False, "A conta não está conectada."
            return p.seguir_canal_achado(canal)
        def ver(conta_id, canal):
            from aurora_social.nucleo import canais_whatsapp as cw
            p = self.contas.provedor(conta_id)
            if p is None:
                raise RuntimeError("A conta não está conectada.")
            return cw.texto_das_publicacoes(
                canal.nome, p.publicacoes_do_canal(canal))
        dlg = DialogoBuscaDeCanais(
            self, contas, buscar, seguir,
            falar=lambda t: self.fala.falar(t, interromper=True),
            cfg=self.cfg, ver=ver)
        try:
            dlg.ShowModal()
        finally:
            dlg.Destroy()

    @seguro
    def _busca_global(self, estado=None):
        """A busca do aplicativo do Telegram: pessoas, grupos e canais,
        mensagens de todas as conversas e posts publicos. O resultado
        escolhido abre a conversa (na mensagem, quando e uma mensagem)."""
        contas = self._contas_com_busca_global()
        if not contas:
            bipe("erro")
            self.fala.falar("Nenhuma conta do Telegram conectada para buscar.",
                            interromper=True)
            return
        nomes = dict(contas)

        def nome_de_conta(cid):
            return nomes.get(cid, cid)

        def buscar(conta_id, texto, modo, filtro, cursor=None):
            p = self.contas.provedor(conta_id)
            if p is None:
                raise RuntimeError("A conta não está conectada.")
            r = p.buscar_global(texto, modo, filtro, cursor=cursor)
            return (busca_global_nucleo.linhas(
                r, texto, nome_de_conta if len(nomes) > 1 else None),
                r.avisos, r.proximo)

        def entrar(conta_id, conversa_id):
            p = self.contas.provedor(conta_id)
            if p is None:
                return False, "A conta não está conectada."
            return p.entrar_em_conversa(conversa_id)
        dlg = DialogoBuscaGlobal(
            self, contas, buscar, entrar,
            falar=lambda t: self.fala.falar(t, interromper=True))
        escolhido = None
        if estado:
            dlg.restaurar(estado)
        try:
            if dlg.ShowModal() == wx.ID_OK:
                escolhido = dlg.escolhido
                estado = dlg.estado()
        finally:
            dlg.Destroy()
        if escolhido is None:
            return
        tipo, objeto = escolhido
        if tipo == "chat":
            self._abrir_chat_do_servidor(objeto.conversa)
        else:
            self._abrir_achado_do_servidor(objeto)
        if self.atual is not None:
            # Esc nesta conversa volta para os resultados (outro Esc fecha)
            self._busca_global_volta = {"estado": estado, "chave": self.atual}

    def _adotar_conversa_do_servidor(self, conv):
        """A conversa achada pela busca pode nao estar na lista: entra nela e
        no provedor."""
        p = self.contas.provedor(conv.conta_id) if self.contas else None
        if p is not None and hasattr(p, "adotar_conversa"):
            p.adotar_conversa(conv)
        if self.indice.get(conv.chave) is None:
            self.banco.salvar_conversas([conv])
            self.indice[conv.chave] = conv
            self._ordenar()
            self._preencher_conversas()
        return self.indice[conv.chave]

    def _abrir_chat_do_servidor(self, conv):
        """Abre a pessoa, o grupo ou o canal achado pela busca."""
        self._abrir_conversa_de(self._adotar_conversa_do_servidor(conv))

    def _abrir_achado_do_servidor(self, achado):
        """O achado pode ser de uma conversa ou mensagem que ainda nao estao
        guardadas: guarda as duas e abre a conversa na mensagem."""
        x = achado.mensagem
        self._adotar_conversa_do_servidor(achado.conversa)
        if self.banco.mensagem(x.conta_id, x.conversa_id, x.id) is None:
            self.banco.salvar_mensagens([x])
        self._ver_na_conversa(x)

    def _ver_na_conversa(self, x):
        """Abre a conversa da mensagem e leva a selecao ate ela."""
        conv = self.indice.get((x.conta_id, x.conversa_id))
        if conv is None:
            self.fala.falar("Esta conversa não está mais na lista.")
            return
        if self.atual != conv.chave:
            self.banco.salvar_posicao(x.conta_id, x.conversa_id, x.id)
            self._abrir_conversa_de(conv)
        wx.CallLater(900, lambda: self._selecionar_mensagem(x))

    def _selecionar_mensagem(self, x):
        if self.atual != (x.conta_id, x.conversa_id):
            return
        if x.id not in self.mapa:
            o = self.banco.mensagem(x.conta_id, x.conversa_id, x.id)
            if o is None:
                self.fala.falar("Esta mensagem não está mais guardada.")
                return
            self._mesclar(self.atual, [o])
        if self._expor_na_lista(x.id) or x.id not in self.mapa:
            self._preencher_mensagens(x.id)
        if x.id in self.mapa:
            self.selecao_automatica = False
            self.lista_msgs.SetSelection(self.mapa.index(x.id))
            self.lista_msgs.SetFocus()

    def _abrir_endereco(self, url):
        aberto = dialogos.abrir_link(url)
        info = links_externos.interpretar(url)
        log.info("link aberto: %s; o Aurora Social %s",
                 links_externos.resumo_para_log(url),
                 "entende (%s)" % info["acao"] if info else "não entende")
        if aberto == dialogos.PELO_AURORA_SOCIAL:
            return
        if aberto:
            self.fala.falar("Abrindo no navegador.", interromper=True)
        else:
            self.fala.falar("Não consegui abrir o link.", interromper=True)

    def _salvar_copia_de(self, x):
        caminho = self.midias.caminho(x) if self.midias else None
        if not caminho:
            self.fala.falar("Baixe a mídia antes: Abrir baixa e mostra.")
            return
        visualizadores.salvar_copia(self, x, caminho, self.fala)

    @seguro
    def _detalhes_da_conversa(self, conv=None):
        """Detalhes da conversa em foco (ou da dada): pessoa, grupo ou canal,
        com midias, membros, grupos em comum e administracao."""
        conv = conv or self._conversa_em_foco()
        if conv is None:
            self.fala.falar("Nenhuma conversa selecionada.")
            return
        ControleDetalhes(self, conv).abrir()

    def _tem_comandos_do_robo(self, conv):
        """Servico com comandos de robo, em conversa onde se pode escrever."""
        p = self.contas.provedor(conv.conta_id)
        return conv.tipo != "canal" and getattr(p, "COMANDOS_DO_ROBO", False)

    def _barra_na_caixa(self):
        """Barra na caixa vazia: oferece os comandos, se a conversa tiver."""
        conv = self.indice.get(self.atual) if self.atual else None
        log.info("barra: atual=%r conv=%r caixa=%r editando=%r anexos=%d "
                 "config=%r", self.atual, conv is not None and conv.nome,
                 self.caixa.GetValue(), self.editando, len(self.anexos),
                 self.cfg.get("barra_abre_comandos"))
        if conv is None or self.editando is not None or self.anexos or \
                self.caixa.GetValue() not in ("", "/") or \
                not self.cfg.get("barra_abre_comandos") or \
                not self._tem_comandos_do_robo(conv):
            log.info("barra: condição travou, a lista não abre")
            return
        self._comandos_do_robo(conv, barra=True)

    def _comandos_do_robo(self, conv=None, barra=False):
        """Pergunta ao servico os comandos do robo da conversa em foco e
        mostra a lista para escolher. `barra`: pedido pela barra digitada, que
        nao fala nada quando nao ha comandos e sai da caixa ao escolher."""
        conv = conv or self._conversa_em_foco()
        if conv is None:
            self.fala.falar("Nenhuma conversa selecionada.")
            return
        if not self._tem_comandos_do_robo(conv):
            self.fala.falar("Esta conversa não tem comandos de robô.")
            return
        p = self.contas.provedor(conv.conta_id)

        def trabalho():
            try:
                comandos = p.comandos_do_robo(conv.id)
            except Exception:
                log.exception("ler os comandos do robô")
                comandos = None
            wx.CallAfter(self._mostrar_comandos_do_robo, conv, comandos, barra)
        threading.Thread(target=trabalho, daemon=True,
                         name="comandos-do-robo").start()

    @seguro
    def _mostrar_comandos_do_robo(self, conv, comandos, barra=False):
        if comandos is None:
            if not barra:
                self.fala.falar("O serviço não respondeu. Tente de novo.")
            return
        menu, msg_teclado = comandos["menu"], self._teclado_do_robo(conv)
        linhas = []
        if menu:
            linhas.append((("menu", menu["url"]), "Botão de menu: %s (abre no "
                           "navegador)" % menu["texto"]))
        if msg_teclado is not None:
            linhas += [(("teclado", a), "Teclado: %s" % a["rotulo"])
                       for a in m.extras_de(msg_teclado)["acoes"]
                       if a.get("tipo") == "robo_texto"]
        linhas += [(("comando", texto),
                    "%s: %s" % (texto, descricao) if descricao else texto)
                   for texto, descricao in comandos["comandos"]]
        if comandos["privacidade"]:
            linhas.append((("link", comandos["privacidade"]),
                           "Política de privacidade do robô"))
        if not linhas:
            if not barra:
                self.fala.falar("Esta conversa não tem comandos de robô.")
            return
        escolhido = self._escolher_da_lista(
            "Comandos do robô", "O que usar em %s:" % conv.nome, linhas, None)
        if not escolhido:
            return
        tipo, valor = escolhido
        if barra and self.caixa.GetValue() == "/":
            self.caixa.Clear()
        if tipo == "comando":
            self._enviar_comando_do_robo(conv, valor)
        elif tipo == "teclado":
            if self.atual != conv.chave:
                self._abrir_conversa_de(conv)
            self._tocar_acao(msg_teclado, valor)
        elif tipo == "menu":
            self._abrir_web_do_robo(conv.conta_id, conv.id, valor, menu=True,
                                    nome=conv.nome)
        else:
            webbrowser.open(valor)

    def _teclado_do_robo(self, conv, olhar=30):
        """A mensagem mais nova com teclado de respostas, entre as ultimas da
        conversa (None se nao ha ou se o robo o escondeu depois). Com a conversa
        ainda nao aberta, olha no banco."""
        recentes = self.cache.get(conv.chave) or self.banco.mensagens(
            conv.conta_id, conv.id, olhar)
        for x in reversed(recentes[-olhar:]):
            tipos = {a.get("tipo") for a in m.extras_de(x)["acoes"]}
            if "robo_ocultar_teclado" in tipos:
                return None
            if not x.minha and "robo_texto" in tipos:
                return x
        return None

    def _abrir_web_do_robo(self, conta_id, conversa_id, url, robo="",
                           menu=False, nome=""):
        """Pede ao servico o endereco do aplicativo web do robo e o abre na
        janela propria."""
        p = self.contas.provedor(conta_id)
        self._pedir_app_do_robo(
            p, conversa_id, nome,
            lambda: p.link_web_do_robo(conversa_id, url, robo, menu))

    def _pedir_app_do_robo(self, prov, conversa_id, nome, pedir):
        """`pedir()` devolve o endereco; roda fora da janela."""
        self.fala.falar("Abrindo o aplicativo...", interromper=True)

        def trabalho():
            try:
                link = pedir()
            except Exception:
                log.exception("abrir o aplicativo do robô")
                link = ""
            wx.CallAfter(self._app_do_robo_pronto, prov, conversa_id, nome,
                         link)
        threading.Thread(target=trabalho, daemon=True,
                         name="web-do-robo").start()

    @seguro
    def _app_do_robo_pronto(self, prov, conversa_id, nome, link):
        if not link:
            bipe("erro")
            self.fala.falar("Não consegui abrir o aplicativo do robô.")
            return
        from aurora_social.interface import app_do_robo
        if not app_do_robo.disponivel():
            webbrowser.open(link)
            self.fala.falar("Este Windows não tem o componente WebView2: "
                            "abrindo no navegador.", interromper=True)
            return
        app_do_robo.JanelaAppDoRobo(
            self, nome or "Aplicativo do robô", link,
            _ServicoDoApp(self, prov, conversa_id), dialogos.abrir_link,
            lambda t: self.fala.falar(t, interromper=True)).Show()

    def _abrir_formulario_de_pagamento(self, prov, conversa_id, formulario,
                                       fim):
        """O formulario do provedor de pagamento, na janela propria: os dados
        do cartao ficam com o provedor, e o que volta ja vem protegido."""
        from aurora_social.interface import app_do_robo
        if not app_do_robo.disponivel():
            bipe("erro")
            self.fala.falar("Este Windows não tem o componente WebView2, "
                            "necessário para este pagamento.", interromper=True)
            fim("failed")
            return
        app_do_robo.JanelaAppDoRobo(
            self, "Pagamento: %s" % formulario["titulo"], formulario["url"],
            _ServicoDoApp(self, prov, conversa_id), dialogos.abrir_link,
            lambda t: self.fala.falar(t, interromper=True),
            ao_pagamento=lambda c: robos.credenciais_do_formulario(
                self, prov, formulario, c, fim)).Show()

    # -------------------------------------- links do Telegram e do WhatsApp
    def abrir_links_recebidos(self):
        """Abre o que o Windows entregou: links clicados fora do Aurora Social."""
        self._links_esperando += links_recebidos.retirar()
        self._tentativas_de_link = 0
        self._tentar_links_esperando()

    @seguro
    def _tentar_links_esperando(self):
        """As contas ainda podem estar conectando logo depois de abrir."""
        restantes = []
        for url in self._links_esperando:
            info = links_externos.interpretar(url)
            if info is None:
                self.fala.falar("O Aurora Social não sabe abrir este link.")
            elif not self._abrir_link_por_dentro(url, de_fora=True):
                restantes.append(url)
        self._links_esperando = restantes
        if not restantes:
            return
        self._tentativas_de_link += 1
        if self._tentativas_de_link <= 20:
            wx.CallLater(1500, self._tentar_links_esperando)
        else:
            self._links_esperando = []
            bipe("erro")
            self.fala.falar("Não abri o link: nenhuma conta do serviço está "
                            "conectada.", interromper=True)

    def _contas_do_servico(self, servico):
        return [(d["id"], d.get("nome") or d.get("telefone") or d["id"])
                for d in self.cfg.contas() if d.get("servico") == servico
                and self.estados.get(d["id"]) == ev.CONECTADA
                and self.contas.provedor(d["id"]) is not None]

    def _abrir_link_por_dentro(self, url, de_fora=False):
        """Abre o link pelo Aurora Social. False se nao e um link dele ou se nao ha
        conta conectada do servico (dentro do programa, ai vai para o navegador;
        de fora, tenta de novo daqui a pouco)."""
        info = links_externos.interpretar(url)
        if info is None:
            return False
        contas = self._contas_do_servico(info["servico"])
        if not contas:
            log.info("link %s: nenhuma conta conectada do serviço; vai para "
                     "o navegador", info["servico"])
            return False
        if info["acao"] == "chamada":
            # so com a caixa das chamadas por link marcada e a DLL pronta;
            # senao o link segue para o navegador, como antes
            contas = [c for c in contas if getattr(
                self.contas.provedor(c[0]), "suporta_chamada_por_link",
                False)]
            if not contas:
                return False
        conta_id = contas[0][0]
        if len(contas) > 1:
            conta_id = self._escolher_da_lista(
                "Qual conta", "Abrir o link em qual conta?", contas,
                contas[0][0])
            if conta_id is None:
                return True
        prov = self.contas.provedor(conta_id)
        if info["acao"] == "chamada":
            self._confirmar_chamada_por_link(
                conta_id, prov, info["codigo"], info["video"])
        elif info["acao"] == "entrar":
            self._entrar_no_grupo(None, info["convite"], prov)
        elif info["acao"] == "telefone":
            self._abrir_link_de_telefone(conta_id, info)
        else:
            self._abrir_usuario_do_link(conta_id, prov, info, de_fora)
        return True

    def _abrir_usuario_do_link(self, conta_id, prov, info, de_fora):
        """Resolve o @usuario do link fora da janela e abre a conversa."""
        if info is None:
            return

        def trabalho():
            motivo = ""
            try:
                achado = prov.resolver_usuario(info["usuario"])
            except Exception as e:
                log.warning("resolver o @ de um link falhou: %s",
                            type(e).__name__)
                achado, motivo = None, motivo_de_nao_achar(e)
            wx.CallAfter(self._link_de_usuario_pronto, conta_id, prov,
                         info, achado, de_fora, motivo)
        threading.Thread(target=trabalho, daemon=True,
                         name="link-usuario").start()

    def _abrir_conversa_do_link(self, conta_id, conversa_id, nome, texto,
                                tipo="privada"):
        """Abre a conversa e deixa o texto do link na caixa, sem enviar."""
        conv = self._garantir_conversa(conta_id, conversa_id, nome, tipo)
        self._abrir_conversa_de(conv)
        if texto and not self.caixa.GetValue().strip():
            self.caixa.SetValue(texto)
            self._mostrar_caixa()
        return conv

    def _abrir_link_de_telefone(self, conta_id, info):
        from aurora_social.nucleo import nova_mensagem as nm
        achado = self._resolver_destino(conta_id, "+" + info["telefone"], nm)
        if achado is None:
            bipe("erro")
            self.fala.falar(
                "Este número não está no WhatsApp."
                if info["servico"] == "whatsapp" else
                "Não achei este número no Telegram. Só acho números que "
                "estão nos seus contatos.", interromper=True)
            return
        self._abrir_conversa_do_link(conta_id, achado[0], achado[1],
                                     info["texto"])

    @seguro
    def _link_de_usuario_pronto(self, conta_id, prov, info, achado, de_fora,
                                motivo=""):
        log.info("link de @usuário: %s", "achei" if achado else "não achei")
        if achado is None:
            bipe("erro")
            self.fala.falar("Não encontrei @%s no Telegram.%s" % (
                info["usuario"], (" " + motivo) if motivo else ""),
                interromper=True)
            return
        if achado["tipo"] != "privada" and \
                (conta_id, achado["id"]) not in self.indice:
            self._entrar_no_grupo(None, {
                "tipo": "entrar", "modo": "publico", "usuario": info["usuario"],
                "rotulo": "Entrar"}, prov)
            return
        self._abrir_conversa_do_link(conta_id, achado["id"], achado["nome"],
                                     info["texto"], achado["tipo"])
        log.info("link de @usuário: tipo %s, robô %s, start %s",
                 achado["tipo"], "sim" if achado["robo"] else "não",
                 "sim" if info["start"] is not None else "não")
        if not achado["robo"]:
            return
        nome = achado["nome"]
        if info["start"] is None and info["startapp"] is None and \
                not info["app"] and self._robo_sem_conversa(conta_id,
                                                            achado["id"]):
            # robo que nunca foi iniciado: ele so responde depois do /start
            if wx.MessageBox(
                    "Você ainda não conversou com %s. Iniciar o robô agora "
                    "(envia o /start)?" % nome, NOME,
                    wx.YES_NO | wx.ICON_QUESTION, self) == wx.YES:
                threading.Thread(
                    target=prov.iniciar_robo, args=(achado["id"], ""),
                    daemon=True, name="iniciar-robo").start()
            return
        if info["startapp"] is not None or info["app"]:
            if de_fora and wx.MessageBox(
                    "Um link pede para abrir o aplicativo de %s. Abrir?" % nome,
                    NOME, wx.YES_NO | wx.ICON_QUESTION, self) != wx.YES:
                return
            self._pedir_app_do_robo(
                prov, achado["id"], nome, lambda: prov.link_app_do_robo(
                    achado["id"], info["app"], info["startapp"] or ""))
        elif info["start"] is not None and wx.MessageBox(
                "Iniciar o robô %s com o pedido deste link?" % nome, NOME,
                wx.YES_NO | wx.ICON_QUESTION, self) == wx.YES:
            threading.Thread(
                target=prov.iniciar_robo, args=(achado["id"], info["start"]),
                daemon=True, name="iniciar-robo").start()

    def _robo_sem_conversa(self, conta_id, conversa_id):
        """Nao ha nenhuma mensagem guardada nem em memoria da conversa."""
        chave = (conta_id, conversa_id)
        return not self.cache.get(chave) and not self.banco.mensagens(
            conta_id, conversa_id, 1)

    def _enviar_comando_do_robo(self, conv, comando):
        """Abre a conversa e envia o comando como uma mensagem digitada. Nao
        passa por cima do que a pessoa esta escrevendo."""
        if self.atual != conv.chave:
            self._abrir_conversa_de(conv)
        if self.caixa.GetValue().strip() or self.editando is not None \
                or self.anexos:
            bipe("erro")
            self.fala.falar("Envie ou apague o que está na caixa de mensagem "
                            "antes de usar um comando.", interromper=True)
            return
        self.caixa.SetValue(comando)
        self._enviar_texto()

    def _menu_conversa(self, evt):
        """Menu de contexto da lista de conversas (botao direito ou tecla
        Menu): age sobre a conversa selecionada, nao sobre a aberta."""
        lista = self.lista_conv
        pos = evt.GetPosition()
        if pos != wx.DefaultPosition:
            k = lista.HitTest(lista.ScreenToClient(pos))
            if k != wx.NOT_FOUND and k != lista.GetSelection():
                lista.SetSelection(k)
        conv = self._conversa_selecionada()
        if conv is None or not self._liberar_para_conversa(conv):
            return
        if self.modo_conv and self._marcadas_conv():
            self._menu_em_massa(lista, pos, self._opcoes_em_massa_conv())
            return
        opcoes = self._opcoes_da_conversa(conv)
        menu = wx.Menu()
        for rotulo, tratador in opcoes:
            it = menu.Append(wx.ID_ANY, rotulo)
            self.Bind(wx.EVT_MENU, seguro(lambda e, t=tratador: t()), it)
        if pos == wx.DefaultPosition:
            lista.PopupMenu(menu, wx.Point(20, 20))
        else:
            lista.PopupMenu(menu, lista.ScreenToClient(pos))
        menu.Destroy()

    def _menu_mensagem(self, evt):
        if self._mensagem_selecionada() is None:
            return
        if self.modo_msg and self._marcadas_msg():
            self._menu_em_massa(self.lista_msgs, evt.GetPosition(),
                                self._opcoes_em_massa_msg())
            return
        menu = wx.Menu()
        sel = self._mensagem_selecionada()
        opcoes = [("Responder", self._responder),
                  ("Reagir...", self._reagir)]
        if self._pode_editar(sel):
            opcoes.append(("Editar mensagem", self._editar_mensagem))
        if self._pode_responder_em_particular(sel):
            opcoes.append(("Responder em particular",
                           self._responder_em_particular))
        if self._pode_ver_comentarios(sel):
            opcoes.append(("Ver os comentários do post", self._ver_comentarios))
        opcoes += [(rotulo, lambda t=tipo, v=valor: self._copiar_conteudo(
            sel, t, v)) for tipo, rotulo, valor in m.conteudos_copiaveis(
                sel, MAX_BOTOES_LINK)]
        if self._pode_recompartilhar(sel):
            opcoes.append(("Recompartilhar o status...",
                           self._recompartilhar_status))
        opcoes += [("Copiar a transcrição ou descrição",
                    lambda: self._ia_ver(self._mensagem_selecionada())),
                   ("Transcrever o áudio ou descrever a mídia",
                    self._transcrever_descrever)]
        opcoes += [("Encaminhar...", self._encaminhar),
                   ("Detalhes", self._detalhes),
                   ("Apagar mensagem...", self._apagar_mensagem)]
        opcoes.insert(0, ("Desfavoritar" if m.extras_de(sel)["favorita"]
                          else "Favoritar", self._favoritar_mensagem))
        prov_fixar = self.contas.provedor(sel.conta_id) if self.contas else None
        pode_fixar = False
        try:
            pode_fixar = (prov_fixar is not None
                          and getattr(prov_fixar, "PODE_FIXAR", False)
                          and prov_fixar.pode_fixar_no_canal(
                              sel.conversa_id))
        except Exception:
            pode_fixar = False
        if pode_fixar:
            opcoes.insert(1, ("Desafixar" if m.fixada_agora(sel) else "Fixar",
                              self._fixar_mensagem))
        if not sel.minha and sel.remetente:
            opcoes.append(("Salvar quem enviou como contato...",
                           self._salvar_autor))
        if self._filtro_autor is not None:
            opcoes.append(("Mostrar todas as mensagens",
                           self._limpar_filtro_autor))
        elif self._pode_filtrar_autor(sel):
            opcoes.append(("Filtrar mensagens deste participante"
                           if not sel.minha else "Filtrar minhas mensagens",
                           self._filtrar_por_autor))
        if self._pode_silenciar(sel):
            opcoes.append(("Silenciar participante",
                           self._silenciar_participante))
        if self._mensagem_selecionada().resposta_a:
            opcoes.insert(1, ("Ir para a mensagem respondida",
                              self._ir_para_respondida))
        if self._thread is not None:
            opcoes.insert(0, ("Fechar a thread e voltar ao grupo",
                              self._fechar_thread))
        elif sel.id in self._respostas_das_raizes:
            opcoes.insert(0, ("Abrir a thread (%s)" % self._plural(
                self._respostas_das_raizes[sel.id], "resposta", "respostas"),
                self._abrir_thread_selecionada))
        # transcrever/descrever e o primeiro item do menu; depois, abrir ou
        # reproduzir a midia (o Enter pode estar configurado para a IA)
        opcoes[0:0] = self._opcoes_ia(sel) + self._opcoes_midia(sel)
        if self._pode_reenviar(sel):
            opcoes.insert(0, ("Tentar enviar de novo", self._reenviar))
        for rotulo, tratador in opcoes:
            it = menu.Append(wx.ID_ANY, rotulo)
            self.Bind(wx.EVT_MENU, seguro(lambda e, t=tratador: t()), it)
        pos = evt.GetPosition()
        if pos == wx.DefaultPosition:
            self.lista_msgs.PopupMenu(menu, wx.Point(20, 20))
        else:
            self.lista_msgs.PopupMenu(menu,
                                      self.lista_msgs.ScreenToClient(pos))
        menu.Destroy()

    # ================================================================ envio
    def _postar_status(self):
        """Janela para publicar um status (WhatsApp) ou uma historia
        (Telegram) na conta escolhida."""
        contas = []
        for dados in self.cfg.contas():
            p = self.contas.provedor(dados["id"]) if self.contas else None
            if p is not None and getattr(p, "PODE_PUBLICAR_STATUS", False) \
                    and self.estados.get(dados["id"]) == ev.CONECTADA:
                servico = self.contas.servico(dados["id"])
                contas.append((dados["id"], "%s, %s" % (
                    dados.get("nome") or dados.get("telefone") or dados["id"],
                    m.SERVICOS.get(servico, servico)), servico))
        if not contas:
            bipe("erro")
            self.fala.falar("Nenhuma conta conectada publica status.",
                            interromper=True)
            return
        dlg = DialogoPublicarStatus(self, contas, self._escolher_midia_status,
                                    self.atalhos.efetivo("inserir_emoji"),
                                    self.fala, self._gravar_voz_do_status,
                                    self._escolher_mencoes_do_status)
        try:
            if dlg.ShowModal() != wx.ID_OK or dlg.resultado is None:
                return
            r = dlg.resultado
        finally:
            dlg.Destroy()
        p = self.contas.provedor(r["conta_id"])
        if p is None:
            return
        if r.get("mencoes"):
            p.publicar_status(r["texto"], r["anexo"], r["publico"],
                              mencoes=r["mencoes"])
        else:
            p.publicar_status(r["texto"], r["anexo"], r["publico"])
        self.fala.falar("Publicando. Aviso quando terminar.",
                        interromper=True)

    def _escolher_midia_status(self, pai):
        return dialogos.escolher_arquivo(
            pai, self.cfg.get("pasta_anexos") or "")

    def _escolher_mencoes_do_status(self, pai, conta_id, atuais):
        """Pessoas a mencionar: [(id, nome)], ou None se a pessoa cancelar."""
        from aurora_social.interface import encaminhar as je
        pessoas = [d for d in enc.destinos(
            list(self.indice.values()), self.banco.contatos(),
            lambda c: c == conta_id, trancadas=self.trancadas_liberadas)
            if d[3] == "privada"]
        dlg = je.DialogoEncaminhar(
            pai, pessoas, lambda d: d[2], "", titulo="Mencionar no status",
            instrucao="Digite para buscar e marque com Espaço até %d pessoas. "
                      "Elas podem ver este status e recebem um aviso." %
                      ps_nucleo.LIMITE_MENCOES,
            rotulo_ok="&Mencionar", minimo=0,
            limite=ps_nucleo.LIMITE_MENCOES,
            marcados={(conta_id, c) for c, _ in atuais})
        try:
            if dlg.ShowModal() != wx.ID_OK:
                return None
            return [(d[1], d[2]) for d in dlg.escolhidos()]
        finally:
            dlg.Destroy()

    def _gravar_voz_do_status(self, pai):
        """A voz do novo status, gravada do microfone; o caminho ou None."""
        pasta = config.pasta_temporaria()
        gravacao = dialogos.gravar_voz(
            pai, lambda: self._novo_gravador(
                pasta, MICROFONE, SEGUNDOS_VOZ_NO_STATUS, estereo=False),
            "Gravar a voz do status",
            "Fale perto do microfone, por até %d segundos. Aperte Enter em "
            "Gravar para começar. Gravando, Enter para e Pausar faz uma pausa; "
            "depois você pode ouvir, gravar de novo ou usar a gravação. Esc "
            "descarta." % SEGUNDOS_VOZ_NO_STATUS, self.fala,
            falar_preparando=self.cfg.get("falar_voz_preparando"))
        return gravacao.caminho if gravacao is not None else None

    def _pode_recompartilhar(self, x):
        conv = self.indice.get((x.conta_id, x.conversa_id))
        prov = self.contas.provedor(x.conta_id) if self.contas else None
        return conv is not None and conv.tipo == "status" and not x.minha \
            and getattr(prov, "PODE_RECOMPARTILHAR_STATUS", False)

    @seguro
    def _recompartilhar_status(self):
        """Publica como status meu o status selecionado de outra pessoa,
        depois de perguntar: quem me ve passa a ver o conteudo dela."""
        x = self._mensagem_selecionada()
        if x is None or not self._pode_recompartilhar(x):
            bipe("erro")
            self.fala.falar("Selecione o status de alguém, numa conta do "
                            "WhatsApp, para recompartilhar.", interromper=True)
            return
        if self.estados.get(x.conta_id) != ev.CONECTADA:
            bipe("erro")
            self.fala.falar("A conta não está conectada.", interromper=True)
            return
        item, motivo = enc.preparar(x, self._caminho_da_midia)
        anexo = None
        if item is not None and item.tipo == "arquivo":
            if item.tipo_midia not in (m.FOTO, m.VIDEO, m.VOZ, m.AUDIO):
                motivo = "só dá para recompartilhar texto, foto, vídeo ou voz"
            else:
                try:
                    anexo = envio.preparar(item.caminho,
                                           voz=item.tipo_midia == m.VOZ,
                                           nome=item.nome_arquivo)
                except envio.ErroEnvio as e:
                    motivo = str(e)
        if item is None or (item.tipo == "arquivo" and anexo is None):
            bipe("erro")
            self.fala.falar("Não dá para recompartilhar: %s." % motivo,
                            interromper=True)
            return
        r = wx.MessageBox(
            "Publicar este status de %s como um status seu? Quem vê os seus "
            "status vai ver o conteúdo." % (x.autor or "outra pessoa"),
            "Recompartilhar o status",
            wx.YES_NO | wx.NO_DEFAULT | wx.ICON_QUESTION, self)
        if r != wx.YES:
            return
        self.contas.provedor(x.conta_id).recompartilhar_status(item.texto,
                                                               anexo)
        self.fala.falar("Recompartilhando. Aviso quando terminar.",
                        interromper=True)

    def _conversa_de_status(self):
        conv = self.indice.get(self.atual) if self.atual else None
        return conv is not None and conv.tipo == "status"

    def _responder_ao_status(self):
        """Na conversa de status, o texto da caixa responde em particular ao
        status selecionado."""
        x = self._mensagem_selecionada()
        texto = self.caixa.GetValue().strip()
        prov = self.contas.provedor(x.conta_id) if x is not None else None
        if x is None or x.minha or prov is None:
            bipe("erro")
            self.fala.falar("Selecione o status de alguém para responder.",
                            interromper=True)
            return
        if not texto:
            bipe("erro")
            return
        if self.estados.get(x.conta_id) != ev.CONECTADA:
            bipe("erro")
            self.fala.falar("A conta não está conectada. A resposta não foi "
                            "enviada.", interromper=True)
            return
        prov.responder_status(x, texto)
        self.caixa.Clear()
        self.fala.falar("Resposta enviada a %s." % (x.autor or "quem postou"),
                        interromper=True)

    def _enviar_texto(self):
        if self.atual is None:
            bipe("erro")
            self.fala.falar(TEXTO_SEM_CONVERSA)
            return
        if self._somente_leitura():
            return
        if self._conversa_de_status():
            self._responder_ao_status()
            return
        if self.editando is not None:
            self._salvar_edicao()
            return
        if self.anexos:
            self._enviar_anexos()
            return
        texto = self.caixa.GetValue().strip()
        if not texto:
            bipe("erro")
            return
        if not self._checar_antes_de_enviar(texto):
            return
        texto = self.caixa.GetValue().strip()
        destino = self._chave_do_envio()
        if destino is None:
            return                # nao escolheu a conta: nada foi enviado
        conta_id, conversa_id = destino
        p = self.contas.provedor(conta_id)
        if p is None or self.estados.get(conta_id) != ev.CONECTADA:
            bipe("erro")
            desativada = hasattr(self.contas, "esta_ativa") and \
                not self.contas.esta_ativa(conta_id)
            self.fala.falar(
                "A conta está desativada. A mensagem não foi enviada. Ative "
                "a conta em Ferramentas, Gerenciar contas." if desativada else
                "A conta não está conectada. A mensagem não foi enviada.",
                interromper=True)
            return
        resposta = self.resposta_a.id if self.resposta_a else ""
        partes = [texto]
        if getattr(p, "servico", "") == "telegram" and \
                self.cfg.get("telegram_texto_longo") == "dividir":
            partes = dividir_texto(texto, LIMITE_DE_TEXTO["telegram"])
        locais = []
        for parte in partes:
            self.locais += 1
            # sempre no fim, mesmo se o relogio do PC estiver atras do
            # servidor
            ultima = max((x.data for x in self._mensagens_atuais()),
                         default=0)
            if locais:
                ultima = max(ultima, locais[-1].data)
            local = m.Mensagem(
                conta_id, conversa_id, "local-%d" % self.locais, minha=True,
                data=max(time.time(), ultima + 0.001), texto=parte,
                estado=m.ENVIANDO, resposta_a=resposta if not locais else "")
            locais.append(local)
            self._mesclar(self.atual, [local])
        self.caixa.Clear()
        if self.resposta_a is not None:
            self.resposta_a = None
            self._rotular_caixa()
        # a selecao fica na mensagem em que a pessoa estava
        self._preencher_mensagens()
        self.caixa.SetFocus()
        mencoes, self.mencoes = self.mencoes, []
        for k, parte in enumerate(partes):
            p.enviar_texto(conversa_id, parte, resposta if k == 0 else "",
                           (mencoes or None) if len(partes) == 1 else None)
        if len(partes) > 1:
            self.fala.falar("Texto longo: enviando em %d mensagens."
                            % len(partes), interromper=True)
        log.info("texto enviado para a fila (%d caracteres, %d mensagens)",
                 len(texto), len(partes))

    def _tirar_local(self, chave, texto, tipo=m.TEXTO, nome=""):
        """Troca a mensagem 'enviando' pela confirmada pelo servico."""
        lista = self.cache.get(self._canon(chave), [])
        achada = self._local_enviando(lista, texto, tipo, nome)
        if achada is not None:
            lista.remove(achada)
            self._anexos_locais.pop(achada.id, None)
        bipe("enviada")             # curto e discreto: a cada envio
        if achada is not None and achada.tipo != m.TEXTO:
            # varios arquivos: a fala vem uma vez, quando a fila acaba
            self._lotes.setdefault(chave, [0, 0])[0] += 1
            if self._midias_enviando(chave):
                return
            ok, erro = self._lotes.pop(chave)
            if erro:
                self.fala.falar(self._resumo_do_lote(ok, erro),
                                interromper=True)
                return
            if ok > 1:
                if self.cfg.get("confirmar_envio"):
                    self.fala.falar(self._resumo_do_lote(ok, 0))
                return
        if self.cfg.get("confirmar_envio"):
            self.fala.falar("Enviada.")

    def _midias_enviando(self, chave):
        """Ainda ha arquivo seu sendo enviado nesta conversa?"""
        return any(x.id.startswith("local-") and x.estado == m.ENVIANDO and
                   x.tipo != m.TEXTO
                   for x in self.cache.get(self._canon(chave), []))

    @staticmethod
    def _resumo_do_lote(ok, erro):
        """"14 enviadas e 17 com erro." ao fim de uma fila de arquivos."""
        partes = []
        if ok:
            partes.append("%d enviada%s" % (ok, "" if ok == 1 else "s"))
        if erro:
            partes.append("%d com erro" % erro)
        return " e ".join(partes) + "."

    @staticmethod
    def _local_enviando(lista, texto, tipo, nome=""):
        """A mensagem local 'enviando' que o servico acabou de confirmar (ou
        que falhou): do mesmo tipo; numa midia, serve outro tipo de midia,
        porque o servico pode classificar de outro jeito. Com varios
        arquivos de uma vez (todos sem legenda), o nome do arquivo decide
        qual e: sem isso a falha de um aparecia no lugar de outro."""
        locais = [x for x in lista if x.id.startswith("local-") and
                  x.estado == m.ENVIANDO and x.texto == texto]
        if nome:
            mesmos = [x for x in locais if x.nome_arquivo == nome]
            if mesmos:
                locais = mesmos
        for x in locais:
            if x.tipo == tipo:
                return x
        if tipo != m.TEXTO:
            for x in locais:
                if x.tipo != m.TEXTO:
                    return x
        return None

    # ====================================================== anexos e voz
    ESPERA_DA_ESCOLHA_DE_CONTA_S = 20

    def _chave_do_envio(self):
        """(conta_id, conversa_id) por onde sai o que a pessoa escreve. Na
        conversa juntada com a de outra conta (mesma pessoa): resposta sai
        pela conta que recebeu a mensagem respondida; mensagem nova, quando a
        conversa tem mensagens de mais de uma conta, pergunta por qual conta
        enviar (a escolha vale por alguns segundos, para um envio que passa
        por duas etapas, como anexar um arquivo, nao perguntar duas vezes).
        None se a pessoa desistiu."""
        if self.atual not in self._irmas:
            return self.atual
        if self.resposta_a is not None:
            return (self.resposta_a.conta_id, self.resposta_a.conversa_id)
        juntas = set(self._chaves_juntas(self.atual))
        mensagens = [x for x in self.cache.get(self.atual, [])
                     if (x.conta_id, x.conversa_id) in juntas and
                     not x.id.startswith("local-")]
        com_mensagens = {(x.conta_id, x.conversa_id) for x in mensagens}
        if len(com_mensagens) <= 1:
            return next(iter(com_mensagens), self.atual)
        recente = self._conta_do_envio
        if (recente is not None and recente[0] == self.atual and
                time.monotonic() - recente[2]
                < self.ESPERA_DA_ESCOLHA_DE_CONTA_S):
            return recente[1]
        recebidas = [x for x in mensagens if not x.minha] or mensagens
        padrao = (recebidas[-1].conta_id, recebidas[-1].conversa_id)
        chaves = sorted(com_mensagens)
        nomes = [self._nome_da_conta_por_id(c[0]) or c[0] for c in chaves]
        dlg = wx.SingleChoiceDialog(
            self, "Esta conversa tem mensagens de mais de uma das suas "
            "contas. Por qual conta enviar?", "Enviar por qual conta",
            nomes)
        try:
            dlg.SetSelection(chaves.index(padrao))
            if dlg.ShowModal() != wx.ID_OK:
                self.fala.falar("Envio cancelado.", interromper=True)
                return None
            escolhida = chaves[dlg.GetSelection()]
        finally:
            dlg.Destroy()
        self._conta_do_envio = (self.atual, escolhida, time.monotonic())
        self.fala.falar("Enviando pela conta %s." % nomes[
            chaves.index(escolhida)], interromper=True)
        return escolhida

    def _destino_do_envio(self):
        """(conta_id, conversa_id, provedor) se da para enviar agora; senao
        avisa a pessoa e devolve None."""
        if self.atual is None:
            bipe("erro")
            self.fala.falar(TEXTO_SEM_CONVERSA)
            return None
        if self._somente_leitura():
            return None
        destino = self._chave_do_envio()
        if destino is None:
            return None
        conta_id, conversa_id = destino
        p = self.contas.provedor(conta_id)
        if p is None or self.estados.get(conta_id) != ev.CONECTADA:
            bipe("erro")
            self.fala.falar("A conta não está conectada. Nada foi enviado.",
                            interromper=True)
            return None
        return conta_id, conversa_id, p

    def _so_texto_no_status(self):
        """Em status so se responde com texto; avisa e devolve True."""
        if self._conversa_de_status():
            bipe("erro")
            self.fala.falar("Num status só dá para responder com texto.",
                            interromper=True)
            return True
        return False

    def _anexar_arquivo(self):
        if self._so_texto_no_status():
            return
        if self._destino_do_envio() is None:
            return
        caminhos = dialogos.escolher_arquivos(
            self, self.cfg.get("pasta_anexos") or "")
        if not caminhos:
            return
        self.cfg.set("pasta_anexos", os.path.dirname(caminhos[0]))
        if len(caminhos) == 1:
            self._enviar_arquivo(caminhos[0], como_documento=True)
            return
        # varios: o texto da caixa vira legenda so do primeiro; uma resposta
        # em andamento vale para todos e sai no fim
        enviados = 0
        for k, caminho in enumerate(caminhos):
            try:
                anexo = envio.preparar(caminho, como_documento=True)
            except envio.ErroEnvio as e:
                bipe("erro")
                self.fala.falar("%s: %s" % (os.path.basename(caminho), e),
                                interromper=True)
                continue
            if self._enviar_anexo(anexo, com_legenda=(enviados == 0),
                                  limpar_resposta=False):
                enviados += 1
        if self.resposta_a is not None:
            self.resposta_a = None
            self._rotular_caixa()
        if enviados > 1:
            self.fala.falar("%d arquivos enviados para a fila." % enviados)

    def _novo_gravador(self, pasta, origem, maximo_segundos, estereo=True):
        """O Gravador com as opcoes da pessoa: estereo do microfone e do som
        do computador, kbps em mono e em estereo, e o volume. `estereo`
        falso (a voz do status, que e sempre mensagem de voz) grava mono."""
        return Gravador(
            pasta, origem, maximo_segundos=maximo_segundos,
            estereo_microfone=estereo and bool(
                self.cfg.get("gravar_microfone_estereo")),
            estereo_som=estereo and bool(
                self.cfg.get("gravar_som_estereo")),
            kbps=(int(self.cfg.get("qualidade_gravacao_mono") or 64),
                  int(self.cfg.get("qualidade_gravacao_estereo") or 128)),
            ganho=int(self.cfg.get("volume_gravacao") or 100) / 100.0)

    def _gravar_rapido(self, origem):
        """O atalho de gravar: o primeiro aperto comeca a gravar e o
        seguinte para e ja envia a nota de voz, sem janela. Esc descarta."""
        if self._gravacao_rapida is not None:
            self._terminar_gravacao_rapida(enviar=True)
            return
        if self._so_texto_no_status():
            return
        if self._destino_do_envio() is None:
            return
        g = self._novo_gravador(config.pasta_temporaria(), origem, 3600)
        bipe("gravando")
        time.sleep(0.4)     # o bipe nao pode entrar na gravacao
        try:
            g.iniciar()
        except ErroGravacao as e:
            bipe("erro")
            self.fala.falar(str(e), interromper=True)
            return
        self._gravacao_rapida = {"gravador": g, "origem": origem}
        self.SetStatusText("Gravando...")
        self._tick_titulo_gravacao()
        self._timer_titulo_gravacao.Start(500)
        # sem anuncio falado: o bipe de "gravando" ja avisa, e a fala poderia
        # entrar na gravacao do som do computador
        if origem == SOM_E_MICROFONE and not g.microfone_disponivel:
            self.fala.falar("Não achei um microfone: gravando só o som do "
                            "computador.", interromper=True)

    def _pausar_gravacao_rapida(self):
        """Pausa ou continua a gravacao feita por atalho. O trecho da pausa
        nao entra na gravacao."""
        est = self._gravacao_rapida
        if est is None:
            self.fala.falar("Nenhuma gravação em andamento.",
                            interromper=True)
            return
        g = est["gravador"]
        if g.pausado:
            bipe("gravando")
            time.sleep(0.4)         # o bipe nao pode entrar na gravacao
            g.continuar()
            self.SetStatusText("Gravando...")
            self._tick_titulo_gravacao()
            self.fala.falar("Gravando de novo.", interromper=True)
        else:
            g.pausar()
            bipe("gravacao_parada")
            self.SetStatusText("Gravação pausada")
            self._tick_titulo_gravacao()
            self.fala.falar("Gravação pausada em %s." % formatar_tempo(
                g.decorrido), interromper=True)

    @seguro
    def _tick_titulo_gravacao(self, _e=None):
        """Tempo da gravacao rapida (sem janela) no titulo da janela principal."""
        est = self._gravacao_rapida
        if est is None:
            return
        g = est["gravador"]
        self._tempo_gravacao_titulo = (int(g.decorrido),
                                       bool(getattr(g, "pausado", False)))
        self._atualizar_titulo()

    @seguro
    def _ao_tempo_da_gravacao(self, tempo):
        """A janela de gravacao avisa o tempo; so entra no titulo principal
        enquanto ela estiver oculta (com a janela aberta, o tempo esta nela)."""
        dlg = getattr(self, "_dlg_gravacao", None)
        if tempo is None or dlg is None or not hasattr(dlg, "IsShown") or \
                dlg.IsShown():
            tempo = None
        if tempo is not None:
            try:
                segundos, pausada = tempo
                tempo = (int(segundos), bool(pausada))
            except (TypeError, ValueError):
                tempo = None
        self._tempo_gravacao_titulo = tempo
        self._atualizar_titulo()

    def _falar_tempo_da_gravacao(self):
        """Atalho para saber ha quanto tempo a gravacao rola: vale para a
        gravacao por atalho e para a janela de gravacao (a fala da janela
        mesma ja mostra o tempo, mas o atalho funciona sem olhar a tela)."""
        est = self._gravacao_rapida
        if est is not None:
            g = est["gravador"]
            tempo = (g.decorrido, bool(getattr(g, "pausado", False)))
        else:
            dlg = getattr(self, "_dlg_gravacao", None)
            tempo = None
            if dlg is not None:
                try:
                    tempo = dlg.tempo_de_gravacao()
                except Exception:       # janela ja fechada enquanto apertou
                    pass
        if tempo is None:
            self.fala.falar("Nenhuma gravação de áudio em andamento.",
                            interromper=True)
            return
        segundos, pausada = tempo
        if pausada:
            self.fala.falar("Gravação pausada em %s." % formatar_tempo(
                segundos), interromper=True)
        else:
            self.fala.falar("Gravando há %s." % formatar_tempo(segundos),
                            interromper=True)

    def _descartar_gravacao_rapida(self):
        if self._gravacao_rapida is None:
            self.fala.falar("Nenhuma gravação em andamento.",
                            interromper=True)
            return
        self._terminar_gravacao_rapida(enviar=False)

    def _terminar_gravacao_rapida(self, enviar):
        """Para a gravacao do atalho: envia como nota de voz ou descarta."""
        est, self._gravacao_rapida = self._gravacao_rapida, None
        self._timer_titulo_gravacao.Stop()
        self._tempo_gravacao_titulo = None
        self._atualizar_titulo()
        if est is None:
            return
        g = est["gravador"]
        self.SetStatusText("")
        if not enviar:
            g.cancelar()
            bipe("erro")
            self.fala.falar("Gravação descartada.", interromper=True)
            return
        chave = self.atual
        if g.decorrido < LONGA_PARA_CODIFICAR_NA_HORA:
            try:
                gravacao = g.parar()
            except ErroGravacao as e:
                bipe("erro")
                self.fala.falar(str(e), interromper=True)
                return
            self._gravacao_rapida_pronta(est["origem"], chave, gravacao)
            return
        # gravacao longa: converter para Ogg/Opus leva alguns segundos; e
        # feito em segundo plano e a voz sai sozinha quando termina
        bipe("gravacao_parada")
        if self.cfg.get("falar_voz_preparando"):
            self.fala.falar("Preparando a gravação de %s..." % formatar_tempo(
                g.decorrido), interromper=True)

        def depois(gravacao, erro):
            if erro is not None:
                bipe("erro")
                self.fala.falar(str(erro), interromper=True)
                return
            self._gravacao_rapida_pronta(est["origem"], chave, gravacao,
                                         com_bipe=False)
        parar_em_segundo_plano(g, depois)

    @seguro
    def _gravacao_rapida_pronta(self, origem, chave, gravacao, com_bipe=True):
        """A gravacao do atalho esta convertida: envia como nota de voz."""
        if com_bipe:
            bipe("gravacao_parada")
        log.info("gravação rápida (%s) de %.0fs pronta para enviar",
                 origem, gravacao.segundos)
        if gravacao.silenciosa:
            self.fala.falar("Atenção: a gravação saiu quase em silêncio.",
                            interromper=True)
        if self.atual != chave and chave is not None:
            # a pessoa mudou de conversa enquanto a voz era preparada: ela
            # vai para a conversa onde a gravacao foi parada
            conv = self.indice.get(chave)
            if conv is not None:
                self._abrir_conversa_de(conv)
        # estereo (M4A) e mensagem de voz no WhatsApp; no Telegram, audio
        self._enviar_arquivo(gravacao.caminho, temporario=True,
                             voz=gravacao.como_voz_em(self._servico_do_envio()))

    def _gravar(self, origem):
        if self._so_texto_no_status():
            return
        aberta = getattr(self, "_dlg_gravacao", None)
        if aberta is not None:
            try:
                aberta.IsShown()
            except RuntimeError:
                aberta = self._dlg_gravacao = None
        if aberta is not None:
            self._reexibir(aberta)
            self.fala.falar("Já há uma gravação aberta.", interromper=True)
            return
        if self._destino_do_envio() is None:
            return
        pasta = config.pasta_temporaria()
        if origem == MICROFONE:
            titulo = "Gravar nota de voz do microfone"
            instrucao = ("Fale perto do microfone. Aperte Enter em Gravar "
                         "para começar. Gravando, Enter para e Pausar faz "
                         "uma pausa; depois você pode ouvir, gravar de novo "
                         "ou enviar. Esc descarta.")
        else:
            titulo = "Gravar o som do computador"
            instrucao = ("Vai ser gravado tudo o que o computador tocar, "
                         "inclusive a voz do leitor de tela, se ele falar, "
                         "e também o seu microfone, se a caixa estiver "
                         "marcada (dá para ligar e desligar durante a "
                         "gravação). Aperte Enter em Gravar para começar. "
                         "Gravando, Enter para e Pausar faz uma pausa; "
                         "depois você pode ouvir, gravar de novo ou enviar. "
                         "Esc descarta.")
        if origem == SOM_INTERNO:
            origem_gravada = SOM_E_MICROFONE
            microfone = bool(self.cfg.get("gravar_som_com_microfone"))
        else:
            origem_gravada, microfone = origem, None
        # A janela da gravacao nao trava o programa e tem o botao Ocultar:
        # a pessoa segue usando o Aurora Social enquanto grava. A gravacao vai
        # para a conversa em que comecou.
        chave = self.atual
        self._dlg_gravacao = dialogos.gravar_voz(
            self, lambda: self._novo_gravador(pasta, origem_gravada, 3600),
            titulo, instrucao, self.fala, microfone=microfone,
            ao_terminar=lambda g: self._gravacao_pronta(origem, chave, g),
            falar_preparando=self.cfg.get("falar_voz_preparando"),
            ao_tempo=self._ao_tempo_da_gravacao,
            ocultar=lambda d: self._ocultar_janela(d, "Janela da gravação"))

    @seguro
    def _gravacao_pronta(self, origem, chave, gravacao):
        """A janela da gravacao terminou: `gravacao` e None se foi
        descartada."""
        self._dlg_gravacao = None
        if gravacao is None:
            return
        log.info("gravação (%s) de %.0fs pronta para enviar%s", origem,
                 gravacao.segundos, " (estéreo, M4A)"
                 if gravacao.estereo else "")
        if self.atual != chave:
            conv = self.indice.get(chave)
            if conv is None:
                bipe("erro")
                self.fala.falar("A conversa da gravação não existe mais. A "
                                "gravação foi descartada.", interromper=True)
                try:
                    os.remove(gravacao.caminho)
                except OSError:
                    pass
                return
            self._abrir_conversa_de(conv)      # diz "Conversa com ..."
        self._enviar_arquivo(gravacao.caminho, temporario=True,
                             voz=gravacao.como_voz_em(self._servico_do_envio()))

    def _servico_do_envio(self):
        """"whatsapp" ou "telegram", da conversa que vai receber o envio."""
        destino = self._destino_do_envio()
        return getattr(destino[2], "servico", "") if destino else ""

    def _enviar_arquivo(self, caminho, voz=False, temporario=False,
                        como_documento=False):
        if self._destino_do_envio() is None:
            return
        try:
            anexo = envio.preparar(caminho, voz=voz, temporario=temporario,
                                   como_documento=como_documento)
        except envio.ErroEnvio as e:
            bipe("erro")
            self.fala.falar(str(e), interromper=True)
            return
        self._enviar_anexo(anexo)

    def _aceita_legenda(self, tipo):
        """Voz e audio levam legenda no Telegram; no WhatsApp nao (o texto
        vai depois, como mensagem)."""
        if tipo not in (m.VOZ, m.AUDIO):
            return True
        return self._servico_do_envio() == "telegram"

    def _legenda_longa_demais(self, legenda):
        """No Telegram a legenda de um arquivo vai ate 1024 caracteres (a
        mensagem de texto, 4096). Passou: avisa e nao envia, para o texto
        nao se perder."""
        limite = LIMITE_DE_LEGENDA.get(self._servico_do_envio(), 0)
        if not limite or len(legenda) <= limite:
            return False
        bipe("erro")
        self.fala.falar(
            "A legenda tem %d caracteres e o limite do Telegram é %d. "
            "Encurte o texto e envie de novo." % (len(legenda), limite),
            interromper=True)
        return True

    def _enviar_anexo(self, anexo, com_legenda=True, limpar_resposta=True):
        """Manda um anexo ja preparado; o texto da caixa vai de legenda (menos
        em audio e voz, que nao tem), a nao ser que `com_legenda` seja falso.
        Com uma resposta em andamento, a midia cita a mensagem respondida;
        `limpar_resposta` falso deixa a resposta para o proximo envio."""
        destino = self._destino_do_envio()
        if destino is None:
            return False
        conta_id, conversa_id, p = destino
        legenda = "" if not (com_legenda and self._aceita_legenda(
            anexo.tipo)) else self.caixa.GetValue().strip()
        if self._legenda_longa_demais(legenda):
            return False
        resposta = self.resposta_a.id if self.resposta_a is not None else ""
        self.locais += 1
        ultima = max((x.data for x in self._mensagens_atuais()), default=0)
        local = m.Mensagem(conta_id, conversa_id, "local-%d" % self.locais,
                           minha=True, data=max(time.time(), ultima + 0.001),
                           texto=legenda, tipo=anexo.tipo,
                           segundos=anexo.segundos, nome_arquivo=anexo.nome,
                           tamanho=anexo.tamanho, estado=m.ENVIANDO,
                           resposta_a=resposta)
        self._mesclar(self.atual, [local])
        if legenda:
            self.caixa.Clear()
        self._preencher_mensagens()
        if anexo.tipo != m.VOZ or self.cfg.get("falar_voz_enviada"):
            texto = "Enviando %s, %s." % (m.NOMES_TIPOS[anexo.tipo],
                                          m.tamanho_legivel(anexo.tamanho))
            if anexo.aviso:
                texto += " " + anexo.aviso
            if resposta:
                texto += " Como resposta."
            self.fala.falar(texto, interromper=True)
        mencoes = self.mencoes if legenda else []
        if legenda:
            self.mencoes = []
        self._anexos_locais[local.id] = (anexo, legenda, resposta,
                                         mencoes or None)
        self._mandar_anexo(p, conversa_id, local.id)
        if resposta and limpar_resposta:
            self.resposta_a = None
            self._rotular_caixa()
        log.info("arquivo (%s, %d bytes) enviado para a fila", anexo.tipo,
                 anexo.tamanho)
        return True

    def _mandar_anexo(self, p, conversa_id, local_id):
        anexo, legenda, resposta, mencoes = self._anexos_locais[local_id]
        if resposta or mencoes:
            p.enviar_arquivo(conversa_id, anexo, legenda, resposta, mencoes)
        else:
            p.enviar_arquivo(conversa_id, anexo, legenda)

    def _pode_reenviar(self, x):
        return x is not None and x.estado == m.FALHOU and             x.id in self._anexos_locais

    def _reenviar(self, x=None):
        """Midia que falhou: manda o mesmo arquivo de novo, do mesmo jeito
        (legenda, resposta, mencoes). Relato do Valmir (03/11/2026): uma voz
        que o Telegram recusou por falha dele so podia ser gravada de novo."""
        x = x or self._mensagem_selecionada()
        if not self._pode_reenviar(x):
            return
        anexo = self._anexos_locais[x.id][0]
        if not os.path.isfile(anexo.caminho):
            bipe("erro")
            self.fala.falar("O arquivo desta mensagem não existe mais. "
                            "Anexe ou grave de novo.", interromper=True)
            return
        p = self.contas.provedor(x.conta_id) if self.contas else None
        if p is None or self.estados.get(x.conta_id) != ev.CONECTADA:
            bipe("erro")
            self.fala.falar("A conta não está conectada.", interromper=True)
            return
        x.estado = m.ENVIANDO
        if (x.conta_id, x.conversa_id) == self.atual:
            self._preencher_mensagens()
        self.fala.falar("Enviando de novo.", interromper=True)
        log.info("envio de %s repetido a pedido", anexo.tipo)
        self._mandar_anexo(p, x.conversa_id, x.id)

    # ======================================================== colar midia
    def _ao_colar(self, evt):
        """Control V na caixa: arquivos ou imagem viram anexos que esperam o
        Enter; texto cola normalmente."""
        if self.atual is None:
            evt.Skip()
            return
        colagem.colar(evt, self.fala, self.anexos, self._rotular_caixa,
                      tecla=self._tecla_de_enviar())

    def _descartar_anexos(self, falar=False):
        if not self.anexos:
            return
        colagem.descartar(self.anexos)
        self._rotular_caixa()
        if falar:
            self.fala.falar("Mídia colada removida.")

    def _enviar_anexos(self):
        """Enter com midias coladas: o texto da caixa e a legenda da primeira
        que aceita legenda; se nenhuma aceita (so audio e voz), vai depois
        como mensagem de texto."""
        if self._destino_do_envio() is None:
            return
        if any(self._aceita_legenda(a.tipo) for a in self.anexos) and \
                self._legenda_longa_demais(self.caixa.GetValue().strip()):
            return
        anexos, self.anexos = self.anexos, []
        self._rotular_caixa()
        legenda_usada = False
        for a in anexos:
            aceita = self._aceita_legenda(a.tipo) and not legenda_usada
            tinha = bool(self.caixa.GetValue().strip())
            if self._enviar_anexo(a, com_legenda=aceita,
                                  limpar_resposta=False) and aceita and tinha:
                legenda_usada = True
        if not legenda_usada and self.caixa.GetValue().strip():
            self._enviar_texto()
        elif self.resposta_a is not None:
            self.resposta_a = None
            self._rotular_caixa()
        self.caixa.SetFocus()

    # =============================================================== midias
    def _abrir_midia(self, abrir=True, x=None):
        if x is None:
            x = self._mensagem_selecionada()
        if x is None or self.midias is None:
            return
        if x.tipo not in armazem.BAIXAVEIS:
            self.fala.falar("Esta mensagem não tem mídia.")
            return
        if x.id.startswith("local-"):
            return
        if m.extras_de(x)["apagada"]:
            bipe("erro")
            self.fala.falar("Esta mensagem foi apagada pelo autor.",
                            interromper=True)
            return
        if self.banco.foi_limpa(x.conta_id, x.conversa_id, x.id):
            bipe("erro")
            self.fala.falar(TEXTO_LIMPA, interromper=True)
            return
        caminho = self.midias.caminho(x)
        if caminho:
            if abrir:
                self._mostrar_midia(x, caminho)
            else:
                self.fala.falar("Esta mídia já está baixada.")
            return
        limite = int(self.cfg.get("midias_confirmar_mb") or 0) * 1048576
        if x.tamanho and x.tamanho > limite:
            r = wx.MessageBox(
                "Esta mídia tem %s. Baixar mesmo?" % m.tamanho_legivel(
                    x.tamanho), NOME, wx.YES_NO | wx.ICON_QUESTION, self)
            if r != wx.YES:
                return
        self.abrindo = x.chave
        self.progresso_midias[x.chave] = 0
        self._atualizar_titulo()
        self.abrindo_abrir = abrir
        self.progresso_falado = 0
        self.midias.baixar(x)
        tam = (", " + m.tamanho_legivel(x.tamanho)) if x.tamanho else ""
        self.fala.falar("Baixando %s%s. Esc cancela." % (
            m.NOMES_TIPOS.get(x.tipo, "mídia"), tam), interromper=True)

    def _cancelar_download(self):
        if self.abrindo is not None and self.midias is not None and \
                self.midias.baixando(self.abrindo):
            self.midias.cancelar(self.abrindo)
            self.fala.falar("Cancelando o download.", interromper=True)
            return True
        return False

    def _tocar_sem_janela(self, x, caminho):
        """Enter em audio sem janela: toca ao fundo. Enter de novo na mesma
        mensagem pausa e continua; Esc para. False se o formato exige a
        janela (que usa o player do Windows)."""
        if self.audio is not None and self.audio[0] == x.chave and \
                not self.audio[1].terminou:
            motor = self.audio[1]
            motor.alternar()
            self.fala.falar("Tocando" if motor.tocando else "Pausado",
                            interromper=True)
            self._atualizar_botoes()
            return True
        self._parar_audio(falar=False)
        try:
            motor = Reprodutor(caminho)
        except FormatoNaoSuportado:
            return False
        motor.velocidade = self._velocidade()
        motor.volume = self._volume() / 100.0
        motor.tocar()
        self.audio = (x.chave, motor)
        self._marcar_ouvida(x)
        proximo = self._proximo_chave == x.chave
        self._proximo_chave = None
        self._seq_tocados = self._seq_tocados + 1 if proximo else 0
        rotulo_vel = "" if motor.velocidade == 1.0 else vel.rotulo(
            motor.velocidade)
        if proximo:
            # dentro da sequencia vale o que a pessoa escolheu falar
            texto = m.anuncio_sequencia(
                x, rotulo_vel,
                proximo=bool(self.cfg.get("seq_falar_proximo")),
                tipo=bool(self.cfg.get("seq_falar_tipo")),
                quem=bool(self.cfg.get("seq_falar_quem")),
                duracao=bool(self.cfg.get("seq_falar_duracao")),
                mostrar_velocidade=bool(self.cfg.get("seq_falar_velocidade")))
        else:
            texto = m.anuncio_reproducao(
                x, rotulo_vel, False,
                detalhado=bool(self.cfg.get("falar_quem_toca")))
        if texto:
            self.fala.falar(texto, interromper=True)
        wx.CallLater(500, self._vigiar_audio, motor)
        self._atualizar_botoes()
        return True

    def _marcar_ouvida(self, x):
        """Guarda que esta voz ou audio recebido ja foi tocado: a linha da
        mensagem passa a dizer 'ouvida' ao andar pela lista."""
        if x.minha or x.tipo not in (m.VOZ, m.AUDIO) or \
                m.extras_de(x)["ouvida"]:
            return
        m.atualizar_extras(x, ouvida=True)
        try:
            self.banco.salvar_mensagens([x])
        except Exception:
            log.exception("erro ao guardar que o áudio foi ouvido")
        prov = self.contas.provedor(x.conta_id) if self.contas else None
        if prov is not None:
            try:
                prov.marcar_ouvida(x)      # a marca tambem vai ao celular
            except Exception:
                log.exception("erro ao avisar que o áudio foi ouvido")
        if (x.conta_id, x.conversa_id) == self.atual:
            # a linha passa a dizer "ouvida", mas so depois que a selecao sair
            # dela: mudar o item em foco faz o NVDA lê-lo por cima do audio
            self._preencher_mensagens(
                adiar=x.id if x.id == self._chave_selecionada() else None)

    def _ao_selecionar(self, evt):
        self._atualizar_botoes()
        self._aplicar_texto_adiado()

    def _aplicar_texto_adiado(self, forcar=False):
        """O item antigo (que deixou de estar selecionado) recebe o texto
        novo, mas so quando a lista nao esta em foco: SetString no ListBox do
        Windows tira e poe o item de volta, e o JAWS, ao descer com a seta
        logo depois de ouvir uma voz, falava de novo a janela e a posicao do
        item. Com a lista em foco o texto espera o foco sair (forcar) ou a
        proxima atualizacao normal da lista."""
        if not self._texto_adiado:
            return
        if not forcar and self.FindFocus() is self.lista_msgs:
            return
        self._texto_adiado = False
        self._preencher_mensagens()

    def _ao_sair_da_lista(self, evt):
        if evt is not None:
            evt.Skip()
        self._aplicar_texto_adiado(forcar=True)

    def _vigiar_audio(self, motor):
        """Libera o dispositivo de som quando o audio acaba."""
        if self.audio is None or self.audio[1] is not motor:
            return
        if motor.terminou:
            chave = self.audio[0]
            self._parar_audio(falar=False)
            modo = self.cfg.get("audio_sequencia")
            if modo in ("sim", "bloco"):
                if not self._tocar_proximo_audio(
                        chave, so_seguidos=modo == "bloco"):
                    self._fim_da_sequencia()
            return
        wx.CallLater(500, self._vigiar_audio, motor)

    def _tocar_proximo_audio(self, chave, so_seguidos=False):
        """Acabou um audio: segue para o proximo audio ou voz da conversa
        (baixando antes, se preciso). Nao mexe na selecao da lista.
        so_seguidos: para na primeira mensagem que nao for audio, em vez de
        pular ate o proximo audio. Devolve False se nao havia proximo."""
        # so o que a lista mostra: o participante silenciado nao toca
        # nem quebra a sequencia de quem esta seguida
        lista = [x for x in self.cache.get((chave[0], chave[1]), [])
                 if x.chave == chave or not self._escondida(x)]
        achou = False
        for x in lista:
            if achou and so_seguidos and (
                    x.tipo not in (m.VOZ, m.AUDIO)
                    or x.id.startswith("local-")):
                return False
            if achou and x.tipo in (m.VOZ, m.AUDIO) and \
                    not x.id.startswith("local-") and \
                    not m.extras_de(x)["apagada"]:
                # o "Próximo áudio" vai junto do anuncio de quem fala, em
                # _tocar_sem_janela: falar os dois separados cortava o
                # primeiro (cada fala interrompe a anterior)
                self._proximo_chave = x.chave
                self._acompanhar_audio(x)
                self._abrir_midia(x=x)
                return True
            if x.chave == chave:
                achou = True
        return False

    def _acompanhar_audio(self, x):
        """Opcao "o cursor acompanha": passa a selecao da lista de mensagens
        para o audio que vai tocar, sem mexer no foco."""
        if not self.cfg.get("seq_acompanhar") or self.atual != (
                x.conta_id, x.conversa_id) or x.id not in self.mapa:
            return
        self.selecao_automatica = False
        self.lista_msgs.SetSelection(self.mapa.index(x.id))

    def _fim_da_sequencia(self):
        """O ultimo audio acabou e nao ha outro: avisa, se a pessoa quer e
        se a sequencia teve mais de um audio."""
        tocados, self._seq_tocados = self._seq_tocados, 0
        if tocados and self.cfg.get("seq_falar_fim"):
            self.fala.falar("Fim da sequência.", interromper=True)

    def _pular_audio(self, segundos):
        """Volta ou avanca o audio que toca ao fundo (sem a janela do
        player, que tem as proprias setas) e fala em que ponto ficou."""
        if self.audio is None or self.audio[1].terminou:
            self.fala.falar("Nenhum áudio tocando.", interromper=True)
            return
        motor = self.audio[1]
        try:
            motor.avancar(segundos)
            if self.cfg.get("falar_pulo_audio"):
                self.fala.falar("%s de %s" % (
                    formatar_tempo(motor.posicao),
                    formatar_tempo(motor.duracao)), interromper=True)
        except Exception:
            log.exception("erro ao pular no áudio")

    def _parar_audio(self, falar=True):
        if self.audio is None:
            return False
        motor = self.audio[1]
        self.audio = None
        try:
            motor.fechar()
        except Exception:
            log.exception("erro ao parar o áudio")
        if falar:
            self.fala.falar("Áudio parado.", interromper=True)
        try:
            self._atualizar_botoes()     # o botao volta a "Reproduzir"
        except Exception:
            log.exception("erro ao atualizar os botões da mídia")
        return True

    def _mostrar_midia(self, x, caminho):
        if visualizadores.escolher(x.tipo, caminho) == visualizadores.AUDIO \
                and self.cfg.get("audio_janela") == "sem" and \
                self._tocar_sem_janela(x, caminho):
            return
        if x.tipo in (m.VOZ, m.AUDIO):
            self._marcar_ouvida(x)
        conv = self.indice.get((x.conta_id, x.conversa_id))
        visualizadores.abrir(self, x, caminho, self.fala,
                             conv.nome if conv else "", cfg=self.cfg)

    def _salvar_midia(self):
        x = self._mensagem_selecionada()
        if x is None or self.midias is None or \
                x.tipo not in armazem.BAIXAVEIS or m.extras_de(x)["apagada"]:
            return
        caminho = self.midias.caminho(x)
        if not caminho:
            self.fala.falar("Baixe a mídia antes, com Control B.")
            return
        visualizadores.salvar_copia(self, x, caminho, self.fala)

    # ------------------------------------------------ velocidade do audio
    def _passo_velocidade(self):
        return vel.passo_valido(self.cfg.get("audio_passo_velocidade"))

    def _velocidade(self):
        return vel.ajustar(self.cfg.get("audio_velocidade"),
                           self._passo_velocidade())

    def _aplicar_velocidade(self, valor):
        self.cfg.set("audio_velocidade", valor)
        if self.audio is not None:
            self.audio[1].velocidade = valor
        # um instante depois: o atalho de menu faz o foco passar por uma janela
        # de menu e voltar, e o leitor (JAWS) corta a fala que ja estava saindo
        texto = "Velocidade %s" % vel.rotulo(valor)
        wx.CallLater(150, lambda: self.fala.falar(texto, interromper=True))

    def _mudar_velocidade(self, direcao):
        self._aplicar_velocidade(vel.proxima(
            self._velocidade(), self._passo_velocidade(), direcao))

    def _volume(self):
        """0 e um volume valido (mudo), entao nao usar `or 100` aqui."""
        valor = self.cfg.get("volume_reproducao")
        return 100 if valor is None else int(valor)

    def _mudar_volume(self, delta):
        """Muda o volume de 5 em 5%, entre 0 e 100. Vale para o audio que ja
        toca e fica guardado para as proximas mensagens e players."""
        novo = max(0, min(100, self._volume() + delta))
        self.cfg.set("volume_reproducao", novo)
        if self.audio is not None:
            self.audio[1].volume = novo / 100.0
        texto = "Volume %d%%" % novo
        wx.CallLater(150, lambda: self.fala.falar(texto, interromper=True))

    def _escolher_velocidade(self):
        valores = vel.valores(self._passo_velocidade())
        dlg = wx.SingleChoiceDialog(
            self, "Velocidade de reprodução dos áudios e mensagens de voz.",
            "Velocidade do áudio", [vel.rotulo(v) for v in valores])
        try:
            dlg.SetSelection(valores.index(self._velocidade()))
        except ValueError:
            pass
        try:
            if dlg.ShowModal() != wx.ID_OK:
                return
            escolhida = valores[dlg.GetSelection()]
        finally:
            dlg.Destroy()
        self._aplicar_velocidade(escolhida)

    def _escolher_passo(self):
        """Muda o passo e leva a velocidade ao valor mais proximo que ele
        permite (de 0,25 em 0,25, de 0,5 em 0,5 ou de 1 em 1)."""
        antes = self._passo_velocidade()
        self._escolher_opcao("audio_passo_velocidade")
        depois = self._passo_velocidade()
        if depois == antes:
            return
        atual = self._velocidade()
        if atual != self.cfg.get("audio_velocidade"):
            self._aplicar_velocidade(atual)

    def _mudar_baixar(self, valor):
        self.cfg.set("midias_baixar", valor)
        nomes = dict(next(o for o in config.OPCOES
                          if o.chave == "midias_baixar").escolhas)
        self.fala.falar("Mídias: " + nomes[valor])

    def _escolher_opcao(self, chave):
        o = next(o for o in config.OPCOES if o.chave == chave)
        atual = self.cfg.get(chave)
        dlg = wx.SingleChoiceDialog(self, o.descricao, o.rotulo,
                                    [r for _, r in o.escolhas])
        try:
            dlg.SetSelection([v for v, _ in o.escolhas].index(atual))
        except ValueError:
            pass
        try:
            if dlg.ShowModal() != wx.ID_OK:
                return
            valor = o.escolhas[dlg.GetSelection()][0]
        finally:
            dlg.Destroy()
        self.cfg.set(chave, valor)
        self.fala.falar("%s: %s" % (o.rotulo, o.escolhas[
            [v for v, _ in o.escolhas].index(valor)][1]))

    def _limpar_midias(self):
        from aurora_social.interface import limpeza
        contas = [(d["id"], d.get("nome") or d["id"])
                  for d in self.cfg.contas()]
        conversas = sorted(((c.conta_id, c.id, c.nome)
                            for c in self.indice.values()),
                           key=lambda c: c[2].lower())
        pode = any(self._pode_no_celular(d["id"]) for d in self.cfg.contas())
        dlg = limpeza.DialogoLimpeza(
            self, self.banco, contas, conversas,
            lambda t: self.fala.falar(t, interromper=True),
            self._ao_limpar,
            no_celular=self._opcao_do_celular() if pode else None)
        try:
            dlg.ShowModal()
        finally:
            dlg.Destroy()

    def _limpar_conversa_com_opcoes(self, conv, dono=None):
        """A janela de limpeza ja filtrada nesta conversa (botao dos
        detalhes). Devolve True se algo foi apagado. `dono`: o dialogo dos
        detalhes, que esta aberto por baixo."""
        from aurora_social.interface import limpeza as ui_limpeza
        feito = []
        dlg = ui_limpeza.DialogoLimpeza(
            dono or self, self.banco, [], [],
            lambda t: self.fala.falar(t, interromper=True),
            lambda sel: (feito.append(sel), self._ao_limpar(sel)),
            so_a_conversa=(conv.conta_id, conv.id, conv.nome),
            no_celular=self._opcao_do_celular()
            if self._pode_no_celular(conv.conta_id) else None)
        try:
            dlg.ShowModal()
        finally:
            dlg.Destroy()
        return bool(feito)

    def _opcao_do_celular(self):
        return self._lembrar_celular, self._limpeza_no_celular

    def _limpeza_no_celular(self, selecao):
        """Manda a exclusao das mensagens limpas; devolve o que dizer. Conta
        sem como apagar la (Telegram, desconectada) fica so com a limpeza."""
        enviadas = 0
        for conta, itens in limpeza.para_o_celular(selecao).items():
            if self._pode_no_celular(conta):
                enviadas += self.contas.provedor(
                    conta).apagar_varias_mensagens(itens)
        if not enviadas:
            return "Nada foi enviado ao celular."
        return ("No celular, %d saem aos poucos, em segundo plano. Se o "
                "Aurora Social fechar antes, ele continua na próxima abertura."
                % enviadas)

    def _ao_limpar(self, selecao):
        """Depois de limpar mensagens: tira da memoria o que saiu do banco."""
        if selecao.o_que != "mensagens":
            return
        self._tirar_da_memoria({(c, v, i) for c, v, i, *_ in selecao.itens})

    def _apagar_expiradas(self, repetir=True):
        """Mensagens temporarias cujo prazo acabou: apaga daqui (e a midia),
        se a opcao estiver ligada; confere a cada minuto e ao abrir."""
        try:
            if self.cfg.get("temporarias_apagar_aqui"):
                chaves = self.banco.mensagens_expiradas()
                if chaves:
                    limpeza.apagar_mensagens(self.banco, chaves)
                    self._tirar_da_memoria({tuple(k) for k in chaves})
                    log.info("mensagens temporárias vencidas apagadas: %d",
                             len(chaves))
        except Exception:
            log.exception("erro ao apagar mensagens temporárias vencidas")
        finally:
            if repetir:
                wx.CallLater(60000, self._apagar_expiradas)

    def _tirar_da_memoria(self, chaves):
        """Tira as mensagens (conta, conversa, id) do cache e da lista."""
        conversas = {(c, v) for c, v, _ in chaves}
        for chave, lista in list(self.cache.items()):
            if chave in conversas:
                self.cache[chave] = [x for x in lista if (
                    x.conta_id, x.conversa_id, x.id) not in chaves]
        # so a conversa aberta e redesenhada, e so se perdeu mensagem
        if self.atual and self.atual in conversas:
            self._preencher_mensagens()
        # a prévia de quem perdeu mensagem volta a ser a última que sobrou
        mudou = [self._refazer_previa(c) for c in conversas]
        if any(mudou):
            self._refazer_lista_logo()

    def _espaco_midias(self):
        """Janela com o espaço das mídias baixadas (Esc ou Fechar fecha), em
        vez de só falar: a fala passava depressa demais. Traz conversas,
        mensagens de texto e mídias, no total e por tipo."""
        texto = limpeza.resumo_de_espaco(self.banco, len(self.indice))
        dialogos.mostrar_mensagem(self, "Espaço usado pelas mídias", texto,
                                  self._copiar_texto)

    def _ev_progresso_sincronia(self, e):
        if e.interrompida:
            self.sincronia.pop(e.conta_id, None)
            self.interrompidas[e.conta_id] = e.percentual
            servico = m.SERVICOS.get(self.contas.servico(e.conta_id), "") \
                if self.contas else ""
            texto = ("%s: a sincronia do histórico foi interrompida em %d%%. "
                     "O Aurora Social está tentando reconectar." %
                     (servico, e.percentual))
            self.SetStatusText(texto)
            self.fala.falar(texto, interromper=True)
            self._atualizar_titulo()
            wx.CallAfter(self._oferecer_historico_de_novo, e.conta_id,
                         e.percentual)
            return
        self.interrompidas.pop(e.conta_id, None)
        if e.percentual >= 100:
            self.sincronia.pop(e.conta_id, None)
        else:
            self.sincronia[e.conta_id] = (e.percentual, time.time())
            wx.CallLater(91000, self._atualizar_titulo)
        self._atualizar_titulo()

    @seguro
    def _oferecer_historico_de_novo(self, conta_id, percentual):
        if self.contas is None or self.contas.provedor(conta_id) is None:
            return
        r = wx.MessageBox(
            "A sincronia do histórico da conta %s parou em %d%% porque a "
            "conexão caiu. O WhatsApp só envia o histórico uma vez, logo "
            "depois do pareamento. Para receber o resto, é preciso "
            "conectar a conta de novo (as conversas já guardadas "
            "continuam). Quer conectar de novo agora?"
            % (self.contas.nome(conta_id), percentual), NOME,
            wx.YES_NO | wx.NO_DEFAULT | wx.ICON_QUESTION, self)
        if r == wx.YES:
            self._parear_whatsapp_de_novo(conta_id)

    def _barra_de_transferencia(self, chave, pct, titulo, cancelar=None):
        """A janela com barra de progresso de um download pedido ou de um
        envio grande: so abre se a transferencia passa de um segundo (as
        rapidas nao tomam o foco). Devolve True se a barra esta aberta (a
        fala do avanco fica quieta, o NVDA toca os bipes da barra)."""
        if not self.cfg.get("barra_de_progresso"):
            return False
        agora = time.monotonic()
        inicio = self._inicio_progresso.setdefault(chave, agora)
        barra = self._barras.get(chave)
        if barra is None:
            if agora - inicio < 1.0 or pct >= 90:
                return False
            barra = JanelaDeProgresso(self, titulo, titulo,
                                      ao_cancelar=cancelar)
            self._barras[chave] = barra
            barra.mostrar()
        barra.atualizar(pct)
        return True

    def _fechar_barra_de_transferencia(self, chave):
        self._inicio_progresso.pop(chave, None)
        barra = self._barras.pop(chave, None)
        if barra is not None:
            barra.fechar()

    def _ev_progresso_midia(self, e):
        chave = (e.conta_id, e.conversa_id, e.mensagem_id)
        if self.progresso_midias.get(chave) != e.percentual:
            self.progresso_midias[chave] = e.percentual
            self._atualizar_titulo()
        if chave != self.abrindo:
            return
        if self._barra_de_transferencia(
                ("baixando",) + chave, e.percentual, "Baixando mídia",
                self._cancelar_download):
            self.SetStatusText("Baixando mídia: %d%%" % e.percentual)
            return
        passo = int(self.cfg.get("midias_passo_progresso") or 0)
        marco = e.percentual // passo * passo if passo > 0 else 0
        if 0 < marco < 100 and marco > self.progresso_falado:
            self.progresso_falado = marco
            self.fala.falar("%d por cento" % marco)
        self.SetStatusText("Baixando mídia: %d%%" % e.percentual)

    def _ev_progresso_envio(self, e):
        """O envio de um arquivo andou: titulo, barra de situacao e a fala
        no passo escolhido (o mesmo do download)."""
        chave = (e.conta_id, e.conversa_id)
        if e.percentual >= 100:
            self._fim_do_envio(chave)
            return
        antes = self.progresso_envios.get(chave)
        self.progresso_envios[chave] = e.percentual
        if antes != e.percentual:
            self._atualizar_titulo()
        self.SetStatusText("Enviando arquivo: %d%%" % e.percentual)
        if self._barra_de_transferencia(("enviando",) + chave, e.percentual,
                                        "Enviando arquivo"):
            return
        if e.percentual < self._envio_falado.get(chave, 0):
            self._envio_falado[chave] = 0          # outro envio na conversa
        passo = int(self.cfg.get("midias_passo_progresso") or 0)
        marco = e.percentual // passo * passo if passo > 0 else 0
        if 0 < marco < 100 and marco > self._envio_falado.get(chave, 0):
            self._envio_falado[chave] = marco
            self.fala.falar("%d por cento" % marco)

    def _fim_do_envio(self, chave):
        self._fechar_barra_de_transferencia(("enviando",) + tuple(chave))
        if self.progresso_envios.pop(chave, None) is not None:
            self._atualizar_titulo()
        self._envio_falado.pop(chave, None)

    def _ev_midia_baixada(self, e):
        chave = (e.conta_id, e.conversa_id, e.mensagem_id)
        fila_atual = self._fila_ia
        em_fila = fila_atual is not None and fila_atual.contem(chave)
        self._fechar_barra_de_transferencia(("baixando",) + chave)
        if self.progresso_midias.pop(chave, None) is not None:
            self._atualizar_titulo()
        pedida = chave == self.abrindo
        if pedida:
            self.abrindo = None
        if e.cancelada:
            self._copia_pendente.pop(chave, None)
            self._ia_pendentes.pop(chave, None)
            self._bme_pendentes.pop(chave, None)
            self._fila_acabou(chave, True)
            self._midia_do_resumo_acabou(chave, True)
            if pedida:
                self.fala.falar("Download cancelado.", interromper=True)
            return
        if e.erro:
            self._copia_pendente.pop(chave, None)
            self._ia_pendentes.pop(chave, None)
            self._bme_pendentes.pop(chave, None)
            self._fila_acabou(chave, True)
            self._midia_do_resumo_acabou(chave, True)
            if em_fila:
                # a janela de erro viria uma por item e travaria a fila;
                # o resumo no fim ja diz quantas falharam
                self.fala.falar(e.erro, interromper=False)
            elif pedida or not e.automatica:
                bipe("erro")
                self.fala.falar(e.erro, interromper=True)
                wx.MessageBox(e.erro, NOME, wx.OK | wx.ICON_WARNING, self)
            return
        self.SetStatusText("Mídia baixada.")
        # o botao "Baixar a midia" da mensagem vira "Salvar a midia"
        wx.CallAfter(self._atualizar_botoes)
        esperando = self._ia_pendentes.pop(chave, None)
        if esperando is not None:
            wx.CallAfter(self._ia_processar, esperando[0], esperando[1])
            return
        bme = self._bme_pendentes.pop(chave, None)
        if bme is not None:
            wx.CallAfter(self._bme_descrever, bme)
            return
        a_copiar = self._copia_pendente.pop(chave, None)
        if a_copiar is not None:
            wx.CallAfter(self._copiar_conteudo, a_copiar, "midia", None)
            return
        if not e.automatica:
            bipe("download_pronto")
        if not pedida:
            return
        lista = self.cache.get((e.conta_id, e.conversa_id)) or \
            self.banco.mensagens(e.conta_id, e.conversa_id,
                                 self._limite_memoria(
                                     (e.conta_id, e.conversa_id)))
        x = next((y for y in lista if y.id == e.mensagem_id), None)
        if x is not None and x.tipo == m.DOCUMENTO:
            wx.CallAfter(self._documento_baixado, x, e.caminho)
            return
        if not self.abrindo_abrir:
            self.fala.falar("Mídia baixada.", interromper=True)
            return
        if x is not None:
            self._mostrar_midia(x, e.caminho)

    def _documento_baixado(self, x, caminho):
        # a dona e a janela aberta, se houver: ver _salvar_logs
        abrir = dialogos.documento_baixado(
            wx.GetActiveWindow() or self,
            visualizadores.nome_para_salvar(x, caminho),
            lambda: visualizadores.ver_na_pasta(caminho),
            lambda dlg: visualizadores.salvar_copia(dlg, x, caminho, self.fala))
        if abrir:
            self._mostrar_midia(x, caminho)

    # ============================================================== opcoes
    def _opcao(self, chave, valor):
        self.cfg.set(chave, bool(valor))
        log.info("opção %s = %s", chave, valor)

    def _configuracoes(self, categoria=None):
        from aurora_social.interface.configuracoes import DialogoConfiguracoes
        so_ao_reabrir = []

        def aplicar(chave, valor):
            if config.precisa_reabrir(chave) and self.cfg.get(chave) != valor:
                so_ao_reabrir.append(chave)
            # no log, para saber quando cada opcao mudou (sem os valores de
            # chaves, codigos e textos, que podem ser segredos)
            simples = isinstance(valor, (bool, int, float)) or (
                isinstance(valor, str) and len(valor) < 20 and
                not chave.startswith(("ia_", "codigo")))
            log.info("configuração mudada: %s%s", chave,
                     " = %r" % (valor,) if simples else "")
            self._aplicar_opcao(chave, valor)
        dlg = DialogoConfiguracoes(self, self.cfg, aplicar,
                                   categoria_inicial=categoria,
                                   fala=self.fala,
                                   privacidade=_PrivacidadeParaConfig(self),
                                   ia=_IaParaConfig(self),
                                   atalhos=self.atalhos,
                                   dispositivos=self._escolher_dispositivos)
        try:
            dlg.ShowModal()
        finally:
            dlg.Destroy()
        if so_ao_reabrir:
            self._oferecer_reinicio(
                "Algumas configurações que você mudou só valem quando o %s "
                "abre de novo." % NOME)

    def _oferecer_reinicio(self, motivo):
        dlg = wx.MessageDialog(
            self, motivo + "\n\nReiniciar o %s agora?" % NOME, NOME,
            wx.YES_NO | wx.ICON_QUESTION)
        dlg.SetYesNoLabels("&Reiniciar agora", "&Depois")
        try:
            r = dlg.ShowModal()
        finally:
            dlg.Destroy()
        if r == wx.ID_YES:
            self._reiniciar()

    def _aplicar_opcao(self, chave, valor):
        """Aplica uma opcao vinda da janela de configuracoes, com os mesmos
        efeitos e avisos dos menus, e mantem os itens de menu em dia."""
        if chave.startswith("discord_"):
            # qualquer opção do Discord repinta a árvore (membros, syncs...)
            self.cfg.set(chave, valor)
            if hasattr(self, "arvore_discord"):
                prov = None
                try:
                    _, prov = self._conta_discord_da_vista()
                except Exception:
                    prov = None
                if prov is not None and prov._pronto.is_set():
                    try:
                        prov.atualizar_conversas()
                    except Exception:
                        log.exception("erro ao atualizar o Discord")
                    if chave == "discord_silenciar_todos_padrao" and valor:
                        def silenciar_todos(p=prov):
                            try:
                                p.silenciar_todos_os_servidores()
                            except Exception:
                                log.exception("erro ao silenciar todos")
                        threading.Thread(target=silenciar_todos, daemon=True,
                                         name="discord-silenciar-todos"
                                         ).start()
            self._aplicar_filtros(falar=False)
            return
        if chave == "mensagens_por_vez":
            self.cfg.set(chave, valor)
            self._mudou_mensagens_por_vez()
        elif chave == "telegram_texto_longo":
            self.cfg.set(chave, valor)
            self._limitar_a_caixa()
        elif chave == "tamanho_letra":
            self.cfg.set(chave, valor)
            self._aplicar_letra(mudou=True)
        elif chave == "depuracao":
            self._modo_depuracao(valor)
            self.itens["depuracao"].Check(bool(valor))
        elif chave == "log_detalhado_whatsapp":
            self._log_detalhado(valor)
            self.itens["log_detalhado"].Check(bool(valor))
        elif chave == "midias_baixar":
            self._mudar_baixar(valor)
            self.itens["baixar_" + str(valor)].Check(True)
        elif chave == "audio_velocidade":
            self._aplicar_velocidade(vel.ajustar(valor,
                                                 self._passo_velocidade()))
        elif chave == "audio_passo_velocidade":
            self.cfg.set(chave, valor)
            atual = self._velocidade()
            if atual != self.cfg.get("audio_velocidade"):
                self._aplicar_velocidade(atual)
        elif chave == "trancadas_exigir_codigo":
            self.cfg.set(chave, valor)
            self.trancadas_liberadas = False
            self._montar_tipos()
            self._aplicar_filtros(falar=False)
        elif chave == "online_lista":
            self.cfg.set(chave, valor)
            self._montar_tipos()
            self._aplicar_filtros(falar=False)
        elif chave == "online_trancadas":
            self.cfg.set(chave, valor)
            self._online_ultima.clear()      # refazer a verificacao
            self._aplicar_filtros(falar=False)
        elif chave == "privacidade_conta":
            self._aplicar_privacidade_conta(valor)
        elif chave == "atalhos":
            self._aplicar_atalhos(valor)
        elif chave == "filtros_personalizados":
            self._aplicar_filtros_personalizados(valor)
        elif chave == "lista_conversas":
            self.cfg.set(chave, lista_conv_nucleo.normalizar(valor))
            self._sincronizar_menu_da_lista()
            self._carregar_previas()
            self._preencher_conversas()
        elif chave == "seguranca_ao_entrar":
            from aurora_social.interface import seguranca as ui_seg
            if valor:
                ui_seg.ligar(self, self.cfg, config.pasta_dados())
            else:
                ui_seg.desligar(self, self.cfg, config.pasta_dados())
            self.fala.falar("Proteção ao entrar %s." % (
                "ligada" if self.cfg.get(chave) else "desligada"))
        elif chave == "seguranca_usar_hello":
            from aurora_social.interface import seguranca as ui_seg
            self.cfg.set(chave, valor)
            ui_seg.mudar_hello(self.cfg, config.pasta_dados(), valor)
        elif chave == "aviso_nova":
            from aurora_social.nucleo import aviso_de_nova as an
            self.cfg.set(chave, an.normalizar(valor))
        elif chave == "lista_mensagens":
            self.cfg.set(chave, lista_msg_nucleo.normalizar(valor))
            self._sincronizar_menu_da_lista_msgs()
            self._preencher_mensagens()
        elif chave in ("como_me_chamar", "ocultar_telefone_sem_nome"):
            self.cfg.set(chave, valor)
            m.definir_meu_nome(self.cfg.get("como_me_chamar"))
            m.definir_ocultar_telefone(
                self.cfg.get("ocultar_telefone_sem_nome"))
            self._carregar_previas()      # guardam o autor ja escrito
            self._preencher_conversas()
            self._preencher_mensagens()
        elif chave == "conversas_em_threads":
            self.cfg.set(chave, valor)
            self._thread = None
            self._preencher_mensagens()
        elif chave == "mostrar_avisos_de_membros":
            self.cfg.set(chave, valor)
            self._previas_lidas = False
            self._carregar_previas()
            self._preencher_mensagens()
        elif chave == "segundo_plano":
            self.cfg.set(chave, valor)
            self._atualizar_bandeja()
        elif chave in ("verificar_atualizacoes", "atualizacoes_periodicas",
                       "atualizacoes_intervalo"):
            self.cfg.set(chave, valor)
            self._agendar_busca_de_versao()
        elif chave == "abrir_links_no_aurora_social":
            from aurora_social.nucleo import protocolos
            self.cfg.set(chave, valor)
            feito = protocolos.registrar() if valor else protocolos.remover()
            if not feito:
                self.fala.falar("O Windows não deixou mudar o registro dos "
                                "links.", interromper=True)
        elif chave == "iniciar_com_windows":
            self.cfg.set(chave, valor)
            if not inicializacao.definir(valor):
                self.fala.falar("O Windows não deixou mudar a abertura "
                                "automática.", interromper=True)
        elif chave == "mostrar_atalhos":
            self.cfg.set(chave, valor)
            self._atualizar_atalhos()
            self._rotular_controles()
        elif chave == "manter_posicao_fixadas":
            self.cfg.set(chave, valor)
            self._ordenar()
            self._preencher_conversas()
        elif chave == "sons_pacotes":
            self.cfg.set("pacote_de_sons", valor["ativo"])
            self.cfg.set("sons_desativados", valor["desativados"])
            self._carregar_sons()
            for erro in valor.get("erros", []):
                self.fala.falar(erro)
        elif chave == "ia_credenciais":
            if valor.get("url") is not None:
                self.cfg.set("ia_url_personalizada",
                             prov_ia.definir_url_personalizada(valor["url"]))
            for prov, k in valor["chaves"].items():
                self.cofre_ia.guardar(prov, k)
            modelos = dict(self.cfg.get("ia_modelos") or {})
            modelos.update(valor["modelos"])
            self.cfg.set("ia_modelos", {p: v for p, v in modelos.items()
                                        if v})
            ordem = dict(self.cfg.get("ia_ordem") or {})
            ordem.update(valor.get("ordem", {}))
            self.cfg.set("ia_ordem", {t: v for t, v in ordem.items() if v})
            self.fala.falar("Chaves e modelos da inteligência artificial "
                            "salvos.")
        elif chave == "codigo_trancadas":
            self.cfg.set(chave, codigo_secreto.criar(valor) if valor
                         else None)
            self.fala.falar("Código secreto salvo." if valor else
                            "Código secreto removido.")
        elif chave in ("falar_novas", "falar_novas_outras_conversas",
                      "falar_novas_fora_do_aurora_social", "confirmar_envio",
                      "falar_reacoes"):
            self._opcao(chave, valor)
            self.itens[chave].Check(bool(valor))
        else:
            self.cfg.set(chave, valor)
            if chave in ("previa_receber", "previa_enviar"):
                self._carregar_previa_de_links()
            elif chave == "previa_links":
                m.definir_modo_previa(valor)
                if self.atual is not None:
                    self._preencher_mensagens()
            elif chave in ("botoes_midia", "botoes_resposta", "botoes_links",
                           "botoes_pessoas"):
                self._botoes_chave = None
                self._atualizar_botoes()
            elif chave == "formatacao_das_mensagens":
                m.definir_formatacao(valor)
                if self.atual is not None:
                    self._preencher_mensagens()
            elif chave == "manter_apagadas":
                m.definir_manter_apagadas(valor)
            elif chave == "manter_apagadas_no_celular":
                m.definir_manter_do_celular(valor)
            elif chave in ("chamada_eco", "chamada_ruido",
                           "chamada_retorno"):
                self._carregar_eco()
            elif chave in ("chamada_retornar_sem_audio",
                           "chamada_avisar_silencio"):
                self._carregar_eco()
            elif chave == "sons_sem_cortar":
                definir_sem_cortar(valor)
            elif chave == "volume_dos_sons":
                definir_volume(valor)
            elif chave in ("ia_linha_descricao", "ia_linha_transcricao"):
                self._carregar_limites_ia()
                if self.atual is not None:
                    self._preencher_mensagens()

    def _carregar_previa_de_links(self):
        previa_links.definir(self.cfg.get("previa_receber"),
                             self.cfg.get("previa_enviar"))

    def _previa_da_recebida(self, msg):
        """Mensagem que chegou com link e sem previa: com a opcao ligada, a
        pagina e aberta ao fundo e a previa entra na mensagem."""
        if not previa_links.LIGADAS["receber"] or msg.minha or \
                msg.id.startswith("local-") or msg.tipo != m.TEXTO:
            return
        if m.extras_de(msg)["previa"]:
            return
        url = previa_links.primeiro_link(msg.texto)
        if not url:
            return

        def trabalho():
            previa = previa_links.buscar(url)
            if previa:
                wx.CallAfter(self._previa_pronta, msg, previa)
        threading.Thread(target=trabalho, daemon=True,
                         name="previa-de-link").start()

    def _previa_pronta(self, msg, previa):
        m.guardar_extras(msg, previa=previa)
        self.banco.salvar_mensagens([msg])
        chave = (msg.conta_id, msg.conversa_id)
        for i, y in enumerate(self.cache.get(chave, [])):
            if y.id == msg.id:
                self.cache[chave][i] = msg
        if self.atual == chave:
            self._preencher_mensagens()

    def _carregar_eco(self):
        midia_eco.definir(self.cfg.get("chamada_eco"),
                          self.cfg.get("chamada_ruido"),
                          self.cfg.get("chamada_retorno"))
        if modulos.instalado("chamadas_whatsapp"):
            # fica aqui dentro: sem o modulo, o arquivo nem existe
            from aurora_social.provedores import chamadas_whatsapp
            chamadas_whatsapp.definir_retornar_sem_audio(
                self.cfg.get("chamada_retornar_sem_audio"))
            chamadas_whatsapp.definir_avisar_silencio(
                self.cfg.get("chamada_avisar_silencio"))

    def _carregar_limites_ia(self):
        self._carregar_eco()
        """Quanto do texto da IA entra na linha de cada mensagem."""
        m.definir_manter_apagadas(self.cfg.get("manter_apagadas"))
        m.definir_manter_do_celular(
            self.cfg.get("manter_apagadas_no_celular"))
        m.definir_formatacao(self.cfg.get("formatacao_das_mensagens"))
        m.definir_limites_ia(self.cfg.get("ia_linha_descricao"),
                             self.cfg.get("ia_linha_transcricao"))

    def _carregar_sons(self):
        """Passa ao modulo de sons o que a pessoa escolheu para cada evento."""
        ativo = self.cfg.get("pacote_de_sons")
        if ativo not in dict(pacotes_de_som.listar()):
            ativo = pacotes_de_som.DE_FABRICA
        desativados = (self.cfg.get("sons_desativados") or {}).get(ativo, [])
        definir_sons(pacotes_de_som.mapa(ativo, desativados))
        definir_sem_cortar(self.cfg.get("sons_sem_cortar"))
        definir_volume(self.cfg.get("volume_dos_sons"))
        definir_tom_de_chamada(self.cfg.get("tom_de_chamada"))

    def _aplicar_privacidade_conta(self, mudancas):
        """Grava na conta as escolhas de privacidade e confere, lendo de
        novo, se o WhatsApp as aceitou. Fala um resumo so."""
        from aurora_social.nucleo import privacidade_conta as pw
        falhas, aplicadas, motivos = [], 0, []
        for conta_id in dict.fromkeys(c for c, _, _ in mudancas):
            p = self.contas.provedores.get(conta_id)
            pedidas = [(campo, valor) for c, campo, valor in mudancas
                       if c == conta_id]
            if p is None:
                falhas += [campo for campo, _ in pedidas]
                continue
            for campo, valor in pedidas:
                try:
                    p.definir_privacidade(campo, valor)
                except Exception as e:
                    log.exception("erro ao mudar a privacidade")
                    if isinstance(e, ErroPrivacidade):
                        motivos.append(str(e))
            nao = pw.nao_confirmadas(pedidas, p.privacidade())
            falhas += nao
            aplicadas += len(pedidas) - len(nao)
        if falhas:
            bipe("erro")
            self.fala.falar(
                "%s não confirmou: %s.%s" % (
                    "O serviço", ", ".join(
                        pw.rotulo_do_campo(c).lower() for c in falhas),
                    (" " + " ".join(dict.fromkeys(motivos)))
                    if motivos else ""), interromper=True)
        else:
            self.fala.falar("Privacidade: %d mudança%s salva%s." % (
                aplicadas, "" if aplicadas == 1 else "s",
                "" if aplicadas == 1 else "s"), interromper=True)

    def _ir_para(self, controle, nome):
        if self.atual is None and controle is self.lista_msgs:
            self.fala.falar(TEXTO_SEM_CONVERSA)
            return
        controle.SetFocus()

    def _colaborar(self):
        from aurora_social.interface import colaborar
        colaborar.mostrar(self, self.fala)

    def _abrir_pagina(self, nome):
        """Pagina de novidades, no navegador padrao."""
        caminho = paginas.gerar(nome, config.pasta_temporaria())
        if caminho is None:
            wx.MessageBox("O arquivo %s não foi encontrado." % nome, NOME,
                          wx.OK | wx.ICON_WARNING, self)
            return
        if os.name == "nt":
            os.startfile(caminho)
        else:
            self.fala.falar(caminho)

    def _abrir_na_internet(self, endereco):
        """Abre um endereco da internet no navegador padrao."""
        try:
            aberto = webbrowser.open(endereco)
        except Exception:
            log.exception("erro ao abrir %s", endereco)
            aberto = False
        if not aberto:
            wx.MessageBox("Não consegui abrir o navegador. O endereço é:\n%s"
                          % endereco, NOME, wx.OK | wx.ICON_WARNING, self)

    def _abrir_logs(self):
        self._abrir_pasta("logs")

    @seguro
    def _feedback(self):
        from aurora_social.interface.relato import mostrar_relato
        contas = {"whatsapp": [], "telegram": []}
        for c in list(self.contas.contas.values()):
            if c.servico == "whatsapp" and c.telefone:
                contas["whatsapp"].append((c.nome or "WhatsApp", c.telefone))
            elif c.servico == "telegram":
                prov = self.contas.provedores.get(c.id)
                usuario = getattr(prov, "usuario", "")
                if usuario:
                    contas["telegram"].append((c.nome or "Telegram", usuario))
        mostrar_relato(self, self.cfg, lambda texto: self.fala.falar(
            texto, interromper=True), contas)

    @seguro
    def _exportar_logs(self):
        """Compacta a pasta de logs e oferece copiar ou salvar o arquivo."""
        from aurora_social.nucleo import exportar_logs
        try:
            caminho = exportar_logs.compactar()
        except OSError:
            log.exception("exportar os logs")
            bipe("erro")
            self.fala.falar("Não consegui compactar os logs.", interromper=True)
            return
        nome = os.path.basename(caminho)
        dialogos.mostrar_logs_exportados(
            self, nome,
            exportar_logs.tamanho_em_texto(os.path.getsize(caminho)),
            lambda: self._copiar_logs(caminho),
            lambda dlg: self._salvar_logs(caminho, dlg))

    def _copiar_logs(self, caminho):
        """Copia como arquivo: Control V na caixa de mensagem vira anexo."""
        arquivos = wx.FileDataObject()
        arquivos.AddFile(caminho)
        if wx.TheClipboard.Open():
            try:
                wx.TheClipboard.SetData(arquivos)
                wx.TheClipboard.Flush()    # continua la depois de fechar o app
            finally:
                wx.TheClipboard.Close()
            self.fala.falar("Logs copiados. Cole na caixa de mensagem da "
                            "conversa.", interromper=True)
        else:
            bipe("erro")
            self.fala.falar("Não consegui usar a área de transferência.",
                            interromper=True)

    def _salvar_logs(self, caminho, pai):
        """`pai` e a janela de exportar, que esta aberta: com a principal como
        dona, ao fechar o Windows ativaria a principal, desabilitada, e o leitor
        de tela diria "janela indisponível"."""
        destino = ui_salvar.escolher(pai, "Salvar os logs",
                                     os.path.basename(caminho),
                                     "Arquivo zip (*.zip)|*.zip")
        if not destino:
            return
        try:
            shutil.copy2(caminho, destino)
        except OSError:
            log.exception("salvar os logs")
            bipe("erro")
            self.fala.falar("Não consegui salvar os logs.", interromper=True)
            return
        self.fala.falar("Logs salvos.", interromper=True)

    def _abrir_pasta(self, nome):
        pasta = config.pasta(nome)
        if os.name == "nt":
            subprocess.Popen(["explorer", pasta])
        else:
            self.fala.falar(pasta)

    # ============================================================ backup
    @seguro
    def _fazer_backup(self):
        """Salva num .zip (com senha, se a pessoa quiser) as partes que ela
        escolher: configuracoes, contas e sessoes, conversas e midias."""
        from aurora_social.interface import backup as jb
        dlg = jb.DialogoBackup(
            self, [(i, r) for i, r, _ in self._itens_de_contas()])
        try:
            if dlg.ShowModal() != wx.ID_OK:
                return
            partes, senha = dlg.partes(), dlg.senha.GetValue()
            contas = dlg.contas()
        finally:
            dlg.Destroy()
        nome = time.strftime("Aurora Social-backup-%Y%m%d-%H%M%S.zip")
        sel = wx.FileDialog(
            self, "Salvar o backup", defaultDir=self.cfg.get("pasta_backup")
            or "", defaultFile=nome, wildcard="Arquivo zip|*.zip",
            style=wx.FD_SAVE | wx.FD_OVERWRITE_PROMPT)
        try:
            if sel.ShowModal() != wx.ID_OK:
                return
            caminho = sel.GetPath()
        finally:
            sel.Destroy()
        if not caminho.lower().endswith(".zip"):
            caminho += ".zip"
        self.cfg.set("pasta_backup", os.path.dirname(caminho))
        dados = dict(self.cfg.dados)

        andamento, fechar_barra = self._barra_de_tarefa("Fazendo o backup")

        def trabalho():
            try:
                resumo = backup.criar(
                    caminho, config.pasta_dados(), dados, partes, senha,
                    copiar_banco=self.banco.copiar_para,
                    progresso=andamento,
                    pasta_contas=config.pasta_do_layout_antigo(),
                    contas=contas)
                texto = "Backup salvo em %s%s." % (
                    caminho, " (com senha)" if senha else "")
                grave = False
                log.info("backup salvo: %s", resumo)
            except Exception as e:
                log.error("erro ao fazer o backup:\n%s",
                          traceback.format_exc())
                texto = "Não consegui fazer o backup: %s" % e
                grave = True
            fechar_barra()
            wx.CallAfter(self._fim_do_backup, texto, grave)
        self.fala.falar("Fazendo o backup. Aviso quando terminar.",
                        interromper=True)
        threading.Thread(target=trabalho, daemon=True,
                         name="backup").start()

    def _barra_de_tarefa(self, titulo, ao_cancelar=None):
        """Abre uma janela com barra de progresso para uma tarefa que roda
        numa thread. Devolve (andamento, fechar): `andamento(pct, texto)` e
        `fechar()` podem ser chamadas da thread (vao para a janela pelo
        wx.CallAfter) e so atualizam quando a porcentagem muda."""
        barra = JanelaDeProgresso(self, titulo, titulo,
                                  ao_cancelar=ao_cancelar,
                                  falar=lambda t: self.fala.falar(
                                      t, interromper=True))
        barra.mostrar()
        ultimo = [-1]

        def andamento(pct, texto=""):
            if pct is None or int(pct) == ultimo[0]:
                return
            ultimo[0] = int(pct)
            wx.CallAfter(barra.atualizar, pct, texto or titulo)

        def fechar():
            wx.CallAfter(barra.fechar)
        return andamento, fechar

    def _fim_do_backup(self, texto, grave):
        bipe("erro" if grave else "tarefa_pronta")
        self.fala.falar(texto, interromper=True)
        wx.MessageBox(texto, NOME, wx.OK | (
            wx.ICON_WARNING if grave else wx.ICON_INFORMATION), self)

    @seguro
    def _restaurar_backup(self):
        """Restaura as partes que a pessoa escolher de um backup. As
        configuracoes valem na hora; o resto troca na proxima abertura."""
        from aurora_social.interface import backup as jb
        sel = wx.FileDialog(
            self, "Escolha o backup", defaultDir=self.cfg.get("pasta_backup")
            or "", wildcard="Arquivo zip|*.zip",
            style=wx.FD_OPEN | wx.FD_FILE_MUST_EXIST)
        try:
            if sel.ShowModal() != wx.ID_OK:
                return
            arquivo = sel.GetPath()
        finally:
            sel.Destroy()
        senha = ""
        try:
            if backup.precisa_de_senha(arquivo):
                pd = wx.PasswordEntryDialog(self, "Senha do backup:",
                                            "Restaurar backup")
                try:
                    if pd.ShowModal() != wx.ID_OK:
                        return
                    senha = pd.GetValue()
                finally:
                    pd.Destroy()
            manifesto = backup.ler_manifesto(arquivo, senha)
        except backup.ErroBackup as e:
            bipe("erro")
            self.fala.falar(str(e), interromper=True)
            wx.MessageBox(str(e), NOME, wx.OK | wx.ICON_WARNING, self)
            return
        if not manifesto.partes:
            self.fala.falar("Este backup está vazio.")
            return
        try:
            do_backup = backup.contas_do_backup(arquivo, senha)
        except backup.ErroBackup:
            do_backup = []
        dlg = jb.DialogoRestaurar(self, manifesto, do_backup)
        try:
            if dlg.ShowModal() != wx.ID_OK:
                return
            partes = dlg.partes()
            contas = dlg.contas()
        finally:
            dlg.Destroy()
        if not partes:
            return
        if "conversas" in partes and "contas" not in partes:
            r = wx.MessageBox(
                backup.AVISO_CONVERSAS_SEM_CONTAS + (
                    " Marque Contas e sessões na lista, se puder."
                    if "contas" in manifesto.partes else
                    " Este backup não tem as contas.") +
                " Restaurar as conversas assim?", "Restaurar backup",
                wx.YES_NO | wx.NO_DEFAULT | wx.ICON_WARNING, self)
            if r != wx.YES:
                return
        if set(partes) - set(backup.PARTES_DE_OPCOES):
            de_algumas = contas is not None or manifesto.contas is not None
            r = wx.MessageBox(
                ("Restaurar vai trocar, na próxima abertura, o que o %s tem "
                 "hoje dessas partes, só nas contas escolhidas, pelo "
                 "conteúdo do backup (o que havia fica guardado; as outras "
                 "contas não mudam). Continuar?" if de_algumas else
                 "Restaurar vai trocar, na próxima abertura, o que o %s tem "
                 "hoje nessas partes pelo conteúdo do backup (o que havia "
                 "fica guardado). Continuar?") % NOME, "Restaurar backup",
                wx.YES_NO | wx.NO_DEFAULT | wx.ICON_QUESTION, self)
            if r != wx.YES:
                return

        andamento, fechar_barra = self._barra_de_tarefa("Restaurando o backup")

        def trabalho():
            try:
                extra = {}
                opcoes, espera = backup.restaurar(
                    arquivo, senha, partes, config.pasta_dados(), extra,
                    progresso=andamento, contas=contas)
                erro = ""
            except backup.ErroBackup as e:
                opcoes, espera, erro, extra = {}, [], str(e), {}
            except Exception as e:
                log.error("erro ao restaurar:\n%s", traceback.format_exc())
                opcoes, espera, erro, extra = {}, [], \
                    "Erro ao restaurar: %s" % e, {}
            fechar_barra()
            wx.CallAfter(self._fim_da_restauracao, opcoes, espera, erro,
                         extra.get("ia_chaves", 0))
        self.fala.falar("Restaurando o backup. Aviso quando terminar.",
                        interromper=True)
        threading.Thread(target=trabalho, daemon=True,
                         name="restaurar").start()

    @seguro
    def _fim_da_restauracao(self, opcoes, espera, erro, chaves_ia=0):
        if erro:
            bipe("erro")
            self.fala.falar(erro, interromper=True)
            wx.MessageBox(erro, NOME, wx.OK | wx.ICON_WARNING, self)
            return
        bipe("tarefa_pronta")
        mudadas = 0
        for chave, valor in opcoes.items():
            if self.cfg.get(chave) != valor:
                self._aplicar_opcao(chave, valor)
                mudadas += 1
        texto = "Backup restaurado."
        if opcoes:
            texto += " %d configurações mudaram." % mudadas
        if chaves_ia:
            texto += (" %d chave(s) de provedores de IA voltaram." %
                      chaves_ia)
        if espera:
            texto += (" O resto (%s) troca quando o %s abrir de novo." % (
                ", ".join(backup.NOMES_PARTES[p].split(" (")[0].split(",")[0]
                          .lower() for p in espera), NOME))
        if "conversas" in espera and "contas" not in espera and (
                backup.conversas_sem_conta(config.pasta_dados(), [
                    d["id"] for d in self.cfg.contas()])):
            texto += (" Atenção: há conversas de contas que este %s não tem, "
                      "e elas não vão aparecer. Para vê-las, restaure um "
                      "backup com Contas e sessões." % NOME)
        self.fala.falar(texto, interromper=True)
        if espera:
            dlg = wx.MessageDialog(
                self, texto + "\n\nReiniciar o %s agora para terminar?" %
                NOME, NOME, wx.YES_NO | wx.ICON_QUESTION)
            dlg.SetYesNoLabels("&Reiniciar agora", "&Depois")
            try:
                r = dlg.ShowModal()
            finally:
                dlg.Destroy()
            if r == wx.ID_YES:
                self._reiniciar()
        else:
            wx.MessageBox(texto, NOME, wx.OK | wx.ICON_INFORMATION, self)

    def _modo_ou_aviso(self, esperado, aviso):
        """O modo atual do programa; se nao for o esperado, avisa e devolve
        None."""
        modo = instalacao.modo()
        if modo == esperado:
            return modo
        wx.MessageBox(aviso, NOME, wx.OK | wx.ICON_INFORMATION, self)
        return None

    @seguro
    def _instalar(self):
        """Instala esta copia portatil em %LOCALAPPDATA%/Programs."""
        if not self._modo_ou_aviso(
                "portatil", "Só uma cópia portátil pode ser instalada. "
                "Esta aqui %s." % (
                    "já é a versão instalada" if instalacao.modo() ==
                    "instalado" else "está rodando pelo código-fonte")):
            return
        from aurora_social.interface import instalacao as ui_inst
        r = ui_inst.fluxo_instalar(self)
        if r and r[1]:
            self._abrir_depois(r[0])

    def _abrir_depois(self, exe):
        """Fecha este programa e abre o `exe` (o programa so abre uma vez)."""
        self._fechar_e_abrir([exe], os.path.dirname(exe))

    def _fechar_e_abrir(self, alvo, pasta):
        """Fecha de verdade (com "Continuar em segundo plano" ligado, Close()
        so esconderia a janela na bandeja, e a abertura nova acharia esta e
        so a mostraria de novo) e inicia `alvo`. A abertura nova espera este
        processo terminar (--esperar-pid) antes de conferir se ja ha outro
        Aurora Social aberto."""
        def fechar():
            self._saindo = True
            if not self.Close():
                self._saindo = False
                return              # a pessoa desistiu de fechar
            linha = "start \"\" " + subprocess.list2cmdline(
                list(alvo) + ["--esperar-pid", str(os.getpid())])
            try:
                subprocess.Popen(
                    linha, shell=True, cwd=pasta,
                    creationflags=subprocess.CREATE_NO_WINDOW)
            except OSError:
                log.exception("não consegui abrir o %s de novo", NOME)
        self._depois_dos_modais(fechar)

    @seguro
    def _criar_portatil(self):
        """Cria uma copia portatil (programa + pasta dados) onde a pessoa
        escolher."""
        if instalacao.modo() == "desenvolvimento":
            wx.MessageBox("A cópia portátil só pode ser criada a partir do "
                          "executável, não pelo código-fonte.", NOME,
                          wx.OK | wx.ICON_INFORMATION, self)
            return
        from aurora_social.interface import instalacao as ui_inst
        ui_inst.fluxo_criar_portatil(
            self, self.cfg.get("pasta_backup") or os.path.expanduser("~"))

    @seguro
    def _desinstalar(self):
        if not self._modo_ou_aviso(
                "instalado", "Só a versão instalada pode ser desinstalada. "
                "Para uma cópia portátil, basta apagar a pasta."):
            return
        if wx.MessageBox(
                "Desinstalar o %s? O programa fecha. Antes, você pode fazer "
                "um backup e escolher se apaga os seus dados." % NOME, NOME,
                wx.YES_NO | wx.NO_DEFAULT | wx.ICON_QUESTION, self) != wx.YES:
            return
        from aurora_social.interface import instalacao as ui_inst
        if not ui_inst.oferecer_backup(
                self, dict(self.cfg.dados), self.banco.copiar_para,
                self.cfg.get("pasta_backup") or ""):
            return
        apagar = ui_inst.perguntar_apagar_dados(self)
        if apagar is None:
            return
        try:
            instalacao.desinstalar(apagar_dados=apagar)
        except instalacao.ErroInstalacao as e:
            wx.MessageBox("Não consegui desinstalar: %s" % e, NOME,
                          wx.OK | wx.ICON_WARNING, self)
            return
        wx.MessageBox(
            "O %s foi desinstalado e vai fechar agora. A pasta do programa%s "
            "é apagada logo depois que ele fechar." % (
                NOME, " e a dos dados" if apagar else ""), NOME,
            wx.OK | wx.ICON_INFORMATION, self)
        # sair de verdade: com "Continuar em segundo plano" ligado, Close()
        # so esconderia na bandeja e o processo seguraria as pastas
        self._depois_dos_modais(self._sair)

    def _reiniciar(self):
        """Fecha o Aurora Social e o abre de novo: a abertura nova espera a atual
        terminar (o programa so abre uma vez)."""
        argumentos = list(sys.argv[1:])
        if "--esperar-pid" in argumentos:       # o de um reinicio anterior
            i = argumentos.index("--esperar-pid")
            del argumentos[i:i + 2]
        if getattr(sys, "frozen", False):
            alvo = [sys.executable] + argumentos
        else:
            alvo = [sys.executable, "-m", "aurora_social"]
        self._fechar_e_abrir(alvo, os.getcwd())

    def _agendar_busca_de_versao(self, minutos=None):
        """(Re)comeca a contagem da proxima busca periodica."""
        espera, self._espera_de_versao = self._espera_de_versao, None
        if espera is not None:
            espera.Stop()
        if not (self.cfg.get("verificar_atualizacoes")
                and self.cfg.get("atualizacoes_periodicas")):
            return
        if minutos is None:
            minutos = int(self.cfg.get("atualizacoes_intervalo")) * 60
        self._espera_de_versao = wx.CallLater(
            minutos * 60 * 1000, self._busca_periodica_de_versao)

    def _ocupado_para_avisar(self):
        """Uma janela de versao agora atrapalharia a pessoa?"""
        if self.dlg_chamada is not None or getattr(self, "_atualizando", False):
            return True
        if self.IsActive() and self.caixa.GetValue().strip():
            return True
        return any(isinstance(w, wx.Dialog) and w.IsShown()
                   for w in wx.GetTopLevelWindows())

    @seguro
    def _busca_periodica_de_versao(self):
        if self._ocupado_para_avisar():
            self._agendar_busca_de_versao(MINUTOS_PARA_TENTAR_DE_NOVO)
            return
        self._verificar_atualizacoes(False, periodica=True)
        self._agendar_busca_de_versao()

    def _mostrar_versao_pendente(self):
        lanc, self._versao_pendente = self._versao_pendente, None
        if lanc is not None:
            wx.CallAfter(self._resultado_atualizacao, lanc, "", True)

    def _estado_da_copia(self):
        """A conferencia da copia ficou DESLIGADA por decisao do dono
        (14/12): as listas publicadas divergiam do instalador por erros do
        proprio pipeline e o usuario terminou preso em avisos falsos de
        "copia nao oficial". O estado sempre responde OFICIAL — o
        atualizador busca versoes novas normalmente e nenhum dialogo de
        aviso aparece. Para reativar, volte a chamar
        copia_oficial.conferir_programa() aqui."""
        with self._trava_da_copia:
            self._copia_conferida = copia_oficial.OFICIAL
            return self._copia_conferida

    def _conferir_copia_ao_abrir(self):
        estado = self._estado_da_copia()
        if copia_oficial.nao_oficial(estado):
            wx.CallAfter(self._alertar_copia, estado)

    def _conferir_dados_ao_abrir(self):
        """Em segundo plano: o banco esta inteiro? Os dados estao em disco
        que pode sumir? Avisa so quando ha o que fazer."""
        try:
            for onde, arquivo in getattr(self.banco, "arquivos", list)():
                estado, detalhe, segundos = saude_dados.conferir_banco(arquivo)
                try:
                    tamanho = os.path.getsize(arquivo)
                except OSError:
                    tamanho = 0
                uso.registrar_banco(estado, segundos, tamanho)
                log.info("conferência do banco %s: %s em %.1f s%s", onde,
                         estado, segundos, " (%s)" % detalhe if detalhe
                         else "")
                if estado == "danificado":
                    wx.CallAfter(self._alertar_banco, onde, detalhe)
            if self.cfg.get("avisar_disco_externo"):
                pasta = config.pasta_dados()
                tipo = saude_dados.tipo_do_disco(pasta)
                uso.registrar_fato("disco", tipo or "interno")
                log.info("disco dos dados (%s): %s", pasta, tipo or
                         "interno ou desconhecido")
                if tipo:
                    wx.CallAfter(self._alertar_disco, tipo, pasta)
        except Exception:
            log.exception("conferência dos dados")

    @seguro
    def _alertar_banco(self, onde, detalhe):
        if self._ocupado_para_avisar():
            wx.CallLater(30000, self._alertar_banco, onde, detalhe)
            return
        if onde in self._bancos_alertados:
            return
        self._bancos_alertados.add(onde)
        bipe("erro")
        wx.MessageBox(saude_dados.aviso_do_banco(onde, detalhe, NOME),
                      "Banco de conversas com defeito", wx.OK | wx.ICON_ERROR,
                      self)

    @seguro
    def _alertar_disco(self, tipo, pasta):
        if self._ocupado_para_avisar():
            wx.CallLater(30000, self._alertar_disco, tipo, pasta)
            return
        wx.MessageBox(saude_dados.aviso_do_disco(tipo, pasta, NOME),
                      "Dados em disco externo", wx.OK | wx.ICON_WARNING, self)

    @seguro
    def _alertar_copia(self, estado):
        if self._ocupado_para_avisar():
            wx.CallLater(30000, self._alertar_copia, estado)
            return
        bipe("erro")
        wx.MessageBox(copia_oficial.texto_do_alerta(estado),
                      "Cópia não oficial do %s" % NOME,
                      wx.OK | wx.ICON_WARNING, self)

    @seguro
    def _copia_sem_atualizacoes(self, estado, manual):
        log.info("sem busca de atualizações: cópia %s", estado)
        if not manual:
            return
        wx.MessageBox(
            copia_oficial.TEXTOS_DO_ESTADO[estado] +
            "\n\nEsta cópia não busca atualizações.", NOME,
            wx.OK | wx.ICON_INFORMATION, self)

    def _verificar_atualizacoes(self, manual=True, periodica=False):
        """Consulta as versoes publicadas no GitHub, sem travar a janela.
        Manual: sempre responde. Automatica (ao abrir): so fala se ha versao
        nova que ainda nao foi avisada, e nunca reclama de erro."""
        if manual:
            self.fala.falar("Verificando atualizações...", interromper=True)
        hoje = time.strftime("%Y-%m-%d")
        baixar_do_dia = atualizacao.deve_baixar_do_dia(
            self.cfg.get("atualizacao_dia"), hoje,
            getattr(sys, "frozen", False))
        if baixar_do_dia:
            self.cfg.set("atualizacao_dia", hoje)

        def trabalho():
            estado = self._estado_da_copia()
            if copia_oficial.sem_atualizacoes(estado):
                wx.CallAfter(self._copia_sem_atualizacoes, estado, manual)
                return
            if baixar_do_dia:
                atualizacao.baixar_arquivo_do_dia()
            try:
                lanc, erro = atualizacao.consultar(), ""
            except atualizacao.ErroAtualizacao as e:
                lanc, erro = None, str(e)
            except Exception:
                log.exception("erro ao verificar atualizações")
                lanc, erro = None, "Erro ao verificar atualizações."
            wx.CallAfter(self._resultado_atualizacao, lanc, erro, manual,
                         periodica)
        threading.Thread(target=trabalho, daemon=True,
                         name="verificar-atualizacoes").start()

    @seguro
    def _resultado_atualizacao(self, lanc, erro, manual, periodica=False):
        if erro:
            if manual:
                self._erro_de_atualizacao(erro)
            return
        if lanc is None or not atualizacao.e_mais_nova(lanc):
            if manual:
                texto = "Você está com a versão mais recente, %s." % VERSAO
                self.fala.falar(texto, interromper=True)
                wx.MessageBox(texto, NOME, wx.OK | wx.ICON_INFORMATION, self)
            return
        ignorada = self.cfg.get("atualizacao_ignorada") or ""
        avisar = manual or atualizacao.deve_avisar_ao_abrir(lanc, ignorada)
        log.info("versão nova %s (%s): %s%s", lanc.versao,
                 "pedida" if manual else "ao abrir",
                 "abrindo a janela" if avisar else "não avisa",
                 " (marcada para não avisar)" if ignorada == lanc.versao
                 else "")
        if not avisar:
            return
        # "Talvez mais tarde" vale ate a proxima abertura: a busca periodica nao
        # insiste na mesma versao
        if periodica and lanc.versao == self._versao_ja_avisada:
            return
        self._versao_ja_avisada = lanc.versao
        if not manual and (self.IsIconized() or not self.IsShown()):
            self._versao_pendente = lanc
            bipe("tarefa_pronta")
            self.fala.falar("Há uma versão nova do Aurora Social, %s. As novidades "
                            "abrem quando você trouxer a janela de volta."
                            % lanc.versao)
            return
        bipe("tarefa_pronta")
        from aurora_social.interface.atualizacao import DialogoAtualizacao
        pode = bool(getattr(sys, "frozen", False) and lanc.url_zip
                    and lanc.url_hash)
        dlg = DialogoAtualizacao(self, lanc, VERSAO, pode,
                                 config.pasta_dados(), self.fala)
        try:
            dlg.ShowModal()
            escolha = dlg.escolha
        finally:
            dlg.Destroy()
        if escolha == "nao":
            # quem recusou escolhe: nao avisar mais desta versao, ou talvez mais
            # tarde, avisando de novo na proxima vez que abrir (o padrao)
            from aurora_social.interface import atualizacao as janela_versao
            nao_avisar = janela_versao.perguntar_nao_avisar(self, lanc.versao)
            self.cfg.set("atualizacao_ignorada",
                         lanc.versao if nao_avisar else "")
            log.info("versão nova %s: %s", lanc.versao,
                     "não avisa mais" if nao_avisar
                     else "avisa de novo ao abrir")
        elif escolha == "instalar":
            self.cfg.set("atualizacao_ignorada", "")
        if escolha == "instalar":
            wx.CallAfter(self._atualizar, lanc)
        elif escolha == "pagina":
            dialogos.abrir_link(lanc.pagina)

    def _erro_de_atualizacao(self, erro):
        bipe("erro")
        self.fala.falar(erro, interromper=True)
        from aurora_social.interface import atualizacao as janela_versao
        if janela_versao.erro_quer_a_pagina(self, erro):
            dialogos.abrir_link(atualizacao.URL_ULTIMA)

    @seguro
    def _atualizar(self, lanc):
        """Baixa a versao nova, confere o hash, extrai e reinicia trocando a
        pasta do programa. Uma janela com barra de progresso mostra o avanco
        (o NVDA toca bipes do grave ao agudo) e deixa cancelar."""
        if getattr(self, "_atualizando", False):
            return
        programa = instalacao.pasta_do_programa()
        espera = atualizador.pasta_de_espera(programa)
        self._atualizando = True
        cancelou = [False]
        # cada etapa e dita pela voz ao comecar: o NVDA so bipa quando a barra
        # anda, e conferir os arquivos locais demora sem nada mudar na tela
        ETAPAS = {
            "conferir": "Etapa 1 de 4: verificando o que mudou",
            "baixar": "Etapa 2 de 4: baixando as diferenças",
            "zip": "Etapa 2 de 4: baixando a versão %s inteira" % lanc.versao,
            "preparar": "Etapa 3 de 4: preparando a nova versão",
        }
        modo = ["diferencas"]
        ultimo = [-1]
        barra = JanelaDeProgresso(
            self, "Atualizando o %s" % NOME, ETAPAS["conferir"],
            ao_cancelar=lambda: cancelou.__setitem__(0, True),
            falar=lambda t: self.fala.falar(t, interromper=True))
        self._barra_atualizacao = barra
        barra.mostrar()

        def andar(pct, texto):
            # so quando a porcentagem muda: sao milhares de arquivos
            if pct != ultimo[0] or texto:
                ultimo[0] = pct
                wx.CallAfter(barra.atualizar, pct, texto)

        def conferindo(feito, total):
            andar(feito * 35 // max(total, 1), ETAPAS["conferir"])

        def baixando(feito, total):
            if not total:
                return
            if modo[0] == "zip":
                andar(feito * 90 // total, ETAPAS["zip"])
            else:
                andar(35 + feito * 10 // total, ETAPAS["baixar"])

        def extraindo(feito, total):
            if modo[0] == "zip":
                andar(90 + feito * 10 // max(total, 1), ETAPAS["preparar"])
            else:
                andar(45 + feito * 55 // max(total, 1), ETAPAS["preparar"])

        def trabalho():
            inicio = time.monotonic()
            try:
                try:
                    nova = atualizador.baixar_diferencas(
                        lanc, os.path.join(espera, "novo"), programa,
                        lambda f, t: baixando(f, t), extraindo,
                        cancelado=lambda: cancelou[0], verificando=conferindo)
                except atualizador.UsarZip as motivo:
                    log.info("atualização pelo zip inteiro: %s", motivo)
                    modo[0] = "zip"
                    wx.CallAfter(barra.atualizar, 0, ETAPAS["zip"])
                    arquivo = atualizador.baixar(
                        lanc, espera, baixando,
                        cancelado=lambda: cancelou[0])
                    nova = atualizador.extrair(
                        arquivo, os.path.join(espera, "novo"), extraindo,
                        programa)
                erro = ""
                log.info("atualização: pasta nova pronta em %.1f s",
                         time.monotonic() - inicio)
            except atualizador.ErroAtualizacao as e:
                nova, erro = None, str(e)
            except Exception as e:
                log.error("erro ao atualizar:\n%s", traceback.format_exc())
                nova, erro = None, "Não consegui atualizar: %s" % e
            wx.CallAfter(self._atualizacao_pronta, nova, erro, programa)
        self.fala.falar(ETAPAS["conferir"], interromper=True)
        threading.Thread(target=trabalho, daemon=True,
                         name="atualizar").start()

    @seguro
    def _atualizacao_pronta(self, nova, erro, programa):
        self._atualizando = False
        barra = getattr(self, "_barra_atualizacao", None)
        self._barra_atualizacao = None
        if barra is not None:
            barra.atualizar(100 if not erro else None)
            barra.fechar()
        if erro:
            if erro.startswith("Atualização cancelada"):
                self.fala.falar("Atualização cancelada.", interromper=True)
                return
            self._erro_de_atualizacao(erro)
            return
        self.fala.falar("Etapa 4 de 4: fechando o Aurora Social e atualizando. Ele "
                        "abre sozinho em instantes.", interromper=True)
        self._depois_dos_modais(lambda: self._fechar_e_trocar(nova, programa))

    @seguro
    def _fechar_e_trocar(self, nova, programa):
        # Com "Continuar em segundo plano" ligado, Close() so esconderia a
        # janela na bandeja e a troca nunca aconteceria: sai de verdade.
        self._saindo = True
        if not self.Close():
            self._saindo = False
            return              # a pessoa desistiu de fechar
        atualizador.aplicar(programa, nova)

    @staticmethod
    def _modais_abertos():
        return [w for w in wx.GetTopLevelWindows()
                if isinstance(w, wx.Dialog) and w.IsModal()]

    def _depois_dos_modais(self, funcao, tentativas=40):
        """Cancela as janelas modais abertas e so entao chama `funcao`:
        destruir a janela principal com uma delas aberta deixa o MainLoop
        preso, e o programa continua rodando sem janela nenhuma. Fechar uma
        pode abrir outra (o pedido seguinte de uma conta), dai as tentativas."""
        abertos = self._modais_abertos()
        if abertos and tentativas:
            log.info("fechando %d janela(s) para encerrar", len(abertos))
            for w in reversed(abertos):
                w.EndModal(wx.ID_CANCEL)
            wx.CallLater(50, self._depois_dos_modais, funcao, tentativas - 1)
            return
        funcao()

    def _sobre(self):
        conferida = copia_oficial.TEXTOS_DO_ESTADO.get(
            self._copia_conferida, "Ainda estou conferindo esta cópia.")
        wx.MessageBox(
            "%s %s\n%s\nCliente de WhatsApp e Telegram feito para leitores "
            "de tela.\nSoftware experimental: use por sua conta e risco.\n"
            "Software livre sob a licença GPL versão 3 ou "
            "posterior.\n%s\nDados guardados em: %s" % (
                NOME, VERSAO, conferida, copia_oficial.AVISO_CANAIS,
                config.pasta_dados()),
            "Sobre o %s" % NOME, wx.OK | wx.ICON_INFORMATION, self)

    # ================================================================ saida
    def windows_encerrando(self):
        """O Windows avisou (desligar, reiniciar, sair da conta) ha pouco:
        nada de esconder na bandeja nem de perguntar, que seguram o
        desligamento. Vale por um minuto, caso outro programa recuse."""
        return time.monotonic() < self._windows_ate

    def marcar_windows_encerrando(self):
        self._windows_ate = time.monotonic() + 60

    def _parar_contas_com_pressa(self):
        """O Windows espera poucos segundos por um programa: para as contas
        numa thread e segue depois de 2 s."""
        parada = threading.Thread(target=self.contas.parar_todos,
                                  daemon=True)
        parada.start()
        parada.join(timeout=2)

    def _ao_fechar(self, evt):
        windows = self.windows_encerrando() or (
            hasattr(evt, "CanVeto") and not evt.CanVeto())
        if self.cfg.get("segundo_plano") and not self._saindo and \
                not windows and hasattr(evt, "CanVeto") and evt.CanVeto():
            evt.Veto()
            self._esconder_na_bandeja()
            return
        if self._fila_enc and not windows:
            r = wx.MessageBox(
                "Ainda há %d envios na fila do encaminhamento. Fechar o "
                "Aurora Social descarta o que falta. Fechar mesmo?" %
                len(self._fila_enc), NOME,
                wx.YES_NO | wx.NO_DEFAULT | wx.ICON_QUESTION, self)
            if r != wx.YES:
                if hasattr(evt, "Veto"):
                    evt.Veto()
                return
        if self.chamada is not None and self.chamada.ativa and not windows:
            r = wx.MessageBox(
                "Há uma chamada em andamento. Fechar o Aurora Social encerra a "
                "chamada. Fechar mesmo?", NOME,
                wx.YES_NO | wx.NO_DEFAULT | wx.ICON_QUESTION, self)
            if r != wx.YES:
                if hasattr(evt, "Veto"):
                    evt.Veto()
                return
        if not self._fechando_modais and not windows and \
                hasattr(evt, "CanVeto") and evt.CanVeto() and \
                self._modais_abertos():
            evt.Veto()
            self._saindo = self._fechando_modais = True
            self._depois_dos_modais(self.Close)
            return
        if self.vigiar_o_fim is not None:
            self.vigiar_o_fim()
        log.info("fechando a janela (%s)",
                 "pedido do Windows" if windows
                 else "pedido da pessoa ou do programa")
        self._saindo = True
        self._tirar_bandeja()
        if hasattr(self, "UnregisterHotKey"):
            for id_ in self._ids_globais.values():
                try:
                    self.UnregisterHotKey(id_)
                except Exception:
                    pass
        if self._gravacao_rapida is not None:
            self._terminar_gravacao_rapida(enviar=False)
        self.Hide()
        self._guardar_posicao()
        self._parar_audio(falar=False)
        try:
            if self.contas is not None:
                if windows:
                    self._parar_contas_com_pressa()
                else:
                    self.contas.parar_todos()
        finally:
            from aurora_social.nucleo import grupo as ng
            ng.limpar_fotos_temporarias()
            self.Destroy()


def texto_apagadas_no_celular(mensagens, conversas):
    """O aviso unico das exclusoes feitas no celular."""
    partes = []
    if len(conversas) == 1:
        partes.append("A conversa com %s foi apagada no celular e também "
                      "aqui." % conversas[0])
    elif conversas:
        partes.append("%d conversas foram apagadas no celular e também "
                      "aqui." % len(conversas))
    if mensagens == 1:
        partes.append("Uma mensagem desta conversa foi apagada no celular.")
    elif mensagens:
        partes.append("%d mensagens desta conversa foram apagadas no "
                      "celular." % mensagens)
    return " ".join(partes)


def _ordem(x):
    """Ordena por data; ids numericos desempatam."""
    return (x.data, int(x.id) if x.id.isdigit() else 0)
