from django.apps import AppConfig


class MarketingConfig(AppConfig):
    name = "marketing"
    verbose_name = "Marketing"

    def ready(self):
        from nucleo.exportacao import registrar_exportador

        from .exportacao import dados_da_conta

        registrar_exportador(dados_da_conta)
