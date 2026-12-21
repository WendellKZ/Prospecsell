"""Painel da plataforma: só a equipe do Prospecsell.

Aqui se criam, acompanham, suspendem e excluem contas. O painel não abre os
dados de negócio de nenhuma conta.
"""

from django.contrib import messages
from django.db import transaction
from django.db.models import Count, Q
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from identidade import servicos
from identidade.models import Conta, Usuario, Vinculo
from nucleo.acesso import exige_plataforma
from nucleo.models import Registro, registrar

from .forms import ConviteAdminForm, EditarContaForm, ExcluirForm, NovaContaForm, SuspenderForm
from .models import AcaoDaPlataforma, anotar

CHAVE_DO_LINK = "ps_link_da_plataforma"


@exige_plataforma
def contas(request):
    lista = Conta.objects.annotate(
        pessoas=Count("vinculos", filter=Q(vinculos__ativo=True))
    )
    busca = request.GET.get("q", "").strip()
    if busca:
        lista = lista.filter(Q(nome__icontains=busca) | Q(identificador__icontains=busca))
    situacao = request.GET.get("situacao", "")
    if situacao in Conta.Situacao.values:
        lista = lista.filter(situacao=situacao)

    return render(
        request,
        "bastidores/contas.html",
        {
            "contas": lista,
            "busca": busca,
            "situacao": situacao,
            "situacoes": Conta.Situacao.choices,
            "total": Conta.objects.count(),
            "ativas": Conta.objects.filter(situacao=Conta.Situacao.ATIVA).count(),
            "suspensas": Conta.objects.filter(situacao=Conta.Situacao.SUSPENSA).count(),
            "pessoas": Vinculo.objects.filter(ativo=True).count(),
            "acoes": AcaoDaPlataforma.objects.all()[:8],
        },
    )


@exige_plataforma
def nova(request):
    form = NovaContaForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        with transaction.atomic():
            conta = form.save()
            _, link = servicos.convidar(
                conta,
                form.cleaned_data["email_admin"],
                Vinculo.Perfil.ADMIN,
                por=None,
                request=request,
            )
            anotar(request.user, conta, f"Conta criada; convite para {form.cleaned_data['email_admin']}")
        request.session[CHAVE_DO_LINK] = {"email": form.cleaned_data["email_admin"], "link": link}
        messages.success(request, f"Conta {conta.nome} criada.")
        return redirect("bastidores:conta", pk=conta.pk)
    return render(request, "bastidores/nova.html", {"form": form})


@exige_plataforma
def conta(request, pk):
    conta = get_object_or_404(Conta, pk=pk)
    form = EditarContaForm(request.POST or None, instance=conta)
    if request.method == "POST" and form.is_valid():
        if form.has_changed():
            form.save()
            rotulos = ", ".join(str(form.fields[c].label).lower() for c in form.changed_data)
            anotar(request.user, conta, f"Alterado: {rotulos}")
            registrar(conta, None, Registro.Acao.PLATAFORMA, f"A plataforma alterou: {rotulos}")
        messages.success(request, "Conta salva.")
        return redirect("bastidores:conta", pk=conta.pk)

    admins = Vinculo.objects.filter(
        conta=conta, perfil=Vinculo.Perfil.ADMIN, ativo=True
    ).select_related("usuario")
    return render(
        request,
        "bastidores/conta.html",
        {
            "conta": conta,
            "form": form,
            "lugares": servicos.lugares(conta),
            "admins": admins,
            "convites": servicos.convites_pendentes(conta).filter(perfil=Vinculo.Perfil.ADMIN),
            "suspender": SuspenderForm(),
            "convidar": ConviteAdminForm(),
            "excluir": ExcluirForm(conta=conta),
            "link_novo": request.session.pop(CHAVE_DO_LINK, None),
        },
    )


@require_POST
@exige_plataforma
def situacao(request, pk):
    conta = get_object_or_404(Conta, pk=pk)
    if request.POST.get("acao") == "reativar":
        conta.situacao = Conta.Situacao.ATIVA
        conta.motivo_suspensao = ""
        conta.suspensa_em = None
        conta.save(update_fields=["situacao", "motivo_suspensao", "suspensa_em"])
        anotar(request.user, conta, "Conta reativada")
        registrar(conta, None, Registro.Acao.PLATAFORMA, "Conta reativada pela plataforma")
        messages.success(request, "Conta reativada.")
    else:
        form = SuspenderForm(request.POST)
        if not form.is_valid():
            messages.error(request, "Informe o motivo da suspensão.")
            return redirect("bastidores:conta", pk=conta.pk)
        conta.situacao = Conta.Situacao.SUSPENSA
        conta.motivo_suspensao = form.cleaned_data["motivo"]
        conta.suspensa_em = timezone.now()
        conta.save(update_fields=["situacao", "motivo_suspensao", "suspensa_em"])
        anotar(request.user, conta, f"Conta suspensa: {conta.motivo_suspensao}")
        registrar(conta, None, Registro.Acao.PLATAFORMA, "Conta suspensa pela plataforma")
        messages.success(request, "Conta suspensa. Ninguém entra nela até ser reativada.")
    return redirect("bastidores:conta", pk=conta.pk)


@require_POST
@exige_plataforma
def convidar_admin(request, pk):
    conta = get_object_or_404(Conta, pk=pk)
    form = ConviteAdminForm(request.POST)
    if not form.is_valid():
        messages.error(request, "Informe um e-mail válido.")
        return redirect("bastidores:conta", pk=conta.pk)
    try:
        _, link = servicos.convidar(
            conta, form.cleaned_data["email"], Vinculo.Perfil.ADMIN, por=None, request=request
        )
    except servicos.RegraQuebrada as erro:
        messages.error(request, str(erro))
    else:
        anotar(request.user, conta, f"Convite de administrador para {form.cleaned_data['email']}")
        request.session[CHAVE_DO_LINK] = {"email": form.cleaned_data["email"], "link": link}
        messages.success(request, "Convite enviado.")
    return redirect("bastidores:conta", pk=conta.pk)


@require_POST
@exige_plataforma
def excluir(request, pk):
    conta = get_object_or_404(Conta, pk=pk)
    form = ExcluirForm(request.POST, conta=conta)
    if not form.is_valid():
        messages.error(request, form.errors["confirmar"][0])
        return redirect("bastidores:conta", pk=conta.pk)

    with transaction.atomic():
        anotar(request.user, conta, "Conta excluída com todos os dados")
        pessoas = list(
            Usuario.objects.filter(vinculos__conta=conta, is_staff=False).values_list("pk", flat=True)
        )
        nome = conta.nome
        conta.delete()  # leva junto tudo o que é da conta
        # Quem só existia nessa conta sai do sistema também.
        Usuario.objects.filter(pk__in=pessoas, vinculos__isnull=True).delete()
    messages.success(request, f"Conta {nome} excluída com todos os dados.")
    return redirect("bastidores:contas")


@exige_plataforma
def perguntas(request):
    """O que os clientes perguntaram ao Tino.

    A lista das sem resposta é a pauta do suporte: cada linha ali é um buraco
    no manual. Só a pergunta e a tela aparecem — nada do negócio do cliente.
    """
    from ajuda.models import PerguntaDoCliente

    aba = request.GET.get("aba", "sem-resposta")
    if aba not in ("sem-resposta", "respondidas", "todas"):
        aba = "sem-resposta"
    busca = (request.GET.get("q") or "").strip()

    linhas = PerguntaDoCliente.objects.select_related("conta", "usuario")
    if aba == "sem-resposta":
        linhas = linhas.filter(achou=False)
    elif aba == "respondidas":
        linhas = linhas.filter(achou=True)
    if busca:
        linhas = linhas.filter(pergunta__icontains=busca)

    desde = timezone.now() - timezone.timedelta(days=30)
    do_mes = PerguntaDoCliente.objects.filter(em__gte=desde)
    total = do_mes.count()
    sem = do_mes.filter(achou=False).count()

    repetidas = (
        PerguntaDoCliente.objects.filter(achou=False, em__gte=desde)
        .values("pergunta")
        .annotate(quantas=Count("pk"))
        .order_by("-quantas", "pergunta")[:10]
    )

    return render(request, "bastidores/perguntas.html", {
        "aba": aba, "busca": busca, "linhas": linhas[:300],
        "total": total, "sem": sem,
        "acerto": round(100 * (total - sem) / total) if total else 0,
        "repetidas": repetidas,
    })
