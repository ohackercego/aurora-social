"""Juntar a conversa da mesma pessoa em duas contas do WhatsApp."""
from aurora_social.nucleo import contas_juntas, modelos as m

AGORA = 1_800_000_000


def _c(conta, id, nome="Ana", nao_lidas=0, data=AGORA, **kw):
    return m.Conversa(conta, id, nome, "whatsapp", "privada",
                      nao_lidas=nao_lidas, data=data, **kw)


def _servico(conta):
    return "whatsapp" if conta.startswith("w") else "telegram"


def test_mesmo_telefone_em_duas_contas_junta_na_de_menor_id():
    a = _c("w2", "5551999998888@s.whatsapp.net")
    b = _c("w1", "5551999998888@s.whatsapp.net")
    outra = _c("w1", "5511988887777@s.whatsapp.net", "Bruno")
    grupos = contas_juntas.agrupar([a, b, outra], _servico)
    assert grupos == {b.chave: [a]}


def test_nao_junta_lid_grupo_arquivada_trancada_nem_telegram():
    lid1 = _c("w1", "123@lid")
    lid2 = _c("w2", "123@lid")
    assert contas_juntas.agrupar([lid1, lid2], _servico) == {}
    tel = "5551999998888@s.whatsapp.net"
    assert contas_juntas.agrupar(
        [_c("w1", tel), _c("w2", tel, arquivada=True)], _servico) == {}
    assert contas_juntas.agrupar(
        [_c("w1", tel), _c("w2", tel, trancada=True)], _servico) == {}
    grupo = m.Conversa("w2", tel, "G", "whatsapp", "grupo")
    assert contas_juntas.agrupar([_c("w1", tel), grupo], _servico) == {}
    assert contas_juntas.agrupar(
        [_c("t1", tel), _c("t2", tel)], _servico) == {}


def test_mesma_conta_duas_vezes_nao_junta():
    tel = "5551999998888@s.whatsapp.net"
    assert contas_juntas.agrupar(
        [_c("w1", tel), _c("w1", tel + "x")], _servico) == {}


def test_item_da_lista_soma_nao_lidas_e_usa_a_data_mais_recente():
    tel = "5551999998888@s.whatsapp.net"
    a = _c("w1", tel, nao_lidas=2, data=AGORA - 50)
    b = _c("w2", tel, nao_lidas=1, data=AGORA - 5)
    item = contas_juntas.item_da_lista(a, [b])
    assert (item.nao_lidas, item.data, item.chave) == (3, AGORA - 5, a.chave)
    assert a.nao_lidas == 2 and b.nao_lidas == 1       # as de verdade ficam
