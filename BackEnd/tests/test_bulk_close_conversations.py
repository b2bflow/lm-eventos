"""Finalizar várias conversas de uma vez (seleção com Shift+clique no WhatsApp): mesmo resultado para todas,
pelo mesmo caminho do "Finalizar" de uma conversa."""
import pytest

from chat.models.conversation_model import ConversationModel
from crm.models.custumer_model import Customer
from crm.models.quote_model import Quote

CLOSE = "/api/v1/chat/conversations/close/"


def _conversation(name, phone, status="OPEN", group=False):
    customer = Customer(name=name, phone=phone, customer_state_now="ANALYSIS", send_button=False, new_service=False,
                        whatsapp_group=group).save()
    quote = None if group else Quote(customer=customer, status="ANALYSIS").save()
    return ConversationModel(customer=customer, quote=quote, status=status, tag="OPERADOR").save()


@pytest.mark.django_db
def test_closes_several_without_result(api_client):
    first = _conversation("Ana", "5562991110001")
    second = _conversation("Bruno", "5562991110002")
    resp = api_client.post(CLOSE, {"ids": [str(first.id), str(second.id)], "final_customer_status": None},
                           format="json")
    assert resp.status_code == 200, resp.data
    assert resp.data == {"closed": [str(first.id), str(second.id)], "skipped": [], "failed": []}
    for conversation in (first, second):
        conversation.reload()
        assert conversation.status == "CLOSED" and conversation.final_customer_status is None
    # Sem resultado: orçamentos ficam como estão; o próximo contato começa pelo menu, como no Finalizar de uma
    assert set(Quote.objects.values_list("status")) == {"ANALYSIS"}
    assert all(c.new_service and c.send_button for c in Customer.objects)


@pytest.mark.django_db
def test_lost_closes_every_quote(api_client):
    conversations = [_conversation(f"Lead {i}", f"556299111001{i}") for i in range(3)]
    resp = api_client.post(CLOSE, {"ids": [str(c.id) for c in conversations], "final_customer_status": "LOST"},
                           format="json")
    assert resp.status_code == 200 and len(resp.data["closed"]) == 3
    assert [q.status for q in Quote.objects] == ["LOST"] * 3
    assert all(c.reload().final_customer_status == "LOST" for c in conversations)


@pytest.mark.django_db
def test_group_closes_without_result_even_when_lost_is_chosen(api_client):
    group = _conversation("Equipe LM", "120363000000000001-group", group=True)
    lead = _conversation("Carla", "5562991110003")
    resp = api_client.post(CLOSE, {"ids": [str(group.id), str(lead.id)], "final_customer_status": "LOST"},
                           format="json")
    assert resp.status_code == 200 and len(resp.data["closed"]) == 2
    assert group.reload().final_customer_status is None
    assert lead.reload().final_customer_status == "LOST"


@pytest.mark.django_db
def test_closed_missing_or_invalid_ids_are_skipped(api_client):
    open_one = _conversation("Davi", "5562991110004")
    already_closed = _conversation("Eva", "5562991110005", status="CLOSED")
    missing = "6b0f4d4d36f154e53cf20000"
    ids = [str(open_one.id), str(already_closed.id), missing, "nao-e-id", str(open_one.id)]
    resp = api_client.post(CLOSE, {"ids": ids}, format="json")
    assert resp.status_code == 200, resp.data
    assert resp.data["closed"] == [str(open_one.id)]  # repetido conta uma vez
    assert resp.data["skipped"] == [str(already_closed.id), missing, "nao-e-id"]
    # A já fechada não é finalizada de novo (o orçamento dela não muda)
    assert already_closed.reload().final_customer_status is None


@pytest.mark.django_db
@pytest.mark.parametrize("body,message", [
    ({}, "Escolha ao menos uma conversa."),
    ({"ids": []}, "Escolha ao menos uma conversa."),
    ({"ids": "abc"}, "Escolha ao menos uma conversa."),
    ({"ids": ["6b0f4d4d36f154e53cf20000"], "final_customer_status": "ANALYSIS"},
     "Resultado inválido: use Venda, Perdido ou nenhum."),
    ({"ids": ["6b0f4d4d36f154e53cf20000"] * 201}, "Finalize até 200 conversas por vez."),
])
def test_invalid_requests(api_client, body, message):
    resp = api_client.post(CLOSE, body, format="json")
    assert resp.status_code == 400 and resp.data["detail"] == message


@pytest.mark.django_db
def test_requires_login():
    from rest_framework.test import APIClient
    assert APIClient().post(CLOSE, {"ids": []}, format="json").status_code in (401, 403)
