from django.core.management.base import BaseCommand

from identidade.models import Conta
from marketing.envio import processar_fila
from marketing.fluxos import processar
from marketing.models import Envio, Fluxo


class Command(BaseCommand):
    help = (
        "Anda os fluxos de automação e envia os e-mails de marketing que estão na fila, respeitando o "
        "teto diário de cada conta. Agende para rodar a cada poucos minutos."
    )

    def handle(self, *args, **opcoes):
        com_fila = Envio.todas.filter(situacao=Envio.Situacao.PENDENTE).values("conta_id")
        com_fluxo = Fluxo.todas.filter(situacao=Fluxo.Situacao.ATIVO).values("conta_id")
        contas = Conta.objects.filter(situacao=Conta.Situacao.ATIVA).filter(pk__in=com_fila) | Conta.objects.filter(
            situacao=Conta.Situacao.ATIVA, pk__in=com_fluxo
        )
        for conta in contas.distinct():
            andaram = processar(conta)
            enviados, ficaram = processar_fila(conta)
            self.stdout.write(f"{conta.nome}: {andaram} contatos andaram nos fluxos, {enviados} e-mails enviados, {ficaram} na fila.")
