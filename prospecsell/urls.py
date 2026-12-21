from django.urls import include, path

urlpatterns = [
    path("", include("inicio.urls")),
    path("", include("identidade.urls")),
    path("", include("nucleo.urls")),
    path("", include("comercial.urls")),
    path("marketing/", include("marketing.urls")),
    path("prospeccao/", include("prospeccao.urls")),
    path("paginas/", include("paginas.urls")),
    path("m/", include("marketing.urls_publicas")),
    path("p/", include("paginas.urls_publicas")),
    path("", include("ajuda.urls")),
    path("bastidores/", include("bastidores.urls")),
]
