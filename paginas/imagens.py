"""Imagens enviadas pela conta para usar nas páginas.

Toda imagem é reaberta e regravada antes de ser guardada: isso garante que o arquivo é
mesmo uma imagem, tira os dados escondidos da foto (local, aparelho) e deixa o tamanho
razoável para a página carregar rápido. Ficam guardadas no banco, uma por linha.
"""

import io
import math
import re
import secrets

from django.core.exceptions import ValidationError

from . import blocos as regras
from .models import Imagem, Pagina

MAXIMO_DE_ENVIO = 8 * 1024 * 1024
# Largura e altura máximas depois de tratada. A altura é folgada de propósito: quem monta a
# página inteira com imagens costuma enviar tiras compridas.
MAIOR_LARGURA = 2000
MAIOR_ALTURA = 8000
MAXIMO_DE_PONTOS = 40_000_000
# PNG e WebP são abertos inteiros na memória (o JPG pode ser lido já reduzido), então o limite
# deles é menor: uma hospedagem pequena não aguenta uma imagem de 40 megapixels aberta.
MAXIMO_DE_PONTOS_SEM_JPG = 24_000_000
MAXIMO_POR_CONTA = 200
MAXIMO_POR_ENVIO = 20
FORMATOS = {"JPEG", "PNG", "WEBP"}
CAMINHO = re.compile(r"^/p/i/([0-9a-f]{24})\.webp$")


def chave_do_caminho(caminho):
    achado = CAMINHO.match(caminho or "")
    return achado.group(1) if achado else None


def _abrir(dados):
    from PIL import Image, UnidentifiedImageError

    try:
        Image.open(io.BytesIO(dados)).verify()
        imagem = Image.open(io.BytesIO(dados))
        if imagem.format not in FORMATOS:
            raise ValidationError("Envie uma imagem JPG, PNG ou WebP.")
        pontos = imagem.width * imagem.height
        if pontos > MAXIMO_DE_PONTOS:
            raise ValidationError("A imagem é grande demais. Envie uma com até 40 megapixels.")
        if imagem.format == "JPEG":
            _ler_reduzida(imagem)
        elif pontos > MAXIMO_DE_PONTOS_SEM_JPG:
            raise ValidationError("A imagem é grande demais. Em PNG ou WebP, envie com até 24 megapixels, ou salve como JPG.")
        imagem.load()
        return imagem
    except ValidationError:
        raise
    except (UnidentifiedImageError, OSError, SyntaxError, ValueError, Image.DecompressionBombError):
        raise ValidationError("O arquivo não é uma imagem que dê para abrir. Envie JPG, PNG ou WebP.")


def _ler_reduzida(imagem):
    """Pede ao leitor de JPG a foto já perto do tamanho final, em vez de abri-la inteira.

    Uma foto de celular tem 12 megapixels ou mais, e a página usa no máximo 2.000 pontos de
    largura. Lida pela metade (ou um quarto, um oitavo), gasta uma fração da memória e do
    tempo, o que conta num servidor pequeno. A câmera pode ter gravado a foto deitada, com o
    aviso de girar: nesse caso a conta é feita com a largura e a altura trocadas.
    """
    largura, altura = imagem.size
    try:
        girada = imagem.getexif().get(0x0112) in (5, 6, 7, 8)
    except Exception:  # noqa: BLE001 - dado da câmera ilegível: conta dos dois jeitos
        girada = None
    em_pe = min(MAIOR_LARGURA / altura, MAIOR_ALTURA / largura, 1)
    deitada = min(MAIOR_LARGURA / largura, MAIOR_ALTURA / altura, 1)
    fator = max(em_pe, deitada) if girada is None else (em_pe if girada else deitada)
    if fator < 1:
        pedido = (math.ceil(round(largura * fator, 4)), math.ceil(round(altura * fator, 4)))
        imagem.draft(imagem.mode if imagem.mode in ("L", "RGB") else "RGB", pedido)


def tratar(dados):
    """Devolve (bytes em WebP, largura, altura): girada como a câmera indicou, sem dados escondidos."""
    from PIL import ImageOps

    imagem = ImageOps.exif_transpose(_abrir(dados))
    transparente = imagem.mode in ("RGBA", "LA") or "transparency" in imagem.info
    imagem = imagem.convert("RGBA" if transparente else "RGB")
    imagem.thumbnail((MAIOR_LARGURA, MAIOR_ALTURA))
    saida = io.BytesIO()
    imagem.save(saida, "WEBP", quality=82, method=4)
    return saida.getvalue(), imagem.width, imagem.height


def guardar(arquivo, por):
    """Confere, trata e guarda uma imagem enviada. Devolve a Imagem."""
    if arquivo is None:
        raise ValidationError("Escolha a imagem.")
    if arquivo.size > MAXIMO_DE_ENVIO:
        raise ValidationError("A imagem passa de 8 MB. Envie uma menor.")
    return guardar_dados(arquivo.name, arquivo.read(), por)


def guardar_dados(nome_do_arquivo, dados, por, reaproveitar=False):
    """Trata e guarda os bytes de uma imagem. Devolve a Imagem.

    Com "reaproveitar", a imagem que já está na biblioteca, idêntica depois de tratada, é
    devolvida em vez de ser guardada de novo: quem reenvia a mesma página não enche a conta.
    """
    if len(dados) > MAXIMO_DE_ENVIO:
        raise ValidationError("A imagem passa de 8 MB. Envie uma menor.")
    conteudo, largura, altura = tratar(dados)
    if reaproveitar:
        for igual in Imagem.objects.filter(tamanho=len(conteudo), largura=largura, altura=altura):
            if bytes(igual.conteudo) == conteudo:
                return igual
    if Imagem.objects.count() >= MAXIMO_POR_CONTA:
        raise ValidationError(f"A conta já tem {MAXIMO_POR_CONTA} imagens. Exclua as que não usa mais.")
    nome = re.sub(r"\.[A-Za-z0-9]{2,5}$", "", (nome_do_arquivo or "imagem").replace("\\", "/").split("/")[-1])
    return Imagem.objects.create(
        nome=" ".join(nome.replace("_", " ").replace("-", " ").split())[:120] or "Imagem",
        chave=secrets.token_hex(12),
        conteudo=conteudo,
        largura=largura,
        altura=altura,
        tamanho=len(conteudo),
        criado_por=por,
    )


def paginas_que_usam(imagem):
    """As páginas da conta em que a imagem aparece (logo, rascunho ou versão no ar)."""
    usam = []
    for pagina in Pagina.objects.all():
        onde = (str(pagina.blocos), str(pagina.publicados), pagina.html, pagina.html_publicado)
        if pagina.logo_id == imagem.pk or any(imagem.caminho in texto for texto in onde):
            usam.append(pagina)
    return usam


def excluir(imagem):
    usam = paginas_que_usam(imagem)
    if usam:
        nomes = ", ".join(p.nome for p in usam[:3])
        raise ValidationError(f"A imagem está em uso ({nomes}). Tire-a da página antes de excluir.")
    imagem.delete()


def da_conta():
    """A biblioteca no formato que o editor lê."""
    return [{"url": i.caminho, "nome": i.nome} for i in Imagem.objects.defer("conteudo")]


def peso(blocos):
    """Quantos bytes de imagens da biblioteca a página carrega."""
    chaves = [c for c in (chave_do_caminho(caminho) for caminho in regras.imagens_usadas(blocos)) if c]
    if not chaves:
        return 0
    return sum(Imagem.objects.filter(chave__in=chaves).values_list("tamanho", flat=True))


def peso_do_html(html):
    """O mesmo, para a página enviada pronta: soma as imagens da biblioteca que o HTML cita."""
    chaves = set(re.findall(r"/p/i/([0-9a-f]{24})\.webp", html or ""))
    if not chaves:
        return 0
    return sum(Imagem.objects.filter(chave__in=chaves).values_list("tamanho", flat=True))
