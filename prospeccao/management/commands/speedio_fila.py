from django.core.management.base import BaseCommand

from identidade.models import Conta
from prospeccao.models import Consulta
from prospeccao.servicos import processar


class Command(BaseCommand):
    help = "Anda a fila de consultas à Speedio de cada conta, dentro do teto mensal. Agende a cada poucos minutos."

    def handle(self, *args, **opcoes):
        com_fila = Consulta.todas.filter(situacao=Consulta.Situacao.FILA).values("conta_id")
        for conta in Conta.objects.filter(pk__in=com_fila, situacao=Conta.Situacao.ATIVA):
            feitas, ficaram, motivo = processar(conta)
            self.stdout.write(f"{conta.nome}: {feitas} consultas feitas, {ficaram} na fila.{f' {motivo}' if motivo else ''}")
