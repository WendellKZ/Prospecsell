"""Uma página no ar, um rascunho do assistente e respostas de demonstração. Tudo inventado."""

from datetime import timedelta

from django.utils import timezone

import io

from django.core.files.uploadedfile import SimpleUploadedFile

from nucleo.contexto import usar_conta

from . import imagens, servicos
from .models import Formulario, NumerosDoDia, Pagina

GUIA = [
    {
        "tipo": "topo",
        "titulo": "Guia do funil de vendas: do primeiro contato ao fechamento",
        "subtitulo": "Um passo a passo para organizar as etapas, saber onde cada negócio está e parar de perder venda por esquecimento.",
        "botao": "Quero receber o guia",
    },
    {
        "tipo": "beneficios",
        "titulo": "O que você vai encontrar",
        "itens": [
            "Como desenhar as etapas do funil em uma tarde",
            "O que cobrar em cada etapa antes de avançar",
            "Como achar os negócios parados antes que esfriem",
            "Um modelo de reunião semanal de 20 minutos",
        ],
    },
    {
        "tipo": "numeros",
        "titulo": "",
        "itens": ["18 | páginas, direto ao ponto", "4 | modelos prontos para copiar", "20 min | de leitura"],
    },
    {
        "tipo": "prova",
        "texto": "Em duas semanas a equipe passou a saber, toda segunda-feira, quais negócios precisavam de atenção.",
        "autor": "Depoimento de exemplo, para mostrar o bloco",
    },
    {"tipo": "formulario", "titulo": "Receba no seu e-mail", "texto": "Enviamos o guia para o e-mail informado."},
]

# nome, e-mail, dias atrás, de onde veio
RESPOSTAS = [
    ("Sônia Arruda", "sonia@arrudaeletrica.example", 6, {"fonte": "email", "meio": "email"}),
    ("Vítor Nascimento", "vitor@nascimentofrios.example", 3, {"fonte": "whatsapp", "meio": "mensagem"}),
    ("Helena Bastos", "helena@bastosdesign.example", 1, {}),
]


def _ilustracao():
    """Uma figura de exemplo, desenhada aqui mesmo: blocos de cor num fundo claro."""
    from PIL import Image, ImageDraw

    figura = Image.new("RGB", (960, 720), "#efedf8")
    lapis = ImageDraw.Draw(figura)
    for caixa, cor in [
        ((80, 90, 520, 330), "#1e1548"), ((560, 90, 880, 330), "#ffc53d"),
        ((80, 370, 380, 630), "#ff6b4a"), ((420, 370, 880, 630), "#ffffff"),
    ]:
        lapis.rounded_rectangle(caixa, radius=36, fill=cor)
    for n, largura in enumerate((300, 220, 260)):
        lapis.rounded_rectangle((470, 430 + n * 60, 470 + largura, 456 + n * 60), radius=13, fill="#d6d0ec")
    saida = io.BytesIO()
    figura.save(saida, "PNG")
    return SimpleUploadedFile("Ilustração de exemplo.png", saida.getvalue(), content_type="image/png")

# visitas e envios por dia, do mais antigo ao mais novo
NUMEROS = [(9, 0), (14, 1), (11, 1), (18, 2), (16, 1), (7, 0), (5, 0), (21, 2), (19, 2), (23, 3), (17, 1), (20, 2), (8, 1), (12, 1)]


def semear_paginas(conta, admin):
    """Só em conta que ainda não tem página. Devolve quantas páginas criou."""
    with usar_conta(conta):
        if Pagina.objects.exists():
            return 0
        formulario = Formulario.objects.create(
            nome="Guia do funil de vendas",
            campos=["nome"],
            obrigatorios=["nome"],
            texto_botao="Quero receber o guia",
            texto_consentimento=f"Aceito receber comunicações de {conta.nome} por e-mail. Posso sair quando quiser.",
            consentimento_obrigatorio=True,
            mensagem_sucesso="Recebemos seus dados. O guia chega no seu e-mail em instantes.",
            etiqueta="Baixou o guia",
        )
        figura = imagens.guardar(_ilustracao(), admin)
        blocos = [dict(GUIA[0], imagem=figura.caminho, alt="Ilustração com blocos de cor, de exemplo")] + GUIA[1:]
        guia = Pagina.objects.create(
            nome="Guia do funil de vendas",
            endereco="guia-do-funil",
            objetivo=Pagina.Objetivo.MATERIAL,
            oferta="Guia do funil de vendas",
            publico="gestores comerciais de pequenas empresas",
            tom=Pagina.Tom.CONSULTIVO,
            titulo_busca=f"Guia do funil de vendas | {conta.nome}"[:60],
            descricao_busca="Um passo a passo para organizar as etapas do funil, achar os negócios parados e fechar mais. Receba no seu e-mail.",
            formulario=formulario,
            problema="perde venda por falta de acompanhamento",
            blocos=blocos,
            publicados=blocos,
            situacao=Pagina.Situacao.PUBLICADA,
            publicada_em=timezone.now() - timedelta(days=len(NUMEROS)),
            criado_por=admin,
        )
        hoje = timezone.localdate()
        for n, (visitas, envios) in enumerate(reversed(NUMEROS)):
            NumerosDoDia.objects.create(pagina=guia, dia=hoje - timedelta(days=n), visitas=visitas, envios=envios)
        for nome, email, dias, origem in RESPOSTAS:
            resposta = servicos.receber(formulario, {"email": email, "nome": nome}, consentiu=True, origem=origem)
            resposta.pagina = guia
            resposta.save(update_fields=["pagina"])
            type(resposta).objects.filter(pk=resposta.pk).update(quando=timezone.now() - timedelta(days=dias))

        # Um rascunho como o assistente entrega, para ver os colchetes e a nota.
        servicos.criar_com_assistente(
            "Demonstração do sistema",
            {
                "objetivo": Pagina.Objetivo.DEMONSTRACAO,
                "oferta": "Sistema de gestão comercial",
                "publico": "donos de pequenas empresas",
                "tom": Pagina.Tom.DIRETO,
                "problema": "perde venda por falta de acompanhamento",
            },
            admin,
            conta,
            cor="#0b3d91",
            cor_botao="#ffc53d",
        )
        return 2
