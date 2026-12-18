from .models import Consulta, Ficha


def dados_da_conta(conta):
    """A parte da Speedio na exportação dos dados da conta. Os tokens nunca saem."""
    return {
        "speedio_fichas": [
            {"empresa": f.empresa.nome, "cnpj": f.empresa.cnpj, "atualizada_em": f.atualizada_em.isoformat(), "dados": f.dados}
            for f in Ficha.todas.filter(conta=conta).select_related("empresa")
        ],
        "speedio_consultas": [
            {
                "cnpj": c.cnpj,
                "origem": c.get_origem_display(),
                "situacao": c.get_situacao_display(),
                "contou_para_o_teto": c.cobrada,
                "quando": c.feita_em.isoformat() if c.feita_em else None,
            }
            for c in Consulta.todas.filter(conta=conta)
        ],
    }
