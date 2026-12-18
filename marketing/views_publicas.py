"""Endereços abertos, usados por quem recebe o e-mail: abertura, clique e descadastro.

Não pedem login. O que autoriza é a ficha assinada que vai em cada link.
"""

from django.http import Http404, HttpResponse
from django.shortcuts import redirect, render
from django.views.decorators.cache import never_cache
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_GET, require_http_methods

from nucleo.contexto import usar_conta

from . import blocos as regras_dos_blocos
from . import envio as envios


def _envio(ficha):
    envio = envios.envio_da_ficha(ficha)
    if envio is None:
        raise Http404
    return envio


@never_cache
@require_GET
def abertura(request, ficha):
    envio = envios.envio_da_ficha(ficha)
    if envio is not None:
        with usar_conta(envio.conta):
            envios.registrar_abertura(envio)
    return HttpResponse(envios.PIXEL, content_type="image/gif")


@never_cache
@require_GET
def clique(request, ficha, n):
    envio = _envio(ficha)
    links = regras_dos_blocos.links(envio.campanha.blocos)
    if n >= len(links):
        raise Http404
    # O destino vem sempre do próprio e-mail, nunca do endereço pedido.
    with usar_conta(envio.conta):
        envios.registrar_clique(envio, links[n])
    return redirect(links[n])


@csrf_exempt  # programas de e-mail descadastram por POST direto (RFC 8058); a ficha autoriza
@never_cache
@require_http_methods(["GET", "POST"])
def sair(request, ficha):
    if ficha == "exemplo":
        return render(request, "marketing/publico/sair.html", {"exemplo": True})
    envio = _envio(ficha)
    feito = False
    with usar_conta(envio.conta):
        if request.method == "POST":
            envios.registrar_saida(envio)
            feito = True
        return render(
            request,
            "marketing/publico/sair.html",
            {
                "feito": feito or envio.contato.descadastrado_em is not None,
                "conta": envio.conta,
                "email": envio.contato.email,
            },
        )
