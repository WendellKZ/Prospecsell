import json

from django.conf import settings
from django.contrib import messages
from django.db.models import Count, Q
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from identidade.servicos import RegraQuebrada
from nucleo.acesso import exige_perfil

from . import envio as envios
from . import fluxos
from .acesso import PERFIS
from .forms import FluxoForm, PassoEmailForm, PassoForm
from .models import Contato, Envio, Etiqueta, Fluxo, Inscricao, Passo
from .tarefas import enviar_fila
from .views import _dados, _pagina

T = Passo.Tipo


def _fluxo(pk):
    return get_object_or_404(Fluxo.objects.select_related("etiqueta", "segmento"), pk=pk)


def _passo(pk):
    return get_object_or_404(Passo.objects.select_related("fluxo", "campanha", "etiqueta", "usuario"), pk=pk)


@exige_perfil(*PERFIS)
def lista(request):
    todos = list(Fluxo.objects.select_related("etiqueta", "segmento").annotate(n_passos=Count("passos")))
    numeros = fluxos.numeros(todos)
    for fluxo in todos:
        fluxo.numeros = numeros[fluxo.pk]
    return render(request, "marketing/fluxos.html", {"fluxos": todos})


def _form_do_fluxo(request, fluxo=None):
    form = FluxoForm(_dados(request), instance=fluxo)
    if request.method == "POST" and form.is_valid():
        novo = fluxo is None
        fluxo = form.save(commit=False)
        if novo:
            fluxo.criado_por = request.user
        fluxo.save()
        messages.success(request, "Fluxo criado. Agora inclua os passos." if novo else "Fluxo salvo.")
        return redirect("marketing:fluxo", pk=fluxo.pk)
    return render(
        request, "marketing/fluxo_form.html", {"form": form, "fluxo": fluxo, "etiquetas": Etiqueta.objects.all()}
    )


@exige_perfil(*PERFIS)
def novo(request):
    return _form_do_fluxo(request)


@require_POST
@exige_perfil(*PERFIS)
def novo_de_boas_vindas(request):
    fluxo = fluxos.criar_boas_vindas(request.user)
    messages.success(request, "Fluxo de boas-vindas criado em rascunho. Revise os três e-mails e ligue quando quiser.")
    return redirect("marketing:fluxo", pk=fluxo.pk)


@exige_perfil(*PERFIS)
def editar(request, pk):
    fluxo = _fluxo(pk)
    if fluxo.ativo:
        messages.error(request, "Pause o fluxo para mudar o começo dele.")
        return redirect("marketing:fluxo", pk=fluxo.pk)
    return _form_do_fluxo(request, fluxo)


@exige_perfil(*PERFIS)
def fluxo(request, pk):
    fluxo = _fluxo(pk)
    passos = fluxos.passos_do(fluxo)
    campanhas = [p.campanha for p in passos if p.campanha_id]
    gerados = envios.negocios_gerados(campanhas)
    entregues = 0
    for passo in passos:
        if passo.campanha_id:
            passo.numeros = envios.resultado(passo.campanha)
            entregues += passo.numeros["enviados"]
    # Quantos contatos esperam em cada passo (a posição aponta o próximo a fazer).
    parados = dict(
        fluxo.inscricoes.filter(situacao=Inscricao.Situacao.ATIVA).order_by().values_list("posicao").annotate(n=Count("pk"))
    )
    for n, passo in enumerate(passos):
        passo.esperando = parados.get(n + 1, 0) if passo.tipo == T.ESPERAR else 0
    return render(
        request,
        "marketing/fluxo.html",
        {
            "fluxo": fluxo,
            "passos": passos,
            "tipos": Passo.Tipo.choices,
            "numeros": fluxos.numeros([fluxo])[fluxo.pk],
            "entregues": entregues,
            "negocios": sum(g["negocios"] for g in gerados.values()),
            "vendas": sum(g["vendas"] for g in gerados.values()),
            "faltas": [] if fluxo.ativo else fluxos.conferir(fluxo),
            "pagina": _pagina(request, fluxo.inscricoes.select_related("contato")),
            "total_de_passos": len(passos),
            "em_teste": settings.DEBUG,
        },
    )


@require_POST
@exige_perfil(*PERFIS)
def acao(request, pk):
    fluxo = _fluxo(pk)
    pedido = request.POST.get("acao")
    try:
        if pedido == "ativar":
            fluxos.ativar(fluxo, request.user)
            enviar_fila.enqueue(request.conta.pk)
            messages.success(request, "Fluxo ligado. Quem cumprir o começo entra sozinho.")
        elif pedido == "pausar":
            fluxos.pausar(fluxo, request.user)
            messages.success(request, "Fluxo pausado. Quem está no meio espera até ele ser ligado de novo.")
        elif pedido == "excluir":
            fluxos.excluir(fluxo, request.user)
            messages.success(request, "Fluxo excluído.")
            return redirect("marketing:fluxos")
        elif pedido == "adiantar" and settings.DEBUG:
            quantos = fluxos.adiantar_esperas(fluxo)
            enviar_fila.enqueue(request.conta.pk)
            gente = "1 contato" if quantos == 1 else f"{quantos} contatos"
            messages.success(request, f"Esperas adiantadas para {gente} (só em desenvolvimento).")
        else:
            raise Http404
    except RegraQuebrada as erro:
        messages.error(request, str(erro))
    return redirect("marketing:fluxo", pk=fluxo.pk)


def _editor_de_email(request, fluxo, passo=None):
    campanha = passo.campanha if passo else None
    iniciais = {"assunto": campanha.assunto, "pre_cabecalho": campanha.pre_cabecalho} if campanha else None
    form = PassoEmailForm(_dados(request), initial=iniciais)
    if request.method == "POST" and form.is_valid():
        d = form.cleaned_data
        if passo:
            fluxos.mudar_email_do_passo(passo, d["assunto"], d["pre_cabecalho"], d["blocos"])
        else:
            fluxos.novo_passo_de_email(fluxo, d["assunto"], d["pre_cabecalho"], d["blocos"], request.user)
        messages.success(request, "E-mail do fluxo salvo.")
        return redirect("marketing:fluxo", pk=fluxo.pk)
    blocos = campanha.blocos if campanha else []
    if request.method == "POST":
        try:  # devolve à tela o que a pessoa montou, mesmo com erro
            blocos = json.loads(request.POST.get("blocos") or "[]")
        except ValueError:
            blocos = []
    return render(
        request,
        "marketing/passo_email_form.html",
        {"form": form, "fluxo": fluxo, "passo": passo, "blocos": blocos, "tipos": envios.regras_dos_blocos.TIPOS},
    )


def _editor_de_passo(request, fluxo, tipo, passo=None):
    if tipo == T.EMAIL:
        return _editor_de_email(request, fluxo, passo)
    form = PassoForm(_dados(request), tipo=tipo, conta=request.conta, passo=passo)
    if request.method == "POST" and form.is_valid():
        campos = form.campos_do_passo()
        if passo:
            for campo, valor in campos.items():
                setattr(passo, campo, valor)
            passo.save()
        else:
            fluxos.novo_passo(fluxo, tipo, **campos)
        messages.success(request, "Passo salvo.")
        return redirect("marketing:fluxo", pk=fluxo.pk)
    return render(
        request,
        "marketing/passo_form.html",
        {"form": form, "fluxo": fluxo, "passo": passo, "tipo": Passo.Tipo(tipo).label, "etiquetas": Etiqueta.objects.all()},
    )


@exige_perfil(*PERFIS)
def passo_novo(request, pk):
    fluxo = _fluxo(pk)
    tipo = request.GET.get("tipo")
    if tipo not in Passo.Tipo.values:
        raise Http404
    try:
        fluxos.exigir_parado(fluxo)
        if fluxo.passos.count() >= fluxos.MAXIMO_DE_PASSOS:
            raise RegraQuebrada(f"O fluxo pode ter até {fluxos.MAXIMO_DE_PASSOS} passos.")
    except RegraQuebrada as erro:
        messages.error(request, str(erro))
        return redirect("marketing:fluxo", pk=fluxo.pk)
    return _editor_de_passo(request, fluxo, tipo)


@exige_perfil(*PERFIS)
def passo_editar(request, pk):
    passo = _passo(pk)
    if passo.fluxo.ativo:
        messages.error(request, "Pause o fluxo para mudar os passos.")
        return redirect("marketing:fluxo", pk=passo.fluxo_id)
    return _editor_de_passo(request, passo.fluxo, passo.tipo, passo)


@require_POST
@exige_perfil(*PERFIS)
def passo_acao(request, pk):
    passo = _passo(pk)
    pedido = request.POST.get("acao")
    try:
        if pedido in ("subir", "descer"):
            fluxos.mover_passo(passo, pedido)
        elif pedido == "excluir":
            fluxos.excluir_passo(passo)
            messages.success(request, "Passo excluído.")
        else:
            raise Http404
    except RegraQuebrada as erro:
        messages.error(request, str(erro))
    return redirect("marketing:fluxo", pk=passo.fluxo_id)
