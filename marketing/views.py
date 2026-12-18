import csv
import json
from datetime import timedelta

from django.contrib import messages
from django.core.exceptions import ValidationError
from django.core.paginator import Paginator
from django.db.models import Count, Q
from django.http import Http404, HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from comercial import acesso as comercial
from comercial.models import Negocio
from identidade.servicos import RegraQuebrada
from nucleo.acesso import exige_perfil

from . import envio as envios
from . import segmentos, servicos
from .acesso import AJUSTES, PERFIS
from .forms import (
    AVISO_DA_BASE,
    AjustesForm,
    ContatoForm,
    DevolvidosForm,
    DoCadastroForm,
    FunilForm,
    ImportarForm,
    RecadastrarForm,
    SegmentoForm,
)
from .models import Ajustes, Campanha, Contato, Envio, Etiqueta, EventoDoContato, Fluxo, Inscricao, Segmento

POR_PAGINA = 25
ABAS = [
    ("todos", "Todos", Q()),
    ("recebem", "Podem receber", Q(descadastrado_em__isnull=True, devolvido_em__isnull=True)),
    ("sairam", "Descadastrados", Q(descadastrado_em__isnull=False)),
    ("devolvidos", "Devolvidos", Q(devolvido_em__isnull=False)),
]


def _pagina(request, consulta, por_pagina=POR_PAGINA):
    return Paginator(consulta, por_pagina).get_page(request.GET.get("pagina"))


def _inteiro(valor):
    try:
        return int(valor)
    except (TypeError, ValueError):
        return None


def _dados(request):
    """O POST só quando é POST: formulário sem campo obrigatório também precisa ser lido."""
    return request.POST if request.method == "POST" else None


def _taxa(parte, todo):
    return round(parte * 100 / todo) if todo else 0


def _andar_fluxos(request):
    """Quem acabou de entrar já recebe o primeiro passo, sem esperar o agendador."""
    from .models import Fluxo
    from .tarefas import enviar_fila

    if Fluxo.objects.filter(situacao=Fluxo.Situacao.ATIVO).exists():
        enviar_fila.enqueue(request.conta.pk)


# ------------------------------------------------------------------ painel


@exige_perfil(*PERFIS)
def painel(request):
    agora = timezone.now()
    mes = agora - timedelta(days=30)
    contatos = Contato.objects.aggregate(
        total=Count("pk"),
        recebem=Count("pk", filter=ABAS[1][2]),
        novos=Count("pk", filter=Q(criado_em__gte=mes)),
        sairam=Count("pk", filter=Q(descadastrado_em__isnull=False)),
        devolvidos=Count("pk", filter=Q(devolvido_em__isnull=False)),
    )
    S = Envio.Situacao
    no_mes = Envio.objects.filter(enviado_em__gte=mes).aggregate(
        enviados=Count("pk", filter=Q(situacao=S.ENVIADO)),
        abertos=Count("pk", filter=Q(situacao=S.ENVIADO, aberto_em__isnull=False)),
        clicados=Count("pk", filter=Q(situacao=S.ENVIADO, clicado_em__isnull=False)),
    )

    # Funil de marketing: de quem está na base até quem virou venda.
    entregues = Envio.objects.filter(situacao=S.ENVIADO)
    com_negocio = Negocio.objects.filter(pessoa__isnull=False)
    degraus = [
        ("Contatos na base", contatos["total"]),
        ("Receberam e-mail", Contato.objects.filter(pk__in=entregues.values("contato_id")).count()),
        ("Abriram", Contato.objects.filter(pk__in=entregues.filter(aberto_em__isnull=False).values("contato_id")).count()),
        ("Clicaram", Contato.objects.filter(pk__in=entregues.filter(clicado_em__isnull=False).values("contato_id")).count()),
        ("Foram ao funil", Contato.objects.filter(pessoa_id__in=com_negocio.values("pessoa_id")).count()),
        (
            "Viraram venda",
            Contato.objects.filter(
                pessoa_id__in=com_negocio.filter(situacao=Negocio.Situacao.GANHO).values("pessoa_id")
            ).count(),
        ),
    ]
    origens = dict(Contato.objects.order_by().values_list("origem").annotate(n=Count("pk")))
    canais = sorted(
        ((rotulo, origens.get(chave, 0)) for chave, rotulo in Contato.Origem.choices if origens.get(chave)),
        key=lambda item: -item[1],
    )

    recentes = list(Campanha.objects.exclude(situacao=Campanha.Situacao.RASCUNHO).select_related("segmento")[:5])
    gerados = envios.negocios_gerados(recentes)
    for campanha in recentes:
        campanha.numeros = envios.resultado(campanha)
        campanha.gerados = gerados[campanha.pk]

    ajustes = Ajustes.da_conta()
    return render(
        request,
        "marketing/painel.html",
        {
            "contatos": contatos,
            "no_mes": {
                **no_mes,
                "taxa_abertura": _taxa(no_mes["abertos"], no_mes["enviados"]),
                "taxa_clique": _taxa(no_mes["clicados"], no_mes["enviados"]),
            },
            "degraus": [{"rotulo": r, "quantos": n, "teto": max(contatos["total"], 1)} for r, n in degraus],
            "canais": [{"rotulo": r, "quantos": n, "teto": max(contatos["total"], 1)} for r, n in canais],
            "recentes": recentes,
            "rascunhos": Campanha.objects.filter(situacao=Campanha.Situacao.RASCUNHO).count(),
            "fila": Envio.objects.filter(situacao=S.PENDENTE).count(),
            "hoje": envios.enviados_hoje(),
            "ajustes": ajustes,
            "falta_rodape": not ajustes.rodape.strip(),
            "fluxos_ativos": Fluxo.objects.filter(situacao=Fluxo.Situacao.ATIVO).count(),
            "em_fluxo": Inscricao.objects.filter(situacao=Inscricao.Situacao.ATIVA, fluxo__situacao=Fluxo.Situacao.ATIVO).count(),
        },
    )


# ---------------------------------------------------------------- contatos


def _contato(pk):
    return get_object_or_404(Contato.objects.select_related("pessoa__empresa"), pk=pk)


def _contatos_filtrados(request):
    base = Contato.objects.all()
    busca = request.GET.get("q", "").strip()
    if busca:
        base = base.filter(Q(nome__icontains=busca) | Q(email__icontains=busca) | Q(empresa_nome__icontains=busca))
    etiqueta = _inteiro(request.GET.get("etiqueta"))
    if etiqueta:
        base = base.filter(marcacoes__etiqueta_id=etiqueta)
    return base, busca, etiqueta


@exige_perfil(*PERFIS)
def contatos(request):
    base, busca, etiqueta = _contatos_filtrados(request)
    aba = request.GET.get("aba", "todos")
    if aba not in {a[0] for a in ABAS}:
        aba = "todos"
    contagem = base.aggregate(**{chave: Count("pk", filter=filtro) for chave, _, filtro in ABAS})
    abas = [{"chave": c, "rotulo": r, "quantos": contagem[c], "ativa": c == aba} for c, r, _ in ABAS]
    base = base.filter(next(f for c, _, f in ABAS if c == aba))
    return render(
        request,
        "marketing/contatos.html",
        {
            "pagina": _pagina(request, base.order_by("nome", "email", "pk").prefetch_related("marcacoes__etiqueta")),
            "abas": abas,
            "aba": aba,
            "busca": busca,
            "etiqueta": etiqueta,
            "etiquetas": Etiqueta.objects.all(),
            "fora": servicos.pessoas_fora_do_marketing().count(),
        },
    )


def _celula(valor):
    """Texto que começa com sinal de fórmula ganha um apóstrofo, para a planilha não executar."""
    valor = "" if valor is None else str(valor)
    return "'" + valor if valor[:1] in ("=", "+", "-", "@", "\t", "\r") else valor


@require_POST
@exige_perfil(*PERFIS)
def contatos_exportar(request):
    base, _, _ = _contatos_filtrados(request)
    aba = request.GET.get("aba", "todos")
    base = base.filter(next((f for c, _, f in ABAS if c == aba), Q()))
    resposta = HttpResponse(content_type="text/csv; charset=utf-8")
    resposta["Content-Disposition"] = 'attachment; filename="contatos.csv"'
    resposta.write("\ufeff")
    planilha = csv.writer(resposta, delimiter=";")
    planilha.writerow(["E-mail", "Nome", "Telefone", "Cargo", "Empresa", "Origem", "Base legal", "Situação", "Entrou em"])
    quantos = 0
    for c in base.order_by("nome", "email", "pk").iterator():
        situacao = "Descadastrado" if c.descadastrado_em else ("Devolvido" if c.devolvido_em else "Pode receber")
        planilha.writerow(
            [_celula(v) for v in (c.email, c.nome, c.telefone, c.cargo, c.empresa_nome)]
            + [c.get_origem_display(), c.get_base_legal_display(), situacao, timezone.localtime(c.criado_em).strftime("%d/%m/%Y")]
        )
        quantos += 1
    servicos.registrar_exportacao(request.conta, request.user, quantos)
    return resposta


@exige_perfil(*PERFIS)
def contato_novo(request):
    form = ContatoForm(_dados(request))
    if request.method == "POST" and form.is_valid():
        contato = form.save()
        _andar_fluxos(request)
        if contato.pode_receber:
            messages.success(request, "Contato cadastrado.")
        else:
            messages.warning(
                request, "Contato cadastrado, mas este endereço já saiu da lista ou voltou devolvido: ele não recebe e-mails."
            )
        return redirect("marketing:contato", pk=contato.pk)
    return render(request, "marketing/contato_form.html", {"form": form, "aviso": AVISO_DA_BASE})


@exige_perfil(*PERFIS)
def contato_editar(request, pk):
    contato = _contato(pk)
    form = ContatoForm(_dados(request), instance=contato)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Contato salvo.")
        return redirect("marketing:contato", pk=contato.pk)
    return render(request, "marketing/contato_form.html", {"form": form, "contato": contato})


@exige_perfil(*PERFIS)
def contato(request, pk):
    contato = _contato(pk)
    negocios = []
    if contato.pessoa_id:
        negocios = list(Negocio.objects.filter(pessoa_id=contato.pessoa_id).select_related("etapa").order_by("-criado_em")[:10])
    return render(
        request,
        "marketing/contato.html",
        {
            "contato": contato,
            "marcacoes": contato.marcacoes.select_related("etiqueta").order_by("etiqueta__nome"),
            "etiquetas": Etiqueta.objects.all(),
            "eventos": _pagina(request, contato.eventos.select_related("campanha"), 30),
            "negocios": negocios,
            "abre_negocio": comercial.vende(request),
            "inscricoes": contato.inscricoes.select_related("fluxo"),
            "recadastrar": RecadastrarForm(),
        },
    )


@require_POST
@exige_perfil(*PERFIS)
def contato_acao(request, pk):
    contato = _contato(pk)
    acao = request.POST.get("acao")
    try:
        if acao == "etiquetar":
            if not servicos.etiquetar(contato, request.POST.get("nome", "")):
                messages.error(request, "Escreva o nome da etiqueta.")
            _andar_fluxos(request)
        elif acao == "tirar_etiqueta":
            servicos.tirar_etiqueta(contato, _inteiro(request.POST.get("etiqueta")))
        elif acao == "descadastrar":
            servicos.descadastrar(contato, f"Pedido anotado por {request.user.nome or request.user.email}")
            messages.success(request, "Contato descadastrado. Ele não recebe mais e-mails de marketing.")
        elif acao == "recadastrar":
            servicos.recadastrar(contato, request.POST.get("detalhe", ""), request.user)
            messages.success(request, "O contato voltou a receber e-mails.")
        elif acao == "devolvido":
            servicos.marcar_devolvido(contato, "Informado pela equipe")
            messages.success(request, "Marcado como devolvido. Ele não recebe mais e-mails.")
        elif acao == "desfazer_devolucao":
            servicos.desfazer_devolucao(contato, request.user)
            messages.success(request, "A marca de devolvido foi tirada.")
        elif acao == "excluir":
            servicos.excluir_contato(contato, request.user)
            messages.success(request, "Contato excluído, com o histórico dele.")
            return redirect("marketing:contatos")
        else:
            raise Http404
    except RegraQuebrada as erro:
        messages.error(request, str(erro))
    return redirect("marketing:contato", pk=contato.pk)


@require_POST
@exige_perfil(*PERFIS)
def contato_dados(request, pk):
    """Os dados do titular, em arquivo, para entregar a quem pediu (LGPD)."""
    contato = _contato(pk)
    resposta = JsonResponse(
        servicos.exportar_titular(contato, request.user), json_dumps_params={"ensure_ascii": False, "indent": 2}
    )
    resposta["Content-Disposition"] = f'attachment; filename="dados-do-contato-{contato.pk}.json"'
    return resposta


@exige_perfil(*PERFIS)
def contato_funil(request, pk):
    contato = _contato(pk)
    nome = contato.nome or contato.email
    form = FunilForm(
        _dados(request),
        contato=contato,
        vendedores=comercial.vendedores(request.conta),
        initial={"titulo": f"Interesse de {nome}"[:160], "empresa_nome": contato.empresa_nome},
    )
    if request.method == "POST" and form.is_valid():
        dados = form.cleaned_data
        try:
            negocio = servicos.passar_ao_funil(
                contato,
                request.user,
                dados["titulo"],
                dados.get("empresa_nome", ""),
                dados["responsavel"],
                dados["observacoes"],
            )
        except RegraQuebrada as erro:
            form.add_error(None, str(erro))
        else:
            messages.success(request, f"Negócio “{negocio.titulo}” criado na etapa {negocio.etapa.nome}.")
            return redirect("marketing:contato", pk=contato.pk)
    return render(
        request,
        "marketing/contato_funil.html",
        {"form": form, "contato": contato, "etapa": servicos.primeira_etapa()},
    )


@exige_perfil(*PERFIS)
def contatos_importar(request):
    form = ImportarForm(_dados(request), request.FILES if request.method == "POST" else None)
    if request.method == "POST" and form.is_valid():
        dados = form.cleaned_data
        try:
            linhas = servicos.ler_planilha(dados["planilha"].read())
        except RegraQuebrada as erro:
            form.add_error("planilha", str(erro))
        else:
            r = servicos.importar(
                linhas, dados["base_legal"], dados["base_legal_detalhe"], dados["etiqueta"], request.user, request.conta
            )
            partes = [f"{r['novos']} contatos novos", f"{r['completados']} completados"]
            if r["invalidos"]:
                partes.append(f"{r['invalidos']} linhas com e-mail inválido")
            if r["repetidos"]:
                partes.append(f"{r['repetidos']} repetidas na planilha")
            if r["bloqueados"]:
                partes.append(f"{r['bloqueados']} entraram sem receber (já tinham saído ou voltado devolvidos)")
            _andar_fluxos(request)
            messages.success(request, "Importação feita: " + ", ".join(partes) + ".")
            return redirect("marketing:contatos")
    return render(request, "marketing/contatos_importar.html", {"form": form, "aviso": AVISO_DA_BASE})


@exige_perfil(*PERFIS)
def contatos_do_cadastro(request):
    pessoas = servicos.pessoas_fora_do_marketing()
    form = DoCadastroForm(_dados(request))
    if request.method == "POST" and form.is_valid():
        escolhidas = pessoas.filter(pk__in=[p for p in map(_inteiro, request.POST.getlist("pessoa")) if p])
        criados = servicos.trazer_do_cadastro(
            escolhidas, form.cleaned_data["base_legal"], form.cleaned_data["base_legal_detalhe"]
        )
        if criados:
            _andar_fluxos(request)
            messages.success(request, f"{criados} pessoas do cadastro viraram contatos do Marketing.")
            return redirect("marketing:contatos")
        form.add_error(None, "Marque ao menos uma pessoa.")
    return render(
        request,
        "marketing/contatos_do_cadastro.html",
        {"form": form, "pessoas": pessoas[:500], "total": pessoas.count(), "aviso": AVISO_DA_BASE},
    )


@exige_perfil(*PERFIS)
def contatos_devolvidos(request):
    form = DevolvidosForm(_dados(request))
    if request.method == "POST" and form.is_valid():
        marcados, lidos = servicos.marcar_devolvidos(form.cleaned_data["enderecos"])
        messages.success(request, f"{marcados} contatos marcados como devolvidos, de {lidos} e-mails lidos.")
        return redirect("marketing:contatos")
    return render(request, "marketing/contatos_devolvidos.html", {"form": form})


# --------------------------------------------------------------- segmentos


@exige_perfil(*PERFIS)
def segmentos_lista(request):
    lista = list(Segmento.objects.annotate(emails=Count("campanhas")))
    for segmento in lista:
        segmento.frases = segmentos.descrever(segmento.regras)
        segmento.quantos = segmentos.contatos_do(segmento).count()
    return render(request, "marketing/segmentos.html", {"segmentos": lista})


def _form_do_segmento(request, segmento=None):
    form = SegmentoForm(_dados(request), instance=segmento)
    if request.method == "POST" and form.is_valid():
        novo = segmento is None
        segmento = form.save(commit=False)
        if novo:
            segmento.criado_por = request.user
        segmento.save()
        messages.success(request, "Segmento salvo.")
        return redirect("marketing:segmento", pk=segmento.pk)
    regras = segmento.regras if segmento else []
    if request.method == "POST":
        try:  # devolve à tela o que a pessoa montou, mesmo com erro
            regras = json.loads(request.POST.get("regras") or "[]")
        except ValueError:
            regras = []
    return render(
        request,
        "marketing/segmento_form.html",
        {"form": form, "segmento": segmento, "definicoes": segmentos.definicoes(), "regras": regras},
    )


@exige_perfil(*PERFIS)
def segmento_novo(request):
    return _form_do_segmento(request)


@exige_perfil(*PERFIS)
def segmento_editar(request, pk):
    return _form_do_segmento(request, get_object_or_404(Segmento, pk=pk))


@require_POST
@exige_perfil(*PERFIS)
def segmento_contar(request):
    """Quantos contatos as regras pegam agora. A tela chama antes de salvar."""
    try:
        regras = segmentos.limpar(json.loads(request.POST.get("regras") or "[]"))
    except ValueError:
        return JsonResponse({"erro": "As regras não foram entendidas."}, status=400)
    except ValidationError as erro:
        return JsonResponse({"erro": " ".join(erro.messages)}, status=400)
    combinacao = request.POST.get("combinacao")
    if combinacao not in Segmento.Combinacao.values:
        combinacao = Segmento.Combinacao.TODAS
    base = segmentos.consulta(combinacao, regras)
    return JsonResponse({"total": base.count(), "recebem": base.filter(ABAS[1][2]).count()})


@exige_perfil(*PERFIS)
def segmento(request, pk):
    segmento = get_object_or_404(Segmento, pk=pk)
    base = segmentos.contatos_do(segmento)
    return render(
        request,
        "marketing/segmento.html",
        {
            "segmento": segmento,
            "frases": segmentos.descrever(segmento.regras),
            "total": base.count(),
            "recebem": base.filter(ABAS[1][2]).count(),
            "pagina": _pagina(request, base.order_by("nome", "email", "pk")),
            "emails": segmento.campanhas.all()[:10],
        },
    )


@require_POST
@exige_perfil(*PERFIS)
def segmento_excluir(request, pk):
    segmento = get_object_or_404(Segmento, pk=pk)
    if segmento.fluxos.exists():
        messages.error(request, "Um fluxo de automação começa por este segmento. Troque o começo do fluxo antes de excluir.")
        return redirect("marketing:segmento", pk=segmento.pk)
    em_uso = segmento.campanhas.filter(situacao__in=[Campanha.Situacao.RASCUNHO, Campanha.Situacao.ENVIANDO]).count()
    if em_uso:
        messages.error(
            request,
            f"{em_uso} e-mails em rascunho ou em envio usam este segmento. Troque o público deles antes de excluir.",
        )
        return redirect("marketing:segmento", pk=segmento.pk)
    nome = segmento.nome
    segmento.delete()
    messages.success(request, f"Segmento “{nome}” excluído.")
    return redirect("marketing:segmentos")


# ----------------------------------------------------------------- ajustes


@exige_perfil(*AJUSTES)
def ajustes(request):
    form = AjustesForm(_dados(request), instance=Ajustes.da_conta())
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Ajustes salvos.")
        return redirect("marketing:ajustes")
    return render(request, "marketing/ajustes.html", {"form": form, "hoje": envios.enviados_hoje()})
