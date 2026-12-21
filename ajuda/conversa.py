"""O Tino respondendo por escrito: entende a pergunta e acha a resposta.

Sem serviço de fora e sem custo por pergunta: a resposta sai do que já está
escrito no manual (`conteudo.py`), nas perguntas frequentes, nos guias
(`guias.py`) e no mapa do sistema (`mapa.py`).

Como funciona, em quatro passos:

1. **Limpar**: tira acento, pontuação e as palavras que não ajudam a achar nada
   ("como", "eu", "para"). Guarda as palavras que sobraram.
2. **Traduzir**: a pessoa escreve "cliente" e o sistema chama de "empresa";
   escreve "oportunidade" e aqui é "negócio". O `SINONIMOS` faz essa ponte, nos
   dois sentidos.
3. **Pontuar**: cada candidato (tópico, pergunta frequente, guia, tela) ganha
   pontos por palavra encontrada, com peso maior no título do que no corpo.
   A intenção da frase inclina a balança: "como faço" puxa guia, "onde fica"
   puxa tela, "o que é" puxa tópico.
4. **Decidir**: acima do piso, responde. Abaixo, assume que não sabe e oferece
   o que chegou mais perto — e a pergunta fica registrada para o suporte.

Palavra nova que os clientes usarem entra no `SINONIMOS`. Assunto novo entra no
`conteudo.py`, e a resposta aparece aqui sozinha.
"""

import re
import unicodedata
from dataclasses import dataclass, field

from . import conteudo, guias, mapa

PISO = 2.0          # abaixo disto o Tino diz que não sabe
PISO_SEGURO = 4.5   # acima disto ele responde sem ressalva

PALAVRAS_VAZIAS = {
    "a", "ao", "aos", "as", "com", "como", "da", "das", "de", "dela", "dele", "deles", "do",
    "dos", "e", "ela", "ele", "eles", "em", "essa", "esse", "esta", "este", "eu", "faco",
    "fazer", "faz", "fica", "ficam", "foi", "gostaria", "isso", "la", "lugar", "me", "meu",
    "minha", "na", "nas", "no", "nos", "num", "numa", "o", "onde", "os", "ou", "para", "pela",
    "pelo", "por", "posso", "pra", "pro", "qual", "quais", "quando", "que", "quem", "se",
    "ser", "seu", "sua", "tem", "ter", "um", "uma", "voce", "vou", "e", "ai", "aqui", "ja",
    "funciona", "funcionam", "serve", "servem", "usar", "uso", "jeito", "forma", "melhor",
    "ajuda", "ajudar", "duvida", "socorro", "problema", "erro", "favor", "obrigado",
    "mais", "mas", "muito", "nao", "sim", "so", "tudo", "sobre", "preciso", "quero", "queria",
    "consigo", "conseguir", "dar", "deu", "tinha", "esta", "estou", "sei", "ver", "vejo",
}

# A palavra que a pessoa usa, e a que o sistema usa.
SINONIMOS = {
    "cliente": ("empresa",), "clientes": ("empresa",),
    "oportunidade": ("negocio",), "oportunidades": ("negocio",), "deal": ("negocio",),
    "venda": ("negocio",), "vendas": ("negocio",), "proposta": ("negocio",),
    "pipeline": ("funil",), "kanban": ("funil", "quadro"), "quadro": ("funil",),
    "fase": ("etapa",), "fases": ("etapa",), "coluna": ("etapa",), "colunas": ("etapa",),
    "ligacao": ("atividade",), "ligar": ("atividade",), "reuniao": ("atividade",),
    "compromisso": ("atividade",), "agenda": ("atividade",), "tarefa": ("atividade",),
    "followup": ("atividade",), "lembrete": ("atividade",),
    "contatos": ("contato",), "decisor": ("pessoa",),
    "mailing": ("contato", "marketing"), "campanha": ("email", "marketing"),
    "disparo": ("email",), "disparar": ("email", "enviar"), "newsletter": ("email",),
    "automacao": ("fluxo",), "automatico": ("fluxo",), "cadencia": ("fluxo",),
    "nutricao": ("fluxo",), "gatilho": ("fluxo",),
    "lp": ("pagina", "landing"), "landing": ("pagina",), "site": ("pagina",),
    "hotsite": ("pagina",), "captura": ("pagina", "formulario"),
    "usuario": ("equipe", "pessoa"), "usuarios": ("equipe",), "permissao": ("perfil", "equipe"),
    "acesso": ("perfil", "equipe"), "convidar": ("convite", "equipe"),
    "senha": ("senha", "entrar"), "logar": ("entrar",), "login": ("entrar",),
    "cnpj": ("cnpj", "empresa", "receita"), "receita": ("receita", "cnpj"),
    "lead": ("prospeccao", "contato", "empresa"), "leads": ("prospeccao", "contato", "empresa"),
    "layout": ("layout",), "molde": ("layout",), "moldura": ("layout",),
    "cabecalho": ("cabecalho", "menu"), "menu": ("cabecalho", "menu"), "topo": ("cabecalho",),
    "rodape": ("rodape",), "whatsapp": ("rodape", "contato"), "redes": ("rodape",),
    "ie": ("inscricao",), "inscricao": ("inscricao", "estadual"), "estadual": ("inscricao", "estadual"),
    "distribuir": ("distribuir", "carteira"), "repartir": ("distribuir", "carteira"),
    "dividir": ("distribuir", "carteira"), "carteira": ("carteira", "empresa"),
    "dono": ("responsavel",), "atribuir": ("distribuir", "responsavel"),
    "passar": ("distribuir", "responsavel"), "equipe": ("equipe", "vendedor"),
    "speedio": ("prospeccao",), "prospectar": ("prospeccao",),
    "relatorio": ("relatorio", "indicador"), "metrica": ("indicador",),
    "dashboard": ("inicio", "painel"), "home": ("inicio",),
    "parado": ("parado", "prazo"), "travado": ("parado",),
    "ganho": ("ganho", "fechar"), "fechado": ("ganho", "fechar"),
    "perdido": ("perdido", "motivo"), "perda": ("perdido", "motivo"),
    "previsao": ("previsao", "chance"), "probabilidade": ("chance",),
    "log": ("registro",), "auditoria": ("registro",), "historico": ("registro",),
    "planilha": ("importar", "exportar"), "csv": ("importar", "exportar"),
    "excel": ("importar", "exportar"), "backup": ("exportar",),
    "celular": ("celular",), "telefone": ("telefone",),
    "descadastro": ("descadastro", "sair"), "bounce": ("devolvido",),
    "duplicar": ("copiar",), "copia": ("copiar",),
    "abriu": ("abertura",), "abrir": ("abertura",), "abertos": ("abertura",),
    "clicou": ("clique",), "clicaram": ("clique",),
    "gestor": ("perfil",), "vendedor": ("perfil",), "administrador": ("perfil",),
    "financeiro": ("perfil",), "diferenca": ("perfil",),
    "tirar": ("descadastro", "remover"), "remover": ("remover", "excluir"),
    "sair": ("descadastro",), "descadastrar": ("descadastro",),
    "base": ("contato", "empresa"), "enviar": ("email", "enviar"),
    "crio": ("criar", "novo", "cadastrar"), "criar": ("criar", "novo", "cadastrar"),
    "cria": ("criar", "novo"), "cadastrar": ("cadastrar", "novo", "criar"),
    "adicionar": ("novo", "criar"), "incluir": ("novo", "criar"),
    "alteracao": ("registro",), "alteracoes": ("registro",), "mudanca": ("registro",),
    "mudancas": ("registro",), "publicada": ("publicar", "pagina"),
    "publicadas": ("publicar", "pagina"), "publicar": ("publicar", "pagina"),
    "noar": ("publicar",), "arrastar": ("funil", "etapa"),
    "etapa": ("etapa", "funil"), "chance": ("chance", "etapa"),
}

PERGUNTA_DE_COMO = ("como", "de que jeito", "qual o passo", "passo a passo", "tutorial",
                    "me ensina", "ensina", "mostra", "faco para", "fazer para")
PERGUNTA_DE_ONDE = ("onde", "em que tela", "que menu", "aonde", "encontro", "acho")
PERGUNTA_DE_O_QUE = ("o que e", "o que significa", "para que serve", "pra que serve",
                     "qual a diferenca", "por que", "porque")


def limpar(texto):
    cru = unicodedata.normalize("NFD", texto or "")
    sem = "".join(c for c in cru if unicodedata.category(c) != "Mn").casefold()
    sem = re.sub(r"\be[\s-]?mails?\b", "email", sem)
    return re.sub(r"[^a-z0-9\s]+", " ", sem)


def palavras(texto):
    """Os pares (termo a procurar, palavra que a pessoa escreveu).

    A origem é guardada porque a contagem de palavras distintas tem de ser da
    frase da pessoa: um sinônimo que o sistema acrescentou não é uma segunda
    palavra dela — senão "receita de bolo" vira a Receita Federal.
    """
    cruas = [p for p in limpar(texto).split() if len(p) > 2 and p not in PALAVRAS_VAZIAS]
    saida, vistos = [], set()
    for p in cruas:
        for termo in (p,) + SINONIMOS.get(p, ()):
            # O mesmo termo pode vir de duas palavras dela ("log" e "alterações"
            # viram "registro"): aí ele entra duas vezes, uma por origem, senão
            # a segunda palavra some da contagem.
            if (termo, p) not in vistos:
                vistos.add((termo, p))
                saida.append((termo, p))
    return saida


def intencao(pergunta):
    texto = limpar(pergunta)
    if any(texto.startswith(m) or f" {m}" in texto for m in PERGUNTA_DE_ONDE):
        return "onde"
    if any(m in texto for m in PERGUNTA_DE_O_QUE):
        return "o_que"
    if any(texto.startswith(m) or f" {m}" in texto for m in PERGUNTA_DE_COMO):
        return "como"
    return "solta"


def _pontos(termos, campos):
    """Devolve (pontos, quantas palavras diferentes bateram).

    A contagem importa: uma palavra sozinha batendo forte é quase sempre
    coincidência — "receita de bolo" não é a Receita Federal.
    """
    total = 0.0
    bateram = set()
    for texto, peso in campos:
        alvo = limpar(texto)
        for termo, origem in termos:
            if re.search(rf"\b{re.escape(termo)}", alvo):
                total += peso
                bateram.add(origem)
    return total, len(bateram)


def _no_titulo(termos, titulo):
    """A palavra que a pessoa escreveu aparece no nome do que foi encontrado?

    Só vale a palavra dela: um sinônimo acertando o nome não prova nada, e era
    por aí que "receita de bolo" chegava no cadastro pelo CNPJ.
    """
    dela = [(termo, origem) for termo, origem in termos if termo == origem]
    return _pontos(dela, [(titulo, 1.0)])[1] > 0


@dataclass
class Achado:
    tipo: str          # topico, pergunta, guia, tela
    pontos: float
    titulo: str
    texto: str
    passos: tuple = ()
    guia: str = ""
    rota: str = ""
    caminho: str = ""
    distintas: int = 0
    rotas: tuple = ()
    no_titulo: bool = False


@dataclass
class Resposta:
    pergunta: str
    achou: bool
    titulo: str = ""
    texto: str = ""
    passos: tuple = ()
    guia: str = ""
    guia_titulo: str = ""
    rota: str = ""
    caminho: str = ""
    tipo: str = ""
    pontos: float = 0.0
    certo: bool = False
    relacionados: list = field(default_factory=list)


def _candidatos(termos, perfil, modo):
    peso_guia = 2.2 if modo == "como" else 1.0
    peso_tela = {"onde": 1.8, "como": 0.95, "o_que": 0.9}.get(modo, 1.0)
    peso_topico = 1.5 if modo == "o_que" else (1.15 if modo == "como" else 1.0)
    achados = []

    for secao, topicos in conteudo.secoes_para(perfil):
        for t in topicos:
            pontos, quantas = _pontos(termos, [(t.titulo, 3.0), (t.resumo, 1.6),
                                               (" ".join(t.passos), 0.9), (secao.nome, 0.6)])
            if pontos:
                achados.append(Achado("topico", pontos * peso_topico, t.titulo, t.resumo,
                                      t.passos, rota=t.rotas[0] if t.rotas else "",
                                      distintas=quantas, rotas=t.rotas,
                                      no_titulo=_no_titulo(termos, t.titulo)))

    for p in conteudo.perguntas_para(perfil):
        pontos, quantas = _pontos(termos, [(p.pergunta, 3.0), (p.resposta, 1.4)])
        if pontos:
            achados.append(Achado("pergunta", pontos * 1.2, p.pergunta, p.resposta,
                                  distintas=quantas, no_titulo=_no_titulo(termos, p.pergunta)))

    for g in guias.guias_para(perfil):
        pontos, quantas = _pontos(termos, [(g.titulo, 3.0), (g.resumo, 1.6), (g.grupo, 0.8),
                                           (" ".join(p.titulo + " " + p.texto for p in g.passos), 0.5)])
        if pontos:
            achados.append(Achado("guia", pontos * peso_guia, g.titulo, g.resumo,
                                  guia=g.id, rota=g.pagina, distintas=quantas,
                                  no_titulo=_no_titulo(termos, g.titulo)))

    for tl in mapa.telas_para(perfil):
        pontos, quantas = _pontos(termos, [(tl.nome, 2.6), (tl.faz, 1.2), (" ".join(tl.termos), 2.2),
                                           (" ".join(tl.acoes), 1.0), (tl.caminho, 0.8)])
        if pontos:
            achados.append(Achado("tela", pontos * peso_tela, tl.nome, tl.faz,
                                  rota=tl.rota, caminho=tl.caminho, distintas=quantas,
                                  no_titulo=_no_titulo(termos, tl.nome)))

    # Uma palavra só batendo não sustenta resposta, salvo pergunta de uma palavra.
    origens = {origem for _, origem in termos}
    minimo = 1 if len(origens) == 1 else 2
    firmes = [a for a in achados if a.distintas >= minimo]
    if not firmes:
        # Nenhum bateu em duas palavras. Uma palavra só ainda vale quando a
        # batida é forte — "páginas publicadas" encontra a tela Páginas —,
        # mas aí o piso sobe bastante, para não voltar o caso do bolo.
        firmes = [a for a in achados
                  if a.no_titulo and a.pontos >= PISO * 2.5]
    firmes.sort(key=lambda a: (-a.pontos, a.titulo))
    return firmes


def _guia_para(achado, termos, perfil):
    """O passo a passo que combina com a resposta, se houver.

    Só vale quando o guia bate com a pergunta por si: estar na mesma tela
    ajuda, mas não basta, senão "importar contatos" sugeria "disparar e-mail".
    """
    if achado.tipo == "guia":
        return achado.guia
    rotas = set(achado.rotas) | ({achado.rota} if achado.rota else set())
    melhor, nota = "", 0.0
    for g in guias.guias_para(perfil):
        pontos, quantas = _pontos(termos, [(g.titulo, 3.0), (g.resumo, 1.5)])
        if quantas < 2:
            continue
        if g.pagina in rotas:
            pontos += 2.0
        if pontos > nota:
            melhor, nota = g.id, pontos
    if nota >= 4.5:
        return melhor
    # Nenhum guia bateu pelas palavras. Se a tela da resposta é o começo de um
    # guia só, ele serve: a pessoa vai para lá de qualquer jeito.
    daqui = [g.id for g in guias.guias_para(perfil) if g.pagina in rotas]
    return daqui[0] if len(daqui) == 1 else ""


def responder(pergunta, perfil):
    termos = palavras(pergunta)
    if not termos:
        return Resposta(pergunta, False)

    modo = intencao(pergunta)
    achados = _candidatos(termos, perfil, modo)
    if not achados or achados[0].pontos < PISO:
        perto = [{"titulo": a.titulo, "tipo": a.tipo, "rota": a.rota, "guia": a.guia}
                 for a in achados[:3]]
        return Resposta(pergunta, False, relacionados=perto)

    melhor = achados[0]
    ident = _guia_para(melhor, termos, perfil)
    g = guias.guia(ident, perfil) if ident else None
    tela = mapa.tela(melhor.rota) if melhor.rota else None

    passos = tuple(melhor.passos)
    if not passos and melhor.tipo == "guia" and g is not None:
        # O guia já é o passo a passo: mostrar escrito vale mesmo para quem
        # não vai querer fazer junto.
        passos = tuple(f"**{p.titulo}**: {p.texto}" for p in g.passos)

    return Resposta(
        pergunta=pergunta,
        achou=True,
        titulo=melhor.titulo,
        texto=melhor.texto,
        passos=passos,
        guia=ident,
        guia_titulo=g.titulo if g else "",
        rota=melhor.rota,
        caminho=melhor.caminho or (tela.caminho if tela else ""),
        tipo=melhor.tipo,
        pontos=round(melhor.pontos, 2),
        certo=melhor.pontos >= PISO_SEGURO,
        relacionados=[{"titulo": a.titulo, "tipo": a.tipo, "rota": a.rota, "guia": a.guia}
                      for a in achados[1:4]],
    )


def em_voz(resposta):
    """O mesmo conteúdo, corrido, para o Tino ler em voz alta."""
    if not resposta.achou:
        return "Essa eu não sei responder ainda."
    partes = [resposta.titulo + ".", resposta.texto]
    if resposta.caminho:
        partes.append(f"Fica em {resposta.caminho}.")
    for i, passo in enumerate(resposta.passos, 1):
        partes.append(f"{i}. {passo.replace('**', '')}")
    if resposta.guia_titulo:
        partes.append("Se quiser, eu faço junto com você.")
    return " ".join(partes)
