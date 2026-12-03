"""Linha nova pelo dropdown do Estoque: nasce com o item ou o kit, aparece em /inventory/lines/ e no
catálogo, não duplica por acento/caixa e sai no bloco "Extra" do PDF."""
from io import StringIO

import pytest
from django.core.management import call_command

from inventory.models import LINES, InventoryItem

URL = "/api/v1/inventory"


@pytest.fixture
def stock():
    call_command("seed_inventory", stdout=StringIO())
    InventoryItem.objects(code="som_caixa_ativa").update(set__qty_total=10)


@pytest.mark.django_db
def test_new_line_is_created_with_the_item_and_listed(porta_api, stock):
    assert porta_api.get(f"{URL}/lines/").data == list(LINES)
    resp = porta_api.post(f"{URL}/items/", {"name": "Mesa bistrô", "line": "  Mobiliário   de  festa ",
                                            "qty_total": 12}, format="json")
    assert resp.status_code == 201, resp.data
    assert resp.data["line"] == "Mobiliário de festa" and resp.data["code"] == "mobiliario_de_festa_mesa_bistro"
    assert porta_api.get(f"{URL}/lines/").data == [*LINES, "Mobiliário de festa"]
    assert "Mobiliário de festa" in porta_api.get("/api/v1/sales/catalog/").data["lines"]
    rows = porta_api.get(f"{URL}/items/", {"line": "Mobiliário de festa"}).data
    assert [r["name"] for r in rows] == ["Mesa bistrô"]


@pytest.mark.django_db
def test_same_line_with_other_accent_or_case_is_reused(porta_api, stock):
    som = porta_api.post(f"{URL}/items/", {"name": "Caixa extra", "line": "som"}, format="json")
    assert som.status_code == 201 and som.data["line"] == "Som"
    ilum = porta_api.post(f"{URL}/items/", {"name": "Strobo", "line": "ILUMINACAO"}, format="json")
    assert ilum.data["line"] == "Iluminação"
    porta_api.post(f"{URL}/items/", {"name": "Puff", "line": "Mobiliário"}, format="json")
    again = porta_api.post(f"{URL}/items/", {"name": "Banqueta", "line": "mobiliario"}, format="json")
    assert again.data["line"] == "Mobiliário"
    assert porta_api.get(f"{URL}/lines/").data.count("Mobiliário") == 1


@pytest.mark.django_db
def test_invalid_line_is_refused(porta_api, stock):
    for line in (None, "", "   ", 12, "x" * 41):
        resp = porta_api.post(f"{URL}/items/", {"name": "Item", "line": line}, format="json")
        assert resp.status_code == 400, line
    item = InventoryItem.objects.get(code="q30_torre_5m")
    assert porta_api.patch(f"{URL}/items/{item.id}/", {"line": " "}, format="json").status_code == 400
    assert InventoryItem.objects.get(code="q30_torre_5m").line == "Q30"


@pytest.mark.django_db
def test_edit_moves_item_to_new_line_and_empty_line_disappears(porta_api, stock):
    created = porta_api.post(f"{URL}/items/", {"name": "Tapete", "line": "Decoração"}, format="json").data
    moved = porta_api.patch(f"{URL}/items/{created['id']}/", {"line": "Cenografia"}, format="json")
    assert moved.status_code == 200 and moved.data["line"] == "Cenografia"
    lines = porta_api.get(f"{URL}/lines/").data
    assert "Cenografia" in lines and "Decoração" not in lines
    # Removido (inativo) sai da lista; restaurado volta
    assert porta_api.delete(f"{URL}/items/{created['id']}/").status_code == 204
    assert "Cenografia" not in porta_api.get(f"{URL}/lines/").data
    porta_api.patch(f"{URL}/items/{created['id']}/", {"active": True}, format="json")
    assert "Cenografia" in porta_api.get(f"{URL}/lines/").data


@pytest.mark.django_db
def test_kit_can_use_a_new_line(porta_api, stock):
    resp = porta_api.post(f"{URL}/kits/", {"name": "Kit lounge", "line": "Lounge",
                                           "pieces": [{"code": "som_caixa_ativa", "qty": 1}]}, format="json")
    assert resp.status_code == 201, resp.data
    assert resp.data["line"] == "Lounge" and "Lounge" in porta_api.get(f"{URL}/lines/").data
    edited = porta_api.patch(f"{URL}/kits/{resp.data['id']}/", {"line": "som"}, format="json")
    assert edited.status_code == 200 and edited.data["line"] == "Som"


@pytest.mark.django_db
def test_item_of_new_line_goes_to_the_extra_block_of_the_pdf(api_client, stock):
    item = api_client.post(f"{URL}/items/", {"name": "Mesa bistrô", "line": "Mobiliário", "qty_total": 12,
                                             "sale_price": 40}, format="json").data
    inputs = {"event_date": "2026-11-20", "items": [{"code": item["code"], "qty": 3}]}
    preview = api_client.post("/api/v1/sales/proposals/calculate/", {"mode": "produto_unico", "inputs": inputs},
                              format="json").data
    line = next(l for l in preview["lines"] if l["code"] == item["code"])
    assert line["subtotal"] == 120 and line["block"] == "outros"

    from sales.services.proposal_pdf import build_pdf_context
    context = build_pdf_context({"mode": "produto_unico", "lines": preview["lines"], "costs": [], "inputs": inputs,
                                 "total": 120}, {"name": "Cliente"}, {})
    extra = next(b for b in context["blocks"] if b["title"] == "Extra")
    assert any("Mesa bistrô" in text for text in extra["items"])
