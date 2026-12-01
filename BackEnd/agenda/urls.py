from django.urls import path

from agenda.controllers import (
    EventDetailController, EventsController, GoogleCallbackController, GoogleConnectController,
    GoogleDisconnectController, GoogleStatusController, GoogleSyncController, RemindersRunController,
)

urlpatterns = [
    path('events/', EventsController.as_view(), name='agenda-events'),
    path('events/<str:event_id>/', EventDetailController.as_view(), name='agenda-event'),
    path('reminders/run/', RemindersRunController.as_view(), name='agenda-reminders-run'),
    path('google/status/', GoogleStatusController.as_view(), name='agenda-google-status'),
    path('google/connect/', GoogleConnectController.as_view(), name='agenda-google-connect'),
    path('google/callback/', GoogleCallbackController.as_view(), name='agenda-google-callback'),
    path('google/sync/', GoogleSyncController.as_view(), name='agenda-google-sync'),
    path('google/disconnect/', GoogleDisconnectController.as_view(), name='agenda-google-disconnect'),
]
