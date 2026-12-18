"""Os blocos de uma página: o que cada tipo aceita e como é conferido.

A mesma definição alimenta o editor (static/ps/js/paginas_editor.js), a conferência
no servidor e a página pública.
"""

import re

from django.core.exceptions import ValidationError
from django.core.validators import URLValidator

# Controles do editor: linha (uma linha), area (parágrafos), itens (um por linha),
# pares (um por linha, "esquerda | direita"), imagem (da biblioteca da conta),
# escolha (uma das opções, que vêm no sexto item do campo), endereco (https://) e
# numero (inteiro; o sexto item traz mínimo, máximo, padrão e a escolha que o liga).

# Os ajustes de uma imagem depois de enviada. Nada disso mexe no arquivo: é só o jeito
# de mostrar, e pode ser trocado a qualquer hora. A primeira opção é a que vale por padrão.
LARGURAS = [("media", "Média"), ("pequena", "Pequena"), ("pagina", "Largura do conteúdo"), ("tela", "De ponta a ponta da tela"), ("livre", "Personalizado")]
TAMANHOS = [("media", "Média"), ("pequena", "Pequena"), ("grande", "Grande")]
ALINHAMENTOS = [("centro", "No centro"), ("esquerda", "À esquerda"), ("direita", "À direita"), ("livre", "Personalizado")]
# "Personalizado" é o que o mouse grava ao puxar um canto ou arrastar a imagem na prévia:
# a largura em % do conteúdo e a posição de 0 (encostada à esquerda) a 100 (à direita).
LIVRE = "livre"
_LARGURA_LIVRE = ("largura_livre", "Largura (% do conteúdo)", "numero", "", 0, [10, 100, 50, "largura"])
_POSICAO_LIVRE = ("posicao_livre", "Posição (0 esquerda, 100 direita)", "numero", "", 0, [0, 100, 50, "alinhamento"])
FORMATOS = [
    ("original", "Como a imagem é"), ("1-1", "Quadrada"), ("4-3", "Paisagem 4:3"),
    ("16-9", "Larga 16:9"), ("3-1", "Faixa 3:1"), ("3-4", "Retrato 3:4"),
]
FOCOS = [("centro", "O centro"), ("topo", "O alto"), ("base", "A parte de baixo"), ("esquerda", "A esquerda"), ("direita", "A direita")]
CANTOS = [("redondos", "Arredondados"), ("retos", "Retos")]
ESPACOS = [("normal", "Com espaço em volta"), ("colada", "Colada nos blocos vizinhos")]
ACOES = [("", "Nada"), ("formulario", "Leva ao formulário"), ("endereco", "Abre um endereço")]
_FORMATO = ("formato", "Formato do recorte", "escolha", "", 0, FORMATOS)
_FOCO = ("foco", "No recorte, mostrar", "escolha", "", 0, FOCOS)
TIPOS = {
    "topo": {
        "nome": "Topo",
        "campos": [
            ("titulo", "Título", "linha", "A promessa da página, em uma frase", 120),
            ("subtitulo", "Subtítulo", "area", "Explique em uma ou duas frases o que a pessoa ganha", 300),
            ("botao", "Texto do botão", "linha", "Leva ao formulário. Ex.: Quero receber", 40),
            ("imagem", "Imagem ao lado (opcional)", "imagem", "Uma foto do produto, da equipe ou do material", 500),
            ("alt", "Descrição da imagem", "linha", "Lida por quem não vê a imagem", 160),
            ("imagem_tamanho", "Tamanho da imagem", "escolha", "", 0, TAMANHOS),
            _FORMATO,
            _FOCO,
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
            ("src", "Imagem", "imagem", "", 500),
            ("alt", "Descrição da imagem", "linha", "Lida por quem não vê a imagem e pelo Google", 160),
            ("largura", "Tamanho", "escolha", "", 0, LARGURAS),
            _LARGURA_LIVRE,
            ("alinhamento", "Posição", "escolha", "", 0, ALINHAMENTOS),
            _POSICAO_LIVRE,
            _FORMATO,
            _FOCO,
            ("cantos", "Cantos", "escolha", "", 0, CANTOS),
            ("espaco", "Espaço", "escolha", "", 0, ESPACOS),
            ("acao", "Ao clicar na imagem", "escolha", "", 0, ACOES),
            ("link", "Endereço que a imagem abre", "endereco", "Só para \"Abre um endereço\". Ex.: https://wa.me/5511999990000", 500),
        ],
    },
    "midia": {
        "nome": "Imagem com texto",
        "campos": [
            ("imagem", "Imagem", "imagem", "Fica ao lado do texto; os lados se alternam a cada bloco", 500),
            ("alt", "Descrição da imagem", "linha", "Lida por quem não vê a imagem", 160),
            ("imagem_tamanho", "Tamanho da imagem", "escolha", "", 0, TAMANHOS),
            _FORMATO,
            _FOCO,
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


_CAMPOS_DE_TEXTO = {
    tipo: {c[0] for c in d["campos"] if c[2] in ("linha", "area", "itens", "pares")} for tipo, d in TIPOS.items()
}


def _numero(bruto, limites):
    """Inteiro dentro dos limites; o que não for número vira o padrão."""
    minimo, maximo, padrao = limites[:3]
    try:
        return max(minimo, min(maximo, int(round(float(str(bruto).replace(",", "."))))))
    except (TypeError, ValueError, OverflowError):
        return padrao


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


def rascunho(blocos):
    """A lista como está no editor visual, mesmo incompleta. Nunca dá erro.

    Serve para mostrar e analisar a página enquanto ela é escrita: campo obrigatório vazio é
    aceito, e o que não é válido (endereço sem https, imagem que não é da conta) fica vazio.
    O que vai para o banco continua passando por limpar().
    """
    return limpar(blocos if isinstance(blocos, list) else [], completo=False)


def limpar(blocos, completo=True):
    """Confere a lista vinda do editor e devolve só o que é aceito. Erro vira ValidationError.

    Com completo=False (ver rascunho), o que falta ou não vale é tolerado em vez de dar erro.
    """
    if not isinstance(blocos, list):
        raise ValidationError("O conteúdo da página não foi entendido. Recarregue e tente de novo.")
    if len(blocos) > MAXIMO_DE_BLOCOS:
        if completo:
            raise ValidationError(f"A página pode ter até {MAXIMO_DE_BLOCOS} blocos.")
        blocos = blocos[:MAXIMO_DE_BLOCOS]
    limpos = []
    for n, bloco in enumerate(blocos, 1):
        if not isinstance(bloco, dict) or bloco.get("tipo") not in TIPOS:
            if not completo:
                continue
            raise ValidationError(f"Bloco {n}: tipo desconhecido.")
        tipo = bloco["tipo"]
        rotulo = f"Bloco {n} ({TIPOS[tipo]['nome']})"
        limpo = {"tipo": tipo}
        for chave, nome, controle, _dica, maximo, *opcoes in TIPOS[tipo]["campos"]:
            bruto = bloco.get(chave)
            if controle == "escolha":
                # Valor que não está entre as opções (ou bloco antigo, sem o campo) vira o padrão.
                validos = [valor for valor, _rotulo in opcoes[0]]
                valor = bruto if bruto in validos else validos[0]
            elif controle == "numero":
                limpo[chave] = _numero(bruto, opcoes[0])
                continue
            elif controle == "endereco":
                valor = str(bruto or "").strip()[:maximo]
                if valor:
                    try:
                        _url(valor)
                    except ValidationError:
                        if completo:
                            raise ValidationError(f"{rotulo}: o endereço precisa começar com https://.")
                        valor = ""
            elif controle in ("itens", "pares"):
                valor = [linha[:300] for linha in _linhas(bruto)][:MAXIMO_DE_ITENS]
            elif controle == "imagem":
                try:
                    valor = _imagem(bruto, rotulo, maximo)
                except ValidationError:
                    if completo:
                        raise
                    valor = ""
            elif controle == "area":
                valor = "\n".join(linha.rstrip() for linha in str(bruto or "").strip().splitlines())[:maximo]
            else:
                valor = " ".join(str(bruto or "").split())[:maximo]
            if not valor and chave in OBRIGATORIOS[tipo] and completo:
                raise ValidationError(f"{rotulo}: preencha \"{nome.split(' (')[0]}\" ou tire o bloco.")
            limpo[chave] = valor
        if tipo == "imagem":
            if limpo["acao"] == "endereco" and not limpo["link"] and completo:
                raise ValidationError(f"{rotulo}: informe o endereço que a imagem abre.")
            if limpo["acao"] != "endereco":
                limpo["link"] = ""
        limpos.append(limpo)
    if sum(1 for b in limpos if b["tipo"] == "formulario") > 1 and completo:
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
        # Bloco gravado antes de existirem os ajustes de imagem: vale o padrão de cada um.
        for chave, _nome, controle, _dica, _maximo, *opcoes in TIPOS.get(tipo, {"campos": []})["campos"]:
            if controle == "escolha" and pronto.get(chave) not in [valor for valor, _rotulo in opcoes[0]]:
                pronto[chave] = opcoes[0][0][0]
            elif controle == "numero":
                pronto[chave] = _numero(pronto.get(chave), opcoes[0])
        if tipo == "imagem":
            pronto["destino"] = {"formulario": "#formulario", "endereco": pronto.get("link") or ""}.get(pronto["acao"], "")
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
        escritos = _CAMPOS_DE_TEXTO.get(bloco.get("tipo"), ())
        for chave, valor in bloco.items():
            if chave not in escritos:
                continue  # imagem, endereço e ajustes não são texto da página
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


def essencia(blocos):
    """Os blocos sem o que não muda a página: campo vazio some e ajuste ausente vira o padrão.

    Serve para comparar o rascunho com o que está no ar sem acusar diferença só porque um
    bloco antigo ainda não tinha um campo criado depois.
    """
    resumidos = []
    for bloco in blocos or []:
        resumo = {chave: valor for chave, valor in bloco.items() if valor not in ("", [], None)}
        for chave, _nome, controle, _dica, _maximo, *opcoes in TIPOS.get(bloco.get("tipo"), {"campos": []})["campos"]:
            if controle == "escolha":
                validos = [valor for valor, _rotulo in opcoes[0]]
                resumo[chave] = bloco.get(chave) if bloco.get(chave) in validos else validos[0]
            elif controle == "numero":
                # Só conta quando a escolha que o liga está em "Personalizado".
                if bloco.get(opcoes[0][3]) == LIVRE:
                    resumo[chave] = _numero(bloco.get(chave), opcoes[0])
                else:
                    resumo.pop(chave, None)
        resumidos.append(resumo)
    return resumidos


def imagens_usadas(blocos):
    """Os endereços das imagens que aparecem nos blocos, sem repetir."""
    achadas = []
    for bloco in blocos or []:
        for chave in ("src", "imagem"):
            if bloco.get(chave) and bloco[chave] not in achadas:
                achadas.append(bloco[chave])
    return achadas


def tem(blocos, tipo):
    return any(b.get("tipo") == tipo for b in blocos or [])
