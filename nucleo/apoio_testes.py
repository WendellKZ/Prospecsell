"""Atalhos para montar contas e pessoas nos testes."""

from identidade.models import Conta, Usuario, Vinculo
from nucleo.middleware import CHAVE_DA_SESSAO

SENHA = "senha-de-teste-9431"


def criar_conta(identificador="aurora", nome=None, **extras):
    return Conta.objects.create(
        identificador=identificador, nome=nome or identificador.title(), **extras
    )


def criar_pessoa(email, conta=None, perfil=Vinculo.Perfil.VENDEDOR, nome=None, **extras):
    usuario = Usuario.objects.create_user(email, SENHA, nome=nome or email.split("@")[0], **extras)
    if conta is not None:
        Vinculo.objects.create(usuario=usuario, conta=conta, perfil=perfil)
    return usuario


def entrar_em(client, usuario, conta=None):
    """Loga a pessoa e, se dada, já deixa a conta escolhida na sessão."""
    client.force_login(usuario)
    if conta is not None:
        sessao = client.session
        sessao[CHAVE_DA_SESSAO] = conta.pk
        sessao.save()
