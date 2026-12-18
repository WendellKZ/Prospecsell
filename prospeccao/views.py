from django.contrib import messages
from django.core.paginator import Paginator
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from comercial import acesso as comercial
from comercial.views import _empresa
from identidade.models import Vinculo
from identidade.servicos import RegraQuebrada
from nucleo import cofre
from nucleo.acesso import exige_perfil

from . import servicos, speedio
from .forms import CnpjsForm, ConectarForm, ListaForm, OpcoesForm
from .models import Consulta, Lote
from .tarefas import andar_fila

ADMIN = (Vinculo.Perfil.ADMIN,)
S = Consulta.Situacao


def _dados(request):
    return request.POST if request.method == "POST" else None


def _uso(con):
    usadas = servicos.usadas_no_mes()
    return {"usadas": usadas, "teto": con.teto_mensal, "restam": max(0, con.teto_mensal - usadas)}


def _andar(request):
    """Chama a fila e devolve a frase do que aconteceu."""
    resultado = andar_fila.enqueue(request.conta.pk)
    saida = getattr(resultado, "return_value", None) if resultado.is_finished else None
    if not saida:
        return "A fila da Speedio foi chamada."
    feitas, ficaram, motivo = saida
    frase = f"{feitas} consultas feitas agora. {ficaram} seguem na fila."
    return f"{frase} {motivo}" if motivo else frase


@exige_perfil(*comercial.GESTAO)
def painel(request):
    con = servicos.conexao()
    form = CnpjsForm(
        _dados(request), request.FILES if request.method == "POST" else None, vendedores=comercial.vendedores(request.conta)
    )
    if request.method == "POST" and form.is_valid():
        d = form.cleaned_data
        try:
            lote, pulados = servicos.criar_lote(
                d["validos"], d["origem"], request.user, d["nome"], d["responsavel"], d["criar_negocio"]
            )
        except RegraQuebrada as erro:
            form.add_error(None, str(erro))
        else:
            partes = [f"{lote.consultas.count()} empresas entraram na fila"]
            if pulados:
                partes.append(f"{pulados} já tinham sido consultadas ou já estavam na fila")
            if d["invalidos"] == 1:
                partes.append("1 CNPJ inválido ficou de fora")
            elif d["invalidos"]:
                partes.append(f"{d['invalidos']} CNPJs inválidos ficaram de fora")
            messages.success(request, ", ".join(partes) + ". " + _andar(request))
            return redirect("prospeccao:lote", pk=lote.pk)
    lotes = list(Lote.objects.select_related("criado_por")[:15])
    numeros = servicos.numeros_dos_lotes(lotes)
    for lote in lotes:
        lote.numeros = numeros.get(lote.pk, {})
    return render(
        request,
        "prospeccao/painel.html",
        {
            "con": con,
            "uso": _uso(con),
            "form": form,
            "lotes": lotes,
            "fila": Consulta.objects.filter(situacao=S.FILA).count(),
            "admin": request.vinculo.perfil == Vinculo.Perfil.ADMIN,
        },
    )


@exige_perfil(*comercial.GESTAO)
def lote(request, pk):
    lote = get_object_or_404(Lote.objects.select_related("responsavel", "criado_por"), pk=pk)
    consultas = lote.consultas.select_related("empresa").order_by("pk")
    return render(
        request,
        "prospeccao/lote.html",
        {
            "lote": lote,
            "numeros": servicos.numeros_dos_lotes([lote]).get(lote.pk, {}),
            "pagina": Paginator(consultas, 50).get_page(request.GET.get("pagina")),
        },
    )


@exige_perfil(*comercial.GESTAO)
def listas(request):
    """As listas que a pessoa montou na Speedio, para trazer inteiras."""
    con = servicos.conexao()
    vendedores = comercial.vendedores(request.conta)
    if request.method == "POST":
        form = ListaForm(request.POST, vendedores=vendedores)
        if form.is_valid():
            d = form.cleaned_data
            try:
                lote, total = servicos.criar_lote_da_lista(
                    d["lista"], d["nome"], request.user, d["responsavel"], d["criar_negocio"]
                )
            except (RegraQuebrada, speedio.Erro) as erro:
                messages.error(request, f"Não deu para trazer a lista: {erro}")
            else:
                quantas = lote.consultas.count()
                aviso = f"{quantas} empresas da lista entraram na fila."
                if total and total > quantas:
                    aviso += f" A lista tem {total}; cada leva traz até {servicos.MAXIMO_POR_LOTE}."
                messages.success(request, f"{aviso} {_andar(request)}")
                return redirect("prospeccao:lote", pk=lote.pk)
        else:
            messages.error(request, "Escolha uma lista para trazer.")
        return redirect("prospeccao:listas")
    try:
        pagina = max(1, int(request.GET.get("pagina", 1)))
    except ValueError:
        pagina = 1
    achadas, erro = [], ""
    if con.ativa:
        try:
            achadas = servicos.listas_da_speedio(pagina, request.GET.get("q", "").strip()[:80])
        except (RegraQuebrada, speedio.Erro) as falha:
            erro = str(falha)
    return render(
        request,
        "prospeccao/listas.html",
        {
            "con": con,
            "listas": achadas,
            "erro": erro,
            "pagina": pagina,
            "busca": request.GET.get("q", "").strip(),
            "form": ListaForm(vendedores=vendedores),
        },
    )


@require_POST
@exige_perfil(*comercial.GESTAO)
def fila(request):
    messages.success(request, _andar(request))
    return redirect("prospeccao:painel")


@require_POST
@exige_perfil(*comercial.VENDAS)
def enriquecer(request, pk):
    empresa = _empresa(request, pk)  # só as empresas que a pessoa enxerga
    try:
        consulta = servicos.enriquecer(empresa, request.user)
    except RegraQuebrada as erro:
        messages.error(request, str(erro))
        return redirect("comercial:empresa", pk=empresa.pk)
    if consulta.situacao == S.FEITA:
        pessoas = consulta.pessoas_criadas
        extra = f" {pessoas} {'decisor entrou' if pessoas == 1 else 'decisores entraram'} como pessoa." if pessoas else ""
        messages.success(request, f"Dados da Speedio aplicados. Só os campos vazios foram preenchidos.{extra}")
    elif consulta.situacao == S.NAO_ACHOU:
        messages.warning(request, "A Speedio não encontrou esta empresa pelo CNPJ.")
    else:
        messages.error(request, f"A consulta à Speedio falhou: {consulta.erro}")
    return redirect("comercial:empresa", pk=empresa.pk)


@exige_perfil(*ADMIN)
def conexao(request):
    con = servicos.conexao()
    conectar = ConectarForm(prefix="c")
    opcoes = OpcoesForm(instance=con, prefix="o")
    if request.method == "POST":
        acao = request.POST.get("acao")
        if acao == "conectar":
            conectar = ConectarForm(request.POST, prefix="c")
            if conectar.is_valid():
                certo, frase = servicos.conectar(
                    conectar.cleaned_data["token"], conectar.cleaned_data["renovacao"], request.user
                )
                (messages.success if certo else messages.error)(request, frase)
                return redirect("prospeccao:conexao")
        elif acao == "opcoes":
            opcoes = OpcoesForm(request.POST, instance=con, prefix="o")
            if opcoes.is_valid():
                opcoes.save()
                messages.success(request, "Opções salvas.")
                return redirect("prospeccao:conexao")
        elif acao == "testar":
            certo, frase = servicos.testar(con)
            (messages.success if certo else messages.error)(request, frase)
            return redirect("prospeccao:conexao")
        elif acao == "desligar":
            servicos.desligar(request.user)
            messages.success(request, "Speedio desligada. Os tokens foram apagados daqui.")
            return redirect("prospeccao:conexao")
    return render(
        request,
        "prospeccao/conexao.html",
        {"con": con, "conectar": conectar, "opcoes": opcoes, "uso": _uso(con), "sem_chave": not cofre.tem_chave()},
    )
