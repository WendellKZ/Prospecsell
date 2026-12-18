from django.db import migrations


class Migration(migrations.Migration):
    """O tema fixo sai: a migração anterior já passou as cores dele para a página."""

    dependencies = [
        ("paginas", "0002_cores_imagens_assistente"),
    ]

    operations = [
        migrations.RemoveField(
            model_name="pagina",
            name="tema",
        ),
    ]
