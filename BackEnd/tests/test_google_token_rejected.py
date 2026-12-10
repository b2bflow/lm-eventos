"""Google Agenda com o acesso recusado (invalid_grant): a integração para de tentar, avisa a Erica uma vez,
mostra "Conexão expirada" e, ao conectar de novo, leva ao Google os compromissos marcados nesse meio tempo."""
import json
from datetime import datetime
from unittest.mock import patch

import pytest
from django.core import signing
from freezegun import freeze_time
from google.auth.exceptions import RefreshError
from rest_framework.test import APIClient

from agenda.models import CalendarEvent
from agenda.services.agenda_service import GOOGLE_REJECTED_WARNING, AgendaService
from crm.models.custumer_model import Customer
from crm.models.lm_settings_model import LmSettings

CLIENT = {"web": {"client_id": "123-abc.apps.googleusercontent.com", "client_secret": "s",
                  "token_uri": "https://oauth2.googleapis.com/token"}}
DEAD = RefreshError("invalid_grant: Bad Request", {"error": "invalid_grant", "error_description": "Bad Request"})


class Google:
    """Google Agenda falso; `dead` = o token foi recusado."""

    def __init__(self):
        self.dead, self.calls, self.token_in_use = False, [], ""

    def _call(self, name, payload=None):
        if self.dead:
            raise DEAD
        self.calls.append((name, payload))

    def list_events(self, time_min=None, sync_token=None):
        self._call("list")
        return [], "sync-1"

    def create_event(self, title, start, end, with_meet=False, **kwargs):
        self._call("create", title)
        return {"id": f"g{len(self.calls)}", "hangoutLink": "https://meet.google.com/nov-olin-kkk" if with_meet else None}

    def update_event(self, google_event_id, **changes):
        self._call("update", google_event_id)
        return {"id": google_event_id}

    def delete_event(self, google_event_id):
        self._call("delete", google_event_id)


@pytest.fixture(autouse=True)
def frozen_now():
    with freeze_time("2026-12-09 12:00:00"):
        yield


@pytest.fixture
def google(monkeypatch):
    monkeypatch.setenv("GOOGLE_OAUTH_CLIENT_JSON", json.dumps(CLIENT))
    monkeypatch.delenv("GOOGLE_REFRESH_TOKEN", raising=False)
    monkeypatch.setenv("FRONTEND_URL", "https://painel.test")
    cfg = LmSettings.get()
    cfg.google_refresh_token, cfg.google_sync_token, cfg.erica_phone = "1//antigo", "sync-0", "5562900000002"
    cfg.save()
    fake = Google()
    fake.token_in_use = "1//antigo"
    monkeypatch.setattr("agenda.controllers.service", AgendaService(google=fake))
    return fake


@pytest.fixture
def lead():
    return Customer(name="Paula Souza", phone="5562955554444", email="paula@acme.test").save()


def reconnect(monkeypatch, token="1//novo", expires_in=None):
    from agenda.controllers import STATE_SALT

    def fake_exchange(self, code, state, redirect=None):
        self.refresh_expires_in = expires_in
        return token

    monkeypatch.setattr("agenda.services.google_calendar_client.GoogleCalendarClient.exchange_code", fake_exchange)
    state = signing.dumps({"uid": 1}, salt=STATE_SALT)
    return APIClient().get("/api/v1/agenda/google/callback/", {"state": state, "code": "4/x"})


@pytest.mark.django_db
def test_rejected_token_disconnects_and_warns_erica_once(api_client, google, zapi_outbox):
    google.dead = True
    resp = api_client.post("/api/v1/agenda/google/sync/")
    assert resp.status_code == 400 and "Conecte o Google Agenda de novo" in resp.data["detail"]

    status = api_client.get("/api/v1/agenda/google/status/").data
    assert status["rejected"] is True and status["connected"] is False and status["rejected_at"]
    assert LmSettings.get().google_sync_token == ""
    notices = [m for m in zapi_outbox if m["phone"] == "5562900000002"]
    assert len(notices) == 1 and "Google Agenda se desconectou" in notices[0]["message"]

    # Não tenta de novo nem avisa de novo: a integração fica parada até reconectar.
    google.dead = False
    assert api_client.post("/api/v1/agenda/google/sync/").status_code == 400
    assert google.calls == []
    assert len([m for m in zapi_outbox if m["phone"] == "5562900000002"]) == 1


@pytest.mark.django_db
def test_meeting_booked_while_rejected_goes_to_google_with_meet_on_reconnect(api_client, google, lead, monkeypatch):
    google.dead = True
    body = {"type": "reuniao_online", "customer_id": str(lead.id),
            "start": "2026-12-11T14:00:00Z", "end": "2026-12-11T15:00:00Z"}
    first = api_client.post("/api/v1/agenda/events/", body, format="json")
    assert first.status_code == 201 and first.data["meet_link"] is None and first.data["sync_status"] == "erro"
    assert GOOGLE_REJECTED_WARNING in first.data["warnings"]
    # Depois de recusado, nem tenta: fica "só na plataforma" com o mesmo aviso.
    second = api_client.post("/api/v1/agenda/events/", {**body, "start": "2026-12-11T17:00:00Z",
                                                        "end": "2026-12-11T18:00:00Z"}, format="json")
    assert second.data["sync_status"] == "local" and GOOGLE_REJECTED_WARNING in second.data["warnings"]
    # Evento já passado não é reenviado.
    CalendarEvent(type="bloqueio", title="Antigo", start=datetime(2026, 12, 1, 12),
                  end=datetime(2026, 12, 1, 13), sync_status="local").save()

    google.dead = False
    resp = reconnect(monkeypatch)
    assert resp.status_code == 302 and resp["Location"] == "https://painel.test/agenda?google=ok"
    status = api_client.get("/api/v1/agenda/google/status/").data
    assert status["connected"] is True and status["rejected"] is False and status["token_expires_at"] is None

    meetings = CalendarEvent.objects(type="reuniao_online").order_by("start")
    assert [e.sync_status for e in meetings] == ["sincronizado", "sincronizado"]
    assert all(e.meet_link == "https://meet.google.com/nov-olin-kkk" and e.google_event_id for e in meetings)
    assert [name for name, _ in google.calls] == ["create", "create"]
    assert CalendarEvent.objects.get(title="Antigo").sync_status == "local"


@pytest.mark.django_db
def test_sync_retries_failed_changes(api_client, google):
    event = CalendarEvent(type="bloqueio", title="Treino", start=datetime(2026, 12, 12, 15),
                          end=datetime(2026, 12, 12, 16), google_event_id="gx",
                          sync_status="erro", sync_error="timeout").save()
    assert api_client.post("/api/v1/agenda/google/sync/").data["pushed"] == 1
    event.reload()
    assert (event.sync_status, event.sync_error) == ("sincronizado", None)
    assert ("update", "gx") in google.calls


@pytest.mark.django_db
def test_reconnect_records_token_deadline(api_client, google, monkeypatch):
    reconnect(monkeypatch, expires_in=604799)
    status = api_client.get("/api/v1/agenda/google/status/").data
    assert status["token_expires_at"].startswith("2026-12-16T11:59:59")


@pytest.mark.django_db
def test_rejection_of_an_old_token_does_not_disconnect_the_new_one(google):
    from agenda.services.google_calendar_client import is_configured, mark_token_rejected
    cfg = LmSettings.get()
    cfg.google_refresh_token = "1//novo"
    cfg.save()
    assert mark_token_rejected("1//antigo") is False
    assert is_configured() is True


@pytest.mark.django_db
def test_client_rebuilds_the_service_after_reconnect(google):
    from agenda.services.google_calendar_client import GoogleCalendarClient, GoogleTokenRejected, mark_token_rejected
    client = GoogleCalendarClient()
    with patch("google.oauth2.credentials.Credentials") as creds, patch("googleapiclient.discovery.build") as build:
        client.service  # noqa: B018
        client.service  # noqa: B018
        assert build.call_count == 1 and client.token_in_use == "1//antigo"
        mark_token_rejected("1//antigo")
        with pytest.raises(GoogleTokenRejected):
            client.service  # noqa: B018
        cfg = LmSettings.get()
        cfg.google_refresh_token = "1//novo"
        cfg.save()
        client.service  # noqa: B018
    assert build.call_count == 2 and creds.call_args.kwargs["refresh_token"] == "1//novo"


@pytest.mark.django_db
def test_settings_patch_cannot_fake_google_state(api_client, google):
    resp = api_client.patch("/api/v1/crm/settings/", {"google_rejected_at": "2026-01-01T00:00:00",
                                                     "google_rejected_token": "x"}, format="json")
    assert resp.status_code == 200
    cfg = LmSettings.get()
    assert cfg.google_rejected_at is None and cfg.google_rejected_token == ""
    assert "google_rejected_token" not in resp.data
