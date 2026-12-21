"""A tela da ajuda e os três gravadores do Tino."""

import unicodedata

from django.contrib.auth.decorators import login_required
from django.http import JsonResponse
from django.shortcuts import render
from django.urls import NoReverseMatch, reverse
from django.views.decorators.http import require_POST

from django.core.cache import cache
from django.utils.html import conditional_escape
from django.utils.safestring import mark_safe

from . import conteudo, conversa, guias, mapa
from .models import GuiaConcluido, PerguntaDoCliente, PreferenciaAjuda

TETO_POR_MINUTO = 12


def sem_acento(texto):
    cru = unicodedata.normalize("NFD", texto or "")
    return "".join(c for c in cru if unicodedata.category(c) != "Mn").casefold()


def perfil_de(request):
    vinculo = getattr(request, "vinculo", None)
    return vinculo.perfil if vinculo else ""


def _casa(busca, *partes):
    if not busca:
        return True
    alvo = sem_acento(" ".join(p for p in partes if p))
    return all(termo in alvo for termo in sem_acento(busca).split())


@login_required
def ajuda(request):
    perfil = perfil_de(request)
    busca = request.GET.get("q", "").strip()
    aba = request.GET.get("aba", "manual")
    if aba not in ("manual", "perguntas", "passo-a-passo"):
        aba = "manual"

    secoes = []
    for secao, topicos in conteudo.secoes_para(perfil):
        achados = [t for t in topicos if _casa(busca, t.titulo, t.resumo, *t.passos)]
        if achados:
            secoes.append({"secao": secao, "topicos": achados})

    perguntas = [
        p for p in conteudo.perguntas_para(perfil) if _casa(busca, p.pergunta, p.resposta)
    ]

    concluidos = dict(
        GuiaConcluido.objects.filter(usuario=request.user).values_list("guia", "em")
    )
    lista = []
    for g in guias.guias_para(perfil):
        if _casa(busca, g.titulo, g.resumo, g.grupo):
            lista.append({"guia": g, "concluido": concluidos.get(g.id)})

    return render(request, "ajuda/ajuda.html", {
        "aba": aba,
        "busca": busca,
        "secoes": secoes,
        "perguntas": perguntas,
        "guias": lista,
        "quantos": {"manual": sum(len(s["topicos"]) for s in secoes),
                    "perguntas": len(perguntas), "passos": len(lista)},
    })


@login_required
def guias_json(request):
    """Os passos dos guias que este perfil alcança. Buscado só quando o Tino precisa."""
    perfil = perfil_de(request)
    return JsonResponse(
        {"guias": [guias.como_dicionario(g) for g in guias.guias_para(perfil)]}
    )


def _negrito(texto):
    partes = conditional_escape(texto).split("**")
    return mark_safe("".join(p if i % 2 == 0 else f"<strong>{p}</strong>"
                             for i, p in enumerate(partes)))


@require_POST
@login_required
def perguntar(request):
    """A pergunta escrita do cliente. Devolve o texto, a fala e o guia, se houver."""
    pergunta = (request.POST.get("pergunta") or "").strip()[:300]
    if not pergunta:
        return JsonResponse({"erro": "Escreva a sua dúvida."}, status=400)

    chave = f"ajuda-perguntas-{request.user.pk}"
    quantas = cache.get(chave, 0)
    if quantas >= TETO_POR_MINUTO:
        return JsonResponse(
            {"erro": "Muita pergunta de uma vez. Espere um minuto e tente de novo."}, status=429
        )
    cache.set(chave, quantas + 1, 60)

    perfil = perfil_de(request)
    r = conversa.responder(pergunta, perfil)
    casamento = getattr(request, "resolver_match", None)

    PerguntaDoCliente.objects.create(
        conta=request.conta, usuario=request.user, pergunta=pergunta, perfil=perfil,
        rota=request.POST.get("rota", "")[:80], achou=r.achou,
        resposta=r.titulo[:200], pontos=r.pontos,
    )

    dados = {
        "achou": r.achou,
        "titulo": r.titulo,
        "texto": r.texto,
        "passos": [_negrito(p) for p in r.passos],
        "caminho": r.caminho,
        "certo": r.certo,
        "fala": conversa.em_voz(r),
        "relacionados": r.relacionados,
    }
    if r.rota:
        tela = mapa.tela(r.rota)
        if tela and tela.tipo == "tela":
            try:
                dados["url"] = reverse(r.rota)
            except NoReverseMatch:
                dados["url"] = ""
    if r.guia:
        passo_a_passo = guias.guia(r.guia, perfil)
        onde = passo_a_passo.pagina if passo_a_passo else ""
        dados["guia"] = {
            "id": r.guia,
            "titulo": r.guia_titulo,
            # O guia começa na tela de onde ela perguntou, ou tem de levar até lá?
            "aqui": bool(onde) and onde == request.POST.get("rota", ""),
        }
        if onde and not dados["guia"]["aqui"]:
            try:
                dados["guia"]["url"] = f"{reverse(onde)}?guia={r.guia}"
            except NoReverseMatch:
                pass
    return JsonResponse(dados)


@require_POST
@login_required
def voz(request):
    preferencia = PreferenciaAjuda.de(request.user)
    preferencia.voz = request.POST.get("voz") == "1"
    preferencia.save(update_fields=["voz"])
    return JsonResponse({"voz": preferencia.voz})


@require_POST
@login_required
def canto(request):
    preferencia = PreferenciaAjuda.de(request.user)
    preferencia.canto_fechado = request.POST.get("fechado") == "1"
    preferencia.save(update_fields=["canto_fechado"])
    return JsonResponse({"fechado": preferencia.canto_fechado})


@require_POST
@login_required
def concluir(request, ident):
    if guias.guia(ident, perfil_de(request)) is None:
        return JsonResponse({"erro": "Guia desconhecido."}, status=404)
    GuiaConcluido.objects.update_or_create(usuario=request.user, guia=ident)
    return JsonResponse({"concluido": True})
