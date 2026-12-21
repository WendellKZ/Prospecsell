from django.urls import path

from . import views

app_name = "ajuda"

urlpatterns = [
    path("ajuda/", views.ajuda, name="ajuda"),
    path("ajuda/guias.json", views.guias_json, name="guias_json"),
    path("ajuda/perguntar/", views.perguntar, name="perguntar"),
    path("ajuda/voz/", views.voz, name="voz"),
    path("ajuda/canto/", views.canto, name="canto"),
    path("ajuda/guias/<slug:ident>/concluir/", views.concluir, name="concluir"),
]
