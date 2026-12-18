from django.urls import path

from . import views

app_name = "prospeccao"

urlpatterns = [
    path("", views.painel, name="painel"),
    path("fila/", views.fila, name="fila"),
    path("listas/", views.listas, name="listas"),
    path("levas/<int:pk>/", views.lote, name="lote"),
    path("conexao/", views.conexao, name="conexao"),
    path("empresas/<int:pk>/enriquecer/", views.enriquecer, name="enriquecer"),
]
