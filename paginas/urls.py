from django.urls import path

from . import views

app_name = "paginas"

urlpatterns = [
    path("", views.paginas, name="paginas"),
    path("nova/", views.pagina_nova, name="pagina_nova"),
    path("<int:pk>/", views.pagina, name="pagina"),
    path("<int:pk>/editar/", views.pagina_editar, name="pagina_editar"),
    path("<int:pk>/previa/", views.pagina_previa, name="pagina_previa"),
    path("<int:pk>/previa-do-editor/", views.previa_do_editor, name="previa_do_editor"),
    path("<int:pk>/acao/", views.pagina_acao, name="pagina_acao"),
    path("formularios/", views.formularios, name="formularios"),
    path("formularios/novo/", views.formulario_novo, name="formulario_novo"),
    path("formularios/<int:pk>/", views.formulario, name="formulario"),
    path("formularios/<int:pk>/editar/", views.formulario_editar, name="formulario_editar"),
    path("formularios/<int:pk>/excluir/", views.formulario_excluir, name="formulario_excluir"),
    path("respostas/<int:pk>/excluir/", views.resposta_excluir, name="resposta_excluir"),
]
