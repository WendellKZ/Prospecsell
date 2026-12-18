"""Configuração da área comercial: funis, etapas, motivos de perda e cadastro de empresas. Só o administrador."""

from django.contrib import messages
from django.db.models import Count, Max, Q
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from identidade.models import Vinculo
from identidade.servicos import RegraQuebrada
from nucleo.acesso import exige_perfil
from nucleo.models import Registro, registrar

from . import cadastro, servicos
from .forms import CadastroDeEmpresasForm, EtapaForm, FunilForm, MotivoForm, NovoFunilForm
from .models import CAMPOS_EXIGIVEIS, Etapa, Funil, MotivoDePerda, Negocio

ADMIN = Vinculo.Perfil.ADMIN
VIVOS = [Negocio.Situacao.ABERTO, Negocio.Situacao.CONGELADO]


def _anotar(request, texto):
    registrar(request.conta, request.user, Registro.Acao.CONFIG, texto)


@exige_perfil(ADMIN)
def funis(request):
    form = NovoFunilForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        funil = servicos.criar_funil(form.cleaned_data["nome"])
        _anotar(request, f"Funil criado: {funil.nome}")
        messages.success(request, "Funil criado com as seis etapas de partida. Ajuste como quiser.")
        return redirect("comercial:config_funil", pk=funil.pk)
    lista = Funil.objects.annotate(
        n_etapas=Count("etapas", distinct=True),
        n_abertos=Count("negocios", filter=Q(negocios__situacao__in=VIVOS), distinct=True),
    )
    return render(request, "comercial/config_funis.html", {"funis": lista, "form": form})


@exige_perfil(ADMIN)
def funil(request, pk):
    funil = get_object_or_404(Funil, pk=pk)
    form = FunilForm(request.POST or None, instance=funil)
    if request.method == "POST" and form.is_valid():
        if form.has_changed():
            form.save()
            _anotar(request, f"Funil alterado: {funil.nome}")
        messages.success(request, "Funil salvo.")
        return redirect("comercial:config_funil", pk=funil.pk)
    etapas = funil.etapas.annotate(
        n_abertos=Count("negocios", filter=Q(negocios__situacao__in=VIVOS))
    ).order_by("ordem", "pk")
    return render(
        request,
        "comercial/config_funil.html",
        {"funil": funil, "form": form, "etapas": etapas, "tem_negocios": funil.negocios.exists()},
    )


@require_POST
@exige_perfil(ADMIN)
def funil_excluir(request, pk):
    funil = get_object_or_404(Funil, pk=pk)
    nome = funil.nome
    try:
        servicos.excluir_funil(funil)
    except RegraQuebrada as erro:
        messages.error(request, str(erro))
        return redirect("comercial:config_funil", pk=pk)
    _anotar(request, f"Funil excluído: {nome}")
    messages.success(request, f"Funil {nome} excluído.")
    return redirect("comercial:config_funis")


@exige_perfil(ADMIN)
def etapa_nova(request, pk):
    funil = get_object_or_404(Funil, pk=pk)
    form = EtapaForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        etapa = form.save(commit=False)
        etapa.funil = funil
        etapa.ordem = (funil.etapas.aggregate(m=Max("ordem"))["m"] or 0) + 1
        etapa.save()
        _anotar(request, f"Etapa criada em {funil.nome}: {etapa.nome}")
        messages.success(request, "Etapa criada no fim do funil.")
        return redirect("comercial:config_funil", pk=funil.pk)
    return render(request, "comercial/config_etapa_form.html", {"form": form, "funil": funil})


@exige_perfil(ADMIN)
def etapa(request, pk):
    etapa = get_object_or_404(Etapa.objects.select_related("funil"), pk=pk)
    form = EtapaForm(request.POST or None, instance=etapa)
    if request.method == "POST" and form.is_valid():
        if form.has_changed():
            form.save()
            _anotar(request, f"Etapa alterada em {etapa.funil.nome}: {etapa.nome}")
        messages.success(request, "Etapa salva.")
        return redirect("comercial:config_funil", pk=etapa.funil_id)
    return render(
        request, "comercial/config_etapa_form.html", {"form": form, "funil": etapa.funil, "etapa": etapa}
    )


@require_POST
@exige_perfil(ADMIN)
def etapa_acao(request, pk):
    etapa = get_object_or_404(Etapa.objects.select_related("funil"), pk=pk)
    funil, nome, acao = etapa.funil, etapa.nome, request.POST.get("acao")
    try:
        if acao == "subir":
            servicos.trocar_ordem(etapa, -1)
        elif acao == "descer":
            servicos.trocar_ordem(etapa, 1)
        elif acao == "excluir":
            servicos.excluir_etapa(etapa)
            _anotar(request, f"Etapa excluída de {funil.nome}: {nome}")
            messages.success(request, f"Etapa {nome} excluída.")
        else:
            raise Http404
    except RegraQuebrada as erro:
        messages.error(request, str(erro))
    return redirect("comercial:config_funil", pk=funil.pk)


@exige_perfil(ADMIN)
def motivos(request):
    form = MotivoForm(request.POST or None)
    if request.method == "POST" and request.POST.get("acao") in ("ativar", "desativar", "renomear"):
        motivo = get_object_or_404(MotivoDePerda, pk=request.POST.get("motivo") or 0)
        acao = request.POST["acao"]
        if acao == "renomear":
            nome = request.POST.get("nome", "").strip()[:80]
            if nome and nome != motivo.nome:
                _anotar(request, f"Motivo de perda renomeado: {motivo.nome} para {nome}")
                motivo.nome = nome
                motivo.save(update_fields=["nome"])
        else:
            motivo.ativo = acao == "ativar"
            motivo.save(update_fields=["ativo"])
            _anotar(request, f"Motivo de perda {'ativado' if motivo.ativo else 'desativado'}: {motivo.nome}")
        return redirect("comercial:config_motivos")
    if request.method == "POST" and form.is_valid():
        motivo = form.save(commit=False)
        motivo.ordem = (MotivoDePerda.objects.aggregate(m=Max("ordem"))["m"] or 0) + 1
        motivo.save()
        _anotar(request, f"Motivo de perda criado: {motivo.nome}")
        messages.success(request, "Motivo criado.")
        return redirect("comercial:config_motivos")
    return render(
        request, "comercial/config_motivos.html", {"motivos": MotivoDePerda.objects.all(), "form": form}
    )


@exige_perfil(ADMIN)
def cadastro_de_empresas(request):
    """O que a conta exige de quem cadastra uma empresa à mão."""
    regras = cadastro.regras()
    form = CadastroDeEmpresasForm(request.POST or None, instance=regras)
    if request.method == "POST" and form.is_valid():
        if form.has_changed():
            form.save()
            nomes = dict(CAMPOS_EXIGIVEIS)
            exigidos = ", ".join(nomes[c] for c in form.cleaned_data["exigidos"]) or "só o nome"
            _anotar(request, f"Cadastro de empresas alterado. Exigidos: {exigidos}")
        messages.success(request, "Regras do cadastro salvas.")
        return redirect("comercial:config_cadastro")
    return render(request, "comercial/config_cadastro.html", {"form": form})
