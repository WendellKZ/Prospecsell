"""Quem vê e faz o quê na área comercial.

- Administrador e Gestor: tudo da conta.
- Vendedor: a carteira dele (empresas de que é responsável ou em que tem negócio, e os negócios dele).
- Marketing: empresas e pessoas, sem os negócios.
- Financeiro: nada aqui por enquanto (a área dele entra com vendas e cobranças).
"""

from django.db.models import Q

from identidade.models import Vinculo

from .models import Atividade, Empresa, Negocio, Pessoa

P = Vinculo.Perfil

GESTAO = (P.ADMIN, P.GESTOR)
VENDAS = (P.ADMIN, P.GESTOR, P.VENDEDOR)
CADASTRO = (P.ADMIN, P.GESTOR, P.VENDEDOR, P.MARKETING)


def gere(request):
    """Vê e muda tudo da área comercial da conta."""
    return request.vinculo.perfil in GESTAO


def vende(request):
    return request.vinculo.perfil in VENDAS


def negocios_visiveis(request):
    if not vende(request):
        return Negocio.objects.none()
    negocios = Negocio.objects.all()
    if not gere(request):
        negocios = negocios.filter(responsavel=request.user)
    return negocios


def empresas_visiveis(request):
    perfil = request.vinculo.perfil
    if perfil not in CADASTRO:
        return Empresa.objects.none()
    empresas = Empresa.objects.all()
    if perfil == P.VENDEDOR:
        com_negocio_dele = Negocio.objects.filter(responsavel=request.user).values("empresa_id")
        empresas = empresas.filter(Q(responsavel=request.user) | Q(pk__in=com_negocio_dele))
    return empresas


def pessoas_visiveis(request):
    return Pessoa.objects.filter(empresa__in=empresas_visiveis(request))


def pode_mudar_negocio(request, negocio):
    return gere(request) or (
        request.vinculo.perfil == P.VENDEDOR and negocio.responsavel_id == request.user.pk
    )


def atividades_visiveis(request):
    """Gestão: todas. Vendedor: as dele, as dos negócios dele e as das empresas da carteira dele."""
    if not vende(request):
        return Atividade.objects.none()
    atividades = Atividade.objects.all()
    if not gere(request):
        dele = Negocio.objects.filter(responsavel=request.user).values("pk")
        atividades = atividades.filter(
            Q(responsavel=request.user)
            | Q(negocio__in=dele)
            | Q(negocio__isnull=True, empresa__responsavel=request.user)
        )
    return atividades


def pode_mudar_atividade(request, atividade):
    return gere(request) or (
        request.vinculo.perfil == P.VENDEDOR and atividade.responsavel_id == request.user.pk
    )


def vendedores(conta):
    """Quem pode ser responsável por negócio ou por carteira nesta conta."""
    from identidade.models import Usuario

    return Usuario.objects.filter(
        is_active=True, vinculos__conta=conta, vinculos__ativo=True, vinculos__perfil__in=VENDAS
    ).order_by("nome")
