"""Distribuir empresas entre os vendedores.

O gerente marca as empresas, escolhe quem vai atender e o sistema reparte. A
regra é uma só: **dividir por igual entre os escolhidos**. 50 empresas para 3
vendedores saem 17, 17 e 16 — e as sobras não caem sempre na mesma pessoa,
porque a volta começa por quem tem a carteira menor hoje.

Quem recebe passa a ver aquela empresa, as pessoas dela e as atividades
(`comercial/acesso.py`). Só a gestão distribui; o vendedor não repassa.
"""

from django.db import transaction

from identidade.models import Vinculo
from nucleo.models import registrar

from .models import Empresa

TETO = 500   # quantas empresas de uma vez; acima disso a tela pede para filtrar


class NaoPode(Exception):
    """Pedido que o servidor recusa, com a frase que a tela mostra."""


def vendedores_da_conta(conta):
    """Quem pode receber carteira: ativos, com perfil que vende."""
    from identidade.models import Usuario

    return Usuario.objects.filter(
        is_active=True,
        vinculos__conta=conta,
        vinculos__ativo=True,
        vinculos__perfil__in=(Vinculo.Perfil.ADMIN, Vinculo.Perfil.GESTOR, Vinculo.Perfil.VENDEDOR),
    ).distinct().order_by("nome", "pk")


def carteira_de_cada(conta, pessoas):
    """Quantas empresas cada um tem hoje. Serve ao rodízio e à tela."""
    from django.db.models import Count

    quantas = dict(
        Empresa.objects.filter(responsavel__in=pessoas)
        .order_by()
        .values_list("responsavel_id")
        .annotate(n=Count("pk"))
    )
    return {p.pk: quantas.get(p.pk, 0) for p in pessoas}


def repartir(empresas, pessoas, carga=None):
    """Quem fica com o quê. Função pura: dá para testar sem banco.

    Devolve [(empresa, pessoa), ...]. A ordem da volta começa por quem tem
    menos empresas hoje, então distribuições seguidas vão se emparelhando em
    vez de sobrecarregar sempre o primeiro da lista.
    """
    if not pessoas:
        return []
    carga = carga or {}
    ordem = sorted(pessoas, key=lambda p: (carga.get(p.pk, 0), p.nome or "", p.pk))
    return [(empresa, ordem[i % len(ordem)]) for i, empresa in enumerate(empresas)]


@transaction.atomic
def distribuir(request, ids, pessoas_ids):
    """Reparte as empresas marcadas entre as pessoas escolhidas.

    Trabalha só com o que a pessoa já enxerga: id de outra conta, ou fora do
    escopo dela, simplesmente não entra.
    """
    if not ids:
        raise NaoPode("Marque pelo menos uma empresa.")
    if len(ids) > TETO:
        raise NaoPode(f"Dá para distribuir até {TETO} empresas de uma vez. Filtre a lista antes.")
    if not pessoas_ids:
        raise NaoPode("Escolha quem vai atender.")

    from .acesso import empresas_visiveis

    empresas = list(
        empresas_visiveis(request).filter(pk__in=ids).select_for_update().order_by("nome", "pk")
    )
    if not empresas:
        raise NaoPode("Nenhuma das empresas marcadas está disponível.")

    pessoas = list(vendedores_da_conta(request.conta).filter(pk__in=pessoas_ids))
    if not pessoas:
        raise NaoPode("Ninguém que possa receber carteira foi escolhido.")

    carga = carteira_de_cada(request.conta, pessoas)
    pares = repartir(empresas, pessoas, carga)

    mudadas, por_pessoa = [], {p.pk: 0 for p in pessoas}
    for empresa, pessoa in pares:
        por_pessoa[pessoa.pk] += 1
        if empresa.responsavel_id != pessoa.pk:
            empresa.responsavel = pessoa
            mudadas.append(empresa)
    if mudadas:
        Empresa.objects.bulk_update(mudadas, ["responsavel"])

    resumo = ", ".join(
        f"{p.nome or p.email}: {por_pessoa[p.pk]}"
        for p in sorted(pessoas, key=lambda x: (x.nome or "", x.pk))
    )
    registrar(
        request.conta, request.user, "empresa",
        f"Distribuiu {len(empresas)} empresa{'s' if len(empresas) != 1 else ''} da carteira ({resumo})",
    )
    return {"quantas": len(empresas), "mudadas": len(mudadas), "por_pessoa": por_pessoa,
            "resumo": resumo, "pessoas": pessoas}


@transaction.atomic
def soltar(request, ids):
    """Tira o dono das empresas marcadas: elas voltam para a fila sem responsável."""
    if not ids:
        raise NaoPode("Marque pelo menos uma empresa.")
    from .acesso import empresas_visiveis

    empresas = list(empresas_visiveis(request).filter(pk__in=ids).exclude(responsavel=None))
    for empresa in empresas:
        empresa.responsavel = None
    if empresas:
        Empresa.objects.bulk_update(empresas, ["responsavel"])
        registrar(request.conta, request.user, "empresa",
                  f"Tirou o responsável de {len(empresas)} empresa{'s' if len(empresas) != 1 else ''}")
    return {"quantas": len(empresas)}
