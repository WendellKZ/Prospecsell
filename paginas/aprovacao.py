"""Link de aprovação: o rascunho de uma página, para alguém de fora ver e responder.

Quem recebe o link não tem login. Por isso:

- o link vale pelo segredo que carrega (sorteado, comprido), tem prazo e pode ser cancelado;
- mostra o retrato do rascunho tirado na criação do link, não o rascunho de agora: a resposta
  fica presa a uma versão, e dá para dizer "o rascunho mudou depois da aprovação";
- o formulário da página fica desligado, a visita não é contada e o link não vai ao Google;
- cada link aceita uma resposta. Para outra rodada, cria-se outro link.
"""

import copy
import re
import secrets
from datetime import timedelta

from django.conf import settings
from django.db import transaction
from django.urls import reverse
from django.utils import timezone

from identidade.servicos import RegraQuebrada
from nucleo.models import Registro, registrar
from nucleo.tarefas import enviar_email

from . import blocos as regras
from .models import Aprovacao, Formulario, Imagem

VALIDADE_DIAS = 14
MAXIMO_EM_ABERTO = 10
CHAVE = re.compile(r"^[A-Za-z0-9_-]{30,64}$")
S = Aprovacao.Situacao


def retratar(pagina):
    """O que é preciso guardar para mostrar o rascunho como ele está agora."""
    return {
        "modo": pagina.modo,
        "blocos": pagina.blocos,
        "html": pagina.html if pagina.enviada else "",
        "cor": pagina.cor,
        "cor_botao": pagina.cor_botao,
        "logo": pagina.logo_id,
        "formulario": pagina.formulario_id,
        "titulo_busca": pagina.titulo_busca,
        "descricao_busca": pagina.descricao_busca,
    }


def _essencia(retrato):
    """O retrato sem o que não muda a página, para comparar duas versões."""
    return {**retrato, "blocos": regras.essencia(retrato.get("blocos"))}


def igual_ao_rascunho(aprovacao, pagina=None):
    return _essencia(aprovacao.retrato) == _essencia(retratar(pagina or aprovacao.pagina))


def vale(aprovacao):
    """O link ainda abre: não foi cancelado nem passou do prazo."""
    return aprovacao.situacao != S.CANCELADA and aprovacao.expira_em > timezone.now()


def aguarda(aprovacao):
    return aprovacao.situacao == S.AGUARDANDO and vale(aprovacao)


@transaction.atomic
def criar(pagina, por, para="", recado=""):
    vazia = not pagina.html if pagina.enviada else not any(regras.preenchido(b) for b in pagina.blocos or [])
    if vazia:
        raise RegraQuebrada("A página ainda não tem conteúdo para mostrar.")
    em_aberto = [a for a in pagina.aprovacoes.filter(situacao=S.AGUARDANDO) if vale(a)]
    if len(em_aberto) >= MAXIMO_EM_ABERTO:
        raise RegraQuebrada(f"A página já tem {MAXIMO_EM_ABERTO} links aguardando resposta. Cancele os que não valem mais.")
    aprovacao = Aprovacao.objects.create(
        pagina=pagina,
        chave=secrets.token_urlsafe(32),
        retrato=retratar(pagina),
        para=" ".join((para or "").split())[:120],
        recado=" ".join((recado or "").split())[:300],
        expira_em=timezone.now() + timedelta(days=VALIDADE_DIAS),
        criado_por=por,
    )
    destino = f" para {aprovacao.para}" if aprovacao.para else ""
    registrar(pagina.conta, por, Registro.Acao.MARKETING, f"Criou um link de aprovação da página {pagina.nome}{destino}")
    return aprovacao


def cancelar(aprovacao, por):
    if aprovacao.situacao != S.AGUARDANDO:
        raise RegraQuebrada("Este link já foi respondido ou cancelado.")
    aprovacao.situacao = S.CANCELADA
    aprovacao.save(update_fields=["situacao"])
    registrar(aprovacao.conta, por, Registro.Acao.MARKETING, f"Cancelou um link de aprovação da página {aprovacao.pagina.nome}")


def achar(chave):
    """A aprovação do link, de qualquer conta. None se o segredo não existe."""
    if not CHAVE.match(chave or ""):
        return None
    return Aprovacao.todas.select_related("pagina", "conta", "criado_por").filter(chave=chave).first()


def responder(aprovacao, aprova, nome, comentario=""):
    """Grava a resposta de quem recebeu o link. Só a primeira vale."""
    nome = " ".join((nome or "").split())[:120]
    comentario = (comentario or "").strip()[:2000]
    if not nome:
        raise RegraQuebrada("Escreva o seu nome.")
    if not aprova and not comentario:
        raise RegraQuebrada("Diga o que precisa mudar.")
    if not aguarda(aprovacao):
        raise RegraQuebrada("Este link já foi respondido ou não vale mais.")
    situacao = S.APROVADA if aprova else S.AJUSTES
    mudou = Aprovacao.todas.filter(pk=aprovacao.pk, situacao=S.AGUARDANDO).update(
        situacao=situacao, respondido_por=nome, comentario=comentario, respondido_em=timezone.now()
    )
    if not mudou:
        raise RegraQuebrada("Este link já foi respondido.")
    aprovacao.refresh_from_db()
    pagina = aprovacao.pagina
    feito = "aprovou a" if aprova else "pediu ajustes na"
    registrar(aprovacao.conta, None, Registro.Acao.MARKETING, f"{nome} {feito} página {pagina.nome} pelo link de aprovação")
    _avisar(aprovacao, nome, aprova)
    return aprovacao


def _avisar(aprovacao, nome, aprova):
    """Avisa por e-mail quem criou o link. Sem servidor de e-mail, o aviso fica só na tela da página."""
    por = aprovacao.criado_por
    if por is None or not por.email:
        return
    pagina = aprovacao.pagina
    endereco = (settings.PS_URL_BASE or "http://127.0.0.1:8000") + reverse("paginas:pagina", args=[pagina.pk])
    if aprova:
        assunto = f"{nome} aprovou a página {pagina.nome}"
        corpo = f"{nome} aprovou a página {pagina.nome}."
    else:
        assunto = f"{nome} pediu ajustes na página {pagina.nome}"
        corpo = f"{nome} pediu ajustes na página {pagina.nome}."
    if aprovacao.comentario:
        corpo += f"\n\nComentário:\n{aprovacao.comentario}"
    corpo += f"\n\nA página no Prospecsell: {endereco}\n"
    try:
        enviar_email.enqueue(assunto, corpo, por.email)
    except Exception:  # noqa: BLE001 - o aviso não pode impedir a resposta de ser gravada
        pass


def pagina_do_retrato(aprovacao):
    """A página como estava quando o link foi criado, pronta para os templates. Não é gravada."""
    retrato = aprovacao.retrato or {}
    pagina = copy.copy(aprovacao.pagina)
    pagina.blocos = retrato.get("blocos") or []
    pagina.html = retrato.get("html") or ""
    for campo in ("modo", "cor", "cor_botao", "titulo_busca", "descricao_busca"):
        if retrato.get(campo):
            setattr(pagina, campo, retrato[campo])
    pagina.logo = Imagem.objects.defer("conteudo").filter(pk=retrato.get("logo") or 0).first()
    pagina.formulario = Formulario.objects.filter(pk=retrato.get("formulario") or 0).first()
    return pagina


def da_pagina(pagina, limite=8):
    """Os links da página, do mais novo ao mais antigo, com o que a tela precisa saber de cada um."""
    lista = list(pagina.aprovacoes.select_related("criado_por")[:limite])
    for aprovacao in lista:
        aprovacao.vale = vale(aprovacao)
        aprovacao.aguarda = aguarda(aprovacao)
        aprovacao.vencida = aprovacao.situacao == S.AGUARDANDO and not aprovacao.vale
        aprovacao.atual = igual_ao_rascunho(aprovacao, pagina)
    return lista


def estado(pagina):
    """Em que pé está a aprovação do rascunho de agora.

    Devolve (estado, aprovacao): "nenhuma", "aprovada" (esta versão foi aprovada),
    "aprovada_antes" (aprovaram, mas o rascunho mudou depois), "ajustes", "aguardando".
    Vale a resposta mais recente; sem resposta, o link que ainda aguarda.
    """
    respostas = pagina.aprovacoes.filter(situacao__in=[S.APROVADA, S.AJUSTES]).order_by("-respondido_em")
    ultima = respostas.first()
    esperando = next((a for a in pagina.aprovacoes.filter(situacao=S.AGUARDANDO) if vale(a)), None)
    if esperando and (ultima is None or esperando.criado_em > ultima.respondido_em):
        return "aguardando", esperando
    if ultima is None:
        return "nenhuma", None
    if ultima.situacao == S.AJUSTES:
        return "ajustes", ultima
    return ("aprovada" if igual_ao_rascunho(ultima, pagina) else "aprovada_antes"), ultima


def anotar(pagina, analise):
    """Põe na lista do assistente o que falta na aprovação. Não mexe na nota nem impede publicar."""
    qual, aprovacao = estado(pagina)
    quem = aprovacao and (aprovacao.respondido_por or aprovacao.para or "quem recebeu o link")
    item = None
    if qual == "aguardando":
        item = ("A página aguarda aprovação", f"O link enviado a {quem} ainda não foi respondido. Dá para publicar assim mesmo, mas a combinação era esperar.")
    elif qual == "ajustes":
        trecho = aprovacao.comentario[:160] + ("..." if len(aprovacao.comentario) > 160 else "")
        item = ("Pediram ajustes na página", f"{quem} pediu: {trecho} Depois de mexer, crie um link novo para a aprovação.")
    elif qual == "aprovada_antes":
        item = ("O rascunho mudou depois da aprovação", f"{quem} aprovou uma versão anterior. Se a mudança é grande, crie um link novo e peça para ver de novo.")
    if item:
        analise["itens"].insert(
            len(analise["impede"]), {"nivel": "importante", "titulo": item[0], "texto": item[1], "ganho": 0, "acao": "", "rotulo": ""}
        )
    analise["aprovacao"] = qual
    return analise
