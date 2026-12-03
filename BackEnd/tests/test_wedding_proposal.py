"""Proposta de casamento pela calculadora: a aba Casamento salva uma proposta social com `inputs.wedding`, que
escolhe o texto de casamento no PDF (o modelo do Canva já é o de casamento para toda proposta social)."""
import pytest

from crm.models.custumer_model import Customer
from crm.models.quote_model import Quote
from sales.models import Proposal
from sales.services.proposal_pdf import build_pdf_context, is_wedding

PROPOSALS = "/api/v1/sales/proposals/"
SOCIAL = {"event_date": "2027-05-08", "sound_enabled": False, "with_invoice": False}


def pdf(inputs: dict, celebration_type: str | None = None) -> dict:
    proposal = {"mode": "social", "version": 1, "inputs": inputs, "lines": [], "costs": [], "total": 100}
    return build_pdf_context(proposal, {"name": "Ana", "celebration_type": celebration_type}, {})


@pytest.mark.parametrize("inputs,celebration_type,expected", [
    ({"wedding": True}, None, True),  # aba Casamento
    ({"wedding": True}, "Aniversário", True),  # a escolha da calculadora ganha do lead
    ({"wedding": False}, "Casamento", False),  # aba Social escolhida de propósito
    ({}, "Casamento", True),  # proposta salva antes da aba: segue o lead
    ({}, "Aniversário", False),
])
def test_wedding_follows_the_calculator_tab(inputs, celebration_type, expected):
    ctx = pdf(inputs, celebration_type)
    assert is_wedding("social", inputs, celebration_type) is expected
    assert (ctx["mission_page"] == "pagina2.jpg") is expected
    assert ("seu casamento" in ctx["mission"][0]) is expected
    assert ctx["title"] == ("Casamento" if expected else "Evento social")


def test_wedding_flag_only_matters_for_social():
    assert not is_wedding("corporativo", {"wedding": True}, "Casamento")


@pytest.mark.django_db
def test_wedding_proposal_fills_the_lead_celebration_type(api_client):
    customer = Customer(name="Noiva Ana", phone="5562900000101").save()
    quote = Quote(customer=customer, status="ANALYSIS").save()
    saved = api_client.post(PROPOSALS, {"customer_id": str(customer.id), "mode": "social",
                                        "inputs": {**SOCIAL, "wedding": True}}, format="json")
    assert saved.status_code == 201, saved.data
    assert Customer.objects.get(id=customer.id).celebration_type == "Casamento"
    assert Quote.objects.get(id=quote.id).celebration_type == "Casamento"
    proposal = Proposal.objects.get(id=saved.data["id"])
    assert build_pdf_context(proposal.to_dict(), proposal.customer.to_dict(), {})["mission_page"] == "pagina2.jpg"
    assert api_client.get(f"{PROPOSALS}{saved.data['id']}/pdf/").status_code == 200
    contact = api_client.get(f"/api/v1/crm/contacts/{customer.id}/").data
    assert [p["wedding"] for lead in contact["leads"] for p in lead["proposals"]] == [True]


@pytest.mark.django_db
def test_wedding_proposal_keeps_the_lead_celebration_type(api_client):
    customer = Customer(name="Bia", phone="5562900000102", celebration_type="Bodas de prata").save()
    body = {"customer_id": str(customer.id), "mode": "social", "inputs": {**SOCIAL, "wedding": True}}
    assert api_client.post(PROPOSALS, body, format="json").status_code == 201
    assert Customer.objects.get(id=customer.id).celebration_type == "Bodas de prata"


@pytest.mark.django_db
@pytest.mark.parametrize("mode,inputs,message", [
    ("social", {**SOCIAL, "wedding": "sim"}, "casamento inválida"),
    ("corporativo", {**SOCIAL, "wedding": True}, "sempre do tipo social"),
])
def test_invalid_wedding_flag_is_refused(api_client, mode, inputs, message):
    resp = api_client.post(f"{PROPOSALS}calculate/", {"mode": mode, "inputs": inputs}, format="json")
    assert resp.status_code == 400 and message in resp.data["detail"]
