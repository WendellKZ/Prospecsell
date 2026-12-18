"""A landing page como o visitante vê, e o envio do formulário. Sem login."""

import re

from django.core.cache import cache
from django.http import Http404
from django.shortcuts import redirect, render
from django.views.decorators.csp import csp_override
from django.views.decorators.http import require_GET, require_POST

from identidade.models import Conta
from nucleo.contexto import usar_conta

from . import politica, servicos
from .forms import EnvioForm
from .models import Pagina
from .views import _contexto_publico

ROBOS = re.compile(r"bot|crawl|spider|slurp|preview|monitor|curl|wget|python|headless", re.I)
# Envios aceitos do mesmo endereço de rede num intervalo: segura robô e clique repetido.
ENVIOS_POR_JANELA = 8
JANELA_SEGUNDOS = 10 * 60


def _conta(identificador):
    conta = Conta.objects.filter(identificador=identificador, situacao=Conta.Situacao.ATIVA).first()
    if conta is None:
        raise Http404
    return conta


def _no_ar(endereco):
    pagina = (
        Pagina.objects.select_related("formulario", "conta")
        .filter(endereco=endereco, situacao=Pagina.Situacao.PUBLICADA)
        .first()
    )
    if pagina is None:
        raise Http404
    return pagina


def _da_equipe(request, conta):
    """Quem trabalha na conta não conta como visita."""
    usuario = request.user
    return usuario.is_authenticated and (
        usuario.is_staff or usuario.vinculos.filter(conta=conta, ativo=True).exists()
    )


def _rede(request):
    encaminhado = request.META.get("HTTP_X_FORWARDED_FOR", "")
    return (encaminhado.split(",")[0].strip() if encaminhado else "") or request.META.get("REMOTE_ADDR", "")


@require_GET
@csp_override(politica.DA_PAGINA)
def pagina(request, conta, endereco):
    conta = _conta(conta)
    with usar_conta(conta):
        pagina = _no_ar(endereco)
        enviado = request.GET.get("ok") == "1"
        if not enviado and not ROBOS.search(request.META.get("HTTP_USER_AGENT", "")) and not _da_equipe(request, conta):
            servicos.registrar_visita(pagina)
        contexto = _contexto_publico(pagina, pagina.publicados, exemplo=False)
        contexto["enviado"] = enviado
        return render(request, "paginas/publico/pagina.html", contexto)


@require_POST
@csp_override(politica.DA_PAGINA)
def enviar(request, conta, endereco):
    conta = _conta(conta)
    with usar_conta(conta):
        pagina = _no_ar(endereco)
        if pagina.formulario is None:
            raise Http404
        envio = EnvioForm(pagina.formulario, request.POST)
        chave = f"ps-pagina-envios:{_rede(request)}"
        if envio.is_valid():
            if cache.get(chave, 0) >= ENVIOS_POR_JANELA:
                envio.add_error(None, "Muitos envios em pouco tempo. Aguarde alguns minutos e tente de novo.")
            else:
                cache.set(chave, cache.get(chave, 0) + 1, JANELA_SEGUNDOS)
                servicos.receber(
                    pagina.formulario,
                    envio.dados(),
                    consentiu=bool(envio.cleaned_data.get("consentimento")),
                    pagina=pagina,
                )
                return redirect(pagina.caminho_publico() + "?ok=1#formulario")
        contexto = _contexto_publico(pagina, pagina.publicados, envio=envio, exemplo=False)
        contexto["com_erro"] = True
        return render(request, "paginas/publico/pagina.html", contexto, status=400)
