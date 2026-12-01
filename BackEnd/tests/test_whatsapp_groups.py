"""Grupos do WhatsApp na aba WhatsApp: sempre nos Chats internos, sem IA, sem menu e sem lead."""
from datetime import datetime, timedelta
from unittest.mock import patch

import pytest
from rest_framework.test import APIClient

from chat.models.conversation_model import ConversationModel
from chat.models.message_model import MessageModel
from crm.models.custumer_model import Customer
from crm.models.quote_model import Quote
from gateway.adapters.zapi_adapter import ZAPIClient

URL = "/api/v1/gateway/webhook/zapi/?token=test-webhook-token"
LIST = "/api/v1/chat/conversations/"
GROUP = "120363019502650977-group"


def group_msg(text=None, message_id=None, sender="Carlos Montador", participant="5562988887777", **extra):
    payload = {"phone": GROUP, "isGroup": True, "status": "RECEIVED", "fromMe": False,
               "chatName": "Equipe Montagem", "senderName": sender, "participantPhone": participant, **extra}
    if text is not None:
        payload["text"] = {"message": text}
    if message_id:
        payload["messageId"] = message_id
    return payload


def post(payload):
    resp = APIClient().post(URL, payload, format="json")
    assert resp.status_code == 200, resp.data
    return resp


@pytest.fixture(autouse=True)
def reset_sync_interval(monkeypatch):
    monkeypatch.setattr("chat.services.group_message_service._last_sync", 0.0)


@pytest.fixture
def ai_task():
    with patch("events.tasks.trigger_ai_agent_task.apply_async") as task:
        yield task


@pytest.fixture
def ai_on():
    with patch("chat.services.message_service.SystemConfigRepository.get_config") as cfg:
        cfg.return_value.ai_active = True
        yield


@pytest.mark.django_db
def test_group_message_goes_to_internal_chats_without_ai_menu_or_lead(ai_task, ai_on, zapi_outbox):
    post(group_msg("Palco chega às 14h?", message_id="G1"))

    customer = Customer.objects.get(phone=GROUP)
    assert customer.whatsapp_group is True and customer.internal_chat is True
    assert customer.name == "Equipe Montagem"
    conversation = ConversationModel.objects.get(customer=customer)
    assert conversation.tag == "OPERADOR" and conversation.ai_active is False
    assert conversation.unread_count == 1 and conversation.needs_attention is False
    assert conversation.last_message_content == "Carlos: Palco chega às 14h?"

    message = MessageModel.objects.get(external_id="G1")
    assert (message.direction, message.role, message.content) == ("INCOMING", "user", "Palco chega às 14h?")
    assert message.raw_metadata["group_sender"] == {"name": "Carlos Montador", "phone": "5562988887777"}

    # Nada vai para o grupo (sem menu de boas-vindas), IA não roda, nenhum orçamento/lead é aberto.
    assert zapi_outbox == []
    ai_task.assert_not_called()
    assert Quote.objects.count() == 0
    assert customer.funnel_entered_at is None


@pytest.mark.django_db
def test_same_text_from_two_members_is_not_a_duplicate():
    post(group_msg("ok", message_id="A1", sender="Ana", participant="5562900000001"))
    post(group_msg("ok", message_id="A2", sender="Bia", participant="5562900000002"))
    post(group_msg("ok", message_id="A2", sender="Bia", participant="5562900000002"))  # reentrega da Z-API

    assert MessageModel.objects(direction="INCOMING").count() == 2
    assert ConversationModel.objects.get().unread_count == 2


@pytest.mark.django_db
def test_group_lists_only_in_internal_chats_and_cannot_leave(api_client):
    post(group_msg("Bom dia", message_id="B1"))
    conversation = ConversationModel.objects.get()

    main = api_client.get(LIST, {"status": "OPEN"}).data
    assert main["results"] == []
    assert main["internal"] == {"total": 1, "unread": 1}
    internal = api_client.get(LIST, {"status": "OPEN", "internal": "1"}).data["results"]
    assert [(c["customer_name"], c["customer_whatsapp_group"]) for c in internal] == [("Equipe Montagem", True)]

    resp = api_client.post(f"{LIST}{conversation.id}/internal/", {"internal": False}, format="json")
    assert resp.status_code == 400
    assert Customer.objects.get(phone=GROUP).internal_chat is True
    assert api_client.post(f"{LIST}{conversation.id}/mode/", {"mode": "AGENTE"}, format="json").status_code == 400


@pytest.mark.django_db
def test_group_is_not_a_contact_lead_or_dashboard_row(api_client):
    post(group_msg("Bom dia", message_id="C1"))
    Customer(name="Cliente Real", phone="5562911112222").save()

    contacts = api_client.get("/api/v1/crm/contacts/").data
    names = [c["name"] for c in contacts["results"]]
    assert "Equipe Montagem" not in names and "Cliente Real" in names

    from crm.container import CrmContainer
    rows = CrmContainer.get_customer_service().get_active_customers()
    assert [r["name"] for r in rows] == ["Cliente Real"]


@pytest.mark.django_db
def test_team_message_from_phone_marks_group_read(ai_task):
    post(group_msg("Alguém confirma?", message_id="D1"))
    post({"phone": GROUP, "isGroup": True, "status": "SENT", "fromMe": True, "fromApi": False,
          "chatName": "Equipe Montagem", "senderName": "LM Eventos", "messageId": "D2",
          "text": {"message": "Confirmado, 14h"}})

    message = MessageModel.objects.get(external_id="D2")
    assert (message.direction, message.role) == ("OUTGOING", "OPERATOR")
    assert message.raw_metadata["sent_from_phone"] is True
    conversation = ConversationModel.objects.get()
    assert conversation.unread_count == 0
    assert conversation.last_message_content == "Confirmado, 14h"


@pytest.mark.django_db
def test_platform_notice_is_recorded_but_panel_echo_is_not(api_client, zapi_outbox):
    # Aviso automático da plataforma no grupo (ex.: lead qualificado): entra como aviso.
    post({"phone": GROUP, "isGroup": True, "status": "SENT", "fromMe": True, "fromApi": True,
          "chatName": "Equipe Montagem", "messageId": "E1", "text": {"message": "Novo lead qualificado: Ana"}})
    notice = MessageModel.objects.get(external_id="E1")
    assert (notice.direction, notice.role, notice.raw_metadata["platform_notice"]) == ("OUTGOING", "system", True)
    conversation = ConversationModel.objects.get()

    # Mensagem enviada pelo painel para o grupo: vai para o id do grupo e o eco da Z-API não duplica.
    resp = api_client.post("/api/v1/chat/messages/", {"conversation_id": str(conversation.id),
                                                       "content": "Pessoal, reunião às 10h"}, format="json")
    assert resp.status_code == 202
    assert zapi_outbox[-1] == {"phone": GROUP, "message": "Pessoal, reunião às 10h"}
    post({"phone": GROUP, "isGroup": True, "status": "SENT", "fromMe": True, "fromApi": True,
          "chatName": "Equipe Montagem", "messageId": "E2", "text": {"message": "Pessoal, reunião às 10h"}})
    assert MessageModel.objects(content="Pessoal, reunião às 10h").count() == 1

    # Arquivo enviado pela API é do painel (que já salva o seu): o eco é ignorado.
    post({"phone": GROUP, "isGroup": True, "status": "SENT", "fromMe": True, "fromApi": True,
          "messageId": "E3", "document": {"documentUrl": "https://cdn.z-api.io/x.pdf", "fileName": "x.pdf"}})
    assert not MessageModel.objects(external_id="E3").first()


@pytest.mark.django_db
def test_group_media_audio_is_not_transcribed_and_name_follows_group():
    with patch("gateway.service.audio_transcription_service.AudioTranscriptionService.transcribe") as transcribe:
        post(group_msg(message_id="F1", audio={"audioUrl": "https://cdn.z-api.io/a.ogg"}, chatName="Equipe LM"))
        post(group_msg(message_id="F2", image={"imageUrl": "https://cdn.z-api.io/p.jpg", "caption": "Palco"}))
    transcribe.assert_not_called()

    audio = MessageModel.objects.get(external_id="F1")
    assert (audio.message_type, audio.content, audio.media_url) == ("audio", "[Áudio]", "https://cdn.z-api.io/a.ogg")
    image = MessageModel.objects.get(external_id="F2")
    assert (image.message_type, image.content) == ("image", "Palco")
    assert ConversationModel.objects.get().last_message_content == "Carlos: [Imagem] Palco"
    # O nome segue o do grupo no WhatsApp (o segundo payload veio com "Equipe Montagem").
    assert Customer.objects.get(phone=GROUP).name == "Equipe Montagem"

    # Reação, figurinha e avisos sem conteúdo não viram mensagem.
    post(group_msg(message_id="F3", reaction={"value": "👍", "referencedMessage": {"messageId": "F1"}}))
    post(group_msg(message_id="F4", sticker={"stickerUrl": "https://cdn.z-api.io/s.webp"}))
    post(group_msg(message_id="F5", notification="GROUP_PARTICIPANT_ADD"))
    assert MessageModel.objects.count() == 2


@pytest.mark.django_db
def test_finishing_group_conversation_does_not_open_lead_or_quote(api_client):
    post(group_msg("Bom dia", message_id="H1"))
    conversation = ConversationModel.objects.get()
    resp = api_client.patch(f"{LIST}{conversation.id}/", {"status": "CLOSED", "final_customer_status": "WON"},
                            format="json")
    assert resp.status_code == 200, resp.data
    conversation.reload()
    assert conversation.status == "CLOSED" and conversation.final_customer_status is None
    assert Quote.objects.count() == 0
    assert Customer.objects.get(phone=GROUP).blocked_until is None

    # A próxima mensagem do grupo abre outra conversa, também interna.
    post(group_msg("Voltei", message_id="H2"))
    reopened = ConversationModel.objects(status="OPEN").get()
    assert reopened.id != conversation.id and reopened.tag == "OPERADOR" and reopened.ai_active is False


@pytest.mark.django_db
def test_sync_creates_internal_conversation_for_each_group(api_client, monkeypatch):
    last = datetime(2026, 11, 10, 15, 0, 0)
    groups = [
        {"id": GROUP, "name": "Equipe Montagem", "last_message_ms": int((last - datetime(1970, 1, 1)).total_seconds() * 1000)},
        {"id": "120363000000000001-group", "name": "Fornecedores", "last_message_ms": None},
    ]
    monkeypatch.setattr(ZAPIClient, "list_groups", lambda self: groups)

    resp = api_client.post("/api/v1/chat/groups/sync/", {"force": True}, format="json")
    assert resp.status_code == 200, resp.data
    assert resp.data == {"groups": 2, "created": 2, "renamed": 0}
    conv = ConversationModel.objects.get(customer=Customer.objects.get(phone=GROUP))
    assert conv.last_message_at == last and conv.tag == "OPERADOR" and conv.ai_active is False
    internal = api_client.get(LIST, {"status": "OPEN", "internal": "1"}).data["results"]
    assert {c["customer_name"] for c in internal} == {"Equipe Montagem", "Fornecedores"}

    # Rodar de novo não duplica; nome novo do grupo é atualizado; conversa finalizada não volta.
    conv.update(set__status="CLOSED")
    groups[0]["name"] = "Equipe Montagem LM"
    resp = api_client.post("/api/v1/chat/groups/sync/", {"force": True}, format="json")
    assert resp.data == {"groups": 2, "created": 0, "renamed": 1}
    assert ConversationModel.objects.count() == 2
    assert Customer.objects.get(phone=GROUP).name == "Equipe Montagem LM"

    # Sem force, a abertura da aba não chama a Z-API de novo dentro do intervalo.
    assert api_client.post("/api/v1/chat/groups/sync/", {}, format="json").data == {"skipped": True}


@pytest.mark.django_db
def test_sync_reports_zapi_failure(api_client, monkeypatch):
    def boom(self):
        raise RuntimeError("Z-API fora")
    monkeypatch.setattr(ZAPIClient, "list_groups", boom)
    resp = api_client.post("/api/v1/chat/groups/sync/", {"force": True}, format="json")
    assert resp.status_code == 502


@pytest.mark.django_db
def test_list_groups_pages_through_zapi(monkeypatch):
    calls = []

    class Resp:
        def __init__(self, data):
            self._data = data

        def raise_for_status(self):
            pass

        def json(self):
            return self._data

    def fake_get(url, params, headers, timeout):
        calls.append(params["page"])
        size = params["pageSize"]
        if params["page"] == 1:
            return Resp([{"phone": f"1203630000000{i:05d}-group", "name": f"G{i}", "lastMessageTime": "1730918668000"}
                         for i in range(size)])
        return Resp([{"phone": "120363999999999999-group", "name": "Último"}, {"phone": "5562999990000", "name": "Pessoa"}])

    monkeypatch.setattr("gateway.adapters.zapi_adapter.requests.get", fake_get)
    groups = ZAPIClient().list_groups()
    assert calls == [1, 2]
    assert len(groups) == ZAPIClient.GROUPS_PAGE_SIZE + 1
    assert groups[0]["last_message_ms"] == 1730918668000 and groups[-1]["last_message_ms"] is None
