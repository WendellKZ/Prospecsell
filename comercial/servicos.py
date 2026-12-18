"""Regras da área comercial. As telas chamam daqui."""

from decimal import Decimal

from django.db import transaction
from django.db.models import Max
from django.utils import timezone

from identidade.servicos import RegraQuebrada
from nucleo.contexto import usar_conta

from . import padroes
from .models import (
    EXIGIVEIS,
    Atividade,
    Empresa,
    Etapa,
    Funil,
    HistoricoDoNegocio,
    MotivoDePerda,
    Negocio,
)

H = HistoricoDoNegocio.Tipo
S = Negocio.Situacao


class FaltamCampos(RegraQuebrada):
    """O negócio não pode avançar: falta o que as etapas exigem (campos ou atividades feitas)."""

    def __init__(self, faltam):
        self.faltam = faltam
        super().__init__("Para avançar, falta: " + ", ".join(faltam) + ".")


# ------------------------------------------------------------- conta nova


def criar_funil(nome, com_etapas=True):
    """Cria um funil na conta em uso, já com as seis etapas de partida."""
    ordem = (Funil.objects.aggregate(m=Max("ordem"))["m"] or 0) + 1
    funil = Funil.objects.create(nome=nome, ordem=ordem)
    if com_etapas:
        for n, (etapa, prob, prazo, objetivo, fazer, exigidos) in enumerate(padroes.ETAPAS_PADRAO, 1):
            Etapa.objects.create(
                funil=funil,
                nome=etapa,
                ordem=n,
                probabilidade=prob,
                prazo_dias=prazo,
                objetivo=objetivo,
                o_que_fazer=fazer,
                campos_exigidos=list(exigidos),
                atividades_exigidas=list(padroes.ATIVIDADES_PADRAO.get(etapa, [])),
            )
    return funil


def preparar_conta(conta):
    """A conta nova nasce com um funil de seis etapas e os motivos de perda."""
    with usar_conta(conta):
        if not Funil.objects.exists():
            criar_funil(padroes.FUNIL_PADRAO)
        if not MotivoDePerda.objects.exists():
            for n, nome in enumerate(padroes.MOTIVOS_PADRAO, 1):
                MotivoDePerda.objects.create(nome=nome, ordem=n)


# ---------------------------------------------------------------- negócio


def _anotar(negocio, tipo, por, de="", para=""):
    HistoricoDoNegocio.objects.create(
        negocio=negocio,
        tipo=tipo,
        de=str(de)[:160],
        para=str(para)[:160],
        quem=por if getattr(por, "pk", None) else None,
        quem_nome=(getattr(por, "nome", "") or getattr(por, "email", "") or "")[:160],
    )


def anotar_criacao(negocio, por):
    _anotar(negocio, H.CRIADO, por, para=negocio.etapa.nome)


def anotar_responsavel(negocio, por, antes, depois):
    _anotar(negocio, H.RESPONSAVEL, por, de=antes or "Sem responsável", para=depois or "Sem responsável")


# Como a exigência de atividade aparece para a pessoa.
ATIVIDADE_FEITA = {
    "ligacao": "Ligação feita",
    "reuniao": "Reunião feita",
    "visita": "Visita feita",
    "email": "E-mail enviado",
    "mensagem": "Mensagem enviada",
    "tarefa": "Tarefa feita",
}


def tipos_feitos(negocio):
    return set(
        Atividade.objects.filter(negocio=negocio, feita_em__isnull=False).values_list("tipo", flat=True)
    )


def _faltando(negocio, etapas, ignorar=()):
    etapas = list(etapas)
    faltam = []
    for etapa in etapas:
        for chave in etapa.campos_exigidos:
            rotulo = EXIGIVEIS.get(chave)
            if rotulo and chave not in ignorar and not negocio.preenchido(chave) and rotulo not in faltam:
                faltam.append(rotulo)
    if any(etapa.atividades_exigidas for etapa in etapas):
        feitos = tipos_feitos(negocio)
        for etapa in etapas:
            for tipo, _ in etapa.atividades:
                texto = ATIVIDADE_FEITA[tipo]
                if tipo not in feitos and texto not in faltam:
                    faltam.append(texto)
    return faltam


def _exigir_aberto(negocio):
    if not negocio.aberto:
        raise RegraQuebrada(
            f"O negócio está {negocio.get_situacao_display().lower()}. Reabra antes de mudar."
        )


@transaction.atomic
def mover(negocio, etapa, por):
    """Leva o negócio para outra etapa do mesmo funil.

    Para a frente, confere o que cada etapa deixada para trás exige; para trás, não.
    """
    negocio = Negocio.objects.select_for_update().select_related("etapa", "funil").get(pk=negocio.pk)
    _exigir_aberto(negocio)
    if etapa.funil_id != negocio.funil_id:
        raise RegraQuebrada("Essa etapa é de outro funil.")
    if etapa.pk == negocio.etapa_id:
        return negocio

    atual = negocio.etapa
    if etapa.ordem > atual.ordem:
        deixadas = Etapa.objects.filter(
            funil=negocio.funil, ordem__gte=atual.ordem, ordem__lt=etapa.ordem
        )
        faltam = _faltando(negocio, deixadas)
        if faltam:
            raise FaltamCampos(faltam)

    negocio.etapa = etapa
    negocio.etapa_desde = timezone.now()
    negocio.save(update_fields=["etapa", "etapa_desde", "atualizado_em"])
    _anotar(negocio, H.ETAPA, por, de=atual.nome, para=etapa.nome)
    return negocio


@transaction.atomic
def mudar_de_funil(negocio, etapa, por):
    """Leva o negócio para a etapa escolhida de outro funil."""
    negocio = Negocio.objects.select_for_update().select_related("etapa", "funil").get(pk=negocio.pk)
    _exigir_aberto(negocio)
    if etapa.funil_id == negocio.funil_id:
        raise RegraQuebrada("O negócio já está nesse funil.")
    antes = f"{negocio.funil.nome} · {negocio.etapa.nome}"
    negocio.funil = etapa.funil
    negocio.etapa = etapa
    negocio.etapa_desde = timezone.now()
    negocio.save(update_fields=["funil", "etapa", "etapa_desde", "atualizado_em"])
    _anotar(negocio, H.FUNIL, por, de=antes, para=f"{etapa.funil.nome} · {etapa.nome}")
    return negocio


@transaction.atomic
def ganhar(negocio, por):
    """Fecha como ganho e marca a empresa como cliente."""
    negocio = Negocio.objects.select_for_update().select_related("etapa", "funil", "empresa").get(pk=negocio.pk)
    _exigir_aberto(negocio)
    restantes = Etapa.objects.filter(funil=negocio.funil, ordem__gte=negocio.etapa.ordem)
    # A data do fechamento é a de hoje: a prevista não trava o ganho.
    faltam = _faltando(negocio, restantes, ignorar=("fechamento_previsto",))
    if faltam:
        raise FaltamCampos(faltam)

    negocio.situacao = S.GANHO
    negocio.fechado_em = timezone.now()
    negocio.save(update_fields=["situacao", "fechado_em", "atualizado_em"])
    if negocio.empresa.situacao != Empresa.Situacao.CLIENTE:
        negocio.empresa.situacao = Empresa.Situacao.CLIENTE
        negocio.empresa.save(update_fields=["situacao", "atualizada_em"])
    _anotar(negocio, H.GANHO, por, de=negocio.etapa.nome)
    return negocio


@transaction.atomic
def perder(negocio, motivo, detalhe, por):
    negocio = Negocio.objects.select_for_update().select_related("etapa").get(pk=negocio.pk)
    _exigir_aberto(negocio)
    if motivo is None:
        raise RegraQuebrada("Escolha o motivo da perda.")
    negocio.situacao = S.PERDIDO
    negocio.motivo_perda = motivo
    negocio.detalhe_perda = (detalhe or "").strip()[:300]
    negocio.fechado_em = timezone.now()
    negocio.save(
        update_fields=["situacao", "motivo_perda", "detalhe_perda", "fechado_em", "atualizado_em"]
    )
    _anotar(negocio, H.PERDIDO, por, de=negocio.etapa.nome, para=motivo.nome)
    return negocio


@transaction.atomic
def congelar(negocio, por):
    negocio = Negocio.objects.select_for_update().select_related("etapa").get(pk=negocio.pk)
    _exigir_aberto(negocio)
    negocio.situacao = S.CONGELADO
    negocio.save(update_fields=["situacao", "atualizado_em"])
    _anotar(negocio, H.CONGELADO, por, de=negocio.etapa.nome)
    return negocio


@transaction.atomic
def reabrir(negocio, por):
    negocio = Negocio.objects.select_for_update().select_related("etapa").get(pk=negocio.pk)
    if negocio.aberto:
        return negocio
    antes = negocio.get_situacao_display()
    negocio.situacao = S.ABERTO
    negocio.motivo_perda = None
    negocio.detalhe_perda = ""
    negocio.fechado_em = None
    negocio.etapa_desde = timezone.now()
    negocio.save(
        update_fields=[
            "situacao", "motivo_perda", "detalhe_perda", "fechado_em", "etapa_desde", "atualizado_em",
        ]
    )
    _anotar(negocio, H.REABERTO, por, de=antes, para=negocio.etapa.nome)
    return negocio


# ------------------------------------------------------------------ funil


def resumo_do_funil(negocios_abertos, ganhos_no_mes):
    """Números do topo do quadro. Recebe listas já carregadas."""
    em_aberto = sum((n.valor or Decimal("0")) for n in negocios_abertos)
    previsao = sum(
        (n.valor or Decimal("0")) * n.etapa.probabilidade / Decimal("100") for n in negocios_abertos
    )
    return {
        "quantos": len(negocios_abertos),
        "em_aberto": em_aberto,
        "previsao": previsao,
        "ganhos": sum((n.valor or Decimal("0")) for n in ganhos_no_mes),
        "ganhos_quantos": len(ganhos_no_mes),
        "parados": sum(1 for n in negocios_abertos if n.parado),
    }


def inicio_do_mes():
    agora = timezone.localtime()
    return agora.replace(day=1, hour=0, minute=0, second=0, microsecond=0)


# ----------------------------------------------------- configuração do funil


@transaction.atomic
def trocar_ordem(etapa, direcao):
    """Sobe (-1) ou desce (+1) a etapa dentro do funil."""
    etapas = list(Etapa.objects.filter(funil=etapa.funil_id).order_by("ordem", "pk"))
    posicao = next(i for i, e in enumerate(etapas) if e.pk == etapa.pk)
    destino = posicao + direcao
    if destino < 0 or destino >= len(etapas):
        return
    etapas[posicao], etapas[destino] = etapas[destino], etapas[posicao]
    for n, e in enumerate(etapas, 1):
        if e.ordem != n:
            e.ordem = n
            e.save(update_fields=["ordem"])


@transaction.atomic
def excluir_etapa(etapa):
    """Etapa com negócio aberto ou congelado não sai. Os fechados vão para a etapa vizinha."""
    etapas = list(Etapa.objects.filter(funil=etapa.funil_id).order_by("ordem", "pk"))
    if len(etapas) <= 1:
        raise RegraQuebrada("O funil precisa de pelo menos uma etapa.")
    vivos = Negocio.objects.filter(etapa=etapa, situacao__in=[S.ABERTO, S.CONGELADO]).count()
    if vivos:
        raise RegraQuebrada(
            f"A etapa tem {vivos} negócio(s) em andamento. Mova os negócios antes de excluir."
        )
    posicao = next(i for i, e in enumerate(etapas) if e.pk == etapa.pk)
    vizinha = etapas[posicao - 1] if posicao > 0 else etapas[1]
    Negocio.objects.filter(etapa=etapa).update(etapa=vizinha)
    excluida = etapa.pk
    etapa.delete()
    for n, e in enumerate([e for e in etapas if e.pk != excluida], 1):
        if e.ordem != n:
            e.ordem = n
            e.save(update_fields=["ordem"])


def excluir_funil(funil):
    if Negocio.objects.filter(funil=funil).exists():
        raise RegraQuebrada("O funil tem negócios. Desative o funil em vez de excluir.")
    if Funil.objects.count() <= 1:
        raise RegraQuebrada("A conta precisa de pelo menos um funil.")
    funil.delete()
