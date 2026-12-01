from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from utils.logger import logger


class WhatsAppGroupSyncController(APIView):
    """POST /chat/groups/sync/ {force?: bool}: traz para os Chats internos os grupos do WhatsApp da LM
    que ainda não têm conversa (e atualiza os nomes). O painel chama ao abrir a aba WhatsApp; sem
    force, roda no máximo a cada 10 min (resposta {"skipped": true})."""
    permission_classes = [IsAuthenticated]

    def post(self, request):
        from chat.services.group_message_service import GroupMessageService
        force = str(request.data.get("force", "")).lower() in ("1", "true", "yes", "sim")
        try:
            result = GroupMessageService().sync_groups(force=force)
        except Exception as e:
            logger.error(f"[WhatsAppGroup] Falha ao sincronizar os grupos com a Z-API: {e}")
            return Response({"detail": "Não foi possível buscar os grupos na Z-API."},
                            status=status.HTTP_502_BAD_GATEWAY)
        return Response(result if result is not None else {"skipped": True})
