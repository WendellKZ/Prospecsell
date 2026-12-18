"""Empresas, pessoas e negócios de demonstração. Tudo inventado."""

from datetime import timedelta
from decimal import Decimal

from django.utils import timezone

from nucleo.contexto import usar_conta

from . import servicos
from .models import Atividade, Empresa, Etapa, Funil, MotivoDePerda, Negocio, Pessoa

# nome, setor, cidade, UF, porte, [(pessoa, cargo)]
EMPRESAS = [
    ("Serra Azul Metalurgia", "Indústria", "Joinville", "SC", "media", [("Helena Prates", "Diretora industrial")]),
    ("Trigo Dourado Alimentos", "Alimentos", "Campinas", "SP", "pequena", [("Otávio Lins", "Sócio")]),
    ("Rota Sul Transportes", "Logística", "Curitiba", "PR", "media", [("Marina Couto", "Gerente de operações")]),
    ("Vida Plena Clínicas", "Saúde", "Belo Horizonte", "MG", "pequena", [("Dr. Renato Sá", "Diretor clínico")]),
    ("Pedra Firme Construções", "Construção", "Goiânia", "GO", "grande", [("Lívia Andrade", "Compras")]),
    ("Novo Saber Educação", "Educação", "Recife", "PE", "pequena", [("Paulo Teles", "Coordenador")]),
    ("Vale Verde Agro", "Agronegócio", "Rio Verde", "GO", "media", [("Sônia Brandão", "Administrativo")]),
    ("Porto Claro Logística", "Logística", "Santos", "SP", "grande", [("Caio Menezes", "Diretor")]),
]

# título, empresa (índice), etapa (ordem), valor, dias na etapa, dias até o fechamento previsto, dono
NEGOCIOS = [
    ("Plano anual de 40 usuários", 0, 5, "48000", 2, 12, "admin"),
    ("Implantação piloto", 1, 1, "6500", 1, None, "vendedor"),
    ("Contrato de 12 meses", 2, 4, "27900", 9, 20, "vendedor"),
    ("Pacote inicial", 3, 2, "9800", 3, None, "vendedor"),
    ("Expansão para 3 filiais", 4, 5, "64000", 14, 6, "gestor"),
    ("Treinamento da equipe", 5, 3, "12400", 4, 30, "vendedor"),
    ("Renovação com upgrade", 6, 6, "18600", 1, 3, "admin"),
    ("Projeto de integração", 7, 3, "35500", 11, 45, "gestor"),
    ("Licenças adicionais", 0, 2, "7200", 2, None, "vendedor"),
]


def semear_conta(conta, admin, gestor=None, vendedor=None):
    """Preenche a conta só se ela ainda não tem empresas. Devolve quantos negócios criou."""
    donos = {"admin": admin, "gestor": gestor or admin, "vendedor": vendedor or admin}
    agora = timezone.now()
    hoje = timezone.localdate()

    with usar_conta(conta):
        if Empresa.objects.exists():
            return 0
        funil = Funil.objects.order_by("ordem", "pk").first()
        etapas = {e.ordem: e for e in Etapa.objects.filter(funil=funil)}

        empresas, pessoas = [], []
        for n, (nome, setor, cidade, uf, porte, gente) in enumerate(EMPRESAS):
            dono = donos["vendedor"] if n % 2 else donos["admin"]
            empresa = Empresa.objects.create(
                nome=nome, setor=setor, cidade=cidade, uf=uf, porte=porte, responsavel=dono
            )
            empresas.append(empresa)
            principal = None
            for pessoa, cargo in gente:
                criada = Pessoa.objects.create(
                    empresa=empresa,
                    nome=pessoa,
                    cargo=cargo,
                    email=f"{pessoa.split()[-1].lower()}@exemplo.local",
                )
                principal = principal or criada
            pessoas.append(principal)

        criados = 0
        for titulo, i, ordem, valor, dias, prazo, dono in NEGOCIOS:
            negocio = Negocio.objects.create(
                titulo=titulo,
                empresa=empresas[i],
                pessoa=pessoas[i],
                funil=funil,
                etapa=etapas[ordem],
                responsavel=donos[dono],
                valor=Decimal(valor),
                fechamento_previsto=hoje + timedelta(days=prazo) if prazo else None,
                origem=Negocio.Origem.PROSPECCAO if i % 2 else Negocio.Origem.INDICACAO,
                etapa_desde=agora - timedelta(days=dias),
            )
            servicos.anotar_criacao(negocio, donos[dono])
            criados += 1

        # Um ganho e um perdido, para as abas e os números do mês terem o que mostrar.
        ganho = Negocio.objects.create(
            titulo="Primeiro contrato",
            empresa=empresas[7],
            pessoa=pessoas[7],
            funil=funil,
            etapa=etapas[6],
            responsavel=donos["admin"],
            valor=Decimal("22500"),
            origem=Negocio.Origem.INDICACAO,
        )
        servicos.anotar_criacao(ganho, donos["admin"])
        servicos.ganhar(ganho, donos["admin"])

        perdido = Negocio.objects.create(
            titulo="Proposta de consultoria",
            empresa=empresas[5],
            pessoa=pessoas[5],
            funil=funil,
            etapa=etapas[4],
            responsavel=donos["vendedor"],
            valor=Decimal("15000"),
            origem=Negocio.Origem.PROSPECCAO,
        )
        servicos.anotar_criacao(perdido, donos["vendedor"])
        servicos.perder(perdido, MotivoDePerda.objects.order_by("ordem").first(), "Ficou acima do orçamento.", donos["vendedor"])
        return criados + 2


# título do negócio → (tipo, assunto, dias a partir de hoje, hora). None = fica sem próxima atividade.
PROXIMAS = {
    "Plano anual de 40 usuários": ("reuniao", "Revisar a minuta do contrato", 0, 15),
    "Implantação piloto": ("ligacao", "Primeiro contato com o sócio", 0, 10),
    "Contrato de 12 meses": ("email", "Enviar a proposta revisada", -2, 9),
    "Pacote inicial": ("ligacao", "Marcar a conversa de diagnóstico", 1, 11),
    "Expansão para 3 filiais": ("visita", "Visita à matriz", 3, 14),
    "Treinamento da equipe": ("reuniao", "Reunião de diagnóstico", 2, 16),
    "Renovação com upgrade": ("tarefa", "Preparar o termo de renovação", -1, 9),
    "Projeto de integração": None,
    "Licenças adicionais": None,
}


def semear_atividades(conta):
    """Atividades de demonstração, só em conta que ainda não tem nenhuma. Devolve quantas criou."""
    agora = timezone.localtime()
    with usar_conta(conta):
        if Atividade.objects.exists():
            return 0
        # Na demonstração, o Diagnóstico pede uma reunião feita antes de avançar.
        for etapa in Etapa.objects.filter(nome="Diagnóstico", atividades_exigidas=[]):
            etapa.atividades_exigidas = ["reuniao"]
            etapa.save(update_fields=["atividades_exigidas"])

        criadas = 0
        abertos = Negocio.objects.filter(situacao=Negocio.Situacao.ABERTO).select_related("empresa")
        for negocio in abertos:
            plano = PROXIMAS.get(negocio.titulo)
            if plano:
                tipo, assunto, dias, hora = plano
                Atividade.objects.create(
                    tipo=tipo,
                    titulo=assunto,
                    inicio=(agora + timedelta(days=dias)).replace(hour=hora, minute=0, second=0, microsecond=0),
                    duracao_min=30,
                    responsavel=negocio.responsavel,
                    empresa=negocio.empresa,
                    negocio=negocio,
                    pessoa=negocio.pessoa,
                    criada_por=negocio.responsavel,
                )
                criadas += 1
            if negocio.titulo == "Projeto de integração":
                # Reunião já feita: este negócio pode sair do Diagnóstico; o outro, ainda não.
                Atividade.objects.create(
                    tipo="reuniao",
                    titulo="Reunião de diagnóstico",
                    inicio=agora - timedelta(days=6),
                    duracao_min=60,
                    responsavel=negocio.responsavel,
                    empresa=negocio.empresa,
                    negocio=negocio,
                    pessoa=negocio.pessoa,
                    criada_por=negocio.responsavel,
                    feita_em=agora - timedelta(days=6),
                    resultado="Levantadas as três integrações que eles precisam. Pediram proposta.",
                )
                criadas += 1
        return criadas
