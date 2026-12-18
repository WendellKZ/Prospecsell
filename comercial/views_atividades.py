from datetime import timedelta
from urllib.parse import urlencode

from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.db.models import Q
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST

from nucleo.acesso import exige_perfil

from . import acesso, agenda
from .forms import AtividadeForm, ConcluirForm
from .models import Atividade, Negocio
from .views import _pessoas_por_empresa, marcar

VISTAS = [("lista", "Lista"), ("dia", "Dia"), ("semana", "Semana"), ("feitas", "Feitas")]
PERIODOS = [(7, "7 dias"), (30, "30 dias"), (90, "90 dias")]


def _inteiro(valor):
    try:
        return int(valor)
    except (TypeError, ValueError):
        return None


@exige_perfil(*acesso.VENDAS)
def atividades(request):
    gere = acesso.gere(request)
    vista = request.GET.get("vista", "lista")
    if vista not in dict(VISTAS):
        vista = "lista"

    base = acesso.atividades_visiveis(request)
    quem = request.GET.get("quem", "") if gere else ""
    if quem == "todos":
        pass
    elif _inteiro(quem):
        base = base.filter(responsavel_id=_inteiro(quem))
    else:
        quem = ""
        base = base.filter(responsavel=request.user)

    dia = agenda.ler_dia(request.GET.get("data"))
    contexto = {
        "vista": vista,
        "vistas": VISTAS,
        "gere": gere,
        "quem": quem,
        "vendedores": acesso.vendedores(request.conta) if gere else [],
        "dia": dia,
        "dia_de_hoje": timezone.localdate(),
        "mostra_quem": quem == "todos",
    }

    if vista == "lista":
        listas = agenda.listas(base)
        for itens in listas.values():
            marcar(request, itens)
        contexto.update(listas)
    elif vista == "dia":
        contexto.update(
            do_dia=marcar(request, agenda.do_dia(base, dia)),
            anterior=dia - timedelta(days=1),
            seguinte=dia + timedelta(days=1),
        )
    elif vista == "semana":
        segunda, dias = agenda.da_semana(base, dia)
        contexto.update(
            dias=dias,
            segunda=segunda,
            domingo=segunda + timedelta(days=6),
            anterior=segunda - timedelta(days=7),
            seguinte=segunda + timedelta(days=7),
        )
    else:
        feitas = (
            base.filter(feita_em__isnull=False)
            .select_related("empresa", "negocio", "responsavel")
            .order_by("-feita_em", "-pk")
        )
        contexto["pagina"] = Paginator(feitas, 25).get_page(request.GET.get("pagina"))
    return render(request, "comercial/atividades.html", contexto)


def _atividade(request, pk):
    return get_object_or_404(
        acesso.atividades_visiveis(request).select_related("empresa", "negocio", "pessoa", "responsavel"),
        pk=pk,
    )


def _exigir_mudar(request, atividade):
    if not acesso.pode_mudar_atividade(request, atividade):
        raise PermissionDenied("Só o responsável pela atividade ou a gestão muda esta atividade.")


def _form(request, atividade, dados=None, iniciais=None):
    negocios = acesso.negocios_visiveis(request).filter(
        Q(situacao=Negocio.Situacao.ABERTO) | Q(pk=atividade.negocio_id)
    )
    return AtividadeForm(
        dados,
        instance=atividade,
        initial=iniciais,
        negocios=negocios,
        empresas=acesso.empresas_visiveis(request),
        pessoas=acesso.pessoas_visiveis(request),
        vendedores=acesso.vendedores(request.conta),
        escolhe_responsavel=acesso.gere(request),
    )


def _mapas(request, form):
    """Dados para o script do formulário: pessoas de cada empresa e a empresa de cada negócio."""
    return {
        "pessoas_por_empresa": _pessoas_por_empresa(request),
        "empresa_do_negocio": {
            str(pk): empresa for pk, empresa in form.fields["negocio"].queryset.values_list("pk", "empresa_id")
        },
    }


def _depois_de_salvar(atividade):
    if atividade.negocio_id:
        return redirect("comercial:negocio", pk=atividade.negocio_id)
    return redirect("comercial:empresa", pk=atividade.empresa_id)


@exige_perfil(*acesso.VENDAS)
def atividade_nova(request):
    agora = timezone.localtime()
    iniciais = {
        "tipo": request.GET.get("tipo") if request.GET.get("tipo") in Atividade.Tipo.values else Atividade.Tipo.LIGACAO,
        "data": agenda.ler_dia(request.GET.get("data")) if request.GET.get("data") else agora.date(),
        "hora": (agora + timedelta(hours=1)).replace(minute=0, second=0, microsecond=0).time(),
        "responsavel": request.user.pk,
    }
    negocio = acesso.negocios_visiveis(request).filter(pk=_inteiro(request.GET.get("negocio"))).first()
    if negocio:
        iniciais.update(negocio=negocio.pk, empresa=negocio.empresa_id, pessoa=negocio.pessoa_id)
    empresa = _inteiro(request.GET.get("empresa"))
    if not negocio and empresa and acesso.empresas_visiveis(request).filter(pk=empresa).exists():
        iniciais["empresa"] = empresa
    pessoa = _inteiro(request.GET.get("pessoa"))
    if pessoa and acesso.pessoas_visiveis(request).filter(pk=pessoa).exists():
        iniciais["pessoa"] = pessoa

    form = _form(request, Atividade(), request.POST or None, iniciais)
    if request.method == "POST" and form.is_valid():
        atividade = form.save(commit=False)
        atividade.criada_por = request.user
        if not acesso.gere(request):
            atividade.responsavel = request.user
        atividade.save()
        messages.success(request, "Atividade marcada.")
        return _depois_de_salvar(atividade)
    return render(
        request,
        "comercial/atividade_form.html",
        {"form": form, "continuacao": bool(request.GET.get("continua")), **_mapas(request, form)},
    )


@exige_perfil(*acesso.VENDAS)
def atividade(request, pk):
    atividade = _atividade(request, pk)
    _exigir_mudar(request, atividade)
    form = _form(request, atividade, request.POST or None)
    if request.method == "POST" and form.is_valid():
        atividade = form.save()
        messages.success(request, "Atividade salva.")
        return _depois_de_salvar(atividade)
    return render(
        request,
        "comercial/atividade_form.html",
        {"form": form, "atividade": atividade, **_mapas(request, form)},
    )


@exige_perfil(*acesso.VENDAS)
def atividade_concluir(request, pk):
    atividade = _atividade(request, pk)
    _exigir_mudar(request, atividade)
    if atividade.feita:
        messages.info(request, "Essa atividade já estava concluída.")
        return _depois_de_salvar(atividade)
    form = ConcluirForm(request.POST if request.method == "POST" else None)
    if request.method == "POST" and form.is_valid():
        agenda.concluir(atividade, form.cleaned_data["resultado"])
        if request.POST.get("depois") == "proxima":
            # Concluir oferece marcar a seguinte, já com o negócio, a empresa e a pessoa.
            consulta = {"continua": 1, "empresa": atividade.empresa_id}
            if atividade.negocio_id and atividade.negocio.aberto:
                consulta["negocio"] = atividade.negocio_id
            if atividade.pessoa_id:
                consulta["pessoa"] = atividade.pessoa_id
            messages.success(request, "Atividade concluída. Marque a próxima.")
            return redirect(f"{reverse('comercial:atividade_nova')}?{urlencode(consulta)}")
        messages.success(request, "Atividade concluída.")
        return _depois_de_salvar(atividade)
    return render(request, "comercial/atividade_concluir.html", {"form": form, "atividade": atividade})


@require_POST
@exige_perfil(*acesso.VENDAS)
def atividade_acao(request, pk):
    atividade = _atividade(request, pk)
    _exigir_mudar(request, atividade)
    acao = request.POST.get("acao")
    if acao == "reabrir":
        agenda.reabrir(atividade)
        messages.success(request, "Atividade reaberta.")
        return redirect("comercial:atividade", pk=atividade.pk)
    if acao == "excluir":
        destino = _depois_de_salvar(atividade)
        atividade.delete()
        messages.success(request, "Atividade excluída.")
        return destino
    raise Http404


@exige_perfil(*acesso.GESTAO)
def atividades_relatorio(request):
    """Para a gestão: atividades feitas por vendedor no período."""
    dias = _inteiro(request.GET.get("dias"))
    if dias not in dict(PERIODOS):
        dias = 30
    desde, _ = agenda.limites(timezone.localdate() - timedelta(days=dias - 1))
    tipos, linhas = agenda.feitas_por_vendedor(list(acesso.vendedores(request.conta)), desde)
    return render(
        request,
        "comercial/atividades_relatorio.html",
        {
            "tipos": tipos,
            "linhas": linhas,
            "dias": dias,
            "periodos": PERIODOS,
            "desde": desde,
            "total": sum(linha["total"] for linha in linhas),
        },
    )
