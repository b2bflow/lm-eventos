"""Textos do PDF editados à mão no funil (popup "Abrir e editar" da aba Propostas): capa, cabeçalho, blocos de
itens com títulos, pagamento, total e condições trocados na própria proposta, sem nova versão."""
import pytest

from crm.models.custumer_model import Customer
from crm.models.log_service_model import ServiceLog
from sales.models import Proposal
from sales.services.proposal_pdf import build_pdf_context, render_pdf
from sales.services.proposal_service import ProposalService
from sales.services.proposal_texts import apply_texts, editable_texts

PROPOSALS = "/api/v1/sales/proposals/"
SETTINGS = {"proposal_validity_days": 5, "payment_terms_text": "PIX.", "down_payment_text": "Sinal de 50%.",
            "cancellation_text": "Cancelamento: ver contrato."}
COSTS = [{"code": c, "subtotal": 100} for c in ("carga", "descarga", "frete", "montagem", "desmontagem")]
LINES = [{"code": "palco_q30", "name": "Palco Q30", "block": "palco", "qty": 2, "unit": "unidade", "subtotal": 400,
          "unit_price": 200}]


def written(context: dict) -> list[str]:
    trace: list[str] = []
    render_pdf(context, compress=False, trace=trace)
    return trace


def context_for(mode: str, inputs: dict | None = None) -> dict:
    proposal = {"mode": mode, "version": 1, "inputs": {"event_date": "2027-04-10", **(inputs or {})},
                "lines": LINES, "costs": COSTS, "total": 1500, "with_invoice": False}
    return build_pdf_context(proposal, {"name": "Ana Souza", "venue": "Clube"}, SETTINGS)


@pytest.mark.parametrize("mode,inputs", [("corporativo", {}), ("social", {"wedding": False}), ("porta", {}),
                                         ("produto_unico", {"show_item_prices": True})])
def test_editor_texts_reproduce_the_pdf(mode, inputs):
    """O editor parte exatamente do que o PDF escreve: aplicar os textos sem mudança desenha o mesmo PDF."""
    context = context_for(mode, inputs)
    texts = editable_texts(context)
    assert written(apply_texts(context, texts)) == written(context)
    titles = [s["title"] for s in texts["sections"]]
    assert "Palco e praticáveis" in titles and "Equipe" in titles and "Não está incluso" in titles
    assert ("mission" in texts) == (mode == "social")  # só a missão escrita pela plataforma é editável
    assert ("issued_day" in texts) == (mode == "corporativo")


def test_apply_replaces_titles_items_header_cover_and_conditions():
    context = context_for("corporativo")
    texts = editable_texts(context)
    texts["sections"][0] = {"title": "Q-30", "items": ["02 Palcos Q30 com forração"], "inline": False}
    texts["sections"].append({"title": "Observação", "items": ["Montagem na véspera"], "inline": False})
    texts["header"] = ["Data do evento: 10 e 11/04/2027", "Local: Clube Jaó"]
    texts["cover_name"] = "Empresa X"
    texts["validity"] = ""
    texts["payment"] = ["50% no aceite e 50% no evento"]
    text = written(apply_texts(context, texts))
    assert "Q-30" in text and "02 Palcos Q30 com forração" in text and "Palco e praticáveis".upper() not in text
    assert "OBSERVAÇÃO" in text and "Montagem na véspera" in text
    assert "Data do evento: 10 e 11/04/2027" in text and "Local: Clube Jaó" in text
    assert "EMPRESA X" in text  # capa em maiúsculas, como no Canva
    assert not any(t.startswith("Esta proposta tem validade") for t in text)
    assert "50% no aceite e 50% no evento" in text


@pytest.fixture
def proposal(api_client):
    customer = Customer(name="Lia Prado", phone="5562900000222").save()
    resp = api_client.post(PROPOSALS, {"customer_id": str(customer.id), "mode": "corporativo",
                                       "inputs": {"event_date": "2027-04-10", "sound_enabled": False,
                                                  "with_invoice": False}}, format="json")
    assert resp.status_code == 201, resp.data
    return Proposal.objects.get(id=resp.data["id"])


def texts_url(proposal: Proposal) -> str:
    return f"{PROPOSALS}{proposal.id}/texts/"


@pytest.mark.django_db
def test_get_returns_texts_and_defaults(api_client, proposal):
    resp = api_client.get(texts_url(proposal))
    assert resp.status_code == 200, resp.data
    assert resp.data["texts"] == resp.data["defaults"] and resp.data["edited"] == []
    assert resp.data["texts"]["cover_name"] == "LIA PRADO" and resp.data["can_edit_total"] is True
    assert resp.data["version"] == proposal.version


@pytest.mark.django_db
def test_save_keeps_only_what_changed_and_the_pdf_follows(api_client, proposal):
    defaults = api_client.get(texts_url(proposal)).data["defaults"]
    sections = [dict(s) for s in defaults["sections"]]
    sections[0] = {**sections[0], "title": "Estrutura Q-30"}
    resp = api_client.put(texts_url(proposal), {"texts": {
        "cover_name": "lia e joão", "sections": sections, "header": defaults["header"],  # cabeçalho sem mudança
    }}, format="json")
    assert resp.status_code == 200, resp.data
    assert resp.data["edited"] == ["cover_name", "sections"]
    proposal.reload()
    assert set(proposal.pdf_texts) == {"cover_name", "sections"} and proposal.pdf_texts["cover_name"] == "LIA E JOÃO"
    assert proposal.version == 1 and Proposal.objects(customer=proposal.customer).count() == 1  # mesma versão
    text = written(ProposalService().pdf_context(proposal))
    assert "LIA E JOÃO" in text and "ESTRUTURA Q-30" in text
    assert api_client.get(f"{PROPOSALS}?customer={proposal.customer.id}").data[0]["edited_texts"] == \
        ["cover_name", "sections"]
    log = ServiceLog.objects(customer=proposal.customer, description__contains="Textos do PDF").first()
    assert log and "nome da capa" in log.description and "itens e blocos" in log.description

    # Mandar de volta o padrão (ou nada) desfaz a edição
    resp = api_client.put(texts_url(proposal), {"texts": {"cover_name": defaults["cover_name"]}}, format="json")
    assert resp.status_code == 200 and resp.data["edited"] == []
    proposal.reload()
    assert proposal.pdf_texts == {}


@pytest.mark.django_db
def test_reopening_keeps_inline_sections_line_by_line(api_client, proposal):
    """Salvar de novo sem mexer em nada não muda os textos (incluso/não incluso seguem uma linha por item)."""
    defaults = api_client.get(texts_url(proposal)).data["defaults"]
    sections = [{**defaults["sections"][0], "title": "Q-30"}, *defaults["sections"][1:]]
    assert any(s["inline"] and len(s["items"]) > 1 for s in sections)
    api_client.put(texts_url(proposal), {"texts": {"sections": sections}}, format="json")
    reopened = api_client.get(texts_url(proposal)).data
    assert reopened["texts"]["sections"] == sections and reopened["edited"] == ["sections"]
    before = ServiceLog.objects(customer=proposal.customer).count()
    api_client.put(texts_url(proposal), {"texts": {"sections": reopened["texts"]["sections"]}}, format="json")
    assert ServiceLog.objects(customer=proposal.customer).count() == before  # nada mudou, nada registrado


@pytest.mark.django_db
@pytest.mark.parametrize("texts", [
    {"mission": ["Texto"]},  # corporativo: a missão vem pronta na página do Canva
    {"cover_name": ""},
    {"cover_name": "x" * 41},
    {"header": "uma linha"},
    {"sections": [{"title": "A", "items": "B"}]},
    {"sections": [{"title": "A", "items": ["x" * 301]}]},
    {"payment": ["a", "b", "c"]},
    {"nao_existe": "x"},
    ["lista"],
])
def test_invalid_texts_are_refused(api_client, proposal, texts):
    resp = api_client.put(texts_url(proposal), {"texts": texts}, format="json")
    assert resp.status_code == 400, resp.data
    proposal.reload()
    assert proposal.pdf_texts == {}


@pytest.mark.django_db
def test_only_admin_changes_the_total(api_client, sdr_api, proposal):
    resp = sdr_api.put(texts_url(proposal), {"texts": {"total": "R$ 1,00"}}, format="json")
    assert resp.status_code == 403
    assert sdr_api.get(texts_url(proposal)).data["can_edit_total"] is False

    assert api_client.put(texts_url(proposal), {"texts": {"total": "R$ 9.999,00"}}, format="json").status_code == 200
    # A SDR edita o resto sem mexer no total que o admin escreveu
    resp = sdr_api.put(texts_url(proposal), {"texts": {"total": "R$ 9.999,00", "cover_date": "10 DE ABRIL"}},
                       format="json")
    assert resp.status_code == 200, resp.data
    proposal.reload()
    assert proposal.pdf_texts["total"] == "R$ 9.999,00" and proposal.total != 9999  # valor do funil não muda
    # E não consegue tirar o total do admin
    assert sdr_api.put(texts_url(proposal), {"texts": {"cover_date": "10 DE ABRIL"}}, format="json").status_code == 403


@pytest.mark.django_db
def test_whatsapp_caption_uses_the_written_total(api_client, proposal, zapi_outbox):
    api_client.put(texts_url(proposal), {"texts": {"total": "R$ 9.999,00"}}, format="json")
    resp = api_client.post(f"{PROPOSALS}{proposal.id}/send-whatsapp/", {}, format="json")
    assert resp.status_code == 200, resp.data
    document = [m for m in zapi_outbox if "document" in m][-1]
    assert "R$ 9.999,00" in document["caption"]


@pytest.mark.django_db
def test_preview_renders_without_saving(api_client, proposal):
    resp = api_client.post(f"{texts_url(proposal)}preview/", {"texts": {"cover_name": "Prévia"}}, format="json")
    assert resp.status_code == 200 and resp["Content-Type"] == "application/pdf"
    assert resp.content.startswith(b"%PDF")
    proposal.reload()
    assert proposal.pdf_texts == {}
    assert api_client.post(f"{texts_url(proposal)}preview/", {"texts": {"cover_name": ""}},
                           format="json").status_code == 400


@pytest.mark.django_db
def test_new_version_keeps_texts_that_do_not_depend_on_the_calculation(api_client, proposal):
    defaults = api_client.get(texts_url(proposal)).data["defaults"]
    sections = [{**defaults["sections"][0], "title": "Outro título"}, *defaults["sections"][1:]]
    api_client.put(texts_url(proposal), {"texts": {"cover_name": "Empresa X", "payment": ["Pagamento à vista"],
                                                   "sections": sections}}, format="json")
    resp = api_client.post(PROPOSALS, {"customer_id": str(proposal.customer.id), "mode": "corporativo",
                                       "inputs": proposal.inputs, "replaces": str(proposal.id)}, format="json")
    assert resp.status_code == 201, resp.data
    new = Proposal.objects.get(id=resp.data["id"])
    assert new.pdf_texts == {"cover_name": "EMPRESA X", "payment": ["Pagamento à vista"]}  # itens: do novo cálculo


@pytest.mark.django_db
def test_social_mission_is_editable(api_client):
    customer = Customer(name="Bia", phone="5562900000333").save()
    resp = api_client.post(PROPOSALS, {"customer_id": str(customer.id), "mode": "social",
                                       "inputs": {"event_date": "2027-04-10", "wedding": False,
                                                  "sound_system": "nenhum"}}, format="json")
    assert resp.status_code == 201, resp.data
    proposal = Proposal.objects.get(id=resp.data["id"])
    resp = api_client.put(texts_url(proposal), {"texts": {"mission": ["Uma festa do seu jeito."]}}, format="json")
    assert resp.status_code == 200, resp.data
    assert "Uma festa do seu jeito." in written(ProposalService().pdf_context(proposal.reload()))


@pytest.mark.django_db
def test_unknown_proposal(api_client):
    assert api_client.get(f"{PROPOSALS}000000000000000000000000/texts/").status_code == 400
    assert api_client.get(f"{PROPOSALS}xyz/texts/").status_code == 400


TEMPLATES = "/api/v1/sales/proposal-templates/"


@pytest.mark.django_db
def test_texts_follow_the_saved_template_of_the_proposal(api_client, proposal):
    """Com o modelo editado em Configurações: missão editável quando o modelo escreve {missao}, data do rodapé só
    quando ele usa {data_emissao}; o PDF da proposta sai com o modelo e com os textos editados."""
    template = api_client.get(f"{TEMPLATES}corporativo/").data["template"]
    mission = next(p for p in template["pages"] if p["id"] == "missao")
    mission["elements"].append({"id": "missao-campo", "type": "text", "text": "{missao}", "x": 100, "y": 900,
                                "w": 600, "h": 300, "size": 20})
    price = next(p for p in template["pages"] if p["id"] == "orcamento")
    next(el for el in price["elements"] if el["id"] == "orcamento-condicoes")["text"] = "{condicoes}"
    assert api_client.put(f"{TEMPLATES}corporativo/", {"template": template}, format="json").status_code == 200

    defaults = api_client.get(texts_url(proposal)).data["defaults"]
    assert "mission" in defaults and "issued_day" not in defaults
    header = ["Data do evento: 10/04/2027", "Local: Clube", "Horário: 20h", "Traje: esporte fino"]
    resp = api_client.put(texts_url(proposal), {"texts": {"mission": ["Missão desta proposta."], "header": header}},
                          format="json")
    assert resp.status_code == 200, resp.data

    from sales.services import proposal_service
    trace: list[str] = []
    original = proposal_service.render_pdf
    proposal_service.render_pdf = lambda ctx, template=None, **kw: original(ctx, template, trace=trace, **kw)
    try:
        proposal_service.ProposalService().render_pdf(proposal.reload())
    finally:
        proposal_service.render_pdf = original
    assert "Missão desta proposta." in trace and "Traje: esporte fino" in trace
    assert not any(t.startswith("Data:") for t in trace)  # o modelo tirou a data do rodapé


@pytest.mark.django_db
def test_template_editor_shows_the_edited_blocks_of_a_real_proposal(api_client, proposal):
    defaults = api_client.get(texts_url(proposal)).data["defaults"]
    sections = [{**defaults["sections"][0], "title": "Q-30"}, *defaults["sections"][1:]]
    api_client.put(texts_url(proposal), {"texts": {"sections": sections}}, format="json")
    sample = api_client.get(f"{TEMPLATES}sample/", {"proposal": str(proposal.id)}).data
    assert sample["sections"][0]["title"] == "Q-30" and sample["sections"] == sections
