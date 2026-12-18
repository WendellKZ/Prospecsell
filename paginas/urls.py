from django.urls import path

from . import views

app_name = "paginas"

urlpatterns = [
    path("", views.paginas, name="paginas"),
    path("nova/", views.pagina_nova, name="pagina_nova"),
    path("nova/previa/", views.previa_da_nova, name="previa_da_nova"),
    path("enviar/", views.pagina_enviar, name="pagina_enviar"),
    path("<int:pk>/", views.pagina, name="pagina"),
    path("<int:pk>/editar/", views.pagina_editar, name="pagina_editar"),
    path("<int:pk>/previa/", views.pagina_previa, name="pagina_previa"),
    path("<int:pk>/previa-do-editor/", views.previa_do_editor, name="previa_do_editor"),
    path("<int:pk>/canvas/", views.estudio_canvas, name="estudio_canvas"),
    path("<int:pk>/rascunho/", views.estudio_rascunho, name="estudio_rascunho"),
    path("<int:pk>/acao/", views.pagina_acao, name="pagina_acao"),
    path("<int:pk>/aprovacao/", views.aprovacao_nova, name="aprovacao_nova"),
    path("<int:pk>/aprovacao/<int:aprovacao_pk>/cancelar/", views.aprovacao_cancelar, name="aprovacao_cancelar"),
    path("<int:pk>/conselho/", views.pagina_conselho, name="pagina_conselho"),
    path("<int:pk>/titulo/", views.pagina_titulo, name="pagina_titulo"),
    path("<int:pk>/refazer/", views.pagina_refazer, name="pagina_refazer"),
    path("<int:pk>/refazer/previa/", views.previa_do_refazer, name="previa_do_refazer"),
    path("imagens/", views.imagens_lista, name="imagens"),
    path("imagens/enviar/", views.imagem_enviar, name="imagem_enviar"),
    path("imagens/<int:pk>/excluir/", views.imagem_excluir, name="imagem_excluir"),
    path("formularios/", views.formularios, name="formularios"),
    path("formularios/novo/", views.formulario_novo, name="formulario_novo"),
    path("formularios/<int:pk>/", views.formulario, name="formulario"),
    path("formularios/<int:pk>/editar/", views.formulario_editar, name="formulario_editar"),
    path("formularios/<int:pk>/excluir/", views.formulario_excluir, name="formulario_excluir"),
    path("respostas/<int:pk>/excluir/", views.resposta_excluir, name="resposta_excluir"),
]
