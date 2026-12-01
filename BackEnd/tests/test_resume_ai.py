"""Retomar IA depois de a conversa ir para a equipe: a próxima mensagem do cliente tem de chegar na IA.

Quando a própria IA passa a conversa para a equipe (ferramentas humano, resumo, visita técnica e
agendamento sem sucesso), ela também bloqueia o cliente por 24 h (`blocked_until`) e marca
`new_service`. Antes, "Retomar IA" só mudava a etiqueta da conversa: a mensagem seguinte via o
bloqueio, devolvia a conversa para operador e a IA ficava muda (ou o cliente recebia o menu de novo).
"""
from datetime import datetime, timedelta
from unittest.mock import patch

import pytest
from rest_framework.test import APIClient

from chat.models.conversation_model import ConversationModel
from crm.models.custumer_model import Customer

WEBHOOK = "/api/v1/gateway/webhook/zapi/?token=test-webhook-token"
PHONE = "5562991112222"


@pytest.fixture
def ai_task():
    with patch("events.tasks.trigger_ai_agent_task.apply_async") as task:
        yield task


def client_says(text):
    resp = APIClient().post(WEBHOOK, {"phone": PHONE, "isGroup": False, "status": "RECEIVED",
                                      "senderName": "Paula", "text": {"message": text}}, format="json")
    assert resp.status_code == 200, resp.data


def resume_ai(api_client, conv):
    resp = api_client.post(f"/api/v1/chat/conversations/{conv.id}/mode/", {"mode": "AGENTE"}, format="json")
    assert resp.status_code == 200, resp.data
    return resp


@pytest.fixture
def handed_off_by_ai():
    """Estado que as ferramentas da IA deixam ao passar a conversa para a equipe."""
    customer = Customer(
        name="Paula", phone=PHONE, product="corporativo", name_collected=True, send_button=False,
        new_service=True, agent="response_orchestrator", customer_custom_tag="operador humano",
        blocked_until=datetime.utcnow() + timedelta(hours=24),
    ).save()
    return ConversationModel(customer=customer, status="OPEN", tag="operador humano",
                             ai_active=False, needs_attention=True).save()


@pytest.mark.django_db
def test_resume_after_ai_handoff_lets_ai_answer_next_message(api_client, handed_off_by_ai, ai_task, zapi_outbox):
    resume_ai(api_client, handed_off_by_ai)

    customer = Customer.objects.get(phone=PHONE)
    assert customer.blocked_until is None
    assert customer.new_service is False

    client_says("Oi, ainda tenho uma dúvida sobre o orçamento")

    handed_off_by_ai.reload()
    assert handed_off_by_ai.tag == "AGENTE" and handed_off_by_ai.ai_active is True
    ai_task.assert_called_once()
    # Nada de menu de boas-vindas nem "selecione uma das opções": quem responde é a IA.
    assert zapi_outbox == []


@pytest.mark.django_db
def test_resume_after_manual_takeover_lets_ai_answer(api_client, ai_task, zapi_outbox):
    customer = Customer(name="Paula", phone=PHONE, name_collected=True, send_button=False,
                        new_service=False).save()
    conv = ConversationModel(customer=customer, status="OPEN", tag="AGENTE", ai_active=True).save()

    resp = api_client.post(f"/api/v1/chat/conversations/{conv.id}/mode/", {"mode": "OPERADOR"}, format="json")
    assert resp.status_code == 200
    client_says("Alguém aí?")
    ai_task.assert_not_called()

    resume_ai(api_client, conv)
    client_says("Pode continuar")

    conv.reload()
    assert conv.tag == "AGENTE" and conv.ai_active is True
    ai_task.assert_called_once()
    assert zapi_outbox == []


@pytest.mark.django_db
def test_resume_while_menu_pending_still_goes_to_ai(api_client, ai_task, zapi_outbox):
    """Cliente ainda não tinha escolhido no menu quando a equipe assumiu: retomada vai direto para a IA."""
    customer = Customer(name="Paula", phone=PHONE, name_collected=True, send_button=True,
                        new_service=False).save()
    conv = ConversationModel(customer=customer, status="OPEN", tag="OPERADOR", ai_active=False).save()

    resume_ai(api_client, conv)
    client_says("Quero saber de palco")

    ai_task.assert_called_once()
    assert zapi_outbox == []


@pytest.mark.django_db
def test_taking_over_does_not_touch_customer_flags(api_client, handed_off_by_ai):
    """Assumir não mexe no bloqueio: só a retomada libera a IA."""
    handed_off_by_ai.update(tag="AGENTE", ai_active=True)
    before = Customer.objects.get(phone=PHONE).blocked_until

    resp = api_client.post(f"/api/v1/chat/conversations/{handed_off_by_ai.id}/mode/", {"mode": "OPERADOR"},
                           format="json")
    assert resp.status_code == 200
    assert Customer.objects.get(phone=PHONE).blocked_until == before
