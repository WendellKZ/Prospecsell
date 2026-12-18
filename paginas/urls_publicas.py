from django.urls import path

from . import views_publicas

app_name = "paginas_publico"

urlpatterns = [
    path("cores/<str:cor>-<str:botao>.css", views_publicas.cores, name="cores"),
    path("i/<str:chave>.webp", views_publicas.imagem, name="imagem"),
    path("<slug:conta>/<slug:endereco>/", views_publicas.pagina, name="pagina"),
    path("<slug:conta>/<slug:endereco>/enviar/", views_publicas.enviar, name="enviar"),
]
