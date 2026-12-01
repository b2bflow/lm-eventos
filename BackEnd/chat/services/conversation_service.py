from datetime import datetime
from typing import Optional
from database.client.mongodb_client import MongoDBClient
from crm.repositories.customer_repository import CustomerRepository
from utils.logger import logger
from chat.repositories.conversation_repository import ConversationRepository
from chat.repositories.message_repository import MessageRepository
from chat.interfaces.chat_service_interface import IConversationService
from crm.services.quote_service import QuoteService
from crm.models.custumer_model import Customer
from bson import ObjectId
from mongoengine.errors import DoesNotExist, ValidationError


class ConversationService(IConversationService):
    def __init__(self):
        self.conversation_repo = ConversationRepository()
        self.message_repo = MessageRepository()
        self.quote_service = QuoteService()
        self.db = MongoDBClient()
        self.customer_repo = CustomerRepository(self.db)

    def get_all_conversations(self):
        try:
            return self.conversation_repo.get_all_ordered_by_interaction()
        except Exception as e:
            logger.error(f"[ConversationService] Erro ao listar conversas: {e}")
            raise e

    def search_contacts(self, search_term: str, status: str) -> list[dict]:
        normalized_term = (search_term or '').strip()
        if len(normalized_term) < 2:
            raise ValueError("Informe ao menos 2 caracteres para buscar.")
        if status not in ['OPEN', 'CLOSED']:
            raise ValueError("Status de conversa inválido.")

        return self.conversation_repo.search_contacts(normalized_term, status, limit=10)

    def start_conversation(self, customer_id: str):
        if not customer_id:
            raise ValueError("ID do contato é obrigatório.")

        try:
            customer = Customer.objects.get(id=customer_id)
        except (DoesNotExist, ValidationError):
            raise ValueError("Contato não encontrado.")

        existing = self.conversation_repo.get_active_conversation(customer)
        if existing:
            return existing, False

        return self.conversation_repo.create_conversation(customer), True

    def update_conversation(self, conversation_id: str, data: dict, user=None):
        try:
            conversation = self.conversation_repo.get_by_id(conversation_id)
            if not conversation: 
                raise ValueError("Conversa não encontrada.")            
            
            if 'tag' in data:
                conversation.tag = data['tag']
                conversation.ai_active = (data['tag'] == 'AGENTE')
                if data['tag'] in ['OPERADOR', 'operador_humano', 'operador humano', 'orcamento']:
                    conversation.needs_attention = True
                
            if 'status' in data and data['status'] in ['OPEN', 'CLOSED', 'ARCHIVED']:
                conversation.status = data['status']
                # Grupo do WhatsApp não é lead: finalizar só fecha a conversa (sem venda/perda nem orçamento).
                is_group = bool(getattr(conversation.customer, 'whatsapp_group', False))
                if data['status'] == 'CLOSED' and is_group:
                    conversation.final_customer_status = None
                elif data['status'] == 'CLOSED':
                    # "Finalizar" sem escolher Venda nem Perdido: o painel manda final_customer_status null.
                    # A conversa só fecha; lead e orçamento ficam como estão. Sem a chave vale o status
                    # atual do cliente, como antes (que pode ser LOST e fecharia o orçamento como perdido).
                    no_result = 'final_customer_status' in data and not data['final_customer_status']
                    final_status = None if no_result else (
                        data.get('final_customer_status') or getattr(conversation.customer, 'customer_state_now', 'ANALYSIS'))
                    conversation.final_customer_status = final_status

                    self.customer_repo.update(
                        id=str(conversation.customer.id),
                        attributes={
                            "blocked_until": datetime.now(),
                            "send_button": True,
                            "new_service": True,
                            "agent": "response_orchestrator"
                        },
                    )

                    if not getattr(conversation, 'quote', None) and final_status in ['WON', 'LOST']:
                        from crm.models.quote_model import Quote
                        quote = self.quote_service.get_or_create_active_quote_for_customer(str(conversation.customer.id))
                        conversation.quote = Quote.objects(id=quote.get("id")).first()

                    if getattr(conversation, 'quote', None) and final_status in ['WON', 'LOST']:
                        close_payload = {
                            key: value
                            for key, value in {
                                "contract_value": data.get("contract_value"),
                                "notes": data.get("notes"),
                            }.items()
                            if value not in (None, "")
                        }
                        self.quote_service.close_quote(
                            quote_id=str(conversation.quote.id),
                            status_value=final_status,
                            data=close_payload,
                            user=user,
                        )

            if 'needs_attention' in data:
                conversation.needs_attention = data['needs_attention']

            return self.conversation_repo.update_conversation(conversation)
        except Exception as e:
            logger.error(f"[ConversationService] Erro ao atualizar conversa: {e}")
            raise e
        
    BULK_CLOSE_MAX = 200

    def close_conversations(self, conversation_ids, final_status=None, user=None) -> dict:
        """Finaliza várias conversas de uma vez (seleção com Shift+clique no WhatsApp), com o mesmo resultado para
        todas, pelo mesmo caminho do "Finalizar" de uma conversa: None = só fecha; WON/LOST também fecha o orçamento.
        Conversa que não existe ou já não está aberta vai em `skipped`; erro em uma não impede as outras."""
        if not isinstance(conversation_ids, list) or not conversation_ids:
            raise ValueError("Escolha ao menos uma conversa.")
        if len(conversation_ids) > self.BULK_CLOSE_MAX:
            raise ValueError(f"Finalize até {self.BULK_CLOSE_MAX} conversas por vez.")
        if final_status not in (None, "", "WON", "LOST"):
            raise ValueError("Resultado inválido: use Venda, Perdido ou nenhum.")

        closed, skipped, failed = [], [], []
        for conversation_id in dict.fromkeys(str(i) for i in conversation_ids):
            conversation = self.conversation_repo.get_by_id(conversation_id) if ObjectId.is_valid(conversation_id) else None
            if not conversation or conversation.status != 'OPEN':
                skipped.append(conversation_id)
                continue
            try:
                self.update_conversation(
                    conversation_id, {"status": "CLOSED", "final_customer_status": final_status or None}, user=user)
                closed.append(conversation_id)
            except Exception as e:
                logger.error(f"[ConversationService] Falha ao finalizar a conversa {conversation_id} em lote: {e}")
                failed.append(conversation_id)
        return {"closed": closed, "skipped": skipped, "failed": failed}

    def mark_conversation_as_read(self, conversation_id: str):
        try:
            conversation = self.conversation_repo.get_by_id(conversation_id)
            if not conversation:
                raise ValueError("Conversa não encontrada.")
            
            self.message_repo.mark_as_read_by_conversation(conversation_id)
            
            conversation.needs_attention = False
            conversation.unread_count = 0
            return self.conversation_repo.update_conversation(conversation)
        except Exception as e:
            logger.error(f"[ConversationService] Erro ao marcar como lido: {e}")
            raise e

    def get_ai_context(self, conversation_id: str) -> Optional[dict]:
        try:
            conversation = self.conversation_repo.get_by_id(conversation_id)
            if not conversation:
                logger.warning(f"[ConversationService] Conversa {conversation_id} não encontrada.")
                return None

            phone = getattr(conversation.customer, 'phone', None)
            customer_name = getattr(conversation.customer, 'name', None)

            if not phone:
                logger.warning(f"[ConversationService] Lead sem telefone na conversa {conversation_id}.")
                return None

            raw_messages = self.message_repo.get_recent_context(conversation_id, limit=100)
            history = []
            for msg in raw_messages:
                if not msg.content:
                    continue
                content = msg.content.strip()
                if not content:
                    continue
                role = msg.role
                if role in ["OPERATOR", "BOT"]:
                    role = "assistant"
                elif role == "SYSTEM":
                    role = "developer"
                elif role not in ["user", "assistant"]:
                    role = "user"
                history.append({
                    "role": role,
                    "content": content
            })

            return {
                "phone": phone,
                "customer_name": customer_name,
                "history": history
            }
        except Exception as e:
            logger.error(f"[ConversationService] Erro ao gerar contexto de IA: {e}")
            return None

    def get_closed_conversations_in_period(self, start_dt, end_dt):
        try:
            return self.conversation_repo.get_closed_conversations_in_period(start_dt, end_dt)
        except Exception as e:
            logger.error(f"[ConversationService] Erro ao buscar conversas do período: {e}")
            raise e
