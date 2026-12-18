"""As cores de uma página: a pessoa escolhe a cor e o tom; o resto sai daqui.

A partir da cor da página e da cor do botão, calcula a cor do texto que se lê por cima
de cada uma, um tom suave para o texto secundário e um fundo claro para as seções.
Tudo vira um arquivo de estilo (ver views_publicas.cores): a página não usa estilo embutido.
"""

import re

from django.core.exceptions import ValidationError

COR_PADRAO = "#1e1548"
BOTAO_PADRAO = "#ffc53d"
BRANCO = "#ffffff"
TINTA = "#1c1a2b"
PRETO = "#000000"
_HEX = re.compile(r"^#?([0-9a-fA-F]{6})$")

# As cores de base do seletor. A pessoa escolhe uma e depois o tom (mais claro ou mais escuro).
BASES = [
    ("Vermelho", "#d92d20"), ("Laranja", "#e8590c"), ("Âmbar", "#f59f00"), ("Girassol", "#ffc53d"),
    ("Lima", "#74b816"), ("Verde", "#2f9e44"), ("Esmeralda", "#0ca678"), ("Turquesa", "#1098ad"),
    ("Azul", "#1c7ed6"), ("Anil", "#3b5bdb"), ("Violeta", "#7048e8"), ("Roxo", "#9c36b5"),
    ("Rosa", "#d6336c"), ("Coral", "#ff6b4a"), ("Grafite", "#495057"), ("Índigo", "#1e1548"),
]
# As cores dos temas fixos da primeira versão, para converter as páginas antigas.
DOS_TEMAS = {
    "indigo": ("#1e1548", "#ffc53d"),
    "coral": ("#ff6b4a", "#1e1548"),
    "verde": ("#0f5132", "#ffc53d"),
    "azul": ("#0b3d91", "#ffc53d"),
    "grafite": ("#1f2430", "#ff6b4a"),
}


def normalizar(valor, rotulo="A cor"):
    """Devolve #rrggbb em minúsculas. O que não for uma cor vira ValidationError."""
    achado = _HEX.match((valor or "").strip())
    if not achado:
        raise ValidationError(f"{rotulo} precisa ser um código como #1e1548.")
    return "#" + achado.group(1).lower()


def _rgb(cor):
    return tuple(int(cor[i : i + 2], 16) for i in (1, 3, 5))


def _hex(rgb):
    return "#" + "".join(f"{max(0, min(255, round(v))):02x}" for v in rgb)


def luminancia(cor):
    def canal(v):
        v /= 255
        return v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4

    r, g, b = (canal(v) for v in _rgb(cor))
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contraste(a, b):
    """Razão de contraste entre duas cores, de 1 (iguais) a 21 (preto no branco)."""
    la, lb = luminancia(a), luminancia(b)
    return (max(la, lb) + 0.05) / (min(la, lb) + 0.05)


def misturar(a, b, quanto):
    """A cor "a" com uma parte ("quanto", de 0 a 1) da cor "b"."""
    return _hex(x + (y - x) * quanto for x, y in zip(_rgb(a), _rgb(b)))


def sobre(cor):
    """A cor do texto que se lê por cima, sempre com contraste de 4,5 ou mais.

    Branco quando dá; senão a tinta escura; nas cores de tom médio, em que nenhum dos dois
    alcança 4,5, o que ganhar entre branco e preto (um dos dois sempre alcança).
    """
    if contraste(cor, BRANCO) >= 4.5:
        return BRANCO
    if contraste(cor, TINTA) >= 4.5:
        return TINTA
    return BRANCO if contraste(cor, BRANCO) >= contraste(cor, PRETO) else PRETO


def paleta(cor, botao):
    cor, botao = normalizar(cor), normalizar(botao)
    texto = sobre(cor)
    suave = misturar(texto, cor, 0.22)
    if contraste(suave, cor) < 4.5:
        suave = texto
    return {
        "cor": cor,
        "sobre": texto,
        "sobre-suave": suave,
        "acao": botao,
        "sobre-acao": sobre(botao),
        # Fundo das seções claras: branco com um toque da cor da página.
        "claro": misturar(BRANCO, cor, 0.05),
        "linha": misturar(BRANCO, cor, 0.14),
    }


def estilo(cor, botao):
    """O arquivo de estilo com as cores da página."""
    variaveis = "".join(f"--{nome}:{valor};" for nome, valor in paleta(cor, botao).items())
    return ".pg{" + variaveis + "}\n"


def avisos(cor, botao):
    """O que a escolha de cores pode atrapalhar, em frases para o conselheiro."""
    cor, botao = normalizar(cor), normalizar(botao)
    achados = []
    if contraste(cor, botao) < 1.6:
        achados.append("O botão quase some no fundo do topo: as duas cores são parecidas. Escolha um botão mais claro ou mais escuro que a cor da página.")
    if contraste(botao, BRANCO) < 1.25:
        achados.append("O botão é claro demais e some no fundo branco do formulário. Escolha um tom mais escuro para o botão.")
    return achados
