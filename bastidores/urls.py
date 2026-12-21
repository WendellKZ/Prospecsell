from django.urls import path

from . import views

app_name = "bastidores"

urlpatterns = [
    path("", views.contas, name="contas"),
    path("perguntas/", views.perguntas, name="perguntas"),
    path("contas/nova/", views.nova, name="nova"),
    path("contas/<int:pk>/", views.conta, name="conta"),
    path("contas/<int:pk>/situacao/", views.situacao, name="conta_situacao"),
    path("contas/<int:pk>/convidar/", views.convidar_admin, name="conta_convidar"),
    path("contas/<int:pk>/excluir/", views.excluir, name="conta_excluir"),
]
