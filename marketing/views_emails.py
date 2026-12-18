import json

from django.contrib import messages
from django.http import Http404, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils.csp import CSP
from django.views.decorators.clickjacking import xframe_options_sameorigin
from django.views.decorators.csp import csp_override
from django.views.decorators.http import require_POST

from identidade.servicos import RegraQuebrada
from nucleo.acesso import exige_perfil

from . import blocos as regras_dos_blocos
from . import envio as envios
from .acesso import PERFIS
from .forms import CampanhaForm
from .models import Ajustes, Campanha, Envio
from .tarefas import enviar_fila
from .views import _dados, _pagina

# A prévia é o próprio e-mail (com estilo embutido, como os programas de e-mail pedem),
# mostrado num quadro da nossa tela. Só esta resposta aceita estilo embutido; script, nunca.
CSP_DA_PREVIA = {
    "default-src": [CSP.NONE],
    "style-src": [CSP.UNSAFE_INLINE],
    "img-src": ["https:", "http:", "data:"],
    "frame-ancestors": [CSP.SELF],
}
FILTROS = {
    "todos": ("Todos", {}),
    "abriram": ("Abriram", {"aberto_em__isnull": False}),
    "clicaram": ("Clicaram", {"clicado_em__isnull": False}),
    "sairam": ("Descadastraram", {"descadastrou_em__isnull": False}),
    "devolvidos": ("Devolvidos", {"situacao": Envio.Situacao.DEVOLVIDO}),
    "falharam": ("Falharam", {"situacao": Envio.Situacao.FALHOU}),
    "fila": ("Na fila", {"situacao": Envio.Situacao.PENDENTE}),
}


def _campanha(pk):
    return get_object_or_404(Campanha.objects.select_related("segmento", "passo__fluxo"), pk=pk)


@exige_perfil(*PERFIS)
def emails(request):
    aba = request.GET.get("aba", "todos")
    base = Campanha.objects.filter(automatica=False).select_related("segmento")
    rascunhos = base.filter(situacao=Campanha.Situacao.RASCUNHO)
    enviados = base.exclude(situacao=Campanha.Situacao.RASCUNHO)
    abas = [
        {"chave": "todos", "rotulo": "Todos", "quantos": base.count()},
        {"chave": "rascunhos", "rotulo": "Rascunhos", "quantos": rascunhos.count()},
        {"chave": "enviados", "rotulo": "Enviados", "quantos": enviados.count()},
    ]
    if aba not in {a["chave"] for a in abas}:
        aba = "todos"
    for item in abas:
        item["ativa"] = item["chave"] == aba
    pagina = _pagina(request, {"rascunhos": rascunhos, "enviados": enviados}.get(aba, base))
    gerados = envios.negocios_gerados([c for c in pagina if not c.rascunho])
    for campanha in pagina:
        if not campanha.rascunho:
            campanha.numeros = envios.resultado(campanha)
            campanha.gerados = gerados[campanha.pk]
    return render(request, "marketing/emails.html", {"pagina": pagina, "abas": abas, "aba": aba})


def _form_do_email(request, campanha=None):
    form = CampanhaForm(_dados(request), instance=campanha)
    if request.method == "POST" and form.is_valid():
        novo = campanha is None
        campanha = form.save(commit=False)
        if novo:
            campanha.criada_por = request.user
        campanha.save()
        messages.success(request, "E-mail salvo como rascunho.")
        return redirect("marketing:email", pk=campanha.pk)
    blocos = campanha.blocos if campanha else []
    if request.method == "POST":
        try:  # devolve à tela o que a pessoa montou, mesmo com erro
            blocos = json.loads(request.POST.get("blocos") or "[]")
        except ValueError:
            blocos = []
    return render(
        request,
        "marketing/email_form.html",
        {"form": form, "campanha": campanha, "blocos": blocos, "tipos": regras_dos_blocos.TIPOS},
    )


@exige_perfil(*PERFIS)
def email_novo(request):
    return _form_do_email(request)


@exige_perfil(*PERFIS)
def email_editar(request, pk):
    campanha = _campanha(pk)
    if campanha.automatica:
        passo = getattr(campanha, "passo", None)
        if passo is not None:
            return redirect("marketing:passo_editar", pk=passo.pk)
    if not campanha.rascunho:
        messages.error(request, "Este e-mail já foi enviado e não muda mais. Duplique para enviar de novo.")
        return redirect("marketing:email", pk=campanha.pk)
    return _form_do_email(request, campanha)


def _previa(request, campanha):
    _, _, html, _ = envios.montar(campanha, Ajustes.da_conta(), request.conta)
    return HttpResponse(html)


@csp_override(CSP_DA_PREVIA)
@xframe_options_sameorigin
@exige_perfil(*PERFIS)
def email_previa(request, pk):
    return _previa(request, _campanha(pk))


@csp_override(CSP_DA_PREVIA)
@xframe_options_sameorigin
@require_POST
@exige_perfil(*PERFIS)
def email_previa_do_editor(request):
    """A prévia do que está na tela de edição, antes de salvar. Nada é gravado."""
    try:
        blocos = regras_dos_blocos.limpar(
            [b for b in json.loads(request.POST.get("blocos") or "[]") if _preenchido(b)]
        )
    except Exception:  # noqa: BLE001 - a prévia nunca quebra a edição
        blocos = []
    campanha = Campanha(
        assunto=request.POST.get("assunto", "")[:150],
        pre_cabecalho=request.POST.get("pre_cabecalho", "")[:150],
        blocos=blocos,
    )
    return _previa(request, campanha)


def _preenchido(bloco):
    """Bloco ainda em branco fica fora da prévia, em vez de derrubá-la."""
    if not isinstance(bloco, dict):
        return False
    tipo = bloco.get("tipo")
    if tipo in ("titulo", "texto"):
        return bool(str(bloco.get("texto") or "").strip())
    if tipo == "botao":
        return bool(str(bloco.get("texto") or "").strip()) and str(bloco.get("url") or "").startswith("http")
    if tipo == "imagem":
        return str(bloco.get("src") or "").startswith("http")
    return tipo == "divisor"


@exige_perfil(*PERFIS)
def email(request, pk):
    campanha = _campanha(pk)
    contexto = {"campanha": campanha, "passo": getattr(campanha, "passo", None) if campanha.automatica else None}
    if campanha.rascunho:
        contexto["faltas"] = envios.conferir(campanha)
        contexto["publico"] = envios.resumo_do_publico(campanha)
    else:
        filtro = request.GET.get("ver", "todos")
        if filtro not in FILTROS:
            filtro = "todos"
        linhas = campanha.envios.filter(**FILTROS[filtro][1]).select_related("contato").order_by("contato__nome", "pk")
        contexto.update(
            numeros=envios.resultado(campanha),
            gerados=envios.negocios_gerados([campanha])[campanha.pk],
            janela=envios.JANELA_DE_NEGOCIOS,
            filtros=[{"chave": c, "rotulo": r, "ativa": c == filtro} for c, (r, _) in FILTROS.items()],
            pagina=_pagina(request, linhas),
        )
    return render(request, "marketing/email.html", contexto)


@exige_perfil(*PERFIS)
def email_enviar(request, pk):
    campanha = _campanha(pk)
    if not campanha.rascunho:
        return redirect("marketing:email", pk=campanha.pk)
    if request.method == "POST":
        try:
            quantos = envios.iniciar(campanha, request.user)
        except RegraQuebrada as erro:
            messages.error(request, str(erro))
            return redirect("marketing:email_enviar", pk=campanha.pk)
        enviar_fila.enqueue(request.conta.pk)
        fila = campanha.envios.filter(situacao=Envio.Situacao.PENDENTE).count()
        if fila:
            messages.success(request, f"Envio começou: {quantos - fila} já saíram e {fila} estão na fila.")
        else:
            messages.success(request, f"E-mail enviado para {quantos} contatos.")
        return redirect("marketing:email", pk=campanha.pk)
    ajustes = Ajustes.da_conta()
    return render(
        request,
        "marketing/email_enviar.html",
        {
            "campanha": campanha,
            "faltas": envios.conferir(campanha),
            "publico": envios.resumo_do_publico(campanha),
            "ajustes": ajustes,
            "cabem_hoje": max(0, ajustes.teto_diario - envios.enviados_hoje()),
        },
    )


@require_POST
@exige_perfil(*PERFIS)
def email_acao(request, pk):
    campanha = _campanha(pk)
    acao = request.POST.get("acao")
    try:
        if acao == "teste":
            if not regras_dos_blocos.tem_conteudo(campanha.blocos):
                raise RegraQuebrada("O e-mail está sem conteúdo. Inclua ao menos um bloco.")
            envios.enviar_teste(campanha, request.conta, request.user.email)
            messages.success(request, f"Teste enviado para {request.user.email}.")
        elif acao == "duplicar":
            copia = envios.duplicar(campanha, request.user)
            messages.success(request, "Cópia criada como rascunho.")
            return redirect("marketing:email_editar", pk=copia.pk)
        elif acao == "cancelar":
            parados = envios.cancelar(campanha, request.user)
            messages.success(request, f"Envio cancelado. {parados} e-mails que estavam na fila não saem.")
        elif acao == "tentar_de_novo":
            voltaram = envios.tentar_de_novo(campanha)
            if voltaram:
                enviar_fila.enqueue(request.conta.pk)
            messages.success(request, f"{voltaram} envios voltaram para a fila.")
        elif acao == "excluir":
            if not campanha.rascunho:
                raise RegraQuebrada("Só dá para excluir e-mail em rascunho. O enviado fica como registro.")
            campanha.delete()
            messages.success(request, "Rascunho excluído.")
            return redirect("marketing:emails")
        else:
            raise Http404
    except RegraQuebrada as erro:
        messages.error(request, str(erro))
    return redirect("marketing:email", pk=campanha.pk)


@require_POST
@exige_perfil(*PERFIS)
def fila(request):
    """Anda os fluxos e a fila agora (o agendador faz isso sozinho em produção)."""
    resultado = enviar_fila.enqueue(request.conta.pk)
    saida = getattr(resultado, "return_value", None) if resultado.is_finished else None
    if saida:
        messages.success(request, f"Fluxos andados. {saida[0]} e-mails enviados agora. {saida[1]} seguem na fila.")
    else:
        messages.success(request, "Os fluxos e a fila foram chamados.")
    return redirect("marketing:painel")
