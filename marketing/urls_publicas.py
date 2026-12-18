from django.urls import path

from . import views_publicas

app_name = "marketing_publico"

urlpatterns = [
    path("a/<str:ficha>.gif", views_publicas.abertura, name="abertura"),
    path("c/<str:ficha>/<int:n>/", views_publicas.clique, name="clique"),
    path("sair/<str:ficha>/", views_publicas.sair, name="sair"),
]
