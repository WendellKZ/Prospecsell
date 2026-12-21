from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.db.models import Count, Q
from django.http import Http404, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_GET, require_POST

from identidade.models import Vinculo
from identidade.servicos import RegraQuebrada
from nucleo.acesso import exige_perfil
from nucleo.models import Registro, registrar

from . import acesso, agenda, cadastro, carteira, receita, servicos
from . import cnpj as regras_cnpj
from .cnpj import limpar as limpar_cnpj
from .forms import EmpresaForm, NegocioForm, PerderForm, PessoaForm
from .models import Empresa, Etapa, Funil, MotivoDePerda, Negocio

S = Negocio.Situacao
POR_PAGINA = 25


def marcar(request, atividades):
    """Diz, em cada atividade, se a pessoa pode concluir e editar."""
    for atividade in atividades:
        atividade.pode = acesso.pode_mudar_atividade(request, atividade)
    return atividades

NO_QUADRO = 60  # cartões por coluna; o resto fica na lista


def _pagina(request, consulta):
    return Paginator(consulta, POR_PAGINA).get_page(request.GET.get("pagina"))


def _inteiro(valor):
    try:
        return int(valor)
    except (TypeError, ValueError):
        return None


# ------------------------------------------------------------------ funil


def _funis_do_quadro():
    """Os funis ativos e os inativos que ainda têm negócio aberto."""
    com_abertos = Negocio.objects.filter(situacao=S.ABERTO).values("funil_id")
    return list(Funil.objects.filter(Q(ativo=True) | Q(pk__in=com_abertos)))


@exige_perfil(*acesso.VENDAS)
def funil(request):
    funis = _funis_do_quadro()
    if not funis:
        return render(request, "comercial/funil.html", {"funis": [], "sem_funil": True})
    escolhido = _inteiro(request.GET.get("funil"))
    atual = next((f for f in funis if f.pk == escolhido), funis[0])

    abertos = acesso.negocios_visiveis(request).filter(funil=atual, situacao=S.ABERTO)
    ganhos = acesso.negocios_visiveis(request).filter(
        funil=atual, situacao=S.GANHO, fechado_em__gte=servicos.inicio_do_mes()
    )

    gere = acesso.gere(request)
    responsavel = request.GET.get("responsavel", "") if gere else ""
    if responsavel == "sem":
        abertos, ganhos = abertos.filter(responsavel=None), ganhos.filter(responsavel=None)
    elif _inteiro(responsavel):
        abertos = abertos.filter(responsavel_id=_inteiro(responsavel))
        ganhos = ganhos.filter(responsavel_id=_inteiro(responsavel))
    else:
        responsavel = ""

    abertos = list(
        abertos.select_related("empresa", "etapa", "responsavel").order_by("etapa_desde", "pk")
    )
    ganhos = list(ganhos.select_related("etapa"))
    sem_proxima = agenda.anotar_proxima(abertos)

    colunas = []
    for etapa in atual.etapas.order_by("ordem", "pk"):
        da_etapa = [n for n in abertos if n.etapa_id == etapa.pk]
        colunas.append(
            {
                "etapa": etapa,
                "negocios": da_etapa[:NO_QUADRO],
                "quantos": len(da_etapa),
                "soma": sum((n.valor or 0) for n in da_etapa),
                "escondidos": max(len(da_etapa) - NO_QUADRO, 0),
            }
        )

    return render(
        request,
        "comercial/funil.html",
        {
            "funis": funis,
            "funil": atual,
            "colunas": colunas,
            "resumo": {**servicos.resumo_do_funil(abertos, ganhos), "sem_proxima": sem_proxima},
            "gere": gere,
            "responsavel": responsavel,
            "vendedores": acesso.vendedores(request.conta) if gere else [],
        },
    )


# --------------------------------------------------------------- negócios

ABAS_NEGOCIOS = [
    ("abertos", "Abertos", S.ABERTO),
    ("ganhos", "Ganhos", S.GANHO),
    ("perdidos", "Perdidos", S.PERDIDO),
    ("congelados", "Congelados", S.CONGELADO),
    ("todos", "Todos", None),
]


@exige_perfil(*acesso.VENDAS)
def negocios(request):
    base = acesso.negocios_visiveis(request)
    gere = acesso.gere(request)

    busca = request.GET.get("q", "").strip()
    if busca:
        base = base.filter(Q(titulo__icontains=busca) | Q(empresa__nome__icontains=busca))
    funil = _inteiro(request.GET.get("funil"))
    if funil:
        base = base.filter(funil_id=funil)
    responsavel = request.GET.get("responsavel", "") if gere else ""
    if responsavel == "sem":
        base = base.filter(responsavel=None)
    elif _inteiro(responsavel):
        base = base.filter(responsavel_id=_inteiro(responsavel))
    else:
        responsavel = ""

    aba = request.GET.get("aba", "abertos")
    if aba not in {a[0] for a in ABAS_NEGOCIOS}:
        aba = "abertos"
    contagem = dict(base.order_by().values_list("situacao").annotate(n=Count("pk")))
    abas = [
        {
            "chave": chave,
            "rotulo": rotulo,
            "quantos": contagem.get(situacao, 0) if situacao else sum(contagem.values()),
            "ativa": chave == aba,
        }
        for chave, rotulo, situacao in ABAS_NEGOCIOS
    ]
    situacao = next(s for chave, _, s in ABAS_NEGOCIOS if chave == aba)
    if situacao:
        base = base.filter(situacao=situacao)

    pagina = _pagina(
        request, base.select_related("empresa", "etapa", "funil", "responsavel", "motivo_perda")
    )
    return render(
        request,
        "comercial/negocios.html",
        {
            "pagina": pagina,
            "abas": abas,
            "aba": aba,
            "busca": busca,
            "funil": funil,
            "funis": Funil.objects.all(),
            "gere": gere,
            "responsavel": responsavel,
            "vendedores": acesso.vendedores(request.conta) if gere else [],
            "filtrado": bool(busca or funil or responsavel),
        },
    )


def _negocio(request, pk):
    """O negócio, se estiver à vista da pessoa. Fora da conta ou da carteira, não existe."""
    return get_object_or_404(
        acesso.negocios_visiveis(request).select_related(
            "empresa", "pessoa", "funil", "etapa", "responsavel", "motivo_perda"
        ),
        pk=pk,
    )


def _exigir_mudar(request, negocio):
    if not acesso.pode_mudar_negocio(request, negocio):
        raise PermissionDenied("Só o responsável pelo negócio ou a gestão muda este negócio.")


def _form_do_negocio(request, negocio, dados=None, iniciais=None):
    return NegocioForm(
        dados,
        instance=negocio,
        initial=iniciais,
        empresas=acesso.empresas_visiveis(request),
        pessoas=acesso.pessoas_visiveis(request),
        vendedores=acesso.vendedores(request.conta),
        escolhe_responsavel=acesso.gere(request),
    )


def _pessoas_por_empresa(request):
    mapa = {}
    for pk, nome, empresa in acesso.pessoas_visiveis(request).values_list("pk", "nome", "empresa_id"):
        mapa.setdefault(str(empresa), []).append([pk, nome])
    return mapa


@exige_perfil(*acesso.VENDAS)
def negocio_novo(request):
    iniciais = {}
    empresa = _inteiro(request.GET.get("empresa"))
    if empresa and acesso.empresas_visiveis(request).filter(pk=empresa).exists():
        iniciais["empresa"] = empresa
    funil = _inteiro(request.GET.get("funil"))
    etapa = Etapa.objects.filter(funil__ativo=True).order_by("funil__ordem", "funil_id", "ordem", "pk")
    if funil:
        etapa = etapa.filter(funil_id=funil)
    etapa = etapa.first()
    if etapa:
        iniciais["etapa"] = str(etapa.pk)
    if acesso.gere(request):
        iniciais["responsavel"] = request.user.pk

    form = _form_do_negocio(request, Negocio(), request.POST or None, iniciais)
    if request.method == "POST" and form.is_valid():
        negocio = form.save(commit=False)
        if not acesso.gere(request):
            negocio.responsavel = request.user
        negocio.save()
        servicos.anotar_criacao(negocio, request.user)
        messages.success(request, "Negócio criado.")
        return redirect("comercial:negocio", pk=negocio.pk)
    return render(
        request,
        "comercial/negocio_form.html",
        {"form": form, "pessoas_por_empresa": _pessoas_por_empresa(request)},
    )


@exige_perfil(*acesso.VENDAS)
def negocio(request, pk):
    negocio = _negocio(request, pk)
    etapas = list(Etapa.objects.filter(funil=negocio.funil).order_by("ordem", "pk"))
    trilha = [
        {
            "etapa": e,
            "estado": "atual" if e.pk == negocio.etapa_id else ("feita" if e.ordem < negocio.etapa.ordem else "futura"),
        }
        for e in etapas
    ]
    exigidos = [
        {"rotulo": rotulo, "ok": negocio.preenchido(chave)} for chave, rotulo in negocio.etapa.exigidos
    ]
    if negocio.etapa.atividades_exigidas:
        feitos = servicos.tipos_feitos(negocio)
        exigidos += [
            {"rotulo": servicos.ATIVIDADE_FEITA[tipo], "ok": tipo in feitos}
            for tipo, _ in negocio.etapa.atividades
        ]
    do_negocio = list(negocio.atividades.select_related("responsavel", "empresa"))
    marcar(request, do_negocio)
    outros = (
        Etapa.objects.filter(funil__ativo=True)
        .exclude(funil=negocio.funil)
        .select_related("funil")
        .order_by("funil__ordem", "funil_id", "ordem", "pk")
    )
    return render(
        request,
        "comercial/negocio.html",
        {
            "negocio": negocio,
            "trilha": trilha,
            "exigidos": exigidos,
            "outras_etapas": [e for e in etapas if e.pk != negocio.etapa_id],
            "proxima": next((e.pk for e in etapas if e.ordem > negocio.etapa.ordem), None),
            "etapas_de_outros_funis": outros,
            "perder": PerderForm(),
            "pendentes": [a for a in do_negocio if not a.feita],
            "feitas": sorted((a for a in do_negocio if a.feita), key=lambda a: a.feita_em, reverse=True)[:10],
            "historico": negocio.historico.all()[:50],
            "pode_mudar": acesso.pode_mudar_negocio(request, negocio),
            "gere": acesso.gere(request),
        },
    )


@exige_perfil(*acesso.VENDAS)
def negocio_editar(request, pk):
    negocio = _negocio(request, pk)
    _exigir_mudar(request, negocio)
    antes = negocio.responsavel
    form = _form_do_negocio(request, negocio, request.POST or None)
    if request.method == "POST" and form.is_valid():
        negocio = form.save()
        if negocio.responsavel_id != (antes.pk if antes else None):
            servicos.anotar_responsavel(negocio, request.user, antes, negocio.responsavel)
        messages.success(request, "Negócio salvo.")
        return redirect("comercial:negocio", pk=negocio.pk)
    return render(
        request,
        "comercial/negocio_form.html",
        {"form": form, "negocio": negocio, "pessoas_por_empresa": _pessoas_por_empresa(request)},
    )


@require_POST
@exige_perfil(*acesso.VENDAS)
def negocio_mover(request, pk):
    """Muda a etapa. Atende o arrastar do quadro (JSON) e o formulário da página."""
    negocio = _negocio(request, pk)
    _exigir_mudar(request, negocio)
    pelo_quadro = request.headers.get("X-Requested-With") == "fetch"
    etapa = Etapa.objects.filter(pk=_inteiro(request.POST.get("etapa")), funil=negocio.funil_id).first()
    if etapa is None:
        raise Http404
    try:
        servicos.mover(negocio, etapa, request.user)
    except RegraQuebrada as erro:
        if pelo_quadro:
            return JsonResponse({"ok": False, "erro": str(erro)}, status=409)
        messages.error(request, str(erro))
    else:
        if pelo_quadro:
            return JsonResponse({"ok": True})
        messages.success(request, f"Negócio movido para {etapa.nome}.")
    return redirect("comercial:negocio", pk=negocio.pk)


@require_POST
@exige_perfil(*acesso.VENDAS)
def negocio_acao(request, pk):
    """Ganhar, perder, congelar, reabrir, trocar de funil e excluir."""
    negocio = _negocio(request, pk)
    _exigir_mudar(request, negocio)
    acao = request.POST.get("acao")
    try:
        if acao == "ganhar":
            servicos.ganhar(negocio, request.user)
            messages.success(request, f"Negócio ganho. {negocio.empresa.nome} agora é cliente.")
        elif acao == "perder":
            form = PerderForm(request.POST)
            if not form.is_valid():
                raise RegraQuebrada("Escolha o motivo da perda.")
            servicos.perder(negocio, form.cleaned_data["motivo"], form.cleaned_data["detalhe"], request.user)
            messages.success(request, "Negócio marcado como perdido.")
        elif acao == "congelar":
            servicos.congelar(negocio, request.user)
            messages.success(request, "Negócio congelado. Ele sai do quadro até ser reaberto.")
        elif acao == "reabrir":
            servicos.reabrir(negocio, request.user)
            messages.success(request, "Negócio reaberto.")
        elif acao == "funil":
            etapa = (
                Etapa.objects.filter(pk=_inteiro(request.POST.get("etapa")), funil__ativo=True)
                .select_related("funil")
                .first()
            )
            if etapa is None:
                raise Http404
            servicos.mudar_de_funil(negocio, etapa, request.user)
            messages.success(request, f"Negócio levado para {etapa.funil.nome}, etapa {etapa.nome}.")
        elif acao == "excluir":
            if not acesso.gere(request):
                raise PermissionDenied("Só a gestão exclui negócio.")
            titulo, empresa = negocio.titulo, negocio.empresa.nome
            negocio.delete()
            registrar(request.conta, request.user, Registro.Acao.EXCLUIU, f"Negócio excluído: {titulo} ({empresa})")
            messages.success(request, "Negócio excluído.")
            return redirect("comercial:negocios")
        else:
            raise Http404
    except RegraQuebrada as erro:
        messages.error(request, str(erro))
    return redirect("comercial:negocio", pk=negocio.pk)


# --------------------------------------------------------------- empresas

ABAS_EMPRESAS = [
    ("todas", "Todas", None),
    ("prospects", "Prospects", Empresa.Situacao.PROSPECT),
    ("clientes", "Clientes", Empresa.Situacao.CLIENTE),
    ("ex", "Ex-clientes", Empresa.Situacao.EX_CLIENTE),
]


@exige_perfil(*acesso.CADASTRO)
def empresas(request):
    base = acesso.empresas_visiveis(request)
    busca = request.GET.get("q", "").strip()
    if busca:
        filtro = Q(nome__icontains=busca) | Q(razao_social__icontains=busca) | Q(cidade__icontains=busca)
        numeros = limpar_cnpj(busca)
        if len(numeros) >= 4:
            filtro |= Q(cnpj__startswith=numeros)
        base = base.filter(filtro)

    aba = request.GET.get("aba", "todas")
    if aba not in {a[0] for a in ABAS_EMPRESAS}:
        aba = "todas"
    contagem = dict(base.order_by().values_list("situacao").annotate(n=Count("pk")))
    abas = [
        {
            "chave": chave,
            "rotulo": rotulo,
            "quantos": contagem.get(situacao, 0) if situacao else sum(contagem.values()),
            "ativa": chave == aba,
        }
        for chave, rotulo, situacao in ABAS_EMPRESAS
    ]
    situacao = next(s for chave, _, s in ABAS_EMPRESAS if chave == aba)
    if situacao:
        base = base.filter(situacao=situacao)

    # Negócios abertos de cada empresa, só os que a pessoa pode ver.
    abertos = Q(negocios__situacao=S.ABERTO)
    if not acesso.vende(request):
        abertos &= Q(pk__in=[])
    elif not acesso.gere(request):
        abertos &= Q(negocios__responsavel=request.user)
    gere = acesso.gere(request)
    responsavel = request.GET.get("responsavel", "") if gere else ""
    if responsavel == "sem":
        base = base.filter(responsavel=None)
    elif _inteiro(responsavel):
        base = base.filter(responsavel_id=_inteiro(responsavel))
    else:
        responsavel = ""

    base = base.annotate(abertos=Count("negocios", filter=abertos, distinct=True)).order_by("nome", "pk")

    equipe = []
    if gere:
        pessoas = list(carteira.vendedores_da_conta(request.conta))
        carga = carteira.carteira_de_cada(request.conta, pessoas)
        equipe = [{"pessoa": p, "quantas": carga[p.pk]} for p in pessoas]

    return render(
        request,
        "comercial/empresas.html",
        {
            "pagina": _pagina(request, base.select_related("responsavel")),
            "gere": gere,
            "equipe": equipe,
            "sem_dono": acesso.empresas_visiveis(request).filter(responsavel=None).count() if gere else 0,
            "responsavel": responsavel,
            "abas": abas,
            "aba": aba,
            "busca": busca,
            "vende": acesso.vende(request),
        },
    )


def _empresa(request, pk):
    return get_object_or_404(acesso.empresas_visiveis(request).select_related("responsavel"), pk=pk)


def _form_da_empresa(request, empresa, dados=None, regras=None, **outros):
    return EmpresaForm(
        dados,
        instance=empresa,
        vendedores=acesso.vendedores(request.conta),
        escolhe_responsavel=acesso.gere(request),
        regras=regras,
        **outros,
    )


def _buscar_no_formulario(request, empresa, regras):
    """Sem JavaScript: o botão "Buscar dados" envia o formulário, e ele volta preenchido, sem validar."""
    digitado = {campo: valor for campo, valor in request.POST.items() if campo not in ("csrfmiddlewaretoken", "acao")}
    consulta = _consulta(request, digitado.get("cnpj", ""), empresa)
    for campo, valor in (consulta.get("dados") or {}).items():
        if valor and not (digitado.get(campo) or "").strip():
            digitado[campo] = valor
    return _form_da_empresa(request, empresa, None, regras, initial=digitado), consulta


def _consulta(request, numero, empresa=None):
    """A consulta do CNPJ para a tela: os dados, o resumo, os avisos, ou a frase do que deu errado."""
    numero = regras_cnpj.limpar(numero)
    if not regras_cnpj.valido(numero):
        return {"erro": "CNPJ inválido. Confira os números.", "codigo": 400}
    outra = Empresa.objects.filter(cnpj=numero).exclude(pk=getattr(empresa, "pk", None)).first()
    if outra is not None:
        visivel = acesso.empresas_visiveis(request).filter(pk=outra.pk).exists()
        return {
            "erro": "Já existe uma empresa com este CNPJ nesta conta.",
            "codigo": 409,
            "existe": {"nome": outra.nome, "url": reverse("comercial:empresa", args=[outra.pk])} if visivel else None,
        }
    if not cadastro.pode_consultar(request.user):
        return {"erro": "Muitas consultas em pouco tempo. Espere alguns minutos ou preencha à mão.", "codigo": 429}
    try:
        lido = receita.consultar(numero)
    except receita.NaoAchou:
        return {"erro": "Não encontramos este CNPJ na Receita. Confira o número ou preencha à mão.", "codigo": 404}
    except receita.ForaDoAr:
        return {"erro": "A consulta à Receita está fora do ar agora. Preencha à mão ou tente de novo em instantes.", "codigo": 503}
    return {"dados": receita.para_o_formulario(lido), "resumo": cadastro.resumo(lido), "avisos": receita.avisos(lido)}


@require_GET
@exige_perfil(*acesso.CADASTRO)
def consulta_cnpj(request):
    """A tela do cadastro pergunta por aqui os dados públicos de um CNPJ."""
    if not cadastro.regras().consultar_receita:
        return JsonResponse({"erro": "A busca pelo CNPJ está desligada nesta conta."}, status=404)
    empresa = None
    if request.GET.get("empresa", "").isdigit():
        empresa = acesso.empresas_visiveis(request).filter(pk=request.GET["empresa"]).first()
    consulta = _consulta(request, request.GET.get("cnpj", ""), empresa)
    resposta = JsonResponse(consulta, status=consulta.pop("codigo", 200) if "erro" in consulta else 200)
    resposta["Cache-Control"] = "no-store"
    return resposta


def _depois_de_salvar(request, empresa, regras, com_socios=False):
    """Guarda os dados da Receita e, se pedido, os sócios. Nunca impede o cadastro."""
    try:
        lido = cadastro.com_a_receita(empresa, pode_buscar=regras.consultar_receita)
        if lido is None and empresa.receita_em:
            cadastro.sem_a_receita(empresa)
        if lido and com_socios:
            criadas = cadastro.socios_como_pessoas(empresa, lido)
            if criadas:
                messages.info(request, "1 sócio entrou como pessoa da empresa." if criadas == 1 else f"{criadas} sócios entraram como pessoas da empresa.")
        return lido
    except Exception:  # noqa: BLE001 - dado de fora nunca derruba o cadastro
        import logging

        logging.getLogger("prospecsell").exception("Falha ao guardar os dados da Receita na empresa %s", empresa.pk)
        return None


@exige_perfil(*acesso.CADASTRO)
def empresa_nova(request):
    regras = cadastro.regras()
    consulta = None
    if request.method == "POST" and request.POST.get("acao") == "buscar":
        form, consulta = _buscar_no_formulario(request, Empresa(), regras)
    else:
        form = _form_da_empresa(request, Empresa(), request.POST or None, regras)
    if request.method == "POST" and consulta is None and form.is_valid():
        empresa = form.save(commit=False)
        if request.vinculo.perfil == Vinculo.Perfil.VENDEDOR:
            empresa.responsavel = request.user  # entra na carteira de quem cadastra
        empresa.save()
        messages.success(request, "Empresa cadastrada.")
        lido = _depois_de_salvar(request, empresa, regras, form.cleaned_data.get("socios"))
        for aviso in receita.avisos(lido) if lido else []:
            messages.warning(request, aviso)
        _consultar_speedio(request, empresa)
        return redirect("comercial:empresa", pk=empresa.pk)
    return render(request, "comercial/empresa_form.html", {"form": form, "regras": regras, "consulta": consulta})


def _consultar_speedio(request, empresa):
    """Se a conta pediu, a empresa nova com CNPJ é consultada na Speedio. Nunca impede o cadastro."""
    try:
        from prospeccao import servicos as prospeccao
        from prospeccao.tarefas import andar_fila

        if prospeccao.ao_cadastrar(empresa, request.user):
            andar_fila.enqueue(request.conta.pk)
    except Exception:  # noqa: BLE001 - integração fora do ar não derruba o cadastro
        import logging

        logging.getLogger("prospecsell").exception("Falha ao pedir a empresa %s à Speedio", empresa.pk)


@exige_perfil(*acesso.CADASTRO)
def empresa(request, pk):
    empresa = _empresa(request, pk)
    negocios = list(
        acesso.negocios_visiveis(request)
        .filter(empresa=empresa)
        .select_related("etapa", "funil", "responsavel", "motivo_perda")
    )
    da_empresa = []
    if acesso.vende(request):
        da_empresa = list(
            acesso.atividades_visiveis(request)
            .filter(empresa=empresa)
            .select_related("responsavel", "negocio", "empresa")
        )
        marcar(request, da_empresa)
    return render(
        request,
        "comercial/empresa.html",
        {
            "empresa": empresa,
            "pessoas": empresa.pessoas.all(),
            "pendentes": [a for a in da_empresa if not a.feita],
            "feitas": sorted((a for a in da_empresa if a.feita), key=lambda a: a.feita_em, reverse=True)[:8],
            "abertos": [n for n in negocios if n.situacao in (S.ABERTO, S.CONGELADO)],
            "fechados": [n for n in negocios if n.situacao in (S.GANHO, S.PERDIDO)],
            "vende": acesso.vende(request),
            "gere": acesso.gere(request),
            "receita": cadastro.da_empresa(empresa),
            "busca_ligada": cadastro.regras().consultar_receita,
        },
    )


@exige_perfil(*acesso.CADASTRO)
def empresa_editar(request, pk):
    empresa = _empresa(request, pk)
    regras = cadastro.regras()
    cnpj_de_antes, consulta = empresa.cnpj, None
    if request.method == "POST" and request.POST.get("acao") == "buscar":
        form, consulta = _buscar_no_formulario(request, empresa, regras)
    else:
        form = _form_da_empresa(request, empresa, request.POST or None, regras)
    if request.method == "POST" and consulta is None and form.is_valid():
        empresa = form.save()
        messages.success(request, "Empresa salva.")
        if empresa.cnpj != cnpj_de_antes:
            _depois_de_salvar(request, empresa, regras)
        return redirect("comercial:empresa", pk=empresa.pk)
    return render(request, "comercial/empresa_form.html", {"form": form, "empresa": empresa, "regras": regras, "consulta": consulta})


@require_POST
@exige_perfil(*acesso.CADASTRO)
def empresa_receita(request, pk):
    """Busca de novo os dados públicos do CNPJ e completa o que estiver vazio no cadastro."""
    empresa = _empresa(request, pk)
    if not empresa.cnpj:
        messages.error(request, "A empresa não tem CNPJ. Edite o cadastro e informe o CNPJ.")
    elif not cadastro.pode_consultar(request.user):
        messages.error(request, "Muitas consultas em pouco tempo. Espere alguns minutos.")
    else:
        try:
            lido = receita.consultar(empresa.cnpj)
        except receita.NaoAchou:
            messages.error(request, "Não encontramos este CNPJ na Receita.")
        except receita.ForaDoAr:
            messages.error(request, "A consulta à Receita está fora do ar agora. Tente de novo em instantes.")
        else:
            receita.aplicar(empresa, lido, completar=True)
            empresa.save()
            messages.success(request, "Dados da Receita atualizados. O que já estava preenchido no cadastro foi mantido.")
            for aviso in receita.avisos(lido):
                messages.warning(request, aviso)
    return redirect("comercial:empresa", pk=empresa.pk)


@require_POST
@exige_perfil(*acesso.GESTAO)
def empresa_excluir(request, pk):
    empresa = _empresa(request, pk)
    if Negocio.objects.filter(empresa=empresa).exists():
        messages.error(request, "A empresa tem negócios e não pode ser excluída. Exclua os negócios antes.")
        return redirect("comercial:empresa", pk=empresa.pk)
    nome = empresa.nome
    empresa.delete()
    registrar(request.conta, request.user, Registro.Acao.EXCLUIU, f"Empresa excluída: {nome}")
    messages.success(request, f"{nome} foi excluída, com as pessoas dela.")
    return redirect("comercial:empresas")


# ---------------------------------------------------------------- pessoas


@exige_perfil(*acesso.CADASTRO)
def pessoas(request):
    base = acesso.pessoas_visiveis(request).select_related("empresa")
    busca = request.GET.get("q", "").strip()
    if busca:
        base = base.filter(
            Q(nome__icontains=busca)
            | Q(email__icontains=busca)
            | Q(cargo__icontains=busca)
            | Q(empresa__nome__icontains=busca)
        )
    return render(
        request, "comercial/pessoas.html", {"pagina": _pagina(request, base), "busca": busca}
    )


@exige_perfil(*acesso.CADASTRO)
def pessoa_nova(request, pk):
    empresa = _empresa(request, pk)
    form = PessoaForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        pessoa = form.save(commit=False)
        pessoa.empresa = empresa
        pessoa.save()
        messages.success(request, f"{pessoa.nome} cadastrada em {empresa.nome}.")
        return redirect("comercial:empresa", pk=empresa.pk)
    return render(request, "comercial/pessoa_form.html", {"form": form, "empresa": empresa})


def _pessoa(request, pk):
    return get_object_or_404(acesso.pessoas_visiveis(request).select_related("empresa"), pk=pk)


@exige_perfil(*acesso.CADASTRO)
def pessoa_editar(request, pk):
    pessoa = _pessoa(request, pk)
    form = PessoaForm(request.POST or None, instance=pessoa)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Pessoa salva.")
        return redirect("comercial:empresa", pk=pessoa.empresa_id)
    return render(
        request, "comercial/pessoa_form.html", {"form": form, "empresa": pessoa.empresa, "pessoa": pessoa}
    )


@require_POST
@exige_perfil(*acesso.CADASTRO)
def pessoa_excluir(request, pk):
    pessoa = _pessoa(request, pk)
    empresa, nome = pessoa.empresa_id, pessoa.nome
    pessoa.delete()
    messages.success(request, f"{nome} foi excluída.")
    return redirect("comercial:empresa", pk=empresa)


@require_POST
@exige_perfil(*acesso.GESTAO)
def empresas_distribuir(request):
    """Reparte as empresas marcadas entre os vendedores escolhidos."""
    ids = [int(v) for v in request.POST.getlist("empresa") if v.isdigit()]
    pessoas = [int(v) for v in request.POST.getlist("pessoa") if v.isdigit()]
    acao = request.POST.get("acao", "distribuir")
    try:
        if acao == "soltar":
            feito = carteira.soltar(request, ids)
            messages.success(
                request,
                f"{feito['quantas']} empresa{'s voltaram' if feito['quantas'] != 1 else ' voltou'} "
                "para a fila sem responsável."
                if feito["quantas"] else "Nenhuma das empresas marcadas tinha responsável.",
            )
        else:
            feito = carteira.distribuir(request, ids, pessoas)
            messages.success(
                request,
                f"{feito['quantas']} empresa{'s' if feito['quantas'] != 1 else ''} na carteira "
                f"de quem você escolheu — {feito['resumo']}.",
            )
    except carteira.NaoPode as erro:
        messages.error(request, str(erro))
    return redirect(request.POST.get("voltar") or "comercial:empresas")
