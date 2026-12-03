"""Linhas da página de orçamento do PDF marcadas e desmarcadas na calculadora (`inputs.pdf_lines`): incluso, não
incluso, equipe, local, horário e condições. Cada linha tem um padrão (a regra de sempre); a prévia devolve a
lista com o padrão e o que vai no PDF."""
import pytest

from crm.models.custumer_model import Customer
from sales.models import Proposal
from sales.services.proposal_pdf import build_pdf_context, render_pdf

PROPOSALS = "/api/v1/sales/proposals/"
SETTINGS = {"proposal_validity_days": 5, "cancellation_text": "Cancelamento: ver contrato."}
COSTS = [{"code": c, "subtotal": 100} for c in ("carga", "descarga", "frete", "alimentacao", "montagem", "desmontagem",
                                                  "tecnico_som")]


def ctx(inputs: dict, mode: str = "corporativo", costs=COSTS, with_invoice=False) -> dict:
    proposal = {"mode": mode, "version": 1, "inputs": {"event_date": "2027-04-10", **inputs}, "lines": [],
                "costs": costs, "total": 1000, "with_invoice": with_invoice}
    return build_pdf_context(proposal, {"name": "Ana"}, SETTINGS)


def lines(context: dict, group: str) -> dict:
    return {line["key"]: line for line in context["pdf_lines"] if line["group"] == group}


def test_defaults_keep_the_pdf_as_before():
    context = ctx({})
    assert context["included"] == ["Transporte, carga e descarga em Goiânia", "Alimentação da equipe"]
    assert context["not_included"] == ["Forração", "Projeto", "Deslocamento fora de Goiânia", "Nota fiscal"]
    assert context["blocks"][-1] == {"title": "Equipe", "items": ["Montagem e desmontagem", "Técnico de som"]}
    assert context["invoice_note"] == "Valor sem nota fiscal." and context["cancellation"]
    included = lines(context, "incluso")
    # Toda opção aparece para marcar; só as do caso vêm marcadas
    assert included["incluso.projeto"] == {"group": "incluso", "key": "incluso.projeto", "text": "Projeto",
                                           "default": False, "selected": False}
    assert included["incluso.transporte"]["selected"] is True
    assert set(lines(context, "info")) == {"info.local", "info.horario", "info.sem_nota", "info.validade",
                                           "info.cancelamento"}


def test_marking_and_unmarking_lines():
    context = ctx({"pdf_lines": {"incluso.projeto": True, "incluso.alimentacao": False, "nao_incluso.projeto": False,
                                 "equipe.tecnico_som": False, "info.horario": False, "info.cancelamento": False,
                                 "info.sem_nota": False}})
    assert context["included"] == ["Transporte, carga e descarga em Goiânia", "Projeto"]
    assert "Projeto" not in context["not_included"]
    assert context["blocks"][-1]["items"] == ["Montagem e desmontagem"]
    assert context["header"] == ["Data do evento: 10/04/2027", "Local: a definir"]
    assert context["cancellation"] is None and context["invoice_note"] is None
    trace = []
    render_pdf(context, trace=trace)
    assert "Cancelamento: ver contrato." not in trace and not any(t.startswith("Horário") for t in trace)
    assert any("Projeto" in t for t in trace)


def test_everything_unmarked_hides_the_sections():
    context = ctx({})
    off = {line["key"]: False for line in context["pdf_lines"]}
    bare = ctx({"pdf_lines": off})
    assert bare["included"] == [] and bare["not_included"] == []
    assert [b["title"] for b in bare["blocks"]] == []  # sem itens e sem equipe
    assert bare["header"] == ["Data do evento: 10/04/2027"]
    trace = []
    render_pdf(bare, trace=trace)
    assert "INCLUSO" not in trace and "NÃO ESTÁ INCLUSO" not in trace and "EQUIPE" not in trace


def test_single_product_delivery_line_and_montagem_text():
    context = ctx({"delivery": "retirada"}, mode="produto_unico", costs=[])
    assert context["header"][1] == "Retirada na LM"
    assert lines(context, "nao_incluso")["nao_incluso.montagem"]["text"] == "Montagem"
    hidden = ctx({"delivery": "retirada", "pdf_lines": {"info.entrega": False}}, mode="produto_unico", costs=[])
    assert "Retirada na LM" not in hidden["header"]


def test_porta_not_included_defaults():
    context = ctx({"pickup_date": "2027-04-09", "return_date": "2027-04-12"}, mode="porta", costs=[])
    assert context["not_included"][:2] == ["Montagem e desmontagem", "Transporte: retirada e devolução pelo cliente na LM"]


@pytest.mark.django_db
def test_preview_returns_the_lines_and_the_saved_proposal_follows_them(api_client):
    customer = Customer(name="Lia", phone="5562900000111").save()
    inputs = {"event_date": "2027-04-10", "sound_enabled": False, "with_invoice": False,
              "pdf_lines": {"incluso.projeto": True, "nao_incluso.forracao": False}}
    preview = api_client.post(f"{PROPOSALS}calculate/", {"mode": "corporativo", "inputs": inputs,
                                                         "customer_id": str(customer.id)}, format="json")
    assert preview.status_code == 200, preview.data
    by_key = {line["key"]: line for line in preview.data["pdf_lines"]}
    assert by_key["incluso.projeto"]["selected"] is True and by_key["incluso.projeto"]["default"] is False
    assert by_key["nao_incluso.forracao"]["selected"] is False and by_key["nao_incluso.forracao"]["default"] is True

    saved = api_client.post(PROPOSALS, {"customer_id": str(customer.id), "mode": "corporativo", "inputs": inputs},
                            format="json")
    assert saved.status_code == 201, saved.data
    proposal = Proposal.objects.get(id=saved.data["id"])
    context = build_pdf_context(proposal.to_dict(), proposal.customer.to_dict(), {})
    assert "Projeto" in context["included"] and "Forração" not in context["not_included"]


@pytest.mark.django_db
@pytest.mark.parametrize("pdf_lines", [["incluso.projeto"], {"incluso.projeto": "sim"}, {"x" * 61: True}])
def test_invalid_pdf_lines_are_refused(api_client, pdf_lines):
    inputs = {"event_date": "2027-04-10", "pdf_lines": pdf_lines}
    resp = api_client.post(f"{PROPOSALS}calculate/", {"mode": "corporativo", "inputs": inputs}, format="json")
    assert resp.status_code == 400 and "Linhas do PDF" in resp.data["detail"]
