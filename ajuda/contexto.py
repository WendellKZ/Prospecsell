"""O que a barra do Tino precisa saber em toda tela."""

from django.urls import reverse

from . import conteudo, guias
from .models import PreferenciaAjuda


def contexto(request):
    usuario = getattr(request, "user", None)
    if usuario is None or not usuario.is_authenticated:
        return {}
    vinculo = getattr(request, "vinculo", None)
    if vinculo is None:
        return {}

    casamento = getattr(request, "resolver_match", None)
    rota = casamento.view_name if casamento else ""
    if rota.startswith(("ajuda:", "bastidores:", "identidade:entrar")):
        return {}

    perfil = vinculo.perfil
    preferencia = PreferenciaAjuda.de(usuario)
    daqui = guias.guias_da_rota(rota, perfil)
    return {
        "tino": {
            "rota": rota,
            "topicos": conteudo.topicos_da_rota(rota, perfil)[:3],
            "guias": daqui,
            "voz": preferencia.voz,
            "fechado": preferencia.canto_fechado,
            "url_ajuda": reverse("ajuda:ajuda"),
            # Os passos não vão inline em toda página: o JS busca quando precisa.
            "url_guias": reverse("ajuda:guias_json"),
        }
    }
