"""O que foi preenchido na calculadora aparece no card do funil: datas, horário e itens da proposta atual."""
from datetime import datetime

import pytest

from crm.models.custumer_model import Customer
from sales.services.proposal_card import _item_label

PROPOSALS = "/api/v1/sales/proposals/"


def card(api_client, customer):
    data = api_client.get("/api/v1/crm/funnel/").data
    return next(c for column in data.values() for c in column["results"] if c["id"] == str(customer.id))


@pytest.mark.django_db
def test_card_shows_the_calculator_event_data(api_client):
    customer = Customer(name="Ana Evento", phone="5562900000071").save()
    inputs = {"event_date": "2027-03-20", "multi_day": True, "end_date": "2027-03-22", "event_time": " 19h às 23h ",
              "sound_enabled": True, "sound_system": "som_ate_150", "stage_video_enabled": True, "stage_m2": 12,
              "lighting_enabled": True, "lights": {"luz_par_led": 8}, "with_invoice": False}
    assert api_client.post(PROPOSALS, {"customer_id": str(customer.id), "mode": "corporativo", "inputs": inputs},
                           format="json").status_code == 201
    current = card(api_client, customer)["current_proposal"]
    assert current["start"] == "2027-03-20" and current["end"] == "2027-03-22"
    assert current["event_time"] == "19h às 23h"
    assert current["items"][:3] == ["Som até 150 pessoas", "Palco forrado 12 m²", "8 Par LED"]
    listed = api_client.get("/api/v1/crm/funnel/list/").data["results"]
    assert next(c for c in listed if c["id"] == str(customer.id))["current_proposal"]["start"] == "2027-03-20"


@pytest.mark.django_db
def test_card_uses_the_lead_date_and_the_latest_version(api_client):
    customer = Customer(name="Bia", phone="5562900000072", event_date=datetime(2027, 5, 2)).save()
    body = {"customer_id": str(customer.id), "mode": "social", "inputs": {"sound_enabled": False, "with_invoice": False}}
    api_client.post(PROPOSALS, body, format="json")
    body["inputs"] = {**body["inputs"], "event_date": "2027-05-09", "event_time": "20h"}
    api_client.post(PROPOSALS, body, format="json")
    current = card(api_client, customer)["current_proposal"]
    assert current["version"] == 2 and current["start"] == "2027-05-09" and current["end"] is None
    assert current["event_time"] == "20h" and current["items"] == []


@pytest.mark.django_db
def test_card_for_door_rental_has_pickup_and_return(api_client):
    customer = Customer(name="Caio", phone="5562900000073").save()
    inputs = {"pickup_date": "2027-04-02", "return_date": "2027-04-05",
              "items": [{"code": "q30_torre_3m", "qty": 4}, {"code": "q30_cubo_5_faces", "qty": 2}]}
    assert api_client.post(PROPOSALS, {"customer_id": str(customer.id), "mode": "porta", "inputs": inputs},
                           format="json").status_code == 201
    current = card(api_client, customer)["current_proposal"]
    assert (current["start"], current["end"], current["event_time"]) == ("2027-04-02", "2027-04-05", None)
    assert current["items"][0].startswith("4 ")


@pytest.mark.parametrize("line,label", [
    ({"name": "Som até 150 pessoas", "qty": 1, "unit": "sistema"}, "Som até 150 pessoas"),
    ({"name": "Palco forrado", "qty": 12.5, "unit": "m²"}, "Palco forrado 12,5 m²"),
    ({"name": "Passa-cabo", "qty": 10, "unit": "metro"}, "Passa-cabo 10 m"),
    ({"name": "Moving beam", "qty": 4, "unit": "unidade"}, "4 Moving beam"),
    ({"name": "Kit festa", "qty": 2, "unit": "kit"}, "2 Kit festa"),
])
def test_item_label(line, label):
    assert _item_label(line) == label
