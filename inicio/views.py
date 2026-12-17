from django.shortcuts import render

from identidade import servicos
from identidade.models import Vinculo
from nucleo.acesso import exige_conta
from nucleo.models import Registro

# O caminho do produto, para a equipe saber o que vem a seguir.
PROXIMOS = [
    ("Empresas, pessoas e negócios", "O cadastro único e os funis de venda de cada equipe."),
    ("Atividades", "Tarefas, ligações e reuniões, com a próxima ação sempre à vista."),
    ("Captação com a Speedio", "Empresas buscadas e completadas pelo CNPJ."),
    ("Páginas com IA", "Formulários e landing pages montados com ajuda de IA."),
    ("Marketing", "Segmentos, e-mails, fluxos e pontuação de contatos."),
]


@exige_conta
def inicio(request):
    gestao = request.vinculo.perfil in (Vinculo.Perfil.ADMIN, Vinculo.Perfil.GESTOR)
    contexto = {
        "lugares": servicos.lugares(request.conta),
        "proximos": PROXIMOS,
        "gestao": gestao,
    }
    if gestao:
        contexto["registros"] = Registro.objects.all()[:6]
    return render(request, "inicio/inicio.html", contexto)
