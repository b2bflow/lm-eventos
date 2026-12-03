from django.http import HttpResponse
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from sales.controllers import _handle
from sales.services.proposal_texts import ProposalTextsService


class ProposalTextsController(APIView):
    """GET/PUT /sales/proposals/<id>/texts/: textos do PDF editados à mão no funil, na própria proposta (sem nova
    versão). PUT recebe {texts: {campo: valor}} só com o que foi mexido; campo igual ao padrão volta para a regra."""
    permission_classes = [IsAuthenticated]

    @_handle
    def get(self, request, proposal_id):
        return Response(ProposalTextsService().get(proposal_id, user=request.user))

    @_handle
    def put(self, request, proposal_id):
        return Response(ProposalTextsService().save(proposal_id, request.data.get("texts"), user=request.user))


class ProposalTextsPreviewController(APIView):
    """POST /sales/proposals/<id>/texts/preview/ {texts}: o PDF com os textos do editor, sem gravar."""
    permission_classes = [IsAuthenticated]

    @_handle
    def post(self, request, proposal_id):
        content, name = ProposalTextsService().preview(proposal_id, request.data.get("texts"), user=request.user)
        response = HttpResponse(content, content_type="application/pdf")
        response["Content-Disposition"] = f'inline; filename="{name}"'
        response["Cache-Control"] = "private, no-store"
        return response
