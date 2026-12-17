from django.conf import settings
from django.db import models


class AcaoDaPlataforma(models.Model):
    """O que a equipe do Prospecsell fez nas contas. Fica mesmo depois de a conta ser excluída."""

    quem = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+"
    )
    quem_nome = models.CharField(max_length=160)
    conta_nome = models.CharField(max_length=160)
    descricao = models.CharField(max_length=300)
    quando = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-quando", "-pk"]

    def __str__(self):
        return f"{self.conta_nome}: {self.descricao}"


def anotar(usuario, conta, descricao):
    return AcaoDaPlataforma.objects.create(
        quem=usuario,
        quem_nome=(usuario.nome or usuario.email)[:160],
        conta_nome=f"{conta.nome} ({conta.identificador})"[:160],
        descricao=descricao[:300],
    )
