# SPDX-License-Identifier: GPL-3.0-or-later
"""O que a lista de conversas mostra e a ordem: regras, janela, banco e
backup."""
import sys

from testes import wx_falso

sys.modules["wx"] = wx_falso

from aurora_social.armazenamento.banco import Banco                # noqa: E402
from aurora_social.interface.lista_conversas import DialogoListaConversas  # noqa
from aurora_social.nucleo import backup                            # noqa: E402
from aurora_social.nucleo import lista_conversas as lc             # noqa: E402
from aurora_social.nucleo import modelos as m                      # noqa: E402
from aurora_social.nucleo.configuracoes import ModeloConfiguracoes  # noqa: E402

TODOS = {"ordem": ["nome", "servico", "tipo", "nao_lidas", "autor", "previa", "reacoes",
                   "quem_reagiu"],
         "ocultos": []}


def conv(**k):
    base = dict(conta_id="t1", id="10", nome="Ana", servico="telegram",
                nao_lidas=3)
    base.update(k)
    return m.Conversa(**base)


def msg(texto="oi", minha=False, autor="", **k):
    return m.Mensagem("t1", "10", "1", autor=autor, minha=minha, texto=texto,
                      data=1000.0, **k)


# ---------------------------------------------------------------- regras
def test_normalizar_corrige_o_que_veio_guardado():
    assert lc.normalizar(None) == {
        "ordem": ["nome", "servico", "tipo", "nao_lidas", "autor",
                  "previa", "estado", "reacoes", "quem_reagiu"],
        "ocultos": ["tipo", "autor", "previa", "estado", "reacoes",
                    "quem_reagiu"]}       # o padrao
    assert lc.normalizar({"ordem": ["previa", "x", "nome", "nome"],
                          "ocultos": ["y", "previa"]}) == {
        "ordem": ["autor", "previa", "estado", "nome", "servico", "tipo",
                  "nao_lidas", "reacoes", "quem_reagiu"],
        "ocultos": ["autor", "previa", "estado", "tipo", "reacoes",
                    "quem_reagiu"]}
    # item novo que falta no que estava guardado entra desligado
    assert lc.normalizar({"ordem": ["nome", "servico", "nao_lidas",
                                    "previa"], "ocultos": []}) == {
        "ordem": ["nome", "servico", "tipo", "nao_lidas", "autor",
                  "previa", "estado", "reacoes", "quem_reagiu"],
        "ocultos": ["tipo", "estado", "reacoes", "quem_reagiu"]}
    # tudo oculto deixaria a lista vazia: voltam todos
    assert lc.normalizar({"ordem": list(lc.CHAVES),
                          "ocultos": list(lc.CHAVES)})["ocultos"] == []
    assert lc.ativos({"ordem": ["servico", "nome", "previa", "nao_lidas"],
                      "ocultos": ["nome"]}) == ["servico", "autor", "previa",
                                                "nao_lidas"]


def test_nunca_deixa_a_lista_sem_item_ativado():
    lay = {"ordem": list(lc.CHAVES), "ocultos": [
        "servico", "tipo", "nao_lidas", "autor", "previa", "estado",
        "reacoes", "quem_reagiu"]}
    novo, ativado = lc.alternar(lay, "nome")        # o unico ativado
    assert ativado is None and novo["ocultos"] == lay["ocultos"]
    novo, ativado = lc.alternar(lay, "previa")      # ligar sempre pode
    assert ativado is True and "previa" not in novo["ocultos"]
    novo, ativado = lc.alternar(novo, "nome")       # agora ha dois
    assert ativado is False and "nome" in novo["ocultos"]
    assert lc.alternar(lay, "x")[1] is None


def test_mover_troca_de_lugar_e_para_nas_pontas():
    lay = lc.normalizar(TODOS)
    novo, pos = lc.mover(lay, "previa", -1)
    assert pos == 4 and novo["ordem"] == ["nome", "servico", "tipo",
                                          "nao_lidas", "previa", "autor",
                                          "estado", "reacoes", "quem_reagiu"]
    assert lc.mover(lay, "nome", -1) == (lay, 0)
    assert lc.mover(lay, "quem_reagiu", 1) == (lay, 8)
    assert lc.eh_padrao(lc.padrao()) and not lc.eh_padrao(novo)


def test_texto_do_item_diz_se_esta_ativado():
    lay = {"ordem": list(lc.CHAVES), "ocultos": ["previa"]}
    assert lc.texto_do_item(lay, "reacoes") ==         "Reações às minhas mensagens: ativado"
    assert lc.texto_do_item(lay, "nome") == "Nome da conversa: ativado"
    assert lc.texto_do_item(lay, "previa") == \
        "Trecho da última mensagem: desativado"


# ---------------------------------------------------------------- linha
def test_linha_padrao_e_igual_a_de_sempre():
    assert lc.rotulo(conv()) == "Ana, Telegram, 3 não lidas"
    assert lc.rotulo(conv(nao_lidas=1)) == "Ana, Telegram, 1 não lida"
    assert lc.rotulo(conv(nao_lidas=0)) == "Ana, Telegram"
    assert lc.rotulo(conv(fixada=True, silenciada_ate=-1)) == (
        "Ana, Telegram, fixada, silenciada, 3 não lidas")
    assert lc.rotulo(conv(tipo="status")) == "Ana, Telegram, 3 não vistos"
    assert m.rotulo_conversa(conv()) == "Ana, Telegram, 3 não lidas"


def test_linha_na_ordem_escolhida_e_com_o_trecho():
    lay = {"ordem": ["previa", "nao_lidas", "nome", "servico"],
           "ocultos": []}
    assert lc.rotulo(conv(), lay, "Você: oi") == (
        "Você: oi, 3 não lidas, Ana, Telegram")
    # sem trecho conhecido, o item simplesmente nao aparece
    assert lc.rotulo(conv(), lay) == "3 não lidas, Ana, Telegram"


def test_marcas_ficam_depois_do_servico_ou_do_nome():
    marcas = dict(fixada=True)
    sem_servico = {"ordem": list(lc.CHAVES), "ocultos": ["servico",
                                                         "previa", "reacoes", "quem_reagiu"]}
    assert lc.rotulo(conv(**marcas), sem_servico) == \
        "Ana, fixada, 3 não lidas"
    so_lidas = {"ordem": list(lc.CHAVES),
                "ocultos": ["nome", "servico", "previa", "reacoes", "quem_reagiu"]}
    assert lc.rotulo(conv(**marcas), so_lidas) == "fixada, 3 não lidas"


def test_se_os_itens_ativados_nao_tem_nada_a_mostrar_vale_o_nome():
    so_lidas = {"ordem": list(lc.CHAVES),
                "ocultos": ["nome", "servico", "previa", "reacoes", "quem_reagiu"]}
    assert lc.rotulo(conv(nao_lidas=0), so_lidas) == "Ana"
    so_trecho = {"ordem": list(lc.CHAVES),
                 "ocultos": ["nome", "servico", "nao_lidas", "reacoes"]}
    assert lc.rotulo(conv(), so_trecho, "") == "Ana"


def test_linha_com_as_reacoes_novas():
    lay = {"ordem": list(lc.CHAVES), "ocultos": ["previa"]}
    assert lc.rotulo(conv(), lay, "", 1) == (
        "Ana, Telegram, 3 não lidas, 1 reação nova à sua mensagem")
    assert lc.rotulo(conv(nao_lidas=0), lay, "", 2) == (
        "Ana, Telegram, 2 reações novas às suas mensagens")
    assert lc.rotulo(conv(nao_lidas=0), lay) == "Ana, Telegram"
    # desligado (o padrao), a linha nao muda
    assert lc.rotulo(conv(), None, "", 2) == "Ana, Telegram, 3 não lidas"


def test_texto_de_quem_reagiu():
    assert lc.texto_de_quem_reagiu([]) == ""
    assert lc.texto_de_quem_reagiu([("Ana", "👍")]) == "Ana reagiu com 👍"
    assert lc.texto_de_quem_reagiu([("Ana", "👍"), ("Bia", "❤")]) ==         "Ana (👍) e Bia (❤) reagiram"
    cinco = [(n, "👍") for n in "ABCDE"]
    assert lc.texto_de_quem_reagiu(cinco) ==         "A (👍), B (👍), C (👍) e mais 2 reagiram"
    lay = {"ordem": list(lc.CHAVES), "ocultos": ["previa", "reacoes"]}
    assert lc.rotulo(conv(nao_lidas=0), lay, "", 1, [("Ana", "👍")]) ==         "Ana, Telegram, Ana reagiu com 👍"


# ---------------------------------------------------------------- trecho
def test_trecho_da_ultima_mensagem():
    assert lc.previa_da_mensagem(msg("oi\ntudo bem?")) == "oi tudo bem?"
    assert lc.previa_da_mensagem(msg("oi", minha=True)) == "Você: oi"
    assert lc.previa_da_mensagem(msg("oi", autor="Bia"), grupo=True) == "oi"
    assert lc.previa_da_mensagem(msg("oi", autor="Bia")) == "oi"
    foto = msg("", tipo=m.FOTO)
    assert lc.previa_da_mensagem(foto) == "foto"
    longa = lc.previa_da_mensagem(msg("a" * 200))
    assert len(longa) == lc.TAMANHO_DA_PREVIA and longa.endswith("…")
    assert lc.previa_da_mensagem(None) == ""


# ---------------------------------------------------------------- modelo
class Cfg:
    def __init__(self, **dados):
        self.dados = dados

    def get(self, chave, padrao=None):
        return self.dados.get(chave, padrao)


def test_modelo_guarda_a_lista_pendente_ate_aplicar():
    mod = ModeloConfiguracoes(Cfg())
    assert mod.lista_em_uso() == lc.padrao()
    novo = {"ordem": ["servico", "tipo", "nome", "nao_lidas", "autor", "previa",
                      "estado", "reacoes", "quem_reagiu"],
            "ocultos": []}
    mod.lista_definir(novo)
    assert mod.lista_em_uso() == novo
    mod.lista_definir(lc.padrao())          # voltar ao atual desfaz
    assert mod.lista_pendente is None
    mod.lista_definir(novo)
    aplicadas = []
    mod.aplicar(lambda chave, valor: aplicadas.append((chave, valor)))
    assert aplicadas == [("lista_conversas", novo)]
    assert mod.lista_pendente is None


# ---------------------------------------------------------------- backup
def test_backup_so_leva_de_volta_uma_lista_valida():
    boas = backup.opcoes_validas({"lista_conversas": {
        "ordem": ["previa", "lixo"], "ocultos": ["nome", "servico",
                                                  "nao_lidas", "previa",
                                                  "reacoes"]}})
    assert boas["lista_conversas"]["ordem"][:2] == ["autor", "previa"]
    assert boas["lista_conversas"]["ocultos"] == []   # nao pode ficar vazia
    assert "lista_conversas" not in backup.opcoes_validas(
        {"lista_conversas": "texto"})
    assert "lista_conversas" in backup.EXTRAS


# ----------------------------------------------------------------- banco
def test_banco_devolve_a_ultima_mensagem_de_cada_conversa(tmp_path):
    banco = Banco(str(tmp_path / "t.db"))
    try:
        for conv_id, id_, data, texto in (
                ("10", "1", 100.0, "antiga"), ("10", "2", 200.0, "nova"),
                ("20", "7", 50.0, "outra conversa"),
                ("30", "5", 90.0, "empate A"), ("30", "6", 90.0,
                                                 "empate B")):
            banco.salvar_mensagens([m.Mensagem(
                "t1", conv_id, id_, texto=texto, data=data)])
        ultimas = banco.ultimas_mensagens()
        assert {k: v.texto for k, v in ultimas.items()} == {
            ("t1", "10"): "nova", ("t1", "20"): "outra conversa",
            ("t1", "30"): "empate B"}
    finally:
        banco.fechar()


# ---------------------------------------------------------------- janela
class Fala:
    def __init__(self):
        self.ditas = []

    def falar(self, texto, interromper=False):
        self.ditas.append(texto)


class Gravador:
    def __init__(self, valor):
        self.valor = valor

    def ler(self):
        return self.valor

    def gravar(self, novo):
        self.valor = novo


def dialogo(valor=None):
    g, fala = Gravador(valor), Fala()
    return DialogoListaConversas(None, g.ler, g.gravar, fala), g, fala


def test_dialogo_ativa_desativa_e_recusa_o_ultimo():
    d, g, fala = dialogo({"ordem": list(lc.CHAVES),
                          "ocultos": ["servico", "tipo", "nao_lidas", "autor",
                                      "previa", "estado", "reacoes",
                                      "quem_reagiu"]})
    assert d.lista.itens[0] == "Nome da conversa: ativado"
    d.alternar()                                   # o unico ativado
    assert fala.ditas[-1] == lc.MENSAGEM_DO_MINIMO
    assert "nome" not in g.valor["ocultos"]
    d.lista.SetSelection(5)
    d.alternar()                                   # liga o trecho
    assert fala.ditas[-1] == "ativado"
    assert "previa" not in g.valor["ocultos"]
    assert d.lista.itens[5] == "Trecho da última mensagem: ativado"


def test_dialogo_muda_a_ordem_e_restaura_o_padrao():
    d, g, fala = dialogo(lc.padrao())
    d.lista.SetSelection(3)
    d.mover(-1)
    assert g.valor["ordem"][:4] == ["nome", "servico", "nao_lidas", "tipo"]
    assert d.lista.GetSelection() == 2
    assert fala.ditas[-1] == "Quantidade de mensagens não lidas, posição 3 " \
                             "de 9."
    d.lista.SetSelection(0)
    d.mover(-1)
    assert fala.ditas[-1] == "Já é o primeiro item."
    d.restaurar()
    assert lc.eh_padrao(g.valor) and d.lista.GetSelection() == 0
    assert not d.botoes["padrao"].habilitado \
        if hasattr(d.botoes["padrao"], "habilitado") else True


def test_autor_da_ultima_mensagem_em_grupo():
    assert lc.autor_da_mensagem(msg("oi", autor="Ana"), True) == "Ana"
    assert lc.autor_da_mensagem(msg("oi", autor=""), True, "Bia") == "Bia"
    assert lc.autor_da_mensagem(msg("oi", minha=True), True) == "Você"
    assert lc.autor_da_mensagem(msg("oi", autor="Ana"), False) == ""
    aviso = msg("Ana entrou no grupo.", autor="Ana")
    aviso.tipo = lc.m.AVISO_MEMBROS
    assert lc.autor_da_mensagem(aviso, True) == ""
    assert lc.previa_da_mensagem(msg("oi", autor="Ana"), True) == "oi"
    assert lc.previa_da_mensagem(msg("oi", minha=True), True) == "oi"
    lay = {"ordem": ["nome", "autor", "previa"],
           "ocultos": ["servico", "nao_lidas", "reacoes", "quem_reagiu"]}
    assert lc.rotulo(conv(), lay, "oi", autor="Bia") == "Ana, Bia, oi"
    sem_autor = dict(lay, ocultos=lay["ocultos"] + ["autor"])
    assert lc.rotulo(conv(), sem_autor, "oi", autor="Bia") == "Ana, oi"


def test_item_autor_em_configuracao_antiga_segue_o_trecho():
    ligado = lc.normalizar({"ordem": ["nome", "previa"], "ocultos": []})
    assert ligado["ordem"][:3] == ["nome", "autor", "previa"]
    assert "autor" not in ligado["ocultos"]
    desligado = lc.normalizar({"ordem": ["nome", "previa"],
                               "ocultos": ["previa"]})
    assert "autor" in desligado["ocultos"]
    assert "autor" in lc.padrao()["ocultos"]


def test_digitar_fica_na_lista_e_sobrevive_as_outras_mudancas():
    assert lc.digitar(None) == "pular"
    assert "digitar" not in lc.padrao()
    lay = lc.definir_digitar(None, "campo")
    assert lc.digitar(lay) == "campo" and not lc.eh_padrao(lay)
    novo, _ = lc.alternar(lay, "previa")
    assert lc.digitar(novo) == "campo"
    assert lc.digitar(lc.definir_digitar(lay, "pular")) == "pular"
    assert lc.digitar({"digitar": "lixo"}) == "pular"


def test_dialogo_escolhe_o_que_digitar_faz_e_restaura():
    d, g, _ = dialogo()
    assert d.digitar.GetSelection() == 0
    assert lc.ESCOLHAS_DIGITAR[1][1] == "Ir direto para o campo de busca"
    d.digitar.SetSelection(1)
    d.mudar_digitar()
    assert lc.digitar(g.valor) == "campo"
    assert d.botoes["padrao"].IsEnabled()
    d.restaurar()
    assert lc.digitar(g.valor) == "pular"
    assert d.digitar.GetSelection() == 0


def test_opcao_antiga_de_digitar_passa_para_as_duas_listas(tmp_path):
    import json
    from aurora_social import config
    from aurora_social.nucleo import lista_mensagens as lm
    arq = tmp_path / "config.json"
    arq.write_text(json.dumps({"digitar_na_lista": "campo",
                               "lista_conversas": {"ordem": ["servico"]}}))
    cfg = config.Config(str(arq))
    assert "digitar_na_lista" not in cfg.dados
    assert lc.digitar(cfg.get("lista_conversas")) == "campo"
    assert lm.digitar(cfg.get("lista_mensagens")) == "campo"
    assert lc.normalizar(cfg.get("lista_conversas"))["ordem"][0] == "servico"
    arq.write_text(json.dumps({"digitar_na_lista": "pular"}))
    cfg = config.Config(str(arq))
    assert lc.digitar(cfg.get("lista_conversas")) == "pular"
    boas = backup.opcoes_validas({"digitar_na_lista": "campo"})
    assert lc.digitar(boas["lista_conversas"]) == "campo"
    assert lm.digitar(boas["lista_mensagens"]) == "campo"


def test_dialogo_comeca_onde_a_busca_pediu():
    g = Gravador(None)
    d = DialogoListaConversas(None, g.ler, g.gravar, foco="previa")
    assert d.chave() == "previa"
    d = DialogoListaConversas(None, g.ler, g.gravar, foco="digitar")
    assert wx_falso._foco[0] is d.digitar


def test_estado_da_ultima_mensagem_so_quando_e_minha_e_so_com_o_trecho():
    ordem = list(lc.CHAVES)
    com_trecho = {"ordem": ordem, "ocultos": [
        c for c in ordem if c not in ("nome", "previa", "estado")]}
    c = conv(nao_lidas=0)
    assert lc.estado_da_mensagem(msg("oi", minha=True, estado="lida")) == "lida"
    assert lc.estado_da_mensagem(msg("oi", minha=False, estado="lida")) == ""
    assert lc.estado_da_mensagem(None) == ""
    assert lc.rotulo(c, com_trecho, "Você: oi", estado="entregue") == \
        "Ana, Você: oi, entregue"
    # sem o trecho ativado o estado nao vale, mesmo ligado
    sem_trecho = {"ordem": ordem, "ocultos": [
        x for x in ordem if x not in ("nome", "estado")]}
    assert lc.rotulo(c, sem_trecho, "Você: oi", estado="entregue") == "Ana"
    # desligado por padrao e logo depois do trecho
    assert "estado" in lc.padrao()["ocultos"]
    assert lc.CHAVES.index("estado") == lc.CHAVES.index("previa") + 1


def test_tipo_da_conversa_entra_depois_do_servico_e_vem_desligado():
    from aurora_social.nucleo import lista_conversas as lc, modelos as m
    lay = lc.normalizar({"ordem": ["nome", "servico", "nao_lidas"],
                         "ocultos": []})
    assert lay["ordem"].index("tipo") == lay["ordem"].index("servico") + 1
    assert "tipo" in lay["ocultos"]
    ligado, _ = lc.alternar(lay, "tipo")
    for tipo, esperado in (("grupo", "grupo"), ("canal", "canal"),
                           ("privada", "")):
        c = m.Conversa("a", "x", "Nome", "whatsapp", tipo)
        assert lc.rotulo(c, ligado).startswith(
            "Nome, WhatsApp" + (", " + esperado if esperado else ""))
    c = m.Conversa("a", "x", "Nome", "whatsapp", "grupo", comunidade=True)
    assert ", comunidade" in lc.rotulo(c, ligado)
