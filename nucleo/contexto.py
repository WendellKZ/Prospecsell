"""A conta em uso no pedido atual.

Cada pedido HTTP (ou cada comando, ou cada tarefa) roda dentro de uma conta.
Os modelos de negócio herdam de nucleo.modelos.DaConta e só enxergam as linhas
dessa conta. Sem conta definida, a consulta falha em vez de devolver tudo.
"""

import contextvars
from contextlib import contextmanager

_conta = contextvars.ContextVar("prospecsell_conta", default=None)


class SemConta(RuntimeError):
    """Consulta ou gravação de dado de negócio fora de uma conta."""


class ContaErrada(RuntimeError):
    """Tentativa de gravar um registro de uma conta estando em outra."""


def conta_atual():
    return _conta.get()


def definir_conta(conta):
    """Define a conta e devolve a ficha para restaurar() depois."""
    return _conta.set(conta)


def restaurar(ficha):
    _conta.reset(ficha)


@contextmanager
def usar_conta(conta):
    """with usar_conta(conta): ... — para comandos, tarefas e testes."""
    ficha = _conta.set(conta)
    try:
        yield conta
    finally:
        _conta.reset(ficha)
