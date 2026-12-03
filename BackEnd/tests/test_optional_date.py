"""Data opcional em todos os tipos de proposta: sem data, a calculadora calcula (locação cobra 1 período), o estoque
é conferido pelo total de peças, o PDF diz "a definir" e o aceite não reserva período."""
from datetime import datetime
from io import StringIO

import pytest
from django.core.management import call_command

from crm import domain
from crm.models.custumer_model import Customer
from crm.models.lm_settings_model import LmSettings
from crm.models.log_service_model import ServiceLog
from inventory.models import InventoryItem, InventoryReservation
from sales.models import Proposal
from sales.services.proposal_service import ProposalService

CALC = "/api/v1/sales/proposals/calculate/"
PROPOSALS = "/api/v1/sales/proposals/"
ITEMS = [{"code": "q30_torre_5m", "qty": 4}]
SINGLE = [{"code": "palco_praticavel_2x1", "qty": 2}]
EVENT = {"sound_enabled": False, "with_invoice": False}


@pytest.fixture
def stock():
    call_command("seed_inventory", stdout=StringIO())


def calc(client, mode: str, inputs: dict, **extra):
    return client.post(CALC, {"mode": mode, "inputs": inputs, **extra}, format="json")


@pytest.mark.django_db
@pytest.mark.parametrize("mode,inputs,header", [
    ("porta", {"items": ITEMS}, "Retirada: a definir · Devolução: a definir"),
    ("produto_unico", {"items": SINGLE}, "Data de uso: a definir"),
    ("corporativo", EVENT, "Data do evento: a definir"),
    ("show", EVENT, "Data do evento: a definir"),
    ("social", {**EVENT, "wedding": True}, "Data do evento: a definir"),
])
def test_every_mode_calculates_and_saves_without_a_date(api_client, stock, mode, inputs, header):
    customer = Customer(name="Sem Data", phone="5562900000301").save()
    preview = calc(api_client, mode, inputs, customer_id=str(customer.id))
    assert preview.status_code == 200, preview.data
    assert preview.data["period_start"] is None and preview.data["period_end"] is None
    assert any(w.startswith("Sem data:") for w in preview.data["warnings"])
    saved = api_client.post(PROPOSALS, {"customer_id": str(customer.id), "mode": mode, "inputs": inputs}, format="json")
    assert saved.status_code == 201, saved.data
    assert saved.data["period_start"] is None and saved.data["period_end"] is None
    proposal = Proposal.objects.get(id=saved.data["id"])
    assert ProposalService().pdf_context(proposal)["header"][0] == header
    assert api_client.get(f"{PROPOSALS}{saved.data['id']}/pdf/").status_code == 200
    assert Customer.objects.get(id=customer.id).event_date is None  # nada de data inventada no lead


@pytest.mark.django_db
def test_the_lead_date_still_fills_an_event_without_a_date(api_client, stock):
    customer = Customer(name="Com Data", phone="5562900000302", event_date=datetime(2027, 5, 8)).save()
    preview = calc(api_client, "corporativo", EVENT, customer_id=str(customer.id)).data
    assert preview["period_start"].startswith("2027-05-08")
    assert not any(w.startswith("Sem data:") for w in preview["warnings"])


@pytest.mark.django_db
def test_rental_without_dates_costs_one_period(api_client, stock):
    dated = calc(api_client, "porta", {"items": ITEMS, "pickup_date": "2027-03-19", "return_date": "2027-03-22"}).data
    undated = calc(api_client, "porta", {"items": ITEMS}).data
    assert undated["periods"] == 1 and undated["total"] == dated["total"]
    single = calc(api_client, "produto_unico", {"items": SINGLE}).data
    assert single["periods"] == 1


@pytest.mark.django_db
@pytest.mark.parametrize("mode,inputs,message", [
    # Porta: as duas datas ou nenhuma (o preço sai do intervalo)
    ("porta", {"items": ITEMS, "return_date": "2027-03-22"}, "Informe a data de retirada"),
    ("porta", {"items": ITEMS, "pickup_date": "2027-03-19"}, "Informe a data de devolução"),
    ("produto_unico", {"items": SINGLE, "end_date": "2027-03-22"}, "Informe a data de uso"),
    ("corporativo", {**EVENT, "end_date": "2027-03-22"}, "Informe a data do evento"),
    ("porta", {"items": ITEMS, "pickup_date": "2027-03-22", "return_date": "2027-03-19"},
     "A devolução não pode ser antes da retirada"),
    ("produto_unico", {"items": SINGLE, "event_date": "2027-03-22", "end_date": "2027-03-19"},
     "A devolução não pode ser antes da data de uso"),
])
def test_an_end_date_needs_the_start_date(api_client, mode, inputs, message):
    resp = calc(api_client, mode, inputs)
    assert resp.status_code == 400 and message in resp.data["detail"]


@pytest.mark.django_db
def test_without_a_date_stock_is_checked_against_the_total(api_client, stock):
    owner = Customer(name="Outro", phone="5562900000303").save()
    item = InventoryItem.objects.get(code="q30_torre_5m")  # 113 peças
    InventoryReservation(item=item, proposal_id="p1", customer=owner, qty=100,
                         start=datetime(2027, 3, 19), end=datetime(2027, 3, 23)).save()
    line = calc(api_client, "porta", {"items": [{"code": "q30_torre_5m", "qty": 20}]}).data["lines"][0]
    assert line["available"] == 113 and not line.get("shortage")
    too_many = calc(api_client, "porta", {"items": [{"code": "q30_torre_5m", "qty": 120}]}).data
    assert too_many["lines"][0]["shortage"] is True
    # Com data, as reservas do período contam
    dated = calc(api_client, "porta", {"items": [{"code": "q30_torre_5m", "qty": 20}], "pickup_date": "2027-03-20",
                                       "return_date": "2027-03-21"}).data
    assert dated["lines"][0]["available"] == 13


@pytest.mark.django_db
def test_accepting_without_a_date_reserves_nothing(api_client, stock, zapi_outbox):
    cfg = LmSettings.get()
    cfg.lucia_phone = "5562900000003"
    cfg.save()
    customer = Customer(name="Lucas", phone="5562900000304", customer_state_now=domain.QUALIFIED,
                        product="estrutura_porta").save()
    saved = api_client.post(PROPOSALS, {"customer_id": str(customer.id), "mode": "porta", "inputs": {"items": ITEMS}},
                            format="json").data
    assert api_client.post(f"{PROPOSALS}{saved['id']}/send/").status_code == 200
    accepted = api_client.post(f"{PROPOSALS}{saved['id']}/accept/")
    assert accepted.status_code == 200 and accepted.data["status"] == "aceita"
    assert InventoryReservation.objects(proposal_id=saved["id"]).count() == 0
    assert ServiceLog.objects(customer=customer, description__contains="o estoque não foi reservado").count() == 1
    message = next(m["message"] for m in zapi_outbox if m.get("phone") == "5562900000003")
    assert "Retirada: a definir" in message and "Devolução: a definir" in message
