"""O envio do e-mail marketing: quem recebe, a fila, o teto do dia e o que volta."""

import email.policy
import logging
import re
import smtplib
from datetime import timedelta
from email.headerregistry import HeaderRegistry, UnstructuredHeader
from email.utils import formataddr, parseaddr

from django.conf import settings
from django.core import signing
from django.core.mail import EmailMultiAlternatives, get_connection
from django.db import transaction
from django.db.models import Count, Q
from django.template.loader import render_to_string
from django.urls import reverse
from django.utils import timezone

from comercial.models import Negocio
from identidade.servicos import RegraQuebrada
from nucleo.contexto import usar_conta
from nucleo.models import Registro, registrar

from . import blocos as regras_dos_blocos
from . import segmentos, servicos
from .models import Ajustes, Campanha, Contato, Envio, EventoDoContato

log = logging.getLogger("prospecsell")

S = Envio.Situacao
T = EventoDoContato.Tipo
LOTE = 200  # e-mails por passagem da fila
JANELA_DE_NEGOCIOS = 90  # dias depois do e-mail em que um negócio novo conta para ele
_assinador = signing.Signer(salt="prospecsell.marketing.envio")
PIXEL = (
    b"GIF89a\x01\x00\x01\x00\x80\x00\x00\x00\x00\x00\xff\xff\xff!\xf9\x04\x01\x00\x00\x00\x00"
    b",\x00\x00\x00\x00\x01\x00\x01\x00\x00\x02\x02D\x01\x00;"
)
EXEMPLO = {"nome": "Maria Souza", "primeiro_nome": "Maria", "empresa": "Empresa Exemplo"}


# ------------------------------------------------------------------ links


def endereco(caminho):
    """O endereço completo de um caminho do sistema, para ir num e-mail."""
    return (settings.PS_URL_BASE or "http://127.0.0.1:8000") + caminho


def ficha(envio):
    return _assinador.sign(str(envio.pk))


def envio_da_ficha(texto):
    """O envio de uma ficha recebida num link público. Ficha inválida devolve None."""
    try:
        pk = int(_assinador.unsign(texto))
    except (signing.BadSignature, ValueError):
        return None
    return Envio.todas.select_related("conta", "contato", "campanha").filter(pk=pk).first()


# ------------------------------------------------------------- montar o e-mail


def _trocar(texto, valores):
    """Troca {nome}, {primeiro_nome} e {empresa}. Sem o dado, tira também a vírgula antes."""
    for chave, valor in valores.items():
        if valor:
            texto = texto.replace("{" + chave + "}", valor)
        else:
            texto = re.sub(r",?\s*\{" + chave + r"\}", "", texto)
    return texto


def _valores(contato):
    if contato is None:
        return EXEMPLO
    empresa = contato.empresa_nome
    if not empresa and contato.pessoa_id:
        empresa = contato.pessoa.empresa.nome
    return {"nome": contato.nome, "primeiro_nome": contato.primeiro_nome, "empresa": empresa}


def _cor_do_texto(fundo):
    """Texto claro ou escuro, o que se lê melhor sobre a cor do botão."""
    r, g, b = (int(fundo[i : i + 2], 16) for i in (1, 3, 5))
    return "#1E1548" if (r * 299 + g * 587 + b * 114) / 1000 > 150 else "#FFFFFF"


def montar(campanha, ajustes, conta, envio=None, contato=None):
    """Assunto, texto simples e HTML do e-mail. Sem envio, é a prévia ou o teste."""
    valores = _valores(envio.contato if envio else contato)
    token = ficha(envio) if envio else None
    partes, n = [], 0
    for bloco in campanha.blocos:
        parte = dict(bloco)
        if "texto" in parte:
            parte["texto"] = _trocar(parte["texto"], valores)
        if parte.get("url"):
            if token:
                parte["url"] = endereco(reverse("marketing_publico:clique", args=[token, n]))
            n += 1
        partes.append(parte)
    sair = endereco(reverse("marketing_publico:sair", args=[token or "exemplo"]))
    contexto = {
        "assunto": _trocar(campanha.assunto, valores),
        "pre_cabecalho": _trocar(campanha.pre_cabecalho, valores),
        "blocos": partes,
        "remetente": ajustes.remetente_nome or conta.nome,
        "rodape": ajustes.rodape or conta.nome,
        "cor": ajustes.cor_botao,
        "cor_texto": _cor_do_texto(ajustes.cor_botao),
        "sair": sair,
        "pixel": endereco(reverse("marketing_publico:abertura", args=[token])) if token else "",
    }
    return (
        contexto["assunto"],
        render_to_string("marketing/email/texto.txt", contexto),
        render_to_string("marketing/email/base.html", contexto),
        sair,
    )


class _CabecalhoInteiro(UnstructuredHeader):
    """Cabeçalho que vai numa linha só, sem ser quebrado nem codificado."""

    def fold(self, *, policy):
        return f"{self.name}: {self}{policy.linesep}"


_cabecalhos = HeaderRegistry()
_cabecalhos.map_to_type("list-unsubscribe", _CabecalhoInteiro)


class _Mensagem(EmailMultiAlternatives):
    """E-mail de marketing. O endereço de descadastro é longo e não tem espaço para quebrar;
    sem este cuidado ele sairia codificado, e o programa de e-mail não acharia o link."""

    def message(self, *, policy=email.policy.default):
        return super().message(policy=policy.clone(header_factory=_cabecalhos))


def _mensagem(campanha, ajustes, conta, para, envio=None, conexao=None, teste=False):
    assunto, texto, html, sair = montar(campanha, ajustes, conta, envio=envio)
    _, caixa = parseaddr(settings.DEFAULT_FROM_EMAIL)
    cabecalhos = {}
    if envio is not None:
        cabecalhos = {"List-Unsubscribe": f"<{sair}>", "List-Unsubscribe-Post": "List-Unsubscribe=One-Click"}
    mensagem = _Mensagem(
        subject=("[Teste] " if teste else "") + assunto,
        body=texto,
        from_email=formataddr((ajustes.remetente_nome or conta.nome, caixa)),
        to=[para],
        reply_to=[ajustes.responder_para] if ajustes.responder_para else None,
        headers=cabecalhos,
        connection=conexao,
    )
    mensagem.attach_alternative(html, "text/html")
    return mensagem


def enviar_teste(campanha, conta, para):
    _mensagem(campanha, Ajustes.da_conta(), conta, para, teste=True).send()


# -------------------------------------------------------------- quem recebe


def publico(campanha):
    """Quem recebe: o segmento (ou todos), menos quem saiu ou voltou devolvido."""
    base = segmentos.contatos_do(campanha.segmento) if campanha.segmento_id else Contato.objects.all()
    return base.filter(descadastrado_em__isnull=True, devolvido_em__isnull=True)


def conferir(campanha):
    """O que impede o envio, em frases. Lista vazia libera."""
    faltas = []
    if not regras_dos_blocos.tem_conteudo(campanha.blocos):
        faltas.append("O e-mail está sem conteúdo. Inclua ao menos um bloco.")
    if not Ajustes.da_conta().rodape.strip():
        faltas.append("Falta a identificação no rodapé (nome e endereço da empresa), em Ajustes.")
    return faltas


def resumo_do_publico(campanha):
    base = segmentos.contatos_do(campanha.segmento) if campanha.segmento_id else Contato.objects.all()
    numeros = base.aggregate(
        total=Count("pk"),
        sairam=Count("pk", filter=Q(descadastrado_em__isnull=False)),
        devolvidos=Count("pk", filter=Q(descadastrado_em__isnull=True, devolvido_em__isnull=False)),
    )
    numeros["recebem"] = numeros["total"] - numeros["sairam"] - numeros["devolvidos"]
    return numeros


def enviados_hoje():
    inicio = timezone.localtime().replace(hour=0, minute=0, second=0, microsecond=0)
    return Envio.objects.filter(enviado_em__gte=inicio).exclude(situacao=S.PENDENTE).count()


# -------------------------------------------------------------------- fila


@transaction.atomic
def iniciar(campanha, por):
    """Põe o e-mail na fila para todo o público. Devolve quantos entraram."""
    campanha = Campanha.objects.select_for_update().get(pk=campanha.pk)
    if not campanha.rascunho:
        raise RegraQuebrada("Este e-mail já foi enviado.")
    faltas = conferir(campanha)
    if faltas:
        raise RegraQuebrada(" ".join(faltas))
    contatos = list(publico(campanha).values_list("pk", flat=True))
    if not contatos:
        raise RegraQuebrada("Ninguém recebe este e-mail: o público está vazio.")
    Envio.objects.bulk_create([Envio(conta=campanha.conta, campanha=campanha, contato_id=pk) for pk in contatos])
    campanha.situacao = Campanha.Situacao.ENVIANDO
    campanha.iniciada_em = timezone.now()
    campanha.publico_nome = campanha.segmento.nome if campanha.segmento_id else "Todos os contatos"
    campanha.save(update_fields=["situacao", "iniciada_em", "publico_nome", "atualizada_em"])
    registrar(
        campanha.conta, por, Registro.Acao.MARKETING, f"Enviou o e-mail “{campanha.nome}” para {len(contatos)} contatos"
    )
    return len(contatos)


def _recusa_definitiva(erro):
    """Diz se o servidor recusou o endereço de vez (código 5xx) e por quê."""
    if isinstance(erro, smtplib.SMTPRecipientsRefused):
        for codigo, motivo in erro.recipients.values():
            if 500 <= codigo < 600:
                return True, f"{codigo} {motivo.decode(errors='replace') if isinstance(motivo, bytes) else motivo}"
    return False, ""


def _enviar_um(envio, ajustes, conta, conexao):
    contato = envio.contato
    if not contato.pode_receber:
        envio.situacao, envio.erro = S.PULADO, "Saiu da lista ou voltou devolvido antes do envio"
        envio.save(update_fields=["situacao", "erro"])
        return False
    agora = timezone.now()
    # Marca antes de enviar: se duas filas rodarem juntas, só uma envia.
    if not Envio.objects.filter(pk=envio.pk, situacao=S.PENDENTE).update(situacao=S.ENVIADO, enviado_em=agora):
        return False
    try:
        _mensagem(envio.campanha, ajustes, conta, contato.email, envio=envio, conexao=conexao).send()
    except Exception as erro:  # noqa: BLE001 - cada falha fica anotada no envio
        definitiva, motivo = _recusa_definitiva(erro)
        if definitiva:
            Envio.objects.filter(pk=envio.pk).update(situacao=S.DEVOLVIDO, erro=motivo[:300])
            servicos.marcar_devolvido(contato, motivo, envio.campanha)
        else:
            log.exception("Falha ao enviar o e-mail %s para o contato %s", envio.campanha_id, contato.pk)
            Envio.objects.filter(pk=envio.pk).update(situacao=S.FALHOU, erro=str(erro)[:300])
        return False
    servicos.anotar(contato, T.ENVIADO, envio.campanha.nome, envio.campanha)
    return True


def _fechar_concluidas():
    abertas = Campanha.objects.filter(situacao=Campanha.Situacao.ENVIANDO, automatica=False)
    for campanha in abertas.exclude(envios__situacao=S.PENDENTE).distinct():
        campanha.situacao = Campanha.Situacao.ENVIADA
        campanha.concluida_em = timezone.now()
        campanha.save(update_fields=["situacao", "concluida_em", "atualizada_em"])


def processar_fila(conta, lote=LOTE):
    """Envia o que está na fila da conta, até o teto do dia. Devolve (enviados, ficaram)."""
    with usar_conta(conta):
        ajustes = Ajustes.da_conta()
        cabem = max(0, min(lote, ajustes.teto_diario - enviados_hoje()))
        fila = Envio.objects.filter(situacao=S.PENDENTE, campanha__situacao=Campanha.Situacao.ENVIANDO)
        enviados = 0
        if cabem:
            pendentes = list(
                fila.select_related("contato", "contato__pessoa__empresa", "campanha").order_by("pk")[:cabem]
            )
            if pendentes:
                with get_connection() as conexao:
                    for envio in pendentes:
                        enviados += _enviar_um(envio, ajustes, conta, conexao)
        _fechar_concluidas()
        return enviados, fila.count()


def cancelar(campanha, por):
    """Para o envio: o que ainda está na fila não sai."""
    if campanha.situacao != Campanha.Situacao.ENVIANDO or campanha.automatica:
        raise RegraQuebrada("Só dá para cancelar um e-mail que ainda está sendo enviado.")
    parados = campanha.envios.filter(situacao=S.PENDENTE).update(situacao=S.PULADO, erro="Envio cancelado")
    campanha.situacao = Campanha.Situacao.CANCELADA
    campanha.concluida_em = timezone.now()
    campanha.save(update_fields=["situacao", "concluida_em", "atualizada_em"])
    registrar(campanha.conta, por, Registro.Acao.MARKETING, f"Cancelou o envio do e-mail “{campanha.nome}”")
    return parados


def tentar_de_novo(campanha):
    """Devolve à fila os envios que falharam por problema passageiro."""
    voltaram = campanha.envios.filter(situacao=S.FALHOU).update(situacao=S.PENDENTE, erro="", enviado_em=None)
    if voltaram and campanha.situacao == Campanha.Situacao.ENVIADA and not campanha.automatica:
        campanha.situacao = Campanha.Situacao.ENVIANDO
        campanha.concluida_em = None
        campanha.save(update_fields=["situacao", "concluida_em", "atualizada_em"])
    return voltaram


def duplicar(campanha, por):
    return Campanha.objects.create(
        nome=f"{campanha.nome} (cópia)"[:120],
        assunto=campanha.assunto,
        pre_cabecalho=campanha.pre_cabecalho,
        blocos=campanha.blocos,
        segmento=campanha.segmento,
        criada_por=por,
    )


# ------------------------------------------------------------- o que volta


def registrar_abertura(envio):
    agora = timezone.now()
    primeira = envio.aberto_em is None
    Envio.objects.filter(pk=envio.pk).update(aberto_em=envio.aberto_em or agora, aberturas=envio.aberturas + 1)
    if primeira:
        servicos.anotar(envio.contato, T.ABERTURA, envio.campanha.nome, envio.campanha)


def registrar_clique(envio, destino):
    agora = timezone.now()
    Envio.objects.filter(pk=envio.pk).update(
        clicado_em=envio.clicado_em or agora,
        cliques=envio.cliques + 1,
        aberto_em=envio.aberto_em or agora,  # quem clicou, abriu
        aberturas=envio.aberturas or 1,
    )
    servicos.anotar(envio.contato, T.CLIQUE, destino, envio.campanha)


def registrar_saida(envio):
    if servicos.descadastrar(envio.contato, f"Pelo link do e-mail “{envio.campanha.nome}”", envio.campanha):
        Envio.objects.filter(pk=envio.pk).update(descadastrou_em=timezone.now())


# --------------------------------------------------------------- resultados


def _taxa(parte, todo):
    return round(parte * 100 / todo) if todo else 0


def resultado(campanha):
    """Os números do e-mail: fila, entregues, abertos, cliques, saídas e devolvidos."""
    n = campanha.envios.aggregate(
        fila=Count("pk", filter=Q(situacao=S.PENDENTE)),
        enviados=Count("pk", filter=Q(situacao=S.ENVIADO)),
        devolvidos=Count("pk", filter=Q(situacao=S.DEVOLVIDO)),
        falharam=Count("pk", filter=Q(situacao=S.FALHOU)),
        pulados=Count("pk", filter=Q(situacao=S.PULADO)),
        abertos=Count("pk", filter=Q(aberto_em__isnull=False)),
        clicados=Count("pk", filter=Q(clicado_em__isnull=False)),
        sairam=Count("pk", filter=Q(descadastrou_em__isnull=False)),
    )
    n["total"] = n["fila"] + n["enviados"] + n["devolvidos"] + n["falharam"] + n["pulados"]
    n["taxa_abertura"] = _taxa(n["abertos"], n["enviados"])
    n["taxa_clique"] = _taxa(n["clicados"], n["enviados"])
    return n


def negocios_gerados(campanhas):
    """Por e-mail: negócios criados até 90 dias depois de a pessoa abrir ou clicar.

    Devolve {campanha_id: {"negocios": n, "ganhos": n, "vendas": valor}}. Um negócio
    conta para todo e-mail que a pessoa abriu antes dele, dentro da janela.
    """
    ids = [c.pk for c in campanhas]
    saida = {pk: {"negocios": 0, "ganhos": 0, "vendas": 0} for pk in ids}
    abertos = (
        Envio.objects.filter(campanha_id__in=ids, aberto_em__isnull=False, contato__pessoa__isnull=False)
        .values_list("campanha_id", "contato__pessoa_id", "aberto_em")
    )
    por_pessoa = {}
    for campanha_id, pessoa_id, aberto_em in abertos:
        por_pessoa.setdefault(pessoa_id, []).append((campanha_id, aberto_em))
    if not por_pessoa:
        return saida
    negocios = Negocio.objects.filter(pessoa_id__in=por_pessoa).values_list(
        "pessoa_id", "criado_em", "situacao", "valor"
    )
    janela = timedelta(days=JANELA_DE_NEGOCIOS)
    for pessoa_id, criado_em, situacao, valor in negocios:
        for campanha_id, aberto_em in por_pessoa[pessoa_id]:
            if aberto_em <= criado_em <= aberto_em + janela:
                conta = saida[campanha_id]
                conta["negocios"] += 1
                if situacao == Negocio.Situacao.GANHO:
                    conta["ganhos"] += 1
                    conta["vendas"] += valor or 0
    return saida
