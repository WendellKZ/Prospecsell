"""As seções da página que podem receber um link do cabeçalho ou do rodapé.

Cada bloco com título vira uma âncora, com o id tirado do próprio título: um link para
"Como funciona" fica #como-funciona, e continua legível no endereço. O formulário tem id fixo,
porque os botões da página já apontam para ele.
"""

from django.utils.text import slugify

FORMULARIO = "formulario"


def de(blocos):
    """[{"id", "rotulo"}] na ordem da página, sem repetir id."""
    achadas, usados = [], set()
    for bloco in blocos or []:
        if not isinstance(bloco, dict):
            continue
        if bloco.get("tipo") == "formulario":
            ident, rotulo = FORMULARIO, (bloco.get("titulo") or "Formulário").strip()
        else:
            titulo = (bloco.get("titulo") or "").strip()
            if not titulo:
                continue
            ident, rotulo = slugify(titulo)[:40], titulo
        if not ident or ident in usados:
            continue
        usados.add(ident)
        achadas.append({"id": ident, "rotulo": rotulo[:60]})
    return achadas


def ids(blocos):
    return {a["id"] for a in de(blocos)}


def por_posicao(blocos):
    """{posição do bloco na lista: id}, para o template pôr o id na seção certa."""
    mapa, usados = {}, set()
    for n, bloco in enumerate(blocos or []):
        if not isinstance(bloco, dict):
            continue
        if bloco.get("tipo") == "formulario":
            ident = FORMULARIO
        else:
            ident = slugify((bloco.get("titulo") or "").strip())[:40]
        if not ident or ident in usados:
            continue
        usados.add(ident)
        mapa[n] = ident
    return mapa
