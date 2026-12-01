"""Mesmo texto do cliente em menos de 2 minutos: antes o webhook descartava (nem gravava).

Caso real (30/11): "Olá, tudo bem?" chegou com a conversa em operador, a equipe clicou em Retomar IA e
o cliente mandou o mesmo texto de novo: sumiu do painel e a IA nunca foi acionada. O mesmo filtro
derrubava respostas iguais a perguntas diferentes da IA ("2" e depois "2").

Agora toda mensagem é gravada. Só fica sem nova resposta automática (e fora do contexto da IA) a
repetição sem nada nosso no meio: clique repetido no anúncio, "oi" de novo esperando resposta.
"""
from unittest.mock import patch

import pytest
from rest_framework.test import APIClient

from chat.models.conversation_model import ConversationModel
from chat.models.message_model import MessageModel
from chat.repositories.message_repository import MessageRepository
from chat.services.message_service import MessageService
from crm.models.custumer_model import Customer

WEBHOOK = "/api/v1/gateway/webhook/zapi/?token=test-webhook-token"
PHONE = "5511991421839"


@pytest.fixture
def ai_task():
    with patch("events.tasks.trigger_ai_agent_task.apply_async") as task:
        yield task


def client_says(text):
    resp = APIClient().post(WEBHOOK, {"phone": PHONE, "isGroup": False, "status": "RECEIVED",
                                      "senderName": "Marcelo", "text": {"message": text}}, format="json")
    assert resp.status_code == 200, resp.data
    assert resp.data["status"] == "received"


def incoming(conv):
    return list(MessageModel.objects(conversation=conv, direction="INCOMING").order_by("created_at"))


def conversation_in(tag):
    customer = Customer(name="Marcelo", phone=PHONE, name_collected=True, send_button=False,
                        new_service=False).save()
    return ConversationModel(customer=customer, status="OPEN", tag=tag, ai_active=tag == "AGENTE").save()


def ai_reply(conv, text):
    MessageModel(conversation=conv, customer=conv.customer, role="assistant", direction="OUTGOING",
                 content=text).save()


@pytest.mark.django_db
def test_same_text_after_resuming_ai_is_saved_and_answered(api_client, ai_task, zapi_outbox):
    conv = conversation_in("OPERADOR")
    client_says("Olá, tudo bem?")
    ai_task.assert_not_called()

    resp = api_client.post(f"/api/v1/chat/conversations/{conv.id}/mode/", {"mode": "AGENTE"}, format="json")
    assert resp.status_code == 200
    client_says("Olá, tudo bem?")
    client_says("Olá, tudo bem?")  # de novo, antes de a IA responder: não aciona outra vez

    messages = incoming(conv)
    assert [m.content for m in messages] == ["Olá, tudo bem?"] * 3
    assert [m.hidden_from_ai for m in messages] == [False, False, True]
    ai_task.assert_called_once()
    assert ai_task.call_args.kwargs["args"] == [str(conv.id), str(messages[1].id)]
    # O debounce da IA confere a última mensagem visível: tem de ser a que disparou.
    assert MessageRepository.get_recent_context(str(conv.id))[-1].id == messages[1].id
    assert zapi_outbox == []


@pytest.mark.django_db
def test_same_answer_to_two_ai_questions_reaches_ai_both_times(ai_task):
    conv = conversation_in("AGENTE")
    ai_reply(conv, "Quantas pessoas vão se apresentar no palco?")
    client_says("2")
    ai_reply(conv, "E quantos microfones sem fio?")
    client_says("2")

    assert [m.hidden_from_ai for m in incoming(conv)] == [False, False]
    assert ai_task.call_count == 2


@pytest.mark.django_db
def test_repeating_while_waiting_for_ai_is_saved_but_answered_once(ai_task):
    conv = conversation_in("AGENTE")
    client_says("Oi")
    client_says("oi ")

    first, second = incoming(conv)
    assert second.hidden_from_ai is True
    ai_task.assert_called_once()
    assert MessageRepository.get_recent_context(str(conv.id))[-1].id == first.id
    conv.reload()
    assert conv.unread_count == 2 and conv.last_message_content == "oi "


@pytest.mark.django_db
def test_simultaneous_repeat_before_the_first_is_saved_gets_no_reply(ai_task, zapi_outbox):
    """Duas entregas juntas: a segunda chega antes de a primeira ser gravada."""
    conv = conversation_in("AGENTE")
    MessageService().process_incoming_message(phone=PHONE, content="Olá", repeated=True)

    [message] = incoming(conv)
    assert message.hidden_from_ai is True
    ai_task.assert_not_called()
    assert zapi_outbox == []


@pytest.mark.django_db
def test_ad_click_burst_gets_one_welcome_menu_and_every_message_is_saved(ai_task, zapi_outbox):
    for _ in range(3):
        client_says("Olá, gostaria de mais informações")

    conv = ConversationModel.objects.get(customer=Customer.objects.get(phone=PHONE))
    assert [m.content for m in incoming(conv)] == ["Olá, gostaria de mais informações"] * 3
    assert len([m for m in zapi_outbox if m.get("buttons")]) == 1
    assert not [m for m in zapi_outbox if "selecione uma das opções" in m.get("message", "")]
    ai_task.assert_not_called()


@pytest.mark.django_db
def test_redelivery_of_the_same_message_id_is_still_dropped(ai_task):
    conv = conversation_in("AGENTE")
    payload = {"phone": PHONE, "isGroup": False, "status": "RECEIVED", "messageId": "ZAPI-1",
               "text": {"message": "Bom dia"}}
    assert APIClient().post(WEBHOOK, payload, format="json").data["status"] == "received"
    assert APIClient().post(WEBHOOK, payload, format="json").data["status"] == "duplicate"
    assert len(incoming(conv)) == 1
