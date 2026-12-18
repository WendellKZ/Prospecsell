"""Página pronta, enviada em arquivo: um .html, ou um .zip com o .html, as imagens e o estilo.

O arquivo nunca é servido como chegou. Ele é lido e reescrito, guardando só o que está na
lista de permitidos:

- script, quadro embutido, vídeo, objeto e tudo que roda ou carrega programa: fora;
- atributo de evento (onclick e companhia), endereço "javascript:", redirecionamento: fora;
- imagem do .zip: vai para a biblioteca da conta (tratada como qualquer outra) e o HTML
  passa a apontar para lá; imagem de outro site só entra por https;
- formulário: o destino passa a ser o Prospecsell, e os campos são reconhecidos pelo nome
  (e-mail, nome, telefone, empresa, cargo, mensagem e a caixa de aceite). O que não é
  reconhecido deixa de ser enviado, e a pessoa é avisada.

Quem segura a página no navegador é a política de conteúdo (paginas/politica.py), que
proíbe qualquer script mesmo que algo escape daqui. Esta limpeza é a primeira camada.
"""

import html as _html
import io
import posixpath
import re
import unicodedata
import zipfile
from collections import Counter
from html.parser import HTMLParser
from urllib.parse import unquote

from django.core.exceptions import ValidationError

from . import imagens
from .models import CAMPOS

MAXIMO_DO_ENVIO = 15 * 1024 * 1024
MAXIMO_ABERTO = 40 * 1024 * 1024   # soma do que sai de dentro do .zip
MAXIMO_DE_ARQUIVOS = 120
MAXIMO_DO_HTML = 1024 * 1024
MAXIMO_DO_ESTILO = 512 * 1024
MAXIMO_EMBUTIDA = 400_000            # imagem escrita dentro do próprio HTML (data:)

# Marcas que ficam no HTML guardado e são trocadas na hora de mostrar (ver montar).
MARCA_CAMPOS = "<!--ps:campos-->"
MARCA_AVISO = "<!--ps:aviso-->"
MARCA_ENVIAR = "[[ps-enviar]]"

DE_IMAGEM = (".png", ".jpg", ".jpeg", ".webp")
DE_ESTILO = (".css",)

# Somem com tudo o que têm dentro.
FORA_COM_CONTEUDO = {
    "script", "noscript", "iframe", "object", "applet", "template", "audio", "video", "canvas",
    "frameset", "noframes", "noembed", "math", "foreignobject", "dialog", "portal", "slot",
}
# Somem sozinhos (não têm fechamento).
FORA_VAZIOS = {"embed", "frame", "base", "param", "track", "source", "basefont", "bgsound", "keygen"}
VAZIOS = {"br", "hr", "img", "input", "meta", "link", "col", "wbr"}
PERMITIDAS = {
    "a", "abbr", "address", "article", "aside", "b", "bdi", "bdo", "blockquote", "br", "button", "caption",
    "center", "cite", "code", "col", "colgroup", "dd", "del", "details", "dfn", "div", "dl", "dt", "em",
    "fieldset", "figcaption", "figure", "font", "footer", "form", "h1", "h2", "h3", "h4", "h5", "h6",
    "header", "hgroup", "hr", "i", "img", "input", "ins", "kbd", "label", "legend", "li", "main", "mark",
    "nav", "ol", "optgroup", "option", "p", "picture", "pre", "q", "s", "samp", "section", "select", "small",
    "span", "strong", "sub", "summary", "sup", "table", "tbody", "td", "textarea", "tfoot", "th", "thead",
    "time", "tr", "u", "ul", "var", "wbr",
}
DE_DESENHO = {
    "svg", "g", "path", "circle", "rect", "line", "polyline", "polygon", "ellipse", "defs", "lineargradient",
    "radialgradient", "stop", "title", "desc", "use", "clippath", "mask", "text", "tspan", "symbol", "pattern",
}
ATRIBUTOS = {
    "class", "id", "style", "title", "lang", "dir", "role", "hidden", "width", "height", "align", "valign",
    "colspan", "rowspan", "span", "scope", "headers", "alt", "loading", "decoding", "open", "start", "reversed",
    "datetime", "type", "name", "value", "placeholder", "required", "checked", "selected", "disabled",
    "readonly", "maxlength", "minlength", "min", "max", "step", "pattern", "for", "autocomplete", "inputmode",
    "rows", "cols", "label", "border", "cellpadding", "cellspacing", "bgcolor", "color", "size", "face",
}
TIPOS_DE_ENTRADA = {
    "text", "email", "tel", "number", "checkbox", "radio", "submit", "button", "reset", "url", "date", "search",
}
DA_CABECA = {"description", "viewport", "theme-color", "robots", "author", "keywords"}

# Como cada campo costuma ser chamado no HTML dos outros. A ordem importa: "company_name" tem
# "name", mas é a empresa.
PISTAS = [
    ("email", ("email", "mail")),
    ("telefone", ("telefone", "phone", "fone", "whats", "celular", "mobile", "tel")),
    ("empresa", ("empresa", "company", "organiza", "companhia", "negocio")),
    ("cargo", ("cargo", "jobtitle", "job", "funcao", "role", "position", "profissao")),
    ("mensagem", ("mensagem", "message", "msg", "coment", "comment", "observ", "duvida", "descricao", "assunto")),
    ("nome", ("nome", "name")),
]
DE_ACEITE = ("consent", "aceit", "lgpd", "optin", "newsletter", "privacidade", "privacy", "termo", "terms", "agree", "concordo", "autoriz")
ROTULOS = {"email": "E-mail", **CAMPOS, "consentimento": "Caixa de aceite"}


PERIGO_NO_ESTILO = re.compile(r"expression\s*\(|javascript\s*:|vbscript\s*:|-moz-binding|behavior\s*:", re.I)


def _simples(texto):
    sem_acento = unicodedata.normalize("NFKD", str(texto or "")).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]", "", sem_acento.lower())


def _texto(dados):
    for codificacao in ("utf-8-sig", "cp1252"):
        try:
            return dados.decode(codificacao)
        except UnicodeDecodeError:
            continue
    return dados.decode("utf-8", "replace")


# --- ler o arquivo -----------------------------------------------------------------------


def ler(arquivo):
    """Devolve (html, anexos, pasta): o texto do .html, os outros arquivos do .zip e a pasta do .html."""
    if arquivo is None:
        raise ValidationError("Escolha o arquivo da página.")
    if arquivo.size > MAXIMO_DO_ENVIO:
        raise ValidationError("O arquivo passa de 15 MB. Envie um menor.")
    nome = (arquivo.name or "").lower()
    dados = arquivo.read()
    if nome.endswith(".zip") or dados[:4] == b"PK\x03\x04":
        return _ler_zip(dados)
    if not nome.endswith((".html", ".htm")):
        raise ValidationError("Envie um arquivo .html, ou um .zip com o .html e as imagens.")
    if len(dados) > MAXIMO_DO_HTML:
        raise ValidationError("O .html passa de 1 MB. Tire as imagens de dentro dele e envie-as junto, num .zip.")
    return _texto(dados), {}, ""


def _ler_zip(dados):
    try:
        pacote = zipfile.ZipFile(io.BytesIO(dados))
    except zipfile.BadZipFile:
        raise ValidationError("O .zip não abre. Compacte a pasta de novo e envie.")
    entradas = []
    for info in pacote.infolist():
        caminho = posixpath.normpath(info.filename.replace("\\", "/"))
        partes = caminho.split("/")
        if info.is_dir() or caminho.startswith(("/", "..")) or partes[0] == "__MACOSX" or partes[-1].startswith("."):
            continue
        entradas.append((caminho, info))
    if len(entradas) > MAXIMO_DE_ARQUIVOS:
        raise ValidationError(f"O .zip tem mais de {MAXIMO_DE_ARQUIVOS} arquivos. Envie só o .html, o estilo e as imagens da página.")
    if sum(info.file_size for _c, info in entradas) > MAXIMO_ABERTO:
        raise ValidationError("O conteúdo do .zip passa de 40 MB. Diminua as imagens e envie de novo.")
    paginas = sorted((c for c, _i in entradas if c.lower().endswith((".html", ".htm"))), key=lambda c: (c.count("/"), c))
    if not paginas:
        raise ValidationError("O .zip não tem nenhum arquivo .html.")
    iniciais = [c for c in paginas if posixpath.basename(c).lower() in ("index.html", "index.htm")]
    if not iniciais and len(paginas) > 1:
        raise ValidationError("O .zip tem mais de um .html e nenhum se chama index.html. Deixe só a página, ou dê esse nome a ela.")
    escolhida = (iniciais or paginas)[0]
    anexos, html, aberto = {}, "", 0
    for caminho, info in entradas:
        if caminho != escolhida and not caminho.lower().endswith(DE_IMAGEM + DE_ESTILO):
            anexos[caminho] = None  # veio, mas não é usado: script, fonte, desenho em .svg...
            continue
        with pacote.open(info) as aberta:
            conteudo = aberta.read(MAXIMO_ABERTO - aberto + 1)
        aberto += len(conteudo)
        if aberto > MAXIMO_ABERTO:
            raise ValidationError("O conteúdo do .zip passa de 40 MB. Diminua as imagens e envie de novo.")
        if caminho == escolhida:
            if len(conteudo) > MAXIMO_DO_HTML:
                raise ValidationError("O .html passa de 1 MB. Tire as imagens de dentro dele e deixe-as como arquivos no .zip.")
            html = _texto(conteudo)
        else:
            anexos[caminho] = conteudo
    return html, anexos, posixpath.dirname(escolhida)


# --- limpar ------------------------------------------------------------------------------


class _Limpador(HTMLParser):
    """Lê o HTML e escreve de novo só o que é permitido."""

    def __init__(self, anexos, pasta, guardar_imagem):
        super().__init__(convert_charrefs=True)
        self.anexos = anexos
        self.sem_caixa = {c.lower(): c for c in anexos}
        self.pasta = pasta
        self.guardar_imagem = guardar_imagem
        self.guardadas = {}
        self.cabeca, self.corpo = [], []
        self.na_cabeca = False
        self.pulando, self.fundo = None, 0
        self.desenho = 0
        self.em_titulo, self.em_estilo = False, None
        self.titulo = ""
        self.lang = "pt-BR"
        self.do_corpo = ""
        self.form = None
        self.formularios = []
        self.contagem = Counter()
        self.nao_guardados, self.faltando, self.recusadas = [], [], []
        self.tem_viewport = False
        self.descricao = ""

    # -- endereços --

    def _local(self, valor, pasta):
        """O caminho, dentro do .zip, de um endereço relativo. None se não veio."""
        limpo = unquote(valor.split("#")[0].split("?")[0]).replace("\\", "/")
        if not limpo or re.match(r"^[a-z][a-z0-9+.-]*:", limpo, re.I):
            return None
        caminho = posixpath.normpath(posixpath.join("" if limpo.startswith("/") else pasta, limpo.lstrip("/")))
        return self.sem_caixa.get(caminho.lower())

    def _imagem(self, valor, pasta):
        """O endereço que a imagem passa a ter. Vazio quando não pode ser usada."""
        valor = (valor or "").strip()
        if not valor:
            return ""
        if valor.startswith("data:"):
            if re.match(r"^data:image/(png|jpe?g|gif|webp);base64,[A-Za-z0-9+/=\s]+$", valor) and len(valor) <= MAXIMO_EMBUTIDA:
                return re.sub(r"\s+", "", valor)
            self.contagem["embutidas"] += 1
            return ""
        if valor.startswith("//"):
            return "https:" + valor
        if valor.lower().startswith("https://"):
            return valor
        if re.match(r"^[a-z][a-z0-9+.-]*:", valor, re.I):
            self.contagem["imagens_sem_https"] += 1
            return ""
        caminho = self._local(valor, pasta)
        nome = posixpath.basename(valor.split("?")[0]) or valor
        if caminho is not None and not caminho.lower().endswith(DE_IMAGEM):
            recusa = f"{nome}: formato não aceito (use JPG, PNG ou WebP)"
            if recusa not in self.recusadas:
                self.recusadas.append(recusa)
            return ""
        if caminho is None or self.anexos.get(caminho) is None:
            if nome not in self.faltando:
                self.faltando.append(nome)
            return ""
        if caminho not in self.guardadas:
            try:
                self.guardadas[caminho] = self.guardar_imagem(caminho, self.anexos[caminho])
            except ValidationError as erro:
                self.guardadas[caminho] = ""
                self.recusadas.append(f"{posixpath.basename(caminho)}: {' '.join(erro.messages)}")
        return self.guardadas[caminho]

    def _link(self, valor):
        valor = (valor or "").strip()
        if valor.startswith("#"):
            return valor
        if valor.startswith("//"):
            return "https:" + valor
        if re.match(r"^(https?://|mailto:|tel:)", valor, re.I):
            return valor
        self.contagem["links"] += 1
        return None

    # -- estilo --

    def _estilo(self, texto, pasta):
        texto = re.sub(r"/\*.*?\*/", "", texto or "", flags=re.S)
        # Nada aqui dentro pode fechar o <style> nem abrir um comentário de HTML.
        texto = texto.replace("<", r"\3c ").replace("-->", "")

        def importar(achado):
            endereco = achado.group(1)
            if endereco.lower().startswith("https://"):
                return achado.group(0)
            self.contagem["estilos_de_fora"] += 1
            return ""

        def endereco(achado):
            valor = achado.group(2).strip()
            baixo = valor.lower()
            if baixo.startswith(("https://", "#")) or re.match(r"^data:(image/(png|jpe?g|gif|webp|svg\+xml)|font/|application/(x-)?font)", baixo):
                return f'url("{valor.replace(chr(34), "")}")'
            if valor.startswith("//"):
                return f'url("https:{valor}")'
            caminho = self._local(valor, pasta)
            if caminho and caminho.lower().endswith(DE_IMAGEM):
                return f'url("{self._imagem(valor, pasta)}")'
            if valor and not re.match(r"^[a-z][a-z0-9+.-]*:", valor, re.I):
                self.contagem["arquivos_do_estilo"] += 1
            return 'url("")'

        texto = re.sub(r"@import\s+(?:url\(\s*)?['\"]?([^'\")\s;]+)['\"]?\s*\)?[^;]*;?", importar, texto, flags=re.I)
        texto = re.sub(r"url\(\s*(['\"]?)(.*?)\1\s*\)", endereco, texto, flags=re.I | re.S)
        return PERIGO_NO_ESTILO.sub("", texto)

    # -- atributos --

    def _atributos(self, tag, attrs):
        limpos = {}
        for nome, valor in attrs:
            nome = (nome or "").lower()
            valor = "" if valor is None else valor
            if nome.startswith("on") or not re.match(r"^[a-z][a-z0-9:_-]*$", nome):
                self.contagem["eventos"] += nome.startswith("on")
                continue
            if nome == "style":
                # Estilo embutido com truque de script sai inteiro: não vale a pena consertar.
                if not PERIGO_NO_ESTILO.search(valor):
                    limpos[nome] = self._estilo(valor, self.pasta)
            elif self.desenho:
                if nome in ("href", "xlink:href"):
                    if valor.startswith("#"):
                        limpos[nome] = valor
                elif nome not in ("src", "action", "formaction"):
                    limpos[nome] = valor
            elif nome in ATRIBUTOS or nome.startswith(("aria-", "data-")):
                limpos[nome] = valor
            elif nome == "href" and tag == "a":
                link = self._link(valor)
                if link is not None:
                    limpos[nome] = link
            elif nome == "target" and tag == "a" and valor.lower() == "_blank":
                limpos["target"] = "_blank"
                limpos["rel"] = "noopener"
            elif nome == "src" and tag == "img":
                limpos[nome] = self._imagem(valor, self.pasta)
        return limpos

    def _escrever(self, tag, limpos, onde=None):
        partes = [tag]
        for nome, valor in limpos.items():
            sozinho = valor == "" and nome not in ("alt", "value", "content", "href", "action")
            partes.append(nome if sozinho else f'{nome}="{_html.escape(valor, quote=True)}"')
        (self.corpo if onde is None else onde).append("<" + " ".join(partes) + ">")

    # -- campos do formulário --

    def _reconhecer(self, tag, limpos):
        tipo = limpos.get("type", "text").lower() if tag == "input" else tag
        pista = _simples(limpos.get("name") or limpos.get("id") or "")
        if tipo == "checkbox":
            return "consentimento" if any(p in pista for p in DE_ACEITE) else None
        if tipo == "email":
            return "email"
        for campo, pistas in PISTAS:
            if any(p in pista for p in pistas):
                return campo
        if tipo == "tel":
            return "telefone"
        if tag == "textarea":
            return "mensagem"
        return None

    def _campo(self, tag, limpos):
        """Acerta o campo para o envio chegar ao Prospecsell. False tira o campo da página."""
        if tag == "input":
            tipo = limpos.get("type", "text").lower()
            if tipo == "hidden":
                return False  # os campos escondidos de quem fez a página não vão para lugar nenhum
            if tipo in ("file", "password"):
                self.contagem["campos_proibidos"] += 1
                return False
            if tipo == "image":
                tipo = "submit"
            elif tipo not in TIPOS_DE_ENTRADA:
                tipo = "text"
            limpos["type"] = tipo
            if tipo in ("submit", "button", "reset"):
                limpos.pop("name", None)
                return True
        if tag == "button":
            limpos.pop("name", None)
            if limpos.get("type", "").lower() not in ("submit", "button", "reset"):
                limpos["type"] = "submit"
            return True
        original = limpos.get("name") or limpos.get("id") or tag
        if self.form is None:
            limpos.pop("name", None)
            return True
        campo = self._reconhecer(tag, limpos)
        if campo is None or (campo in self.form["campos"] and limpos.get("type", "").lower() != "radio"):
            limpos.pop("name", None)
            if original not in self.nao_guardados:
                self.nao_guardados.append(original[:40])
            return True
        limpos["name"] = campo
        if campo == "email" and tag == "input":
            limpos["type"] = "email"
        if campo == "consentimento":
            limpos.pop("value", None)
        if campo not in self.form["campos"]:
            self.form["campos"].append(campo)
        if "required" in limpos and campo not in self.form["exigidos"]:
            self.form["exigidos"].append(campo)
        return True

    # -- leitura --

    def handle_starttag(self, tag, attrs):
        if self.pulando:
            self.fundo += tag == self.pulando
            return
        if tag in FORA_COM_CONTEUDO:
            self.pulando, self.fundo = tag, 1
            self.contagem[tag] += 1
            return
        if tag in FORA_VAZIOS:
            self.contagem[tag] += tag in ("embed", "frame")
            return
        d = {(n or "").lower(): (v or "") for n, v in attrs}
        if tag == "html":
            self.lang = re.sub(r"[^A-Za-z0-9-]", "", d.get("lang", ""))[:12] or self.lang
            return
        if tag == "head":
            self.na_cabeca = True
            return
        if tag == "body":
            self.na_cabeca = False
            limpos = self._atributos("body", [(n, v) for n, v in attrs if (n or "").lower() in ("class", "id", "style")])
            self.do_corpo = "".join(f' {n}="{_html.escape(v, quote=True)}"' for n, v in limpos.items())
            return
        if tag == "title" and not self.desenho:
            self.em_titulo = True
            return
        if tag == "meta":
            nome = d.get("name", "").lower()
            propriedade = d.get("property", "").lower()
            if d.get("http-equiv", "").lower() == "refresh":
                self.contagem["redirecionamento"] += 1
            elif nome in DA_CABECA or nome.startswith("twitter:"):
                if nome == "viewport":
                    self.tem_viewport = True
                    return  # a nossa entra sempre, no começo
                if nome == "description":
                    self.descricao = " ".join(d.get("content", "").split())[:300]
                self._escrever("meta", {"name": nome, "content": d.get("content", "")}, self.cabeca)
            elif propriedade.startswith("og:"):
                conteudo = d.get("content", "")
                if propriedade == "og:image" and not conteudo.lower().startswith("https://"):
                    return
                self._escrever("meta", {"property": propriedade, "content": conteudo}, self.cabeca)
            return
        if tag == "link":
            if "stylesheet" not in d.get("rel", "").lower():
                return
            endereco = d.get("href", "").strip()
            if endereco.startswith("//"):
                endereco = "https:" + endereco
            if endereco.lower().startswith("https://"):
                self._escrever("link", {"rel": "stylesheet", "href": endereco}, self.cabeca)
                return
            caminho = self._local(endereco, self.pasta)
            if caminho and caminho.lower().endswith(DE_ESTILO) and self.anexos.get(caminho) is not None:
                estilo = self._estilo(_texto(self.anexos[caminho][:MAXIMO_DO_ESTILO]), posixpath.dirname(caminho))
                self.cabeca.append(f"<style>{estilo}</style>")
            else:
                self.contagem["estilos_de_fora"] += 1
            return
        if tag == "style":
            self.em_estilo = []
            return
        if tag == "svg":
            self.desenho += 1
        permitida = tag in DE_DESENHO if self.desenho else tag in PERMITIDAS
        if not permitida:
            self.contagem["marcas_desconhecidas"] += 1
            return
        self.na_cabeca = False
        limpos = self._atributos(tag, attrs)
        if tag == "form":
            if self.form is not None:
                return  # formulário dentro de formulário não existe: fica só o de fora
            self.form = {"campos": [], "exigidos": []}
            self._escrever("form", {**{n: v for n, v in limpos.items() if n in ("class", "id", "style")}, "method": "post", "action": MARCA_ENVIAR})
            self.corpo.append(MARCA_CAMPOS)
            return
        if tag in ("input", "textarea", "select", "button") and not self._campo(tag, limpos):
            return
        if tag == "img":
            if not limpos.get("src"):
                return  # imagem que não veio: melhor não mostrar o quadrinho quebrado
            self.contagem["imagens"] += 1
            if not limpos.get("alt", "").strip():
                self.contagem["sem_descricao"] += 1
                limpos.setdefault("alt", "")
        if tag == "a" and re.match(r"^(https?://|mailto:|tel:)", limpos.get("href", ""), re.I):
            self.contagem["links_de_saida"] += 1
        if tag == "h1":
            self.contagem["h1"] += 1
        self._escrever(tag, limpos)

    def handle_endtag(self, tag):
        if self.pulando:
            if tag == self.pulando:
                self.fundo -= 1
                if self.fundo == 0:
                    self.pulando = None
            return
        if tag == "title" and self.em_titulo:
            self.em_titulo = False
            return
        if tag == "style" and self.em_estilo is not None:
            estilo = self._estilo("".join(self.em_estilo), self.pasta)
            (self.cabeca if self.na_cabeca else self.corpo).append(f"<style>{estilo}</style>")
            self.em_estilo = None
            return
        if tag == "head":
            self.na_cabeca = False
            return
        if tag in ("html", "body") or tag in VAZIOS or tag in FORA_VAZIOS:
            return
        if tag == "form":
            if self.form is not None:
                self.formularios.append(self.form)
                self.form = None
                self.corpo.append("</form>")
            return
        permitida = tag in DE_DESENHO if self.desenho else tag in PERMITIDAS
        if tag == "svg" and self.desenho:
            self.desenho -= 1
        if permitida:
            self.corpo.append(f"</{tag}>")

    def handle_data(self, data):
        if self.pulando:
            return
        if self.em_titulo:
            self.titulo += data
        elif self.em_estilo is not None:
            self.em_estilo.append(data)
        elif self.na_cabeca:
            if data.strip():
                self.na_cabeca = False
                self.corpo.append(_html.escape(data, quote=False))
        else:
            self.corpo.append(_html.escape(data, quote=False))

    def fechar(self):
        self.close()
        if self.form is not None:
            self.formularios.append(self.form)
            self.corpo.append("</form>")
        if self.pulando:
            self.contagem["sem_fechamento"] += 1


def _avisos(leitor, anexos):
    """O que mudou em relação ao arquivo, em frases para a pessoa ler."""
    c = leitor.contagem
    avisos = []

    def plural(n, um, varios):
        return f"{n} {um if n == 1 else varios}"

    if c["script"] or c["eventos"]:
        avisos.append(
            "Os scripts foram retirados"
            + (f" ({plural(c['script'], 'bloco', 'blocos')})" if c["script"] else "")
            + ". O que dependia deles deixa de funcionar: animação, contador, carrossel, pixel e medição de outras ferramentas."
        )
    de_fora = c["iframe"] + c["object"] + c["embed"] + c["video"] + c["audio"] + c["canvas"] + c["applet"] + c["frame"]
    if de_fora:
        avisos.append(f"{plural(de_fora, 'item embutido foi retirado', 'itens embutidos foram retirados')} (vídeo, mapa, quadro de outro site). Troque por uma imagem com link.")
    if c["redirecionamento"]:
        avisos.append("O redirecionamento automático para outra página foi retirado.")
    if c["campos_proibidos"]:
        avisos.append("Campos de senha e de envio de arquivo foram retirados do formulário.")
    if leitor.faltando:
        nomes = ", ".join(leitor.faltando[:6]) + (" e outras" if len(leitor.faltando) > 6 else "")
        avisos.append(f"{plural(len(leitor.faltando), 'imagem não veio', 'imagens não vieram')} junto e não aparece na página: {nomes}. Envie um .zip com o .html e as imagens (JPG, PNG ou WebP).")
    if leitor.recusadas:
        avisos.append("Imagens recusadas: " + "; ".join(leitor.recusadas[:4]) + ".")
    if c["imagens_sem_https"] or c["embutidas"]:
        avisos.append("Imagens em endereço sem https, ou embutidas num formato não aceito, foram retiradas.")
    if c["estilos_de_fora"] or c["arquivos_do_estilo"]:
        avisos.append("Parte do estilo aponta para arquivos que não vieram (folha de estilo, fonte ou imagem de fundo). A aparência pode mudar: confira a prévia.")
    if c["links"]:
        avisos.append(f"{plural(c['links'], 'link apontava', 'links apontavam')} para outra página do arquivo ou para um endereço não aceito e ficou sem destino. Use endereços completos, com https://.")
    if leitor.nao_guardados:
        avisos.append("Campos do formulário que não foram reconhecidos e não são guardados: " + ", ".join(leitor.nao_guardados[:8]) + ". São aceitos: e-mail, nome, telefone, empresa, cargo, mensagem e a caixa de aceite.")
    if c["sem_fechamento"]:
        avisos.append("Um trecho retirado não tinha fechamento no arquivo: o que vinha depois dele também saiu. Confira o fim da página na prévia.")
    sobras = sum(1 for conteudo in anexos.values() if conteudo is None)
    if sobras:
        avisos.append(f"{plural(sobras, 'arquivo do .zip não é usado', 'arquivos do .zip não são usados')} (script, fonte, desenho em .svg ou outro tipo).")
    return avisos


def limpar(html, anexos=None, pasta="", guardar_imagem=None):
    """Devolve {"html", "notas"}: o HTML que pode ser guardado e o que a leitura achou."""
    anexos = anexos or {}
    leitor = _Limpador(anexos, pasta, guardar_imagem or (lambda caminho, dados: ""))
    try:
        leitor.feed(html or "")
        leitor.fechar()
    except Exception:  # noqa: BLE001 - arquivo que o leitor não entende não entra
        raise ValidationError("O .html não pôde ser lido. Abra-o num navegador para conferir e envie de novo.")
    corpo = "".join(leitor.corpo).strip()
    tem_texto = re.sub(r"<style>.*?</style>|<[^>]*>|\s+", "", corpo, flags=re.S)
    if not tem_texto and not any(marca in corpo for marca in ("<img", "<input", "<textarea", "<select", "<svg")):
        raise ValidationError("A página está vazia: o .html não tem texto nem imagem.")
    titulo = " ".join(leitor.titulo.split())[:200]
    cabeca = [
        '<meta charset="utf-8">',
        '<meta name="viewport" content="width=device-width, initial-scale=1">',
        f"<title>{_html.escape(titulo, quote=False)}</title>" if titulo else "",
        *leitor.cabeca,
        '<link rel="icon" href="data:,">',
    ]
    pronto = (
        f'<!doctype html>\n<html lang="{leitor.lang}">\n<head>\n' + "\n".join(p for p in cabeca if p)
        + f"\n</head>\n<body{leitor.do_corpo}>\n{MARCA_AVISO}{corpo}\n</body>\n</html>\n"
    )
    c = leitor.contagem
    return {
        "html": pronto,
        "notas": {
            "titulo": titulo,
            "descricao": leitor.descricao,
            "formularios": leitor.formularios,
            "avisos": _avisos(leitor, anexos),
            "imagens": c["imagens"],
            "sem_descricao": c["sem_descricao"],
            "h1": c["h1"],
            "links_de_saida": c["links_de_saida"],
            "scripts": c["script"] + c["eventos"],
            "para_celular": leitor.tem_viewport,
            "nao_guardados": leitor.nao_guardados[:20],
        },
    }


def receber(arquivo, por):
    """Lê e limpa o arquivo enviado, guardando as imagens do .zip na biblioteca da conta."""
    html, anexos, pasta = ler(arquivo)

    def guardar(caminho, dados):
        return imagens.guardar_dados(caminho, dados, por, reaproveitar=True).caminho

    return limpar(html, anexos, pasta, guardar)


# --- campos e formulário -----------------------------------------------------------------


def campos_da_pagina(notas):
    """Todos os campos que os formulários da página têm, e os que eles exigem."""
    campos, exigidos = [], []
    for formulario in (notas or {}).get("formularios") or []:
        campos += [c for c in formulario.get("campos") or [] if c not in campos]
        exigidos += [c for c in formulario.get("exigidos") or [] if c not in exigidos]
    return campos, exigidos


def formulario_sugerido(nome, notas):
    """Os dados de um Formulario que guarda exatamente o que a página pede."""
    campos, exigidos = campos_da_pagina(notas)
    return {
        "nome": f"Página {nome}"[:80],
        "campos": [c for c in CAMPOS if c in campos],
        "obrigatorios": [c for c in CAMPOS if c in exigidos],
    }


# --- mostrar -----------------------------------------------------------------------------

AVISO_DA_PREVIA = "Prévia do rascunho. Só a equipe vê esta tela, e o envio fica desligado."


def _faixa(aviso=None):
    """A faixa amarela no alto da prévia. O texto muda quando quem vê é de fora (link de aprovação)."""
    return (
        '<p style="margin:0;padding:8px 16px;background:#ffc53d;color:#1c1a2b;font:700 14px/1.4 system-ui,sans-serif;text-align:center">'
        + _html.escape(aviso or AVISO_DA_PREVIA, quote=False) + "</p>"
    )
ISCA = (
    '<div aria-hidden="true" style="position:absolute;left:-9999px;width:1px;height:1px;overflow:hidden">'
    '<label>Deixe em branco <input type="text" name="site" tabindex="-1" autocomplete="off"></label></div>'
)


def montar(html, destino="", ocultos=None, previa=False, aviso=None):
    """O HTML guardado, pronto para o navegador: com o destino do formulário e os campos escondidos.

    "ocultos" é um dicionário nome -> valor (a ficha com a hora, a origem da visita e a proteção
    do envio). Na prévia não entram, e o formulário fica sem destino. "aviso" troca o texto da
    faixa da prévia.
    """
    campos = ""
    if not previa:
        campos = ISCA + "".join(
            f'<input type="hidden" name="{_html.escape(nome, quote=True)}" value="{_html.escape(str(valor), quote=True)}">'
            for nome, valor in (ocultos or {}).items()
        )
    return (
        html.replace(MARCA_AVISO, _faixa(aviso) if previa else "")
        .replace(MARCA_CAMPOS, campos)
        .replace(MARCA_ENVIAR, _html.escape(destino, quote=True))
    )
