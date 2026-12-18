"""Cofre: guarda segredos de integrações (tokens de outros serviços) cifrados no banco.

A chave sai do PS_SECRET_KEY. Trocar o PS_SECRET_KEY sem pôr o antigo em
SECRET_KEY_FALLBACKS deixa os segredos ilegíveis: a conexão precisa ser refeita.
"""

import base64
import hashlib

from cryptography.fernet import Fernet, InvalidToken, MultiFernet
from django.conf import settings


class SegredoIlegivel(Exception):
    """O segredo guardado não abre com a chave atual."""


class SemChave(Exception):
    """O sistema está com a chave de desenvolvimento, que é pública: não serve para cifrar."""


def tem_chave():
    return not getattr(settings, "PS_CHAVE_INSEGURA", False)


def _fernet(chave):
    resumo = hashlib.sha256(b"prospecsell.cofre.v1:" + chave.encode()).digest()
    return Fernet(base64.urlsafe_b64encode(resumo))


def _cofre():
    chaves = [settings.SECRET_KEY, *getattr(settings, "SECRET_KEY_FALLBACKS", [])]
    return MultiFernet([_fernet(chave) for chave in chaves])


def cifrar(texto):
    if not texto:
        return ""
    if not tem_chave():
        raise SemChave(
            "Antes de guardar tokens, defina o PS_SECRET_KEY no arquivo .env e reinicie o sistema. "
            "A chave de desenvolvimento está no código e não protege nada."
        )
    return _cofre().encrypt(texto.encode()).decode()


def abrir(cifrado):
    if not cifrado:
        return ""
    try:
        return _cofre().decrypt(cifrado.encode()).decode()
    except (InvalidToken, ValueError):
        raise SegredoIlegivel("O segredo guardado não abre com a chave atual.")
