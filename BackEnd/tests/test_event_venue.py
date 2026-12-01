"""Local do evento na calculadora (corporativo e social): texto livre e opcional, como o horário. Vai para a
linha "Local" do PDF e para o card do funil, e vira o local do lead (e da cotação ativa) que ainda não tem um."""
from datetime import datetime

import pytest

from crm.models.custumer_model import Customer
from crm.models.quote_model import Quote
from sales.models import Proposal
from sales.services.proposal_pdf import build_pdf_context

PROPOSALS = "/api/v1/sales/proposals/"


def pdf_header(inputs: dict, customer: dict) -> list[str]:
    proposal = {"mode": "corporativo", "version": 1, "lines": [], "costs": [], "total": 100,
                "inputs": {"event_date": "2027-03-20", **inputs}}
    return build_pdf_context(proposal, {"name": "Ana", **customer}, {}, valid_until=datetime(2027, 3, 1),
                             issued_at=datetime(2027, 2, 20))["header"]


@pytest.mark.parametrize("inputs,customer,expected", [
    ({"venue": " Centro de Convenções "}, {"venue": "Clube", "qualification": {"local": "Buffet"}},
     "Local: Centro de Convenções"),  # o da calculadora ganha
    ({"venue": ""}, {"venue": "Clube", "qualification": {"local": "Buffet"}}, "Local: Clube"),  # sem ele, o do lead
    ({}, {"qualification": {"local": "Buffet"}}, "Local: Buffet"),  # depois, o que a IA coletou
    ({"venue": "   "}, {}, "Local: a definir"),
])
def test_pdf_header_shows_the_event_venue(inputs, customer, expected):
    assert pdf_header(inputs, customer)[1] == expected


@pytest.mark.django_db
def test_venue_fills_the_lead_and_the_quote_without_one(api_client):
    customer = Customer(name="Ana Local", phone="5562900000081").save()
    quote = Quote(customer=customer, status="ANALYSIS").save()
    inputs = {"event_date": "2027-03-20", "venue": " Vereda dos Buritis ", "sound_enabled": False,
              "with_invoice": False}
    saved = api_client.post(PROPOSALS, {"customer_id": str(customer.id), "mode": "corporativo", "inputs": inputs},
                            format="json")
    assert saved.status_code == 201, saved.data
    assert Customer.objects.get(id=customer.id).venue == "Vereda dos Buritis"
    assert Quote.objects.get(id=quote.id).venue == "Vereda dos Buritis"

    funnel = api_client.get("/api/v1/crm/funnel/").data
    card = next(c for column in funnel.values() for c in column["results"] if c["id"] == str(customer.id))
    assert card["current_proposal"]["venue"] == "Vereda dos Buritis"
    assert card["venue"] == "Vereda dos Buritis"


@pytest.mark.django_db
def test_venue_does_not_replace_the_lead_venue(api_client):
    customer = Customer(name="Bia Local", phone="5562900000082", venue="Clube dos Oficiais").save()
    body = {"customer_id": str(customer.id), "mode": "social",
            "inputs": {"event_date": "2027-05-09", "venue": "Outro lugar", "sound_enabled": False, "with_invoice": False}}
    saved = api_client.post(PROPOSALS, body, format="json")
    assert saved.status_code == 201, saved.data
    assert Customer.objects.get(id=customer.id).venue == "Clube dos Oficiais"
    # A proposta leva o local digitado na calculadora
    proposal = Proposal.objects.get(id=saved.data["id"])
    header = build_pdf_context(proposal.to_dict(), proposal.customer.to_dict(), {})["header"]
    assert header[1] == "Local: Outro lugar"
    assert api_client.get(f"{PROPOSALS}{saved.data['id']}/pdf/").status_code == 200


@pytest.mark.django_db
def test_proposal_without_venue_keeps_the_lead_empty(api_client):
    customer = Customer(name="Caio Local", phone="5562900000083").save()
    body = {"customer_id": str(customer.id), "mode": "corporativo",
            "inputs": {"event_date": "2027-05-09", "sound_enabled": False, "with_invoice": False}}
    assert api_client.post(PROPOSALS, body, format="json").status_code == 201
    assert not Customer.objects.get(id=customer.id).venue
    funnel = api_client.get("/api/v1/crm/funnel/").data
    card = next(c for column in funnel.values() for c in column["results"] if c["id"] == str(customer.id))
    assert card["current_proposal"]["venue"] is None


@pytest.mark.django_db
@pytest.mark.parametrize("venue", ["x" * 101, 123])
def test_invalid_venue_is_refused(api_client, venue):
    inputs = {"event_date": "2027-03-20", "venue": venue}
    resp = api_client.post(f"{PROPOSALS}calculate/", {"mode": "corporativo", "inputs": inputs}, format="json")
    assert resp.status_code == 400 and "Local do evento" in resp.data["detail"]
