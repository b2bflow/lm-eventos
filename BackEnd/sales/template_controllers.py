"""API do editor de modelos do PDF da proposta (Configurações > Modelos de proposta). Só admin, menos a imagem
por link assinado, que o painel mostra em <img> sem o token de login."""
from django.http import HttpResponse
from rest_framework import status
from rest_framework.parsers import FormParser, JSONParser, MultiPartParser
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from sales.services import proposal_templates as templates
from users.permissions import has_role
from utils.logger import logger

ADMIN_ONLY = "Só o admin edita os modelos de proposta."


def _admin_api(fn):
    """Só admin; erros do serviço viram 400/404/409 com a mensagem para o painel."""
    def wrapper(self, request, *args, **kwargs):
        if not (request.user and request.user.is_authenticated and has_role(request.user)):
            return Response({"detail": ADMIN_ONLY}, status=status.HTTP_403_FORBIDDEN)
        try:
            return fn(self, request, *args, **kwargs)
        except templates.TemplateNotFound as e:
            return Response({"detail": str(e)}, status=status.HTTP_404_NOT_FOUND)
        except templates.TemplateConflict as e:
            return Response({"detail": str(e)}, status=status.HTTP_409_CONFLICT)
        except (ValueError, TypeError) as e:
            return Response({"detail": str(e)}, status=status.HTTP_400_BAD_REQUEST)
        except Exception as e:
            logger.error(f"[ProposalTemplates] Erro em {fn.__name__}: {e}")
            return Response({"detail": "Erro interno do servidor."}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)
    wrapper.__name__ = fn.__name__
    return wrapper


def _body(request) -> dict:
    return request.data if isinstance(request.data, dict) else {}


class TemplateListController(APIView):
    """GET /sales/proposal-templates/: modelos e o modelo de cada modo. POST {name, copy_from?}: novo modelo."""
    permission_classes = [IsAuthenticated]

    @_admin_api
    def get(self, request):
        return Response(templates.list_templates())

    @_admin_api
    def post(self, request):
        data = _body(request)
        info = templates.create_template(data.get("name"), data.get("copy_from") or None, user=request.user)
        return Response(info, status=status.HTTP_201_CREATED)


class TemplateMetaController(APIView):
    """GET /sales/proposal-templates/meta/: campos da calculadora, fontes, variantes e padrões das camadas."""
    permission_classes = [IsAuthenticated]

    @_admin_api
    def get(self, request):
        return Response(templates.editor_meta())


class TemplateModesController(APIView):
    """PUT /sales/proposal-templates/modes/ {porta: "<chave>", ...}: modelo usado por cada modo."""
    permission_classes = [IsAuthenticated]

    @_admin_api
    def put(self, request):
        return Response({"modes": templates.set_mode_templates(_body(request), user=request.user)})


class TemplateSampleController(APIView):
    """GET /sales/proposal-templates/sample/?variant=&proposal=: valores dos campos para o editor desenhar.
    `?proposals=1` lista as propostas recentes para escolher."""
    permission_classes = [IsAuthenticated]

    @_admin_api
    def get(self, request):
        if request.query_params.get("proposals"):
            return Response({"proposals": templates.sample_proposals()})
        return Response(templates.sample_data(request.query_params.get("variant"),
                                              request.query_params.get("proposal") or None))


class TemplatePreviewController(APIView):
    """POST /sales/proposal-templates/preview/ {template, variant?, proposal_id?}: PDF do modelo ainda não salvo."""
    permission_classes = [IsAuthenticated]

    @_admin_api
    def post(self, request):
        data = _body(request)
        content = templates.preview_pdf(data.get("template"), data.get("variant"), data.get("proposal_id") or None)
        response = HttpResponse(content, content_type="application/pdf")
        response["Content-Disposition"] = 'inline; filename="previa-proposta.pdf"'
        response["Cache-Control"] = "private, no-store"
        return response


class TemplateDetailController(APIView):
    """GET/PUT/PATCH/DELETE /sales/proposal-templates/<chave>/. PUT {template, base_updated_at} grava;
    PATCH {name} renomeia; DELETE restaura o padrão (Canva) ou exclui (modelo criado)."""
    permission_classes = [IsAuthenticated]

    @_admin_api
    def get(self, request, key):
        return Response(templates.template_info(key))

    @_admin_api
    def put(self, request, key):
        data = _body(request)
        kwargs = {"base_updated_at": data.get("base_updated_at")} if "base_updated_at" in data else {}
        return Response(templates.save_template(key, data.get("template"), user=request.user, **kwargs))

    @_admin_api
    def patch(self, request, key):
        return Response(templates.rename_template(key, _body(request).get("name"), user=request.user))

    @_admin_api
    def delete(self, request, key):
        info = templates.reset_template(key, user=request.user)
        return Response(info if info is not None else {"deleted": True})


class TemplateVersionsController(APIView):
    """GET /sales/proposal-templates/<chave>/versions/: versões anteriores (mais nova primeiro)."""
    permission_classes = [IsAuthenticated]

    @_admin_api
    def get(self, request, key):
        return Response({"versions": templates.list_versions(key)})


class TemplateVersionRestoreController(APIView):
    """POST /sales/proposal-templates/<chave>/versions/<id>/restore/: volta o modelo para essa versão."""
    permission_classes = [IsAuthenticated]

    @_admin_api
    def post(self, request, key, version_id):
        return Response(templates.restore_version(key, version_id, user=request.user))


class ProposalAssetController(APIView):
    """GET ?ref=&t=: a imagem (link assinado, sem login). GET sem ref: imagens para o editor (admin).
    POST (multipart, campo "file"): envia uma imagem (admin)."""
    parser_classes = [MultiPartParser, FormParser, JSONParser]

    def get_permissions(self):
        # Só a leitura da imagem por link assinado dispensa login; o resto (enviar, listar) é do admin
        return [AllowAny()] if self.request.method == "GET" else [IsAuthenticated()]

    def get(self, request):
        ref = request.query_params.get("ref")
        if ref:
            if not templates.valid_asset_token(ref, request.query_params.get("t")):
                return Response({"detail": "Link inválido."}, status=status.HTTP_401_UNAUTHORIZED)
            found = templates.asset_content(ref)
            if not found:
                return Response({"detail": "Imagem não encontrada."}, status=status.HTTP_404_NOT_FOUND)
            content, content_type = found
            response = HttpResponse(content, content_type=content_type)
            # A imagem de um ref nunca muda (as do sistema só mudam com deploy)
            response["Cache-Control"] = "private, max-age=86400"
            return response
        return self._list(request)

    @_admin_api
    def _list(self, request):
        return Response(templates.list_assets())

    @_admin_api
    def post(self, request):
        return Response(templates.save_asset(request.FILES.get("file"), user=request.user),
                        status=status.HTTP_201_CREATED)
