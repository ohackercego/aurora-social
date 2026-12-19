"""Pedido de permissao do Muse (hatchMetadataSync): leitura e resposta."""
import json

from aurora_social.nucleo import modelos as m
from aurora_social.provedores import whatsapp as w

ID = "connector-attempt-dc23aa06"


def _evento(estado, decisao=None):
    registro = {
        "approval_id": ID,
        "decision_options": [
            {"kind": "allow_once", "label_text": "Allow"},
            {"kind": "deny", "label_text": "Deny"}],
        "display": {
            "action_description": "Merge a GitHub pull request",
            "action_label": "Change GitHub repository content",
            "display_name": "GitHub",
            "purpose_summary": "Muse quer fazer merge do PR #136."}}
    if decisao:
        registro["decision"] = decisao
    return {"version": 1, "type": "event", "payload": {
        "event": "hitl.approval_record",
        "payload": {"lifecycle": estado, "record": registro}}}


def test_pedido_pendente_vira_texto_com_dois_botoes():
    p = m.pedido_de_permissao(_evento("pending"))
    assert p["estado"] == "pending"
    assert "Muse quer fazer merge do PR #136." in p["texto"]
    assert [a["rotulo"] for a in p["acoes"]] == ["Permitir", "Negar"]
    assert p["acoes"][0]["decisao"] == "allow_once"
    assert p["acoes"][0]["approval_id"] == ID
    assert p["mensagem_id"] == m.id_da_permissao(ID)


def test_pedido_resolvido_perde_os_botoes_e_mostra_a_resposta():
    p = m.pedido_de_permissao(_evento("resolved", "allow_once"))
    assert p["acoes"] == []
    assert p["texto"].endswith("Resposta: permitido.")
    p = m.pedido_de_permissao(_evento("resolved", "deny"))
    assert p["texto"].endswith("Resposta: negado.")


def test_outros_eventos_nao_sao_pedidos():
    assert m.pedido_de_permissao({"type": "event", "payload": {
        "event": "agent.status", "payload": {}}}) is None
    assert m.pedido_de_permissao({"type": "req"}) is None
    assert m.pedido_de_permissao([]) is None


def test_decisao_de_permissao_e_lida_de_volta():
    msg = w.decisao_de_permissao(ID, "allow_once")
    dados = w.evento_do_hatch(msg)
    assert dados["type"] == "req"
    assert dados["payload"]["method"] == "hitl.approval.decide"
    assert dados["payload"]["params"] == {"decision": "allow_once",
                                          "approval_id": ID}
    h = msg.protocolMessage.aiMetadataOperation.hatchMetadataSync
    assert h.requestID and h.timestampMS
    assert json.loads(bytes(h.data))["version"] == 1
