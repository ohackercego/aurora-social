# SPDX-License-Identifier: GPL-3.0-or-later
"""Contatos online: regras, filtro, aviso "ficou online" e a janela."""
import time

from aurora_social.nucleo import eventos as ev
from aurora_social.nucleo import filtros_personalizados as fp
from aurora_social.nucleo import modelos as m
from aurora_social.nucleo import online

from testes.test_janela import j, ProvedorFalso  # noqa: F401  (fixture)

AGORA = time.time()
ANA = "5551911110001@s.whatsapp.net"
BRUNO = "5551911110002@s.whatsapp.net"
CARLA = "5551911110003@s.whatsapp.net"
DUDA = "5551911110004@s.whatsapp.net"


def zap(id_, nome, data=AGORA, **kw):
    return m.Conversa("t1", id_, nome, "whatsapp", data=data, **kw)


# ----------------------------------------------------------- regras puras
def test_escolher_conversas_so_pessoas_recentes_e_fixadas_sempre():
    conversas = [
        zap(ANA, "Ana", data=AGORA - 10),
        zap(BRUNO, "Bruno", data=AGORA - 20),
        zap(CARLA, "Carla", data=AGORA - 30),
        zap(DUDA, "Duda", data=AGORA - 9999, fixada=True),
        zap("123@g.us", "Grupo", tipo="grupo"),
        zap("5551900000009@s.whatsapp.net", "Velha", arquivada=True,
            data=AGORA - 40),
        zap("5551900000008@s.whatsapp.net", "Trancada", trancada=True),
    ]
    assert online.escolher_conversas(conversas, "conversas", 2) == [
        DUDA, ANA, BRUNO]                  # a fixada nao conta no limite
    VELHA = "5551900000009@s.whatsapp.net"
    TRANCADA = "5551900000008@s.whatsapp.net"
    assert online.escolher_conversas(conversas, "conversas", 0) == [
        DUDA, ANA, BRUNO, CARLA, VELHA]          # arquivada entra
    assert TRANCADA not in online.escolher_conversas(conversas, "conversas", 0)
    assert TRANCADA in online.escolher_conversas(   # a vista: entra
        conversas, "conversas", 0, com_trancadas=True)
    assert online.escolher_conversas(conversas, "grupos", 50) == []
    assert online.escolher_conversas(conversas, "salvos", 50,
                                     salvos={BRUNO, DUDA}) == [DUDA, BRUNO]
    assert online.escolher_conversas(conversas, "tudo", 1) == [DUDA, ANA]


def test_escolher_conversas_do_telegram_so_usuarios():
    def tele(id_, nome, **kw):
        return m.Conversa("t2", id_, nome, "telegram", **{"data": AGORA, **kw})
    conversas = [tele("111", "Ana", data=AGORA - 10),
                 tele("222", "Bia", data=AGORA - 20),
                 tele("-100333", "Grupo", tipo="grupo"),
                 tele("status:5", "Status"),
                 tele("444#7", "Topico")]
    assert online.escolher_conversas(conversas, "conversas", 50) == [
        "111", "222"]
    assert online.escolher_conversas(conversas, "salvos", 50,
                                     salvos={"222"}) == ["222"]
    # id de WhatsApp numa conta do Telegram (ou ao contrario) nao serve
    assert online.escolher_conversas([zap("555", "x")], "conversas", 5) == []


def test_escolher_de_grupos_tira_quem_ja_tem_conversa_e_repetidos():
    cand = [(ANA, "Ana", "Família"), (BRUNO, "Bruno", "Família"),
            (BRUNO, "Bruno", "Time"), (CARLA, "Carla", "Time")]
    assert online.escolher_de_grupos(cand, {ANA}, 0) == [
        (BRUNO, "Bruno", "Família"), (CARLA, "Carla", "Time")]
    assert online.escolher_de_grupos(cand, set(), 2) == cand[:2]
    assert online.nome_do_contato("Bruno", "Família") == \
        "Bruno (do grupo Família)"
    assert online.nome_do_contato("Ana") == "Ana"


def test_registro_guarda_estado_e_devolve_o_anterior():
    r = online.Registro()
    assert r.mudar(("c", "a"), "online") is None
    assert r.mudar(("c", "a"), "offline", 5.0) == "online"
    r.mudar(("c", "b"), "online")
    r.mudar(("d", "x"), "online")
    assert r.online() == {("c", "b"), ("d", "x")}
    r.esquecer_conta("c")
    assert r.online() == {("d", "x")} and r.estado(("c", "b")) is None


def test_registro_lembra_a_ultima_resposta_para_o_titulo_da_janela():
    """Com a conta ja disponivel, o servidor nao repete a resposta ao abrir a
    conversa: o titulo parte do que a verificacao de contatos online viu."""
    r = online.Registro()
    chave = ("c", "a")
    assert r.ultimo(chave, 100.0) is None
    r.lembrar(chave, "resposta", 100.0)
    assert r.ultimo(chave, 160.0) == "resposta"
    assert r.ultimo(chave, 100.0 + online.VALIDADE_ULTIMA_S + 1) is None
    r.esquecer_conta("c")
    assert r.ultimo(chave, 101.0) is None


def test_quando_avisar_ficou_online():
    avisar = online.deve_avisar
    assert avisar("todas", "offline", False, False)
    assert not avisar("nao", "offline", False, True)
    assert not avisar("todas", "online", False, True)      # ja estava
    # primeira vez que se ve a pessoa: novidade so depois da verificacao
    assert not avisar("todas", None, True, False)
    assert avisar("todas", None, False, False)
    # so da conversa aberta
    assert avisar("aberta", "offline", False, True)
    assert not avisar("aberta", "offline", False, False)


def test_marcos_de_progresso():
    assert online.marcos(0, 10, 100) == []
    assert online.marcos(20, 55, 100) == [25, 50]
    assert online.marcos(55, 100, 100) == [75]
    assert online.marcos(0, 0, 0) == []


def test_textos():
    assert online.texto_resumo(0) == "Lista atualizada: ninguém online"
    assert online.texto_resumo(1) == "Lista atualizada: 1 contato online"
    assert online.texto_resumo(5) == "Lista atualizada: 5 contatos online"
    assert online.texto_aviso("Ana") == "Ana ficou online."
    assert online.texto_progresso(25) == "Verificando: 25 por cento"
    assert online.origem_valida("x") == "conversas"
    assert online.aviso_valido("x") == "nao"       # desligado de fábrica
    assert online.aviso_valido("todas") == "todas"
    assert online.quantidade_valida(7) == 50 and \
        online.quantidade_valida(0) == 0


def test_filtro_online_so_pessoas_conectadas():
    ana, grupo = zap(ANA, "Ana"), zap("1@g.us", "G", tipo="grupo")
    chaves = {ana.chave, grupo.chave}
    assert m.passa_filtro(ana, "online", online=chaves)
    assert not m.passa_filtro(ana, "online", online=())
    assert not m.passa_filtro(grupo, "online", online=chaves)
    arq = zap(ANA, "Ana", arquivada=True)
    tranc = zap(BRUNO, "Bruno", trancada=True)
    assert m.passa_filtro(arq, "online", online={arq.chave})
    assert not m.passa_filtro(tranc, "online", online={tranc.chave})
    assert m.passa_filtro(tranc, "online", online={tranc.chave},
                          com_trancadas=True)
    assert ("online", "Contatos online") in m.FILTROS_TIPO


def test_filtro_personalizado_nao_oferece_contatos_online():
    assert "online" not in dict(fp.TIPOS)


# ----------------------------------------------------------------- janela
class ProvedorOnline(ProvedorFalso):
    PRESENCA_DE_CONTATOS = True

    def __init__(self):
        super().__init__()
        self.verificados = []
        self.grupos_gente = []
        self.salvos = set()
        self.uso = []

    def verificar_presenca(self, ids):
        self.verificados.append(list(ids))

    def pessoas_dos_grupos(self):
        return list(self.grupos_gente)

    def contatos_salvos_ids(self):
        return set(self.salvos)

    def janela_em_uso(self, em_uso):
        self.uso.append(em_uso)

    def adotar_conversa(self, conv):
        self.pedidos.append(("adotar", conv.id))


def _montar(j, monkeypatch):
    monkeypatch.setattr("aurora_social.interface.janela.threading.Thread",
                        _ThreadSincrona)
    p = ProvedorOnline()
    j.contas.provedores["t1"] = p
    j.contas.p = p
    j.b.publicar(ev.ConversasAtualizadas("t1", [
        zap(ANA, "Ana", data=AGORA - 10), zap(BRUNO, "Bruno",
                                              data=AGORA - 20),
        zap("1@g.us", "Família", tipo="grupo", data=AGORA - 5)]))
    return p


class _ThreadSincrona:
    """Roda na hora; o wx.CallAfter do falso tambem roda na hora."""
    def __init__(self, target=None, **kw):
        self.alvo = target

    def start(self):
        self.alvo()


def _falas(j):
    ditas = []
    j.fala.falar = lambda t, interromper=False: ditas.append(t)
    return ditas


def _abrir_online(j):
    j.filtro_tipo = "online"
    j._aplicar_filtros(falar=True)


def test_tipo_online_verifica_as_conversas_e_fala_o_resumo(j, monkeypatch):
    p = _montar(j, monkeypatch)
    ditas = _falas(j)
    _abrir_online(j)
    assert p.verificados == [[ANA, BRUNO]]
    # as respostas chegam uma a uma
    j.b.publicar(ev.Presenca("t1", BRUNO, "online"))
    j.b.publicar(ev.Presenca("t1", ANA, "offline", quando=5.0))
    j.b.publicar(ev.ProgressoPresenca("t1", 1, 4))
    j.b.publicar(ev.ProgressoPresenca("t1", 2, 4, True))
    assert j.lista_conv.itens == ["Bruno, online"]
    assert ditas[-2:] == ["Verificando: 25 por cento",
                          "Lista atualizada: 1 contato online"]
    # uma segunda entrada logo depois nao pergunta de novo
    ditas.clear()
    _abrir_online(j)
    assert len(p.verificados) == 1
    assert ditas == ["Lista atualizada: 1 contato online"]


def test_lista_acompanha_quem_entra_e_sai(j, monkeypatch):
    _montar(j, monkeypatch)
    _abrir_online(j)
    j.b.publicar(ev.ProgressoPresenca("t1", 2, 2, True))
    j.b.publicar(ev.Presenca("t1", BRUNO, "online"))
    j.b.publicar(ev.Presenca("t1", ANA, "online"))
    j._ordenar()
    j._preencher_conversas()
    assert j.lista_conv.itens == ["Ana, online", "Bruno, online"]
    j.b.publicar(ev.Presenca("t1", ANA, "offline", quando=9.0))
    j._ordenar()
    j._preencher_conversas()
    assert j.lista_conv.itens == ["Bruno, online"]


def test_aviso_ficou_online_e_pode_ser_desligado(j, monkeypatch):
    _montar(j, monkeypatch)
    ditas = _falas(j)
    j.b.publicar(ev.Presenca("t1", ANA, "offline", quando=1.0))
    j.cfg.set("online_avisar", "todas")
    j.b.publicar(ev.Presenca("t1", ANA, "online"))
    assert ditas == ["Ana ficou online."]
    ditas.clear()
    j.b.publicar(ev.Presenca("t1", ANA, "online"))     # repetido: quieto
    assert ditas == []
    j.b.publicar(ev.Presenca("t1", ANA, "offline", quando=2.0))
    j.cfg.set("online_avisar", "nao")
    j.b.publicar(ev.Presenca("t1", ANA, "online"))
    assert ditas == []
    # so da conversa aberta
    j.cfg.set("online_avisar", "aberta")
    j.b.publicar(ev.Presenca("t1", BRUNO, "offline", quando=1.0))
    j.b.publicar(ev.Presenca("t1", BRUNO, "online"))
    assert ditas == []
    j.b.publicar(ev.Presenca("t1", ANA, "offline", quando=3.0))
    j.atual = ("t1", ANA)
    j.b.publicar(ev.Presenca("t1", ANA, "online"))
    assert ditas == ["Ana ficou online."]


def test_aviso_saiu_do_online_so_com_a_caixa_ligada(j, monkeypatch):
    _montar(j, monkeypatch)
    ditas = _falas(j)
    j.cfg.set("online_avisar", "todas")
    j.b.publicar(ev.Presenca("t1", ANA, "online"))
    ditas.clear()
    j.b.publicar(ev.Presenca("t1", ANA, "offline", quando=2.0))
    assert ditas == []                                  # caixa desligada
    j.cfg.set("online_avisar_saida", True)
    j.b.publicar(ev.Presenca("t1", ANA, "online"))
    ditas.clear()
    j.b.publicar(ev.Presenca("t1", ANA, "offline", quando=3.0))
    assert ditas == ["Ana saiu do online."]
    ditas.clear()
    j.b.publicar(ev.Presenca("t1", ANA, "offline", quando=4.0))  # repetido
    assert ditas == []
    # so da conversa aberta; "nao avisar" cala tambem a saida
    j.cfg.set("online_avisar", "aberta")
    j.b.publicar(ev.Presenca("t1", BRUNO, "online"))
    j.b.publicar(ev.Presenca("t1", BRUNO, "offline", quando=5.0))
    assert ditas == []
    j.cfg.set("online_avisar", "nao")
    j.b.publicar(ev.Presenca("t1", ANA, "online"))
    j.b.publicar(ev.Presenca("t1", ANA, "offline", quando=6.0))
    assert ditas == []


def test_quem_ja_estava_online_na_verificacao_nao_e_avisado(j, monkeypatch):
    _montar(j, monkeypatch)
    ditas = _falas(j)
    j.cfg.set("online_avisar", "todas")
    _abrir_online(j)
    ditas.clear()
    j.b.publicar(ev.Presenca("t1", ANA, "online"))     # veio da verificacao
    assert ditas == []
    j.b.publicar(ev.ProgressoPresenca("t1", 2, 2, True))
    ditas.clear()
    j.b.publicar(ev.Presenca("t1", BRUNO, "online"))   # novidade depois
    assert ditas == ["Bruno ficou online."]


def test_pessoas_dos_grupos_entram_na_lista_e_abrem_conversa(j, monkeypatch):
    p = _montar(j, monkeypatch)
    p.grupos_gente = [(ANA, "Ana", "Família"), (CARLA, "Carla", "Time"),
                      (DUDA, "Duda", "Time")]
    j.cfg.set("online_origem", "tudo")
    _abrir_online(j)
    # Ana ja tem conversa: so Carla e Duda sao novas
    assert p.verificados == [[ANA, BRUNO, CARLA, DUDA]]
    j.b.publicar(ev.Presenca("t1", DUDA, "online"))
    j.b.publicar(ev.Presenca("t1", ANA, "online"))
    j.b.publicar(ev.ProgressoPresenca("t1", 4, 4, True))
    assert j.lista_conv.itens == ["Ana, online",
                                  "Duda (do grupo Time), online"]
    j.lista_conv.SetSelection(1)
    j._abrir_selecionada_na_lista()
    assert ("t1", DUDA) in j.indice and j.atual == ("t1", DUDA)
    assert ("adotar", DUDA) in p.pedidos


def test_so_grupos_nao_pergunta_pelas_conversas(j, monkeypatch):
    p = _montar(j, monkeypatch)
    p.grupos_gente = [(CARLA, "Carla", "Time")]
    j.cfg.set("online_origem", "grupos")
    _abrir_online(j)
    assert p.verificados == [[CARLA]]


def test_tipo_online_nao_volta_depois_de_reabrir(j):
    j.cfg.set("filtro_conversas", "online")
    assert type(j)._filtro_tipo_salvo(j.cfg) == "todas"


def test_janela_em_uso_liga_o_acompanhamento_do_aviso(j, monkeypatch):
    p = _montar(j, monkeypatch)
    j.cfg.set("online_avisar", "todas")
    j._online_janela(True)
    assert p.uso == [True] and p.verificados == [[ANA, BRUNO]]
    j._online_janela(False)
    assert p.uso == [True, False]
    # com o aviso desligado a conta nao fica online por causa da janela
    p.uso.clear()
    j.cfg.set("online_avisar", "nao")
    j._online_janela(True)
    assert p.uso == []


def test_verificacao_devolve_a_presenca_da_conversa_aberta():
    """A verificacao de contatos online nao pode tirar o "visto por ultimo"
    da conversa aberta: ao terminar, ela assina essa pessoa de novo."""
    from aurora_social.provedores.whatsapp import ProvedorWhatsApp

    class Cliente:
        def __init__(self):
            self.assinadas = []

        def subscribe_presence(self, jid):
            self.assinadas.append(jid)

    p = object.__new__(ProvedorWhatsApp)
    p.cliente, p._conectada = Cliente(), True
    p._jid = lambda cid: "jid:" + cid
    p._presenca_cid = "5511999@s.whatsapp.net"
    p._reassinar_conversa_aberta()
    assert p.cliente.assinadas == ["jid:5511999@s.whatsapp.net"]
    p._presenca_cid = "grupo@g.us"          # grupo nao tem presenca
    p._reassinar_conversa_aberta()
    p._presenca_cid = None
    p._reassinar_conversa_aberta()
    assert len(p.cliente.assinadas) == 1


def test_tipo_online_so_aparece_com_a_opcao_ligada(j):
    """Desligada (o padrao), a caixa e o atalho nem mostram o tipo."""
    assert "online" not in dict(j._tipos_atuais)
    ditas = _falas(j)
    j._ir_para_tipo("online")
    assert j.filtro_tipo != "online"
    assert ditas[-1] == "Contatos online está desligado em Configurações."
    j._aplicar_opcao("online_lista", True)
    assert "online" in dict(j._tipos_atuais)
    j._aplicar_opcao("online_lista", False)
    assert "online" not in dict(j._tipos_atuais)


def test_ignorar_pessoa_no_rastreio():
    from aurora_social.nucleo import online as o
    chave = ("c1", "5511@s.whatsapp.net")
    assert not o.ignorada([], chave)
    lista = o.alternar_ignorada([], chave)
    assert o.ignorada(lista, chave)
    assert not o.ignorada(lista, ("c1", "outra@s.whatsapp.net"))
    assert o.alternar_ignorada(lista, chave) == []
