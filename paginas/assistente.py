"""O assistente de páginas: monta uma landing page a partir das respostas da pessoa.

Não usa serviço externo. Combina modelos de página por objetivo com o que a pessoa
informou: o que oferece, para quem, o tom, o problema que resolve, os benefícios e um
depoimento. O que ela não informou e só ela sabe fica entre colchetes, como texto de
exemplo, e a página não vai ao ar enquanto houver colchetes.
"""

from django.utils.text import slugify

from .models import Pagina

O = Pagina.Objetivo
T = Pagina.Tom

def _frase(texto):
    texto = " ".join((texto or "").split()).rstrip(".")
    return texto[:1].upper() + texto[1:] if texto else ""


def _montar(modelos, **valores):
    """Preenche cada modelo; o que cita um dado não informado fica de fora."""
    prontos = []
    for modelo in modelos:
        if "{publico}" in modelo and not valores.get("publico"):
            continue
        texto = modelo.format(**valores)
        if texto not in prontos:
            prontos.append(texto)
    return prontos


# Por objetivo: títulos por tom (o primeiro que couber é usado; os outros viram ideias),
# subtítulo e botão por tom, e o formulário recomendado.
RECEITAS = {
    O.MATERIAL: {
        "titulos": {
            T.DIRETO: ["{oferta}", "Receba agora: {oferta}", "{oferta}, direto no seu e-mail"],
            T.CONSULTIVO: ["{oferta}: um material para {publico}", "Antes de decidir, leia: {oferta}"],
            T.PROXIMO: ["Para {publico}: {oferta}", "Separamos para você: {oferta}"],
        },
        "subtitulos": {
            T.DIRETO: "Preencha o formulário e receba o material no seu e-mail.",
            T.CONSULTIVO: "Um conteúdo para ajudar na sua decisão. Preencha o formulário e receba no seu e-mail.",
            T.PROXIMO: "Leva um minuto: preencha o formulário e o material chega no seu e-mail.",
        },
        "botoes": {T.DIRETO: "Receber o material", T.CONSULTIVO: "Quero receber o material", T.PROXIMO: "Quero o meu"},
        "campos": ["nome"],
        "obrigatorios": ["nome"],
        "etiqueta": "Baixou: {oferta}",
        "sucesso": "Recebemos seus dados. O material chega no seu e-mail em instantes.",
        "consentimento_obrigatorio": True,
    },
    O.DEMONSTRACAO: {
        "titulos": {
            T.DIRETO: ["Veja na prática: {oferta}", "Agende uma demonstração: {oferta}"],
            T.CONSULTIVO: [
                "{oferta}: uma conversa para entender o seu cenário",
                "Tire suas dúvidas com quem conhece: {oferta}",
            ],
            T.PROXIMO: ["Quer ver funcionando? {oferta}", "Para {publico}: {oferta} na prática"],
        },
        "subtitulos": {
            T.DIRETO: "Preencha o formulário e marcamos o melhor horário para você.",
            T.CONSULTIVO: "Mostramos como funciona no seu cenário e respondemos suas dúvidas, sem compromisso.",
            T.PROXIMO: "Deixe seu contato e combinamos um horário que funcione para você.",
        },
        "botoes": {T.DIRETO: "Agendar demonstração", T.CONSULTIVO: "Quero conversar", T.PROXIMO: "Quero ver na prática"},
        "campos": ["nome", "telefone", "empresa"],
        "obrigatorios": ["nome", "telefone"],
        "etiqueta": "Pediu demonstração",
        "sucesso": "Recebemos seu pedido. Entramos em contato para combinar o horário.",
        "consentimento_obrigatorio": False,
    },
    O.ORCAMENTO: {
        "titulos": {
            T.DIRETO: ["{oferta}: peça seu orçamento", "Orçamento sem enrolação: {oferta}"],
            T.CONSULTIVO: [
                "{oferta}: uma proposta para o seu caso",
                "Conte o que precisa e receba uma proposta: {oferta}",
            ],
            T.PROXIMO: ["{oferta}? Fale com a gente", "Para {publico}: {oferta} com proposta sob medida"],
        },
        "subtitulos": {
            T.DIRETO: "Preencha o formulário e receba a proposta por e-mail.",
            T.CONSULTIVO: "Conte o que você precisa. Analisamos o seu caso e respondemos com uma proposta sob medida.",
            T.PROXIMO: "Conte o que precisa e a gente retorna com os valores.",
        },
        "botoes": {T.DIRETO: "Pedir orçamento", T.CONSULTIVO: "Quero uma proposta", T.PROXIMO: "Quero meu orçamento"},
        "campos": ["nome", "telefone", "empresa", "mensagem"],
        "obrigatorios": ["nome"],
        "etiqueta": "Pediu orçamento",
        "sucesso": "Recebemos seu pedido. Em breve enviamos a proposta.",
        "consentimento_obrigatorio": False,
    },
    O.EVENTO: {
        "titulos": {
            T.DIRETO: ["{oferta}", "Inscreva-se: {oferta}"],
            T.CONSULTIVO: ["{oferta}: um encontro para {publico}", "Reserve na agenda: {oferta}"],
            T.PROXIMO: ["Vem com a gente: {oferta}", "Para {publico}: {oferta}"],
        },
        "subtitulos": {
            T.DIRETO: "Preencha o formulário para garantir a sua vaga.",
            T.CONSULTIVO: "Um encontro para trocar experiências e sair com ideias aplicáveis. Garanta a sua vaga.",
            T.PROXIMO: "Preencha o formulário e garanta a sua vaga. Vai ser bom ter você com a gente.",
        },
        "botoes": {T.DIRETO: "Garantir minha vaga", T.CONSULTIVO: "Quero participar", T.PROXIMO: "Quero minha vaga"},
        "campos": ["nome", "empresa", "cargo"],
        "obrigatorios": ["nome"],
        "etiqueta": "Inscrito: {oferta}",
        "sucesso": "Inscrição recebida. Guarde a data na agenda.",
        "consentimento_obrigatorio": False,
    },
    O.NOVIDADES: {
        "titulos": {
            T.DIRETO: ["{oferta}: novidades no seu e-mail", "Assine: {oferta}"],
            T.CONSULTIVO: ["{oferta}: conteúdo para {publico}", "{oferta}: o que vale a pena acompanhar"],
            T.PROXIMO: ["Fique por dentro: {oferta}", "Para {publico}: {oferta}, sem enrolação"],
        },
        "subtitulos": {
            T.DIRETO: "Assine e receba nossos conteúdos por e-mail. Você sai quando quiser.",
            T.CONSULTIVO: "Conteúdo selecionado, sem excesso de mensagens. Você sai quando quiser.",
            T.PROXIMO: "Só o que interessa, direto no seu e-mail. E você sai quando quiser.",
        },
        "botoes": {T.DIRETO: "Assinar", T.CONSULTIVO: "Quero receber", T.PROXIMO: "Quero acompanhar"},
        "campos": [],
        "obrigatorios": [],
        "etiqueta": "Assinou novidades",
        "sucesso": "Assinatura confirmada. Em breve você recebe a primeira edição.",
        "consentimento_obrigatorio": True,
    },
}


def _corpo(objetivo, publico, botao):
    """Os blocos do meio da página, entre o topo e o fim."""
    para_quem = f"Esta página foi pensada para {publico}. " if publico else ""
    if objetivo == O.MATERIAL:
        return [
            {
                "tipo": "beneficios",
                "titulo": "O que você vai encontrar",
                "itens": [
                    "[Primeiro ponto do material, com um resultado concreto]",
                    "[Segundo ponto do material]",
                    "[Terceiro ponto do material]",
                ],
            },
            {
                "tipo": "texto",
                "titulo": "Para quem é",
                "texto": f"{para_quem}[Conte em duas frases a situação em que o material ajuda.]",
            },
            {"tipo": "formulario", "titulo": "Receba no seu e-mail", "texto": "Enviamos o material para o e-mail informado."},
        ]
    if objetivo == O.DEMONSTRACAO:
        return [
            {
                "tipo": "passos",
                "titulo": "Como funciona",
                "itens": [
                    "Você preenche o formulário",
                    "Entramos em contato para combinar o horário",
                    "Mostramos na prática e respondemos suas dúvidas",
                ],
            },
            {
                "tipo": "beneficios",
                "titulo": "O que você vai ver",
                "itens": [
                    "[O primeiro resultado que a demonstração mostra]",
                    "[O segundo resultado]",
                    "[O terceiro resultado]",
                ],
            },
            {
                "tipo": "prova",
                "texto": "[Depoimento de um cliente, com a autorização dele]",
                "autor": "[Nome, cargo e empresa]",
            },
            {
                "tipo": "perguntas",
                "titulo": "Perguntas frequentes",
                "itens": [
                    "Quanto tempo leva? | [Informe a duração da conversa]",
                    "Tem algum custo? | [Diga se a demonstração é gratuita]",
                    "Preciso preparar algo? | [Diga o que a pessoa precisa ter em mãos]",
                ],
            },
            {"tipo": "formulario", "titulo": "Agende a sua", "texto": "Retornamos para combinar o horário."},
            {"tipo": "chamada", "titulo": "Veja com os seus olhos antes de decidir", "botao": botao},
        ]
    if objetivo == O.ORCAMENTO:
        return [
            {
                "tipo": "beneficios",
                "titulo": "Por que pedir com a gente",
                "itens": [
                    "[O primeiro motivo, com um resultado concreto]",
                    "[O segundo motivo]",
                    "[O terceiro motivo]",
                ],
            },
            {
                "tipo": "passos",
                "titulo": "Como funciona",
                "itens": ["Você conta o que precisa", "Analisamos o seu caso", "Você recebe a proposta por e-mail"],
            },
            {
                "tipo": "numeros",
                "titulo": "",
                "itens": ["[Número] | [o que ele conta, ex.: clientes atendidos]", "[Número] | [ex.: anos de mercado]"],
            },
            {
                "tipo": "perguntas",
                "titulo": "Perguntas frequentes",
                "itens": [
                    "Em quanto tempo recebo a proposta? | [Informe o prazo]",
                    "O orçamento tem custo? | [Diga se é gratuito]",
                ],
            },
            {"tipo": "formulario", "titulo": "Peça seu orçamento", "texto": "Quanto mais detalhes, mais precisa a proposta."},
            {"tipo": "chamada", "titulo": "Conte o que precisa e receba a proposta", "botao": botao},
        ]
    if objetivo == O.EVENTO:
        return [
            {
                "tipo": "texto",
                "titulo": "Quando e onde",
                "texto": "[Data e horário]\n\n[Local, ou o aviso de que o link da transmissão chega por e-mail]",
            },
            {
                "tipo": "beneficios",
                "titulo": "O que você vai ver",
                "itens": ["[Primeiro tema do evento]", "[Segundo tema]", "[Terceiro tema]"],
            },
            {
                "tipo": "texto",
                "titulo": "Para quem é",
                "texto": f"{para_quem}[Diga quem aproveita mais o evento.]",
            },
            {"tipo": "formulario", "titulo": "Garanta sua vaga", "texto": ""},
        ]
    return [
        {
            "tipo": "beneficios",
            "titulo": "O que você recebe",
            "itens": ["[O primeiro tipo de conteúdo]", "[O segundo tipo de conteúdo]", "[Com que frequência os e-mails chegam]"],
        },
        {"tipo": "formulario", "titulo": "Assine agora", "texto": "Só pedimos o seu e-mail."},
    ]


def ideias_de_titulo(objetivo, oferta, publico="", tom=T.DIRETO):
    """Títulos possíveis para a página, começando pelos do tom escolhido."""
    receita = RECEITAS[objetivo]
    oferta = _frase(oferta) or "[O que a página oferece]"
    publico = " ".join((publico or "").split()).rstrip(".")
    ordem = [tom] + [t for t in T.values if t != tom]
    modelos = [m for t in ordem for m in receita["titulos"][t]]
    return [t[:120] for t in _montar(modelos, oferta=oferta, publico=publico)]


def sugerir_formulario(objetivo, oferta, tom, conta_nome):
    """O formulário recomendado para o objetivo: poucos campos, o botão no tom e a etiqueta."""
    receita = RECEITAS[objetivo]
    oferta = _frase(oferta)
    return {
        "nome": f"{Pagina.Objetivo(objetivo).label}: {oferta}"[:80] if oferta else Pagina.Objetivo(objetivo).label,
        "campos": list(receita["campos"]),
        "obrigatorios": list(receita["obrigatorios"]),
        "texto_botao": receita["botoes"][tom],
        "texto_consentimento": f"Aceito receber comunicações de {conta_nome} por e-mail. Posso sair quando quiser."[:300],
        "consentimento_obrigatorio": receita["consentimento_obrigatorio"],
        "mensagem_sucesso": receita["sucesso"],
        "etiqueta": receita["etiqueta"].format(oferta=oferta or "material")[:40],
    }


def _linhas(texto):
    if isinstance(texto, (list, tuple)):
        texto = "\n".join(texto)
    return [" ".join(l.split()).lstrip("-•* ").strip() for l in (texto or "").splitlines() if l.strip(" -•*")]


def _encaixar(blocos, objetivo, publico, problema, beneficios, depoimento, autor):
    """Põe nos blocos o que a pessoa já respondeu, no lugar dos textos de exemplo."""
    beneficios = _linhas(beneficios)[:6]
    for bloco in blocos:
        if bloco["tipo"] == "beneficios" and beneficios:
            falta = [f"[Mais um benefício, com um resultado concreto]"] * max(0, 3 - len(beneficios))
            bloco["itens"] = beneficios + falta
        elif bloco["tipo"] == "texto" and bloco.get("titulo") == "Para quem é" and problema:
            para = f"Esta página foi pensada para {publico}. " if publico else ""
            bloco["texto"] = f"{para}É para quem {problema.rstrip('.')}."
    if problema and not any(b["tipo"] == "texto" and b.get("titulo") == "Para quem é" for b in blocos):
        para = f"Esta página foi pensada para {publico}. " if publico else ""
        blocos.insert(1, {"tipo": "texto", "titulo": "Para quem é", "texto": f"{para}É para quem {problema.rstrip('.')}."})
    if depoimento:
        prova = {"tipo": "prova", "texto": depoimento.strip(), "autor": " ".join((autor or "").split())}
        atual = next((n for n, b in enumerate(blocos) if b["tipo"] == "prova"), None)
        if atual is not None:
            blocos[atual] = prova
        else:
            antes = next((n for n, b in enumerate(blocos) if b["tipo"] == "formulario"), len(blocos))
            blocos.insert(antes, prova)
    return blocos


def montar(objetivo, oferta, publico="", tom=T.DIRETO, conta_nome="", problema="", beneficios="", depoimento="", autor=""):
    """A página pronta para o editor: blocos, textos de busca e o endereço sugerido."""
    receita = RECEITAS[objetivo]
    oferta_limpa = _frase(oferta)
    publico = " ".join((publico or "").split()).rstrip(".")
    problema = " ".join((problema or "").split())
    titulos = ideias_de_titulo(objetivo, oferta, publico, tom)
    botao = receita["botoes"][tom]
    subtitulo = receita["subtitulos"][tom]
    blocos = [{"tipo": "topo", "titulo": titulos[0], "subtitulo": subtitulo, "botao": botao, "imagem": "", "alt": ""}]
    blocos += _corpo(objetivo, publico, botao)
    blocos = _encaixar(blocos, objetivo, publico, problema, beneficios, depoimento, autor)
    return {
        "blocos": blocos,
        **textos_de_busca(objetivo, oferta, tom, conta_nome),
        "endereco": slugify(oferta_limpa)[:60].strip("-") or "pagina",
    }


COMPLEMENTO_DE_BUSCA = {
    O.MATERIAL: "material para receber por e-mail",
    O.DEMONSTRACAO: "agende uma demonstração",
    O.ORCAMENTO: "peça o seu orçamento",
    O.EVENTO: "inscrições abertas",
    O.NOVIDADES: "novidades por e-mail",
}


def textos_de_busca(objetivo, oferta, tom=T.DIRETO, conta_nome=""):
    """O título e a descrição para o Google, no tamanho certo."""
    base = _frase(oferta) or Pagina.Objetivo(objetivo).label
    sufixo = f" | {conta_nome}" if conta_nome and len(conta_nome) < 27 else ""
    titulo = base[: 60 - len(sufixo)] + sufixo
    if len(titulo) < 30:  # curto demais para o Google: completa com o que a página oferece
        titulo = f"{base}: {COMPLEMENTO_DE_BUSCA[objetivo]}"[: 60 - len(sufixo)] + sufixo
    descricao = f"{base}. {RECEITAS[objetivo]['subtitulos'][tom]}"
    if len(descricao) < 70:  # curta demais para o Google
        descricao += " Leva menos de um minuto."
    return {"titulo_busca": titulo[:70], "descricao_busca": descricao[:155]}


def respostas_da_pagina(pagina):
    """O que a página já tem, para refazer o rascunho sem digitar tudo de novo."""
    from . import blocos as regras

    def sem_exemplo(texto):
        return "" if regras.EXEMPLO.search(texto or "") else (texto or "")

    beneficios = next((b.get("itens") or [] for b in pagina.blocos if b.get("tipo") == "beneficios"), [])
    prova = next((b for b in pagina.blocos if b.get("tipo") == "prova"), {})
    return {
        "objetivo": pagina.objetivo,
        "oferta": pagina.oferta,
        "publico": pagina.publico,
        "tom": pagina.tom,
        "problema": pagina.problema,
        "beneficios": "\n".join(i for i in beneficios if sem_exemplo(i)),
        "depoimento": sem_exemplo(prova.get("texto")),
        "autor": sem_exemplo(prova.get("autor")),
    }


def bloco_modelo(objetivo, tipo, publico="", tom=T.DIRETO):
    """Um bloco pronto do tipo pedido, como o assistente faria para o objetivo."""
    receita = RECEITAS[objetivo]
    botao = receita["botoes"][tom]
    do_objetivo = next((b for b in _corpo(objetivo, publico, botao) if b["tipo"] == tipo), None)
    if do_objetivo:
        return do_objetivo
    return {
        "beneficios": {
            "tipo": "beneficios",
            "titulo": "O que você ganha",
            "itens": ["[O primeiro benefício, com um resultado concreto]", "[O segundo benefício]", "[O terceiro benefício]"],
        },
        "prova": {"tipo": "prova", "texto": "[Depoimento de um cliente, com a autorização dele]", "autor": "[Nome, cargo e empresa]"},
        "perguntas": {
            "tipo": "perguntas",
            "titulo": "Perguntas frequentes",
            "itens": ["Tem algum custo? | [Responda aqui]", "O que acontece depois que eu preencho? | [Responda aqui]"],
        },
        "formulario": {"tipo": "formulario", "titulo": "", "texto": ""},
        "chamada": {"tipo": "chamada", "titulo": "Pronto para começar?", "botao": botao},
    }[tipo]
