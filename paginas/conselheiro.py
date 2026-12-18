"""O conselheiro: dá nota à página e diz o que mudar, em ordem de impacto.

São regras escritas por nós, sem serviço externo. Cada regra olha a página como um
visitante apressado olharia: entende a promessa? Sabe o que fazer? O pedido é pequeno?
Com visitas suficientes, entram também os números da própria conta.
"""

import re

from . import blocos as regras
from . import cores
from .assistente import RECEITAS
from .models import Pagina

MINIMO_DE_VISITAS = 50
TETO_SEM_PUBLICAR = 60
# Botões que não dizem o que acontece ao clicar.
BOTOES_VAGOS = {"enviar", "clique aqui", "saiba mais", "ok", "continuar", "submit", "confirmar", "cadastrar"}
# Adjetivos que prometem sem provar. No título, pedem um número ou um fato no lugar.
VAGAS = [
    "melhor", "melhores", "líder", "líderes", "inovador", "inovadora", "inovadores", "revolucionário", "revolucionária",
    "incrível", "incríveis", "excelência", "qualidade", "soluções", "referência", "único", "única", "número 1", "nº 1",
]
COMECOS_DA_EMPRESA = ("nós ", "somos ", "nossa ", "nosso ", "a nossa ", "o nosso ", "na nossa ", "há mais de ")
FRASE_LONGA = 32
IMPEDE, IMPORTANTE, MELHORIA = "impede", "importante", "melhoria"
ORDEM = {IMPEDE: 0, IMPORTANTE: 1, MELHORIA: 2}


def _palavras(texto):
    return len((texto or "").split())


class _Analise:
    def __init__(self):
        self.pontos = 0
        self.itens = []
        self.certos = []
        # A que parte da página o conselho se refere (tipo de bloco, ou "pagina" para os ajustes
        # gerais). O editor visual usa para levar a pessoa até lá.
        self.alvo = ""

    def certo(self, pontos, texto):
        self.pontos += pontos
        self.certos.append(texto)

    def falta(self, nivel, titulo, texto, ganho=0, acao="", rotulo=""):
        """acao: o que o assistente sabe fazer sozinho (ver servicos.aplicar_conselho); rotulo: o texto do botão."""
        self.itens.append(
            {"nivel": nivel, "titulo": titulo, "texto": texto, "ganho": ganho, "acao": acao, "rotulo": rotulo, "alvo": self.alvo}
        )

    def pronto(self):
        self.itens.sort(key=lambda i: (ORDEM[i["nivel"]], -i["ganho"]))
        impede = any(i["nivel"] == IMPEDE for i in self.itens)
        return {
            # Página que ainda não pode ir ao ar não passa de 60, por melhor que seja o resto.
            "nota": max(0, min(TETO_SEM_PUBLICAR if impede else 100, self.pontos)),
            "itens": self.itens,
            "certos": self.certos,
            "impede": [i for i in self.itens if i["nivel"] == IMPEDE],
        }


PESO_MAXIMO = 3 * 1024 * 1024


def analisar(pagina, blocos=None, numeros=None, media_da_conta=None, fluxo_da_etiqueta=None, peso_das_imagens=None):
    """Nota de 0 a 100 e a lista do que mudar.

    numeros: {"visitas": n, "envios": n} da página. media_da_conta: taxa média (0 a 1) das
    outras páginas da conta com visitas suficientes. fluxo_da_etiqueta: True/False quando se
    sabe se há fluxo ligado que começa pela etiqueta do formulário. peso_das_imagens: bytes.
    """
    if pagina.enviada:
        return analisar_enviada(pagina, numeros=numeros, media_da_conta=media_da_conta, peso_das_imagens=peso_das_imagens)
    blocos = pagina.blocos if blocos is None else blocos
    a = _Analise()
    formulario = pagina.formulario
    objetivo = pagina.objetivo or Pagina.Objetivo.MATERIAL

    # 1. Topo: a promessa precisa ser a primeira coisa que se vê.
    a.alvo = "topo"
    topo = blocos[0] if blocos and blocos[0].get("tipo") == "topo" else None
    # Página montada com imagens (arte pronta): abre com uma imagem e não tem o bloco Topo.
    de_imagens = bool(blocos) and blocos[0].get("tipo") == "imagem" and not regras.tem(blocos, "topo")
    figuras = [b for b in blocos if b.get("tipo") == "imagem"]
    if topo:
        a.certo(15, "A página abre com o topo: título, subtítulo e botão.")
    elif de_imagens:
        a.certo(15, "A página abre com uma imagem.")
        descricao = blocos[0].get("alt", "")
        if _palavras(descricao) >= 3:
            a.certo(15, "A primeira imagem tem descrição: é o título da página para o Google e para quem usa leitor de tela.")
        else:
            a.falta(IMPORTANTE, "Descreva a primeira imagem", "O Google e os leitores de tela não leem o texto que está dentro da imagem. A descrição da primeira imagem faz o papel do título: escreva nela a promessa da página.", 15)
        if any(b.get("acao") for b in figuras):
            a.certo(15, "Há imagem que leva ao formulário ou a um endereço.")
        else:
            a.falta(IMPORTANTE, "Faça uma imagem levar ao formulário", "Nenhuma imagem é clicável. No bloco da imagem que tem o botão desenhado, escolha \"Leva ao formulário\" em \"Ao clicar na imagem\".", 15)
        a.certo(20, "O assistente não lê texto dentro de imagem: confira você se a arte mostra os benefícios e uma prova.")
    elif regras.tem(blocos, "topo"):
        a.falta(IMPORTANTE, "Suba o topo para o começo", "O visitante decide em segundos se fica. O título precisa ser a primeira coisa na tela.", 15, "subir_topo", "Subir o topo")
        topo = next(b for b in blocos if b.get("tipo") == "topo")
    else:
        a.falta(IMPORTANTE, "Inclua o bloco Topo", "Sem um título forte no começo, o visitante não entende o que a página oferece.", 15, "incluir_topo", "Incluir o topo")

    # 2. Título: curto o bastante para ler de relance, longo o bastante para dizer algo.
    a.alvo = "topo"
    if topo:
        titulo = topo.get("titulo", "")
        palavras = _palavras(titulo)
        if palavras < 3:
            a.falta(IMPORTANTE, "O título está curto demais", "Com menos de três palavras, o título não diz o que a pessoa ganha. Diga o resultado, não só o nome.", 10)
        elif palavras > 14 or len(titulo) > 90:
            a.falta(IMPORTANTE, "Encurte o título", f"O título tem {palavras} palavras. Até 12 se lê de relance; o resto vai para o subtítulo.", 10)
        else:
            a.certo(10, "O título tem um bom tamanho para ler de relance.")
        if topo.get("subtitulo"):
            a.certo(5, "O subtítulo completa o título.")
        else:
            a.falta(MELHORIA, "Escreva o subtítulo", "Uma ou duas frases dizendo o que a pessoa recebe e como. Ele segura quem ficou em dúvida no título.", 5, "subtitulo", "Escrever o subtítulo")

        # 3. Botão do topo.
        a.alvo = "topo"
        botao = (topo.get("botao") or "").strip()
        if not botao:
            a.falta(IMPORTANTE, "Ponha um botão no topo", "Quem já se convenceu no título precisa de um caminho direto para o formulário.", 15, "botao_topo", "Pôr o botão")
        else:
            a.certo(10, "O topo tem botão que leva ao formulário.")
            if botao.lower().rstrip("!.") in BOTOES_VAGOS:
                a.falta(MELHORIA, "Troque o texto do botão", f"\"{botao}\" não diz o que acontece. Use o que a pessoa ganha: \"{RECEITAS[objetivo]['botoes'][pagina.tom or Pagina.Tom.DIRETO]}\".", 5, "botao_topo", "Trocar o texto")
            else:
                a.certo(5, "O botão diz o que a pessoa ganha ao clicar.")

    # 4. Formulário.
    a.alvo = "formulario"
    sai_por_endereco = any(b.get("acao") == "endereco" and b.get("link") for b in figuras)
    if (formulario is None or not regras.tem(blocos, "formulario")) and sai_por_endereco:
        # Página que manda o visitante para outro lugar (WhatsApp, loja): pode ir ao ar sem formulário.
        a.falta(IMPORTANTE, "A página não capta contatos", "Sem formulário, quem clica vai para o endereço da imagem e o Prospecsell só conta as visitas: ninguém entra nos contatos. Se quiser os contatos, escolha o formulário e inclua o bloco dele.", 15)
    elif formulario is None:
        a.falta(IMPEDE, "Escolha o formulário", "Sem formulário a página não capta ninguém. Escolha um na edição da página.", 15)
    elif not regras.tem(blocos, "formulario"):
        a.falta(IMPEDE, "Inclua o bloco Formulário", "O formulário foi escolhido, mas não aparece na página. Inclua o bloco onde ele deve ficar.", 15, "incluir_formulario", "Incluir o formulário")
    else:
        a.certo(15, "O formulário está na página.")
        recomendado = 1 + len(RECEITAS[objetivo]["campos"])
        if formulario.quantos_campos > recomendado + 1:
            a.falta(
                IMPORTANTE,
                "Peça menos no formulário",
                f"O formulário pede {formulario.quantos_campos} campos. Para \"{Pagina.Objetivo(objetivo).label.lower()}\", "
                f"{recomendado} costumam bastar: cada campo a mais faz gente desistir. O resto dá para perguntar depois.",
                10,
            )
        else:
            a.certo(10, "O formulário pede pouco, na medida do que a página oferece.")
        if not formulario.texto_consentimento.strip():
            a.falta(IMPEDE, "Escreva o texto do consentimento", "A caixa de marcar precisa dizer o que a pessoa vai receber. Sem isso, o envio de e-mails fica sem base.")

    # 5. Benefícios.
    a.alvo = "beneficios"
    beneficios = [b for b in blocos if b.get("tipo") == "beneficios"]
    if de_imagens:
        pass  # já contado acima: a arte é que mostra os benefícios
    elif not beneficios:
        a.falta(IMPORTANTE, "Liste os benefícios", "Um bloco com 3 a 6 benefícios, cada um com um resultado concreto, responde \"o que eu ganho com isso?\".", 10, "incluir_beneficios", "Incluir o bloco")
    else:
        quantos = len(beneficios[0].get("itens") or [])
        if quantos < 3:
            a.falta(MELHORIA, "Complete os benefícios", f"Há {quantos}. Três é o mínimo para a lista ter peso.", 10)
        elif quantos > 6:
            a.falta(MELHORIA, "Enxugue os benefícios", f"Há {quantos}. Com mais de seis, ninguém lê todos: fique com os mais fortes.", 10)
        else:
            a.certo(10, "A lista de benefícios tem um bom tamanho.")

    # 6. Prova.
    a.alvo = "prova"
    if de_imagens:
        pass
    elif regras.tem(blocos, "prova") or regras.tem(blocos, "numeros"):
        a.certo(10, "A página mostra prova: depoimento ou números.")
    else:
        a.falta(MELHORIA, "Mostre uma prova", "Um depoimento de cliente (com autorização) ou números reais dão confiança a quem ainda não conhece a empresa.", 10, "incluir_prova", "Incluir o depoimento")

    # 7. Texto para o Google e para a aba do navegador.
    a.alvo = "pagina"
    titulo_ok = 30 <= len(pagina.titulo_busca or "") <= 60
    descricao_ok = 70 <= len(pagina.descricao_busca or "") <= 155
    if titulo_ok and descricao_ok:
        a.certo(5, "O título e a descrição para o Google estão no tamanho certo.")
    else:
        partes = []
        if not titulo_ok:
            partes.append(f"o título tem {len(pagina.titulo_busca or '')} letras (o ideal é de 30 a 60)")
        if not descricao_ok:
            partes.append(f"a descrição tem {len(pagina.descricao_busca or '')} letras (o ideal é de 70 a 155)")
        a.falta(MELHORIA, "Ajuste o texto para o Google", "Na edição da página, " + " e ".join(partes) + ". É o que aparece no resultado da busca e ao compartilhar o link.", 5, "texto_busca", "Escrever para mim")

    # 8. Leitura.
    a.alvo = ""
    longos = [t for t in regras.textos(blocos) if len(t) > 600]
    if longos:
        a.falta(MELHORIA, "Quebre os textos longos", "Há parágrafo com mais de 600 letras. No celular vira um muro: divida em parágrafos curtos ou em lista.", 5)
    else:
        a.certo(5, "Os textos são curtos e fáceis de ler no celular.")

    # Sem pontos: avisos que dependem do caso.
    if objetivo in (Pagina.Objetivo.DEMONSTRACAO, Pagina.Objetivo.ORCAMENTO) and not regras.tem(blocos, "perguntas"):
        a.falta(MELHORIA, "Responda as dúvidas comuns", "Quem vai pedir uma conversa ou um orçamento quer saber prazo, custo e o que acontece depois. Um bloco de perguntas frequentes resolve.", 0, "incluir_perguntas", "Incluir as perguntas")
    sem_descricao = sum(1 for b in blocos if (b.get("src") or b.get("imagem")) and not b.get("alt"))
    a.alvo = "imagens"
    if sem_descricao:
        quantas = "Uma imagem está" if sem_descricao == 1 else f"{sem_descricao} imagens estão"
        a.falta(
            IMPORTANTE if de_imagens else MELHORIA, "Descreva as imagens",
            f"{quantas} sem descrição. Imagem sem descrição não existe para quem usa leitor de tela nem para o Google"
            + (": numa página feita de imagens, a descrição é todo o texto que eles enxergam." if de_imagens else "."),
        )
    a.alvo = ""
    if peso_das_imagens and peso_das_imagens > PESO_MAXIMO:
        mega = f"{peso_das_imagens / 1024 / 1024:.1f}".replace(".", ",")
        a.falta(IMPORTANTE, "A página está pesada", f"As imagens somam {mega} MB. No celular, com sinal fraco, a página demora e a pessoa desiste: use menos imagens ou imagens com menos detalhe.")
    if not de_imagens and sum(1 for b in blocos if b.get("tipo") in ("topo", "chamada") and b.get("botao")) < 2 and len(blocos) >= 6:
        a.falta(MELHORIA, "Repita a chamada no fim", "A página é longa. Um bloco Chamada final evita que a pessoa precise rolar de volta para achar o botão.", 0, "incluir_chamada", "Incluir a chamada")
    exemplos = regras.exemplos(blocos)
    if exemplos:
        a.alvo = "exemplos"
        a.falta(IMPEDE, "Troque os textos de exemplo", f"Há {len(exemplos)} trecho(s) entre colchetes, deixados pelo assistente para você completar. O primeiro: {exemplos[0]}")
        a.alvo = ""
    if formulario is not None and objetivo == Pagina.Objetivo.MATERIAL and not formulario.sucesso_link and fluxo_da_etiqueta is False:
        etiqueta = formulario.etiqueta or "do formulário"
        a.falta(IMPORTANTE, "Diga como o material chega", f"Hoje ninguém recebe o que a página promete. Ponha o link do material no \"botão depois do envio\" do formulário, ou crie no Marketing um fluxo que comece pela etiqueta \"{etiqueta}\" e mande o link por e-mail.")

    # Escrita: o que tira a força do texto.
    escritos = list(regras.textos(blocos))
    gritos = [t for t in escritos if "!!" in t or (sum(c.isalpha() for c in t) >= 12 and sum(c.isupper() for c in t) > 0.7 * sum(c.isalpha() for c in t))]
    if gritos:
        a.falta(MELHORIA, "Tire as maiúsculas e as exclamações em excesso", f"Texto todo em maiúsculas ou com \"!!\" parece grito e passa menos confiança. Começa em: {gritos[0][:60]}")
    if topo:
        frase = f"{topo.get('titulo', '')} {topo.get('subtitulo', '')}".lower()
        vagas = [v for v in VAGAS if re.search(rf"(?<!\w){re.escape(v)}(?!\w)", frase)]
        if vagas:
            a.falta(MELHORIA, "Troque adjetivo por prova", f"No topo há \"{vagas[0]}\". Todo concorrente diz o mesmo: ponha no lugar um número, um prazo ou o resultado que o cliente tem.")
        if topo.get("titulo", "").lower().startswith(COMECOS_DA_EMPRESA):
            a.falta(MELHORIA, "Comece pelo visitante, não pela empresa", "O título fala da empresa. O visitante quer saber o que ele ganha: comece pelo resultado para ele.")
        chamada = next((b for b in blocos if b.get("tipo") == "chamada"), None)
        if chamada and topo.get("botao") and chamada.get("botao") and chamada["botao"].strip().lower() != topo["botao"].strip().lower():
            a.falta(MELHORIA, "Use o mesmo texto nos dois botões", f"O topo diz \"{topo['botao']}\" e a chamada final diz \"{chamada['botao']}\". Com dois textos, parece que são duas ações diferentes.", 0, "igualar_botoes", "Igualar")
    tudo = " ".join(escritos).lower()
    da_empresa = len(re.findall(r"(?<!\w)(?:nós|nosso|nossa|nossos|nossas|somos)(?!\w)", tudo))
    do_visitante = len(re.findall(r"(?<!\w)(?:você|vocês|seu|sua|seus|suas)(?!\w)", tudo))
    if da_empresa >= 3 and da_empresa > do_visitante:
        a.falta(MELHORIA, "Fale mais do visitante", f"A página diz \"nós\" e \"nosso\" {da_empresa} vezes, e \"você\" e \"seu\" {do_visitante}. Quem chega quer saber o que ganha: troque \"nós fazemos\" por \"você recebe\".")
    longas = [f for t in escritos for f in re.split(r"(?<=[.!?])\s+", t) if len(f.split()) > FRASE_LONGA]
    if longas:
        a.falta(MELHORIA, "Encurte as frases longas", f"Há frase com mais de {FRASE_LONGA} palavras. Quebre em duas: no celular, frase longa perde o leitor. Começa em: {longas[0][:60]}")
    for aviso in cores.avisos(pagina.cor, pagina.cor_botao):
        a.falta(IMPORTANTE, "Ajuste as cores", aviso)

    _pelos_numeros(a, pagina, numeros, media_da_conta)
    return a.pronto()


def _pelos_numeros(a, pagina, numeros, media_da_conta):
    """Os números da própria conta: valem para a página montada e para a enviada pronta."""
    a.alvo = ""
    if numeros and numeros.get("visitas", 0) >= MINIMO_DE_VISITAS:
        visitas, envios = numeros["visitas"], numeros.get("envios", 0)
        taxa = envios / visitas
        por_cem = f"{taxa * 100:.1f}".replace(".", ",")
        if media_da_conta and taxa < media_da_conta * 0.6:
            media = f"{media_da_conta * 100:.1f}".replace(".", ",")
            a.falta(IMPORTANTE, "Esta página converte menos que as outras", f"De cada 100 visitas, {por_cem} preenchem o formulário; nas outras páginas da conta a média é {media}. Compare o título e o tamanho do formulário com os da página que mais converte.")
        elif taxa < 0.02:
            a.falta(IMPORTANTE, "Poucas visitas viram envio", f"De cada 100 visitas, {por_cem} preenchem o formulário. Comece pelo título (a promessa está clara?) e depois corte campos do formulário.")
        else:
            a.certos.append(f"De cada 100 visitas, {por_cem} preenchem o formulário.")
    elif numeros is not None and pagina.situacao != Pagina.Situacao.RASCUNHO:
        a.certos.append(f"Ainda não há visitas suficientes para comparar (são {numeros.get('visitas', 0)}; a partir de {MINIMO_DE_VISITAS} o conselheiro usa os números).")


def analisar_enviada(pagina, numeros=None, media_da_conta=None, peso_das_imagens=None):
    """A nota da página enviada pronta. Aqui não há blocos: vale o que a leitura do arquivo achou."""
    from .enviada import ROTULOS, campos_da_pagina

    a = _Analise()
    notas = pagina.arquivo_notas or {}
    formulario = pagina.formulario
    formularios = notas.get("formularios") or []
    campos, _exigidos = campos_da_pagina(notas)
    nomes = lambda lista: ", ".join(ROTULOS.get(c, c).lower() for c in lista)  # noqa: E731

    if not pagina.html:
        a.falta(IMPEDE, "Envie o arquivo da página", "A página ainda não tem conteúdo. Em Editar, escolha o .html ou o .zip.")
        return a.pronto()

    if formularios:
        sem_email = [n for n, f in enumerate(formularios, 1) if "email" not in (f.get("campos") or [])]
        if sem_email:
            a.falta(IMPEDE, "O formulário da página não tem campo de e-mail", "O e-mail é o que identifica o contato. No arquivo, dê ao campo o nome \"email\" (ou o tipo e-mail) e envie de novo.")
        if formulario is None:
            a.falta(IMPEDE, "Escolha o formulário", "A página tem um formulário, mas não há para onde os envios irem. Em Editar, escolha o formulário que recebe.")
        else:
            falta = [c for c in (formulario.obrigatorios or []) if any(c not in (f.get("campos") or []) for f in formularios)]
            if falta:
                a.falta(IMPEDE, "O formulário exige um campo que a página não tem", f"\"{formulario.nome}\" não aceita o envio sem: {nomes(falta)}. Tire a exigência no formulário ou ponha o campo no arquivo.")
            if formulario.consentimento_obrigatorio and any("consentimento" not in (f.get("campos") or []) for f in formularios):
                a.falta(IMPEDE, "Falta a caixa de aceite", f"\"{formulario.nome}\" só aceita o envio com a caixa marcada, e a página não tem a caixa. Ponha no arquivo uma caixa de marcar com o nome \"aceite\", ou desmarque a exigência no formulário.")
            sobra = [c for c in campos if c not in ("email", "consentimento") and c not in (formulario.campos or [])]
            if sobra:
                a.falta(IMPORTANTE, "A página pede o que o formulário não guarda", f"A página tem os campos {nomes(sobra)}, mas \"{formulario.nome}\" não guarda esses dados. Marque-os no formulário para não perder o que a pessoa escreve.")
        if "consentimento" not in campos and not (formulario and formulario.consentimento_obrigatorio):
            a.falta(IMPORTANTE, "Ponha a caixa de aceite", "Sem a caixa de aceite, quem preenche chega como pedido, mas não entra nos contatos de marketing. No arquivo, é uma caixa de marcar com o nome \"aceite\".")
        if notas.get("nao_guardados"):
            a.falta(IMPORTANTE, "Há campos que não são guardados", "Não foram reconhecidos: " + ", ".join(notas["nao_guardados"][:8]) + ". O sistema guarda e-mail, nome, telefone, empresa, cargo, mensagem e a caixa de aceite.")
        if len(campos) - ("consentimento" in campos) > 4:
            a.falta(MELHORIA, "Peça menos no formulário", "Cada campo a mais tira envios. Para o primeiro contato, e-mail e nome costumam bastar.")
    elif notas.get("links_de_saida"):
        a.falta(IMPORTANTE, "A página não capta contatos", "Sem formulário, a página conta visitas, mas ninguém entra nos contatos: tudo depende de o visitante clicar num link.")
    else:
        a.falta(IMPEDE, "A página não leva a lugar nenhum", "Não há formulário nem link para outro endereço (WhatsApp, loja, agenda). Ponha um dos dois no arquivo.")

    titulo = notas.get("titulo") or ""
    if not titulo:
        a.falta(IMPORTANTE, "Dê um título à página", "O arquivo não tem a marca <title>. É o texto da aba do navegador e do resultado no Google.")
    elif not 30 <= len(titulo) <= 60:
        a.falta(MELHORIA, "Acerte o tamanho do título", f"O título do arquivo tem {len(titulo)} letras. Entre 30 e 60 ele aparece inteiro no Google.")
    if not notas.get("descricao"):
        a.falta(MELHORIA, "Escreva a descrição para o Google", "O arquivo não tem a descrição da página (meta description). Sem ela, o Google escolhe um trecho qualquer.")
    if not notas.get("h1"):
        a.falta(IMPORTANTE, "Falta o título principal", "A página não tem um título de primeiro nível (h1). É por ele que o Google e os leitores de tela entendem a promessa.")
    elif notas["h1"] > 1:
        a.falta(MELHORIA, "Deixe um só título principal", f"A página tem {notas['h1']} títulos de primeiro nível (h1). Com um só, a promessa fica clara.")
    if notas.get("sem_descricao"):
        n = notas["sem_descricao"]
        a.falta(IMPORTANTE if n == notas.get("imagens") else MELHORIA, "Descreva as imagens", f"{n} imagem(ns) sem descrição (alt). Quem não vê a imagem, e o Google, só têm esse texto.")
    if not notas.get("para_celular"):
        a.falta(IMPORTANTE, "Confira a página no celular", "O arquivo não dizia como se ajustar à tela do celular. O sistema acrescentou o ajuste básico, mas o desenho pode não se adaptar: veja a prévia em \"Celular\".")
    if notas.get("scripts"):
        a.falta(IMPORTANTE, "A página perdeu os scripts", "Por segurança, nenhum script de página enviada roda aqui. Confira na prévia se algo deixou de aparecer ou de se mexer; medição de outras ferramentas (pixel) não funciona.")
    if peso_das_imagens and peso_das_imagens > PESO_MAXIMO:
        megas = f"{peso_das_imagens / 1024 / 1024:.1f}".replace(".", ",")
        a.falta(IMPORTANTE, "A página está pesada", f"As imagens somam {megas} MB. No celular, cada segundo de espera perde visitantes: diminua ou tire imagens.")

    a.pontos = 100 - sum({IMPORTANTE: 10, MELHORIA: 4}.get(i["nivel"], 0) for i in a.itens)
    if not a.itens:
        a.certos.append("O arquivo veio com título, descrição, formulário reconhecido e imagens descritas.")
    _pelos_numeros(a, pagina, numeros, media_da_conta)
    return a.pronto()
