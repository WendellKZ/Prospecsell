"""Regras e consultas das atividades: agenda, próxima atividade, relatório e resumo do dia."""

from datetime import datetime, time, timedelta

from django.db.models import Count, Q
from django.utils import timezone

from .models import Atividade, Negocio

DIAS = ["Segunda", "Terça", "Quarta", "Quinta", "Sexta", "Sábado", "Domingo"]


def limites(dia, dias=1):
    """Início do dia e início do dia seguinte (ou de `dias` depois), no fuso do sistema."""
    fuso = timezone.get_current_timezone()
    comeco = timezone.make_aware(datetime.combine(dia, time.min), fuso)
    return comeco, comeco + timedelta(days=dias)


def ler_dia(texto):
    try:
        return datetime.strptime(texto or "", "%Y-%m-%d").date()
    except ValueError:
        return timezone.localdate()


def pendentes(consulta):
    return consulta.filter(feita_em__isnull=True)


def listas(consulta, limite=50):
    """Atrasadas, para hoje e próximas: a visão de lista da agenda."""
    hoje, amanha = limites(timezone.localdate())
    abertas = pendentes(consulta).select_related("empresa", "negocio", "responsavel")
    return {
        "atrasadas": list(abertas.filter(inicio__lt=hoje)[:limite]),
        "hoje": list(abertas.filter(inicio__gte=hoje, inicio__lt=amanha)),
        "proximas": list(abertas.filter(inicio__gte=amanha)[:limite]),
    }


def do_dia(consulta, dia):
    comeco, fim = limites(dia)
    return list(
        consulta.filter(inicio__gte=comeco, inicio__lt=fim).select_related("empresa", "negocio", "responsavel")
    )


def da_semana(consulta, dia):
    """Sete dias, de segunda a domingo, com as atividades de cada um."""
    segunda = dia - timedelta(days=dia.weekday())
    comeco, fim = limites(segunda, 7)
    por_dia = {segunda + timedelta(days=n): [] for n in range(7)}
    for atividade in consulta.filter(inicio__gte=comeco, inicio__lt=fim).select_related("empresa", "negocio"):
        por_dia[timezone.localtime(atividade.inicio).date()].append(atividade)
    hoje = timezone.localdate()
    return segunda, [
        {"dia": d, "nome": DIAS[d.weekday()], "hoje": d == hoje, "atividades": itens}
        for d, itens in por_dia.items()
    ]


def proxima_por_negocio(ids):
    """A atividade pendente mais antiga de cada negócio: é a próxima a fazer."""
    proximas = {}
    for atividade in Atividade.objects.filter(negocio__in=list(ids), feita_em__isnull=True).order_by("inicio", "pk"):
        proximas.setdefault(atividade.negocio_id, atividade)
    return proximas


def anotar_proxima(negocios):
    """Põe em cada negócio a próxima atividade (ou None) e devolve quantos estão sem nenhuma."""
    proximas = proxima_por_negocio(n.pk for n in negocios)
    for negocio in negocios:
        negocio.proxima = proximas.get(negocio.pk)
    return sum(1 for n in negocios if n.proxima is None)


def concluir(atividade, resultado=""):
    atividade.feita_em = timezone.now()
    atividade.resultado = (resultado or "").strip()
    atividade.save(update_fields=["feita_em", "resultado"])
    return atividade


def reabrir(atividade):
    atividade.feita_em = None
    atividade.save(update_fields=["feita_em"])
    return atividade


def feitas_por_vendedor(vendedores, desde):
    """Para a gestão: quantas atividades cada pessoa fez desde a data, por tipo, e o que está atrasado."""
    hoje, _ = limites(timezone.localdate())
    feitas = {}
    for linha in (
        Atividade.objects.filter(feita_em__gte=desde)
        .order_by()
        .values("responsavel", "tipo")
        .annotate(n=Count("pk"))
    ):
        feitas.setdefault(linha["responsavel"], {})[linha["tipo"]] = linha["n"]
    abertas = {
        linha["responsavel"]: linha
        for linha in Atividade.objects.filter(feita_em__isnull=True)
        .order_by()
        .values("responsavel")
        .annotate(pendentes=Count("pk"), atrasadas=Count("pk", filter=Q(inicio__lt=hoje)))
    }
    tipos = list(Atividade.Tipo.choices)
    linhas = []
    for pessoa in vendedores:
        dela = feitas.get(pessoa.pk, {})
        linhas.append(
            {
                "pessoa": pessoa,
                "por_tipo": [dela.get(tipo, 0) for tipo, _ in tipos],
                "total": sum(dela.values()),
                "pendentes": abertas.get(pessoa.pk, {}).get("pendentes", 0),
                "atrasadas": abertas.get(pessoa.pk, {}).get("atrasadas", 0),
            }
        )
    linhas.sort(key=lambda linha: (-linha["total"], linha["pessoa"].nome))
    return tipos, linhas


def resumo_do_dia(usuario, dia=None):
    """O que a pessoa tem hoje, o que está atrasado e os negócios dela sem próxima atividade.

    Roda dentro da conta em uso. Devolve None quando não há nada a dizer.
    """
    dia = dia or timezone.localdate()
    comeco, fim = limites(dia)
    minhas = Atividade.objects.filter(responsavel=usuario, feita_em__isnull=True).select_related("empresa")
    hoje = list(minhas.filter(inicio__gte=comeco, inicio__lt=fim))
    atrasadas = list(minhas.filter(inicio__lt=comeco)[:20])
    abertos = Negocio.objects.filter(responsavel=usuario, situacao=Negocio.Situacao.ABERTO)
    sem_proxima = list(
        abertos.exclude(
            pk__in=Atividade.objects.filter(feita_em__isnull=True, negocio__isnull=False).values("negocio_id")
        )
        .select_related("empresa")[:20]
    )
    if not (hoje or atrasadas or sem_proxima):
        return None
    return {"dia": dia, "hoje": hoje, "atrasadas": atrasadas, "sem_proxima": sem_proxima}


def texto_do_resumo(usuario, conta, resumo, endereco=""):
    def hora(atividade):
        return timezone.localtime(atividade.inicio).strftime("%H:%M")

    def data(atividade):
        return timezone.localtime(atividade.inicio).strftime("%d/%m")

    linhas = [f"Olá, {usuario.primeiro_nome}!", "", f"Seu dia na conta {conta.nome}, {resumo['dia']:%d/%m/%Y}:", ""]
    if resumo["hoje"]:
        linhas.append(f"Para hoje ({len(resumo['hoje'])}):")
        linhas += [f"  {hora(a)}  {a.get_tipo_display()}: {a.titulo} ({a.empresa.nome})" for a in resumo["hoje"]]
        linhas.append("")
    if resumo["atrasadas"]:
        linhas.append(f"Atrasadas ({len(resumo['atrasadas'])}):")
        linhas += [f"  {data(a)}  {a.get_tipo_display()}: {a.titulo} ({a.empresa.nome})" for a in resumo["atrasadas"]]
        linhas.append("")
    if resumo["sem_proxima"]:
        linhas.append(f"Negócios abertos sem próxima atividade ({len(resumo['sem_proxima'])}):")
        linhas += [f"  {n.titulo} ({n.empresa.nome})" for n in resumo["sem_proxima"]]
        linhas.append("")
    if endereco:
        linhas += [f"Abrir a agenda: {endereco}", ""]
    return "\n".join(linhas)
