from django import template

from comercial import acesso as comercial

from ..models import Conexao, Ficha

register = template.Library()


@register.inclusion_tag("prospeccao/_ficha.html", takes_context=True)
def speedio_da_empresa(context, empresa):
    """O cartão da Speedio na página da empresa: a ficha e o botão de consultar."""
    request = context["request"]
    con = Conexao.objects.first()
    return {
        "empresa": empresa,
        "ficha": Ficha.objects.filter(empresa=empresa).first(),
        "ligada": con is not None and con.ativa,
        "pode": request.vinculo.perfil in comercial.VENDAS,
        "csrf_token": context.get("csrf_token"),
    }
