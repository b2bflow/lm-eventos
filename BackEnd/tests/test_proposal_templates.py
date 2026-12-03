"""Editor de modelos do PDF da proposta (Configurações > Modelos de proposta)."""
import copy
from datetime import datetime
from io import BytesIO

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from PIL import Image

from crm.models.custumer_model import Customer
from sales.models import Proposal, ProposalTemplate
from sales.services.proposal_defaults import ELEMENT_DEFAULTS, COMMON_DEFAULTS, default_template
from sales.services.proposal_pdf import build_pdf_context, fill_text, layout_text, render_pdf

SETTINGS = {"proposal_validity_days": 5, "payment_terms_text": "Forma de pagamento: PIX.",
            "down_payment_text": "Sinal de 50%.", "cancellation_text": "Cancelamento: ver contrato."}
BASE = "/api/v1/sales/proposal-templates/"


def _image_file(name="foto.jpg", fmt="JPEG", mode="RGB", size=(40, 30)):
    buffer = BytesIO()
    Image.new(mode, size, (200, 100, 50, 128) if mode == "RGBA" else (200, 100, 50)).save(buffer, fmt)
    return SimpleUploadedFile(name, buffer.getvalue(), content_type=f"image/{fmt.lower()}")


def _text(**fields):
    return {"id": "t1", "type": "text", **COMMON_DEFAULTS, **ELEMENT_DEFAULTS["text"], **fields}


def _corporate_context(**customer):
    proposal = {"mode": "corporativo", "inputs": {"event_date": "2026-07-23", "venue": "Melt"},
                "lines": [{"code": "som_mesa_digital", "name": "Mesa de canais digital", "block": "som", "qty": 1,
                           "unit": "unidade"}], "costs": [], "total": 900, "discount": 0}
    return build_pdf_context(proposal, {"name": "Leandro", **customer}, SETTINGS, issued_at=datetime(2026, 10, 22),
                             valid_until=datetime(2026, 10, 27))


# --- Campos e desenho --------------------------------------------------------------------------

def test_fields_follow_the_calculator():
    ctx = _corporate_context(company="Aurora")
    fields = ctx["fields"]
    assert fields["cliente"] == "Leandro" and fields["empresa"] == "Aurora" and fields["local"] == "Melt"
    assert fields["data_evento"] == "23/07/2026" and fields["total"] == "R$ 900,00"
    assert fields["rotulo_total"] == "CUSTO TOTAL" and fields["data_capa"] == "22 DE OUTUBRO"
    assert fields["data_capa_completa"] == "22/OUTUBRO/2026" and fields["data_validade"] == "27/10/2026"
    assert fields["pagamento"] == "Forma de pagamento: PIX. · Sinal de 50%."
    assert fields["desconto"] == "" and fields["aviso_nota_fiscal"] == "Valor sem nota fiscal."
    assert "Nossa missão" in fields["missao"]


def test_line_with_only_empty_fields_disappears():
    fields = {"desconto": "", "total": "R$ 10,00", "local": "a definir"}
    text = "Total: {total}\nDesconto: {desconto}\nLocal: {local}\nTexto {desconhecido}"
    assert fill_text(text, fields) == "Total: R$ 10,00\nLocal: a definir\nTexto {desconhecido}"


def test_text_layer_wraps_shrinks_and_aligns():
    long = "Palavra " * 40
    lines = layout_text(_text(x=100, y=50, w=300, h=60, size=30, line_height=1.2), long)
    assert lines[0]["size"] < 30 and all(line["x"] >= 100 - 0.01 for line in lines)
    bottom = lines[-1]["base"] - lines[0]["base"] + lines[0]["size"] * 1.2
    assert bottom <= 60 + 0.5
    # Sem "diminuir para caber" o tamanho fica e o texto passa da caixa
    assert layout_text(_text(w=300, h=60, size=30, fit=False), long)[0]["size"] == 30
    # Sem quebra: cada linha larga demais encolhe sozinha
    one, two = layout_text(_text(w=200, h=200, size=20, wrap=False), "curta\n" + "longa " * 20)
    assert one["size"] == 20 and two["size"] < 20
    left = layout_text(_text(x=10, w=500, h=100, align="left"), "Oi")[0]
    right = layout_text(_text(x=10, w=500, h=100, align="right"), "Oi")[0]
    assert left["x"] == 10 and right["x"] > 400


def test_saved_template_changes_the_pdf_and_respects_variants():
    template = default_template("corporativo")
    price = next(p for p in template["pages"] if p["id"] == "orcamento")
    total = next(el for el in price["elements"] if el["id"] == "orcamento-total")
    total["text"] = "VALOR: {total}"
    price["elements"].append(_text(id="so-casamento", text="Só no casamento", show_in=["casamento"]))
    price["elements"].append({"id": "logo", "type": "image", **COMMON_DEFAULTS, **ELEMENT_DEFAULTS["image"],
                              "asset": "canva/corporativo/pagina1.jpg", "x": 10, "y": 10, "w": 50, "h": 80})
    price["elements"].append({"id": "faixa", "type": "shape", **COMMON_DEFAULTS, **ELEMENT_DEFAULTS["shape"],
                              "radius": 10, "stroke": "#FFFFFF", "stroke_width": 2, "opacity": 0.5})
    template["pages"].insert(0, {"id": "extra", "name": "Escondida", "background": None, "background_color": "#000000",
                                 "show_in": [], "hidden": True, "elements": []})
    trace = []
    data = render_pdf(_corporate_context(), template, trace=trace, compress=False)
    assert "VALOR: R$ 900,00" in trace and "Só no casamento" not in trace
    assert not any(text.startswith("CUSTO TOTAL") for text in trace)
    assert data.count(b"/Type /Page\n") + data.count(b"/Type /Page ") == 5  # a página escondida não sai


# --- API ----------------------------------------------------------------------------------------

@pytest.mark.django_db
def test_only_admin_uses_the_editor(sdr_api, anon_api):
    assert sdr_api.get(BASE).status_code == 403
    assert sdr_api.post(f"{BASE}preview/", {}, format="json").status_code == 403
    assert anon_api.get(BASE).status_code == 401


@pytest.mark.django_db
def test_list_get_save_and_reset_builtin_template(api_client):
    listing = api_client.get(BASE).data
    keys = [t["key"] for t in listing["templates"]]
    assert keys == ["estrutura", "corporativo", "casamento"]
    assert listing["modes"] == {"porta": "estrutura", "produto_unico": "estrutura", "corporativo": "corporativo",
                                "social": "casamento", "show": "estrutura"}
    assert all(t["thumbnail"].startswith("/api/v1/sales/proposal-assets/?ref=") for t in listing["templates"])

    info = api_client.get(f"{BASE}corporativo/").data
    assert info["customized"] is False and info["updated_at"] is None and info["modes"] == ["corporativo"]
    template = info["template"]
    assert all(url for url in info["assets"].values())
    template["pages"][0]["elements"][0]["color"] = "#ff0000"
    saved = api_client.put(f"{BASE}corporativo/", {"template": template, "base_updated_at": None}, format="json")
    assert saved.status_code == 200, saved.data
    assert saved.data["customized"] is True and saved.data["template"]["pages"][0]["elements"][0]["color"] == "#FF0000"

    # Quem abriu antes da gravação não sobrescreve
    stale = api_client.put(f"{BASE}corporativo/", {"template": template, "base_updated_at": None}, format="json")
    assert stale.status_code == 409
    again = api_client.put(f"{BASE}corporativo/", {"template": template, "base_updated_at": saved.data["updated_at"]},
                           format="json")
    assert again.status_code == 200

    versions = api_client.get(f"{BASE}corporativo/versions/").data["versions"]
    assert len(versions) == 1 and versions[0]["reason"] == "Edição"

    reset = api_client.delete(f"{BASE}corporativo/")
    assert reset.status_code == 200 and reset.data["customized"] is False
    assert reset.data["template"]["pages"][0]["elements"][0]["color"] == "#D3986B"
    versions = api_client.get(f"{BASE}corporativo/versions/").data["versions"]
    assert versions[0]["reason"] == "Antes de restaurar o padrão"
    restored = api_client.post(f"{BASE}corporativo/versions/{versions[0]['id']}/restore/")
    assert restored.status_code == 200 and restored.data["template"]["pages"][0]["elements"][0]["color"] == "#FF0000"


@pytest.mark.django_db
def test_custom_template_mapped_to_a_mode_is_used_by_the_proposal_pdf(api_client):
    created = api_client.post(BASE, {"name": "Formatura", "copy_from": "casamento"}, format="json")
    assert created.status_code == 201
    key = created.data["template"]["key"]
    assert key.startswith("m-") and created.data["template"]["name"] == "Formatura"
    template = created.data["template"]
    price = next(p for p in template["pages"] if p["id"] == "orcamento")
    next(el for el in price["elements"] if el["id"] == "orcamento-total")["text"] = "FORMATURA {total}"
    assert api_client.put(f"{BASE}{key}/", {"template": template}, format="json").status_code == 200

    mapped = api_client.put(f"{BASE}modes/", {"social": key}, format="json")
    assert mapped.status_code == 200 and mapped.data["modes"]["social"] == key
    assert api_client.put(f"{BASE}modes/", {"social": "m-000000000000000000000000"}, format="json").status_code == 400

    from sales.services import proposal_service
    customer = Customer(name="Bia", phone="5562911112222").save()
    proposal = Proposal(customer=customer, mode="social", inputs={"event_date": "2027-01-10"}, total=500).save()
    trace = []
    original = proposal_service.render_pdf
    proposal_service.render_pdf = lambda ctx, template=None, **kw: original(ctx, template, trace=trace, **kw)
    try:
        proposal_service.ProposalService().render_pdf(proposal)
    finally:
        proposal_service.render_pdf = original
    assert "FORMATURA R$ 500,00" in trace

    renamed = api_client.patch(f"{BASE}{key}/", {"name": "Formatura 2027"}, format="json")
    assert renamed.status_code == 200 and renamed.data["template"]["name"] == "Formatura 2027"
    deleted = api_client.delete(f"{BASE}{key}/")
    assert deleted.status_code == 200 and deleted.data == {"deleted": True}
    assert api_client.get(BASE).data["modes"]["social"] == "casamento"  # volta ao padrão
    assert api_client.get(f"{BASE}{key}/").status_code == 404


@pytest.mark.django_db
def test_invalid_templates_are_refused(api_client):
    template = default_template("estrutura")
    bad_color = copy.deepcopy(template)
    bad_color["pages"][0]["elements"][0]["color"] = "vermelho"
    assert api_client.put(f"{BASE}estrutura/", {"template": bad_color}, format="json").status_code == 400
    missing_image = copy.deepcopy(template)
    missing_image["pages"][0]["background"] = "64b7f0000000000000000000"
    response = api_client.put(f"{BASE}estrutura/", {"template": missing_image}, format="json")
    assert response.status_code == 400 and "imagem" in response.data["detail"]
    traversal = copy.deepcopy(template)
    traversal["pages"][0]["background"] = "canva/../../settings.py"
    assert api_client.put(f"{BASE}estrutura/", {"template": traversal}, format="json").status_code == 400
    unknown = copy.deepcopy(template)
    unknown["pages"][0]["elements"].append({"type": "video"})
    assert api_client.put(f"{BASE}estrutura/", {"template": unknown}, format="json").status_code == 400
    assert api_client.put(f"{BASE}estrutura/", {"template": {"pages": []}}, format="json").status_code == 400
    # Números fora dos limites são ajustados, campos desconhecidos saem
    odd = copy.deepcopy(template)
    odd["pages"][0]["elements"][0].update({"size": 9999, "opacity": 3, "script": "<x>", "font": "Comic Sans"})
    saved = api_client.put(f"{BASE}estrutura/", {"template": odd}, format="json").data["template"]
    el = saved["pages"][0]["elements"][0]
    assert el["size"] == 400 and el["opacity"] == 1 and "script" not in el and el["font"] == "Montserrat"
    assert ProposalTemplate.objects(key="estrutura").count() == 1


@pytest.mark.django_db
def test_upload_image_and_signed_link(api_client, anon_api, sdr_api, tmp_path, monkeypatch):
    from sales.services import proposal_templates
    monkeypatch.setattr(proposal_templates, "ASSET_CACHE", tmp_path)
    assert sdr_api.post("/api/v1/sales/proposal-assets/", {"file": _image_file()}, format="multipart").status_code == 403
    jpg = api_client.post("/api/v1/sales/proposal-assets/", {"file": _image_file()}, format="multipart")
    assert jpg.status_code == 201 and jpg.data["width"] == 40 and jpg.data["height"] == 30
    png = api_client.post("/api/v1/sales/proposal-assets/", {"file": _image_file("logo.png", "PNG", "RGBA")},
                          format="multipart")
    assert png.status_code == 201
    not_image = SimpleUploadedFile("nota.txt", b"texto", content_type="text/plain")
    assert api_client.post("/api/v1/sales/proposal-assets/", {"file": not_image}, format="multipart").status_code == 400

    # Link assinado abre sem login; sem assinatura, não
    image = anon_api.get(jpg.data["url"])
    assert image.status_code == 200 and image["Content-Type"] == "image/jpeg" and image.content[:2] == b"\xff\xd8"
    assert anon_api.get(png.data["url"])["Content-Type"] == "image/png"
    assert anon_api.get(f"/api/v1/sales/proposal-assets/?ref={jpg.data['ref']}&t=forjado").status_code == 401
    assert anon_api.get("/api/v1/sales/proposal-assets/").status_code == 403
    listing = api_client.get("/api/v1/sales/proposal-assets/").data
    assert [a["ref"] for a in listing["uploaded"]] == [png.data["ref"], jpg.data["ref"]]
    assert any(a["ref"] == "canva/corporativo/pagina1.jpg" for a in listing["builtin"])

    # A imagem enviada entra no PDF (JPEG embutido como veio, PNG com transparência)
    template = default_template("corporativo")
    template["pages"][0]["background"] = jpg.data["ref"]
    template["pages"][0]["elements"].append({"id": "logo", "type": "image", **COMMON_DEFAULTS,
                                             **ELEMENT_DEFAULTS["image"], "asset": png.data["ref"], "fit": "contain"})
    assert api_client.put(f"{BASE}corporativo/", {"template": template}, format="json").status_code == 200
    preview = api_client.post(f"{BASE}preview/", {"template": template, "variant": "corporativo"}, format="json")
    assert preview.status_code == 200 and preview["Content-Type"] == "application/pdf"
    assert preview.content.startswith(b"%PDF") and b"/SMask" in preview.content


@pytest.mark.django_db
def test_meta_sample_and_preview_with_a_real_proposal(api_client):
    meta = api_client.get(f"{BASE}meta/").data
    assert {"key": "cliente", "label": "Nome do cliente", "group": "Cliente"} in meta["fields"]
    assert next(f for f in meta["fonts"] if f["key"] == "Montserrat")["ascent"] == pytest.approx(0.968)
    assert [v["key"] for v in meta["variants"]] == ["porta", "produto_unico", "corporativo", "casamento",
                                                     "social_outros", "show"]

    sample = api_client.get(f"{BASE}sample/", {"variant": "casamento"}).data
    assert sample["variant"] == "casamento" and sample["fields"]["rotulo_total"] == "INVESTIMENTO"
    assert sample["blocks"] and sample["fields"]["cliente"]

    customer = Customer(name="Carla", phone="5562933334444", celebration_type="Aniversário").save()
    proposal = Proposal(customer=customer, mode="social", inputs={"event_date": "2027-02-10"}, total=777).save()
    listed = api_client.get(f"{BASE}sample/", {"proposals": 1}).data["proposals"]
    assert listed[0]["id"] == str(proposal.id) and listed[0]["variant"] == "social_outros"
    real = api_client.get(f"{BASE}sample/", {"proposal": str(proposal.id)}).data
    assert real["fields"]["cliente"] == "Carla" and real["fields"]["total"] == "R$ 777,00"
    assert api_client.get(f"{BASE}sample/", {"proposal": "x"}).status_code == 404

    template = default_template("casamento")
    preview = api_client.post(f"{BASE}preview/", {"template": template, "proposal_id": str(proposal.id)}, format="json")
    assert preview.status_code == 200 and preview.content.startswith(b"%PDF")


# --- Forma de pagamento em duas linhas e cabeçalho que sobe ---------------------------------------

def _price_layer(key: str, element_id: str) -> dict:
    price = next(p for p in default_template(key)["pages"] if p["id"] == "orcamento")
    return next(el for el in price["elements"] if el["id"] == element_id)


def test_long_payment_goes_to_two_smaller_lines():
    layer = _price_layer("estrutura", "orcamento-pagamento")
    short = layout_text(layer, "Forma de pagamento: PIX. · Sinal de 50%.")
    assert [line["text"] for line in short] == ["Forma de pagamento: PIX. · Sinal de 50%."]
    parts = ["Pagamento em três vezes no cartão ou à vista no PIX com desconto",
             "Sinal de 30% na assinatura do contrato"]
    long = layout_text(layer, " · ".join(parts))
    assert [line["text"] for line in long] == parts  # uma linha ficaria pequena demais: duas linhas menores
    assert all(line["size"] <= layer["size"] * 0.65 + 1e-6 for line in long)
    assert layer["y"] < long[0]["base"] < long[1]["base"] < layer["y"] + layer["h"]


def test_header_grows_up_only_with_more_lines_than_the_box():
    layer = _price_layer("corporativo", "orcamento-cabecalho")
    three = layout_text(layer, "Data do evento: 10/04/2027\nLocal: Clube\nHorário: 20h")
    five = layout_text(layer, "Data do evento: 10/04/2027\nLocal: Clube\nHorário: 20h\nTraje: esporte fino\nObs.")
    assert three[0]["base"] == pytest.approx(67.2) and three[-1]["base"] == pytest.approx(67.2 + 2 * 34.5)
    assert five[-1]["base"] == pytest.approx(three[-1]["base"])  # a última fica no lugar (logo embaixo)
    assert five[0]["base"] - 0.968 * five[0]["size"] == pytest.approx(16)  # sobe até o alto da página
    assert five[0]["size"] < layer["size"]


def test_clean_template_keeps_grow_and_split():
    from sales.services.proposal_templates import clean_template
    cleaned = clean_template(default_template("corporativo"))
    price = next(p for p in cleaned["pages"] if p["id"] == "orcamento")
    header = next(el for el in price["elements"] if el["id"] == "orcamento-cabecalho")
    payment = next(el for el in price["elements"] if el["id"] == "orcamento-pagamento")
    assert header["grow"] == pytest.approx(27.0) and payment["split"] is True
    header["grow"], payment["split"] = -5, "sim"
    again = clean_template(cleaned)
    price = next(p for p in again["pages"] if p["id"] == "orcamento")
    assert next(el for el in price["elements"] if el["id"] == "orcamento-cabecalho")["grow"] == 0
    assert next(el for el in price["elements"] if el["id"] == "orcamento-pagamento")["split"] is False
