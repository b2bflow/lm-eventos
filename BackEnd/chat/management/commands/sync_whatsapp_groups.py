"""Traz para os Chats internos da aba WhatsApp todos os grupos em que o número da LM está.

Cria a conversa dos grupos que ainda não têm nenhuma e atualiza os nomes. As mensagens anteriores
não vêm (a Z-API não entrega o histórico): o grupo mostra o que chegar daqui em diante.
Uso: manage.py sync_whatsapp_groups
"""
from django.core.management.base import BaseCommand


class Command(BaseCommand):
    help = "Cria nos Chats internos a conversa de cada grupo do WhatsApp da LM (Z-API /groups)."

    def handle(self, *args, **options):
        from chat.services.group_message_service import GroupMessageService
        result = GroupMessageService().sync_groups(force=True)
        self.stdout.write(f"Grupos na Z-API: {result['groups']} | conversas criadas: {result['created']} | "
                          f"nomes atualizados: {result['renamed']}")
