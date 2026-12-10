"""Cliente do Google Agenda (conta Contato LM, projeto Google Cloud "LM B2B Flow").

Credenciais nunca ficam no repositório:
- client secret OAuth: GOOGLE_OAUTH_CLIENT_FILE (caminho fora do repo) ou GOOGLE_OAUTH_CLIENT_JSON
  (o JSON inteiro, ou ele em base64 — mais seguro de colar no painel de variáveis do Easypanel);
- refresh token: LmSettings.google_refresh_token (gravado pelo callback OAuth) ou GOOGLE_REFRESH_TOKEN.
"""
import base64
import binascii
import hashlib
import json
import os
import uuid
from datetime import date, datetime, timedelta, timezone

from crm.models.lm_settings_model import LmSettings
from crm.services.business_hours import to_utc_naive

SCOPES = ["https://www.googleapis.com/auth/calendar"]
TOKEN_URI = "https://oauth2.googleapis.com/token"
REVOKE_URI = "https://oauth2.googleapis.com/revoke"
# Marca nos eventos criados pela plataforma (extendedProperties.private), para separar dos da Erica no Google.
ORIGIN_KEY, ORIGIN_VALUE = "origem", "lm-eventos"


class GoogleNotConfigured(Exception):
    """Integração sem client secret ou sem autorização da conta."""


class GoogleTokenRejected(GoogleNotConfigured):
    """O Google recusou o refresh token (invalid_grant): o acesso expirou ou foi revogado."""

    MESSAGE = ("O Google recusou o acesso da plataforma: a conexão expirou ou foi revogada. "
               "Conecte o Google Agenda de novo em Configurações > Integrações.")

    def __init__(self, message: str = MESSAGE):
        super().__init__(message)


def _client_config() -> dict:
    raw = os.getenv("GOOGLE_OAUTH_CLIENT_JSON", "").strip()
    path = os.getenv("GOOGLE_OAUTH_CLIENT_FILE", "").strip()
    if raw:
        try:
            if not raw.startswith("{"):
                raw = base64.b64decode(raw).decode("utf-8")
            return json.loads(raw)
        except (ValueError, binascii.Error):
            raise GoogleNotConfigured("GOOGLE_OAUTH_CLIENT_JSON inválido: use o JSON do client secret ou ele em base64.")
    if path and os.path.exists(path):
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)
    raise GoogleNotConfigured("Client secret do Google não configurado (GOOGLE_OAUTH_CLIENT_FILE ou GOOGLE_OAUTH_CLIENT_JSON).")


def _client_section(config: dict) -> dict:
    return config.get("web") or config.get("installed") or {}


def redirect_uri() -> str:
    return os.getenv("GOOGLE_OAUTH_REDIRECT_URI", "http://localhost:8000/api/v1/agenda/google/callback/")


def calendar_id() -> str:
    return LmSettings.get().google_calendar_id or os.getenv("GOOGLE_CALENDAR_ID", "primary")


def refresh_token() -> str:
    return LmSettings.get().google_refresh_token or os.getenv("GOOGLE_REFRESH_TOKEN", "")


def revoke_token(token: str) -> bool:
    """Revoga o acesso no Google (some de "Apps com acesso à sua conta"). Falha de rede não impede desconectar."""
    import requests
    try:
        return requests.post(REVOKE_URI, params={"token": token}, timeout=10).ok
    except requests.RequestException:
        return False


def _fingerprint(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()[:32] if token else ""


def token_rejected() -> bool:
    """O token em uso é o que o Google já recusou (fica desconectado até uma nova autorização)."""
    rejected = LmSettings.get().google_rejected_token
    return bool(rejected) and rejected == _fingerprint(refresh_token())


def is_token_rejection(error: Exception) -> bool:
    """invalid_grant na renovação do acesso: token inexistente, expirado ou revogado (não adianta tentar de novo).
    O Google responde "Bad Request" para token que ele não reconhece e "Token has been expired or revoked"."""
    try:
        from google.auth.exceptions import RefreshError
    except ImportError:  # pragma: no cover - lib sempre instalada no servidor
        return False
    return isinstance(error, RefreshError) and "invalid_grant" in str(error)


def mark_token_rejected(token: str | None = None) -> bool:
    """Registra que o Google recusou `token` (padrão: o atual). True só na primeira vez (para avisar uma vez).
    Token que já foi trocado por uma nova autorização não marca nada."""
    cfg = LmSettings.get()
    current = refresh_token()
    if token and token != current:
        return False
    fingerprint = _fingerprint(current)
    if not fingerprint or cfg.google_rejected_token == fingerprint:
        return False
    cfg.google_rejected_token = fingerprint
    cfg.google_rejected_at = datetime.utcnow()
    cfg.google_sync_token = ""
    cfg.save()
    return True


def save_authorization(token: str, expires_in: int | None = None) -> None:
    """Grava a autorização nova (callback ou google_authorize) e limpa a recusa anterior."""
    cfg = LmSettings.get()
    cfg.google_refresh_token = token
    cfg.google_sync_token = ""
    cfg.google_rejected_token = ""
    cfg.google_rejected_at = None
    cfg.google_token_expires_at = (datetime.utcnow() + timedelta(seconds=int(expires_in))) if expires_in else None
    cfg.save()


def is_configured() -> bool:
    try:
        _client_config()
    except GoogleNotConfigured:
        return False
    return bool(refresh_token()) and not token_rejected()


def _rfc3339(dt: datetime) -> str:
    return dt.replace(tzinfo=timezone.utc).isoformat().replace("+00:00", "Z")


def _when(dt: datetime, all_day: bool) -> dict:
    """Início/fim no formato do Google. Dia inteiro usa a data de Brasília (o fim é exclusivo, como no Google)."""
    if all_day:
        from crm.services.business_hours import to_local
        return {"date": to_local(dt).date().isoformat()}
    return {"dateTime": _rfc3339(dt), "timeZone": "America/Sao_Paulo"}


def parse_google_datetime(value: dict) -> datetime:
    """{dateTime|date} do Google -> datetime UTC sem fuso. Dia inteiro começa à meia-noite de Brasília."""
    if value.get("dateTime"):
        parsed = datetime.fromisoformat(value["dateTime"].replace("Z", "+00:00"))
        return parsed.astimezone(timezone.utc).replace(tzinfo=None)
    day = date.fromisoformat(value["date"])
    return to_utc_naive(datetime(day.year, day.month, day.day))


class GoogleCalendarClient:
    def __init__(self, service=None):
        self._service = service
        self._fixed = service is not None  # serviço injetado (testes/scripts): usado como está
        self.token_in_use = ""  # refresh token com que o serviço atual foi montado
        self.refresh_expires_in: int | None = None  # validade do token da última troca de code, se o Google informar

    # --- OAuth ---------------------------------------------------------------------------

    @staticmethod
    def _flow(state: str | None, redirect: str | None):
        from google_auth_oauthlib.flow import Flow
        # Sem PKCE: a URL e a troca do código acontecem em requests diferentes e o verificador gerado na
        # primeira se perderia (invalid_grant). O client é "web" e já se identifica pelo secret.
        return Flow.from_client_config(_client_config(), scopes=SCOPES, redirect_uri=redirect or redirect_uri(),
                                       state=state, autogenerate_code_verifier=False)

    def authorization_url(self, state: str | None, redirect: str | None = None) -> str:
        url, _ = self._flow(state, redirect).authorization_url(
            access_type="offline", prompt="consent", include_granted_scopes="true")
        return url

    def exchange_code(self, code: str, state: str | None, redirect: str | None = None) -> str:
        # A conta pode já ter concedido outros escopos a este client: não tratar isso como erro.
        os.environ.setdefault("OAUTHLIB_RELAX_TOKEN_SCOPE", "1")
        flow = self._flow(state, redirect)
        response = flow.fetch_token(code=code) or {}
        # Só vem quando o acesso tem prazo (app do Google em modo de teste: 7 dias; ou acesso por tempo limitado).
        self.refresh_expires_in = response.get("refresh_token_expires_in")
        token = flow.credentials.refresh_token
        if not token:
            raise GoogleNotConfigured("O Google não devolveu refresh token. Remova o acesso e autorize de novo.")
        return token

    # --- API -----------------------------------------------------------------------------

    @property
    def service(self):
        if self._fixed:
            return self._service
        token = refresh_token()
        if not token:
            raise GoogleNotConfigured("Conta do Google Agenda não autorizada.")
        if token_rejected():
            raise GoogleTokenRejected()
        # O processo vive mais que a conexão: reconectou (token novo), monta de novo em vez de seguir com o velho.
        if self._service is None or token != self.token_in_use:
            from google.oauth2.credentials import Credentials
            from googleapiclient.discovery import build
            section = _client_section(_client_config())
            # Sem `scopes`: o refresh herda os escopos concedidos na autorização. Pedir escopos aqui
            # faria um token gerado fora da plataforma (serviço OAuth da b2bflow) falhar com invalid_scope.
            # O token só funciona com o mesmo client (client_id/secret) que o emitiu.
            credentials = Credentials(
                None, refresh_token=token, token_uri=section.get("token_uri", TOKEN_URI),
                client_id=section.get("client_id"), client_secret=section.get("client_secret"),
            )
            self._service = build("calendar", "v3", credentials=credentials, cache_discovery=False)
            self.token_in_use = token
        return self._service

    def create_event(self, title: str, start: datetime, end: datetime, description: str = "", location: str = "",
                     with_meet: bool = False, attendees: list[str] | None = None, all_day: bool = False,
                     recurrence: list[str] | None = None) -> dict:
        body = {
            "summary": title,
            "description": description,
            "location": location,
            "start": _when(start, all_day),
            "end": _when(end, all_day),
            "extendedProperties": {"private": {ORIGIN_KEY: ORIGIN_VALUE}},
        }
        if recurrence:
            body["recurrence"] = recurrence
        if attendees:
            body["attendees"] = [{"email": email} for email in attendees]
        if with_meet:
            body["conferenceData"] = {
                "createRequest": {"requestId": uuid.uuid4().hex, "conferenceSolutionKey": {"type": "hangoutsMeet"}}
            }
        return self.service.events().insert(
            calendarId=calendar_id(), body=body, conferenceDataVersion=1 if with_meet else 0,
        ).execute()

    def update_event(self, google_event_id: str, title: str | None = None, start: datetime | None = None,
                     end: datetime | None = None, description: str | None = None, location: str | None = None,
                     all_day: bool = False, recurrence: list[str] | None = None) -> dict:
        """Altera só os campos informados (PATCH): convidados, Meet e o resto do evento ficam como estão.
        `recurrence=[]` tira a repetição (o evento repetido vira um evento só)."""
        body = {}
        if title is not None:
            body["summary"] = title
        if description is not None:
            body["description"] = description
        if location is not None:
            body["location"] = location
        # Trocar entre horário e dia inteiro: o campo que não vale mais vai como null.
        if start is not None:
            body["start"] = {**_when(start, all_day), **({"dateTime": None} if all_day else {"date": None})}
        if end is not None:
            body["end"] = {**_when(end, all_day), **({"dateTime": None} if all_day else {"date": None})}
        if recurrence is not None:
            body["recurrence"] = recurrence
        return self.service.events().patch(calendarId=calendar_id(), eventId=google_event_id, body=body).execute()

    def get_event(self, google_event_id: str) -> dict:
        return self.service.events().get(calendarId=calendar_id(), eventId=google_event_id).execute()

    def calendar_info(self) -> dict:
        """Resumo da agenda conectada (nome e fuso), para conferir a conta autorizada."""
        data = self.service.calendars().get(calendarId=calendar_id()).execute()
        return {"id": data.get("id"), "summary": data.get("summary"), "time_zone": data.get("timeZone")}

    def delete_event(self, google_event_id: str) -> None:
        self.service.events().delete(calendarId=calendar_id(), eventId=google_event_id).execute()

    def list_events(self, time_min: datetime | None = None, sync_token: str | None = None) -> tuple[list[dict], str | None]:
        """Leitura incremental (syncToken). Sem token: tudo a partir de time_min. Devolve (eventos, novo token)."""
        events, page_token, next_sync = [], None, None
        while True:
            params = {"calendarId": calendar_id(), "singleEvents": True, "showDeleted": True, "maxResults": 250}
            if sync_token:
                params["syncToken"] = sync_token
            elif time_min:
                params["timeMin"] = _rfc3339(time_min)
            if page_token:
                params["pageToken"] = page_token
            response = self.service.events().list(**params).execute()
            events.extend(response.get("items", []))
            page_token = response.get("nextPageToken")
            if not page_token:
                next_sync = response.get("nextSyncToken")
                break
        return events, next_sync
