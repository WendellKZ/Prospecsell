"""Fluxos de automação: quem entra, como cada contato anda e o que cada passo faz."""

from datetime import timedelta

from django.db import transaction
from django.db.models import Count, F, Q
from django.urls import reverse
from django.utils import timezone

from comercial.models import Negocio
from identidade.servicos import RegraQuebrada
from nucleo.contexto import usar_conta
from nucleo.models import Registro, registrar
from nucleo.tarefas import enviar_email

from . import blocos as regras_dos_blocos
from . import segmentos, servicos
from .models import Ajustes, Campanha, Contato, Envio, EventoDoContato, Fluxo, Inscricao, Marcacao, Passo

T = Passo.Tipo
C = Passo.Condicao
S = Inscricao.Situacao
LOTE = 500  # inscrições andadas por passagem
MAXIMO_DE_PASSOS = 30
PODE_RECEBER = Q(descadastrado_em__isnull=True, devolvido_em__isnull=True)


# ----------------------------------------------------------------- entrada


def inscrever(fluxo, contato):
    """Põe o contato no começo do fluxo. Só entra uma vez, e só quem pode receber e-mail."""
    if not fluxo.ativo or not contato.pode_receber:
        return None
    inscricao, nova = Inscricao.objects.get_or_create(fluxo=fluxo, contato=contato)
    if not nova:
        return None
    servicos.anotar(contato, EventoDoContato.Tipo.FLUXO, f"Entrou no fluxo “{fluxo.nome}”")
    return inscricao


def ao_criar_contato(contato):
    ativos = Fluxo.objects.filter(situacao=Fluxo.Situacao.ATIVO, gatilho=Fluxo.Gatilho.CONTATO)
    for fluxo in ativos.filter(Q(origem="") | Q(origem=contato.origem)):
        inscrever(fluxo, contato)


def ao_etiquetar(contato, etiqueta):
    for fluxo in Fluxo.objects.filter(
        situacao=Fluxo.Situacao.ATIVO, gatilho=Fluxo.Gatilho.ETIQUETA, etiqueta=etiqueta
    ):
        inscrever(fluxo, contato)


def _inscrever_dos_segmentos():
    """Quem está no segmento do fluxo e ainda não entrou, entra."""
    fluxos = Fluxo.objects.filter(
        situacao=Fluxo.Situacao.ATIVO, gatilho=Fluxo.Gatilho.SEGMENTO, segmento__isnull=False
    ).select_related("segmento")
    for fluxo in fluxos:
        dentro = Inscricao.objects.filter(fluxo=fluxo).values("contato_id")
        for contato in segmentos.contatos_do(fluxo.segmento).filter(PODE_RECEBER).exclude(pk__in=dentro)[:LOTE]:
            inscrever(fluxo, contato)


# ------------------------------------------------------------------ passos


def _cumpre(passo, contato):
    do_fluxo = Envio.objects.filter(campanha__passo__fluxo_id=passo.fluxo_id, contato=contato)
    if passo.condicao == C.ABRIU:
        return do_fluxo.filter(aberto_em__isnull=False).exists()
    if passo.condicao == C.CLICOU:
        return do_fluxo.filter(clicado_em__isnull=False).exists()
    if passo.condicao == C.NAO_ABRIU:
        return not do_fluxo.filter(aberto_em__isnull=False).exists()
    if passo.condicao in (C.TEM_ETIQUETA, C.SEM_ETIQUETA):
        tem = passo.etiqueta_id is not None and Marcacao.objects.filter(
            contato=contato, etiqueta_id=passo.etiqueta_id
        ).exists()
        return tem if passo.condicao == C.TEM_ETIQUETA else not tem
    if passo.condicao == C.SEM_NEGOCIO:
        return not _tem_negocio_aberto(contato)
    if passo.condicao == C.PONTOS:
        return contato.pontos >= (passo.pontos or 0)
    return True


def _tem_negocio_aberto(contato):
    return contato.pessoa_id is not None and Negocio.objects.filter(
        pessoa_id=contato.pessoa_id, situacao=Negocio.Situacao.ABERTO
    ).exists()


def pontuar(contato, pontos, motivo):
    """Soma (ou tira) pontos, sem sair de 0 a 100."""
    novo = max(0, min(100, contato.pontos + pontos))
    if novo == contato.pontos:
        return
    Contato.objects.filter(pk=contato.pk).update(pontos=novo)
    contato.pontos = novo
    sinal = "+" if pontos > 0 else "−"
    servicos.anotar(contato, EventoDoContato.Tipo.PONTOS, f"{sinal}{abs(pontos)} pontos ({motivo}). Agora: {novo}")


def _para_o_funil(passo, contato):
    if _tem_negocio_aberto(contato):
        return  # já está sendo atendido: não cria negócio repetido
    nome = contato.nome or contato.email
    titulo = (passo.titulo or "Interesse de {nome}").replace("{nome}", nome)
    empresa = contato.empresa_nome or contato.email.split("@")[-1]
    try:
        servicos.passar_ao_funil(
            contato,
            passo.fluxo.criado_por,
            titulo,
            empresa,
            passo.usuario,
            f"Veio do fluxo de automação “{passo.fluxo.nome}”.",
        )
    except RegraQuebrada:
        pass  # conta sem funil ativo: o fluxo segue


def _avisar(passo, contato, conta):
    if passo.usuario is None or not passo.usuario.email:
        return
    from .envio import endereco

    enviar_email.enqueue(
        f"Fluxo {passo.fluxo.nome}: {contato.nome or contato.email}",
        f"{passo.texto or 'Um contato chegou a este passo do fluxo.'}\n\n"
        f"Contato: {contato.nome or contato.email} ({contato.email})\n"
        f"Conta: {conta.nome}\n\n"
        f"Abrir: {endereco(reverse('marketing:contato', args=[contato.pk]))}\n",
        passo.usuario.email,
    )


def _encerrar(inscricao, situacao, motivo=""):
    inscricao.situacao = situacao
    inscricao.motivo = motivo[:200]
    inscricao.encerrada_em = timezone.now()
    inscricao.save(update_fields=["situacao", "motivo", "encerrada_em", "posicao"])
    frase = "Concluiu" if situacao == S.CONCLUIDA else "Saiu do"
    detalhe = f"{frase} {'o ' if situacao == S.CONCLUIDA else ''}fluxo “{inscricao.fluxo.nome}”"
    servicos.anotar(inscricao.contato, EventoDoContato.Tipo.FLUXO, f"{detalhe}{f': {motivo}' if motivo else ''}")


@transaction.atomic
def _andar(inscricao, passos, conta, agora):
    """Faz os passos do contato até achar uma espera, o fim ou uma condição não cumprida."""
    contato = inscricao.contato
    while True:
        if not contato.pode_receber:
            return _encerrar(inscricao, S.SAIU, "saiu da lista ou voltou devolvido")
        if inscricao.posicao >= len(passos):
            return _encerrar(inscricao, S.CONCLUIDA)
        passo = passos[inscricao.posicao]
        inscricao.posicao += 1
        if passo.tipo == T.ESPERAR:
            inscricao.proxima_em = agora + timedelta(days=passo.dias or 0)
            inscricao.save(update_fields=["posicao", "proxima_em"])
            return None
        if passo.tipo == T.EMAIL:
            if passo.campanha_id:
                Envio.objects.get_or_create(campanha_id=passo.campanha_id, contato=contato)
        elif passo.tipo == T.CONDICAO:
            if not _cumpre(passo, contato):
                frase = passo.get_condicao_display()
                return _encerrar(inscricao, S.SAIU, f"não cumpriu a condição “{frase}”")
        elif passo.tipo == T.ETIQUETAR:
            if passo.etiqueta_id:
                servicos.etiquetar(contato, passo.etiqueta.nome)
        elif passo.tipo == T.TIRAR_ETIQUETA:
            if passo.etiqueta_id:
                servicos.tirar_etiqueta(contato, passo.etiqueta_id)
        elif passo.tipo == T.PONTUAR:
            pontuar(contato, passo.pontos or 0, f"fluxo “{passo.fluxo.nome}”")
        elif passo.tipo == T.FUNIL:
            _para_o_funil(passo, contato)
        elif passo.tipo == T.AVISAR:
            _avisar(passo, contato, conta)


def passos_do(fluxo):
    return list(fluxo.passos.select_related("campanha", "etiqueta", "usuario", "fluxo__criado_por").order_by("ordem", "pk"))


def processar(conta, agora=None, lote=LOTE):
    """Anda os fluxos ativos da conta. Devolve quantas inscrições andaram."""
    with usar_conta(conta):
        _inscrever_dos_segmentos()
        agora = agora or timezone.now()
        prontas = list(
            Inscricao.objects.filter(situacao=S.ATIVA, fluxo__situacao=Fluxo.Situacao.ATIVO, proxima_em__lte=agora)
            .select_related("fluxo", "contato", "contato__pessoa__empresa")
            .order_by("proxima_em", "pk")[:lote]
        )
        passos = {}
        for inscricao in prontas:
            if inscricao.fluxo_id not in passos:
                passos[inscricao.fluxo_id] = passos_do(inscricao.fluxo)
            _andar(inscricao, passos[inscricao.fluxo_id], conta, agora)
        return len(prontas)


# ------------------------------------------------------------- montar o fluxo


def exigir_parado(fluxo):
    if fluxo.ativo:
        raise RegraQuebrada("Pause o fluxo para mudar os passos.")


def _proxima_ordem(fluxo):
    ultimo = fluxo.passos.order_by("-ordem").first()
    return (ultimo.ordem + 1) if ultimo else 0


def novo_passo(fluxo, tipo, **campos):
    exigir_parado(fluxo)
    if fluxo.passos.count() >= MAXIMO_DE_PASSOS:
        raise RegraQuebrada(f"O fluxo pode ter até {MAXIMO_DE_PASSOS} passos.")
    return Passo.objects.create(fluxo=fluxo, tipo=tipo, ordem=_proxima_ordem(fluxo), **campos)


def novo_passo_de_email(fluxo, assunto, pre_cabecalho, blocos, por=None):
    exigir_parado(fluxo)
    campanha = Campanha.objects.create(
        nome=f"{fluxo.nome}: {assunto}"[:120],
        assunto=assunto,
        pre_cabecalho=pre_cabecalho,
        blocos=blocos,
        automatica=True,
        situacao=Campanha.Situacao.ENVIANDO,  # a fila só envia o que está nesta situação
        publico_nome=f"Fluxo {fluxo.nome}"[:80],
        iniciada_em=timezone.now(),
        criada_por=por,
    )
    return novo_passo(fluxo, T.EMAIL, campanha=campanha)


def mudar_email_do_passo(passo, assunto, pre_cabecalho, blocos):
    exigir_parado(passo.fluxo)
    campanha = passo.campanha
    campanha.assunto, campanha.pre_cabecalho, campanha.blocos = assunto, pre_cabecalho, blocos
    campanha.nome = f"{passo.fluxo.nome}: {assunto}"[:120]
    campanha.save()


@transaction.atomic
def mover_passo(passo, direcao):
    exigir_parado(passo.fluxo)
    passos = list(passo.fluxo.passos.order_by("ordem", "pk"))
    i = next(n for n, p in enumerate(passos) if p.pk == passo.pk)
    j = i + (-1 if direcao == "subir" else 1)
    if 0 <= j < len(passos):
        passos[i], passos[j] = passos[j], passos[i]
    for ordem, p in enumerate(passos):
        if p.ordem != ordem:
            Passo.objects.filter(pk=p.pk).update(ordem=ordem)


@transaction.atomic
def excluir_passo(passo):
    exigir_parado(passo.fluxo)
    campanha = passo.campanha
    passo.delete()
    if campanha is not None:
        if campanha.envios.exists():
            # Já saiu para alguém: o e-mail fica como registro, fora da fila.
            Campanha.objects.filter(pk=campanha.pk).update(
                situacao=Campanha.Situacao.CANCELADA, concluida_em=timezone.now()
            )
            campanha.envios.filter(situacao=Envio.Situacao.PENDENTE).update(
                situacao=Envio.Situacao.PULADO, erro="Passo excluído do fluxo"
            )
        else:
            campanha.delete()


def conferir(fluxo):
    """O que impede ligar o fluxo, em frases. Lista vazia libera."""
    faltas = []
    passos = passos_do(fluxo)
    if not passos:
        faltas.append("O fluxo não tem passos.")
    if fluxo.gatilho == Fluxo.Gatilho.ETIQUETA and fluxo.etiqueta_id is None:
        faltas.append("Escolha a etiqueta que começa o fluxo.")
    if fluxo.gatilho == Fluxo.Gatilho.SEGMENTO and fluxo.segmento_id is None:
        faltas.append("Escolha o segmento que começa o fluxo.")
    emails = [p for p in passos if p.tipo == T.EMAIL]
    if any(not p.campanha or not regras_dos_blocos.tem_conteudo(p.campanha.blocos) for p in emails):
        faltas.append("Há um e-mail sem conteúdo.")
    if emails and not Ajustes.da_conta().rodape.strip():
        faltas.append("Falta a identificação no rodapé (nome e endereço da empresa), em Ajustes.")
    if any(p.tipo == T.FUNIL for p in passos) and servicos.primeira_etapa() is None:
        faltas.append("A conta não tem funil ativo para o passo “Passar ao funil”.")
    return faltas


def ativar(fluxo, por):
    faltas = conferir(fluxo)
    if faltas:
        raise RegraQuebrada(" ".join(faltas))
    fluxo.situacao = Fluxo.Situacao.ATIVO
    fluxo.ativado_em = fluxo.ativado_em or timezone.now()
    fluxo.save(update_fields=["situacao", "ativado_em"])
    registrar(fluxo.conta, por, Registro.Acao.MARKETING, f"Ligou o fluxo “{fluxo.nome}”")


def pausar(fluxo, por):
    fluxo.situacao = Fluxo.Situacao.PAUSADO
    fluxo.save(update_fields=["situacao"])
    registrar(fluxo.conta, por, Registro.Acao.MARKETING, f"Pausou o fluxo “{fluxo.nome}”")


@transaction.atomic
def excluir(fluxo, por):
    if fluxo.ativo:
        raise RegraQuebrada("Pause o fluxo antes de excluir.")
    for passo in list(fluxo.passos.select_related("campanha")):
        excluir_passo(passo)
    nome, conta = fluxo.nome, fluxo.conta
    fluxo.delete()
    registrar(conta, por, Registro.Acao.MARKETING, f"Excluiu o fluxo “{nome}”")


def adiantar_esperas(fluxo):
    """Só para testar no computador: quem está esperando anda na próxima passagem."""
    return fluxo.inscricoes.filter(situacao=S.ATIVA).update(proxima_em=timezone.now())


# -------------------------------------------------------------- resultados


def numeros(fluxos):
    """Por fluxo: quantos estão em andamento, concluíram e saíram."""
    saida = {f.pk: {"ativas": 0, "concluidas": 0, "sairam": 0} for f in fluxos}
    linhas = (
        Inscricao.objects.filter(fluxo_id__in=saida).order_by().values_list("fluxo_id", "situacao").annotate(n=Count("pk"))
    )
    chave = {S.ATIVA: "ativas", S.CONCLUIDA: "concluidas", S.SAIU: "sairam"}
    for fluxo_id, situacao, n in linhas:
        saida[fluxo_id][chave[situacao]] = n
    return saida


# ----------------------------------------------------------------- modelo

BOAS_VINDAS = [
    (
        "{primeiro_nome}, que bom ter você por aqui",
        "O que esperar dos nossos e-mails",
        [
            {"tipo": "titulo", "texto": "Que bom ter você por aqui"},
            {
                "tipo": "texto",
                "texto": "Olá, {primeiro_nome}!\n\nObrigado por se cadastrar. Nos próximos dias você recebe mais dois "
                "e-mails curtos: um com o que costuma ajudar empresas como a sua e outro com um convite para conversar.",
            },
            {"tipo": "texto", "texto": "Se quiser adiantar o assunto, é só responder este e-mail."},
        ],
    ),
    (
        "Três perguntas que ajudam a começar",
        "Um jeito simples de organizar a conversa",
        [
            {"tipo": "titulo", "texto": "Três perguntas que ajudam a começar"},
            {
                "tipo": "texto",
                "texto": "Olá, {primeiro_nome}!\n\nAntes de qualquer proposta, gostamos de entender três coisas:\n\n"
                "1. O que mais toma tempo da sua equipe hoje?\n"
                "2. O que já foi tentado e não deu certo?\n"
                "3. Como você saberia, daqui a seis meses, que valeu a pena?",
            },
            {"tipo": "texto", "texto": "Se quiser, responda com as suas. Lemos todas."},
        ],
    ),
    (
        "{primeiro_nome}, vamos conversar?",
        "Vinte minutos, sem compromisso",
        [
            {"tipo": "titulo", "texto": "Vamos conversar?"},
            {
                "tipo": "texto",
                "texto": "Olá, {primeiro_nome}!\n\nReservamos vinte minutos para ouvir a sua situação e dizer, com "
                "franqueza, se podemos ajudar.",
            },
            {"tipo": "texto", "texto": "Responda este e-mail com dois horários que funcionam para você e nós confirmamos."},
        ],
    ),
]


@transaction.atomic
def criar_boas_vindas(por, origem=""):
    """Fluxo pronto, em rascunho: três e-mails com espera entre eles e uma etiqueta no fim."""
    nome, n = "Boas-vindas", 2
    while Fluxo.objects.filter(nome=nome).exists():
        nome, n = f"Boas-vindas ({n})", n + 1
    fluxo = Fluxo.objects.create(nome=nome, gatilho=Fluxo.Gatilho.CONTATO, origem=origem, criado_por=por)
    esperas = [2, 3]
    for i, (assunto, previa, blocos) in enumerate(BOAS_VINDAS):
        novo_passo_de_email(fluxo, assunto, previa, blocos, por)
        if i < len(esperas):
            novo_passo(fluxo, T.ESPERAR, dias=esperas[i])
    from .models import Etiqueta

    etiqueta = Etiqueta.objects.filter(nome__iexact="Recebeu as boas-vindas").first() or Etiqueta.objects.create(
        nome="Recebeu as boas-vindas"
    )
    novo_passo(fluxo, T.ETIQUETAR, etiqueta=etiqueta)
    return fluxo
