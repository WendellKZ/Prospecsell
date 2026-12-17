from django.urls import include, path

urlpatterns = [
    path("", include("inicio.urls")),
    path("", include("identidade.urls")),
    path("", include("nucleo.urls")),
    path("bastidores/", include("bastidores.urls")),
]
