from django.urls import path

from sales.controllers import (
    CalculateController, CatalogController, ProposalActionController, ProposalDetailController, ProposalListController,
    PriceSettingsController, ProposalPdfController,
)
from sales.template_controllers import (
    ProposalAssetController, TemplateDetailController, TemplateListController, TemplateMetaController,
    TemplateModesController, TemplatePreviewController, TemplateSampleController, TemplateVersionRestoreController,
    TemplateVersionsController,
)
from sales.text_controllers import ProposalTextsController, ProposalTextsPreviewController

urlpatterns = [
    path('catalog/', CatalogController.as_view(), name='sales-catalog'),
    path('prices/', PriceSettingsController.as_view(), name='sales-prices'),
    path('proposals/calculate/', CalculateController.as_view(), name='proposal-calculate'),
    path('proposals/', ProposalListController.as_view(), name='proposal-list'),
    path('proposals/<str:proposal_id>/', ProposalDetailController.as_view(), name='proposal-detail'),
    path('proposals/<str:proposal_id>/pdf/', ProposalPdfController.as_view(), name='proposal-pdf'),
    path('proposals/<str:proposal_id>/pdf/<str:file_name>', ProposalPdfController.as_view(), name='proposal-pdf-named'),
    path('proposals/<str:proposal_id>/texts/', ProposalTextsController.as_view(), name='proposal-texts'),
    path('proposals/<str:proposal_id>/texts/preview/', ProposalTextsPreviewController.as_view(),
         name='proposal-texts-preview'),
    path('proposals/<str:proposal_id>/<str:action>/', ProposalActionController.as_view(), name='proposal-action'),
    # Editor de modelos do PDF (Configurações > Modelos de proposta)
    path('proposal-templates/', TemplateListController.as_view(), name='proposal-templates'),
    path('proposal-templates/meta/', TemplateMetaController.as_view(), name='proposal-templates-meta'),
    path('proposal-templates/modes/', TemplateModesController.as_view(), name='proposal-templates-modes'),
    path('proposal-templates/sample/', TemplateSampleController.as_view(), name='proposal-templates-sample'),
    path('proposal-templates/preview/', TemplatePreviewController.as_view(), name='proposal-templates-preview'),
    path('proposal-templates/<str:key>/', TemplateDetailController.as_view(), name='proposal-template'),
    path('proposal-templates/<str:key>/versions/', TemplateVersionsController.as_view(),
         name='proposal-template-versions'),
    path('proposal-templates/<str:key>/versions/<str:version_id>/restore/', TemplateVersionRestoreController.as_view(),
         name='proposal-template-version-restore'),
    path('proposal-assets/', ProposalAssetController.as_view(), name='proposal-assets'),
]
