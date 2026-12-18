"""A landing page como o visitante vê, e o envio do formulário. Sem login."""

import re

from django.core.cache import cache
from django.core.exceptions import ValidationError
from django.http import Http404, HttpResponse
from django.middleware.csrf import get_token
from django.shortcuts import redirect, render
from django.urls import reverse
from django.views.decorators.csp import csp_override
from django.views.decorators.http import require_GET, require_POST

from identidade.models import Conta
from nucleo.contexto import usar_conta

from . import cores as regras_de_cor
from . import enviada, politica, servicos
from .forms import EnvioForm, nova_ficha
from .models import Imagem, Pagina
from .views import _contexto_publico

ROBOS = re.compile(r"bot|crawl|spider|slurp|preview|monitor|curl|wget|python|headless", re.I)
# Envios aceitos do mesmo endereço de rede num intervalo: segura robô e clique repetido.
ENVIOS_POR_JANELA = 8
JANELA_SEGUNDOS = 10 * 60


UM_ANO = "public, max-age=31536000, immutable"
UTM = ("utm_source", "utm_medium", "utm_campaign")


@require_GET
def cores(request, cor, botao):
    """O arquivo de estilo com as cores de uma página. O endereço diz as cores: guarda para sempre."""
    try:
        estilo = regras_de_cor.estilo(cor, botao)
    except ValidationError:
        raise Http404
    resposta = HttpResponse(estilo, content_type="text/css; charset=utf-8")
    resposta["Cache-Control"] = UM_ANO
    return resposta


@require_GET
def imagem(request, chave):
    """Uma imagem da biblioteca. A chave é sorteada e nunca muda de conteúdo."""
    achada = Imagem.todas.filter(chave=chave).only("conteudo").first()
    if achada is None:
        raise Http404
    resposta = HttpResponse(bytes(achada.conteudo), content_type="image/webp")
    resposta["Cache-Control"] = UM_ANO
    return resposta


def _conta(identificador):
    conta = Conta.objects.filter(identificador=identificador, situacao=Conta.Situacao.ATIVA).first()
    if conta is None:
        raise Http404
    return conta


def _no_ar(endereco):
    pagina = (
        Pagina.objects.select_related("formulario", "conta", "logo")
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


def _do_recado(conta, pagina, envio=None):
    return {
        "pagina": pagina,
        "conta": conta,
        "formulario": pagina.formulario,
        "envio": envio,
        "cor": regras_de_cor.normalizar(pagina.cor)[1:],
        "botao": regras_de_cor.normalizar(pagina.cor_botao)[1:],
    }


def _enviada(request, conta, pagina, enviado, origem):
    """A página enviada pronta. Depois do envio, mostra o recado do formulário numa tela nossa."""
    if enviado:
        return render(request, "paginas/publico/recado.html", _do_recado(conta, pagina))
    ocultos = {"csrfmiddlewaretoken": get_token(request), "ficha": nova_ficha(), **origem}
    destino = reverse("paginas_publico:enviar", args=[conta.identificador, pagina.endereco])
    html = enviada.montar(pagina.html_publicado, destino=destino, ocultos=ocultos)
    return politica.aplicar(HttpResponse(html), politica.DA_ENVIADA)


@require_GET
@csp_override(politica.DA_PAGINA)
def pagina(request, conta, endereco):
    conta = _conta(conta)
    with usar_conta(conta):
        pagina = _no_ar(endereco)
        enviado = request.GET.get("ok") == "1"
        if not enviado and not ROBOS.search(request.META.get("HTTP_USER_AGENT", "")) and not _da_equipe(request, conta):
            servicos.registrar_visita(pagina)
        origem = {campo: request.GET.get(campo, "")[:80] for campo in UTM}
        if pagina.enviada:
            return _enviada(request, conta, pagina, enviado, origem)
        contexto = _contexto_publico(pagina, pagina.publicados, exemplo=False, origem=origem)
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
                    origem=envio.origem(),
                )
                return redirect(pagina.caminho_publico() + ("?ok=1" if pagina.enviada else "?ok=1#formulario"))
        if pagina.enviada:
            # A página é de fora: os erros aparecem numa tela nossa, com o caminho de volta.
            return render(request, "paginas/publico/recado.html", _do_recado(conta, pagina, envio=envio), status=400)
        contexto = _contexto_publico(pagina, pagina.publicados, envio=envio, exemplo=False)
        contexto["com_erro"] = True
        return render(request, "paginas/publico/pagina.html", contexto, status=400)
