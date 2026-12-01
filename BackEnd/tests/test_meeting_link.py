"""Link da reunião online enviado ao cliente às 08:00 do dia da reunião (pedido do João, 05 e 06/11/2026)."""
from datetime import datetime, timedelta

import pytest
from freezegun import freeze_time

from agenda.models import CalendarEvent
from agenda.services.agenda_service import LINK_SENT, AgendaService, _claim, meeting_link_message
from chat.models.conversation_model import ConversationModel
from chat.models.message_model import MessageModel
from crm.models.custumer_model import Customer
from crm.models.lm_settings_model import LmSettings

LINK = "https://meet.google.com/abc-defg-hij"
ERICA = "5562900000002"
START = datetime(2026, 11, 5, 17, 0)  # 05/11/2026 14:00 em Brasília
EIGHT = datetime(2026, 11, 5, 11, 0)  # 05/11/2026 08:00 em Brasília
ALL_TIME_REMINDERS = ["24h_cliente", "24h_erica", "2h_erica"]


@pytest.fixture
def lead():
    return Customer(name="Paula Souza", phone="5562955554444").save()


@pytest.fixture(autouse=True)
def erica_phone(db):
    cfg = LmSettings.get()
    cfg.erica_phone = ERICA
    cfg.save()


def meeting(lead, start=START, link=LINK, event_type="reuniao_online", **extra):
    return CalendarEvent(type=event_type, title="Reunião", customer=lead, start=start,
                         end=start + timedelta(minutes=40), meet_link=link, **extra).save()


def client_msgs(outbox, lead):
    return [m["message"] for m in outbox if m.get("phone") == lead.phone]


def erica_msgs(outbox):
    return [m["message"] for m in outbox if m.get("phone") == ERICA]


def test_message_is_the_requested_text():
    assert meeting_link_message("Paula Souza", START, LINK, EIGHT) == (
        "Bom dia Paula! Tudo bem?\n"
        "\n"
        "Para facilitar seu acesso a nossa reunião de hoje as 14:00 segue link da call\n"
        "\n"
        "https://meet.google.com/abc-defg-hij\n"
        "\n"
        "Qualquer coisa só chamar!"
    )


@pytest.mark.parametrize("utc_now, greeting", [
    (datetime(2026, 11, 5, 11, 0), "Bom dia"),     # 08:00 em Brasília
    (datetime(2026, 11, 5, 14, 59), "Bom dia"),    # 11:59 (rodada atrasada)
    (datetime(2026, 11, 5, 15, 0), "Boa tarde"),   # 12:00
    (datetime(2026, 11, 5, 21, 0), "Boa noite"),   # 18:00
])
def test_greeting_follows_the_time_of_sending(utc_now, greeting):
    text = meeting_link_message("Paula", utc_now + timedelta(hours=1), LINK, utc_now)
    assert text.startswith(f"{greeting} Paula! Tudo bem?")


def test_placeholder_or_missing_name():
    assert meeting_link_message("WhatsApp 5562", START, LINK, EIGHT).startswith("Bom dia! Tudo bem?")
    assert meeting_link_message(None, START, LINK, EIGHT).startswith("Bom dia! Tudo bem?")


@pytest.mark.django_db
def test_link_sent_once_at_eight_whole_and_recorded_in_chat(lead, zapi_outbox, monkeypatch):
    splits = []
    from gateway.adapters.zapi_adapter import ZAPIClient
    original = ZAPIClient.send_message

    def tracking(self, phone, message, split=True):
        splits.append(split)
        self.last_sent_ids = ["zapi-1"]
        return original(self, phone, message, split)

    monkeypatch.setattr(ZAPIClient, "send_message", tracking)
    conversation = ConversationModel(customer=lead).save()
    event = meeting(lead, reminders_sent=list(ALL_TIME_REMINDERS))
    tomorrow_lead = Customer(name="Rui", phone="5562933332222").save()
    meeting(tomorrow_lead, start=START + timedelta(days=1), reminders_sent=list(ALL_TIME_REMINDERS))
    service = AgendaService()

    assert service.send_reminders(now=EIGHT - timedelta(minutes=5)) == 0  # 07:55
    assert client_msgs(zapi_outbox, lead) == []

    assert service.send_reminders(now=EIGHT) == 1  # 08:00: só a reunião de hoje
    assert client_msgs(zapi_outbox, lead) == [meeting_link_message("Paula Souza", START, LINK, EIGHT)]
    assert client_msgs(zapi_outbox, tomorrow_lead) == []
    assert splits == [False]  # sai inteira, com as quebras de linha
    assert LINK_SENT in CalendarEvent.objects.get(id=event.id).reminders_sent

    assert service.send_reminders(now=EIGHT + timedelta(minutes=5)) == 0
    assert len(client_msgs(zapi_outbox, lead)) == 1

    saved = MessageModel.objects(conversation=conversation).get()
    assert saved.direction == "OUTGOING" and "segue link da call" in saved.content
    assert saved.raw_metadata["automatic"] == "link_reuniao"
    assert saved.raw_metadata["zapi_message_ids"] == ["zapi-1"]  # pode ser apagada para todos


@pytest.mark.django_db
def test_late_run_still_sends_until_the_meeting_starts(lead, zapi_outbox):
    meeting(lead, reminders_sent=list(ALL_TIME_REMINDERS))
    started = meeting(Customer(name="Ana", phone="5562944443333").save(), start=EIGHT + timedelta(hours=1),
                      reminders_sent=list(ALL_TIME_REMINDERS))
    assert AgendaService().send_reminders(now=EIGHT + timedelta(hours=2)) == 1  # 10:00: a das 09:00 já começou
    assert client_msgs(zapi_outbox, lead)[0].startswith("Bom dia Paula!")
    assert LINK_SENT not in CalendarEvent.objects.get(id=started.id).reminders_sent


@pytest.mark.django_db
def test_claim_is_atomic(lead):
    event = meeting(lead)
    assert _claim(event, LINK_SENT) is True
    assert _claim(event, LINK_SENT) is False  # beat e Cronicle na mesma rodada: só um envia
    assert CalendarEvent.objects.get(id=event.id).reminders_sent == [LINK_SENT]


@pytest.mark.django_db
def test_online_meeting_has_no_2h_client_reminder(lead, zapi_outbox):
    meeting(lead, reminders_sent=["24h_cliente", "24h_erica", LINK_SENT])
    assert AgendaService().send_reminders(now=START - timedelta(minutes=110)) == 1  # só a Erica (2 h)
    assert client_msgs(zapi_outbox, lead) == []


@pytest.mark.django_db
def test_technical_visit_keeps_the_2h_reminder_and_gets_no_link(lead, zapi_outbox):
    meeting(lead, event_type="visita_tecnica", link=None, location="Rua A, 1",
            reminders_sent=["24h_cliente", "24h_erica"])
    service = AgendaService()
    assert service.send_reminders(now=EIGHT) == 0
    assert service.send_reminders(now=START - timedelta(minutes=110)) == 2
    assert [m.startswith("Lembrete: sua visita técnica") for m in client_msgs(zapi_outbox, lead)] == [True]


@pytest.mark.django_db
def test_without_link_erica_is_warned_once_and_link_added_later_is_sent(lead, zapi_outbox):
    event = meeting(lead, link=None, reminders_sent=list(ALL_TIME_REMINDERS))
    service = AgendaService()
    assert service.send_reminders(now=EIGHT) == 1
    assert service.send_reminders(now=EIGHT + timedelta(minutes=5)) == 0
    warnings = erica_msgs(zapi_outbox)
    assert len(warnings) == 1 and "não tem link" in warnings[0] and "Paula Souza" in warnings[0]
    assert client_msgs(zapi_outbox, lead) == []

    CalendarEvent.objects(id=event.id).update(set__meet_link=LINK)
    assert service.send_reminders(now=EIGHT + timedelta(hours=1)) == 1
    assert LINK in client_msgs(zapi_outbox, lead)[0]


@pytest.mark.django_db
def test_failed_send_warns_erica_and_is_not_retried(lead, zapi_outbox, monkeypatch):
    from gateway.adapters.zapi_adapter import ZAPIClient

    def client_phone_fails(self, phone, message, split=True):
        zapi_outbox.append({"phone": phone, "message": message})
        return phone == ERICA

    monkeypatch.setattr(ZAPIClient, "send_message", client_phone_fails)
    meeting(lead, reminders_sent=list(ALL_TIME_REMINDERS))
    service = AgendaService()
    assert service.send_reminders(now=EIGHT) == 0
    assert service.send_reminders(now=EIGHT + timedelta(minutes=5)) == 0
    warnings = erica_msgs(zapi_outbox)
    assert len(warnings) == 1 and "Não foi possível enviar o link" in warnings[0] and LINK in warnings[0]


@pytest.mark.django_db
def test_cancelled_or_leadless_meetings_get_nothing(lead, zapi_outbox):
    meeting(lead, status="cancelado", reminders_sent=list(ALL_TIME_REMINDERS))
    meeting(None, reminders_sent=["24h_erica", "2h_erica"])
    assert AgendaService().send_reminders(now=EIGHT) == 0
    assert zapi_outbox == []


@pytest.mark.django_db
def test_meeting_booked_for_the_same_day_does_not_get_the_link_twice(lead, zapi_outbox, monkeypatch):
    class Google:
        def create_event(self, *args, **kwargs):
            return {"id": "g1", "hangoutLink": LINK}

    monkeypatch.setattr("agenda.services.agenda_service.is_configured", lambda: True)
    service = AgendaService(google=Google())
    nine = EIGHT + timedelta(hours=1)
    with freeze_time(nine):  # 09:00: marca para as 14:00 de hoje
        service.schedule("reuniao_online", START, START + timedelta(minutes=40), customer_id=str(lead.id), now=nine)
    assert LINK in client_msgs(zapi_outbox, lead)[0]  # confirmação já leva o link
    assert service.send_reminders(now=nine + timedelta(minutes=5)) == 1  # só o lembrete de 24 h da Erica
    assert len(client_msgs(zapi_outbox, lead)) == 1  # só a confirmação: sem lembrete de 24 h nem link de novo


@pytest.mark.django_db
def test_meeting_before_eight_keeps_the_2h_client_reminder(lead, zapi_outbox):
    early = EIGHT - timedelta(minutes=30)  # 07:30
    meeting(lead, start=early, reminders_sent=["24h_cliente", "24h_erica"])
    assert AgendaService().send_reminders(now=early - timedelta(hours=2)) == 2  # 05:30: Erica + cliente
    assert client_msgs(zapi_outbox, lead)[0].startswith("Lembrete: sua reunião online")


@pytest.mark.django_db
def test_cron_endpoint_requires_token_and_sends(lead, zapi_outbox, monkeypatch):
    from rest_framework.test import APIClient
    monkeypatch.setenv("CRON_TOKEN", "segredo-do-cronicle")
    meeting(lead, reminders_sent=list(ALL_TIME_REMINDERS))
    client = APIClient()
    with freeze_time(EIGHT):
        assert client.post("/api/v1/agenda/reminders/run/").status_code in (401, 403)
        assert client.post("/api/v1/agenda/reminders/run/", HTTP_X_CRON_TOKEN="errado").status_code in (401, 403)
        assert zapi_outbox == []
        resp = client.post("/api/v1/agenda/reminders/run/", HTTP_X_CRON_TOKEN="segredo-do-cronicle")
        assert resp.status_code == 200 and resp.data == {"sent": 1}
        again = client.post("/api/v1/agenda/reminders/run/", HTTP_X_CRON_TOKEN="segredo-do-cronicle")
        assert again.data == {"sent": 0}
    assert len(client_msgs(zapi_outbox, lead)) == 1
