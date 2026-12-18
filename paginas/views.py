import json

from django.contrib import messages
from django.core.paginator import Paginator
from django.db.models import Count
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.clickjacking import xframe_options_sameorigin
from django.views.decorators.csp import csp_override
from django.views.decorators.http import require_POST

from identidade.servicos import RegraQuebrada
from nucleo.acesso import exige_perfil

from . import assistente, politica, servicos
from . import blocos as regras
from .acesso import PERFIS
from .forms import AssistenteForm, EnvioForm, FormularioForm, PaginaForm, nova_ficha
from .models import CAMPOS, Formulario, Pagina, Resposta

POR_PAGINA = 25


def _pagina(pk):
    return get_object_or_404(Pagina.objects.select_related("formulario"), pk=pk)


def _taxa(valor):
    return None if valor is None else f"{valor * 100:.1f}".replace(".", ",") + "%"


def _contexto_publico(pagina, blocos, envio=None, exemplo=True):
    """O que o template da página pública precisa. Usado no ar e nas prévias."""
    formulario = pagina.formulario
    return {
        "pagina": pagina,
        "conta": pagina.conta if pagina.conta_id else None,
        "blocos": regras.preparar(blocos),
        "formulario": formulario,
        "envio": envio or (EnvioForm(formulario, initial={"ficha": nova_ficha()}) if formulario else None),
        "exemplo": exemplo,
    }


# --- páginas -----------------------------------------------------------------------------


@exige_perfil(*PERFIS)
def paginas(request):
    todas = list(Pagina.objects.select_related("formulario"))
    numeros = servicos.numeros_de_todas()
    media = servicos.media_da_conta()
    visitas = envios = 0
    for pagina in todas:
        n = numeros.get(pagina.pk, {"visitas": 0, "envios": 0, "taxa": None})
        pagina.n = n
        pagina.taxa = _taxa(n["taxa"])
        pagina.nota = servicos.conselheiro.analisar(pagina)["nota"]
        visitas += n["visitas"]
        envios += n["envios"]
    return render(
        request,
        "paginas/paginas.html",
        {
            "paginas": todas,
            "no_ar": sum(1 for p in todas if p.no_ar),
            "visitas": visitas,
            "envios": envios,
            "taxa": _taxa((envios / visitas) if visitas else None),
            "media": _taxa(media),
        },
    )


@exige_perfil(*PERFIS)
def pagina_nova(request):
    form = AssistenteForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        d = form.cleaned_data
        pagina = servicos.criar_com_assistente(
            nome=d["nome"],
            objetivo=d["objetivo"],
            oferta=d["oferta"],
            publico=d["publico"],
            tom=d["tom"],
            tema=d["tema"],
            formulario=d["formulario"],
            por=request.user,
            conta=request.conta,
        )
        messages.success(
            request,
            "O assistente montou a página. Troque os textos entre colchetes pelo seu conteúdo e publique.",
        )
        return redirect("paginas:pagina_editar", pagina.pk)
    return render(request, "paginas/pagina_nova.html", {"form": form})


@exige_perfil(*PERFIS)
def pagina(request, pk):
    pagina = _pagina(pk)
    analise = servicos.analise(pagina)
    total = servicos.numeros(pagina)
    mes = servicos.numeros(pagina, dias=30)
    return render(
        request,
        "paginas/pagina.html",
        {
            "pagina": pagina,
            "analise": analise,
            "total": total,
            "taxa": _taxa(total["taxa"]),
            "mes": mes,
            "taxa_mes": _taxa(mes["taxa"]),
            "media": _taxa(servicos.media_da_conta(exceto=pagina)),
            "ideias": assistente.ideias_de_titulo(pagina.objetivo, pagina.oferta, pagina.publico, pagina.tom)
            if pagina.oferta
            else [],
            "respostas": pagina.respostas.select_related("contato")[:8],
            "link": request.build_absolute_uri(pagina.caminho_publico()),
        },
    )


@exige_perfil(*PERFIS)
def pagina_editar(request, pk):
    pagina = _pagina(pk)
    form = PaginaForm(request.POST or None, instance=pagina)
    if request.method == "POST" and form.is_valid():
        form.save()
        if pagina.no_ar:
            messages.success(request, "Rascunho salvo. A versão no ar só muda quando você publicar de novo.")
        else:
            messages.success(request, "Rascunho salvo.")
        return redirect("paginas:pagina", pagina.pk)
    blocos = pagina.blocos
    if request.method == "POST":
        try:
            blocos = json.loads(request.POST.get("blocos") or "[]")
        except ValueError:
            pass
    return render(
        request,
        "paginas/pagina_form.html",
        {
            "form": form,
            "pagina": pagina,
            "blocos": blocos,
            "definicoes": regras.definicoes(),
            "analise": servicos.analise(pagina),
        },
    )


@require_POST
@csp_override(politica.DA_PREVIA)
@xframe_options_sameorigin
@exige_perfil(*PERFIS)
def previa_do_editor(request, pk):
    """A prévia do que está na tela de edição, antes de salvar. Nada é gravado."""
    pagina = _pagina(pk)
    try:
        blocos = regras.limpar([b for b in json.loads(request.POST.get("blocos") or "[]") if regras.preenchido(b)])
    except Exception:  # noqa: BLE001 - a prévia nunca quebra a edição
        blocos = []
    tema = request.POST.get("tema")
    if tema in Pagina.Tema.values:
        pagina.tema = tema
    formulario = Formulario.objects.filter(pk=request.POST.get("formulario") or 0).first()
    if formulario:
        pagina.formulario = formulario
    return render(request, "paginas/publico/pagina.html", _contexto_publico(pagina, blocos))


@csp_override(politica.DA_PAGINA)
@exige_perfil(*PERFIS)
def pagina_previa(request, pk):
    """O rascunho em página inteira, como o visitante vai ver. Só para a equipe."""
    pagina = _pagina(pk)
    return render(request, "paginas/publico/pagina.html", _contexto_publico(pagina, pagina.blocos))


@require_POST
@exige_perfil(*PERFIS)
def pagina_acao(request, pk):
    pagina = _pagina(pk)
    acao = request.POST.get("acao")
    try:
        if acao == "publicar":
            servicos.publicar(pagina, request.user)
            messages.success(request, "Página no ar.")
        elif acao == "pausar":
            servicos.pausar(pagina, request.user)
            messages.success(request, "Página fora do ar. O link mostra \"página não encontrada\" até você publicar de novo.")
        elif acao == "descartar":
            servicos.descartar_mudancas(pagina)
            messages.success(request, "O rascunho voltou a ser igual à versão no ar.")
        elif acao == "duplicar":
            copia = servicos.duplicar(pagina, request.user)
            messages.success(request, "Cópia criada como rascunho.")
            return redirect("paginas:pagina", copia.pk)
        elif acao == "excluir":
            servicos.excluir(pagina, request.user)
            messages.success(request, "Página excluída.")
            return redirect("paginas:paginas")
        else:
            raise Http404
    except RegraQuebrada as erro:
        messages.error(request, str(erro))
    return redirect("paginas:pagina", pagina.pk)


# --- formulários -------------------------------------------------------------------------


@exige_perfil(*PERFIS)
def formularios(request):
    lista = Formulario.objects.annotate(quantas=Count("respostas", distinct=True), usos=Count("paginas", distinct=True))
    return render(request, "paginas/formularios.html", {"formularios": lista})


def _salvar_formulario(request, formulario=None):
    form = FormularioForm(request.POST or None, instance=formulario)
    if request.method == "POST" and form.is_valid():
        formulario = form.save()
        messages.success(request, "Formulário salvo.")
        return redirect("paginas:formulario", formulario.pk)
    return render(request, "paginas/formulario_form.html", {"form": form, "formulario": formulario})


@exige_perfil(*PERFIS)
def formulario_novo(request):
    return _salvar_formulario(request)


@exige_perfil(*PERFIS)
def formulario_editar(request, pk):
    return _salvar_formulario(request, get_object_or_404(Formulario, pk=pk))


@exige_perfil(*PERFIS)
def formulario(request, pk):
    formulario = get_object_or_404(Formulario, pk=pk)
    respostas = Paginator(
        formulario.respostas.select_related("contato", "pagina"), POR_PAGINA
    ).get_page(request.GET.get("pagina"))
    for resposta in respostas:
        resposta.linhas = [(CAMPOS.get(c, c.title()), v) for c, v in resposta.dados.items() if c != "email"]
    return render(
        request,
        "paginas/formulario.html",
        {
            "formulario": formulario,
            "respostas": respostas,
            "paginas": formulario.paginas.all(),
            "campos": [CAMPOS[c] for c in formulario.campos_ordenados],
            "tem_fluxo": servicos.tem_fluxo_da_etiqueta(formulario),
        },
    )


@require_POST
@exige_perfil(*PERFIS)
def formulario_excluir(request, pk):
    formulario = get_object_or_404(Formulario, pk=pk)
    try:
        servicos.excluir_formulario(formulario, request.user)
    except RegraQuebrada as erro:
        messages.error(request, str(erro))
        return redirect("paginas:formulario", formulario.pk)
    messages.success(request, "Formulário excluído.")
    return redirect("paginas:formularios")


@require_POST
@exige_perfil(*PERFIS)
def resposta_excluir(request, pk):
    resposta = get_object_or_404(Resposta, pk=pk)
    formulario_id = resposta.formulario_id
    resposta.delete()
    messages.success(request, "Resposta excluída.")
    return redirect("paginas:formulario", formulario_id)
