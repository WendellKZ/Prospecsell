"""Política de conteúdo das páginas públicas e das prévias.

Igual à do resto do sistema (nada de script ou estilo embutido), com duas diferenças:
a página aceita imagens de outros endereços https, e a prévia pode aparecer num quadro
da nossa própria tela de edição.
"""

from django.conf import settings
from django.utils.csp import CSP

DA_PAGINA = {**settings.SECURE_CSP, "img-src": [CSP.SELF, "https:", "data:"]}
DA_PREVIA = {**DA_PAGINA, "frame-ancestors": [CSP.SELF]}
