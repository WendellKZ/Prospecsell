"""Imagens enviadas pela conta para usar nas páginas.

Toda imagem é reaberta e regravada antes de ser guardada: isso garante que o arquivo é
mesmo uma imagem, tira os dados escondidos da foto (local, aparelho) e deixa o tamanho
razoável para a página carregar rápido. Ficam guardadas no banco, uma por linha.
"""

import io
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
        if imagem.width * imagem.height > MAXIMO_DE_PONTOS:
            raise ValidationError("A imagem é grande demais. Envie uma com até 40 megapixels.")
        imagem.load()
        return imagem
    except ValidationError:
        raise
    except (UnidentifiedImageError, OSError, SyntaxError, ValueError, Image.DecompressionBombError):
        raise ValidationError("O arquivo não é uma imagem que dê para abrir. Envie JPG, PNG ou WebP.")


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
    if Imagem.objects.count() >= MAXIMO_POR_CONTA:
        raise ValidationError(f"A conta já tem {MAXIMO_POR_CONTA} imagens. Exclua as que não usa mais.")
    conteudo, largura, altura = tratar(arquivo.read())
    nome = re.sub(r"\.[A-Za-z0-9]{2,5}$", "", (arquivo.name or "imagem").replace("\\", "/").split("/")[-1])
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
        if pagina.logo_id == imagem.pk or imagem.caminho in str(pagina.blocos) or imagem.caminho in str(pagina.publicados):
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
