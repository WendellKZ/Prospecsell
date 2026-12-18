from django.shortcuts import render

from comercial import acesso as comercial
from comercial import agenda
from comercial.models import Atividade
from comercial.models import Negocio
from comercial.servicos import inicio_do_mes, resumo_do_funil
from identidade import servicos
from identidade.models import Vinculo
from nucleo.acesso import exige_conta
from nucleo.models import Registro

# O caminho do produto, para a equipe saber o que vem a seguir.
PROXIMOS = [
    ("Mais marketing", "Pontuação automática, rastreio de visitas do site e botão de WhatsApp."),
    ("Mais páginas", "Teste de duas versões da mesma página, formulário para pôr no seu site e domínio próprio."),
]


@exige_conta
def inicio(request):
    gestao = request.vinculo.perfil in (Vinculo.Perfil.ADMIN, Vinculo.Perfil.GESTOR)
    contexto = {
        "lugares": servicos.lugares(request.conta),
        "proximos": PROXIMOS,
        "gestao": gestao,
        "vende": comercial.vende(request),
    }
    if gestao:
        contexto["registros"] = Registro.objects.all()[:6]

    if contexto["vende"]:
        visiveis = comercial.negocios_visiveis(request)
        abertos = list(
            visiveis.filter(situacao=Negocio.Situacao.ABERTO).select_related("etapa", "empresa")
        )
        ganhos = list(
            visiveis.filter(
                situacao=Negocio.Situacao.GANHO, fechado_em__gte=inicio_do_mes()
            ).select_related("etapa")
        )
        sem_proxima = agenda.anotar_proxima(abertos)
        contexto["resumo"] = {**resumo_do_funil(abertos, ganhos), "sem_proxima": sem_proxima}
        minhas = agenda.listas(Atividade.objects.filter(responsavel=request.user), limite=6)
        contexto["para_hoje"] = minhas["hoje"]
        contexto["atrasadas"] = minhas["atrasadas"]
        contexto["parados"] = sorted(
            (n for n in abertos if n.parado), key=lambda n: -n.dias_na_etapa
        )[:6]
        contexto["a_fechar"] = sorted(
            (n for n in abertos if n.fechamento_previsto), key=lambda n: n.fechamento_previsto
        )[:6]
    return render(request, "inicio/inicio.html", contexto)
