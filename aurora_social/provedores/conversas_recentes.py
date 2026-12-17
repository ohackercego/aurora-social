"""Pedido ao celular das conversas que o pareamento deixou de fora.

Um iPhone corta o primeiro pacote do pareamento (INITIAL_BOOTSTRAP) em cerca
de 399 conversas; o resto, inclusive grupos de comunidade, so chega se o
celular quiser mandar. O WhatsApp Web pede mais conversas com a operacao
RECENT_CONVERSATIONS_ON_DEMAND_REQUEST (tipo 15 do PeerDataOperationRequest),
e o celular responde com blocos de historico de tipo 9, que o Aurora Social ja
guarda como qualquer bloco de conversas.

O neonize 0.10 nao conhece o tipo 15 nem o campo 13 da mensagem, entao o
pedido e montado direto nos bytes e lido de volta pela mensagem normal (o que
o proto nao conhece fica como campo desconhecido e vai junto ao serializar).

Experimental: nenhum celular respondeu a este pedido nos testes do WinZapp
(projeto de referencia); o que o celular responder e registrado no log.
"""
import uuid

#: PeerDataOperationRequestType.RECENT_CONVERSATIONS_ON_DEMAND_REQUEST
OPERACAO = 15
#: PeerDataOperationRequestType.FULL_HISTORY_SYNC_ON_DEMAND
OPERACAO_HISTORICO_COMPLETO = 6
#: HistorySync.HistorySyncType.RECENT_CONVERSATIONS_ON_DEMAND
SYNC_CONVERSAS_RECENTES = 9
#: INITIAL_BOOTSTRAP com ao menos isto de conversas = pacote cortado
CORTE_DO_BOOTSTRAP = 390
#: variantes na ordem das tentativas: (nome, conversas, mensagens por conversa);
#: None = pedido de historico completo
VARIANTES = (
    ("web", 10, 10),
    ("muitas-conversas", 2000, 10),
    ("muitas-mensagens", 2000, 50),
    ("historico-completo", None, None),
)
DIAS_DO_HISTORICO_COMPLETO = 3650
#: segundos entre um pedido e o seguinte enquanto o celular nao responde
ESPERA_ENTRE_PEDIDOS = 75
#: segundos de espera depois do pacote do pareamento antes do primeiro pedido
ESPERA_INICIAL = 90


def tipo_do_pacote(dados):
    """Tipo (syncType) de um pacote de historico. O neonize 0.10 nao conhece
    o tipo 9 e o deixa como campo desconhecido (o getter diz 0), entao ele e
    procurado ali quando o getter diz 0."""
    tipo = int(dados.syncType)
    if tipo != 0:
        return tipo
    try:
        from google.protobuf.unknown_fields import UnknownFieldSet
        for campo in UnknownFieldSet(dados):
            if campo.field_number == 1 and isinstance(campo.data, int):
                return int(campo.data)
    except Exception:
        pass
    return 0


def _varint(valor):
    saida = bytearray()
    while True:
        byte = valor & 0x7F
        valor >>= 7
        if valor:
            saida.append(byte | 0x80)
        else:
            saida.append(byte)
            return bytes(saida)


def _campo_varint(numero, valor):
    return _varint(numero << 3) + _varint(valor)


def _campo_bytes(numero, dados):
    return _varint((numero << 3) | 2) + _varint(len(dados)) + dados


def bytes_do_pedido(conversas, mensagens):
    """PeerDataOperationRequestMessage do tipo 15 (campo 13 = pedido)."""
    pedido = _campo_varint(1, conversas) + _campo_varint(2, mensagens)
    return _campo_varint(1, OPERACAO) + _campo_bytes(13, pedido)


def pedido(variante=VARIANTES[0]):
    """Message do WhatsApp com o pedido da variante, pronta para
    `send_peer_message`."""
    from neonize.proto.waE2E.WAWebProtobufsE2E_pb2 import (
        Message, ProtocolMessage)
    _nome, conversas, mensagens = variante
    msg = Message()
    protocolo = msg.protocolMessage
    protocolo.type = ProtocolMessage.PEER_DATA_OPERATION_REQUEST_MESSAGE
    operacao = protocolo.peerDataOperationRequestMessage
    if conversas is None:
        operacao.peerDataOperationRequestType = OPERACAO_HISTORICO_COMPLETO
        pedido_completo = operacao.fullHistorySyncOnDemandRequest
        pedido_completo.requestMetadata.requestID = uuid.uuid4().hex
        pedido_completo.fullHistorySyncOnDemandConfig.historyDurationDays = \
            DIAS_DO_HISTORICO_COMPLETO
        return msg
    operacao.ParseFromString(bytes_do_pedido(conversas, mensagens))
    return msg
