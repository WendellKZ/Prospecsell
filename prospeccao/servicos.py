"""A integração com a Speedio: conexão, fila de consultas e o que entra no cadastro."""

import csv
import io
import logging
import re
from datetime import datetime, timedelta

from django.db import transaction
from django.utils import timezone

from comercial import cnpj as regras_cnpj
from comercial import servicos as comercial
from comercial.models import UFS, Empresa, Etapa, Negocio, Pessoa
from identidade.servicos import RegraQuebrada
from nucleo import cofre
from nucleo.contexto import usar_conta
from nucleo.models import Registro, registrar

from . import speedio
from .models import Conexao, Consulta, Ficha, Lote

log = logging.getLogger("prospecsell")

S = Consulta.Situacao
VALIDADE_DO_TOKEN = timedelta(minutes=55)  # a Speedio diz uma hora; renova um pouco antes
FOLGA = timedelta(minutes=2)
LOTE_POR_PASSAGEM = 20
MAXIMO_POR_LOTE = 2000
MAXIMO_DE_TENTATIVAS = 5
MAXIMO_DE_DECISORES = 10
PAGINAS_DE_LISTA = 200


# ----------------------------------------------------------------- conexão


def conexao():
    """A conexão da conta em uso (cria desligada na primeira vez)."""
    return Conexao.objects.first() or Conexao.objects.create()


def _guardar_tokens(con, token, renovacao):
    con.token_cifrado = cofre.cifrar(token)
    con.renovacao_cifrada = cofre.cifrar(renovacao)
    con.token_ate = timezone.now() + VALIDADE_DO_TOKEN
    con.save(update_fields=["token_cifrado", "renovacao_cifrada", "token_ate"])


def _marcar_erro(con, mensagem):
    Conexao.objects.filter(pk=con.pk).update(situacao=Conexao.Situacao.ERRO, ultimo_erro=mensagem[:300])
    con.situacao, con.ultimo_erro = Conexao.Situacao.ERRO, mensagem[:300]


def _renovar(pk):
    """Troca o par de tokens. O de renovação só vale uma vez: o novo é gravado na hora,
    com a linha da conexão travada, para duas renovações não se atropelarem."""
    with transaction.atomic():
        con = Conexao.objects.select_for_update().get(pk=pk)
        try:
            renovacao = cofre.abrir(con.renovacao_cifrada)
        except cofre.SegredoIlegivel:
            renovacao = ""
        if not renovacao:
            raise speedio.NaoAutenticado("Falta o token de renovação. Refaça a conexão com a Speedio.")
        token, nova = speedio.renovar(renovacao)
        _guardar_tokens(con, token, nova)
        return token


def _token(con, forcar=False):
    """O token para usar agora. Renova sozinho quando está para vencer."""
    con.refresh_from_db()
    vence = con.token_ate is None or con.token_ate - FOLGA <= timezone.now()
    if not forcar and not vence:
        try:
            token = cofre.abrir(con.token_cifrado)
        except cofre.SegredoIlegivel:
            token = ""
        if token:
            return token
    return _renovar(con.pk)


def _chamar(con, funcao, *args, **kwargs):
    """Chama a Speedio com o token da conta. Token recusado: renova e tenta mais uma vez."""
    if con.situacao == Conexao.Situacao.DESLIGADA:
        raise RegraQuebrada("A Speedio não está ligada nesta conta.")
    try:
        try:
            return funcao(_token(con), *args, **kwargs)
        except speedio.NaoAutenticado:
            return funcao(_token(con, forcar=True), *args, **kwargs)
    except speedio.NaoAutenticado as erro:
        _marcar_erro(con, f"A Speedio recusou os tokens. Gere um par novo no painel dela e refaça a conexão. ({erro})")
        raise


def _voltou_a_funcionar(con):
    if con.situacao != Conexao.Situacao.ATIVA or con.ultimo_erro:
        Conexao.objects.filter(pk=con.pk).update(situacao=Conexao.Situacao.ATIVA, ultimo_erro="")
        con.situacao, con.ultimo_erro = Conexao.Situacao.ATIVA, ""


def conectar(token, renovacao, por):
    """Guarda os tokens (cifrados) e confere se a Speedio os aceita."""
    con = conexao()
    try:
        _guardar_tokens(con, token.strip(), renovacao.strip())
    except cofre.SemChave as erro:
        return False, str(erro)
    con.situacao = Conexao.Situacao.ATIVA
    con.ultimo_erro = ""
    con.conectada_em = timezone.now()
    con.conectada_por = por
    con.save(update_fields=["situacao", "ultimo_erro", "conectada_em", "conectada_por"])
    registrar(con.conta, por, Registro.Acao.CONFIG, "Ligou a conta à Speedio")
    return testar(con)


def testar(con):
    """Faz uma chamada que não gasta crédito. Devolve (deu certo, frase)."""
    try:
        _chamar(con, speedio.listas)
    except speedio.NaoAutenticado:
        return False, con.ultimo_erro
    except speedio.Passageiro as erro:
        return False, f"Tokens guardados, mas a Speedio não respondeu agora: {erro}"
    except speedio.Erro as erro:
        _marcar_erro(con, str(erro))
        return False, str(erro)
    _voltou_a_funcionar(con)
    return True, "Conexão com a Speedio funcionando."


def desligar(por):
    con = conexao()
    con.token_cifrado = con.renovacao_cifrada = con.ultimo_erro = ""
    con.token_ate = None
    con.situacao = Conexao.Situacao.DESLIGADA
    con.save()
    registrar(con.conta, por, Registro.Acao.CONFIG, "Desligou a conta da Speedio")


# -------------------------------------------------------------------- teto


def inicio_do_mes():
    return timezone.localtime().replace(day=1, hour=0, minute=0, second=0, microsecond=0)


def usadas_no_mes():
    return Consulta.objects.filter(cobrada=True, feita_em__gte=inicio_do_mes()).count()


def restam(con):
    return max(0, con.teto_mensal - usadas_no_mes())


# ---------------------------------------------- da Speedio para o cadastro


def _t(valor, limite=200):
    if isinstance(valor, bool) or not isinstance(valor, (str, int, float)):
        return ""
    return " ".join(str(valor).split())[:limite]


def _d(valor):
    return valor if isinstance(valor, dict) else {}


def _lista(valor):
    return [item for item in valor if isinstance(item, dict)] if isinstance(valor, list) else []


def _nota(item):
    try:
        return float(item.get("score") or 0)
    except (TypeError, ValueError):
        return 0.0


def _melhores(itens, chave, quantos=5):
    """Os valores de maior nota, sem repetir."""
    vistos, saida = set(), []
    for item in sorted(_lista(itens), key=_nota, reverse=True):
        valor = _t(item.get(chave), 120)
        if valor and valor.lower() not in vistos:
            vistos.add(valor.lower())
            saida.append(valor)
    return saida[:quantos]


def _endereco_seguro(valor):
    """Só aceita link https: o dado vem de fora e vira link na tela."""
    valor = _t(valor, 300)
    return valor if valor.startswith("https://") else ""


def _data(valor):
    """A data em dd/mm/aaaa. O que não for data fica vazio."""
    texto = _t(valor, 40)[:10]
    try:
        return datetime.strptime(texto, "%Y-%m-%d").strftime("%d/%m/%Y")
    except ValueError:
        return ""


def ler(dados):
    """Tira da resposta da Speedio só o que o sistema usa, já conferido e cortado."""
    endereco = _d(dados.get("address"))
    cnaes = _d(dados.get("cnaes"))
    faturamento = _d(dados.get("revenue"))
    contatos = _d(dados.get("additionalContactData"))
    uf = _t(endereco.get("state"), 2).upper()
    socios, divida = [], ""
    for parte in _lista(dados.get("additionalData")):
        for socio in _lista(parte.get("full_qsa")):
            nome = _t(socio.get("name"), 160)
            if nome:
                socios.append({"nome": nome, "cargo": _t(socio.get("position"), 120), "desde": _data(socio.get("dt_society_entrance"))})
        for item in _lista(_d(parte.get("pgfn_debts")).get("data")):
            divida = divida or _t(_d(item.get("dividas_totais")).get("valor"), 40)
    decisores = []
    for pessoa in _lista(_d(dados.get("administrationData")).get("decision_makers")):
        nome = _t(pessoa.get("name"), 160)
        if nome:
            decisores.append(
                {
                    "nome": nome,
                    "cargo": _t(pessoa.get("position"), 120),
                    "nivel": _t(pessoa.get("level"), 60),
                    "departamento": _t(pessoa.get("department"), 80),
                    "email": _t(pessoa.get("mchecker_email"), 254).lower(),
                    "linkedin": _endereco_seguro(pessoa.get("lkd_url")),
                }
            )
    cnae = " · ".join(p for p in (_t(cnaes.get("primaryId"), 20), _t(cnaes.get("primary"), 160)) if p)
    return {
        "cnpj": regras_cnpj.limpar(_t(dados.get("cnpj"), 30)),
        "razao_social": _t(dados.get("name")),
        "fantasia": _t(dados.get("fantasyName"), 160),
        "area": _t(dados.get("area"), 120),
        "cnae": cnae,
        "natureza": _t(dados.get("juridicalNature"), 120),
        "fundada_em": _data(dados.get("foundedAt")),
        "cidade": _t(endereco.get("city"), 120),
        "uf": uf if uf in UFS else "",
        "bairro": _t(endereco.get("neighborhood"), 120),
        "cep": _t(endereco.get("cep"), 12),
        "faturamento_cnpj": _t(faturamento.get("cnpjRevenue"), 80),
        "faturamento_empresa": _t(faturamento.get("companyRevenue"), 80),
        "total_cnpjs": dados.get("totalCnpjs") if isinstance(dados.get("totalCnpjs"), int) else None,
        "telefones": _melhores(contatos.get("phones"), "phone"),
        "emails": [e.lower() for e in _melhores(contatos.get("emails"), "email")],
        "socios": socios[:15],
        "decisores": decisores[:MAXIMO_DE_DECISORES],
        "divida_ativa": divida,
    }


def _cep(valor):
    """Os 8 números do CEP, ou vazio."""
    numeros = "".join(c for c in valor or "" if c.isdigit())
    return numeros if len(numeros) == 8 else ""


def _completar(objeto, campos):
    """Preenche só o que está vazio. Devolve os nomes dos campos que mudaram."""
    mudou = []
    for campo, valor in campos.items():
        if valor and not getattr(objeto, campo):
            setattr(objeto, campo, valor)
            mudou.append(campo)
    return mudou


def _pessoas_dos_decisores(empresa, decisores, con):
    """Decisor com e-mail vira pessoa da empresa (sem repetir quem já está no cadastro)."""
    from django.core.exceptions import ValidationError
    from django.core.validators import validate_email

    criadas = []
    for decisor in decisores:
        email = decisor["email"]
        try:
            validate_email(email)
        except ValidationError:
            continue
        if Pessoa.objects.filter(email__iexact=email).exists():
            continue
        ja = Pessoa.objects.filter(empresa=empresa, nome__iexact=decisor["nome"], email="").first()
        if ja is not None:
            ja.email = email
            ja.cargo = ja.cargo or decisor["cargo"]
            ja.save(update_fields=["email", "cargo"])
            pessoa = ja
        else:
            pessoa = Pessoa.objects.create(
                empresa=empresa,
                nome=decisor["nome"],
                cargo=decisor["cargo"],
                email=email,
                observacoes="Decisor informado pela Speedio." + (f" {decisor['linkedin']}" if decisor["linkedin"] else ""),
            )
            criadas.append(pessoa)
        if con.decisores_no_marketing:
            _contato_do_marketing(pessoa, empresa)
    return criadas


def _contato_do_marketing(pessoa, empresa):
    from marketing import servicos as marketing
    from marketing.models import Contato

    if Contato.objects.filter(email=pessoa.email.lower()).exists():
        return
    marketing.criar_contato(
        pessoa.email,
        Contato.BaseLegal.INTERESSE,
        "Decisor trazido pela Speedio para prospecção comercial.",
        Contato.Origem.SPEEDIO,
        pessoa=pessoa,
        nome=pessoa.nome,
        cargo=pessoa.cargo,
        empresa_nome=empresa.nome,
    )


@transaction.atomic
def aplicar(lido, con, empresa=None, responsavel=None):
    """Põe no cadastro o que veio da Speedio, sem trocar o que já estava preenchido.

    Devolve (empresa, é nova, pessoas criadas).
    """
    nova = False
    cnpj = lido["cnpj"] if regras_cnpj.valido(lido["cnpj"]) else ""
    if empresa is None and cnpj:
        empresa = Empresa.objects.filter(cnpj=cnpj).first()
    if empresa is None:
        nome = lido["fantasia"] or lido["razao_social"]
        if not nome:
            raise RegraQuebrada("A Speedio devolveu a empresa sem nome.")
        empresa = Empresa(nome=nome[:160], cnpj=cnpj, responsavel=responsavel)
        nova = True
    campos = {
        "razao_social": lido["razao_social"],
        "setor": lido["area"] or lido["cnae"][:120],
        "cidade": lido["cidade"],
        "uf": lido["uf"],
        "telefone": (lido["telefones"] or [""])[0][:40],
        "email": (lido["emails"] or [""])[0][:254],
        "bairro": lido["bairro"][:100],
        "cep": _cep(lido["cep"]),
    }
    if not empresa.cnpj and cnpj and not Empresa.objects.filter(cnpj=cnpj).exclude(pk=empresa.pk).exists():
        campos["cnpj"] = cnpj
    if _completar(empresa, campos) or nova:
        empresa.save()
    Ficha.objects.update_or_create(empresa=empresa, defaults={"dados": lido})
    criadas = _pessoas_dos_decisores(empresa, lido["decisores"], con)
    return empresa, nova, criadas


def _negocio_de_prospeccao(empresa, pessoas, lote):
    etapa = Etapa.objects.filter(funil__ativo=True).order_by("funil__ordem", "funil_id", "ordem", "pk").first()
    if etapa is None:
        return
    negocio = Negocio.objects.create(
        titulo=f"Prospecção: {empresa.nome}"[:160],
        empresa=empresa,
        pessoa=pessoas[0] if pessoas else None,
        funil=etapa.funil,
        etapa=etapa,
        responsavel=lote.responsavel,
        origem=Negocio.Origem.PROSPECCAO,
        observacoes=f"Veio da Speedio, na leva “{lote.nome}”.",
    )
    comercial.anotar_criacao(negocio, lote.criado_por)


# ------------------------------------------------------------------- fila


def _executar(con, consulta):
    """Faz uma consulta. Erro passageiro sobe; os outros ficam anotados na própria consulta."""
    agora = timezone.now()
    da_lista = consulta.origem == Consulta.Origem.LISTA and consulta.ref_lista and consulta.ref_empresa
    try:
        if da_lista:
            dados = _chamar(con, speedio.empresa_da_lista, consulta.ref_lista, consulta.ref_empresa)
        else:
            dados = _chamar(con, speedio.empresa_por_cnpj, consulta.cnpj)
    except speedio.NaoAchou:
        consulta.situacao, consulta.feita_em, consulta.erro = S.NAO_ACHOU, agora, ""
        consulta.save(update_fields=["situacao", "feita_em", "erro"])
        return consulta
    except (speedio.NaoAutenticado, speedio.Passageiro):
        raise
    except speedio.Erro as erro:
        consulta.situacao, consulta.feita_em, consulta.erro = S.FALHOU, agora, str(erro)[:300]
        consulta.save(update_fields=["situacao", "feita_em", "erro"])
        return consulta
    _voltou_a_funcionar(con)
    # A chamada por CNPJ já foi feita: conta para o teto mesmo que gravar dê errado.
    consulta.cobrada = not da_lista
    consulta.feita_em = agora
    consulta.save(update_fields=["cobrada", "feita_em"])
    try:
        lote = consulta.lote
        empresa, nova, pessoas = aplicar(
            ler(dados), con, consulta.empresa, lote.responsavel if lote else consulta.criada_por
        )
        if nova and lote and lote.criar_negocio:
            _negocio_de_prospeccao(empresa, pessoas, lote)
    except RegraQuebrada as erro:
        consulta.situacao, consulta.erro = S.FALHOU, str(erro)[:300]
        consulta.save(update_fields=["situacao", "erro"])
        return consulta
    consulta.situacao, consulta.empresa, consulta.erro = S.FEITA, empresa, ""
    consulta.empresa_nova, consulta.pessoas_criadas = nova, len(pessoas)
    consulta.nome = consulta.nome or empresa.nome
    consulta.save()
    return consulta


def processar(conta, quantas=LOTE_POR_PASSAGEM):
    """Anda a fila de consultas da conta. Devolve (feitas, ficaram na fila, motivo da parada)."""
    with usar_conta(conta):
        con = conexao()
        fila = Consulta.objects.filter(situacao=S.FILA)
        if not con.ativa:
            return 0, fila.count(), "A Speedio não está ligada." if fila.exists() else ""
        feitas, motivo = 0, ""
        sobra = restam(con)
        for consulta in list(fila.select_related("lote", "empresa", "criada_por").order_by("pk")[:quantas]):
            gasta = consulta.origem != Consulta.Origem.LISTA
            if gasta and sobra <= 0:
                motivo = "O teto de consultas do mês foi atingido."
                continue
            try:
                _executar(con, consulta)
            except speedio.NaoAutenticado:
                motivo = "A Speedio recusou os tokens. Refaça a conexão."
                break
            except speedio.Passageiro as erro:
                consulta.tentativas += 1
                consulta.erro = str(erro)[:300]
                if consulta.tentativas >= MAXIMO_DE_TENTATIVAS:
                    consulta.situacao, consulta.feita_em = S.FALHOU, timezone.now()
                consulta.save(update_fields=["tentativas", "erro", "situacao", "feita_em"])
                motivo = str(erro)
                break  # a Speedio está fora ou pediu para esperar: para esta passagem
            feitas += 1
            if gasta and consulta.cobrada:
                sobra -= 1
        return feitas, fila.count(), motivo


def enriquecer(empresa, por):
    """O botão da página da empresa: consulta agora e aplica. Devolve a consulta."""
    con = conexao()
    if not con.ativa:
        raise RegraQuebrada("A Speedio não está ligada nesta conta. Peça ao administrador para ligar em Configurações.")
    if not empresa.cnpj:
        raise RegraQuebrada("Informe o CNPJ da empresa para consultar a Speedio.")
    if restam(con) <= 0:
        raise RegraQuebrada(f"O teto de {con.teto_mensal} consultas do mês foi atingido.")
    consulta = Consulta.objects.create(
        cnpj=empresa.cnpj, origem=Consulta.Origem.BOTAO, empresa=empresa, nome=empresa.nome, criada_por=por
    )
    try:
        return _executar(con, consulta)
    except speedio.Erro as erro:
        consulta.situacao, consulta.erro, consulta.feita_em = S.FALHOU, str(erro)[:300], timezone.now()
        consulta.save(update_fields=["situacao", "erro", "feita_em"])
        return consulta


def ao_cadastrar(empresa, por):
    """Empresa nova com CNPJ entra na fila, se a conta pediu isso. Devolve se entrou."""
    con = Conexao.objects.first()
    if con is None or not con.ativa or not con.ao_cadastrar or not empresa.cnpj:
        return False
    Consulta.objects.create(
        cnpj=empresa.cnpj, origem=Consulta.Origem.CADASTRO, empresa=empresa, nome=empresa.nome, criada_por=por
    )
    return True


# ------------------------------------------------------------------- levas

_PEDACO = re.compile(r"[0-9A-Za-z./\-]{12,20}")


def cnpjs_do_texto(texto):
    """Os CNPJs válidos de um texto solto, na ordem, sem repetir. Devolve (válidos, quantos inválidos)."""
    validos, invalidos, vistos = [], 0, set()
    for pedaco in _PEDACO.findall(texto or ""):
        cnpj = regras_cnpj.limpar(pedaco)
        if cnpj.isdigit() and 12 <= len(cnpj) < 14:
            cnpj = cnpj.zfill(14)  # a planilha costuma comer um ou dois zeros da frente
        if len(cnpj) != 14 or not any(c.isdigit() for c in cnpj):
            continue
        if not regras_cnpj.valido(cnpj):
            invalidos += 1
        elif cnpj not in vistos:
            vistos.add(cnpj)
            validos.append(cnpj)
    return validos, invalidos


def cnpjs_da_planilha(conteudo):
    """Lê um CSV e acha os CNPJs em qualquer coluna."""
    try:
        texto = conteudo.decode("utf-8-sig")
    except UnicodeDecodeError:
        texto = conteudo.decode("latin-1")
    celulas = []
    for linha in csv.reader(io.StringIO(texto), delimiter=";" if texto.count(";") > texto.count(",") else ","):
        celulas.extend(linha)
    return cnpjs_do_texto("\n".join(celulas))


def _exigir_ligada():
    con = conexao()
    if not con.ativa:
        raise RegraQuebrada("A Speedio não está ligada nesta conta.")
    return con


@transaction.atomic
def criar_lote(cnpjs, origem, por, nome="", responsavel=None, criar_negocio=False):
    """Põe os CNPJs na fila. Quem já tem ficha da Speedio fica de fora. Devolve (lote, pulados)."""
    _exigir_ligada()
    if len(cnpjs) > MAXIMO_POR_LOTE:
        raise RegraQuebrada(f"Cada leva pode ter até {MAXIMO_POR_LOTE} CNPJs.")
    com_ficha = set(Ficha.objects.filter(empresa__cnpj__in=cnpjs).values_list("empresa__cnpj", flat=True))
    na_fila = set(Consulta.objects.filter(situacao=S.FILA, cnpj__in=cnpjs).values_list("cnpj", flat=True))
    novos = [c for c in cnpjs if c not in com_ficha and c not in na_fila]
    if not novos:
        raise RegraQuebrada("Todos estes CNPJs já foram consultados ou já estão na fila.")
    lote = Lote.objects.create(
        nome=(nome.strip() or f"{len(novos)} CNPJs em {timezone.localdate():%d/%m/%Y}")[:120],
        origem=origem,
        responsavel=responsavel,
        criar_negocio=criar_negocio,
        criado_por=por,
    )
    existentes = dict(Empresa.objects.filter(cnpj__in=novos).values_list("cnpj", "pk"))
    Consulta.objects.bulk_create(
        [
            Consulta(conta=lote.conta, cnpj=c, origem=Consulta.Origem.LOTE, lote=lote, empresa_id=existentes.get(c), criada_por=por)
            for c in novos
        ]
    )
    registrar(lote.conta, por, Registro.Acao.CONFIG, f"Pediu {len(novos)} empresas à Speedio")
    return lote, len(cnpjs) - len(novos)


def listas_da_speedio(pagina=1, busca=""):
    return _chamar(_exigir_ligada(), speedio.listas, pagina, busca)


def criar_lote_da_lista(lista_id, nome, por, responsavel=None, criar_negocio=False):
    """Traz uma lista montada na Speedio: lê as empresas dela e põe na fila (não gasta crédito)."""
    con = _exigir_ligada()
    empresas, vistos, total = [], set(), None
    for pagina in range(1, PAGINAS_DE_LISTA + 1):
        parte = _chamar(con, speedio.empresas_da_lista, lista_id, pagina)
        total = parte["total"] if parte["total"] is not None else total
        novas = [e for e in parte["empresas"] if e["id"] not in vistos]
        if not novas:
            break  # página vazia ou repetida: acabou
        for empresa in novas:
            vistos.add(empresa["id"])
            empresas.append(empresa)
        if len(empresas) >= MAXIMO_POR_LOTE or (total is not None and len(empresas) >= total):
            break
    if not empresas:
        raise RegraQuebrada("Esta lista da Speedio está vazia.")
    empresas = empresas[:MAXIMO_POR_LOTE]
    with transaction.atomic():
        lote = Lote.objects.create(
            nome=(nome.strip() or "Lista da Speedio")[:120],
            origem=Lote.Origem.LISTA,
            responsavel=responsavel,
            criar_negocio=criar_negocio,
            criado_por=por,
        )
        consultas = []
        for empresa in empresas:
            cnpj = regras_cnpj.limpar(empresa["cnpj"])
            consultas.append(
                Consulta(
                    conta=lote.conta,
                    cnpj=cnpj if regras_cnpj.valido(cnpj) else "",
                    origem=Consulta.Origem.LISTA,
                    lote=lote,
                    ref_lista=str(lista_id)[:80],
                    ref_empresa=empresa["id"],
                    nome=empresa["nome"],
                    criada_por=por,
                )
            )
        Consulta.objects.bulk_create(consultas)
        registrar(lote.conta, por, Registro.Acao.CONFIG, f"Trouxe a lista “{lote.nome}” da Speedio ({len(consultas)} empresas)")
    return lote, total


def numeros_dos_lotes(lotes):
    from django.db.models import Count, Q, Sum

    saida = {}
    linhas = Consulta.objects.filter(lote__in=lotes).order_by().values("lote_id").annotate(
        total=Count("pk"),
        fila=Count("pk", filter=Q(situacao=S.FILA)),
        feitas=Count("pk", filter=Q(situacao=S.FEITA)),
        nao_achou=Count("pk", filter=Q(situacao=S.NAO_ACHOU)),
        falharam=Count("pk", filter=Q(situacao=S.FALHOU)),
        novas=Count("pk", filter=Q(empresa_nova=True)),
        pessoas=Sum("pessoas_criadas"),
    )
    for linha in linhas:
        linha["pessoas"] = linha["pessoas"] or 0
        saida[linha["lote_id"]] = linha
    return saida
