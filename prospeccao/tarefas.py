"""Tarefas em segundo plano da prospecção."""

from django.tasks import task


@task
def andar_fila(conta_id):
    """Anda a fila de consultas à Speedio de uma conta. Devolve [feitas, ficaram, motivo]."""
    from identidade.models import Conta

    from .servicos import processar

    conta = Conta.objects.filter(pk=conta_id, situacao=Conta.Situacao.ATIVA).first()
    if conta is None:
        return [0, 0, ""]
    return list(processar(conta))
