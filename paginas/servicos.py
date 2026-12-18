"""Regras das páginas e dos formulários: criar, publicar, contar visitas e receber envios."""

from datetime import timedelta

from django.db import IntegrityError, transaction
from django.db.models import F, Sum
from django.utils import timezone

from identidade.servicos import RegraQuebrada
from marketing import servicos as marketing
from marketing.models import Contato, EventoDoContato, Fluxo
from nucleo.models import Registro, registrar

from . import assistente, conselheiro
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


@transaction.atomic
def criar_com_assistente(nome, objetivo, oferta, publico, tom, tema, formulario, por, conta):
    """Cria o rascunho montado pelo assistente. Sem formulário escolhido, cria o recomendado."""
    if formulario is None:
        formulario = Formulario.objects.create(**assistente.sugerir_formulario(objetivo, oferta, tom, conta.nome))
    montada = assistente.montar(objetivo, oferta, publico, tom, conta.nome)
    pagina = Pagina.objects.create(
        nome=nome,
        endereco=endereco_livre(montada["endereco"]),
        objetivo=objetivo,
        oferta=oferta,
        publico=publico,
        tom=tom,
        tema=tema,
        titulo_busca=montada["titulo_busca"],
        descricao_busca=montada["descricao_busca"],
        formulario=formulario,
        blocos=montada["blocos"],
        criado_por=por,
    )
    registrar(conta, por, Registro.Acao.MARKETING, f"Criou a página {pagina.nome} com o assistente")
    return pagina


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
    """A nota e os conselhos da página, já com os números da conta."""
    return conselheiro.analisar(
        pagina,
        blocos=blocos,
        numeros=numeros(pagina),
        media_da_conta=media_da_conta(exceto=pagina),
        fluxo_da_etiqueta=tem_fluxo_da_etiqueta(pagina.formulario),
    )


# --- publicar ----------------------------------------------------------------------------


def publicar(pagina, por):
    """Põe no ar a versão do rascunho. O que impede a publicação vem do conselheiro."""
    impede = analise(pagina)["impede"]
    if impede:
        raise RegraQuebrada("A página ainda não pode ir ao ar: " + "; ".join(i["titulo"].lower() for i in impede) + ".")
    primeira = pagina.publicada_em is None
    pagina.publicados = pagina.blocos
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
        tema=pagina.tema,
        titulo_busca=pagina.titulo_busca,
        descricao_busca=pagina.descricao_busca,
        formulario=pagina.formulario,
        blocos=pagina.blocos,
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
def receber(formulario, dados, consentiu, pagina=None):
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
    )
    if pagina is not None:
        _somar(pagina, "envios")
    return resposta
