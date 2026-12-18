from .models import Campanha, Contato, Segmento


def _data(valor):
    return valor.isoformat() if valor else None


def dados_da_conta(conta):
    """A parte de marketing da exportação dos dados da conta."""
    etiquetas = {}
    from .models import Marcacao

    for m in Marcacao.todas.filter(conta=conta).select_related("etiqueta"):
        etiquetas.setdefault(m.contato_id, []).append(m.etiqueta.nome)
    return {
        "marketing_contatos": [
            {
                "email": c.email,
                "nome": c.nome,
                "telefone": c.telefone,
                "cargo": c.cargo,
                "empresa": c.empresa_nome,
                "origem": c.get_origem_display(),
                "base_legal": c.get_base_legal_display(),
                "base_legal_como": c.base_legal_detalhe,
                "descadastrado_em": _data(c.descadastrado_em),
                "devolvido_em": _data(c.devolvido_em),
                "entrou_em": _data(c.criado_em),
                "etiquetas": etiquetas.get(c.pk, []),
            }
            for c in Contato.todas.filter(conta=conta)
        ],
        "marketing_segmentos": [
            {"nome": s.nome, "combinacao": s.get_combinacao_display(), "regras": s.regras}
            for s in Segmento.todas.filter(conta=conta)
        ],
        "marketing_emails": [
            {
                "nome": c.nome,
                "assunto": c.assunto,
                "situacao": c.get_situacao_display(),
                "publico": c.publico_nome,
                "blocos": c.blocos,
                "enviado_em": _data(c.iniciada_em),
                "envios": c.envios.count(),
            }
            for c in Campanha.todas.filter(conta=conta)
        ],
    }
