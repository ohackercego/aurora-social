# SPDX-License-Identifier: GPL-3.0-or-later
"""Logica da janela principal com um wx simulado (testes/wx_falso.py)."""
import os
import sys
import time
import types

import pytest

from testes import wx_falso

sys.modules["wx"] = wx_falso

from aurora_social import config  # noqa: E402
from aurora_social.armazenamento.banco import Banco  # noqa: E402
from aurora_social.interface import janela as jm  # noqa: E402
from aurora_social.nucleo import detalhes as det_nucleo  # noqa: E402
from aurora_social.nucleo import eventos as ev  # noqa: E402
from aurora_social.nucleo import modelos as m  # noqa: E402

AGORA = time.time()


class ProvedorFalso:
    AVISO_MAIS_ANTIGAS = "Abra o celular."

    def __init__(self):
        self.pedidos = []
        self.encaminhadas = []
        self.grupos = []
        self.erro_antigas = ""

    def buscar_mais_antigas(self, cid, quantas):
        self.pedidos.append(("antigas", cid, quantas))
        return self.erro_antigas

    def grupos_da_conta(self):
        return list(self.grupos)

    def carregar_mensagens(self, cid, limite=50):
        self.pedidos.append(("carregar", cid, limite))

    def marcar_como_lida(self, cid):
        self.pedidos.append(("lida", cid))

    def observar_presenca(self, cid):
        self.pedidos.append(("observar", cid))

    def responder_status(self, x, texto):
        self.pedidos.append(("status", x.id, texto))

    def parar_presenca(self, cid):
        self.pedidos.append(("parar_presenca", cid))

    def enviar_texto(self, cid, texto, resposta_a="", mencoes=None,
                     encaminhada=False):
        self.pedidos.append(("enviar", cid, texto, resposta_a))
        if mencoes:
            self.pedidos.append(("mencoes", cid, mencoes))
        if encaminhada:
            self.encaminhadas.append(cid)

    def enviar_arquivo(self, cid, anexo, legenda="", resposta_a="",
                       mencoes=None, encaminhada=False):
        self.pedidos.append(("arquivo", cid, anexo.tipo, anexo.nome,
                             legenda))
        if encaminhada:
            self.encaminhadas.append(cid)
        if resposta_a or mencoes:
            self.pedidos.append(("arquivo_com", cid, resposta_a, mencoes))

    def responder_acao(self, msg, acao):
        self.pedidos.append(("acao", msg.id, acao["rotulo"]))

    def atualizar_conversas(self):
        self.pedidos.append(("atualizar",))

    def arquivar_conversa(self, cid, arquivar):
        self.pedidos.append(("arquivar", cid, arquivar))
        return True

    def trancar_conversa(self, cid, trancar):
        self.pedidos.append(("trancar", cid, trancar))
        return True

    def pedir_codigo_pareamento(self, telefone):
        self.pedidos.append(("codigo", telefone))


class ContasFalsas:
    def __init__(self):
        self.p = ProvedorFalso()
        self.iniciadas = False
        self.provedores = {"t1": self.p}
        self.canceladas = []

    def adicionar(self, servico, telefone="", historico="recentes",
                  token=""):
        self.provedores["w-nova"] = self.p
        self.adicionadas = (servico, telefone, historico)
        return True

    def parear_de_novo(self, conta_id, historico):
        self.repareada = (conta_id, historico)
        return True

    def reiniciar_pareamento(self, conta_id):
        self.reiniciadas = getattr(self, "reiniciadas", []) + [conta_id]
        return True

    def remover(self, conta_id):
        self.removida = conta_id

    def cancelar_nova(self, conta_id):
        self.canceladas.append(conta_id)
        return conta_id == "w-nova"

    def servico(self, conta_id):
        return "whatsapp" if conta_id.startswith("w") else "telegram"

    def provedor(self, conta_id):
        return self.p

    def nome(self, conta_id):
        return "Juan"

    def iniciar_salvas(self):
        self.iniciadas = True

    def parar_todos(self):
        pass


class Tecla:
    def __init__(self, codigo, shift=False, ctrl=False):
        self.codigo, self.shift, self.pulou = codigo, shift, False
        self.ctrl = ctrl

    def GetKeyCode(self):
        return self.codigo

    def AltDown(self):
        return False

    def ControlDown(self):
        return self.ctrl

    def ShiftDown(self):
        return self.shift

    def Skip(self):
        self.pulou = True


def conv(id, nome, nao_lidas=0, data=AGORA):
    return m.Conversa("t1", id, nome, "telegram", nao_lidas=nao_lidas,
                      data=data)


def msg(id, texto, minha=False, conversa="10", data=None):
    return m.Mensagem("t1", conversa, id, autor="Ana", minha=minha,
                      data=data or AGORA + int(id), texto=texto,
                      estado=m.ENVIADA if minha else "")


@pytest.fixture
def j(tmp_path, monkeypatch):
    monkeypatch.setenv("AURORA_SOCIAL_DADOS", str(tmp_path))
    cfg = config.Config()
    cfg.salvar_conta({"id": "t1", "servico": "telegram", "nome": "Juan"})
    # o padrao e falar pouco; os testes olham o que se fala, entao ligam
    for chave in ("falar_novas", "falar_novas_outras_conversas",
                  "falar_novas_fora_do_aurora_social", "confirmar_envio",
                  "falar_reacoes"):
        cfg.set(chave, True)
    banco = Banco(str(tmp_path / "t.db"))
    b = ev.Barramento()
    cfg.set("enter_envia", True)      # os testes antigos enviam com o Enter
    janela = jm.Janela(cfg, banco, b)
    janela.contas = ContasFalsas()
    janela.comecar()
    janela.lista_conv.SetFocus()      # o foco inicial e a caixa de conta
    # no wx de verdade o Enter que a janela deixa passar chega a caixa, que
    # envia pelo EVT_TEXT_ENTER; o falso faz o mesmo aqui
    char_hook = janela._char_hook

    def char_hook_com_caixa(evt):
        char_hook(evt)
        if evt.pulou and evt.GetKeyCode() == wx_falso.WXK_RETURN and \
                janela.FindFocus() is janela.caixa and not (
                    evt.ShiftDown() or evt.ControlDown()):
            janela.caixa.ligacoes[wx_falso.EVT_TEXT_ENTER](None)
    janela._char_hook = char_hook_com_caixa
    janela.b = b
    b.publicar(ev.EstadoConta("t1", ev.CONECTADA))
    b.publicar(ev.ConversasAtualizadas("t1", [
        conv("10", "Ana", nao_lidas=2, data=AGORA - 10),
        conv("20", "Bruno", data=AGORA - 100)]))
    yield janela
    banco.fechar()


def test_lista_de_conversas(j):
    assert j.contas.iniciadas
    assert j.lista_conv.itens == ["Ana, Telegram, 2 não lidas",
                                  "Bruno, Telegram"]


def test_conversa_aberta_renomeada_atualiza_titulo_e_lista(j):
    j.lista_conv.SetSelection(0)
    j._char_hook(Tecla(wx_falso.WXK_RETURN))
    assert j.rot_msgs.GetLabel() == "Mensagens de Ana"
    j.b.publicar(ev.ConversasAtualizadas("t1", [
        conv("10", "Ana Maria", data=AGORA), conv("11", "Família")]))
    assert j.rot_msgs.GetLabel() == "Mensagens de Ana Maria"
    assert j.GetTitle() == "Aurora Social: Ana Maria"
    assert j.lista_conv.itens[0].startswith("Ana Maria")


def test_abrir_conversa_com_nao_lidas_foca_o_marcador(j):
    ditas = []
    j.fala.falar = lambda t, interromper=False: ditas.append(t)
    j.lista_conv.SetFocus()
    j.lista_conv.SetSelection(0)
    j._char_hook(Tecla(wx_falso.WXK_RETURN))
    assert ditas == []                              # nada falado a parte
    assert ("carregar", "10", 100) in j.contas.p.pedidos
    assert ("lida", "10") in j.contas.p.pedidos
    # o rotulo da lista nao muda enquanto o foco esta nela: o leitor de tela
    # repetiria a conversa (relato de 08/11)
    assert j.lista_conv.itens[0] == "Ana, Telegram, 2 não lidas"
    assert wx_falso._foco[0] is j.lista_conv        # espera o servico

    j.b.publicar(ev.MensagensCarregadas("t1", "10", [
        msg("1", "antiga"), msg("2", "minha", minha=True),
        msg("3", "nova 1"), msg("4", "nova 2")]))
    itens = j.lista_msgs.itens
    assert j.lista_msgs.selecionado() == \
        "Início das mensagens não lidas: 2 mensagens"
    assert itens[itens.index(j.lista_msgs.selecionado()) + 1].endswith(
        "nova 1")                                    # seta para baixo: 1a
    assert wx_falso._foco[0] is j.lista_msgs         # foco uma vez so
    assert ditas == []
    assert j.lista_conv.itens[0] == "Ana, Telegram"  # refeita com o foco fora

    j._char_hook(Tecla(wx_falso.WXK_ESCAPE))         # Esc volta
    assert wx_falso._foco[0] is j.lista_conv


def test_enviar_trocar_pela_confirmada_e_falha(j):
    j._abrir_conversa(j.indice[("t1", "20")])
    j.b.publicar(ev.MensagensCarregadas("t1", "20", [msg("5", "oi",
                                                          conversa="20")]))
    j.caixa.SetValue("tudo bem?")
    j.caixa.SetFocus()
    j._char_hook(Tecla(wx_falso.WXK_RETURN))
    assert j.caixa.GetValue() == ""
    assert ("enviar", "20", "tudo bem?", "") in j.contas.p.pedidos
    assert j.lista_msgs.itens[-1].endswith("tudo bem? enviando")

    enviada = msg("6", "tudo bem?", minha=True, conversa="20")
    j.b.publicar(ev.MensagemNova(enviada, j.indice[("t1", "20")],
                                 enviada_daqui=True))
    assert j.lista_msgs.itens[-1].endswith("tudo bem? enviada")
    assert not any("enviando" in x for x in j.lista_msgs.itens)

    j.caixa.SetValue("de novo")
    j._enviar_texto()
    j.b.publicar(ev.EnvioFalhou("t1", "20", "de novo", "sem conexão"))
    assert j.lista_msgs.itens[-1].endswith("de novo, falhou")
    assert j.caixa.GetValue() == "de novo"


def test_shift_enter_quebra_linha(j):
    j.caixa.SetFocus()
    t = Tecla(wx_falso.WXK_RETURN, shift=True)
    j._char_hook(t)
    assert t.pulou


def test_mensagem_nova_em_outra_conversa(j):
    j._abrir_conversa(j.indice[("t1", "20")])
    j.lista_conv.SetFocus()
    j.lista_conv.SetSelection(1)   # Bruno
    c = j.indice[("t1", "10")]
    c.nao_lidas, c.data = 3, AGORA + 50
    j.b.publicar(ev.MensagemNova(msg("9", "oi", data=AGORA + 50), c))
    assert j.lista_conv.itens[0] == "Ana, Telegram, 3 não lidas"
    # a selecao continua no Bruno, mesmo com a Ana subindo
    assert j.lista_conv.selecionado() == "Bruno, Telegram"
    assert j.status.startswith("Nova mensagem em Ana")


def test_mensagem_recebida_na_conversa_aberta_marca_lida(j):
    j._abrir_conversa(j.indice[("t1", "20")])
    j.contas.p.pedidos.clear()
    c = j.indice[("t1", "20")]
    j.b.publicar(ev.MensagemNova(msg("7", "chegou", conversa="20"), c))
    assert ("lida", "20") in j.contas.p.pedidos
    assert j.lista_msgs.itens[-1].endswith("chegou")
    assert j.lista_conv.itens[1] == "Bruno, Telegram"


def test_leitura_confirmada(j):
    j._abrir_conversa(j.indice[("t1", "20")])
    j.b.publicar(ev.MensagensCarregadas("t1", "20", [
        msg("3", "a", minha=True, conversa="20"),
        msg("8", "b", minha=True, conversa="20")]))
    j.b.publicar(ev.LeituraConfirmada("t1", "20", 3))
    assert j.lista_msgs.itens[0].endswith("a, lida")
    assert j.lista_msgs.itens[1].endswith("b, enviada")


def test_responder_e_cancelar(j):
    j._abrir_conversa(j.indice[("t1", "20")])
    j.b.publicar(ev.MensagensCarregadas("t1", "20", [
        msg("3", "pergunta", conversa="20")]))
    j._responder()
    assert j.rot_caixa.label.startswith("Respondendo a Ana")
    assert wx_falso._foco[0] is j.caixa
    j._char_hook(Tecla(wx_falso.WXK_ESCAPE))   # cancela so a resposta
    assert j.resposta_a is None and j.atual is not None
    assert j.caixa.visivel is True
    j._responder()
    assert j.caixa.visivel is True
    j.caixa.SetValue("sim")
    j._enviar_texto()
    assert ("enviar", "20", "sim", "3") in j.contas.p.pedidos
    assert j.caixa.visivel is True and wx_falso._foco[0] is j.caixa
    assert j.caixa.GetValue() == ""


def test_caixa_fica_visivel_com_a_conversa_aberta(j):
    assert j.lista_msgs.visivel is False and j.caixa.visivel is False
    j._mostrar_caixa()                        # sem conversa: so avisa
    assert j.caixa.visivel is False
    j._abrir_conversa(j.indice[("t1", "20")])
    assert j.lista_msgs.visivel is True and j.caixa.visivel is True
    assert j.GetTitle() == "Aurora Social: Bruno"
    j._mostrar_caixa()                        # Control E leva o foco
    assert wx_falso._foco[0] is j.caixa
    j.caixa.SetValue("rascunho")
    j._char_hook(Tecla(wx_falso.WXK_ESCAPE))  # Esc fecha a conversa
    assert j.atual is None and j.caixa.visivel is False
    assert j.lista_msgs.visivel is False
    assert j.caixa.GetValue() == ""
    j._abrir_conversa(j.indice[("t1", "20")])  # o rascunho volta
    assert j.caixa.GetValue() == "rascunho"


def test_lista_de_conversas_nao_e_refeita_sem_mudanca(j):
    antes = list(j.lista_conv.itens)
    chamadas = []
    original = j.lista_conv.Set
    j.lista_conv.Set = lambda itens: (chamadas.append(1), original(itens))
    j._preencher_conversas()
    j._preencher_conversas()
    assert chamadas == [] and j.lista_conv.itens == antes   # NVDA nao repete


def test_sincronia_interrompida_avisa_e_oferece_parear(j, monkeypatch):
    perguntas = []
    monkeypatch.setattr(jm.wx, "MessageBox",
                        lambda *a, **k: perguntas.append(a[0]) or jm.wx.NO,
                        raising=False)
    j.contas.provedores["w1"] = j.contas.p
    ditas = []
    j.fala.falar = lambda texto, interromper=False: ditas.append(texto)
    j.b.publicar(ev.ProgressoSincronia("w1", 57))
    j.b.publicar(ev.ProgressoSincronia("w1", 57, interrompida=True))
    assert "sincronia interrompida em 57%" in j.GetTitle()
    assert any("interrompida em 57%" in d for d in ditas)
    assert perguntas and "57%" in perguntas[0]
    j.b.publicar(ev.EstadoConta("w1", ev.CONECTADA))
    assert "interrompida" not in j.GetTitle()


def test_esc_fecha_a_conversa(j):
    j.indice[("t1", "10")].nao_lidas = 0     # titulo sem o total de nao lidas
    j._ordenar()
    j._abrir_conversa(j.indice[("t1", "20")])
    j._char_hook(Tecla(wx_falso.WXK_ESCAPE))
    assert j.atual is None and wx_falso._foco[0] is j.lista_conv
    assert j.lista_msgs.visivel is False and j.GetTitle() == "Aurora Social"
    assert j.lista_msgs.itens == [jm.TEXTO_SEM_CONVERSA]
    # mensagem que chega na conversa fechada conta como nao lida
    c = j.indice[("t1", "20")]
    c.nao_lidas = 1                       # o provedor soma antes de avisar
    j.b.publicar(ev.MensagemNova(msg("9", "oi", conversa="20"), c))
    assert j.lista_conv.itens[1] == "Bruno, Telegram, 1 não lida"


def test_titulo_mostra_total_de_conversas_nao_lidas(j):
    j.indice[("t1", "10")].nao_lidas = 0     # titulo sem o total de nao lidas
    j._ordenar()
    assert j.GetTitle() == "Aurora Social"
    c = j.indice[("t1", "20")]
    c.nao_lidas = 7                       # conta a conversa, nao as mensagens
    j._ordenar()
    assert j.GetTitle() == "Aurora Social (1)"
    j.indice[("t1", "10")].nao_lidas = 1
    j._ordenar()
    assert j.GetTitle() == "Aurora Social (2)"
    j.indice[("t1", "10")].arquivada = True      # fora, como no filtro
    j._ordenar()
    assert j.GetTitle() == "Aurora Social (1)"
    j.b.publicar(ev.ProgressoMidia("t1", "10", "1", 45))  # atividade: so ela
    assert j.GetTitle() == "Aurora Social - baixando mídia 45%"
    j.b.publicar(ev.MidiaBaixada("t1", "10", "1", cancelada=True))
    assert j.GetTitle() == "Aurora Social (1)"
    j._abrir_conversa(j.indice[("t1", "30")] if ("t1", "30") in j.indice
                      else j.indice[("t1", "10")])
    assert "(1)" not in j.GetTitle()             # conversa aberta: so ela


def test_titulo_mostra_sincronia_e_downloads(j):
    j.indice[("t1", "10")].nao_lidas = 0     # titulo sem o total de nao lidas
    j._ordenar()
    j.b.publicar(ev.ProgressoSincronia("w1", 40))
    assert j.GetTitle() == "Aurora Social - WhatsApp sincronizando 40%"
    j.b.publicar(ev.ProgressoSincronia("w1", 100))
    assert j.GetTitle() == "Aurora Social"
    j.b.publicar(ev.ProgressoMidia("t1", "10", "1", 45))
    assert j.GetTitle() == "Aurora Social - baixando mídia 45%"
    j.b.publicar(ev.ProgressoMidia("t1", "10", "2", 10))
    assert j.GetTitle() == "Aurora Social - baixando 2 mídias"
    j.b.publicar(ev.MidiaBaixada("t1", "10", "1", "/p/1.jpg"))
    j.b.publicar(ev.MidiaBaixada("t1", "10", "2", cancelada=True))
    assert j.GetTitle() == "Aurora Social"
    j.sincronia["w1"] = (30, time.time() - 120)   # celular parou de mandar
    j._atualizar_titulo()
    assert j.GetTitle() == "Aurora Social" and not j.sincronia


def test_sem_conexao_nao_envia(j):
    j._abrir_conversa(j.indice[("t1", "20")])
    j.b.publicar(ev.EstadoConta("t1", ev.DESCONECTADA))
    j.caixa.SetValue("oi")
    j._enviar_texto()
    assert not [p for p in j.contas.p.pedidos if p[0] == "enviar"]
    assert j.caixa.GetValue() == "oi"


def test_pedir_login_da_thread_do_provedor(j, monkeypatch):
    chamadas = []

    def falso(pai, servico, etapa, erro, valor):
        chamadas.append((servico, etapa, erro, valor))
        return "12345"
    monkeypatch.setattr(jm.dialogos, "pedir_login", falso)
    conta = types.SimpleNamespace(servico="telegram", telefone="+55")
    assert j.pedir(conta, "codigo", "Código incorreto.") == "12345"
    assert chamadas == [("Telegram", "codigo", "Código incorreto.", "")]


def test_primeira_vez_sem_contas(tmp_path, monkeypatch):
    monkeypatch.setenv("AURORA_SOCIAL_DADOS", str(tmp_path / "vazio"))
    cfg = config.Config()
    banco = Banco(str(tmp_path / "v.db"))
    janela = jm.Janela(cfg, banco, ev.Barramento())
    janela.contas = ContasFalsas()
    janela.comecar()
    assert janela.lista_conv.itens == [jm.TEXTO_SEM_CONTAS]
    janela._char_hook(Tecla(wx_falso.WXK_RETURN))   # nao quebra
    banco.fechar()


def test_pareamento_do_whatsapp(j):
    j.adicionar_conta("whatsapp")
    dlg = j.pareamentos["w-nova"]
    # a tela comeca com os dois botoes; nada de QR em tela cheia ainda
    assert dlg.mostrado and dlg.pagina == "inicio"
    assert dlg.painel_inicio.visivel and not dlg.painel_codigo.visivel
    assert wx_falso._foco[0] is dlg.botao_telefone
    j.b.publicar(ev.QrPareamento("w-nova", "2@qr0"))
    assert dlg.tela_cheia is None
    dlg._ir_para("codigo")
    assert wx_falso._foco[0] is dlg.telefone
    # codigo: numero invalido nao pede nada; valido pede ao provedor
    dlg.telefone.SetValue("123")
    dlg._gerar()
    assert not [p for p in j.contas.p.pedidos if p[0] == "codigo"]
    dlg.telefone.SetValue("51 99999 8888")
    dlg._gerar()
    assert ("codigo", "+5551999998888") in j.contas.p.pedidos
    j.b.publicar(ev.CodigoPareamento("w-nova", "ABCD-EFGH"))
    assert dlg.codigo.GetValue() == "ABCD-EFGH"
    assert wx_falso._foco[0] is dlg.janela_codigo.campo
    # QR: a imagem e trocada quando chega um novo
    j.b.publicar(ev.QrPareamento("w-nova", "2@qr1"))
    assert dlg.imagem.bitmap.img.w == dlg.imagem.bitmap.img.h > 100
    assert dlg.situacao_qr.GetValue().startswith("QR Code pronto")
    # pareou: a janela fecha sozinha
    j.b.publicar(ev.ContaPronta("w-nova", "Juan", "+5551999998888"))
    assert "w-nova" not in j.pareamentos and not dlg.vivo


def test_cancelar_pareamento(j):
    j.adicionar_conta("whatsapp")
    dlg = j.pareamentos["w-nova"]
    dlg._ao_fechar(None)
    assert j.contas.canceladas == ["w-nova"] and not j.pareamentos


def test_conta_salva_que_recusou_parear_nao_reabre_sozinha(j):
    j.b.publicar(ev.QrPareamento("w-salva", "2@a"))
    dlg = j.pareamentos["w-salva"]
    dlg._ao_fechar(None)
    j.b.publicar(ev.QrPareamento("w-salva", "2@b"))
    assert "w-salva" not in j.pareamentos
    j._reconectar()
    j.b.publicar(ev.QrPareamento("w-salva", "2@c"))
    assert "w-salva" in j.pareamentos


def test_entregue_e_lida_no_whatsapp(j):
    j._abrir_conversa(j.indice[("t1", "20")])
    j.b.publicar(ev.MensagensCarregadas("t1", "20", [
        msg("3", "a", minha=True, conversa="20")]))
    j.b.publicar(ev.EstadosMensagens("t1", "20", ["3"], m.ENTREGUE))
    assert j.lista_msgs.itens[0].endswith("a, entregue")
    j.b.publicar(ev.EstadosMensagens("t1", "20", ["3"], m.LIDA))
    j.b.publicar(ev.EstadosMensagens("t1", "20", ["3"], m.ENTREGUE))
    assert j.lista_msgs.itens[0].endswith("a, lida")


def test_whatsapp_pergunta_o_historico_e_preenche_o_numero(j):
    j.cfg.salvar_conta({"id": "t1", "servico": "telegram",
                        "telefone": "+5551999998888", "nome": "Juan"})
    wx_falso.escolha_lista[0] = 3          # "Último ano"
    j.adicionar_conta("whatsapp")
    assert j.contas.adicionadas == ("whatsapp", "+5551999998888", "365")
    dlg = j.pareamentos["w-nova"]
    assert dlg.telefone.GetValue() == "+5551999998888"
    wx_falso.escolha_lista[0] = 0


def test_desistir_na_escolha_do_historico(j):
    wx_falso.resposta_lista[0] = wx_falso.ID_CANCEL
    try:
        j.adicionar_conta("whatsapp")
    finally:
        wx_falso.resposta_lista[0] = wx_falso.ID_OK
    assert not j.pareamentos and not hasattr(j.contas, "adicionadas")


def test_codigo_abre_janela_propria_e_tela_cheia_do_qr(j):
    j.adicionar_conta("whatsapp")
    dlg = j.pareamentos["w-nova"]
    j.b.publicar(ev.CodigoPareamento("w-nova", "ABCD-EFGH"))
    assert dlg.janela_codigo.campo.GetValue() == "ABCD-EFGH"
    assert wx_falso._foco[0] is dlg.janela_codigo.campo
    j.b.publicar(ev.CodigoPareamento("w-nova", "WXYZ-1234"))
    assert dlg.janela_codigo.campo.GetValue() == "WXYZ-1234"
    dlg._tela_cheia()                       # sem QR ainda: nao abre
    assert dlg.tela_cheia is None
    j.b.publicar(ev.QrPareamento("w-nova", "2@" + "x" * 150))
    dlg._tela_cheia()
    cheia = dlg.tela_cheia
    assert cheia.cheia
    # o QR ocupa quase toda a altura da tela, ampliado por um inteiro
    assert cheia.imagem.bitmap.img.w >= 900
    j.b.publicar(ev.QrPareamento("w-nova", "2@" + "y" * 150))
    assert cheia.codigo == "2@" + "y" * 150
    j.b.publicar(ev.ContaPronta("w-nova", "Juan", "+55"))
    assert not cheia.vivo and not dlg.janela_codigo


def test_desconectada_pelo_celular_oferece_parear_de_novo(j):
    wx_falso.resposta_messagebox[0] = wx_falso.YES
    try:
        j.b.publicar(ev.EstadoConta("w1", ev.PRECISA_LOGIN,
                                    "desconectada pelo celular"))
    finally:
        wx_falso.resposta_messagebox[0] = wx_falso.NO
    assert j.contas.repareada == ("w1", "recentes")
    assert "w1" in j.pareamentos


def test_excluir_conta(j):
    wx_falso.resposta_messagebox[0] = wx_falso.YES
    try:
        assert j._excluir_conta_id("t1") is True
    finally:
        wx_falso.resposta_messagebox[0] = wx_falso.NO
    assert j.contas.removida == "t1"
    assert j.lista_conv.itens == [jm.TEXTO_SEM_CONTAS]


def test_excluir_conta_pede_confirmacao(j):
    wx_falso.resposta_messagebox[0] = wx_falso.NO
    assert j._excluir_conta_id("t1") is False
    assert getattr(j.contas, "removida", None) is None
    assert j._excluir_conta_id("nao-existe") is False


def test_qr_gerado_e_lido_por_um_leitor_de_qr():
    cv2 = pytest.importorskip("cv2")
    import numpy as np
    from aurora_social.interface import dialogos
    # do tamanho de um QR real do WhatsApp
    codigo = "2@" + "R" * 80 + "," + "n" * 44 + "," + "i" * 44 + "," + \
        "a" * 44 + ",1"
    for escala in (dialogos.ESCALA_JANELA, 12):
        lado, px = dialogos.pixels_qr(codigo, escala)
        img = np.frombuffer(px, dtype=np.uint8).reshape(lado, lado, 3)
        texto, _, _ = cv2.QRCodeDetector().detectAndDecode(img)
        assert texto == codigo


def test_mensagens_da_sincronia_sem_aviso_e_resumo(j):
    j.status = ""
    c = j.indice[("t1", "20")]
    j.b.publicar(ev.MensagemNova(msg("40", "offline", conversa="20"), c,
                                 silenciosa=True))
    assert not j.status.startswith("Nova mensagem")
    j.b.publicar(ev.SincronizacaoConcluida("t1", 10))
    assert j.status.startswith("10 mensagens novas chegaram no WhatsApp")


class MidiasFalsas:
    def __init__(self):
        self.baixados, self.cancelados, self.prontas = [], [], {}
        self.ativo = False

    def caminho(self, x):
        return self.prontas.get(x.chave)

    def baixar(self, x, automatica=False):
        self.baixados.append(x.id)
        self.ativo = True

    def baixando(self, chave):
        return self.ativo

    def cancelar(self, chave):
        self.cancelados.append(chave)
        self.ativo = False


def foto(id, tamanho=1000):
    return m.Mensagem("t1", "10", id, autor="Ana", tipo=m.FOTO,
                      tamanho=tamanho, data=AGORA + int(id))


@pytest.fixture
def jm_midia(j, monkeypatch):
    j.midias = MidiasFalsas()
    # estes testes olham o que se fala; o padrao e falar pouco, entao liga tudo
    for chave in ("falar_quem_toca", "seq_falar_proximo", "seq_falar_tipo",
                  "seq_falar_quem", "seq_falar_duracao",
                  "seq_falar_velocidade"):
        j.cfg.set(chave, True)
    abertas = []
    monkeypatch.setattr(jm.visualizadores, "abrir",
                        lambda pai, x, caminho, fala, nome="", cfg=None: abertas.append(
                            (x.id, caminho, nome)))
    j.lista_conv.SetFocus()
    j.lista_conv.SetSelection(0)
    j._char_hook(Tecla(wx_falso.WXK_RETURN))
    j.b.publicar(ev.MensagensCarregadas("t1", "10", [
        msg("1", "texto"), foto("2"), foto("3", tamanho=200 * 1048576)]))
    j.abertas = abertas
    return j


def selecionar(j, id):
    j.lista_msgs.SetSelection(j.mapa.index(id))
    j.lista_msgs.SetFocus()


def test_enter_em_midia_baixa_e_abre_quando_chega(jm_midia):
    j = jm_midia
    selecionar(j, "2")
    j._char_hook(Tecla(wx_falso.WXK_RETURN))
    assert j.midias.baixados == ["2"] and j.abrindo == ("t1", "10", "2")
    j.b.publicar(ev.ProgressoMidia("t1", "10", "2", 60))
    j.b.publicar(ev.MidiaBaixada("t1", "10", "2", "/p/2.jpg"))
    assert j.abertas == [("2", "/p/2.jpg", "Ana")] and j.abrindo is None


def test_midia_ja_baixada_abre_direto_e_texto_mostra_detalhes(jm_midia):
    j = jm_midia
    j.midias.prontas[("t1", "10", "2")] = "/p/2.jpg"
    selecionar(j, "2")
    j._char_hook(Tecla(wx_falso.WXK_RETURN))
    assert j.abertas == [("2", "/p/2.jpg", "Ana")] and not j.midias.baixados
    selecionar(j, "1")                  # texto: continua mostrando detalhes
    j._char_hook(Tecla(wx_falso.WXK_RETURN))
    assert j.abertas == [("2", "/p/2.jpg", "Ana")]


def test_esc_cancela_o_download_antes_de_voltar(jm_midia):
    j = jm_midia
    selecionar(j, "2")
    j._char_hook(Tecla(wx_falso.WXK_RETURN))
    j._char_hook(Tecla(wx_falso.WXK_ESCAPE))
    assert j.midias.cancelados == [("t1", "10", "2")]
    assert wx_falso._foco[0] is j.lista_msgs          # nao saiu da lista
    j.b.publicar(ev.MidiaBaixada("t1", "10", "2", cancelada=True))
    assert j.abertas == []
    j._char_hook(Tecla(wx_falso.WXK_ESCAPE))          # agora volta
    assert wx_falso._foco[0] is j.lista_conv


def test_midia_grande_pede_confirmacao(jm_midia, monkeypatch):
    j = jm_midia
    respostas = []
    monkeypatch.setattr(jm.wx, "MessageBox",
                        lambda *a, **k: respostas.append(a[0]) or jm.wx.NO)
    selecionar(j, "3")
    j._char_hook(Tecla(wx_falso.WXK_RETURN))
    assert "200" in respostas[0] and j.midias.baixados == []


def test_erro_de_download_e_baixar_sem_abrir(jm_midia, monkeypatch):
    j = jm_midia
    avisos = []
    monkeypatch.setattr(jm.wx, "MessageBox",
                        lambda *a, **k: avisos.append(a[0]))
    selecionar(j, "2")
    j._abrir_midia()
    j.b.publicar(ev.MidiaBaixada("t1", "10", "2", erro="não tem mais"))
    assert avisos == ["não tem mais"] and j.abertas == []
    j._abrir_midia(abrir=False)
    j.b.publicar(ev.MidiaBaixada("t1", "10", "2", "/p/2.jpg"))
    assert j.abertas == []                              # so baixou


def test_menu_de_midias_muda_a_opcao(j):
    j.midias = MidiasFalsas()
    assert j.cfg.get("midias_baixar") == "demanda"
    j._mudar_baixar("automatico")
    assert j.cfg.get("midias_baixar") == "automatico"


class MotorFalso:
    criados = []

    def __init__(self, caminho):
        self.caminho, self.tocando, self.terminou = caminho, False, False
        self.fechado = False
        MotorFalso.criados.append(self)

    def tocar(self):
        self.tocando = True

    def alternar(self):
        self.tocando = not self.tocando

    def fechar(self):
        self.fechado, self.tocando = True, False


def voz(id):
    return m.Mensagem("t1", "10", id, autor="Ana", tipo=m.VOZ,
                      tamanho=1000, data=AGORA + int(id))


def test_enter_em_voz_toca_sem_janela_pausa_e_esc_para(jm_midia, monkeypatch):
    j = jm_midia
    MotorFalso.criados = []
    monkeypatch.setattr(jm, "Reprodutor", MotorFalso)
    monkeypatch.setattr(jm.wx, "CallLater", lambda *a, **k: None,
                        raising=False)
    j.b.publicar(ev.MensagensCarregadas("t1", "10", [voz("5")]))
    j.midias.prontas[("t1", "10", "5")] = "/p/5.ogg"
    selecionar(j, "5")
    j._char_hook(Tecla(wx_falso.WXK_RETURN))
    assert j.abertas == []                     # sem janela
    motor = MotorFalso.criados[0]
    assert motor.tocando and motor.caminho == "/p/5.ogg"
    j._char_hook(Tecla(wx_falso.WXK_RETURN))   # pausa
    assert not motor.tocando and len(MotorFalso.criados) == 1
    j._char_hook(Tecla(wx_falso.WXK_RETURN))   # continua
    assert motor.tocando
    j._char_hook(Tecla(wx_falso.WXK_ESCAPE))   # para; a conversa continua
    assert motor.fechado and j.atual is not None and j.audio is None
    j._char_hook(Tecla(wx_falso.WXK_ESCAPE))   # agora fecha a conversa
    assert j.atual is None


def test_esc_na_caixa_para_o_audio_primeiro_e_so_depois_sai(
        jm_midia, monkeypatch):
    j = jm_midia
    j.cfg.set("esc_para_audio", "janela")
    MotorFalso.criados = []
    monkeypatch.setattr(jm, "Reprodutor", MotorFalso)
    monkeypatch.setattr(jm.wx, "CallLater", lambda *a, **k: None,
                        raising=False)
    j.b.publicar(ev.MensagensCarregadas("t1", "10", [voz("5")]))
    j.midias.prontas[("t1", "10", "5")] = "/p/5.ogg"
    selecionar(j, "5")
    j._char_hook(Tecla(wx_falso.WXK_RETURN))
    motor = MotorFalso.criados[0]
    j.caixa.SetFocus()
    j._char_hook(Tecla(wx_falso.WXK_ESCAPE))     # para o audio, nao sai
    assert motor.fechado and j.audio is None
    assert wx_falso._foco[0] is j.caixa
    j._char_hook(Tecla(wx_falso.WXK_ESCAPE))     # agora sai da caixa
    assert wx_falso._foco[0] is not j.caixa


def test_esc_so_na_lista_nao_para_o_audio_na_caixa(jm_midia, monkeypatch):
    j = jm_midia
    MotorFalso.criados = []
    monkeypatch.setattr(jm, "Reprodutor", MotorFalso)
    monkeypatch.setattr(jm.wx, "CallLater", lambda *a, **k: None,
                        raising=False)
    assert j.cfg.get("esc_para_audio") == "lista"      # de fabrica
    j.b.publicar(ev.MensagensCarregadas("t1", "10", [voz("5")]))
    j.midias.prontas[("t1", "10", "5")] = "/p/5.ogg"
    selecionar(j, "5")
    j._char_hook(Tecla(wx_falso.WXK_RETURN))
    motor = MotorFalso.criados[0]
    j.caixa.SetFocus()
    j._char_hook(Tecla(wx_falso.WXK_ESCAPE))     # sai da caixa, som continua
    assert not motor.fechado and j.audio is not None
    assert wx_falso._foco[0] is not j.caixa


def test_esc_com_a_opcao_desligada_nunca_para_o_audio(jm_midia, monkeypatch):
    j = jm_midia
    MotorFalso.criados = []
    monkeypatch.setattr(jm, "Reprodutor", MotorFalso)
    monkeypatch.setattr(jm.wx, "CallLater", lambda *a, **k: None,
                        raising=False)
    j.cfg.set("esc_para_audio", "nunca")
    j.b.publicar(ev.MensagensCarregadas("t1", "10", [voz("5")]))
    j.midias.prontas[("t1", "10", "5")] = "/p/5.ogg"
    selecionar(j, "5")
    j._char_hook(Tecla(wx_falso.WXK_RETURN))
    motor = MotorFalso.criados[0]
    j._char_hook(Tecla(wx_falso.WXK_ESCAPE))     # na lista: fecha a conversa
    assert not motor.fechado
    assert j.atual is None


def test_audio_com_opcao_janela_abre_o_player(jm_midia, monkeypatch):
    j = jm_midia
    j.cfg.set("audio_janela", "janela")
    j.b.publicar(ev.MensagensCarregadas("t1", "10", [voz("5")]))
    j.midias.prontas[("t1", "10", "5")] = "/p/5.ogg"
    selecionar(j, "5")
    j._char_hook(Tecla(wx_falso.WXK_RETURN))
    assert [a[0] for a in j.abertas] == ["5"] and j.audio is None


def test_formato_que_o_app_nao_toca_abre_a_janela(jm_midia, monkeypatch):
    j = jm_midia
    monkeypatch.setattr(jm, "Reprodutor", lambda c: (_ for _ in ()).throw(
        jm.FormatoNaoSuportado("m4a")))
    j.b.publicar(ev.MensagensCarregadas("t1", "10", [voz("5")]))
    j.midias.prontas[("t1", "10", "5")] = "/p/5.m4a"
    selecionar(j, "5")
    j._char_hook(Tecla(wx_falso.WXK_RETURN))
    assert [a[0] for a in j.abertas] == ["5"]


def test_enviar_mantem_a_selecao_na_mensagem_atual(jm_midia):
    j = jm_midia
    selecionar(j, "1")                       # mensagem antiga
    j.caixa.SetValue("oi")
    j._enviar_texto()
    assert j._chave_selecionada() == "1"
    # a confirmacao do servico tambem nao move a selecao
    j.b.publicar(ev.MensagemNova(
        msg("9", "oi", conversa="10", minha=True, data=AGORA + 99),
        j.indice[("t1", "10")], enviada_daqui=True)) \
        if "enviada_daqui" in ev.MensagemNova.__dataclass_fields__ else None
    assert j._chave_selecionada() == "1"
    assert wx_falso._foco[0] is j.caixa


def test_nada_move_a_selecao_sozinho(jm_midia):
    j = jm_midia
    for onde in ("1", "3"):                  # no meio e no fim
        selecionar(j, onde)
        antes = j._chave_selecionada()
        i = j.lista_msgs.GetSelection()
        # mensagem de outra pessoa chega com o foco na lista e fora dela
        j.caixa.SetFocus()
        c = j.indice[("t1", "10")]
        j.b.publicar(ev.MensagemNova(msg("7" + onde, "nova", conversa="10",
                                         data=AGORA + 70 + int(onde)), c))
        assert j._chave_selecionada() == antes
        assert j.lista_msgs.GetSelection() == i
        # o servidor devolve mensagens de novo (recarga)
        j.b.publicar(ev.MensagensCarregadas("t1", "10", [
            msg("1", "texto")]))
        assert j._chave_selecionada() == antes


def test_lista_de_mensagens_so_acrescenta_no_fim(jm_midia):
    j = jm_midia
    selecionar(j, "2")
    chamadas = []
    original = j.lista_msgs.Set
    j.lista_msgs.Set = lambda itens: (chamadas.append(1), original(itens))
    c = j.indice[("t1", "10")]
    j.b.publicar(ev.MensagemNova(msg("8", "nova", conversa="10",
                                     data=AGORA + 99), c))
    assert chamadas == []                  # nao refez a lista: sem anuncio
    assert j.lista_msgs.itens[-1].endswith("nova") or "nova" in \
        j.lista_msgs.itens[-1]
    assert j._chave_selecionada() == "2"


def _abrir_ana(j, n=6):
    j.lista_conv.SetFocus()
    j.lista_conv.SetSelection(0)
    j._char_hook(Tecla(wx_falso.WXK_RETURN))
    j.b.publicar(ev.MensagensCarregadas("t1", "10", [
        msg(str(i), "texto %d" % i, conversa="10") for i in range(1, n + 1)]))


def test_conversa_cheia_mensagem_nova_nao_refaz_a_lista(j):
    # com a lista cheia, a nova tirava a mais antiga do comeco, a lista era
    # refeita e o leitor de tela lia de novo a mensagem em foco
    por_vez = j._mensagens_por_vez()
    _abrir_ana(j, por_vez + 20)
    j.selecao_automatica = False
    j.lista_msgs.SetSelection(j.mapa.index("30"))
    antes = j.lista_msgs.GetCount()
    chamadas = []
    original = j.lista_msgs.Set
    j.lista_msgs.Set = lambda itens: (chamadas.append(1), original(itens))
    c = j.indice[("t1", "10")]
    for k in range(3):
        j.b.publicar(ev.MensagemNova(msg(str(500 + k), "nova %d" % k,
                                         conversa="10"), c))
    assert chamadas == []
    assert j._chave_selecionada() == "30"
    assert j.lista_msgs.GetCount() == antes + 3
    assert j.lista_msgs.itens[-1].endswith("nova 2")


def test_reabre_no_ponto_em_que_parou(j):
    _abrir_ana(j)
    j.lista_msgs.SetSelection(j.mapa.index("2"))
    j.selecao_automatica = False
    j._char_hook(Tecla(wx_falso.WXK_ESCAPE))          # fecha a conversa
    assert j.banco.posicao("t1", "10") == "2"
    _abrir_ana(j)
    assert j._chave_selecionada() == "2"


def test_parou_no_fim_com_novas_abre_no_marcador(j):
    _abrir_ana(j)
    j.lista_msgs.SetSelection(j.lista_msgs.GetCount() - 1)
    j._char_hook(Tecla(wx_falso.WXK_ESCAPE))
    assert j.banco.posicao("t1", "10") == ""
    # chegaram mensagens novas enquanto estava fora
    j.indice[("t1", "10")].nao_lidas = 2
    j.lista_conv.SetSelection(0)
    j._char_hook(Tecla(wx_falso.WXK_RETURN))
    j.b.publicar(ev.MensagensCarregadas("t1", "10", [
        msg(str(i), "texto %d" % i, conversa="10") for i in range(1, 9)]))
    assert j._chave_selecionada() == jm.MARCADOR     # com nao lidas: marcador


def test_primeira_vez_continua_no_marcador(j):
    assert j.banco.posicao("t1", "10") is None
    _abrir_ana(j)
    assert j._chave_selecionada() == jm.MARCADOR and j.marcador_id == "5"


def test_ponto_que_sumiu_cai_no_marcador_ou_fim(j):
    j.banco.salvar_posicao("t1", "20", "999")
    j.lista_conv.SetSelection(1)
    j._char_hook(Tecla(wx_falso.WXK_RETURN))
    j.b.publicar(ev.MensagensCarregadas("t1", "20", [
        msg("1", "a", conversa="20"), msg("2", "b", conversa="20")]))
    assert j._chave_selecionada() == "2"


def test_alt2_marcador_na_conversa_e_proxima_na_lista(j):
    _abrir_ana(j)
    j.lista_msgs.SetSelection(0)
    j.selecao_automatica = False
    j.caixa.SetFocus()
    j._ir_nao_lidas()
    assert j._chave_selecionada() == jm.MARCADOR
    assert wx_falso._foco[0] is j.lista_msgs
    # sem marcador: avisa
    j.marcador_id = None
    j._preencher_mensagens()
    j._ir_nao_lidas()
    # na lista de conversas: proxima com nao lidas
    j.indice[("t1", "20")].nao_lidas = 4
    j.lista_conv.SetFocus()
    j.lista_conv.SetSelection(0)
    j._ir_nao_lidas()
    assert j._conversa_selecionada().id == "20"


def test_lista_de_conversas_abre_no_topo_com_o_foco(j):
    # nao lembra qual conversa estava selecionada: sempre o topo da lista
    j.lista_conv.SetSelection(1)
    j.cx_conta.SetFocus()
    j.comecar()
    assert j.lista_conv.GetSelection() == 0
    assert j.lista_conv.HasFocus()


def test_botao_sair_depois_da_busca_fecha_a_janela(j):
    assert j.botao_sair.GetLabel() == "Sair (Ctrl+Q)"
    fechou = []
    j.Close = lambda *a, **k: fechou.append(True) or True
    j.botao_sair.ligacoes[jm.wx.EVT_BUTTON](None)
    assert fechou == [True]


def test_foco_vem_mesmo_se_o_servico_demora(j):
    j.lista_conv.SetFocus()
    j.lista_conv.SetSelection(0)
    j._char_hook(Tecla(wx_falso.WXK_RETURN))
    assert wx_falso._foco[0] is j.lista_conv
    j._dar_foco_as_mensagens(j.atual)               # passou o tempo limite
    assert wx_falso._foco[0] is j.lista_msgs
    j._dar_foco_as_mensagens(j.atual)               # nao repete


def test_com_uma_so_nao_lida_abre_no_marcador_mesmo_se_parou_no_fim(j):
    j.banco.salvar_posicao("t1", "10", "")          # tinha parado no fim
    j.indice[("t1", "10")].nao_lidas = 1
    j.lista_conv.SetSelection(0)
    j._char_hook(Tecla(wx_falso.WXK_RETURN))
    j.b.publicar(ev.MensagensCarregadas("t1", "10", [
        msg("1", "antiga", conversa="10"), msg("2", "nova", conversa="10")]))
    assert j._chave_selecionada() == jm.MARCADOR
    assert j.lista_msgs.selecionado().startswith("Início das mensagens")


def test_sem_nao_lidas_abre_no_ponto_guardado(j):
    j.banco.salvar_posicao("t1", "20", "1")
    j.lista_conv.SetSelection(1)
    j._char_hook(Tecla(wx_falso.WXK_RETURN))
    j.b.publicar(ev.MensagensCarregadas("t1", "20", [
        msg("1", "a", conversa="20"), msg("2", "b", conversa="20")]))
    assert j._chave_selecionada() == "1"


def test_parou_no_fim_sem_novas_abre_na_ultima(j):
    _abrir_ana(j)
    j.lista_msgs.SetSelection(j.lista_msgs.GetCount() - 1)
    j._char_hook(Tecla(wx_falso.WXK_ESCAPE))
    j.lista_conv.SetSelection(0)
    j._char_hook(Tecla(wx_falso.WXK_RETURN))
    j.b.publicar(ev.MensagensCarregadas("t1", "10", [
        msg(str(i), "texto %d" % i, conversa="10") for i in range(1, 8)]))
    assert j._chave_selecionada() == "7"


def test_resposta_mostra_a_mensagem_original(j):
    j.lista_conv.SetSelection(0)
    j._char_hook(Tecla(wx_falso.WXK_RETURN))
    longa = "texto muito comprido " * 10
    r = msg("4", "concordo", conversa="10")
    r.resposta_a = "3"
    j.b.publicar(ev.MensagensCarregadas("t1", "10", [
        msg("3", longa, conversa="10"), r]))
    linha = [x for x in j.lista_msgs.itens if "concordo" in x][0]
    assert 'concordo, em resposta a Ana: "texto muito comprido' in linha
    assert linha.endswith('…"')
    assert len(linha) < 200


def test_resposta_a_mensagem_fora_da_lista_usa_o_banco(j):
    j.banco.salvar_mensagens([msg("1", "pergunta antiga", conversa="10")])
    r = msg("40", "sim", conversa="10")
    r.resposta_a = "1"
    j._mesclar(("t1", "10"), [r])
    j.atual = ("t1", "10")
    j._preencher_mensagens()
    assert any('"pergunta antiga"' in x for x in j.lista_msgs.itens)
    r.resposta_a = "999"                              # nao existe em lugar algum
    j._preencher_mensagens()
    assert any("em resposta a uma mensagem mais antiga" in x
               for x in j.lista_msgs.itens)


def _preparar_sequencia(j, monkeypatch):
    MotorFalso.criados = []
    monkeypatch.setattr(jm, "Reprodutor", MotorFalso)
    monkeypatch.setattr(jm.wx, "CallLater", lambda *a, **k: None,
                        raising=False)
    j.b.publicar(ev.MensagensCarregadas("t1", "10", [
        voz("5"), msg("6", "texto"), voz("7"), foto("8")]))
    for i in ("5", "7"):
        j.midias.prontas[("t1", "10", i)] = "/p/%s.ogg" % i
    selecionar(j, "5")
    j._char_hook(Tecla(wx_falso.WXK_RETURN))
    return MotorFalso.criados[0]


def test_audios_tocam_em_sequencia(jm_midia, monkeypatch):
    j = jm_midia
    primeiro = _preparar_sequencia(j, monkeypatch)
    primeiro.terminou = True
    j._vigiar_audio(primeiro)                    # acabou o primeiro
    assert len(MotorFalso.criados) == 2          # pulou o texto, tocou o 7
    assert MotorFalso.criados[1].caminho == "/p/7.ogg"
    assert j._chave_selecionada() == "5"         # selecao nao se mexeu
    segundo = MotorFalso.criados[1]
    segundo.terminou = True
    j._vigiar_audio(segundo)                     # nao ha mais audios
    assert len(MotorFalso.criados) == 2 and j.audio is None


def test_sequencia_desligada_para_no_fim(jm_midia, monkeypatch):
    j = jm_midia
    j.cfg.set("audio_sequencia", "nao")
    primeiro = _preparar_sequencia(j, monkeypatch)
    primeiro.terminou = True
    j._vigiar_audio(primeiro)
    assert len(MotorFalso.criados) == 1 and j.audio is None


def test_sequencia_baixa_o_proximo_se_preciso(jm_midia, monkeypatch):
    j = jm_midia
    primeiro = _preparar_sequencia(j, monkeypatch)
    del j.midias.prontas[("t1", "10", "7")]
    primeiro.terminou = True
    j._vigiar_audio(primeiro)
    assert j.midias.baixados[-1] == "7"


def test_ir_para_a_mensagem_respondida(j):
    j.lista_conv.SetSelection(0)
    j._char_hook(Tecla(wx_falso.WXK_RETURN))
    r = msg("4", "concordo", conversa="10")
    r.resposta_a = "2"
    j.b.publicar(ev.MensagensCarregadas("t1", "10", [
        msg("1", "a", conversa="10"), msg("2", "alvo", conversa="10"),
        msg("3", "b", conversa="10"), r]))
    selecionar(j, "4")
    j._ir_para_respondida()
    assert j._chave_selecionada() == "2"
    j._ir_para_respondida()                       # nao e resposta
    assert j._chave_selecionada() == "2"


def test_ir_para_respondida_fora_da_lista_busca_no_banco(j):
    j.banco.salvar_mensagens([msg("1", "velha", conversa="10")])
    r = msg("40", "sim", conversa="10")
    r.resposta_a = "1"
    j._mesclar(("t1", "10"), [r])
    j.atual = ("t1", "10")
    j._preencher_mensagens("ultima")
    j._ir_para_respondida()
    assert j._chave_selecionada() == "1"
    r.resposta_a = "999"
    j._preencher_mensagens("ultima")
    j._ir_para_respondida()                       # nao existe: avisa e fica
    assert j._chave_selecionada() == "40"


def test_esc_volta_da_mensagem_respondida(j):
    j.lista_conv.SetSelection(0)
    j._char_hook(Tecla(wx_falso.WXK_RETURN))
    r = msg("4", "concordo", conversa="10")
    r.resposta_a = "2"
    j.b.publicar(ev.MensagensCarregadas("t1", "10", [
        msg("1", "a", conversa="10"), msg("2", "alvo", conversa="10"),
        msg("3", "b", conversa="10"), r]))
    selecionar(j, "4")
    j._ir_para_respondida()
    assert j._chave_selecionada() == "2"
    j._char_hook(Tecla(wx_falso.WXK_ESCAPE))      # volta para a resposta
    assert j._chave_selecionada() == "4" and j.atual is not None
    j._char_hook(Tecla(wx_falso.WXK_ESCAPE))      # agora fecha a conversa
    assert j.atual is None


def test_rotulo_da_mencao_nome_usuario_e_telefone_por_ultimo():
    from aurora_social.interface import dialogos
    assert dialogos.rotulo_mencao(
        {"nome": "Ana Silva", "usuario": "ana", "telefone": "+5551999"}) == \
        "Ana Silva, @ana, +5551999"
    assert dialogos.rotulo_mencao({"nome": "+5551999",
                                   "telefone": "+5551999"}) == "+5551999"
    assert dialogos.rotulo_mencao({"usuario": "bia"}) == "@bia"
    assert dialogos.rotulo_mencao({}) == "Contato sem nome"


def test_detalhes_junta_links_do_texto_e_escondidos(j, monkeypatch):
    j.lista_conv.SetSelection(0)
    j._char_hook(Tecla(wx_falso.WXK_RETURN))
    x = msg("4", "veja https://a.com e aqui", conversa="10")
    m.guardar_extras(x, links=[("https://escondido.com", "aqui"),
                               ("https://a.com", "https://a.com")],
                     botoes=[("Site", "https://s.com")],
                     mencoes=[{"nome": "Bia", "id": "77"}])
    j.b.publicar(ev.MensagensCarregadas("t1", "10", [x]))
    chamadas = []
    monkeypatch.setattr(jm.dialogos, "mostrar_texto",
                        lambda *a, **k: chamadas.append(k) or None)
    selecionar(j, "4")
    j._detalhes()
    k = chamadas[0]
    assert k["links"] == [("https://escondido.com", "aqui"),
                          ("https://a.com", "https://a.com")]
    assert k["botoes"] == [("Site", "https://s.com")]
    assert k["mencoes"] == [{"nome": "Bia", "id": "77"}]


def test_enter_na_mencao_abre_conversa_nova_no_mesmo_servico(j, monkeypatch):
    j.lista_conv.SetSelection(0)
    j._char_hook(Tecla(wx_falso.WXK_RETURN))
    x = msg("4", "oi @Bia", conversa="10")
    j.b.publicar(ev.MensagensCarregadas("t1", "10", [x]))
    monkeypatch.setattr(jm.wx, "CallAfter", lambda f, *a: f(*a),
                        raising=False)
    monkeypatch.setattr(jm.dialogos, "mostrar_texto",
                        lambda *a, **k: {"nome": "Bia", "id": "77"})
    selecionar(j, "4")
    j._detalhes()
    assert j.atual == ("t1", "77")
    assert j.indice[("t1", "77")].nome == "Bia"
    assert ("carregar", "77", 100) in j.contas.p.pedidos
    # a mencao de uma conversa que ja existe so abre essa conversa
    j._fechar_conversa()
    j._abrir_conversa_da_mencao(x, {"nome": "Ana", "id": "20"})
    assert j.atual == ("t1", "20")


def test_mencao_sem_id_avisa_e_nao_abre(j):
    ditas = []
    j.fala.falar = lambda t, interromper=False: ditas.append(t)
    x = msg("4", "oi", conversa="10")
    j._abrir_conversa_da_mencao(x, {"nome": "Bia"})
    assert j.atual is None and "Não consegui localizar" in ditas[-1]


def test_foto_com_link_na_legenda_avisa_na_lista_e_detalhes_traz_o_link(
        j, monkeypatch):
    j.lista_conv.SetSelection(0)
    j._char_hook(Tecla(wx_falso.WXK_RETURN))
    x = msg("5", "veja https://a.com/x", conversa="10")
    x.tipo = m.FOTO
    j.b.publicar(ev.MensagensCarregadas("t1", "10", [x]))
    linhas = [j.lista_msgs.GetString(i)
              for i in range(j.lista_msgs.GetCount())]
    assert any("com 1 link (Tab)" in l for l in linhas), linhas
    chamadas = []
    monkeypatch.setattr(jm.dialogos, "mostrar_texto",
                        lambda *a, **k: chamadas.append(k) or None)
    selecionar(j, "5")
    j._detalhes()
    assert chamadas[0]["links"] == [("https://a.com/x", "https://a.com/x")]


def test_enter_abre_a_midia_mesmo_com_link_e_texto_abre_caixa_somente_leitura(
        j, monkeypatch):
    j.lista_conv.SetSelection(0)
    j._char_hook(Tecla(wx_falso.WXK_RETURN))
    x = msg("5", "veja https://a.com/x", conversa="10")
    x.tipo = m.FOTO
    sem = msg("6", "so a foto", conversa="10")
    sem.tipo = m.FOTO
    txt = msg("7", "texto inteiro da mensagem", conversa="10")
    j.b.publicar(ev.MensagensCarregadas("t1", "10", [x, sem, txt]))
    abertas, detalhes, caixas = [], [], []
    monkeypatch.setattr(j, "_abrir_midia", lambda *a, **k: abertas.append(1))
    monkeypatch.setattr(j, "_detalhes", lambda: detalhes.append(1))
    monkeypatch.setattr(
        jm.dialogos, "mostrar_mensagem",
        lambda pai, titulo, texto, copiar: caixas.append(
            (titulo, texto, copiar)))
    selecionar(j, "5")                    # foto com link: abre a midia
    j._detalhes_ou_marcador()
    assert len(abertas) == 1 and not detalhes and not caixas
    selecionar(j, "6")
    j._detalhes_ou_marcador()
    assert len(abertas) == 2
    selecionar(j, "7")                    # so texto: caixa somente leitura
    j._detalhes_ou_marcador()
    assert len(abertas) == 2 and not detalhes
    assert caixas == [("Mensagem de Ana", "texto inteiro da mensagem",
                       j._copiar_texto)]


def test_copiar_texto_da_caixa_fala_e_vai_para_a_area_de_transferencia(
        j, monkeypatch):
    ditas, copiados = [], []

    class Area:
        def Open(self):
            return True

        def SetData(self, d):
            copiados.append(d)

        def Flush(self):
            return True

        def Close(self):
            pass
    monkeypatch.setattr(jm.wx, "TheClipboard", Area(), raising=False)
    monkeypatch.setattr(jm.wx, "TextDataObject", lambda t: t, raising=False)
    j.fala.falar = lambda t, interromper=False: ditas.append(t)
    j._copiar_texto("conteudo")
    assert copiados == ["conteudo"] and ditas == ["Texto copiado."]


def test_copiar_transcricao_ou_descricao_tem_slot_de_atalho(j, monkeypatch):
    assert "copiar_ia" in j.atalhos.acoes
    assert j.atalhos.efetivo("copiar_ia") == ""
    j._aplicar_opcao("atalhos", {"copiar_ia": "Ctrl+Alt+T"})
    assert j.itens["copiar_ia"].rotulo.endswith("	Ctrl+Alt+T")
    copiados, ditas = [], []
    monkeypatch.setattr(j, "_copiar_texto",
                        lambda t, aviso="": copiados.append((t, aviso)))
    j.fala.falar = lambda t, interromper=False: ditas.append(t)
    voz = m.Mensagem("t1", "10", "v1", autor="Ana", tipo=m.VOZ)
    j._copiar_texto_ia(voz)
    assert copiados == [] and "não tem transcrição" in ditas[-1]
    m.atualizar_extras(voz, ia={"texto": "olá, tudo bem?",
                                "genero": "audio"})
    j._copiar_texto_ia(voz)
    assert copiados == [("olá, tudo bem?", "Transcrição copiada.")]
    foto = m.Mensagem("t1", "10", "f1", autor="Ana", tipo=m.FOTO)
    m.atualizar_extras(foto, ia={"texto": "um gato", "genero": "imagem"})
    j._copiar_texto_ia(foto)
    assert copiados[-1] == ("um gato", "Descrição copiada.")


def test_transcrever_ou_descrever_tem_slot_de_atalho(
        j, monkeypatch, tmp_path):
    chave = "transcrever_descrever"
    assert chave in j.atalhos.acoes
    assert j.atalhos.efetivo(chave) == ""
    j._aplicar_opcao("atalhos", {chave: "Ctrl+Alt+Y"})
    assert j.itens[chave].rotulo.endswith("\tCtrl+Alt+Y")

    x, _ = _ia_pronta(j, monkeypatch, tmp_path)
    j.lista_msgs.SetSelection(j.mapa.index("7"))
    feitos = []
    monkeypatch.setattr(j, "_ia_processar",
                        lambda y: feitos.append(("processar", y.id)))
    monkeypatch.setattr(j, "_ia_ver",
                        lambda y: feitos.append(("ver", y.id)))
    j._transcrever_descrever()
    assert feitos == [("processar", "7")]
    m.atualizar_extras(x, ia={"texto": "ola, tudo bem?", "genero": "audio"})
    j._transcrever_descrever()
    assert feitos[-1] == ("ver", "7")

    monkeypatch.setattr(j, "_mensagem_selecionada", lambda: None)
    ditas = []
    j.fala.falar = lambda t, interromper=False: ditas.append(t)
    j._transcrever_descrever()
    assert "Nenhuma mensagem selecionada" in ditas[-1]


def _preparar_fila_de_ia(j, monkeypatch, mensagens):
    """Deixa as mensagens prontas para a fila, sem chamar provedor de verdade."""
    _abrir_com_caixa(j)
    j.b.publicar(ev.MensagensCarregadas("t1", "20", mensagens))
    jm.wx.mensagens.clear()
    monkeypatch.setattr(j, "_ia_tem_provedor", lambda g: True)
    monkeypatch.setattr(j, "_externos_do_genero", lambda g: {})
    monkeypatch.setattr(j, "_consentir_midias", lambda ms: True)
    monkeypatch.setattr(j, "_ia_resultado", lambda *a, **k: None)
    j.fala.falar = lambda t, interromper=False: None


def test_transcrever_em_fila_as_mensagens_marcadas(j, monkeypatch):
    a, b = [m.Mensagem("t1", "20", i, tipo=m.VOZ, autor="Ana")
            for i in ("6", "7")]
    _preparar_fila_de_ia(j, monkeypatch, [a, b])
    feitos = []

    def processar(x):
        feitos.append(x.id)
        j._ia_ocupadas.add(x.chave)
    monkeypatch.setattr(j, "_ia_processar", processar)
    ditas = []
    j.fala.falar = lambda t, interromper=False: ditas.append(t)
    j.modo_msg, j.marc_msg = True, {a.id, b.id}
    j.lista_msgs.SetFocus()

    j._transcrever_descrever()
    assert feitos == ["6"]   # a segunda espera a primeira acabar
    assert not j.marc_msg and not j.modo_msg
    assert "2 mensagens na fila" in ditas[0]

    pronto = types.SimpleNamespace(texto="oi", provedor="p", modelo="q")
    j._ia_pronto(a, "audio", pronto, None)
    assert feitos == ["6", "7"]
    assert j._fila_ia is not None
    j._ia_pronto(b, "audio", pronto, None)
    assert j._fila_ia is None
    assert "2 de 2 processadas." in ditas[-1]
    assert jm.wx.mensagens == ["2 de 2 processadas."]


def test_fila_de_transcricao_falhas_geram_um_unico_aviso_no_fim(
        j, monkeypatch):
    a, b = [m.Mensagem("t1", "20", i, tipo=m.VOZ, autor="Ana")
            for i in ("6", "7")]
    _preparar_fila_de_ia(j, monkeypatch, [a, b])
    feitos = []

    def processar(x):
        feitos.append(x.id)
        j._ia_ocupadas.add(x.chave)
    monkeypatch.setattr(j, "_ia_processar", processar)
    j.modo_msg, j.marc_msg = True, {a.id, b.id}
    j.lista_msgs.SetFocus()

    j._transcrever_descrever()
    j._ia_pronto(a, "audio", None, "falhou a primeira")
    assert jm.wx.mensagens == []        # segue sem caixa modal no meio
    assert feitos == ["6", "7"]
    j._ia_pronto(b, "audio", None, "falhou a segunda")
    assert j._fila_ia is None
    assert jm.wx.mensagens == ["0 de 2 processadas; 2 falharam."]


def test_fila_de_transcricao_pula_as_que_ja_tem_texto_e_sem_midia(
        j, monkeypatch):
    a, b = [m.Mensagem("t1", "20", i, tipo=m.VOZ, autor="Ana")
            for i in ("6", "7")]
    texto = msg("8", "oi", conversa="20")
    _preparar_fila_de_ia(j, monkeypatch, [a, b, texto])
    m.atualizar_extras(a, ia={"genero": "audio", "texto": "pronta"})
    feitos = []

    def processar(x):
        feitos.append(x.id)
        j._ia_ocupadas.add(x.chave)
    monkeypatch.setattr(j, "_ia_processar", processar)
    ditas = []
    j.fala.falar = lambda t, interromper=False: ditas.append(t)
    j.modo_msg, j.marc_msg = True, {a.id, b.id, texto.id}
    j.lista_msgs.SetFocus()

    j._transcrever_descrever()
    assert feitos == ["7"]
    assert "1 mensagem na fila" in ditas[0]
    assert "1 mensagem já tinha texto" in ditas[0]
    assert "1 mensagem sem mídia" in ditas[0]
    j._ia_pronto(b, "audio", types.SimpleNamespace(
        texto="oi", provedor="p", modelo="q"), None)


def test_opcao_do_menu_de_selecao_transcreve_sem_exigir_foco(j, monkeypatch):
    a, b = [m.Mensagem("t1", "20", i, tipo=m.VOZ, autor="Ana")
            for i in ("6", "7")]
    _preparar_fila_de_ia(j, monkeypatch, [a, b])
    feitos = []

    def processar(x):
        feitos.append(x.id)
        j._ia_ocupadas.add(x.chave)
    monkeypatch.setattr(j, "_ia_processar", processar)
    j.modo_msg, j.marc_msg = True, {a.id, b.id}
    j.lista_conv.SetFocus()          # o popup tira o foco da lista de mensagens

    opcoes = [o for o in j._opcoes_em_massa_msg()
              if o[0].startswith("Transcrever")]
    assert len(opcoes) == 1 and opcoes[0][0] == \
        "Transcrever ou descrever 2 mensagens"
    opcoes[0][1]()
    assert feitos == ["6"]


def test_fila_de_transcricao_segue_apos_download_com_erro(j, monkeypatch):
    a, b = [m.Mensagem("t1", "20", i, tipo=m.VOZ, autor="Ana")
            for i in ("6", "7")]
    _preparar_fila_de_ia(j, monkeypatch, [a, b])
    feitos = []

    def processar(x):
        feitos.append(x.id)
        if len(feitos) == 1:
            j._ia_pendentes[x.chave] = (x, False)
        else:
            j._ia_ocupadas.add(x.chave)
    monkeypatch.setattr(j, "_ia_processar", processar)
    j.modo_msg, j.marc_msg = True, {a.id, b.id}
    j.lista_msgs.SetFocus()

    j._transcrever_descrever()
    assert feitos == ["6"]
    j.b.publicar(ev.MidiaBaixada("t1", "20", "6", erro="sem rede"))
    assert feitos == ["6", "7"]
    assert j._fila_ia is not None
    assert jm.wx.mensagens == []     # erro de download nao abre caixa pela fila
    j._ia_pronto(b, "audio", types.SimpleNamespace(
        texto="oi", provedor="p", modelo="q"), None)
    assert j._fila_ia is None
    assert jm.wx.mensagens == ["1 de 2 processadas; 1 falhou."]


def test_detalhes_pedem_ao_provedor_o_nome_de_quem_recebeu(j, monkeypatch):
    j.lista_conv.SetSelection(0)
    j._char_hook(Tecla(wx_falso.WXK_RETURN))
    x = msg("7", "oi", minha=True, conversa="10")
    j.b.publicar(ev.MensagensCarregadas("t1", "10", [x]))
    j.banco.salvar_recibos("t1", "10", ["7"], "5551@s.whatsapp.net",
                           "entregue", AGORA)
    j.contas.p.nome_de_participante = lambda q: "Ana Silva"
    chamadas = []
    monkeypatch.setattr(jm.dialogos, "mostrar_texto",
                        lambda *a, **k: chamadas.append(a) or None)
    selecionar(j, "7")
    j._detalhes()
    assert "Entregue a Ana Silva em" in chamadas[0][2]


def _conversa_com_botoes(j):
    j.lista_conv.SetSelection(0)
    j._char_hook(Tecla(wx_falso.WXK_RETURN))
    x = msg("8", "Você confirma?", conversa="10")
    m.guardar_extras(x, acoes=[{"tipo": "modelo", "rotulo": "Sim & não",
                                "id": "s", "indice": 0},
                               {"tipo": "lista", "rotulo": "Particular",
                                "id": "p", "indice": 0}])
    j.b.publicar(ev.MensagensCarregadas("t1", "10", [x, msg("9", "oi")]))
    return x


def test_botao_de_localizacao_abre_a_janela_e_a_atualiza(j, monkeypatch):
    from aurora_social.interface import janela as modulo
    from aurora_social.nucleo import eventos as ev2
    from aurora_social.nucleo import localizacao as loc
    abertas = []

    class Dialogo:
        def __init__(self, pai, quem, acao, falar):
            self.quem, self.acao, self.recebidas = quem, acao, []
            abertas.append(self)

        def ShowModal(self):
            nova = m.Mensagem("t1", "10", "9", autor="Ana", tipo=m.OUTRO,
                              texto=loc.TITULO_AO_VIVO)
            m.guardar_extras(nova, acoes=[{
                "tipo": loc.ACAO_VER, "rotulo": loc.ROTULO_VER, "lat": 2.0,
                "lon": 3.0}])
            outra = m.Mensagem("t1", "10", "8", tipo=m.OUTRO)
            m.guardar_extras(outra, acoes=[{
                "tipo": loc.ACAO_VER, "rotulo": loc.ROTULO_VER, "lat": 9.0,
                "lon": 9.0}])
            j._ev_atualizada(ev2.MensagemAtualizada("t1", "10", outra,
                                                    "localizacao"))
            j._ev_atualizada(ev2.MensagemAtualizada("t1", "10", nova,
                                                    "localizacao"))

        def atualizar(self, acao):
            self.recebidas.append(acao["lat"])

        def Destroy(self):
            pass
    monkeypatch.setattr(modulo, "DialogoLocalizacao", Dialogo)
    x = m.Mensagem("t1", "10", "9", autor="Ana", tipo=m.OUTRO,
                   texto=loc.TITULO_AO_VIVO)
    acao = {"tipo": loc.ACAO_VER, "rotulo": loc.ROTULO_VER, "lat": 1.0,
            "lon": 1.0}
    j._tocar_acao(x, acao)
    assert abertas[0].quem == "Ana" and abertas[0].acao["lat"] == 1.0
    assert abertas[0].recebidas == [2.0]
    assert j._acompanhando is None


def test_botoes_da_mensagem_viram_controles_na_ordem_de_tab(j):
    _conversa_com_botoes(j)
    assert "com 2 opções (Tab)" not in j.lista_msgs.itens[0]   # botão + opção
    assert "com 2 botões (Tab)" in "".join(j.lista_msgs.itens)
    selecionar(j, "9")
    j._atualizar_botoes()
    assert not any(b.visivel for b in j.botoes_acao)
    selecionar(j, "8")
    j._atualizar_botoes()
    assert [b.label for b in j.botoes_acao if b.visivel] == \
        ["Sim && não", "Particular"]
    assert wx_falso._foco[0] is j.lista_msgs        # nada tirou o foco da lista
    selecionar(j, "9")
    j._atualizar_botoes()
    assert not any(b.visivel for b in j.botoes_acao)


def test_botao_focado_que_some_devolve_o_foco_para_a_lista(j):
    _conversa_com_botoes(j)
    selecionar(j, "8")
    j._atualizar_botoes()
    j.botoes_acao[1].SetFocus()
    selecionar(j, "9")
    j._atualizar_botoes()
    assert wx_falso._foco[0] is j.lista_msgs


def test_tocar_botao_envia_direto_sem_confirmar_e_fala_o_resultado(j):
    _conversa_com_botoes(j)
    ditas = []
    j.fala.falar = lambda t, interromper=False: ditas.append(t)
    selecionar(j, "8")
    j._atualizar_botoes()
    antes = len(wx_falso.mensagens)
    j._tocar_botao(0)
    assert ("acao", "8", "Sim & não") in j.contas.p.pedidos
    assert len(wx_falso.mensagens) == antes          # nenhuma janela
    assert ditas == []                               # fala so o resultado
    resposta = m.Mensagem("t1", "10", "R1", minha=True, data=AGORA + 50,
                          texto="Sim & não", estado=m.ENVIADA)
    j.b.publicar(ev.MensagemNova(resposta, j.indice[("t1", "10")],
                                 enviada_daqui=True))
    assert ditas == ["Enviado: Sim & não"]
    assert j._acoes_enviadas == []


def test_falha_ao_tocar_botao_fala_o_aviso_e_limpa_a_espera(j):
    _conversa_com_botoes(j)
    ditas = []
    j.fala.falar = lambda t, interromper=False: ditas.append(t)
    selecionar(j, "8")
    j._atualizar_botoes()
    j._tocar_botao(1)
    assert j._acoes_enviadas == [("t1", "10", "Particular")]
    j.b.publicar(ev.EnvioFalhou("t1", "10", "Particular", "erro do WhatsApp",
                                devolver_texto=False))
    assert ditas == ["Não foi possível enviar: erro do WhatsApp."]
    assert j._acoes_enviadas == [] and j.caixa.GetValue() == ""


def test_detalhes_tambem_envia_o_botao_direto(j, monkeypatch):
    _conversa_com_botoes(j)
    monkeypatch.setattr(jm.wx, "CallAfter", lambda f, *a: f(*a),
                        raising=False)
    chamadas = []
    monkeypatch.setattr(
        jm.dialogos, "mostrar_texto",
        lambda *a, **k: chamadas.append(k) or {"_acao": 0})
    selecionar(j, "8")
    j._detalhes()
    assert chamadas[0]["acoes"] == [("Sim & não", False), ("Particular", True)]
    assert ("acao", "8", "Sim & não") in j.contas.p.pedidos


def test_depurar_mensagem_abre_a_janela_com_o_texto(j, monkeypatch):
    j.lista_conv.SetSelection(0)
    j._char_hook(Tecla(wx_falso.WXK_RETURN))
    x = msg("9", "oi", conversa="10")
    j.b.publicar(ev.MensagensCarregadas("t1", "10", [x]))
    chamadas = []
    monkeypatch.setattr(jm.dialogos, "mostrar_depuracao",
                        lambda *a: chamadas.append(a))
    selecionar(j, "9")
    j._depurar_mensagem()
    assert "DEPURAÇÃO DE MENSAGEM" in chamadas[0][2]
    assert "Ligue o Modo de depuração" in chamadas[0][2]


def test_modo_de_depuracao_liga_desliga_e_salva_em_arquivo(j, tmp_path,
                                                           monkeypatch):
    monkeypatch.setenv("AURORA_SOCIAL_PASTA_DEPURACAO", str(tmp_path))
    j._modo_depuracao(True)
    assert j.banco.depuracao is True and j.cfg.get("depuracao") is True
    j.banco.guardar_depuracao("t1", "10", "9", "{}")
    j._salvar_depuracao("conteudo de teste")
    arquivos = list(tmp_path.glob("aurora_social_depuracao_*.txt"))
    assert len(arquivos) == 1 and \
        arquivos[0].read_text(encoding="utf-8") == "conteudo de teste"
    j._modo_depuracao(False)
    assert j.banco.depuracao is False
    assert j.banco.depuracao_de("t1", "10", "9") == ""


def test_registro_detalhado_do_whatsapp_so_grava_a_opcao(j):
    j._log_detalhado(True)
    assert j.cfg.get("log_detalhado_whatsapp") is True
    j._log_detalhado(False)
    assert j.cfg.get("log_detalhado_whatsapp") is False


# ------------------------------------------------------ anexos e gravacao
def _abrir_com_caixa(j):
    j._abrir_conversa(j.indice[("t1", "20")])
    j.b.publicar(ev.MensagensCarregadas("t1", "20", [msg("5", "oi",
                                                          conversa="20")]))


def test_anexar_pelo_botao_envia_foto_e_audio_como_documento(
        j, tmp_path, monkeypatch):
    _abrir_com_caixa(j)
    for nome in ("foto.jpg", "som.mp3"):
        arq = tmp_path / nome
        arq.write_bytes(b"x" * 10)
        monkeypatch.setattr(jm.dialogos, "escolher_arquivos",
                            lambda pai, pasta="", a=str(arq): [a])
        j._anexar_arquivo()
        assert ("arquivo", "20", m.DOCUMENTO, nome, "") in \
            j.contas.p.pedidos


def test_anexar_arquivo_usa_a_caixa_como_legenda(j, tmp_path, monkeypatch):
    _abrir_com_caixa(j)
    pdf = tmp_path / "relatorio.pdf"
    pdf.write_bytes(b"%PDF")
    monkeypatch.setattr(jm.dialogos, "escolher_arquivos",
                        lambda pai, pasta="": [str(pdf)])
    j.caixa.SetValue("o relatório")
    j._anexar_arquivo()
    assert ("arquivo", "20", m.DOCUMENTO, "relatorio.pdf",
            "o relatório") in j.contas.p.pedidos
    assert j.caixa.GetValue() == ""
    assert j.cfg.get("pasta_anexos") == str(tmp_path)
    assert "enviando" in j.lista_msgs.itens[-1]

    enviada = m.Mensagem("t1", "20", "7", minha=True, data=AGORA + 50,
                         texto="o relatório", tipo=m.DOCUMENTO,
                         nome_arquivo="relatorio.pdf", tamanho=4,
                         estado=m.ENVIADA)
    j.b.publicar(ev.MensagemNova(enviada, j.indice[("t1", "20")],
                                 enviada_daqui=True))
    assert not any("enviando" in x for x in j.lista_msgs.itens)
    assert not [x for x in j._mensagens_atuais()
                if x.id.startswith("local-")]


def test_anexar_cancelado_nao_envia(j, monkeypatch):
    _abrir_com_caixa(j)
    monkeypatch.setattr(jm.dialogos, "escolher_arquivos",
                        lambda pai, pasta="": [])
    j._anexar_arquivo()
    assert not [p for p in j.contas.p.pedidos if p[0] == "arquivo"]


def test_anexar_varios_envia_todos_e_legenda_so_no_primeiro(
        j, tmp_path, monkeypatch):
    _abrir_com_caixa(j)
    caminhos = []
    for nome in ("a.pdf", "b.pdf", "c.pdf"):
        arq = tmp_path / nome
        arq.write_bytes(b"%PDF")
        caminhos.append(str(arq))
    monkeypatch.setattr(jm.dialogos, "escolher_arquivos",
                        lambda pai, pasta="": caminhos)
    j.caixa.SetValue("os três")
    j._anexar_arquivo()
    pedidos = [p for p in j.contas.p.pedidos if p[0] == "arquivo"]
    assert [(p[3], p[4]) for p in pedidos] == [
        ("a.pdf", "os três"), ("b.pdf", ""), ("c.pdf", "")]
    assert j.caixa.GetValue() == ""


def test_falha_de_um_dos_varios_arquivos_marca_o_arquivo_certo(j):
    """Varios documentos sem legenda tem o mesmo texto e tipo: a falha e a
    confirmacao tem de achar a mensagem local pelo nome do arquivo."""
    def local(i, nome):
        return m.Mensagem("t1", "20", "local-%d" % i, minha=True,
                          data=AGORA + i, texto="", tipo=m.DOCUMENTO,
                          nome_arquivo=nome, estado=m.ENVIANDO)
    lista = [local(1, "a.pdf"), local(2, "b.pdf"), local(3, "c.pdf")]
    achada = j._local_enviando(lista, "", m.DOCUMENTO, "c.pdf")
    assert achada.nome_arquivo == "c.pdf"
    # sem nome (texto, ou servico que nao informa): o primeiro, como antes
    assert j._local_enviando(lista, "", m.DOCUMENTO).nome_arquivo == "a.pdf"
    # nome que nao bate: cai no comportamento antigo
    assert j._local_enviando(lista, "", m.DOCUMENTO,
                             "x.pdf").nome_arquivo == "a.pdf"


def test_esc_na_lista_limpa_a_busca_e_troca_de_filtro_tambem(j):
    j.campo_busca.SetValue("ana")
    j.busca = "ana"
    assert j._limpar_busca() is True
    assert j.busca == "" and j.campo_busca.GetValue() == ""
    assert j._limpar_busca() is False
    j.campo_busca.SetValue("ana")
    j.busca = "ana"
    j._ao_filtro_tipo()
    assert j.busca == "" and j.campo_busca.GetValue() == ""


def test_arquivo_invalido_e_falado(j, tmp_path):
    _abrir_com_caixa(j)
    ditas = []
    j.fala.falar = lambda t, interromper=False: ditas.append(t)
    j._enviar_arquivo(str(tmp_path / "nao-existe.pdf"))
    assert ditas == ["O arquivo não foi encontrado."]
    assert not [p for p in j.contas.p.pedidos if p[0] == "arquivo"]


def test_gravar_envia_nota_de_voz_sem_legenda(j, tmp_path, monkeypatch):
    import os
    from aurora_social.midia.gravador import MICROFONE, Gravacao
    _abrir_com_caixa(j)
    ogg = tmp_path / "voz-1.ogg"
    with open(os.path.join(os.path.dirname(__file__), "amostras",
                           "voz.ogg"), "rb") as f:
        ogg.write_bytes(f.read())
    vistos = {}

    def falso(pai, nova, titulo, instrucao, fala, microfone=None,
              ao_terminar=None, ocultar=None, falar_preparando=True,
              ao_tempo=None):
        vistos["gravador"] = nova()
        vistos["microfone"] = microfone
        vistos["titulo"] = titulo
        vistos["ocultar"] = ocultar
        vistos["falar_preparando"] = falar_preparando
        vistos["ao_tempo"] = ao_tempo
        ao_terminar(Gravacao(str(ogg), 3.0, -6.0))
    monkeypatch.setattr(jm.dialogos, "gravar_voz", falso)
    j.caixa.SetValue("rascunho que fica")
    j._gravar(MICROFONE)
    assert vistos["gravador"].origem == MICROFONE
    assert vistos["falar_preparando"] is True
    assert callable(vistos["ao_tempo"])    # avisa o titulo da janela principal
    assert vistos["microfone"] is None      # sem caixa de microfone
    assert vistos["gravador"].pasta == config.pasta_temporaria()
    pedido = [p for p in j.contas.p.pedidos if p[0] == "arquivo"][-1]
    assert pedido[2] == m.VOZ and pedido[4] == ""
    assert j.caixa.GetValue() == "rascunho que fica"


def test_gravar_descartado_nao_envia(j, monkeypatch):
    from aurora_social.midia.gravador import SOM_INTERNO
    _abrir_com_caixa(j)
    origens = []

    def falso(pai, nova, *a, microfone=None, ao_terminar=None, **k):
        origens.append((nova().origem, microfone))
        ao_terminar(None)                      # descartada
    monkeypatch.setattr(jm.dialogos, "gravar_voz", falso)
    j._gravar(SOM_INTERNO)
    # a janela do som do computador grava o som com o microfone (a caixa
    # ja vem marcada, pela opcao) e deixa ligar e desligar o microfone
    assert origens == [("som_e_microfone", True)]
    assert not [p for p in j.contas.p.pedidos if p[0] == "arquivo"]


def test_janela_do_som_respeita_a_opcao_do_microfone(j, monkeypatch):
    from aurora_social.midia.gravador import SOM_INTERNO
    _abrir_com_caixa(j)
    vistos = []
    monkeypatch.setattr(
        jm.dialogos, "gravar_voz",
        lambda pai, nova, *a, microfone=None, **k: vistos.append(microfone))
    j.cfg.set("gravar_som_com_microfone", False)
    j._gravar(SOM_INTERNO)
    assert vistos == [False]


def test_janela_de_gravacao_segue_a_opcao_de_falar_preparando(
        j, monkeypatch):
    from aurora_social.midia.gravador import MICROFONE
    _abrir_com_caixa(j)
    vistos = []
    monkeypatch.setattr(
        jm.dialogos, "gravar_voz",
        lambda pai, nova, *a, falar_preparando=True, **k:
            vistos.append(falar_preparando))
    j._gravar(MICROFONE)
    j.cfg.set("falar_voz_preparando", False)
    j._gravar(MICROFONE)
    assert vistos == [True, False]


def test_anuncio_de_voz_enviada_pode_ser_desligado(j, tmp_path):
    from aurora_social.midia import envio
    _abrir_com_caixa(j)
    arquivo = tmp_path / "voz.ogg"
    arquivo.write_bytes(b"OggS" + b"x" * 170)
    voz = envio.Anexo(str(arquivo), m.VOZ, "voz.ogg",
                      "audio/ogg; codecs=opus", arquivo.stat().st_size,
                      segundos=3)
    foto = envio.Anexo(str(arquivo), m.FOTO, "foto.jpg", "image/jpeg", 10)
    ditas = []
    j.fala.falar = lambda t, interromper=False: ditas.append(t)

    j._enviar_anexo(voz)
    assert any("Enviando mensagem de voz" in t for t in ditas)
    ditas.clear()

    j.cfg.set("falar_voz_enviada", False)
    j._enviar_anexo(voz)
    assert not [t for t in ditas if "Enviando mensagem de voz" in t]
    ditas.clear()

    j._enviar_anexo(foto)                 # outros anexos continuam falando
    assert any("Enviando foto" in t for t in ditas)


def test_midia_como_resposta_cita_a_mensagem(j, tmp_path):
    _abrir_com_caixa(j)
    j.resposta_a = j.cache[("t1", "20")][0]
    pdf = tmp_path / "r.pdf"
    pdf.write_bytes(b"%PDF")
    j._enviar_arquivo(str(pdf))
    assert ("arquivo_com", "20", "5", None) in j.contas.p.pedidos
    assert j.resposta_a is None


def test_mencao_na_legenda_e_no_texto_segue_para_o_servico(j, tmp_path):
    _abrir_com_caixa(j)
    men = {"id": "1@s.whatsapp.net", "nome": "Ana", "usuario": ""}
    j.mencoes = [men]
    j.caixa.SetValue("oi @Ana")
    j._enviar_texto()
    assert ("mencoes", "20", [men]) in j.contas.p.pedidos
    assert j.mencoes == []


def test_falha_de_midia_marca_so_a_mensagem_local(j, tmp_path):
    _abrir_com_caixa(j)
    pdf = tmp_path / "r.pdf"
    pdf.write_bytes(b"%PDF")
    j.caixa.SetValue("texto da caixa")
    j.caixa.Clear()
    j._enviar_arquivo(str(pdf))
    j.caixa.SetValue("outro texto")
    j.b.publicar(ev.EnvioFalhou("t1", "20", "", "sem conexão",
                                devolver_texto=False, tipo=m.DOCUMENTO))
    assert j.lista_msgs.itens[-1].endswith("falhou")
    assert j.caixa.GetValue() == "outro texto"


def test_sem_conexao_nao_anexa(j, monkeypatch):
    _abrir_com_caixa(j)
    j.b.publicar(ev.EstadoConta("t1", ev.DESCONECTADA))
    chamado = []
    monkeypatch.setattr(jm.dialogos, "escolher_arquivos",
                        lambda *a, **k: chamado.append(1))
    j._anexar_arquivo()
    assert not chamado


# ------------------------------------------------- links por Tab
def _com_links(id_, tipo=m.TEXTO, texto="", links=(), botoes=()):
    x = m.Mensagem("t1", "20", id_, autor="Ana", data=AGORA + int(id_),
                   tipo=tipo, texto=texto)
    return m.guardar_extras(x, links=links, botoes=botoes)


def test_links_e_botoes_de_endereco_viram_botoes_na_ordem_do_tab(
        j, monkeypatch):
    j._abrir_conversa(j.indice[("t1", "20")])
    foto = _com_links("5", m.FOTO, "veja https://a.com/x",
                      botoes=[("Site oficial", "https://s.com")])
    j.b.publicar(ev.MensagensCarregadas("t1", "20", [
        _com_links("4", texto="sem nada"), foto]))
    selecionar(j, "5")
    j._atualizar_botoes()
    visiveis = [(b.GetLabel(), b.visivel) for b in j.botoes_link
                if getattr(b, "visivel", False)]
    assert [r for r, _ in visiveis] == ["Link: https://a.com/x",
                                        "Botão: Site oficial"]
    aberto, ditas = [], []
    monkeypatch.setattr(jm.dialogos, "abrir_link",
                        lambda url: aberto.append(url) or True)
    j.fala.falar = lambda t, interromper=False: ditas.append(t)
    j._abrir_botao_link(1)
    assert aberto == ["https://s.com"] and ditas == ["Abrindo no navegador."]

    selecionar(j, "4")                     # mensagem sem links: somem
    j._atualizar_botoes()
    assert not any(getattr(b, "visivel", False) for b in j.botoes_link)
    j._abrir_botao_link(0)                 # indice sem botao: nada
    assert aberto == ["https://s.com"]


def test_mencoes_viram_botoes_e_abrem_a_conversa(j, monkeypatch):
    j._abrir_conversa(j.indice[("t1", "20")])
    x = m.Mensagem("t1", "20", "6", autor="Ana", data=AGORA + 6, texto="oi @bia")
    m.guardar_extras(x, mencoes=[{"nome": "Bia", "usuario": "bia", "id": "77"}])
    j.b.publicar(ev.MensagensCarregadas("t1", "20", [x]))
    selecionar(j, "6")
    j._atualizar_botoes()
    assert [b.GetLabel() for b in j.botoes_mencao
            if getattr(b, "visivel", False)] == ["Iniciar conversa com Bia, @bia"]
    abertas = []
    monkeypatch.setattr(j, "_abrir_conversa_da_mencao",
                        lambda msg, p: abertas.append(p["id"]))
    j._abrir_botao_mencao(0)
    j._abrir_botao_mencao(3)               # indice sem botao: nada
    assert abertas == ["77"]


def test_link_que_nao_abre_e_avisado(j, monkeypatch):
    j._abrir_conversa(j.indice[("t1", "20")])
    j.b.publicar(ev.MensagensCarregadas("t1", "20", [
        _com_links("5", texto="https://a.com")]))
    selecionar(j, "5")
    j._atualizar_botoes()
    ditas = []
    j.fala.falar = lambda t, interromper=False: ditas.append(t)
    monkeypatch.setattr(jm.dialogos, "abrir_link", lambda url: False)
    j._abrir_botao_link(0)
    assert ditas == ["Não consegui abrir o link."]


# -------------------------------------------------- velocidade do audio
class MotorComVelocidade:
    def __init__(self):
        self.velocidade = 1.0
        self.terminou = False
        self.tocando = True

    def fechar(self):
        pass


def test_mais_rapido_e_mais_lento_respeitam_o_passo(j, monkeypatch):
    # a fala sai 150 ms depois (o JAWS corta a que sai junto do atalho de menu)
    monkeypatch.setattr(jm.wx, "CallLater", lambda ms, f, *a: f(*a),
                        raising=False)
    ditas = []
    j.fala.falar = lambda t, interromper=False: ditas.append(t)
    assert j._velocidade() == 1.0
    j._mudar_velocidade(+1)
    assert j.cfg.get("audio_velocidade") == 1.25
    assert ditas[-1] == "Velocidade 1,25x"
    j.cfg.set("audio_passo_velocidade", 0.5)
    j._mudar_velocidade(+1)
    assert j.cfg.get("audio_velocidade") == 1.5
    j.cfg.set("audio_passo_velocidade", 1.0)
    j._mudar_velocidade(+1)
    assert j.cfg.get("audio_velocidade") == 2.0
    j._mudar_velocidade(+1)
    j._mudar_velocidade(+1)             # 3x e o limite
    assert j.cfg.get("audio_velocidade") == 3.0
    j._aplicar_velocidade(1.0)
    assert j._velocidade() == 1.0 and ditas[-1] == "Velocidade 1x"


def test_velocidade_vale_para_o_audio_que_esta_tocando(j):
    motor = MotorComVelocidade()
    j.audio = (("t1", "10", "9"), motor)
    j._mudar_velocidade(+1)
    assert motor.velocidade == 1.25
    j._mudar_velocidade(-1)
    j._mudar_velocidade(-1)
    assert motor.velocidade == 0.75


def test_volume_da_voz_muda_de_5_em_5_e_fica_guardado(j, monkeypatch):
    monkeypatch.setattr(jm.wx, "CallLater", lambda ms, f, *a: f(*a),
                        raising=False)
    ditas = []
    j.fala.falar = lambda t, interromper=False: ditas.append(t)

    class Motor:
        volume = 1.0

    motor = Motor()
    j.audio = (("t1", "10", "9"), motor)
    j.cfg.set("volume_reproducao", 30)
    j._mudar_volume(+5)
    assert j.cfg.get("volume_reproducao") == 35
    assert motor.volume == 0.35 and ditas[-1] == "Volume 35%"
    j._mudar_volume(-5)
    assert j.cfg.get("volume_reproducao") == 30 and motor.volume == 0.3
    j.cfg.set("volume_reproducao", 0)
    j._mudar_volume(-5)
    assert j.cfg.get("volume_reproducao") == 0 and ditas[-1] == "Volume 0%"
    j.cfg.set("volume_reproducao", 100)
    j._mudar_volume(+5)
    assert j.cfg.get("volume_reproducao") == 100 and motor.volume == 1.0


def test_voz_nova_toca_com_o_volume_guardado(jm_midia, monkeypatch):
    MotorFalso.criados = []
    monkeypatch.setattr(jm, "Reprodutor", MotorFalso)
    monkeypatch.setattr(jm.wx, "CallLater", lambda *a, **k: None,
                        raising=False)
    j = jm_midia
    j.cfg.set("volume_reproducao", 30)
    j.b.publicar(ev.MensagensCarregadas("t1", "10", [voz("5")]))
    j.midias.prontas[("t1", "10", "5")] = "/p/5.ogg"
    selecionar(j, "5")
    j._char_hook(Tecla(wx_falso.WXK_RETURN))
    assert MotorFalso.criados[0].volume == 0.3


def test_atalhos_de_volume_nao_tem_tecla_padrao(j):
    for chave in ("volume_mais", "volume_menos"):
        assert chave in j.itens
        assert j.atalhos.efetivo(chave) == ""


def test_trocar_o_passo_leva_a_velocidade_ao_valor_permitido(j, monkeypatch):
    j.cfg.set("audio_velocidade", 1.75)

    def escolher(chave):
        j.cfg.set(chave, 1.0)
    monkeypatch.setattr(j, "_escolher_opcao", escolher)
    j._escolher_passo()
    assert j.cfg.get("audio_velocidade") == 2.0     # 1,75 -> 2 (o mais proximo)


def test_configuracoes_aplicam_com_os_efeitos_dos_menus(j):
    j._aplicar_opcao("midias_baixar", "automatico")
    assert j.cfg.get("midias_baixar") == "automatico"
    j._aplicar_opcao("status_no_titulo", False)
    assert j.cfg.get("status_no_titulo") is False
    j._aplicar_opcao("depuracao", True)
    assert j.banco.depuracao is True
    j._aplicar_opcao("audio_passo_velocidade", 1.0)
    j._aplicar_opcao("audio_velocidade", 1.75)       # nao existe de 1 em 1
    assert j.cfg.get("audio_velocidade") in (1.0, 2.0)


# ------------------------------------------------------ chamadas de voz
class DialogoFalso:
    """Lugar do DialogoChamada: guarda o que a janela pediu para mostrar."""
    abertos = []

    def __init__(self, pai, chamada, acoes, falar, microfones=(),
                 saidas=(), microfone="", saida="", ao_fechar=None, **mais):
        self.chamada, self.acoes, self.falar = chamada, acoes, falar
        self.microfones, self.saidas = list(microfones), list(saidas)
        self.ao_fechar = ao_fechar
        self.mostradas = 0
        self.vivo = True
        DialogoFalso.abertos.append(self)

    def Show(self, v=True):
        pass

    def mostrar(self):
        self.mostradas += 1

    def fechar(self):
        self.vivo = False
        if self.ao_fechar:
            self.ao_fechar()


@pytest.fixture
def chamadas(j, monkeypatch):
    from aurora_social.nucleo import chamadas as ch
    DialogoFalso.abertos = []
    monkeypatch.setattr(jm, "DialogoChamada", DialogoFalso)
    falas, sons = [], []
    monkeypatch.setattr(j.fala, "falar",
                        lambda t, interromper=False: falas.append(t))
    monkeypatch.setattr(jm, "bipe", lambda tipo="nova", valor=None, servico="": sons.append(tipo))
    p = j.contas.p
    p.suporta_chamadas = True
    p.comandos = []
    p.dispositivos_de_audio = lambda: (["Mic A", "Mic B"], ["Saída A"])
    for nome in ("ligar", "atender_chamada", "silenciar_chamada",
                 "trocar_dispositivos"):
        setattr(p, nome, lambda *a, _n=nome: p.comandos.append((_n,) + a))
    p.encerrar_chamada = lambda cid: p.comandos.append(("encerrar", cid))
    return types.SimpleNamespace(j=j, ch=ch, falas=falas, sons=sons, p=p)


def estado(j, estado, conversa="10", entrante=False, motivo="", erro="",
           nome="Ana"):
    j.b.publicar(ev.EstadoChamada("t1", conversa, estado, nome, entrante,
                                  motivo, erro))


def test_ligar_para_a_conversa_aberta(chamadas):
    j = chamadas.j
    j.atual = ("t1", "10")
    j._ligar()
    assert chamadas.p.comandos == [("ligar", "10", "", "")]


def test_ligar_usa_os_dispositivos_escolhidos(chamadas):
    j = chamadas.j
    j.cfg.set("chamada_microfone", "Mic B")
    j.atual = ("t1", "10")
    j._ligar()
    assert chamadas.p.comandos == [("ligar", "10", "Mic B", "")]


def test_ligar_sem_conversa_avisa(chamadas, monkeypatch):
    j = chamadas.j
    j.atual = None
    monkeypatch.setattr(j, "_conversa_selecionada", lambda: None)
    j._ligar()
    assert any("Abra ou selecione" in f for f in chamadas.falas)
    assert chamadas.p.comandos == []


def test_ligar_para_grupo_nao_pode(chamadas):
    j = chamadas.j
    j.indice[("t1", "10")].tipo = "grupo"
    j.atual = ("t1", "10")
    j._ligar()
    assert any("grupos" in f for f in chamadas.falas)
    assert chamadas.p.comandos == []


def test_ligar_sem_suporte_do_servico(chamadas):
    j = chamadas.j
    chamadas.p.suporta_chamadas = False
    j.atual = ("t1", "10")
    j._ligar()
    assert any("ainda não faz chamadas" in f for f in chamadas.falas)


def test_chamada_recebida_abre_a_janela_toca_e_fala(chamadas):
    j, ch = chamadas.j, chamadas.ch
    estado(j, ch.TOCANDO, entrante=True)
    assert len(DialogoFalso.abertos) == 1
    assert chamadas.falas[-1].startswith("Chamada de Ana")
    assert "toque" in chamadas.sons
    assert j.chamada is not None and j.chamada.entrante


def test_sem_a_caixa_da_janela_o_toque_nao_abre_dialogo_e_diz_o_atalho(
        chamadas):
    j, ch = chamadas.j, chamadas.ch
    j.cfg.set("chamada_janela_ao_tocar", False)
    j.atalhos.definir_personalizados({"atender_global": "Ctrl+Alt+A"})
    estado(j, ch.TOCANDO, entrante=True)
    assert DialogoFalso.abertos == []              # nada rouba o foco
    assert "toque" in chamadas.sons
    assert chamadas.falas[-1].startswith("Ana está ligando para você.")
    assert "Para atender" in chamadas.falas[-1]
    assert "Enter atende" not in chamadas.falas[-1]
    # chamada perdida sem janela: segue sem abrir nada
    estado(j, ch.ENCERRADA, entrante=True, motivo=ch.PERDIDA)
    assert DialogoFalso.abertos == []
    # atendida (pelo atalho): a janela abre
    estado(j, ch.TOCANDO, entrante=True, conversa="11")
    estado(j, ch.CONECTANDO, entrante=True, conversa="11")
    assert len(DialogoFalso.abertos) == 1


def test_sem_atalho_de_atender_a_janela_abre_mesmo_desmarcada(chamadas):
    j, ch = chamadas.j, chamadas.ch
    j.cfg.set("chamada_janela_ao_tocar", False)
    j.atalhos.definir_personalizados({})
    estado(j, ch.TOCANDO, entrante=True)
    assert len(DialogoFalso.abertos) == 1


def test_chamada_feita_por_nos_abre_a_janela_mesmo_desmarcada(chamadas):
    j, ch = chamadas.j, chamadas.ch
    j.cfg.set("chamada_janela_ao_tocar", False)
    j.atalhos.definir_personalizados({"atender_global": "Ctrl+Alt+A"})
    estado(j, ch.CHAMANDO, entrante=False)
    assert len(DialogoFalso.abertos) == 1


def test_atender_pede_ao_provedor_com_os_dispositivos(chamadas):
    j, ch = chamadas.j, chamadas.ch
    j.cfg.set("chamada_saida", "Saída A")
    estado(j, ch.TOCANDO, entrante=True)
    DialogoFalso.abertos[0].acoes["atender"]()
    assert chamadas.p.comandos == [("atender_chamada", "10", "", "Saída A")]


def test_recusar_e_desligar_encerram(chamadas):
    j, ch = chamadas.j, chamadas.ch
    estado(j, ch.TOCANDO, entrante=True)
    DialogoFalso.abertos[0].acoes["recusar"]()
    assert chamadas.p.comandos == [("encerrar", "10")]


def test_em_chamada_silenciar_fala_e_atualiza(chamadas):
    j, ch = chamadas.j, chamadas.ch
    estado(j, ch.CHAMANDO)
    estado(j, ch.EM_CHAMADA)
    assert "conectado" in chamadas.sons
    antes = DialogoFalso.abertos[0].mostradas
    j._alternar_mudo()
    assert chamadas.p.comandos[-1] == ("silenciar_chamada", "10", True)
    assert j.chamada.mudo is True
    assert chamadas.falas[-1] == "Microfone silenciado."
    assert DialogoFalso.abertos[0].mostradas > antes
    j._alternar_mudo()
    assert chamadas.falas[-1] == "Microfone ativado."


def test_mudo_antes_de_conectar_nao_faz_nada(chamadas):
    j, ch = chamadas.j, chamadas.ch
    estado(j, ch.CHAMANDO)
    j._alternar_mudo()
    assert not any(c[0] == "silenciar_chamada" for c in chamadas.p.comandos)
    assert any("durante" in f for f in chamadas.falas)


def test_tempo_da_chamada_e_falado(chamadas):
    j, ch = chamadas.j, chamadas.ch
    estado(j, ch.CHAMANDO)
    estado(j, ch.EM_CHAMADA)
    j.chamada.inicio_conexao = j.chamada._agora() - 125
    j._falar_tempo_da_chamada()
    assert chamadas.falas[-1] == "Em chamada há 2 minutos e 5 segundos."


def test_encerrada_mostra_motivo_e_libera_a_janela(chamadas):
    j, ch = chamadas.j, chamadas.ch
    estado(j, ch.CHAMANDO)
    estado(j, ch.ENCERRADA, motivo=ch.SEM_RESPOSTA)
    assert chamadas.falas[-1] == "Ana não atendeu."
    assert j.chamada is None
    assert "desligada" in chamadas.sons
    j._desligar_chamada()          # nada a desligar: so avisa
    assert chamadas.falas[-1] == "Nenhuma chamada em andamento."


def test_fechar_a_janela_ao_encerrar_so_com_a_opcao(chamadas):
    j, ch = chamadas.j, chamadas.ch
    estado(j, ch.CHAMANDO)
    estado(j, ch.ENCERRADA, motivo=ch.CANCELADA)
    assert DialogoFalso.abertos[0].vivo is True       # padrao: fica aberta
    j.cfg.set("fechar_chamada_ao_encerrar", True)
    estado(j, ch.CHAMANDO)
    estado(j, ch.ENCERRADA, motivo=ch.CANCELADA)
    assert DialogoFalso.abertos[-1].vivo is False     # com a opcao: fecha
    assert j.dlg_chamada is None


def test_nova_chamada_depois_de_encerrada_abre_outra_janela(chamadas):
    j, ch = chamadas.j, chamadas.ch
    estado(j, ch.CHAMANDO)
    estado(j, ch.ENCERRADA, motivo=ch.CANCELADA)
    primeiro = DialogoFalso.abertos[0]
    estado(j, ch.TOCANDO, entrante=True)
    assert len(DialogoFalso.abertos) == 2
    assert primeiro.vivo is False


def test_fim_de_chamada_desconhecida_e_ignorado(chamadas):
    j, ch = chamadas.j, chamadas.ch
    estado(j, ch.ENCERRADA, motivo=ch.DESLIGADA)
    assert DialogoFalso.abertos == [] and chamadas.falas == []


def test_trocar_dispositivo_guarda_e_pede_ao_provedor(chamadas):
    j, ch = chamadas.j, chamadas.ch
    estado(j, ch.CHAMANDO)
    estado(j, ch.EM_CHAMADA)
    DialogoFalso.abertos[0].acoes["trocar"]("Mic B", "Saída A")
    assert j.cfg.get("chamada_microfone") == "Mic B"
    assert j.cfg.get("chamada_saida") == "Saída A"
    assert chamadas.p.comandos[-1] == (
        "trocar_dispositivos", "10", "Mic B", "Saída A")


def test_fechar_a_janela_com_chamada_pergunta(chamadas, monkeypatch):
    j, ch = chamadas.j, chamadas.ch
    estado(j, ch.CHAMANDO)
    estado(j, ch.EM_CHAMADA)
    parou = []
    j.contas.parar_todos = lambda: parou.append(True)
    wx_falso.resposta_messagebox[0] = wx_falso.NO
    j._ao_fechar(types.SimpleNamespace(Veto=lambda: parou.append("veto")))
    assert parou == ["veto"]


# ----------------------------------------- reacoes, edicoes e apagadas
def _atualizada(j, motivo, minha=True, emoji="👍", quem="Bruno",
                texto="bom dia"):
    x = msg("5", texto, minha=minha)
    j.b.publicar(ev.MensagemAtualizada("t1", "10", x, motivo, quem, emoji))
    return x


def test_reacao_a_minha_mensagem_e_falada(j, monkeypatch):
    falas = []
    monkeypatch.setattr(j.fala, "falar",
                        lambda t, interromper=False: falas.append(t))
    _atualizada(j, "reacao")
    assert falas == ["Bruno reagiu com 👍 à sua mensagem: bom dia"]


def test_reacao_pode_ser_desligada_nas_opcoes(j, monkeypatch):
    falas = []
    monkeypatch.setattr(j.fala, "falar",
                        lambda t, interromper=False: falas.append(t))
    j.cfg.set("falar_reacoes", False)
    _atualizada(j, "reacao")
    assert falas == []


def test_reacao_a_mensagem_de_outro_nao_e_falada(j, monkeypatch):
    falas = []
    monkeypatch.setattr(j.fala, "falar",
                        lambda t, interromper=False: falas.append(t))
    _atualizada(j, "reacao", minha=False)
    assert falas == []


def test_edicao_atualiza_o_cache_e_a_lista_da_conversa_aberta(j,
                                                              monkeypatch):
    falas = []
    monkeypatch.setattr(j.fala, "falar",
                        lambda t, interromper=False: falas.append(t))
    j._abrir_conversa(j.indice[("t1", "20")])
    j.b.publicar(ev.MensagensCarregadas("t1", "20", [
        msg("4", "antes", conversa="20"),
        msg("5", "oi", minha=False, conversa="20")]))
    nova = msg("5", "oi, tudo bem?", minha=False, conversa="20")
    m.atualizar_extras(nova, editada=True)
    j.b.publicar(ev.MensagemAtualizada("t1", "20", nova, "editada"))
    assert j.cache[("t1", "20")][-1].texto == "oi, tudo bem?"
    assert any("(editada)" in t for t in j.lista_msgs.itens)
    assert falas[-1] == "Ana editou uma mensagem."


# --------------------------------------- o leitor de tela e informado
def test_anuncio_de_voz_diz_quem_enviou_e_quanto_dura():
    x = m.Mensagem("t1", "10", "1", autor="Ana", tipo=m.VOZ, segundos=12)
    assert m.anuncio_reproducao(x) == \
        "Tocando mensagem de voz de Ana, 12 segundos."
    assert m.anuncio_reproducao(x, "1,5x") == \
        "Tocando mensagem de voz de Ana, 12 segundos, a 1,5x."
    assert m.anuncio_reproducao(x, proximo=True).startswith(
        "Próximo áudio. Tocando mensagem de voz de Ana")
    minha = m.Mensagem("t1", "10", "2", minha=True, tipo=m.VOZ)
    assert m.anuncio_reproducao(minha) == "Tocando sua mensagem de voz."
    audio = m.Mensagem("t1", "10", "3", autor="Bruno", tipo=m.AUDIO,
                       segundos=75)
    assert m.anuncio_reproducao(audio) == \
        "Tocando áudio de Bruno, 1 minuto e 15 segundos."


def test_tocar_voz_sem_janela_fala_quem_enviou(jm_midia, monkeypatch):
    j = jm_midia
    falas = []
    monkeypatch.setattr(j.fala, "falar",
                        lambda t, interromper=False: falas.append(t))
    _preparar_sequencia(j, monkeypatch)
    assert falas[-1] == "Tocando mensagem de voz de Ana."


def test_sequencia_anuncia_o_proximo_numa_fala_so(jm_midia, monkeypatch):
    """Falar 'Próximo áudio' e depois 'Tocando' em duas falas fazia a
    segunda cortar a primeira, e a pessoa nao ouvia de quem era."""
    j = jm_midia
    falas = []
    monkeypatch.setattr(j.fala, "falar",
                        lambda t, interromper=False: falas.append(t))
    primeiro = _preparar_sequencia(j, monkeypatch)
    primeiro.terminou = True
    j._vigiar_audio(primeiro)
    assert falas[-1] == "Próximo áudio. Tocando mensagem de voz de Ana."
    assert falas.count("Próximo áudio") == 0


def test_voz_tocada_passa_a_dizer_ouvida_na_lista_e_fica_guardada(
        jm_midia, monkeypatch):
    j = jm_midia
    MotorFalso.criados = []
    monkeypatch.setattr(jm, "Reprodutor", MotorFalso)
    monkeypatch.setattr(jm.wx, "CallLater", lambda *a, **k: None,
                        raising=False)
    j.b.publicar(ev.MensagensCarregadas("t1", "10", [voz("5")]))
    j.midias.prontas[("t1", "10", "5")] = "/p/5.ogg"
    antes = [t for t in j.lista_msgs.itens if "mensagem de voz" in t]
    assert antes and "ouvida" not in antes[0]
    selecionar(j, "5")
    j._char_hook(Tecla(wx_falso.WXK_RETURN))        # toca
    # a linha em foco nao muda enquanto a selecao esta nela: o NVDA leria a
    # linha de novo por cima do audio
    durante = [t for t in j.lista_msgs.itens if "mensagem de voz" in t]
    assert "ouvida" not in durante[0] and j._texto_adiado
    j._ao_selecionar(None)                           # a selecao saiu
    # com a lista ainda em foco nada e reescrito: no JAWS, SetString logo
    # depois da seta fazia falar de novo a janela e a posicao do item
    apos_seta = [t for t in j.lista_msgs.itens if "mensagem de voz" in t]
    assert "ouvida" not in apos_seta[0] and j._texto_adiado
    j._ao_sair_da_lista(None)                        # o foco saiu da lista
    depois = [t for t in j.lista_msgs.itens if "mensagem de voz" in t]
    assert "ouvida" in depois[0] and not j._texto_adiado
    guardada = j.banco.mensagem("t1", "10", "5")
    assert m.extras_de(guardada)["ouvida"] is True
    # tocar de novo nao reescreve nada nem muda a linha
    esta = [x for x in j.cache[("t1", "10")] if x.id == "5"][0]
    j._marcar_ouvida(esta)
    assert m.conteudo(esta).count("ouvida") == 1


def _preparar_bloco(j, monkeypatch):
    """3 audios, um texto e mais 2 audios."""
    MotorFalso.criados = []
    monkeypatch.setattr(jm, "Reprodutor", MotorFalso)
    monkeypatch.setattr(jm.wx, "CallLater", lambda *a, **k: None,
                        raising=False)
    j.b.publicar(ev.MensagensCarregadas("t1", "10", [
        voz("1"), voz("2"), voz("3"), msg("4", "texto"), voz("5"),
        voz("6")]))
    for i in "123456":
        j.midias.prontas[("t1", "10", i)] = "/p/%s.ogg" % i
    selecionar(j, "1")
    j._char_hook(Tecla(wx_falso.WXK_RETURN))


def _terminar_o_atual(j):
    motor = j.audio[1]
    motor.terminou = True
    j._vigiar_audio(motor)


def test_sequencia_em_bloco_para_na_primeira_que_nao_e_audio(jm_midia,
                                                            monkeypatch):
    j = jm_midia
    j.cfg.set("audio_sequencia", "bloco")
    _preparar_bloco(j, monkeypatch)
    for _ in range(2):
        _terminar_o_atual(j)                    # toca o 2 e o 3
    assert [c.caminho for c in MotorFalso.criados] == [
        "/p/1.ogg", "/p/2.ogg", "/p/3.ogg"]
    _terminar_o_atual(j)                        # depois do 3 vem o texto
    assert len(MotorFalso.criados) == 3 and j.audio is None


def test_sequencia_total_pula_o_texto_e_toca_o_resto(jm_midia, monkeypatch):
    j = jm_midia
    j.cfg.set("audio_sequencia", "sim")
    _preparar_bloco(j, monkeypatch)
    for _ in range(5):
        if j.audio is not None:
            _terminar_o_atual(j)
    assert [c.caminho for c in MotorFalso.criados] == [
        "/p/%s.ogg" % i for i in "12356"]       # o 4 e texto


def test_o_modo_bloco_esta_nas_escolhas_da_opcao():
    opcao = next(o for o in config.OPCOES if o.chave == "audio_sequencia")
    assert [v for v, _ in opcao.escolhas] == ["sim", "bloco", "nao"]


def test_anuncio_de_quem_toca_e_opcional(jm_midia, monkeypatch):
    j = jm_midia
    falas = []
    monkeypatch.setattr(j.fala, "falar",
                        lambda t, interromper=False: falas.append(t))
    j.cfg.set("falar_quem_toca", False)
    _preparar_sequencia(j, monkeypatch)
    assert "Tocando." not in falas and not any(
        "Tocando" in t for t in falas)         # Enter e o audio toca, sem fala
    # na sequencia valem as opcoes proprias dela, nao esta
    primeiro = MotorFalso.criados[0]
    primeiro.terminou = True
    j._vigiar_audio(primeiro)
    assert falas[-1] == "Próximo áudio. Tocando mensagem de voz de Ana."


def test_o_que_falar_na_sequencia_e_configuravel(jm_midia, monkeypatch):
    j = jm_midia
    falas = []
    monkeypatch.setattr(j.fala, "falar",
                        lambda t, interromper=False: falas.append(t))
    for chave in ("seq_falar_tipo", "seq_falar_duracao"):
        j.cfg.set(chave, False)
    _preparar_sequencia(j, monkeypatch)
    primeiro = MotorFalso.criados[0]
    primeiro.terminou = True
    j._vigiar_audio(primeiro)
    assert falas[-1] == "Próximo áudio. De Ana."


def test_opcoes_de_fala_estao_no_menu_exibicao(j):
    for chave in ("falar_reacoes",):
        assert chave in j.itens
        assert j.itens[chave].IsChecked() if hasattr(
            j.itens[chave], "IsChecked") else True
    # a fala do primeiro audio mora em Configuracoes, Midias
    assert "falar_quem_toca" not in j.itens
    j._aplicar_opcao("falar_quem_toca", False)
    assert j.cfg.get("falar_quem_toca") is False


# ------------------------------------------------------------ contatos
def test_contato_da_agenda_renomeia_conversa_privada(j):
    j.banco.salvar_contato("t1", "10", "Aninha", "")
    j._renomear_pelos_contatos()
    assert j.lista_conv.itens[0].startswith("Aninha")
    j.b.publicar(ev.ConversasAtualizadas("t1", [
        conv("10", "Ana", data=AGORA), conv("20", "Bruno")]))
    assert j.lista_conv.itens[0].startswith("Aninha")   # o nome do servico
    j.banco.remover_contato("t1", "10")                  # nao volta a valer
    assert j.banco.nome_de_contato("t1", "10") == ""


def test_salvar_pessoa_da_conversa(j, monkeypatch):
    from aurora_social.interface import contatos
    j.lista_conv.SetSelection(1)
    monkeypatch.setattr(contatos, "dialogo_salvar_pessoa",
                        lambda pai, contas, nome, tel="", com_agenda=False: (
                            "Bruno S.", "+5551999998888", False))
    j._salvar_pessoa()
    assert j.banco.contatos("t1") == [("t1", "20", "Bruno S.",
                                       "+5551999998888")]
    assert j.lista_conv.itens[0].startswith("Ana") or \
        any(i.startswith("Bruno S.") for i in j.lista_conv.itens)


def test_bloquear_pessoa_da_conversa_so_onde_o_servico_sabe(j, monkeypatch):
    from aurora_social.interface import bloqueados
    conv = j.indice[("t1", "10")]
    ditas = []
    j.fala.falar = lambda t, interromper=False: ditas.append(t)
    rotulos = lambda: [r for r, _ in j._opcoes_da_conversa(conv)]
    assert "Bloquear ou desbloquear..." not in rotulos()
    j._bloquear_pessoa(conv)
    assert ditas[-1] == "Esta conta não bloqueia pessoas por aqui."
    j.contas.p.PODE_BLOQUEAR = True
    assert "Bloquear ou desbloquear..." in rotulos()
    chamadas = []
    monkeypatch.setattr(bloqueados, "alternar",
                        lambda *a, **k: chamadas.append(a[2:4]))
    j._bloquear_pessoa(conv)
    assert chamadas == [("10", conv.nome)]


def _perfil_falso(j, monkeypatch, valores, foto=None):
    """Poe um provedor que edita o perfil e uma janela de edicao que devolve
    `valores`; devolve (provedor, lista do que a janela falou)."""
    import threading
    from aurora_social.interface import perfil as janela_perfil
    p = j.contas.p
    p.PODE_EDITAR_PERFIL, p.PERFIL_SOBRENOME = True, True
    p.meu_perfil = lambda: {"nome": "Juan", "sobrenome": "S.",
                            "recado": "Oi"}
    p.salvos = []
    feito = threading.Event()

    def salvar(mudancas, foto=None):
        p.salvos.append((mudancas, foto))
        feito.set()
        return list(mudancas) + (["foto"] if foto else []), []
    p.salvar_perfil, p.feito = salvar, feito

    class Janela:
        def __init__(self, pai, titulo, servico, atuais, sobrenome, f, nf):
            self.foto, self.nome_da_foto = foto, "foto.png"

        def ShowModal(self):
            return wx_falso.ID_OK

        def Destroy(self):
            pass

        def valores(self):
            return valores
    monkeypatch.setattr(janela_perfil, "DialogoPerfil", Janela)
    ditas = []
    j.fala.falar = lambda t, interromper=False: ditas.append(t)
    j.estados["t1"] = ev.CONECTADA
    return p, ditas


def test_editar_perfil_grava_so_o_que_mudou(j, monkeypatch):
    p, ditas = _perfil_falso(j, monkeypatch, {
        "nome": "Juan", "sobrenome": "S.", "recado": "Livre"}, b"JPEG")
    j._perfil_lido("t1", p.meu_perfil(), "")
    assert p.feito.wait(5)
    for _ in range(100):             # o resumo e falado depois de gravar
        if "Perfil salvo: recado, foto." in ditas:
            break
        time.sleep(0.02)
    assert p.salvos == [({"recado": "Livre"}, b"JPEG")]
    assert ditas[-1] == "Perfil salvo: recado, foto."


def test_editar_perfil_sem_mudanca_nao_grava(j, monkeypatch):
    p, ditas = _perfil_falso(j, monkeypatch, {
        "nome": "Juan ", "sobrenome": "S.", "recado": "Oi"})
    j._perfil_lido("t1", p.meu_perfil(), "")
    assert p.salvos == [] and ditas[-1] == "Nada mudou no perfil."


def test_editar_perfil_nome_vazio_avisa_e_reabre_a_janela(j, monkeypatch):
    p, ditas = _perfil_falso(j, monkeypatch, {
        "nome": "", "sobrenome": "S.", "recado": "Oi"})
    from aurora_social.interface import perfil as janela_perfil
    aberturas = []
    original = janela_perfil.DialogoPerfil

    class Reabre(original):
        def __init__(self, *a):
            super().__init__(*a)
            aberturas.append(a[3])

        def ShowModal(self):
            # na segunda vez a pessoa desiste
            return wx_falso.ID_OK if len(aberturas) == 1 else                 wx_falso.ID_CANCEL
    monkeypatch.setattr(janela_perfil, "DialogoPerfil", Reabre)
    j._perfil_lido("t1", p.meu_perfil(), "")
    assert len(aberturas) == 2 and aberturas[1]["nome"] == ""
    assert "O nome não pode ficar vazio." in ditas and p.salvos == []


def test_editar_perfil_sem_conta_que_edite_ou_com_erro_de_leitura(j):
    ditas = []
    j.fala.falar = lambda t, interromper=False: ditas.append(t)
    j.estados["t1"] = ev.CONECTADA
    j._editar_perfil()
    assert ditas[-1] == "Nenhuma conta conectada edita o perfil."
    j._perfil_lido("t1", None, "A conta do WhatsApp não está conectada.")
    assert ditas[-1] == "A conta do WhatsApp não está conectada."


def test_lista_de_conversas_muda_a_ordem_e_os_itens(j):
    from aurora_social.nucleo import lista_conversas as lc
    j.b.publicar(ev.ConversasAtualizadas("t1", [
        conv("10", "Ana", nao_lidas=2, data=AGORA)]))
    assert j.lista_conv.itens[0] == "Ana, Telegram, 2 não lidas"
    j._aplicar_opcao("lista_conversas", {
        "ordem": ["nao_lidas", "nome", "servico", "previa"],
        "ocultos": ["servico", "previa"]})
    assert j.lista_conv.itens[0] == "2 não lidas, Ana"
    assert j.cfg.get("lista_conversas")["ocultos"] == [
        "servico", "tipo", "autor", "previa", "estado", "reacoes", "quem_reagiu"]
    assert not j.itens["lista_servico"].marcado
    assert j.itens["lista_nome"].marcado
    j.itens["lista_servico"].Check(True)       # o menu marca antes do evento
    j.fala.falar = lambda t, interromper=False: None
    j._aplicar_opcao("lista_conversas", lc.padrao())
    assert j.lista_conv.itens[0] == "Ana, Telegram, 2 não lidas"


def test_item_do_menu_da_lista_nao_deixa_tirar_o_ultimo(j):
    ditas = []
    j.fala.falar = lambda t, interromper=False: ditas.append(t)
    j._aplicar_opcao("lista_conversas", {
        "ordem": ["nome", "servico", "nao_lidas", "previa"],
        "ocultos": ["servico", "nao_lidas", "previa", "reacoes",
                    "quem_reagiu"]})
    j.itens["lista_nome"].Check(False)         # o wx desmarca sozinho
    j._alternar_item_da_lista("nome")
    assert ditas[-1] == "Pelo menos um item precisa ficar ativado."
    assert j.itens["lista_nome"].marcado   # voltou marcado
    assert j.cfg.get("lista_conversas")["ocultos"] == [
        "servico", "tipo", "nao_lidas", "autor", "previa", "estado", "reacoes",
        "quem_reagiu"]
    j._alternar_item_da_lista("previa")
    assert ditas[-1] == "Trecho da última mensagem: ativado."
    assert "previa" not in j.cfg.get("lista_conversas")["ocultos"]


def test_lista_de_mensagens_muda_os_itens_da_linha_e_o_menu(j):
    from aurora_social.nucleo import lista_mensagens as lmn
    _abrir_com_caixa(j)
    x = m.Mensagem("t1", "20", "7", autor="Ana", texto="oi", data=AGORA + 100)
    j.b.publicar(ev.MensagensCarregadas("t1", "20", [x]))
    antes = j.lista_msgs.itens[-1]
    assert antes.startswith("Ana, ") and antes.endswith(": oi")
    j.fala.falar = lambda t, interromper=False: None
    j._alternar_item_da_lista_msgs("hora")
    assert j.lista_msgs.itens[-1] == "Ana: oi"
    assert "hora" in j.cfg.get("lista_mensagens")["ocultos"]
    assert not j.itens["listam_hora"].marcado
    j._aplicar_opcao("lista_mensagens", lmn.padrao())
    assert j.lista_msgs.itens[-1] == antes and j.itens["listam_hora"].marcado
    # o menu nao deixa tirar o ultimo item
    ditas = []
    j.fala.falar = lambda t, interromper=False: ditas.append(t)
    j._aplicar_opcao("lista_mensagens", {"ordem": list(lmn.CHAVES), "ocultos": [
        c for c in lmn.CHAVES if c != "conteudo"]})
    assert j.lista_msgs.itens[-1] == "oi"
    j.itens["listam_conteudo"].Check(False)
    j._alternar_item_da_lista_msgs("conteudo")
    assert ditas[-1] == "Pelo menos um item precisa ficar ativado."
    assert j.itens["listam_conteudo"].marcado


def test_menu_nome_so_quando_muda_e_migracao_do_estilo_antigo(j):
    from aurora_social.nucleo import lista_mensagens as lmn
    _abrir_com_caixa(j)
    a = m.Mensagem("t1", "20", "7", autor="Ana", texto="oi", data=AGORA + 100)
    b = m.Mensagem("t1", "20", "8", autor="Ana", texto="tudo bem?",
                   data=AGORA + 101)
    j.b.publicar(ev.MensagensCarregadas("t1", "20", [a, b]))
    j.fala.falar = lambda t, interromper=False: None
    assert j.lista_msgs.itens[-1].startswith("Ana, ")
    j._alternar_so_quando_muda()
    assert j.cfg.get("lista_mensagens")["autor_so_quando_muda"] is True
    assert j.itens["listam_so_quando_muda"].marcado
    assert "Ana" not in j.lista_msgs.itens[-1]             # repetiu o autor
    assert j.lista_msgs.itens[-1].endswith("tudo bem?")
    # quem tinha o estilo 3 ganha a lista equivalente, uma vez so
    class Cfg:
        def __init__(self, **d):
            self.dados = dict(d)

        def get(self, chave):
            return self.dados.get(chave)

        def set(self, chave, valor):
            self.dados[chave] = valor
    antigo = Cfg(estilo=3)
    j._migrar_estilo_antigo(antigo)
    assert antigo.dados["lista_mensagens"] == lmn.do_estilo(3)
    ja = Cfg(estilo=3, lista_mensagens=lmn.padrao())
    j._migrar_estilo_antigo(ja)
    assert ja.dados["lista_mensagens"] == lmn.padrao()
    padrao = Cfg(estilo=1)
    j._migrar_estilo_antigo(padrao)
    assert "lista_mensagens" not in padrao.dados


def test_trecho_da_ultima_mensagem_acompanha_a_conversa(j):
    j._aplicar_opcao("lista_conversas", {
        "ordem": ["nome", "previa", "nao_lidas", "servico"],
        "ocultos": ["servico", "nao_lidas"]})
    c = j.indice[("t1", "10")]
    c.data = AGORA + 60
    j.b.publicar(ev.MensagemNova(msg("5", "vamos almoçar?", data=AGORA + 60),
                                 c))
    assert j.lista_conv.itens[0] == "Ana, vamos almoçar?"
    # uma mais antiga que chega depois nao troca o trecho
    j._atualizar_previa(("t1", "10"), msg("1", "velha", data=AGORA + 1))
    assert j.lista_conv.itens[0] == "Ana, vamos almoçar?"
    # editada: o trecho acompanha
    editada = msg("5", "vamos jantar?", data=AGORA + 60)
    j.b.publicar(ev.MensagemAtualizada("t1", "10", editada, "editada"))
    assert j.lista_conv.itens[0] == "Ana, vamos jantar?"


def test_trechos_do_banco_entram_ao_ligar_o_item(j):
    j.banco.salvar_mensagens([msg("3", "do banco", data=AGORA + 3)])
    j._aplicar_opcao("lista_conversas", {
        "ordem": ["nome", "previa", "nao_lidas", "servico"],
        "ocultos": ["servico", "nao_lidas"]})
    for _ in range(100):             # a leitura roda em segundo plano
        if ("t1", "10") in j.previas:
            break
        time.sleep(0.02)
    assert j.lista_conv.itens[0] == "Ana, do banco"


def _conversa_longa(j, n=350, nao_lidas=0):
    """Conversa com `n` mensagens no banco, aberta e selecionada na primeira."""
    j.banco.salvar_mensagens([
        m.Mensagem("t1", "90", str(i), autor="Ana", data=AGORA - n + i,
                   texto="m%d" % i) for i in range(1, n + 1)])
    conv = m.Conversa("t1", "90", "Longa", nao_lidas=nao_lidas)
    j.indice[conv.chave] = conv
    j._abrir_conversa(conv)
    j.lista_msgs.SetSelection(0)
    return conv


def _com_citacoes(j, n=350):
    """Conversa longa: 20 me menciona pelo endereco, 200 tem a marca, 340
    responde a 339, que e minha, e 345 cita outra pessoa."""
    conv = m.Conversa("t1", "90", "Longa")
    msgs = [m.Mensagem("t1", "90", str(i), autor="Ana", data=AGORA - n + i,
                       texto="m%d" % i) for i in range(1, n + 1)]
    m.atualizar_extras(msgs[19], mencoes=[{"jid": "5500:3@s.whatsapp.net"}])
    m.atualizar_extras(msgs[199], citou_voce=True)
    msgs[338].minha = True
    msgs[339].resposta_a = "339"
    m.atualizar_extras(msgs[344], mencoes=[{"jid": "55001@s.whatsapp.net"}])
    j.banco.salvar_mensagens(msgs)
    j.indice[conv.chave] = conv
    j._abrir_conversa(conv)
    prov = j.contas.provedor
    j.contas.provedor = lambda c: types.SimpleNamespace(
        meus_ids=lambda: ("5500",))
    return conv, prov


def test_navegar_entre_mencoes_e_respostas(j):
    conv, prov = _com_citacoes(j)
    try:
        selecao = lambda: j.mapa[j.lista_msgs.GetSelection()]
        j.lista_msgs.SetSelection(j.mapa.index("350"))
        j._ir_para_citacao(False)
        assert selecao() == "340"                 # a resposta a mim
        j._ir_para_citacao(False)                 # 200 esta fora da lista
        assert selecao() == "200"
        ditas = []
        j.fala.falar = lambda t, interromper=False: ditas.append(t)
        j._ir_para_citacao(False)                 # so pela mencao guardada
        assert selecao() == "20"
        # sem buraco: o que ha entre elas tambem veio
        assert "100" in j.mapa and "21" in j.mapa
        j._ir_para_citacao(False)
        assert selecao() == "20" and "antes desta" in ditas[-1]
        j._ir_para_citacao(True)
        assert selecao() == "200"
        j._ir_para_citacao(True)
        j._ir_para_citacao(True)
        assert selecao() == "340" and "depois desta" in ditas[-1]
    finally:
        j.contas.provedor = prov


def test_mencao_longe_demais_avisa(j, monkeypatch):
    conv, prov = _com_citacoes(j)
    monkeypatch.setattr(jm.config, "MENSAGENS_POR_VEZ", (50, 200))
    try:
        ditas = []
        j.fala.falar = lambda t, interromper=False: ditas.append(t)
        j.lista_msgs.SetSelection(j.mapa.index("251"))
        j._ir_para_citacao(False)
        assert j.mapa[j.lista_msgs.GetSelection()] == "200"
        j.lista_msgs.SetSelection(0)
        j._ir_para_citacao(False)
        assert "longe demais" in ditas[-1]
    finally:
        j.contas.provedor = prov


def test_mensagens_por_vez_vem_da_opcao_e_vale_ja(j):
    conv = _conversa_longa(j)
    assert len(j.cache[conv.chave]) == 100         # o padrao
    j._aplicar_opcao("mensagens_por_vez", 300)
    assert j.cfg.get("mensagens_por_vez") == 300
    assert len(j.cache[conv.chave]) == 300 and len(j.mapa) == 300
    j._aplicar_opcao("mensagens_por_vez", 50)
    assert len(j.cache[conv.chave]) == 50 and len(j.mapa) == 50
    j.cache.pop(conv.chave)
    j._abrir_conversa(conv)
    assert len(j.cache[conv.chave]) == 50


def test_abrir_traz_todas_as_nao_lidas_mesmo_acima_do_por_vez(j):
    conv = _conversa_longa(j, nao_lidas=300)
    assert len(j.cache[conv.chave]) == 310


def test_home_no_inicio_traz_as_anteriores_e_mantem_a_selecao(j):
    ditas = []
    j.fala.falar = lambda t, interromper=False: ditas.append(t)
    conv = _conversa_longa(j)
    primeira = j.mapa[0]
    j.lista_msgs.SetSelection(1)
    j._tecla_mensagens(Tecla(wx_falso.WXK_HOME))   # fora do topo: Home comum
    assert len(j.cache[conv.chave]) == 100
    j.lista_msgs.SetSelection(0)
    j._tecla_mensagens(Tecla(wx_falso.WXK_HOME))
    assert len(j.cache[conv.chave]) == 200
    assert j.mapa[j.lista_msgs.GetSelection()] == primeira
    assert ditas[-1] == "100 mensagens anteriores carregadas."
    assert not [p for p in j.contas.p.pedidos if p[0] == "antigas"]
    # com Control ou Shift, nao carrega
    j.lista_msgs.SetSelection(0)
    j._tecla_mensagens(Tecla(wx_falso.WXK_HOME, shift=True))
    assert len(j.cache[conv.chave]) == 200


def test_home_quando_o_banco_acaba_pede_ao_servico_e_avisa(j):
    ditas = []
    j.fala.falar = lambda t, interromper=False: ditas.append(t)
    conv = _conversa_longa(j, n=120)
    j._tecla_mensagens(Tecla(wx_falso.WXK_HOME))
    assert len(j.cache[conv.chave]) == 120
    assert ditas[-1] == "20 mensagens anteriores carregadas."
    j.lista_msgs.SetSelection(0)
    j._tecla_mensagens(Tecla(wx_falso.WXK_HOME))
    assert ("antigas", "90", 100) in j.contas.p.pedidos
    assert ditas[-1] == "Abra o celular."
    j.lista_msgs.SetSelection(0)
    j._tecla_mensagens(Tecla(wx_falso.WXK_HOME))
    assert "Ainda estou" in ditas[-1]
    assert len([p for p in j.contas.p.pedidos if p[0] == "antigas"]) == 1
    # a resposta: duas mais antigas, ja guardadas pelo provedor
    selecionada = j.mapa[j.lista_msgs.GetSelection()]
    j.banco.salvar_mensagens([
        m.Mensagem("t1", "90", "a%d" % i, autor="Ana", data=AGORA - 500 - i,
                   texto="velha") for i in (1, 2)])
    j.b.publicar(ev.MaisAntigas("t1", "90", 2))
    assert len(j.cache[conv.chave]) == 122
    assert j.mapa[j.lista_msgs.GetSelection()] == selecionada
    assert ditas[-1] == "2 mensagens anteriores carregadas."
    # sem nada novo: diz o motivo, e pode pedir de novo
    j.b.publicar(ev.MaisAntigas("t1", "90", 0, "Nada mais."))
    assert ditas[-1] == "Nada mais."
    j.lista_msgs.SetSelection(0)
    j._tecla_mensagens(Tecla(wx_falso.WXK_HOME))
    assert len([p for p in j.contas.p.pedidos if p[0] == "antigas"]) == 2


def test_home_com_recusa_do_servico_fala_o_motivo_e_nao_fica_esperando(j):
    ditas = []
    j.fala.falar = lambda t, interromper=False: ditas.append(t)
    j.contas.p.erro_antigas = "A conta não está conectada."
    conv = _conversa_longa(j, n=20)
    j._tecla_mensagens(Tecla(wx_falso.WXK_HOME))
    assert ditas[-1] == "A conta não está conectada."
    assert conv.chave not in j._buscando_antigas


# -------------------------------------------------------------- filtros
def _tres(j):
    j.b.publicar(ev.ConversasAtualizadas("t1", [
        conv("10", "Ana", nao_lidas=2, data=AGORA - 10),
        conv("20", "Bruno", data=AGORA - 100),
        m.Conversa("t1", "30", "Família", "telegram", "grupo",
                   data=AGORA - 200),
        m.Conversa("t1", "40", "Velha", "telegram", "privada",
                   data=AGORA - 300, arquivada=True)]))


def _nomes(j):
    return [i.split(",")[0] for i in j.lista_conv.itens]


def _tipo(j, valor):
    j.cx_tipo.SetSelection([v for v, _ in j._tipos_atuais].index(valor))
    j._ao_filtro_tipo()


def test_link_de_convite_so_na_previa_ainda_vira_botao_de_entrar(j):
    x = msg("1", "", minha=True)
    m.guardar_extras(x, previa=m.previa_de_link(
        "https://chat.whatsapp.com/JULThiZpj4iFiJGHLGwVVd", "Aurora Social",
        "Convite para grupo do WhatsApp"))
    j.contas.servico = lambda conta_id: "whatsapp"
    acoes = j._acoes_da_mensagem(x)
    assert [a["codigo"] for a in acoes] == ["JULThiZpj4iFiJGHLGwVVd"]
    assert acoes[0]["tipo"] == "entrar"
    # o botao que ja veio guardado nao dobra
    m.guardar_extras(x, acoes=acoes)
    assert len(j._acoes_da_mensagem(x)) == 1
    j.contas.servico = lambda conta_id: "telegram"
    m.guardar_extras(x, acoes=[])
    assert j._acoes_da_mensagem(x) == []


def test_link_de_convite_com_botao_de_entrar_sai_dos_links(j):
    acoes = [{"tipo": "entrar", "codigo": "JULThiZpj4iFiJGHLGwVVd"}]
    links = [("Convite", "https://chat.whatsapp.com/JULThiZpj4iFiJGHLGwVVd"),
             ("Site", "https://exemplo.com/a")]
    assert j._sem_links_de_convite(links, acoes) == links[1:]
    assert j._sem_links_de_convite(links, []) == links


def test_segundo_plano_tira_do_alttab_e_volta_ao_mostrar(j, monkeypatch):
    chamadas = []
    j.GetHandle = lambda: 77
    monkeypatch.setattr(jm.segundo_plano, "tirar_do_alttab",
                        lambda h: chamadas.append(("tirar", h)) or True)
    monkeypatch.setattr(jm.segundo_plano, "voltar_ao_alttab",
                        lambda h: chamadas.append(("voltar", h)))
    j._tirar_do_alttab()
    assert j._fora_do_alttab and chamadas == [("tirar", 77)]
    j._voltar_ao_alttab()
    j._voltar_ao_alttab()                      # a segunda nao faz nada
    assert not j._fora_do_alttab and chamadas[1:] == [("voltar", 77)]
    # o shell recusou: a janela segue normal
    monkeypatch.setattr(jm.segundo_plano, "tirar_do_alttab", lambda h: False)
    j._tirar_do_alttab()
    assert not j._fora_do_alttab


def test_filtro_de_conversas_com_mensagens_favoritas(j):
    _tres(j)
    ditas = []
    j.fala.falar = lambda t, interromper=False: ditas.append(t)
    _tipo(j, "favoritas")
    assert _nomes(j) == ["Nenhuma conversa neste filtro."]
    x = msg("1", "guarde", conversa="20")
    m.atualizar_extras(x, favorita=True)
    j.banco.salvar_mensagens([x])
    _tipo(j, "favoritas")
    assert _nomes(j) == ["Bruno"]
    assert ditas[-1] == "Com mensagens favoritas, Todas as contas. 1 conversa"
    _tipo(j, "todas")
    assert _nomes(j) == ["Ana", "Bruno", "Família"]


def test_detalhes_lista_e_desfavorita_as_mensagens_favoritas(j):
    c = _controle(j)
    assert det_nucleo.favoritas(c.mensagens) == []
    m.atualizar_extras(c.mensagens[0], favorita=True)
    m.atualizar_extras(c.mensagens[1], favorita=True)
    assert [x.id for x in det_nucleo.favoritas(c.mensagens)] == ["2", "1"]
    assert "S&om desta conversa...", "Mensagens fa&voritas" in [r for r, _ in c._botoes()]
    opcoes = [r for r, _ in c._menu_favorita(c.mensagens[0])]
    assert opcoes[:2] == ["Ver na conversa", "Desfavoritar"]
    c._desfavoritar(c.mensagens[0])
    assert [x.id for x in det_nucleo.favoritas(c.mensagens)] == ["2"]
    assert m.extras_de(c.mensagens[0])["favorita"] is False


def test_filtro_por_tipo_e_arquivadas(j):
    _tres(j)
    assert _nomes(j) == ["Ana", "Bruno", "Família"]    # arquivada fica fora
    ditas = []
    j.fala.falar = lambda t, interromper=False: ditas.append(t)
    _tipo(j, "grupos")
    assert _nomes(j) == ["Família"]
    assert ditas[-1] == "Grupos, Todas as contas. 1 conversa"
    _tipo(j, "nao_lidas")
    assert _nomes(j) == ["Ana"]
    _tipo(j, "pessoais")
    assert _nomes(j) == ["Ana", "Bruno"]
    _tipo(j, "arquivadas")
    assert _nomes(j) == ["Velha"]
    _tipo(j, "canais")
    assert j.lista_conv.itens == ["Nenhuma conversa neste filtro."]
    assert j.cfg.get("filtro_conversas") == "canais"
    _tipo(j, "todas")
    assert len(j.lista_conv.itens) == 3


def test_caixa_de_contas_e_filtro_por_servico_e_conta(j):
    # uma conta so do Telegram: Todas as contas e Telegram
    assert j.cx_conta.itens == ["Todas as contas", "Telegram"]
    j.cfg.salvar_conta({"id": "t2", "servico": "telegram", "nome": "Outra"})
    j.cfg.salvar_conta({"id": "w1", "servico": "whatsapp", "nome": "Zap"})
    j.b.publicar(ev.ConversasAtualizadas("w1", [
        m.Conversa("w1", "5@s.whatsapp.net", "Cris", "whatsapp",
                   data=AGORA)]))
    # com duas contas do Telegram, cada uma aparece depois do servico
    assert j.cx_conta.itens == ["Todas as contas", "Telegram",
                                "Juan, Telegram", "Outra, Telegram",
                                "WhatsApp"]
    j.cx_conta.SetSelection(4)
    j._ao_filtro_conta()
    assert _nomes(j) == ["Cris"]
    j.cx_conta.SetSelection(2)
    j._ao_filtro_conta()
    assert "Cris" not in _nomes(j) and "Ana" in _nomes(j)
    assert j.cfg.get("filtro_conta") == "conta:t1"


def test_conversa_aberta_fica_na_lista_com_filtro(j):
    j._abrir_conversa(j.indice[("t1", "20")])
    _tipo(j, "nao_lidas")
    assert _nomes(j) == ["Ana", "Bruno"]


def test_arquivar_e_desarquivar_conversa(j):
    ditas = []
    j.fala.falar = lambda t, interromper=False: ditas.append(t)
    j.lista_conv.SetSelection(0)                  # Ana
    j._arquivar_conversa()
    assert ("arquivar", "10", True) in j.contas.p.pedidos
    assert ditas[-1] == "Conversa arquivada."
    assert "Ana" not in _nomes(j)
    assert j.banco.conversas("t1")[0].arquivada or any(
        c.arquivada for c in j.banco.conversas("t1"))
    _tipo(j, "arquivadas")
    assert _nomes(j) == ["Ana"]
    j.lista_conv.SetSelection(0)
    j._arquivar_conversa()                        # de volta
    assert ditas[-1] == "Conversa desarquivada."
    assert j.lista_conv.itens == ["Nenhuma conversa neste filtro."]
    j._arquivar_conversa()                        # sem conversa na lista
    assert ditas[-1] == "Nenhuma conversa selecionada."


# ------------------------------------------- busca e trancadas com codigo
def _com_trancada(j, codigo="2468"):
    from aurora_social.nucleo import codigo_secreto
    if codigo:
        j.cfg.set("codigo_trancadas", codigo_secreto.criar(codigo))
    j.b.publicar(ev.ConversasAtualizadas("t1", [
        conv("10", "Ana", data=AGORA - 10),
        conv("20", "Bruno", data=AGORA - 100),
        m.Conversa("t1", "50", "Segredo", "telegram", "privada",
                   data=AGORA - 20, trancada=True)]))


def _digitar(j, texto):
    j.campo_busca.SetValue(texto)
    j._ao_busca()


def test_busca_de_conversas_por_nome_sem_acento(j):
    _com_trancada(j)
    _digitar(j, "BRUN")
    assert _nomes(j) == ["Bruno"]
    _digitar(j, "")
    assert _nomes(j) == ["Ana", "Bruno"]


def test_trancadas_so_com_o_codigo_secreto(j):
    _com_trancada(j)
    assert _nomes(j) == ["Ana", "Bruno"]            # escondida
    assert [v for v, _ in j._tipos_atuais][-1] == "status"
    _digitar(j, "1111")                              # codigo errado: busca
    assert not j.trancadas_liberadas
    assert j.lista_conv.itens == ["Nenhuma conversa neste filtro."]
    ditas = []
    j.fala.falar = lambda t, interromper=False: ditas.append(t)
    _digitar(j, "2468")
    assert j.trancadas_liberadas
    assert j.campo_busca.GetValue() == ""            # o codigo some da tela
    assert [v for v, _ in j._tipos_atuais][-1] == "trancadas"
    assert j.filtro_tipo == "trancadas" and _nomes(j) == ["Segredo"]
    assert ditas[-1].startswith("Conversas trancadas liberadas.")
    _tipo(j, "todas")                     # trocar de filtro esconde de novo
    assert not j.trancadas_liberadas
    assert "trancadas" not in dict(j._tipos_atuais)
    assert _nomes(j) == ["Ana", "Bruno"]
    _digitar(j, "2468")                   # so voltam com o codigo
    assert j.trancadas_liberadas and j.filtro_tipo == "trancadas"
    j._esconder_trancadas()
    assert not j.trancadas_liberadas and j.filtro_tipo == "todas"
    assert _nomes(j) == ["Ana", "Bruno"]
    assert "trancadas" not in dict(j._tipos_atuais)
    assert j.cfg.get("filtro_conversas") != "trancadas"


def test_trancadas_sem_codigo_definido_ficam_escondidas(j):
    _com_trancada(j, codigo=None)
    _digitar(j, "2468")
    assert not j.trancadas_liberadas
    assert "trancadas" not in dict(j._tipos_atuais)


def test_opcao_desligada_mostra_trancadas_sempre(j):
    _com_trancada(j, codigo=None)
    j._aplicar_opcao("trancadas_exigir_codigo", False)
    assert "trancadas" in dict(j._tipos_atuais)
    _tipo(j, "trancadas")
    assert _nomes(j) == ["Segredo"]
    assert j.cfg.get("filtro_conversas") == "trancadas"
    j._aplicar_opcao("trancadas_exigir_codigo", True)   # volta a esconder
    assert j.filtro_tipo == "todas" and "trancadas" not in dict(j._tipos_atuais)


def test_arquivada_e_trancada_nao_avisam_mensagem_nova(j):
    _com_trancada(j)
    j.indice[("t1", "20")].arquivada = True
    ditas, bipes = [], []
    j.fala.falar = lambda t, interromper=False: ditas.append(t)
    monkey = __import__("aurora_social.interface.janela", fromlist=["bipe"])
    antigo = monkey.bipe
    monkey.bipe = lambda *a, **k: bipes.append(a)
    try:
        for cid in ("50", "20"):                 # trancada e arquivada
            msg = m.Mensagem("t1", cid, "9", autor="Eu sei", data=AGORA,
                             texto="conteudo reservado")
            j.b.publicar(ev.MensagemNova(msg, j.indice[("t1", cid)]))
        assert ditas == [] and bipes == []
        msg = m.Mensagem("t1", "10", "9", autor="Ana", data=AGORA, texto="oi")
        j.b.publicar(ev.MensagemNova(msg, j.indice[("t1", "10")]))
        assert ditas and bipes                   # conversa comum avisa
    finally:
        monkey.bipe = antigo



def test_aplicar_codigo_vindo_das_configuracoes_e_novo_pareamento_apaga(j):
    from aurora_social.nucleo import codigo_secreto
    ditas = []
    j.fala.falar = lambda t, interromper=False: ditas.append(t)
    j._aplicar_opcao("codigo_trancadas", "2468")
    assert codigo_secreto.confere("2468", j.cfg.get("codigo_trancadas"))
    assert ditas[-1] == "Código secreto salvo."
    j._limpar_codigo_trancadas()                  # novo pareamento
    assert j.cfg.get("codigo_trancadas") is None
    assert "Defina um novo" in ditas[-1]
    j._aplicar_opcao("codigo_trancadas", None)    # desligar: ja sem codigo
    assert j.cfg.get("codigo_trancadas") is None


def test_marcar_e_desmarcar_conta_no_gerenciar_contas(j):
    chamadas = []
    j.contas.ativar = lambda cid: chamadas.append(("ativar", cid)) or True
    j.contas.desativar = lambda cid: chamadas.append(("desativar", cid)) or True
    j.cfg.salvar_conta({"id": "t1", "servico": "telegram", "nome": "Juan"})
    ditas = []
    j.fala.falar = lambda t, interromper=False: ditas.append(t)
    assert j._itens_de_contas() == [("t1", "Juan, Telegram", True)]
    assert j._marcar_conta("t1", False) is True
    assert chamadas == [("desativar", "t1")]
    assert ditas[-1] == "Juan desativada."
    assert j._marcar_conta("t1", True) is True
    assert chamadas[-1] == ("ativar", "t1")
    assert ditas[-1] == "Juan ativada, conectando."
    assert j._marcar_conta("nao-existe", True) is False


def test_renomear_conta_vale_na_caixa_de_contas(j):
    j.cfg.salvar_conta({"id": "t1", "servico": "telegram", "nome": "Juan"})
    guardado = []
    j.contas.renomear = lambda cid, nome: (
        guardado.append((cid, nome)),
        j.cfg.salvar_conta({"id": cid, "servico": "telegram",
                            "nome": nome}))[1] or True
    j.contas.nome = lambda cid: "Trabalho"
    ditas = []
    j.fala.falar = lambda t, interromper=False: ditas.append(t)
    assert j._renomear_conta_id("t1", "Trabalho") is True
    assert guardado == [("t1", "Trabalho")]
    assert ditas[-1] == "Conta renomeada para Trabalho."
    assert j._itens_de_contas()[0][1] == "Trabalho, Telegram"


class TeclaAlt(Tecla):
    """Tecla de evento real: Alt sozinho tem AltDown() == False no wx
    (a tecla modificadora é o próprio evento)."""

    def __init__(self, codigo, alt=False, ctrl=False, shift=False):
        super().__init__(codigo, shift=shift, ctrl=ctrl)
        self.alt = alt
        self.m_altDown = alt

    def AltDown(self):
        return self.alt


def test_alt_sozinho_clona_o_menu_raiz_com_ids_e_submenus(j, monkeypatch):
    """No Linux, SOLTAR o Alt sozinho abre uma cópia profunda do menu raiz:
    os itens aninhados (tipo de conversa, IA) precisam continuar lá, com os
    mesmos ids — senão o menu abre vazio e não executa nada."""
    monkeypatch.setattr(jm.plataforma, "WIN", False)
    j._menu_popup_ativo = False
    j._char_hook(TeclaAlt(wx_falso.WXK_ALT))
    assert getattr(j, "_alt_soltvel", False)
    j._tecla_soltou(TeclaAlt(wx_falso.WXK_ALT))
    popup = j.menu_popup
    assert popup is not None and "&Novo" in [r for r, _ in popup.submenus]
    menus = {r.replace("&", ""): mn for r, mn in popup.submenus}
    # submenu dentro de submenu (Tipo de conversa) sobrevive à cópia
    tipos = [r for r, _ in menus["Ir para"].submenus]
    assert any("Tipo de conversa" in r for r in tipos)
    # os ids são os mesmos dos itens originais
    assert all(any(it.GetId() == o.GetId() for it in popup.itens)
               for o in j._menu_raiz.itens if o.GetSubMenu() is None)
    assert not j._menu_popup_ativo


def test_alt_f4_nao_abre_o_menu(j, monkeypatch):
    """Alt+F4 fecha a janela: o popup não pode abrir no meio da combinação."""
    monkeypatch.setattr(jm.plataforma, "WIN", False)
    j.menu_popup = None
    j._char_hook(TeclaAlt(wx_falso.WXK_F4, alt=True))
    assert j.menu_popup is None


def test_menu_unico_com_submenus_na_ordem_pedida(j):
    barra = j.GetMenuBar().menus
    assert [r.replace("&", "") for r, _ in barra] == ["Menu"]
    raiz = barra[0][1]
    rotulos = [r.replace("&", "") for r, _ in raiz.submenus]
    assert rotulos == ["Novo", "Ir para", "Mensagens", "Conversas", "Busca",
                       "Contatos", "Chamadas", "Mídias", "Exibir",
                       "Ferramentas", "Ajuda"]
    menus = {r.replace("&", ""): mn for r, mn in raiz.submenus}

    def nomes(menu):
        return [i.rotulo.split("	")[0].replace("&", "")
                for i in menu.itens]
    # Novo e o primeiro menu e junta tudo o que se cria
    assert nomes(menus["Novo"]) == [
        "Nova mensagem...", "Nova chamada...", "Nova chamada de vídeo...",
        "Nova enquete...",
        "Novo contato...", "Novo status ou história...", "Nova conta...",
        "Novo grupo...", "Novo tópico no grupo...", "Novo canal...",
        "Nova comunidade...",
        "Entrar em um grupo por link..."]
    for antigo in ("Mensagens", "Conversas"):
        assert "Nova mensagem..." not in nomes(menus[antigo])
    # Ir para junta as idas a um lugar da janela
    assert nomes(menus["Ir para"]) == [
        "Ir para a lista de conversas", "Ir para a lista de mensagens",
        "Ir para o campo editável", "Ir para o filtro de serviço ou conta",
        "Ir para o filtro de tipo de conversa",
        "Ir para a caixa de pastas ou listas",
        "Ir para a mensagem respondida",
        "Próxima menção ou resposta a mim",
        "Menção ou resposta a mim anterior",
        "Ir para o navegador interno",
        "Mostrar a janela oculta"]
    assert "Escrever mensagem" not in nomes(menus["Conversas"])
    # Busca junta tudo o que e busca; Conversas ficou sem eles (e sem o
    # item de ouvir a ultima mensagem, que saiu do menu)
    busca = nomes(menus["Busca"])
    assert busca[:2] == ["Buscar conversa", "Busca por critérios..."]
    assert busca[-1] == "Buscar mensagens que faltam no celular"
    # a busca global (Telegram) e a de canais (WhatsApp) so aparecem com uma
    # conta do servico: as que ha no menu estao entre as duas pontas
    assert set(busca[2:-1]) <= {"Busca global no Telegram...",
                                "Buscar canais do WhatsApp..."}
    conversas = " | ".join(nomes(menus["Conversas"]))
    for fora in ("Busca", "Buscar", "Ouvir a última mensagem"):
        assert fora not in conversas
    assert "ler_ultima" not in j.itens
    # Contas deixou de ser um menu: o que sobrou foi para Ferramentas
    assert "Contas" not in menus
    assert nomes(menus["Ferramentas"])[:2] == [
        "Gerenciar contas...", "Reconectar as contas"]
    # o que ficava solto no Menu foi para Ferramentas
    ferramentas = nomes(menus["Ferramentas"])
    for esperado in ("Fazer backup...", "Restaurar backup...",
                     "Configurações...", "Sair"):
        assert esperado in ferramentas
    assert any(x.startswith("Instalar o") for x in ferramentas)
    assert any(x.startswith("Desinstalar o") for x in ferramentas)
    # a depuracao e um submenu de Ajuda
    assert [r.replace("&", "") for r, _ in menus["Ajuda"].submenus] == [
        "Depurar"]
    assert "Modo de depuração" in "".join(
        i.rotulo for _, sub in menus["Ajuda"].submenus for i in sub.itens)


def test_adicionar_conta_pelo_menu_escolhe_o_servico_e_segue(j, monkeypatch):
    chamadas = []
    j.adicionar_conta = lambda servico: chamadas.append(servico)
    wx_falso.escolha_lista[0] = 1               # WhatsApp
    wx_falso.resposta_lista[0] = wx_falso.ID_OK
    try:
        j._adicionar_conta_pelo_menu()
        wx_falso.escolha_lista[0] = 0           # Telegram
        j._adicionar_conta_pelo_menu()
        wx_falso.resposta_lista[0] = wx_falso.ID_CANCEL
        j._adicionar_conta_pelo_menu()          # cancelou: nada
    finally:
        wx_falso.escolha_lista[0] = 0
        wx_falso.resposta_lista[0] = wx_falso.ID_OK
    assert chamadas == ["whatsapp", "telegram"]


def test_cursor_acompanha_o_audio_da_sequencia_se_pedido(jm_midia,
                                                        monkeypatch):
    j = jm_midia
    primeiro = _preparar_sequencia(j, monkeypatch)
    segundo_id = [x.id for x in j.cache[j.atual] if x.tipo in (
        m.VOZ, m.AUDIO)][1]
    antes = j.lista_msgs.GetSelection()
    primeiro.terminou = True
    j._vigiar_audio(primeiro)                  # opcao desligada (padrao)
    assert j.lista_msgs.GetSelection() == antes
    j.cfg.set("seq_acompanhar", True)
    j._acompanhar_audio(next(x for x in j.cache[j.atual]
                             if x.id == segundo_id))
    assert j.lista_msgs.GetSelection() == j.mapa.index(segundo_id)


def test_fim_da_sequencia_so_se_pedido_e_com_mais_de_um_audio(jm_midia,
                                                              monkeypatch):
    j = jm_midia
    falas = []
    monkeypatch.setattr(j.fala, "falar",
                        lambda t, interromper=False: falas.append(t))
    j.cfg.set("seq_falar_fim", True)
    primeiro = _preparar_sequencia(j, monkeypatch)
    primeiro.terminou = True
    j._vigiar_audio(primeiro)                    # toca o segundo audio
    segundo = MotorFalso.criados[1]
    segundo.terminou = True
    j._vigiar_audio(segundo)                     # nao ha mais: fim
    assert falas[-1] == "Fim da sequência."
    j._fim_da_sequencia()                        # ja avisou: nao repete
    assert falas.count("Fim da sequência.") == 1


def test_fim_da_sequencia_desligado_ou_audio_sozinho_nao_fala(jm_midia,
                                                              monkeypatch):
    j = jm_midia
    falas = []
    monkeypatch.setattr(j.fala, "falar",
                        lambda t, interromper=False: falas.append(t))
    primeiro = _preparar_sequencia(j, monkeypatch)
    primeiro.terminou = True
    j._vigiar_audio(primeiro)
    MotorFalso.criados[1].terminou = True
    j._vigiar_audio(MotorFalso.criados[1])       # opcao desligada (padrao)
    assert "Fim da sequência." not in falas
    j.cfg.set("seq_falar_fim", True)
    j._seq_tocados = 0                           # so um audio tocou
    j._fim_da_sequencia()
    assert "Fim da sequência." not in falas


def test_aplicar_privacidade_do_whatsapp_confere_pela_releitura(j):
    class Prov:
        def __init__(self, aceita):
            self.aceita, self.valores = aceita, {
                "last": "all", "online": "all", "status": "all",
                "readreceipts": "all", "groupadd": "all"}
            self.feitas = []

        def definir_privacidade(self, campo, valor):
            self.feitas.append((campo, valor))
            if self.aceita:
                self.valores[campo] = valor

        def privacidade(self):
            return dict(self.valores)
    ditas = []
    j.fala.falar = lambda t, interromper=False: ditas.append(t)
    j.contas.provedores["w9"] = Prov(True)
    j._aplicar_opcao("privacidade_conta",
                     [("w9", "last", "none"), ("w9", "online", "all")])
    assert j.contas.provedores["w9"].feitas == [("last", "none"),
                                                ("online", "all")]
    assert ditas[-1] == "Privacidade: 2 mudanças salvas."
    j.contas.provedores["w8"] = Prov(False)      # aceita mas nao grava
    j._aplicar_opcao("privacidade_conta", [("w8", "readreceipts", "none")])
    assert ditas[-1].startswith("O serviço não confirmou: confirmação de leitura")


# ------------------------------------------------------- nova mensagem
def test_nova_mensagem_escolhe_a_pessoa_e_abre_a_conversa_sem_enviar(
        j, monkeypatch):
    from aurora_social.interface import contatos
    vistas = []
    monkeypatch.setattr(contatos, "dialogo_nova_mensagem",
                        lambda pai, contas, buscar, **k: vistas.append(contas) or
                        (("t1", "bruno", None)))
    enviados = []
    j._enviar_texto = lambda: enviados.append(j.atual)
    j._nova_mensagem()
    assert [c for c, _ in vistas[0]] == ["t1"]           # so a conectada
    assert j.atual == ("t1", "20")           # Bruno ja existia: abriu
    assert enviados == []                    # escreve-se na conversa
    assert j.FindFocus() is j.caixa


def test_nova_mensagem_para_telefone_cria_conversa_no_whatsapp(j, monkeypatch):
    from aurora_social.interface import contatos
    j.cfg.salvar_conta({"id": "w1", "servico": "whatsapp", "nome": "Zap"})

    class Zap:
        def id_do_telefone(self, tel):
            return tel.lstrip("+") + "@s.whatsapp.net"

        def confirmar_telefone(self, tel):
            return self.id_do_telefone(tel), ""
        pedidos = []

        def carregar_mensagens(self, *a, **k):
            pass

        def marcar_como_lida(self, *a):
            pass

        def observar_presenca(self, *a):
            pass
    j.contas.provedores["w1"] = Zap()
    j.contas.provedor = lambda cid: j.contas.provedores.get(cid)
    j.b.publicar(ev.EstadoConta("w1", ev.CONECTADA))
    vistas = []
    monkeypatch.setattr(contatos, "dialogo_nova_mensagem",
                        lambda pai, contas, buscar, **k: vistas.append(contas) or
                        ("w1", "(51) 99999-8888", None))
    j._nova_mensagem()
    assert len(vistas[0]) == 2                  # duas contas: aparece a escolha
    assert j.atual == ("w1", "5551999998888@s.whatsapp.net")
    assert ("w1", "5551999998888@s.whatsapp.net") in j.indice


def test_nova_mensagem_sem_conta_conectada_ou_destino_desconhecido(j,
                                                                     monkeypatch):
    from aurora_social.interface import contatos
    ditas = []
    j.fala.falar = lambda t, interromper=False: ditas.append(t)
    j.estados["t1"] = ev.DESCONECTADA
    j._nova_mensagem()
    assert ditas[-1] == "Nenhuma conta conectada para enviar."
    j.estados["t1"] = ev.CONECTADA
    monkeypatch.setattr(contatos, "dialogo_nova_mensagem",
                        lambda pai, contas, buscar, **k: ("t1", "ninguem assim", None))
    j._nova_mensagem()
    assert ditas[-1].startswith("Não encontrei ninguem assim.")


def test_nova_mensagem_com_pessoa_escolhida_na_lista_nao_resolve_o_texto(
        j, monkeypatch):
    from aurora_social.interface import contatos
    monkeypatch.setattr(contatos, "dialogo_nova_mensagem",
                        lambda pai, contas, buscar, **k: (
                            "t1", "br", ("20", "Bruno")))
    j._resolver_destino = lambda *a: (_ for _ in ()).throw(AssertionError)
    j._nova_mensagem()
    assert j.atual == ("t1", "20")


def test_mensagem_apagada_no_celular_some_da_lista_e_nao_volta(j):
    j.lista_conv.SetSelection(0)
    j._char_hook(Tecla(wx_falso.WXK_RETURN))
    j.b.publicar(ev.MensagensCarregadas("t1", "10", [
        msg("1", "a", conversa="10"), msg("2", "b", conversa="10"),
        msg("3", "c", conversa="10")]))
    assert "2" in j.mapa
    j.b.publicar(ev.MensagemApagadaNoCelular("t1", "10", "2"))
    assert "2" not in j.mapa and "1" in j.mapa and "3" in j.mapa
    # a mesma mensagem chegando de novo (historico) nao volta
    j.b.publicar(ev.MensagensCarregadas("t1", "10", [
        msg("2", "b", conversa="10")]))
    assert "2" not in j.mapa


def test_apagar_mensagem_aqui_pergunta_e_avisa_a_conta(j):
    j.lista_conv.SetSelection(0)
    j._char_hook(Tecla(wx_falso.WXK_RETURN))
    j.b.publicar(ev.MensagensCarregadas("t1", "10", [
        msg("1", "a", conversa="10"), msg("2", "b", conversa="10")]))
    selecionar(j, "2")
    wx_falso.resposta_messagebox[0] = wx_falso.NO
    j._apagar_mensagem()
    assert "2" in j.mapa                          # disse nao: nada muda
    wx_falso.resposta_messagebox[0] = wx_falso.YES
    try:
        j._apagar_mensagem()
    finally:
        wx_falso.resposta_messagebox[0] = wx_falso.NO
    assert "2" not in j.mapa
    assert j.banco.foi_limpa("t1", "10", "2") == "mensagem"


def test_favoritar_mensagem_marca_na_linha_e_fica_no_banco(j):
    j.lista_conv.SetSelection(0)
    j._char_hook(Tecla(wx_falso.WXK_RETURN))
    j.b.publicar(ev.MensagensCarregadas("t1", "10", [
        msg("1", "a", conversa="10"), msg("2", "b", conversa="10")]))
    selecionar(j, "2")
    j._favoritar_mensagem()
    assert "(favorita)" in j.lista_msgs.itens[j.mapa.index("2")]
    assert j.banco.favoritas() == {("t1", "10", "2")}
    j._favoritar_mensagem()
    assert "(favorita)" not in j.lista_msgs.itens[j.mapa.index("2")]
    assert j.banco.favoritas() == set()


def test_resposta_cujo_original_foi_tirado_pelo_aurora_social_diz_isso(j):
    j.lista_conv.SetSelection(0)
    j._char_hook(Tecla(wx_falso.WXK_RETURN))
    r = msg("4", "concordo", conversa="10")
    r.resposta_a = "2"
    j.b.publicar(ev.MensagensCarregadas("t1", "10", [
        msg("3", "b", conversa="10"), r]))
    linha = lambda: j.lista_msgs.itens[j.mapa.index("4")]
    assert "mais antiga" in linha()                  # nao se sabe por que falta
    j.banco.registrar_limpeza([("t1", "10", "2")], "mensagem")
    j._preencher_mensagens()
    assert "foi limpa deste computador" in linha()
    j.banco.esquecer_limpezas("t1")                  # so resta a conversa apagada
    j.banco.apagar_conversa("t1", "10", 1)
    j._preencher_mensagens()
    assert "antes de a conversa ser apagada" in linha()


def test_midia_colada_espera_o_enter_e_o_texto_vira_legenda(j, tmp_path):
    _abrir_com_caixa(j)
    pdf = tmp_path / "relatorio.pdf"
    pdf.write_bytes(b"%PDF")
    j.anexos.append(jm.envio.preparar(str(pdf)))
    j.caixa.SetValue("antes e depois")
    j._enviar_texto()
    assert ("arquivo", "20", m.DOCUMENTO, "relatorio.pdf",
            "antes e depois") in j.contas.p.pedidos
    assert not [p for p in j.contas.p.pedidos if p[0] == "enviar"]
    assert j.anexos == [] and j.caixa.GetValue() == ""


def test_midia_colada_so_audio_manda_o_texto_a_parte(j, tmp_path):
    _abrir_com_caixa(j)
    mp3 = tmp_path / "som.mp3"
    mp3.write_bytes(b"ID3")
    j.anexos.append(jm.envio.preparar(str(mp3)))
    j.caixa.SetValue("ouça")
    j._enviar_texto()
    pedidos = j.contas.p.pedidos
    assert ("arquivo", "20", m.AUDIO, "som.mp3", "") in pedidos
    assert ("enviar", "20", "ouça", "") in pedidos


def test_midia_colada_so_audio_no_telegram_leva_o_texto_de_legenda(j, tmp_path):
    _abrir_com_caixa(j)
    j.contas.p.servico = "telegram"
    mp3 = tmp_path / "som.mp3"
    mp3.write_bytes(b"ID3")
    j.anexos.append(jm.envio.preparar(str(mp3)))
    j.caixa.SetValue("ouça")
    j._enviar_texto()
    pedidos = j.contas.p.pedidos
    assert ("arquivo", "20", m.AUDIO, "som.mp3", "ouça") in pedidos
    assert not [p for p in pedidos if p[0] == "enviar"]
    assert j.caixa.GetValue() == ""


def test_esc_remove_a_midia_colada_antes_de_sair_da_conversa(j, tmp_path):
    _abrir_com_caixa(j)
    pdf = tmp_path / "a.pdf"
    pdf.write_bytes(b"%PDF")
    j.anexos.append(jm.envio.preparar(str(pdf)))
    j._sair_da_caixa()
    assert j.anexos == [] and j.atual is not None


def test_delete_apaga_conversa_na_lista_de_conversas_e_mensagem_na_de_mensagens(j):
    chamadas = []
    j._apagar_conversa = lambda *a: chamadas.append("conversa")
    j._apagar_mensagem = lambda *a: chamadas.append("mensagem")
    j.lista_conv.SetFocus()
    j._char_hook(Tecla(wx_falso.WXK_DELETE))
    j.lista_msgs.SetFocus()
    j._char_hook(Tecla(wx_falso.WXK_DELETE))
    j.caixa.SetFocus()
    j._char_hook(Tecla(wx_falso.WXK_DELETE))      # na caixa e do texto
    assert chamadas == ["conversa", "mensagem"]


def test_modo_de_selecao_marca_conversas_e_age_em_todas(j):
    j.lista_conv.SetFocus()
    j.lista_conv.SetSelection(0)
    j._char_hook(Tecla(wx_falso.WXK_SPACE))            # sem o modo: nada
    assert not j.modo_conv and not j.marc_conv
    j._char_hook(Tecla(wx_falso.WXK_SPACE, ctrl=True))
    assert j.modo_conv and len(j.marc_conv) == 1
    assert j.lista_conv.itens[0].startswith("Marcada: ")
    j.lista_conv.SetSelection(1)
    j._char_hook(Tecla(wx_falso.WXK_SPACE))
    assert len(j.marc_conv) == 2
    j._massa_conversas("fixar")
    assert all(c.fixada for c in j.indice.values())
    assert not j.modo_conv and not j.marc_conv
    assert not any(x.startswith("Marcada") for x in j.lista_conv.itens)


def test_esc_desfaz_a_selecao_de_conversas(j):
    j.lista_conv.SetFocus()
    j.lista_conv.SetSelection(0)
    j._char_hook(Tecla(wx_falso.WXK_SPACE, ctrl=True))
    j._char_hook(Tecla(wx_falso.WXK_ESCAPE))
    assert not j.modo_conv and not j.marc_conv
    assert not j.lista_conv.itens[0].startswith("Marcada")


def test_modo_de_selecao_nas_mensagens_favorita_em_massa(j):
    _abrir_com_caixa(j)
    j.lista_msgs.SetFocus()
    j.lista_msgs.SetSelection(len(j.lista_msgs.itens) - 1)
    j._char_hook(Tecla(wx_falso.WXK_SPACE, ctrl=True))
    assert j.modo_msg and j.marc_msg == {"5"}
    assert j.lista_msgs.itens[-1].startswith("Marcada: ")
    j._massa_mensagens("favoritar")
    assert m.extras_de(j._mensagens_atuais()[-1])["favorita"]
    assert not j.modo_msg and not j.marc_msg


def test_salvar_conversa_avisa_que_esta_preparando(j, monkeypatch, tmp_path):
    _conversa_longa(j, 3)
    conv = j.indice[j.atual]
    destino = tmp_path / "c.zip"
    escolhas = []

    def escolher(*a):
        escolhas.append(a)
        return str(destino)
    monkeypatch.setattr(jm.dialogos, "escolher_destino_zip", escolher)
    pendentes, threads = [], []
    monkeypatch.setattr(jm.wx, "CallLater",
                        lambda ms, f: pendentes.append(f), raising=False)

    class Fio:
        def __init__(self, target, daemon=None, args=()):
            self.target = target

        def start(self):
            if getattr(self.target, "__module__", "") ==                     "aurora_social.acessibilidade.fala":
                return          # o som toca em thread propria: aqui, mudo
            threads.append(self.target)
    monkeypatch.setattr(jm.threading, "Thread", Fio)
    ditas = []
    j.fala.falar = lambda t, interromper=False: ditas.append(t)

    j._salvar_conversa(conv)
    assert not ditas                 # espera o foco voltar antes de falar
    assert "preparando conversa com %s" % conv.nome in j.GetTitle()
    pendentes.pop()()
    assert "Preparando" in ditas[-1] and conv.nome in ditas[-1]

    j._salvar_conversa(conv)         # pedir de novo so informa
    assert ditas[-1].startswith("Ainda preparando") and len(escolhas) == 1

    threads.pop()()
    assert j._salvando is None and destino.exists()
    assert "preparando" not in j.GetTitle()
    assert "Conversa salva: 3 mensagens" in ditas[-1]


def test_titulo_mostra_o_andamento_do_preparo(j):
    j._salvando = {"nome": "Ana", "feitas": 50, "total": 200}
    j._atualizar_titulo()
    assert "preparando conversa com Ana para salvar 25%" in j.GetTitle()
    j._salvando = None


def test_marcar_todas_as_mensagens_e_desmarcar(j):
    _conversa_longa(j, 5)
    j.lista_msgs.SetFocus()
    j.lista_msgs.SetSelection(len(j.lista_msgs.itens) - 1)
    j._char_hook(Tecla(ord("A"), ctrl=True))       # fora do modo nao marca
    assert not j.marc_msg
    j._char_hook(Tecla(wx_falso.WXK_SPACE, ctrl=True))
    assert j._opcoes_em_massa_msg()[0][0].startswith("Marcar todas")
    ditas = []
    j.fala.falar = lambda t, interromper=False: ditas.append(t)
    j._char_hook(Tecla(ord("A"), ctrl=True))
    ids = {x.id for x in j._mensagens_atuais()}
    assert j.marc_msg == ids and "%d marcadas." % len(ids) in ditas[-1]
    assert all(i.startswith("Marcada: ") for i in j.lista_msgs.itens)
    assert j._opcoes_em_massa_msg()[0][0].startswith("Desmarcar todas")
    j._marcar_todas(j.lista_msgs)
    assert not j.marc_msg and j.modo_msg and ditas[-1] == "Nenhuma marcada."


def test_marcar_todas_as_conversas_respeita_a_lista(j):
    j.lista_conv.SetFocus()
    j.lista_conv.SetSelection(0)
    j._char_hook(Tecla(wx_falso.WXK_SPACE, ctrl=True))
    j._opcoes_em_massa_conv()[0][1]()
    assert j.marc_conv == set(j._chaves_conv)
    assert len(j._marcadas_conv()) == len(j._chaves_conv)


def test_atalhos_de_conversa_valem_para_todas_as_marcadas(j):
    j.lista_conv.SetFocus()
    j.lista_conv.SetSelection(0)
    j._char_hook(Tecla(wx_falso.WXK_SPACE, ctrl=True))
    j.lista_conv.SetSelection(1)
    j._char_hook(Tecla(wx_falso.WXK_SPACE))
    assert len(j.marc_conv) == 2
    j._fixar_conversa()                      # o atalho, sem conversa dada
    assert all(c.fixada for c in j.indice.values())
    assert not j.modo_conv and not j.marc_conv


def test_apagar_e_arquivar_pelo_atalho_usam_as_marcadas(j):
    chamadas = []
    j._massa_conversas = lambda acao: chamadas.append(("c", acao))
    j._massa_mensagens = lambda acao: chamadas.append(("m", acao))
    j.lista_conv.SetFocus()
    j.lista_conv.SetSelection(0)
    j._char_hook(Tecla(wx_falso.WXK_SPACE, ctrl=True))
    j._apagar_conversa()
    j._arquivar_conversa()
    j._silenciar_conversa()
    j._marcar_conversa_lida()
    assert chamadas == [("c", "apagar"), ("c", "arquivar"),
                        ("c", "silenciar"), ("c", "lidas")]


def test_atalhos_de_mensagem_valem_para_todas_as_marcadas(j):
    chamadas = []
    j._massa_mensagens = lambda acao: chamadas.append(acao)
    _abrir_com_caixa(j)
    j.lista_msgs.SetFocus()
    j.lista_msgs.SetSelection(len(j.lista_msgs.itens) - 1)
    j._char_hook(Tecla(wx_falso.WXK_SPACE, ctrl=True))
    j._favoritar_mensagem()
    j._apagar_mensagem()
    j._copiar()
    assert chamadas == ["favoritar", "apagar", "copiar"]


def test_sem_marcas_o_atalho_age_so_no_item_em_foco(j):
    chamadas = []
    j._massa_conversas = lambda acao: chamadas.append(acao)
    j.lista_conv.SetFocus()
    j.lista_conv.SetSelection(0)
    j._fixar_conversa()
    assert chamadas == [] and j._conversa_selecionada().fixada


def test_grupo_limpar_conversa_apaga_mensagens_e_mantem_na_lista(j):
    _abrir_com_caixa(j)
    chave = ("t1", "20")
    j.banco.salvar_mensagens([m.Mensagem("t1", "20", "5", texto="oi",
                                         data=AGORA)])
    j._limpar_conversa(j.indice[chave])
    assert j.banco.mensagens("t1", "20") == []
    assert chave in j.indice


class _DlgFavoritas:
    """wx.MessageDialog falso para _escolher_sobre_favoritas: resposta e
    textos sao de classe, para o teste configurar antes de chamar."""
    resposta = None
    textos = []

    def __init__(self, pai, texto, titulo, estilo):
        _DlgFavoritas.textos.append(texto)

    def SetYesNoCancelLabels(self, *a):
        pass

    def ShowModal(self):
        return _DlgFavoritas.resposta

    def Destroy(self):
        pass


def _com_dialogo_favoritas(monkeypatch, resposta):
    _DlgFavoritas.resposta = resposta
    _DlgFavoritas.textos = []
    monkeypatch.setattr(jm.wx, "MessageDialog", _DlgFavoritas, raising=False)
    return _DlgFavoritas


def test_limpar_conversa_mantem_as_favoritas_escolhendo_manter(j, monkeypatch):
    _abrir_com_caixa(j)
    chave = ("t1", "20")
    fav = m.Mensagem("t1", "20", "5", texto="oi", data=AGORA)
    m.atualizar_extras(fav, favorita=True)
    comum = m.Mensagem("t1", "20", "6", texto="tchau", data=AGORA)
    j.banco.salvar_mensagens([fav, comum])
    dlg = _com_dialogo_favoritas(monkeypatch, jm.wx.ID_YES)
    j._limpar_conversa(j.indice[chave])
    assert "mensagens favoritas" in dlg.textos[-1]
    restantes = j.banco.mensagens("t1", "20")
    assert [x.id for x in restantes] == ["5"]
    assert chave in j.indice


def test_limpar_conversa_escolhendo_apagar_tudo_leva_as_favoritas_junto(
        j, monkeypatch):
    _abrir_com_caixa(j)
    chave = ("t1", "20")
    fav = m.Mensagem("t1", "20", "5", texto="oi", data=AGORA)
    m.atualizar_extras(fav, favorita=True)
    j.banco.salvar_mensagens([fav])
    _com_dialogo_favoritas(monkeypatch, jm.wx.ID_NO)
    j._limpar_conversa(j.indice[chave])
    assert j.banco.mensagens("t1", "20") == []


def test_limpar_conversa_com_favorita_pergunta_mesmo_sem_pergunta_ligada(
        j, monkeypatch):
    _abrir_com_caixa(j)
    chave = ("t1", "20")
    fav = m.Mensagem("t1", "20", "5", texto="oi", data=AGORA)
    m.atualizar_extras(fav, favorita=True)
    j.banco.salvar_mensagens([fav])
    j.cfg.set("confirmar_limpar_conversa", False)   # "sem pergunta" ligada
    _com_dialogo_favoritas(monkeypatch, jm.wx.ID_CANCEL)
    j._limpar_conversa(j.indice[chave])
    assert [x.id for x in j.banco.mensagens("t1", "20")] == ["5"]  # desistiu


def test_limpar_conversa_com_a_opcao_desligada_apaga_as_favoritas_tambem(j):
    _abrir_com_caixa(j)
    chave = ("t1", "20")
    fav = m.Mensagem("t1", "20", "5", texto="oi", data=AGORA)
    m.atualizar_extras(fav, favorita=True)
    j.banco.salvar_mensagens([fav])
    j.cfg.set("limpar_manter_favoritas", False)
    j._limpar_conversa(j.indice[chave])
    assert j.banco.mensagens("t1", "20") == []


def test_limpar_conversa_zera_as_nao_lidas_na_lista_na_hora(j):
    _abrir_com_caixa(j)
    chave = ("t1", "20")
    j.banco.salvar_mensagens([m.Mensagem("t1", "20", "5", texto="oi",
                                         data=AGORA)])
    j.indice[chave].nao_lidas = 3
    j._refazer_lista()
    assert "3 não lidas" in j._rotulos_conv[j._chaves_conv.index(chave)]
    j._limpar_conversa(j.indice[chave])
    assert j.indice[chave].nao_lidas == 0
    assert "não lida" not in j._rotulos_conv[j._chaves_conv.index(chave)]


def test_grupo_sair_so_apaga_da_lista_se_o_servico_aceitou(j):
    chave = ("t1", "20")
    j._saiu_do_grupo(j.indice[chave], True, False)       # falhou
    assert chave in j.indice
    j._saiu_do_grupo(j.indice[chave], False, True)       # saiu, ficou
    assert chave in j.indice
    j._saiu_do_grupo(j.indice[chave], True, True)        # saiu e apagou
    assert chave not in j.indice


def test_limpar_conversa_escolhendo_celular_lembra_e_manda(j, monkeypatch):
    conv = j.indice[("t1", "20")]
    conv.tipo = "grupo"
    j.banco.salvar_mensagens([m.Mensagem("t1", "20", "L1", texto="oi")])
    pedidos = []
    prov = j.contas.provedor("t1")
    prov.limpar_conversa = lambda cid, ultima: pedidos.append(
        (cid, ultima.id)) or True
    monkeypatch.setattr(j, "_perguntar_celular", lambda *a: None)
    j._limpar_conversa(conv)                     # desistiu: nada sai
    assert j.banco.mensagens("t1", "20", 1)
    monkeypatch.setattr(j, "_perguntar_celular", lambda *a: True)

    class Direto:
        def __init__(self, target, args, **k):
            self.t, self.a = target, args

        def start(self):
            self.t(*self.a)
    monkeypatch.setattr(jm.threading, "Thread", Direto)
    j._limpar_conversa(conv)
    assert pedidos == [("20", "L1")]
    assert not j.banco.mensagens("t1", "20", 1)


def test_apagar_conversa_com_favorita_pergunta_antes(j, monkeypatch):
    chave = ("t1", "10")
    fav = m.Mensagem("t1", "10", "5", texto="oi", data=AGORA)
    m.atualizar_extras(fav, favorita=True)
    j.banco.salvar_mensagens([fav])
    dlg = _com_dialogo_favoritas(monkeypatch, jm.wx.ID_CANCEL)
    j._apagar_conversa(j.indice[chave])
    assert chave in j.indice            # desistiu no aviso de favoritas
    assert "mensagens favoritas" in dlg.textos[-1]


def test_apagar_conversa_escolhendo_manter_favoritas_vira_limpar(
        j, monkeypatch):
    chave = ("t1", "10")
    fav = m.Mensagem("t1", "10", "5", texto="oi", data=AGORA)
    m.atualizar_extras(fav, favorita=True)
    comum = m.Mensagem("t1", "10", "6", texto="tchau", data=AGORA)
    j.banco.salvar_mensagens([fav, comum])
    _com_dialogo_favoritas(monkeypatch, jm.wx.ID_YES)
    j._apagar_conversa(j.indice[chave])
    assert chave in j.indice                   # nao apagou a conversa
    assert [x.id for x in j.banco.mensagens("t1", "10")] == ["5"]


def test_apagar_conversa_escolhendo_apagar_tudo(j, monkeypatch):
    chave = ("t1", "10")
    fav = m.Mensagem("t1", "10", "5", texto="oi", data=AGORA)
    m.atualizar_extras(fav, favorita=True)
    j.banco.salvar_mensagens([fav])
    _com_dialogo_favoritas(monkeypatch, jm.wx.ID_NO)
    wx_falso.resposta_messagebox[0] = wx_falso.YES    # confirma o apagar
    j._apagar_conversa(j.indice[chave])
    assert chave not in j.indice
    wx_falso.resposta_messagebox[0] = wx_falso.NO


def test_apagar_conversa_com_a_opcao_desligada_nao_pergunta(j, monkeypatch):
    chave = ("t1", "10")
    fav = m.Mensagem("t1", "10", "5", texto="oi", data=AGORA)
    m.atualizar_extras(fav, favorita=True)
    j.banco.salvar_mensagens([fav])
    j.cfg.set("limpar_manter_favoritas", False)

    def sem_dialogo(*a, **k):
        raise AssertionError("nao devia perguntar com a opcao desligada")
    monkeypatch.setattr(jm.wx, "MessageDialog", sem_dialogo, raising=False)
    wx_falso.resposta_messagebox[0] = wx_falso.YES    # confirma o apagar
    j._apagar_conversa(j.indice[chave])
    assert chave not in j.indice
    wx_falso.resposta_messagebox[0] = wx_falso.NO


def test_grupo_apagar_pergunta_a_acao_e_encaminha(j, monkeypatch):
    conv = j.indice[("t1", "20")]
    conv.tipo = "grupo"
    chamadas = []
    j._limpar_conversa = lambda c: chamadas.append(("limpar", c.id))
    j._sair_do_grupo = lambda c, p, ap, cel=False, pt=False: chamadas.append(
        ("sair", ap))
    for acao in ("limpar", "sair_apagar", None):
        monkeypatch.setattr(jm.dialogos, "escolher_acao_grupo",
                            lambda pai, nome, pode, a=acao: a)
        j._apagar_conversa(conv)
    assert chamadas == [("limpar", "20"), ("sair", True)]


def test_botao_de_contato_diz_iniciar_conversa_ou_que_nao_ha_conversa(j):
    _abrir_com_caixa(j)
    x = j._mensagem_selecionada()
    m.guardar_extras(x, mencoes=[
        {"nome": "Ana", "telefone": "+5551", "id": "5551@s.whatsapp.net"},
        {"nome": "Cao", "telefone": "11 2222-3333", "id": ""}])
    j.banco.salvar_mensagens([x])
    j._botoes_chave = None
    j._atualizar_botoes()
    rotulos = [b.GetLabel() for b in j.botoes_mencao
               if getattr(b, "visivel", False)]
    assert rotulos == ["Iniciar conversa com Ana, +5551",
                       "Contato sem conversa possível: Cao, 11 2222-3333"]


def test_botoes_nao_sao_refeitos_a_cada_mensagem_com_o_mesmo_conjunto(j):
    # descer entre mensagens sem botoes nao mexe nos botoes nem no Layout
    # (no JAWS, isso fazia falar de novo a janela e a posicao do item)
    _abrir_com_caixa(j)
    j._botoes_chave = None
    j._atualizar_botoes()
    layouts = []
    j.painel.Layout = lambda *a, **k: layouts.append(1)
    x = j._mensagem_selecionada()
    for ident in ("a1", "a2", "a3"):
        y = m.Mensagem("t1", "10", ident, texto="oi")
        j._mensagem_selecionada = lambda y=y: y
        j._atualizar_botoes()
        assert j._msg_das_acoes is y          # as acoes seguem a mensagem
    assert layouts == []
    assert x is not None


def test_linha_de_botoes_reserva_a_altura_com_ou_sem_botoes(j):
    # da mensagem de voz (com botoes) para a seguinte (sem) a lista nao pode
    # mudar de tamanho: o JAWS falava de novo a janela e a posicao do item
    # (a altura em si so se mede com o wx de verdade: ver o roteiro em
    # docs/decisoes.md; aqui, que a linha unica existe)
    assert j.linha_botoes is not None


def test_encaminhar_envia_para_as_conversas_escolhidas(j, monkeypatch):
    from aurora_social.interface import encaminhar as je
    _abrir_com_caixa(j)

    class Dialogo:
        def __init__(self, pai, destinos, rotulo_de, resumo, categorias=None, **k):
            assert any(d[1] == "10" for d in destinos)
            assert rotulo_de(destinos[0])
            self.resumo = resumo

        def ShowModal(self):
            return jm.wx.ID_OK

        def escolhidos(self):
            return [("t1", "10", "Ana", "privada")]

        def Destroy(self):
            pass
    monkeypatch.setattr(je, "DialogoEncaminhar", Dialogo)
    j._encaminhar()
    assert ("enviar", "10", "oi", "") in j.contas.p.pedidos
    assert "10" in j.contas.p.encaminhadas


def test_encaminhar_midia_nao_baixada_avisa_e_nao_abre_o_dialogo(
        j, monkeypatch):
    from aurora_social.interface import encaminhar as je
    _abrir_com_caixa(j)
    j.b.publicar(ev.MensagensCarregadas("t1", "20", [m.Mensagem(
        "t1", "20", "6", tipo=m.FOTO, data=AGORA + 100)]))
    j.lista_msgs.SetSelection(len(j.lista_msgs.itens) - 1)
    ditas = []
    j.fala.falar = lambda t, interromper=False: ditas.append(t)
    monkeypatch.setattr(jm.wx, "MessageBox", lambda *a, **k: None)
    monkeypatch.setattr(je, "DialogoEncaminhar", lambda *a: (_ for _ in (
    )).throw(AssertionError("nao devia abrir")))
    j._encaminhar()
    assert any("Nada para encaminhar" in t for t in ditas)


def test_responder_em_particular_abre_a_conversa_da_pessoa_citando_a_mensagem(j):
    j.indice[("t1", "20")].tipo = "grupo"
    j.b.publicar(ev.MensagensCarregadas("t1", "20", [m.Mensagem(
        "t1", "20", "5", autor="Bia", texto="oi pessoal", data=AGORA,
        remetente="5551999990000@s.whatsapp.net")]))
    j._abrir_conversa(j.indice[("t1", "20")])
    j.contas.p.pessoa_da_mensagem = lambda x: (
        "5551999990000@s.whatsapp.net", "+5551999990000", [])
    x = j._mensagens_atuais()[-1]
    assert j._pode_responder_em_particular(x)
    j._responder_em_particular(x)
    assert j.atual == ("t1", "5551999990000@s.whatsapp.net")
    assert j.indice[j.atual].nome == "Bia"
    assert j.resposta_a is x
    j.caixa.SetValue("falo aqui")
    j._enviar_texto()
    assert ("enviar", "5551999990000@s.whatsapp.net", "falo aqui", "5") \
        in j.contas.p.pedidos


def test_resposta_em_particular_cita_a_mensagem_do_grupo_e_leva_ate_ela(j):
    j.indice[("t1", "20")].tipo = "grupo"
    j.indice[("t1", "20")].nome = "Turma"
    j.banco.salvar_mensagens([m.Mensagem(
        "t1", "20", "5", autor="Bia", texto="oi pessoal", data=AGORA,
        remetente="5551999990000@s.whatsapp.net")])
    r = m.Mensagem("t1", "10", "r1", minha=True, texto="falo aqui",
                   data=AGORA + 5, resposta_a="5")
    j.banco.salvar_mensagens([r])
    j.contas.servico = lambda conta_id: "whatsapp"
    j._abrir_conversa(j.indice[("t1", "10")])
    linha = j._itens_msgs[j.mapa.index("r1")]
    assert 'Bia, no grupo Turma: "oi pessoal"' in linha
    selecionar(j, "r1")
    j._ir_para_respondida()
    assert j.atual == ("t1", "20") and j._chave_selecionada() == "5"
    j._char_hook(Tecla(wx_falso.WXK_ESCAPE))      # volta para a resposta
    assert j.atual == ("t1", "10") and j._chave_selecionada() == "r1"


def test_responder_em_particular_so_em_grupo_e_de_outra_pessoa(j):
    _abrir_com_caixa(j)                        # conversa com pessoa
    x = j._mensagens_atuais()[-1]
    j.contas.p.pessoa_da_mensagem = lambda x: ("a@s.whatsapp.net", "+1", [])
    assert not j._pode_responder_em_particular(x)


def test_queda_curta_nao_toca_nem_fala(j, monkeypatch):
    sons, ditas = [], []
    monkeypatch.setattr(jm, "bipe", lambda tipo, valor=None, servico="": sons.append(tipo))
    j.fala.falar = lambda t, interromper=False: ditas.append(t)
    j.b.publicar(ev.EstadoConta("t1", ev.CONECTADA))
    assert sons == []                                  # conectar nao e voltar
    ditas.clear()
    j.b.publicar(ev.EstadoConta("t1", ev.DESCONECTADA))
    j.b.publicar(ev.EstadoConta("t1", ev.CONECTADA))   # voltou antes do prazo
    assert sons == [] and ditas == []
    # o aviso agendado da queda que ja acabou nao faz nada
    j._avisar_queda_longa("t1", j._quedas["t1"])
    assert sons == []


def test_queda_longa_toca_desconectada_e_reconectada(j, monkeypatch):
    sons, ditas = [], []
    monkeypatch.setattr(jm, "bipe", lambda tipo, valor=None, servico="": sons.append(tipo))
    j.fala.falar = lambda t, interromper=False: ditas.append(t)
    j.b.publicar(ev.EstadoConta("t1", ev.CONECTADA))
    ditas.clear()
    j.b.publicar(ev.EstadoConta("t1", ev.DESCONECTADA))
    j._avisar_queda_longa("t1", j._quedas["t1"])       # passou o prazo
    assert sons == ["desconectada"]
    j.b.publicar(ev.EstadoConta("t1", ev.CONECTADA))
    assert sons == ["desconectada", "reconectada"]
    assert any("conectado" in t for t in ditas)


def test_aviso_de_queda_antiga_nao_vale_para_a_queda_nova(j, monkeypatch):
    sons = []
    monkeypatch.setattr(jm, "bipe", lambda tipo, valor=None, servico="": sons.append(tipo))
    j.b.publicar(ev.EstadoConta("t1", ev.CONECTADA))
    j.b.publicar(ev.EstadoConta("t1", ev.DESCONECTADA))
    primeira = j._quedas["t1"]
    j.b.publicar(ev.EstadoConta("t1", ev.CONECTADA))
    j.b.publicar(ev.EstadoConta("t1", ev.DESCONECTADA))   # segunda queda
    j._avisar_queda_longa("t1", primeira)                 # prazo da primeira
    assert sons == []


def test_som_da_mensagem_nova_depende_de_onde_ela_chegou(j, monkeypatch):
    sons = []
    monkeypatch.setattr(jm, "bipe", lambda tipo, valor=None, servico="": sons.append(tipo))
    j.indice[("t1", "20")].tipo = "grupo"
    nova = lambda i: m.Mensagem("t1", "20", i, autor="Bia", texto="oi",
                                data=AGORA + 50)
    j.b.publicar(ev.MensagemNova(nova("30"), j.indice[("t1", "20")]))
    j._abrir_conversa(j.indice[("t1", "20")])
    sons.clear()
    j.b.publicar(ev.MensagemNova(nova("31"), j.indice[("t1", "20")]))
    assert sons == ["nova_aberta"]
    j._fechar_conversa()
    sons.clear()
    j.b.publicar(ev.MensagemNova(nova("32"), j.indice[("t1", "20")]))
    assert sons == ["nova_grupo"]


def test_conversa_somente_leitura_nao_mostra_caixa_nem_botoes_de_envio(j):
    ditas = []
    j.fala.falar = lambda t, interromper=False: ditas.append(t)
    j.indice[("t1", "20")].somente_leitura = True
    j._abrir_conversa(j.indice[("t1", "20")])
    assert not j.caixa.visivel
    assert not any(b.visivel for b in j.botoes_envio)
    assert any("somente leitura" in t for t in ditas)
    # nada que escreva funciona
    j.caixa.SetValue("oi")
    j._enviar_texto()
    assert not [p for p in j.contas.p.pedidos if p[0] == "enviar"]
    assert j._destino_do_envio() is None
    j._mostrar_caixa()                      # nao leva o foco para a caixa


def test_conversa_que_vira_somente_leitura_esconde_a_caixa_e_volta(j):
    j._abrir_conversa(j.indice[("t1", "20")])
    assert j.caixa.visivel
    nova = m.Conversa("t1", "20", j.indice[("t1", "20")].nome,
                      somente_leitura=True)
    j.b.publicar(ev.ConversasAtualizadas("t1", [nova]))
    assert not j.caixa.visivel and not j.botao_enviar.visivel
    nova = m.Conversa("t1", "20", nova.nome)
    j.b.publicar(ev.ConversasAtualizadas("t1", [nova]))
    assert j.caixa.visivel and j.botao_enviar.visivel


def _mensagem_minha(j, texto="ola", antes=60):
    _abrir_com_caixa(j)
    x = m.Mensagem("t1", "20", "9", minha=True, texto=texto,
                   data=time.time() - antes, estado=m.ENVIADA)
    j.b.publicar(ev.MensagensCarregadas("t1", "20", [x]))
    j.lista_msgs.SetSelection(j.mapa.index("9"))
    j.estados["t1"] = ev.CONECTADA
    j.contas.p.JANELA_EDICAO = 900
    return x


def test_editar_mensagem_poe_o_texto_na_caixa_e_enter_manda_a_edicao(j):
    pedidos = []
    j.contas.p.editar_mensagem = lambda x, t: pedidos.append((x.id, t))
    x = _mensagem_minha(j)
    j.caixa.SetValue("rascunho")
    assert j._pode_editar(x)
    j._editar_mensagem()
    assert j.editando is x and j.caixa.GetValue() == "ola"
    assert "Editando" in j.rot_caixa.GetLabel()
    j.caixa.SetValue("ola, tudo bem?")
    j._enviar_texto()
    assert pedidos == [("9", "ola, tudo bem?")]
    assert j.editando is None and j.caixa.GetValue() == "rascunho"
    assert not [p for p in j.contas.p.pedidos if p[0] == "enviar"]


def test_esc_cancela_a_edicao_e_devolve_o_rascunho(j):
    j.contas.p.editar_mensagem = lambda x, t: (_ for _ in ()).throw(
        AssertionError("nao devia editar"))
    _mensagem_minha(j)
    j.caixa.SetValue("rascunho")
    j._editar_mensagem()
    j._sair_da_caixa()
    assert j.editando is None and j.caixa.GetValue() == "rascunho"
    j._editar_mensagem()
    j._enviar_texto()                    # sem mudar nada: so cancela
    assert j.editando is None and j.caixa.GetValue() == "rascunho"


def test_nao_edita_fora_do_prazo_nem_mensagem_dos_outros_nem_vazia(j):
    x = _mensagem_minha(j, antes=3600)           # passou de 15 minutos
    assert not j._pode_editar(x)
    outra = m.Mensagem("t1", "20", "8", minha=False, texto="oi",
                       data=time.time())
    assert not j._pode_editar(outra)
    j.contas.p.editar_mensagem = lambda x, t: None
    nova = _mensagem_minha(j, antes=10)
    j._editar_mensagem()
    j.caixa.SetValue("   ")
    j._enviar_texto()
    assert j.editando is nova                    # continua editando


# ------------------------------------------------ detalhes da conversa
def _controle(j, tipo="privada", dados=None):
    from aurora_social.interface.detalhes import ControleDetalhes
    from aurora_social.nucleo import detalhes as det
    conv = j.indice[("t1", "20")]
    conv.tipo = tipo
    c = ControleDetalhes(j, conv)
    c.mensagens = [m.Mensagem("t1", "20", "1", tipo=m.FOTO, texto="praia",
                              autor="Ana", data=AGORA),
                   m.Mensagem("t1", "20", "2", texto="veja https://x.com/a",
                              autor="Ana", data=AGORA + 1)]
    c.est = det.estatisticas(c.mensagens, [])
    c.dados = dados
    return c


def test_detalhes_de_pessoa_mostra_dados_do_contato_e_botoes(j):
    c = _controle(j, "privada", {"telefone": "+5551999990000",
                                 "nome_no_perfil": "Ana S.",
                                 "usuario": "@ana"})
    texto = "\n".join(c._linhas())
    assert "Telefone: +5551999990000" in texto
    assert "Nome de usuário: @ana" in texto and "Nome no perfil: Ana S." in texto
    assert "Mensagens guardadas: 2." in texto and "Fotos: 1" in texto
    assert [r for r, _ in c._botoes()] == [
        "&Editar contato", "&Mídias", "&Baixar as mídias que faltam...",
        "&Grupos em comum",
        "S&om desta conversa...",
        "Mensagens fa&voritas", "Mensagens fi&xadas",
        "&Limpar a conversa..."]


def test_detalhes_de_grupo_mostram_membros_e_so_admin_ve_administrar(j):
    gente = [{"id": "1@s.whatsapp.net", "nome": "Ana", "telefone": "+1",
              "admin": True, "dono": True, "eu": False},
             {"id": "2@s.whatsapp.net", "nome": "Bia", "telefone": "+2",
              "admin": False, "dono": False, "eu": True}]
    dados = {"nome": "Turma", "descricao": "Aviso", "criado_em": AGORA,
             "dono": "Ana", "anuncio": True, "trancado": False,
             "sou_admin": False, "participantes": gente}
    c = _controle(j, "grupo", dados)
    texto = "\n".join(c._linhas())
    assert "Membros: 2 (1 administrador)" in texto
    assert "Quem envia mensagens: só administradores" in texto
    assert "Você não é administrador." in texto
    assert "Criador: Ana" in texto
    rotulos = [r for r, _ in c._botoes()]
    assert rotulos == ["Ver &membros (2)", "&Mídias",
                       "&Baixar as mídias que faltam...",
                       "S&om desta conversa...",
                       "Mensagens fa&voritas", "Mensagens fi&xadas",
                       "Participantes si&lenciados", "&Limpar a conversa..."]
    dados["sou_admin"] = True
    assert "&Administrar grupo" in [r for r, _ in c._botoes()]
    dados["comunidade"] = True
    assert "&Grupos da comunidade" in [r for r, _ in c._botoes()]


def test_detalhes_de_canal_e_menu_dos_itens_de_midia(j):
    c = _controle(j, "canal", {"descricao": "Sobre", "seguidores": 1200,
                               "verificado": True, "papel": "seguidor",
                               "silenciado": False,
                               "link": "https://whatsapp.com/channel/abc"})
    texto = "\n".join(c._linhas())
    assert "Seguidores: 1200" in texto and "Verificado: sim" in texto
    assert "Link: https://whatsapp.com/channel/abc" in texto
    assert "&Silenciar o canal" in [r for r, _ in c._botoes()]
    foto = c.mensagens[0]
    rotulos = [r for r, _ in c._menu_midia(foto)]
    assert rotulos[0] == "Abrir" and "Salvar em um arquivo..." in rotulos
    assert "Copiar legenda" in rotulos and "Copiar foto" in rotulos
    assert rotulos[-2:] == ["Apagar...", "Ver na conversa"]
    link = c.mensagens[1]
    rotulos = [r for r, _ in c._menu_midia(link)]
    assert rotulos[0] == "Abrir o link" and "Copiar link" in rotulos


def test_canal_que_a_conta_nao_segue_oferece_seguir_e_nao_deixar_de_seguir(j):
    c = _controle(j, "canal", {"descricao": "Sobre", "seguidores": 1200,
                               "verificado": False, "participa": False,
                               "papel": "você não segue este canal",
                               "silenciado": False, "link": ""})
    rotulos = [r for r, _ in c._botoes()]
    assert "&Seguir o canal" in rotulos
    assert "&Deixar de seguir" not in rotulos
    assert "&Silenciar o canal" not in rotulos
    assert "Seu papel: você não segue este canal" in "\n".join(c._linhas())
    c.dados["participa"] = True
    rotulos = [r for r, _ in c._botoes()]
    assert "&Deixar de seguir" in rotulos and "&Seguir o canal" not in rotulos


def test_menu_do_membro_traz_os_itens_da_lista_de_conversas(j):
    c = _controle(j, "grupo", {"sou_admin": True, "participantes": []})
    j.indice[("t1", "5551@s.whatsapp.net")] = m.Conversa(
        "t1", "5551@s.whatsapp.net", "Ana", "whatsapp", "privada")
    membro = {"id": "5551@s.whatsapp.net", "nome": "Ana", "telefone": "+1",
              "admin": False, "dono": False, "eu": False}
    rotulos = [r for r, _ in c._menu_membro(membro)]
    assert rotulos[0] == "Iniciar conversa"
    for esperado in ("Detalhes da conversa", "Arquivar", "Fixar", "Silenciar",
                     "Apagar conversa...", "Salvar como contato...",
                     "Promover a administrador", "Remover do grupo..."):
        assert esperado in rotulos
    # trancar e destrancar so pelo celular: o Aurora Social nao tem o comando
    assert "Trancar" not in rotulos and "Destrancar" not in rotulos
    assert c._menu_membro(dict(membro, eu=True)) == []
    sem_admin = _controle(j, "grupo", {"sou_admin": False})
    assert "Remover do grupo..." not in [
        r for r, _ in sem_admin._menu_membro(membro)]


def test_botao_entrar_no_grupo_consulta_confirma_e_entra(j, monkeypatch):
    class Sincrono:
        def __init__(self, target=None, args=(), **k):
            self.target, self.args = target, args

        def start(self):
            if self.target is not jm.bipe and "_tocar" not in getattr(
                    self.target, "__name__", ""):
                self.target(*self.args)
    monkeypatch.setattr(jm.threading, "Thread", Sincrono)
    ditas, caixas = [], []
    j.fala.falar = lambda t, interromper=False: ditas.append(t)
    monkeypatch.setattr(jm.wx, "MessageBox", lambda texto, *a, **k:
                        caixas.append(texto) or jm.wx.YES)
    entrou = []
    p = j.contas.p
    p.previa_do_convite = lambda msg, acao: {
        "nome": "Turma", "membros": 12, "descricao": "Avisos",
        "ja_participa": False}
    p.entrar_no_grupo = lambda msg, acao: entrou.append(acao["codigo"]) or (
        True, "Você entrou no grupo.")
    p.atualizar_conversas = lambda: entrou.append("atualizou")
    x = m.Mensagem("t1", "20", "5", texto="convite")
    j._tocar_acao(x, {"tipo": "entrar", "codigo": "ABC",
                      "rotulo": "Entrar no grupo Turma"})
    assert "Entrar em Turma? 12 membros. Descrição: Avisos" in caixas[0]
    assert entrou == ["ABC", "atualizou"]
    assert "Você entrou no grupo." in ditas
    # convite que nao vale mais: avisa e nao pergunta
    entrou.clear()
    caixas.clear()
    p.previa_do_convite = lambda msg, acao: {"erro": "O convite expirou."}
    j._tocar_acao(x, {"tipo": "entrar", "codigo": "ABC", "rotulo": "x"})
    assert caixas == ["O convite expirou."] and entrou == []
    # ja esta no grupo
    p.previa_do_convite = lambda msg, acao: {"nome": "Turma",
                                             "ja_participa": True}
    caixas.clear()
    j._tocar_acao(x, {"tipo": "entrar", "codigo": "ABC", "rotulo": "x"})
    assert caixas == ["Você já está em Turma."] and entrou == []


def _ia_pronta(j, monkeypatch, tmp_path, tipo=m.VOZ, nome=""):
    from aurora_social.nucleo.ia import cofre as cofre_ia
    from aurora_social.nucleo.ia import servico as servico_ia
    arquivo = tmp_path / "voz.ogg"
    arquivo.write_bytes(b"OggS" + b"0" * 30)

    class Sincrono:
        def __init__(self, target=None, args=(), **k):
            self.target, self.args = target, args

        def start(self):
            if "_tocar" not in getattr(self.target, "__name__", ""):
                self.target(*self.args)
    monkeypatch.setattr(jm.threading, "Thread", Sincrono)
    monkeypatch.setattr(jm.wx, "MessageBox", lambda *a, **k: jm.wx.YES)
    j.cofre_ia = cofre_ia.Cofre(str(tmp_path / "ia.json"))
    j.cofre_ia.guardar("openai", "K")
    j.cfg.set("ia_ordem", {"audio": ["openai"]})
    j.midias = types.SimpleNamespace(caminho=lambda x: str(arquivo),
                                     baixar=lambda x: None)
    chamadas = []
    monkeypatch.setattr(servico_ia, "executar", lambda *a, **k: chamadas.append(
        a) or servico_ia.Resultado("ola, tudo bem?", "OpenAI", "gpt"))
    _abrir_com_caixa(j)
    x = m.Mensagem("t1", "20", "7", tipo=tipo, nome_arquivo=nome,
                   data=AGORA + 100, autor="Ana")
    j.b.publicar(ev.MensagensCarregadas("t1", "20", [x]))
    return x, chamadas


def test_transcrever_audio_guarda_o_texto_na_mensagem_e_mostra_na_linha(
        j, monkeypatch, tmp_path):
    x, chamadas = _ia_pronta(j, monkeypatch, tmp_path)
    ditas = []
    j.fala.falar = lambda t, interromper=False: ditas.append(t)
    rotulos = [r for r, _ in j._opcoes_ia(x)]
    assert rotulos == ["Transcrever o áudio"]
    j._ia_processar(x)
    assert chamadas[0][0] == "audio" and chamadas[0][2] == "openai"
    assert "openai" in j.cfg.get("ia_consentimento")
    guardada = j.banco.mensagem("t1", "20", "7")
    assert m.extras_de(guardada)["ia"]["texto"] == "ola, tudo bem?"
    assert "transcrição: ola, tudo bem?" in m.formatar(
        x, m.ESTILO_AUTOR_PRIMEIRO)
    assert any(t.startswith("Transcrição: ola") for t in ditas)
    assert [r for r, _ in j._opcoes_ia(x)] == [
        "Ver a transcrição", "Transcrever o áudio de novo"]
    assert ("texto", "Copiar transcrição", "ola, tudo bem?") in \
        m.conteudos_copiaveis(x)


def test_descrever_foto_de_perfil_usa_os_provedores_de_imagem(
        j, monkeypatch, tmp_path):
    x, chamadas = _ia_pronta(j, monkeypatch, tmp_path)
    foto = tmp_path / "contato.jpg"
    foto.write_bytes(b"\xff\xd8\xff")
    ditas, janelas = [], []
    j.fala.falar = lambda t, interromper=False: ditas.append(t)
    monkeypatch.setattr(jm.dialogos, "mostrar_texto",
                        lambda pai, titulo, texto, rotulo, **k:
                        janelas.append((titulo, texto)))
    abertas = []
    j._configuracoes = lambda categoria=None: abertas.append(categoria)
    j.cfg.set("ia_ordem", {"imagem": ["openai"]})
    j._ia_descrever_arquivo(str(foto), "Foto do contato Ana")
    assert chamadas[0][0] == "imagem" and chamadas[0][1] == str(foto)
    assert janelas == [("Foto do contato Ana", "ola, tudo bem?")]
    assert any(t.startswith("Foto do contato Ana: ola") for t in ditas)
    assert "openai" in j.cfg.get("ia_consentimento")
    # sem provedor de imagem marcado: manda para as configuracoes
    j.cfg.set("ia_ordem", {})
    j._ia_descrever_arquivo(str(foto), "Foto do contato Ana")
    assert abertas == ["Inteligência artificial"] and len(chamadas) == 1


def test_sem_provedor_ou_sem_chave_manda_para_as_configuracoes(
        j, monkeypatch, tmp_path):
    x, chamadas = _ia_pronta(j, monkeypatch, tmp_path)
    abertas = []
    j._configuracoes = lambda categoria=None: abertas.append(categoria)
    j.cfg.set("ia_ordem", {})
    j._ia_processar(x)
    j.cfg.set("ia_ordem", {"audio": ["gemini"]})       # sem chave guardada
    j._ia_processar(x)
    assert abertas == ["Inteligência artificial"] * 2 and chamadas == []


def test_midia_nao_baixada_baixa_antes_e_processa_ao_chegar(
        j, monkeypatch, tmp_path):
    x, chamadas = _ia_pronta(j, monkeypatch, tmp_path)
    baixou = []
    j.cfg.set("ia_consentimento", ["openai"])
    j.midias = types.SimpleNamespace(caminho=lambda y: None,
                                     baixar=lambda y: baixou.append(y.id))
    j._ia_processar(x)
    assert baixou == ["7"] and x.chave in j._ia_pendentes and chamadas == []
    j.midias = types.SimpleNamespace(
        caminho=lambda y: str(tmp_path / "voz.ogg"), baixar=lambda y: None)
    j.b.publicar(ev.MidiaBaixada("t1", "20", "7", str(tmp_path / "voz.ogg")))
    assert len(chamadas) == 1 and not j._ia_pendentes


def test_generos_da_ia_e_erro_do_provedor_e_avisado(j, monkeypatch, tmp_path):
    x, _ = _ia_pronta(j, monkeypatch, tmp_path)
    assert j._genero_ia(m.Mensagem("t", "c", "1", tipo=m.FOTO)) == "imagem"
    assert j._genero_ia(m.Mensagem("t", "c", "1", tipo=m.FIGURINHA)) == \
        "figurinha"
    assert j._genero_ia(m.Mensagem("t", "c", "1", tipo=m.VIDEO)) == "video"
    assert j._genero_ia(m.Mensagem("t", "c", "1", tipo=m.DOCUMENTO,
                                   nome_arquivo="Edital.PDF")) == "pdf"
    assert j._genero_ia(m.Mensagem("t", "c", "1", tipo=m.DOCUMENTO,
                                   nome_arquivo="a.docx")) == ""
    assert j._genero_ia(m.Mensagem("t", "c", "1", tipo=m.TEXTO)) == ""
    ditas = []
    j.fala.falar = lambda t, interromper=False: ditas.append(t)
    j._ia_pronto(x, "audio", None, "O provedor recusou a chave.")
    assert ditas[-1] == "O provedor recusou a chave."
    assert not m.extras_de(x)["ia"]


def test_transcrever_e_descrever_e_o_primeiro_item_do_menu_da_mensagem(
        j, monkeypatch, tmp_path):
    x, _ = _ia_pronta(j, monkeypatch, tmp_path)
    j.lista_msgs.SetSelection(j.mapa.index("7"))
    rotulos = []

    class MenuGravador(jm.wx.Menu):
        def Append(self, id_, rotulo, *a):
            rotulos.append(rotulo)
            return super().Append(id_, rotulo)

        def Destroy(self):
            pass
    monkeypatch.setattr(jm.wx, "Menu", MenuGravador)
    monkeypatch.setattr(j.lista_msgs, "PopupMenu", lambda *a: None,
                        raising=False)
    j._menu_mensagem(types.SimpleNamespace(
        GetPosition=lambda: jm.wx.DefaultPosition))
    assert rotulos[0] == "Transcrever o áudio"
    assert "Favoritar" in rotulos and rotulos.index("Favoritar") > 0
    j._ia_processar(x)                       # agora a transcricao existe
    rotulos.clear()
    j._menu_mensagem(types.SimpleNamespace(
        GetPosition=lambda: jm.wx.DefaultPosition))
    assert rotulos[:2] == ["Ver a transcrição",
                           "Transcrever o áudio de novo"]
    # reproduzir continua no menu, mesmo com o Enter mandando transcrever
    j.cfg.set("enter_audio", "ia")
    assert rotulos[2] == "Reproduzir a mensagem de voz"
    assert rotulos[3] == "Salvar a mídia em um arquivo..."   # ja baixada
    j.midias = types.SimpleNamespace(caminho=lambda y: None,
                                     baixar=lambda y: None)
    rotulos.clear()
    j._menu_mensagem(types.SimpleNamespace(
        GetPosition=lambda: jm.wx.DefaultPosition))
    assert rotulos[2:4] == ["Reproduzir a mensagem de voz",
                            "Baixar a mídia sem abrir"]


def test_enter_na_midia_reproduz_baixa_ou_transcreve_conforme_a_opcao(
        j, monkeypatch, tmp_path):
    x, chamadas = _ia_pronta(j, monkeypatch, tmp_path)
    j.lista_msgs.SetFocus()
    j.lista_msgs.SetSelection(j.mapa.index("7"))
    feitos = []
    j._abrir_midia = lambda abrir=True, x=None: feitos.append(
        ("abrir" if abrir else "baixar", x.id))
    vistos = []
    j._ia_ver = lambda y: vistos.append(y.id)
    enter = Tecla(wx_falso.WXK_RETURN)
    j._char_hook(enter)                              # padrao: reproduzir
    j.cfg.set("enter_audio", "baixar")
    j._char_hook(Tecla(wx_falso.WXK_RETURN))
    assert feitos == [("abrir", "7"), ("baixar", "7")] and not chamadas
    j.cfg.set("enter_audio", "ia")
    j._char_hook(Tecla(wx_falso.WXK_RETURN))         # sem texto: transcreve
    assert len(chamadas) == 1 and vistos == []
    j._char_hook(Tecla(wx_falso.WXK_RETURN))         # com texto: so mostra
    assert len(chamadas) == 1 and vistos == ["7"]
    assert feitos == [("abrir", "7"), ("baixar", "7")]
    # documento que nao e PDF e foto seguem as suas proprias opcoes
    foto = m.Mensagem("t1", "20", "8", tipo=m.FOTO, data=AGORA + 200)
    j.b.publicar(ev.MensagensCarregadas("t1", "20", [foto]))
    j.lista_msgs.SetSelection(j.mapa.index("8"))
    j._char_hook(Tecla(wx_falso.WXK_RETURN))
    assert feitos[-1] == ("abrir", "8")


def test_espaco_na_midia_faz_a_acao_escolhida_e_por_padrao_nada(
        j, monkeypatch, tmp_path):
    _ia_pronta(j, monkeypatch, tmp_path)
    j.lista_msgs.SetFocus()
    j.lista_msgs.SetSelection(j.mapa.index("7"))
    feitos = []
    j._abrir_midia = lambda abrir=True, x=None: feitos.append(
        ("abrir" if abrir else "baixar", x.id))
    j._char_hook(Tecla(wx_falso.WXK_SPACE))          # padrao: nada
    assert feitos == []
    j.cfg.set("espaco_audio", "baixar")
    j._char_hook(Tecla(wx_falso.WXK_SPACE))
    j._char_hook(Tecla(wx_falso.WXK_RETURN))         # Enter segue o seu
    assert feitos == [("baixar", "7"), ("abrir", "7")]
    # legenda: foto com texto abre a janela de texto; sem texto, avisa
    mostradas = []
    monkeypatch.setattr(jm.dialogos, "mostrar_mensagem",
                        lambda *a: mostradas.append(a[2]))
    foto = m.Mensagem("t1", "20", "8", tipo=m.FOTO, data=AGORA + 200,
                      texto="Aniversario da Ana")
    j.b.publicar(ev.MensagensCarregadas("t1", "20", [foto]))
    j.lista_msgs.SetSelection(j.mapa.index("8"))
    j.cfg.set("espaco_imagem", "legenda")
    j._char_hook(Tecla(wx_falso.WXK_SPACE))
    assert mostradas == ["Aniversario da Ana"]


def test_legenda_de_arquivo_no_telegram_passa_de_1024_e_nao_envia(
        j, monkeypatch):
    faladas = []
    j.fala.falar = lambda t, **k: faladas.append(t)
    monkeypatch.setattr(j, "_servico_do_envio", lambda: "telegram")
    assert j._legenda_longa_demais("a" * 1025) is True
    assert "1024" in faladas[-1]
    assert j._legenda_longa_demais("a" * 1024) is False
    monkeypatch.setattr(j, "_servico_do_envio", lambda: "whatsapp")
    assert j._legenda_longa_demais("a" * 5000) is False


def test_dividir_texto_corta_em_linha_ou_frase_sem_perder_nada():
    dividir = jm.dividir_texto
    assert dividir("curto", 4096) == ["curto"]
    texto = "a" * 40 + "\n" + "b" * 40
    assert dividir(texto, 60) == ["a" * 40, "b" * 40]
    frases = "Uma frase aqui. Outra frase ali. Mais uma."
    partes = dividir(frases, 30)
    assert all(len(p) <= 30 for p in partes)
    assert " ".join(partes) == frases
    seco = "x" * 100
    assert "".join(dividir(seco, 40)) == seco
    longo = ("palavra " * 1500).strip()
    partes = dividir(longo, 4096)
    assert len(partes) == 3 and all(len(p) <= 4096 for p in partes)
    assert " ".join(partes) == longo


def test_telegram_dividir_tira_o_limite_da_caixa(j):
    j._servico_da_caixa = "telegram"
    j._limitar_a_caixa()
    assert j._limite_do_servico == 4096
    j.cfg.set("telegram_texto_longo", "dividir")
    j._limitar_a_caixa()
    assert j._limite_do_servico == 0


def test_ia_automatica_so_nas_conversas_ligadas_e_conforme_as_opcoes(
        j, monkeypatch, tmp_path):
    _, chamadas = _ia_pronta(j, monkeypatch, tmp_path)
    j.cfg.set("ia_consentimento", ["openai"])
    c = j.indice[("t1", "20")]
    nova = m.Mensagem("t1", "20", "8", tipo=m.VOZ, data=AGORA + 200,
                      autor="Ana")
    # desligada na conversa: nada
    j.b.publicar(ev.MensagemNova(nova, c))
    assert chamadas == []
    # ligada pelo menu da conversa
    rotulos = [r for r, _ in j._opcoes_da_conversa(c)]
    assert "Ligar a transcrição e descrição automáticas" in rotulos
    j._alternar_ia_auto(c)
    assert j.cfg.get("ia_automatica_conversas") == [["t1", "20"]]
    nova2 = m.Mensagem("t1", "20", "9", tipo=m.VOZ, data=AGORA + 300,
                       autor="Ana")
    j.b.publicar(ev.MensagemNova(nova2, c))
    assert len(chamadas) == 1
    assert m.extras_de(nova2)["ia"]["texto"] == "ola, tudo bem?"
    # minha mensagem e sincronia inicial nao contam
    minha = m.Mensagem("t1", "20", "10", tipo=m.VOZ, data=AGORA + 400,
                       minha=True)
    j.b.publicar(ev.MensagemNova(minha, c))
    j.b.publicar(ev.MensagemNova(m.Mensagem(
        "t1", "20", "11", tipo=m.VOZ, data=AGORA + 500), c, silenciosa=True))
    assert len(chamadas) == 1
    # a opcao de voz desligada: nao transcreve
    j.cfg.set("ia_auto_audio", False)
    j.b.publicar(ev.MensagemNova(m.Mensagem(
        "t1", "20", "12", tipo=m.VOZ, data=AGORA + 600), c))
    assert len(chamadas) == 1
    # falha em modo automatico: sem janela nem fala
    j.cfg.set("ia_auto_audio", True)
    avisos = []
    monkeypatch.setattr(jm.wx, "MessageBox",
                        lambda *a, **k: avisos.append(a) or jm.wx.YES)
    j.fala.falar = lambda t, interromper=False: avisos.append(t)
    j._ia_pronto(nova, "audio", None, "falhou", True)
    assert avisos == []
    # desligar
    j._alternar_ia_auto(c)
    assert j.cfg.get("ia_automatica_conversas") == []


def test_ia_automatica_sem_consentimento_nao_pergunta(
        j, monkeypatch, tmp_path):
    _, chamadas = _ia_pronta(j, monkeypatch, tmp_path)
    perguntas = []
    monkeypatch.setattr(jm.wx, "MessageBox",
                        lambda *a, **k: perguntas.append(a) or jm.wx.YES)
    j.cfg.set("ia_consentimento", [])
    c = j.indice[("t1", "20")]
    j._alternar_ia_auto(c)
    j.b.publicar(ev.MensagemNova(m.Mensagem(
        "t1", "20", "9", tipo=m.VOZ, data=AGORA + 300), c))
    assert chamadas == [] and perguntas == []


def test_pareamento_por_qr_ja_abre_em_tela_cheia(j):
    j.adicionar_conta("whatsapp")
    dlg = j.pareamentos["w-nova"]
    # QR escolhido antes de o QR chegar: a tela cheia espera por ele
    dlg._ir_para("qr")
    cheia = dlg.tela_cheia
    assert cheia is not None and cheia.cheia and dlg.pagina == "qr"
    j.b.publicar(ev.QrPareamento("w-nova", "2@" + "x" * 150))
    assert cheia.codigo.startswith("2@") and cheia.imagem.bitmap.img.w >= 900
    # Esc volta a janela; Voltar leva aos dois botoes
    cheia._fechar(None)
    assert dlg.tela_cheia is None
    dlg._ir_para("inicio")
    assert dlg.painel_inicio.visivel and not dlg.painel_qr.visivel
    # QR ja pronto: escolher QR abre direto com ele
    dlg._ir_para("qr")
    assert dlg.tela_cheia.codigo.startswith("2@")


def test_codigo_recusado_ou_qr_recusado_recomeca_a_conexao(j, monkeypatch):
    class Sincrono:
        def __init__(self, target=None, args=(), **k):
            self.target = target

        def start(self):
            if "_tocar" not in getattr(self.target, "__name__", ""):
                self.target()
    monkeypatch.setattr(jm.threading, "Thread", Sincrono)
    j.adicionar_conta("whatsapp")
    dlg = j.pareamentos["w-nova"]
    dlg._ir_para("codigo")
    dlg.telefone.SetValue("+55 51 99999 8888")
    dlg._gerar()
    j.b.publicar(ev.CodigoPareamento("w-nova", "ABCD-EFGH"))
    assert dlg.codigo.GetValue() == "ABCD-EFGH" and dlg.codigo_gerado
    # o celular nao aceitou: some o codigo antigo e a conexao recomeca
    ditas = []
    dlg.falar = j.fala.falar = lambda t, interromper=False: ditas.append(t)
    j.b.publicar(ev.PareamentoFalhou("w-nova", "codigo"))
    assert j.contas.reiniciadas == ["w-nova"]
    assert dlg.codigo.GetValue() == "" and not dlg.codigo_gerado
    assert dlg.janela_codigo is None
    assert any("não aceitou o código" in t for t in ditas)
    # o QR que valia antes nao vale mais
    j.b.publicar(ev.QrPareamento("w-nova", "2@velho"))
    j.b.publicar(ev.PareamentoFalhou("w-nova", "qr"))
    assert dlg.qr_atual == "" and len(j.contas.reiniciadas) == 2
    assert any("recusou o QR Code" in t for t in ditas)
    # insistir sem fim nao: depois de 3 falhas so avisa
    j.b.publicar(ev.PareamentoFalhou("w-nova", "qr"))
    j.b.publicar(ev.PareamentoFalhou("w-nova", "qr"))
    assert len(j.contas.reiniciadas) == 3
    assert "tente mais tarde" in ditas[-1]


def test_qr_depois_de_pedir_codigo_recomeca_a_conexao(j, monkeypatch):
    class Sincrono:
        def __init__(self, target=None, args=(), **k):
            self.target = target

        def start(self):
            if "_tocar" not in getattr(self.target, "__name__", ""):
                self.target()
    monkeypatch.setattr(jm.threading, "Thread", Sincrono)
    j.adicionar_conta("whatsapp")
    dlg = j.pareamentos["w-nova"]
    dlg._ir_para("qr")                      # sem codigo antes: nao reinicia
    assert not hasattr(j.contas, "reiniciadas")
    dlg._ir_para("codigo")
    dlg.telefone.SetValue("+55 51 99999 8888")
    dlg._gerar()
    dlg._ir_para("qr")
    assert j.contas.reiniciadas == ["w-nova"] and dlg.tela_cheia is not None


def test_status_da_pessoa_no_titulo_da_janela(j):
    j.indice[("t1", "10")].nao_lidas = 0     # titulo sem o total de nao lidas
    j._ordenar()
    j.cfg.set("status_no_titulo", True)
    j._abrir_conversa(j.indice[("t1", "20")])
    assert ("observar", "20") in j.contas.p.pedidos
    nome = j.indice[("t1", "20")].nome
    assert j.GetTitle() == "Aurora Social: " + nome
    j.b.publicar(ev.Presenca("t1", "20", "online"))
    assert j.GetTitle() == "Aurora Social: %s (online)" % nome
    j.b.publicar(ev.Presenca("t1", "20", "digitando"))
    assert j.GetTitle() == "Aurora Social: %s (digitando)" % nome
    j.b.publicar(ev.Presenca("t1", "20", "parou"))
    assert j.GetTitle().endswith("(online)")
    j.b.publicar(ev.Presenca("t1", "20", "offline",
                             quando=time.time() - 60))
    assert "visto por último hoje às" in j.GetTitle()
    # a de outra conversa nao entra
    j.b.publicar(ev.Presenca("t1", "99", "online"))
    assert "visto por último" in j.GetTitle()
    # grupo: quem digita
    j.b.publicar(ev.Presenca("t1", "20", "digitando", quem="Ana"))
    assert j.GetTitle().endswith("(Ana está digitando)")
    # o "digitando" que nunca ganhou "parou" some sozinho
    j.digitando = (j.digitando[0], time.time() - 1)
    assert "digitando" not in j._status_da_conversa()
    # opcao desligada: nada no titulo
    j.cfg.set("status_no_titulo", False)
    assert j._status_da_conversa() == ""
    # fechar a conversa avisa o provedor e limpa o status
    j.cfg.set("status_no_titulo", True)
    j._fechar_conversa()
    assert ("parar_presenca", "20") in j.contas.p.pedidos
    assert j.presenca is None and j.GetTitle() == "Aurora Social"


def test_online_do_grupo_no_titulo_da_janela(j):
    j.indice[("t1", "10")].nao_lidas = 0
    j.cfg.set("status_no_titulo", True)
    conv = j.indice[("t1", "20")]
    conv.tipo = "grupo"
    j._abrir_conversa(conv)
    j.b.publicar(ev.OnlineDoGrupo("t1", "20", 5))
    assert j.GetTitle() == "Aurora Social: %s (5 online)" % conv.nome
    j.b.publicar(ev.Presenca("t1", "20", "digitando", quem="Ana"))
    assert j.GetTitle().endswith("(Ana está digitando, 5 online)")
    j.b.publicar(ev.OnlineDoGrupo("t1", "99", 9))      # outra conversa
    assert "9 online" not in j.GetTitle()
    j.cfg.set("status_no_titulo", False)
    j.b.publicar(ev.OnlineDoGrupo("t1", "20", 7))
    assert "7 online" not in j.GetTitle()
    j.cfg.set("status_no_titulo", True)
    j._fechar_conversa()
    assert j.online_do_grupo is None and j.GetTitle() == "Aurora Social"


def test_reagir_a_mensagem_e_inserir_emoji(j, monkeypatch):
    from aurora_social.interface import emojis as ui
    j._abrir_conversa(j.indice[("t1", "20")])
    j.b.publicar(ev.MensagensCarregadas("t1", "20", [
        msg("1", "oi", conversa="20")]))
    j.lista_msgs.SetSelection(j.mapa.index("1"))
    ditas = []
    j.fala.falar = lambda t, interromper=False: ditas.append(t)
    reagidas = []
    j.contas.p.PODE_REAGIR = True
    j.contas.p.reagir = lambda x, emoji: reagidas.append((x.id, emoji))
    j.estados["t1"] = ev.CONECTADA
    # uma das rapidas
    monkeypatch.setattr(ui, "escolher_reacao", lambda pai, atual="", fala=None: "👍")
    j._reagir()
    assert reagidas == [("1", "👍")]
    assert "polegar para cima" in ditas[-1]
    # outro emoji: abre a busca completa
    monkeypatch.setattr(ui, "escolher_reacao", lambda pai, atual="", fala=None: ui.OUTRO)
    monkeypatch.setattr(ui, "escolher_emoji", lambda pai, titulo="", fala=None, varios=False: "🎂")
    j._reagir()
    assert reagidas[-1] == ("1", "🎂")
    # desistir nao envia
    monkeypatch.setattr(ui, "escolher_reacao", lambda pai, atual="", fala=None: "")
    j._reagir()
    assert len(reagidas) == 2
    # tirar a minha reacao
    x = j._mensagem_selecionada()
    m.atualizar_extras(x, reacoes=[{"id": "eu", "quem": "Você",
                                    "emoji": "🎂", "minha": True}])
    monkeypatch.setattr(ui, "escolher_reacao",
                        lambda pai, atual="", fala=None: ui.TIRAR)
    j._reagir()
    assert reagidas[-1] == ("1", "") and "removida" in ditas[-1]
    # servico que nao reage
    j.contas.p.PODE_REAGIR = False
    j._reagir()
    assert "não aceita reações" in ditas[-1] and len(reagidas) == 3
    # inserir emoji na caixa
    monkeypatch.setattr(ui, "escolher_emoji", lambda pai, titulo="", fala=None, varios=False: "😂")
    j.caixa.SetValue("oi ")
    j._inserir_emoji()
    assert j.caixa.GetValue().endswith("😂")


def test_detalhes_de_mensagem_de_grupo_tem_botoes_de_quem_recebeu(
        j, monkeypatch):
    from aurora_social.interface import detalhes as dt
    j._abrir_conversa(j.indice[("t1", "20")])
    j.indice[("t1", "20")].tipo = "grupo"
    j.contas.servico = lambda cid: "whatsapp"
    x = msg("5", "oi", conversa="20", minha=True)
    j.b.publicar(ev.MensagensCarregadas("t1", "20", [x]))
    j.banco.salvar_recibos("t1", "20", ["5"], "5551988887777@s.whatsapp.net",
                           "entregue", 1760000100)
    j.banco.salvar_recibos("t1", "20", ["5"], "5551988887777@s.whatsapp.net",
                           "lida", 1760000200)
    j.banco.salvar_recibos("t1", "20", ["5"], "5551977776666@s.whatsapp.net",
                           "entregue", 1760000300)
    chamadas = []
    monkeypatch.setattr(jm.dialogos, "mostrar_texto",
                        lambda *a, **k: chamadas.append((a, k)) or None)
    j.lista_msgs.SetSelection(j.mapa.index("5"))
    j._detalhes()
    (args, k) = chamadas[0]
    assert "Recebida por 2 pessoas" in args[2] and "Aberta por 1 pessoa" in \
        args[2]
    rotulos = [r for r, _ in k["botoes_extra"]]
    assert rotulos == ["Recebida por 2 pessoas", "Aberta por 1 pessoa"]
    # a lista de um botao: membro, telefone, data e hora; o menu e o dos membros
    ctl = dt.ControleRecibos(j, j.indice[("t1", "20")],
                             j.banco.recibos("t1", "20", "5"),
                             {"5551988887777@s.whatsapp.net": "Ana"})
    r = ctl.rotulo("5551988887777@s.whatsapp.net", 1760000100)
    assert r.startswith("Ana, +5551988887777, ") and "/2025 " in r
    assert ctl.rotulo("5551977776666@s.whatsapp.net", 0).startswith(
        "+5551977776666, ")
    menu = ctl._membros._menu_membro(
        ctl.pessoa("5551988887777@s.whatsapp.net"))
    assert menu[0][0] == "Iniciar conversa"
    # mensagem de outra pessoa ou conversa privada: sem os botoes
    j.indice[("t1", "20")].tipo = "privada"
    chamadas.clear()
    j._detalhes()
    assert not chamadas[0][1]["botoes_extra"]


def test_aviso_de_chamada_do_whatsapp_tem_ok_e_conversar(j, monkeypatch):
    sons = []
    monkeypatch.setattr(jm, "bipe", lambda t, *a, **k: sons.append(t))
    ditas = []
    j.fala.falar = lambda t, interromper=False: ditas.append(t)
    j.b.publicar(ev.ChamadaWhatsApp("t1", "20", "Ana", False, "tocando", "C1"))
    dlg = j.avisos_de_chamada[("t1", "C1")]
    assert sons[-1] == "toque"
    assert ditas[-1].startswith("Ana está te chamando por voz.")
    assert "atenda em outro dispositivo ou abra uma conversa" in ditas[-1]
    assert dlg.ok.GetLabel() == "OK" and "Conversar" in dlg.conversar.GetLabel()
    # a chamada acaba com a janela aberta: o texto muda
    j.b.publicar(ev.ChamadaWhatsApp("t1", "20", "Ana", False, "perdida",
                                    "C1"))
    assert "sem ser atendida" in dlg.aviso.GetLabel()
    assert "sem ser atendida" in ditas[-1]
    # Conversar abre a conversa e fecha a janela
    j.b.publicar(ev.ChamadaWhatsApp("t1", "20", "Ana", True, "tocando", "C2"))
    d2 = j.avisos_de_chamada[("t1", "C2")]
    monkeypatch.setattr(jm.wx, "CallAfter", lambda f, *a: f(*a),
                        raising=False)
    d2._conversar()
    assert j.atual == ("t1", "20")
    # opcao desligada: nao abre janela
    j.cfg.set("avisar_chamadas_whatsapp", False)
    j.b.publicar(ev.ChamadaWhatsApp("t1", "20", "Ana", False, "tocando", "C3"))
    assert ("t1", "C3") not in j.avisos_de_chamada


def test_falar_mensagens_novas_por_lugar_e_sem_depender_do_som(j, monkeypatch):
    ditas = []
    j.fala.falar = lambda t, interromper=False: ditas.append(t)
    sons = []
    monkeypatch.setattr(jm, "bipe", lambda t, *a, **k: sons.append(t))
    c = j.indice[("t1", "20")]
    j._abrir_conversa(c)
    ativa = [True]
    j.IsActive = lambda: ativa[0]

    def chega(id_, conversa, data):
        k = j.indice[("t1", conversa)]
        j.b.publicar(ev.MensagemNova(msg(id_, "oi", conversa=conversa,
                                         data=data), k))

    def falou(id_, conversa, data):
        ditas.clear()
        chega(id_, conversa, data)
        return any("oi" in t for t in ditas)
    for k in ("falar_novas", "falar_novas_outras_conversas",
              "falar_novas_fora_do_aurora_social"):
        j.cfg.set(k, False)
    assert not falou("a1", "20", AGORA + 400)        # aberta, tudo desligado
    j.cfg.set("falar_novas", True)
    assert falou("a2", "20", AGORA + 401)             # conversa aberta
    assert not falou("a3", "10", AGORA + 402)         # outra: ainda nao
    j.cfg.set("falar_novas_outras_conversas", True)
    assert falou("a4", "10", AGORA + 403) and "Nova mensagem em" in ditas[0]
    # sem foco: so vale a opcao de fora do Aurora Social
    ativa[0] = False
    assert not falou("a5", "20", AGORA + 404)
    assert not falou("a6", "10", AGORA + 405)
    j.cfg.set("falar_novas_fora_do_aurora_social", True)
    j.cfg.set("falar_novas", False)
    j.cfg.set("falar_novas_outras_conversas", False)
    assert falou("a7", "20", AGORA + 406) and falou("a8", "10", AGORA + 407)


def test_porcentagem_falada_no_download_segue_a_opcao(j):
    ditas = []
    j.fala.falar = lambda t, interromper=False: ditas.append(t)
    chave = ("t1", "20", "7")

    def baixar(passo, percentuais):
        j.cfg.set("midias_passo_progresso", passo)
        j.abrindo, j.progresso_falado = chave, 0
        ditas.clear()
        for p in percentuais:
            j.b.publicar(ev.ProgressoMidia("t1", "20", "7", p))
        return ditas[:]
    todos = list(range(0, 101))
    assert baixar(25, todos) == ["25 por cento", "50 por cento",
                                 "75 por cento"]
    assert baixar(10, todos) == ["%d por cento" % n for n in range(10, 100, 10)]
    assert len(baixar(1, todos)) == 99
    assert baixar(0, todos) == []                      # desligado
    assert baixar(20, [3, 41, 97]) == ["40 por cento", "80 por cento"]


def test_transcricao_e_falada_inteira_manual_e_automatica(
        j, monkeypatch, tmp_path):
    x, chamadas = _ia_pronta(j, monkeypatch, tmp_path)
    longo = "palavra " * 600                       # bem acima de 1500 letras
    from aurora_social.nucleo.ia import servico as servico_ia
    monkeypatch.setattr(servico_ia, "executar", lambda *a, **k: servico_ia
                        .Resultado(longo.strip(), "OpenAI", "gpt"))
    ditas = []
    j.fala.falar = lambda t, interromper=False: ditas.append(t)
    j.cfg.set("ia_consentimento", ["openai"])
    j._ia_processar(x)
    assert ditas[-1] == "Transcrição: " + longo.strip()
    # automatica: tambem inteira, mesmo com "falar mensagens novas" desligado
    j.cfg.set("falar_novas", False)
    j.cfg.set("falar_novas_outras_conversas", False)
    y = m.Mensagem("t1", "20", "8", tipo=m.VOZ, data=AGORA + 300, autor="Ana")
    j.b.publicar(ev.MensagensCarregadas("t1", "20", [y]))
    ditas.clear()
    j._ia_pronto(y, "audio", servico_ia.Resultado(longo.strip(), "OpenAI",
                                                  "gpt"), None, True)
    assert ditas == ["Transcrição: " + longo.strip()]


def test_aplicar_pacote_de_sons_troca_os_sons_dos_eventos(j):
    from aurora_social.acessibilidade import fala
    from aurora_social.nucleo import pacotes_de_som as pk
    assert j.cfg.get("pacote_de_sons") == "diversos"   # padrao de fabrica
    j._aplicar_opcao("sons_pacotes", {"ativo": "padrao", "desativados": {},
                                      "erros": []})
    assert fala.acao_do_som("nova") == ("padrao", "")
    j._aplicar_opcao("sons_pacotes", {"ativo": "aurora_social",
                                      "desativados": {"aurora_social": ["erro"]},
                                      "erros": []})
    assert j.cfg.get("pacote_de_sons") == "aurora_social"
    assert fala.acao_do_som("nova")[0] == "arquivo"
    assert fala.acao_do_som("erro") == ("nenhum", "")
    ditas = []
    j.fala.falar = lambda t, interromper=False: ditas.append(t)
    j._aplicar_opcao("sons_pacotes", {"ativo": "padrao", "desativados": {},
                                      "erros": ["Não consegui importar x."]})
    assert fala.acao_do_som("nova") == ("padrao", "")
    assert ditas == ["Não consegui importar x."]
    assert "Sons" in __import__("aurora_social.nucleo.configuracoes",
                                fromlist=["x"]).categorias()
    fala.definir_sons({})


def test_status_aparece_so_no_filtro_e_responde_em_particular(j):
    sid = "status:ana@s.whatsapp.net"
    c = m.Conversa("t1", sid, "Status de Ana", "whatsapp", "status",
                   data=AGORA + 50, nao_lidas=2)
    j.indice[c.chave] = c
    j._ordenar()
    j._preencher_conversas()
    assert "Status de Ana, WhatsApp, 2 não vistos" not in "".join(
        j.lista_conv.itens)                      # fora de "Todas"
    j.filtro_tipo = "status"
    j._ordenar()
    j._preencher_conversas()
    assert j.lista_conv.itens == ["Status de Ana, WhatsApp, 2 não vistos"]
    # menu: so abrir e apagar daqui
    assert [r for r, _ in j._opcoes_da_conversa(c)] == [
        "Abrir", "Apagar status..."]
    j._abrir_conversa(c)
    x = m.Mensagem("t1", sid, "S1", autor="Ana", texto="viajando",
                   data=AGORA + 50, remetente="ana@s.whatsapp.net")
    j.b.publicar(ev.MensagensCarregadas("t1", sid, [x]))
    j.estados["t1"] = ev.CONECTADA
    ditas = []
    j.fala.falar = lambda t, interromper=False: ditas.append(t)
    # escrever responde ao status selecionado
    j.lista_msgs.SetSelection(j.mapa.index("S1"))
    j.caixa.SetValue("que lindo")
    j._enviar_texto()
    assert ("status", "S1", "que lindo") in j.contas.p.pedidos
    assert j.caixa.GetValue() == "" and "Resposta enviada a Ana" in ditas[-1]
    # arquivo e gravacao nao valem no status
    j._anexar_arquivo()
    assert "só dá para responder com texto" in ditas[-1]


def test_previa_de_link_recebido_so_com_a_opcao_ligada(j, monkeypatch):
    from aurora_social.nucleo import previa_links as pl

    class Sincrono:
        def __init__(self, target=None, args=(), **k):
            self.target = target

        def start(self):
            if "_tocar" not in getattr(self.target, "__name__", ""):
                self.target()
    monkeypatch.setattr(jm.threading, "Thread", Sincrono)
    monkeypatch.setattr(jm.wx, "CallAfter", lambda f, *a: f(*a),
                        raising=False)
    buscados = []
    monkeypatch.setattr(pl, "buscar", lambda url: buscados.append(url) or {
        "url": url, "titulo": "Exemplo", "descricao": "D", "site": "ex.com"})
    c = j.indice[("t1", "20")]
    try:
        j.cfg.set("previa_receber", False)
        j._carregar_previa_de_links()
        j.b.publicar(ev.MensagemNova(msg("p1", "olha https://ex.com/a",
                                         conversa="20", data=AGORA + 700), c))
        assert buscados == []
        j.cfg.set("previa_receber", True)
        j._carregar_previa_de_links()
        j.b.publicar(ev.MensagemNova(msg("p2", "olha https://ex.com/a",
                                         conversa="20", data=AGORA + 701), c))
        assert buscados == ["https://ex.com/a"]
        guardada = j.banco.mensagens("t1", "20", 50)
        x = [y for y in guardada if y.id == "p2"][0]
        assert m.extras_de(x)["previa"]["titulo"] == "Exemplo"
        # mensagem minha, sem link ou que ja tem previa: nao busca
        buscados.clear()
        j.b.publicar(ev.MensagemNova(msg("p3", "sem link", conversa="20",
                                         data=AGORA + 702), c))
        j.b.publicar(ev.MensagemNova(msg("p4", "https://ex.com/b",
                                         conversa="20", minha=True,
                                         data=AGORA + 703), c))
        assert buscados == []
    finally:
        pl.definir(False, False)


def test_postar_status_escolhe_conta_e_chama_o_provedor(j, monkeypatch):
    from aurora_social.interface import publicar_status as ui
    publicados = []
    j.contas.p.PODE_PUBLICAR_STATUS = True
    j.contas.p.publicar_status = lambda texto, anexo, publico: \
        publicados.append((texto, anexo, publico))
    j.estados["t1"] = ev.CONECTADA
    ditas = []
    j.fala.falar = lambda t, interromper=False: ditas.append(t)

    class Dialogo:
        resultado = {"conta_id": "t1", "texto": "bom dia", "anexo": None,
                     "publico": "todos"}

        def __init__(self, pai, contas, escolher, atalho_emoji, fala,
                     gravar_voz, escolher_mencoes):
            Dialogo.contas = contas
            Dialogo.atalho = atalho_emoji

        def ShowModal(self):
            return jm.wx.ID_OK

        def Destroy(self):
            pass
    monkeypatch.setattr(jm, "DialogoPublicarStatus", Dialogo)
    j._postar_status()
    assert publicados == [("bom dia", None, "todos")]
    assert Dialogo.atalho == j.atalhos.efetivo("inserir_emoji")
    assert Dialogo.contas[0][0] == "t1" and "Publicando" in ditas[-1]
    # sem conta conectada que publique: avisa
    j.estados["t1"] = ev.DESCONECTADA
    j._postar_status()
    assert "Nenhuma conta conectada publica status" in ditas[-1]
    assert len(publicados) == 1


def test_avanco_do_envio_no_titulo_na_barra_e_na_fala(j):
    ditas = []
    j.fala.falar = lambda t, interromper=False: ditas.append(t)
    j.cfg.set("midias_passo_progresso", 25)
    j._abrir_conversa(j.indice[("t1", "20")])
    nome = j.indice[("t1", "20")].nome
    for p in (0, 10, 30, 55, 80):
        j.b.publicar(ev.ProgressoEnvio("t1", "20", p))
    assert j.GetTitle().endswith("enviando mídia 80%")
    assert ditas == ["25 por cento", "50 por cento", "75 por cento"]
    # chegou: o titulo volta ao normal e o proximo envio fala de novo
    j.b.publicar(ev.ProgressoEnvio("t1", "20", 100))
    assert "enviando" not in j.GetTitle() and not j.progresso_envios
    ditas.clear()
    j.b.publicar(ev.ProgressoEnvio("t1", "20", 30))
    assert ditas == ["25 por cento"]
    # a falha limpa o avanco; a fala desligada nao fala, mas o titulo mostra
    j.b.publicar(ev.EnvioFalhou("t1", "20", "", "sem conexão", tipo="foto"))
    assert not j.progresso_envios
    j.cfg.set("midias_passo_progresso", 0)
    ditas.clear()
    j.b.publicar(ev.ProgressoEnvio("t1", "20", 60))
    assert ditas == [] and "enviando mídia 60%" in j.GetTitle()
    # duas conversas ao mesmo tempo
    j.b.publicar(ev.ProgressoEnvio("t1", "10", 20))
    assert j.GetTitle().endswith("enviando 2 mídias")


def test_reacao_a_mensagem_minha_toca_o_som_proprio(j, monkeypatch):
    sons = []
    monkeypatch.setattr(jm, "bipe", lambda t, *a, **k: sons.append(t))
    j.fala.falar = lambda t, interromper=False: None
    j._abrir_conversa(j.indice[("t1", "20")])
    minha = msg("31", "oi", conversa="20", minha=True)
    outra = msg("32", "oi", conversa="20")
    m.atualizar_extras(minha, reacoes=[{"id": "x", "quem": "Ana",
                                        "emoji": "👍"}])
    j.b.publicar(ev.MensagemAtualizada("t1", "20", minha, "reacao", "Ana",
                                       "👍"))
    assert sons == ["reacao_recebida"]
    # tirar a reacao (emoji vazio), a minha propria e reacao a mensagem de
    # outra pessoa: sem som
    j.b.publicar(ev.MensagemAtualizada("t1", "20", minha, "reacao", "Ana", ""))
    j.b.publicar(ev.MensagemAtualizada("t1", "20", minha, "reacao", "Você",
                                       "❤"))
    j.b.publicar(ev.MensagemAtualizada("t1", "20", outra, "reacao", "Ana",
                                       "👍"))
    assert sons == ["reacao_recebida"]
    # conversa silenciada e fechada: nada (aberta, a pessoa esta lendo)
    j._fechar_conversa()
    j.indice[("t1", "20")].silenciada_ate = 2 ** 31 - 1
    j.b.publicar(ev.MensagemAtualizada("t1", "20", minha, "reacao", "Bia",
                                       "😂"))
    assert sons == ["reacao_recebida"]


def test_mencao_ou_resposta_num_grupo_toca_o_som_proprio(j, monkeypatch):
    sons = []
    monkeypatch.setattr(jm, "bipe", lambda t, *a, **k: sons.append(t))
    j.fala.falar = lambda t, interromper=False: None
    grupo = m.Conversa("t1", "30", "Grupo X", "telegram", "grupo",
                       data=AGORA + 10)
    j.indice[grupo.chave] = grupo

    def chega(id_, citou=False, resposta_a="", minha=False, conv=grupo):
        x = msg(id_, "oi", conversa=conv.id, minha=minha,
                data=AGORA + 800 + int(id_))
        x.resposta_a = resposta_a
        if citou:
            m.atualizar_extras(x, citou_voce=True)
        j.b.publicar(ev.MensagemNova(x, conv))
        return x
    chega("41")                                   # grupo comum
    assert sons == ["nova_grupo"]
    sons.clear()
    chega("42", citou=True)                       # me mencionaram
    assert sons == ["mencao_ou_resposta"]         # no lugar do comum
    sons.clear()
    # responderam a uma mensagem minha (guardada)
    minha = msg("43", "minha", conversa="30", minha=True, data=AGORA + 700)
    j.b.publicar(ev.MensagensCarregadas("t1", "30", [minha]))
    sons.clear()
    chega("44", resposta_a="43")
    assert sons == ["mencao_ou_resposta"]
    sons.clear()
    chega("45", resposta_a="42")                  # resposta a mensagem alheia
    assert sons == ["nova_grupo"]
    # conversa com uma pessoa: nunca
    sons.clear()
    chega("48", citou=True, conv=j.indice[("t1", "20")])
    assert sons == ["nova_pessoal"]
    # grupo silenciado e fechado: mudo
    sons.clear()
    grupo.silenciada_ate = 2 ** 31 - 1
    chega("49", citou=True)
    assert sons == []


def test_enter_chega_a_caixa_e_ela_envia_pelo_evento_de_enter(j):
    j._abrir_conversa(j.indice[("t1", "20")])
    j.b.publicar(ev.MensagensCarregadas("t1", "20", [msg("5", "oi",
                                                          conversa="20")]))
    # a janela deixa o Enter passar (o leitor de tela o ve na caixa)
    j.caixa.SetValue("primeira")
    j.caixa.SetFocus()
    enter = Tecla(wx_falso.WXK_RETURN)
    j._char_hook(enter)
    assert enter.pulou
    assert ("enviar", "20", "primeira", "") in j.contas.p.pedidos
    # a caixa e criada com TE_PROCESS_ENTER
    assert j.caixa.estilo & wx_falso.TE_PROCESS_ENTER
    # Shift+Enter quebra a linha, sem enviar
    j.caixa.SetValue("a")
    j.caixa.SetFocus()
    t = Tecla(wx_falso.WXK_RETURN, shift=True)
    j._tecla_caixa(t)
    assert not t.pulou
    assert j.caixa.GetValue() == "a\n"
    assert ("enviar", "20", "a", "") not in j.contas.p.pedidos
    # outra tecla segue para o controle
    t = Tecla(ord("x"))
    j._tecla_caixa(t)
    assert t.pulou


# ------------------------------------------------ mensagens temporarias
def test_mensagens_temporarias_vencidas_somem_daqui(j):
    vencida = msg("1", "some", data=AGORA - 100)
    vencida.expira = time.time() - 5
    valida = msg("2", "fica", data=AGORA - 90)
    valida.expira = time.time() + 3600
    comum = msg("3", "normal", data=AGORA - 80)
    j.banco.salvar_mensagens([vencida, valida, comum])
    j.cache[("t1", "10")] = [vencida, valida, comum]
    j._apagar_expiradas(repetir=False)
    assert [x.id for x in j.banco.mensagens("t1", "10")] == ["2", "3"]
    assert [x.id for x in j.cache[("t1", "10")]] == ["2", "3"]
    assert j.banco.foi_limpa("t1", "10", "1")      # nao volta na sincronia
    # com a opcao desligada, a vencida fica
    outra = msg("4", "vencida", data=AGORA - 70)
    outra.expira = time.time() - 5
    j.banco.salvar_mensagens([outra])
    j.cfg.set("temporarias_apagar_aqui", False)
    j._apagar_expiradas(repetir=False)
    assert "4" in [x.id for x in j.banco.mensagens("t1", "10")]


def test_titulo_mostra_o_prazo_das_mensagens_temporarias(j):
    j.lista_conv.SetSelection(0)
    j._char_hook(Tecla(wx_falso.WXK_RETURN))
    assert "temporárias" not in j.GetTitle()
    j.indice[("t1", "10")].temporaria_s = 604800
    j._atualizar_titulo()
    assert "mensagens temporárias: 1 semana" in j.GetTitle()
    j.indice[("t1", "10")].temporaria_s = 0
    j._atualizar_titulo()
    assert "temporárias" not in j.GetTitle()


# ------------------------------------------------ autores e pulo no audio
def test_autores_achados_entram_na_lista_e_na_fala(j):
    anon = m.Mensagem("t1", "10", "9", autor="", minha=False,
                      data=AGORA + 9, texto="oi",
                      remetente="101198187253781@lid")
    outro = m.Mensagem("t1", "10", "8", autor="", minha=False,
                       data=AGORA + 8, texto="e eu", remetente="55@lid")
    j.cache[("t1", "10")] = [outro, anon]
    j._quem_cache[("t1", "10", "55@lid")] = "velho"
    j.b.publicar(ev.AutoresAtualizados(
        "t1", "10", {"101198187253781@lid": "Bia"}))
    assert anon.autor == "Bia" and outro.autor == ""
    assert j._quem_cache == {}        # a fala e a lista refazem o nome


def test_pular_no_audio_que_toca_ao_fundo(j):
    ditas = []
    j.fala.falar = lambda t, interromper=False: ditas.append(t)

    class Motor:
        terminou = False
        posicao = 12.0
        duracao = 39.0

        def __init__(self):
            self.pulos = []

        def avancar(self, delta):
            self.pulos.append(delta)
            self.posicao += delta

    j._pular_audio(5)
    assert ditas == ["Nenhum áudio tocando."]
    motor = Motor()
    j.audio = (("t1", "10", "1"), motor)
    j._pular_audio(-5)
    j._pular_audio(30)
    assert motor.pulos == [-5, 30]
    assert ditas[-1] == "0:37 de 0:39"
    motor.terminou = True
    j._pular_audio(5)
    assert ditas[-1] == "Nenhum áudio tocando."
    j.audio = None


# ------------------------------------------------ barras de progresso
class _BarraFalsa:
    criadas = []

    def __init__(self, pai, titulo, texto="", ao_cancelar=None, falar=None):
        self.titulo, self.ao_cancelar = titulo, ao_cancelar
        self.texto, self.falar = texto, falar
        self.passos, self.fechada = [], False
        _BarraFalsa.criadas.append(self)

    def mostrar(self):
        self.mostrada = True

    def atualizar(self, percentual=None, texto=None):
        self.passos.append((percentual, texto))

    def fechar(self):
        self.fechada = True


def test_atualizar_mostra_a_barra_e_fecha_no_fim(j, monkeypatch):
    _BarraFalsa.criadas.clear()
    monkeypatch.setattr(jm, "JanelaDeProgresso", _BarraFalsa)
    monkeypatch.setattr(jm.instalacao, "pasta_do_programa",
                        lambda: r"C:\x\Aurora Social")
    monkeypatch.setattr(jm.atualizador, "pasta_de_espera",
                        lambda p: r"C:\x\Aurora Social.atualizacao")

    def baixar(lanc, pasta, progresso, abrir=None, cancelado=None):
        progresso(50, 100)
        progresso(100, 100)
        return "arquivo.zip"

    def extrair(arquivo, pasta, progresso=None, programa=None):
        progresso(1, 2)
        progresso(2, 2)
        return "nova"
    aplicado = []
    monkeypatch.setattr(jm.atualizador, "baixar", baixar)
    monkeypatch.setattr(jm.atualizador, "extrair", extrair)
    monkeypatch.setattr(jm.atualizador, "aplicar",
                        lambda programa, nova: aplicado.append((programa,
                                                                nova)))
    j.Close = lambda *a, **k: True
    lanc = jm.atualizacao.Lancamento("2026.11.1.0", "", "p", False,
                                     "Aurora.Social.zip", "u", "h", 100)
    j._atualizar(lanc)
    for _ in range(200):                  # o trabalho roda numa thread
        if aplicado:
            break
        time.sleep(0.02)
    barra = _BarraFalsa.criadas[0]
    assert barra.titulo.startswith("Atualizando") and barra.mostrada
    pcts = [p for p, _ in barra.passos if p is not None]
    assert pcts == sorted(pcts) and pcts[-1] == 100 and 45 in pcts
    assert barra.fechada and aplicado == [(r"C:\x\Aurora Social", "nova")]


def test_atualizar_cancelado_fecha_a_barra_sem_trocar_nada(j, monkeypatch):
    _BarraFalsa.criadas.clear()
    monkeypatch.setattr(jm, "JanelaDeProgresso", _BarraFalsa)
    monkeypatch.setattr(jm.instalacao, "pasta_do_programa",
                        lambda: r"C:\x\Aurora Social")
    monkeypatch.setattr(jm.atualizador, "pasta_de_espera",
                        lambda p: r"C:\x\Aurora Social.atualizacao")

    def baixar(lanc, pasta, progresso, abrir=None, cancelado=None):
        _BarraFalsa.criadas[0].ao_cancelar()        # a pessoa cancelou
        assert cancelado()
        raise jm.atualizador.ErroAtualizacao("Atualização cancelada.")
    aplicado, ditas = [], []
    monkeypatch.setattr(jm.atualizador, "baixar", baixar)
    monkeypatch.setattr(jm.atualizador, "aplicar",
                        lambda *a: aplicado.append(a))
    j.fala.falar = lambda t, interromper=False: ditas.append(t)
    lanc = jm.atualizacao.Lancamento("2026.11.1.0", "", "p", False,
                                     "Aurora.Social.zip", "u", "h", 100)
    j._atualizar(lanc)
    for _ in range(200):
        if j._atualizando is False:
            break
        time.sleep(0.02)
    assert _BarraFalsa.criadas[0].fechada and aplicado == []
    assert ditas[-1] == "Atualização cancelada."
    assert j._atualizando is False


def test_download_pedido_so_abre_a_barra_se_demora_e_fecha_no_fim(
        j, monkeypatch):
    _BarraFalsa.criadas.clear()
    monkeypatch.setattr(jm, "JanelaDeProgresso", _BarraFalsa)
    agora = [100.0]
    monkeypatch.setattr(jm.time, "monotonic", lambda: agora[0])
    ditas = []
    j.fala.falar = lambda t, interromper=False: ditas.append(t)
    j.abrindo = ("t1", "10", "7")
    j.b.publicar(ev.ProgressoMidia("t1", "10", "7", 5))
    assert _BarraFalsa.criadas == []         # ainda nao passou de 1 segundo
    agora[0] = 101.5
    j.b.publicar(ev.ProgressoMidia("t1", "10", "7", 40))
    barra = _BarraFalsa.criadas[0]
    assert barra.titulo == "Baixando mídia" and barra.passos[-1][0] == 40
    assert callable(barra.ao_cancelar)
    j.b.publicar(ev.ProgressoMidia("t1", "10", "7", 60))
    assert barra.passos[-1][0] == 60 and len(_BarraFalsa.criadas) == 1
    assert not [d for d in ditas if "por cento" in d]   # a barra e o aviso
    j.b.publicar(ev.MidiaBaixada("t1", "10", "7", cancelada=True))
    assert barra.fechada and j._barras == {}


def test_barra_de_download_cancela_e_a_opcao_desliga(j, monkeypatch):
    _BarraFalsa.criadas.clear()
    monkeypatch.setattr(jm, "JanelaDeProgresso", _BarraFalsa)
    agora = [10.0]
    monkeypatch.setattr(jm.time, "monotonic", lambda: agora[0])
    cancelados = []
    j.midias = types.SimpleNamespace(
        baixando=lambda c: True, cancelar=lambda c: cancelados.append(c))
    j.abrindo = ("t1", "10", "7")
    j.b.publicar(ev.ProgressoMidia("t1", "10", "7", 1))
    agora[0] = 12.0
    j.b.publicar(ev.ProgressoMidia("t1", "10", "7", 30))
    _BarraFalsa.criadas[0].ao_cancelar()
    assert cancelados == [("t1", "10", "7")]
    j.b.publicar(ev.MidiaBaixada("t1", "10", "7", cancelada=True))
    # opcao desligada: nenhuma barra, o avanco so vai para o titulo e a fala
    _BarraFalsa.criadas.clear()
    j.cfg.set("barra_de_progresso", False)
    j.abrindo = ("t1", "10", "8")
    j.b.publicar(ev.ProgressoMidia("t1", "10", "8", 1))
    agora[0] = 20.0
    j.b.publicar(ev.ProgressoMidia("t1", "10", "8", 50))
    assert _BarraFalsa.criadas == []


def test_envio_grande_abre_a_barra_e_fecha_no_fim_ou_na_falha(j, monkeypatch):
    _BarraFalsa.criadas.clear()
    monkeypatch.setattr(jm, "JanelaDeProgresso", _BarraFalsa)
    agora = [50.0]
    monkeypatch.setattr(jm.time, "monotonic", lambda: agora[0])
    j.b.publicar(ev.ProgressoEnvio("t1", "20", 3))
    agora[0] = 52.0
    j.b.publicar(ev.ProgressoEnvio("t1", "20", 30))
    barra = _BarraFalsa.criadas[0]
    assert barra.titulo == "Enviando arquivo" and barra.ao_cancelar is None
    j.b.publicar(ev.ProgressoEnvio("t1", "20", 100))
    assert barra.fechada and j._barras == {}
    # outro envio que falha no meio tambem fecha a barra
    agora[0] = 60.0
    j.b.publicar(ev.ProgressoEnvio("t1", "20", 2))
    agora[0] = 62.0
    j.b.publicar(ev.ProgressoEnvio("t1", "20", 40))
    segunda = _BarraFalsa.criadas[1]
    j.b.publicar(ev.EnvioFalhou("t1", "20", "arquivo", "sem conexão",
                                devolver_texto=False, tipo=m.DOCUMENTO))
    assert segunda.fechada and j._barras == {}


class _DialogoFalso:
    resposta = None

    def __init__(self, *a, **k):
        pass

    def SetYesNoCancelLabels(self, *a):
        pass

    def ShowModal(self):
        return self.resposta

    def Destroy(self):
        pass


def _ortografia_pronta(j, monkeypatch, resposta):
    from aurora_social.interface import janela as modulo
    from testes.test_ortografia import CorretorFalso
    _DialogoFalso.resposta = resposta
    monkeypatch.setattr(modulo.wx, "MessageDialog", _DialogoFalso,
                        raising=False)
    j._corretor_ort = CorretorFalso({"goistaria": ["gostaria"]})
    j.cfg.set("ortografia_ao_enviar", True)
    j._abrir_conversa(j.indice[("t1", "20")])
    j.estados["t1"] = ev.CONECTADA


def test_enviar_com_aviso_de_ortografia_pode_enviar_assim_mesmo(
        j, monkeypatch):
    _ortografia_pronta(j, monkeypatch, wx_falso.ID_NO)
    j.caixa.SetValue("eu goistaria")
    j._enviar_texto()
    assert ("enviar", "20", "eu goistaria", "") in j.contas.p.pedidos


def test_enviar_com_aviso_de_ortografia_cancelar_mantem_a_caixa(
        j, monkeypatch):
    _ortografia_pronta(j, monkeypatch, wx_falso.ID_CANCEL)
    j.caixa.SetValue("eu goistaria")
    j._enviar_texto()
    assert j.caixa.GetValue() == "eu goistaria"
    assert not any(p[0] == "enviar" for p in j.contas.p.pedidos)


def test_enviar_sem_a_opcao_nao_consulta_o_corretor(j, monkeypatch):
    _ortografia_pronta(j, monkeypatch, wx_falso.ID_CANCEL)
    j.cfg.set("ortografia_ao_enviar", False)
    j.caixa.SetValue("eu goistaria")
    j._enviar_texto()
    assert ("enviar", "20", "eu goistaria", "") in j.contas.p.pedidos


def test_menus_mostram_o_atalho_e_a_opcao_esconde(j):
    assert j.itens["ir_caixa"].rotulo.endswith("\tCtrl+E")
    assert j.atalhos.efetivo("ir_caixa") == "Ctrl+E"
    assert j.botao_enviar.GetLabel() == "Enviar (Enter)"
    assert j.botao_anexar.GetLabel() == "Anexar e enviar arquivo (Ctrl+Shift+A)"
    j._aplicar_opcao("mostrar_atalhos", False)
    assert "\t" not in j.itens["ir_caixa"].rotulo
    assert j.botao_enviar.GetLabel() == "Enviar"
    # os atalhos seguem valendo, pela tabela de aceleracao
    assert len(j.tabela_de_aceleracao.entradas) > 10
    j._aplicar_opcao("mostrar_atalhos", True)
    assert j.itens["ir_caixa"].rotulo.endswith("\tCtrl+E")
    assert len(j.tabela_de_aceleracao.entradas) > 10     # vale sempre


def test_atalho_personalizado_vai_ao_menu_ao_controle_e_a_config(j):
    j._aplicar_opcao("atalhos", {"ir_caixa": "Ctrl+Alt+W", "anexar": ""})
    assert j.itens["ir_caixa"].rotulo.endswith("\tCtrl+Alt+W")
    assert "\t" not in j.itens["anexar"].rotulo      # tirado de proposito
    assert j.botao_anexar.GetLabel() == "Anexar e enviar arquivo"
    assert j.cfg.get("atalhos") == {"ir_caixa": "Ctrl+Alt+W", "anexar": ""}
    assert j.atalhos.dono("Ctrl+Alt+W").chave == "ir_caixa"


def test_toda_funcao_de_menu_esta_no_registro_de_atalhos(j):
    assert set(j.itens) <= set(j.atalhos.acoes)
    assert "mostrar_janela" in j.atalhos.acoes
    # nenhum padrao repetido entre as funcoes
    usados = [c for _, c in j.atalhos.todos() if c]
    assert len(usados) == len(set(usados))


class GravadorFalso:
    criados = []

    def __init__(self, pasta, origem=None, maximo_segundos=0, **opcoes):
        self.pasta, self.origem = pasta, origem
        self.opcoes = opcoes          # estereo, kbps e volume escolhidos
        self.cancelado = False
        GravadorFalso.criados.append(self)

    pausado = False
    decorrido = 4.0
    microfone_disponivel = True

    def pausar(self):
        self.pausado = True

    def continuar(self):
        self.pausado = False

    def iniciar(self):
        pass

    def parar(self):
        from aurora_social.midia.gravador import Gravacao
        return Gravacao(self.arquivo, 3.0, -6.0)

    def cancelar(self):
        self.cancelado = True


def _preparar_gravacao_rapida(j, monkeypatch, tmp_path):
    import os
    ogg = tmp_path / "voz-1.ogg"
    with open(os.path.join(os.path.dirname(__file__), "amostras",
                           "voz.ogg"), "rb") as f:
        ogg.write_bytes(f.read())
    GravadorFalso.criados = []
    GravadorFalso.arquivo = str(ogg)
    monkeypatch.setattr(jm, "Gravador", GravadorFalso)
    monkeypatch.setattr(jm.time, "sleep", lambda s: None)
    _abrir_com_caixa(j)


def test_atalho_de_gravar_inicia_e_o_segundo_aperto_envia(j, monkeypatch,
                                                           tmp_path):
    from aurora_social.midia.gravador import MICROFONE
    _preparar_gravacao_rapida(j, monkeypatch, tmp_path)
    j.caixa.SetValue("rascunho que fica")
    j._gravar_rapido(MICROFONE)
    assert len(GravadorFalso.criados) == 1 and j._gravacao_rapida
    assert not [p for p in j.contas.p.pedidos if p[0] == "arquivo"]
    j._gravar_rapido(MICROFONE)              # o mesmo atalho: para e envia
    assert j._gravacao_rapida is None
    pedido = [p for p in j.contas.p.pedidos if p[0] == "arquivo"][-1]
    assert pedido[2] == m.VOZ and pedido[4] == ""
    assert j.caixa.GetValue() == "rascunho que fica"


def test_comecar_a_gravar_pelo_atalho_nao_fala_nada(j, monkeypatch, tmp_path):
    from aurora_social.midia.gravador import MICROFONE, SOM_E_MICROFONE
    _preparar_gravacao_rapida(j, monkeypatch, tmp_path)
    ditas = []
    j.fala.falar = lambda t, interromper=False: ditas.append(t)
    j._gravar_rapido(MICROFONE)
    assert j._gravacao_rapida and ditas == []
    j._terminar_gravacao_rapida(enviar=False)
    ditas.clear()
    # so o aviso de que nao ha microfone ainda e falado
    monkeypatch.setattr(GravadorFalso, "microfone_disponivel", False)
    j._gravar_rapido(SOM_E_MICROFONE)
    assert ditas == ["Não achei um microfone: gravando só o som do "
                     "computador."]


def test_esc_descarta_a_gravacao_do_atalho(j, monkeypatch, tmp_path):
    from aurora_social.midia.gravador import MICROFONE
    _preparar_gravacao_rapida(j, monkeypatch, tmp_path)
    j._gravar_rapido(MICROFONE)
    j.caixa.SetFocus()
    j._char_hook(Tecla(wx_falso.WXK_ESCAPE))
    assert j._gravacao_rapida is None
    assert GravadorFalso.criados[0].cancelado
    assert not [p for p in j.contas.p.pedidos if p[0] == "arquivo"]


def test_shift_esc_descarta_quando_a_opcao_pede_e_esc_nao_faz_nada(
        j, monkeypatch, tmp_path):
    from aurora_social.midia.gravador import MICROFONE
    _preparar_gravacao_rapida(j, monkeypatch, tmp_path)
    j.cfg.set("gravar_comando_descartar", "shift_esc")
    j._gravar_rapido(MICROFONE)
    j.caixa.SetFocus()
    j._char_hook(Tecla(wx_falso.WXK_ESCAPE))      # Esc sozinho: nada
    assert j._gravacao_rapida is not None
    assert not GravadorFalso.criados[0].cancelado
    j._char_hook(Tecla(wx_falso.WXK_ESCAPE, shift=True))
    assert j._gravacao_rapida is None
    assert GravadorFalso.criados[0].cancelado


def test_com_a_opcao_esc_o_shift_esc_nao_descarta(j, monkeypatch, tmp_path):
    from aurora_social.midia.gravador import MICROFONE
    _preparar_gravacao_rapida(j, monkeypatch, tmp_path)
    j._gravar_rapido(MICROFONE)
    j.caixa.SetFocus()
    j._char_hook(Tecla(wx_falso.WXK_ESCAPE, shift=True))
    assert j._gravacao_rapida is not None
    j._char_hook(Tecla(wx_falso.WXK_ESCAPE))
    assert j._gravacao_rapida is None


def test_fechar_a_conversa_descarta_a_gravacao_do_atalho(j, monkeypatch,
                                                          tmp_path):
    from aurora_social.midia.gravador import SOM_INTERNO
    _preparar_gravacao_rapida(j, monkeypatch, tmp_path)
    j._gravar_rapido(SOM_INTERNO)
    j._fechar_conversa()
    assert j._gravacao_rapida is None and GravadorFalso.criados[0].cancelado


class EventoDeFechar:
    def __init__(self, pode_vetar=True):
        self.vetado = False
        self.pode = pode_vetar

    def CanVeto(self):
        return self.pode

    def Veto(self):
        self.vetado = True


class BandejaFalsa:
    removida = False

    def RemoveIcon(self):
        self.removida = True

    def Destroy(self):
        pass


def test_fechar_com_segundo_plano_so_minimiza_a_janela(j, monkeypatch):
    from aurora_social.interface import bandeja
    monkeypatch.setattr(bandeja, "criar", lambda janela: BandejaFalsa())
    j._aplicar_opcao("segundo_plano", True)
    assert isinstance(j._bandeja, BandejaFalsa)
    escondida = []
    j.Iconize = lambda v=True: escondida.append(v)
    j.fala.falar = lambda t, interromper=False: escondida.append(t)
    evento = EventoDeFechar()
    j._ao_fechar(evento)
    assert evento.vetado and escondida[0] is True
    assert "segundo plano" in escondida[1]
    assert j.vivo is not False                 # a janela nao foi destruida


def test_sair_encerra_mesmo_com_segundo_plano(j, monkeypatch):
    from aurora_social.interface import bandeja
    monkeypatch.setattr(bandeja, "criar", lambda janela: BandejaFalsa())
    j._aplicar_opcao("segundo_plano", True)
    j._sair()
    assert j._saindo and j.vivo is False       # Close() foi chamado
    evento = EventoDeFechar()
    j.Hide = lambda: None
    j.Destroy = lambda: None
    j._ao_fechar(evento)
    assert not evento.vetado


def test_fechar_sem_a_opcao_encerra(j):
    j.Hide = lambda: None
    j.Destroy = lambda: None
    evento = EventoDeFechar()
    j._ao_fechar(evento)
    assert not evento.vetado


def test_fechamento_do_windows_nao_pode_ser_vetado(j, monkeypatch):
    from aurora_social.interface import bandeja
    monkeypatch.setattr(bandeja, "criar", lambda janela: BandejaFalsa())
    j._aplicar_opcao("segundo_plano", True)
    j.Hide = lambda: None
    j.Destroy = lambda: None
    evento = EventoDeFechar(pode_vetar=False)
    j._ao_fechar(evento)
    assert not evento.vetado


def test_iniciar_com_windows_liga_a_entrada(j, monkeypatch):
    chamadas = []
    monkeypatch.setattr(jm.inicializacao, "definir",
                        lambda ligado, *a, **k: chamadas.append(ligado) or True)
    j._aplicar_opcao("iniciar_com_windows", True)
    j._aplicar_opcao("iniciar_com_windows", False)
    assert chamadas == [True, False]
    assert j.cfg.get("iniciar_com_windows") is False


def test_atalho_global_e_registrado_e_avisa_se_estiver_ocupado(j):
    registros, ditas = [], []
    j.RegisterHotKey = lambda id_, mods, tecla: registros.append(
        (mods, tecla)) or True
    j.UnregisterHotKey = lambda id_: None
    j._aplicar_opcao("atalhos", {"mostrar_janela": "Ctrl+Alt+Z"})
    assert registros == [(wx_falso.MOD_CONTROL | wx_falso.MOD_ALT, ord("Z"))]
    j.fala.falar = lambda t, interromper=False: ditas.append(t)
    j.RegisterHotKey = lambda *a: False          # outro programa usa
    j._aplicar_opcao("atalhos", {"mostrar_janela": "Ctrl+Alt+Y"})
    assert "outro programa" in ditas[-1]


def test_atalhos_globais_de_atender_e_recusar_a_chamada(j, monkeypatch):
    from aurora_social.nucleo import chamadas as ch
    registros = {}
    j.RegisterHotKey = lambda id_, mods, tecla: registros.update(
        {id_: (mods, tecla)}) or True
    j.UnregisterHotKey = lambda id_: None
    for chave in ("atender_global", "recusar_global"):
        assert chave in j.atalhos.acoes
        assert j.atalhos.efetivo(chave) == ""
    j._aplicar_opcao("atalhos", {"atender_global": "Ctrl+Alt+A",
                                 "recusar_global": "Ctrl+Alt+R"})
    ids = j._ids_globais
    assert registros == {
        ids["atender_global"]: (wx_falso.MOD_CONTROL | wx_falso.MOD_ALT,
                                ord("A")),
        ids["recusar_global"]: (wx_falso.MOD_CONTROL | wx_falso.MOD_ALT,
                                ord("R"))}
    feito, ditas = [], []
    monkeypatch.setattr(j, "_atender_chamada",
                        lambda gravar=False: feito.append("g" if gravar
                                                          else "a"))
    monkeypatch.setattr(j, "_desligar_chamada", lambda: feito.append("r"))
    j.fala.falar = lambda t, interromper=False: ditas.append(t)

    class Evt:
        def __init__(self, id_):
            self.id = id_

        def GetId(self):
            return self.id
    j.chamada = None
    j._ao_atalho_global(Evt(ids["atender_global"]))
    assert feito == [] and ditas[-1] == "Nenhuma chamada tocando."
    j.chamada = ch.Chamada("t1", "10", "Ana", entrante=True,
                           estado=ch.TOCANDO)
    j._ao_atalho_global(Evt(ids["atender_global"]))
    j._ao_atalho_global(Evt(ids["recusar_global"]))
    assert feito == ["a", "r"]
    j.chamada.aplicar(ch.EM_CHAMADA, "", "")      # em chamada: so desliga
    j._ao_atalho_global(Evt(ids["atender_global"]))
    j._ao_atalho_global(Evt(ids["recusar_global"]))
    assert feito == ["a", "r", "r"]
    j.chamada = None
    j._ao_atalho_global(Evt(ids["recusar_global"]))
    assert feito == ["a", "r", "r"]
    assert ditas[-1] == "Nenhuma chamada em andamento."


def test_atalho_global_de_atender_e_gravar(j, monkeypatch):
    from aurora_social.nucleo import chamadas as ch
    registros = {}
    j.RegisterHotKey = lambda id_, mods, tecla: registros.update(
        {id_: (mods, tecla)}) or True
    j.UnregisterHotKey = lambda id_: None
    assert j.atalhos.efetivo("atender_gravar_global") == ""
    j._aplicar_opcao("atalhos", {"atender_gravar_global": "Ctrl+Alt+G"})
    ids = j._ids_globais
    assert registros == {ids["atender_gravar_global"]: (
        wx_falso.MOD_CONTROL | wx_falso.MOD_ALT, ord("G"))}
    feito, ditas = [], []
    monkeypatch.setattr(j, "_atender_chamada",
                        lambda gravar=False: feito.append(gravar))
    j.fala.falar = lambda t, interromper=False: ditas.append(t)

    class Evt:
        def GetId(self):
            return ids["atender_gravar_global"]
    j.chamada = None
    j._ao_atalho_global(Evt())
    assert feito == [] and ditas[-1] == "Nenhuma chamada tocando."
    j.chamada = ch.Chamada("t1", "10", "Ana", entrante=True,
                           estado=ch.TOCANDO)
    j._ao_atalho_global(Evt())
    assert feito == [True]


def test_menu_midias_agrupa_as_escolhas_e_o_atalho_fala_portugues(j):
    # as escolhas soltas (Só quando eu abrir...) ficam sob um titulo claro
    assert j.atalhos.acoes["baixar_demanda"].rotulo == (
        "Quando baixar as mídias: Só quando eu abrir")
    assert j.itens["audio_voltar"].rotulo.endswith(
        " (Ctrl+Shift+Seta para a esquerda)")
    assert j.itens["vel_mais"].rotulo.endswith(
        " (Ctrl+Shift+Seta para cima)")
    assert j.itens["audio_voltar_mais"].rotulo.endswith(
        "	Ctrl+Shift+Page Up")
    assert "Left" not in j.itens["audio_voltar"].rotulo


def test_por_padrao_enter_quebra_a_linha_e_control_enter_envia(j):
    j.cfg.set("enter_envia", False)
    j._abrir_conversa(j.indice[("t1", "20")])
    j.estados["t1"] = ev.CONECTADA
    j.caixa.SetValue("linha um")
    j.caixa.SetFocus()
    j._char_hook(Tecla(wx_falso.WXK_RETURN))
    assert j.caixa.GetValue() == "linha um\n"
    assert not [p for p in j.contas.p.pedidos if p[0] == "enviar"]
    # o Control Enter e a funcao Enviar a mensagem digitada (do menu)
    assert j.atalhos.efetivo("enviar_msg") == "Ctrl+Enter"
    j._enviar_texto()
    assert ("enviar", "20", "linha um", "") in j.contas.p.pedidos
    j._rotular_controles()
    assert j.botao_enviar.GetLabel() == "Enviar (Ctrl+Enter)"


def test_com_a_opcao_enter_envia_e_o_botao_diz_enter(j):
    j.cfg.set("enter_envia", False)
    j._rotular_controles()
    assert j.botao_enviar.GetLabel() == "Enviar (Ctrl+Enter)"
    j._aplicar_opcao("enter_envia", True)
    j._rotular_controles()
    assert j.botao_enviar.GetLabel() == "Enviar (Enter)"
    assert j._tecla_de_enviar() == "Enter"
    j.cfg.set("enter_envia", False)
    assert j._tecla_de_enviar() == "Control Enter"
    j._aplicar_opcao("atalhos", {"enviar_msg": "Ctrl+Shift+Enter"})
    assert j._tecla_de_enviar() == "Control Shift Enter"


def test_control_enter_na_caixa_envia_e_shift_enter_quebra_a_linha(j):
    j.cfg.set("enter_envia", False)
    j._abrir_conversa(j.indice[("t1", "20")])
    j.estados["t1"] = ev.CONECTADA
    j.caixa.SetValue("oi")
    j.caixa.SetFocus()
    j._tecla_caixa(Tecla(wx_falso.WXK_RETURN, shift=True))
    assert j.caixa.GetValue() == "oi\n"
    assert not [p for p in j.contas.p.pedidos if p[0] == "enviar"]
    j._tecla_caixa(Tecla(wx_falso.WXK_RETURN, ctrl=True))
    assert ("enviar", "20", "oi", "") in j.contas.p.pedidos
    # se o Control Enter for de outra funcao, ele so quebra a linha
    j._aplicar_opcao("atalhos", {"enviar_msg": "Ctrl+Shift+Enter"})
    j.caixa.SetValue("de novo")
    j._tecla_caixa(Tecla(wx_falso.WXK_RETURN, ctrl=True))
    assert j.caixa.GetValue() == "de novo\n"


def test_enter_numa_enquete_abre_a_janela_e_o_voto_vai_ao_servico(
        j, monkeypatch):
    j._abrir_conversa(j.indice[("t1", "20")])
    enquete = m.Mensagem("t1", "20", "9", tipo=m.OUTRO, data=AGORA,
                         texto="enquete: Qual dia?")
    m.atualizar_extras(enquete, enquete={
        "pergunta": "Qual dia?", "opcoes": ["Sexta", "Sábado"], "maximo": 1})
    j.b.publicar(ev.MensagensCarregadas("t1", "20", [enquete]))
    j.lista_msgs.SetSelection(j.mapa.index("9"))
    assert "enquete: Qual dia?, 2 opções" in j.lista_msgs.itens[
        j.mapa.index("9")]
    abertas = []
    monkeypatch.setattr(jm.ui_enquete, "abrir",
                        lambda *a: abertas.append(a))
    votos, atualizacoes = [], []
    j.contas.p.PODE_VOTAR = True
    j.contas.p.votar_enquete = lambda msg, esc: votos.append(
        (msg.id, list(esc)))
    j.contas.p.atualizar_enquete = lambda msg: atualizacoes.append(msg.id)
    j.estados["t1"] = ev.CONECTADA
    j._detalhes_ou_marcador()                       # Enter na enquete
    assert len(abertas) == 1 and atualizacoes == ["9"]
    pai, obter, pode, votar, atualizar, fala = abertas[0]
    assert pode is True and obter().id == "9"
    votar([1])
    assert votos == [("9", [1])]
    atualizar()
    assert atualizacoes == ["9", "9"]
    # sem conexao: so leitura
    j.estados["t1"] = ev.DESCONECTADA
    j._abrir_enquete()
    assert abertas[-1][2] is False


def test_ver_enquete_numa_mensagem_comum_avisa(j):
    j._abrir_conversa(j.indice[("t1", "20")])
    j.b.publicar(ev.MensagensCarregadas("t1", "20", [
        msg("1", "oi", conversa="20")]))
    j.lista_msgs.SetSelection(j.mapa.index("1"))
    ditas = []
    j.fala.falar = lambda t, interromper=False: ditas.append(t)
    j._abrir_enquete()
    assert "não é uma enquete" in ditas[-1]


def test_enviar_localizacao_sem_servico_avisa(j):
    _abrir_com_caixa(j)
    j.estados["t1"] = ev.CONECTADA
    j.contas.p.PODE_ENVIAR_LOCALIZACAO = False
    ditas = []
    j.fala.falar = lambda t, interromper=False: ditas.append(t)
    j._enviar_minha_localizacao()
    assert ditas[-1] == "Este serviço não envia localização."


def test_criar_enquete_pelo_menu_vai_ao_servico(j, monkeypatch):
    _abrir_com_caixa(j)
    pedidos = []
    j.contas.p.PODE_CRIAR_ENQUETE = True
    j.contas.p.criar_enquete = lambda *a: pedidos.append(a)
    j.estados["t1"] = ev.CONECTADA
    monkeypatch.setattr(jm.ui_nova_enquete, "pedir_enquete",
                        lambda pai, servico, fala: (
                            "Qual dia?", ["Sexta", "Sábado"], False, True))
    j._nova_enquete()
    assert pedidos == [("20", "Qual dia?", ["Sexta", "Sábado"], False, True)]
    # cancelou: nada vai
    pedidos.clear()
    monkeypatch.setattr(jm.ui_nova_enquete, "pedir_enquete",
                        lambda pai, servico, fala: None)
    j._nova_enquete()
    assert pedidos == []
    # servico que nao cria enquete
    j.contas.p.PODE_CRIAR_ENQUETE = False
    ditas = []
    j.fala.falar = lambda t, interromper=False: ditas.append(t)
    j._nova_enquete()
    assert "não cria enquetes" in ditas[-1]


def _enquete_minha(j, id_="9"):
    j._abrir_conversa(j.indice[("t1", "20")])
    enquete = m.Mensagem("t1", "20", id_, minha=True, tipo=m.OUTRO,
                         data=AGORA, texto="enquete: Q")
    m.atualizar_extras(enquete, enquete={
        "pergunta": "Q", "opcoes": ["A", "B"], "maximo": 1})
    j.b.publicar(ev.MensagensCarregadas("t1", "20", [enquete]))
    return enquete


def test_sons_dos_votos_em_enquete(j, monkeypatch):
    sons = []
    monkeypatch.setattr(jm, "bipe", lambda tipo, *a, **k: sons.append(tipo))
    enquete = _enquete_minha(j)
    sons.clear()
    j.b.publicar(ev.MensagemAtualizada("t1", "20", enquete, "enquete", "Bia"))
    assert sons == ["voto_enquete"]
    sons.clear()
    j.b.publicar(ev.MensagemAtualizada("t1", "20", enquete, "enquete",
                                       "Você"))
    assert sons == ["voto_enviado"]
    sons.clear()                                    # sem saber quem: mudo
    j.b.publicar(ev.MensagemAtualizada("t1", "20", enquete, "enquete", ""))
    assert sons == []
    # enquete de outra pessoa: o voto de terceiros nao toca
    alheia = m.Mensagem("t1", "20", "8", tipo=m.OUTRO, data=AGORA)
    m.atualizar_extras(alheia, enquete={"pergunta": "Q", "opcoes": ["A", "B"]})
    j.b.publicar(ev.MensagemAtualizada("t1", "20", alheia, "enquete", "Bia"))
    assert sons == []


def test_sons_de_esconder_e_voltar_da_bandeja(j, monkeypatch):
    sons = []
    monkeypatch.setattr(jm, "bipe", lambda tipo, *a, **k: sons.append(tipo))
    from testes.test_janela import BandejaFalsa
    j._bandeja = BandejaFalsa()
    j.Iconize = lambda v=True: None
    j.IsShown = lambda: False
    j.Show = lambda: None
    j.IsIconized = lambda: False
    j.Raise = lambda: None
    j._esconder_na_bandeja()
    j._mostrar_da_bandeja()
    assert sons == ["escondido", "voltou"]


def test_gravar_por_atalho_toca_o_som_de_gravando_e_o_de_parada(
        j, monkeypatch, tmp_path):
    from aurora_social.midia.gravador import MICROFONE
    sons = []
    monkeypatch.setattr(jm, "bipe", lambda tipo, *a, **k: sons.append(tipo))
    _preparar_gravacao_rapida(j, monkeypatch, tmp_path)
    j._gravar_rapido(MICROFONE)
    j._gravar_rapido(MICROFONE)
    assert sons[0] == "gravando" and "gravacao_parada" in sons
    assert "nova" not in sons          # nao e o som de mensagem recebida


def test_slots_de_atalho_das_funcoes_novas(j):
    for chave in ("gravar_pausa", "gravar_descartar", "gravar_tempo",
                  "abrir_atalhos",
                  "enviar_msg", "ver_enquete", "nova_enquete",
                  "esconder_janela", "mostrar_janela", "ortografia",
                  "gravar_mic", "gravar_som"):
        assert chave in j.atalhos.acoes, chave
    # as novas nascem sem atalho, prontas para receber um
    assert j.atalhos.efetivo("gravar_pausa") == ""
    assert j.atalhos.efetivo("gravar_tempo") == ""
    j._aplicar_opcao("atalhos", {"gravar_pausa": "Ctrl+Alt+P"})
    assert j.itens["gravar_pausa"].rotulo.endswith("	Ctrl+Alt+P")


def test_atalho_de_tempo_sem_gravacao_avisa(j):
    ditas = []
    j.fala.falar = lambda t, interromper=False: ditas.append(t)
    j._falar_tempo_da_gravacao()
    assert ditas == ["Nenhuma gravação de áudio em andamento."]


def test_atalho_de_tempo_da_gravacao_rapida(j, monkeypatch, tmp_path):
    from aurora_social.midia.gravador import MICROFONE
    _preparar_gravacao_rapida(j, monkeypatch, tmp_path)
    ditas = []
    j.fala.falar = lambda t, interromper=False: ditas.append(t)
    j._gravar_rapido(MICROFONE)
    g = GravadorFalso.criados[0]
    g.decorrido = 75.0
    j._falar_tempo_da_gravacao()
    assert ditas[-1] == "Gravando há 1:15."
    g.pausado = True
    j._falar_tempo_da_gravacao()
    assert ditas[-1] == "Gravação pausada em 1:15."


def test_atalho_de_tempo_da_gravacao_em_janela(j):
    ditas = []
    j.fala.falar = lambda t, interromper=False: ditas.append(t)

    class DlgFalso:
        def tempo_de_gravacao(self):
            return 42.0, False

    j._dlg_gravacao = DlgFalso()
    j._falar_tempo_da_gravacao()
    assert ditas[-1] == "Gravando há 0:42."

    class Fechada:
        def tempo_de_gravacao(self):
            raise RuntimeError("janela fechada")

    j._dlg_gravacao = Fechada()
    ditas.clear()
    j._falar_tempo_da_gravacao()
    assert ditas == ["Nenhuma gravação de áudio em andamento."]


def test_pausar_e_descartar_a_gravacao_por_atalho(j, monkeypatch, tmp_path):
    from aurora_social.midia.gravador import MICROFONE
    _preparar_gravacao_rapida(j, monkeypatch, tmp_path)
    ditas = []
    j.fala.falar = lambda t, interromper=False: ditas.append(t)
    j._pausar_gravacao_rapida()                      # sem gravar: avisa
    assert "Nenhuma gravação" in ditas[-1]
    j._gravar_rapido(MICROFONE)
    g = GravadorFalso.criados[0]
    j._pausar_gravacao_rapida()
    assert g.pausado and "pausada em 0:04" in ditas[-1]
    j._pausar_gravacao_rapida()
    assert not g.pausado and "Gravando de novo" in ditas[-1]
    j._descartar_gravacao_rapida()
    assert g.cancelado and j._gravacao_rapida is None
    assert not [p for p in j.contas.p.pedidos if p[0] == "arquivo"]


def test_restaurar_backup_aplica_o_mapa_de_atalhos_nos_menus(j):
    assert j.atalhos.efetivo("responder") == "Ctrl+Shift+R"
    j._fim_da_restauracao({"atalhos": {"responder": "Alt+R"}}, [], "")
    assert j.atalhos.efetivo("responder") == "Alt+R"
    assert j.itens["responder"].rotulo.endswith("\tAlt+R")
    assert j.cfg.get("atalhos") == {"responder": "Alt+R"}


def test_restaurar_conversas_sem_as_contas_avisa_no_fim(j, monkeypatch):
    ditas = []
    monkeypatch.setattr(j.fala, "falar", lambda t, **k: ditas.append(t))
    monkeypatch.setattr(jm.backup, "conversas_sem_conta", lambda p, c: True)
    j._fim_da_restauracao({}, ["conversas"], "")
    assert "não vão aparecer" in ditas[-1]
    monkeypatch.setattr(jm.backup, "conversas_sem_conta", lambda p, c: False)
    j._fim_da_restauracao({}, ["conversas"], "")
    assert "não vão aparecer" not in ditas[-1]
    j._fim_da_restauracao({}, ["contas", "conversas"], "")
    assert "não vão aparecer" not in ditas[-1]


def test_enter_envia_vem_ligado_de_fabrica(tmp_path, monkeypatch):
    monkeypatch.setenv("AURORA_SOCIAL_DADOS", str(tmp_path))
    assert config.Config().get("enter_envia") is True
    assert config.PADROES["enter_envia"] is True


# --------------------------------------- novo grupo, canal, chamada, contato
def test_novo_grupo_cria_na_conta_e_abre_a_conversa(j, monkeypatch):
    from aurora_social.interface import criar_conversa as ui
    criados = []
    j.contas.p.CRIA = ("grupo", "canal")
    j.contas.p.criar_conversa = lambda tipo, nome, desc, gente, topicos: \
        criados.append((tipo, nome, desc, gente, topicos)) or (
            True, "", "20")
    j.estados["t1"] = ev.CONECTADA
    ditas = []
    j.fala.falar = lambda t, interromper=False: ditas.append(t)

    class Dialogo:
        def __init__(self, pai, tipo, contas):
            Dialogo.vistos = (tipo, contas)

        def ShowModal(self):
            return jm.wx.ID_OK

        def escolhido(self):
            return "t1", "Equipe", "Sobre", ["@bia"], True

        def Destroy(self):
            pass

    class SemThread:
        def __init__(self, target=None, args=(), **k):
            self.alvo, self.args = target, args

        def start(self):
            self.alvo(*self.args)
    monkeypatch.setattr(ui, "DialogoCriarConversa", Dialogo)
    monkeypatch.setattr(jm.threading, "Thread", SemThread)
    j._nova_conversa("grupo")
    assert criados == [("grupo", "Equipe", "Sobre", ["@bia"], True)]
    assert Dialogo.vistos[0] == "grupo" and Dialogo.vistos[1][0][0] == "t1"
    assert any("Grupo Equipe criado" in t for t in ditas)
    assert j.atual == ("t1", "20")            # abriu a conversa criada
    # a conta nao cria comunidades: avisa e nao abre a janela
    j._nova_conversa("comunidade")
    assert ditas[-1] == "Nenhuma conta conectada cria comunidades."
    assert len(criados) == 1


def test_novo_grupo_que_falha_avisa_o_motivo(j, monkeypatch):
    from aurora_social.interface import criar_conversa as ui
    j.contas.p.CRIA = ("grupo",)
    j.contas.p.criar_conversa = lambda *a: (False, "O Telegram recusou.", "")
    j.estados["t1"] = ev.CONECTADA
    ditas = []
    j.fala.falar = lambda t, interromper=False: ditas.append(t)

    class Dialogo:
        def __init__(self, *a):
            pass

        def ShowModal(self):
            return jm.wx.ID_OK

        def escolhido(self):
            return "t1", "Equipe", "", [], False

        def Destroy(self):
            pass

    class SemThread:
        def __init__(self, target=None, args=(), **k):
            self.alvo, self.args = target, args

        def start(self):
            self.alvo(*self.args)
    monkeypatch.setattr(ui, "DialogoCriarConversa", Dialogo)
    monkeypatch.setattr(jm.threading, "Thread", SemThread)
    j._nova_conversa("grupo")
    assert ditas[-1] == "O Telegram recusou."
    assert j.atual is None


def test_nova_chamada_escolhe_a_pessoa_e_liga(j, monkeypatch):
    from aurora_social.interface import contatos
    vistas = []
    ligou = []
    j._provedor_de_chamada = lambda conta_id: j.contas.p
    j.estados["t1"] = ev.CONECTADA
    monkeypatch.setattr(contatos, "dialogo_nova_chamada",
                        lambda pai, contas, buscar, **k: vistas.append(contas) or
                        ("t1", "bruno", None))
    j._ligar_para = lambda conv, video=False: ligou.append((conv.id, video))
    j._nova_chamada()
    assert [c for c, _ in vistas[0]] == ["t1"]
    assert ligou == [("20", False)]                # Bruno ja existia
    # de video: so entra a conta que faz video
    j.contas.p.suporta_video = False
    ditas = []
    j.fala.falar = lambda t, interromper=False: ditas.append(t)
    j._nova_chamada(video=True)
    assert ditas[-1] == "Nenhuma conta conectada faz chamadas de vídeo."
    j.contas.p.suporta_video = True
    j._nova_chamada(video=True)
    assert ligou[-1] == ("20", True)
    # ninguem faz chamadas: avisa
    ditas = []
    j.fala.falar = lambda t, interromper=False: ditas.append(t)
    j._provedor_de_chamada = lambda conta_id: None
    j._nova_chamada()
    assert ditas[-1] == "Nenhuma conta conectada faz chamadas."


def test_novo_contato_guarda_e_avisa(j, monkeypatch):
    from aurora_social.interface import contatos
    ditas = []
    j.fala.falar = lambda t, interromper=False: ditas.append(t)
    monkeypatch.setattr(contatos, "adicionar_contato",
                        lambda pai, banco, contas, falar: (
                            ("t1", "99@s.whatsapp.net"),
                            "Contato Bia adicionado."))
    renomeou = []
    j._renomear_pelos_contatos = lambda: renomeou.append(True)
    j._novo_contato()
    assert renomeou == [True] and ditas[-1] == "Contato Bia adicionado."
    monkeypatch.setattr(contatos, "adicionar_contato",
                        lambda *a: None)
    j._novo_contato()
    assert renomeou == [True]                      # cancelou: nada muda


def grupo(id, nome, nao_lidas, data):
    return m.Conversa("t1", id, nome, "telegram", "grupo",
                      nao_lidas=nao_lidas, data=data)


def test_grupo_com_topicos_fica_um_so_na_lista_e_pergunta_o_topico(j):
    j.b.publicar(ev.ConversasAtualizadas("t1", [
        conv("10", "Ana", data=AGORA - 10),
        grupo("-100", "Equipe", 0, AGORA - 5),
        grupo("-100#1", "Equipe › Geral", 2, AGORA - 5),
        grupo("-100#9", "Equipe › Avisos", 1, AGORA - 50)]))
    assert j.lista_conv.itens == ["Equipe, Telegram, 3 não lidas",
                                  "Ana, Telegram"]
    wx_falso.escolha_lista[0] = 1               # o segundo: Avisos
    try:
        j._abrir_conversa(j.indice[("t1", "-100")])
    finally:
        wx_falso.escolha_lista[0] = 0
    assert j.atual == ("t1", "-100#9")
    j._fechar_conversa()
    wx_falso.resposta_lista[0] = wx_falso.ID_CANCEL
    try:
        j._abrir_conversa(j.indice[("t1", "-100")])    # desistiu
    finally:
        wx_falso.resposta_lista[0] = wx_falso.ID_OK
    assert j.atual is None


def test_esc_no_topico_volta_para_a_lista_de_topicos_do_grupo(j):
    j.b.publicar(ev.ConversasAtualizadas("t1", [
        grupo("-100", "Equipe", 0, AGORA - 5),
        grupo("-100#1", "Equipe › Geral", 0, AGORA - 5),
        grupo("-100#9", "Equipe › Avisos", 0, AGORA - 50)]))
    wx_falso.escolha_lista[0] = 1                  # Avisos
    try:
        j._abrir_conversa(j.indice[("t1", "-100")])
        assert j.atual == ("t1", "-100#9")
        wx_falso.escolha_lista[0] = 0              # Esc: escolhe o Geral
        j._esc_da_conversa()
        assert j.atual == ("t1", "-100#1")         # outro topico, mesmo grupo
        wx_falso.resposta_lista[0] = wx_falso.ID_CANCEL
        j._esc_da_conversa()                       # Esc na lista de topicos
    finally:
        wx_falso.escolha_lista[0] = 0
        wx_falso.resposta_lista[0] = wx_falso.ID_OK
    assert j.atual is None
    assert j.lista_conv.GetSelection() == j._chaves_conv.index(("t1", "-100"))


def _grupo_da_comunidade(id, nome, nao_lidas, data, pai="99@g.us"):
    c = m.Conversa("t1", id, nome, "whatsapp", "grupo",
                   nao_lidas=nao_lidas, data=data)
    c.comunidade, c.comunidade_pai, c.comunidade_nome = True, pai, "BETCLUB"
    return c


def test_comunidade_vira_um_item_na_lista_e_pergunta_o_grupo(j):
    j.b.publicar(ev.ConversasAtualizadas("t1", [
        conv("10", "Ana", data=AGORA - 10),
        _grupo_da_comunidade("1@g.us", "Avisos - BETCLUB", 2, AGORA - 50),
        _grupo_da_comunidade("2@g.us", "Entradas", 1, AGORA - 5)]))
    assert j.lista_conv.itens[0].startswith("BETCLUB")
    assert "3 não lidas" in j.lista_conv.itens[0]
    assert len(j.lista_conv.itens) == 2
    wx_falso.escolha_lista[0] = 0               # o primeiro: Avisos
    try:
        j._abrir_conversa(j._comunidades[("t1", "99@g.us")])
        assert j.atual == ("t1", "1@g.us")
        wx_falso.escolha_lista[0] = 1           # Esc: escolhe Entradas
        j._esc_da_conversa()
        assert j.atual == ("t1", "2@g.us")
        wx_falso.resposta_lista[0] = wx_falso.ID_CANCEL
        j._esc_da_conversa()                    # Esc na lista de grupos
    finally:
        wx_falso.escolha_lista[0] = 0
        wx_falso.resposta_lista[0] = wx_falso.ID_OK
    assert j.atual is None


def test_comunidade_fica_solta_sem_a_opcao_ou_com_um_grupo_so(j):
    lista = [conv("10", "Ana", data=AGORA - 10),
             _grupo_da_comunidade("1@g.us", "Avisos - BETCLUB", 0, AGORA - 50),
             _grupo_da_comunidade("2@g.us", "Entradas", 0, AGORA - 5)]
    j.cfg.set("agrupar_comunidades", False)
    j.b.publicar(ev.ConversasAtualizadas("t1", lista))
    assert len(j.lista_conv.itens) == 3 and not j._comunidades
    j.cfg.set("agrupar_comunidades", True)
    j.b.publicar(ev.ConversasAtualizadas("t1", lista[:2]))
    assert len(j.lista_conv.itens) == 2 and not j._comunidades


def test_gerenciar_contatos_busca_por_nome_e_telefone(monkeypatch):
    from aurora_social.interface import contatos

    class Banco:
        def contatos(self, conta_id=None):
            return [("t1", "1", "Ana Souza", "+5551999998888"),
                    ("t1", "2", "Bruno", "+5511988887777"),
                    ("t1", "3", "Édson", "")]

    class Contas:
        def lista(self):
            return [("t1", "telegram", "Juan")]

        def provedor(self, cid):
            return None
    g = contatos.GerenciadorContatos(None, Banco(), Contas(), lambda: None,
                                     lambda t: None)
    assert len(g._itens) == 3
    g.busca.SetValue("edson")                 # sem acento nem maiuscula
    g._preencher(g._chave_selecionada())
    assert [c[2] for c in g._itens] == ["Édson"]
    g.busca.SetValue("1198888")               # parte do telefone
    g._preencher()
    assert [c[2] for c in g._itens] == ["Bruno"]
    g.busca.SetValue("zzz")
    g._preencher()
    assert g._itens == [] and g.lista.itens == ["Nenhum contato encontrado"]
    g.busca.SetValue("")
    g._preencher()
    assert len(g._itens) == 3


def test_tranca_local_de_versao_anterior_e_desfeita_ao_carregar(j):
    """O celular e quem tranca: a tranca feita aqui, de antes, e esvaziada e a
    conversa volta a destrancada; a que o celular trancou continua."""
    local = m.Conversa("t1", "5551@s.whatsapp.net", "Ana", "whatsapp",
                       "privada", trancada=True)
    celular = m.Conversa("t1", "5552@s.whatsapp.net", "Bia", "whatsapp",
                         "privada", trancada=True)
    j.cfg.set("trancadas_locais", [list(local.chave)])
    j._juntar_conversas("t1", [local, celular])
    assert not local.trancada and celular.trancada
    assert j.cfg.get("trancadas_locais") == []


def test_trancar_e_destrancar_avisam_o_celular(j, monkeypatch):
    import time as _t
    conv = next(iter(j.indice.values()))
    monkeypatch.setattr(j.contas, "servico", lambda c: "whatsapp",
                        raising=False)
    conv.trancada = False
    j._trancar_conversa(conv)
    assert conv.trancada
    j._trancar_conversa(conv)                  # de volta
    assert not conv.trancada
    for _ in range(50):
        feitos = [p for p in j.contas.p.pedidos if p[0] == "trancar"]
        if len(feitos) == 2:
            break
        _t.sleep(0.1)
    assert [p[2] for p in feitos] == [True, False]


def test_trancar_so_vale_para_o_whatsapp(j, monkeypatch):
    conv = next(iter(j.indice.values()))
    monkeypatch.setattr(j.contas, "servico", lambda c: "telegram",
                        raising=False)
    conv.trancada = False
    j._trancar_conversa(conv)
    assert not conv.trancada


def test_atalho_do_som_com_microfone_grava_os_dois(j, monkeypatch, tmp_path):
    from aurora_social.midia.gravador import SOM_E_MICROFONE
    _preparar_gravacao_rapida(j, monkeypatch, tmp_path)
    assert "gravar_som_mic" in j.atalhos.acoes
    assert j.atalhos.efetivo("gravar_som_mic") == "Ctrl+Shift+B"
    j._gravar_rapido(SOM_E_MICROFONE)
    assert GravadorFalso.criados[0].origem == SOM_E_MICROFONE
    j._gravar_rapido(SOM_E_MICROFONE)                 # o mesmo atalho: envia
    assert j._gravacao_rapida is None
    pedido = [p for p in j.contas.p.pedidos if p[0] == "arquivo"][-1]
    assert pedido[2] == m.VOZ


def test_atalho_do_som_com_microfone_avisa_se_nao_ha_microfone(
        j, monkeypatch, tmp_path):
    from aurora_social.midia.gravador import SOM_E_MICROFONE
    _preparar_gravacao_rapida(j, monkeypatch, tmp_path)
    GravadorFalso.microfone_disponivel = False
    try:
        ditas = []
        j.fala.falar = lambda t, interromper=False: ditas.append(t)
        j._gravar_rapido(SOM_E_MICROFONE)
    finally:
        GravadorFalso.microfone_disponivel = True
    assert any("Não achei um microfone" in t for t in ditas)
    j._terminar_gravacao_rapida(enviar=False)


class _DialogoDeAtualizacao:
    """A janela de versao nova de mentira: devolve o que a pessoa escolheu."""
    abertas = 0
    escolha = "nao"

    def __init__(self, pai, lanc, atual, pode, pasta, fala=None):
        type(self).abertas += 1
        self.escolha = type(self).escolha

    def ShowModal(self):
        return 1

    def Destroy(self):
        pass


def _oferecer_atualizacao(j, monkeypatch, manual, nao_avisar=None):
    """Mostra a versao nova; `nao_avisar` e o que a pessoa escolhe na pergunta
    que vem depois do Nao (True: "Nao me avise mais sobre essa versao";
    False: "Talvez mais tarde"). Devolve as versoes perguntadas."""
    import aurora_social.interface.atualizacao as janela_atualizacao
    monkeypatch.setattr(janela_atualizacao, "DialogoAtualizacao",
                        _DialogoDeAtualizacao)
    perguntadas = []

    def pergunta(pai, versao):
        perguntadas.append(versao)
        return bool(nao_avisar)
    monkeypatch.setattr(janela_atualizacao, "perguntar_nao_avisar", pergunta)
    lanc = jm.atualizacao.Lancamento("2099.1.1.0", "", "p", False)
    j._resultado_atualizacao(lanc, "", manual)
    return perguntadas


def test_atualizacao_talvez_mais_tarde_avisa_de_novo_ao_abrir(j, monkeypatch):
    _DialogoDeAtualizacao.abertas = 0
    _DialogoDeAtualizacao.escolha = "nao"
    assert _oferecer_atualizacao(j, monkeypatch, False,
                                 nao_avisar=False) == ["2099.1.1.0"]
    assert not j.cfg.get("atualizacao_ignorada")
    _oferecer_atualizacao(j, monkeypatch, False, nao_avisar=False)  # abriu
    assert _DialogoDeAtualizacao.abertas == 2


def test_atualizacao_nao_me_avise_mais_para_de_avisar_dessa_versao(
        j, monkeypatch):
    _DialogoDeAtualizacao.abertas = 0
    _DialogoDeAtualizacao.escolha = "nao"
    _oferecer_atualizacao(j, monkeypatch, False, nao_avisar=True)
    assert j.cfg.get("atualizacao_ignorada") == "2099.1.1.0"
    perguntadas = _oferecer_atualizacao(j, monkeypatch, False, nao_avisar=True)
    assert _DialogoDeAtualizacao.abertas == 1 and perguntadas == []  # calado
    # pedindo pela mao, a janela abre; "talvez mais tarde" volta a avisar
    _oferecer_atualizacao(j, monkeypatch, True, nao_avisar=False)
    assert _DialogoDeAtualizacao.abertas == 2
    assert not j.cfg.get("atualizacao_ignorada")
    _oferecer_atualizacao(j, monkeypatch, False, nao_avisar=False)
    assert _DialogoDeAtualizacao.abertas == 3


def test_atualizacao_so_pergunta_quando_a_escolha_e_nao(j, monkeypatch):
    _DialogoDeAtualizacao.escolha = "pagina"
    assert _oferecer_atualizacao(j, monkeypatch, False) == []
    _DialogoDeAtualizacao.escolha = "nao"


def test_slot_de_atalho_dos_dispositivos_de_som_nasce_sem_atalho(j):
    assert "dispositivos_som" in j.atalhos.acoes
    assert j.atalhos.efetivo("dispositivos_som") == ""
    j._aplicar_opcao("atalhos", {"dispositivos_som": "Ctrl+Alt+D"})
    assert j.itens["dispositivos_som"].rotulo.endswith("	Ctrl+Alt+D")


def test_escolher_dispositivos_guarda_e_vale_para_tocar_e_gravar(
        j, monkeypatch):
    from aurora_social.midia import dispositivos
    monkeypatch.setattr(
        jm.ui_dispositivos, "escolher",
        lambda pai, mic, saida, aviso: ("Fone (USB)", "Alto-falantes",
                                        "Caixa (Bluetooth)"))
    ditas = []
    j.fala.falar = lambda t, interromper=False: ditas.append(t)
    try:
        j._escolher_dispositivos()
        assert j.cfg.get("chamada_microfone") == "Fone (USB)"
        assert j.cfg.get("chamada_saida") == "Alto-falantes"
        assert dispositivos.microfone() == "Fone (USB)"
        assert dispositivos.saida() == "Alto-falantes"
        assert j.cfg.get("notificacao_saida") == "Caixa (Bluetooth)"
        assert dispositivos.notificacao() == "Caixa (Bluetooth)"
        assert any("Alto-falantes" in t and "Caixa (Bluetooth)" in t
                   for t in ditas)
    finally:
        dispositivos.definir("", "", "")


def test_escolher_dispositivos_cancelado_nao_muda_nada(j, monkeypatch):
    from aurora_social.midia import dispositivos
    monkeypatch.setattr(jm.ui_dispositivos, "escolher",
                        lambda pai, mic, saida, aviso: None)
    j._escolher_dispositivos()
    assert j.cfg.get("chamada_microfone") == ""
    assert dispositivos.microfone() == ""


class CharDigitado(Tecla):
    def __init__(self, lista, letra, ctrl=False):
        super().__init__(ord(letra), ctrl=ctrl)
        self.lista = lista

    def GetEventObject(self):
        return self.lista

    def GetUnicodeKey(self):
        return self.codigo


def test_digitar_na_lista_pula_pelo_padrao(j):
    assert jm.lista_msg_nucleo.digitar(j.cfg.get("lista_mensagens")) == "pular"
    j.atual = ("t1", "c1")
    e = CharDigitado(j.lista_msgs, "a")
    j._digitou_na_lista(e)
    assert e.pulou                      # segue para a lista do Windows
    assert j.caixa.GetValue() == ""


def test_digitar_na_lista_de_mensagens_vai_para_a_caixa(j):
    j.cfg.set("lista_mensagens", {"digitar": "campo"})
    j.cfg.set("lista_conversas", {"digitar": "campo"})
    j.atual = ("t1", "c1")
    e = CharDigitado(j.lista_msgs, "o")
    j._digitou_na_lista(e)
    assert not e.pulou
    assert wx_falso._foco[0] is j.caixa
    assert j.caixa.GetValue() == "o"


def test_digitar_na_lista_de_conversas_vai_para_a_busca(j):
    j.cfg.set("lista_mensagens", {"digitar": "campo"})
    j.cfg.set("lista_conversas", {"digitar": "campo"})
    e = CharDigitado(j.lista_conv, "m")
    j._digitou_na_lista(e)
    assert not e.pulou
    assert wx_falso._foco[0] is j.campo_busca
    assert j.campo_busca.GetValue() == "m"


def test_digitar_na_lista_sem_conversa_aberta_ou_com_control_continua_pulando(
        j):
    j.cfg.set("lista_mensagens", {"digitar": "campo"})
    j.cfg.set("lista_conversas", {"digitar": "campo"})
    j.atual = None
    e = CharDigitado(j.lista_msgs, "a")
    j._digitou_na_lista(e)
    assert e.pulou
    j.atual = ("t1", "c1")
    e = CharDigitado(j.lista_msgs, "a", ctrl=True)
    j._digitou_na_lista(e)
    assert e.pulou


# --------------------------------------- IA: redigir, resumir e corrigir
class CofreFalso:
    def tem(self, p):
        return True

    def obter(self, p):
        return "CHAVE"


@pytest.fixture
def ia_texto(j, monkeypatch):
    """Janela com um provedor de texto ligado e a rede trocada por um
    resultado na hora."""
    from aurora_social.nucleo.ia import servico as servico_ia
    j.cofre_ia = CofreFalso()
    j.cfg.set("ia_ordem", {"texto": ["gemini"], "traducao": ["gemini"]})
    j.cfg.set("ia_consentimento_texto", ["gemini"])
    chamadas = []

    j.ia_extras = []

    def falso(operacao, texto, ordem, chave_de, modelos, contexto="",
              enviar=None, tom="natural", destino="Brazilian Portuguese"):
        chamadas.append((operacao, texto, contexto))
        j.ia_extras.append((tom, destino))
        return servico_ia.Resultado("RESPOSTA", "Google Gemini", "m")

    monkeypatch.setattr(servico_ia, "executar_texto_em_ordem", falso)
    monkeypatch.setattr(jm.wx, "CallAfter", lambda f, *a: f(*a),
                        raising=False)

    class Linha:
        def __init__(self, alvo):
            self.alvo = alvo

        def start(self):
            self.alvo()
    monkeypatch.setattr(
        jm.threading, "Thread",
        lambda target=None, args=(), **k: Linha(lambda: target(*args)))
    monkeypatch.setattr(jm, "bipe", lambda *a, **k: None)
    j.ditas = []
    j.fala.falar = lambda t, interromper=False: j.ditas.append(t)
    return chamadas


def test_corrigir_troca_o_texto_da_caixa(j, ia_texto):
    j.caixa.SetValue("ola tudo bem")
    j._ia_corrigir()
    assert ia_texto[0][:2] == ("corrigir", "ola tudo bem")
    assert j.caixa.GetValue() == "RESPOSTA"
    assert any("Texto corrigido" in t for t in j.ditas)


def test_corrigir_nao_troca_se_a_pessoa_mexeu_na_caixa(j, ia_texto,
                                                         monkeypatch):
    j.caixa.SetValue("ola")
    mostrados = []
    monkeypatch.setattr(jm.dialogos, "mostrar_texto",
                        lambda *a, **k: mostrados.append(a))
    from aurora_social.nucleo.ia import servico as servico_ia

    def mexe(operacao, texto, *a, **k):
        j.caixa.SetValue("ola, e mais coisa")
        return servico_ia.Resultado("Olá", "Google Gemini", "m")
    monkeypatch.setattr(servico_ia, "executar_texto_em_ordem", mexe)
    j._ia_corrigir()
    assert j.caixa.GetValue() == "ola, e mais coisa" and mostrados


def test_ia_de_texto_sem_texto_ou_sem_provedor_avisa(j, monkeypatch):
    ditas = []
    j.fala.falar = lambda t, interromper=False: ditas.append(t)
    j.caixa.SetValue("")
    j._ia_corrigir()
    assert any("Não há texto" in t for t in ditas)
    abertas = []
    monkeypatch.setattr(j, "_configuracoes", lambda c: abertas.append(c))
    j.caixa.SetValue("oi")
    j._ia_corrigir()
    assert abertas == ["Inteligência artificial"]


def test_ia_de_texto_pede_consentimento_uma_vez(j, ia_texto, monkeypatch):
    j.cfg.set("ia_consentimento_texto", [])
    respostas = []
    monkeypatch.setattr(jm.wx, "MessageBox",
                        lambda *a, **k: respostas.append(a) or jm.wx.NO,
                        raising=False)
    j.caixa.SetValue("oi")
    j._ia_corrigir()
    assert respostas and not ia_texto          # recusou: nada foi enviado
    monkeypatch.setattr(jm.wx, "MessageBox",
                        lambda *a, **k: jm.wx.YES, raising=False)
    j._ia_corrigir()
    assert ia_texto and j.cfg.get("ia_consentimento_texto") == ["gemini"]


def test_redigir_manda_o_final_da_conversa_como_contexto(j, ia_texto):
    j.indice[("t1", "c1")] = conv("c1", "Ana")
    j.atual = ("t1", "c1")
    j.cache[j.atual] = [
        m.Mensagem("t1", "c1", "1", autor="Ana", texto="vai à festa?",
                   data=AGORA)]
    j.caixa.SetValue("diga que sim e pergunte a hora")
    j._ia_redigir()
    operacao, texto, contexto = ia_texto[0]
    assert operacao == "redigir" and "vai à festa?" in contexto
    assert j.caixa.GetValue() == "RESPOSTA"      # rascunho: nao envia
    assert not [p for p in j.contas.p.pedidos if p[0] == "texto"]


def test_resumir_mensagem_abre_o_resumo_numa_janela(j, ia_texto, monkeypatch):
    j.indice[("t1", "c1")] = conv("c1", "Ana")
    j.atual = ("t1", "c1")
    x = m.Mensagem("t1", "c1", "1", autor="Ana", texto="um textão",
                   data=AGORA)
    monkeypatch.setattr(j, "_mensagem_selecionada", lambda: x)
    mostrados = []
    monkeypatch.setattr(jm.dialogos, "mostrar_texto",
                        lambda *a, **k: mostrados.append(a))
    j._ia_resumir_mensagem()
    assert ia_texto[0][:2] == ("resumir_mensagem", "um textão")
    assert mostrados[0][2] == "RESPOSTA"


def test_resumir_conversa_manda_as_linhas_da_conversa(j, ia_texto,
                                                       monkeypatch):
    j.indice[("t1", "c1")] = conv("c1", "Ana")
    j.atual = ("t1", "c1")
    j.cache[j.atual] = [
        m.Mensagem("t1", "c1", "1", autor="Ana", texto="oi", data=AGORA),
        m.Mensagem("t1", "c1", "2", minha=True, texto="tudo bem?",
                   data=AGORA)]
    monkeypatch.setattr(jm.dialogos, "mostrar_texto", lambda *a, **k: None)
    j._ia_resumir_conversa()
    operacao, texto, _ = ia_texto[0]
    assert operacao == "resumir_conversa"
    assert "Ana: oi" in texto and "Você: tudo bem?" in texto


def test_slots_de_atalho_da_ia_de_texto_nascem_sem_atalho(j):
    for chave in ("ia_corrigir", "ia_redigir", "ia_resumir_msg",
                  "ia_resumir_conv"):
        assert chave in j.atalhos.acoes, chave
        assert j.atalhos.efetivo(chave) == ""


def test_redigir_usa_o_tom_da_opcao_e_o_da_escolha(j, ia_texto, monkeypatch):
    j.cfg.set("ia_tom", "formal")
    j.caixa.SetValue("peça desculpas")
    j._ia_redigir()
    assert j.ia_extras[-1][0] == "formal"
    monkeypatch.setattr(j, "_escolher_da_lista",
                        lambda *a: "descontraido")
    j.caixa.SetValue("peça desculpas")
    j._ia_redigir(escolher_tom=True)
    assert j.ia_extras[-1][0] == "descontraido"
    assert j.cfg.get("ia_tom") == "formal"       # a opção não muda
    monkeypatch.setattr(j, "_escolher_da_lista", lambda *a: None)
    j.caixa.SetValue("peça desculpas")
    antes = len(ia_texto)
    j._ia_redigir(escolher_tom=True)
    assert len(ia_texto) == antes                # cancelou: nada enviado


def test_traduzir_o_texto_digitado_lembra_o_idioma(j, ia_texto, monkeypatch):
    monkeypatch.setattr(j, "_escolher_da_lista", lambda *a: "Spanish")
    j.caixa.SetValue("bom dia")
    j._ia_traduzir_caixa()
    assert ia_texto[-1][:2] == ("traduzir", "bom dia")
    assert j.ia_extras[-1][1] == "Spanish"
    assert j.caixa.GetValue() == "RESPOSTA"
    assert j.cfg.get("ia_idioma_traducao") == "Spanish"


def test_traduzir_a_mensagem_selecionada_abre_a_traducao(j, ia_texto,
                                                         monkeypatch):
    x = m.Mensagem("t1", "c1", "1", autor="Ana", texto="hello", data=AGORA)
    monkeypatch.setattr(j, "_mensagem_selecionada", lambda: x)
    monkeypatch.setattr(j, "_escolher_da_lista", lambda *a: "French")
    mostrados = []
    monkeypatch.setattr(jm.dialogos, "mostrar_texto",
                        lambda *a, **k: mostrados.append(a))
    j._ia_traduzir_mensagem()
    assert ia_texto[-1][:2] == ("traduzir", "hello")
    assert j.ia_extras[-1][1] == "French" and mostrados[0][2] == "RESPOSTA"


def test_resumir_nao_lidas_so_manda_as_nao_lidas(j, ia_texto, monkeypatch):
    j.indice[("t1", "c1")] = conv("c1", "Ana")
    j.atual = ("t1", "c1")
    j.marcador_n = 2
    j.cache[j.atual] = [
        m.Mensagem("t1", "c1", str(i), autor="Ana", texto="msg%d" % i,
                   data=AGORA) for i in range(5)]
    monkeypatch.setattr(jm.dialogos, "mostrar_texto", lambda *a, **k: None)
    j._ia_resumir_nao_lidas()
    texto = ia_texto[-1][1]
    assert "msg4" in texto and "msg3" in texto and "msg2" not in texto
    j.marcador_n = 0
    j.indice[j.atual].nao_lidas = 0
    antes = len(ia_texto)
    j._ia_resumir_nao_lidas()
    assert len(ia_texto) == antes
    assert any("Não há mensagens não lidas" in t for t in j.ditas)


def test_slots_novos_da_ia_de_texto(j):
    for chave in ("ia_redigir_tom", "ia_traduzir", "ia_traduzir_msg",
                  "ia_resumir_nao_lidas"):
        assert chave in j.atalhos.acoes and j.atalhos.efetivo(chave) == ""


def test_entrar_em_grupo_por_link_segue_o_caminho_do_botao(j, monkeypatch):
    j.contas.p.ENTRA_POR_LINK = True
    j.estados["t1"] = ev.CONECTADA
    ditas = []
    j.fala.falar = lambda t, interromper=False: ditas.append(t)
    entradas = []
    monkeypatch.setattr(j, "_entrar_no_grupo", lambda x, acao, prov:
                        entradas.append((x, acao, prov)))
    digitado = ["https://chat.whatsapp.com/AbCdEfGhIjKl"]

    class Pergunta:
        def __init__(self, *a, **k):
            pass

        def ShowModal(self):
            return jm.wx.ID_OK

        def GetValue(self):
            return digitado[0]

        def Destroy(self):
            pass
    monkeypatch.setattr(jm.wx, "TextEntryDialog", Pergunta, raising=False)
    j._entrar_por_link()
    assert entradas == [(None, {"codigo": "AbCdEfGhIjKl"}, j.contas.p)]
    digitado[0] = "isso nao e um convite"
    j._entrar_por_link()
    assert len(entradas) == 1
    assert "não parece um link" in ditas[-1]
    # conta que nao entra por link: avisa e nem pergunta
    j.contas.p.ENTRA_POR_LINK = False
    j._entrar_por_link()
    assert ditas[-1] == "Nenhuma conta conectada entra em grupos por link."


# ------------------------------------------------- marcar a conversa como lida
def _conversas_com_nao_lidas(j):
    a, b = conv("c1", "Zelda", nao_lidas=3), conv("c2", "Bia", nao_lidas=0)
    j.indice[a.chave], j.indice[b.chave] = a, b
    j._ordenar()
    j._preencher_conversas()
    return a, b


def test_marcar_conversa_como_lida_sem_abrir(j):
    a, _ = _conversas_com_nao_lidas(j)
    j._marcar_conversa_lida(a)
    assert a.nao_lidas == 0 and j.atual is None
    assert ("lida", "c1") in j.contas.p.pedidos
    assert not any("Zelda" in t and "não lida" in t for t in j.lista_conv.itens)


def test_marcar_como_lida_quando_nao_ha_nao_lidas_so_avisa(j):
    _, b = _conversas_com_nao_lidas(j)
    ditas = []
    j.fala.falar = lambda t, interromper=False: ditas.append(t)
    j._marcar_conversa_lida(b)
    assert ("lida", "c2") not in j.contas.p.pedidos
    assert any("não tem mensagens não lidas" in t for t in ditas)


def test_menu_de_contexto_da_conversa_tem_marcar_como_lida(j):
    a, _ = _conversas_com_nao_lidas(j)
    rotulos = [r for r, _ in j._opcoes_da_conversa(a)]
    assert "Marcar como lida" in rotulos
    assert rotulos.index("Marcar como lida") < rotulos.index("Arquivar")


def test_slot_de_atalho_de_marcar_como_lida_nasce_sem_atalho(j):
    assert "marcar_lida" in j.atalhos.acoes
    assert j.atalhos.efetivo("marcar_lida") == ""
    j._aplicar_opcao("atalhos", {"marcar_lida": "Ctrl+Alt+L"})
    assert j.itens["marcar_lida"].rotulo.endswith("	Ctrl+Alt+L")


def test_selecao_em_massa_marca_como_lidas(j):
    a, b = _conversas_com_nao_lidas(j)
    c = conv("c3", "Caio", nao_lidas=2)
    j.indice[c.chave] = c
    j._ordenar()
    j._preencher_conversas()
    j.marc_conv = {a.chave, b.chave, c.chave}
    j.modo_conv = True
    rotulos = [r for r, _ in j._opcoes_em_massa_conv()]
    assert "Marcar 3 conversas como lidas" in rotulos
    j._massa_conversas("lidas")
    assert a.nao_lidas == 0 and c.nao_lidas == 0
    assert {("lida", "c1"), ("lida", "c3")} <= set(j.contas.p.pedidos)
    assert ("lida", "c2") not in j.contas.p.pedidos


def test_menu_ajuda_abre_a_pagina_do_projeto_e_o_feedback(j, monkeypatch):
    from aurora_social import PAGINA_DO_PROJETO
    abertos = []
    monkeypatch.setattr(jm.webbrowser, "open", lambda url: abertos.append(url) or True)
    assert "pagina_projeto" in j.itens and "feedback" in j.itens
    assert j.atalhos.efetivo("pagina_projeto") == ""        # slots sem atalho
    assert j.atalhos.efetivo("feedback") == ""
    j._abrir_na_internet(PAGINA_DO_PROJETO)
    assert abertos == [PAGINA_DO_PROJETO]
    assert "Página do projeto" in j.itens["pagina_projeto"].rotulo
    assert "Feedback" in j.itens["feedback"].rotulo


def test_sem_navegador_o_endereco_e_mostrado(j, monkeypatch):
    avisos = []
    monkeypatch.setattr(jm.webbrowser, "open", lambda url: False)
    monkeypatch.setattr(jm.wx, "MessageBox",
                        lambda texto, *a, **k: avisos.append(texto),
                        raising=False)
    j._abrir_na_internet("https://exemplo.test/")
    assert avisos and "https://exemplo.test/" in avisos[0]


def test_reacoes_as_minhas_mensagens_entram_na_linha_da_conversa(j):
    j._aplicar_opcao("lista_conversas", {
        "ordem": ["nome", "servico", "nao_lidas", "previa", "reacoes",
                  "quem_reagiu"],
        "ocultos": ["servico", "nao_lidas", "previa", "quem_reagiu"]})
    minha = msg("7", "oi", minha=True, data=AGORA)
    j.b.publicar(ev.MensagemAtualizada("t1", "10", minha, "reacao", "Ana",
                                       "👍"))
    assert j.lista_conv.itens[0] == "Ana, 1 reação nova à sua mensagem"
    j.b.publicar(ev.MensagemAtualizada("t1", "10", minha, "reacao", "Bia",
                                       "❤"))
    assert j.lista_conv.itens[0] == "Ana, 2 reações novas às suas mensagens"
    # a minha propria reacao e a de quem tirou nao contam
    j.b.publicar(ev.MensagemAtualizada("t1", "10", minha, "reacao", "Você",
                                       "👍"))
    j.b.publicar(ev.MensagemAtualizada("t1", "10", minha, "reacao", "Ana",
                                       ""))
    assert j.reacoes_novas[("t1", "10")] == 2
    j._abrir_conversa(j.indice[("t1", "10")])      # ver a conversa zera
    assert ("t1", "10") not in j.reacoes_novas


def test_quem_reagiu_entra_na_linha_e_zera_ao_abrir(j):
    j._aplicar_opcao("lista_conversas", {
        "ordem": ["nome", "servico", "nao_lidas", "previa", "reacoes",
                  "quem_reagiu"],
        "ocultos": ["servico", "nao_lidas", "previa", "reacoes"]})
    minha = msg("7", "oi", minha=True, data=AGORA)
    j.b.publicar(ev.MensagemAtualizada("t1", "10", minha, "reacao", "Ana",
                                       "👍"))
    assert j.lista_conv.itens[0] == "Ana, Ana reagiu com 👍"
    j.b.publicar(ev.MensagemAtualizada("t1", "10", minha, "reacao", "Ana",
                                       "❤"))                 # mudou de emoji
    j.b.publicar(ev.MensagemAtualizada("t1", "10", minha, "reacao", "Bia",
                                       "😂"))
    assert j.lista_conv.itens[0] == "Ana, Ana (❤) e Bia (😂) reagiram"
    j._abrir_conversa(j.indice[("t1", "10")])
    assert ("t1", "10") not in j.quem_reagiu


def test_voz_apagada_pelo_autor_nao_toca(jm_midia, monkeypatch):
    j = jm_midia
    MotorFalso.criados = []
    monkeypatch.setattr(jm, "Reprodutor", MotorFalso)
    apagada = voz("5")
    m.atualizar_extras(apagada, apagada=True)
    j.b.publicar(ev.MensagensCarregadas("t1", "10", [apagada]))
    j.midias.prontas[("t1", "10", "5")] = "/p/5.ogg"      # ainda no disco
    ditas = []
    j.fala.falar = lambda t, interromper=False: ditas.append(t)
    selecionar(j, "5")
    j._char_hook(Tecla(wx_falso.WXK_RETURN))
    j._abrir_midia(x=apagada)                  # Control O tambem
    assert not MotorFalso.criados and j.abertas == []
    assert "Esta mensagem foi apagada pelo autor." in ditas
    assert j._genero_ia(apagada) == ""         # nem transcrever


def test_apagar_para_todos_para_o_audio_e_tira_o_arquivo(jm_midia,
                                                        monkeypatch):
    j = jm_midia
    MotorFalso.criados = []
    monkeypatch.setattr(jm, "Reprodutor", MotorFalso)
    monkeypatch.setattr(jm.wx, "CallLater", lambda *a, **k: None,
                        raising=False)
    j.b.publicar(ev.MensagensCarregadas("t1", "10", [voz("5")]))
    j.midias.prontas[("t1", "10", "5")] = "/p/5.ogg"
    selecionar(j, "5")
    j._char_hook(Tecla(wx_falso.WXK_RETURN))
    assert MotorFalso.criados[0].tocando
    tiradas = []
    monkeypatch.setattr(jm.limpeza, "apagar_midia_da_mensagem",
                        lambda banco, *chave: tiradas.append(chave))
    apagada = voz("5")
    m.atualizar_extras(apagada, apagada=True)
    j.b.publicar(ev.MensagemAtualizada("t1", "10", apagada, "apagada"))
    assert MotorFalso.criados[0].fechado and j.audio is None
    assert tiradas == [("t1", "10", "5")]


def test_botao_limpar_a_conversa_abre_a_limpeza_so_dela(j, monkeypatch):
    from aurora_social.interface import limpeza as ui_limpeza
    c = _controle(j, "privada", {})
    assert ("&Limpar a conversa...", c.limpar) in [
        (r, f) for r, f in c._botoes()] or any(
        r == "&Limpar a conversa..." for r, _ in c._botoes())
    abertas = []

    class Falsa:
        def __init__(self, pai, banco, contas, conversas, falar, ao_limpar,
                     so_a_conversa=None, no_celular=None):
            abertas.append(so_a_conversa)
            self.ao_limpar = ao_limpar

        def ShowModal(self):
            from aurora_social.nucleo import limpeza as nl
            self.ao_limpar(nl.Selecao(nl.MIDIAS))

        def Destroy(self):
            pass
    monkeypatch.setattr(ui_limpeza, "DialogoLimpeza", Falsa)
    atualizou = []
    c._atualizar = lambda: atualizou.append(True)
    c.limpar()
    assert abertas == [(c.conv.conta_id, c.conv.id, c.conv.nome)]
    assert atualizou == [True]            # algo saiu: refaz os detalhes


def test_encaminhar_mostra_grupo_sem_conversa_e_cria_a_conversa_de_grupo(
        j, monkeypatch):
    from aurora_social.interface import encaminhar as je
    _abrir_com_caixa(j)
    j.contas.p.grupos = [("g9@g.us", "Grupo novo")]
    vistos = {}

    class Dialogo:
        def __init__(self, pai, destinos, rotulo_de, resumo, categorias=None, **k):
            vistos["destinos"] = destinos
            vistos["categorias"] = categorias

        def ShowModal(self):
            return jm.wx.ID_OK

        def escolhidos(self):
            return [("t1", "g9@g.us", "Grupo novo", "grupo")]

        def Destroy(self):
            pass
    monkeypatch.setattr(je, "DialogoEncaminhar", Dialogo)
    j._encaminhar()
    assert ("t1", "g9@g.us", "Grupo novo", "grupo") in vistos["destinos"]
    assert "grupos" in vistos["categorias"][("t1", "g9@g.us")]
    assert j.indice[("t1", "g9@g.us")].tipo == "grupo"
    assert ("enviar", "g9@g.us", "oi", "") in j.contas.p.pedidos


def test_nova_mensagem_escolhe_grupo_sem_conversa_e_abre_como_grupo(
        j, monkeypatch):
    from aurora_social.interface import contatos
    j.contas.p.grupos = [("g9@g.us", "Grupo novo")]
    achados = {}

    def dialogo(pai, contas, buscar, **k):
        achados["lista"] = buscar("t1", "novo", "grupos")
        achados["tudo"] = buscar("t1", "", "tudo")
        return "t1", "", ("g9@g.us", "Grupo novo")
    monkeypatch.setattr(contatos, "dialogo_nova_mensagem", dialogo)
    j._nova_mensagem()
    assert achados["lista"] == [("g9@g.us", "Grupo novo", "grupo")]
    assert ("g9@g.us", "Grupo novo", "grupo") in achados["tudo"]
    assert j.atual == ("t1", "g9@g.us")
    assert j.indice[("t1", "g9@g.us")].tipo == "grupo"


# ---------------------------------------------------------------- video
def com_video(chamadas):
    p = chamadas.p
    p.suporta_video = True
    p.cameras = lambda: ["Câmera A", "Câmera B"]
    p.destino = []
    p.definir_destino_video = lambda f: p.destino.append(f)
    for nome in ("ligar_camera", "desligar_camera"):
        setattr(p, nome, lambda *a, _n=nome: p.comandos.append((_n,) + a))
    p.ligar = lambda *a, **k: p.comandos.append(("ligar", a, k))
    p.atender_chamada = lambda *a, **k: p.comandos.append(("atender", a, k))
    return p


def test_ligar_com_video_pede_video_com_a_camera_escolhida(chamadas):
    j = chamadas.j
    p = com_video(chamadas)
    j.cfg.set("chamada_camera", "Câmera B")
    j.atual = ("t1", "10")
    j._ligar(video=True)
    assert p.comandos == [("ligar", ("10", "", ""),
                           {"video": True, "camera": "Câmera B"})]
    assert p.destino                           # recebe os quadros do outro


def test_ligar_com_video_sem_suporte_avisa(chamadas):
    j = chamadas.j
    j.atual = ("t1", "10")
    j._ligar(video=True)
    assert any("não faz chamadas de vídeo" in f for f in chamadas.falas)
    assert chamadas.p.comandos == []


def test_atender_chamada_de_video_comeca_sem_camera(chamadas):
    j = chamadas.j
    p = com_video(chamadas)
    j.b.publicar(ev.EstadoChamada("t1", "10", "tocando", "Ana", True,
                                  video=True, suporta_video=True))
    j._atender_chamada()
    assert p.comandos == [("atender", ("10", "", ""), {"camera": None})]


def test_atender_chamada_de_video_com_a_opcao_liga_a_camera(chamadas):
    j = chamadas.j
    p = com_video(chamadas)
    j.cfg.set("video_camera_ao_atender", True)
    j.cfg.set("chamada_camera", "Câmera A")
    j.b.publicar(ev.EstadoChamada("t1", "10", "tocando", "Ana", True,
                                  video=True, suporta_video=True))
    j._atender_chamada()
    assert p.comandos == [("atender", ("10", "", ""),
                           {"camera": "Câmera A"})]


def test_botao_da_camera_liga_e_desliga(chamadas):
    j = chamadas.j
    p = com_video(chamadas)
    j.b.publicar(ev.EstadoChamada("t1", "10", "em chamada", "Ana", False,
                                  video=True, suporta_video=True))
    j._alternar_camera()
    j.b.publicar(ev.EstadoChamada("t1", "10", "em chamada", "Ana", False,
                                  video=True, camera=True,
                                  suporta_video=True))
    j._alternar_camera()
    assert p.comandos == [("ligar_camera", "10", ""),
                          ("desligar_camera", "10")]


def test_video_que_muda_e_falado_sem_repetir_o_estado(chamadas):
    j = chamadas.j
    com_video(chamadas)
    j.b.publicar(ev.EstadoChamada("t1", "10", "em chamada", "Ana", False,
                                  suporta_video=True))
    chamadas.falas.clear()
    j.b.publicar(ev.EstadoChamada("t1", "10", "em chamada", "Ana", False,
                                  video=True, video_remoto=True,
                                  suporta_video=True))
    assert chamadas.falas == [
        "A chamada passou para vídeo. Ana ligou a câmera."]


def test_quadro_de_video_vai_para_a_janela_da_chamada(chamadas, monkeypatch):
    j = chamadas.j
    com_video(chamadas)
    vistos = []
    j.b.publicar(ev.EstadoChamada("t1", "10", "em chamada", "Ana", False,
                                  video=True, suporta_video=True))
    j.dlg_chamada.mostrar_quadro = lambda *a: vistos.append(a)
    monkeypatch.setattr(jm.wx, "CallAfter", lambda f, *a: f(*a))
    j._ao_quadro_de_video("10", 2, 1, b"\0" * 6)
    j._ao_quadro_de_video("10", 2, 1, b"\1" * 6)
    assert vistos == [(2, 1, b"\0" * 6), (2, 1, b"\1" * 6)]


# ---------------------------------------------------- busca por criterios
class DialogoBuscaFalso:
    vistos = []

    def __init__(self, pai, banco, contas, liberadas, anteriores, falar=None):
        self.contas, self.liberadas, self.anteriores = (
            contas, liberadas, anteriores)
        self.criterios = None
        self.escolhido = None
        self.resultado = None
        DialogoBuscaFalso.vistos.append(self)

    def buscar(self):
        self.buscou = True

    def ShowModal(self):
        return jm.wx.ID_OK if self.escolhido is not None else jm.wx.ID_CANCEL

    def Destroy(self):
        pass


def test_botao_de_busca_por_criterios_fica_entre_a_busca_e_o_sair(j):
    assert j.botao_busca.GetLabel().startswith("Busca por critérios")
    nomes = [n for _, n, _, _ in j._controles_atalho]
    assert nomes.index("Busca por critérios") == nomes.index("Sair") - 1
    assert "busca_criterios" in j.itens


def test_busca_por_criterios_abre_a_janela_com_as_contas(j, monkeypatch):
    DialogoBuscaFalso.vistos = []
    monkeypatch.setattr(jm, "DialogoBusca", DialogoBuscaFalso)
    j._busca_por_criterios()
    d = DialogoBuscaFalso.vistos[0]
    assert d.liberadas is False and d.anteriores is None
    assert [c[0] for c in d.contas] == [x["id"] for x in j.cfg.contas()]


def test_resultado_escolhido_abre_a_conversa_na_mensagem(j, monkeypatch):
    from aurora_social.nucleo import busca as nb
    vistos = []
    monkeypatch.setattr(j, "_ver_na_conversa", lambda x: vistos.append(x))

    class Escolhe(DialogoBuscaFalso):
        def __init__(self, *a, **k):
            super().__init__(*a, **k)
            self.escolhido = nb.Achado(m.Mensagem("t1", "10", "5"), None, "")
            self.criterios = nb.Criterios(termo="oi")
    monkeypatch.setattr(jm, "DialogoBusca", Escolhe)
    j._busca_por_criterios()
    assert [x.id for x in vistos] == ["5"]
    assert j._ultima_busca.termo == "oi"            # a proxima abre com ele
    DialogoBuscaFalso.vistos = []
    monkeypatch.setattr(jm, "DialogoBusca", DialogoBuscaFalso)
    j._busca_por_criterios()
    assert DialogoBuscaFalso.vistos[0].anteriores.termo == "oi"


def test_windows_encerrando_nao_esconde_nem_pergunta_nem_espera_demais(
        j, monkeypatch):
    from aurora_social.interface import bandeja
    monkeypatch.setattr(bandeja, "criar", lambda janela: BandejaFalsa())
    j._aplicar_opcao("segundo_plano", True)
    j.Hide = lambda: None
    j.Destroy = lambda: None
    parou = []
    j.contas.parar_todos = lambda: parou.append(True)
    j.marcar_windows_encerrando()
    assert j.windows_encerrando()
    evento = EventoDeFechar()          # o pedido de consulta pode ser vetado
    j._ao_fechar(evento)
    assert not evento.vetado and parou == [True]


def test_aviso_do_windows_vale_por_pouco_tempo(j, monkeypatch):
    j.marcar_windows_encerrando()
    agora = jm.time.monotonic()
    monkeypatch.setattr(jm.time, "monotonic", lambda: agora + 61)
    assert not j.windows_encerrando()


def test_windows_encerrando_com_chamada_nao_abre_pergunta(chamadas):
    j, ch = chamadas.j, chamadas.ch
    estado(j, ch.CHAMANDO)
    estado(j, ch.EM_CHAMADA)
    parou = []
    j.contas.parar_todos = lambda: parou.append(True)
    j.marcar_windows_encerrando()
    wx_falso.resposta_messagebox[0] = wx_falso.NO
    j._ao_fechar(types.SimpleNamespace(Veto=lambda: parou.append("veto")))
    assert parou == [True]


# ------------------------------- baixar as midias que faltam (detalhes)
class MidiasDeLote:
    def __init__(self, faltam):
        self.faltam, self.lotes = faltam, []

    def faltantes(self, mensagens):
        return self.faltam

    def baixar_lote(self, mensagens, ao_progresso, ao_fim):
        lote = types.SimpleNamespace(
            total=len(mensagens), baixadas=0, indisponiveis=0, canceladas=0,
            cancelar=lambda: None, ao_progresso=ao_progresso, ao_fim=ao_fim)
        self.lotes.append(lote)
        return lote


def test_baixar_faltantes_explica_antes_e_nao_comeca_se_a_pessoa_recusar(j):
    c = _controle(j)
    j.midias = MidiasDeLote([c.mensagens[0]])
    perguntas = []
    original = jm.wx.MessageBox
    jm.wx.MessageBox = lambda texto, *a, **k: perguntas.append(texto) or \
        wx_falso.NO
    try:
        import aurora_social.interface.detalhes as dd
        dd.wx.MessageBox = jm.wx.MessageBox
        c.baixar_faltantes()
    finally:
        jm.wx.MessageBox = original
        dd.wx.MessageBox = original
    assert "1 mídias desta conversa" in perguntas[0]
    assert "não estar mais disponíveis" in perguntas[0]
    assert "servidores do Telegram" in perguntas[0] or \
        "servidores do WhatsApp" in perguntas[0]
    assert j.midias.lotes == []


def test_resumo_do_lote_separa_o_que_nao_voltou():
    import aurora_social.interface.detalhes as dd
    lote = types.SimpleNamespace(baixadas=2, indisponiveis=0, canceladas=0,
                                 fora_do_celular=3, sem_resposta=1)
    texto = dd.resumo_do_lote(lote)
    assert "Baixei 2 mídias." in texto
    assert "3 mídias não estão mais nem no servidor nem no celular." in texto
    assert "1 mídia ficou de fora, porque o celular parou" in texto
    assert "servidores" not in texto


def test_aviso_de_faltantes_diz_de_onde_vem_a_midia():
    import aurora_social.interface.detalhes as dd
    whats = dd._onde_buscar_midias(
        m.Conversa("w1", "1", "A", "whatsapp", "privada"))
    assert "também no celular" in whats
    assert "deixe o WhatsApp aberto e online no celular" in whats
    assert "celular" in dd._onde_buscar_midias(
        m.Conversa("w1", "2", "G", "whatsapp", "grupo"))
    canal = dd._onde_buscar_midias(
        m.Conversa("w1", "3", "C", "whatsapp", "canal"))
    assert "celular" not in canal and "servidores do WhatsApp" in canal
    tele = dd._onde_buscar_midias(
        m.Conversa("t1", "4", "T", "telegram", "privada"))
    assert "celular" not in tele and "servidores do Telegram" in tele


def test_baixar_faltantes_baixa_e_diz_o_resumo(j, monkeypatch):
    import aurora_social.interface.detalhes as dd
    from aurora_social.interface import progresso
    _BarraFalsa.criadas.clear()
    monkeypatch.setattr(progresso, "JanelaDeProgresso", _BarraFalsa)
    c = _controle(j)
    j.midias = MidiasDeLote([c.mensagens[0]])
    ditas = []
    j.fala.falar = lambda t, interromper=False: ditas.append(t)
    original = dd.wx.MessageBox
    dd.wx.MessageBox = lambda *a, **k: wx_falso.YES
    try:
        c.baixar_faltantes()
        lote = j.midias.lotes[0]
        lote.ao_progresso(1, 2)
        barra = _BarraFalsa.criadas[0]
        assert barra.passos == [(50.0, None)]
        lote.baixadas, lote.indisponiveis = 1, 2
        lote.ao_fim(lote)
        assert barra.fechada
    finally:
        dd.wx.MessageBox = original
    assert ditas[-1].startswith("Baixei 1 mídia.")
    assert "2 mídias não estão mais disponíveis" in ditas[-1]
    assert c._lote is None


def test_baixar_faltantes_sem_nada_a_baixar_avisa(j):
    import aurora_social.interface.detalhes as dd
    c = _controle(j)
    j.midias = MidiasDeLote([])
    ditas = []
    j.fala.falar = lambda t, interromper=False: ditas.append(t)
    original = dd.wx.MessageBox
    dd.wx.MessageBox = lambda *a, **k: wx_falso.OK
    try:
        c.baixar_faltantes()
    finally:
        dd.wx.MessageBox = original
    assert "já estão neste computador" in ditas[-1] and j.midias.lotes == []


def test_resumo_do_lote_conta_no_singular_e_no_plural():
    from aurora_social.interface.detalhes import resumo_do_lote
    l = types.SimpleNamespace(baixadas=0, indisponiveis=1, canceladas=1)
    assert resumo_do_lote(l) == (
        "Não baixei nenhuma mídia. 1 mídia não está mais disponível para "
        "download nos servidores do WhatsApp. 1 mídia foi cancelada.")
    l = types.SimpleNamespace(baixadas=3, indisponiveis=0, canceladas=2)
    assert resumo_do_lote(l) == "Baixei 3 mídias. 2 mídias foram canceladas."


def test_detalhes_completam_o_nome_da_conversa_so_com_numero(j):
    c = _controle(j)
    c.prov = types.SimpleNamespace(completar_nome=lambda cid: "Ana Nova")
    chamadas = []

    class Dlg:
        def SetTitle(self, t):
            chamadas.append(t)

        def definir(self, linhas, botoes):
            chamadas.append("definido")
    c.dlg = Dlg()
    ditas = []
    j.fala.falar = lambda t, interromper=False: ditas.append(t)
    c._chegou({}, "Ana Nova")
    assert c.conv.nome == "Ana Nova"
    assert chamadas[0] == "Detalhes da conversa: Ana Nova"
    assert ditas == ["Nome encontrado: Ana Nova. Detalhes carregados."]
    c._chegou({})
    assert ditas[-1] == "Detalhes carregados."


def test_detalhes_mostram_o_recado_ou_avisam_que_o_whatsapp_nao_informou(j):
    c = _controle(j, "privada", {"telefone": "+5551999990000",
                                 "recado": "Ocupado", "recado_consultado": True})
    assert "Recado: Ocupado" in "\n".join(c._linhas())
    c = _controle(j, "privada", {"telefone": "+5551999990000",
                                 "recado_consultado": True})
    texto = "\n".join(c._linhas())
    assert "Recado: o WhatsApp não informou" in texto
    c = _controle(j, "privada", {"telefone": "+5551999990000"})
    assert "Recado" not in "\n".join(c._linhas())


def test_comandos_do_robo_listam_e_enviam(j):
    c = j.indice[("t1", "10")]
    ditas = []
    j.fala.falar = lambda t, interromper=False: ditas.append(t)
    vazio = {"comandos": [], "menu": None, "privacidade": ""}
    j._mostrar_comandos_do_robo(c, vazio)
    assert ditas[-1] == "Esta conversa não tem comandos de robô."
    j._mostrar_comandos_do_robo(c, None)
    assert ditas[-1] == "O serviço não respondeu. Tente de novo."
    vistas = []

    def escolher(titulo, mensagem, escolhas, atual):
        vistas.extend(escolhas)
        return escolhas[1][0]
    j._escolher_da_lista = escolher
    enviados = []
    j._enviar_comando_do_robo = lambda conv, texto: enviados.append(texto)
    j._mostrar_comandos_do_robo(c, dict(
        vazio, comandos=[("/start", "Iniciar"), ("/ajuda", "")],
        menu={"texto": "Abrir", "url": "https://m"}))
    assert [r for _, r in vistas] == [
        "Botão de menu: Abrir (abre no navegador)", "/start: Iniciar",
        "/ajuda"]
    assert enviados == ["/start"]


def test_botao_de_formulario_abre_o_formulario(j):
    x = msg("7", "Clique abaixo")
    abertos = []
    j._abrir_formulario = lambda m_, a, p: abertos.append(a["rotulo"])
    acao = {"tipo": "formulario", "rotulo": "Iniciar atendimento", "id": "1"}
    j._tocar_acao(x, acao)
    assert abertos == ["Iniciar atendimento"]


def test_botoes_de_robo_no_tocar_acao(j):
    x = msg("7", "menu")
    ditas, copiados = [], []
    j.fala.falar = lambda t, interromper=False: ditas.append(t)
    j._copiar_texto = lambda t, aviso="": copiados.append(t)
    j._tocar_acao(x, {"tipo": "robo_copiar", "texto": "123"})
    assert copiados == ["123"]
    j._tocar_acao(x, {"tipo": "robo_indisponivel"})
    assert "aplicativo oficial" in ditas[-1]


def test_teclado_do_robo_e_o_da_mensagem_mais_nova(j):
    c = j.indice[("t1", "10")]
    velho, novo = msg("1", "a"), msg("2", "b")
    m.guardar_extras(velho, acoes=[{"tipo": "robo_texto", "rotulo": "Velho"}])
    m.guardar_extras(novo, acoes=[{"tipo": "robo_texto", "rotulo": "Novo"}])
    j.cache[c.chave] = [velho, novo, msg("3", "sem teclado")]
    assert j._teclado_do_robo(c) is novo
    # o robo escondeu o teclado depois: nao oferece mais
    oculto = msg("4", "pronto")
    m.guardar_extras(oculto, acoes=[{"tipo": "robo_ocultar_teclado"}])
    j.cache[c.chave].append(oculto)
    assert j._teclado_do_robo(c) is None
    assert j._acoes_da_mensagem(oculto) == []


def test_comando_do_robo_nao_passa_por_cima_do_rascunho(j):
    c = j.indice[("t1", "10")]
    ditas = []
    j.fala.falar = lambda t, interromper=False: ditas.append(t)
    j._abrir_conversa(c)
    j.caixa.SetValue("rascunho")
    j._enviar_comando_do_robo(c, "/start")
    assert j.caixa.GetValue() == "rascunho"
    assert "antes de usar um comando" in ditas[-1]


def _lancamento(versao="2099.1.1.0"):
    return types.SimpleNamespace(versao=versao, url_zip="", url_hash="",
                                 pagina="")


def test_busca_periodica_so_agenda_com_as_duas_opcoes(j, monkeypatch):
    prazos = []
    monkeypatch.setattr(jm.wx, "CallLater",
                        lambda ms, f, *a: prazos.append(ms))
    j.cfg.set("verificar_atualizacoes", True)
    j.cfg.set("atualizacoes_periodicas", True)
    j.cfg.set("atualizacoes_intervalo", 6)
    j._agendar_busca_de_versao()
    assert prazos == [6 * 3600 * 1000]
    prazos.clear()
    j.cfg.set("atualizacoes_periodicas", False)
    j._agendar_busca_de_versao()
    assert prazos == []
    j.cfg.set("atualizacoes_periodicas", True)
    j.cfg.set("verificar_atualizacoes", False)
    j._agendar_busca_de_versao()
    assert prazos == []


def test_busca_periodica_espera_a_chamada_acabar(j, monkeypatch):
    prazos, consultas = [], []
    monkeypatch.setattr(jm.wx, "CallLater",
                        lambda ms, f, *a: prazos.append(ms))
    monkeypatch.setattr(j, "_verificar_atualizacoes",
                        lambda *a, **k: consultas.append(k))
    j.cfg.set("verificar_atualizacoes", True)
    j.cfg.set("atualizacoes_periodicas", True)
    monkeypatch.setattr(j, "_ocupado_para_avisar", lambda: True)
    j._busca_periodica_de_versao()
    assert consultas == [] and prazos == [5 * 60 * 1000]
    monkeypatch.setattr(j, "_ocupado_para_avisar", lambda: False)
    j._busca_periodica_de_versao()
    assert consultas == [{"periodica": True}]


def test_versao_achada_em_segundo_plano_espera_a_volta(j, monkeypatch):
    monkeypatch.setattr(jm.atualizacao, "e_mais_nova", lambda l: True)
    monkeypatch.setattr(jm.atualizacao, "deve_avisar_ao_abrir",
                        lambda l, i: True)
    ditas, janelas = [], []
    j.fala.falar = lambda t, interromper=False: ditas.append(t)
    monkeypatch.setattr(j, "IsIconized", lambda: True, raising=False)
    lanc = _lancamento()
    j._resultado_atualizacao(lanc, "", False, True)
    assert j._versao_pendente is lanc and "versão nova" in ditas[-1]
    # a mesma versao nao avisa de novo
    ditas.clear()
    j._resultado_atualizacao(lanc, "", False, True)
    assert ditas == []
    monkeypatch.setattr(j, "_resultado_atualizacao",
                        lambda *a: janelas.append(a))
    j._mostrar_versao_pendente()
    assert janelas == [(lanc, "", True)] and j._versao_pendente is None


def test_salvar_logs_pertence_a_janela_de_exportar(j, monkeypatch):
    donas = []

    class Seletor:
        def __init__(self, pai, *a, **k):
            donas.append(pai)

        def ShowModal(self):
            return jm.wx.ID_CANCEL

        def Destroy(self):
            pass
    monkeypatch.setattr(jm.wx, "FileDialog", Seletor, raising=False)
    janela_de_exportar = object()
    j._salvar_logs("logs.zip", janela_de_exportar)
    assert donas == [janela_de_exportar]


def _audio(id_, data):
    return m.Mensagem("t1", "10", id_, tipo=m.VOZ, autor="Ana", data=data)


def test_resumo_leva_a_transcricao_e_aceita_so_o_texto(j, monkeypatch):
    c = j.indice[("t1", "10")]
    feito, novo = _audio("1", AGORA), _audio("2", AGORA + 1)
    m.atualizar_extras(feito, ia={"genero": "audio", "texto": "chego às 15h"})
    assert "transcrição: chego às 15h" in j._linhas_da_conversa([feito], c)
    pedidos = []
    monkeypatch.setattr(j, "_ia_texto",
                        lambda op, texto, pronto: pedidos.append(texto))
    monkeypatch.setattr(j, "_ia_tem_provedor", lambda g: True)
    monkeypatch.setattr(j, "_perguntar_midias_do_resumo", lambda p: False)
    processou = []
    monkeypatch.setattr(j, "_processar_midias_do_resumo",
                        lambda *a: processou.append(a))
    j._resumir_mensagens([feito, novo], c, "Resumo")
    assert processou == [] and "chego às 15h" in pedidos[0]
    # cancelou: nada vai
    pedidos.clear()
    monkeypatch.setattr(j, "_perguntar_midias_do_resumo", lambda p: None)
    j._resumir_mensagens([novo], c, "Resumo")
    assert pedidos == []


def test_resumo_sem_midia_pendente_nao_pergunta(j, monkeypatch):
    c = j.indice[("t1", "10")]
    pedidos = []
    monkeypatch.setattr(j, "_ia_texto",
                        lambda op, texto, pronto: pedidos.append(texto))
    monkeypatch.setattr(j, "_perguntar_midias_do_resumo",
                        lambda p: pytest.fail("não devia perguntar"))
    j._resumir_mensagens([msg("1", "oi")], c, "Resumo")
    assert len(pedidos) == 1


def test_lote_do_resumo_processa_em_silencio_e_resume_no_fim(j, monkeypatch):
    c = j.indice[("t1", "10")]
    a, b = _audio("1", AGORA), _audio("2", AGORA + 1)
    resumos, ditas = [], []
    j.fala.falar = lambda t, interromper=False: ditas.append(t)
    monkeypatch.setattr(j, "_consentir_midias_do_resumo", lambda p: True)
    monkeypatch.setattr(j, "_pedir_resumo",
                        lambda ms, cv, t, fora=0: resumos.append(fora))

    class Barra:
        def __init__(self, *a, **k):
            pass

        def mostrar(self):
            pass

        def atualizar(self, *a):
            pass

        def fechar(self):
            pass
    from aurora_social.interface import progresso
    monkeypatch.setattr(progresso, "JanelaDeProgresso", Barra)

    def processar(x, auto):
        j._ia_ocupadas.add(x.chave)
    monkeypatch.setattr(j, "_ia_processar", processar)
    plano = jm.resumo_midias.Plano(processar=[a, b])
    j._processar_midias_do_resumo([a, b], c, "Resumo", plano)
    resultado = types.SimpleNamespace(texto="oi", provedor="p", modelo="q")
    j._ia_pronto(a, "audio", resultado, None, True)
    assert resumos == [] and m.extras_de(a)["ia"]["texto"] == "oi"
    j._ia_pronto(b, "audio", None, "falhou", True)
    assert resumos == [1] and j._lote_resumo is None
    assert not any("oi" in t or "falhou" in t for t in ditas)


def test_enviar_contatos_sem_servico_avisa(j):
    _abrir_com_caixa(j)
    j.estados["t1"] = ev.CONECTADA
    j.contas.p.PODE_ENVIAR_CONTATOS = False
    ditas = []
    j.fala.falar = lambda t, interromper=False: ditas.append(t)
    j._enviar_contatos()
    assert ditas[-1] == "Este serviço não envia contatos."


def _dialogo_de_contatos(monkeypatch, escolhidos, resposta):
    from aurora_social.interface import contatos as jc

    class Dialogo:
        def __init__(self, pai, itens, destino):
            pass

        def ShowModal(self):
            return resposta

        def escolhidos(self):
            return escolhidos

        def Destroy(self):
            pass
    monkeypatch.setattr(jc, "DialogoEnviarContatos", Dialogo)


def test_enviar_contatos_vai_ao_servico(j, monkeypatch):
    _abrir_com_caixa(j)
    j.estados["t1"] = ev.CONECTADA
    j.contas.p.PODE_ENVIAR_CONTATOS = True
    pedidos = []
    j.contas.p.enviar_contatos = lambda c, x: pedidos.append((c, x))
    _dialogo_de_contatos(monkeypatch, [("Ana", "+5551999998888")], jm.wx.ID_OK)
    j._enviar_contatos()
    assert pedidos == [("20", [("Ana", "+5551999998888")])]


def test_enviar_contatos_cancelado_nao_envia(j, monkeypatch):
    _abrir_com_caixa(j)
    j.estados["t1"] = ev.CONECTADA
    j.contas.p.PODE_ENVIAR_CONTATOS = True
    pedidos = []
    j.contas.p.enviar_contatos = lambda c, x: pedidos.append((c, x))
    _dialogo_de_contatos(monkeypatch, [], jm.wx.ID_CANCEL)
    j._enviar_contatos()
    assert pedidos == []


def test_opcao_cala_a_quantidade_ao_trocar_de_filtro(j):
    ditas = []
    j.fala.falar = lambda t, interromper=False: ditas.append(t)
    j._ao_filtro_tipo()
    j._ao_filtro_conta()
    assert len(ditas) == 2 and "conversa" in ditas[0]
    del ditas[:]
    j.cfg.set("falar_quantas_no_filtro", False)
    j._ao_filtro_tipo()
    j._ao_filtro_conta()
    assert ditas == []


def test_mudar_como_me_chamar_vale_na_hora(j, monkeypatch):
    monkeypatch.setattr(m, "_meu_nome", m.VOCE)
    j._aplicar_opcao("como_me_chamar", "Juan")
    assert j.cfg.get("como_me_chamar") == "Juan"
    assert m.meu_nome() == "Juan"


def test_botao_de_chamada_pergunta_e_liga(j, monkeypatch):
    conv = j.indice[("t1", "10")]
    j.atual = ("t1", "10")
    ligadas, oferecido = [], []
    p = object()
    monkeypatch.setattr(j, "_provedor_de_chamada", lambda c: p)
    monkeypatch.setattr(j, "_ligar_para", lambda c, v=False: ligadas.append(v))
    tipo = ["video"]

    def perguntar(pai, nome, com_video):
        oferecido.append(com_video)
        return tipo[0]
    monkeypatch.setattr(jm.dialogos, "escolher_tipo_chamada", perguntar)
    assert conv.tipo == "privada"
    j._iniciar_chamada()
    tipo[0] = None                     # Esc
    j._iniciar_chamada()
    assert ligadas == [True] and oferecido == [False, False]


def test_botao_de_chamada_em_grupo_nao_pergunta(j, monkeypatch):
    j.atual = ("t1", "20")
    j.indice[("t1", "20")].tipo = "grupo"
    monkeypatch.setattr(j, "_provedor_de_chamada", lambda c: object())
    monkeypatch.setattr(jm.dialogos, "escolher_tipo_chamada", lambda *a: 1 / 0)
    ligou = []
    monkeypatch.setattr(j, "_ligar", lambda: ligou.append(1))
    j._iniciar_chamada()
    assert ligou == [1]


def _baixou(j, tipo, monkeypatch, abrir=True):
    chave = ("t1", "20", "5")
    x = msg("5", "doc", conversa="20")
    x.tipo = tipo
    j.cache[("t1", "20")] = [x]
    j.abrindo, j.abrindo_abrir = chave, abrir
    janelas, mostradas = [], []
    monkeypatch.setattr(jm.dialogos, "documento_baixado",
                        lambda *a: janelas.append(a[1]) or False)
    monkeypatch.setattr(j, "_mostrar_midia",
                        lambda y, c: mostradas.append(y.id))
    monkeypatch.setattr(jm.wx, "CallAfter", lambda f, *a: f(*a))
    j._ev_midia_baixada(ev.MidiaBaixada(*chave, caminho="x.pdf"))
    return janelas, mostradas


def test_documento_baixado_abre_a_janela(j, monkeypatch):
    janelas, mostradas = _baixou(j, m.DOCUMENTO, monkeypatch, abrir=False)
    assert len(janelas) == 1 and mostradas == []


def test_foto_baixada_segue_abrindo_direto(j, monkeypatch):
    janelas, mostradas = _baixou(j, m.FOTO, monkeypatch)
    assert janelas == [] and mostradas == ["5"]


def test_salvar_direto_na_pasta_nao_abre_a_janela(j, monkeypatch, tmp_path):
    from aurora_social.interface import salvar
    monkeypatch.setattr(jm.wx, "FileDialog", lambda *a, **k: 1 / 0,
                        raising=False)
    j.cfg.set("pasta_salvar", str(tmp_path))
    j.cfg.set("salvar_direto", True)
    salvar.definir_cfg(j.cfg)
    origem = tmp_path / "orig.bin"
    origem.write_bytes(b"x")
    ditas = []
    j.fala.falar = lambda t, interromper=False: ditas.append(t)
    x = msg("5", "", conversa="20")
    x.nome_arquivo = "nota.pdf"
    assert jm.visualizadores.salvar_copia(None, x, str(origem), j.fala)
    assert (tmp_path / "nota.pdf").read_bytes() == b"x"
    assert "nota.pdf" in ditas[-1]


def test_fixar_pede_o_prazo_quando_o_servico_exige(j, monkeypatch):
    _abrir_com_caixa(j)
    x = j.cache[("t1", "20")][0]
    pedidos = []
    p = j.contas.p
    p.PODE_FIXAR = True
    p.DURACOES_FIXAR = ((86400, "24 horas"),)
    p.fixar_mensagem = lambda y, f, s=0: pedidos.append((y.id, f, s))
    resposta = [None]
    monkeypatch.setattr(jm.dialogos, "escolher_duracao_fixar",
                        lambda *a: resposta[0])
    j._fixar_mensagem(x)               # Esc na escolha
    assert pedidos == []
    resposta[0] = 86400
    j._fixar_mensagem(x)
    assert pedidos == [("5", True, 86400)]
    m.atualizar_extras(x, fixada=True)
    j._fixar_mensagem(x)               # desafixar nao pergunta
    assert pedidos[-1] == ("5", False, 0)


def test_fixar_a_quarta_do_whatsapp_pergunta(j):
    convs = [m.Conversa("w1", "%d@s.whatsapp.net" % i, "C%d" % i, "whatsapp")
             for i in range(4)]
    for c in convs[:3]:
        c.fixada = True
    for c in convs:
        j.indice[c.chave] = c
    avisos = []
    j._avisar_conta = lambda *a, **k: avisos.append(a)
    j._depois_de_mudar_conversa = lambda c: None
    antes = len(wx_falso.mensagens)
    wx_falso.resposta_messagebox[0] = wx_falso.NO
    j._fixar_conversa(convs[3])
    assert len(wx_falso.mensagens) == antes + 1
    assert "desafixa" in wx_falso.mensagens[-1]
    assert not convs[3].fixada and avisos == []
    wx_falso.resposta_messagebox[0] = wx_falso.YES
    j._fixar_conversa(convs[3])
    assert convs[3].fixada and len(avisos) == 1
    # a terceira nao pergunta, nem desafixar
    convs[2].fixada = False
    convs[3].fixada = False
    wx_falso.resposta_messagebox[0] = wx_falso.NO
    n = len(wx_falso.mensagens)
    j._fixar_conversa(convs[3])
    assert len(wx_falso.mensagens) == n and convs[3].fixada
    wx_falso.resposta_messagebox[0] = wx_falso.NO


def test_fixar_sem_servico_avisa(j):
    _abrir_com_caixa(j)
    j.contas.p.PODE_FIXAR = False
    ditas = []
    j.fala.falar = lambda t, interromper=False: ditas.append(t)
    j._fixar_mensagem(j.cache[("t1", "20")][0])
    assert ditas[-1] == "Este serviço não fixa mensagens."


def test_confirmacao_de_fixar_e_falada_so_quando_e_minha(j):
    _abrir_com_caixa(j)
    x = j.cache[("t1", "20")][0]
    m.atualizar_extras(x, fixada=True)
    ditas = []
    j.fala.falar = lambda t, interromper=False: ditas.append(t)
    j._ev_atualizada(ev.MensagemAtualizada("t1", "20", x, "fixada", "Ana"))
    assert ditas == []
    j._ev_atualizada(ev.MensagemAtualizada("t1", "20", x, "fixada", "Você"))
    assert ditas == ["Mensagem fixada."]


def _grupo_com_silenciado(j):
    j.indice[("t1", "20")].tipo = "grupo"
    _abrir_com_caixa(j)
    ana = msg("6", "da Ana", conversa="20")
    bia = msg("7", "da Bia", conversa="20")
    ana.remetente, ana.autor = "ana@lid", "Ana"
    bia.remetente, bia.autor = "bia@lid", "Bia"
    j.banco.salvar_mensagens([ana, bia])
    j.cache[("t1", "20")] = j.cache[("t1", "20")] + [ana, bia]
    return ana, bia


def test_silenciar_esconde_e_voltar_mostra(j):
    ana, bia = _grupo_com_silenciado(j)
    ditas = []
    j.fala.falar = lambda t, interromper=False: ditas.append(t)
    j._silenciar_participante(ana)
    assert "Ana silenciado" in ditas[-1]
    assert [x.id for x in j._mensagens_atuais()] == ["5", "7"]
    assert not any("da Ana" in t for t in j._itens_msgs)
    from aurora_social.nucleo import silenciados as s
    j.cfg.set("participantes_silenciados", s.sem_participante(
        j.cfg.get("participantes_silenciados"), "t1", "20", "ana@lid"))
    j._silenciados_mudaram(("t1", "20"))
    assert "6" in [x.id for x in j._mensagens_atuais()]


def test_silenciado_reconhece_outro_endereco_da_pessoa(j):
    ana, _ = _grupo_com_silenciado(j)
    j.contas.p.formas_do_endereco = lambda i: {i, "55@s.whatsapp.net"}
    j._silenciar_participante(ana)
    outra = msg("8", "de novo", conversa="20")
    outra.remetente = "55@s.whatsapp.net"
    assert j._silenciado(outra)


def test_nova_de_silenciado_nao_avisa_nem_conta(j, monkeypatch):
    ana, _ = _grupo_com_silenciado(j)
    j._silenciar_participante(ana)
    j._fechar_conversa()
    conv = j.indice[("t1", "20")]
    conv.nao_lidas = 1
    sons, ditas = [], []
    monkeypatch.setattr(jm, "bipe", lambda n, **k: sons.append(n))
    j.fala.falar = lambda t, interromper=False: ditas.append(t)
    previa = j.previas.get(("t1", "20"))
    nova = msg("9", "calada", conversa="20")
    nova.remetente, nova.minha = "ana@lid", False
    j._ev_nova(ev.MensagemNova(nova, conv))
    assert sons == [] and ditas == [] and conv.nao_lidas == 0
    assert j.previas.get(("t1", "20")) == previa


def test_gravando_voz_cala_aviso_de_mensagem_nova(j, monkeypatch):
    from aurora_social.midia import gravador as gr
    j._fechar_conversa()
    conv = j.indice[("t1", "20")]
    sons, ditas = [], []
    monkeypatch.setattr(jm, "bipe", lambda n, **k: sons.append(n))
    j.fala.falar = lambda t, interromper=False: ditas.append(t)
    j.cfg.set("falar_novas_outras_conversas", True)
    j.IsActive = lambda: True
    fantasma = object()
    gr._ativos.add(fantasma)
    try:
        nova = msg("11", "durante a gravacao", conversa="20")
        nova.minha = False
        j._ev_nova(ev.MensagemNova(nova, conv))
        assert sons == [] and ditas == []
        j.cfg.set("calar_avisos_ao_gravar", False)
        outra = msg("12", "com a opcao desligada", conversa="20")
        outra.minha = False
        j._ev_nova(ev.MensagemNova(outra, conv))
        assert sons and ditas
    finally:
        gr._ativos.discard(fantasma)
    sons.clear()
    ditas.clear()
    j.cfg.set("calar_avisos_ao_gravar", True)
    fim = msg("13", "depois de gravar", conversa="20")
    fim.minha = False
    j._ev_nova(ev.MensagemNova(fim, conv))
    assert sons and ditas       # voltou ao normal, sem repor o que passou


def _silenciar_e_apagar(j, monkeypatch, resposta=True):
    """Liga a opcao e responde a pergunta; pega o que iria ao celular."""
    j.cfg.set("apagar_dos_silenciados", True)
    monkeypatch.setattr(j, "_perguntar_apagar_silenciado",
                        lambda x, nome: resposta)
    celular = []
    monkeypatch.setattr(j, "_apagar_silenciadas_na_conta",
                        lambda prov, itens: celular.extend(itens))

    class Fio:                       # sem thread: o teste ve o resultado
        def __init__(self, target=None, args=(), **k):
            self.f, self.a = target, args

        def start(self):
            self.f(*self.a)
    monkeypatch.setattr(jm.threading, "Thread", Fio)
    monkeypatch.setattr(j.contas, "servico", lambda c: "whatsapp",
                        raising=False)
    return celular


def test_silenciar_com_apagar_tira_antigas_e_novas(j, monkeypatch):
    ana, bia = _grupo_com_silenciado(j)
    celular = _silenciar_e_apagar(j, monkeypatch)
    j._silenciar_participante(ana)
    j._apagar_antigas_do_silenciado("t1", "20", "Ana")
    j.banco.mensagens_para_limpar  # leitura real do banco
    restantes = [x.id for x in j.cache[("t1", "20")]]
    assert "6" not in restantes and "7" in restantes
    assert [x.id for x in j.banco.mensagens("t1", "20")].count("6") == 0
    assert [i[1] for i in celular] == ["6"]
    nova = msg("9", "calada", conversa="20")
    nova.remetente, nova.minha = "ana@lid", False
    j._fechar_conversa()
    j._ev_nova(ev.MensagemNova(nova, j.indice[("t1", "20")]))
    assert "9" not in [x.id for x in j.cache[("t1", "20")]]
    assert [i[1] for i in celular] == ["6", "9"]


def test_so_silenciar_nao_apaga(j, monkeypatch):
    ana, _ = _grupo_com_silenciado(j)
    celular = _silenciar_e_apagar(j, monkeypatch, resposta=False)
    j._silenciar_participante(ana)
    assert "6" in [x.id for x in j.cache[("t1", "20")]]
    assert celular == []


def test_cancelar_a_pergunta_nao_silencia(j, monkeypatch):
    ana, _ = _grupo_com_silenciado(j)
    _silenciar_e_apagar(j, monkeypatch, resposta=None)
    j._silenciar_participante(ana)
    assert not j.cfg.get("participantes_silenciados")


def test_opcao_desligada_nova_de_silenciado_fica(j, monkeypatch):
    ana, _ = _grupo_com_silenciado(j)
    j._silenciar_participante(ana)
    nova = msg("9", "calada", conversa="20")
    nova.remetente, nova.minha = "ana@lid", False
    j._fechar_conversa()
    j._ev_nova(ev.MensagemNova(nova, j.indice[("t1", "20")]))
    assert "9" in [x.id for x in j.cache[("t1", "20")]]


def test_so_mensagem_de_outro_em_grupo_pode_silenciar(j):
    ana, _ = _grupo_com_silenciado(j)
    assert j._pode_silenciar(ana)
    ana.minha = True
    assert not j._pode_silenciar(ana)
    ana.minha = False
    j.indice[("t1", "20")].tipo = "privada"
    assert not j._pode_silenciar(ana)


def test_detalhes_listam_e_tiram_o_silencio(j, monkeypatch):
    from aurora_social.interface import detalhes as jd
    ana, _ = _grupo_com_silenciado(j)
    j._silenciar_participante(ana)
    c = jd.ControleDetalhes(j, j.indice[("t1", "20")])
    assert ("Participantes si&lenciados", c.silenciados) in c._botoes()
    guardado = {}

    class Lista:
        def __init__(self, pai, titulo, rotulo, filtros, itens, menu,
                     varios=None, falar=None):
            guardado.update(itens=itens, menu=menu, varios=varios)

        def ShowModal(self):
            return 0

        def Destroy(self):
            pass

        def recarregar(self):
            guardado["recarregou"] = True
    monkeypatch.setattr(jd, "DialogoLista", Lista)
    c.silenciados()
    assert guardado["itens"](None) == [("Ana", "ana@lid")]
    guardado["menu"]("ana@lid")[0][1]()
    assert guardado["recarregou"] and guardado["itens"](None) == []
    assert "6" in [x.id for x in j._mensagens_atuais()]



def _aviso_de_entrada(id_="500", conversa="10"):
    return m.Mensagem("t1", conversa, id_, data=AGORA + 500,
                      tipo=m.AVISO_MEMBROS, texto="Bia entrou no grupo.")


def test_aviso_de_membros_aparece_sem_som_nem_fala(j, monkeypatch):
    sons, ditas = [], []
    monkeypatch.setattr(jm, "bipe", sons.append)
    j.fala.falar = lambda t, interromper=False: ditas.append(t)
    conv = j.indice[("t1", "10")]
    j._abrir_conversa(conv)
    sons.clear(), ditas.clear()
    j.b.publicar(ev.MensagemNova(_aviso_de_entrada(), conv))
    assert "500" in j.mapa
    assert any("Bia entrou no grupo." in t for t in j.lista_msgs.itens)
    assert sons == [] and ditas == []


def test_opcao_esconde_e_volta_a_mostrar_os_avisos_de_membros(j):
    conv = j.indice[("t1", "10")]
    j._abrir_conversa(conv)
    j.b.publicar(ev.MensagemNova(_aviso_de_entrada(), conv))
    j._aplicar_opcao("mostrar_avisos_de_membros", False)
    assert "500" not in j.mapa
    assert j.cfg.get("mostrar_avisos_de_membros") is False
    j._aplicar_opcao("mostrar_avisos_de_membros", True)
    assert "500" in j.mapa


def test_aviso_oculto_em_outra_conversa_nao_conta_como_nao_lida(j):
    j._aplicar_opcao("mostrar_avisos_de_membros", False)
    conv = m.Conversa("t1", "60", "Grupo", tipo="grupo", nao_lidas=3)
    j.b.publicar(ev.MensagemNova(_aviso_de_entrada(conversa="60"), conv))
    assert j.indice[("t1", "60")].nao_lidas == 2


def test_atalho_de_cada_tipo_de_conversa(j):
    for valor, rotulo in m.FILTROS_TIPO:
        acao = j.atalhos.acoes["tipo_" + valor]
        assert acao.padrao == "" and acao.categoria == "Ir para"
        assert acao.rotulo == "Tipo de conversa: " + rotulo
    ditas = []
    j.fala.falar = lambda t, interromper=False: ditas.append(t)
    j._ir_para_tipo("nao_lidas")
    assert j.filtro_tipo == "nao_lidas" and j.cfg.get(
        "filtro_conversas") == "nao_lidas"
    assert j.cx_tipo.GetSelection() == j._indice_tipo()
    assert ditas[-1].startswith("Não lidas, ")
    # trancadas escondidas nao abrem pelo atalho
    j.cfg.set("trancadas_exigir_codigo", True)
    j._montar_tipos()
    j._ir_para_tipo("trancadas")
    assert j.filtro_tipo == "nao_lidas"
    assert ditas[-1] == "As conversas trancadas estão escondidas."


def test_digitar_vale_para_cada_lista_em_separado(j):
    j.cfg.set("lista_conversas", {"digitar": "campo"})
    j.atual = ("t1", "c1")
    e = CharDigitado(j.lista_msgs, "a")
    j._digitou_na_lista(e)
    assert e.pulou and j.caixa.GetValue() == ""
    e = CharDigitado(j.lista_conv, "m")
    j._digitou_na_lista(e)
    assert not e.pulou and j.campo_busca.GetValue() == "m"


def test_som_da_nova_segue_o_tipo_e_o_proprio_da_conversa(j, monkeypatch,
                                                          tmp_path):
    from aurora_social.nucleo import pacotes_de_som as pk
    sons = []
    monkeypatch.setattr(jm, "bipe", lambda tipo, valor=None, servico="": sons.append(
        (tipo, valor)))
    conv = j.indice[("t1", "20")]
    nova = lambda i: m.Mensagem("t1", "20", i, autor="Bia", texto="oi",
                                data=AGORA + 50)
    for n, (tipo, comunidade, som) in enumerate((
            ("privada", False, "nova_pessoal"), ("canal", False, "nova_canal"),
            ("grupo", False, "nova_grupo"),
            ("grupo", True, "nova_comunidade"))):
        conv.tipo, conv.comunidade = tipo, comunidade
        sons.clear()
        j.b.publicar(ev.MensagemNova(nova("4%d" % n), conv))
        assert sons == [(som, None)]
    origem = tmp_path / "meu.ogg"
    origem.write_bytes(b"som")
    arquivo = pk.definir_som_da_conversa(j.cfg, conv.chave, str(origem))
    sons.clear()
    j.b.publicar(ev.MensagemNova(nova("50"), conv))
    assert sons == [("nova", arquivo)]
    j._abrir_conversa(conv)            # tambem com ela aberta
    sons.clear()
    j.b.publicar(ev.MensagemNova(nova("51"), conv))
    assert sons == [("nova", arquivo)]
    pk.remover_som_da_conversa(j.cfg, conv.chave)


def test_recompartilhar_status_pergunta_e_chama_o_provedor(j, monkeypatch,
                                                           tmp_path):
    feitos, ditas, respostas = [], [], [jm.wx.YES]
    j.fala.falar = lambda t, interromper=False: ditas.append(t)
    j.contas.p.PODE_RECOMPARTILHAR_STATUS = True
    j.contas.p.recompartilhar_status = lambda texto, anexo=None: \
        feitos.append((texto, anexo))
    monkeypatch.setattr(jm.wx, "MessageBox",
                        lambda *a, **k: respostas[0], raising=False)
    j.estados["t1"] = ev.CONECTADA
    conv = m.Conversa("t1", "status:9", "Status de Ana", "telegram", "status")
    j.indice[conv.chave] = conv
    x = m.Mensagem("t1", "status:9", "s1", autor="Ana", texto="bom dia",
                   data=AGORA, remetente="9")
    monkeypatch.setattr(j, "_mensagem_selecionada", lambda: x)
    assert j._pode_recompartilhar(x)
    j._recompartilhar_status()
    assert feitos == [("bom dia", None)] and "Recompartilhando" in ditas[-1]
    # nao confirmou: nada sai
    respostas[0] = jm.wx.NO
    j._recompartilhar_status()
    assert len(feitos) == 1
    # midia sem baixar nao vai
    respostas[0] = jm.wx.YES
    x.tipo = m.FOTO
    monkeypatch.setattr(j, "_caminho_da_midia", lambda y: None)
    j._recompartilhar_status()
    assert len(feitos) == 1 and "Não dá para recompartilhar" in ditas[-1]
    # baixada, vai com o arquivo
    foto = tmp_path / "f.jpg"
    foto.write_bytes(b"\xff\xd8\xff" + b"0" * 50)
    monkeypatch.setattr(j, "_caminho_da_midia", lambda y: str(foto))
    x.texto = "praia"
    j._recompartilhar_status()
    assert feitos[-1][0] == "praia" and feitos[-1][1].tipo == m.FOTO
    # o proprio status e outra conversa nao
    x.minha = True
    assert not j._pode_recompartilhar(x)


def test_atualizar_com_janela_aberta_cancela_ela_antes_de_fechar(j, monkeypatch):
    ordem = []

    class Modal(jm.wx.Dialog):
        def __init__(self):
            self.aberta = True

        def IsModal(self):
            return self.aberta

        def EndModal(self, codigo):
            self.aberta = False
            ordem.append("cancelou")
    modal = Modal()
    monkeypatch.setattr(jm.wx, "GetTopLevelWindows", lambda: [modal],
                        raising=False)
    monkeypatch.setattr(jm.wx, "CallLater", lambda ms, f, *a: f(*a),
                        raising=False)
    monkeypatch.setattr(j, "Close", lambda: ordem.append("fechou") or True)
    monkeypatch.setattr(jm.atualizador, "aplicar",
                        lambda p, n: ordem.append("aplicou"))
    j._atualizacao_pronta("nova", "", "prog")
    assert ordem == ["cancelou", "fechou", "aplicou"]
    # uma que nunca fecha nao trava o fim
    ordem.clear()
    modal.aberta = True
    modal.EndModal = lambda c: ordem.append("cancelou")
    j._depois_dos_modais(lambda: ordem.append("seguiu"), tentativas=2)
    assert ordem == ["cancelou", "cancelou", "seguiu"]


def test_mencionar_todos_do_grupo_pelo_arroba(j, monkeypatch):
    j._abrir_conversa(j.indice[("t1", "20")])
    j.indice[("t1", "20")].tipo = "grupo"
    ana = {"id": "1@s.whatsapp.net", "nome": "Ana"}
    vistos, ditas = [], []
    j.fala.falar = lambda t, interromper=False: ditas.append(t)

    def escolher(pai, membros):
        vistos.append(list(membros))
        return membros[0]
    monkeypatch.setattr(jm.dialogos, "escolher_membro", escolher)
    j.contas.p.MENCIONA_TODOS = True
    j.caixa.SetValue("oi ")
    j.caixa.SetInsertionPoint(3)
    j._escolher_mencao([ana], 3)
    assert vistos[0][0]["todos"] and vistos[0][1] == ana
    assert j.caixa.GetValue() == "oi @todos "
    assert j.mencoes == [] and ditas == ["Mencionados todos do grupo."]

    j.contas.p.MENCIONA_TODOS = False          # Telegram: sem o item
    j._escolher_mencao([ana], 0)
    assert vistos[1] == [ana]


def test_midia_que_falhou_pode_ser_enviada_de_novo(j, tmp_path):
    # relato do Valmir (03/11/2026): a voz que o Telegram recusou se perdia
    _abrir_com_caixa(j)
    pdf = tmp_path / "r.pdf"
    pdf.write_bytes(b"%PDF")
    ditas = []
    j.fala.falar = lambda t, interromper=False: ditas.append(t)
    j._enviar_arquivo(str(pdf))
    j.b.publicar(ev.EnvioFalhou("t1", "20", "", "falha nos servidores",
                                devolver_texto=False, tipo=m.DOCUMENTO))
    local = [x for x in j.cache[("t1", "20")] if x.id.startswith("local-")][0]
    assert local.estado == m.FALHOU and j._pode_reenviar(local)
    assert "Tentar enviar de novo" in ditas[-1]
    antes = len([p for p in j.contas.p.pedidos if p[0] == "arquivo"])
    j._reenviar(local)
    assert local.estado == m.ENVIANDO
    assert len([p for p in j.contas.p.pedidos if p[0] == "arquivo"]) == \
        antes + 1
    # o servico confirma: a local sai e nao ha mais o que reenviar
    j.b.publicar(ev.MensagemNova(
        m.Mensagem("t1", "20", "99", minha=True, data=AGORA + 99,
                   tipo=m.DOCUMENTO, nome_arquivo="r.pdf"),
        j.indice[("t1", "20")], enviada_daqui=True))
    assert local.id not in j._anexos_locais


def test_reenviar_sem_o_arquivo_avisa(j, tmp_path):
    _abrir_com_caixa(j)
    pdf = tmp_path / "r.pdf"
    pdf.write_bytes(b"%PDF")
    ditas = []
    j.fala.falar = lambda t, interromper=False: ditas.append(t)
    j._enviar_arquivo(str(pdf))
    j.b.publicar(ev.EnvioFalhou("t1", "20", "", "x", devolver_texto=False,
                                tipo=m.DOCUMENTO))
    local = [x for x in j.cache[("t1", "20")] if x.id.startswith("local-")][0]
    os.remove(j._anexos_locais[local.id][0].caminho)
    j._reenviar(local)
    assert local.estado == m.FALHOU
    assert "não existe mais" in ditas[-1]


# ------------------------------------------------ rajadas na lista de conversas
def _com_rajada(j, monkeypatch):
    """Liga o intervalo que junta as rajadas e guarda o CallLater agendado."""
    agendados = []
    monkeypatch.setattr(jm.Janela, "INTERVALO_DA_LISTA", 0.5)
    monkeypatch.setattr(jm.wx, "CallLater",
                        lambda ms, f, *a, **k: agendados.append((f, a)),
                        raising=False)
    return agendados


def test_rajada_de_mensagens_refaz_a_lista_uma_vez(j, monkeypatch):
    """Relato do Ailton (03/11/2026): a fila do WhatsApp ao abrir (1733
    itens) refazia a lista de conversas a cada mensagem e recibo, e a janela
    ficava sem responder. Numa rajada, a lista e refeita uma vez so."""
    agendados = _com_rajada(j, monkeypatch)
    refeitas = []
    original = j._preencher_conversas
    monkeypatch.setattr(j, "_preencher_conversas",
                        lambda: (refeitas.append(1), original())[1])
    j._lista_refeita_em = 0.0                     # nada refeito ha pouco
    c = j.indice[("t1", "20")]
    c.nao_lidas, c.data = 1, AGORA + 50
    j.b.publicar(ev.MensagemNova(msg("7", "um", conversa="20",
                                     data=AGORA + 50), c))
    assert refeitas == [1] and not agendados     # a primeira vale na hora
    assert j.lista_conv.itens[0] == "Bruno, Telegram, 1 não lida"
    for n in range(8, 20):
        c.nao_lidas, c.data = n - 6, AGORA + 50 + n
        j.b.publicar(ev.MensagemNova(msg(str(n), "mais", conversa="20",
                                         data=AGORA + 50 + n), c))
    assert refeitas == [1] and len(agendados) == 1   # o resto espera
    f, a = agendados.pop()
    f(*a)
    assert refeitas == [1, 1]
    assert j.lista_conv.itens[0] == "Bruno, Telegram, 13 não lidas"


def test_rajada_de_avisos_de_conversas_usa_so_o_ultimo(j, monkeypatch):
    agendados = _com_rajada(j, monkeypatch)
    j._lista_refeita_em = jm.time.monotonic()      # acabou de refazer
    j.b.publicar(ev.ConversasAtualizadas("t1", [
        conv("10", "Ana 1", data=AGORA), conv("20", "Bruno")]))
    j.b.publicar(ev.ConversasAtualizadas("t1", [
        conv("10", "Ana 2", data=AGORA), conv("20", "Bruno")]))
    assert j.indice[("t1", "10")].nome == "Ana"    # ainda o de antes
    # uma conversa nova por mensagem enquanto o aviso espera: o aviso, mais
    # velho que ela, nao a tira da lista
    nova = conv("30", "Carla", nao_lidas=1, data=AGORA + 5)
    j.b.publicar(ev.MensagemNova(msg("1", "oi", conversa="30",
                                     data=AGORA + 5), nova))
    assert len(agendados) == 1
    f, a = agendados.pop()
    f(*a)
    assert j.indice[("t1", "10")].nome == "Ana 2"
    assert ("t1", "30") in j.indice
    assert [x.split(",")[0] for x in j.lista_conv.itens] == [
        "Carla", "Ana 2", "Bruno"]


def test_topicos_somam_as_nao_lidas_no_grupo(j):
    """A soma dos topicos e feita numa passada so (antes era quadratica)."""
    j.b.publicar(ev.ConversasAtualizadas("t1", [
        conv("50", "Grupo", data=AGORA), conv("50#1", "Grupo › Geral", 2),
        conv("50#2", "Grupo › Avisos", 3), conv("60", "Outro", 1)]))
    assert j.indice[("t1", "50")].nao_lidas == 5
    assert j.indice[("t1", "60")].nao_lidas == 1


def test_apagar_muitas_mensagens_refaz_a_lista_uma_vez(j, monkeypatch):
    """Relato do responsavel (04/11/2026): apagar 1517 mensagens de um canal
    do Telegram deixou a janela sem responder. Cada uma refazia a lista de
    mensagens e abria uma thread para a conta. Agora: o banco de uma vez, a
    lista uma vez e a conta num lote so."""
    import time as _t
    _abrir_com_caixa(j)
    chave = j.atual
    msgs = [m.Mensagem(chave[0], chave[1], "c%d" % i, texto="m%d" % i,
                       data=AGORA + i) for i in range(1517)]
    j.banco.salvar_mensagens(msgs)
    j.cache[chave] = list(msgs)
    lotes = []
    j.contas.p.apagar_lote = lambda ms, todos: (
        lotes.append((len(ms), todos)), (len(ms), 0, 0))[1]
    redesenhos = []
    original = j._preencher_mensagens
    monkeypatch.setattr(j, "_preencher_mensagens",
                        lambda *a, **k: (redesenhos.append(1),
                                         original(*a, **k))[1])
    wx_falso.resposta_messagebox[0] = wx_falso.YES
    try:
        assert j._apagar_varias_mensagens(msgs, "1517 mensagens")
    finally:
        wx_falso.resposta_messagebox[0] = wx_falso.NO
    assert redesenhos == [1]
    assert j.banco.mensagens(*chave) == []
    assert not [x for x in j.cache[chave] if x.id.startswith("c")]
    for _ in range(100):
        if lotes:
            break
        _t.sleep(0.02)
    assert lotes == [(1517, False)]          # um pedido so para a conta


def test_mensagem_apagada_em_outra_conversa_nao_redesenha_a_aberta(j,
                                                                    monkeypatch):
    _abrir_com_caixa(j)
    redesenhos = []
    monkeypatch.setattr(j, "_preencher_mensagens",
                        lambda *a, **k: redesenhos.append(1))
    outra = ("t1", "10") if j.atual != ("t1", "10") else ("t1", "20")
    j._tirar_da_memoria({(outra[0], outra[1], "x")})
    assert redesenhos == []
    j._tirar_da_memoria({(j.atual[0], j.atual[1], "x")})
    assert redesenhos == [1]


def test_exclusoes_no_celular_viram_um_aviso_so(j, monkeypatch):
    """Pedido do Wesley: ao abrir, ouvia "foi apagada no celular" uma vez por
    exclusao feita no celular. Agora junta tudo num aviso so."""
    agendados = []
    monkeypatch.setattr(jm.wx, "CallLater",
                        lambda ms, f, *a, **k: agendados.append((f, a)),
                        raising=False)
    falas = []
    monkeypatch.setattr(j.fala, "falar", lambda t, *a, **k: falas.append(t))
    for cid in ("10", "20"):
        j.b.publicar(ev.ConversaApagadaNoCelular("t1", cid, 0))
    assert falas == [] and len(agendados) == 1
    f, a = agendados.pop()
    f(*a)
    assert falas == ["2 conversas foram apagadas no celular e também aqui."]
    assert jm.texto_apagadas_no_celular(1, []) == \
        "Uma mensagem desta conversa foi apagada no celular."
    assert jm.texto_apagadas_no_celular(3, ["Ana"]).startswith(
        "A conversa com Ana foi apagada")


def test_opcoes_que_so_valem_ao_reabrir_e_item_reiniciar(j):
    from aurora_social import config as cfgmod
    assert cfgmod.precisa_reabrir("prioridade_abertura")
    assert cfgmod.precisa_reabrir("modo_exibicao")
    assert not cfgmod.precisa_reabrir("tamanho_letra")
    assert not cfgmod.precisa_reabrir("nao-existe")
    assert "reiniciar" in j.itens


def test_gravador_recebe_estereo_qualidade_e_volume_das_opcoes(j):
    j.cfg.set("gravar_som_estereo", True)
    j.cfg.set("qualidade_gravacao_estereo", 192)
    j.cfg.set("volume_gravacao", 150)
    g = j._novo_gravador("pasta", "som_interno", 60)
    assert g.kbps == (64, 192) and g.ganho == 1.5
    assert g.maximo_segundos == 60


class _TeclaLista:
    def __init__(self, k, ctrl=False):
        self.k, self.ctrl, self.pulou = k, ctrl, False

    def GetKeyCode(self):
        return self.k

    def ControlDown(self):
        return self.ctrl

    def AltDown(self):
        return False

    def ShiftDown(self):
        return False

    def Skip(self):
        self.pulou = True


def test_lista_de_detalhes_tem_selecao_multipla(j):
    """Pedido do responsavel: selecao multipla nas listas, principalmente
    a de midias, com acoes para todas as marcadas."""
    from aurora_social.interface.detalhes import DialogoLista
    falas, pedidas = [], []
    dados = ["a", "b", "c"]
    dlg = DialogoLista(j, "Mídias", "Mídias", (), lambda c: [
        (d.upper(), d) for d in dados], lambda d: [("Abrir", lambda: None)],
        lambda marcados: [("Salvar", lambda: pedidas.append(marcados))],
        falas.append)
    dlg.lista.SetFocus()
    dlg.lista.SetSelection(1)
    dlg._tecla(_TeclaLista(wx_falso.WXK_SPACE, ctrl=True))
    assert dlg.modo_selecao and dlg.dados_marcados() == ["b"]
    assert dlg.lista.itens[1] == "Marcado: B"
    assert falas[-1] == "Marcado, 1 marcado."
    dlg.lista.SetSelection(0)
    dlg._tecla(_TeclaLista(wx_falso.WXK_SPACE))       # no modo, so Espaco
    assert dlg.dados_marcados() == ["a", "b"]
    opcoes = dlg._opcoes()
    assert [r for r, _ in opcoes] == ["Salvar", "Copiar os marcados",
                                      "Desfazer a seleção"]
    opcoes[0][1]()
    assert pedidas == [["a", "b"]]
    dlg._tecla(_TeclaLista(ord("A"), ctrl=True))
    assert dlg.dados_marcados() == ["a", "b", "c"]
    dlg._tecla(_TeclaLista(ord("A"), ctrl=True))      # todas: desmarca
    assert dlg.dados_marcados() == []
    dlg._tecla(_TeclaLista(wx_falso.WXK_SPACE, ctrl=True))
    dlg.esquecer(["a"])
    assert dlg.dados_marcados() == [] and not dlg.modo_selecao
    dlg._tecla(_TeclaLista(wx_falso.WXK_SPACE, ctrl=True))
    t = _TeclaLista(wx_falso.WXK_ESCAPE)
    dlg._tecla(t)
    assert not t.pulou and dlg.dados_marcados() == []
    assert falas[-1] == "Seleção desfeita."


def test_marcas_na_lista_de_contatos_e_bloqueados(j):
    """O ajudante comum de selecao: Control Espaco, Espaco no modo,
    Control A, Esc, e as acoes valem para os marcados ou so para o foco."""
    from aurora_social.interface.marcas import Marcas
    falas = []
    dono = wx_falso.Dialog(j)
    lista = wx_falso.ListBox(dono)
    mk = Marcas(lista, falas.append, chave=lambda c: c[0], dono=dono)
    dados = [("a", "Ana"), ("b", "Bia"), ("c", "Caio")]
    lista.Set(mk.rotulos([d[1] for d in dados], dados))
    lista.SetFocus()
    lista.SetSelection(2)
    assert mk.escolhidos() == [("c", "Caio")]         # sem marcas: o foco
    assert mk.tecla(_TeclaLista(wx_falso.WXK_SPACE, ctrl=True))
    lista.SetSelection(0)
    assert mk.tecla(_TeclaLista(wx_falso.WXK_SPACE))
    assert mk.escolhidos() == [("a", "Ana"), ("c", "Caio")]
    assert lista.itens[0] == "Marcado: Ana"
    # a lista refeita (nova busca) mantem as marcas pela chave
    novos = [("c", "Caio"), ("d", "Davi")]
    assert mk.rotulos([d[1] for d in novos], novos) == [
        "Marcado: Caio", "Davi"]
    assert not mk.tecla(_TeclaLista(ord("B")))
    assert mk.tecla(_TeclaLista(wx_falso.WXK_ESCAPE))
    assert mk.escolhidos() == [] or mk.escolhidos() == [("c", "Caio")]
    assert falas[-1] == "Seleção desfeita."


class _JanelaOcultavel:
    def __init__(self):
        self.visivel, self.destruida = True, False

    def _checar(self):
        if self.destruida:
            raise RuntimeError("deleted")

    def Hide(self):
        self._checar()
        self.visivel = False

    def Show(self):
        self._checar()
        self.visivel = True

    def IsShown(self):
        self._checar()
        return self.visivel

    def Raise(self):
        pass

    def SetFocus(self):
        pass


def test_ocultar_e_mostrar_a_janela_oculta(j):
    """Pedido do responsavel: um botao para ocultar a janela de uma acao
    (gravacao, chamada, download) sem ficar impedido de usar o aplicativo."""
    falas = []
    j.fala.falar = lambda t, *a, **k: falas.append(t)
    gravacao, chamada = _JanelaOcultavel(), _JanelaOcultavel()
    j._mostrar_oculta()
    assert falas[-1] == "Nenhuma janela oculta."
    j._ocultar_janela(gravacao, "Janela da gravação")
    assert not gravacao.visivel
    assert "Janela da gravação oculta; o que ela faz continua" in falas[-1]
    assert "Ctrl Shift O" in falas[-1] or "Control Shift O" in falas[-1]
    j._mostrar_oculta()                       # uma so: volta direto
    assert gravacao.visivel and falas[-1] == "Janela da gravação."
    j._ocultar_janela(gravacao, "Janela da gravação")
    j._ocultar_janela(chamada, "Janela da chamada")
    gravacao.destruida = True                 # terminou e fechou sozinha
    assert [n for n, _ in j._ocultas_vivas()] == ["Janela da chamada"]
    j._mostrar_oculta()
    assert chamada.visivel and j._ocultas_vivas() == []


def test_titulo_da_janela_principal_com_gravacao_oculta(j):
    """O tempo entra como extra: o nome da conversa/status fica intacto."""
    class GravacaoOcultavel:
        def __init__(self):
            self.visivel = True

        def IsShown(self):
            return self.visivel

        def Show(self, v=True):
            self.visivel = v

        def Hide(self):
            self.visivel = False

        def Raise(self):
            pass

        def SetFocus(self):
            pass

        def tempo_de_gravacao(self):
            return 12.7, False

    dlg = GravacaoOcultavel()
    j._dlg_gravacao = dlg
    j.atual = ("t1", "10")
    j._atualizar_titulo()
    assert j.GetTitle() == "Aurora Social: Ana"

    j._ao_tempo_da_gravacao((12.7, False))   # janela ainda na tela
    assert j.GetTitle() == "Aurora Social: Ana"
    j._ocultar_janela(dlg, "Janela da gravação")
    assert j.GetTitle() == "Aurora Social: Ana - gravando 12 segundos"
    j._ao_tempo_da_gravacao((13.9, True))
    assert j.GetTitle() == "Aurora Social: Ana - pausado 13 segundos"

    j._reexibir(dlg)
    assert j.GetTitle() == "Aurora Social: Ana"
    j._ao_tempo_da_gravacao(None)
    assert j.GetTitle() == "Aurora Social: Ana"


def test_gravacao_vai_para_a_conversa_em_que_comecou(j, tmp_path):
    """Com a janela da gravacao sem travar o programa, a pessoa pode trocar de
    conversa antes de enviar: a gravacao segue para a de origem."""
    import os
    from aurora_social.midia.gravador import Gravacao
    _abrir_com_caixa(j)
    origem = j.atual
    ogg = tmp_path / "voz-2.ogg"
    with open(os.path.join(os.path.dirname(__file__), "amostras",
                           "voz.ogg"), "rb") as f:
        ogg.write_bytes(f.read())
    j._fechar_conversa()
    j._abrir_conversa(j.indice[("t1", "10")])
    assert j.atual != origem
    j._gravacao_pronta("microfone", origem, Gravacao(str(ogg), 3.0, -6.0))
    assert j.atual == origem
    pedido = [p for p in j.contas.p.pedidos if p[0] == "arquivo"][-1]
    assert pedido[1] == origem[1] and pedido[2] == m.VOZ
    # estereo vai como audio comum, nao como voz
    j._gravacao_pronta("microfone", origem,
                       Gravacao(str(ogg), 3.0, -6.0, estereo=True))
    assert [p for p in j.contas.p.pedidos if p[0] == "arquivo"][-1][2] == \
        m.AUDIO
    # conversa que sumiu: descarta
    ogg2 = tmp_path / "voz-3.ogg"
    ogg2.write_bytes(ogg.read_bytes())
    j._gravacao_pronta("microfone", ("t1", "nao-existe"),
                       Gravacao(str(ogg2), 1.0, -6.0))
    assert not ogg2.exists()


def test_ver_as_chamadas_abre_a_busca_ja_feita_sem_mexer_na_ultima(
        j, monkeypatch):
    DialogoBuscaFalso.vistos = []
    monkeypatch.setattr(jm, "DialogoBusca", DialogoBuscaFalso)
    assert "ver_chamadas" in j.itens
    anterior = j._ultima_busca
    j._ver_chamadas()
    d = DialogoBuscaFalso.vistos[0]
    assert d.anteriores.tipos_de_mensagem == {"chamada"}
    assert getattr(d, "buscou", False)
    assert j._ultima_busca is anterior


# ------------------------------------------------- novo topico em um grupo
def test_novo_topico_pede_o_nome_cria_e_abre_o_topico(j, monkeypatch):
    j.contas.p.PODE_CRIAR_TOPICO = True
    criados = []
    j.contas.p.criar_topico = lambda grupo, titulo: criados.append(
        (grupo, titulo)) or (True, "", "20")
    ditas = []
    j.fala.falar = lambda t, interromper=False: ditas.append(t)
    assert "novo_topico" in j.itens

    class Pergunta:
        def __init__(self, *a, **k):
            pass

        def ShowModal(self):
            return jm.wx.ID_OK

        def GetValue(self):
            return "  Avisos  "

        def Destroy(self):
            pass

    class SemThread:
        def __init__(self, target=None, args=(), **k):
            self.alvo, self.args = target, args

        def start(self):
            if getattr(self.alvo, "__module__", "") == "aurora_social.acessibilidade.fala":
                return          # o som toca em thread propria: aqui, mudo
            self.alvo(*self.args)
    monkeypatch.setattr(jm.wx, "TextEntryDialog", Pergunta, raising=False)
    monkeypatch.setattr(jm.threading, "Thread", SemThread)
    monkeypatch.setattr(jm.wx, "CallAfter", lambda f, *a: f(*a))
    # sem grupo com topicos em foco: so explica
    monkeypatch.setattr(j, "_grupo_com_topicos", lambda: None)
    j._novo_topico()
    assert criados == [] and "dividido em tópicos" in ditas[-1]
    # com o grupo em foco: pede o nome, cria e abre o topico novo
    grupo = j.indice[("t1", "10")]
    monkeypatch.setattr(j, "_grupo_com_topicos",
                        lambda: (grupo, j.contas.p))
    abertas = []
    monkeypatch.setattr(j, "_abrir_conversa_de", lambda c: abertas.append(c))
    j._novo_topico()
    assert criados == [("10", "Avisos")]
    assert [c.id for c in abertas] == ["20"] and "Tópico criado." in ditas
    # sem permissao: fala o motivo e nao abre nada
    j.contas.p.criar_topico = lambda g, t: (False, "Sem permissão.", "")
    j._novo_topico()
    assert ditas[-1] == "Sem permissão." and len(abertas) == 1


def test_tom_de_chamada_feita_repete_pelo_tom_escolhido_e_o_toque_a_cada_3s(
        j, monkeypatch):
    prazos = []
    monkeypatch.setattr(jm.wx, "CallLater",
                        lambda ms, f, *a: prazos.append(ms), raising=False)
    # o toque do pacote de sons escolhido nao pode alterar o intervalo
    monkeypatch.setattr(jm, "duracao_do_som", lambda tipo, servico="": 0.48)
    jm.definir_tom_de_chamada("europa")
    j._repetir_toque(object(), "chamando", "chamando")
    jm.definir_tom_de_chamada("eua")
    j._repetir_toque(object(), "chamando", "chamando")
    j._repetir_toque(object(), "tocando", "toque")
    jm.definir_tom_de_chamada("europa")
    assert prazos == [4000, 6000, 3000]


def test_toque_espera_o_fim_do_som_e_nao_repete_duas_cadeias(j, monkeypatch):
    timers = []

    def call_later(ms, func, *args):
        t = types.SimpleNamespace(ms=ms, cancelado=False)
        t.Cancel = lambda: setattr(t, "cancelado", True)
        timers.append(t)
        return t

    monkeypatch.setattr(jm.wx, "CallLater", call_later, raising=False)
    monkeypatch.setattr(jm, "duracao_do_som", lambda tipo, servico="": 9.0)
    j._repetir_toque(object(), "tocando", "toque", "whatsapp")
    assert timers[0].ms == 9040          # 9 s de som + 40 ms de pausa

    # Uma nova atualizacao da janela cancela o timer anterior.
    j._repetir_toque(object(), "tocando", "toque", "whatsapp")
    assert timers[0].cancelado and not timers[1].cancelado

    # Som curto mantem o intervalo de fabrica.
    monkeypatch.setattr(jm, "duracao_do_som", lambda tipo, servico="": 0.48)
    j._repetir_toque(object(), "tocando", "toque")
    assert timers[2].ms == jm.INTERVALO_TOQUE_MS


def test_telefone_fora_do_whatsapp_diz_o_motivo_certo(j):
    from aurora_social.nucleo import nova_mensagem as nm
    j.cfg.salvar_conta({"id": "w1", "servico": "whatsapp", "nome": "Zap"})

    class Zap:
        def confirmar_telefone(self, tel):
            return "", "Este número não está registrado no WhatsApp."

        def resolver_destinatario(self, texto):
            raise AssertionError("nao deve cair no resolvedor generico")
    j.contas.provedores["w1"] = Zap()
    j.contas.provedor = lambda cid: j.contas.provedores.get(cid)
    ditas = []
    j.fala.falar = lambda t, interromper=False: ditas.append(t)
    assert j._resolver_destino("w1", "+55 62 98322-0258", nm) is None
    j._falar_nao_encontrei("+55 62 98322-0258")
    assert "não está registrado no WhatsApp" in ditas[-1]
    assert "sem o 9" in ditas[-1]
    # o motivo vale uma vez so: a proxima falha volta ao texto geral
    j._falar_nao_encontrei("Fulano")
    assert ditas[-1].startswith("Não encontrei Fulano")


from aurora_social.nucleo import lista_conversas as _lc_nucleo  # noqa: E402


def test_estado_da_ultima_mensagem_acompanha_na_lista_de_conversas(j):
    j._aplicar_opcao("lista_conversas", {
        "ordem": list(_lc_nucleo.CHAVES),
        "ocultos": [c for c in _lc_nucleo.CHAVES
                    if c not in ("nome", "previa", "estado")]})
    j._abrir_conversa(j.indice[("t1", "20")])
    mensagem = msg("3", "a", minha=True, conversa="20")
    j.b.publicar(ev.MensagensCarregadas("t1", "20", [mensagem]))
    j._atualizar_previa(("t1", "20"), mensagem)
    j.b.publicar(ev.EstadosMensagens("t1", "20", ["3"], m.ENTREGUE))
    assert j._rotulo_da_conversa(j.indice[("t1", "20")]).endswith(", entregue")
    j.b.publicar(ev.EstadosMensagens("t1", "20", ["3"], m.LIDA))
    assert j._rotulo_da_conversa(j.indice[("t1", "20")]).endswith(", lida")


def test_pular_no_audio_em_silencio_quando_a_opcao_esta_desligada(j):
    ditas = []
    j.fala.falar = lambda t, interromper=False: ditas.append(t)

    class Motor:
        terminou = False
        posicao = 12.0
        duracao = 39.0
        pulos = []

        def avancar(self, delta):
            self.pulos.append(delta)

    j.cfg.set("falar_pulo_audio", False)
    j.audio = (("t1", "10", "1"), Motor())
    j._pular_audio(5)
    assert Motor.pulos == [5] and ditas == []
    j.cfg.set("falar_pulo_audio", True)
    j._pular_audio(5)
    assert ditas == ["0:12 de 0:39"]
    j.audio = None


def _locais_de_arquivos(n):
    return [m.Mensagem("t1", "10", "local-%d" % k, minha=True,
                       data=AGORA + k, tipo=m.DOCUMENTO,
                       nome_arquivo="%d.pdf" % k, estado=m.ENVIANDO)
            for k in range(1, n + 1)]


def test_varios_arquivos_tocam_o_som_a_cada_um_e_falam_so_no_fim(
        j, monkeypatch):
    sons, ditas = [], []
    monkeypatch.setattr(jm, "bipe", lambda tipo="nova", valor=None, servico="": sons.append(tipo))
    j.fala.falar = lambda t, interromper=False: ditas.append(t)
    chave = ("t1", "10")
    j.cache[chave] = _locais_de_arquivos(3)
    j._tirar_local(chave, "", m.DOCUMENTO, "1.pdf")
    j._tirar_local(chave, "", m.DOCUMENTO, "2.pdf")
    assert sons == ["enviada", "enviada"] and ditas == []
    j._tirar_local(chave, "", m.DOCUMENTO, "3.pdf")
    assert sons == ["enviada"] * 3 and ditas == ["3 enviadas."]
    # um arquivo so segue avisando como antes
    j.cache[chave] = _locais_de_arquivos(1)
    j._tirar_local(chave, "", m.DOCUMENTO, "1.pdf")
    assert ditas[-1] == "Enviada."


def test_fila_de_arquivos_com_erro_diz_quantos_foram_e_quantos_falharam(j):
    ditas = []
    j.fala.falar = lambda t, interromper=False: ditas.append(t)
    chave = ("t1", "10")
    j.cache[chave] = _locais_de_arquivos(4)
    j._tirar_local(chave, "", m.DOCUMENTO, "1.pdf")
    j.b.publicar(ev.EnvioFalhou("t1", "10", "", "sem rede", tipo=m.DOCUMENTO,
                                nome_arquivo="2.pdf"))
    j.b.publicar(ev.EnvioFalhou("t1", "10", "", "sem rede", tipo=m.DOCUMENTO,
                                nome_arquivo="3.pdf"))
    assert ditas == []                       # ainda falta o 4
    j._tirar_local(chave, "", m.DOCUMENTO, "4.pdf")
    assert ditas == ["2 enviadas e 2 com erro."]
    assert j._lotes == {}


def test_shift_f1_mostra_os_atalhos_atuais_e_nao_os_de_fabrica(j):
    padrao = j.atalhos.efetivo("ajuda")
    assert padrao == "Shift+F1"
    j.atalhos.definir_personalizados({"ajuda": "Ctrl+Alt+J"})
    lista = [t for _, t in jm.nucleo_atalhos.lista_dos_atalhos(j.atalhos)]
    assert "Ajuda: Teclas de atalho: Ctrl+Alt+J" in lista
    assert "Ajuda: Teclas de atalho: Shift+F1" not in lista
    texto = jm.texto_da_ajuda(j.atalhos)
    assert "ATALHOS EM USO" in texto and "NA LISTA DE CONVERSAS" in texto


def test_shift_f1_tem_lista_que_executa_e_botao_para_personalizar(
        j, monkeypatch):
    pedidas = []
    monkeypatch.setattr(jm.wx, "CallAfter",
                        lambda f, *a: pedidas.append((f.__name__, a)),
                        raising=False)

    class Dlg:
        fechado = False

        def EndModal(self, _):
            self.fechado = True
    dlg = Dlg()

    def abrir(acao):
        monkeypatch.setattr(
            jm.dialogos, "mostrar_texto",
            lambda pai, titulo, texto, rotulo, **k: acao(k, dlg))
        j._teclas_de_atalho()

    # Enter numa funcao com tecla: fecha e executa
    def enter_em_ajuda(k, d):
        rotulo, itens, executar = k["comandos"]
        assert any(t.endswith(": Shift+F1") for t in itens)
        executar([t.endswith(": Shift+F1") for t in itens].index(True), d)
    abrir(enter_em_ajuda)
    assert dlg.fechado and pedidas[-1] == ("_executar_item_do_menu",
                                           ("ajuda",))
    # o botao leva a Configuracoes, Atalhos
    dlg.fechado = False
    abrir(lambda k, d: k["botoes_extra"][0][1](d))
    assert dlg.fechado and pedidas[-1] == ("_configuracoes", ("Atalhos",))
    # atalho global (fora do menu) nao executa e a janela fica aberta
    ditas = []
    j.fala.falar = lambda t, interromper=False: ditas.append(t)
    j.atalhos.definir_personalizados({"mostrar_janela": "Ctrl+Alt+W"})
    dlg.fechado = False

    def enter_no_global(k, d):
        rotulo, itens, executar = k["comandos"]
        i = [t.endswith(": Ctrl+Alt+W") for t in itens].index(True)
        executar(i, d)
    abrir(enter_no_global)
    assert not dlg.fechado and "fora da janela" in ditas[-1]


def _com_previas(j, conversas):
    """Liga as prévias e guarda a última mensagem de cada conversa."""
    j._aplicar_opcao("lista_conversas", {
        "ordem": ["nome", "servico", "nao_lidas", "previa"], "ocultos": []})
    j._previas_lidas = True
    for c in conversas:
        msgs = j.banco.mensagens("t1", c, 5)
        if msgs:
            j._atualizar_previa(("t1", c), msgs[-1])


def test_conversa_limpa_no_celular_tira_as_mensagens_e_a_previa(j):
    j.b.publicar(ev.ConversasAtualizadas("t1", [
        conv("10", "Ana", nao_lidas=2, data=AGORA)]))
    j.banco.salvar_mensagens([
        m.Mensagem("t1", "10", "1", texto="velha", data=AGORA - 50),
        m.Mensagem("t1", "10", "2", texto="ultima", data=AGORA - 10)])
    _com_previas(j, ["10"])
    assert j.previas[("t1", "10")][1] == "ultima"
    j.b.publicar(ev.ConversaLimpaNoCelular("t1", "10", AGORA - 5))
    assert j.banco.mensagens("t1", "10") == []
    assert ("t1", "10") in j.indice            # a conversa fica na lista
    assert j.indice[("t1", "10")].nao_lidas == 0
    assert ("t1", "10") not in j.previas
    assert "ultima" not in j.lista_conv.itens[0]
    assert j.lista_conv.itens[0].startswith("Ana")


def test_conversa_limpa_no_celular_deixa_o_que_chegou_depois(j):
    j.b.publicar(ev.ConversasAtualizadas("t1", [
        conv("10", "Ana", data=AGORA)]))
    j.banco.salvar_mensagens([
        m.Mensagem("t1", "10", "1", texto="velha", data=AGORA - 50),
        m.Mensagem("t1", "10", "2", texto="nova", data=AGORA)])
    _com_previas(j, ["10"])
    j.b.publicar(ev.ConversaLimpaNoCelular("t1", "10", AGORA - 20))
    assert [x.id for x in j.banco.mensagens("t1", "10")] == ["2"]
    assert j.previas[("t1", "10")][1] == "nova"


def test_previa_empate_de_data_fica_com_a_de_id_maior(j):
    """Robo que responde no mesmo segundo: a resposta (id maior) chega antes
    da minha mensagem enviada (id menor) e a previa nao volta para a minha."""
    j.b.publicar(ev.ConversasAtualizadas("t1", [
        conv("10", "Bot", data=AGORA)]))
    _com_previas(j, [])
    chave = ("t1", "10")
    resposta = m.Mensagem("t1", "10", "21", texto="resposta", data=AGORA)
    minha = m.Mensagem("t1", "10", "20", texto="pergunta", data=AGORA,
                       minha=True)
    assert j._atualizar_previa(chave, resposta)
    assert not j._atualizar_previa(chave, minha)
    assert j.previas[chave][1] == "resposta"
    # na ordem certa tambem
    j.previas.pop(chave)
    j._previa_ids.pop(chave)
    assert j._atualizar_previa(chave, minha)
    assert j._atualizar_previa(chave, resposta)
    assert j.previas[chave][1] == "resposta"


def test_mensagem_apagada_refaz_a_previa_com_a_que_sobrou(j):
    j.b.publicar(ev.ConversasAtualizadas("t1", [
        conv("10", "Ana", data=AGORA)]))
    j.banco.salvar_mensagens([
        m.Mensagem("t1", "10", "1", texto="anterior", data=AGORA - 50),
        m.Mensagem("t1", "10", "2", texto="ultima", data=AGORA - 10)])
    _com_previas(j, ["10"])
    j.b.publicar(ev.MensagemApagadaNoCelular("t1", "10", "2"))
    assert j.previas[("t1", "10")][1] == "anterior"
    assert "anterior" in j.lista_conv.itens[0]


def test_atualizar_conversas_confere_as_previas_com_o_banco(j, monkeypatch):
    j.b.publicar(ev.ConversasAtualizadas("t1", [
        conv("10", "Ana", data=AGORA), conv("20", "Bia", data=AGORA)]))
    j.banco.salvar_mensagens([
        m.Mensagem("t1", "10", "1", texto="oi", data=AGORA - 10)])
    j.previas[("t1", "10")] = (AGORA - 10, "oi", "", "")
    j.previas[("t1", "20")] = (AGORA - 10, "fantasma", "", "")
    j._previas_lidas = True
    j._previas_prontas(j.banco.ultimas_mensagens(), AGORA)
    assert ("t1", "20") not in j.previas        # o banco nao tem
    assert j.previas[("t1", "10")][1] == "oi"
    # uma que chegou depois do inicio da leitura nao e tirada
    j.previas[("t1", "30")] = (AGORA + 5, "chegou agora", "", "")
    j._previas_prontas({}, AGORA)
    assert ("t1", "30") in j.previas


def test_f5_e_fim_da_sincronia_pedem_a_conferencia_das_previas(j,
                                                              monkeypatch):
    pedidos = []
    monkeypatch.setattr(j, "_carregar_previas",
                        lambda refazer=False: pedidos.append(refazer))
    j._atualizar_conversas()
    j._ev_sincronia(types.SimpleNamespace(quantas=0))
    assert pedidos == [True, True]


def test_conversa_com_a_meta_ai_so_no_menu_com_conta_do_whatsapp(j):
    menu = j._menu_do_item["meta_ai"]

    def nomes():
        return [i.rotulo.replace("&", "") for i in menu.itens]
    assert "Conversa com a Meta AI" not in nomes()      # so ha Telegram
    j.cfg.salvar_conta({"id": "w1", "servico": "whatsapp"})
    j._ajustar_menu_por_contas()
    n = nomes()
    assert n[n.index("Nova chamada de vídeo...") + 1] == \
        "Conversa com a Meta AI"
    j.cfg.remover_conta("w1")
    j._ajustar_menu_por_contas()
    assert "Conversa com a Meta AI" not in nomes()


def _rotulos_do_menu_de_chamadas(j):
    menu = j._menu_do_item["ligar"]
    return [i.rotulo.replace("&", "") for i in menu.itens]


@pytest.mark.parametrize("instalados,tem_link,tem_voz,tem_ligar", [
    (["whatsapp", "telegram", "chamadas_whatsapp", "chamadas_telegram"],
     True, True, True),
    (["whatsapp", "telegram", "chamadas_telegram"], False, True, True),
    (["whatsapp", "telegram", "chamadas_whatsapp"], True, False, True),
    (["whatsapp", "telegram"], False, False, False),
])
def test_menu_de_chamadas_so_tem_o_dos_modulos_instalados(
        j, instalados, tem_link, tem_voz, tem_ligar):
    from aurora_social.nucleo import modulos
    todos = {c: j.itens[c] for c in j.ITENS_POR_MODULO}
    for c, it in todos.items():            # volta tudo antes de esconder
        menu = j._menu_do_item[c]
        if menu.FindItemById(it.GetId()) is None:
            menu.itens.append(it)
    try:
        modulos.definir_instalados(instalados)
        j._esconder_itens_de_modulos(j._menu_do_item["ligar"])
    finally:
        modulos.definir_instalados(None)
    presentes = {c for c, it in todos.items()
                 if j._menu_do_item[c].FindItemById(it.GetId()) is not None}
    assert ("chamada_link_entrar" in presentes) is tem_link
    assert ("chat_de_voz" in presentes) is tem_voz
    assert ("nova_chamada" in presentes) is tem_ligar
    assert ("ver_chamadas" in presentes) is tem_ligar


def test_meta_ai_volta_ao_menu_mesmo_sem_a_chamada_de_video(j):
    from aurora_social.nucleo import modulos
    menu = j._menu_do_item["meta_ai"]
    menu.Remove(j.itens["nova_chamada_video"])
    if menu.FindItemById(j.itens["meta_ai"].GetId()) is not None:
        menu.Remove(j.itens["meta_ai"])
    j.cfg.salvar_conta({"id": "w1", "servico": "whatsapp"})
    j._ajustar_menu_por_contas()
    n = [i.rotulo.replace("&", "").split("\t")[0] for i in menu.itens]
    assert n[n.index("Nova mensagem...") + 1] == "Conversa com a Meta AI"
    # conta de um servico cujo modulo saiu nao conta
    menu.Remove(j.itens["meta_ai"])
    try:
        modulos.definir_instalados(["telegram"])
        j._ajustar_menu_por_contas()
    finally:
        modulos.definir_instalados(None)
    assert menu.FindItemById(j.itens["meta_ai"].GetId()) is None


def test_conversa_silenciada_e_aberta_nao_toca_som_de_mensagem_nova(
        j, monkeypatch):
    sons = []
    monkeypatch.setattr(jm, "bipe", lambda tipo, valor=None, servico="": sons.append(tipo))
    conv = j.indice[("t1", "20")]
    j._abrir_conversa(conv)
    nova = lambda i: m.Mensagem("t1", "20", i, autor="Bia", texto="oi",
                                data=AGORA + 50)
    sons.clear()
    j.b.publicar(ev.MensagemNova(nova("40"), conv))
    assert sons == ["nova_aberta"]                 # sem silenciar: toca
    conv.silenciada_ate = -1.0                     # silenciada para sempre
    sons.clear()
    j.b.publicar(ev.MensagemNova(nova("41"), conv))
    assert sons == []


def test_meta_ai_some_do_menu_com_a_conta_do_whatsapp_desativada(j):
    menu = j._menu_do_item["meta_ai"]

    def tem():
        return any(i.rotulo.replace("&", "") == "Conversa com a Meta AI"
                   for i in menu.itens)
    j.cfg.salvar_conta({"id": "w1", "servico": "whatsapp"})
    j._ajustar_menu_por_contas()
    assert tem()
    j.cfg.salvar_conta({"id": "w1", "servico": "whatsapp", "ativa": False})
    j._ajustar_menu_por_contas()
    assert not tem()


def test_busca_global_aparece_com_conta_do_telegram_e_abre_o_resultado(
        j, monkeypatch):
    from aurora_social.nucleo import busca as busca_nucleo
    menu = j._menu_do_item["busca_global"]
    assert any(i.rotulo.replace("&", "") == "Busca global no Telegram..."
               for i in menu.itens)                 # o `j` tem conta do Telegram
    # sem conta do Telegram ativa, o item some
    j.cfg.salvar_conta({"id": "t1", "servico": "telegram", "ativa": False})
    j._ajustar_menu_por_contas()
    assert not any(i.rotulo.replace("&", "") == "Busca global no Telegram..."
                   for i in menu.itens)
    # um achado de conversa e mensagem ainda nao guardadas
    conv = m.Conversa("t1", "999", "Canal novo", "telegram", "canal",
                      data=AGORA)
    x = m.Mensagem("t1", "999", "5", autor="Canal novo",
                   texto="receita de bolo", data=AGORA)
    visto = []
    j._ver_na_conversa = lambda y: visto.append(y.id)
    j._abrir_achado_do_servidor(
        busca_nucleo.achado_do_servidor(x, conv, "bolo"))
    assert j.indice[("t1", "999")] is conv
    assert j.banco.mensagem("t1", "999", "5") is not None
    assert visto == ["5"]


def test_busca_global_abre_chat_achado_e_cria_a_conversa(j):
    from aurora_social.nucleo import busca_global as bg
    conv = m.Conversa("t1", "555", "Canal de notícias", "telegram", "canal",
                      somente_leitura=True)
    adotadas, abertas = [], []
    p = j.contas.provedor("t1")
    p.adotar_conversa = lambda c: adotadas.append(c.id)
    j._abrir_conversa_de = lambda c: abertas.append(c.id)
    j._abrir_chat_do_servidor(bg.ResultadoChat(conv, "noticias", 10, False).conversa)
    assert adotadas == ["555"] and abertas == ["555"]
    assert j.indice[("t1", "555")] is conv
    assert j.banco.conversas("t1")


def test_foco_ao_abrir_conversa_segue_a_opcao(j):
    conv = j.indice[("t1", "20")]
    j._abrir_conversa(conv)
    assert j.FindFocus() is j.lista_msgs                # o padrao
    j._fechar_conversa()
    j.cfg.set("foco_ao_abrir_conversa", "caixa")
    j._abrir_conversa(conv)
    assert j.FindFocus() is j.caixa
    j._fechar_conversa()
    conv.somente_leitura = True                         # nao da para escrever
    j._abrir_conversa(conv)
    assert j.FindFocus() is j.lista_msgs


def test_som_de_mensagem_nova_diz_de_que_servico_veio(j, monkeypatch):
    vistos = []
    monkeypatch.setattr(jm, "bipe", lambda tipo, valor=None, servico="":
                        vistos.append((tipo, servico)))
    j.contas.servico = lambda conta_id: "telegram"
    conv = j.indice[("t1", "20")]
    j._fechar_conversa() if j.atual else None
    j.b.publicar(ev.MensagemNova(m.Mensagem(
        "t1", "20", "70", autor="Bia", texto="oi", data=AGORA + 90), conv))
    assert vistos and vistos[-1][1] == "telegram"
    assert j._servico_da_conta("t1") == "telegram"


def test_atalhos_de_copiar_texto_e_de_copiar_o_conteudo(j):
    assert j.atalhos.efetivo("copiar") == "Ctrl+C"
    assert j.atalhos.efetivo("copiar_conteudo") == "Ctrl+Shift+C"


def test_copiar_o_conteudo_copia_direto_ou_abre_a_lista(j, monkeypatch):
    copiados, perguntas = [], []
    j._copiar_conteudo = lambda x, tipo, valor: copiados.append((tipo, valor))
    sel = m.Mensagem("t1", "20", "60", autor="Bia", texto="so texto",
                     data=AGORA)
    j._mensagem_selecionada = lambda: sel
    j._copiar_o_conteudo()                       # um conteudo so: direto
    assert copiados == [("texto", "so texto")]
    foto = m.Mensagem("t1", "20", "61", autor="Bia", tipo=m.FOTO,
                      texto="legenda com https://exemplo.com", data=AGORA)
    sel = foto
    monkeypatch.setattr(
        jm.dialogos, "escolher_o_que_copiar",
        lambda pai, rotulos: perguntas.append(list(rotulos)) or 1)
    copiados.clear()
    j._copiar_o_conteudo()                       # varios: pergunta
    assert len(perguntas[0]) >= 3                # legenda, foto e link
    assert copiados == [("midia", "")]           # a 2a da lista
    monkeypatch.setattr(jm.dialogos, "escolher_o_que_copiar",
                        lambda pai, rotulos: None)
    copiados.clear()
    j._copiar_o_conteudo()                       # cancelou: nada
    assert copiados == []


# ---------------------------------------------- F5 avisa quando termina
def _ouvir(j, monkeypatch):
    ditas, sons = [], []
    j.fala.falar = lambda t, interromper=False: ditas.append(t)
    monkeypatch.setattr(jm, "bipe", lambda tipo="nova", valor=None,
                        servico="": sons.append(tipo))
    return ditas, sons


def test_f5_fala_e_toca_quando_todas_as_contas_terminam(j, monkeypatch):
    ditas, sons = _ouvir(j, monkeypatch)
    avisos = []
    j.contas.p.atualizar_conversas_avisando = avisos.append
    j._atualizar_conversas()
    assert ditas == ["Atualizando as conversas."] and sons == []
    avisos[0](True)                         # a conta devolveu a lista
    assert ditas[-1] == "Conversas atualizadas."
    assert sons == ["tarefa_pronta"]
    avisos[0](True)                         # aviso repetido nao fala de novo
    assert len(ditas) == 2 and len(sons) == 1


def test_f5_sem_o_aviso_do_provedor_termina_logo(j, monkeypatch):
    ditas, sons = _ouvir(j, monkeypatch)
    j._atualizar_conversas()                # o provedor falso so atualiza
    assert ("atualizar",) in j.contas.p.pedidos
    assert ditas == ["Atualizando as conversas.", "Conversas atualizadas."]
    assert sons == ["tarefa_pronta"]


def test_f5_que_falha_ou_estoura_o_prazo_avisa_com_erro(j, monkeypatch):
    ditas, sons = _ouvir(j, monkeypatch)
    avisos = []
    j.contas.p.atualizar_conversas_avisando = avisos.append
    j._atualizar_conversas()
    avisos[0](False)
    assert sons == ["erro"] and "não terminou" in ditas[-1]
    j._atualizar_conversas()
    rodada = j._f5
    j._conversas_atualizadas(rodada, True)   # o prazo acabou
    assert sons == ["erro", "erro"]
    avisos[1](True)                          # chegou tarde: fica calado
    assert len(sons) == 2


def test_atualizar_sem_avisar_nao_fala_no_fim(j, monkeypatch):
    ditas, sons = _ouvir(j, monkeypatch)
    j._atualizar_conversas(avisar=False)
    assert ditas == [] and sons == []
    assert ("atualizar",) in j.contas.p.pedidos


# ------------------------------------- confirmacoes que podem ser desligadas
def test_confirmacoes_estao_no_botao_da_categoria_interface():
    grupo = [o for o in config.OPCOES if o.grupo == "Confirmações"]
    assert len(grupo) == 8
    assert all(o.categoria == "Interface" and o.padrao is True
               and o.chave.startswith("confirmar_") for o in grupo)


def test_apagar_mensagem_sem_pergunta_quando_desligada(j):
    j.lista_conv.SetSelection(0)
    j._char_hook(Tecla(wx_falso.WXK_RETURN))
    j.b.publicar(ev.MensagensCarregadas("t1", "10", [
        msg("1", "a", conversa="10"), msg("2", "b", conversa="10")]))
    selecionar(j, "2")
    j.cfg.set("confirmar_apagar_mensagens", False)
    antes = len(wx_falso.mensagens)
    wx_falso.resposta_messagebox[0] = wx_falso.NO      # se perguntasse, nao
    j._apagar_mensagem()
    assert "2" not in j.mapa
    assert len(wx_falso.mensagens) == antes            # nao perguntou


def test_perguntar_respeita_a_opcao(j):
    antes = len(wx_falso.mensagens)
    wx_falso.resposta_messagebox[0] = wx_falso.NO
    assert jm.dialogos.perguntar("confirmar_bloqueio", "Bloquear?", "t", 0,
                                 None, j.cfg) == wx_falso.NO
    assert len(wx_falso.mensagens) == antes + 1
    j.cfg.set("confirmar_bloqueio", False)
    assert jm.dialogos.perguntar("confirmar_bloqueio", "Bloquear?", "t", 0,
                                 None, j.cfg) == wx_falso.YES
    assert len(wx_falso.mensagens) == antes + 1
    # sem as configuracoes abertas, le do arquivo
    assert jm.dialogos.perguntar("confirmar_bloqueio", "Bloquear?", "t",
                                 0) == wx_falso.YES


def test_aviso_do_celular_pode_ser_desligado(j):
    antes = len(wx_falso.mensagens)
    j.cfg.set("confirmar_aviso_celular", False)
    assert j._lembrar_celular() is True
    assert len(wx_falso.mensagens) == antes



def test_mesclar_mantem_a_transcricao_quando_a_mensagem_chega_de_novo(j):
    _abrir_com_caixa(j)
    chave = j.atual
    voz = msg("90", "", conversa=chave[1])
    voz.tipo = m.VOZ
    m.atualizar_extras(voz, ia={"genero": "audio", "texto": "texto falado"})
    j._mesclar(chave, [voz])
    de_novo = msg("90", "", conversa=chave[1])
    de_novo.tipo = m.VOZ
    res = j._mesclar(chave, [de_novo])
    x = [y for y in res if y.id == "90"][0]
    assert m.extras_de(x)["ia"]["texto"] == "texto falado"


def test_esc_na_conversa_aberta_pela_busca_global_volta_aos_resultados(
        j, monkeypatch):
    from aurora_social.nucleo import busca_global as bg
    conv = j.indice[("t1", "20")]
    achado = bg.ResultadoChat(conv, "canal", 10, True)
    janelas = []

    class Falso:
        def __init__(self, *a, **k):
            self.restaurado = None
            self.escolhido = ("chat", achado)
            janelas.append(self)

        def restaurar(self, estado):
            self.restaurado = estado

        def estado(self):
            return {"termo": "bolo"}

        def ShowModal(self):
            # a primeira abre o resultado; a que volta so e fechada
            return wx_falso.ID_OK if len(janelas) == 1 else wx_falso.ID_CANCEL

        def Destroy(self):
            pass
    monkeypatch.setattr(jm, "DialogoBuscaGlobal", Falso)
    j._contas_com_busca_global = lambda: [("t1", "Telegram")]
    j._abrir_chat_do_servidor = lambda c: j._abrir_conversa(conv)
    j._busca_global()
    assert j.atual == ("t1", "20") and len(janelas) == 1
    j._fechar_conversa()                         # Esc: volta aos resultados
    assert len(janelas) == 2 and janelas[1].restaurado == {"termo": "bolo"}
    assert j.atual is None and j._busca_global_volta is None
    j._abrir_conversa(conv)                      # aberta por fora: Esc comum
    j._fechar_conversa()
    assert len(janelas) == 2


def test_dialogo_da_busca_global_guarda_e_restaura_o_estado():
    from aurora_social.interface.busca_global import DialogoBuscaGlobal
    from aurora_social.nucleo import busca_global as bg
    conv = m.Conversa("t1", "9", "Canal", "telegram", "canal")
    linhas = [("chat", bg.ResultadoChat(conv, "canal", 10, True), "Canal")]
    d = DialogoBuscaGlobal(None, [("t1", "Tele")], lambda *a: ([], []))
    d.termo.SetValue("bolo")
    d.linhas = linhas
    d.lista.Set(["Canal"])
    d.lista.SetSelection(0)
    estado = d.estado()
    outro = DialogoBuscaGlobal(None, [("t1", "Tele")], lambda *a: ([], []))
    outro.restaurar(estado)
    assert outro.termo.GetValue() == "bolo" and outro.linhas == linhas
    assert outro.lista.GetSelection() == 0


def test_copiar_midia_nao_baixada_baixa_e_copia_quando_chega(jm_midia):
    j = jm_midia
    copiados = []
    original = j._copiar_conteudo
    selecionar(j, "2")
    x = j._mensagem_selecionada()
    j._copiar_conteudo(x, "midia", None)             # ainda nao baixada
    assert j.midias.baixados == ["2"] and j.abrindo == ("t1", "10", "2")
    assert x.chave in j._copia_pendente
    j._copiar_conteudo = lambda y, tipo, valor: copiados.append((y.id, tipo))
    j.b.publicar(ev.MidiaBaixada("t1", "10", "2", "/p/2.jpg"))
    assert copiados == [("2", "midia")] and not j._copia_pendente
    assert not j.abertas                              # copiar nao abre a midia
    j._copiar_conteudo = original


def test_copiar_midia_baixando_desiste_se_der_erro_ou_cancelar(jm_midia):
    j = jm_midia
    selecionar(j, "2")
    x = j._mensagem_selecionada()
    j._copiar_conteudo(x, "midia", None)
    j.b.publicar(ev.MidiaBaixada("t1", "10", "2", erro="falhou"))
    assert not j._copia_pendente
    j._copiar_conteudo(x, "midia", None)
    j.b.publicar(ev.MidiaBaixada("t1", "10", "2", cancelada=True))
    assert not j._copia_pendente


def test_copiar_midia_grande_recusada_na_pergunta_nao_deixa_pendencia(
        jm_midia, monkeypatch):
    j = jm_midia
    monkeypatch.setattr(jm.wx, "MessageBox", lambda *a, **k: jm.wx.NO)
    selecionar(j, "3")                                # 200 MB
    j._copiar_conteudo(j._mensagem_selecionada(), "midia", None)
    assert not j._copia_pendente and not j.midias.baixados


def test_buscar_canais_do_whatsapp_so_aparece_com_conta_do_whatsapp(j):
    menu = j._menu_do_item["busca_canais"]

    def tem():
        return any(i.rotulo.replace("&", "") == "Buscar canais do WhatsApp..."
                   for i in menu.itens)
    j.cfg.salvar_conta({"id": "w1", "servico": "whatsapp"})
    j._ajustar_menu_por_contas()
    assert tem()
    j.cfg.salvar_conta({"id": "w1", "servico": "whatsapp", "ativa": False})
    j._ajustar_menu_por_contas()
    assert not tem()


def test_buscar_canais_sem_conta_conectada_avisa(j, monkeypatch):
    ditas = []
    j.fala.falar = lambda t, interromper=False: ditas.append(t)
    j._contas_com_busca_de_canais = lambda: []
    j._busca_canais()
    assert ditas and "Nenhuma conta do WhatsApp" in ditas[-1]


def test_buscar_canais_abre_a_janela_com_as_funcoes_do_provedor(
        j, monkeypatch):
    from aurora_social.nucleo import canais_whatsapp as cw
    criadas = []

    class Falsa:
        def __init__(self, pai, contas, buscar, seguir, falar=None, cfg=None,
                     ver=None):
            criadas.append((contas, buscar, seguir, ver))

        def ShowModal(self):
            return wx_falso.ID_CANCEL

        def Destroy(self):
            pass
    monkeypatch.setattr(jm, "DialogoBuscaDeCanais", Falsa)
    j._contas_com_busca_de_canais = lambda: [("w1", "Vivo")]
    chamadas = []
    j.contas.provedor = lambda cid: types.SimpleNamespace(
        buscar_canais=lambda *a, **k: chamadas.append(("buscar", a, k)) or [],
        seguir_canal_achado=lambda c: chamadas.append(("seguir", c.id)) or
        (True, "ok"),
        publicacoes_do_canal=lambda c: chamadas.append(("ver", c.id)) or [
            (2, "Texto", "oi", 0)])
    j._busca_canais()
    contas, buscar, seguir, ver = criadas[0]
    assert contas == [("w1", "Vivo")]
    buscar("w1", "bom", "NEWS", "TRENDING", "C9")
    seguir("w1", cw.CanalWA("1@newsletter", "A", "", None, False, False, ""))
    texto = ver("w1", cw.CanalWA("1@newsletter", "A", "", None, False, False,
                                 ""))
    assert "1. Texto: oi" in texto
    assert chamadas == [("buscar", ("bom", "NEWS", "TRENDING"),
                         {"cursor": "C9"}),
                        ("seguir", "1@newsletter"),
                        ("ver", "1@newsletter")]


def test_voz_com_legenda_mostra_e_deixa_copiar_a_legenda():
    voz = m.Mensagem("t1", "10", "v9", autor="Ana", tipo=m.VOZ, segundos=5,
                     texto="ouça com atenção")
    assert m.conteudo(voz) == "mensagem de voz, 5 segundos, legenda: ouça com atenção"
    rotulos = [r for _, r, _ in m.conteudos_copiaveis(voz)]
    assert rotulos == ["Copiar legenda", "Copiar mensagem de voz"]
    sem = m.Mensagem("t1", "10", "v8", autor="Ana", tipo=m.VOZ, segundos=5)
    assert m.conteudo(sem) == "mensagem de voz, 5 segundos"
    assert [r for _, r, _ in m.conteudos_copiaveis(sem)] == [
        "Copiar mensagem de voz"]


def test_link_de_robo_que_nao_existe_diz_o_motivo(j, monkeypatch):
    from aurora_social.nucleo import links_externos as le
    ditas = []
    j.fala.falar = lambda t, interromper=False: ditas.append(t)
    monkeypatch.setattr(jm, "bipe", lambda *a, **k: None)
    info = le.interpretar("https://t.me/RoboQueSumiu?start=x")
    j._link_de_usuario_pronto(
        "t1", None, info, None, False, le.motivo_de_nao_achar(ValueError()))
    assert ditas[-1].startswith("Não encontrei @RoboQueSumiu no Telegram.")
    assert "não existe" in ditas[-1]
    j._link_de_usuario_pronto("t1", None, info, None, False)
    assert ditas[-1] == "Não encontrei @RoboQueSumiu no Telegram."


def test_motivos_de_nao_achar_o_usuario_de_um_link():
    from aurora_social.nucleo import links_externos as le

    class UsernameInvalidError(Exception):
        pass

    class FloodWaitError(Exception):
        seconds = 12
    assert "não existe" in le.motivo_de_nao_achar(ValueError("x"))
    assert "não é um nome válido" in le.motivo_de_nao_achar(
        UsernameInvalidError())
    assert "12 segundos" in le.motivo_de_nao_achar(FloodWaitError())
    assert "não respondeu" in le.motivo_de_nao_achar(TimeoutError())
    assert le.motivo_de_nao_achar(KeyError("k")) == ""


def test_botao_entrar_de_robo_abre_a_conversa_em_vez_de_recusar(
        j, monkeypatch):
    abertos = []
    monkeypatch.setattr(
        j, "_abrir_usuario_do_link",
        lambda conta, prov, info, de_fora: abertos.append(
            (conta, info["usuario"], de_fora)))
    x = m.Mensagem("t1", "10", "3", autor="Canal")
    j._confirmar_entrada(
        x, {"tipo": "entrar", "modo": "publico", "usuario": "LivrosBot"},
        None, {"pessoa": True, "robo": True, "nome": "Livros"})
    assert abertos == [("t1", "LivrosBot", False)]


def test_robo_sem_conversa_oferece_iniciar_e_manda_o_start(j, monkeypatch):
    from aurora_social.nucleo import links_externos as le
    iniciados, perguntas = [], []

    class Prov:
        def iniciar_robo(self, conversa_id, parametro):
            iniciados.append((conversa_id, parametro))
    monkeypatch.setattr(jm.threading, "Thread", type(
        "T", (), {"__init__": lambda s, target=None, args=(), **k:
                  setattr(s, "f", lambda: target(*args)),
                  "start": lambda s: s.f()}))
    monkeypatch.setattr(j, "_abrir_conversa_do_link", lambda *a, **k: None)
    monkeypatch.setattr(
        jm.wx, "MessageBox",
        lambda texto, *a, **k: perguntas.append(texto) or jm.wx.YES)
    achado = {"id": "777", "nome": "Livros", "tipo": "privada", "robo": True}
    info = le.interpretar("https://t.me/LivrosBot")
    j._link_de_usuario_pronto("t1", Prov(), info, achado, False)
    assert iniciados == [("777", "")]
    assert "Iniciar o robô" in perguntas[0]
    # com conversa ja existente, nao pergunta
    perguntas.clear()
    iniciados.clear()
    j.cache[("t1", "777")] = [m.Mensagem("t1", "777", "1", autor="Livros")]
    j._link_de_usuario_pronto("t1", Prov(), info, achado, False)
    assert perguntas == [] and iniciados == []


# ------------------------------------------------ mensagens agendadas
editaveis = []


def _dialogo_de_agendar(monkeypatch, resultado, resposta):
    from aurora_social.interface import agendadas as ja
    criados = []
    del editaveis[:]

    class Dialogo:
        def __init__(self, pai, destino, texto="", **k):
            criados.append((destino, texto))
            editaveis.append(k.get("editar_texto", True))

        def ShowModal(self):
            return resposta

        def escolhido(self):
            return resultado

        def Destroy(self):
            pass
    monkeypatch.setattr(ja, "DialogoAgendar", Dialogo)
    return criados


class _ThreadAgendar:
    def __init__(self, target=None, args=(), **k):
        self.target, self.args = target, args

    def start(self):
        self.target(*self.args)


def test_agendar_sem_servico_avisa(j):
    _abrir_com_caixa(j)
    j.estados["t1"] = ev.CONECTADA
    j.contas.p.PODE_AGENDAR = False
    ditas = []
    j.fala.falar = lambda t, interromper=False: ditas.append(t)
    j._agendar_mensagem()
    assert ditas[-1] == "Este serviço ainda não agenda mensagens."


def test_agendar_leva_o_texto_da_caixa_e_limpa_ao_dar_certo(j, monkeypatch):
    from datetime import datetime, timedelta
    _abrir_com_caixa(j)
    j.estados["t1"] = ev.CONECTADA
    j.contas.p.PODE_AGENDAR = True
    pedidos = []
    j.contas.p.agendar_texto = lambda c, t, q, r="", mencoes=None: \
        pedidos.append((c, t, q, r)) or (True, "")
    quando = datetime.now() + timedelta(days=1)
    criados = _dialogo_de_agendar(monkeypatch, ("bom dia", quando),
                                  jm.wx.ID_OK)
    monkeypatch.setattr(jm.threading, "Thread", _ThreadAgendar)
    ditas = []
    j.fala.falar = lambda t, interromper=False: ditas.append(t)
    j.caixa.SetValue("bom dia")
    j._agendar_mensagem()
    assert criados[0][1] == "bom dia"               # a janela abre com o texto
    assert editaveis == [False]                     # ja digitado: so leitura
    assert pedidos == [("20", "bom dia", quando, "")]
    assert j.caixa.GetValue() == ""
    assert ditas[-1].startswith("Mensagem agendada para amanhã às ")


def test_agendar_que_falha_mantem_o_texto_na_caixa(j, monkeypatch):
    from datetime import datetime, timedelta
    _abrir_com_caixa(j)
    j.estados["t1"] = ev.CONECTADA
    j.contas.p.PODE_AGENDAR = True
    j.contas.p.agendar_texto = lambda *a, **k: (False, "sem conexão")
    _dialogo_de_agendar(monkeypatch,
                        ("oi", datetime.now() + timedelta(days=1)),
                        jm.wx.ID_OK)
    monkeypatch.setattr(jm.threading, "Thread", _ThreadAgendar)
    ditas = []
    j.fala.falar = lambda t, interromper=False: ditas.append(t)
    j.caixa.SetValue("oi")
    j._agendar_mensagem()
    assert j.caixa.GetValue() == "oi"
    assert "Não consegui agendar: sem conexão" in ditas[-1]


def test_agendar_cancelado_nao_agenda(j, monkeypatch):
    _abrir_com_caixa(j)
    j.estados["t1"] = ev.CONECTADA
    j.contas.p.PODE_AGENDAR = True
    pedidos = []
    j.contas.p.agendar_texto = lambda *a, **k: pedidos.append(a) or (True, "")
    _dialogo_de_agendar(monkeypatch, None, jm.wx.ID_CANCEL)
    j.caixa.SetValue("oi")
    j._agendar_mensagem()
    assert pedidos == [] and j.caixa.GetValue() == "oi"


def test_ver_agendadas_abre_a_lista_com_as_funcoes_do_provedor(j, monkeypatch):
    from datetime import datetime
    from aurora_social.interface import agendadas as ja
    _abrir_com_caixa(j)
    j.estados["t1"] = ev.CONECTADA
    j.contas.p.PODE_AGENDAR = True
    chamadas = []
    j.contas.p.agendadas = lambda c: chamadas.append(("lista", c)) or []
    j.contas.p.mudar_horario_agendada = lambda c, i, q: \
        chamadas.append(("mudar", c, i)) or (True, "")
    j.contas.p.cancelar_agendadas = lambda c, ids: \
        chamadas.append(("cancelar", c, ids)) or (True, "")
    criadas = []

    class Falsa:
        def __init__(self, pai, destino, carregar, mudar, cancelar, **k):
            criadas.append((destino, carregar, mudar, cancelar))

        def ShowModal(self):
            return jm.wx.ID_CANCEL

        def Destroy(self):
            pass
    monkeypatch.setattr(ja, "DialogoAgendadas", Falsa)
    j._ver_agendadas()
    _, carregar, mudar, cancelar = criadas[0]
    carregar()
    mudar({"id": 8}, datetime(2026, 11, 20, 8, 0))
    cancelar({"id": 8})
    assert chamadas == [("lista", "20"), ("mudar", "20", 8),
                        ("cancelar", "20", [8])]


# ------------------------------------------------ leitura com a janela sem foco
def test_mensagem_na_conversa_aberta_com_janela_sem_foco_marca_lida_ao_voltar(
        j, monkeypatch):
    j._abrir_conversa(j.indice[("t1", "20")])
    j.estados["t1"] = ev.CONECTADA
    j.contas.p.pedidos.clear()
    monkeypatch.setattr(j, "IsActive", lambda: False)
    c = j.indice[("t1", "20")]
    j.b.publicar(ev.MensagemNova(msg("7", "chegou", conversa="20"), c))
    assert ("lida", "20") not in j.contas.p.pedidos     # sem foco: espera
    assert ("t1", "20") in j._leitura_pendente
    j._ao_ativar(types.SimpleNamespace(GetActive=lambda: True,
                                       Skip=lambda: None))
    assert ("lida", "20") in j.contas.p.pedidos
    assert not j._leitura_pendente
    # voltar de novo nao repete
    j.contas.p.pedidos.clear()
    j._ao_ativar(types.SimpleNamespace(GetActive=lambda: True,
                                       Skip=lambda: None))
    assert j.contas.p.pedidos == []


def test_abrir_conversa_com_leitura_pendente_avisa_a_conta(j):
    j.estados["t1"] = ev.CONECTADA
    j._leitura_pendente.add(("t1", "10"))
    j.indice[("t1", "10")].nao_lidas = 0
    j.contas.p.pedidos.clear()
    j._abrir_conversa(j.indice[("t1", "10")])
    assert ("lida", "10") in j.contas.p.pedidos
    assert ("t1", "10") not in j._leitura_pendente


def test_abrir_conversa_com_pendencia_da_conta_avisa_mesmo_sem_nao_lidas(j):
    j.estados["t1"] = ev.CONECTADA
    j.contas.p.precisa_de_leitura = lambda cid: cid == "10"
    j.indice[("t1", "10")].nao_lidas = 0
    j.contas.p.pedidos.clear()
    j._abrir_conversa(j.indice[("t1", "10")])
    assert ("lida", "10") in j.contas.p.pedidos
    j.contas.p.pedidos.clear()
    j._abrir_conversa(j.indice[("t1", "20")])
    assert ("lida", "20") not in j.contas.p.pedidos


# ------------------------------------------------ agenda do WhatsApp (daqui)
def _provedor_de_agenda_local(j):
    """O provedor falso vira um de agenda propria, com o que a janela usa."""
    p = j.contas.p
    p.AGENDA_LOCAL = True
    p.PODE_AGENDAR = True
    p.conta = types.SimpleNamespace(id="t1")
    p.enviadas, p.descartadas = [], []
    p.enviar_agendada = lambda i: p.enviadas.append(i) or True
    p.descartar_agendadas = lambda ids: p.descartadas.extend(ids)
    j.estados["t1"] = ev.CONECTADA
    return p


def test_agenda_propria_envia_o_que_chegou_na_hora(j):
    p = _provedor_de_agenda_local(j)
    p.vencidas_da_agenda = lambda agora, tol: (
        [{"id": 1, "conversa_id": "10", "texto": "oi", "quando": 0}], [])
    j._conferir_agendadas(repetir=False)
    assert p.enviadas == [1]


def test_agenda_propria_pergunta_sobre_as_atrasadas(j, monkeypatch):
    p = _provedor_de_agenda_local(j)
    atrasadas = [{"id": 3, "conversa_id": "10", "texto": "oi", "quando": 1.0},
                 {"id": 4, "conversa_id": "10", "texto": "tchau",
                  "quando": 2.0}]
    p.vencidas_da_agenda = lambda agora, tol: ([], list(atrasadas))
    perguntas, ditas = [], []
    j.fala.falar = lambda t, interromper=False: ditas.append(t)
    for resposta, enviadas, descartadas, fala in (
            (jm.wx.YES, [3, 4], [], "Enviando."),
            (jm.wx.NO, [], [3, 4], "Descartadas."),
            (jm.wx.CANCEL, [], [], "Ficaram na lista de Mensagens "
                                   "agendadas.")):
        p.enviadas.clear()
        p.descartadas.clear()
        monkeypatch.setattr(jm.wx, "MessageBox", lambda texto, *a, **k:
                            perguntas.append(texto) or resposta)
        j._conferir_agendadas(repetir=False)
        assert p.enviadas == enviadas and p.descartadas == descartadas
        assert ditas[-1] == fala
    assert "2 mensagens agendadas" in perguntas[0]
    assert "Sim: enviar agora" in perguntas[0]


def test_agenda_propria_nao_age_sem_conexao(j):
    p = _provedor_de_agenda_local(j)
    j.estados["t1"] = ev.DESCONECTADA
    chamou = []
    p.vencidas_da_agenda = lambda *a: chamou.append(1) or ([], [])
    j._conferir_agendadas(repetir=False)
    assert chamou == []


def test_agendar_no_whatsapp_avisa_que_o_aurora_social_precisa_estar_aberto(
        j, monkeypatch):
    from datetime import datetime, timedelta
    p = _provedor_de_agenda_local(j)
    _abrir_com_caixa(j)
    p.agendar_texto = lambda *a, **k: (True, "")
    abertas = []
    from aurora_social.interface import agendadas as ja

    class Dialogo:
        def __init__(self, pai, destino, texto="", local=False, **k):
            abertas.append(local)

        def ShowModal(self):
            return jm.wx.ID_OK

        def escolhido(self):
            return "oi", datetime.now() + timedelta(days=1)

        def Destroy(self):
            pass
    monkeypatch.setattr(ja, "DialogoAgendar", Dialogo)
    monkeypatch.setattr(jm.threading, "Thread", _ThreadAgendar)
    ditas = []
    j.fala.falar = lambda t, interromper=False: ditas.append(t)
    j.caixa.SetValue("oi")
    j._agendar_mensagem()
    assert abertas == [True]
    assert "precisa estar aberto e conectado" in ditas[-1]


def test_midia_ganha_botoes_depois_da_lista_e_eles_agem(jm_midia):
    j = jm_midia
    selecionar(j, "2")
    j._atualizar_botoes()
    rotulos = [b.GetLabel() for b in j.botoes_midia
               if getattr(b, "visivel", False)]
    assert rotulos[:3] == ["Abrir a foto", "Baixar a mídia sem abrir",
                           "Copiar foto"]
    j._tocar_botao_midia(1)                       # baixar sem abrir
    assert j.midias.baixados == ["2"]
    selecionar(j, "1")                            # texto: sem botoes
    j._atualizar_botoes()
    assert not any(getattr(b, "visivel", False) for b in j.botoes_midia)


def test_botoes_depois_da_lista_podem_ser_ocultados(jm_midia):
    j = jm_midia
    j.cfg.set("botoes_midia", False)
    selecionar(j, "2")
    j._atualizar_botoes()
    assert not any(getattr(b, "visivel", False) for b in j.botoes_midia)
    j._aplicar_opcao("botoes_midia", True)        # volta na hora
    assert any(getattr(b, "visivel", False) for b in j.botoes_midia)


def test_esc_num_botao_depois_da_lista_vale_o_mesmo_que_na_lista(jm_midia):
    j = jm_midia
    selecionar(j, "2")
    j._atualizar_botoes()
    j.botoes_midia[0].SetFocus()
    j._char_hook(Tecla(wx_falso.WXK_ESCAPE))
    assert wx_falso._foco[0] is j.lista_conv      # fechou a conversa


def _pacotes_falsos(monkeypatch, tmp_path, j):
    """Dois pacotes (Cristal, Marimba) com um som de nova e um de reacao."""
    from aurora_social.nucleo import pacotes_de_som as pk
    from aurora_social.interface import detalhes as jd

    for nome, conteudo in (("cristal", b"C"), ("marimba", b"M")):
        pasta = tmp_path / nome
        pasta.mkdir()
        (pasta / "nova.wav").write_bytes(b"nova-" + conteudo)
        (pasta / "reacao_recebida.wav").write_bytes(b"reacao-" + conteudo)
    conversas = tmp_path / "conversas"
    conversas.mkdir()
    monkeypatch.setattr(pk.config, "pasta", lambda *a: str(conversas))
    monkeypatch.setattr(pk, "_pasta_da_casa",
                        lambda pid: str(tmp_path / pid))
    monkeypatch.setattr(pk, "NOMES_DA_CASA",
                        {"cristal": "Cristal", "marimba": "Marimba"})
    monkeypatch.setattr(pk, "NOMES_FIXOS", {"padrao": "Padrão", "cristal":
                        "Cristal", "marimba": "Marimba"})
    monkeypatch.setattr(pk, "listar", lambda: list(pk.NOMES_FIXOS.items()))
    monkeypatch.setattr(jd, "bipe", lambda *a, **k: None)
    monkeypatch.setattr(j.fala, "falar", lambda *a, **k: None)
    j.cfg.set("pacote_de_sons", "marimba")
    return pk, jd


def test_dialogo_do_som_da_conversa_escolhe_evento_e_depois_o_pacote(
        j, monkeypatch, tmp_path):
    """Primeiro o evento; a lista traz o som desse evento em cada pacote
    (o ativo primeiro). Cada evento guarda o seu som na conversa."""
    pk, jd = _pacotes_falsos(monkeypatch, tmp_path, j)
    conv = j.indice[("t1", "20")]
    conv.tipo = "privada"
    try:
        d = jd.DialogoSomDaConversa(None, j, conv)
        rotulos = d.cx_evento.itens
        assert rotulos[0].startswith("Mensagem recebida")
        assert not any("menção" in r.lower() for r in rotulos)   # so grupo
        assert d.cx_escolha.itens == ["Marimba", "Cristal"]     # ativo 1o
        d.cx_escolha.SetSelection(1)
        d._escolher()                                  # nova: Cristal
        assert pk.arquivo_da_conversa(j.cfg, conv.chave) != ""
        assert pk.arquivo_da_conversa(j.cfg, conv.chave,
                                      "reacao_recebida") == ""
        i = next(n for n, r in enumerate(rotulos) if "reação" in r.lower())
        d.cx_evento.SetSelection(i)
        d._mostrar()                                   # outro evento
        assert d.cx_escolha.GetSelection() == -1       # ainda sem som
        d.cx_escolha.SetSelection(0)
        d._escolher()                                  # reacao: Marimba
        assert open(pk.arquivo_da_conversa(
            j.cfg, conv.chave, "reacao_recebida"), "rb").read() == \
            b"reacao-M"
        assert pk.quantos_sons_da_conversa(j.cfg, conv.chave) == 2
        d2 = jd.DialogoSomDaConversa(None, j, conv)    # reabre
        assert d2.cx_escolha.GetSelection() == 1       # nova: Cristal
        d2.cx_evento.SetSelection(i)
        d2._mostrar()
        assert d2.cx_escolha.GetSelection() == 0       # reacao: Marimba
        d2.remover()
        assert pk.arquivo_da_conversa(j.cfg, conv.chave,
                                      "reacao_recebida") == ""
    finally:
        for e in pk.EVENTOS_DA_CONVERSA:
            pk.remover_som_da_conversa(j.cfg, conv.chave, e)


def test_dialogo_do_som_da_conversa_mostra_os_sons_do_pacote(
        j, monkeypatch, tmp_path):
    """A terceira lista traz os sons do pacote marcado na segunda, em
    ordem; escolher um define o som do evento, sem falar por cima do
    NVDA (que ja anuncia cada item)."""
    pk, jd = _pacotes_falsos(monkeypatch, tmp_path, j)
    conv = j.indice[("t1", "20")]
    conv.tipo = "privada"
    ditas = []
    monkeypatch.setattr(j.fala, "falar", lambda t, **k: ditas.append(t))
    try:
        d = jd.DialogoSomDaConversa(None, j, conv)
        # sem som proprio, a segunda nao marca nada: a terceira traz o
        # pacote ativo (Marimba)
        assert d.cx_escolha.itens == ["Marimba", "Cristal"]
        assert d.cx_escolha.GetSelection() == -1
        assert d._pacote_da_lista == "marimba"
        assert d.cx_pacote.itens == ["nova.wav", "reacao_recebida.wav"]
        d.cx_pacote.SetSelection(0)
        d._escolher_pacote()                 # nova: o nova.wav do pacote
        assert pk.arquivo_da_conversa(j.cfg, conv.chave) != ""
        assert open(pk.arquivo_da_conversa(j.cfg, conv.chave),
                    "rb").read() == b"nova-M"
        assert ditas == []                   # so o NVDA anuncia os itens
        # marcando Cristal na segunda, a terceira passa a mostrar Cristal
        d.cx_escolha.SetSelection(1)
        d._escolher()
        assert d._pacote_da_lista == "cristal"
        assert d._sons_do_pacote[0][1] == str(
            tmp_path / "cristal" / "nova.wav")
        d2 = jd.DialogoSomDaConversa(None, j, conv)  # reabre: o pacote dela
        assert d2.cx_escolha.GetSelection() == 1     # nova: Cristal
        assert d2._pacote_da_lista == "cristal"
        assert d2.cx_pacote.itens == ["nova.wav", "reacao_recebida.wav"]
    finally:
        for e in pk.EVENTOS_DA_CONVERSA:
            pk.remover_som_da_conversa(j.cfg, conv.chave, e)


def test_grupo_tem_o_evento_de_mencao_na_lista(j, monkeypatch, tmp_path):
    pk, jd = _pacotes_falsos(monkeypatch, tmp_path, j)
    conv = j.indice[("t1", "20")]
    conv.tipo = "grupo"
    d = jd.DialogoSomDaConversa(None, j, conv)
    assert any("menção" in r.lower() for r in d.cx_evento.itens)


def test_reacao_e_voto_usam_o_som_proprio_da_conversa(j, monkeypatch,
                                                      tmp_path):
    from aurora_social.nucleo import pacotes_de_som as pk
    origem = tmp_path / "meu.ogg"
    origem.write_bytes(b"som")
    conv = j.indice[("t1", "20")]
    pk.config.pasta("sons", "conversas")
    try:
        for evento in ("reacao_recebida", "voto_enquete",
                       "mencao_ou_resposta", "nova_aberta"):
            arquivo = pk.definir_som_da_conversa(j.cfg, conv.chave,
                                                 str(origem), evento)
            assert pk.arquivo_da_conversa(j.cfg, conv.chave, evento) == \
                arquivo
        assert pk.arquivo_da_conversa(j.cfg, conv.chave) == ""   # nova nao
    finally:
        for e in pk.EVENTOS_DA_CONVERSA:
            pk.remover_som_da_conversa(j.cfg, conv.chave, e)


def test_agendar_com_anexos_agenda_cada_arquivo_e_a_legenda_na_primeira(
        j, monkeypatch, tmp_path):
    from datetime import datetime, timedelta
    from aurora_social.midia.envio import Anexo
    _abrir_com_caixa(j)
    j.estados["t1"] = ev.CONECTADA
    j.contas.p.PODE_AGENDAR = True
    arq = tmp_path / "a.jpg"
    arq.write_bytes(b"x")
    foto = Anexo(str(arq), m.FOTO, "a.jpg", "image/jpeg", 1)
    doc = Anexo(str(arq), m.DOCUMENTO, "d.pdf", "application/pdf", 1)
    j.anexos[:] = [foto, doc]
    feitos = []
    j.contas.p.agendar_arquivo = lambda c, a, leg, q, r="", mencoes=None:         feitos.append((c, a.tipo, leg, q, r)) or (True, "")
    textos = []
    j.contas.p.agendar_texto = lambda *a, **k: textos.append(a) or (True, "")
    quando = datetime.now() + timedelta(days=1)
    criados = []
    _dialogo_de_agendar(monkeypatch, ("olha", quando), jm.wx.ID_OK)
    monkeypatch.setattr(jm.threading, "Thread", _ThreadAgendar)
    ditas = []
    j.fala.falar = lambda t, interromper=False: ditas.append(t)
    j.caixa.SetValue("olha")
    j._agendar_mensagem()
    assert feitos == [("20", m.FOTO, "olha", quando, ""),
                      ("20", m.DOCUMENTO, "", quando, "")]
    assert textos == []                    # a legenda ja levou o texto
    assert j.anexos == [] and j.caixa.GetValue() == ""
    assert "(2 mídias)" in ditas[-1]


def test_agendar_so_audio_no_whatsapp_manda_o_texto_depois(
        j, monkeypatch, tmp_path):
    from datetime import datetime, timedelta
    from aurora_social.midia.envio import Anexo
    _abrir_com_caixa(j)
    j.estados["t1"] = ev.CONECTADA
    j.contas.p.PODE_AGENDAR = True
    monkeypatch.setattr(j, "_aceita_legenda", lambda tipo: False)
    arq = tmp_path / "a.ogg"
    arq.write_bytes(b"x")
    j.anexos[:] = [Anexo(str(arq), m.AUDIO, "a.ogg", "audio/ogg", 1)]
    feitos, textos = [], []
    j.contas.p.agendar_arquivo = lambda c, a, leg, q, r="", mencoes=None:         feitos.append(leg) or (True, "")
    j.contas.p.agendar_texto = lambda c, t, q, r="", mencoes=None:         textos.append(t) or (True, "")
    _dialogo_de_agendar(monkeypatch,
                        ("depois", datetime.now() + timedelta(days=1)),
                        jm.wx.ID_OK)
    monkeypatch.setattr(jm.threading, "Thread", _ThreadAgendar)
    j.fala.falar = lambda t, interromper=False: None
    j.caixa.SetValue("depois")
    j._agendar_mensagem()
    assert feitos == [""] and textos == ["depois"]
    assert j.caixa.GetValue() == "" and j.anexos == []


def test_agendar_com_anexos_que_falha_no_segundo_deixa_o_resto(
        j, monkeypatch, tmp_path):
    from datetime import datetime, timedelta
    from aurora_social.midia.envio import Anexo
    _abrir_com_caixa(j)
    j.estados["t1"] = ev.CONECTADA
    j.contas.p.PODE_AGENDAR = True
    arq = tmp_path / "a.jpg"
    arq.write_bytes(b"x")
    a1 = Anexo(str(arq), m.FOTO, "1.jpg", "image/jpeg", 1)
    a2 = Anexo(str(arq), m.FOTO, "2.jpg", "image/jpeg", 2)
    j.anexos[:] = [a1, a2]
    chamadas = []

    def agendar(c, a, leg, q, r="", mencoes=None):
        chamadas.append(a.nome)
        return (True, "") if len(chamadas) == 1 else (False, "sem espaço")
    j.contas.p.agendar_arquivo = agendar
    _dialogo_de_agendar(monkeypatch,
                        ("", datetime.now() + timedelta(days=1)),
                        jm.wx.ID_OK)
    monkeypatch.setattr(jm.threading, "Thread", _ThreadAgendar)
    ditas = []
    j.fala.falar = lambda t, interromper=False: ditas.append(t)
    j._agendar_mensagem()
    assert chamadas == ["1.jpg", "2.jpg"]
    assert j.anexos == [a2]
    assert "sem espaço" in ditas[-1] and "1 já ficou agendado" in ditas[-1]


def test_botao_agendar_envio_fica_logo_depois_de_enviar_e_agenda(j,
                                                                 monkeypatch):
    botoes = list(j.botoes_envio)
    assert botoes[botoes.index(j.botao_enviar) + 1] is j.botao_agendar
    assert j.botao_agendar.label.startswith("Agendar envio")
    assert j.botao_agendar in [c[0] for c in j._controles_atalho]


def _bot_tradutor(j, monkeypatch, respostas):
    """Liga o bot tradutor e devolve (pedidos, falas, provedor)."""
    j.cfg.set("ia_ordem", {"traducao": ["bot:traducao"]})
    j.cfg.set("ia_bot_traducao_nome", "@tradutor")
    pedidos = []

    def perguntar(bot, texto, idioma=None, **k):
        pedidos.append((bot, texto, idioma))
        r = respostas.pop(0)
        if isinstance(r, Exception):
            raise r
        return r
    prov = j.contas.p
    prov.perguntar_bot_texto = perguntar
    monkeypatch.setattr(j, "_conta_para_bot", lambda: prov)
    monkeypatch.setattr(jm.threading, "Thread", _ThreadAgendar)
    falas = []
    j.fala.falar = lambda t, interromper=False: falas.append(t)
    return pedidos, falas, prov


def test_traduzir_o_texto_digitado_pelo_bot_pergunta_o_idioma_e_o_repassa(
        j, monkeypatch):
    pedidos, falas, _ = _bot_tradutor(j, monkeypatch, ["Good morning"])
    monkeypatch.setattr(j, "_idioma_de_traducao", lambda: "English")
    _abrir_com_caixa(j)
    j.caixa.SetValue("Bom dia")
    j._ia_traduzir_caixa()
    assert pedidos == [("@tradutor", "Bom dia", "English")]
    assert j.caixa.GetValue() == "Good morning"
    assert "Good morning" in falas[-1] and not j._ia_texto_ocupada


def test_bot_tradutor_que_falha_segue_pelos_provedores(j, monkeypatch):
    pedidos, falas, _ = _bot_tradutor(
        j, monkeypatch, [RuntimeError("o bot não respondeu a tempo")])
    chamadas = []
    perguntas = []
    monkeypatch.setattr(j, "_idioma_de_traducao",
                        lambda: perguntas.append(1) or "English")
    monkeypatch.setattr(j, "_ia_texto", lambda op, texto, pronto, **k:
                        chamadas.append((texto, k)))
    _abrir_com_caixa(j)
    j.caixa.SetValue("Bom dia")
    j._ia_traduzir_caixa()
    assert pedidos == [("@tradutor", "Bom dia", "English")]
    assert chamadas == [("Bom dia", {"destino": "English", "tarefa": "traducao"})]
    assert len(perguntas) == 1               # o idioma e perguntado uma vez
    assert "não traduziu" in " ".join(falas)
    assert not j._ia_texto_ocupada


def test_sem_a_opcao_ou_sem_nome_a_traducao_segue_so_pelos_provedores(
        j, monkeypatch):
    chamadas = []
    monkeypatch.setattr(j, "_idioma_de_traducao", lambda: "English")
    monkeypatch.setattr(j, "_ia_texto", lambda op, texto, pronto, **k:
                        chamadas.append(texto))
    _abrir_com_caixa(j)
    j.caixa.SetValue("Bom dia")
    j.cfg.set("ia_ordem", {})
    j.cfg.set("ia_bot_traducao_nome", "@tradutor")
    j._ia_traduzir_caixa()
    j.cfg.set("ia_ordem", {"traducao": ["bot:traducao"]})
    j.cfg.set("ia_bot_traducao_nome", "")
    j._ia_traduzir_caixa()
    assert chamadas == ["Bom dia", "Bom dia"]


def test_traduzir_a_mensagem_selecionada_pelo_bot_mostra_a_traducao(
        j, monkeypatch):
    pedidos, falas, _ = _bot_tradutor(j, monkeypatch, ["Hello"])
    mostradas = []
    monkeypatch.setattr(jm.dialogos, "mostrar_texto",
                        lambda pai, titulo, texto, *a, **k:
                        mostradas.append((titulo, texto)))
    monkeypatch.setattr(j, "_mensagem_selecionada", lambda: object())
    monkeypatch.setattr(j, "_texto_para_ia", lambda x: "Olá")
    monkeypatch.setattr(j, "_idioma_de_traducao", lambda: "English")
    j._ia_traduzir_mensagem()
    assert pedidos == [("@tradutor", "Olá", "English")]
    assert mostradas == [("Tradução da mensagem", "Hello")]


def test_manter_posicao_das_fixadas_ignora_a_atividade_mas_nao_as_outras(j):
    def conv(id_, fixada, data):
        return m.Conversa("t1", id_, "Conv " + id_, "telegram", "privada",
                          fixada=fixada, data=data)
    j.indice.clear()
    for c in (conv("A", True, 100), conv("B", True, 300), conv("C", True, 200),
              conv("D", False, 900), conv("E", False, 800)):
        j.indice[c.chave] = c
    j.cfg.set("ordem_das_fixadas", [])
    nomes = lambda: [c.id for c in j.conversas]
    j.cfg.set("manter_posicao_fixadas", False)
    j._ordenar()
    assert nomes() == ["B", "C", "A", "D", "E"]       # fixadas por atividade
    j.cfg.set("manter_posicao_fixadas", True)
    j._ordenar()
    assert nomes() == ["B", "C", "A", "D", "E"]       # parte da ordem atual
    j.indice[("t1", "A")].data = 1000                  # A recebe mensagem
    j.indice[("t1", "E")].data = 2000                  # E tambem, mas nao fixada
    j._ordenar()
    assert nomes() == ["B", "C", "A", "E", "D"]       # A nao subiu; E subiu
    j.indice[("t1", "D")].fixada = True                # D fixada agora
    j._ordenar()
    assert nomes()[0] == "D" and nomes()[1:4] == ["B", "C", "A"]
    j.indice[("t1", "C")].fixada = False               # C desafixada
    j._ordenar()
    assert nomes() == ["D", "B", "A", "C", "E"] or \
        nomes()[:3] == ["D", "B", "A"]
    assert j.cfg.get("ordem_das_fixadas")[:3] == ["t1|D", "t1|B", "t1|A"]
    # o filtro nao desfaz a ordem guardada de quem ficou de fora
    guardada = list(j.cfg.get("ordem_das_fixadas"))
    j.busca = "zzz"
    j._ordenar()
    assert j.cfg.get("ordem_das_fixadas") == guardada


def test_marcar_a_opcao_das_fixadas_reordena_a_lista_na_hora(j, monkeypatch):
    chamadas = []
    monkeypatch.setattr(j, "_ordenar", lambda: chamadas.append("ordenar"))
    monkeypatch.setattr(j, "_preencher_conversas",
                        lambda *a, **k: chamadas.append("preencher"))
    j._aplicar_opcao("manter_posicao_fixadas", True)
    assert j.cfg.get("manter_posicao_fixadas") is True
    assert chamadas == ["ordenar", "preencher"]


class _ThreadDireta:
    def __init__(self, target=None, args=(), **k):
        self.t, self.a = target, args

    def start(self):
        self.t(*self.a)


def _com_celular(j, monkeypatch):
    """A conta t1 apaga no celular; devolve a lista dos pedidos de limpeza."""
    pedidos = []
    prov = j.contas.provedor("t1")
    prov.APAGA_NA_CONTA = True
    prov.limpar_conversa = lambda cid, ultima: pedidos.append(cid) or True
    j.estados["t1"] = ev.CONECTADA
    monkeypatch.setattr(jm.threading, "Thread", _ThreadDireta)
    return pedidos


def test_onde_tambem_depende_do_servico(j):
    tele = j.indice[("t1", "20")]
    zap = m.Conversa("w1", "30", "Zap", "whatsapp", "privada", data=AGORA)
    assert j._onde_tambem([tele]) == "na conta do Telegram"
    assert j._onde_tambem([zap]) == "no celular"
    assert j._onde_tambem([tele, zap]) == "na conta"


def test_lembrar_celular_pula_o_aviso_so_com_telegram(j, monkeypatch):
    tele = j.indice[("t1", "20")]
    zap = m.Conversa("w1", "30", "Zap", "whatsapp", "privada", data=AGORA)
    avisos = []
    monkeypatch.setattr(jm.wx, "MessageBox",
                        lambda *a, **k: avisos.append(a) or jm.wx.OK)
    assert j._lembrar_celular(convs=[tele]) is True
    assert avisos == []                       # so Telegram: sem aviso
    assert j._lembrar_celular(convs=[tele, zap]) is True
    assert len(avisos) == 1                   # tem WhatsApp: avisa


def test_perguntar_para_todos_so_pergunta_quando_o_servico_deixa(
        j, monkeypatch):
    tele = j.indice[("t1", "20")]
    zap = m.Conversa("w1", "30", "Zap", "whatsapp", "privada", data=AGORA)
    prov_t1 = j.contas.provedor("t1")
    prov_t1.APAGA_PARA_TODOS = False
    assert j._perguntar_para_todos([zap]) is False   # whatsapp nunca pergunta
    chamadas = []
    monkeypatch.setattr(jm.wx, "MessageBox",
                        lambda *a, **k: chamadas.append(a) or jm.wx.YES)
    prov_t1.APAGA_PARA_TODOS = True
    assert j._perguntar_para_todos([tele]) is True
    assert len(chamadas) == 1
    assert "administrador" not in chamadas[0][0]   # privada: sem o aviso
    tele_grupo = m.Conversa("t1", "21", "Grupo", "telegram", "grupo",
                            data=AGORA)
    chamadas.clear()
    assert j._perguntar_para_todos([tele_grupo]) is True
    assert "administrador" in chamadas[0][0]


def test_kw_para_todos_so_manda_ao_servico_que_aceita(j):
    prov_t1 = j.contas.provedor("t1")
    prov_t1.APAGA_PARA_TODOS = True
    assert j._kw_para_todos(prov_t1, True) == {"para_todos": True}
    prov_t1.APAGA_PARA_TODOS = False
    assert j._kw_para_todos(prov_t1, True) == {}


def test_item_limpar_a_conversa_fica_no_menu_conversas_e_age_na_em_foco(
        j, monkeypatch):
    assert "limpar_conversa" in j.itens
    menu = j._menu_do_item["limpar_conversa"]
    assert menu is j._menu_do_item["silenciar"]
    chamadas = []
    monkeypatch.setattr(j, "_conversa_em_foco",
                        lambda: j.indice[("t1", "20")])
    monkeypatch.setattr(j, "_limpar_conversa",
                        lambda c: chamadas.append(c.id))
    j._limpar_conversa_do_menu()
    assert chamadas == ["20"]
    monkeypatch.setattr(j, "_conversa_em_foco", lambda: None)
    falas = []
    j.fala.falar = lambda t, interromper=False: falas.append(t)
    j._limpar_conversa_do_menu()
    assert chamadas == ["20"] and falas[-1] == "Nenhuma conversa selecionada."


def test_limpar_conversa_com_a_confirmacao_desligada_limpa_aqui_e_no_celular(
        j, monkeypatch):
    conv = j.indice[("t1", "20")]
    j.banco.salvar_mensagens([m.Mensagem("t1", "20", "L1", texto="oi")])
    pedidos = _com_celular(j, monkeypatch)
    j.cfg.set("confirmar_limpar_conversa", False)
    j.cfg.set("confirmar_aviso_celular", False)
    monkeypatch.setattr(j, "_perguntar_celular", lambda *a: pytest.fail(
        "nao devia perguntar"))
    j._limpar_conversa(conv)
    assert pedidos == ["20"]                       # tambem no celular
    assert not j.banco.mensagens("t1", "20", 1)    # e aqui


def test_limpar_conversa_com_a_confirmacao_ligada_ainda_pergunta(
        j, monkeypatch):
    conv = j.indice[("t1", "20")]
    j.banco.salvar_mensagens([m.Mensagem("t1", "20", "L1", texto="oi")])
    perguntas = []
    monkeypatch.setattr(j, "_perguntar_celular",
                        lambda *a: perguntas.append(a[2]) or False)
    j.cfg.set("confirmar_limpar_conversa", True)
    j._limpar_conversa(conv)
    assert perguntas == ["Limpar conversa"]


def test_limpar_varias_conversas_marcadas_com_uma_pergunta_so(j, monkeypatch):
    c1 = j.indice[("t1", "20")]
    c2 = m.Conversa("t1", "21", "Outra", "telegram", "privada", data=AGORA)
    j.indice[c2.chave] = c2
    for cid in ("20", "21"):
        j.banco.salvar_mensagens([m.Mensagem("t1", cid, "x" + cid,
                                             texto="oi")])
    pedidos = _com_celular(j, monkeypatch)
    dialogos_vistos = []

    class Dlg:
        def __init__(self, *a, **k):
            dialogos_vistos.append(a[1])

        def SetYesNoCancelLabels(self, *a):
            pass

        def ShowModal(self):
            return jm.wx.ID_YES

        def Destroy(self):
            pass
    monkeypatch.setattr(jm.wx, "MessageDialog", Dlg, raising=False)
    j.cfg.set("confirmar_limpar_conversa", True)
    j.cfg.set("confirmar_aviso_celular", False)
    falas = []
    j.fala.falar = lambda t, interromper=False: falas.append(t)
    j._limpar_varias_conversas([c1, c2], "2 conversas")
    assert len(dialogos_vistos) == 1                # uma pergunta so
    assert sorted(pedidos) == ["20", "21"]
    assert not j.banco.mensagens("t1", "20", 1)
    assert not j.banco.mensagens("t1", "21", 1)
    assert c1.chave in j.indice and c2.chave in j.indice   # seguem na lista
    assert "2 conversas limpadas" in falas[-1]
    assert "na conta do Telegram" in falas[-1]


def test_dados_das_contas_em_gerenciar_contas(j, monkeypatch, tmp_path):
    """A caixa de separar por conta e a pasta moram em Gerenciar contas e
    so valem ao reabrir; uma pasta que nao da para criar nao e guardada."""
    assert j._salvar_dados_das_contas(None) is False
    assert j._salvar_dados_das_contas((False, "")) is False   # nada mudou
    pasta = str(tmp_path / "contas")
    assert j._salvar_dados_das_contas((True, pasta)) is True
    assert j.cfg.get("contas_em_pastas") is True
    assert j.cfg.get("contas_pasta") == pasta
    assert os.path.isdir(pasta)
    assert j._salvar_dados_das_contas((True, pasta)) is False
    avisos = []
    monkeypatch.setattr(jm.wx, "MessageBox",
                        lambda *a, **k: avisos.append(a[0]))

    def recusa(p, exist_ok=False):
        raise OSError("sem permissao")
    monkeypatch.setattr(jm.os, "makedirs", recusa)
    assert j._salvar_dados_das_contas((True, "Z:/nao/existe")) is False
    assert j.cfg.get("contas_pasta") == pasta        # a anterior fica
    assert avisos and "Z:" in avisos[0]



def test_dialogos_de_backup_tem_a_lista_de_contas():
    from aurora_social.interface import backup as jb
    from aurora_social.nucleo import backup as bk
    d = jb.DialogoBackup(None, [("t1", "Um, Telegram"), ("t2", "Dois")])
    d.tipo.SetSelection(jb.SELETIVO)
    assert d.contas() is None                        # todas marcadas
    d.caixas_de_contas["t2"].SetValue(False)
    assert d.contas() == ["t1"]
    uma = jb.DialogoBackup(None, [("t1", "Um")])     # uma so: sem lista
    assert uma.caixas_de_contas == {} and uma.contas() is None
    man = bk.Manifesto("x", 0.0, ["contas", "conversas"], "", 2, False,
                       ["t1"])
    r = jb.DialogoRestaurar(None, man, [("t1", "Um"), ("t2", "Dois")])
    assert r.contas() is None
    r.caixas_de_contas["t1"].SetValue(False)
    assert r.contas() == ["t2"]


def test_filtros_personalizados_tomam_o_lugar_das_caixas(j):
    """Ativados, os filtros esconderem serviço, conta e tipo; com um filtro
    so, nao ha caixa Filtro; com mais de um, ela aparece."""
    assert _nomes(j) == ["Ana", "Bruno"]
    assert j.cx_conta.visivel is not False
    j._aplicar_filtros_personalizados({"ativo": True, "lista": [
        {"id": "a", "nome": "Não lidas", "contas": [], "tipos": ["nao_lidas"]}]})
    assert _nomes(j) == ["Ana"]                       # so a nao lida
    assert j.cx_conta.visivel is False and j.cx_tipo.visivel is False
    assert j.cx_filtro.visivel is False               # um filtro so
    assert j.cfg.get("filtros_personalizados")["ativo"] is True
    j._aplicar_filtros_personalizados({"ativo": True, "lista": [
        {"id": "a", "nome": "Não lidas", "contas": [], "tipos": ["nao_lidas"]},
        {"id": "b", "nome": "Telegram", "contas": ["telegram"],
         "tipos": []}]})
    assert j.cx_filtro.visivel is True
    assert j.cx_filtro.itens == ["Não lidas", "Telegram"]
    j.cx_filtro.SetSelection(1)
    j._ao_filtro_pers()
    assert _nomes(j) == ["Ana", "Bruno"]
    assert j.cfg.get("filtro_personalizado") == "b"
    # desativados (ou sem filtro nenhum), as caixas de sempre voltam
    j._aplicar_filtros_personalizados({"ativo": False, "lista": [
        {"id": "a", "nome": "X", "contas": [], "tipos": ["nao_lidas"]}]})
    assert j.cx_conta.visivel is True and j.cx_tipo.visivel is True
    assert j.cx_filtro.visivel is False
    assert _nomes(j) == ["Ana", "Bruno"]
    j._aplicar_filtros_personalizados({"ativo": True, "lista": []})
    assert j.cx_conta.visivel is True


def test_alt4_e_alt5_com_filtros_personalizados(j):
    ditas = []
    j.fala.falar = lambda t, interromper=False: ditas.append(t)
    j._aplicar_filtros_personalizados({"ativo": True, "lista": [
        {"id": "a", "nome": "Grupos", "contas": [], "tipos": ["grupos"]}]})
    j._ir_filtro_conta()
    assert ditas[-1] == "Filtro: Grupos."
    j._ir_filtro_tipo()
    assert "personalizados" in ditas[-1]
    j._ir_para_tipo("nao_lidas")                      # menu Tipo de conversa
    assert "Filtro" in ditas[-1] and j.filtro_tipo == "todas"
    j._aplicar_filtros_personalizados({"ativo": True, "lista": [
        {"id": "a", "nome": "Grupos", "contas": [], "tipos": ["grupos"]},
        {"id": "b", "nome": "Outro", "contas": [], "tipos": []}]})
    j._ir_filtro_conta()
    assert j.FindFocus() is j.cx_filtro


def test_filtro_personalizado_vem_de_configuracoes(j):
    from aurora_social.nucleo.configuracoes import ModeloConfiguracoes
    mod = ModeloConfiguracoes(j.cfg)
    assert mod.filtros_em_uso() == {"ativo": False, "lista": []}
    mod.filtros_definir({"ativo": True, "lista": [
        {"id": "a", "nome": "Grupos", "contas": [], "tipos": ["grupos"]}]})
    assert mod.filtros_pendentes is not None
    chamadas = []
    mod.aplicar(lambda chave, valor: chamadas.append((chave, valor)))
    assert ("filtros_personalizados", {"ativo": True, "lista": [
        {"id": "a", "nome": "Grupos", "contas": [], "tipos": ["grupos"]}]}) \
        in chamadas
    j._aplicar_opcao("filtros_personalizados", chamadas[-1][1])
    assert j.cfg.get("filtros_personalizados")["ativo"] is True


def _contas_para_filtros():
    return jm.m.opcoes_de_conta([("w1", "whatsapp", "Juan"),
                                 ("t1", "telegram", "Tel")])


def _condicoes_falsas(monkeypatch, jf, respostas):
    """Troca a janela de Contem/Nao contem por uma que devolve, em ordem, as
    marcas de `respostas` ([(contas, tipos)])."""
    abertas = []

    class CondicoesFalsa:
        def __init__(self, pai, titulo, ajuda, contas, tipos, mc=(), mt=()):
            self.titulo, self.contas, self.tipos = titulo, contas, tipos
            self.entrada = (list(mc), list(mt))
            abertas.append(self)

        def ShowModal(self):
            return wx_falso.ID_OK

        def contas_marcadas(self):
            return respostas[len(abertas) - 1][0]

        def tipos_marcados(self):
            return respostas[len(abertas) - 1][1]

        def Destroy(self):
            pass
    monkeypatch.setattr(jf, "DialogoCondicoes", CondicoesFalsa)
    return abertas


def test_formulario_do_filtro_sugere_o_nome_e_respeita_o_que_a_pessoa_escreve(
        monkeypatch):
    from aurora_social.interface import filtros as jf
    abertas = _condicoes_falsas(monkeypatch, jf, [
        (["whatsapp"], ["nao_lidas", "grupos", "arquivadas"]),
        ([], ["silenciadas"])])
    d = jf.DialogoNovoFiltro(None, _contas_para_filtros(), [])
    assert d.nome.GetValue() == "Todas as conversas"       # nada marcado
    assert "nada marcado" in d.resumo_contem.GetLabel()
    d.abrir_contem()
    assert abertas[0].titulo == "Contém"
    assert d.nome.GetValue() == "WhatsApp, Não lidas, Grupos, Arquivadas"
    assert d.resumo_contem.GetLabel() == (
        "Contém: WhatsApp, Não lidas, Grupos, Arquivadas")
    d.abrir_nao_contem()
    assert abertas[1].titulo == "Não contém"
    assert "todas" not in [v for v, _ in abertas[1].tipos]  # nao serve p/ tirar
    assert m_todas_fora(abertas[1].contas)
    assert d.nome.GetValue() ==         "WhatsApp, Não lidas, Grupos, Arquivadas menos Silenciadas"
    assert d.resumo_nao_contem.GetLabel() == "Não contém: Silenciadas"
    d.nome.SetValue("Meu zap")
    d._digitou(None)                                      # a pessoa escreveu
    d._atualizar()
    assert d.nome.GetValue() == "Meu zap"                 # nao muda mais
    filtro = d.resultado()
    assert filtro["nome"] == "Meu zap"
    assert filtro["contas"] == ["whatsapp"]
    assert filtro["nao_tipos"] == ["silenciadas"] and         "nao_contas" not in filtro
    assert "trancadas" not in dict(d._tipos)              # nao ha trancadas


def m_todas_fora(contas):
    return "todas" not in [v for v, _ in contas]


def test_formulario_do_filtro_nao_salva_vazio_nem_repetido_e_nao_repete_nome(
        monkeypatch):
    from aurora_social.interface import filtros as jf
    wx_falso.mensagens.clear()
    _condicoes_falsas(monkeypatch, jf, [([], ["grupos"]), ([], ["grupos"])])
    d = jf.DialogoNovoFiltro(None, _contas_para_filtros(), [
        {"id": "f1", "nome": "Grupos", "contas": [], "tipos": ["grupos"]}])

    class Evt:
        pulou = False

        def Skip(self):
            self.pulou = True
    e = Evt()
    d._salvar(e)                                          # nada marcado
    assert not e.pulou and "pelo menos um item" in wx_falso.mensagens[-1]
    d.abrir_contem()
    d.abrir_nao_contem()                                  # o mesmo em ambos
    e = Evt()
    d._salvar(e)
    assert not e.pulou and "mesmo item" in wx_falso.mensagens[-1]
    d._nao_contem = ([], [])
    d._atualizar()
    e = Evt()
    d._salvar(e)
    assert e.pulou
    assert d.resultado()["nome"] == "Grupos (2)"          # nome ja usado


def test_editar_filtro_comeca_com_o_que_ele_ja_tem_e_guarda_o_id(
        monkeypatch):
    from aurora_social.interface import filtros as jf
    abertas = _condicoes_falsas(monkeypatch, jf, [(["whatsapp"], ["grupos"])])
    velho = {"id": "f1", "nome": "Meu filtro", "contas": ["telegram"],
             "tipos": ["canais"], "nao_tipos": ["silenciadas"]}
    d = jf.DialogoNovoFiltro(None, _contas_para_filtros(), [velho],
                             filtro=velho)
    assert d.GetTitle() == "Editar filtro"
    assert d.nome.GetValue() == "Meu filtro"
    assert d.resumo_nao_contem.GetLabel() == "Não contém: Silenciadas"
    d.abrir_contem()
    assert abertas[0].entrada == (["telegram"], ["canais"])   # ja marcado
    f = d.resultado()
    assert f["id"] == "f1" and f["nome"] == "Meu filtro"      # nao muda sozinho
    assert f["contas"] == ["whatsapp"] and f["tipos"] == ["grupos"]
    assert f["nao_tipos"] == ["silenciadas"]


def test_janela_de_filtros_cria_edita_renomeia_e_exclui(monkeypatch):
    from aurora_social.interface import filtros as jf
    guardado = [{"ativo": False, "lista": []}]
    dita = []
    fala = types.SimpleNamespace(falar=lambda t, interromper=False:
                                 dita.append(t))
    d = jf.DialogoFiltros(None, lambda: guardado[0],
                          lambda v: guardado.__setitem__(0, v),
                          _contas_para_filtros, fala)
    assert d.lista.visivel is False                        # caixa desmarcada
    d.ativar.SetValue(True)
    d._ativou(None)
    assert guardado[0]["ativo"] is True and d.lista.visivel is True
    assert "Crie o primeiro filtro" in dita[-1]

    class FormularioFalso:
        def __init__(self, *a, **k):
            pass

        def ShowModal(self):
            return wx_falso.ID_OK

        def resultado(self):
            return {"id": "f1", "nome": "Grupos", "contas": [],
                    "tipos": ["grupos"]}

        def Destroy(self):
            pass
    monkeypatch.setattr(jf, "DialogoNovoFiltro", FormularioFalso)
    assert d.novo_filtro() is True
    assert [f["nome"] for f in guardado[0]["lista"]] == ["Grupos"]
    assert d.lista.itens == ["Grupos"]
    class EditorFalso(FormularioFalso):
        def resultado(self):
            return {"id": "f1", "nome": "Grupos 2", "contas": [],
                    "tipos": ["grupos"], "nao_tipos": ["silenciadas"]}
    monkeypatch.setattr(jf, "DialogoNovoFiltro", EditorFalso)
    assert d.editar_filtro() is True
    assert guardado[0]["lista"][0]["nao_tipos"] == ["silenciadas"]
    assert guardado[0]["lista"][0]["nome"] == "Grupos 2"
    assert "alterado" in dita[-1]
    wx_falso.texto_digitado[0] = "Só grupos"
    try:
        assert d.renomear_filtro() is True
    finally:
        wx_falso.texto_digitado[0] = None
    assert guardado[0]["lista"][0]["nome"] == "Só grupos"
    assert d.lista.itens == ["Só grupos"]
    wx_falso.resposta_messagebox[0] = wx_falso.YES
    try:
        assert d.excluir_filtro() is True
    finally:
        wx_falso.resposta_messagebox[0] = wx_falso.YES
    assert guardado[0]["lista"] == [] and guardado[0]["ativo"] is True
    assert d.lista.itens == []


def test_backup_completo_leva_tudo_e_o_seletivo_mostra_as_partes():
    from aurora_social.interface import backup as jb
    from aurora_social.nucleo import backup as bk
    d = jb.DialogoBackup(None, [("t1", "Um"), ("t2", "Dois")])
    assert d.tipo.GetSelection() == jb.COMPLETO      # o primeiro item
    assert d.tipo.itens == ["Backup completo", "Backup seletivo"]
    assert d.partes() == [p for p, _ in bk.PARTES]
    assert "filtros" in d.partes() and d.contas() is None
    assert all(c.visivel is False for c in d._seletivos)   # escondidas
    d.caixas_de_contas["t2"].SetValue(False)
    assert d.contas() is None                        # no completo, todas
    d.tipo.SetSelection(jb.SELETIVO)
    d._mudou_o_tipo(None)
    assert all(c.visivel is True for c in d._seletivos)
    assert d.partes() == ["configuracoes", "atalhos", "sons", "filtros"]
    assert d.contas() == ["t1"]
    d.caixas["filtros"].SetValue(False)
    assert "filtros" not in d.partes()


# ------------------------------------------- tela e som do computador
def com_compartilhar(chamadas):
    p = com_video(chamadas)
    p.suporta_som_pc = True
    p.telas = lambda: [("Tela 1", (0, 0, 10, 10)), ("Tela 2", (10, 0, 5, 5))]
    p.saidas_do_computador = lambda: ["Alto-falantes", "Fones"]
    for nome in ("compartilhar_tela", "parar_tela", "trocar_tela",
                 "compartilhar_som", "parar_som"):
        setattr(p, nome, lambda *a, _n=nome: p.comandos.append((_n,) + a))
    return p


def em_chamada_com(j, **extra):
    j.b.publicar(ev.EstadoChamada(
        "t1", "10", "em chamada", "Ana", False, video=True,
        suporta_video=True, suporta_tela=True, suporta_som_pc=True, **extra))


def test_botoes_de_tela_e_som_aparecem_so_se_a_conta_sabe(chamadas):
    ch = chamadas.ch
    j = chamadas.j
    com_compartilhar(chamadas)
    em_chamada_com(j)
    botoes = ch.apresentar(j.chamada).botoes
    assert ch.TELA in botoes and ch.SOM_PC in botoes
    j2 = ch.Chamada("t1", "10", "Ana", estado=ch.EM_CHAMADA,
                    suporta_video=True)
    assert ch.TELA not in ch.apresentar(j2).botoes
    assert ch.SOM_PC not in ch.apresentar(j2).botoes


def test_alternar_a_tela_usa_a_tela_e_o_som_escolhidos(chamadas):
    j = chamadas.j
    p = com_compartilhar(chamadas)
    em_chamada_com(j)
    j.cfg.set("chamada_tela", "Tela 2")
    j._alternar_tela()
    assert p.comandos == [("compartilhar_tela", "10", "Tela 2", True)]
    em_chamada_com(j, camera=True, tela=True, som_pc=True)
    j._alternar_tela()
    assert p.comandos[-1] == ("parar_tela", "10")
    j.cfg.set("chamada_tela_com_som", False)
    em_chamada_com(j)
    j._alternar_tela()
    assert p.comandos[-1] == ("compartilhar_tela", "10", "Tela 2", False)


def test_alternar_o_som_do_computador(chamadas):
    j = chamadas.j
    p = com_compartilhar(chamadas)
    em_chamada_com(j)
    j.cfg.set("chamada_saida_pc", "Fones")
    j._alternar_som_pc()
    assert p.comandos == [("compartilhar_som", "10", "Fones")]
    em_chamada_com(j, som_pc=True)
    j._alternar_som_pc()
    assert p.comandos[-1] == ("parar_som", "10")
    j._trocar_som_pc("Alto-falantes")        # trocando com o som ligado
    assert p.comandos[-1] == ("compartilhar_som", "10", "Alto-falantes")
    assert j.cfg.get("chamada_saida_pc") == "Alto-falantes"


def test_compartilhamento_e_falado_sem_dizer_camera(chamadas):
    j = chamadas.j
    com_compartilhar(chamadas)
    em_chamada_com(j)
    chamadas.falas.clear()
    em_chamada_com(j, camera=True, tela=True, som_pc=True)
    assert chamadas.falas == ["Compartilhando a tela e o som do computador."]
    chamadas.falas.clear()
    em_chamada_com(j, som_pc=True)           # parou so a tela
    assert chamadas.falas == ["Você parou de compartilhar a tela."]
    chamadas.falas.clear()
    em_chamada_com(j)
    assert chamadas.falas == [
        "Você parou de compartilhar o som do computador."]


def test_sem_suporte_diz_que_a_conta_nao_compartilha(chamadas):
    j = chamadas.j
    com_video(chamadas)
    j.b.publicar(ev.EstadoChamada("t1", "10", "em chamada", "Ana", False,
                                  video=True, suporta_video=True))
    chamadas.falas.clear()
    j._alternar_tela()
    j._alternar_som_pc()
    assert "não compartilha a tela" in chamadas.falas[0]
    assert "não compartilha o som" in chamadas.falas[1]


def test_caixa_do_som_junto_com_a_tela_age_na_hora(chamadas):
    j = chamadas.j
    p = com_compartilhar(chamadas)
    em_chamada_com(j, camera=True, tela=True, som_pc=True)
    j._tela_com_som(False)
    assert p.comandos == [("parar_som", "10")]
    assert j.cfg.get("chamada_tela_com_som") is False
    em_chamada_com(j, camera=True, tela=True)
    j._tela_com_som(True)
    assert p.comandos[-1] == ("compartilhar_som", "10", "")
    p.comandos.clear()
    em_chamada_com(j)                      # sem tela: so vale para a proxima
    j._tela_com_som(False)
    assert p.comandos == []


# --------------------------------------- o foco nao volta ao inicio
def test_detalhes_devolvem_o_foco_ao_botao_depois_de_refazer_os_botoes():
    from aurora_social.interface.detalhes import DialogoTexto
    d = DialogoTexto(None, "Detalhes")
    d.definir(["a"], [("Mensagens fi&xadas", lambda: None),
                      ("Tra&ncar a conversa", lambda: None),
                      ("&Limpar a conversa...", lambda: None)])
    d.botoes[1].SetFocus()                          # a pessoa esta em Trancar
    d.definir(["a", "b"], [("Mensagens fi&xadas", lambda: None),
                            ("Des&trancar a conversa", lambda: None),
                            ("&Limpar a conversa...", lambda: None)])
    assert d.FindFocus() is d.botoes[1]             # o rotulo mudou: mesma vez
    d.botoes[2].SetFocus()
    d.definir(["c"], [("Mensagens fi&xadas", lambda: None),
                      ("Des&trancar a conversa", lambda: None),
                      ("&Limpar a conversa...", lambda: None)])
    assert d.FindFocus() is d.botoes[2]             # mesmo rotulo
    d.botoes[-1].SetFocus()                         # Fechar
    d.definir(["d"], [("Outro", lambda: None)])
    assert d.FindFocus() is d.botoes[-1]
    # com o foco no texto (ou em nenhum botao), nada e movido
    d.texto.SetFocus()
    d.definir(["e"], [("Outro", lambda: None)])
    assert d.FindFocus() is d.texto


def test_janela_da_chamada_so_move_o_foco_quando_o_estado_muda():
    from aurora_social.interface.chamada import DialogoChamada
    from aurora_social.nucleo import chamadas as ch
    c = ch.Chamada("t1", "10", "Ana", estado=ch.EM_CHAMADA,
                   suporta_video=True, suporta_tela=True, suporta_som_pc=True)
    d = DialogoChamada(None, c, {k: (lambda *a: None) for k in (
        "atender", "recusar", "desligar", "silenciar", "tempo", "trocar",
        "camera", "trocar_camera", "tela", "som_pc")},
        lambda t: None, ["Mic"], ["Saida"], "Mic", "Saida", cameras=["Cam"],
        camera="Cam", telas=["Tela 1"], saidas_pc=["Saida"])
    assert d.FindFocus() is d.b_desligar            # abriu: foco no principal
    d.b_silenciar.SetFocus()                        # a pessoa esta em Silenciar
    c.mudo = True                                   # o botao muda de nome
    d.mostrar()
    assert d.FindFocus() is d.b_silenciar           # e o foco ficou nele
    d.b_som_pc.SetFocus()
    c.som_pc = True
    d.mostrar()
    assert d.FindFocus() is d.b_som_pc
    c.estado = ch.ENCERRADA                         # o estado mudou: Fechar
    d.mostrar()
    assert d.FindFocus() is d.b_fechar


def test_botao_de_chamada_some_em_grupo_e_canal(j):
    privada = j.indice[("t1", "10")]
    privada.tipo = "privada"
    j._abrir_conversa_de(privada)
    assert j.botao_chamada.visivel is not False
    grupo = j.indice[("t1", "20")]
    grupo.tipo = "grupo"
    j._abrir_conversa_de(grupo)
    assert j.botao_chamada.visivel is False       # grupo: sem botao
    assert j.botao_enviar.visivel is not False    # o resto continua
    canal = j.indice[("t1", "20")]
    canal.tipo = "canal"
    j._abrir_conversa_de(canal)
    assert j.botao_chamada.visivel is False
    j._abrir_conversa_de(privada)                 # volta a aparecer
    assert j.botao_chamada.visivel is not False


def test_depois_de_atender_a_fala_avisa_que_esta_conectando(chamadas, monkeypatch):
    j = chamadas.j
    agendados = []
    monkeypatch.setattr(jm.wx, "CallLater",
                        lambda ms, f, *a, **k: agendados.append((ms, f)))
    estado(j, "tocando", entrante=True)
    chamadas.falas.clear()
    agendados.clear()                        # (o toque tambem agenda)
    estado(j, "conectando", entrante=True)
    assert chamadas.falas == []              # a fala espera o foco assentar
    (ms1, dizer), (ms2, lembrar) = agendados[:2]
    assert ms1 == 400 and ms2 == 4400
    dizer()
    assert chamadas.falas == ["Atendida. Estabelecendo a comunicação com "
                              "Ana."]
    lembrar()
    assert chamadas.falas[-1] == "Ainda estabelecendo a comunicação."
    assert agendados[-1][0] == 4000          # e lembra de novo
    agendados[-1][1]()
    assert chamadas.falas.count("Ainda estabelecendo a comunicação.") == 2
    assert len(agendados) == 3               # so duas vezes
    # conectou: o que estava agendado nao fala mais
    estado(j, "em chamada", entrante=True)
    chamadas.falas.clear()
    dizer()
    lembrar()
    assert chamadas.falas == []


def test_esc_na_lista_sai_das_trancadas_com_filtros_personalizados(j):
    """Com os filtros personalizados a caixa de tipos nao esta na tela: o Esc
    na lista de conversas esconde as trancadas na hora, mesmo com busca."""
    _com_trancada(j)
    j._aplicar_filtros_personalizados({"ativo": True, "lista": [
        {"id": "a", "nome": "Todas", "contas": [], "tipos": []}]})
    _digitar(j, "2468")
    assert j.trancadas_liberadas and _nomes(j) == ["Segredo"]
    j.campo_busca.SetValue("Seg")
    j._ao_busca()
    ditas = []
    j.fala.falar = lambda t, interromper=False: ditas.append(t)
    wx_falso._foco[0] = j.lista_conv
    j._char_hook(Tecla(wx_falso.WXK_ESCAPE))
    assert not j.trancadas_liberadas
    assert j.campo_busca.GetValue() == "" and j.busca == ""
    assert "Segredo" not in _nomes(j) and _nomes(j) == ["Ana", "Bruno"]
    assert ditas[-1].startswith("Saiu das conversas trancadas.")
    j._char_hook(Tecla(wx_falso.WXK_ESCAPE))         # sem trancadas: nada
    assert _nomes(j) == ["Ana", "Bruno"]


def test_trocar_de_filtro_personalizado_esconde_as_trancadas(j):
    _com_trancada(j)
    j._aplicar_filtros_personalizados({"ativo": True, "lista": [
        {"id": "a", "nome": "Um", "contas": [], "tipos": []},
        {"id": "b", "nome": "Dois", "contas": [], "tipos": []}]})
    _digitar(j, "2468")
    assert j.trancadas_liberadas and _nomes(j) == ["Segredo"]
    j.cx_filtro.SetSelection(1)
    j._ao_filtro_pers()
    assert not j.trancadas_liberadas
    assert "Segredo" not in _nomes(j)


def test_trancadas_se_escondem_ao_sair_da_janela(j):
    _com_trancada(j)
    _digitar(j, "2468")
    assert j.trancadas_liberadas and j._vigia_trancadas
    j._app_ativo = lambda: True
    j._vigiar_trancadas()                       # na frente: fica
    assert j.trancadas_liberadas and j._vigia_trancadas
    j._app_ativo = lambda: False                # foi para outro programa
    j._vigiar_trancadas()
    assert not j.trancadas_liberadas and not j._vigia_trancadas
    assert _nomes(j) == ["Ana", "Bruno"]


def test_trancadas_sair_da_janela_pode_ser_desligado(j):
    _com_trancada(j)
    j.cfg.set("trancadas_esconder_ao_sair", False)
    _digitar(j, "2468")
    j._app_ativo = lambda: False
    j._vigiar_trancadas()
    assert j.trancadas_liberadas


def test_trancadas_se_escondem_depois_de_minutos_sem_teclado(j):
    import time
    _com_trancada(j)
    j.cfg.set("trancadas_esconder_minutos", 3)
    _digitar(j, "2468")
    j._app_ativo = lambda: True
    ditas = []
    j.fala.falar = lambda t, interromper=False: ditas.append(t)
    j._atividade = time.monotonic() - 100       # 1 min 40 s parado
    j._vigiar_trancadas()
    assert j.trancadas_liberadas
    j._atividade = time.monotonic() - 181       # passou de 3 min
    j._vigiar_trancadas()
    assert not j.trancadas_liberadas
    assert ditas[-1] == "Conversas trancadas escondidas."
    j.cfg.set("trancadas_esconder_minutos", 0)  # 0: nunca
    _digitar(j, "2468")
    j._atividade = time.monotonic() - 99999
    j._vigiar_trancadas()
    assert j.trancadas_liberadas


def test_tecla_apertada_zera_o_tempo_parado_das_trancadas(j):
    import time
    j._atividade = time.monotonic() - 500
    wx_falso._foco[0] = j.lista_conv
    j._char_hook(Tecla(wx_falso.WXK_DOWN))
    assert time.monotonic() - j._atividade < 5


# --------------------- chat de voz e lives do Telegram (experimental)
class ProvedorDeChatDeVoz(ProvedorFalso):
    suporta_chat_de_voz = True

    def __init__(self):
        super().__init__()
        self.chamadas_de_voz = []

    def entrar_chat_de_voz(self, cid, mic="", saida="", criar=False):
        self.chamadas_de_voz.append(("entrar", cid, mic, saida, criar))

    def camera_chat_de_voz(self, ligar, nome=""):
        self.chamadas_de_voz.append(("camera", ligar, nome))

    def tela_chat_de_voz(self, acao, nome="", com_som=True):
        self.chamadas_de_voz.append(("tela", acao, nome, com_som))

    def som_pc_chat_de_voz(self, ligar, saida=""):
        self.chamadas_de_voz.append(("som", ligar, saida))

    def sair_chat_de_voz(self):
        self.chamadas_de_voz.append(("sair",))

    def silenciar_chat_de_voz(self, mudo):
        self.chamadas_de_voz.append(("mudo", mudo))

    def levantar_mao_chat_de_voz(self, sim):
        self.chamadas_de_voz.append(("mao", sim))

    def dispositivos_de_audio(self):
        return [], []


def _grupo_do_telegram(j):
    j.contas.p = ProvedorDeChatDeVoz()
    j.contas.provedores["t1"] = j.contas.p
    c = m.Conversa("t1", "-100123", "Amigos", "telegram", "grupo",
                   data=AGORA)
    j.b.publicar(ev.ConversasAtualizadas("t1", [c]))
    j.estados["t1"] = ev.CONECTADA
    return j.indice[("t1", "-100123")]


def test_chat_de_voz_so_com_a_caixa_dos_recursos_experimentais(j):
    c = _grupo_do_telegram(j)
    assert j.cfg.get("chat_de_voz_telegram") is False
    assert not j._chat_de_voz_disponivel(c)
    j.cfg.set("chat_de_voz_telegram", True)
    assert j._chat_de_voz_disponivel(c)
    privada = conv("10", "Ana")
    assert not j._chat_de_voz_disponivel(privada)


def test_entrar_sem_a_caixa_explica_onde_ligar(j):
    c = _grupo_do_telegram(j)
    ditas = []
    j.fala.falar = lambda t, interromper=False: ditas.append(t)
    j._entrar_chat_de_voz(c)
    assert "Recursos experimentais" in ditas[-1]
    assert j.contas.p.chamadas_de_voz == []


def test_entrar_com_a_caixa_pede_ao_provedor_e_avisa_que_e_experimental(j):
    c = _grupo_do_telegram(j)
    j.cfg.set("chat_de_voz_telegram", True)
    ditas = []
    j.fala.falar = lambda t, interromper=False: ditas.append(t)
    j._entrar_chat_de_voz(c)
    assert j.contas.p.chamadas_de_voz[0][:2] == ("entrar", "-100123")
    assert "experimental" in ditas[-1] and "Amigos" in ditas[-1]


def test_ligar_em_grupo_com_a_caixa_marcada_entra_no_chat_de_voz(j):
    c = _grupo_do_telegram(j)
    j.cfg.set("chat_de_voz_telegram", True)
    j.fala.falar = lambda t, interromper=False: None
    j._ligar_para(c)
    assert j.contas.p.chamadas_de_voz[0][0] == "entrar"


def test_evento_do_chat_de_voz_abre_fala_e_encerra(j, monkeypatch):
    from aurora_social.nucleo import chat_de_voz as cv
    monkeypatch.setattr(jm.prioridade, "chamada_em_curso", lambda *a: None)
    monkeypatch.setattr(jm, "bipe", lambda *a, **k: None)
    atualizados = []
    j._atualizar_dialogo_chat_voz = lambda c: atualizados.append(c.estado)
    ditas = []
    j.fala.falar = lambda t, interromper=False: ditas.append(t)
    j.b.publicar(ev.EstadoChatDeVoz("t1", "-100123", cv.CONECTANDO, "Amigos"))
    assert j.chat_voz is not None and j.chat_voz.estado == cv.CONECTANDO
    assert "experimental" in ditas[-1]
    j.b.publicar(ev.EstadoChatDeVoz(
        "t1", "-100123", cv.DENTRO, "Amigos", participantes=(
            (1, "Ana", True, False, False),), total=1))
    assert "Dentro de chat de voz" in ditas[-1] and "silenciado" in ditas[-1]
    j.b.publicar(ev.EstadoChatDeVoz(
        "t1", "-100123", cv.DENTRO, "Amigos", aviso="Bruno entrou.",
        participantes=((1, "Ana", True, False, False),), total=2))
    assert ditas[-1] == "Bruno entrou."
    j.b.publicar(ev.EstadoChatDeVoz(
        "t1", "-100123", cv.DENTRO, "Amigos", mudo=False,
        participantes=((1, "Ana", True, False, False),), total=2))
    assert ditas[-1] == "Microfone aberto."
    j.b.publicar(ev.EstadoChatDeVoz("t1", "-100123", cv.ENCERRADO, "Amigos",
                                    motivo=cv.TERMINOU))
    assert "terminou" in ditas[-1] and j.chat_voz is None
    assert atualizados[-1] == cv.ENCERRADO


def test_chat_de_voz_comecou_fala_e_marca_a_linha_da_conversa(j):
    c = _grupo_do_telegram(j)
    j.cfg.set("chat_de_voz_avisar_inicio", True)
    ditas = []
    j.fala.falar = lambda t, interromper=False: ditas.append(t)
    assert "em andamento" not in j._rotulo_da_conversa(c)
    j.b.publicar(ev.ChatDeVozAtivo("t1", "-100123", True, False, True))
    assert ditas[-1] == "Chat de voz começou em Amigos."
    assert "chat de voz em andamento" in j._rotulo_da_conversa(c)
    j.b.publicar(ev.ChatDeVozAtivo("t1", "-100123", False))
    assert "em andamento" not in j._rotulo_da_conversa(c)


def test_live_de_canal_diz_live_e_o_que_ja_estava_em_andamento_nao_fala(j):
    c = _grupo_do_telegram(j)
    j.cfg.set("chat_de_voz_avisar_inicio", True)
    ditas = []
    j.fala.falar = lambda t, interromper=False: ditas.append(t)
    j.b.publicar(ev.ChatDeVozAtivo("t1", "-100123", True, True))   # ja estava
    assert ditas == []
    assert "live em andamento" in j._rotulo_da_conversa(c)


def test_sem_a_caixa_dos_avisos_nada_muda_na_lista_nem_fala(j):
    c = _grupo_do_telegram(j)
    ditas = []
    j.fala.falar = lambda t, interromper=False: ditas.append(t)
    j.b.publicar(ev.ChatDeVozAtivo("t1", "-100123", True, False, True))
    assert ditas == [] and "em andamento" not in j._rotulo_da_conversa(c)
    assert j.vozes == {}


def test_quem_esta_falando_fala_os_nomes(j):
    from aurora_social.nucleo import chat_de_voz as cv
    ditas = []
    j.fala.falar = lambda t, interromper=False: ditas.append(t)
    j._quem_fala_no_chat_de_voz()
    assert ditas[-1] == "Nenhum chat de voz em andamento."
    c = cv.ChatDeVoz("t1", "-100123", "Amigos", estado=cv.DENTRO)
    c.participantes = [cv.Participante(1, "Ana", falando=True),
                       cv.Participante(2, "Bia")]
    j.chat_voz = c
    j._quem_fala_no_chat_de_voz()
    assert ditas[-1] == "Ana está falando."


def _com_chat_de_voz_dentro(j, ouvinte=False):
    from aurora_social.nucleo import chat_de_voz as cv
    c = cv.ChatDeVoz("t1", "-100123", "Amigos", estado=cv.DENTRO,
                     ouvinte=ouvinte, suporta_video=True, suporta_tela=True,
                     suporta_som_pc=True)
    j.chat_voz = c
    return c


def test_iniciar_chat_de_voz_pede_a_caixa_e_confirmacao(j, monkeypatch):
    c = _grupo_do_telegram(j)
    j.cfg.set("chat_de_voz_telegram", True)
    ditas = []
    j.fala.falar = lambda t, interromper=False: ditas.append(t)
    j._iniciar_chat_de_voz()
    assert "Recursos experimentais" in ditas[-1]
    assert j.contas.p.chamadas_de_voz == []
    j.cfg.set("chat_de_voz_iniciar", True)
    perguntas = []
    monkeypatch.setattr(
        jm.wx, "MessageBox",
        lambda texto, *a, **k: (perguntas.append(texto), jm.wx.NO)[1])
    j._iniciar_chat_de_voz()
    assert "avisados" in perguntas[0] and "Amigos" in perguntas[0]
    assert ditas[-1] == "Nada foi iniciado."
    assert j.contas.p.chamadas_de_voz == []
    monkeypatch.setattr(jm.wx, "MessageBox", lambda *a, **k: jm.wx.YES)
    j._iniciar_chat_de_voz()
    assert j.contas.p.chamadas_de_voz[-1] == (
        "entrar", "-100123", "", "", True)


def test_camera_tela_e_som_do_chat_de_voz_pedem_ao_provedor(j):
    _grupo_do_telegram(j)
    c = _com_chat_de_voz_dentro(j)
    c.conta_id = "t1"
    j.fala.falar = lambda t, interromper=False: None
    j._camera_do_chat_de_voz()
    j._tela_do_chat_de_voz()
    j._som_pc_do_chat_de_voz()
    chamadas = j.contas.p.chamadas_de_voz
    assert chamadas[0][:2] == ("camera", True)
    assert chamadas[1][:2] == ("tela", "ligar")
    assert chamadas[2][:2] == ("som", True)
    c.camera = c.tela = c.som_pc = True
    j._camera_do_chat_de_voz()
    j._tela_do_chat_de_voz()
    j._som_pc_do_chat_de_voz()
    assert [x[:2] for x in chamadas[3:]] == [
        ("camera", False), ("tela", "parar"), ("som", False)]


def test_em_live_camera_tela_e_som_nao_fazem_nada(j):
    _grupo_do_telegram(j)
    c = _com_chat_de_voz_dentro(j, ouvinte=True)
    c.conta_id = "t1"
    ditas = []
    j.fala.falar = lambda t, interromper=False: ditas.append(t)
    j._camera_do_chat_de_voz()
    j._tela_do_chat_de_voz()
    j._som_pc_do_chat_de_voz()
    assert ditas == ["Em uma live você só ouve."] * 3
    assert j.contas.p.chamadas_de_voz == []


def test_mudanca_do_que_mandamos_e_falada(j, monkeypatch):
    from aurora_social.nucleo import chat_de_voz as cv
    monkeypatch.setattr(jm.prioridade, "chamada_em_curso", lambda *a: None)
    monkeypatch.setattr(jm, "bipe", lambda *a, **k: None)
    j._atualizar_dialogo_chat_voz = lambda c: None
    ditas = []
    j.fala.falar = lambda t, interromper=False: ditas.append(t)
    base = dict(estado=cv.DENTRO, participantes=(), total=1)
    j.b.publicar(ev.EstadoChatDeVoz("t1", "-100123", nome="Amigos", **base))
    j.b.publicar(ev.EstadoChatDeVoz("t1", "-100123", nome="Amigos",
                                    camera=True, **base))
    assert ditas[-1] == "Câmera ligada."
    j.b.publicar(ev.EstadoChatDeVoz("t1", "-100123", nome="Amigos",
                                    tela=True, som_pc=True, **base))
    assert "Compartilhando a tela e o som do computador." in ditas[-1] or \
        "Câmera desligada." in ditas[-1]


from aurora_social.nucleo import chamadas as ch  # noqa: E402

# --------------------- chamadas em grupo do WhatsApp (experimental)
GRUPO_WA = "120363000000000001@g.us"


class ProvedorWaGrupo(ProvedorFalso):
    suporta_chamadas = True
    suporta_chamada_em_grupo = True
    suporta_video = False

    def __init__(self):
        super().__init__()
        self.feito = []
        self.candidatos = [("1@lid", "Bia"), ("2@lid", "Caio")]

    def ligar(self, cid, mic="", saida="", video=False, camera=None):
        self.feito.append(("ligar", cid, video))

    def entrar_chamada_em_andamento(self, cid, call_id, mic="", saida="",
                                    camera=None):
        self.feito.append(("entrar", cid, call_id))

    def candidatos_da_chamada(self, cid):
        return list(self.candidatos)

    def adicionar_participantes_chamada(self, cid, alvos):
        self.feito.append(("convidar", cid, list(alvos)))

    def dispositivos_de_audio(self):
        return [], []


def _grupo_do_whatsapp(j):
    j.contas.p = ProvedorWaGrupo()
    j.contas.provedores["w1"] = j.contas.p
    c = m.Conversa("w1", GRUPO_WA, "Amigos", "whatsapp", "grupo", data=AGORA)
    j.b.publicar(ev.ConversasAtualizadas("w1", [c]))
    j.estados["w1"] = ev.CONECTADA
    return j.indice[("w1", GRUPO_WA)]


def test_botao_do_grupo_do_whatsapp_so_com_a_caixa(j):
    c = _grupo_do_whatsapp(j)
    assert j._rotulo_do_botao_de_grupo(c) == ""
    j.cfg.set("chamada_grupo_whatsapp", True)
    assert j._rotulo_do_botao_de_grupo(c) == "Iniciar chamada em grupo"
    j.em_andamento[c.chave] = "G9"
    assert j._rotulo_do_botao_de_grupo(c) == "Iniciar chamada em grupo"
    j.cfg.set("chamada_em_andamento_whatsapp", True)
    assert j._rotulo_do_botao_de_grupo(c) == "Entrar na chamada em andamento"


def test_ligar_para_o_grupo_do_whatsapp_sem_pedir_video_so_liga_a_voz(j):
    c = _grupo_do_whatsapp(j)
    j.cfg.set("chamada_grupo_whatsapp", True)
    j.fala.falar = lambda t, interromper=False: None
    j._ligar_para(c)
    assert j.contas.p.feito == [("ligar", GRUPO_WA, False)]


def test_video_em_grupo_sem_a_caixa_avisa_e_nao_liga(j):
    c = _grupo_do_whatsapp(j)
    j.cfg.set("chamada_grupo_whatsapp", True)
    ditas = []
    j.fala.falar = lambda t, interromper=False: ditas.append(t)
    j._ligar_para(c, video=True)
    assert j.contas.p.feito == []
    assert any("Vídeo nas chamadas em grupo" in t for t in ditas)


def test_ligar_para_o_grupo_sem_a_caixa_explica_que_nao_da(j):
    c = _grupo_do_whatsapp(j)
    ditas = []
    j.fala.falar = lambda t, interromper=False: ditas.append(t)
    j._ligar_para(c)
    assert "não para grupos" in ditas[-1]
    assert j.contas.p.feito == []


def test_com_chamada_em_andamento_ligar_entra_nela(j):
    c = _grupo_do_whatsapp(j)
    j.cfg.set("chamada_grupo_whatsapp", True)
    j.cfg.set("chamada_em_andamento_whatsapp", True)
    j.fala.falar = lambda t, interromper=False: None
    j.b.publicar(ev.ChamadaEmAndamento("w1", GRUPO_WA, "G9", "1@lid"))
    assert j.em_andamento[c.chave] == "G9"
    j._ligar_para(c)
    assert j.contas.p.feito == [("entrar", GRUPO_WA, "G9")]
    j.b.publicar(ev.ChamadaEmAndamento("w1", GRUPO_WA, "G9", ativa=False))
    assert c.chave not in j.em_andamento


def test_chamada_em_grupo_na_janela_mostra_participantes_e_fala_quem_entra(
        j, monkeypatch):
    monkeypatch.setattr(jm.prioridade, "chamada_em_curso", lambda *a: None)
    monkeypatch.setattr(jm, "bipe", lambda *a, **k: None)
    j._atualizar_dialogo_chamada = lambda c: None
    ditas = []
    j.fala.falar = lambda t, interromper=False: ditas.append(t)
    base = dict(nome="Amigos", grupo=True, suporta_adicionar=True)
    j.b.publicar(ev.EstadoChamada("w1", GRUPO_WA, ch.EM_CHAMADA,
                                  participantes=(("1@lid", "Bia",
                                                  "connected"),), **base))
    assert j.chamada.grupo is True and j.chamada.suporta_adicionar is True
    assert ch.conectados(j.chamada) == 1
    j.b.publicar(ev.EstadoChamada(
        "w1", GRUPO_WA, ch.EM_CHAMADA, participantes=(
            ("1@lid", "Bia", "connected"), ("2@lid", "Caio", "connected")),
        **base))
    assert ditas[-1] == "Caio entrou na chamada."
    assert ch.conectados(j.chamada) == 2


def test_adicionar_participantes_abre_a_lista_e_convida_os_marcados(
        j, monkeypatch):
    c = _grupo_do_whatsapp(j)
    j.chamada = ch.Chamada("w1", GRUPO_WA, "Amigos", False, ch.EM_CHAMADA,
                           grupo=True, suporta_adicionar=True)
    ditas = []
    j.fala.falar = lambda t, interromper=False: ditas.append(t)
    visto = {}

    class DialogoFalso:
        def __init__(self, dono, candidatos, quem):
            visto["candidatos"] = candidatos

        def ShowModal(self):
            return jm.wx.ID_OK

        def escolhidos(self):
            return [visto["candidatos"][1]]

        def Destroy(self):
            pass
    monkeypatch.setattr(jm, "DialogoConvidar", DialogoFalso)
    j._mostrar_convites(j.chamada, j.contas.p,
                        j.contas.p.candidatos_da_chamada(GRUPO_WA))
    assert j.contas.p.feito == [("convidar", GRUPO_WA, [("2@lid", "Caio")])]
    assert "Convidando 1 pessoa" in ditas[-1]


def test_adicionar_participantes_sem_ninguem_para_convidar(j):
    _grupo_do_whatsapp(j)
    j.chamada = ch.Chamada("w1", GRUPO_WA, "Amigos", False, ch.EM_CHAMADA,
                           grupo=True, suporta_adicionar=True)
    ditas = []
    j.fala.falar = lambda t, interromper=False: ditas.append(t)
    j._mostrar_convites(j.chamada, j.contas.p, [])
    assert ditas[-1] == "Não há ninguém para convidar."


def test_adicionar_sem_chamada_em_andamento_ou_sem_a_caixa_explica(j):
    _grupo_do_whatsapp(j)
    ditas = []
    j.fala.falar = lambda t, interromper=False: ditas.append(t)
    j._adicionar_participantes()
    assert "em andamento" in ditas[-1]
    j.chamada = ch.Chamada("w1", GRUPO_WA, "Amigos", False, ch.EM_CHAMADA,
                           grupo=True, suporta_adicionar=False)
    j._adicionar_participantes()
    assert "Recursos experimentais" in ditas[-1]


def test_resultado_dos_convites_e_falado(j):
    ditas = []
    j.fala.falar = lambda t, interromper=False: ditas.append(t)
    j.b.publicar(ev.ResultadoDeConvites(
        "w1", GRUPO_WA, (("Bia", "invited"), ("Caio", "failed"))))
    assert ditas[-1] == "Convidei Bia. Não consegui convidar Caio."


def test_segunda_chamada_avisa_e_atalhos_trocam_ou_recusam(j, monkeypatch):
    sons = []
    monkeypatch.setattr(jm, "bipe", lambda t, *a, **k: sons.append(t))
    ditas = []
    j.fala.falar = lambda t, interromper=False: ditas.append(t)
    chamadas = []

    class P:
        suporta_video = False

        def aceitar_chamada_em_espera(self, cid, mic, saida, camera=None):
            chamadas.append(("aceitar", cid))

        def recusar_chamada_em_espera(self, cid):
            chamadas.append(("recusar", cid))
    monkeypatch.setattr(j, "_provedor_de_chamada", lambda conta: P())
    j.b.publicar(ev.ChamadaEmEspera("t1", "20", "Ana", False, "tocando"))
    dlg = j.espera_de_chamada["dlg"]
    assert sons[-1] == "toque"
    assert "está ligando por voz enquanto você está em outra chamada" in \
        ditas[-1]
    assert "Encerrar" in dlg.aceitar.GetLabel() and \
        "Recusar" in dlg.recusar.GetLabel()
    # o atalho de recusar recusa so a nova; o de atender troca de chamada
    j._ids_globais = {"recusar_global": 7}
    j._ao_atalho_global(types.SimpleNamespace(GetId=lambda: 7))
    assert chamadas == [("recusar", "20")]
    j._ids_globais = {"atender_global": 8}
    j._ao_atalho_global(types.SimpleNamespace(GetId=lambda: 8))
    assert chamadas[-1] == ("aceitar", "20")
    assert j.espera_de_chamada is None


def test_segunda_chamada_que_acaba_atualiza_o_aviso(j, monkeypatch):
    monkeypatch.setattr(jm, "bipe", lambda *a, **k: None)
    ditas = []
    j.fala.falar = lambda t, interromper=False: ditas.append(t)
    j.b.publicar(ev.ChamadaEmEspera("t1", "20", "Ana", False, "tocando"))
    dlg = j.espera_de_chamada["dlg"]
    j.b.publicar(ev.ChamadaEmEspera("t1", "20", "Ana", False, "perdida"))
    assert j.espera_de_chamada is None
    assert "sem ser atendida" in dlg.aviso.GetLabel()
    assert "sem ser atendida" in ditas[-1]


def test_segunda_chamada_que_vira_comum_fecha_o_aviso(j, monkeypatch):
    monkeypatch.setattr(jm, "bipe", lambda *a, **k: None)
    j.fala.falar = lambda *a, **k: None
    j.b.publicar(ev.ChamadaEmEspera("t1", "20", "Ana", False, "tocando"))
    assert j.espera_de_chamada is not None
    j.b.publicar(ev.EstadoChamada("t1", "20", ch.TOCANDO, "Ana", True))
    assert j.espera_de_chamada is None


def test_nova_enquete_avancada_no_whatsapp_sem_caixa(j, monkeypatch):
    _abrir_com_caixa(j)
    pedidos, vistos = [], []
    j.contas.p.PODE_CRIAR_ENQUETE = True
    j.contas.p.PODE_ENQUETE_AVANCADA = True
    j.contas.p.criar_enquete = lambda *a, **k: pedidos.append((a, k))
    j.estados["t1"] = ev.CONECTADA
    monkeypatch.setattr(j.contas, "servico", lambda c: "whatsapp")

    def pedir(pai, servico, fala, avancada=False):
        vistos.append(avancada)
        base = ("Q?", ["A", "B"], False, False)
        return base + ({"quiz": 0},) if avancada else base
    monkeypatch.setattr(jm.ui_nova_enquete, "pedir_enquete", pedir)
    j._nova_enquete()
    assert vistos == [True]
    assert pedidos[-1][1] == {"avancada": {"quiz": 0}}


# ------------------------------------------------ ritmo do encaminhamento
def _dialogo_que_escolhe(monkeypatch, *rodadas):
    """Um DialogoEncaminhar falso que escolhe, a cada abertura, a proxima
    lista de destinos de `rodadas`."""
    from aurora_social.interface import encaminhar as je
    abertas = []

    class Dialogo:
        def __init__(self, *a, **k):
            abertas.append(1)

        def ShowModal(self):
            return jm.wx.ID_OK

        def escolhidos(self):
            return rodadas[min(len(abertas), len(rodadas)) - 1]

        def Destroy(self):
            pass
    monkeypatch.setattr(je, "DialogoEncaminhar", Dialogo)
    return abertas


def _msgs_de_texto(n):
    return [m.Mensagem("t1", "10", "e%d" % i, texto="oi %d" % i,
                       data=AGORA + i) for i in range(n)]


def _wa(n):
    return [("w%d" % i, "10", "Pessoa %d" % i, "privada") for i in range(n)]


def test_encaminhar_muitos_nao_e_recusado_vai_para_a_fila_e_sai_devagar(
        j, monkeypatch):
    _abrir_com_caixa(j)
    _dialogo_que_escolhe(monkeypatch, _wa(7))
    perguntas, agendados, ditas = [], [], []
    monkeypatch.setattr(jm.wx, "MessageBox",
                        lambda t, *a, **k: perguntas.append(t) or jm.wx.YES)
    monkeypatch.setattr(jm.wx, "CallLater",
                        lambda ms, f, *a: agendados.append((ms, f)))
    j.fala.falar = lambda t, interromper=False: ditas.append(t)
    antes = len(j.contas.p.pedidos)
    j._encaminhar(_msgs_de_texto(2))   # 14 envios: 5 conversas logo, 4 na fila
    assert "14 envios" in perguntas[0] and "4 ficam numa fila" in perguntas[0]
    assert len(j.contas.p.pedidos) == antes + 1   # so o primeiro saiu
    assert j._encaminhando and len(j._fila_enc) == 13
    enviados = 1
    while agendados:
        ms, f = agendados.pop()
        # os 10 primeiros esperam de 2 a 5 s; os outros, de 10 a 20 s
        assert (2000 <= ms <= 5000) if enviados < 10 else             (10000 <= ms <= 20000)
        f()
        enviados += 1
    assert enviados == 14
    assert len(j.contas.p.pedidos) == antes + 14
    assert not j._encaminhando and not j._fila_enc
    assert any("Os primeiros 10 saíram. Faltam 4" in t for t in ditas)
    assert any("concluído: 14 envios" in t for t in ditas)


def test_muitas_mensagens_para_uma_conversa_saem_logo_ate_50(j, monkeypatch):
    _abrir_com_caixa(j)
    _dialogo_que_escolhe(monkeypatch, _wa(1))
    perguntas, agendados = [], []
    monkeypatch.setattr(jm.wx, "MessageBox",
                        lambda t, *a, **k: perguntas.append(t) or jm.wx.YES)
    monkeypatch.setattr(jm.wx, "CallLater",
                        lambda ms, f, *a: agendados.append((ms, f)))
    j.fala.falar = lambda t, interromper=False: None
    j._encaminhar(_msgs_de_texto(50))
    assert not perguntas
    while agendados:
        ms, f = agendados.pop()
        assert 2000 <= ms <= 5000
        f()
    assert not j._encaminhando


def test_encaminhar_e_cancelado_na_pergunta_nao_envia_nada(j, monkeypatch):
    _abrir_com_caixa(j)
    _dialogo_que_escolhe(monkeypatch, _wa(6))
    monkeypatch.setattr(jm.wx, "MessageBox", lambda *a, **k: jm.wx.NO)
    antes = len(j.contas.p.pedidos)
    j._encaminhar(_msgs_de_texto(1))              # 6 conversas: 1 na fila
    assert len(j.contas.p.pedidos) == antes and not j._fila_enc


def test_ate_5_conversas_saem_logo_sem_perguntar(j, monkeypatch):
    _abrir_com_caixa(j)
    _dialogo_que_escolhe(monkeypatch, _wa(3))
    agendados, ditas = [], []
    monkeypatch.setattr(jm.wx, "CallLater",
                        lambda ms, f, *a: agendados.append((ms, f)))
    j.fala.falar = lambda t, interromper=False: ditas.append(t)
    antes = len(j.contas.p.pedidos)
    j._encaminhar(_msgs_de_texto(1))
    assert len(j.contas.p.pedidos) == antes + 1
    assert 2000 <= agendados[0][0] <= 5000
    while agendados:
        agendados.pop()[1]()
    assert len(j.contas.p.pedidos) == antes + 3 and not j._encaminhando
    assert any("concluído: 3 envios" in t for t in ditas)


def test_outro_encaminhamento_durante_um_entra_no_fim_da_mesma_fila(
        j, monkeypatch):
    _abrir_com_caixa(j)
    _dialogo_que_escolhe(monkeypatch, _wa(2))
    agendados, ditas = [], []
    monkeypatch.setattr(jm.wx, "CallLater",
                        lambda ms, f, *a: agendados.append((ms, f)))
    j.fala.falar = lambda t, interromper=False: ditas.append(t)
    antes = len(j.contas.p.pedidos)
    j._encaminhar(_msgs_de_texto(1))              # 2 envios: 1 sai, 1 espera
    j._encaminhar(_msgs_de_texto(1))              # +2 na mesma fila
    assert len(j.contas.p.pedidos) == antes + 1
    assert len(j._fila_enc) == 3
    assert any("acrescentados à fila" in t for t in ditas)
    while agendados:
        agendados.pop()[1]()
    assert len(j.contas.p.pedidos) == antes + 4 and not j._encaminhando


def test_fechar_com_fila_de_encaminhamento_pergunta_e_o_nao_segura(
        j, monkeypatch):
    perguntas = []
    monkeypatch.setattr(jm.wx, "MessageBox",
                        lambda t, *a, **k: perguntas.append(t) or jm.wx.NO)
    j._fila_enc = [("whatsapp", True, lambda: ("ok", None))] * 4

    class Evt:
        vetado = False

        def Veto(self):
            self.vetado = True
    e = Evt()
    j.cfg.set("segundo_plano", False)
    j._ao_fechar(e)
    assert e.vetado and "4 envios na fila" in perguntas[0]


# ----------------------------- voz longa: converter em segundo plano
def test_gravacao_rapida_longa_e_preparada_fora_da_janela_e_sai_sozinha(
        j, monkeypatch, tmp_path):
    from aurora_social.midia.gravador import MICROFONE
    _preparar_gravacao_rapida(j, monkeypatch, tmp_path)
    monkeypatch.setattr(GravadorFalso, "decorrido", 460.0)
    ditas = []
    j.fala.falar = lambda t, interromper=False: ditas.append(t)
    guardado = {}
    monkeypatch.setattr(jm, "parar_em_segundo_plano",
                        lambda g, depois: guardado.update(g=g, depois=depois))
    j._gravar_rapido(MICROFONE)
    j._gravar_rapido(MICROFONE)                    # para: converte fora
    assert j._gravacao_rapida is None
    assert any("Preparando a gravação de 7:40" in t for t in ditas)
    assert not [p for p in j.contas.p.pedidos if p[0] == "arquivo"]
    gravacao = guardado["g"].parar()               # o que a thread faria
    guardado["depois"](gravacao, None)             # volta para a janela
    pedido = [p for p in j.contas.p.pedidos if p[0] == "arquivo"][-1]
    assert pedido[2] == m.VOZ


def test_gravacao_rapida_longa_pode_ser_preparada_em_silencio(
        j, monkeypatch, tmp_path):
    from aurora_social.midia.gravador import MICROFONE
    _preparar_gravacao_rapida(j, monkeypatch, tmp_path)
    monkeypatch.setattr(GravadorFalso, "decorrido", 460.0)
    ditas = []
    j.fala.falar = lambda t, interromper=False: ditas.append(t)
    guardado = {}
    monkeypatch.setattr(jm, "parar_em_segundo_plano",
                        lambda g, depois: guardado.update(g=g, depois=depois))
    j.cfg.set("falar_voz_preparando", False)
    j._gravar_rapido(MICROFONE)
    j._gravar_rapido(MICROFONE)
    assert not [t for t in ditas if "Preparando a gravação" in t]
    assert guardado                       # a conversao em segundo plano segue


def test_gravacao_rapida_longa_que_falha_ao_converter_avisa(
        j, monkeypatch, tmp_path):
    from aurora_social.midia.gravador import MICROFONE, ErroGravacao
    _preparar_gravacao_rapida(j, monkeypatch, tmp_path)
    monkeypatch.setattr(GravadorFalso, "decorrido", 300.0)
    ditas = []
    j.fala.falar = lambda t, interromper=False: ditas.append(t)
    guardado = {}
    monkeypatch.setattr(jm, "parar_em_segundo_plano",
                        lambda g, depois: guardado.update(depois=depois))
    j._gravar_rapido(MICROFONE)
    j._gravar_rapido(MICROFONE)
    guardado["depois"](None, ErroGravacao("Não consegui salvar a gravação."))
    assert ditas[-1] == "Não consegui salvar a gravação."
    assert not [p for p in j.contas.p.pedidos if p[0] == "arquivo"]


def test_gravacao_rapida_longa_vai_para_a_conversa_onde_foi_parada(
        j, monkeypatch, tmp_path):
    from aurora_social.midia.gravador import MICROFONE
    _preparar_gravacao_rapida(j, monkeypatch, tmp_path)
    monkeypatch.setattr(GravadorFalso, "decorrido", 200.0)
    guardado = {}
    monkeypatch.setattr(jm, "parar_em_segundo_plano",
                        lambda g, depois: guardado.update(g=g, depois=depois))
    j._gravar_rapido(MICROFONE)
    parada_em = j.atual
    j._gravar_rapido(MICROFONE)
    j.atual = ("t1", "outra")                      # mudou enquanto convertia
    abertas = []
    j._abrir_conversa_de = lambda conv: abertas.append(conv)
    guardado["depois"](guardado["g"].parar(), None)
    assert abertas == [j.indice[parada_em]]


def test_gravacao_curta_continua_saindo_na_hora(j, monkeypatch, tmp_path):
    from aurora_social.midia.gravador import MICROFONE
    _preparar_gravacao_rapida(j, monkeypatch, tmp_path)           # 4 s
    monkeypatch.setattr(jm, "parar_em_segundo_plano", lambda *a: (_ for _ in (
    )).throw(AssertionError("nao devia ir para segundo plano")))
    j._gravar_rapido(MICROFONE)
    j._gravar_rapido(MICROFONE)
    assert [p for p in j.contas.p.pedidos if p[0] == "arquivo"]


def test_terceira_caixa_so_com_uma_conta_do_servico():
    from aurora_social.nucleo import pastas as pn
    contas = [("t1", "telegram"), ("t2", "telegram"), ("w1", "whatsapp")]
    assert pn.conta_unica("telegram", contas) is None
    assert pn.conta_unica("conta:t2", contas) == "t2"
    assert pn.conta_unica("whatsapp", contas) == "w1"


def test_alt6_diz_por_que_a_caixa_de_pastas_nao_esta_disponivel(j):
    ditas = []
    j.fala.falar = lambda t, interromper=False: ditas.append(t)
    j.filtro_conta = "todas"
    j._ir_pasta()
    assert "uma conta escolhida" in ditas[-1]
    j._aplicar_filtros_personalizados({"ativo": True, "lista": [
        {"id": "a", "nome": "Grupos", "contas": [], "tipos": ["grupos"]}]})
    j._ir_pasta()
    assert "personalizados" in ditas[-1]
    assert j.cx_pasta.visivel is False


def test_codigo_sem_conexao_refaz_a_conexao_e_gera_sozinho(j, monkeypatch):
    """O WhatsApp so mantem o QR por uns 2 min e 40 s e depois fecha a
    conexao: quem pede o codigo depois disso recebia 'websocket not connected'.
    Agora a janela refaz a conexao e pede o codigo de novo no primeiro QR."""
    class Sincrono:
        def __init__(self, target=None, args=(), **k):
            self.target = target

        def start(self):
            if "_tocar" not in getattr(self.target, "__name__", ""):
                self.target()
    monkeypatch.setattr(jm.threading, "Thread", Sincrono)
    j.adicionar_conta("whatsapp")
    dlg = j.pareamentos["w-nova"]
    dlg._ir_para("codigo")
    dlg.telefone.SetValue("+351 91 727 1530")
    dlg._gerar()
    assert j.contas.p.pedidos[-1] == ("codigo", "+351917271530")
    ditas = []
    dlg.falar = j.fala.falar = lambda t, interromper=False: ditas.append(t)
    j.b.publicar(ev.PareamentoFalhou("w-nova", "sem_conexao"))
    assert j.contas.reiniciadas == ["w-nova"]
    assert any("tinha fechado" in t for t in ditas)
    assert dlg.falhas == 0                    # nao conta como recusa
    assert dlg.botao_gerar.IsEnabled()
    antes = len(j.contas.p.pedidos)
    j.b.publicar(ev.QrPareamento("w-nova", "2@novo"))   # a conexao voltou
    assert j.contas.p.pedidos[antes:] == [("codigo", "+351917271530")]
    assert not dlg.botao_gerar.IsEnabled()
    assert dlg.codigo.GetValue() == "Gerando o código..."
    assert any("Conexão refeita" in t for t in ditas)
    # um QR seguinte nao pede o codigo outra vez
    j.b.publicar(ev.QrPareamento("w-nova", "2@outro"))
    assert len(j.contas.p.pedidos) == antes + 1


def test_codigo_sem_conexao_desiste_depois_de_duas_reconexoes(j, monkeypatch):
    class Sincrono:
        def __init__(self, target=None, args=(), **k):
            self.target = target

        def start(self):
            if "_tocar" not in getattr(self.target, "__name__", ""):
                self.target()
    monkeypatch.setattr(jm.threading, "Thread", Sincrono)
    j.adicionar_conta("whatsapp")
    dlg = j.pareamentos["w-nova"]
    dlg._ir_para("codigo")
    dlg.telefone.SetValue("+351 91 727 1530")
    dlg._gerar()
    ditas = []
    dlg.falar = j.fala.falar = lambda t, interromper=False: ditas.append(t)
    for _ in range(3):
        j.b.publicar(ev.PareamentoFalhou("w-nova", "sem_conexao"))
    assert len(j.contas.reiniciadas) == 2
    assert "Não consegui reconectar" in ditas[-1]


def test_qr_vencido_pede_outro_sem_contar_como_recusa(j, monkeypatch):
    class Sincrono:
        def __init__(self, target=None, args=(), **k):
            self.target = target

        def start(self):
            if "_tocar" not in getattr(self.target, "__name__", ""):
                self.target()
    monkeypatch.setattr(jm.threading, "Thread", Sincrono)
    j.adicionar_conta("whatsapp")
    dlg = j.pareamentos["w-nova"]
    dlg._ir_para("qr")
    ditas = []
    dlg.falar = j.fala.falar = lambda t, interromper=False: ditas.append(t)
    j.b.publicar(ev.PareamentoFalhou("w-nova", "qr_expirou"))
    assert j.contas.reiniciadas == ["w-nova"] and dlg.falhas == 0
    assert any("QR Code venceu" in t for t in ditas)
    for _ in range(4):
        j.b.publicar(ev.PareamentoFalhou("w-nova", "qr_expirou"))
    assert len(j.contas.reiniciadas) == 5
    j.b.publicar(ev.PareamentoFalhou("w-nova", "qr_expirou"))   # a sexta
    assert len(j.contas.reiniciadas) == 5
    assert "venceu várias vezes" in ditas[-1]


def test_qr_vencido_com_codigo_ja_gerado_nao_mexe_na_conexao(j, monkeypatch):
    class Sincrono:
        def __init__(self, target=None, args=(), **k):
            self.target = target

        def start(self):
            if "_tocar" not in getattr(self.target, "__name__", ""):
                self.target()
    monkeypatch.setattr(jm.threading, "Thread", Sincrono)
    j.adicionar_conta("whatsapp")
    dlg = j.pareamentos["w-nova"]
    dlg._ir_para("codigo")
    dlg.telefone.SetValue("+55 51 99999 8888")
    dlg._gerar()
    j.b.publicar(ev.PareamentoFalhou("w-nova", "qr_expirou"))
    assert not hasattr(j.contas, "reiniciadas")


def test_qr_vencido_na_tela_do_codigo_refaz_em_silencio(j, monkeypatch):
    class Sincrono:
        def __init__(self, target=None, args=(), **k):
            self.target = target

        def start(self):
            if "_tocar" not in getattr(self.target, "__name__", ""):
                self.target()
    monkeypatch.setattr(jm.threading, "Thread", Sincrono)
    j.adicionar_conta("whatsapp")
    dlg = j.pareamentos["w-nova"]
    dlg._ir_para("codigo")
    ditas = []
    dlg.falar = j.fala.falar = lambda t, interromper=False: ditas.append(t)
    j.b.publicar(ev.PareamentoFalhou("w-nova", "qr_expirou"))
    assert j.contas.reiniciadas == ["w-nova"]
    assert not ditas                    # nao interrompe quem esta digitando


def test_em_chamada_cala_aviso_de_mensagem_nova_so_com_a_opcao(j, monkeypatch):
    from aurora_social.nucleo import chamadas as ch_
    j._fechar_conversa()
    conv = j.indice[("t1", "20")]
    sons, ditas = [], []
    monkeypatch.setattr(jm, "bipe", lambda n, **k: sons.append(n))
    j.fala.falar = lambda t, interromper=False: ditas.append(t)
    j.cfg.set("falar_novas_outras_conversas", True)
    j.IsActive = lambda: True
    j.chamada = ch_.Chamada("t1", "20", "Ana", True, ch_.EM_CHAMADA)
    j.cfg.set("calar_avisos_em_chamada", False)       # padrao: nao cala
    a = msg("21", "chamada, opcao desligada", conversa="20")
    a.minha = False
    j._ev_nova(ev.MensagemNova(a, conv))
    assert sons and ditas
    sons.clear()
    ditas.clear()
    j.cfg.set("calar_avisos_em_chamada", True)
    b = msg("22", "em chamada, opcao ligada", conversa="20")
    b.minha = False
    j._ev_nova(ev.MensagemNova(b, conv))
    assert sons == [] and ditas == []
    j.chamada.estado = ch_.TOCANDO                    # tocando: ainda avisa
    c = msg("23", "tocando", conversa="20")
    c.minha = False
    j._ev_nova(ev.MensagemNova(c, conv))
    assert sons and ditas


class _ProvedorQueEncaminha:
    PODE_ENCAMINHAR_ORIGINAL = True

    def __init__(self, conta_id):
        self.conta = type("C", (), {"id": conta_id})()
        self.feitos = []

    def encaminhar_original(self, cid, origem, msg_id):
        self.feitos.append(("original", cid, origem, msg_id))

    def enviar_texto(self, cid, texto, resposta_a="", mencoes=None,
                     encaminhada=False):
        self.feitos.append(("texto", cid, texto, encaminhada))


def test_rotulo_encaminhada_e_opcao_ligada_de_fabrica(j):
    assert j.cfg.get("rotulo_encaminhada") is True


def test_encaminhar_no_telegram_da_mesma_conta_usa_o_encaminhamento_do_servico(j):
    from aurora_social.nucleo import encaminhar as enc
    p = _ProvedorQueEncaminha("t1")
    item = enc.Item("texto", "oi", origem=("t1", "50", "7"))
    assert j._enviar_um_item(p, "60", item) == ("ok", None)
    assert p.feitos == [("original", "60", "50", "7")]
    # outra conta, ou sem origem: reenvia o conteudo, com o rotulo
    p.feitos.clear()
    j._enviar_um_item(p, "60", enc.Item("texto", "oi", origem=("t2", "5", "1")))
    assert p.feitos == [("texto", "60", "oi", True)]


def test_encaminhar_sem_a_opcao_reenvia_sem_rotulo(j):
    from aurora_social.nucleo import encaminhar as enc
    j.cfg.set("rotulo_encaminhada", False)
    p = _ProvedorQueEncaminha("t1")
    j._enviar_um_item(p, "60", enc.Item("texto", "oi", origem=("t1", "50", "7")))
    assert p.feitos == [("texto", "60", "oi", False)]


class TeclaTreino(Tecla):
    def __init__(self, codigo, ctrl=False, shift=False):
        super().__init__(codigo, shift=shift, ctrl=ctrl)

    def GetUnicodeKey(self):
        return self.codigo if 32 < self.codigo < 127 else 0


def test_treinamento_do_teclado_fala_e_nao_executa(j):
    ditas = []
    j.fala.falar = lambda t, interromper=False: ditas.append(t)
    j.lista_conv.SetSelection(0)
    j._treinamento_do_teclado()                   # Control F1 (pelo menu)
    assert j._treinando and "ligado" in ditas[-1]
    # Enter na lista de conversas diz o que faria, mas nao abre a conversa
    j._char_hook(TeclaTreino(wx_falso.WXK_RETURN))
    assert ditas[-1] == "Enter: Abre a conversa selecionada"
    assert j.atual is None
    # so um modificador nao fala
    antes = len(ditas)
    j._char_hook(TeclaTreino(-5))
    assert len(ditas) == antes
    # Control F1 sai; depois disso o Enter volta a abrir a conversa
    j._char_hook(TeclaTreino(wx_falso.WXK_F1, ctrl=True))
    assert not j._treinando and "desligado" in ditas[-1]
    j._char_hook(TeclaTreino(wx_falso.WXK_RETURN))
    assert j.atual is not None


def test_esc_sai_do_treinamento(j):
    ditas = []
    j.fala.falar = lambda t, interromper=False: ditas.append(t)
    j._treinamento_do_teclado()
    j._char_hook(TeclaTreino(wx_falso.WXK_ESCAPE))
    assert not j._treinando and "desligado" in ditas[-1]


def test_online_mostra_trancadas_so_com_a_opcao_e_pede_o_codigo(j):
    _com_trancada(j)
    j.cfg.set("online_lista", True)
    j._montar_tipos()
    j.online.mudar(("t1", "50"), "online")
    j._online_set = frozenset(j.online.online())
    _tipo(j, "online")
    assert "Segredo" not in _nomes(j)            # trancada escondida
    j._aplicar_opcao("online_trancadas", True)
    assert _nomes(j) == ["Segredo"]
    assert not j.trancadas_liberadas
    # abrir pede o codigo: errado ou cancelado, nao abre
    ditas = []
    j.fala.falar = lambda t, interromper=False: ditas.append(t)
    conv_ = j.indice[("t1", "50")]
    for resposta in (None, "1111"):
        j._pedir_codigo_trancadas = lambda r=resposta: r
        j._abrir_conversa(conv_)
        assert j.atual != ("t1", "50") and not j.trancadas_liberadas
    assert ditas[-1] == "Código incorreto."
    # codigo certo: libera sem trocar de tipo
    j._pedir_codigo_trancadas = lambda: "2468"
    assert j._liberar_para_conversa(conv_)
    assert j.trancadas_liberadas and j.filtro_tipo == "online"
    # liberada, nao pergunta de novo
    j._pedir_codigo_trancadas = lambda: 1 / 0
    assert j._liberar_para_conversa(conv_)


def test_filtrar_por_participante_mostra_so_as_dele_e_esc_volta(j):
    ana, bia = _grupo_com_silenciado(j)
    ditas = []
    j.fala.falar = lambda t, interromper=False: ditas.append(t)
    assert j._pode_filtrar_autor(ana)
    j._filtrar_por_autor(ana)
    assert [x.id for x in j._mensagens_atuais()] == ["6"]
    assert "Só mensagens de Ana" in ditas[-1]
    assert any("da Ana" in t for t in j._itens_msgs)
    assert not any("da Bia" in t for t in j._itens_msgs)
    # outro endereco da mesma pessoa tambem entra
    j.contas.p.formas_do_endereco = lambda i: {i, "ana@lid", "55@s.net"}
    outra = msg("8", "de novo", conversa="20")
    outra.remetente = "55@s.net"
    j._formas_cache.clear()
    assert j._do_autor_filtrado(outra)
    # Esc/Mostrar todas tira o filtro
    assert j._limpar_filtro_autor() is True
    assert j._limpar_filtro_autor() is False
    assert {"6", "7"} <= {x.id for x in j._mensagens_atuais()}


def test_filtro_de_participante_cai_ao_fechar_a_conversa(j):
    ana, _ = _grupo_com_silenciado(j)
    j._filtrar_por_autor(ana)
    j._fechar_conversa()
    j._abrir_conversa(j.indice[("t1", "20")])
    assert j._filtro_autor is None


def test_filtrar_so_em_grupo(j):
    _abrir_com_caixa(j)
    x = msg("9", "oi", conversa="20")
    x.remetente = "ana@lid"
    assert not j._pode_filtrar_autor(x)


def test_menu_da_imagem_tem_descrever_com_o_be_my_eyes_so_se_instalado(
        j, monkeypatch, tmp_path):
    x, _ = _ia_pronta(j, monkeypatch, tmp_path, tipo=m.FOTO,
                      nome="foto.jpg")
    monkeypatch.setattr(jm.be_my_eyes, "instalado", lambda: False)
    assert "Descrever com o Be My Eyes" not in [
        r for r, _ in j._opcoes_ia(x)]
    monkeypatch.setattr(jm.be_my_eyes, "instalado", lambda: True)
    opcoes = dict(j._opcoes_ia(x))
    assert "Descrever com o Be My Eyes" in opcoes
    # o botao depois da lista continua so com a primeira opcao de IA
    assert "Descrever com o Be My Eyes" not in [
        r for r, _ in j._acoes_de_midia(x)]
    abertas = []
    monkeypatch.setattr(jm.be_my_eyes, "preparar",
                        lambda origem, pasta: abertas.append(origem) or "c.jpg")
    monkeypatch.setattr(jm.be_my_eyes, "abrir", lambda c: True)
    monkeypatch.setattr(jm.be_my_eyes, "apagar_depois", lambda c: None)
    monkeypatch.setattr(jm.be_my_eyes, "iniciar_leitura", lambda **kw: None)
    opcoes["Descrever com o Be My Eyes"]()
    assert len(abertas) == 1


def test_be_my_eyes_traz_a_descricao_para_a_mensagem(
        j, monkeypatch, tmp_path):
    x, _ = _ia_pronta(j, monkeypatch, tmp_path, tipo=m.FOTO,
                      nome="foto.jpg")
    monkeypatch.setattr(jm.be_my_eyes, "preparar",
                        lambda origem, pasta: "c.jpg")
    monkeypatch.setattr(jm.be_my_eyes, "abrir", lambda c: True)
    monkeypatch.setattr(jm.be_my_eyes, "apagar_depois", lambda c: None)
    pedidos = []
    monkeypatch.setattr(jm.be_my_eyes, "iniciar_leitura",
                        lambda **kw: pedidos.append(kw) or "proc")
    monkeypatch.setattr(jm.be_my_eyes, "ler_resposta",
                        lambda proc: "Uma casa vermelha.")
    monkeypatch.setattr(jm.wx, "CallAfter", lambda f, *a: f(*a))
    j.cfg.set("be_my_eyes_capturar", True)
    j.cfg.set("be_my_eyes_fechar", True)
    ditas = []
    j.fala.falar = lambda t, interromper=False: ditas.append(t)
    j._bme_descrever(x)
    for t in jm.threading.enumerate():
        if t.name == "bme-leitura":
            t.join(5)
    assert pedidos == [{"fechar": True}]
    ia = m.extras_de(x)["ia"]
    assert ia["texto"] == "Uma casa vermelha."
    assert ia["provedor"] == "Be My Eyes"
    # o Be My Eyes ja falou o texto: o Aurora Social nao repete
    assert not any("casa vermelha" in t for t in ditas)
    assert "Descrição na mensagem." in ditas


def test_be_my_eyes_sem_captura_so_abre_a_imagem(j, monkeypatch, tmp_path):
    x, _ = _ia_pronta(j, monkeypatch, tmp_path, tipo=m.FOTO,
                      nome="foto.jpg")
    monkeypatch.setattr(jm.be_my_eyes, "preparar",
                        lambda origem, pasta: "c.jpg")
    monkeypatch.setattr(jm.be_my_eyes, "abrir", lambda c: True)
    monkeypatch.setattr(jm.be_my_eyes, "apagar_depois", lambda c: None)
    chamadas = []
    monkeypatch.setattr(jm.be_my_eyes, "iniciar_leitura",
                        lambda **kw: chamadas.append(kw))
    j.cfg.set("be_my_eyes_capturar", False)
    j._bme_descrever(x)
    assert chamadas == []
    assert not m.extras_de(x)["ia"].get("texto")


def _grupo_com_threads(j):
    j.indice[("t1", "10")].tipo = "grupo"
    j._aplicar_opcao("conversas_em_threads", True)
    conv = j.indice[("t1", "10")]
    j._abrir_conversa(conv)
    for i, (id_, resp) in enumerate([("p1", ""), ("r1", "p1"), ("r2", "r1"),
                                     ("p2", "")]):
        j.b.publicar(ev.MensagemNova(
            m.Mensagem("t1", "10", id_, data=AGORA + 100 + i,
                       texto="t" + id_, resposta_a=resp), conv))
    return conv


def test_threads_escondem_as_respostas_e_o_enter_abre(j):
    _grupo_com_threads(j)
    assert "p1" in j.mapa and "p2" in j.mapa
    assert "r1" not in j.mapa and "r2" not in j.mapa
    assert j._respostas_das_raizes == {"p1": 2}
    assert any("2 respostas" in t for t in j.lista_msgs.itens)
    j.lista_msgs.SetSelection(j.mapa.index("p1"))
    j._detalhes_ou_marcador()
    assert j._thread == "p1"
    assert "r1" in j.mapa and "r2" in j.mapa and "p2" not in j.mapa
    assert j._fechar_thread()
    assert "p2" in j.mapa and "r1" not in j.mapa
    assert not j._fechar_thread()


def test_threads_abrem_ao_ir_a_uma_resposta_escondida(j):
    _grupo_com_threads(j)
    alvo = next(x for x in j.cache[("t1", "10")] if x.id == "r2")
    j._mostrar_mensagem(alvo)
    assert j._thread == "p1" and "r2" in j.mapa


def test_threads_desligadas_mostram_tudo(j):
    _grupo_com_threads(j)
    j._aplicar_opcao("conversas_em_threads", False)
    assert "r1" in j.mapa and "r2" in j.mapa and j._thread is None


# ------------------------------------------- mesma pessoa em duas contas
TEL_JUNTO = "5551999998888@s.whatsapp.net"


def _msg_w(conta, id, texto, minha=False, data=None):
    return m.Mensagem(conta, TEL_JUNTO, id, autor="Ana", minha=minha,
                      data=data or AGORA + int(id), texto=texto,
                      estado=m.ENVIADA if minha else "")


def _duas_contas(j, ligada=True):
    j.cfg.set("juntar_contas_do_mesmo_contato", ligada)
    j.b.publicar(ev.EstadoConta("w1", ev.CONECTADA))
    j.b.publicar(ev.EstadoConta("w2", ev.CONECTADA))
    j.b.publicar(ev.ConversasAtualizadas("w1", [m.Conversa(
        "w1", TEL_JUNTO, "Ana", "whatsapp", "privada", nao_lidas=1,
        data=AGORA - 50)]))
    j.b.publicar(ev.ConversasAtualizadas("w2", [m.Conversa(
        "w2", TEL_JUNTO, "Ana", "whatsapp", "privada", nao_lidas=2,
        data=AGORA - 5)]))


def test_mesma_pessoa_em_duas_contas_vira_um_item_so(j):
    _duas_contas(j)
    ana = [i for i in j.lista_conv.itens if i.startswith("Ana, WhatsApp")]
    assert len(ana) == 1 and "3 não lidas" in ana[0]
    assert ("w2", TEL_JUNTO) in j._ocultas


def test_sem_a_opcao_cada_conta_tem_a_sua_conversa(j):
    _duas_contas(j, ligada=False)
    assert len([i for i in j.lista_conv.itens if i.startswith("Ana, WhatsApp")]) == 2


def test_conversa_juntada_mostra_as_mensagens_das_duas_contas_em_ordem(j):
    _duas_contas(j)
    j.banco.salvar_mensagens([_msg_w("w1", "1", "pela pessoal"),
                              _msg_w("w2", "2", "pela business")])
    j._abrir_conversa(j.indice[("w2", TEL_JUNTO)])    # abre a principal
    assert j.atual == ("w1", TEL_JUNTO)
    textos = [x.texto for x in j._mensagens_atuais()]
    assert textos == ["pela pessoal", "pela business"]
    # as duas contas foram avisadas de que a conversa foi lida
    assert ("lida", TEL_JUNTO) in j.contas.p.pedidos
    assert j.indice[("w2", TEL_JUNTO)].nao_lidas == 0


def test_mensagem_nova_da_outra_conta_entra_na_conversa_aberta(j):
    _duas_contas(j)
    j._abrir_conversa(j.indice[("w1", TEL_JUNTO)])
    j.b.publicar(ev.MensagemNova(_msg_w("w2", "5", "chegou pela business")))
    assert [x.texto for x in j._mensagens_atuais()] == [
        "chegou pela business"]
    assert j.indice[("w2", TEL_JUNTO)].nao_lidas == 0   # aberta: ja lida


def test_resposta_sai_pela_conta_que_recebeu_a_mensagem(j):
    _duas_contas(j)
    j.banco.salvar_mensagens([_msg_w("w1", "1", "pela pessoal"),
                              _msg_w("w2", "2", "pela business")])
    j._abrir_conversa(j.indice[("w1", TEL_JUNTO)])
    j.resposta_a = next(x for x in j._mensagens_atuais() if x.conta_id == "w2")
    assert j._chave_do_envio() == ("w2", TEL_JUNTO)     # sem perguntar


def test_mensagem_nova_pergunta_a_conta_quando_ha_duas_na_conversa(j):
    _duas_contas(j)
    j.banco.salvar_mensagens([_msg_w("w1", "1", "pela pessoal"),
                              _msg_w("w2", "2", "pela business")])
    j._abrir_conversa(j.indice[("w1", TEL_JUNTO)])
    wx_falso.escolha_lista[0] = 0
    try:
        assert j._chave_do_envio() == ("w1", TEL_JUNTO)
        j._conta_do_envio = None
        wx_falso.escolha_lista[0] = 1
        assert j._chave_do_envio() == ("w2", TEL_JUNTO)
        # a escolha vale por um instante: o anexo nao pergunta duas vezes
        wx_falso.escolha_lista[0] = 0
        assert j._chave_do_envio() == ("w2", TEL_JUNTO)
        j._conta_do_envio = None
        wx_falso.resposta_lista[0] = wx_falso.ID_CANCEL
        assert j._chave_do_envio() is None              # desistiu
    finally:
        wx_falso.escolha_lista[0] = 0
        wx_falso.resposta_lista[0] = wx_falso.ID_OK


def test_so_uma_conta_na_conversa_envia_sem_perguntar(j):
    _duas_contas(j)
    j.banco.salvar_mensagens([_msg_w("w2", "2", "so pela business")])
    j._abrir_conversa(j.indice[("w1", TEL_JUNTO)])
    assert j._chave_do_envio() == ("w2", TEL_JUNTO)


def test_threads_ordenam_pela_ultima_resposta(j):
    conv = _grupo_com_threads(j)
    j.b.publicar(ev.MensagemNova(
        m.Mensagem("t1", "10", "r3", data=AGORA + 200, texto="nova",
                   resposta_a="p1"), conv))
    assert j.mapa.index("p2") < j.mapa.index("p1")


def test_threads_marcador_e_aviso_na_raiz(j):
    conv = _grupo_com_threads(j)
    j.b.publicar(ev.MensagemNova(
        m.Mensagem("t1", "10", "r3", data=AGORA + 200, texto="nova",
                   resposta_a="p1"), conv))
    j.b.publicar(ev.MensagemNova(
        m.Mensagem("t1", "10", "r0", data=AGORA + 150, texto="velha",
                   resposta_a="p2"), conv))
    j.marcador_id, j.marcador_n = "r3", 1
    j._preencher_mensagens(jm.MARCADOR)
    assert j.mapa.index(jm.MARCADOR) == j.mapa.index("p1") - 1
    assert any("3 respostas, 1 não lida" in t for t in j.lista_msgs.itens)
    # Alt+2 na lista de mensagens (marcador visivel) fica no marcador
    j.lista_msgs.SetSelection(0)
    j.caixa.SetFocus()
    j._ir_nao_lidas()
    assert j.lista_msgs.GetSelection() == j.mapa.index(jm.MARCADOR)
    # dentro de outra thread sem nao lidas, Alt+2 vai a que tem
    j._thread = None
    j._preencher_mensagens(jm.MARCADOR)
    j._thread = "p2"
    j._preencher_mensagens()
    assert jm.MARCADOR not in j.mapa
    j.caixa.SetFocus()
    j._ir_nao_lidas()
    assert j._thread == "p1"
    assert j.mapa[j.lista_msgs.GetSelection()] == jm.MARCADOR
    assert j.mapa[j.lista_msgs.GetSelection() + 1] == "r3"


# --------------------------------------------------------- porta Linux
def test_linux_esconde_menu_do_instalador_e_atalhos_globais(tmp_path,
                                                            monkeypatch):
    """No Linux nao ha instalador .exe nem RegisterHotKey: nem os itens do
    menu Ferramentas nem as opcoes globais aparecem na janela de atalhos."""
    monkeypatch.setattr(jm.plataforma, "WIN", False)
    cfg = config.Config()
    banco = Banco(str(tmp_path / "linux.db"))
    janela = jm.Janela(cfg, banco, ev.Barramento())
    try:
        for chave in ("instalar", "criar_portatil", "desinstalar"):
            assert chave not in janela.itens
        for chave in jm.ATALHOS_GLOBAIS:
            assert chave not in janela.atalhos.acoes
    finally:
        banco.fechar()
        janela.Destroy()


def test_linux_nao_chama_RegisterHotKey(j, monkeypatch):
    feitos = []
    monkeypatch.setattr(jm.plataforma, "WIN", False)
    j.RegisterHotKey = lambda *a: feitos.append(a) or True
    j.UnregisterHotKey = lambda id_: None
    j._aplicar_opcao("atalhos", {"mostrar_janela": "Ctrl+Alt+Z"})
    assert feitos == []


def test_app_ativo_no_linux_nao_chama_ctypes(j, monkeypatch):
    import ctypes

    class SemWindows:
        def __getattr__(self, nome):
            raise AssertionError("ctypes.windll nao devia ser usado: " + nome)

    monkeypatch.setattr(jm.plataforma, "WIN", False)
    monkeypatch.setattr(jm.wx, "GetActiveWindow", lambda: None, raising=False)
    monkeypatch.setattr(ctypes, "windll", SemWindows(), raising=False)
    assert j._app_ativo() is True


def test_abrir_no_sistema_usa_xdg_open_e_gio_no_linux(monkeypatch):
    chamadas = []
    monkeypatch.setattr(jm.plataforma, "WIN", False)
    monkeypatch.setattr(jm.shutil, "which", lambda exe: "/usr/bin/" + exe)
    monkeypatch.setattr(jm.subprocess, "Popen",
                        lambda args, **kw: chamadas.append(args))
    assert jm._abrir_no_sistema("/tmp/pagina.html") is True
    assert chamadas == [("xdg-open", "/tmp/pagina.html")]

    chamadas.clear()
    monkeypatch.setattr(jm.shutil, "which",
                        lambda exe: "/usr/bin/gio" if exe == "gio" else None)
    assert jm._abrir_no_sistema("/tmp/pasta") is True
    assert chamadas == [("gio", "open", "/tmp/pasta")]

    chamadas.clear()
    monkeypatch.setattr(jm.shutil, "which", lambda exe: None)
    ditas = []
    assert jm._abrir_no_sistema("/tmp/x", ditas.append) is False
    assert ditas == ["/tmp/x"] and chamadas == []


def test_abrir_pasta_e_pagina_no_linux(j, monkeypatch):
    abertos = []
    monkeypatch.setattr(jm.plataforma, "WIN", False)
    monkeypatch.setattr(jm, "_abrir_no_sistema",
                        lambda caminho, falar=None: abertos.append(caminho))
    monkeypatch.setattr(jm.paginas, "gerar", lambda nome, pasta: "/tmp/%s" % nome)
    j._abrir_pasta("logs")
    j._abrir_pagina("novidades")
    assert abertos == [config.pasta("logs"), "/tmp/novidades"]


def test_reinicio_pos_instalacao_no_linux_sem_start_do_cmd(j, tmp_path,
                                                           monkeypatch):
    feitos = []
    monkeypatch.setattr(jm.plataforma, "WIN", False)
    monkeypatch.setattr(j, "Close", lambda: True)
    monkeypatch.setattr(j, "_depois_dos_modais", lambda funcao, **kw: funcao())
    monkeypatch.setattr(jm.subprocess, "Popen",
                        lambda args, **kw: feitos.append((args, kw)))
    j._fechar_e_abrir(["/nao/existe/aurora-social"], str(tmp_path))
    assert len(feitos) == 1
    args, kw = feitos[0]
    assert args == [sys.executable, "-m", "aurora_social",
                    "--esperar-pid", str(os.getpid())]
    assert kw["cwd"] == str(tmp_path) and kw["start_new_session"] is True
    assert j._saindo is True
    j._saindo = False
