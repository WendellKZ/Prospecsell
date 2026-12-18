from decimal import Decimal

from django import template

from ..cnpj import formatar

register = template.Library()


def _milhar(inteiro):
    return f"{inteiro:,}".replace(",", ".")


@register.filter
def dinheiro(valor):
    """R$ 1.234,56. Vazio vira um traço."""
    if valor in (None, ""):
        return "—"
    valor = Decimal(valor).quantize(Decimal("0.01"))
    inteiro, centavos = divmod(abs(int(valor * 100)), 100)
    sinal = "-" if valor < 0 else ""
    return f"{sinal}R$ {_milhar(inteiro)},{centavos:02d}"


@register.filter
def dinheiro_curto(valor):
    """R$ 12.500, sem centavos: para cartões e blocos."""
    if valor in (None, ""):
        return "—"
    return f"R$ {_milhar(int(Decimal(valor).quantize(Decimal('1'))))}"


@register.filter
def cnpj(valor):
    return formatar(valor)
