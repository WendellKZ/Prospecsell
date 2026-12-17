from django.core.paginator import Paginator
from django.shortcuts import render

from identidade.models import Vinculo

from .acesso import exige_perfil
from .models import Registro


@exige_perfil(Vinculo.Perfil.ADMIN, Vinculo.Perfil.GESTOR)
def registro(request):
    linhas = Registro.objects.select_related("quem")
    acao = request.GET.get("acao", "")
    if acao in Registro.Acao.values:
        linhas = linhas.filter(acao=acao)
    pagina = Paginator(linhas, 50).get_page(request.GET.get("pagina"))
    return render(
        request,
        "nucleo/registro.html",
        {"pagina": pagina, "acoes": Registro.Acao.choices, "acao": acao},
    )
