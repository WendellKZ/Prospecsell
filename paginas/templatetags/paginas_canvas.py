"""Marcas do editor visual na página pública.

A página que o visitante vê e a que aparece no editor saem do mesmo template. No editor
(contexto com "canvas"), cada texto ganha atributos que dizem de qual campo do bloco ele
vem; na página pública, estas marcas não escrevem nada.
"""

from django import template
from django.utils.html import format_html

from paginas import blocos as regras

register = template.Library()


@register.simple_tag(takes_context=True)
def editavel(context, bloco, campo, i=None, parte=None):
    """Atributos de um texto editável: o campo, o que mostrar quando vazio e se é de uma linha só."""
    if not context.get("canvas"):
        return ""
    definicao = next((c for c in regras.TIPOS.get(bloco.get("tipo"), {"campos": []})["campos"] if c[0] == campo), None)
    if definicao is None:
        return ""
    rotulo, controle = definicao[1], definicao[2]
    if i is not None:
        vazio = {"a": "Escreva aqui", "b": "E aqui"}.get(parte, "Novo item")
        return format_html(
            ' data-campo="{}" data-i="{}"{} data-vazio="{}" data-uma-linha',
            campo, i, format_html(' data-parte="{}"', parte) if parte else "", vazio,
        )
    return format_html(
        ' data-campo="{}" data-vazio="{}"{}', campo, rotulo.split(" (")[0], " data-uma-linha" if controle == "linha" else ""
    )


@register.simple_tag(takes_context=True)
def do_bloco(context, bloco):
    """Atributos da seção de um bloco no editor: a posição na lista e o tipo."""
    if bloco.get("n") is None:
        return ""
    return format_html(' data-n="{}" data-tipo="{}"', bloco["n"], bloco.get("tipo", ""))
