"""Os blocos de um e-mail: o que cada tipo aceita, como é conferido e os links que ele tem."""

from django.core.exceptions import ValidationError
from django.core.validators import URLValidator

TIPOS = {
    "titulo": "Título",
    "texto": "Texto",
    "botao": "Botão",
    "imagem": "Imagem",
    "divisor": "Linha divisória",
}
MAXIMO_DE_BLOCOS = 40
_url = URLValidator(schemes=["http", "https"])


def _endereco(valor, rotulo, obrigatorio=True):
    valor = (valor or "").strip()
    if not valor:
        if obrigatorio:
            raise ValidationError(f"{rotulo}: informe o endereço (começando com https://).")
        return ""
    try:
        _url(valor)
    except ValidationError:
        raise ValidationError(f"{rotulo}: o endereço precisa começar com http:// ou https://.")
    return valor[:500]


def limpar(blocos):
    """Confere a lista vinda do editor e devolve só o que é aceito. Erro vira ValidationError."""
    if not isinstance(blocos, list):
        raise ValidationError("O conteúdo do e-mail não foi entendido. Recarregue a página e tente de novo.")
    if len(blocos) > MAXIMO_DE_BLOCOS:
        raise ValidationError(f"O e-mail pode ter até {MAXIMO_DE_BLOCOS} blocos.")
    limpos = []
    for n, bloco in enumerate(blocos, 1):
        if not isinstance(bloco, dict) or bloco.get("tipo") not in TIPOS:
            raise ValidationError(f"Bloco {n}: tipo desconhecido.")
        tipo = bloco["tipo"]
        rotulo = f"Bloco {n} ({TIPOS[tipo]})"
        if tipo in ("titulo", "texto"):
            texto = str(bloco.get("texto") or "").strip()
            if not texto:
                raise ValidationError(f"{rotulo}: escreva o texto ou tire o bloco.")
            limpos.append({"tipo": tipo, "texto": texto[: 200 if tipo == "titulo" else 5000]})
        elif tipo == "botao":
            texto = str(bloco.get("texto") or "").strip()
            if not texto:
                raise ValidationError(f"{rotulo}: escreva o texto do botão.")
            limpos.append({"tipo": tipo, "texto": texto[:60], "url": _endereco(bloco.get("url"), rotulo)})
        elif tipo == "imagem":
            limpos.append(
                {
                    "tipo": tipo,
                    "src": _endereco(bloco.get("src"), rotulo),
                    "alt": str(bloco.get("alt") or "").strip()[:160],
                    "url": _endereco(bloco.get("url"), rotulo, obrigatorio=False),
                }
            )
        else:
            limpos.append({"tipo": "divisor"})
    return limpos


def links(blocos):
    """Os endereços clicáveis do e-mail, na ordem. O clique só redireciona para um destes."""
    return [b["url"] for b in blocos if b.get("tipo") in ("botao", "imagem") and b.get("url")]


def tem_conteudo(blocos):
    return any(b.get("tipo") in ("titulo", "texto", "botao", "imagem") for b in blocos)
