"""Forma de pagamento escolhida na calculadora (inputs.payment_method): padrão "A definir", sai na faixa de
pagamento do PDF; proposta antiga, sem a opção, continua com o texto das configurações."""
import pytest

from crm.models.custumer_model import Customer
from sales.models import Proposal
from sales.payment import DEFAULT_PAYMENT, PAYMENT_METHODS
from sales.services.proposal_pdf import build_pdf_context, render_pdf

PROPOSALS = "/api/v1/sales/proposals/"
SETTINGS = {"proposal_validity_days": 5, "payment_terms_text": "Forma de pagamento: a combinar.",
            "down_payment_text": "Sinal: a combinar.", "cancellation_text": "Ver contrato."}
LINES = [{"code": "palco_q30", "name": "Palco Q30", "block": "palco", "qty": 2, "unit": "unidade", "subtotal": 400}]


def context_for(mode: str = "corporativo", **inputs) -> dict:
    proposal = {"mode": mode, "inputs": {"event_date": "2027-04-10", **inputs}, "lines": LINES, "costs": [],
                "total": 400}
    return build_pdf_context(proposal, {"name": "Ana"}, SETTINGS)


def test_options_in_order_with_a_definir_first():
    assert DEFAULT_PAYMENT == "a_definir"
    assert [label for label, _ in PAYMENT_METHODS.values()] == [
        "A definir", "À vista no PIX", "30% de entrada, restante 3 dias antes do evento",
        "20% de entrada, restante 3 dias antes do evento", "50% de entrada, restante 3 dias antes do evento", "Boleto",
    ]


@pytest.mark.parametrize("key,payment", [
    ("a_definir", ["Forma de pagamento: a definir"]),
    ("pix_a_vista", ["Forma de pagamento: à vista no PIX"]),
    ("entrada_30", ["Forma de pagamento: 30% de entrada", "Restante 3 dias antes do evento"]),
    ("entrada_20", ["Forma de pagamento: 20% de entrada", "Restante 3 dias antes do evento"]),
    ("entrada_50", ["Forma de pagamento: 50% de entrada", "Restante 3 dias antes do evento"]),
    ("boleto", ["Forma de pagamento: boleto"]),
])
def test_pdf_writes_the_chosen_method(key, payment):
    ctx = context_for(payment_method=key)
    assert ctx["payment"] == payment
    assert ctx["fields"]["pagamento"] == " · ".join(payment)
    trace: list[str] = []
    render_pdf(ctx, compress=False, trace=trace)
    text = " ".join(trace)
    assert all(part in text for part in payment)  # a faixa pode quebrar em duas linhas
    assert "a combinar" not in text


@pytest.mark.parametrize("mode", ["porta", "produto_unico", "social", "show"])
def test_every_mode_uses_the_method(mode):
    assert context_for(mode, payment_method="boleto")["payment"] == ["Forma de pagamento: boleto"]


def test_old_proposal_without_method_keeps_settings_text():
    assert context_for()["payment"] == ["Forma de pagamento: a combinar.", "Sinal: a combinar."]


@pytest.fixture
def customer():
    return Customer(name="Lia Prado", phone="5562900000333").save()


def save(api_client, customer, replaces=None, **inputs):
    body = {"customer_id": str(customer.id), "mode": "corporativo",
            "inputs": {"event_date": "2027-04-10", "sound_enabled": False, "with_invoice": False, **inputs}}
    if replaces:
        body["replaces"] = replaces
    return api_client.post(PROPOSALS, body, format="json")


@pytest.mark.django_db
def test_catalog_lists_the_options(api_client):
    resp = api_client.get("/api/v1/sales/catalog/")
    assert resp.status_code == 200
    assert resp.data["default_payment_method"] == "a_definir"
    assert resp.data["payment_methods"][0] == {"key": "a_definir", "label": "A definir"}
    assert [m["key"] for m in resp.data["payment_methods"]] == list(PAYMENT_METHODS)


@pytest.mark.django_db
@pytest.mark.parametrize("value", ["cartao", 3, ["boleto"]])
def test_invalid_method_is_refused(api_client, customer, value):
    resp = api_client.post(f"{PROPOSALS}calculate/", {"mode": "corporativo", "inputs": {"payment_method": value}},
                           format="json")
    assert resp.status_code == 400
    assert "pagamento" in str(resp.data)
    assert save(api_client, customer, payment_method=value).status_code == 400


@pytest.mark.django_db
def test_saved_proposal_keeps_the_method_and_the_pdf_shows_it(api_client, customer):
    resp = save(api_client, customer, payment_method="entrada_30")
    assert resp.status_code == 201, resp.data
    proposal = Proposal.objects.get(id=resp.data["id"])
    assert proposal.inputs["payment_method"] == "entrada_30"
    texts = api_client.get(f"{PROPOSALS}{proposal.id}/texts/").data
    assert texts["defaults"]["payment"] == ["Forma de pagamento: 30% de entrada", "Restante 3 dias antes do evento"]


@pytest.mark.django_db
def test_edited_payment_text_follows_only_while_the_method_is_the_same(api_client, customer):
    first = save(api_client, customer, payment_method="boleto").data
    api_client.put(f"{PROPOSALS}{first['id']}/texts/", {"texts": {"payment": ["Boleto em 3 vezes"],
                                                                  "cover_name": "Empresa X"}}, format="json")
    same = save(api_client, customer, replaces=first["id"], payment_method="boleto").data
    assert Proposal.objects.get(id=same["id"]).pdf_texts["payment"] == ["Boleto em 3 vezes"]
    # Trocou a forma de pagamento na calculadora: vale a nova escolha; o resto do texto editado segue
    changed = save(api_client, customer, replaces=same["id"], payment_method="pix_a_vista").data
    texts = Proposal.objects.get(id=changed["id"]).pdf_texts
    assert "payment" not in texts and texts["cover_name"] == "EMPRESA X"


@pytest.mark.django_db
def test_old_proposal_counts_as_a_definir(api_client, customer):
    """Proposta salva antes da opção, com pagamento editado à mão: reabrir na calculadora (vem "A definir")
    mantém o texto; escolher outra forma troca."""
    old = save(api_client, customer).data
    api_client.put(f"{PROPOSALS}{old['id']}/texts/", {"texts": {"payment": ["PIX no aceite"]}}, format="json")
    kept = save(api_client, customer, replaces=old["id"], payment_method="a_definir").data
    assert Proposal.objects.get(id=kept["id"]).pdf_texts["payment"] == ["PIX no aceite"]
    changed = save(api_client, customer, replaces=kept["id"], payment_method="entrada_50").data
    assert "payment" not in Proposal.objects.get(id=changed["id"]).pdf_texts
