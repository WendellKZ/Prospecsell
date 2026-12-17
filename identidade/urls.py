from django.urls import path

from . import views

app_name = "identidade"

urlpatterns = [
    path("entrar/", views.entrar, name="entrar"),
    path("sair/", views.sair, name="sair"),
    path("contas/", views.contas, name="contas"),
    path("convite/<str:segredo>/", views.aceitar_convite, name="convite"),
    path("minha-conta/", views.minha_conta, name="minha_conta"),
    path("equipe/", views.equipe, name="equipe"),
    path("equipe/pessoas/<int:pk>/", views.equipe_pessoa, name="equipe_pessoa"),
    path("equipe/convites/<int:pk>/", views.equipe_convite, name="equipe_convite"),
    path("configuracoes/", views.configuracoes, name="configuracoes"),
    path("configuracoes/exportar/", views.exportar, name="exportar"),
    path("senha/", views.PedirSenha.as_view(), name="senha_pedir"),
    path("senha/enviada/", views.SenhaEnviada.as_view(), name="senha_enviada"),
    path("senha/nova/<uidb64>/<token>/", views.NovaSenha.as_view(), name="senha_nova"),
    path("senha/pronta/", views.SenhaPronta.as_view(), name="senha_pronta"),
]
