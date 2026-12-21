"""Regras das páginas e dos formulários: criar, publicar, contar visitas e receber envios."""

from datetime import timedelta

from django.db import IntegrityError, transaction
from django.db.models import F, Sum
from django.utils import timezone
from django.utils.text import slugify

from identidade.servicos import RegraQuebrada
from marketing import servicos as marketing
from marketing.models import Contato, EventoDoContato, Fluxo
from nucleo.models import Registro, registrar

from . import assistente, conselheiro, cores, enviada, imagens
from . import blocos as regras
from .models import Formulario, NumerosDoDia, Pagina, Resposta


def endereco_livre(base, exceto=None):
    """O endereço pedido ou, se já houver, o mesmo com -2, -3..."""
    base = (base or "pagina")[:56].strip("-") or "pagina"
    usados = Pagina.objects.all()
    if exceto is not None:
        usados = usados.exclude(pk=exceto.pk)
    usados = set(usados.filter(endereco__startswith=base).values_list("endereco", flat=True))
    if base not in usados:
        return base
    n = 2
    while f"{base}-{n}" in usados:
        n += 1
    return f"{base}-{n}"


RESPOSTAS = ("objetivo", "oferta", "publico", "tom", "problema", "beneficios", "depoimento", "autor")


def _so_respostas(dados):
    return {chave: dados.get(chave) or "" for chave in RESPOSTAS}


@transaction.atomic
def _botao_do_topo(blocos):
    """O mesmo texto do botão do topo, para o cabeçalho falar a mesma língua da página."""
    for bloco in blocos:
        if bloco.get("tipo") == "topo" and bloco.get("botao"):
            return bloco["botao"][:40]
    return "Quero saber mais"


def criar_com_assistente(nome, respostas, por, conta, formulario=None, cor=None, cor_botao=None, logo=None):
    """Cria o rascunho montado pelo assistente. Sem formulário escolhido, cria o recomendado."""
    r = _so_respostas(respostas)
    r["tom"] = r["tom"] or Pagina.Tom.DIRETO
    if formulario is None:
        formulario = Formulario.objects.create(
            **assistente.sugerir_formulario(r["objetivo"], r["oferta"], r["tom"], conta.nome)
        )
    montada = assistente.montar(conta_nome=conta.nome, **r)
    pagina = Pagina.objects.create(
        nome=nome,
        endereco=endereco_livre(montada["endereco"]),
        objetivo=r["objetivo"],
        oferta=r["oferta"],
        publico=r["publico"],
        tom=r["tom"],
        problema=r["problema"],
        cor=cor or cores.COR_PADRAO,
        cor_botao=cor_botao or cores.BOTAO_PADRAO,
        logo=logo,
        titulo_busca=montada["titulo_busca"],
        descricao_busca=montada["descricao_busca"],
        formulario=formulario,
        blocos=montada["blocos"],
        # A página já nasce com as duas barras: o cabeçalho leva ao formulário e o rodapé
        # dá à empresa um lugar de contato. Quem não quiser, desmarca no editor.
        cabecalho=True,
        cabecalho_botao=_botao_do_topo(montada["blocos"]),
        rodape=True,
        criado_por=por,
    )
    registrar(conta, por, Registro.Acao.MARKETING, f"Criou a página {pagina.nome} com o assistente")
    return pagina


# --- página enviada pronta ---------------------------------------------------------------


@transaction.atomic
def criar_enviada(nome, arquivo, por, conta, formulario=None):
    """Cria o rascunho a partir de um .html ou .zip. Página com formulário e sem um escolhido ganha o seu."""
    lida = enviada.receber(arquivo, por)
    notas = lida["notas"]
    if formulario is None and notas["formularios"]:
        formulario = Formulario.objects.create(**enviada.formulario_sugerido(nome, notas))
    pagina = Pagina.objects.create(
        nome=nome,
        endereco=endereco_livre(slugify(nome)),
        objetivo=Pagina.Objetivo.MATERIAL,
        modo=Pagina.Modo.ARQUIVO,
        html=lida["html"],
        arquivo_nome=(arquivo.name or "")[:160],
        arquivo_notas=notas,
        titulo_busca=notas["titulo"][:70],
        descricao_busca=notas["descricao"][:160],
        formulario=formulario,
        criado_por=por,
    )
    registrar(conta, por, Registro.Acao.MARKETING, f"Enviou a página pronta {pagina.nome}")
    return pagina


@transaction.atomic
def trocar_arquivo(pagina, arquivo, por):
    """Troca o rascunho pelo arquivo novo. O que está no ar só muda ao publicar."""
    lida = enviada.receber(arquivo, por)
    pagina.html = lida["html"]
    pagina.arquivo_nome = (arquivo.name or "")[:160]
    pagina.arquivo_notas = {**lida["notas"], **({"no_ar": pagina.arquivo_notas["no_ar"]} if (pagina.arquivo_notas or {}).get("no_ar") else {})}
    pagina.titulo_busca = lida["notas"]["titulo"][:70]
    pagina.descricao_busca = lida["notas"]["descricao"][:160]
    pagina.save()
    return pagina


def refazer_com_assistente(pagina, respostas, conta):
    """Monta o rascunho de novo com respostas novas. O que está no ar não muda."""
    r = _so_respostas(respostas)
    r["tom"] = r["tom"] or pagina.tom
    montada = assistente.montar(conta_nome=conta.nome, **r)
    # A imagem do topo é da pessoa: fica.
    topo_antigo = next((b for b in pagina.blocos if b.get("tipo") == "topo"), {})
    montada["blocos"][0].update(imagem=topo_antigo.get("imagem", ""), alt=topo_antigo.get("alt", ""))
    for campo in ("objetivo", "oferta", "publico", "tom", "problema"):
        setattr(pagina, campo, r[campo])
    pagina.blocos = montada["blocos"]
    pagina.titulo_busca = montada["titulo_busca"]
    pagina.descricao_busca = montada["descricao_busca"]
    pagina.save()
    return pagina


def usar_titulo(pagina, titulo):
    """Troca o título do topo por uma das ideias do assistente."""
    ideias = assistente.ideias_de_titulo(pagina.objetivo, pagina.oferta, pagina.publico, pagina.tom)
    if titulo not in ideias:
        raise RegraQuebrada("Este título não está entre as ideias do assistente.")
    blocos = [dict(b) for b in pagina.blocos]
    topo = next((b for b in blocos if b.get("tipo") == "topo"), None)
    if topo is None:
        raise RegraQuebrada("A página não tem o bloco Topo. Inclua-o antes de escolher o título.")
    topo["titulo"] = titulo
    pagina.blocos = blocos
    pagina.save()


def aplicar_conselho(pagina, acao, conta):
    """Faz no rascunho o que o conselheiro sugeriu. Devolve a frase do que foi feito."""
    objetivo, tom = pagina.objetivo, pagina.tom or Pagina.Tom.DIRETO
    receita = assistente.RECEITAS[objetivo]
    blocos = [dict(b) for b in pagina.blocos]
    topo = next((b for b in blocos if b.get("tipo") == "topo"), None)

    def antes_do_formulario(bloco):
        onde = next((n for n, b in enumerate(blocos) if b.get("tipo") in ("formulario", "chamada")), len(blocos))
        blocos.insert(onde, bloco)

    def modelo(tipo):
        return assistente.bloco_modelo(objetivo, tipo, pagina.publico, tom)

    if acao == "incluir_topo" and topo is None:
        titulo = assistente.ideias_de_titulo(objetivo, pagina.oferta, pagina.publico, tom)[0]
        blocos.insert(0, {"tipo": "topo", "titulo": titulo, "subtitulo": receita["subtitulos"][tom], "botao": receita["botoes"][tom], "imagem": "", "alt": ""})
        feito = "Incluí o topo com título, subtítulo e botão."
    elif acao == "subir_topo" and topo is not None:
        blocos.remove(topo)
        blocos.insert(0, topo)
        feito = "Subi o topo para o começo da página."
    elif acao == "subtitulo" and topo is not None:
        topo["subtitulo"] = receita["subtitulos"][tom]
        feito = "Escrevi o subtítulo."
    elif acao == "botao_topo" and topo is not None:
        topo["botao"] = receita["botoes"][tom]
        feito = f"O botão do topo agora diz \"{topo['botao']}\"."
    elif acao == "igualar_botoes" and topo is not None:
        for bloco in blocos:
            if bloco.get("tipo") == "chamada":
                bloco["botao"] = topo.get("botao") or bloco["botao"]
        feito = "Deixei o botão da chamada final igual ao do topo."
    elif acao == "incluir_formulario" and not regras.tem(blocos, "formulario"):
        onde = next((n for n, b in enumerate(blocos) if b.get("tipo") == "chamada"), len(blocos))
        blocos.insert(onde, modelo("formulario"))
        feito = "Incluí o bloco do formulário."
    elif acao == "incluir_beneficios" and not regras.tem(blocos, "beneficios"):
        blocos.insert(1 if topo is not None and blocos[0] is topo else 0, modelo("beneficios"))
        feito = "Incluí o bloco de benefícios. Troque os textos entre colchetes."
    elif acao == "incluir_prova" and not regras.tem(blocos, "prova"):
        antes_do_formulario(modelo("prova"))
        feito = "Incluí o bloco de depoimento. Troque os textos entre colchetes."
    elif acao == "incluir_perguntas" and not regras.tem(blocos, "perguntas"):
        antes_do_formulario(modelo("perguntas"))
        feito = "Incluí as perguntas frequentes. Complete as respostas entre colchetes."
    elif acao == "incluir_chamada" and not regras.tem(blocos, "chamada"):
        chamada = modelo("chamada")
        if topo is not None and topo.get("botao"):
            chamada["botao"] = topo["botao"]
        blocos.append(chamada)
        feito = "Incluí a chamada final, com o mesmo botão do topo."
    elif acao == "texto_busca":
        busca = assistente.textos_de_busca(objetivo, pagina.oferta or pagina.nome, tom, conta.nome)
        pagina.titulo_busca, pagina.descricao_busca = busca["titulo_busca"], busca["descricao_busca"]
        feito = "Escrevi o título e a descrição para o Google."
    else:
        raise RegraQuebrada("Esta sugestão não se aplica mais à página. Atualize a tela.")
    pagina.blocos = blocos
    pagina.save()
    return feito


# --- números -----------------------------------------------------------------------------


def numeros(pagina, dias=None):
    consulta = NumerosDoDia.objects.filter(pagina=pagina)
    if dias:
        consulta = consulta.filter(dia__gte=timezone.localdate() - timedelta(days=dias - 1))
    soma = consulta.aggregate(visitas=Sum("visitas"), envios=Sum("envios"))
    visitas, envios = soma["visitas"] or 0, soma["envios"] or 0
    return {"visitas": visitas, "envios": envios, "taxa": (envios / visitas) if visitas else None}


def numeros_de_todas():
    """{pagina_id: {"visitas", "envios", "taxa"}} numa consulta só."""
    linhas = NumerosDoDia.objects.values("pagina_id").annotate(v=Sum("visitas"), e=Sum("envios"))
    return {
        l["pagina_id"]: {"visitas": l["v"] or 0, "envios": l["e"] or 0, "taxa": (l["e"] / l["v"]) if l["v"] else None}
        for l in linhas
    }


def media_da_conta(exceto=None):
    """Taxa média das outras páginas com visitas suficientes para comparar."""
    visitas = envios = 0
    for pagina_id, n in numeros_de_todas().items():
        if exceto is not None and pagina_id == exceto.pk:
            continue
        if n["visitas"] >= conselheiro.MINIMO_DE_VISITAS:
            visitas += n["visitas"]
            envios += n["envios"]
    return (envios / visitas) if visitas else None


def _somar(pagina, campo):
    hoje = timezone.localdate()
    for _ in range(2):
        if NumerosDoDia.objects.filter(pagina=pagina, dia=hoje).update(**{campo: F(campo) + 1}):
            return
        try:
            with transaction.atomic():
                NumerosDoDia.objects.create(pagina=pagina, dia=hoje, **{campo: 1})
            return
        except IntegrityError:
            continue  # outra visita criou a linha do dia no mesmo instante: soma na próxima volta


def registrar_visita(pagina):
    _somar(pagina, "visitas")


def tem_fluxo_da_etiqueta(formulario):
    """Há fluxo ligado que começa pela etiqueta do formulário? None quando não há etiqueta."""
    if formulario is None or not formulario.etiqueta:
        return None
    return Fluxo.objects.filter(
        situacao=Fluxo.Situacao.ATIVO, gatilho=Fluxo.Gatilho.ETIQUETA, etiqueta__nome__iexact=formulario.etiqueta
    ).exists()


def analise(pagina, blocos=None):
    """A nota e os conselhos da página, já com os números da conta e a situação da aprovação."""
    from . import aprovacao

    resultado = _analise(pagina, blocos)
    # Com "blocos", a análise é de uma versão que ainda está na tela: a aprovação não entra.
    return aprovacao.anotar(pagina, resultado) if blocos is None and pagina.pk else resultado


def _analise(pagina, blocos=None):
    if pagina.enviada:
        return conselheiro.analisar_enviada(
            pagina,
            numeros=numeros(pagina),
            media_da_conta=media_da_conta(exceto=pagina),
            peso_das_imagens=imagens.peso_do_html(pagina.html),
        )
    return conselheiro.analisar(
        pagina,
        blocos=blocos,
        numeros=numeros(pagina),
        media_da_conta=media_da_conta(exceto=pagina),
        # Sem etiqueta no formulário não há fluxo que comece por ela: conta como "não tem".
        fluxo_da_etiqueta=bool(tem_fluxo_da_etiqueta(pagina.formulario)),
        peso_das_imagens=imagens.peso(pagina.blocos if blocos is None else blocos),
    )


# --- publicar ----------------------------------------------------------------------------


def publicar(pagina, por):
    """Põe no ar a versão do rascunho. O que impede a publicação vem do conselheiro."""
    impede = analise(pagina)["impede"]
    if impede:
        raise RegraQuebrada("A página ainda não pode ir ao ar: " + "; ".join(i["titulo"].lower() for i in impede) + ".")
    primeira = pagina.publicada_em is None
    pagina.publicados = pagina.blocos
    pagina.html_publicado = pagina.html
    if pagina.enviada:
        # Guarda junto o que a leitura achou na versão que vai ao ar, para o "descartar" voltar inteiro.
        notas = {k: v for k, v in (pagina.arquivo_notas or {}).items() if k != "no_ar"}
        pagina.arquivo_notas = {**notas, "no_ar": {**notas, "arquivo": pagina.arquivo_nome}}
    pagina.situacao = Pagina.Situacao.PUBLICADA
    pagina.publicada_em = pagina.publicada_em or timezone.now()
    pagina.save()
    texto = "Publicou a página" if primeira else "Publicou a versão nova da página"
    registrar(pagina.conta, por, Registro.Acao.MARKETING, f"{texto} {pagina.nome}")


def pausar(pagina, por):
    if pagina.situacao != Pagina.Situacao.PUBLICADA:
        return
    pagina.situacao = Pagina.Situacao.PAUSADA
    pagina.save()
    registrar(pagina.conta, por, Registro.Acao.MARKETING, f"Tirou do ar a página {pagina.nome}")


def descartar_mudancas(pagina):
    """Volta o rascunho ao que está no ar."""
    if pagina.enviada:
        if pagina.html_publicado:
            pagina.html = pagina.html_publicado
            no_ar = (pagina.arquivo_notas or {}).get("no_ar")
            if no_ar:
                pagina.arquivo_nome = no_ar.get("arquivo", pagina.arquivo_nome)
                pagina.arquivo_notas = {**{k: v for k, v in no_ar.items() if k != "arquivo"}, "no_ar": no_ar}
            pagina.save()
        return
    if pagina.publicados:
        pagina.blocos = pagina.publicados
        pagina.save()


def duplicar(pagina, por):
    copia = Pagina.objects.create(
        nome=f"{pagina.nome} (cópia)"[:80],
        endereco=endereco_livre(pagina.endereco),
        objetivo=pagina.objetivo,
        oferta=pagina.oferta,
        publico=pagina.publico,
        tom=pagina.tom,
        problema=pagina.problema,
        cor=pagina.cor,
        cor_botao=pagina.cor_botao,
        logo=pagina.logo,
        titulo_busca=pagina.titulo_busca,
        descricao_busca=pagina.descricao_busca,
        formulario=pagina.formulario,
        blocos=pagina.blocos,
        modo=pagina.modo,
        html=pagina.html,
        arquivo_nome=pagina.arquivo_nome,
        arquivo_notas=pagina.arquivo_notas,
        criado_por=por,
    )
    return copia


def excluir(pagina, por):
    nome = pagina.nome
    pagina.delete()
    registrar(pagina.conta, por, Registro.Acao.MARKETING, f"Excluiu a página {nome}")


def excluir_formulario(formulario, por):
    if formulario.paginas.exists():
        raise RegraQuebrada("O formulário está em uso numa página. Troque o formulário da página antes de excluir.")
    nome = formulario.nome
    formulario.delete()
    registrar(formulario.conta, por, Registro.Acao.MARKETING, f"Excluiu o formulário {nome} e as respostas dele")


# --- receber um envio --------------------------------------------------------------------


@transaction.atomic
def receber(formulario, dados, consentiu, pagina=None, origem=None):
    """Guarda a resposta e, com consentimento, põe a pessoa nos contatos de marketing.

    Quem já é contato tem os dados que faltavam completados. Quem tinha saído da lista só
    volta a receber se marcar a caixa de novo.
    """
    email = dados["email"].strip().lower()
    onde = f"formulário {formulario.nome}" + (f", página {pagina.nome}" if pagina else "")
    campos = {
        "nome": dados.get("nome", ""),
        "telefone": dados.get("telefone", ""),
        "cargo": dados.get("cargo", ""),
        "empresa_nome": dados.get("empresa", ""),
    }
    contato = Contato.objects.filter(email=email).first()
    novo = False
    if contato is None and consentiu:
        contato = marketing.criar_contato(
            email,
            Contato.BaseLegal.CONSENTIMENTO,
            detalhe=f"Marcou a caixa de consentimento no {onde}",
            origem=Contato.Origem.FORMULARIO,
            **campos,
        )
        novo = True
    elif contato is not None:
        mudou = [c for c, v in campos.items() if v and not getattr(contato, c)]
        for campo in mudou:
            setattr(contato, campo, campos[campo])
        if mudou:
            contato.save(update_fields=mudou + ["atualizado_em"])
        if consentiu and contato.descadastrado_em:
            marketing.recadastrar(contato, f"Marcou a caixa de consentimento no {onde}", None)
    if contato is not None:
        marketing.anotar(contato, EventoDoContato.Tipo.FORMULARIO, onde[:1].upper() + onde[1:])
        if formulario.etiqueta:
            marketing.etiquetar(contato, formulario.etiqueta)
    resposta = Resposta.objects.create(
        formulario=formulario,
        pagina=pagina,
        contato=contato,
        dados=dados,
        consentiu=consentiu,
        contato_novo=novo,
        origem={k: v for k, v in (origem or {}).items() if v},
    )
    if pagina is not None:
        _somar(pagina, "envios")
    return resposta


def origens(pagina, limite=2000):
    """De onde vieram os envios da página: [(fonte, quantos)], da maior para a menor."""
    contagem = {}
    for origem in pagina.respostas.values_list("origem", flat=True)[:limite]:
        fonte = (origem or {}).get("fonte") or "Direto ou sem marcação"
        contagem[fonte] = contagem.get(fonte, 0) + 1
    return sorted(contagem.items(), key=lambda par: (-par[1], par[0]))


# Links prontos para divulgar, cada um marcando de onde a visita vem.
CANAIS = [("E-mail", "email", "email"), ("WhatsApp", "whatsapp", "mensagem"), ("Instagram", "instagram", "social"), ("Anúncio", "anuncio", "pago")]


def links_de_divulgacao(link):
    return [{"canal": nome, "link": f"{link}?utm_source={fonte}&utm_medium={meio}"} for nome, fonte, meio in CANAIS]
