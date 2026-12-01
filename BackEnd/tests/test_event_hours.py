"""Horário do evento em dois campos de hora na calculadora (corporativo e social): início obrigatório para salvar
(a tela exige) e término opcional. O PDF e o card mostram sempre no mesmo formato ("19h às 23h"); propostas antigas
com o horário em texto livre (`event_time`) continuam aparecendo como estavam."""
from datetime import datetime

import pytest

from crm.models.custumer_model import Customer
from sales.formatting import event_time_label, valid_clock
from sales.services.proposal_pdf import build_pdf_context

PROPOSALS = "/api/v1/sales/proposals/"


@pytest.mark.parametrize("inputs,label", [
    ({"start_time": "19:00", "end_time": "23:00"}, "19h às 23h"),
    ({"start_time": "19:30"}, "19h30"),  # término opcional
    ({"start_time": "20:00", "end_time": "02:30"}, "20h às 2h30"),  # passa da meia-noite
    ({"start_time": "00:00", "end_time": ""}, "0h"),
    ({"end_time": "23:00"}, ""),  # término sem início não vira horário
    ({"event_time": " 19h às 23h "}, "19h às 23h"),  # proposta antiga (texto livre)
    ({"start_time": "18:00", "event_time": "texto antigo"}, "18h"),  # os campos de hora ganham
    ({}, ""),
])
def test_event_time_label(inputs, label):
    assert event_time_label(inputs) == label


@pytest.mark.parametrize("value,ok", [
    ("19:00", True), ("00:00", True), ("23:59", True),
    ("24:00", False), ("7:00", False), ("19h", False), ("19:00\n", False), ("", False), (None, False), (1900, False),
])
def test_valid_clock(value, ok):
    assert valid_clock(value) is ok


@pytest.mark.parametrize("inputs,qualification,expected", [
    ({"start_time": "19:00", "end_time": "23:00"}, {"horario_evento": "20h"}, "Horário: 19h às 23h"),
    ({"start_time": "19:00"}, {}, "Horário: 19h"),
    ({}, {"horario_evento": "20h"}, "Horário: 20h"),  # sem hora na calculadora, o que a IA coletou
    ({}, {}, "Horário: a definir"),
])
def test_pdf_header_uses_the_hours(inputs, qualification, expected):
    proposal = {"mode": "social", "version": 1, "lines": [], "costs": [], "total": 100,
                "inputs": {"event_date": "2027-03-20", **inputs}}
    ctx = build_pdf_context(proposal, {"name": "Ana", "qualification": qualification}, {},
                            valid_until=datetime(2027, 3, 1), issued_at=datetime(2027, 2, 20))
    assert ctx["header"] == ["Data do evento: 20/03/2027", "Local: a definir", expected]


@pytest.mark.django_db
@pytest.mark.parametrize("mode", ["corporativo", "social"])
def test_saved_hours_show_on_the_funnel_card(api_client, mode):
    customer = Customer(name="Ana Hora", phone="5562900000081").save()
    inputs = {"event_date": "2027-03-20", "start_time": "19:30", "end_time": "23:00",
              "sound_enabled": False, "with_invoice": False}
    saved = api_client.post(PROPOSALS, {"customer_id": str(customer.id), "mode": mode, "inputs": inputs}, format="json")
    assert saved.status_code == 201, saved.data
    funnel = api_client.get("/api/v1/crm/funnel/").data
    card = next(c for column in funnel.values() for c in column["results"] if c["id"] == str(customer.id))
    assert card["current_proposal"]["event_time"] == "19h30 às 23h"
    pdf = api_client.get(f"{PROPOSALS}{saved.data['id']}/pdf/")
    assert pdf.status_code == 200 and pdf["Content-Type"] == "application/pdf"


@pytest.mark.django_db
@pytest.mark.parametrize("inputs,message", [
    ({"start_time": "25:00"}, "Hora de início do evento inválida."),
    ({"start_time": "19h"}, "Hora de início do evento inválida."),
    ({"start_time": "19:00", "end_time": "23"}, "Hora de término do evento inválida."),
    ({"end_time": "23:00"}, "Informe a hora de início do evento."),
])
def test_invalid_hours_are_refused(api_client, inputs, message):
    body = {"mode": "corporativo", "inputs": {"event_date": "2027-03-20", **inputs}}
    resp = api_client.post(f"{PROPOSALS}calculate/", body, format="json")
    assert resp.status_code == 400 and resp.data["detail"] == message
