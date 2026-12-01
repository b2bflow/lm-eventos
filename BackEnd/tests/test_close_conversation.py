"""Finalizar conversa no WhatsApp sem escolher Venda nem Perdido: só fecha, lead e orçamento ficam como estão."""
import pytest

from chat.models.conversation_model import ConversationModel
from crm.models.custumer_model import Customer
from crm.models.quote_model import Quote

LIST = "/api/v1/chat/conversations/"


@pytest.fixture
def conversation():
    # Status atual LOST: antes, fechar sem resultado usava esse status e fechava o orçamento como perdido.
    customer = Customer(name="Paula", phone="5562991113333", customer_state_now="LOST",
                        send_button=False, new_service=False).save()
    quote = Quote(customer=customer, status="ANALYSIS").save()
    return ConversationModel(customer=customer, quote=quote, status="OPEN", tag="OPERADOR").save()


@pytest.mark.django_db
def test_close_without_result_keeps_lead_and_quote(api_client, conversation):
    resp = api_client.patch(f"{LIST}{conversation.id}/", {"status": "CLOSED", "final_customer_status": None},
                            format="json")
    assert resp.status_code == 200, resp.data

    conversation.reload()
    assert conversation.status == "CLOSED" and conversation.final_customer_status is None
    assert Quote.objects.get().status == "ANALYSIS"
    customer = Customer.objects.get()
    assert customer.customer_state_now == "LOST"
    # Como em qualquer finalização, o próximo contato começa pelo menu.
    assert customer.new_service is True and customer.send_button is True


@pytest.mark.django_db
def test_close_as_won_still_closes_quote(api_client, conversation):
    resp = api_client.patch(f"{LIST}{conversation.id}/", {"status": "CLOSED", "final_customer_status": "WON"},
                            format="json")
    assert resp.status_code == 200, resp.data
    conversation.reload()
    assert conversation.final_customer_status == "WON"
    assert Quote.objects.get().status == "WON"
