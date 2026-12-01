"""Proposta salva na calculadora preenche o painel "Negócio" do popup do lead: produto (pelo modo), data do
evento e local, só quando o lead ainda não tem. O popup (GET /crm/customers/<id>/) traz também a proposta
atual, como o card do funil."""
from datetime import datetime

import pytest

from crm.models.custumer_model import Customer
from crm.models.quote_model import Quote

PROPOSALS = "/api/v1/sales/proposals/"
EVENT = {"sound_enabled": False, "with_invoice": False}


def save(api_client, customer, mode, inputs):
    resp = api_client.post(PROPOSALS, {"customer_id": str(customer.id), "mode": mode, "inputs": inputs},
                           format="json")
    assert resp.status_code == 201, resp.data
    return resp.data


@pytest.mark.django_db
@pytest.mark.parametrize("mode,product", [("corporativo", "corporativo"), ("social", "social")])
def test_event_proposal_fills_product_and_event_date(api_client, mode, product):
    customer = Customer(name="Ana Negócio", phone="5562900000091").save()
    quote = Quote(customer=customer, status="ANALYSIS").save()
    save(api_client, customer, mode, {"event_date": "2027-03-20", **EVENT})

    lead = Customer.objects.get(id=customer.id)
    assert lead.product == product
    assert lead.event_date == datetime(2027, 3, 20)
    assert Quote.objects.get(id=quote.id).event_date == datetime(2027, 3, 20)


@pytest.mark.django_db
def test_proposal_does_not_replace_what_the_lead_has(api_client):
    customer = Customer(name="Bia Negócio", phone="5562900000092", product="social",
                        event_date=datetime(2027, 4, 1)).save()
    save(api_client, customer, "corporativo", {"event_date": "2027-05-09", **EVENT})

    lead = Customer.objects.get(id=customer.id)
    assert lead.product == "social"
    assert lead.event_date == datetime(2027, 4, 1)


@pytest.mark.django_db
def test_porta_fills_product_but_not_event_date(api_client):
    customer = Customer(name="Caio Porta", phone="5562900000093").save()
    save(api_client, customer, "porta", {"pickup_date": "2027-06-10", "return_date": "2027-06-12", "items": []})

    lead = Customer.objects.get(id=customer.id)
    assert lead.product == "estrutura_porta"
    assert lead.event_date is None  # retirada não é a data do evento


@pytest.mark.django_db
def test_lead_detail_carries_the_current_proposal(api_client):
    customer = Customer(name="Davi Popup", phone="5562900000094").save()
    assert api_client.get(f"/api/v1/crm/customers/{customer.id}/").data["current_proposal"] is None

    saved = save(api_client, customer, "corporativo",
                 {"event_date": "2027-03-20", "start_time": "19:00", "venue": "Clube", **EVENT})
    detail = api_client.get(f"/api/v1/crm/customers/{customer.id}/").data
    proposal = detail["current_proposal"]
    assert proposal["id"] == saved["id"] and proposal["mode"] == "corporativo"
    assert proposal["start"] == "2027-03-20" and proposal["venue"] == "Clube"
    assert proposal["event_time"]
    assert detail["product"] == "corporativo" and detail["event_date"].startswith("2027-03-20")
