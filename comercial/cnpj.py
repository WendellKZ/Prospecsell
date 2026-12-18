"""CNPJ nos dois formatos: o numérico e o alfanumérico (em uso desde julho de 2026).

A regra é a mesma para os dois: 12 posições (0-9 e A-Z) e 2 dígitos verificadores
pelo módulo 11, em que cada caractere vale o seu código ASCII menos 48.
"""

import re

_PESOS = (6, 5, 4, 3, 2, 9, 8, 7, 6, 5, 4, 3, 2)
_FORMATO = re.compile(r"^[0-9A-Z]{12}[0-9]{2}$")


def limpar(valor):
    """Tira pontuação e espaços e põe em maiúsculas."""
    return re.sub(r"[^0-9A-Za-z]", "", valor or "").upper()


def _digito(base):
    pesos = _PESOS[-len(base):]
    soma = sum((ord(c) - 48) * peso for c, peso in zip(base, pesos))
    resto = soma % 11
    return "0" if resto < 2 else str(11 - resto)


def valido(valor):
    cnpj = limpar(valor)
    if not _FORMATO.match(cnpj) or len(set(cnpj)) == 1:
        return False
    primeiro = _digito(cnpj[:12])
    segundo = _digito(cnpj[:12] + primeiro)
    return cnpj[12:] == primeiro + segundo


def formatar(valor):
    cnpj = limpar(valor)
    if len(cnpj) != 14:
        return valor or ""
    return f"{cnpj[:2]}.{cnpj[2:5]}.{cnpj[5:8]}/{cnpj[8:12]}-{cnpj[12:]}"
