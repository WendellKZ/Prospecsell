from django.apps import AppConfig


class ComercialConfig(AppConfig):
    name = "comercial"
    verbose_name = "Comercial"

    def ready(self):
        from nucleo.exportacao import registrar_exportador

        from . import sinais  # noqa: F401  (liga a preparação da conta nova)
        from .exportacao import dados_da_conta

        registrar_exportador(dados_da_conta)
