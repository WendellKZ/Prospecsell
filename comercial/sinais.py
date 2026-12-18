from django.db.models.signals import post_save
from django.dispatch import receiver

from identidade.models import Conta

from . import servicos


@receiver(post_save, sender=Conta)
def conta_nova(sender, instance, created, raw=False, **kwargs):
    if created and not raw:
        servicos.preparar_conta(instance)
