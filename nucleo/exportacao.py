"""Cada módulo entrega aqui a sua parte da exportação dos dados da conta."""

_exportadores = []


def registrar_exportador(funcao):
    """funcao(conta) -> dict com as chaves e os dados do módulo."""
    if funcao not in _exportadores:
        _exportadores.append(funcao)


def dados_dos_modulos(conta):
    dados = {}
    for funcao in _exportadores:
        dados.update(funcao(conta))
    return dados
