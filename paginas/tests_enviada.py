"""A imagem mexida com o mouse (largura e posição livres) e a página enviada pronta, em arquivo."""

import io
import json
import zipfile

from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client
from django.urls import reverse
from PIL import Image

from identidade.servicos import RegraQuebrada
from marketing.models import Contato
from nucleo.apoio_testes import entrar_em
from nucleo.contexto import usar_conta

from . import blocos as regras
from . import enviada, imagens, servicos
from .models import Formulario, Imagem, Pagina, Resposta
from .tests import BLOCOS, BasePaginas, ficha

FIGURA = {"tipo": "imagem", "src": "https://exemplo.test/arte.png", "alt": "Arte da campanha de frotas"}


class ImagemPeloMouseTests(BasePaginas):
    """O mouse grava "Personalizado": a largura em % do conteúdo e a posição de 0 a 100."""

    def no_ar(self, blocos):
        with usar_conta(self.aurora):
            self.pagina.blocos = self.pagina.publicados = regras.limpar(blocos)
            self.pagina.save()
        return Client().get(self.url()).content.decode()

    def test_largura_e_posicao_livres_viram_classes(self):
        figura = dict(FIGURA, largura="livre", largura_livre="37", alinhamento="livre", posicao_livre=82)
        limpo = regras.limpar([figura])[0]
        self.assertEqual((limpo["largura_livre"], limpo["posicao_livre"]), (37, 82))
        html = self.no_ar([BLOCOS[0], figura] + BLOCOS[3:])
        self.assertIn('class="pg-secao pg-figura l-livre w-37 a-livre x-82"', html)
        self.assertNotIn("data-n=", html)  # a marca do editor não vai para a página pública
        self.assertNotIn("style=", html)   # a política da página não aceita estilo embutido

    def test_numero_fora_do_limite_ou_que_nao_e_numero(self):
        casos = [("5", 10), ("400", 100), ("abc", 50), ("", 50), (None, 50), ("33,6", 34), (1e400, 50)]
        for bruto, esperado in casos:
            limpo = regras.limpar([dict(FIGURA, largura="livre", largura_livre=bruto)])[0]
            self.assertEqual(limpo["largura_livre"], esperado, repr(bruto))
        limpo = regras.limpar([dict(FIGURA, alinhamento="livre", posicao_livre="-20")])[0]
        self.assertEqual(limpo["posicao_livre"], 0)

    def test_tamanho_pronto_nao_carrega_a_classe_do_numero(self):
        html = self.no_ar([BLOCOS[0], dict(FIGURA, largura="pequena", largura_livre=80, alinhamento="direita", posicao_livre=10)] + BLOCOS[3:])
        self.assertIn('class="pg-secao pg-figura l-pequena a-direita"', html)

    def test_as_classes_existem_no_estilo_da_pagina(self):
        from django.contrib.staticfiles import finders

        estilo = open(finders.find("ps/css/pagina.css"), encoding="utf-8").read()
        for classe in (".pg .w-10{--w:10}", ".pg .w-100{--w:100}", ".pg .x-0{--x:0}", ".pg .x-100{--x:100}"):
            self.assertIn(classe, estilo)
        self.assertIn(".pg-figura.l-livre .pg-largura > *", estilo)

    def test_numero_sem_uso_nao_conta_como_mudanca(self):
        with usar_conta(self.aurora):
            self.pagina.publicados = [BLOCOS[0], FIGURA] + BLOCOS[3:]
            self.pagina.blocos = regras.limpar(self.pagina.publicados)  # ganha os campos novos, com o padrão
            self.pagina.save()
            self.assertFalse(self.pagina.tem_mudancas)
            self.pagina.blocos = regras.limpar([BLOCOS[0], dict(FIGURA, largura="livre", largura_livre=40)] + BLOCOS[3:])
            self.assertTrue(self.pagina.tem_mudancas)

    def test_previa_do_editor_marca_cada_bloco_com_a_posicao_dele(self):
        entrar_em(self.client, self.mel, self.aurora)
        blocos = [BLOCOS[0], {"tipo": "imagem", "src": ""}, dict(FIGURA, largura="livre", largura_livre=60)]
        resposta = self.client.post(reverse("paginas:previa_do_editor", args=[self.pagina.pk]), {"blocos": json.dumps(blocos)})
        html = resposta.content.decode()
        self.assertIn('<header data-n="0" data-tipo="topo" class="pg-topo', html)
        self.assertIn('<section data-n="2" data-tipo="imagem" class="pg-secao pg-figura l-livre w-60', html)  # o bloco vazio (1) não aparece
        self.assertNotIn('data-n="1"', html)

    def test_editor_carrega_o_arraste_e_os_campos_de_numero(self):
        entrar_em(self.client, self.mel, self.aurora)
        editor = self.client.get(reverse("paginas:pagina_editar", args=[self.pagina.pk]) + "?lista=1")
        self.assertContains(editor, "paginas_arrastar.js")
        self.assertContains(editor, "data-previa-camada")
        campos = {c[0]: c for c in regras.definicoes()["imagem"]["campos"]}
        self.assertEqual(campos["largura_livre"][2:], ["numero", "", 0, [10, 100, 50, "largura"]])
        self.assertEqual(campos["posicao_livre"][5], [0, 100, 50, "alinhamento"])


def png(tamanho=(300, 200), cor=(15, 81, 50)):
    saida = io.BytesIO()
    Image.new("RGB", tamanho, cor).save(saida, "PNG")
    return saida.getvalue()


def pacote(arquivos, nome="pagina.zip"):
    saida = io.BytesIO()
    with zipfile.ZipFile(saida, "w", zipfile.ZIP_DEFLATED) as z:
        for caminho, conteudo in arquivos.items():
            z.writestr(caminho, conteudo)
    return SimpleUploadedFile(nome, saida.getvalue(), content_type="application/zip")


def solto(html, nome="pagina.html"):
    return SimpleUploadedFile(nome, html.encode(), content_type="text/html")


PAGINA = """<!DOCTYPE html><html lang="pt-BR"><head><meta charset="utf-8">
<title>Gestão de frotas sem planilha para transportadoras</title>
<meta name="viewport" content="width=device-width"><meta name="description" content="Veja em 15 minutos como reduzir o custo por quilômetro.">
<link rel="stylesheet" href="css/estilo.css"><style>.selo{color:red}</style>
<script>window.rodou = 1</script><script src="https://exemplo.test/pixel.js"></script></head>
<body class="lp" onload="x()"><h1 onclick="y()">Custo por quilômetro sob controle</h1>
<img class="capa" src="img/Capa%20Frota.png" alt="Caminhão na estrada">
<a class="botao" href="https://wa.me/5511999990000" target="_blank">WhatsApp</a>
<form action="https://outro.test/leads" method="get">
<input type="hidden" name="token" value="abc">
<input type="text" name="your-name" required><input type="email" name="EMAIL_ADDRESS"><input type="tel" name="phone">
<label><input type="checkbox" name="aceito_lgpd" value="sim"> Aceito</label><button>Agendar</button></form>
</body></html>"""
ESTILO = "body{margin:0}.topo{background:url(../img/Capa%20Frota.png)}"


class LimpezaTests(BasePaginas):
    """O arquivo nunca é servido como chegou: só passa o que está na lista de permitidos."""

    def limpar(self, corpo, anexos=None):
        return enviada.limpar(f"<html><head><title>T</title></head><body>{corpo}</body></html>", anexos or {}, "", lambda c, d: "/p/i/" + "a" * 24 + ".webp")

    def test_script_evento_e_endereco_de_script_nao_passam(self):
        ataques = [
            "<script>alert(1)</script>",
            "<SCRIPT SRC=//x.test/a.js></SCRIPT>",
            '<img src="https://x.test/a.png" onerror="alert(1)">',
            '<a href="javascript:alert(1)">a</a>',
            '<a href=" JaVaScRiPt:alert(1)">a</a>',
            '<a href="data:text/html,<script>alert(1)</script>">a</a>',
            '<iframe src="https://x.test"></iframe>',
            '<iframe srcdoc="<script>alert(1)</script>"></iframe>',
            '<object data="x.swf"></object><embed src="x.swf">',
            '<svg><script>alert(1)</script><a xlink:href="javascript:alert(1)"><circle r="5" onload="alert(1)"/></a></svg>',
            '<svg><foreignObject><iframe src="x"></iframe></foreignObject></svg>',
            '<svg><use href="https://x.test/a.svg#x"/></svg>',
            '<form><button formaction="javascript:alert(1)">x</button></form>',
            '<div style="background:url(javascript:alert(1));width:expression(alert(1))">x</div>',
            "<style>@import 'http://x.test/a.css'; a{behavior:url(x.htc)} </style><b>x</b>",
            "<style></style><script>alert(1)</script><b>x</b>",
            '<base href="https://x.test/"><b>x</b>',
            '<meta http-equiv="refresh" content="0;url=https://x.test"><b>x</b>',
            "<noscript><p>pixel</p></noscript><b>x</b>",
            "<math><mi xlink:href=\"javascript:alert(1)\">x</mi></math><b>x</b>",
            '<p>texto</p><!-- <script>alert(1)</script> -->',
            '<input type="image" src="x" onerror="alert(1)"><b>x</b>',
            '<marquee onstart="alert(1)">x</marquee>',
            '<details open ontoggle="alert(1)">x</details>',
        ]
        proibidos = ("<script", "javascript:", "onerror", "onload", "onclick", "ontoggle", "onstart", "<iframe", "<object", "<embed", "srcdoc", "formaction", "expression(", "<base", "http-equiv", "behavior", "x.test/a.svg", "<foreignobject", "<math", "alert(1)")
        for ataque in ataques:
            html = self.limpar(ataque + "<p>fim</p>")["html"].lower()
            for proibido in proibidos:
                self.assertNotIn(proibido, html, ataque)

    def test_estilo_nao_fecha_a_marca_nem_abre_comentario(self):
        html = self.limpar("<style>a{color:red}</style><p>x</p>")["html"]
        self.assertIn("<style>a{color:red}</style>", html)
        html = enviada.limpar('<body><p style="x:</style><script>alert(1)</script>">x</p><style>a::before{content:"<!--ps:campos-->"}</style></body>')["html"]
        self.assertNotIn("<script", html)
        self.assertEqual(html.count(enviada.MARCA_CAMPOS), 0)

    def test_texto_e_atributos_saem_escapados(self):
        html = self.limpar('<p title="a&quot;b">1 &lt; 2 &amp; "aspas"</p><p>&lt;script&gt;alert(1)&lt;/script&gt;</p>')["html"]
        self.assertIn('<p title="a&quot;b">1 &lt; 2 &amp; "aspas"</p>', html)
        self.assertIn("&lt;script&gt;alert(1)&lt;/script&gt;", html)

    def test_formulario_passa_a_enviar_para_ca_e_reconhece_os_campos(self):
        lido = enviada.limpar(PAGINA)
        html, notas = lido["html"], lido["notas"]
        self.assertIn(f'<form method="post" action="{enviada.MARCA_ENVIAR}">{enviada.MARCA_CAMPOS}', html)
        self.assertNotIn("outro.test", html)
        self.assertNotIn("token", html)
        for campo in ('name="nome" required', 'type="email" name="email"', 'name="telefone"', 'type="checkbox" name="consentimento"'):
            self.assertIn(campo, html)
        self.assertEqual(notas["formularios"], [{"campos": ["nome", "email", "telefone", "consentimento"], "exigidos": ["nome"]}])
        self.assertEqual(notas["titulo"], "Gestão de frotas sem planilha para transportadoras")
        self.assertTrue(notas["para_celular"])
        self.assertEqual((notas["h1"], notas["links_de_saida"]), (1, 1))
        self.assertIn('target="_blank" rel="noopener"', html)

    def test_nomes_de_campo_que_o_sistema_entende(self):
        casos = {
            "nome": ["nome", "Nome_Completo", "full-name", "first_name", "seuNome"],
            "email": ["email", "e-mail", "E_MAIL", "mail", "contact[email]"],
            "telefone": ["telefone", "phone", "WhatsApp", "celular", "tel"],
            "empresa": ["empresa", "company", "company_name", "organization"],
            "cargo": ["cargo", "job_title", "funcao"],
            "mensagem": ["mensagem", "message", "comentarios", "duvida"],
        }
        for esperado, nomes in casos.items():
            for nome in nomes:
                notas = self.limpar(f'<form><input type="text" name="{nome}"></form>')["notas"]
                self.assertEqual(notas["formularios"][0]["campos"], [esperado], nome)
        notas = self.limpar('<form><input name="cpf"><input name="email"><input name="email2"><input type="password" name="senha"><input type="file" name="doc"><textarea name="x"></textarea></form>')["notas"]
        self.assertEqual(notas["formularios"][0]["campos"], ["email", "mensagem"])
        self.assertEqual(notas["nao_guardados"], ["cpf", "email2"])
        html = self.limpar('<form><input type="password" name="senha"><input type="file" name="doc"><input name="email"></form>')["html"]
        self.assertNotIn("password", html)
        self.assertNotIn('type="file"', html)

    def test_imagens_do_pacote_vao_para_a_biblioteca_e_o_resto_e_avisado(self):
        guardadas = []

        def guardar(caminho, dados):
            guardadas.append(caminho)
            return "/p/i/" + "b" * 24 + ".webp"

        corpo = '<img src="img/a.png" alt="A"><img src="./img/a.png"><img src="IMG/A.PNG"><img src="img/falta.png"><img src="img/logo.svg"><img src="http://x.test/a.png"><img src="https://x.test/a.png" alt="de fora"><img src="data:image/png;base64,iVBORw0KGgo=">'
        lido = enviada.limpar(f"<body>{corpo}<p>x</p></body>", {"img/a.png": b"x", "img/logo.svg": None, "app.js": None}, "", guardar)
        self.assertEqual(guardadas, ["img/a.png"])  # a mesma imagem, citada três vezes, é guardada uma vez
        self.assertEqual(lido["html"].count("/p/i/" + "b" * 24), 3)
        self.assertEqual(lido["notas"]["imagens"], 5)
        self.assertEqual(lido["notas"]["sem_descricao"], 3)
        avisos = " ".join(lido["notas"]["avisos"])
        for trecho in ("falta.png", "logo.svg: formato não aceito", "sem https", "2 arquivos do .zip não são usados"):
            self.assertIn(trecho, avisos)
        self.assertNotIn("http://x.test", lido["html"])

    def test_pagina_vazia_e_recusada(self):
        for vazio in ("", "<html><head><title>x</title></head><body>  </body></html>", "<script>alert(1)</script>", "<style>a{}</style>"):
            with self.assertRaises(ValidationError, msg=vazio):
                enviada.limpar(vazio)

    def test_montar_troca_as_marcas(self):
        guardado = enviada.limpar(PAGINA)["html"]
        no_ar = enviada.montar(guardado, destino="/p/a/b/enviar/", ocultos={"ficha": 'x"y', "utm_source": "<zap>"})
        self.assertIn('action="/p/a/b/enviar/"', no_ar)
        self.assertIn('<input type="hidden" name="ficha" value="x&quot;y">', no_ar)
        self.assertIn('value="&lt;zap&gt;"', no_ar)
        self.assertIn('name="site"', no_ar)
        self.assertNotIn("Prévia do rascunho", no_ar)
        previa = enviada.montar(guardado, previa=True)
        self.assertIn("Prévia do rascunho", previa)
        self.assertNotIn('name="ficha"', previa)
        for texto in (no_ar, previa):
            self.assertNotIn("ps:campos", texto)
            self.assertNotIn("ps-enviar", texto)


class ArquivoTests(BasePaginas):
    def test_so_html_ou_zip(self):
        for nome in ("pagina.pdf", "pagina.docx", "pagina.php"):
            with self.assertRaises(ValidationError):
                enviada.ler(SimpleUploadedFile(nome, b"<p>oi</p>"))
        with self.assertRaises(ValidationError):
            enviada.ler(None)
        html, anexos, pasta = enviada.ler(solto("<p>olá ção</p>"))
        self.assertEqual((html, anexos, pasta), ("<p>olá ção</p>", {}, ""))
        html, _a, _p = enviada.ler(SimpleUploadedFile("antiga.htm", "<p>ação</p>".encode("cp1252")))
        self.assertEqual(html, "<p>ação</p>")

    def test_zip_escolhe_o_index_e_guarda_so_imagem_e_estilo(self):
        html, anexos, pasta = enviada.ler(pacote({
            "site/index.html": PAGINA, "site/outra.html": "<p>outra</p>", "site/css/estilo.css": ESTILO,
            "site/img/Capa Frota.png": png(), "site/app.js": "alert(1)", "__MACOSX/site/._index.html": "x", "site/.DS_Store": "x",
        }))
        self.assertEqual(pasta, "site")
        self.assertIn("Custo por quilômetro", html)
        self.assertEqual(sorted(anexos), ["site/app.js", "site/css/estilo.css", "site/img/Capa Frota.png", "site/outra.html"])
        self.assertIsNone(anexos["site/app.js"])
        self.assertIsNone(anexos["site/outra.html"])

    def test_zip_sem_pagina_com_varias_ou_quebrado(self):
        with self.assertRaisesMessage(ValidationError, "nenhum arquivo .html"):
            enviada.ler(pacote({"a.png": png()}))
        with self.assertRaisesMessage(ValidationError, "mais de um .html"):
            enviada.ler(pacote({"a.html": "<p>a</p>", "b.html": "<p>b</p>"}))
        with self.assertRaisesMessage(ValidationError, "não abre"):
            enviada.ler(SimpleUploadedFile("pagina.zip", b"PK\x03\x04 isto nao e um zip"))
        html, _a, _p = enviada.ler(pacote({"unica.html": "<p>só esta</p>"}))
        self.assertEqual(html, "<p>só esta</p>")

    def test_limites_do_zip(self):
        muitos = {f"img/{n}.png": b"x" for n in range(enviada.MAXIMO_DE_ARQUIVOS)}
        with self.assertRaisesMessage(ValidationError, "mais de"):
            enviada.ler(pacote({"index.html": "<p>a</p>", **muitos}))
        with self.assertRaisesMessage(ValidationError, "40 MB"):
            enviada.ler(pacote({"index.html": "<p>a</p>", "img/a.png": b"\0" * (enviada.MAXIMO_ABERTO + 1)}))
        with self.assertRaisesMessage(ValidationError, "1 MB"):
            enviada.ler(pacote({"index.html": "<p>" + "a" * enviada.MAXIMO_DO_HTML + "</p>"}))
        with self.assertRaisesMessage(ValidationError, "1 MB"):
            enviada.ler(solto("<p>" + "a" * enviada.MAXIMO_DO_HTML + "</p>"))

    def test_caminho_que_sai_do_pacote_e_ignorado(self):
        html, anexos, _p = enviada.ler(pacote({"index.html": '<img src="../../segredo.png"><p>x</p>', "../fora.png": png(), "/raiz.png": png()}))
        self.assertEqual(anexos, {})
        self.assertIn("segredo.png", " ".join(enviada.limpar(html, anexos)["notas"]["avisos"]))


class PaginaEnviadaTests(BasePaginas):
    """Do arquivo à página no ar, com o formulário entregando contatos ao Marketing."""

    def arquivo(self, **extras):
        return pacote({"site/index.html": PAGINA, "site/css/estilo.css": ESTILO, "site/img/Capa Frota.png": png(), **extras})

    def criar(self, arquivo=None, formulario=None, publicar=True):
        with usar_conta(self.aurora):
            pagina = servicos.criar_enviada("Demonstração de frota", arquivo or self.arquivo(), self.mel, self.aurora, formulario=formulario)
            if publicar:
                servicos.publicar(pagina, self.mel)
        return pagina

    def test_envio_pela_tela_cria_rascunho_com_formulario_e_imagens(self):
        entrar_em(self.client, self.mel, self.aurora)
        tela = self.client.get(reverse("paginas:pagina_enviar"))
        self.assertContains(tela, 'enctype="multipart/form-data"')
        resposta = self.client.post(reverse("paginas:pagina_enviar"), {"nome": "Demonstração de frota", "arquivo": self.arquivo()})
        with usar_conta(self.aurora):
            pagina = Pagina.objects.get(nome="Demonstração de frota")
            self.assertRedirects(resposta, reverse("paginas:pagina", args=[pagina.pk]))
            self.assertTrue(pagina.enviada)
            self.assertEqual((pagina.situacao, pagina.endereco, pagina.arquivo_nome), ("rascunho", "demonstracao-de-frota", "pagina.zip"))
            self.assertEqual(pagina.titulo_busca, "Gestão de frotas sem planilha para transportadoras")
            self.assertEqual((pagina.formulario.campos, pagina.formulario.obrigatorios), (["nome", "telefone"], ["nome"]))
            imagem = Imagem.objects.get()
            self.assertEqual(imagem.nome, "Capa Frota")
            self.assertEqual(pagina.html.count(imagem.caminho), 2)  # na marca <img> e no fundo do estilo
            self.assertNotIn("<script", pagina.html)
        detalhe = self.client.get(reverse("paginas:pagina", args=[pagina.pk]))
        self.assertContains(detalhe, "Os scripts foram retirados")
        self.assertContains(detalhe, "Enviada pronta")
        self.assertNotContains(detalhe, "Refazer com o assistente")

    def test_arquivo_ruim_volta_com_o_erro_no_campo(self):
        entrar_em(self.client, self.mel, self.aurora)
        resposta = self.client.post(reverse("paginas:pagina_enviar"), {"nome": "X", "arquivo": SimpleUploadedFile("x.pdf", b"%PDF")})
        self.assertContains(resposta, "Envie um arquivo .html")
        resposta = self.client.post(reverse("paginas:pagina_enviar"), {"nome": "X"})
        self.assertEqual(resposta.status_code, 200)
        with usar_conta(self.aurora):
            self.assertFalse(Pagina.objects.filter(nome="X").exists())

    def test_quem_nao_e_do_marketing_nao_envia(self):
        entrar_em(self.client, self.carla, self.aurora)
        self.assertEqual(self.client.get(reverse("paginas:pagina_enviar")).status_code, 403)
        self.assertEqual(self.client.post(reverse("paginas:pagina_enviar"), {"nome": "X", "arquivo": self.arquivo()}).status_code, 403)
        self.assertEqual(Client().get(reverse("paginas:pagina_enviar")).status_code, 302)

    def test_no_ar_sem_script_e_com_a_politica_da_pagina_enviada(self):
        pagina = self.criar()
        resposta = Client().get(self.url(pagina) + "?utm_source=whatsapp")
        html = resposta.content.decode()
        politica = resposta["Content-Security-Policy"]
        for trecho in ("default-src 'none'", "form-action 'self'", "base-uri 'none'", "frame-ancestors 'none'", "sandbox allow-same-origin allow-forms"):
            self.assertIn(trecho, politica)
        self.assertNotIn("script-src", politica)       # sem lista de scripts: vale o "nenhum" do padrão
        self.assertNotIn("allow-scripts", politica)
        self.assertNotIn("<script", html)
        self.assertIn(f'action="{self.url(pagina)}enviar/"', html)
        self.assertIn('name="csrfmiddlewaretoken"', html)
        self.assertIn('name="utm_source" value="whatsapp"', html)
        self.assertIn("csrftoken", resposta.cookies)
        with usar_conta(self.aurora):
            self.assertEqual(servicos.numeros(pagina)["visitas"], 1)

    def test_rascunho_nao_aparece_e_publicar_poe_no_ar_a_versao_do_rascunho(self):
        pagina = self.criar(publicar=False)
        self.assertEqual(Client().get(self.url(pagina)).status_code, 404)
        with usar_conta(self.aurora):
            self.assertFalse(pagina.tem_mudancas)
            servicos.publicar(pagina, self.mel)
            self.assertFalse(pagina.tem_mudancas)
            servicos.trocar_arquivo(pagina, solto(PAGINA.replace("sob controle", "na ponta do lápis")), self.mel)
            self.assertTrue(pagina.tem_mudancas)
        self.assertContains(Client().get(self.url(pagina)), "sob controle")
        self.assertNotContains(Client().get(self.url(pagina)), "ponta do lápis")
        with usar_conta(self.aurora):
            servicos.descartar_mudancas(pagina)
            self.assertFalse(pagina.tem_mudancas)
            self.assertEqual(pagina.arquivo_nome, "pagina.zip")
            self.assertEqual(pagina.arquivo_notas["imagens"], 1)

    def test_envio_do_formulario_vira_contato_com_origem(self):
        pagina = self.criar()
        visitante = Client(enforce_csrf_checks=True)
        html = visitante.get(self.url(pagina) + "?utm_source=whatsapp&utm_campaign=frota").content.decode()
        import re

        ocultos = dict(re.findall(r'<input type="hidden" name="([^"]+)" value="([^"]*)">', html))
        self.assertEqual(sorted(ocultos), ["csrfmiddlewaretoken", "ficha", "utm_campaign", "utm_medium", "utm_source"])
        envio = {**ocultos, "ficha": ficha(), "nome": "Carla Visitante", "email": "carla@visitante.test", "telefone": "11 98888-7777", "consentimento": "on", "site": ""}
        resposta = visitante.post(self.url(pagina) + "enviar/", envio)
        self.assertRedirects(resposta, self.url(pagina) + "?ok=1", fetch_redirect_response=False)
        recado = visitante.get(self.url(pagina) + "?ok=1")
        self.assertContains(recado, "Recebemos seus dados")
        self.assertIn("script-src 'self'", recado["Content-Security-Policy"])  # a tela de recado é nossa, com a política normal
        with usar_conta(self.aurora):
            resposta = Resposta.objects.get(pagina=pagina)
            self.assertEqual(resposta.dados, {"email": "carla@visitante.test", "nome": "Carla Visitante", "telefone": "11 98888-7777"})
            self.assertTrue(resposta.consentiu)
            self.assertEqual(resposta.origem["fonte"], "whatsapp")
            self.assertTrue(Contato.objects.filter(email="carla@visitante.test").exists())
            self.assertEqual(servicos.numeros(pagina), {"visitas": 1, "envios": 1, "taxa": 1.0})

    def test_envio_sem_a_protecao_ou_com_erro_mostra_o_recado(self):
        pagina = self.criar()
        sem_csrf = Client(enforce_csrf_checks=True).post(self.url(pagina) + "enviar/", {"email": "a@b.test", "nome": "A", "ficha": ficha()})
        self.assertEqual(sem_csrf.status_code, 403)
        resposta = self.enviar(pagina=pagina, email="isto-nao-e-email", nome="")
        self.assertEqual(resposta.status_code, 400)
        self.assertContains(resposta, "Não foi possível enviar", status_code=400)
        self.assertContains(resposta, "Voltar e tentar de novo", status_code=400)
        robo = self.enviar(pagina=pagina, site="http://spam.test")
        self.assertEqual(robo.status_code, 400)
        with usar_conta(self.aurora):
            self.assertFalse(Resposta.objects.filter(pagina=pagina).exists())

    def test_previa_e_da_equipe_e_nao_envia(self):
        pagina = self.criar(publicar=False)
        self.assertEqual(Client().get(reverse("paginas:pagina_previa", args=[pagina.pk])).status_code, 302)
        entrar_em(self.client, self.mel, self.aurora)
        previa = self.client.get(reverse("paginas:pagina_previa", args=[pagina.pk]))
        self.assertContains(previa, "Prévia do rascunho")
        self.assertNotContains(previa, "csrfmiddlewaretoken")
        self.assertIn("form-action 'none'", previa["Content-Security-Policy"])
        self.assertIn("frame-ancestors 'self'", previa["Content-Security-Policy"])
        self.assertEqual(previa["X-Frame-Options"], "SAMEORIGIN")
        entrar_em(self.client, self.elisa, self.boreal)
        self.assertEqual(self.client.get(reverse("paginas:pagina_previa", args=[pagina.pk])).status_code, 404)

    def test_editar_troca_o_arquivo_e_os_ajustes(self):
        pagina = self.criar()
        entrar_em(self.client, self.mel, self.aurora)
        tela = self.client.get(reverse("paginas:pagina_editar", args=[pagina.pk]))
        self.assertContains(tela, "Trocar o arquivo")
        self.assertNotContains(tela, "data-blocos")
        dados = {"nome": "Demonstração", "endereco": "demo-frota", "formulario": pagina.formulario_id}
        self.client.post(reverse("paginas:pagina_editar", args=[pagina.pk]), dados)
        with usar_conta(self.aurora):
            pagina.refresh_from_db()
            self.assertEqual((pagina.nome, pagina.endereco), ("Demonstração", "demo-frota"))
            self.assertFalse(pagina.tem_mudancas)
        self.client.post(reverse("paginas:pagina_editar", args=[pagina.pk]), {**dados, "arquivo": solto("<title>Nova</title><h1>Versão nova</h1><a href='https://wa.me/55'>zap</a>", "nova.html")})
        with usar_conta(self.aurora):
            pagina.refresh_from_db()
            self.assertEqual((pagina.arquivo_nome, pagina.titulo_busca), ("nova.html", "Nova"))
            self.assertTrue(pagina.tem_mudancas)
        ruim = self.client.post(reverse("paginas:pagina_editar", args=[pagina.pk]), {**dados, "nome": "Não muda", "arquivo": SimpleUploadedFile("x.pdf", b"%PDF")})
        self.assertContains(ruim, "Envie um arquivo .html")
        with usar_conta(self.aurora):
            pagina.refresh_from_db()
            self.assertEqual(pagina.nome, "Demonstração")

    def test_telas_do_assistente_nao_valem_para_pagina_enviada(self):
        pagina = self.criar()
        entrar_em(self.client, self.mel, self.aurora)
        self.assertEqual(self.client.get(reverse("paginas:pagina_refazer", args=[pagina.pk])).status_code, 404)
        for rota in ("paginas:pagina_conselho", "paginas:pagina_titulo", "paginas:previa_do_editor", "paginas:previa_do_refazer"):
            self.assertEqual(self.client.post(reverse(rota, args=[pagina.pk]), {"acao": "x", "titulo": "x"}).status_code, 404, rota)
        lista = self.client.get(reverse("paginas:paginas"))
        self.assertContains(lista, "Enviar página pronta")
        self.assertContains(lista, "Enviada pronta")

    def test_o_que_impede_publicar(self):
        def impede(html, **ajustes):
            with usar_conta(self.aurora):
                pagina = servicos.criar_enviada("Teste", solto(html), self.mel, self.aurora)
                for campo, valor in ajustes.items():
                    setattr(pagina, campo, valor)
                titulos = [i["titulo"] for i in servicos.analise(pagina)["impede"]]
                pagina.delete()
            return titulos

        self.assertEqual(impede("<title>T</title><h1>Só texto</h1>"), ["A página não leva a lugar nenhum"])
        self.assertEqual(impede("<h1>Com link</h1><a href='https://wa.me/55'>zap</a>"), [])
        self.assertEqual(impede("<h1>x</h1><form><input name='nome'><button>ok</button></form>"), ["O formulário da página não tem campo de e-mail"])
        self.assertEqual(impede("<h1>x</h1><form><input name='email'></form>", formulario=None), ["Escolha o formulário"])
        with usar_conta(self.aurora):
            exigente = Formulario.objects.create(nome="Exigente", campos=["nome", "empresa"], obrigatorios=["empresa"], consentimento_obrigatorio=True)
        self.assertEqual(
            impede("<h1>x</h1><form><input name='email'><input name='nome'></form>", formulario=exigente),
            ["O formulário exige um campo que a página não tem", "Falta a caixa de aceite"],
        )
        with usar_conta(self.aurora):
            pagina = servicos.criar_enviada("Sem saída", solto("<h1>Só texto</h1>"), self.mel, self.aurora)
            with self.assertRaises(RegraQuebrada):
                servicos.publicar(pagina, self.mel)

    def test_reenviar_a_mesma_pagina_nao_repete_as_imagens(self):
        self.criar()
        self.criar()
        with usar_conta(self.aurora):
            self.assertEqual(Imagem.objects.count(), 1)
            imagem = Imagem.objects.get()
            with self.assertRaisesMessage(ValidationError, "em uso"):
                imagens.excluir(imagem)
        with usar_conta(self.boreal):
            self.assertEqual(Imagem.objects.count(), 0)

    def test_duplicar_leva_o_arquivo(self):
        pagina = self.criar()
        with usar_conta(self.aurora):
            copia = servicos.duplicar(pagina, self.mel)
            self.assertTrue(copia.enviada)
            self.assertEqual((copia.html, copia.situacao), (pagina.html, "rascunho"))
            self.assertNotEqual(copia.endereco, pagina.endereco)

    def test_pagina_de_outra_conta_nao_abre(self):
        pagina = self.criar()
        self.assertEqual(Client().get(self.url(pagina, self.boreal)).status_code, 404)
        entrar_em(self.client, self.elisa, self.boreal)
        self.assertEqual(self.client.get(reverse("paginas:pagina", args=[pagina.pk])).status_code, 404)
        self.assertEqual(self.client.get(reverse("paginas:pagina_editar", args=[pagina.pk])).status_code, 404)
