"""O editor visual: o que ele precisa saber de cada tipo de bloco.

Aqui ficam os textos que orientam quem monta a página (o que cada bloco faz e como
escrevê-lo bem) e o bloco de partida que entra quando a pessoa clica em "incluir".
São regras nossas, escritas à mão: não há serviço externo.
"""

from . import assistente
from . import blocos as regras
from . import revisor
from .models import Pagina

# O que aparece no menu de incluir bloco.
DESCRICOES = {
    "topo": "Título, subtítulo e botão. É a primeira coisa que o visitante vê.",
    "texto": "Um título e parágrafos, para explicar com calma.",
    "beneficios": "De 3 a 6 ganhos, cada um com um resultado concreto.",
    "passos": "O caminho em etapas numeradas: o que acontece depois do envio.",
    "numeros": "Resultados em destaque: clientes, prazo, economia.",
    "prova": "As palavras de um cliente, com nome e empresa.",
    "imagem": "Uma imagem sozinha, no tamanho e na posição que você quiser.",
    "midia": "Imagem de um lado e texto do outro.",
    "perguntas": "As dúvidas que seguram o visitante, já respondidas.",
    "formulario": "Onde o visitante deixa os dados. A página aceita um só.",
    "chamada": "Repete a promessa e leva ao formulário, no fim da página.",
}

# O que o assistente diz quando o bloco está selecionado.
DICAS = {
    "topo": [
        "O título diz o que o visitante ganha, não o que a empresa é. Teste: dá para entender em três segundos?",
        "O subtítulo responde \"para quem é\" e \"como funciona\" em uma ou duas frases.",
        "O botão diz o que acontece ao clicar: \"Receber o guia\" funciona melhor que \"Enviar\".",
    ],
    "texto": [
        "Parágrafos curtos, de duas a três frases. No celular, bloco comprido parece muro.",
        "Fale com \"você\" e conte o problema antes da solução.",
    ],
    "beneficios": [
        "Cada item é um resultado, não uma característica: \"menos caminhão parado\" em vez de \"painel de manutenção\".",
        "De três a seis itens. Com mais que isso, ninguém lê até o fim.",
        "Enter cria um item novo; apagar um item vazio tira ele da lista.",
    ],
    "passos": [
        "Três ou quatro passos bastam. O primeiro é o que a pessoa faz agora (preencher o formulário).",
        "Diga em quanto tempo cada coisa acontece: prazo tira o medo de ficar sem resposta.",
    ],
    "numeros": [
        "Só números verdadeiros e que você consegue provar se perguntarem.",
        "Número redondo demais parece inventado: \"327 empresas\" convence mais que \"mais de 300\".",
    ],
    "prova": [
        "Use as palavras do cliente, com nome, cargo e empresa, e só com a autorização dele.",
        "O melhor depoimento conta um antes e um depois, com um número no meio.",
    ],
    "imagem": [
        "Arraste a imagem para os lados para mudar a posição e puxe um canto para mudar o tamanho.",
        "Escreva a descrição: é o que o Google e os leitores de tela enxergam.",
        "Se a imagem tem um botão desenhado, escolha \"Leva ao formulário\" em \"Ao clicar na imagem\".",
    ],
    "midia": [
        "A imagem mostra o que o texto conta: o produto em uso, o material aberto, a equipe.",
        "Os lados se alternam sozinhos a cada bloco deste tipo.",
    ],
    "perguntas": [
        "Responda o que faz a pessoa desistir: preço, prazo, o que acontece com os dados dela.",
        "Resposta curta e direta. Se precisar de três parágrafos, a dúvida merece um bloco de texto.",
    ],
    "formulario": [
        "Cada campo a mais tira envios. Para o primeiro contato, e-mail e nome costumam bastar.",
        "Os campos são escolhidos em Formulários; aqui você edita o título e a frase de cima.",
    ],
    "chamada": [
        "Repita a promessa do topo com outras palavras e use o mesmo texto no botão.",
    ],
}

_PARTIDA = {
    "topo": {"titulo": "[A promessa da página, em uma frase]", "subtitulo": "[Explique em uma ou duas frases o que a pessoa ganha]", "botao": "Quero saber mais"},
    "texto": {"titulo": "", "texto": "[Escreva aqui. Uma linha em branco separa os parágrafos.]"},
    "passos": {"titulo": "Como funciona", "itens": ["[O que a pessoa faz agora]", "[O que acontece em seguida]", "[O resultado]"]},
    "numeros": {"titulo": "", "itens": ["[000] | [o que o número conta]", "[000] | [o que o número conta]", "[000] | [o que o número conta]"]},
    "imagem": {},
    "midia": {"titulo": "[O que a imagem mostra]", "texto": "[Conte em duas ou três frases.]"},
}


def modelos(pagina):
    """O bloco de partida de cada tipo, como o assistente faria para o objetivo desta página."""
    objetivo = pagina.objetivo or Pagina.Objetivo.MATERIAL
    tom = pagina.tom or Pagina.Tom.DIRETO
    prontos = {}
    for tipo in regras.TIPOS:
        try:
            bloco = assistente.bloco_modelo(objetivo, tipo, pagina.publico, tom)
        except KeyError:
            bloco = {"tipo": tipo, **_PARTIDA.get(tipo, {})}
        prontos[tipo] = regras.rascunho([bloco])[0]
    return prontos


def para_a_tela(analise, notas=None):
    """A análise no formato que o editor visual lê. notas: o que o revisor diz de cada bloco."""
    notas = notas or []
    return {
        "nota": analise["nota"],
        "frase": revisor.frase(analise, notas),
        "notas": notas,
        "itens": [
            {chave: item.get(chave, "") for chave in ("nivel", "titulo", "texto", "ganho", "acao", "rotulo", "alvo")}
            for item in analise["itens"]
        ],
        "certos": len(analise["certos"]),
        "impede": len(analise["impede"]),
    }
