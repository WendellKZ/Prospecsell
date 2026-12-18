from django.db import migrations

from comercial import padroes


def preparar(apps, schema_editor):
    """As contas criadas antes desta fase ganham o funil e os motivos de perda de partida."""
    Conta = apps.get_model("identidade", "Conta")
    Funil = apps.get_model("comercial", "Funil")
    Etapa = apps.get_model("comercial", "Etapa")
    Motivo = apps.get_model("comercial", "MotivoDePerda")

    for conta in Conta.objects.all():
        if not Funil.objects.filter(conta=conta).exists():
            funil = Funil.objects.create(conta=conta, nome=padroes.FUNIL_PADRAO, ordem=1)
            for n, (nome, prob, prazo, objetivo, fazer, exigidos) in enumerate(padroes.ETAPAS_PADRAO, 1):
                Etapa.objects.create(
                    conta=conta,
                    funil=funil,
                    nome=nome,
                    ordem=n,
                    probabilidade=prob,
                    prazo_dias=prazo,
                    objetivo=objetivo,
                    o_que_fazer=fazer,
                    campos_exigidos=list(exigidos),
                )
        if not Motivo.objects.filter(conta=conta).exists():
            for n, nome in enumerate(padroes.MOTIVOS_PADRAO, 1):
                Motivo.objects.create(conta=conta, nome=nome, ordem=n)


class Migration(migrations.Migration):
    dependencies = [
        ("comercial", "0001_initial"),
        ("identidade", "0001_initial"),
    ]

    operations = [migrations.RunPython(preparar, migrations.RunPython.noop)]
