from django.conf import settings
from django.core.management.base import BaseCommand
from django.db import IntegrityError, transaction
from django.urls import reverse
from django.utils import timezone

from comercial import acesso, agenda
from comercial.models import ResumoDiario
from identidade.models import Conta
from nucleo.contexto import usar_conta
from nucleo.tarefas import enviar_email


class Command(BaseCommand):
    help = (
        "Envia a cada pessoa de vendas o resumo do dia: atividades de hoje, atrasadas e negócios "
        "sem próxima atividade. Agende para rodar uma vez por dia, de manhã. Rodar de novo no "
        "mesmo dia não repete o envio."
    )

    def add_arguments(self, parser):
        parser.add_argument("--conta", help="Identificador de uma conta só.")
        parser.add_argument(
            "--de-novo", action="store_true", help="Envia mesmo para quem já recebeu hoje."
        )

    def handle(self, *args, **opcoes):
        dia = timezone.localdate()
        endereco = (settings.PS_URL_BASE + reverse("comercial:atividades")) if settings.PS_URL_BASE else ""
        contas = Conta.objects.filter(situacao=Conta.Situacao.ATIVA)
        if opcoes["conta"]:
            contas = contas.filter(identificador=opcoes["conta"])

        enviados = 0
        for conta in contas:
            # Cada conta é aberta sozinha: o resumo de uma nunca enxerga a outra.
            with usar_conta(conta):
                for pessoa in acesso.vendedores(conta):
                    resumo = agenda.resumo_do_dia(pessoa, dia)
                    if resumo is None:
                        continue
                    if not opcoes["de_novo"]:
                        try:
                            with transaction.atomic():
                                ResumoDiario.objects.create(usuario=pessoa, dia=dia)
                        except IntegrityError:
                            continue  # já recebeu hoje
                    atrasadas = len(resumo["atrasadas"])
                    enviar_email.enqueue(
                        f"Seu dia no Prospecsell: {len(resumo['hoje'])} para hoje, "
                        f"{atrasadas} {'atrasada' if atrasadas == 1 else 'atrasadas'}",
                        agenda.texto_do_resumo(pessoa, conta, resumo, endereco),
                        pessoa.email,
                    )
                    enviados += 1
        self.stdout.write(f"Resumos enviados: {enviados}")
