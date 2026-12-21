from django.urls import path

from . import views, views_atividades, views_config

app_name = "comercial"

urlpatterns = [
    path("funil/", views.funil, name="funil"),
    path("negocios/", views.negocios, name="negocios"),
    path("negocios/novo/", views.negocio_novo, name="negocio_novo"),
    path("negocios/<int:pk>/", views.negocio, name="negocio"),
    path("negocios/<int:pk>/editar/", views.negocio_editar, name="negocio_editar"),
    path("negocios/<int:pk>/mover/", views.negocio_mover, name="negocio_mover"),
    path("negocios/<int:pk>/acao/", views.negocio_acao, name="negocio_acao"),
    path("atividades/", views_atividades.atividades, name="atividades"),
    path("atividades/nova/", views_atividades.atividade_nova, name="atividade_nova"),
    path("atividades/por-vendedor/", views_atividades.atividades_relatorio, name="atividades_relatorio"),
    path("atividades/<int:pk>/", views_atividades.atividade, name="atividade"),
    path("atividades/<int:pk>/concluir/", views_atividades.atividade_concluir, name="atividade_concluir"),
    path("atividades/<int:pk>/acao/", views_atividades.atividade_acao, name="atividade_acao"),
    path("empresas/", views.empresas, name="empresas"),
    path("empresas/distribuir/", views.empresas_distribuir, name="empresas_distribuir"),
    path("empresas/nova/", views.empresa_nova, name="empresa_nova"),
    path("empresas/cnpj/", views.consulta_cnpj, name="consulta_cnpj"),
    path("empresas/<int:pk>/", views.empresa, name="empresa"),
    path("empresas/<int:pk>/editar/", views.empresa_editar, name="empresa_editar"),
    path("empresas/<int:pk>/receita/", views.empresa_receita, name="empresa_receita"),
    path("empresas/<int:pk>/excluir/", views.empresa_excluir, name="empresa_excluir"),
    path("empresas/<int:pk>/pessoas/nova/", views.pessoa_nova, name="pessoa_nova"),
    path("pessoas/", views.pessoas, name="pessoas"),
    path("pessoas/<int:pk>/editar/", views.pessoa_editar, name="pessoa_editar"),
    path("pessoas/<int:pk>/excluir/", views.pessoa_excluir, name="pessoa_excluir"),
    path("configuracoes/funis/", views_config.funis, name="config_funis"),
    path("configuracoes/funis/<int:pk>/", views_config.funil, name="config_funil"),
    path("configuracoes/funis/<int:pk>/excluir/", views_config.funil_excluir, name="config_funil_excluir"),
    path("configuracoes/funis/<int:pk>/etapas/nova/", views_config.etapa_nova, name="config_etapa_nova"),
    path("configuracoes/etapas/<int:pk>/", views_config.etapa, name="config_etapa"),
    path("configuracoes/etapas/<int:pk>/acao/", views_config.etapa_acao, name="config_etapa_acao"),
    path("configuracoes/motivos/", views_config.motivos, name="config_motivos"),
    path("configuracoes/cadastro-de-empresas/", views_config.cadastro_de_empresas, name="config_cadastro"),
]
