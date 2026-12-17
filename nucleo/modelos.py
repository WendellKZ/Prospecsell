"""Base dos modelos que pertencem a uma conta."""

from django.db import models

from .contexto import ContaErrada, SemConta, conta_atual


class GerenteDaConta(models.Manager):
    """Só devolve as linhas da conta em uso. Sem conta, falha."""

    def get_queryset(self):
        conta = conta_atual()
        if conta is None:
            raise SemConta(
                f"{self.model.__name__}: consulta fora de uma conta. "
                "Use usar_conta(conta) ou, no painel da plataforma, o gerente 'todas'."
            )
        return super().get_queryset().filter(conta=conta)


class DaConta(models.Model):
    """Todo dado de negócio herda daqui.

    - objects: filtrado pela conta em uso (padrão em views, formulários e telas).
    - todas: sem filtro. Só para o painel da plataforma, rotas públicas com
      segredo próprio (convite) e rotinas que percorrem todas as contas.
    """

    conta = models.ForeignKey(
        "identidade.Conta",
        on_delete=models.CASCADE,
        related_name="+",
        editable=False,
    )

    objects = GerenteDaConta()
    todas = models.Manager()

    class Meta:
        abstract = True

    def save(self, *args, **kwargs):
        atual = conta_atual()
        if self.conta_id is None:
            if atual is None:
                raise SemConta(f"{type(self).__name__}: gravação fora de uma conta.")
            self.conta = atual
        elif atual is not None and self.conta_id != atual.pk:
            raise ContaErrada(
                f"{type(self).__name__}: o registro é de outra conta e não pode ser gravado aqui."
            )
        super().save(*args, **kwargs)
