"""PDF da proposta e envio pelo WhatsApp em um clique."""
import base64
from datetime import datetime

import pytest

from chat.models.conversation_model import ConversationModel
from chat.models.message_model import MessageModel
from crm import domain
from crm.models.custumer_model import Customer
from crm.models.lm_settings_model import LmSettings
from crm.models.log_service_model import ServiceLog
from sales.catalog import SOCIAL_BASIC_PACKAGE, merge_price_table
from sales.services.proposal_pdf import build_pdf_context, file_name, render_pdf
from sales.services.quote_calculator import SocialInput, calculate_social

SETTINGS = {"proposal_validity_days": 5, "payment_terms_text": "Forma de pagamento: PIX.",
            "down_payment_text": "Sinal de 50% na assinatura.", "cancellation_text": "Cancelamento: ver contrato."}


def social_proposal(**overrides):
    result = calculate_social(SocialInput(guests=150, **SOCIAL_BASIC_PACKAGE), merge_price_table(None)).to_dict()
    proposal = {"mode": "social", "version": 1, "inputs": {"event_date": "2026-11-21", "guests": 150, "structure": "gol_3x4"},
                "lines": result["lines"], "costs": result["operational"], "total": 12680, "with_invoice": True}
    proposal.update(overrides)
    return proposal


def test_context_formats_value_blocks_and_conditions():
    ctx = build_pdf_context(social_proposal(), {"name": "Ana", "venue": "JL Eventos"}, SETTINGS,
                            valid_until=datetime(2026, 10, 21), issued_at=datetime(2026, 10, 16))
    assert ctx["total"] == "R$ 12.680,00"
    titles = [b["title"] for b in ctx["blocks"]]
    assert titles == ["Estrutura", "Sonorização", "Iluminação", "Vídeo", "Equipe"]
    assert ctx["blocks"][0]["items"] == ["01 Gol 3x4 mts (Q30)"]  # o kit aparece montado, não peça a peça
    assert "08 Par LED" in ctx["blocks"][2]["items"]
    assert "06 m² Painel de LED (social, técnico incluso)" in ctx["blocks"][3]["items"]
    assert ctx["blocks"][-1]["items"] == ["Montagem e desmontagem", "DJ"]
    assert "Forração" in ctx["not_included"] and "Projeto" in ctx["not_included"]
    assert "Deslocamento fora de Goiânia" in ctx["not_included"]
    assert "Transporte, carga e descarga em Goiânia" in ctx["included"] and "Nota fiscal" in ctx["included"]
    assert ctx["payment"] == ["Forma de pagamento: PIX.", "Sinal de 50% na assinatura."]
    assert ctx["validity"] == "Esta proposta tem validade de 05 (cinco) dias, até 21/10/2026."
    assert ctx["header"][:2] == ["Data do evento: 21/11/2026", "Local: JL Eventos"]
    assert ctx["issued_at"] == "16 de outubro de 2026"


def test_context_follows_the_three_canva_models():
    kwargs = dict(valid_until=datetime(2026, 10, 21), issued_at=datetime(2026, 10, 16))
    social = build_pdf_context(social_proposal(), {"name": "Michele Cabral", "celebration_type": "Casamento"}, SETTINGS,
                               **kwargs)
    # Capa: nome e data de emissão (a data do evento fica na página do orçamento)
    assert social["cover_name"] == "MICHELE CABRAL" and social["cover_date"] == "16/OUTUBRO/2026"
    assert social["total_label"] == "INVESTIMENTO" and "seu casamento" in social["mission"][0]
    party = build_pdf_context(social_proposal(), {"name": "Ana", "celebration_type": "Aniversário"}, SETTINGS, **kwargs)
    assert "casamento" not in " ".join(party["mission"]) and "seu evento" in party["mission"][0]
    corporate = build_pdf_context({**social_proposal(), "mode": "corporativo"}, {"name": "Leandro"}, SETTINGS, **kwargs)
    assert corporate["total_label"] == "CUSTO TOTAL" and "ambiente envolvente" in corporate["mission"][-1]
    structure = build_pdf_context({"mode": "porta", "inputs": {}, "lines": [], "costs": [], "total": 300},
                                  {"name": "Lucas"}, SETTINGS)
    assert structure["cover_name"] == "LUCAS" and structure["cover_date"]
    assert structure["mission"][0].startswith("Nossa missão é planejar, organizar")


def test_multi_day_event_shows_the_period_on_the_price_page_and_the_issue_day_on_the_cover():
    kwargs = dict(valid_until=datetime(2026, 10, 21), issued_at=datetime(2026, 10, 16))
    inputs = {"event_date": "2026-11-21", "multi_day": True, "end_date": "2026-11-23", "guests": 150}
    wedding = build_pdf_context(social_proposal(inputs=inputs), {"name": "Ana", "celebration_type": "Casamento"},
                                SETTINGS, **kwargs)
    assert wedding["header"][0] == "Data do evento: 21/11/2026 a 23/11/2026"
    assert wedding["cover_date"] == "16/OUTUBRO/2026"
    corporate = build_pdf_context({**social_proposal(inputs=inputs), "mode": "corporativo"}, {"name": "Leandro"},
                                  SETTINGS, **kwargs)
    assert corporate["cover_date"] == "16 DE OUTUBRO"
    turn = {**inputs, "event_date": "2026-11-30", "end_date": "2026-12-01"}
    corporate = build_pdf_context({**social_proposal(inputs=turn), "mode": "corporativo"}, {"name": "Leandro"},
                                  SETTINGS, **kwargs)
    assert corporate["header"][0] == "Data do evento: 30/11/2026 a 01/12/2026"
    new_year = build_pdf_context(social_proposal(inputs={**inputs, "event_date": "2026-12-31", "end_date": "2027-01-01"}),
                                 {"name": "Ana", "celebration_type": "Casamento"}, SETTINGS, **kwargs)
    assert new_year["header"][0] == "Data do evento: 31/12/2026 a 01/01/2027"
    same_day = build_pdf_context(social_proposal(inputs={**inputs, "end_date": "2026-11-21"}), {"name": "Ana"},
                                 SETTINGS, **kwargs)
    assert same_day["header"][0] == "Data do evento: 21/11/2026"


def test_pdf_lists_band_microphone_apart_and_quantities_match_the_lines():
    from sales.services.quote_calculator import CorporateInput, calculate_corporativo
    result = calculate_corporativo(CorporateInput(guests=2, band="voz_violao", extra_mics=2, digital_mixer=1),
                                   merge_price_table(None)).to_dict()
    proposal = {"mode": "corporativo", "inputs": {"show_item_prices": True}, "lines": result["lines"],
                "costs": result["operational"], "items_total": result["items_total"], "total": result["total"]}
    ctx = build_pdf_context(proposal, {"name": "João"}, SETTINGS)
    items = [i for b in ctx["blocks"] for i in b["items"]]
    assert "01 Microfone sem fio (voz e violão): R$ 150,00" in items
    assert "02 Microfone sem fio adicional: R$ 150,00 cada = R$ 300,00" in items
    # O som até 150 sai pelas peças, com o preço do conjunto
    assert "04 Caixa de som ativa, 01 Microfone sem fio: R$ 1.300,00" in items
    # Cada quantidade do PDF bate com a soma das linhas do mesmo item
    pdf_qty = sum(int(i.split()[0]) for i in items if i.startswith(("01 Microfone", "02 Microfone")))
    assert pdf_qty == sum(l["qty"] for l in result["lines"] if l["code"] == "som_mic_sem_fio") == 3


def test_pdf_separates_band_microphone_of_proposals_saved_before_the_fix():
    # Linhas como as da v5 do Lead João: as duas com o nome do catálogo, só a observação diferente
    mic = {"code": "som_mic_sem_fio", "name": "Microfone sem fio adicional", "block": "som", "unit": "unidade",
           "unit_price": 150, "periods": 1}
    lines = [{**mic, "qty": 1, "subtotal": 150, "note": "Voz e violão"}, {**mic, "qty": 2, "subtotal": 300, "note": "Adicionais"}]
    ctx = build_pdf_context({"mode": "corporativo", "inputs": {}, "lines": lines, "costs": [], "total": 450}, {"name": "João"},
                            SETTINGS)
    assert ctx["blocks"][0]["items"] == ["01 Microfone sem fio (voz e violão)", "02 Microfone sem fio adicional"]
    stage = {"code": "palco_forrado", "name": "Palco forrado", "block": "palco", "unit": "m²", "unit_price": 95, "qty": 7,
             "subtotal": 665}
    priced = build_pdf_context({"mode": "corporativo", "inputs": {"show_item_prices": True}, "lines": [stage], "costs": [],
                                "total": 665}, {"name": "João"}, SETTINGS)
    assert priced["blocks"][0]["items"] == ["07 m² Palco forrado: R$ 95,00 o m² = R$ 665,00"]


def test_context_porta_and_single_product():
    porta = build_pdf_context({"mode": "porta", "inputs": {"pickup_date": "2026-10-23", "return_date": "2026-10-26"},
                               "lines": [{"code": "q30_torre_5m", "name": "Torre Q30 5 m", "block": "estrutura",
                                          "qty": 4, "unit": "peça"}], "costs": [], "total": 300},
                              {"name": "Lucas"}, SETTINGS)
    assert porta["header"][0] == "Retirada: 23/10/2026 · Devolução: 26/10/2026"
    assert porta["blocks"] == [{"title": "Estrutura", "items": ["04 Torre Q30 5 mts"]}]
    assert "Montagem e desmontagem" in porta["not_included"]
    single = build_pdf_context({"mode": "produto_unico", "inputs": {"event_date": "2026-11-21", "delivery": "entrega"},
                                "lines": [], "costs": [{"code": "entrega_praticavel", "subtotal": 150}], "total": 750},
                               {"name": "Bia"}, SETTINGS)
    assert "Entrega no local" in single["header"] and "Entrega e retirada no local" in single["included"]


def test_render_pdf_has_cover_static_pages_and_value():
    ctx = build_pdf_context(social_proposal(), {"name": "Ana Paula"}, SETTINGS, valid_until=datetime(2026, 10, 21),
                            issued_at=datetime(2026, 10, 16))
    trace = []
    data = render_pdf(ctx, compress=False, trace=trace)
    assert data.startswith(b"%PDF")
    assert data.count(b"/Type /Page\n") + data.count(b"/Type /Page ") >= 5  # capa, missão, referências, preços, contato
    assert "INVESTIMENTO: R$ 12.680,00" in trace and "ANA PAULA" in trace and "16/OUTUBRO/2026" in trace
    assert "21/NOVEMBRO/2026" not in trace  # a data do evento não vai na capa
    assert "Data do evento: 21/11/2026" in trace and "ESTRUTURA" in trace and "01 Gol 3x4 mts (Q30)" in trace
    assert file_name(ctx) == "Proposta_LM_Ana_Paula_v1.pdf"


@pytest.mark.parametrize("mode, model", [("porta", "estrutura"), ("produto_unico", "estrutura"),
                                         ("corporativo", "corporativo"), ("social", "casamento")])
def test_each_mode_uses_its_canva_model(mode, model):
    from sales.services.proposal_pdf import CANVA
    ctx = build_pdf_context({"mode": mode, "inputs": {"event_date": "2026-07-23"}, "lines": [], "costs": [], "total": 900},
                            {"name": "Leandro"}, SETTINGS, issued_at=datetime(2026, 10, 22))
    assert ctx["model"] == model
    assert all((CANVA / model / f"pagina{n}.jpg").exists() for n in range(1, 6))
    trace = []
    render_pdf(ctx, trace=trace)
    # Toda capa tem o nome e a data de emissão; a data do evento não vai na capa
    assert "LEANDRO" in trace and "23 DE JULHO" not in trace and "23/JULHO/2026" not in trace
    assert ("22/OUTUBRO/2026" if model == "casamento" else "22 DE OUTUBRO") in trace
    if model == "corporativo":
        assert "Data: 22/10/2026" in trace
    assert any(text.startswith("CUSTO TOTAL" if model != "casamento" else "INVESTIMENTO") for text in trace)


def test_canva_pages_are_embedded_as_binary_jpeg():
    # ASCII85 em Python puro levava segundos por PDF em produção e travava a abertura
    data = render_pdf(build_pdf_context(social_proposal(), {"name": "Ana"}, SETTINGS), compress=False)
    assert b"/DCTDecode" in data and b"ASCII85Decode" not in data


def test_social_mission_page_follows_celebration_type():
    wedding = build_pdf_context(social_proposal(), {"name": "Ana", "celebration_type": "Casamento"}, SETTINGS)
    party = build_pdf_context(social_proposal(), {"name": "Ana", "celebration_type": "Aniversário"}, SETTINGS)
    assert wedding["variant"] == "casamento" and party["variant"] == "social_outros"
    # Uma página de missão (sem texto na imagem) com o texto do casamento e o dos outros eventos, cada um na
    # sua variante
    from sales.services.proposal_defaults import default_template
    mission = next(p for p in default_template("casamento")["pages"] if p["id"] == "missao")
    assert mission["background"].endswith("pagina2_sem_texto.jpg") and not mission["show_in"]
    texts = {el["id"]: el for el in mission["elements"]}
    assert texts["missao-texto"]["show_in"] == ["casamento"] and "seu casamento" in texts["missao-texto"]["text"]
    assert "casamento" not in texts["missao-texto-outros"]["show_in"]
    trace = []
    render_pdf(party, trace=trace)
    assert any("seu evento" in text for text in trace) and not any("casamento" in text for text in trace)
    trace = []
    render_pdf(wedding, trace=trace)
    assert not any("seu evento" in text for text in trace) and any("seu casamento" in text for text in trace)
    assert render_pdf(party).count(b"/Type /Page") == render_pdf(wedding).count(b"/Type /Page")


def test_mission_and_contact_texts_are_editable_layers_in_canva_positions():
    """Missão e contato saem como texto por cima da página sem texto, na posição e com o espaçamento do Canva."""
    from sales.services.proposal_defaults import default_template
    for key in ("estrutura", "corporativo", "casamento"):
        pages = {p["id"]: p for p in default_template(key)["pages"]}
        contact = {el["id"]: el for el in pages["contato"]["elements"]}
        assert pages["contato"]["background"] == f"canva/{key}/pagina5_sem_texto.jpg"
        assert contact["contato-telefone"]["text"] == "+55 (62) 9 9971-9013"
        assert contact["contato-instagram"]["text"] == "@l.m.eventos"
        assert contact["contato-endereco"]["text"].count("\n") == 2
        assert contact["contato-telefone"]["letter_spacing"] > 1  # o Canva espaça as letras do contato
        assert pages["missao"]["elements"][0]["text"].startswith("Nossa missão")
    ctx = build_pdf_context({"mode": "corporativo", "inputs": {}, "lines": [], "costs": [], "total": 10}, {"name": "Lu"},
                            SETTINGS)
    trace = []
    render_pdf(ctx, trace=trace)
    assert "+55 (62) 9 9971-9013" in trace and "Nossa missão é dar vida ao" in trace
    # Primeira linha da missão do corporativo na mesma linha de base do Canva (467,7)
    from sales.services.proposal_pdf import layout_text
    mission = default_template("corporativo")["pages"][1]["elements"][0]
    first = layout_text(mission, mission["text"])[0]
    assert first["text"] == "Nossa missão é dar vida ao" and abs(first["base"] - 467.7) < 0.05


def test_long_item_lists_shrink_to_fit_the_frame():
    from sales.services.proposal_defaults import default_template
    from sales.services.proposal_pdf import layout_items
    page = next(p for p in default_template("estrutura")["pages"] if p["id"] == "orcamento")
    items = next(el for el in page["elements"] if el["type"] == "items")
    rows = layout_items(items, [{"title": "Estrutura", "items": [f"0{i} Torre Q30" for i in range(40)]}])
    assert rows[0]["size"] < items["title_size"] and rows[-1]["base"] <= items["y"] + items["h"]
    rows = layout_items(items, [{"title": "Som", "items": ["01 Som"]}])
    assert rows[0]["size"] == items["title_size"] and rows[1]["size"] == items["item_size"]


def test_item_prices_hidden_by_default():
    ctx = build_pdf_context(social_proposal(), {"name": "Ana"}, SETTINGS)
    assert not any("R$" in item for block in ctx["blocks"] for item in block["items"])
    assert ctx["price_summary"] == []


def test_item_prices_shown_with_overrides_and_summary():
    line = {"code": "q30_torre_5m", "name": "Torre Q30 5 m", "block": "estrutura", "qty": 4, "unit": "peça",
            "unit_price": 90.0, "subtotal": 360.0, "price_overridden": True}
    single = {"code": "som_ate_150", "name": "Som até 150", "block": "som", "qty": 1, "unit": "sistema",
              "unit_price": 1300.0, "subtotal": 1300.0}
    ctx = build_pdf_context({"mode": "corporativo", "inputs": {"show_item_prices": True}, "lines": [line, single],
                             "costs": [{"code": "frete", "subtotal": 200}], "items_total": 1660, "costs_total": 200,
                             "with_invoice": True, "invoice_value": 279, "total": 2139}, {"name": "Lu"}, SETTINGS)
    items = [i for b in ctx["blocks"] for i in b["items"]]
    assert "04 Torre Q30 5 mts: R$ 90,00 cada = R$ 360,00" in items
    assert "01 Som até 150: R$ 1.300,00" in items
    assert ctx["price_summary"] == ["Itens: R$ 1.660,00", "Serviços e operação: R$ 200,00", "Nota fiscal: R$ 279,00"]
    trace = []
    render_pdf(ctx, trace=trace)
    assert "CUSTO TOTAL: R$ 2.139,00" in trace and "VALORES" in trace


def test_item_prices_porta_multiplies_weeks():
    line = {"code": "q30_torre_5m", "name": "Torre Q30 5 m", "block": "estrutura", "qty": 2, "unit": "peça",
            "unit_price": 75.0, "subtotal": 300.0}
    ctx = build_pdf_context({"mode": "porta", "periods": 2, "inputs": {"show_item_prices": True}, "lines": [line],
                             "costs": [], "items_total": 300, "total": 300}, {"name": "Lu"}, SETTINGS)
    assert ctx["blocks"][0]["items"] == ["02 Torre Q30 5 mts: R$ 75,00 cada x 2 semanas = R$ 300,00"]


def test_meters_show_as_mts():
    """Item cobrado por metro e medida em metros no nome saem como "mts"; m², mm e nomes sem medida ficam."""
    lines = [
        {"code": "palco_passa_cabo", "name": "Passa-cabo", "block": "palco", "qty": 10, "unit": "metro"},
        {"code": "cabo", "name": "Cabo XLR 10m", "block": "outros", "qty": 2, "unit": "unidade"},
        {"code": "talha", "name": "Talha 2,5 m", "block": "outros", "qty": 1, "unit": "unidade"},
        {"code": "led", "name": "Painel de LED P3.9 mm", "block": "video", "qty": 6, "unit": "m²"},
        {"code": "metro_x", "name": "Moving head 230W", "block": "luz", "qty": 2, "unit": "unidade"},
    ]
    ctx = build_pdf_context({"mode": "corporativo", "lines": lines, "costs": [], "total": 0}, {"name": "Lu"}, SETTINGS)
    items = [i for b in ctx["blocks"] for i in b["items"]]
    assert "10 mts Passa-cabo" in items
    assert "02 Cabo XLR 10 mts" in items
    assert "01 Talha 2,5 mts" in items
    assert "06 m² Painel de LED P3.9 mm" in items
    assert "02 Moving head 230W" in items
    assert not any(" m " in f"{i} " or i.endswith(" m") for i in items)
    # Metro quebrado e preço por metro
    ctx = build_pdf_context({"mode": "corporativo", "inputs": {"show_item_prices": True}, "costs": [], "total": 225,
                             "lines": [{"code": "palco_passa_cabo", "name": "Passa-cabo", "block": "palco", "qty": 7.5,
                                        "unit": "metro", "unit_price": 30.0, "subtotal": 225.0}]},
                            {"name": "Lu"}, SETTINGS)
    assert ctx["blocks"][0]["items"] == ["7,5 mts Passa-cabo: R$ 30,00 o metro = R$ 225,00"]


# --- API -------------------------------------------------------------------------------------

@pytest.fixture
def lead_with_chat():
    customer = Customer(name="Ana", phone="5562988887777", customer_state_now=domain.QUALIFIED, product="social").save()
    conversation = ConversationModel(customer=customer).save()
    return customer, conversation


def _save_social(client, customer):
    inputs = {"event_date": "2026-11-21", "guests": 100, "dance_floor": False, "margin": 0.2, "with_invoice": False}
    resp = client.post("/api/v1/sales/proposals/", {"customer_id": str(customer.id), "mode": "social", "inputs": inputs},
                       format="json")
    assert resp.status_code == 201, resp.data
    return resp.data


@pytest.mark.django_db
def test_send_whatsapp_sends_pdf_moves_card_and_records_timeline(api_client, lead_with_chat, zapi_outbox):
    customer, conversation = lead_with_chat
    proposal = _save_social(api_client, customer)
    resp = api_client.post(f"/api/v1/sales/proposals/{proposal['id']}/send-whatsapp/")
    assert resp.status_code == 200, resp.data
    assert resp.data["status"] == "enviada" and "/pdf/Proposta_LM_Ana_v1.pdf?t=" in resp.data["pdf_url"]

    doc = [m for m in zapi_outbox if "document" in m][0]
    assert doc["phone"] == customer.phone and doc["file_name"].endswith(".pdf")
    assert base64.b64decode(doc["document"].split(",", 1)[1]).startswith(b"%PDF")
    assert "R$ 1.560,00" in doc["caption"]

    customer.reload()
    assert customer.customer_state_now == domain.PROPOSAL_SENT and customer.quoted_amount == 1560.0
    log = ServiceLog.objects(customer=customer, action_type="PROPOSAL_SENT").first()
    assert "WhatsApp" in log.description
    message = MessageModel.objects(conversation=conversation, message_type="file").first()
    assert message.direction == "OUTGOING" and message.media_url == resp.data["pdf_url"]


@pytest.mark.django_db
def test_send_whatsapp_failure_keeps_proposal_unsent(api_client, lead_with_chat, monkeypatch):
    from gateway.adapters.zapi_adapter import ZAPIClient
    customer, _ = lead_with_chat
    proposal = _save_social(api_client, customer)

    def boom(self, **kwargs):
        raise ConnectionError("Z-API fora do ar")

    monkeypatch.setattr(ZAPIClient, "send_document", boom)
    resp = api_client.post(f"/api/v1/sales/proposals/{proposal['id']}/send-whatsapp/")
    assert resp.status_code == 400 and "WhatsApp" in resp.data["detail"]
    customer.reload()
    assert customer.customer_state_now == domain.QUALIFIED


@pytest.mark.django_db
def test_pdf_endpoint_requires_login_or_signed_link(api_client, lead_with_chat):
    from rest_framework.test import APIClient
    from sales.services.proposal_service import signed_pdf_url
    customer, _ = lead_with_chat
    proposal = _save_social(api_client, customer)
    url = f"/api/v1/sales/proposals/{proposal['id']}/pdf/"

    resp = api_client.get(url)
    assert resp.status_code == 200 and resp["Content-Type"] == "application/pdf"
    assert resp.content.startswith(b"%PDF")

    anonymous = APIClient()
    assert anonymous.get(url).status_code == 401
    assert anonymous.get(url, {"t": "forjado"}).status_code == 401
    assert anonymous.get(signed_pdf_url(proposal["id"])).status_code == 200


@pytest.mark.django_db
def test_pdf_uses_configurable_payment_texts(api_client, lead_with_chat):
    cfg = LmSettings.get()
    cfg.payment_terms_text = "Pagamento em duas vezes."
    cfg.save()
    from sales.services.proposal_service import ProposalService, _proposal
    customer, _ = lead_with_chat
    proposal = _proposal(_save_social(api_client, customer)["id"])
    ctx = build_pdf_context(proposal.to_dict(), customer.to_dict(), LmSettings.get().to_dict())
    assert ctx["payment"][0] == "Pagamento em duas vezes." and ctx["payment"][1] == "Sinal: a combinar."
    content, name = ProposalService().pdf(str(proposal.id))
    assert content.startswith(b"%PDF") and name.startswith("Proposta_LM_Ana")


@pytest.mark.django_db
def test_pdf_dates_are_brasilia_days(monkeypatch):
    """O banco guarda UTC: 01/12 às 01h UTC ainda é 30/11 em Brasília (capa, emissão e validade)."""
    from sales.models import Proposal
    from sales.services import proposal_service
    from sales.services.proposal_service import ProposalService
    customer = Customer(name="Noite", phone="5562900000099").save()
    proposal = Proposal(customer=customer, mode="corporativo", inputs={"event_date": "2027-01-10"}, total=100,
                        sent_at=datetime(2026, 12, 1, 1, 0), valid_until=datetime(2026, 12, 6, 1, 0)).save()
    seen = {}
    monkeypatch.setattr(proposal_service, "render_pdf", lambda ctx, *args, **kwargs: seen.update(ctx) or b"%PDF")
    ProposalService().render_pdf(proposal)
    assert seen["cover_date"] == "30 DE NOVEMBRO" and seen["issued_day"] == "30/11/2026"
    assert seen["validity"].endswith("até 05/12/2026.")
    assert seen["header"][0] == "Data do evento: 10/01/2027"
