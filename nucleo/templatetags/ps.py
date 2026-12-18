from django import template

register = template.Library()


@register.simple_tag(takes_context=True)
def consulta(context, **trocas):
    """A consulta atual (?a=1&b=2) com os parâmetros trocados. Valor vazio tira o parâmetro."""
    parametros = context["request"].GET.copy()
    for chave, valor in trocas.items():
        if valor in (None, ""):
            parametros.pop(chave, None)
        else:
            parametros[chave] = valor
    texto = parametros.urlencode()
    return f"?{texto}" if texto else "?"
