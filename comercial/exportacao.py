from .cnpj import formatar
from .models import Atividade, Empresa, Funil, HistoricoDoNegocio, MotivoDePerda, Negocio, Pessoa


def _data(valor):
    return valor.isoformat() if valor else None


def _quem(usuario):
    return usuario.email if usuario else None


def dados_da_conta(conta):
    """A parte comercial da exportação: tudo o que a conta tem aqui."""
    funis = Funil.todas.filter(conta=conta).prefetch_related("etapas")
    negocios = Negocio.todas.filter(conta=conta).select_related(
        "empresa", "pessoa", "funil", "etapa", "responsavel", "motivo_perda"
    )
    historico = {}
    for h in HistoricoDoNegocio.todas.filter(conta=conta).order_by("quando", "pk"):
        historico.setdefault(h.negocio_id, []).append(
            {"quando": _data(h.quando), "tipo": h.get_tipo_display(), "de": h.de, "para": h.para, "quem": h.quem_nome}
        )
    return {
        "empresas": [
            {
                "nome": e.nome,
                "razao_social": e.razao_social,
                "cnpj": formatar(e.cnpj),
                "inscricao_estadual": e.inscricao_estadual,
                "porte": e.get_porte_display() if e.porte else "",
                "setor": e.setor,
                "funcionarios": e.get_funcionarios_display() if e.funcionarios else "",
                "cep": e.cep,
                "endereco": e.logradouro,
                "numero": e.numero,
                "complemento": e.complemento,
                "bairro": e.bairro,
                "cidade": e.cidade,
                "uf": e.uf,
                "telefone": e.telefone,
                "email": e.email,
                "site": e.site,
                "na_receita": e.get_na_receita_display() if e.na_receita else "",
                "cnae": e.cnae,
                "natureza_juridica": e.natureza_juridica,
                "abertura": _data(e.abertura),
                "capital_social": str(e.capital_social) if e.capital_social is not None else "",
                "simples": e.simples,
                "mei": e.mei,
                "matriz": e.matriz,
                "socios": [s for s in (e.receita or {}).get("socios") or [] if isinstance(s, dict)],
                "receita_consultada_em": _data(e.receita_em),
                "situacao": e.get_situacao_display(),
                "responsavel": _quem(e.responsavel),
                "observacoes": e.observacoes,
                "criada_em": _data(e.criada_em),
            }
            for e in Empresa.todas.filter(conta=conta).select_related("responsavel")
        ],
        "pessoas": [
            {
                "nome": p.nome,
                "empresa": p.empresa.nome,
                "cargo": p.cargo,
                "email": p.email,
                "telefone": p.telefone,
                "observacoes": p.observacoes,
            }
            for p in Pessoa.todas.filter(conta=conta).select_related("empresa")
        ],
        "funis": [
            {
                "nome": f.nome,
                "ativo": f.ativo,
                "etapas": [
                    {
                        "nome": e.nome,
                        "probabilidade": e.probabilidade,
                        "prazo_dias": e.prazo_dias,
                        "objetivo": e.objetivo,
                        "o_que_fazer": e.o_que_fazer,
                        "campos_exigidos": [rotulo for _, rotulo in e.exigidos],
                        "atividades_exigidas": [rotulo for _, rotulo in e.atividades],
                    }
                    for e in sorted(f.etapas.all(), key=lambda e: (e.ordem, e.pk))
                ],
            }
            for f in funis
        ],
        "atividades": [
            {
                "tipo": a.get_tipo_display(),
                "assunto": a.titulo,
                "inicio": _data(a.inicio),
                "duracao_min": a.duracao_min,
                "empresa": a.empresa.nome,
                "negocio": a.negocio.titulo if a.negocio else None,
                "pessoa": a.pessoa.nome if a.pessoa else None,
                "responsavel": _quem(a.responsavel),
                "descricao": a.descricao,
                "feita_em": _data(a.feita_em),
                "resultado": a.resultado,
            }
            for a in Atividade.todas.filter(conta=conta).select_related(
                "empresa", "negocio", "pessoa", "responsavel"
            )
        ],
        "motivos_de_perda": [
            {"nome": m.nome, "ativo": m.ativo} for m in MotivoDePerda.todas.filter(conta=conta)
        ],
        "negocios": [
            {
                "titulo": n.titulo,
                "empresa": n.empresa.nome,
                "pessoa": n.pessoa.nome if n.pessoa else None,
                "funil": n.funil.nome,
                "etapa": n.etapa.nome,
                "responsavel": _quem(n.responsavel),
                "valor": str(n.valor) if n.valor is not None else None,
                "fechamento_previsto": _data(n.fechamento_previsto),
                "origem": n.get_origem_display() if n.origem else "",
                "situacao": n.get_situacao_display(),
                "motivo_da_perda": n.motivo_perda.nome if n.motivo_perda else None,
                "detalhe_da_perda": n.detalhe_perda,
                "observacoes": n.observacoes,
                "criado_em": _data(n.criado_em),
                "fechado_em": _data(n.fechado_em),
                "historico": historico.get(n.pk, []),
            }
            for n in negocios
        ],
    }
