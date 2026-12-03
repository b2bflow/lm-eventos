"""Horário e local do evento em todos os tipos de proposta: porta e produto único também têm os campos na
calculadora (opcionais, como no corporativo e no social) e as linhas "Local" e "Horário" no PDF."""
from datetime import datetime

import pytest

from crm.models.custumer_model import Customer
from sales.models import Proposal
from sales.services.proposal_defaults import LAYOUTS, default_template
from sales.services.proposal_pdf import build_pdf_context, layout_text, render_pdf

PROPOSALS = "/api/v1/sales/proposals/"
PORTA_ITEMS = [{"code": "q30_torre_5m", "name": "Torre Q30 5 m", "block": "estrutura", "qty": 4, "unit": "peça"}]


def context(mode: str, inputs: dict, customer: dict | None = None) -> dict:
    proposal = {"mode": mode, "version": 1, "inputs": inputs, "lines": PORTA_ITEMS, "costs": [], "total": 300}
    return build_pdf_context(proposal, {"name": "Lucas", **(customer or {})}, {}, valid_until=datetime(2027, 3, 1),
                             issued_at=datetime(2027, 2, 20))


def test_porta_header_has_dates_venue_and_time():
    # "Retirada e devolução na LM" saiu do cabeçalho: quando for o caso, vai escrito no Local
    ctx = context("porta", {"pickup_date": "2027-03-19", "return_date": "2027-03-22", "start_time": "19:00",
                            "end_time": "23:30", "venue": "Chácara Boa Vista"})
    assert ctx["header"] == ["Retirada: 19/03/2027 · Devolução: 22/03/2027", "Local: Chácara Boa Vista",
                             "Horário: 19h às 23h30"]


@pytest.mark.parametrize("inputs,expected", [
    ({"event_date": "2027-03-20", "delivery": "entrega", "start_time": "08:00", "venue": "Clube"},
     ["Data de uso: 20/03/2027", "Entrega no local", "Local: Clube", "Horário: 8h"]),
    ({"event_date": "2027-03-20", "end_date": "2027-03-22"},
     ["Data de uso: 20/03/2027 · Devolução: 22/03/2027", "Retirada na LM", "Local: a definir", "Horário: a definir"]),
])
def test_single_product_header_has_venue_and_time(inputs, expected):
    assert context("produto_unico", inputs)["header"] == expected


def test_without_calculator_values_the_lead_venue_and_ai_time_are_used():
    ctx = context("porta", {"pickup_date": "2027-03-19", "return_date": "2027-03-22"},
                  {"venue": "Salão Ipê", "qualification": {"horario": "das 20h às 2h"}})
    assert ctx["header"][1:] == ["Local: Salão Ipê", "Horário: das 20h às 2h"]


def test_four_header_lines_fit_above_the_logo():
    spec = LAYOUTS["estrutura"]["header"]
    price_page = next(p for p in default_template("estrutura")["pages"] if p["id"] == "orcamento")
    header = next(el for el in price_page["elements"] if el["id"] == "orcamento-cabecalho")
    three = [(line["base"], line["size"]) for line in layout_text(header, "Um\nDois\nTrês")]
    for (base, size), i in zip(three, range(3)):  # 3 linhas: como no Canva
        assert base == pytest.approx(spec["base"] + i * spec["step"]) and size == spec["size"]
    four = [(line["base"], line["size"]) for line in layout_text(header, "Um\nDois\nTrês\nQuatro")]
    # A última fica onde ficava a 3ª (logo abaixo vem o logo) e a primeira não sai do alto da página
    assert four[-1][0] == pytest.approx(three[-1][0])
    first_base, size = four[0]
    assert first_base - 0.968 * size >= 15.9 and size >= 24
    assert all(b2 > b1 for (b1, _), (b2, _) in zip(four, four[1:]))


def test_porta_pdf_writes_all_header_lines():
    ctx = context("porta", {"pickup_date": "2027-03-19", "return_date": "2027-03-22", "venue": "Chácara Boa Vista",
                            "start_time": "19:00"})
    trace = []
    assert render_pdf(ctx, compress=False, trace=trace).startswith(b"%PDF")
    assert {"Local: Chácara Boa Vista", "Horário: 19h"} <= set(trace) and "Retirada e devolução na LM" not in trace


@pytest.mark.django_db
@pytest.mark.parametrize("mode,inputs", [
    ("porta", {"pickup_date": "2027-03-19", "return_date": "2027-03-22", "items": [{"code": "q30_torre_5m", "qty": 2}]}),
    ("produto_unico", {"event_date": "2027-03-20", "items": [{"code": "palco_praticavel_2x1", "qty": 2}]}),
])
def test_saved_porta_and_single_product_keep_time_and_venue(api_client, mode, inputs):
    customer = Customer(name=f"Cliente {mode}", phone="5562900000091" if mode == "porta" else "5562900000092").save()
    body = {"customer_id": str(customer.id), "mode": mode,
            "inputs": {**inputs, "start_time": "18:00", "end_time": "22:00", "venue": " Sítio Recanto "}}
    saved = api_client.post(PROPOSALS, body, format="json")
    assert saved.status_code == 201, saved.data
    proposal = Proposal.objects.get(id=saved.data["id"])
    header = build_pdf_context(proposal.to_dict(), proposal.customer.to_dict(), {})["header"]
    assert header[-2:] == ["Local: Sítio Recanto", "Horário: 18h às 22h"]
    assert Customer.objects.get(id=customer.id).venue == "Sítio Recanto"  # lead sem local recebe o da proposta
    assert api_client.get(f"{PROPOSALS}{saved.data['id']}/pdf/").status_code == 200

    funnel = api_client.get("/api/v1/crm/funnel/").data
    card = next(c for column in funnel.values() for c in column["results"] if c["id"] == str(customer.id))
    assert card["current_proposal"]["venue"] == "Sítio Recanto"
    assert card["current_proposal"]["event_time"] == "18h às 22h"


@pytest.mark.django_db
def test_porta_refuses_end_time_without_start(api_client):
    inputs = {"pickup_date": "2027-03-19", "return_date": "2027-03-22", "items": [{"code": "q30_torre_5m", "qty": 1}],
              "end_time": "22:00"}
    resp = api_client.post(f"{PROPOSALS}calculate/", {"mode": "porta", "inputs": inputs}, format="json")
    assert resp.status_code == 400 and "hora de início" in resp.data["detail"]
