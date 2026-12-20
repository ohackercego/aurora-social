# SPDX-License-Identifier: GPL-3.0-or-later
"""Em Configuracoes, opcoes do mesmo assunto ficam atras de um botao (com wx
falso): Gravacao, Chamadas, Download, Enter, Reproducao de audio e Previa de
links."""
import sys
import types

from testes import wx_falso

sys.modules["wx"] = wx_falso

from aurora_social import config  # noqa: E402
from aurora_social.interface import configuracoes as ui  # noqa: E402
from aurora_social.nucleo.configuracoes import ModeloConfiguracoes  # noqa: E402

GRUPOS = {
    ("Mídias", "Gravação"): {
        "gravar_som_com_microfone", "gravar_microfone_estereo",
        "gravar_som_estereo", "qualidade_gravacao_mono",
        "qualidade_gravacao_estereo", "volume_gravacao",
        "calar_avisos_ao_gravar", "gravar_comando_descartar"},
    ("Mídias", "Chamadas de voz e vídeo"): {
        "chamada_eco", "chamada_ruido", "video_camera_ao_atender",
        "chamada_retornar_sem_audio", "chamada_avisar_silencio",
        "chamada_retorno",
        "chamada_janela_ao_tocar", "avisar_chamadas_whatsapp",
        "chamada_gravar_canais", "chamada_gravar_formato",
        "chamada_gravar_pasta", "chamada_gravar_bipes",
        "calar_avisos_em_chamada", "fechar_chamada_ao_encerrar",
        "chamada_em_espera", "chamada_adicionar_whatsapp",
        "chamada_por_link_whatsapp"},
    ("Mídias", "Download de mídias"): {
        "midias_baixar", "midias_limite_auto_mb", "midias_passo_progresso",
        "midias_confirmar_mb", "barra_de_progresso"},
    ("Mídias", "Enter nas mídias"): {
        "enter_audio", "enter_imagem", "enter_video", "enter_pdf"},
    ("Mídias", "Espaço nas mídias"): {
        "espaco_audio", "espaco_imagem", "espaco_video", "espaco_pdf"},
    ("Mídias", "Reprodução de áudio"): {
        "audio_janela", "audio_passo_velocidade", "audio_velocidade",
        "volume_reproducao", "falar_quem_toca", "falar_pulo_audio",
        "esc_para_audio"},
    ("Mensagens", "Prévia de links"): {
        "previa_links", "previa_receber", "previa_enviar"},
}


def _modelo(tmp_path, monkeypatch):
    monkeypatch.setenv("AURORA_SOCIAL_DADOS", str(tmp_path / "dados"))
    return ModeloConfiguracoes(config.Config())


def test_cada_botao_reune_as_opcoes_do_assunto(tmp_path, monkeypatch):
    mod = _modelo(tmp_path, monkeypatch)
    for (categoria, grupo), chaves in GRUPOS.items():
        assert grupo in mod.grupos(categoria)
        dentro = {o.chave for o in mod.opcoes_do_grupo(categoria, grupo)}
        assert dentro == chaves
        soltas = {o.chave for o in mod.opcoes(categoria)}
        assert not (chaves & soltas)


def test_a_janela_do_grupo_cria_marcar_escolha_e_numero(
        tmp_path, monkeypatch):
    mod = _modelo(tmp_path, monkeypatch)
    pai = types.SimpleNamespace(modelo=mod, fala=None, _espera=None)
    dlg = ui.DialogoGrupoOpcoes(
        pai, "Gravação", mod.opcoes_do_grupo("Mídias", "Gravação"))
    assert set(dlg.caixas) == GRUPOS[("Mídias", "Gravação")]
    assert isinstance(dlg.caixas["volume_gravacao"], wx_falso.SpinCtrl)
    assert isinstance(dlg.caixas["qualidade_gravacao_mono"],
                      wx_falso.Choice)
    assert isinstance(dlg.caixas["gravar_som_estereo"], wx_falso.CheckBox)


def test_mudar_o_passo_refaz_a_lista_de_velocidades(tmp_path, monkeypatch):
    mod = _modelo(tmp_path, monkeypatch)
    pai = types.SimpleNamespace(modelo=mod, fala=None, _espera=None)
    dlg = ui.DialogoGrupoOpcoes(
        pai, "Reprodução de áudio",
        mod.opcoes_do_grupo("Mídias", "Reprodução de áudio"))
    vel = dlg.caixas["audio_velocidade"]
    antes = list(vel.itens)
    passo = dlg.caixas["audio_passo_velocidade"]
    opcao = next(o for o in config.OPCOES
                 if o.chave == "audio_passo_velocidade")
    indice = [v for v, _ in mod.escolhas(opcao)].index(1.0)
    passo.SetSelection(indice)
    dlg._ao_escolher(opcao, passo)
    assert mod.valor("audio_passo_velocidade") == 1.0
    assert list(vel.itens) != antes
    assert vel.GetSelection() >= 0


def test_navegador_interno_tem_botao_proprio_com_a_frase(
        tmp_path, monkeypatch):
    mod = _modelo(tmp_path, monkeypatch)
    assert "Navegador interno" in mod.grupos("Interface")
    chaves = {"abrir_links_em", "navegador_lembrar_sites",
              "navegador_pasta_downloads"}
    assert {o.chave for o in mod.opcoes_do_grupo(
        "Interface", "Navegador interno")} == chaves
    assert not (chaves & {o.chave for o in mod.opcoes("Interface")})
    perguntas, frases = [], []
    pai = types.SimpleNamespace(
        modelo=mod, fala=None, _espera=None,
        _perguntar_apagar_sites=lambda dona=None: perguntas.append(dona),
        _levar_sites=lambda dona=None: frases.append(dona))
    dlg = ui.DialogoGrupoOpcoes(
        pai, "Navegador interno",
        mod.opcoes_do_grupo("Interface", "Navegador interno"))
    assert set(dlg.caixas) == chaves
    assert dlg.botao_frase is not None
    # desmarcar o que o navegador lembra pergunta se apaga, com a janela do
    # grupo como dona da pergunta
    opcao = next(o for o in config.OPCOES
                 if o.chave == "navegador_lembrar_sites")
    caixa = dlg.caixas["navegador_lembrar_sites"]
    caixa.SetValue(False)
    dlg._ao_marcar(opcao, caixa)
    assert perguntas == [dlg]
    assert mod.valor("navegador_lembrar_sites") is False


def test_navegador_interno_tem_campo_da_pasta_de_downloads(
        tmp_path, monkeypatch):
    mod = _modelo(tmp_path, monkeypatch)
    pai = types.SimpleNamespace(modelo=mod, fala=None, _espera=None)
    dlg = ui.DialogoGrupoOpcoes(
        pai, "Navegador interno",
        mod.opcoes_do_grupo("Interface", "Navegador interno"))
    campo = dlg.caixas["navegador_pasta_downloads"]
    assert isinstance(campo, wx_falso.TextCtrl)
    assert not isinstance(campo, wx_falso.CheckBox)
    # o texto digitado vira o valor da opcao (pendente na janela principal)
    campo.SetValue(" C:/Baixados ")
    campo.ligacoes[wx_falso.EVT_TEXT](None)
    assert mod.valor("navegador_pasta_downloads") == "C:/Baixados"


def test_dialogo_de_contato_tem_a_caixa_da_agenda_so_quando_pedida():
    from aurora_social.interface import contatos
    sem = contatos.DialogoContato(None, "Salvar contato", [("c", "WhatsApp")])
    assert sem.agenda is None and sem.na_agenda() is False
    com = contatos.DialogoContato(None, "Salvar contato", [("c", "WhatsApp")],
                                  com_agenda=True)
    assert isinstance(com.agenda, wx_falso.CheckBox)
    assert com.na_agenda() is False
    com.agenda.SetValue(True)
    assert com.na_agenda() is True
