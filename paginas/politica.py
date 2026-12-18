"""Política de conteúdo das páginas públicas e das prévias.

Igual à do resto do sistema (nada de script ou estilo embutido), com duas diferenças:
a página aceita imagens de outros endereços https, e a prévia pode aparecer num quadro
da nossa própria tela de edição.
"""

from django.conf import settings
from django.utils.csp import CSP

DA_PAGINA = {**settings.SECURE_CSP, "img-src": [CSP.SELF, "https:", "data:"]}
DA_PREVIA = {**DA_PAGINA, "frame-ancestors": [CSP.SELF]}

# Página enviada pronta (paginas/enviada.py). O arquivo é de fora, então a regra é outra:
# nenhum script, de lugar nenhum (default-src 'none', reforçado pelo sandbox sem allow-scripts);
# o estilo pode vir embutido, porque é assim que essas páginas chegam; o formulário só envia
# para este mesmo site; e a página não pode ser posta dentro de um quadro de outro site.
DA_ENVIADA = {
    "default-src": [CSP.NONE],
    "img-src": [CSP.SELF, "https:", "data:"],
    "style-src": [CSP.SELF, CSP.UNSAFE_INLINE, "https:"],
    "font-src": [CSP.SELF, "https:", "data:"],
    "form-action": [CSP.SELF],
    "base-uri": [CSP.NONE],
    "frame-ancestors": [CSP.NONE],
    "sandbox": ["allow-same-origin", "allow-forms", "allow-popups", "allow-popups-to-escape-sandbox", "allow-top-navigation-by-user-activation"],
}
# A prévia aparece num quadro da nossa tela e não envia formulário.
DA_PREVIA_ENVIADA = {**DA_ENVIADA, "form-action": [CSP.NONE], "frame-ancestors": [CSP.SELF], "sandbox": ["allow-same-origin", "allow-popups"]}


def aplicar(resposta, politica):
    """Põe a política direto na resposta, para quem decide qual usar só depois de ler a página."""
    from django.utils.csp import build_policy

    resposta.headers[str(CSP.HEADER_ENFORCE)] = build_policy(politica)
    return resposta
