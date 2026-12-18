from django.urls import path

from . import views_publicas

app_name = "paginas_publico"

urlpatterns = [
    path("cores/<str:cor>-<str:botao>.css", views_publicas.cores, name="cores"),
    path("i/<str:chave>.webp", views_publicas.imagem, name="imagem"),
    # O link de aprovação vem antes: o começo "aprovar-" não se confunde com conta nem com página.
    path("aprovar-<str:chave>/", views_publicas.aprovar, name="aprovar"),
    path("aprovar-<str:chave>/pagina/", views_publicas.aprovar_pagina, name="aprovar_pagina"),
    path("<slug:conta>/<slug:endereco>/", views_publicas.pagina, name="pagina"),
    path("<slug:conta>/<slug:endereco>/enviar/", views_publicas.enviar, name="enviar"),
]
