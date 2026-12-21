"""Itens da barra lateral, conforme a pessoa e a área em que ela está."""

from django.urls import reverse

# Módulos das próximas fases. Aparecem apagados, para a equipe ver o caminho.
EM_BREVE = []


def _item(rotulo, rota, atual, prefixos=(), icone=""):
    ativo = atual == rota or any(atual.startswith(p) for p in prefixos)
    return {"rotulo": rotulo, "url": reverse(rota), "ativo": ativo, "icone": icone}


def contexto(request):
    usuario = getattr(request, "user", None)
    if usuario is None or not usuario.is_authenticated:
        return {}

    casamento = getattr(request, "resolver_match", None)
    atual = casamento.view_name if casamento else ""
    na_plataforma = atual.startswith("bastidores:")
    vinculo = getattr(request, "vinculo", None)

    principal, conta, plataforma = [], [], []

    if na_plataforma and usuario.is_staff:
        plataforma = [
            _item("Contas", "bastidores:contas", atual, ("bastidores:conta",), "contas"),
            _item("Nova conta", "bastidores:nova", atual, (), "nova"),
            _item("Perguntas ao Tino", "bastidores:perguntas", atual, (), "ajuda"),
        ]
    elif vinculo is not None:
        from identidade.models import Vinculo

        principal = [_item("Início", "inicio:inicio", atual, (), "inicio")]
        if vinculo.perfil in (Vinculo.Perfil.ADMIN, Vinculo.Perfil.GESTOR, Vinculo.Perfil.VENDEDOR):
            principal.append(
                _item("Funil", "comercial:funil", atual, ("comercial:negocio",), "funil")
            )
            principal.append(
                _item("Atividades", "comercial:atividades", atual, ("comercial:atividade",), "atividades")
            )
        if vinculo.perfil != Vinculo.Perfil.FINANCEIRO:
            principal.append(
                _item("Empresas", "comercial:empresas", atual, ("comercial:empresa", "comercial:pessoa"), "empresas")
            )
        if vinculo.perfil in (Vinculo.Perfil.ADMIN, Vinculo.Perfil.GESTOR):
            principal.append(_item("Prospecção", "prospeccao:painel", atual, ("prospeccao:",), "prospeccao"))
        if vinculo.perfil in (Vinculo.Perfil.ADMIN, Vinculo.Perfil.GESTOR, Vinculo.Perfil.MARKETING):
            principal.append(_item("Marketing", "marketing:painel", atual, ("marketing:",), "marketing"))
            principal.append(_item("Landing pages", "paginas:paginas", atual, ("paginas:",), "paginas"))
        if vinculo.perfil in (Vinculo.Perfil.ADMIN, Vinculo.Perfil.GESTOR):
            conta.append(_item("Equipe", "identidade:equipe", atual, (), "equipe"))
            conta.append(_item("Registro", "nucleo:registro", atual, (), "registro"))
        conta.append(_item("Ajuda", "ajuda:ajuda", atual, (), "ajuda"))
        if vinculo.perfil == Vinculo.Perfil.ADMIN:
            conta.append(
                _item("Configurações", "identidade:configuracoes", atual, ("comercial:config_", "prospeccao:conexao"), "configuracoes")
            )

    return {
        "nav": {
            "principal": principal,
            "em_breve": EM_BREVE if principal else [],
            "conta": conta,
            "plataforma": plataforma,
            "na_plataforma": na_plataforma,
            "minha_conta": _item("Minha conta", "identidade:minha_conta", atual, (), "pessoa"),
        }
    }
