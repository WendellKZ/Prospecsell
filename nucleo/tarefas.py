"""Tarefas em segundo plano comuns a todo o sistema."""

import logging

from django.core.mail import send_mail
from django.tasks import task

log = logging.getLogger("prospecsell")


@task
def enviar_email(assunto, corpo, para):
    """Envia um e-mail de texto. Os argumentos são simples (texto), como a fila pede.

    Atenção ao trocar o backend da fila por um que guarda os argumentos: o corpo
    pode trazer link de uso único (convite). Nesse caso, passe a guardar só o
    identificador e monte o link dentro da tarefa.
    """
    try:
        send_mail(assunto, corpo, None, [para])
    except Exception:  # o envio não pode derrubar a ação de quem convidou
        log.exception("Falha ao enviar e-mail para %s", para)
        return False
    return True
