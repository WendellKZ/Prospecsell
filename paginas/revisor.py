"""O revisor: o que o assistente tem a dizer sobre cada bloco, campo a campo.

O conselheiro (conselheiro.py) olha a página inteira e dá a nota. O revisor olha um bloco de
cada vez e aponta o campo exato: é o que o editor visual sublinha na página e mostra ao lado
quando o bloco é selecionado. Onde há uma saída pronta, a nota traz "opcoes": textos que
entram no campo com um clique.

Tudo aqui é regra escrita, sem serviço de fora: o mesmo texto dá sempre a mesma nota.
"""

import re

from . import assistente
from . import blocos as regras
from .conselheiro import BOTOES_VAGOS, COMECOS_DA_EMPRESA, FRASE_LONGA, IMPEDE, IMPORTANTE, MELHORIA, VAGAS
from .models import Pagina

BOTAO_LONGO = 5
ITEM_LONGO = 18
DEPOIMENTO_LONGO = 60
SUBTITULO_LONGO = 45
PARAGRAFO_LONGO = 600
MAXIMO_POR_BLOCO = 6
SO_DO_REVISOR = {"Falta o título", "Segundo formulário"}

_PALAVRA = re.compile(r"[a-zà-ÿ0-9]+", re.IGNORECASE)
# Palavras que não dizem do que o texto trata: ficam de fora ao comparar duas frases.
_VAZIAS = {
    "a", "o", "as", "os", "um", "uma", "de", "do", "da", "dos", "das", "e", "em", "no", "na", "nos", "nas", "para",
    "por", "com", "que", "seu", "sua", "seus", "suas", "ao", "à", "se", "é", "ou", "mais", "como",
}


def _palavras(texto):
    return (texto or "").split()


def _essenciais(texto):
    return {p.lower() for p in _PALAVRA.findall(texto or "")} - _VAZIAS


def _grita(texto):
    letras = sum(c.isalpha() for c in texto)
    return "!!" in texto or (letras >= 12 and sum(c.isupper() for c in texto) > 0.7 * letras)


def _unicas(opcoes, atual=""):
    """As opções sem repetição e sem a que já está no campo."""
    vistas, saida = {(atual or "").strip().lower()}, []
    for opcao in opcoes:
        chave = (opcao or "").strip().lower()
        if chave and chave not in vistas:
            vistas.add(chave)
            saida.append(opcao.strip())
    return saida[:4]


class _Notas:
    def __init__(self):
        self.lista = []

    def nota(self, campo, nivel, titulo, texto, opcoes=(), i=None):
        self.lista.append({"campo": campo, "i": i, "nivel": nivel, "titulo": titulo, "texto": texto, "opcoes": list(opcoes)})

    def prontas(self):
        ordem = {IMPEDE: 0, IMPORTANTE: 1, MELHORIA: 2}
        return sorted(self.lista, key=lambda n: ordem[n["nivel"]])[:MAXIMO_POR_BLOCO]


def _escrita(notas, campo, texto, i=None):
    """O que vale para qualquer texto: exemplo esquecido, grito e frase comprida."""
    if not texto:
        return
    if regras.EXEMPLO.search(texto):
        notas.nota(campo, IMPEDE, "Texto de exemplo", "O trecho entre colchetes foi deixado pelo assistente. Troque pelo seu texto: com ele, a página não vai ao ar.", i=i)
        return
    if _grita(texto):
        notas.nota(campo, MELHORIA, "Parece grito", "Texto todo em maiúsculas ou com \"!!\" passa menos confiança. Escreva como numa conversa.", i=i)
    longa = next((f for f in re.split(r"(?<=[.!?])\s+", texto) if len(f.split()) > FRASE_LONGA), None)
    if longa:
        notas.nota(campo, MELHORIA, "Frase comprida", f"Há frase com mais de {FRASE_LONGA} palavras. Quebre em duas: no celular, frase longa perde o leitor.", i=i)


def _botao(notas, bloco, receita, tom, outro=""):
    botao = (bloco.get("botao") or "").strip()
    prontos = [receita["botoes"][tom]] + list(receita["botoes"].values())
    if not botao:
        notas.nota("botao", IMPORTANTE, "Falta o botão", "Quem já se convenceu precisa de um caminho direto para o formulário.", _unicas(prontos))
    elif regras.EXEMPLO.search(botao):
        notas.nota("botao", IMPEDE, "Texto de exemplo", "Troque o texto entre colchetes pelo texto do botão.", _unicas(prontos))
    elif botao.lower().rstrip("!.") in BOTOES_VAGOS:
        notas.nota("botao", MELHORIA, "Botão vago", f"\"{botao}\" não diz o que acontece. Use o que a pessoa ganha ao clicar.", _unicas(prontos, botao))
    elif len(_palavras(botao)) > BOTAO_LONGO:
        notas.nota("botao", MELHORIA, "Botão comprido", f"Botão se lê de relance: até {BOTAO_LONGO} palavras.", _unicas(prontos, botao))
    if outro and botao and outro.strip().lower() != botao.lower():
        notas.nota("botao", MELHORIA, "Dois textos de botão", f"O topo diz \"{outro}\". Com textos diferentes, parece que são duas ações.", _unicas([outro], botao))


def _topo(notas, bloco, pagina, receita, tom):
    titulo = (bloco.get("titulo") or "").strip()
    ideias = assistente.ideias_de_titulo(pagina.objetivo, pagina.oferta, pagina.publico, tom) if pagina.oferta else []
    palavras = len(_palavras(titulo))
    if not titulo:
        notas.nota("titulo", IMPEDE, "Falta o título", "O título é a promessa da página. Sem ele, a página não é salva.", _unicas(ideias))
    elif regras.EXEMPLO.search(titulo):
        notas.nota("titulo", IMPEDE, "Texto de exemplo", "Troque o texto entre colchetes pela promessa da página.", _unicas(ideias))
    else:
        if palavras < 3:
            notas.nota("titulo", IMPORTANTE, "Título curto demais", "Com menos de três palavras, o título não diz o que a pessoa ganha.", _unicas(ideias, titulo))
        elif palavras > 14 or len(titulo) > 90:
            notas.nota("titulo", IMPORTANTE, "Título comprido", f"São {palavras} palavras. Até 12 se lê de relance, e no celular não passa de três linhas. O resto vai para o subtítulo.")
        elif pagina.oferta and titulo.lower().rstrip(".!") == pagina.oferta.strip().lower().rstrip(".!"):
            notas.nota("titulo", MELHORIA, "O título é só o nome da oferta", "Diga o que a pessoa ganha ou o que ela faz com isso. O nome sozinho não convence quem ainda não conhece.", _unicas(ideias[1:], titulo))
        vaga = next((v for v in VAGAS if re.search(rf"(?<!\w){re.escape(v)}(?!\w)", titulo.lower())), None)
        if vaga:
            notas.nota("titulo", MELHORIA, "Adjetivo no lugar de prova", f"\"{vaga}\" todo concorrente diz. Ponha um número, um prazo ou o resultado que o cliente tem.")
        if titulo.lower().startswith(COMECOS_DA_EMPRESA):
            notas.nota("titulo", MELHORIA, "Começa pela empresa", "O visitante quer saber o que ele ganha. Comece pelo resultado para ele.")
        if _grita(titulo):
            notas.nota("titulo", MELHORIA, "Parece grito", "Título todo em maiúsculas ou com \"!!\" passa menos confiança.")

    subtitulo = (bloco.get("subtitulo") or "").strip()
    prontos = [receita["subtitulos"][tom]] + list(receita["subtitulos"].values())
    if not subtitulo:
        notas.nota("subtitulo", MELHORIA, "Falta o subtítulo", "Uma ou duas frases dizendo o que a pessoa recebe e como. Ele segura quem ficou em dúvida no título.", _unicas(prontos))
    else:
        if len(_palavras(subtitulo)) > SUBTITULO_LONGO:
            notas.nota("subtitulo", MELHORIA, "Subtítulo comprido", f"Passa de {SUBTITULO_LONGO} palavras. Deixe duas frases e leve o resto para um bloco de texto.")
        comuns, do_titulo = _essenciais(subtitulo) & _essenciais(titulo), _essenciais(titulo)
        if len(do_titulo) >= 3 and len(comuns) >= 0.8 * len(do_titulo):
            notas.nota("subtitulo", MELHORIA, "O subtítulo repete o título", "Use o subtítulo para dizer o que o título não disse: para quem é, como chega, quanto tempo leva.", _unicas(prontos, subtitulo))
        _escrita(notas, "subtitulo", subtitulo)
    _botao(notas, bloco, receita, tom)
    if bloco.get("imagem") and not (bloco.get("alt") or "").strip():
        notas.nota("alt", MELHORIA, "Imagem sem descrição", "Descreva a imagem nos ajustes do bloco: é o que o leitor de tela e o Google leem.")


def _lista(notas, bloco, nome, minimo, maximo, um, varios):
    itens = [str(i) for i in (bloco.get("itens") or [])]
    if len(itens) < minimo:
        notas.nota("itens", MELHORIA, f"Poucos {varios}", f"Há {len(itens)}. Com menos de {minimo}, a lista não tem peso. Enter no fim de um item abre outro.")
    elif len(itens) > maximo:
        notas.nota("itens", MELHORIA, f"{varios.capitalize()} demais", f"Há {len(itens)}. Com mais de {maximo}, ninguém lê todos: fique com os mais fortes.")
    vistos = {}
    for i, item in enumerate(itens):
        chave = item.strip().lower()
        if chave and chave in vistos:
            notas.nota("itens", MELHORIA, "Item repetido", f"Este {um} é igual ao {vistos[chave] + 1}º.", i=i)
        vistos.setdefault(chave, i)
        if len(_palavras(item)) > ITEM_LONGO:
            notas.nota("itens", MELHORIA, f"{um.capitalize()} comprido", f"Passa de {ITEM_LONGO} palavras. Item de lista se lê de relance: deixe o resultado e corte a explicação.", i=i)
        elif nome == "beneficios" and item.lower().startswith(COMECOS_DA_EMPRESA):
            notas.nota("itens", MELHORIA, "Fala da empresa", "Benefício é o que o visitante ganha. Comece pelo resultado para ele.", i=i)
        _escrita(notas, "itens", item, i=i)


def _pares(notas, bloco, nome):
    pares = [str(i) for i in (bloco.get("itens") or [])]
    for i, par in enumerate(pares):
        antes, _, depois = (p.strip() for p in par.partition("|"))
        if nome == "numeros":
            if antes and not any(c.isdigit() for c in antes):
                notas.nota("itens", MELHORIA, "Número sem número", f"\"{antes}\" não é um número. Este bloco vale pelo dado: 320, 98%, 15 dias.", i=i)
            if not depois:
                notas.nota("itens", MELHORIA, "Diga o que o número conta", "Depois do número, escreva o que ele mede: \"empresas atendidas\", \"dias para entregar\".", i=i)
        elif not depois:
            notas.nota("itens", IMPORTANTE, "Pergunta sem resposta", "Escreva a resposta. Pergunta sem resposta deixa a dúvida maior do que estava.", i=i)
        _escrita(notas, "itens", par, i=i)
    if nome == "perguntas" and 0 < len(pares) < 3:
        notas.nota("itens", MELHORIA, "Poucas perguntas", "Três ou quatro dúvidas reais (preço, prazo, o que acontece depois) seguram quem está quase decidindo.")
    if nome == "numeros" and len(pares) > 4:
        notas.nota("itens", MELHORIA, "Números demais", "Com mais de quatro, nenhum se destaca. Fique com os que mais impressionam.")


def _do_bloco(bloco, pagina, receita, tom, topo):
    notas, tipo = _Notas(), bloco.get("tipo")
    if tipo == "topo":
        _topo(notas, bloco, pagina, receita, tom)
        return notas.prontas()
    if tipo != "prova" and tipo not in ("imagem",):
        _escrita(notas, "titulo", (bloco.get("titulo") or "").strip())
    if tipo == "texto":
        texto = (bloco.get("texto") or "").strip()
        if any(len(p) > PARAGRAFO_LONGO for p in re.split(r"\n\s*\n", texto)):
            notas.nota("texto", MELHORIA, "Parágrafo comprido", f"Há parágrafo com mais de {PARAGRAFO_LONGO} letras. No celular vira um muro: uma linha em branco separa em dois.")
        _escrita(notas, "texto", texto)
    elif tipo == "beneficios":
        _lista(notas, bloco, "beneficios", 3, 6, "benefício", "benefícios")
    elif tipo == "passos":
        _lista(notas, bloco, "passos", 2, 5, "passo", "passos")
    elif tipo in ("numeros", "perguntas"):
        _pares(notas, bloco, tipo)
    elif tipo == "prova":
        texto, autor = (bloco.get("texto") or "").strip(), (bloco.get("autor") or "").strip()
        _escrita(notas, "texto", texto)
        if len(_palavras(texto)) > DEPOIMENTO_LONGO:
            notas.nota("texto", MELHORIA, "Depoimento comprido", f"Passa de {DEPOIMENTO_LONGO} palavras. Fique com a frase que diz o resultado; o resto pouca gente lê.")
        if not autor:
            notas.nota("autor", IMPORTANTE, "Depoimento sem nome", "Sem nome, cargo e empresa, o depoimento parece inventado. Use só com autorização de quem disse.")
        else:
            _escrita(notas, "autor", autor)
            if "," not in autor and len(_palavras(autor)) < 3 and not regras.EXEMPLO.search(autor):
                notas.nota("autor", MELHORIA, "Diga quem é a pessoa", "Só o nome diz pouco. Acrescente o cargo e a empresa: \"Lia Prado, gerente de frota na Acme\".")
    elif tipo in ("imagem", "midia"):
        campo = "src" if tipo == "imagem" else "imagem"
        if not bloco.get(campo):
            notas.nota(campo, IMPORTANTE, "Falta a imagem", "Escolha a imagem nos ajustes do bloco, ou solte o arquivo sobre este espaço.")
        elif not (bloco.get("alt") or "").strip():
            notas.nota("alt", MELHORIA, "Imagem sem descrição", "Descreva a imagem nos ajustes do bloco: é o que o leitor de tela e o Google leem.")
        else:
            _escrita(notas, "alt", bloco.get("alt") or "")
        if tipo == "imagem" and bloco.get("acao") == "endereco" and not bloco.get("link"):
            notas.nota("link", IMPORTANTE, "Falta o endereço", "A imagem está marcada para levar a um endereço, mas o endereço está vazio.")
        if tipo == "midia":
            _escrita(notas, "texto", (bloco.get("texto") or "").strip())
    elif tipo == "formulario":
        _escrita(notas, "texto", (bloco.get("texto") or "").strip())
        if pagina.formulario_id is None:
            notas.nota("", IMPEDE, "Formulário não escolhido", "O bloco está na página, mas nenhum formulário foi escolhido. Escolha na aba Página.")
    elif tipo == "chamada":
        titulo = (bloco.get("titulo") or "").strip()
        if topo and titulo and titulo.lower() == (topo.get("titulo") or "").strip().lower():
            notas.nota("titulo", MELHORIA, "Igual ao título do topo", "Repita a promessa com outras palavras: quem chegou ao fim precisa de um motivo novo para clicar.")
        _botao(notas, bloco, receita, tom, outro=(topo or {}).get("botao", ""))
    return notas.prontas()


def revisar(pagina, blocos=None):
    """Uma lista de notas para cada bloco, na ordem dos blocos."""
    blocos = pagina.blocos if blocos is None else blocos
    objetivo = pagina.objetivo or Pagina.Objetivo.MATERIAL
    tom = pagina.tom or Pagina.Tom.DIRETO
    receita = assistente.RECEITAS[objetivo]
    topo = next((b for b in blocos if b.get("tipo") == "topo"), None)
    saida, topos, formularios = [], 0, 0
    for bloco in blocos:
        notas = _do_bloco(bloco, pagina, receita, tom, topo)
        if bloco.get("tipo") == "topo":
            topos += 1
            if topos > 1:
                notas.insert(0, {"campo": "", "i": None, "nivel": IMPORTANTE, "titulo": "Segundo topo", "texto": "A página já tem um topo. Duas promessas dividem a atenção: use Texto ou Chamada final aqui.", "opcoes": []})
        if bloco.get("tipo") == "formulario":
            formularios += 1
            if formularios > 1:
                notas.insert(0, {"campo": "", "i": None, "nivel": IMPEDE, "titulo": "Segundo formulário", "texto": "A página aceita um formulário só. Exclua este bloco e use Chamada final para levar ao formulário.", "opcoes": []})
        saida.append(notas[:MAXIMO_POR_BLOCO])
    return saida


def frase(analise, notas):
    """O resumo em uma linha, que fica embaixo da nota."""
    # Do que o revisor aponta, só entra o que o conselheiro não conta (o resto já está na lista dele).
    impede = len(analise.get("impede") or []) + sum(1 for b in notas for n in b if n["titulo"] in SO_DO_REVISOR)
    if impede:
        return "Falta 1 ajuste para poder publicar." if impede == 1 else f"Faltam {impede} ajustes para poder publicar."
    quantas = len(analise.get("itens") or [])
    if quantas:
        return "Pronta para publicar. Ainda dá para melhorar 1 ponto." if quantas == 1 else f"Pronta para publicar. Ainda dá para melhorar {quantas} pontos."
    return "Pronta para publicar. O assistente não tem mais nada a apontar."
