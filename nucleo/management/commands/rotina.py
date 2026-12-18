from django.core.management import call_command
from django.core.management.base import BaseCommand


class Command(BaseCommand):
    help = (
        "O que o sistema faz sozinho, num comando só: anda os fluxos de marketing, envia a fila de "
        "e-mails e anda a fila da Speedio. Agende para rodar a cada poucos minutos."
    )

    def handle(self, *args, **opcoes):
        for comando in ("marketing_fila", "speedio_fila"):
            try:
                call_command(comando, stdout=self.stdout, stderr=self.stderr)
            except Exception as erro:  # noqa: BLE001 - uma parte fora do ar não para as outras
                self.stderr.write(f"{comando} falhou: {erro}")
