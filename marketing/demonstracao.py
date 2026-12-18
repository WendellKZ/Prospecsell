"""Contatos, segmentos e e-mails de demonstração. Tudo inventado."""

from datetime import timedelta

from django.utils import timezone

from comercial.models import Pessoa
from nucleo.contexto import usar_conta

from . import servicos
from .models import Ajustes, Campanha, Contato, Envio, EventoDoContato, Segmento

T = EventoDoContato.Tipo

# nome, e-mail, cargo, empresa, etiquetas
AVULSOS = [
    ("Marcos Viana", "marcos@padariasol.example", "Dono", "Padaria Sol Nascente", ["Baixou o guia"]),
    ("Júlia Farias", "julia@farias-arq.example", "Arquiteta", "Farias Arquitetura", ["Evento de março"]),
    ("Renan Duarte", "renan@lumetech.example", "Gerente de TI", "Lume Tecnologia", ["Baixou o guia", "Evento de março"]),
    ("Patrícia Lemos", "patricia@clinicalemos.example", "Administradora", "Clínica Lemos", ["Evento de março"]),
    ("Thiago Moura", "thiago@mouratransportes.example", "Sócio", "Moura Transportes", ["Baixou o guia"]),
    ("Camila Rezende", "camila@verdevivo.example", "Compras", "Verde Vivo Paisagismo", []),
    ("Eduardo Pires", "eduardo@piresmoveis.example", "Diretor", "Pires Móveis", ["Evento de março"]),
    ("Beatriz Sales", "beatriz@salescontabil.example", "Contadora", "Sales Contabilidade", ["Baixou o guia"]),
    ("Fábio Queiroz", "fabio@queirozengenharia.example", "Engenheiro", "Queiroz Engenharia", []),
    ("Larissa Campos", "larissa@camposidiomas.example", "Coordenadora", "Campos Idiomas", ["Evento de março"]),
]

NOVIDADES = [
    {"tipo": "titulo", "texto": "Novidades de março"},
    {"tipo": "texto", "texto": "Olá, {primeiro_nome}!\n\nReunimos o que mudou neste mês e um guia rápido para organizar o funil de vendas da {empresa}."},
    {"tipo": "botao", "texto": "Ler o guia", "url": "https://exemplo.example/guia-do-funil"},
    {"tipo": "divisor"},
    {"tipo": "texto", "texto": "Se preferir conversar, responda este e-mail e marcamos um horário."},
]

CONVITE = [
    {"tipo": "titulo", "texto": "Uma demonstração de 20 minutos"},
    {"tipo": "texto", "texto": "Olá, {primeiro_nome}!\n\nNa próxima semana abrimos horários para mostrar o sistema por dentro, com os dados da sua operação."},
    {"tipo": "botao", "texto": "Escolher um horário", "url": "https://exemplo.example/demonstracao"},
]


def _marcar_envio(campanha, contato, quando, abriu=False, clicou=False):
    envio = Envio.objects.create(
        campanha=campanha,
        contato=contato,
        situacao=Envio.Situacao.ENVIADO,
        enviado_em=quando,
        aberto_em=quando + timedelta(hours=3) if abriu else None,
        aberturas=1 if abriu else 0,
        clicado_em=quando + timedelta(hours=3, minutes=4) if clicou else None,
        cliques=1 if clicou else 0,
    )
    EventoDoContato.objects.create(contato=contato, tipo=T.ENVIADO, detalhe=campanha.nome, campanha=campanha, quando=quando)
    if abriu:
        EventoDoContato.objects.create(
            contato=contato, tipo=T.ABERTURA, detalhe=campanha.nome, campanha=campanha, quando=envio.aberto_em
        )
    if clicou:
        EventoDoContato.objects.create(
            contato=contato, tipo=T.CLIQUE, detalhe=NOVIDADES[2]["url"], campanha=campanha, quando=envio.clicado_em
        )
    return envio


def semear_marketing(conta, admin):
    """Preenche o Marketing da conta só se ela ainda não tem contatos. Devolve quantos criou."""
    with usar_conta(conta):
        if Contato.objects.exists():
            return 0
        ajustes = Ajustes.da_conta()
        ajustes.remetente_nome = conta.nome
        ajustes.rodape = f"{conta.nome} · Rua das Acácias, 120 · São Paulo, SP"
        ajustes.save()

        como = "Dados de demonstração: clientes e interessados que pediram contato."
        servicos.trazer_do_cadastro(
            Pessoa.objects.exclude(email="").select_related("empresa"), Contato.BaseLegal.INTERESSE, como
        )
        for contato in Contato.objects.filter(pessoa__empresa__situacao="cliente"):
            servicos.etiquetar(contato, "Clientes")
        for nome, email, cargo, empresa, etiquetas in AVULSOS:
            contato = servicos.criar_contato(
                email,
                Contato.BaseLegal.CONSENTIMENTO,
                "Marcou a caixa de aceite no formulário.",
                Contato.Origem.FORMULARIO,
                nome=nome,
                cargo=cargo,
                empresa_nome=empresa,
            )
            for etiqueta in etiquetas:
                servicos.etiquetar(contato, etiqueta)

        from .models import Etiqueta

        guia = Etiqueta.objects.get(nome="Baixou o guia")
        Segmento.objects.create(
            nome="Baixaram o guia",
            regras=[{"regra": "etiqueta", "valor": str(guia.pk)}],
            criado_por=admin,
        )
        Segmento.objects.create(
            nome="Do cadastro, sem negócio aberto",
            combinacao=Segmento.Combinacao.TODAS,
            regras=[{"regra": "sem_negocio_aberto", "valor": ""}, {"regra": "origem", "valor": "cadastro"}],
            criado_por=admin,
        )
        formulario = Segmento.objects.create(
            nome="Vieram por formulário",
            regras=[{"regra": "origem", "valor": "formulario"}],
            criado_por=admin,
        )

        # Os contatos entraram antes do e-mail: a linha do tempo fica na ordem certa.
        entrada = timezone.now() - timedelta(days=20)
        Contato.objects.update(criado_em=entrada, base_legal_em=entrada)
        EventoDoContato.objects.update(quando=entrada)

        # Um e-mail já enviado, com abertura, clique, uma saída e um devolvido.
        quando = timezone.now() - timedelta(days=12)
        enviada = Campanha.objects.create(
            nome="Novidades de março",
            assunto="{primeiro_nome}, as novidades de março chegaram",
            pre_cabecalho="Um guia rápido para organizar o funil de vendas",
            blocos=NOVIDADES,
            publico_nome="Todos os contatos",
            situacao=Campanha.Situacao.ENVIADA,
            iniciada_em=quando,
            concluida_em=quando + timedelta(minutes=2),
            criada_por=admin,
        )
        todos = list(Contato.objects.order_by("pk"))
        for n, contato in enumerate(todos):
            clicou = n % 4 == 0
            envio = _marcar_envio(enviada, contato, quando, abriu=clicou or n % 3 != 2, clicou=clicou)
            if n == len(todos) - 1:  # o último saiu da lista pelo link do e-mail
                servicos.descadastrar(contato, f"Pelo link do e-mail “{enviada.nome}”", enviada)
                Envio.objects.filter(pk=envio.pk).update(descadastrou_em=quando + timedelta(hours=5))
            elif n == len(todos) - 2:  # e o penúltimo voltou devolvido
                Envio.objects.filter(pk=envio.pk).update(
                    situacao=Envio.Situacao.DEVOLVIDO, aberto_em=None, aberturas=0, clicado_em=None, cliques=0,
                    erro="550 Caixa de correio inexistente",
                )
                servicos.marcar_devolvido(contato, "550 Caixa de correio inexistente", enviada)

        Campanha.objects.create(
            nome="Convite para a demonstração",
            assunto="{primeiro_nome}, 20 minutos para ver por dentro",
            pre_cabecalho="Horários abertos na próxima semana",
            blocos=CONVITE,
            segmento=formulario,
            criada_por=admin,
        )
        return len(todos)


def semear_fluxos(conta, admin):
    """Um fluxo de boas-vindas já ligado, só em conta que ainda não tem fluxo.

    Começa quando um contato é cadastrado à mão: assim dá para cadastrar um e ver o fluxo andar.
    """
    from . import fluxos
    from .models import Fluxo

    with usar_conta(conta):
        if Fluxo.objects.exists():
            return None
        ajustes = Ajustes.da_conta()
        if not ajustes.rodape.strip():
            ajustes.rodape = f"{conta.nome} · Rua das Acácias, 120 · São Paulo, SP"
            ajustes.save()
        fluxo = fluxos.criar_boas_vindas(admin, origem=Contato.Origem.MANUAL)
        fluxo.situacao = Fluxo.Situacao.ATIVO
        fluxo.ativado_em = timezone.now()
        fluxo.save()
        return fluxo
