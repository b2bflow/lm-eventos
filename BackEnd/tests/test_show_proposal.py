"""Proposta de show: aba Show da calculadora com o formulário e o cálculo do corporativo e o PDF no modelo de
estrutura (o mesmo da porta e do produto único)."""
import pytest

from crm.models.custumer_model import Customer
from sales.models import Proposal
from sales.services.proposal_defaults import MODE_MODELS, VARIANTS
from sales.services.proposal_pdf import build_pdf_context, proposal_variant
from sales.services.proposal_templates import sample_context, template_for_mode

PROPOSALS = "/api/v1/sales/proposals/"
EVENT = {"event_date": "2027-06-12", "start_time": "21:00", "end_time": "23:30", "venue": "Arena Goiânia",
         "sound_enabled": True, "sound_system": "som_ate_150", "with_invoice": False,
         "operational": ["carga", "descarga", "frete", "montagem", "desmontagem", "tecnico_som"]}


def test_show_uses_the_estrutura_model():
    assert MODE_MODELS["show"] == "estrutura" and "show" in VARIANTS
    assert proposal_variant("show") == "show"
    assert template_for_mode("show") == template_for_mode("porta")


def test_show_pdf_context_is_an_event_on_the_estrutura_model():
    proposal = {"mode": "show", "version": 1, "inputs": {**EVENT, "multi_day": True, "end_date": "2027-06-13"},
                "lines": [], "costs": [], "total": 100}
    ctx = build_pdf_context(proposal, {"name": "Banda Horizonte"}, {})
    assert ctx["model"] == "estrutura" and ctx["variant"] == "show" and ctx["title"] == "Show"
    assert ctx["header"] == ["Data do evento: 12/06/2027 a 13/06/2027", "Local: Arena Goiânia",
                             "Horário: 21h às 23h30"]
    assert ctx["mission"][0].startswith("Nossa missão é planejar, organizar")  # missão do modelo de estrutura
    assert "Nota fiscal" in ctx["not_included"] and ctx["invoice_note"] == "Valor sem nota fiscal."


def test_editor_has_a_show_sample():
    ctx = sample_context("show")
    assert ctx["variant"] == "show" and ctx["model"] == "estrutura"


@pytest.mark.django_db
def test_show_is_priced_like_corporativo_and_saved_as_show(api_client):
    show = api_client.post(f"{PROPOSALS}calculate/", {"mode": "show", "inputs": EVENT}, format="json")
    corporate = api_client.post(f"{PROPOSALS}calculate/", {"mode": "corporativo", "inputs": EVENT}, format="json")
    assert show.status_code == corporate.status_code == 200, (show.data, corporate.data)
    assert show.data["total"] == corporate.data["total"] > 0
    assert [l["code"] for l in show.data["lines"]] == [l["code"] for l in corporate.data["lines"]]
    assert show.data["mode"] == "show"
    assert any(line["key"] == "info.horario" for line in show.data["pdf_lines"])

    customer = Customer(name="Banda Horizonte", phone="5562900000121").save()
    saved = api_client.post(PROPOSALS, {"customer_id": str(customer.id), "mode": "show", "inputs": EVENT},
                            format="json")
    assert saved.status_code == 201, saved.data
    proposal = Proposal.objects.get(id=saved.data["id"])
    assert proposal.mode == "show"
    lead = Customer.objects.get(id=customer.id)
    assert lead.product == "show" and lead.event_date and lead.venue == "Arena Goiânia"
    assert api_client.get(f"{PROPOSALS}{saved.data['id']}/pdf/").status_code == 200
