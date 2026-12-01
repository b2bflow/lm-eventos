"""Grupos do WhatsApp na aba WhatsApp: cada grupo em que o número da LM está vira uma conversa dos
Chats internos (sem IA, sem menu, sem lead).

O grupo é guardado como um contato (Customer) com `whatsapp_group=True` e o id da Z-API no telefone
(`<dígitos>-group`); assim a conversa, as mensagens, o envio pelo painel e o "apagar para todos"
funcionam como nos outros chats. Esse contato fica fora de Contatos, funil, leads e relatórios.

O que chega no webhook:
- mensagem de um participante: entra como recebida, com o nome e o telefone de quem mandou
  (raw_metadata.group_sender), para o painel mostrar quem falou;
- mensagem que a equipe digitou no celular/WhatsApp Web (fromMe sem fromApi): entra como do operador;
- texto que a plataforma mandou pela API (fromApi), como os avisos de lead qualificado no grupo de
  atendimento: entra como aviso da plataforma, a não ser que seja o eco de uma mensagem já salva
  (enviada pelo painel). Arquivo enviado pela API é sempre do painel, que já salva o seu.

Os grupos sem mensagem nova aparecem pela sincronização com a lista de grupos da Z-API
(`sync_groups`, chamada ao abrir a aba WhatsApp e pelo comando `manage.py sync_whatsapp_groups`).
"""
from __future__ import annotations

import threading
import time
from datetime import datetime, timedelta, timezone

from chat.models.conversation_model import ConversationModel
from chat.models.message_model import MessageModel
from chat.services.phone_sent_message_service import MEDIA_KINDS
from chat.services.whatsapp_identity import text_or_label
from crm.models.custumer_model import Customer
from gateway.adapters.zapi_adapter import ZAPIClient
from utils.logger import logger
from utils.safe_url import safe_media_url

# Sem fromApi no payload, texto igual a uma saída recente da plataforma é o eco dela.
ECHO_WINDOW = timedelta(minutes=2)

# Sincronização automática (ao abrir a aba WhatsApp): no máximo uma vez nesse intervalo por processo.
SYNC_MIN_INTERVAL = 10 * 60
_last_sync = 0.0
_sync_lock = threading.Lock()


def is_group_payload(data: dict) -> bool:
    if data.get("isNewsletter") or data.get("broadcast"):
        return False
    phone = str(data.get("phone") or "").strip()
    return bool(phone) and (bool(data.get("isGroup")) or ZAPIClient.is_group(phone))


def ensure_group(group_id: str, name: str | None = None) -> Customer:
    """Contato do grupo: cria na primeira vez e garante que fica nos Chats internos.
    O nome acompanha o nome atual do grupo no WhatsApp."""
    name = (name or "").strip()[:120] or None
    customer = Customer.objects(phone=group_id).first()
    if not customer:
        customer = Customer(
            phone=group_id, name=name or f"Grupo {group_id}", whatsapp_group=True, internal_chat=True,
            contact_type="outro", new_service=False, send_button=False,
        )
        customer.save()
        logger.info(f"[WhatsAppGroup] Grupo {group_id} ({customer.name}) entrou nos Chats internos.")
        return customer

    updates = {}
    if not customer.whatsapp_group:
        updates["set__whatsapp_group"] = True
    if not customer.internal_chat:
        updates["set__internal_chat"] = True
    if name and name != customer.name:
        updates["set__name"] = name
    if updates:
        Customer.objects(id=customer.id).update(**updates, set__updated_at=datetime.utcnow())
        customer.reload()
    return customer


def _content(data: dict) -> tuple[str, str, str | None] | None:
    """(texto salvo, message_type, media_url), ou None para o que não vale registrar (reação, figurinha...).
    Áudio de grupo não é transcrito (custo): fica o player com o rótulo [Áudio]."""
    for kind, key, url_key, label in MEDIA_KINDS:
        media = data.get(key)
        if not isinstance(media, dict) or not media.get(url_key):
            continue
        caption = "" if kind == "audio" else (media.get("caption") or "").strip()
        if kind == "file" and not caption:
            caption = f"{label} {media.get('fileName') or ''}".strip()
        return caption or label, kind, safe_media_url(media[url_key])
    label = text_or_label(data)
    return (label, "text", None) if label else None


def _preview(content: str, message_type: str, data: dict) -> str:
    if message_type == "audio":
        return "[Áudio]"
    if message_type == "image":
        return f"[Imagem] {content}".strip() if content != "[Imagem]" else content
    if message_type == "video":
        return f"[Vídeo] {content}".strip() if content != "[Vídeo]" else content
    return content


def first_name(name: str | None) -> str:
    return (name or "").strip().split(" ")[0]


class GroupMessageService:

    def __init__(self, chat: ZAPIClient | None = None):
        self.chat = chat or ZAPIClient()

    matches = staticmethod(is_group_payload)

    def process(self, data: dict) -> MessageModel | None:
        group_id = str(data.get("phone") or "").strip()
        extracted = _content(data)
        if not extracted:
            logger.info(f"[WhatsAppGroup] Evento sem conteúdo registrável no grupo {group_id} ignorado.")
            return None
        content, message_type, media_url = extracted

        from_me = bool(data.get("fromMe"))
        from_api = bool(data.get("fromApi"))
        if from_me and from_api and message_type != "text":
            # Arquivo enviado pelo painel: a plataforma já salva a mensagem dela (com o id da Z-API).
            return None

        external_id = data.get("messageId") or data.get("id")
        if external_id and MessageModel.objects(external_id=external_id).first():
            return None

        from chat.container import ChatContainer
        message_service = ChatContainer.get_message_service()
        conversation_repo = message_service.conversation_repo

        customer = ensure_group(group_id, data.get("chatName"))
        conversation = conversation_repo.get_active_conversation(customer)
        if not conversation:
            conversation = conversation_repo.create_conversation(str(customer.id))
        elif from_me and (from_api or "fromApi" not in data) and self._is_platform_echo(conversation, content):
            logger.info(f"[WhatsAppGroup] Eco de mensagem da plataforma no grupo {group_id} ignorado.")
            return None

        metadata = {**data}
        if from_me:
            direction, role, status = "OUTGOING", ("system" if from_api else "OPERATOR"), "SENT_TO_GATEWAY"
            if from_api:
                metadata["platform_notice"] = True
            else:
                metadata["sent_from_phone"] = True
        else:
            direction, role, status = "INCOMING", "user", "RECEIVED"
            sender_phone = str(data.get("participantPhone") or data.get("participantLid") or "").strip()
            metadata["group_sender"] = {"name": (data.get("senderName") or "").strip() or sender_phone or "Participante",
                                        "phone": sender_phone or None}

        message = message_service._save_and_notify(
            conversation_id=str(conversation.id),
            content=content,
            direction=direction,
            sender_role=role,
            external_id=external_id,
            raw_metadata=metadata,
            message_type=message_type,
            media_url=media_url,
            status=status,
            hidden_from_ai=True,
            claim_sent_ids=False,
        )

        preview = _preview(content, message_type, data)
        if direction == "INCOMING":
            preview = f"{first_name(metadata['group_sender']['name'])}: {preview}"
        conversation.reload()
        conversation.last_message_content = preview
        conversation.needs_attention = False
        # Como no WhatsApp: mensagem de alguém conta como não lida; a da equipe marca o grupo como lido.
        conversation.unread_count = (conversation.unread_count or 0) + 1 if direction == "INCOMING" else 0
        conversation_repo.update_conversation(conversation)
        return message

    @staticmethod
    def _is_platform_echo(conversation, text: str) -> bool:
        """A plataforma quebra textos longos em frases: o eco é um pedaço de uma saída recente."""
        needle = text.strip().rstrip(".").strip()
        if not needle:
            return False
        recent = MessageModel.objects(
            conversation=conversation, direction="OUTGOING", created_at__gte=datetime.utcnow() - ECHO_WINDOW,
        )
        return any(needle in (m.content or "") for m in recent)

    # --- Sincronização com a lista de grupos da Z-API ---------------------------------------

    def sync_groups(self, force: bool = True) -> dict | None:
        """Cria a conversa (Chats internos) de cada grupo que ainda não tem nenhuma e atualiza os nomes.

        Grupo com conversa finalizada não ganha outra aqui: a próxima mensagem do grupo reabre.
        force=False respeita SYNC_MIN_INTERVAL e devolve None quando pulou.
        Resposta: {"groups": total na Z-API, "created": conversas novas, "renamed": nomes atualizados}.
        """
        global _last_sync
        with _sync_lock:
            if not force and time.monotonic() - _last_sync < SYNC_MIN_INTERVAL and _last_sync:
                return None
            _last_sync = time.monotonic()

        try:
            groups = self.chat.list_groups()
        except Exception:
            with _sync_lock:
                _last_sync = 0.0  # falhou: a próxima abertura tenta de novo
            raise
        created = renamed = 0
        for group in groups:
            existing = Customer.objects(phone=group["id"]).first()
            old_name = existing.name if existing else None
            customer = ensure_group(group["id"], group.get("name"))
            if existing and customer.name != old_name:
                renamed += 1
            if ConversationModel.objects(customer=customer).count():
                continue
            last_ms = group.get("last_message_ms")
            last_at = (datetime.fromtimestamp(last_ms / 1000, tz=timezone.utc).replace(tzinfo=None)
                       if last_ms else datetime.utcnow())
            ConversationModel(
                customer=customer, status="OPEN", tag="OPERADOR", ai_active=False,
                last_message_at=last_at, created_at=datetime.utcnow(), updated_at=datetime.utcnow(),
            ).save()
            created += 1
        logger.info(f"[WhatsAppGroup] Sincronização: {len(groups)} grupos, {created} conversas novas, {renamed} renomeados.")
        return {"groups": len(groups), "created": created, "renamed": renamed}
