from django.apps import AppConfig


class ProspeccaoConfig(AppConfig):
    name = "prospeccao"
    verbose_name = "Prospecção"

    def ready(self):
        from nucleo.exportacao import registrar_exportador

        from .exportacao import dados_da_conta

        registrar_exportador(dados_da_conta)
