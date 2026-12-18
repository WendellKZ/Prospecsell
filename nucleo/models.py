from django.conf import settings
from django.db import models

from .contexto import usar_conta
from .modelos import DaConta


class Registro(DaConta):
    """O que foi feito na conta, por quem e quando. Não se edita nem se apaga pela tela."""

    class Acao(models.TextChoices):
        ENTROU = "entrou", "Entrada na conta"
        CONVIDOU = "convidou", "Convite enviado"
        CONVITE_CANCELADO = "convite_cancelado", "Convite cancelado"
        CONVITE_ACEITO = "convite_aceito", "Convite aceito"
        PERFIL = "perfil", "Perfil alterado"
        DESATIVOU = "desativou", "Pessoa desativada"
        REATIVOU = "reativou", "Pessoa reativada"
        CONTA_EDITADA = "conta_editada", "Dados da conta alterados"
        EXPORTOU = "exportou", "Dados exportados"
        CONFIG = "config", "Configuração alterada"
        EXCLUIU = "excluiu", "Exclusão"
        MARKETING = "marketing", "Marketing"
        PLATAFORMA = "plataforma", "Ação da plataforma"

    quem = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="+",
    )
    # Retrato do nome na hora: o registro continua legível se a pessoa sair.
    quem_nome = models.CharField(max_length=160, blank=True)
    acao = models.CharField(max_length=32, choices=Acao.choices)
    descricao = models.CharField(max_length=300)
    quando = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ["-quando", "-pk"]
        indexes = [models.Index(fields=["conta", "-quando"])]

    def __str__(self):
        return f"{self.get_acao_display()} · {self.descricao}"


def registrar(conta, usuario, acao, descricao):
    """Grava uma linha no registro da conta indicada.

    Abre a conta de forma explícita: serve ao painel da plataforma (sem conta em
    uso) e à troca de conta (a pessoa ainda está na conta anterior).
    """
    nome = getattr(usuario, "nome", "") or getattr(usuario, "email", "") or "Plataforma"
    with usar_conta(conta):
        return Registro.objects.create(
            quem=usuario if getattr(usuario, "pk", None) else None,
            quem_nome=nome[:160],
            acao=acao,
            descricao=descricao[:300],
        )
