import json

from django.contrib import messages
from django.core.exceptions import ValidationError
from django.core.paginator import Paginator
from django.db.models import Count
from django.http import Http404, HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.clickjacking import xframe_options_sameorigin
from django.views.decorators.csp import csp_override
from django.views.decorators.http import require_POST

from identidade.servicos import RegraQuebrada
from nucleo.acesso import exige_perfil

from . import ancoras, aprovacao, assistente, barras, cores, enviada, estudio, imagens, layouts, politica, revisor, servicos
from . import blocos as regras
from .acesso import PERFIS
from .forms import (
    AssistenteForm, EnviadaEdicaoForm, EnviadaForm, EnvioForm, FormularioForm, PaginaForm, RespostasForm, nova_ficha,
)
from .models import CAMPOS, Aprovacao, Formulario, Imagem, Pagina, Resposta

POR_PAGINA = 25


def _pagina(pk, montada=False):
    """A página da conta. Com "montada", só serve a que tem blocos: a enviada pronta dá "não encontrada"."""
    pagina = get_object_or_404(Pagina.objects.select_related("formulario", "logo"), pk=pk)
    if montada and pagina.enviada:
        raise Http404
    return pagina


def _taxa(valor):
    return None if valor is None else f"{valor * 100:.1f}".replace(".", ",") + "%"


def _contexto_publico(pagina, blocos, envio=None, exemplo=True, origem=None, posicoes=None, aviso=None, canvas=False):
    """O que o template da página pública precisa. Usado no ar e nas prévias.

    "posicoes" só vem da prévia do editor: o número de cada bloco na lista da tela, para o
    mouse saber em qual bloco está mexendo.
    """
    formulario = pagina.formulario
    inicial = {"ficha": nova_ficha(), **(origem or {})}
    estilo = layouts.normalizar(pagina.layout)
    blocos, no_topo = layouts.montar(blocos, estilo)
    prontos = regras.preparar(blocos)
    if posicoes and len(posicoes) == len(prontos):
        for pronto, n in zip(prontos, posicoes):
            pronto["n"] = n
    # O id de cada seção: é para ele que os links do cabeçalho e do rodapé apontam.
    for i, ident in ancoras.por_posicao(blocos).items():
        if i < len(prontos):
            prontos[i]["ancora"] = ident
    nomes = ancoras.ids(blocos)
    return {
        "pagina": pagina,
        # As cores viram um arquivo de estilo com endereço próprio (ver views_publicas.cores).
        "cor": cores.normalizar(pagina.cor)[1:],
        "botao": cores.normalizar(pagina.cor_botao)[1:],
        "logo": pagina.logo.caminho if pagina.logo_id else "",
        "conta": pagina.conta if pagina.conta_id else None,
        "blocos": prontos,
        "layout": estilo,
        # No "Formulário ao lado" o formulário é desenhado dentro do topo, não na seção dele.
        "form_no_topo": regras.preparar([no_topo])[0] if no_topo else None,
        "cabecalho": barras.do_cabecalho(pagina, nomes),
        "rodape": barras.do_rodape(pagina, nomes),
        "formulario": formulario,
        "envio": envio or (EnvioForm(formulario, initial=inicial) if formulario else None),
        "exemplo": exemplo,
        # Texto da faixa da prévia quando quem vê é de fora (link de aprovação).
        "aviso": aviso,
        # No editor visual, os textos saem marcados como editáveis (ver templatetags/paginas_canvas.py).
        "canvas": canvas,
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
            d["nome"], d, request.user, request.conta,
            formulario=d["formulario"], cor=d["cor"], cor_botao=d["cor_botao"], logo=d["logo"],
        )
        if regras.exemplos(pagina.blocos):
            messages.success(request, "O assistente montou a página. Troque os textos entre colchetes pelo seu conteúdo e publique.")
        else:
            messages.success(request, "O assistente montou a página com as suas respostas. Confira os textos e publique.")
        return redirect("paginas:pagina_editar", pagina.pk)
    return render(request, "paginas/pagina_nova.html", {"form": form, "bases": cores.BASES})


@exige_perfil(*PERFIS)
def pagina_enviar(request):
    """Página pronta, feita fora do sistema: recebe o .html (ou o .zip) e cria o rascunho."""
    form = EnviadaForm(request.POST or None, request.FILES or None)
    if request.method == "POST" and form.is_valid():
        d = form.cleaned_data
        try:
            pagina = servicos.criar_enviada(d["nome"], d["arquivo"], request.user, request.conta, formulario=d["formulario"])
        except ValidationError as erro:
            form.add_error("arquivo", erro)
        else:
            avisos = len(pagina.arquivo_notas.get("avisos") or [])
            if avisos:
                messages.warning(request, f"Página recebida como rascunho, com {avisos} aviso{'s' if avisos > 1 else ''} sobre o que mudou. Leia antes de publicar.")
            else:
                messages.success(request, "Página recebida como rascunho. Confira a prévia e publique.")
            return redirect("paginas:pagina", pagina.pk)
    return render(request, "paginas/pagina_enviar.html", {"form": form})


def _editar_enviada(request, pagina):
    form = EnviadaEdicaoForm(request.POST or None, request.FILES or None, instance=pagina)
    if request.method == "POST" and form.is_valid():
        arquivo = form.cleaned_data.get("arquivo")
        try:
            if arquivo:
                servicos.trocar_arquivo(pagina, arquivo, request.user)
        except ValidationError as erro:
            form.add_error("arquivo", erro)
        else:
            form.save()
            if arquivo:
                messages.success(request, "Arquivo trocado no rascunho." + (" A versão no ar só muda quando você publicar de novo." if pagina.no_ar else ""))
            else:
                messages.success(request, "Ajustes salvos.")
            return redirect("paginas:pagina", pagina.pk)
    return render(request, "paginas/pagina_arquivo.html", {"form": form, "pagina": pagina, "analise": servicos.analise(pagina)})


def _previa_enviada(pagina):
    """O rascunho da página enviada pronta, com a política de conteúdo dela e o envio desligado."""
    return politica.aplicar(HttpResponse(enviada.montar(pagina.html, previa=True)), politica.DA_PREVIA_ENVIADA)


@exige_perfil(*PERFIS)
def pagina_refazer(request, pk):
    """Monta o rascunho de novo com respostas novas. O que está no ar não muda."""
    pagina = _pagina(pk, montada=True)
    form = RespostasForm(request.POST or None, initial=assistente.respostas_da_pagina(pagina))
    if request.method == "POST" and form.is_valid():
        servicos.refazer_com_assistente(pagina, form.cleaned_data, request.conta)
        messages.success(request, "O assistente refez o rascunho. O que está no ar só muda quando você publicar.")
        return redirect("paginas:pagina_editar", pagina.pk)
    return render(request, "paginas/pagina_refazer.html", {"form": form, "pagina": pagina})


@exige_perfil(*PERFIS)
def pagina(request, pk):
    pagina = _pagina(pk)
    analise = servicos.analise(pagina)
    total = servicos.numeros(pagina)
    mes = servicos.numeros(pagina, dias=30)
    link = request.build_absolute_uri(pagina.caminho_publico())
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
            "link": link,
            "aprovacoes": _aprovacoes(request, pagina),
            "validade_da_aprovacao": aprovacao.VALIDADE_DIAS,
            "divulgar": servicos.links_de_divulgacao(link),
            "origens": servicos.origens(pagina),
        },
    )


def _aprovacoes(request, pagina):
    lista = aprovacao.da_pagina(pagina)
    for item in lista:
        item.link = request.build_absolute_uri(item.caminho())
    return lista


@require_POST
@exige_perfil(*PERFIS)
def aprovacao_nova(request, pk):
    """Cria o link para alguém de fora ver o rascunho de agora e responder."""
    pagina = _pagina(pk)
    try:
        aprovacao.criar(pagina, request.user, para=request.POST.get("para", ""), recado=request.POST.get("recado", ""))
        messages.success(request, "Link de aprovação criado. Copie e envie a quem vai aprovar.")
    except RegraQuebrada as erro:
        messages.error(request, str(erro))
    return redirect(reverse("paginas:pagina", args=[pagina.pk]) + "#aprovacao")


@require_POST
@exige_perfil(*PERFIS)
def aprovacao_cancelar(request, pk, aprovacao_pk):
    pagina = _pagina(pk)
    item = get_object_or_404(Aprovacao, pk=aprovacao_pk, pagina=pagina)
    try:
        aprovacao.cancelar(item, request.user)
        messages.success(request, "Link cancelado. Quem abrir vê que ele não vale mais.")
    except RegraQuebrada as erro:
        messages.error(request, str(erro))
    return redirect(reverse("paginas:pagina", args=[pagina.pk]) + "#aprovacao")


@exige_perfil(*PERFIS)
def pagina_editar(request, pk):
    pagina = _pagina(pk)
    if pagina.enviada:
        return _editar_enviada(request, pagina)
    if request.method == "GET" and "lista" not in request.GET:
        return _estudio(request, pagina)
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
            "imagens": imagens.da_conta(),
            "bases": cores.BASES,
            "ancoras": ancoras.de(blocos),
            "layouts": layouts.para_a_tela(),
        },
    )


# --- editor visual -----------------------------------------------------------------------


def _estudio(request, pagina):
    """A tela do editor visual: a página no meio, editada nela mesma, e o assistente ao lado."""
    return render(
        request,
        "paginas/pagina_estudio.html",
        {
            "form": PaginaForm(instance=pagina),
            "pagina": pagina,
            "blocos": regras.rascunho(pagina.blocos),
            "definicoes": regras.definicoes(),
            "descricoes": estudio.DESCRICOES,
            "dicas": estudio.DICAS,
            "modelos": estudio.modelos(pagina),
            "imagens": imagens.da_conta(),
            "bases": cores.BASES,
            "ancoras": ancoras.de(regras.rascunho(pagina.blocos)),
            "layouts": layouts.para_a_tela(),
            "analise": estudio.para_a_tela(servicos.analise(pagina), revisor.revisar(pagina, regras.rascunho(pagina.blocos))),
            "ideias": assistente.ideias_de_titulo(pagina.objetivo, pagina.oferta, pagina.publico, pagina.tom) if pagina.oferta else [],
        },
    )


def _com_os_ajustes_da_tela(request, pagina):
    """Aplica à página, sem gravar, as cores, o logo e o formulário que estão na tela do editor."""
    for campo in ("cor", "cor_botao"):
        try:
            setattr(pagina, campo, cores.normalizar(request.POST.get(campo)))
        except ValidationError:
            pass  # cor ainda sendo digitada: segue com a que estava
    if "logo" in request.POST:
        logo = request.POST.get("logo")
        pagina.logo = Imagem.objects.defer("conteudo").filter(pk=logo).first() if (logo or "").isdigit() else None
    formulario = Formulario.objects.filter(pk=request.POST.get("formulario") or 0).first()
    if formulario:
        pagina.formulario = formulario
    return pagina


def _blocos_da_tela(request):
    try:
        return regras.rascunho(json.loads(request.POST.get("blocos") or "[]"))
    except ValueError:
        return []


@csp_override(politica.DA_PREVIA)
@xframe_options_sameorigin
@exige_perfil(*PERFIS)
def estudio_canvas(request, pk):
    """A página dentro do editor visual, com os textos editáveis. No POST, mostra o que está na tela; nada é gravado."""
    pagina = _pagina(pk, montada=True)
    blocos = regras.rascunho(pagina.blocos)
    if request.method == "POST":
        blocos = _blocos_da_tela(request)
        _com_os_ajustes_da_tela(request, pagina)
    contexto = _contexto_publico(pagina, blocos, posicoes=list(range(len(blocos))), canvas=True)
    return render(request, "paginas/publico/pagina.html", contexto)


@require_POST
@exige_perfil(*PERFIS)
def estudio_rascunho(request, pk):
    """Salvamento automático do editor visual.

    Grava quando tudo está válido. Quando não está (um título obrigatório ainda vazio, por
    exemplo), não grava e diz o que falta; em qualquer caso devolve a análise do assistente
    para o que está na tela.
    """
    pagina = _pagina(pk, montada=True)
    form = PaginaForm(request.POST, instance=pagina)
    na_tela = _blocos_da_tela(request)
    if form.is_valid():
        form.save()
        analise = servicos.analise(pagina)
        erros = []
    else:
        erros = [str(e) for lista in form.errors.values() for e in lista]
        pagina = _com_os_ajustes_da_tela(request, _pagina(pk, montada=True))
        analise = servicos.analise(pagina, blocos=na_tela)
    return JsonResponse(
        {
            "salvo": not erros,
            "erros": erros[:3],
            # As notas do revisor seguem os blocos como estão na tela: é pela posição que o editor as mostra.
            "analise": estudio.para_a_tela(analise, revisor.revisar(pagina, na_tela)),
            "mudancas": pagina.tem_mudancas if not erros else True,
        }
    )


@require_POST
@csp_override(politica.DA_PREVIA)
@xframe_options_sameorigin
@exige_perfil(*PERFIS)
def previa_do_editor(request, pk):
    """A prévia do que está na tela de edição, antes de salvar. Nada é gravado."""
    pagina = _pagina(pk, montada=True)
    posicoes = []
    try:
        brutos = json.loads(request.POST.get("blocos") or "[]")
        posicoes = [n for n, b in enumerate(brutos) if regras.preenchido(b)]
        blocos = regras.limpar([brutos[n] for n in posicoes])
    except Exception:  # noqa: BLE001 - a prévia nunca quebra a edição
        blocos = []
    for campo in ("cor", "cor_botao"):
        try:
            setattr(pagina, campo, cores.normalizar(request.POST.get(campo)))
        except ValidationError:
            pass  # cor ainda sendo digitada: a prévia segue com a que estava
    logo = request.POST.get("logo")
    pagina.logo = Imagem.objects.defer("conteudo").filter(pk=logo).first() if (logo or "").isdigit() else None
    formulario = Formulario.objects.filter(pk=request.POST.get("formulario") or 0).first()
    if formulario:
        pagina.formulario = formulario
    return render(request, "paginas/publico/pagina.html", _contexto_publico(pagina, blocos, posicoes=posicoes))


def _texto(request, campo, maximo):
    return (request.POST.get(campo) or "")[:maximo]


def _previa_do_assistente(request, pagina=None):
    """A página como o assistente montaria com o que está digitado agora. Nada é gravado."""
    d = request.POST
    objetivo = d.get("objetivo") if d.get("objetivo") in Pagina.Objetivo.values else None
    objetivo = objetivo or (pagina.objetivo if pagina else Pagina.Objetivo.MATERIAL)
    tom = d.get("tom") if d.get("tom") in Pagina.Tom.values else Pagina.Tom.DIRETO
    oferta = _texto(request, "oferta", 200)
    montada = assistente.montar(
        objetivo,
        oferta,
        _texto(request, "publico", 160),
        tom,
        request.conta.nome,
        problema=_texto(request, "problema", 200),
        beneficios=_texto(request, "beneficios", 1200),
        depoimento=_texto(request, "depoimento", 600),
        autor=_texto(request, "autor", 120),
    )
    if pagina is None:
        # Página nova: as cores, o logo e o formulário vêm do que está escolhido na tela.
        pagina = Pagina(nome=_texto(request, "nome", 80) or "Nova página")
        pagina.conta = request.conta
        for campo in ("cor", "cor_botao"):
            try:
                setattr(pagina, campo, cores.normalizar(d.get(campo)))
            except ValidationError:
                pass  # cor ainda sendo digitada: fica a padrão
        logo, escolhido = d.get("logo") or "", d.get("formulario") or ""
        pagina.logo = Imagem.objects.defer("conteudo").filter(pk=logo).first() if logo.isdigit() else None
        pagina.formulario = Formulario.objects.filter(pk=escolhido).first() if escolhido.isdigit() else None
        if pagina.formulario is None:
            # O formulário recomendado, só para mostrar: ele é criado de verdade ao montar a página.
            pagina.formulario = Formulario(**assistente.sugerir_formulario(objetivo, oferta, tom, request.conta.nome))
    else:
        # Refazer: a imagem do topo é da pessoa e fica, como no rascunho que será gravado.
        topo = next((b for b in pagina.blocos if b.get("tipo") == "topo"), {})
        montada["blocos"][0].update(imagem=topo.get("imagem", ""), alt=topo.get("alt", ""))
    pagina.objetivo, pagina.tom = objetivo, tom
    pagina.titulo_busca, pagina.descricao_busca = montada["titulo_busca"], montada["descricao_busca"]
    return render(request, "paginas/publico/pagina.html", _contexto_publico(pagina, montada["blocos"]))


@require_POST
@csp_override(politica.DA_PREVIA)
@xframe_options_sameorigin
@exige_perfil(*PERFIS)
def previa_da_nova(request):
    return _previa_do_assistente(request)


@require_POST
@csp_override(politica.DA_PREVIA)
@xframe_options_sameorigin
@exige_perfil(*PERFIS)
def previa_do_refazer(request, pk):
    return _previa_do_assistente(request, _pagina(pk, montada=True))


@csp_override(politica.DA_PAGINA)
@xframe_options_sameorigin
@exige_perfil(*PERFIS)
def pagina_previa(request, pk):
    """O rascunho em página inteira, como o visitante vai ver. Só para a equipe."""
    pagina = _pagina(pk)
    if pagina.enviada:
        return _previa_enviada(pagina)
    return render(request, "paginas/publico/pagina.html", _contexto_publico(pagina, pagina.blocos))


@require_POST
@exige_perfil(*PERFIS)
def pagina_acao(request, pk):
    pagina = _pagina(pk)
    acao = request.POST.get("acao")
    try:
        if acao == "publicar":
            situacao, pedido = aprovacao.estado(pagina)
            servicos.publicar(pagina, request.user)
            messages.success(request, "Página no ar.")
            if situacao in ("aguardando", "ajustes", "aprovada_antes"):
                quem = pedido.respondido_por or pedido.para or "quem recebeu o link"
                recado = {
                    "aguardando": f"A página foi ao ar sem a resposta de {quem} ao link de aprovação.",
                    "ajustes": f"A página foi ao ar com um pedido de ajustes de {quem} em aberto.",
                    "aprovada_antes": f"A versão que foi ao ar é diferente da que {quem} aprovou.",
                }[situacao]
                messages.warning(request, recado)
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


@require_POST
@exige_perfil(*PERFIS)
def pagina_conselho(request, pk):
    """O assistente faz no rascunho o que ele mesmo sugeriu."""
    pagina = _pagina(pk, montada=True)
    if request.headers.get("X-Requested-With") == "fetch":
        # Pelo editor visual: devolve o rascunho como ficou, para a tela se atualizar sem recarregar.
        try:
            feito = servicos.aplicar_conselho(pagina, request.POST.get("acao", ""), request.conta)
        except RegraQuebrada as erro:
            return JsonResponse({"erro": str(erro)}, status=400)
        pagina.refresh_from_db()
        return JsonResponse({"feito": feito, "blocos": regras.rascunho(pagina.blocos)})
    try:
        messages.success(request, servicos.aplicar_conselho(pagina, request.POST.get("acao", ""), request.conta))
    except RegraQuebrada as erro:
        messages.error(request, str(erro))
    return redirect("paginas:pagina", pagina.pk)


@require_POST
@exige_perfil(*PERFIS)
def pagina_titulo(request, pk):
    pagina = _pagina(pk, montada=True)
    try:
        servicos.usar_titulo(pagina, request.POST.get("titulo", ""))
        messages.success(request, "Título trocado no rascunho.")
    except RegraQuebrada as erro:
        messages.error(request, str(erro))
    return redirect("paginas:pagina", pagina.pk)


# --- imagens -----------------------------------------------------------------------------


@exige_perfil(*PERFIS)
def imagens_lista(request):
    lista = list(Imagem.objects.defer("conteudo"))
    total = sum(i.tamanho for i in lista)
    return render(
        request,
        "paginas/imagens.html",
        {"imagens": lista, "total_mb": f"{total / 1024 / 1024:.1f}".replace(".", ","), "maximo": imagens.MAXIMO_POR_CONTA},
    )


@require_POST
@exige_perfil(*PERFIS)
def imagem_enviar(request):
    """Recebe uma imagem. O editor chama por trás (e recebe JSON); a tela de imagens, pelo formulário."""
    pelo_editor = request.headers.get("X-Requested-With") == "fetch"
    if pelo_editor:
        try:
            imagem = imagens.guardar(request.FILES.get("imagem"), request.user)
        except ValidationError as erro:
            return JsonResponse({"erro": " ".join(erro.messages)}, status=400)
        return JsonResponse({"url": imagem.caminho, "nome": imagem.nome, "id": imagem.pk})

    # Pela tela de imagens: uma ou várias de uma vez. As que entram, entram; as outras são nomeadas.
    arquivos = request.FILES.getlist("imagem")
    if not arquivos:
        messages.error(request, "Escolha a imagem.")
        return redirect("paginas:imagens")
    if len(arquivos) > imagens.MAXIMO_POR_ENVIO:
        messages.error(request, f"Envie até {imagens.MAXIMO_POR_ENVIO} imagens por vez.")
        return redirect("paginas:imagens")
    guardadas, recusadas = 0, []
    for arquivo in arquivos:
        try:
            imagens.guardar(arquivo, request.user)
            guardadas += 1
        except ValidationError as erro:
            recusadas.append(f"{arquivo.name}: {' '.join(erro.messages)}")
    if guardadas:
        messages.success(request, "Imagem guardada." if guardadas == 1 else f"{guardadas} imagens guardadas.")
    for recusada in recusadas:
        messages.error(request, recusada)
    return redirect("paginas:imagens")


@require_POST
@exige_perfil(*PERFIS)
def imagem_excluir(request, pk):
    imagem = get_object_or_404(Imagem.objects.defer("conteudo"), pk=pk)
    try:
        imagens.excluir(imagem)
        messages.success(request, "Imagem excluída.")
    except ValidationError as erro:
        messages.error(request, " ".join(erro.messages))
    return redirect("paginas:imagens")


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
