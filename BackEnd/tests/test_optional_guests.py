"""Corporativo e social sem número de pessoas: a calculadora trocou o campo de pessoas pelo horário do evento
(opcional). O sistema de som é a faixa escolhida (`sound_system`), e as travas de público seguem essa faixa."""
from datetime import datetime
from io import StringIO

import pytest
from django.core.management import call_command

from crm import domain
from crm.models.custumer_model import Customer
from sales.catalog import SOCIAL_BASIC_PACKAGE, merge_price_table
from sales.services.proposal_pdf import build_pdf_context
from sales.services.quote_calculator import (
    NO_SOUND_WARNING, CorporateInput, SocialInput, calculate_corporativo, calculate_social,
)

TABLE = merge_price_table(None)
SOUND_TIERS = {code for _, code in TABLE["sound_tiers"]}


def codes(result):
    return {line["code"] for line in result.lines}


def lock_codes(result):
    return {r["code"] for r in result.lock_reasons}


@pytest.mark.parametrize("calculate,data_cls", [(calculate_corporativo, CorporateInput), (calculate_social, SocialInput)])
def test_quote_without_people(calculate, data_cls):
    result = calculate(data_cls(sound_enabled=False, stage_m2=12, with_invoice=False), TABLE)
    assert codes(result) == {"palco_forrado"} and result.total > 0
    assert not result.lock_reasons and NO_SOUND_WARNING not in result.warnings


def test_sound_without_a_chosen_system_adds_none_and_warns():
    result = calculate_corporativo(CorporateInput(extra_mics=2, dance_floor=True), TABLE)
    assert not codes(result) & SOUND_TIERS and "som_sub_duplo" not in codes(result)
    assert "som_mic_sem_fio" in codes(result)
    assert NO_SOUND_WARNING in result.warnings


def test_explicitly_no_sound_system_does_not_warn():
    result = calculate_corporativo(CorporateInput(sound_system="nenhum", digital_mixer=1), TABLE)
    assert codes(result) == {"som_mesa_digital"} and NO_SOUND_WARNING not in result.warnings


def test_chosen_sound_system():
    small = calculate_social(SocialInput(sound_system="som_ate_150", dance_floor=True), TABLE)
    assert {"som_ate_150", "som_sub_duplo"} <= codes(small)  # faixa até 200 com pista leva o sub duplo
    mid = calculate_social(SocialInput(sound_system="som_150_200", band="voz_violao", dance_floor=False), TABLE)
    assert {"som_150_200", "som_sub_duplo"} <= codes(mid)
    big = calculate_corporativo(CorporateInput(sound_system="som_200_500", dance_floor=True), TABLE)
    assert "som_200_500" in codes(big) and "som_sub_duplo" not in codes(big)
    assert NO_SOUND_WARNING not in big.warnings


def test_chosen_system_is_ignored_with_sound_off():
    result = calculate_corporativo(CorporateInput(sound_system="som_acima_1500", sound_enabled=False), TABLE)
    assert not codes(result) and not result.lock_reasons


def test_audience_locks_follow_the_chosen_tier():
    """Sem número de pessoas, a faixa diz o público: social acima de 200 vira reunião com a Erica e acima
    de 1.500 exige visita técnica, como era com o número de pessoas."""
    assert "reuniao_erica" not in lock_codes(calculate_social(SocialInput(sound_system="som_150_200"), TABLE))
    social = calculate_social(SocialInput(sound_system="som_200_500", dance_floor=False), TABLE)
    assert "Acima de 200 convidados" in [r["detail"] for r in social.lock_reasons if r["code"] == "reuniao_erica"]
    assert social.requires_meeting
    corp = calculate_corporativo(CorporateInput(sound_system="som_500_1500"), TABLE)
    assert "publico_acima_limite" not in lock_codes(corp)
    huge = calculate_corporativo(CorporateInput(sound_system="som_acima_1500"), TABLE)
    assert "publico_acima_limite" in lock_codes(huge) and huge.requires_technical_visit


def test_people_count_from_the_api_still_wins():
    result = calculate_corporativo(CorporateInput(guests=300, sound_system="som_ate_150"), TABLE)
    assert "som_200_500" in codes(result) and "som_ate_150" not in codes(result)
    assert "publico_acima_limite" in lock_codes(calculate_corporativo(CorporateInput(guests=1600, sound_enabled=False), TABLE))


def test_basic_package_brings_sound_up_to_150():
    result = calculate_social(SocialInput(**SOCIAL_BASIC_PACKAGE), TABLE)
    assert "som_ate_150" in codes(result) and NO_SOUND_WARNING not in result.warnings


@pytest.mark.parametrize("kwargs,message", [
    ({"sound_system": "som_inventado"}, "Sistema de som inválido"),
    ({"guests": -5}, "não pode ser negativo"),
    ({"guests": 10.5}, "precisa ser inteiro"),
])
def test_invalid_people_or_sound_system(kwargs, message):
    with pytest.raises(ValueError, match=message):
        calculate_corporativo(CorporateInput(**kwargs), TABLE)


def test_empty_guests_count_as_not_informed():
    assert calculate_social(SocialInput(guests=None, sound_enabled=False), TABLE).total == 0
    assert calculate_social(SocialInput(guests="", sound_enabled=False), TABLE).total == 0


@pytest.mark.parametrize("event_time,qualification,expected", [
    (" 19h às 23h ", {"horario_evento": "20h"}, "Horário: 19h às 23h"),  # o da calculadora ganha
    ("", {"horario_evento": "20h"}, "Horário: 20h"),  # sem ele, o que a IA coletou
    (None, {}, "Horário: a definir"),
])
def test_pdf_header_shows_the_event_time(event_time, qualification, expected):
    proposal = {"mode": "corporativo", "version": 1, "lines": [], "costs": [], "total": 100,
                "inputs": {"event_date": "2027-03-20", "event_time": event_time}}
    ctx = build_pdf_context(proposal, {"name": "Ana", "qualification": qualification}, {},
                            valid_until=datetime(2027, 3, 1), issued_at=datetime(2027, 2, 20))
    assert ctx["header"] == ["Data do evento: 20/03/2027", "Local: a definir", expected]


@pytest.fixture
def sdr_client(db):
    from rest_framework.test import APIClient
    from users.models.user_model import User
    client = APIClient()
    client.force_authenticate(User.objects.create_user(username="sdr", password="x", role="sdr"))
    return client


@pytest.mark.django_db
@pytest.mark.parametrize("mode", ["corporativo", "social"])
def test_calculate_save_and_pdf_without_people(sdr_client, mode):
    call_command("seed_inventory", stdout=StringIO())
    lead = Customer(name="Lucas", phone="5562988887777", customer_state_now=domain.QUALIFIED, product=mode).save()
    inputs = {"event_date": "2027-03-20", "event_time": "19h às 23h", "sound_enabled": True,
              "sound_system": "som_ate_150", "with_invoice": False}
    preview = sdr_client.post("/api/v1/sales/proposals/calculate/", {"mode": mode, "inputs": inputs}, format="json")
    assert preview.status_code == 200, preview.data
    assert any(line["code"] == "som_ate_150" for line in preview.data["lines"])
    saved = sdr_client.post("/api/v1/sales/proposals/", {"customer_id": str(lead.id), "mode": mode, "inputs": inputs},
                            format="json")
    assert saved.status_code == 201, saved.data
    assert saved.data["total"] == preview.data["total"]
    pdf = sdr_client.get(f"/api/v1/sales/proposals/{saved.data['id']}/pdf/")
    assert pdf.status_code == 200 and pdf["Content-Type"] == "application/pdf"


@pytest.mark.django_db
def test_event_time_too_long_is_refused(sdr_client):
    inputs = {"event_date": "2027-03-20", "event_time": "x" * 41}
    resp = sdr_client.post("/api/v1/sales/proposals/calculate/", {"mode": "corporativo", "inputs": inputs}, format="json")
    assert resp.status_code == 400 and "Horário do evento" in resp.data["detail"]
