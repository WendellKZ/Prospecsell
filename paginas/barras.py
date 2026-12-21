"""Cabeçalho e rodapé da landing page: como os links e os contatos são lidos e mostrados.

Os dois são escritos em texto, uma linha por link, no formato "Rótulo | destino". O destino é
um endereço https:// ou uma âncora de seção da própria página (ver ancoras.py). Guardar texto,
e não JSON, deixa o campo editável sem JavaScript e fácil de conferir.
"""

import re

from django.core.exceptions import ValidationError

LINKS_DO_CABECALHO = 4
LINKS_DO_RODAPE = 6

REDES = (
    ("instagram", "Instagram", "instagram.com"),
    ("linkedin", "LinkedIn", "linkedin.com"),
    ("facebook", "Facebook", "facebook.com"),
    ("youtube", "YouTube", "youtube.com"),
)


def ler_links(texto, maximo, ancoras=()):
    """As linhas viram [{"rotulo", "destino", "fora"}]. Levanta ValidationError no que não serve."""
    linhas = [linha.strip() for linha in (texto or "").splitlines() if linha.strip()]
    if len(linhas) > maximo:
        raise ValidationError(f"No máximo {maximo} links.")
    links = []
    for linha in linhas:
        rotulo, _, destino = linha.partition("|")
        rotulo, destino = rotulo.strip()[:40], destino.strip()
        if not rotulo or not destino:
            raise ValidationError(f'Escreva "Rótulo | destino" em cada linha. Esta não tem as duas partes: "{linha[:40]}".')
        if destino.startswith("#"):
            if ancoras and destino[1:] not in ancoras:
                raise ValidationError(f'A página não tem a seção "{destino}". Veja a lista ao lado do campo.')
        elif not destino.startswith("https://"):
            raise ValidationError(f'O destino "{destino[:40]}" precisa começar com https:// ou com # de uma seção da página.')
        links.append({"rotulo": rotulo, "destino": destino[:200], "fora": not destino.startswith("#")})
    return links


def bonito(numero):
    """O número como se lê: (11) 99999-0000. O que não for telefone volta como veio."""
    d = re.sub(r"\D", "", numero or "")
    if d.startswith("0"):  # 0800 e parentes não têm DDD: ficam como a pessoa escreveu
        return (numero or "").strip()
    if len(d) == 11:
        return f"({d[:2]}) {d[2:7]}-{d[7:]}"
    if len(d) == 10:
        return f"({d[:2]}) {d[2:6]}-{d[6:]}"
    return (numero or "").strip()


def whatsapp(numero):
    """O número vira o link do WhatsApp. Sem número, devolve vazio."""
    digitos = re.sub(r"\D", "", numero or "")
    if len(digitos) < 10:
        return ""
    if not digitos.startswith("55") and len(digitos) <= 11:
        digitos = "55" + digitos
    return "https://wa.me/" + digitos[:15]


def telefone_link(numero):
    digitos = re.sub(r"\D", "", numero or "")
    return "tel:+55" + digitos if 10 <= len(digitos) <= 11 else (f"tel:+{digitos}" if digitos else "")


def do_cabecalho(pagina, ancoras=()):
    """O que o template precisa para desenhar a barra do topo. None quando está desligada."""
    if not pagina.cabecalho:
        return None
    try:
        links = ler_links(pagina.cabecalho_links, LINKS_DO_CABECALHO, ancoras)
    except ValidationError:  # página gravada antes de uma seção sair: o link some, a barra fica
        links = [x for x in ler_links_tolerante(pagina.cabecalho_links, ancoras)]
    return {"logo": pagina.cabecalho_logo, "links": links, "botao": pagina.cabecalho_botao.strip()}


def ler_links_tolerante(texto, ancoras=()):
    """Na hora de mostrar, linha ruim é linha ignorada: a página no ar não quebra por isso."""
    for linha in (texto or "").splitlines():
        try:
            yield from ler_links(linha, 1, ancoras)
        except ValidationError:
            continue


def do_rodape(pagina, ancoras=()):
    """Os contatos e os links do rodapé, já prontos. None quando está desligado."""
    if not pagina.rodape:
        return None
    redes = [
        {"chave": chave, "nome": nome, "url": getattr(pagina, f"rodape_{chave}")}
        for chave, nome, _ in REDES
        if getattr(pagina, f"rodape_{chave}")
    ]
    try:
        links = ler_links(pagina.rodape_links, LINKS_DO_RODAPE, ancoras)
    except ValidationError:
        links = list(ler_links_tolerante(pagina.rodape_links, ancoras))
    return {
        "texto": pagina.rodape_texto.strip(),
        "telefone": bonito(pagina.rodape_telefone),
        "telefone_link": telefone_link(pagina.rodape_telefone),
        "whatsapp": bonito(pagina.rodape_whatsapp),
        "whatsapp_link": whatsapp(pagina.rodape_whatsapp),
        "email": pagina.rodape_email.strip(),
        "endereco": pagina.rodape_endereco.strip(),
        "links": links,
        "redes": redes,
        "privacidade": pagina.rodape_privacidade.strip(),
    }
