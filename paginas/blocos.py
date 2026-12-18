"""Os blocos de uma página: o que cada tipo aceita e como é conferido.

A mesma definição alimenta o editor (static/ps/js/paginas_editor.js), a conferência
no servidor e a página pública.
"""

import re

from django.core.exceptions import ValidationError
from django.core.validators import URLValidator

# Controles do editor: linha (uma linha), area (parágrafos), itens (um por linha),
# pares (um por linha, "esquerda | direita") e imagem (da biblioteca da conta).
TIPOS = {
    "topo": {
        "nome": "Topo",
        "campos": [
            ("titulo", "Título", "linha", "A promessa da página, em uma frase", 120),
            ("subtitulo", "Subtítulo", "area", "Explique em uma ou duas frases o que a pessoa ganha", 300),
            ("botao", "Texto do botão", "linha", "Leva ao formulário. Ex.: Quero receber", 40),
            ("imagem", "Imagem ao lado (opcional)", "imagem", "Uma foto do produto, da equipe ou do material", 500),
            ("alt", "Descrição da imagem", "linha", "Lida por quem não vê a imagem", 160),
        ],
    },
    "texto": {
        "nome": "Texto",
        "campos": [
            ("titulo", "Título (opcional)", "linha", "", 120),
            ("texto", "Texto", "area", "Linhas em branco separam parágrafos", 3000),
        ],
    },
    "beneficios": {
        "nome": "Benefícios",
        "campos": [
            ("titulo", "Título (opcional)", "linha", "Ex.: O que você ganha", 120),
            ("itens", "Benefícios, um por linha", "itens", "De 3 a 6, cada um com um resultado concreto", 1200),
        ],
    },
    "passos": {
        "nome": "Como funciona",
        "campos": [
            ("titulo", "Título (opcional)", "linha", "Ex.: Como funciona", 120),
            ("itens", "Passos, um por linha", "itens", "Do primeiro ao último", 1200),
        ],
    },
    "numeros": {
        "nome": "Números",
        "campos": [
            ("titulo", "Título (opcional)", "linha", "", 120),
            ("itens", "Um por linha: número | o que ele conta", "pares", "Ex.: 320 | empresas atendidas", 600),
        ],
    },
    "prova": {
        "nome": "Depoimento",
        "campos": [
            ("texto", "Depoimento", "area", "As palavras de um cliente, com autorização dele", 600),
            ("autor", "Quem disse", "linha", "Nome, cargo e empresa", 120),
        ],
    },
    "imagem": {
        "nome": "Imagem",
        "campos": [
            ("src", "Imagem", "imagem", "Ocupa a largura da página", 500),
            ("alt", "Descrição da imagem", "linha", "Lida por quem não vê a imagem", 160),
        ],
    },
    "midia": {
        "nome": "Imagem com texto",
        "campos": [
            ("imagem", "Imagem", "imagem", "Fica ao lado do texto; os lados se alternam a cada bloco", 500),
            ("alt", "Descrição da imagem", "linha", "Lida por quem não vê a imagem", 160),
            ("titulo", "Título", "linha", "", 120),
            ("texto", "Texto", "area", "Linhas em branco separam parágrafos", 1500),
        ],
    },
    "perguntas": {
        "nome": "Perguntas frequentes",
        "campos": [
            ("titulo", "Título (opcional)", "linha", "Ex.: Perguntas frequentes", 120),
            ("itens", "Uma por linha: pergunta | resposta", "pares", "Ex.: Tem custo? | Não. O material é gratuito.", 3000),
        ],
    },
    "formulario": {
        "nome": "Formulário",
        "campos": [
            ("titulo", "Título (opcional)", "linha", "Ex.: Receba no seu e-mail", 120),
            ("texto", "Texto (opcional)", "area", "Uma frase sobre o que acontece depois do envio", 300),
        ],
    },
    "chamada": {
        "nome": "Chamada final",
        "campos": [
            ("titulo", "Título", "linha", "Repita a promessa, com outras palavras", 120),
            ("botao", "Texto do botão", "linha", "Leva ao formulário", 40),
        ],
    },
}
MAXIMO_DE_BLOCOS = 30
MAXIMO_DE_ITENS = 12
OBRIGATORIOS = {
    "topo": ["titulo"],
    "texto": ["texto"],
    "beneficios": ["itens"],
    "passos": ["itens"],
    "numeros": ["itens"],
    "prova": ["texto"],
    "imagem": ["src"],
    "midia": ["imagem", "titulo"],
    "perguntas": ["itens"],
    "formulario": [],
    "chamada": ["titulo", "botao"],
}
_url = URLValidator(schemes=["https"])
# Texto de exemplo que o assistente deixa para a pessoa trocar: fica entre colchetes.
EXEMPLO = re.compile(r"\[[^\[\]]{3,}\]")


def definicoes():
    """As definições no formato que o editor lê."""
    return {
        tipo: {"nome": d["nome"], "campos": [list(c) for c in d["campos"]]} for tipo, d in TIPOS.items()
    }


def _linhas(valor):
    if isinstance(valor, list):
        valor = "\n".join(str(v) for v in valor)
    return [" ".join(linha.split()) for linha in str(valor or "").splitlines() if linha.strip()]


def _imagem(bruto, rotulo, maximo):
    """Aceita uma imagem da biblioteca desta conta ou, nas páginas antigas, um endereço https."""
    from .imagens import chave_do_caminho
    from .models import Imagem

    valor = str(bruto or "").strip()[:maximo]
    if not valor:
        return ""
    chave = chave_do_caminho(valor)
    if chave:
        if not Imagem.objects.filter(chave=chave).exists():
            raise ValidationError(f"{rotulo}: a imagem escolhida não está mais na biblioteca.")
        return valor
    try:
        _url(valor)
    except ValidationError:
        raise ValidationError(f"{rotulo}: escolha uma imagem da biblioteca.")
    return valor


def limpar(blocos):
    """Confere a lista vinda do editor e devolve só o que é aceito. Erro vira ValidationError."""
    if not isinstance(blocos, list):
        raise ValidationError("O conteúdo da página não foi entendido. Recarregue e tente de novo.")
    if len(blocos) > MAXIMO_DE_BLOCOS:
        raise ValidationError(f"A página pode ter até {MAXIMO_DE_BLOCOS} blocos.")
    limpos = []
    for n, bloco in enumerate(blocos, 1):
        if not isinstance(bloco, dict) or bloco.get("tipo") not in TIPOS:
            raise ValidationError(f"Bloco {n}: tipo desconhecido.")
        tipo = bloco["tipo"]
        rotulo = f"Bloco {n} ({TIPOS[tipo]['nome']})"
        limpo = {"tipo": tipo}
        for chave, nome, controle, _dica, maximo in TIPOS[tipo]["campos"]:
            bruto = bloco.get(chave)
            if controle in ("itens", "pares"):
                valor = [linha[:300] for linha in _linhas(bruto)][:MAXIMO_DE_ITENS]
            elif controle == "imagem":
                valor = _imagem(bruto, rotulo, maximo)
            elif controle == "area":
                valor = "\n".join(linha.rstrip() for linha in str(bruto or "").strip().splitlines())[:maximo]
            else:
                valor = " ".join(str(bruto or "").split())[:maximo]
            if not valor and chave in OBRIGATORIOS[tipo]:
                raise ValidationError(f"{rotulo}: preencha \"{nome.split(' (')[0]}\" ou tire o bloco.")
            limpo[chave] = valor
        limpos.append(limpo)
    if sum(1 for b in limpos if b["tipo"] == "formulario") > 1:
        raise ValidationError("A página aceita um bloco de formulário só.")
    return limpos


def preenchido(bloco):
    """Bloco ainda sem o que é obrigatório fica fora da prévia, em vez de derrubá-la."""
    if not isinstance(bloco, dict) or bloco.get("tipo") not in TIPOS:
        return False
    return all(str(bloco.get(chave) or "").strip() for chave in OBRIGATORIOS[bloco["tipo"]])


def _par(linha):
    esquerda, _, direita = linha.partition("|")
    return {"a": esquerda.strip(), "b": direita.strip()}


def preparar(blocos):
    """Os blocos prontos para o template: parágrafos separados e pares divididos."""
    prontos = []
    midias = 0
    for bloco in blocos or []:
        pronto = dict(bloco)
        tipo = bloco.get("tipo")
        if tipo == "midia":
            midias += 1
            pronto["inversa"] = midias % 2 == 0  # a imagem troca de lado a cada bloco
        if tipo in ("numeros", "perguntas"):
            pronto["pares"] = [_par(linha) for linha in bloco.get("itens") or []]
        for chave in ("texto", "subtitulo"):
            if bloco.get(chave):
                pronto[f"{chave}_paragrafos"] = [
                    p.strip() for p in re.split(r"\n\s*\n", bloco[chave]) if p.strip()
                ]
        prontos.append(pronto)
    return prontos


def textos(blocos):
    """Todo o texto visível, para as conferências do conselheiro."""
    for bloco in blocos or []:
        for chave, valor in bloco.items():
            if chave in ("tipo", "src", "imagem"):
                continue
            if isinstance(valor, list):
                yield from valor
            elif valor:
                yield str(valor)


def exemplos(blocos):
    """Trechos de exemplo (entre colchetes) que ainda estão na página."""
    achados = []
    for texto in textos(blocos):
        achados.extend(EXEMPLO.findall(texto))
    return achados


def tem(blocos, tipo):
    return any(b.get("tipo") == tipo for b in blocos or [])
