from django import template
from django.utils.html import conditional_escape
from django.utils.safestring import mark_safe

from nucleo import icones

register = template.Library()


@register.simple_tag
def icone(nome):
    """O ícone do Prospecsell, desenhado em nucleo/icones.py."""
    return icones.desenho(nome)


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


@register.filter
def negrito(texto):
    """Transforma **assim** em negrito. O resto do texto é escapado antes."""
    partes = conditional_escape(texto).split("**")
    saida = "".join(
        p if i % 2 == 0 else f"<strong>{p}</strong>" for i, p in enumerate(partes)
    )
    return mark_safe(saida)
