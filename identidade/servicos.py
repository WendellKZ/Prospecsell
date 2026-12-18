"""Regras de contas, pessoas e convites. As telas chamam daqui; não repetem regra."""

from django.conf import settings
from django.db import transaction
from django.urls import reverse
from django.utils import timezone

from nucleo.contexto import usar_conta
from nucleo.exportacao import dados_dos_modulos
from nucleo.models import Registro, registrar
from nucleo.tarefas import enviar_email

from .models import Conta, Convite, Usuario, Vinculo, normalizar_email


class RegraQuebrada(Exception):
    """Ação recusada por uma regra. A mensagem vai para a tela."""


def convites_pendentes(conta):
    return Convite.todas.filter(
        conta=conta,
        aceito_em__isnull=True,
        cancelado_em__isnull=True,
        expira_em__gt=timezone.now(),
    )


def lugares(conta):
    """Quantas pessoas a conta tem, quantas pode ter e quanto falta."""
    ativos = Vinculo.objects.filter(conta=conta, ativo=True).count()
    pendentes = convites_pendentes(conta).count()
    livres = max(conta.limite_usuarios - ativos - pendentes, 0)
    return {
        "ativos": ativos,
        "pendentes": pendentes,
        "limite": conta.limite_usuarios,
        "livres": livres,
    }


def link_do_convite(segredo, request=None):
    caminho = reverse("identidade:convite", args=[segredo])
    if settings.PS_URL_BASE:
        return settings.PS_URL_BASE + caminho
    if request is not None:
        return request.build_absolute_uri(caminho)
    return caminho


@transaction.atomic
def convidar(conta, email, perfil, por=None, request=None):
    """Convida um e-mail para a conta. Devolve (convite, link)."""
    conta = Conta.objects.select_for_update().get(pk=conta.pk)
    email = normalizar_email(email)

    if Vinculo.objects.filter(conta=conta, usuario__email=email, ativo=True).exists():
        raise RegraQuebrada("Essa pessoa já faz parte da conta.")

    # Um convite novo para o mesmo e-mail substitui o anterior.
    convites_pendentes(conta).filter(email=email).update(cancelado_em=timezone.now())

    if lugares(conta)["livres"] < 1:
        raise RegraQuebrada(
            f"A conta chegou ao limite de {conta.limite_usuarios} usuários do plano. "
            "Desative alguém, cancele um convite ou peça um plano maior."
        )

    convite, segredo = Convite.emitir(conta, email, perfil, por)
    link = link_do_convite(segredo, request)
    registrar(
        conta,
        por,
        Registro.Acao.CONVIDOU,
        f"{email} convidado como {convite.get_perfil_display()}",
    )

    quem = getattr(por, "nome", "") or "A equipe do Prospecsell"
    corpo = (
        f"Olá!\n\n{quem} convidou você para a conta {conta.nome} no Prospecsell.\n\n"
        f"Para aceitar, abra o link abaixo. Ele vale por {settings.PS_CONVITE_DIAS} dias "
        f"e só pode ser usado uma vez:\n\n{link}\n\n"
        "Se você não esperava este convite, é só ignorar este e-mail.\n"
    )
    transaction.on_commit(
        lambda: enviar_email.enqueue(f"Convite para a conta {conta.nome}", corpo, email)
    )
    return convite, link


def cancelar_convite(convite, por):
    if not convite.pendente:
        raise RegraQuebrada("Esse convite já não está pendente.")
    convite.cancelado_em = timezone.now()
    convite.save(update_fields=["cancelado_em"])
    registrar(convite.conta, por, Registro.Acao.CONVITE_CANCELADO, f"Convite de {convite.email} cancelado")


@transaction.atomic
def aceitar(convite, usuario):
    """Põe a pessoa na conta do convite. O convite deixa de valer."""
    convite = Convite.todas.select_for_update().select_related("conta").get(pk=convite.pk)
    if not convite.pendente or not convite.conta.ativa:
        raise RegraQuebrada("Este convite não vale mais.")
    if normalizar_email(usuario.email) != convite.email:
        raise RegraQuebrada("Este convite é para outro e-mail.")

    vinculo, criado = Vinculo.objects.get_or_create(
        usuario=usuario, conta=convite.conta, defaults={"perfil": convite.perfil}
    )
    if not criado:
        vinculo.perfil = convite.perfil
        vinculo.ativo = True
        vinculo.save(update_fields=["perfil", "ativo"])

    # Quem aceita pode estar dentro de outra conta: a gravação abre a do convite.
    with usar_conta(convite.conta):
        convite.aceito_em = timezone.now()
        convite.save(update_fields=["aceito_em"])
    registrar(
        convite.conta,
        usuario,
        Registro.Acao.CONVITE_ACEITO,
        f"{usuario.nome or usuario.email} entrou como {vinculo.get_perfil_display()}",
    )
    return vinculo


def _outros_admins(vinculo):
    return (
        Vinculo.objects.filter(conta=vinculo.conta, perfil=Vinculo.Perfil.ADMIN, ativo=True)
        .exclude(pk=vinculo.pk)
        .exists()
    )


def _travar(vinculo):
    Conta.objects.select_for_update().get(pk=vinculo.conta_id)
    return Vinculo.objects.select_related("usuario", "conta").get(pk=vinculo.pk)


@transaction.atomic
def mudar_perfil(vinculo, perfil, por):
    vinculo = _travar(vinculo)
    if perfil not in Vinculo.Perfil.values:
        raise RegraQuebrada("Perfil desconhecido.")
    if vinculo.usuario_id == por.pk:
        raise RegraQuebrada("Peça a outro administrador para mudar o seu perfil.")
    if vinculo.perfil == perfil:
        return vinculo
    if vinculo.perfil == Vinculo.Perfil.ADMIN and vinculo.ativo and not _outros_admins(vinculo):
        raise RegraQuebrada("A conta precisa de pelo menos um administrador.")
    vinculo.perfil = perfil
    vinculo.save(update_fields=["perfil"])
    registrar(
        vinculo.conta,
        por,
        Registro.Acao.PERFIL,
        f"{vinculo.usuario} agora é {vinculo.get_perfil_display()}",
    )
    return vinculo


@transaction.atomic
def desativar(vinculo, por):
    vinculo = _travar(vinculo)
    if vinculo.usuario_id == por.pk:
        raise RegraQuebrada("Você não pode desativar a si mesmo.")
    if not vinculo.ativo:
        return vinculo
    if vinculo.perfil == Vinculo.Perfil.ADMIN and not _outros_admins(vinculo):
        raise RegraQuebrada("A conta precisa de pelo menos um administrador.")
    vinculo.ativo = False
    vinculo.save(update_fields=["ativo"])
    registrar(vinculo.conta, por, Registro.Acao.DESATIVOU, f"{vinculo.usuario} desativado")
    return vinculo


@transaction.atomic
def reativar(vinculo, por):
    vinculo = _travar(vinculo)
    if vinculo.ativo:
        return vinculo
    if lugares(vinculo.conta)["livres"] < 1:
        raise RegraQuebrada(
            f"A conta chegou ao limite de {vinculo.conta.limite_usuarios} usuários do plano."
        )
    vinculo.ativo = True
    vinculo.save(update_fields=["ativo"])
    registrar(vinculo.conta, por, Registro.Acao.REATIVOU, f"{vinculo.usuario} reativado")
    return vinculo


def exportar(conta):
    """Tudo o que a conta tem, num dicionário pronto para virar JSON.

    Cada módulo novo acrescenta aqui os dados dele.
    """

    def data(valor):
        return valor.isoformat() if valor else None

    dados = {
        "conta": {
            "nome": conta.nome,
            "identificador": conta.identificador,
            "plano": conta.get_plano_display(),
            "limite_usuarios": conta.limite_usuarios,
            "limite_contatos": conta.limite_contatos,
            "situacao": conta.get_situacao_display(),
            "criada_em": data(conta.criada_em),
        },
        "equipe": [
            {
                "nome": v.usuario.nome,
                "email": v.usuario.email,
                "perfil": v.get_perfil_display(),
                "ativo": v.ativo,
                "desde": data(v.criado_em),
            }
            for v in Vinculo.objects.filter(conta=conta).select_related("usuario")
        ],
        "convites": [
            {
                "email": c.email,
                "perfil": c.get_perfil_display(),
                "criado_em": data(c.criado_em),
                "expira_em": data(c.expira_em),
                "aceito_em": data(c.aceito_em),
                "cancelado_em": data(c.cancelado_em),
            }
            for c in Convite.todas.filter(conta=conta)
        ],
        "registro": [
            {
                "quando": data(r.quando),
                "quem": r.quem_nome,
                "acao": r.get_acao_display(),
                "descricao": r.descricao,
            }
            for r in Registro.todas.filter(conta=conta)
        ],
    }
    dados.update(dados_dos_modulos(conta))
    return dados


def contas_de(usuario):
    """Os vínculos ativos da pessoa, com a conta, para a tela de escolha."""
    return (
        Vinculo.objects.filter(usuario=usuario, ativo=True)
        .select_related("conta")
        .order_by("conta__nome")
    )


def usuario_do_email(email):
    return Usuario.objects.filter(email=normalizar_email(email)).first()
