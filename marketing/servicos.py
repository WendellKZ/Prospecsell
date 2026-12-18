"""O que o Marketing faz com os contatos: criar, bloquear, apagar, levar ao funil."""

import csv
import io

from django.core.exceptions import ValidationError
from django.core.validators import validate_email
from django.db import transaction
from django.db.models.functions import Lower
from django.urls import reverse
from django.utils import timezone

from comercial import servicos as comercial
from comercial.models import Empresa, Etapa, Negocio, Pessoa
from identidade.servicos import RegraQuebrada
from nucleo.models import Registro, registrar
from nucleo.tarefas import enviar_email

from .models import Bloqueio, Contato, Etiqueta, EventoDoContato, Marcacao, resumo_do_email

T = EventoDoContato.Tipo
MAXIMO_NA_IMPORTACAO = 5000
COLUNAS = {
    "email": {"email", "e-mail", "e mail", "endereco de email", "endereço de e-mail"},
    "nome": {"nome", "nome completo", "contato"},
    "telefone": {"telefone", "celular", "whatsapp", "fone"},
    "cargo": {"cargo", "funcao", "função"},
    "empresa_nome": {"empresa", "nome da empresa", "organizacao", "organização"},
}


def anotar(contato, tipo, detalhe="", campanha=None):
    return EventoDoContato.objects.create(
        contato=contato, tipo=tipo, detalhe=detalhe[:300], campanha=campanha
    )


def _bloqueio(email):
    return Bloqueio.objects.filter(resumo=resumo_do_email(email)).first()


def _bloquear(email, motivo):
    Bloqueio.objects.get_or_create(resumo=resumo_do_email(email), defaults={"motivo": motivo})


def ligar_pessoa(contato):
    """Liga o contato à pessoa do cadastro comercial com o mesmo e-mail, se houver uma."""
    if contato.pessoa_id is None and contato.email:
        contato.pessoa = Pessoa.objects.filter(email__iexact=contato.email).order_by("pk").first()
    return contato.pessoa


@transaction.atomic
def criar_contato(email, base_legal, detalhe="", origem=Contato.Origem.MANUAL, pessoa=None, **campos):
    """Cria o contato. Endereço bloqueado entra já fora dos envios."""
    contato = Contato(
        email=email,
        base_legal=base_legal,
        base_legal_detalhe=detalhe[:200],
        origem=origem,
        pessoa=pessoa,
        **campos,
    )
    bloqueio = _bloqueio(email)
    if bloqueio and bloqueio.motivo == Bloqueio.Motivo.DESCADASTRO:
        contato.descadastrado_em = bloqueio.quando
    elif bloqueio:
        contato.devolvido_em = bloqueio.quando
        contato.motivo_devolucao = "Endereço devolvido antes"
    ligar_pessoa(contato)
    contato.save()
    anotar(contato, T.CRIADO, contato.get_origem_display())
    anotar(contato, T.BASE_LEGAL, f"{contato.get_base_legal_display()}. {detalhe}".strip())
    from . import fluxos

    fluxos.ao_criar_contato(contato)
    return contato


def mudar_base_legal(contato, base_legal, detalhe):
    if (contato.base_legal, contato.base_legal_detalhe) == (base_legal, detalhe):
        return
    contato.base_legal = base_legal
    contato.base_legal_detalhe = detalhe[:200]
    contato.base_legal_em = timezone.now()
    contato.save(update_fields=["base_legal", "base_legal_detalhe", "base_legal_em", "atualizado_em"])
    anotar(contato, T.BASE_LEGAL, f"{contato.get_base_legal_display()}. {detalhe}".strip())


@transaction.atomic
def descadastrar(contato, detalhe="", campanha=None):
    """Tira o contato dos envios. Devolve False se ele já estava fora."""
    if contato.descadastrado_em:
        return False
    contato.descadastrado_em = timezone.now()
    contato.save(update_fields=["descadastrado_em", "atualizado_em"])
    _bloquear(contato.email, Bloqueio.Motivo.DESCADASTRO)
    anotar(contato, T.DESCADASTRO, detalhe, campanha)
    return True


@transaction.atomic
def recadastrar(contato, detalhe, por):
    """Volta a enviar para quem saiu. Só com um pedido novo da pessoa, que fica anotado."""
    if not contato.descadastrado_em:
        return
    if not detalhe.strip():
        raise RegraQuebrada("Descreva como a pessoa pediu para voltar a receber.")
    contato.descadastrado_em = None
    contato.base_legal = Contato.BaseLegal.CONSENTIMENTO
    contato.base_legal_detalhe = detalhe.strip()[:200]
    contato.base_legal_em = timezone.now()
    contato.save()
    if not contato.devolvido_em:
        Bloqueio.objects.filter(resumo=resumo_do_email(contato.email)).delete()
    anotar(contato, T.RECADASTRO, detalhe.strip())
    registrar(contato.conta, por, Registro.Acao.MARKETING, f"Voltou a enviar e-mails para {contato.email}")


@transaction.atomic
def marcar_devolvido(contato, motivo="", campanha=None):
    if contato.devolvido_em:
        return False
    contato.devolvido_em = timezone.now()
    contato.motivo_devolucao = motivo[:200]
    contato.save(update_fields=["devolvido_em", "motivo_devolucao", "atualizado_em"])
    _bloquear(contato.email, Bloqueio.Motivo.DEVOLVIDO)
    anotar(contato, T.DEVOLVIDO, motivo, campanha)
    return True


@transaction.atomic
def desfazer_devolucao(contato, por):
    """Para o endereço que foi corrigido ou marcado por engano."""
    if not contato.devolvido_em:
        return
    contato.devolvido_em = None
    contato.motivo_devolucao = ""
    contato.save(update_fields=["devolvido_em", "motivo_devolucao", "atualizado_em"])
    if not contato.descadastrado_em:
        Bloqueio.objects.filter(resumo=resumo_do_email(contato.email)).delete()
    registrar(contato.conta, por, Registro.Acao.MARKETING, f"Tirou a marca de devolvido de {contato.email}")


def marcar_devolvidos(texto):
    """Marca como devolvidos os e-mails colados (um por linha, vírgula ou ponto e vírgula)."""
    enderecos = {p.strip().lower() for p in texto.replace(";", "\n").replace(",", "\n").splitlines() if p.strip()}
    marcados = 0
    for contato in Contato.objects.filter(email__in=enderecos):
        marcados += marcar_devolvido(contato, "Informado pela equipe")
    return marcados, len(enderecos)


def mudar_email(contato, novo):
    """E-mail novo é endereço novo: confere o bloqueio dele."""
    contato.email = novo
    bloqueio = _bloqueio(novo)
    if bloqueio and bloqueio.motivo == Bloqueio.Motivo.DESCADASTRO and not contato.descadastrado_em:
        contato.descadastrado_em = bloqueio.quando
    if bloqueio and bloqueio.motivo == Bloqueio.Motivo.DEVOLVIDO and not contato.devolvido_em:
        contato.devolvido_em = bloqueio.quando
    contato.pessoa = None
    ligar_pessoa(contato)


# ---------------------------------------------------------------- etiquetas


def etiquetar(contato, nome):
    nome = " ".join(nome.split())[:40]
    if not nome:
        return None
    etiqueta = Etiqueta.objects.filter(nome__iexact=nome).first() or Etiqueta.objects.create(nome=nome)
    _, nova = Marcacao.objects.get_or_create(contato=contato, etiqueta=etiqueta)
    if nova:
        from . import fluxos

        fluxos.ao_etiquetar(contato, etiqueta)
    return etiqueta


def tirar_etiqueta(contato, etiqueta_id):
    Marcacao.objects.filter(contato=contato, etiqueta_id=etiqueta_id).delete()


# -------------------------------------------------------------------- LGPD


def dados_do_titular(contato):
    """Tudo o que a conta guarda sobre a pessoa, para entregar a ela quando pedir."""

    def data(valor):
        return valor.isoformat() if valor else None

    return {
        "email": contato.email,
        "nome": contato.nome,
        "telefone": contato.telefone,
        "cargo": contato.cargo,
        "empresa": contato.empresa_nome or (contato.pessoa.empresa.nome if contato.pessoa else ""),
        "origem": contato.get_origem_display(),
        "base_legal": contato.get_base_legal_display(),
        "base_legal_como": contato.base_legal_detalhe,
        "base_legal_em": data(contato.base_legal_em),
        "descadastrado_em": data(contato.descadastrado_em),
        "devolvido_em": data(contato.devolvido_em),
        "entrou_em": data(contato.criado_em),
        "pontos": contato.pontos,
        "etiquetas": [m.etiqueta.nome for m in contato.marcacoes.select_related("etiqueta")],
        "historico": [
            {"quando": data(e.quando), "o_que": e.get_tipo_display(), "detalhe": e.detalhe}
            for e in contato.eventos.order_by("quando", "pk")
        ],
        # O que a pessoa enviou pelos formulários das páginas.
        "formularios": [
            {"quando": data(r.quando), "formulario": r.formulario.nome, "consentiu": r.consentiu, "dados": r.dados}
            for r in contato.respostas.select_related("formulario").order_by("quando", "pk")
        ],
    }


def exportar_titular(contato, por):
    dados = dados_do_titular(contato)
    anotar(contato, T.EXPORTADO, f"Por {por.nome or por.email}")
    registrar(contato.conta, por, Registro.Acao.EXPORTOU, f"Exportou os dados do contato {contato.email}")
    return dados


@transaction.atomic
def excluir_contato(contato, por):
    """Apaga o contato e o histórico dele. O bloqueio de envio (só o resumo) fica."""
    email, conta = contato.email, contato.conta
    contato.delete()
    registrar(conta, por, Registro.Acao.EXCLUIU, f"Excluiu o contato {email} do Marketing")


def registrar_exportacao(conta, por, quantos):
    registrar(conta, por, Registro.Acao.EXPORTOU, f"Exportou {quantos} contatos do Marketing")


# -------------------------------------------------------------- importação


def _coluna(titulo):
    titulo = " ".join(titulo.strip().lower().replace("_", " ").split())
    for campo, nomes in COLUNAS.items():
        if titulo in nomes:
            return campo
    return None


def ler_planilha(conteudo):
    """Lê o CSV (vírgula ou ponto e vírgula). Devolve as linhas como dicionários."""
    try:
        texto = conteudo.decode("utf-8-sig")
    except UnicodeDecodeError:
        texto = conteudo.decode("latin-1")
    primeira = texto.splitlines()[0] if texto.strip() else ""
    separador = ";" if primeira.count(";") > primeira.count(",") else ","
    leitor = csv.reader(io.StringIO(texto), delimiter=separador)
    cabecalho = next(leitor, None)
    if not cabecalho:
        raise RegraQuebrada("A planilha está vazia.")
    campos = [_coluna(titulo) for titulo in cabecalho]
    if "email" not in campos:
        raise RegraQuebrada("Não achei a coluna de e-mail. A primeira linha precisa ter o título E-mail.")
    linhas = []
    for valores in leitor:
        linha = {c: v.strip() for c, v in zip(campos, valores) if c and v.strip()}
        if linha:
            linhas.append(linha)
        if len(linhas) > MAXIMO_NA_IMPORTACAO:
            raise RegraQuebrada(f"A planilha pode ter até {MAXIMO_NA_IMPORTACAO} linhas por vez.")
    return linhas


def importar(linhas, base_legal, detalhe, etiqueta="", por=None, conta=None):
    """Cria os contatos novos e completa os campos vazios dos que já existem."""
    resultado = {"novos": 0, "completados": 0, "invalidos": 0, "repetidos": 0, "bloqueados": 0}
    existentes = {c.email: c for c in Contato.objects.all()}
    vistos = set()
    marcar = []
    for linha in linhas:
        email = linha.get("email", "").lower()
        try:
            validate_email(email)
        except ValidationError:
            resultado["invalidos"] += 1
            continue
        if email in vistos:
            resultado["repetidos"] += 1
            continue
        vistos.add(email)
        campos = {c: linha[c][:160] for c in ("nome", "telefone", "cargo", "empresa_nome") if linha.get(c)}
        contato = existentes.get(email)
        if contato is None:
            contato = criar_contato(email, base_legal, detalhe, Contato.Origem.IMPORTACAO, **campos)
            resultado["novos"] += 1
            if not contato.pode_receber:
                resultado["bloqueados"] += 1
        else:
            vazios = {c: v for c, v in campos.items() if not getattr(contato, c)}
            if vazios:
                for campo, valor in vazios.items():
                    setattr(contato, campo, valor)
                contato.save()
                resultado["completados"] += 1
        marcar.append(contato)
    if etiqueta.strip():
        for contato in marcar:
            etiquetar(contato, etiqueta)
    if por is not None and conta is not None:
        registrar(conta, por, Registro.Acao.MARKETING, f"Importou {resultado['novos']} contatos para o Marketing")
    return resultado


def pessoas_fora_do_marketing():
    """Pessoas do cadastro comercial com e-mail que ainda não são contatos."""
    ja = Contato.objects.values("email")
    return (
        Pessoa.objects.exclude(email="")
        .annotate(email_minusculo=Lower("email"))
        .exclude(email_minusculo__in=ja)
        .select_related("empresa")
        .order_by("nome", "pk")
    )


def trazer_do_cadastro(pessoas, base_legal, detalhe):
    """Transforma pessoas do cadastro comercial em contatos. Devolve quantos criou."""
    criados = 0
    existentes = set(Contato.objects.values_list("email", flat=True))
    for pessoa in pessoas:
        email = pessoa.email.strip().lower()
        if not email or email in existentes:
            continue
        existentes.add(email)
        criar_contato(
            email,
            base_legal,
            detalhe,
            Contato.Origem.CADASTRO,
            pessoa=pessoa,
            nome=pessoa.nome,
            telefone=pessoa.telefone,
            cargo=pessoa.cargo,
            empresa_nome=pessoa.empresa.nome,
        )
        criados += 1
    return criados


# ------------------------------------------------------------------- funil


def primeira_etapa():
    return Etapa.objects.filter(funil__ativo=True).order_by("funil__ordem", "funil_id", "ordem", "pk").first()


@transaction.atomic
def passar_ao_funil(contato, por, titulo, empresa_nome="", responsavel=None, observacoes=""):
    """Cria o negócio (e a empresa e a pessoa, se faltarem) a partir do contato."""
    etapa = primeira_etapa()
    if etapa is None:
        raise RegraQuebrada("A conta não tem funil ativo. Peça ao administrador para criar um.")
    pessoa = contato.pessoa
    if pessoa is None:
        nome = " ".join(empresa_nome.split())
        if not nome:
            raise RegraQuebrada("Informe a empresa do contato.")
        empresa = Empresa.objects.filter(nome__iexact=nome).order_by("pk").first()
        if empresa is None:
            empresa = Empresa.objects.create(nome=nome[:160], responsavel=responsavel)
        pessoa = Pessoa.objects.create(
            empresa=empresa,
            nome=contato.nome or contato.email.split("@")[0],
            cargo=contato.cargo,
            email=contato.email,
            telefone=contato.telefone,
        )
        contato.pessoa = pessoa
        contato.save(update_fields=["pessoa", "atualizado_em"])
    negocio = Negocio.objects.create(
        titulo=titulo[:160],
        empresa=pessoa.empresa,
        pessoa=pessoa,
        funil=etapa.funil,
        etapa=etapa,
        responsavel=responsavel,
        origem=Negocio.Origem.MARKETING,
        observacoes=observacoes,
    )
    comercial.anotar_criacao(negocio, por)
    anotar(contato, T.FUNIL, f"Negócio “{negocio.titulo}”")
    quem = (por.nome or por.email) if por is not None else "Um fluxo de automação"
    if responsavel is not None and responsavel.pk != getattr(por, "pk", None) and responsavel.email:
        from .envio import endereco

        enviar_email.enqueue(
            f"Novo negócio vindo do marketing: {negocio.titulo}",
            f"{quem} passou um contato do marketing para você.\n\n"
            f"Negócio: {negocio.titulo}\nEmpresa: {pessoa.empresa.nome}\n"
            f"Pessoa: {pessoa.nome} ({contato.email})\n\n"
            f"Abrir: {endereco(reverse('comercial:negocio', args=[negocio.pk]))}\n",
            responsavel.email,
        )
    return negocio
