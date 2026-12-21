"""Os layouts da landing page: a mesma página, montada de outro jeito.

O layout muda a moldura, não o conteúdo. Trocar de layout não mexe em um texto sequer: os
blocos são os mesmos, e cada layout decide onde o topo, o formulário e as seções ficam.

Só o "Formulário ao lado" muda o HTML — ele sobe o formulário para dentro do topo. Os outros
são escolha de estilo, resolvidos no CSS pela classe do <body>.
"""

CLASSICO = "classico"
FORMULARIO_AO_LADO = "form_lado"
IMAGEM_CHEIA = "imagem_cheia"
MINIMALISTA = "minimalista"

ESCOLHAS = [
    (CLASSICO, "Clássico"),
    (FORMULARIO_AO_LADO, "Formulário ao lado"),
    (IMAGEM_CHEIA, "Imagem em tela cheia"),
    (MINIMALISTA, "Minimalista"),
]

DESCRICOES = {
    CLASSICO: "Texto do topo à esquerda, imagem à direita, seções uma embaixo da outra. Serve para qualquer página.",
    FORMULARIO_AO_LADO: "O formulário sobe para o lado do topo e acompanha a rolagem. Quem chega já vê onde preencher.",
    IMAGEM_CHEIA: "A imagem do topo ocupa a tela inteira, com o texto por cima. Para página de evento, produto ou material com foto forte.",
    MINIMALISTA: "Coluna estreita, sem faixas de fundo, texto maior. Para página de texto, convite ou agradecimento.",
}

VALIDOS = {chave for chave, _ in ESCOLHAS}


def normalizar(layout):
    return layout if layout in VALIDOS else CLASSICO


def para_a_tela():
    """[{"chave", "nome", "descricao"}] para o editor montar as opções."""
    return [{"chave": c, "nome": n, "descricao": DESCRICOES[c]} for c, n in ESCOLHAS]


def montar(blocos, layout):
    """Devolve (blocos, formulário_no_topo).

    No "Formulário ao lado", o bloco do formulário sai da lista e passa a ser desenhado dentro
    do topo. Sem topo ou sem formulário, nada muda: o layout cai no comportamento clássico.
    """
    if normalizar(layout) != FORMULARIO_AO_LADO:
        return blocos, None
    topo = next((b for b in blocos if b.get("tipo") == "topo"), None)
    form = next((b for b in blocos if b.get("tipo") == "formulario"), None)
    if topo is None or form is None:
        return blocos, None
    return [b for b in blocos if b is not form], form
