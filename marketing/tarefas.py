"""Tarefas em segundo plano do Marketing."""

from django.tasks import task


@task
def enviar_fila(conta_id):
    """Anda os fluxos de automação e a fila de e-mails de uma conta.

    Devolve quantos e-mails saíram e quantos ficaram na fila.
    """
    from identidade.models import Conta

    from .envio import processar_fila
    from .fluxos import processar

    conta = Conta.objects.filter(pk=conta_id, situacao=Conta.Situacao.ATIVA).first()
    if conta is None:
        return [0, 0]
    processar(conta)
    return list(processar_fila(conta))
