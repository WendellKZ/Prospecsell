"""Cores livres, imagens, o assistente que usa as respostas e aplica os conselhos, e a origem dos envios."""

import io
import json
from importlib import import_module

from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client
from django.urls import reverse
from PIL import Image

from identidade.servicos import RegraQuebrada
from nucleo.apoio_testes import entrar_em
from nucleo.contexto import usar_conta

from . import assistente, conselheiro, cores, imagens, servicos
from . import blocos as regras
from .models import Formulario, Imagem, Pagina, Resposta
from .tests import BLOCOS, BasePaginas, O


def arquivo_de_imagem(formato="PNG", tamanho=(600, 400), nome="Foto do produto.png", cor=(200, 40, 40), exif=False):
    saida = io.BytesIO()
    imagem = Image.new("RGB", tamanho, cor)
    extras = {}
    if exif:
        dados = Image.Exif()
        dados[0x010F] = "Aparelho Secreto"  # fabricante da câmera
        extras["exif"] = dados
    imagem.save(saida, formato, **extras)
    return SimpleUploadedFile(nome, saida.getvalue(), content_type=f"image/{formato.lower()}")


class CoresTests(BasePaginas):
    def test_normaliza_e_recusa_o_que_nao_e_cor(self):
        self.assertEqual(cores.normalizar("FFC53D"), "#ffc53d")
        self.assertEqual(cores.normalizar(" #1E1548 "), "#1e1548")
        for ruim in ("", "azul", "#fff", "#12345g", "1e1548;}body{display:none"):
            with self.assertRaises(ValidationError, msg=ruim):
                cores.normalizar(ruim)

    def test_texto_por_cima_sempre_da_para_ler(self):
        self.assertEqual(cores.sobre("#1e1548"), "#ffffff")
        self.assertEqual(cores.sobre("#ffc53d"), cores.TINTA)
        self.assertEqual(cores.sobre("#1c7ed6"), cores.PRETO)  # tom médio: nem branco nem a tinta chegam a 4,5
        for _nome, cor in cores.BASES + [("", "#777777"), ("", "#ffffff"), ("", "#000000")]:
            paleta = cores.paleta(cor, cor)
            self.assertGreaterEqual(cores.contraste(paleta["sobre"], cor), 4.5, cor)
            self.assertGreaterEqual(cores.contraste(paleta["sobre-suave"], cor), 4.5, cor)
            self.assertGreaterEqual(cores.contraste(paleta["sobre-acao"], cor), 4.5, cor)

    def test_arquivo_de_cores_e_publico_guardado_e_recusa_lixo(self):
        resposta = Client().get("/p/cores/0f5132-ffc53d.css")
        self.assertEqual(resposta.status_code, 200)
        self.assertEqual(resposta["Content-Type"], "text/css; charset=utf-8")
        self.assertIn("immutable", resposta["Cache-Control"])
        texto = resposta.content.decode()
        self.assertTrue(texto.startswith(".pg{--cor:#0f5132;--sobre:#ffffff;"))
        self.assertIn("--acao:#ffc53d;--sobre-acao:#1c1a2b;", texto)
        for ruim in ("zzzzzz-ffc53d", "0f5132-fff", "0f5132%7D-ffc53d"):
            self.assertEqual(Client().get(f"/p/cores/{ruim}.css").status_code, 404, ruim)

    def test_pagina_publica_carrega_as_cores_dela(self):
        with usar_conta(self.aurora):
            self.pagina.cor, self.pagina.cor_botao = "#9c36b5", "#ffffff"
            self.pagina.save()
        self.assertContains(Client().get(self.url()), 'href="/p/cores/9c36b5-ffffff.css"')

    def test_cor_invalida_volta_com_erro_no_editor(self):
        entrar_em(self.client, self.mel, self.aurora)
        resposta = self.client.post(
            reverse("paginas:pagina_editar", args=[self.pagina.pk]),
            {"nome": "Guia", "endereco": "guia", "cor": "roxo", "cor_botao": "#ffc53d", "blocos": json.dumps(BLOCOS)},
        )
        self.assertContains(resposta, "A cor da página precisa ser um código")

    def test_conselheiro_avisa_botao_que_some(self):
        with usar_conta(self.aurora):
            self.pagina.cor, self.pagina.cor_botao = "#1e1548", "#241a52"
            self.assertIn("Ajuste as cores", [i["titulo"] for i in conselheiro.analisar(self.pagina)["itens"]])
            self.pagina.cor_botao = "#fefefe"
            textos = [i["texto"] for i in conselheiro.analisar(self.pagina)["itens"]]
            self.assertTrue(any("some no fundo branco" in t for t in textos))
            self.pagina.cor_botao = "#ffc53d"
            self.assertNotIn("Ajuste as cores", [i["titulo"] for i in conselheiro.analisar(self.pagina)["itens"]])

    def test_migracao_passa_o_tema_antigo_para_as_cores(self):
        migracao = import_module("paginas.migrations.0002_cores_imagens_assistente")
        self.assertEqual(migracao.DOS_TEMAS, cores.DOS_TEMAS)
        self.assertEqual(migracao.DOS_TEMAS["verde"], ("#0f5132", "#ffc53d"))


class ImagensTests(BasePaginas):
    def setUp(self):
        super().setUp()
        entrar_em(self.client, self.mel, self.aurora)

    def enviar_imagem(self, arquivo=None, pelo_editor=True):
        cabecalhos = {"HTTP_X_REQUESTED_WITH": "fetch"} if pelo_editor else {}
        return self.client.post(reverse("paginas:imagem_enviar"), {"imagem": arquivo or arquivo_de_imagem()}, **cabecalhos)

    def test_envio_regrava_em_webp_sem_os_dados_da_foto(self):
        resposta = self.enviar_imagem(arquivo_de_imagem("JPEG", (3000, 1500), "IMG_0042-final.JPG", exif=True))
        self.assertEqual(resposta.status_code, 200)
        dados = resposta.json()
        with usar_conta(self.aurora):
            guardada = Imagem.objects.get()
            self.assertEqual(dados, {"url": guardada.caminho, "nome": "IMG 0042 final", "id": guardada.pk})
            self.assertEqual((guardada.largura, guardada.altura), (2000, 1000))  # encolhida para caber
            self.assertEqual(guardada.criado_por, self.mel)
            reaberta = Image.open(io.BytesIO(bytes(guardada.conteudo)))
            self.assertEqual(reaberta.format, "WEBP")
            self.assertEqual(len(reaberta.getexif()), 0)
            self.assertNotIn(b"Aparelho Secreto", bytes(guardada.conteudo))

    def test_imagem_e_publica_pela_chave_e_guardada_pelo_navegador(self):
        url = self.enviar_imagem().json()["url"]
        resposta = Client().get(url)
        self.assertEqual((resposta.status_code, resposta["Content-Type"]), (200, "image/webp"))
        self.assertIn("immutable", resposta["Cache-Control"])
        self.assertEqual(resposta["X-Content-Type-Options"], "nosniff")
        self.assertEqual(Client().get("/p/i/" + "0" * 24 + ".webp").status_code, 404)

    def test_recusa_o_que_nao_e_imagem_e_o_que_passa_do_tamanho(self):
        casos = [
            (SimpleUploadedFile("a.png", b"isto nao e uma imagem"), "não é uma imagem"),
            (SimpleUploadedFile("a.svg", b"<svg xmlns='http://www.w3.org/2000/svg'><script>alert(1)</script></svg>"), "não é uma imagem"),
            (arquivo_de_imagem("GIF", nome="a.gif"), "JPG, PNG ou WebP"),
            (SimpleUploadedFile("grande.png", b"x" * (imagens.MAXIMO_DE_ENVIO + 1)), "passa de 8 MB"),
        ]
        for arquivo, trecho in casos:
            resposta = self.enviar_imagem(arquivo)
            self.assertEqual(resposta.status_code, 400, arquivo.name)
            self.assertIn(trecho, resposta.json()["erro"])
        self.assertIn("Escolha a imagem", self.client.post(reverse("paginas:imagem_enviar"), HTTP_X_REQUESTED_WITH="fetch").json()["erro"])
        with usar_conta(self.aurora):
            self.assertFalse(Imagem.objects.exists())

    def test_limite_de_imagens_por_conta(self):
        with usar_conta(self.aurora), self.settings():
            antes = imagens.MAXIMO_POR_CONTA
            imagens.MAXIMO_POR_CONTA = 1
            try:
                self.assertEqual(self.enviar_imagem().status_code, 200)
                self.assertIn("já tem 1 imagens", self.enviar_imagem().json()["erro"])
            finally:
                imagens.MAXIMO_POR_CONTA = antes

    def test_so_quem_abre_paginas_envia_e_cada_conta_tem_a_sua_biblioteca(self):
        entrar_em(self.client, self.carla, self.aurora)
        self.assertEqual(self.enviar_imagem().status_code, 403)
        entrar_em(self.client, self.mel, self.aurora)
        self.enviar_imagem()
        with usar_conta(self.aurora):
            da_aurora = Imagem.objects.get()
        entrar_em(self.client, self.elisa, self.boreal)
        self.assertNotContains(self.client.get(reverse("paginas:imagens")), da_aurora.caminho)
        self.assertEqual(self.client.post(reverse("paginas:imagem_excluir", args=[da_aurora.pk])).status_code, 404)
        with usar_conta(self.boreal):
            with self.assertRaisesMessage(ValidationError, "não está mais na biblioteca"):
                regras.limpar([{"tipo": "imagem", "src": da_aurora.caminho, "alt": ""}])  # imagem de outra conta
        with usar_conta(self.aurora):
            self.assertEqual(regras.limpar([{"tipo": "imagem", "src": da_aurora.caminho, "alt": "Foto"}])[0]["src"], da_aurora.caminho)

    def test_tela_de_imagens_envia_lista_e_nao_exclui_a_que_esta_em_uso(self):
        self.assertRedirects(self.enviar_imagem(pelo_editor=False), reverse("paginas:imagens"))
        with usar_conta(self.aurora):
            imagem = Imagem.objects.get()
            self.pagina.blocos = [dict(BLOCOS[0], imagem=imagem.caminho, alt="Foto")] + BLOCOS[1:]
            self.pagina.save()
        tela = self.client.get(reverse("paginas:imagens"))
        self.assertContains(tela, imagem.caminho)
        self.assertContains(tela, "1 de 200")
        resposta = self.client.post(reverse("paginas:imagem_excluir", args=[imagem.pk]), follow=True)
        self.assertContains(resposta, "está em uso (Guia da frota)")
        with usar_conta(self.aurora):
            self.pagina.blocos = BLOCOS
            self.pagina.logo = imagem
            self.pagina.save()
        self.assertContains(self.client.post(reverse("paginas:imagem_excluir", args=[imagem.pk]), follow=True), "está em uso")
        with usar_conta(self.aurora):
            self.pagina.logo = None
            self.pagina.save()
        self.client.post(reverse("paginas:imagem_excluir", args=[imagem.pk]))
        with usar_conta(self.aurora):
            self.assertFalse(Imagem.objects.exists())

    def test_logo_imagem_do_topo_e_bloco_imagem_com_texto_aparecem_na_pagina(self):
        with usar_conta(self.aurora):
            imagem = imagens.guardar(arquivo_de_imagem(), self.mel)
            blocos = regras.limpar(
                [
                    dict(BLOCOS[0], imagem=imagem.caminho, alt="Tela do sistema"),
                    {"tipo": "midia", "imagem": imagem.caminho, "alt": "Equipe", "titulo": "Feito por gente", "texto": "Um.\n\nDois."},
                    {"tipo": "midia", "imagem": imagem.caminho, "alt": "", "titulo": "Outro lado", "texto": ""},
                ]
                + BLOCOS[1:]
            )
            self.pagina.blocos = self.pagina.publicados = blocos
            self.pagina.logo = imagem
            self.pagina.save()
            prontos = regras.preparar(blocos)
            self.assertEqual([b.get("inversa") for b in prontos if b["tipo"] == "midia"], [False, True])
            self.assertEqual(imagens.paginas_que_usam(imagem), [self.pagina])
        html = Client().get(self.url()).content.decode()
        self.assertIn(f'<img class="pg-logo" src="{imagem.caminho}" alt="Aurora">', html)
        self.assertIn(f'<img class="pg-topo-imagem f-original o-centro" src="{imagem.caminho}" alt="Tela do sistema">', html)
        self.assertIn('class="pg-topo com-imagem t-media"', html)
        self.assertIn('class="pg-midia t-media inversa"', html)
        self.assertNotIn("pg-marca", html)  # com logo, o nome da conta não aparece em texto

    def test_editor_recebe_a_biblioteca_e_a_previa_mostra_o_logo_escolhido(self):
        with usar_conta(self.aurora):
            imagem = imagens.guardar(arquivo_de_imagem(), self.mel)
        editor = self.client.get(reverse("paginas:pagina_editar", args=[self.pagina.pk]) + "?lista=1")
        self.assertContains(editor, imagem.caminho)
        self.assertContains(editor, 'id="ps-imagens"')
        previa = self.client.post(
            reverse("paginas:previa_do_editor", args=[self.pagina.pk]),
            {"blocos": json.dumps(BLOCOS), "cor": "#1e1548", "cor_botao": "#ffc53d", "logo": imagem.pk},
        )
        self.assertContains(previa, f'class="pg-logo" src="{imagem.caminho}"')


class AssistenteComRespostasTests(BasePaginas):
    RESPOSTAS = {
        "objetivo": O.DEMONSTRACAO,
        "oferta": "sistema de gestão de frotas",
        "publico": "donos de pequenas transportadoras",
        "tom": "consultivo",
        "problema": "perde tempo procurando planilha.",
        "beneficios": "- Saber onde está cada caminhão\n• Gastar menos com manutenção\n\nFechar o mês em um dia\nMais um\nE outro\nSexto\nSétimo não entra",
        "depoimento": "Em um mês paramos de perder prazo de revisão.",
        "autor": "Lia Prado, Rota Sul",
    }

    def test_respostas_entram_prontas_e_sobram_menos_colchetes(self):
        completa = assistente.montar(conta_nome="Aurora", **self.RESPOSTAS)["blocos"]
        vazia = assistente.montar(O.DEMONSTRACAO, "sistema de gestão de frotas", conta_nome="Aurora")["blocos"]
        beneficios = next(b for b in completa if b["tipo"] == "beneficios")["itens"]
        self.assertEqual(beneficios[:3], ["Saber onde está cada caminhão", "Gastar menos com manutenção", "Fechar o mês em um dia"])
        self.assertEqual(len(beneficios), 6)
        prova = next(b for b in completa if b["tipo"] == "prova")
        self.assertEqual((prova["texto"], prova["autor"]), ("Em um mês paramos de perder prazo de revisão.", "Lia Prado, Rota Sul"))
        para_quem = completa[1]
        self.assertEqual(para_quem["titulo"], "Para quem é")
        self.assertEqual(para_quem["texto"], "Esta página foi pensada para donos de pequenas transportadoras. É para quem perde tempo procurando planilha.")
        self.assertLess(len(regras.exemplos(completa)), len(regras.exemplos(vazia)))
        regras.limpar(completa)

    def test_poucos_beneficios_ganham_exemplo_para_completar_e_material_fica_pronto(self):
        dois = assistente.montar(O.MATERIAL, "Guia", beneficios="Um\nDois", problema="quer organizar a frota")["blocos"]
        itens = next(b for b in dois if b["tipo"] == "beneficios")["itens"]
        self.assertEqual(itens[:2], ["Um", "Dois"])
        self.assertTrue(regras.EXEMPLO.search(itens[2]))
        pronto = assistente.montar(O.MATERIAL, "Guia da frota", "gestores", beneficios="Um\nDois\nTrês", problema="quer organizar a frota")
        self.assertEqual(regras.exemplos(pronto["blocos"]), [])  # com as respostas, o material sai sem colchetes

    def test_texto_para_o_google_sai_no_tamanho_certo(self):
        for oferta, conta in [("Guia", "Aurora"), ("Guia de organização completa da frota de caminhões e utilitários", "Aurora Demonstração"), ("Frotas", "")]:
            busca = assistente.textos_de_busca(O.MATERIAL, oferta, "direto", conta)
            self.assertTrue(30 <= len(busca["titulo_busca"]) <= 60, busca["titulo_busca"])
            self.assertTrue(70 <= len(busca["descricao_busca"]) <= 155, busca["descricao_busca"])

    def test_tela_nova_pagina_usa_as_respostas_e_as_cores(self):
        entrar_em(self.client, self.mel, self.aurora)
        dados = dict(self.RESPOSTAS, nome="Demo", cor="#0B3D91", cor_botao="ff6b4a", logo="", formulario="")
        resposta = self.client.post(reverse("paginas:pagina_nova"), dados, follow=True)
        self.assertContains(resposta, "O assistente montou a página")
        with usar_conta(self.aurora):
            pagina = Pagina.objects.get(nome="Demo")
            self.assertEqual((pagina.cor, pagina.cor_botao), ("#0b3d91", "#ff6b4a"))
            self.assertEqual(pagina.problema, "perde tempo procurando planilha.")
            self.assertIn("Saber onde está cada caminhão", str(pagina.blocos))

    def test_refazer_troca_o_rascunho_e_mantem_o_que_esta_no_ar_e_a_imagem_do_topo(self):
        entrar_em(self.client, self.mel, self.aurora)
        with usar_conta(self.aurora):
            self.pagina.blocos = [dict(BLOCOS[0], imagem="https://exemplo.test/foto.png", alt="Foto")] + BLOCOS[1:]
            self.pagina.save()
        tela = self.client.get(reverse("paginas:pagina_refazer", args=[self.pagina.pk]))
        self.assertContains(tela, "Guia de organização da frota")
        self.assertContains(tela, "Ajudou muito.")  # o depoimento atual já vem preenchido
        self.assertContains(tela, "Um\nDois\nTrês")
        self.client.post(reverse("paginas:pagina_refazer", args=[self.pagina.pk]), dict(self.RESPOSTAS, objetivo=O.ORCAMENTO))
        with usar_conta(self.aurora):
            self.pagina.refresh_from_db()
            self.assertEqual(self.pagina.objetivo, O.ORCAMENTO)
            self.assertEqual(self.pagina.publicados, BLOCOS)
            self.assertTrue(self.pagina.tem_mudancas)
            self.assertEqual(self.pagina.blocos[0]["imagem"], "https://exemplo.test/foto.png")
            self.assertTrue(regras.tem(self.pagina.blocos, "passos"))
            self.assertEqual(self.pagina.endereco, "guia")
        self.assertNotContains(Client().get(self.url()), "uma proposta para o seu caso")

    def test_usar_titulo_so_aceita_ideia_do_assistente(self):
        entrar_em(self.client, self.mel, self.aurora)
        with usar_conta(self.aurora):
            ideia = assistente.ideias_de_titulo(O.MATERIAL, self.pagina.oferta, "", "direto")[1]
        self.client.post(reverse("paginas:pagina_titulo", args=[self.pagina.pk]), {"titulo": ideia})
        resposta = self.client.post(reverse("paginas:pagina_titulo", args=[self.pagina.pk]), {"titulo": "Qualquer coisa"}, follow=True)
        self.assertContains(resposta, "não está entre as ideias")
        with usar_conta(self.aurora):
            self.pagina.refresh_from_db()
            self.assertEqual(self.pagina.blocos[0]["titulo"], ideia)
            self.assertEqual(self.pagina.publicados[0]["titulo"], BLOCOS[0]["titulo"])


class AplicarConselhoTests(BasePaginas):
    def aplicar(self, acao, blocos=None, **campos):
        with usar_conta(self.aurora):
            pagina = Pagina.objects.get(pk=self.pagina.pk)
            if blocos is not None:
                pagina.blocos = blocos
            for campo, valor in campos.items():
                setattr(pagina, campo, valor)
            pagina.save()
            feito = servicos.aplicar_conselho(pagina, acao, self.aurora)
            self.assertTrue(feito)
            regras.limpar(pagina.blocos)  # o que o assistente faz passa na conferência
            return pagina

    def tipos(self, pagina):
        return [b["tipo"] for b in pagina.blocos]

    def test_cada_conselho_com_botao_some_depois_de_aplicado(self):
        """Para todo conselho com ação: aplicar e conferir que o mesmo conselho não volta."""
        casos = {
            "Inclua o bloco Topo": {"blocos": BLOCOS[1:]},
            "Suba o topo para o começo": {"blocos": [BLOCOS[1], BLOCOS[0]] + BLOCOS[2:]},
            "Escreva o subtítulo": {"blocos": [dict(BLOCOS[0], subtitulo="")] + BLOCOS[1:]},
            "Ponha um botão no topo": {"blocos": [dict(BLOCOS[0], botao="")] + BLOCOS[1:]},
            "Troque o texto do botão": {"blocos": [dict(BLOCOS[0], botao="Enviar")] + BLOCOS[1:]},
            "Inclua o bloco Formulário": {"blocos": BLOCOS[:3]},
            "Liste os benefícios": {"blocos": [BLOCOS[0]] + BLOCOS[2:]},
            "Mostre uma prova": {"blocos": BLOCOS[:2] + BLOCOS[3:]},
            "Ajuste o texto para o Google": {"titulo_busca": "x", "descricao_busca": ""},
            "Responda as dúvidas comuns": {"objetivo": O.ORCAMENTO},
            "Repita a chamada no fim": {"blocos": BLOCOS[:3] + [{"tipo": "texto", "titulo": "", "texto": "a"}] * 2 + BLOCOS[3:]},
            "Use o mesmo texto nos dois botões": {"blocos": BLOCOS + [{"tipo": "chamada", "titulo": "Vamos?", "botao": "Outro texto"}]},
        }
        for titulo, mudancas in casos.items():
            with usar_conta(self.aurora):
                pagina = Pagina.objects.select_related("formulario").get(pk=self.pagina.pk)
                pagina.blocos, pagina.objetivo = BLOCOS, O.MATERIAL
                pagina.titulo_busca, pagina.descricao_busca = self.pagina.titulo_busca, self.pagina.descricao_busca
                for campo, valor in mudancas.items():
                    setattr(pagina, campo, valor)
                pagina.save()
                item = next((i for i in conselheiro.analisar(pagina)["itens"] if i["titulo"] == titulo), None)
                self.assertIsNotNone(item, f"o conselho não apareceu: {titulo}")
                self.assertTrue(item["acao"] and item["rotulo"], titulo)
                servicos.aplicar_conselho(pagina, item["acao"], self.aurora)
                regras.limpar(pagina.blocos)
                self.assertNotIn(titulo, [i["titulo"] for i in conselheiro.analisar(pagina)["itens"]], titulo)

    def test_o_que_e_incluido_fica_no_lugar_certo(self):
        self.assertEqual(self.tipos(self.aplicar("incluir_beneficios", [BLOCOS[0]] + BLOCOS[2:])), ["topo", "beneficios", "prova", "formulario"])
        self.assertEqual(self.tipos(self.aplicar("incluir_prova", BLOCOS[:2] + BLOCOS[3:])), ["topo", "beneficios", "prova", "formulario"])
        com_chamada = self.aplicar("incluir_chamada", BLOCOS)
        self.assertEqual(com_chamada.blocos[-1], {"tipo": "chamada", "titulo": "Pronto para começar?", "botao": "Quero o guia"})
        self.assertEqual(self.aplicar("subir_topo", [BLOCOS[1], BLOCOS[0]]).blocos[0]["tipo"], "topo")

    def test_conselho_que_nao_se_aplica_mais_e_recusado_sem_mudar_nada(self):
        with usar_conta(self.aurora):
            for acao in ("incluir_topo", "incluir_beneficios", "incluir_formulario", "apagar_tudo", ""):
                with self.assertRaises(RegraQuebrada, msg=acao):
                    servicos.aplicar_conselho(self.pagina, acao, self.aurora)
            self.pagina.refresh_from_db()
            self.assertEqual(self.pagina.blocos, BLOCOS)

    def test_tela_aplica_pelo_botao_e_so_no_rascunho(self):
        entrar_em(self.client, self.mel, self.aurora)
        with usar_conta(self.aurora):
            self.pagina.blocos = BLOCOS[:2] + BLOCOS[3:]
            self.pagina.save()
        tela = self.client.get(reverse("paginas:pagina", args=[self.pagina.pk]))
        self.assertContains(tela, 'name="acao" value="incluir_prova"')
        resposta = self.client.post(reverse("paginas:pagina_conselho", args=[self.pagina.pk]), {"acao": "incluir_prova"}, follow=True)
        self.assertContains(resposta, "Incluí o bloco de depoimento")
        with usar_conta(self.aurora):
            self.pagina.refresh_from_db()
            self.assertTrue(regras.tem(self.pagina.blocos, "prova"))
            self.assertEqual(self.pagina.publicados, BLOCOS)
        entrar_em(self.client, self.carla, self.aurora)
        self.assertEqual(self.client.post(reverse("paginas:pagina_conselho", args=[self.pagina.pk]), {"acao": "incluir_chamada"}).status_code, 403)


class EscritaTests(BasePaginas):
    def titulos(self, topo=None, extras=()):
        with usar_conta(self.aurora):
            pagina = Pagina.objects.select_related("formulario").get(pk=self.pagina.pk)
            pagina.blocos = [dict(BLOCOS[0], **(topo or {}))] + BLOCOS[1:] + list(extras)
            return [i["titulo"] for i in conselheiro.analisar(pagina)["itens"]]

    def test_pagina_bem_escrita_nao_recebe_reparo_de_texto(self):
        self.assertEqual(self.titulos(), [])

    def test_gritos_adjetivos_vagos_empresa_no_titulo_e_frase_longa(self):
        self.assertIn("Tire as maiúsculas e as exclamações em excesso", self.titulos({"titulo": "GUIA COMPLETO DA FROTA PARA VOCÊ"}))
        self.assertIn("Tire as maiúsculas e as exclamações em excesso", self.titulos({"subtitulo": "Aproveite agora!!"}))
        self.assertIn("Troque adjetivo por prova", self.titulos({"titulo": "A melhor solução para a sua frota"}))
        self.assertNotIn("Troque adjetivo por prova", self.titulos({"titulo": "Guia para melhorar a rota da frota"}))  # "melhorar" não é "melhor"
        self.assertIn("Comece pelo visitante, não pela empresa", self.titulos({"titulo": "Somos especialistas em gestão de frotas"}))
        longa = {"tipo": "texto", "titulo": "", "texto": "palavra " * 40 + "fim."}
        self.assertIn("Encurte as frases longas", self.titulos(extras=[longa]))
        self.assertIn("Descreva as imagens", self.titulos({"imagem": "https://exemplo.test/a.png", "alt": ""}))


class DepoisDoEnvioEOrigemTests(BasePaginas):
    def test_botao_depois_do_envio_entrega_o_material(self):
        with usar_conta(self.aurora):
            self.formulario.sucesso_botao, self.formulario.sucesso_link = "Baixar o guia", "https://arquivos.exemplo.test/guia.pdf"
            self.formulario.save()
            self.assertNotIn("Diga como o material chega", [i["titulo"] for i in servicos.analise(self.pagina)["itens"]])
        self.assertNotContains(Client().get(self.url()), "guia.pdf")  # só depois de enviar
        pronto = Client().get(self.url() + "?ok=1")
        self.assertContains(pronto, '<a class="pg-botao" href="https://arquivos.exemplo.test/guia.pdf" rel="noopener">Baixar o guia</a>', html=True)

    def test_formulario_confere_o_botao_e_o_link(self):
        entrar_em(self.client, self.mel, self.aurora)
        base = {"nome": "F", "texto_botao": "Enviar", "texto_consentimento": "Aceito.", "mensagem_sucesso": "Ok.", "etiqueta": ""}
        url = reverse("paginas:formulario_novo")
        self.assertContains(self.client.post(url, dict(base, sucesso_botao="Baixar")), "Informe para onde o botão leva")
        self.assertContains(self.client.post(url, dict(base, sucesso_link="https://a.test/x.pdf")), "Escreva o texto do botão")
        self.assertContains(self.client.post(url, dict(base, sucesso_botao="Baixar", sucesso_link="http://a.test/x.pdf")), "começar com https://")
        self.assertEqual(self.client.post(url, dict(base, sucesso_botao="Baixar", sucesso_link="https://a.test/x.pdf")).status_code, 302)

    def test_origem_do_link_vai_com_o_envio_e_aparece_no_resumo(self):
        pagina = Client().get(self.url() + "?utm_source=whatsapp&utm_medium=mensagem&utm_campaign=janeiro&outro=x")
        self.assertContains(pagina, 'name="utm_source" value="whatsapp"')
        self.assertContains(pagina, 'name="utm_campaign" value="janeiro"')
        self.enviar(utm_source="whatsapp", utm_medium="mensagem", utm_campaign="janeiro")
        self.enviar(email="b@nova.test", utm_source="whatsapp")
        self.enviar(email="c@nova.test", utm_source="  " + "x" * 200)
        self.enviar(email="d@nova.test")
        with usar_conta(self.aurora):
            primeira = Resposta.objects.get(dados__email="lia@nova.test")
            self.assertEqual(primeira.origem, {"fonte": "whatsapp", "meio": "mensagem", "campanha": "janeiro"})
            self.assertEqual(Resposta.objects.get(dados__email="d@nova.test").origem, {})
            self.assertEqual(Resposta.objects.filter(dados__email="c@nova.test").count(), 0)  # passou do tamanho: recusado
            self.assertEqual(servicos.origens(self.pagina), [("whatsapp", 2), ("Direto ou sem marcação", 1)])
        entrar_em(self.client, self.mel, self.aurora)
        tela = self.client.get(reverse("paginas:pagina", args=[self.pagina.pk]))
        self.assertContains(tela, "?utm_source=whatsapp&amp;utm_medium=mensagem")
        self.assertContains(tela, "De onde vieram os envios")
        self.assertContains(tela, "veio de whatsapp")


class ImagemGrandeTests(BasePaginas):
    """Foto grande não pode derrubar um servidor pequeno: o JPG é lido já reduzido."""

    def test_jpg_grande_e_lido_reduzido_e_sai_igual(self):
        from PIL import Image

        dados = arquivo_de_imagem("JPEG", (6000, 4000), "Foto.jpg").read()
        aberta = imagens._abrir(dados)
        self.assertEqual(aberta.size, (3000, 2000))  # metade: ainda acima dos 2.000 pontos do resultado
        conteudo, largura, altura = imagens.tratar(dados)
        self.assertEqual((largura, altura), (2000, 1333))
        self.assertEqual(Image.open(io.BytesIO(conteudo)).format, "WEBP")

    def test_foto_girada_pela_camera_ou_tira_comprida_nao_perde_tamanho(self):
        from PIL import Image

        # Em pé de verdade: 3.000 de largura viram 2.000, então a leitura pela metade (1.500) não serve.
        self.assertEqual(imagens._abrir(arquivo_de_imagem("JPEG", (3000, 6000), "Em pe.jpg").read()).size, (3000, 6000))
        # Gravada deitada com o aviso de girar: depois de girada tem 3.000 de largura, e também não reduz.
        saida, dados_da_camera = io.BytesIO(), Image.Exif()
        dados_da_camera[0x0112] = 6
        Image.new("RGB", (4000, 3000), (10, 120, 200)).save(saida, "JPEG", exif=dados_da_camera)
        self.assertEqual(imagens._abrir(saida.getvalue()).size, (4000, 3000))
        self.assertEqual(imagens.tratar(saida.getvalue())[1:], (2000, 2667))
        # A mesma foto sem o aviso é deitada mesmo: lê pela metade e sai com 2.000 x 1.500.
        deitada = arquivo_de_imagem("JPEG", (4000, 3000), "Deitada.jpg").read()
        self.assertEqual(imagens._abrir(deitada).size, (2000, 1500))
        self.assertEqual(imagens.tratar(deitada)[1:], (2000, 1500))
        self.assertEqual(imagens.tratar(arquivo_de_imagem("JPEG", (1800, 7000), "Tira.jpg").read())[1:], (1800, 7000))
        self.assertEqual(imagens.tratar(arquivo_de_imagem("JPEG", (900, 600), "Pequena.jpg").read())[1:], (900, 600))

    def test_png_tem_limite_menor_que_o_jpg(self):
        grande = arquivo_de_imagem("PNG", (6200, 4000), "Arte.png").read()  # 24,8 megapixels
        with self.assertRaisesMessage(ValidationError, "24 megapixels"):
            imagens.tratar(grande)
        self.assertEqual(imagens.tratar(arquivo_de_imagem("PNG", (6000, 4000), "Arte.png").read())[1:], (2000, 1333))
        self.assertEqual(imagens.tratar(arquivo_de_imagem("JPEG", (6200, 4000), "Foto.jpg").read())[1], 2000)


class PreviaDoAssistenteTests(BasePaginas):
    """A prévia ao lado das telas do assistente: mostra o que está digitado, sem gravar nada."""

    def setUp(self):
        super().setUp()
        entrar_em(self.client, self.mel, self.aurora)

    def previa(self, **dados):
        return self.client.post(reverse("paginas:previa_da_nova"), dados)

    def test_nova_pagina_mostra_o_que_esta_digitado_e_nao_grava(self):
        with usar_conta(self.aurora):
            paginas, formularios = Pagina.objects.count(), Formulario.objects.count()
        resposta = self.previa(
            nome="Demo", objetivo=O.ORCAMENTO, oferta="manutenção de frotas", publico="donos de transportadoras",
            problema="perde caminhão parado", beneficios="Frota rodando\nCusto previsto\nRevisão no pátio",
            depoimento="Resolveu.", autor="Lia, Rota Sul", tom="consultivo", cor="0b3d91", cor_botao="#ff6b4a",
        )
        for trecho in (
            "Manutenção de frotas: uma proposta para o seu caso", "É para quem perde caminhão parado.", "Frota rodando",
            "Resolveu.", "Lia, Rota Sul", "/p/cores/0b3d91-ff6b4a.css", "Prévia do rascunho", "Quero uma proposta",
            "Aceito receber comunicações de Aurora", 'name="mensagem"',  # o formulário recomendado para orçamento
        ):
            self.assertContains(resposta, trecho)
        self.assertContains(resposta, "noindex")
        self.assertNotContains(resposta, "enviar/")  # o envio fica desligado na prévia
        self.assertIn("frame-ancestors 'self'", resposta.headers["Content-Security-Policy"])
        self.assertEqual(resposta.headers["X-Frame-Options"], "SAMEORIGIN")
        with usar_conta(self.aurora):
            self.assertEqual((Pagina.objects.count(), Formulario.objects.count()), (paginas, formularios))

    def test_tela_vazia_cor_pela_metade_e_valores_estranhos_nao_quebram(self):
        vazia = self.previa()
        self.assertContains(vazia, "[O que a página oferece]")
        self.assertContains(vazia, "/p/cores/1e1548-ffc53d.css")
        estranha = self.previa(objetivo="xyz", tom="gritando", cor="#12", cor_botao="azul", logo="abc", formulario="999999", oferta="x" * 500)
        self.assertEqual(estranha.status_code, 200)
        self.assertContains(estranha, "/p/cores/1e1548-ffc53d.css")

    def test_usa_o_formulario_e_o_logo_escolhidos(self):
        with usar_conta(self.aurora):
            logo = imagens.guardar(arquivo_de_imagem(), self.mel)
        resposta = self.previa(objetivo=O.MATERIAL, oferta="Guia", formulario=self.formulario.pk, logo=logo.pk)
        self.assertContains(resposta, f'class="pg-logo" src="{logo.caminho}"')
        self.assertContains(resposta, 'name="telefone"')  # campo do formulário escolhido, não do recomendado
        outra_conta = self.previa(objetivo=O.MATERIAL, oferta="Guia", formulario=self.formulario_b.pk)
        self.assertNotContains(outra_conta, 'name="telefone"')  # formulário de outra conta é ignorado

    def test_refazer_mantem_cores_formulario_e_imagem_do_topo_e_nao_grava(self):
        with usar_conta(self.aurora):
            self.pagina.cor, self.pagina.cor_botao = "#9c36b5", "#ffffff"
            self.pagina.blocos = [dict(BLOCOS[0], imagem="https://exemplo.test/foto.png", alt="Foto")] + BLOCOS[1:]
            self.pagina.save()
        resposta = self.client.post(
            reverse("paginas:previa_do_refazer", args=[self.pagina.pk]),
            {"objetivo": O.EVENTO, "oferta": "Encontro de gestores", "tom": "proximo", "cor": "#000000"},
        )
        self.assertContains(resposta, "Vem com a gente: Encontro de gestores")
        self.assertContains(resposta, "/p/cores/9c36b5-ffffff.css")  # a cor da página, não a do envio
        self.assertContains(resposta, 'src="https://exemplo.test/foto.png"')
        self.assertContains(resposta, 'name="telefone"')
        with usar_conta(self.aurora):
            self.pagina.refresh_from_db()
            self.assertEqual(self.pagina.objetivo, O.MATERIAL)
            self.assertEqual(self.pagina.blocos[1:], BLOCOS[1:])

    def test_so_quem_abre_paginas_e_so_na_propria_conta(self):
        self.assertEqual(self.client.get(reverse("paginas:previa_da_nova")).status_code, 405)
        self.assertEqual(self.client.post(reverse("paginas:previa_do_refazer", args=[self.pagina_b.pk])).status_code, 404)
        entrar_em(self.client, self.carla, self.aurora)
        self.assertEqual(self.previa(oferta="Guia").status_code, 403)

    def test_telas_do_assistente_trazem_a_previa_ao_lado(self):
        for rota in (reverse("paginas:pagina_nova"), reverse("paginas:pagina_refazer", args=[self.pagina.pk])):
            tela = self.client.get(rota)
            self.assertContains(tela, "data-previa-espelho")
            self.assertContains(tela, 'name="ps-previa"')
            self.assertContains(tela, "paginas_previa.js")
        self.assertContains(self.client.get(reverse("paginas:pagina_nova")), reverse("paginas:previa_da_nova"))
        editor = self.client.get(reverse("paginas:pagina_editar", args=[self.pagina.pk]) + "?lista=1")
        self.assertContains(editor, "paginas_previa.js")


class AjustesDaImagemTests(BasePaginas):
    """Depois de enviada, a imagem é ajustada no bloco: tamanho, posição, recorte, cantos, espaço e clique."""

    FIGURA = {"tipo": "imagem", "src": "https://exemplo.test/arte.png", "alt": "Arte da campanha de frotas"}

    def no_ar(self, blocos, formulario="mesmo"):
        with usar_conta(self.aurora):
            limpos = regras.limpar(blocos)
            self.pagina.blocos = self.pagina.publicados = limpos
            if formulario != "mesmo":
                self.pagina.formulario = formulario
            self.pagina.save()
        return Client().get(self.url()).content.decode()

    def test_bloco_novo_e_bloco_antigo_ficam_no_tamanho_medio_e_no_centro(self):
        limpo = regras.limpar([self.FIGURA])[0]
        esperado = {"largura": "media", "alinhamento": "centro", "formato": "original", "foco": "centro", "cantos": "redondos", "espaco": "normal", "acao": "", "link": ""}
        self.assertEqual({c: limpo[c] for c in esperado}, esperado)
        antigo = regras.preparar([self.FIGURA])[0]  # gravado antes de existirem os ajustes
        self.assertEqual((antigo["largura"], antigo["alinhamento"], antigo["destino"]), ("media", "centro", ""))
        html = self.no_ar([BLOCOS[0], self.FIGURA] + BLOCOS[3:])
        self.assertIn('class="pg-secao pg-figura l-media a-centro"', html)
        self.assertIn('class="pg-imagem f-original o-centro c-redondos"', html)

    def test_ajustes_escolhidos_viram_classes_e_valor_estranho_vira_o_padrao(self):
        figura = dict(self.FIGURA, largura="tela", alinhamento="direita", formato="16-9", foco="topo", cantos="retos", espaco="colada")
        html = self.no_ar([BLOCOS[0], figura] + BLOCOS[3:])
        self.assertIn('class="pg-secao pg-figura l-tela a-direita colada"', html)
        self.assertIn('class="pg-imagem f-16-9 o-topo c-retos"', html)
        estranho = regras.limpar([dict(self.FIGURA, largura="gigante\" onload=\"x", formato="9-99", foco=None, acao="apagar")])[0]
        self.assertEqual((estranho["largura"], estranho["formato"], estranho["foco"], estranho["acao"]), ("media", "original", "centro", ""))

    def test_tamanho_e_recorte_da_imagem_do_topo_e_da_imagem_com_texto(self):
        topo = dict(BLOCOS[0], imagem="https://exemplo.test/a.png", alt="A", imagem_tamanho="pequena", formato="1-1", foco="base")
        midia = {"tipo": "midia", "imagem": "https://exemplo.test/b.png", "alt": "B", "titulo": "Lado a lado", "texto": "", "imagem_tamanho": "grande", "formato": "4-3"}
        html = self.no_ar([topo, midia] + BLOCOS[3:])
        self.assertIn('class="pg-topo com-imagem t-pequena"', html)
        self.assertIn('class="pg-topo-imagem f-1-1 o-base"', html)
        self.assertIn('class="pg-midia t-grande"', html)
        self.assertIn('<img class="f-4-3 o-centro" src="https://exemplo.test/b.png"', html)

    def test_imagem_clicavel_leva_ao_formulario_ou_a_um_endereco_https(self):
        ao_form = dict(self.FIGURA, acao="formulario", link="https://sobra.test/")
        fora = dict(self.FIGURA, src="https://exemplo.test/b.png", acao="endereco", link="https://wa.me/5511999990000")
        limpos = regras.limpar([ao_form, fora])
        self.assertEqual(limpos[0]["link"], "")  # só "Abre um endereço" guarda o endereço
        html = self.no_ar([ao_form, fora] + BLOCOS[3:])
        self.assertIn('<a class="pg-figura-clique" href="#formulario">', html)
        self.assertIn('<a class="pg-figura-clique" href="https://wa.me/5511999990000" rel="noopener">', html)
        for ruim, trecho in [
            (dict(self.FIGURA, acao="endereco", link=""), "informe o endereço que a imagem abre"),
            (dict(self.FIGURA, acao="endereco", link="javascript:alert(1)"), "precisa começar com https://"),
            (dict(self.FIGURA, acao="endereco", link="http://sem-https.test/"), "precisa começar com https://"),
        ]:
            with self.assertRaisesMessage(ValidationError, trecho):
                regras.limpar([ruim])

    def test_ajuste_padrao_a_mais_nao_conta_como_mudanca(self):
        with usar_conta(self.aurora):
            antigo = [BLOCOS[0], self.FIGURA] + BLOCOS[3:]
            self.pagina.publicados = antigo
            self.pagina.blocos = regras.limpar(antigo)  # o mesmo conteúdo, salvo de novo pelo editor
            self.assertNotEqual(self.pagina.blocos, self.pagina.publicados)
            self.assertFalse(self.pagina.tem_mudancas)
            self.pagina.blocos = regras.limpar([BLOCOS[0], dict(self.FIGURA, largura="pequena")] + BLOCOS[3:])
            self.assertTrue(self.pagina.tem_mudancas)

    def test_editor_recebe_as_opcoes_de_cada_ajuste(self):
        entrar_em(self.client, self.mel, self.aurora)
        editor = self.client.get(reverse("paginas:pagina_editar", args=[self.pagina.pk]) + "?lista=1")
        self.assertContains(editor, "De ponta a ponta da tela")
        self.assertContains(editor, "Leva ao formul")
        self.assertContains(editor, "data-varias-imagens")
        definicao = regras.definicoes()["imagem"]["campos"]
        self.assertEqual(
            [c[0] for c in definicao],
            ["src", "alt", "largura", "largura_livre", "alinhamento", "posicao_livre", "formato", "foco", "cantos", "espaco", "acao", "link"],
        )
        self.assertEqual(definicao[2][5][0], ("media", "Média"))


class PaginaFeitaDeImagensTests(BasePaginas):
    """Quem traz a arte pronta monta a página inteira com imagens, uma embaixo da outra."""

    def tiras(self, n=3, **ajustes):
        base = {"tipo": "imagem", "largura": "tela", "cantos": "retos", "espaco": "colada"}
        return [dict(base, src=f"https://exemplo.test/tira-{i}.png", alt=f"Parte {i} da arte da campanha", **ajustes) for i in range(1, n + 1)]

    def analisar(self, blocos, formulario="mesmo", **extras):
        with usar_conta(self.aurora):
            pagina = Pagina.objects.select_related("formulario").get(pk=self.pagina.pk)
            pagina.blocos = regras.limpar(blocos)
            if formulario != "mesmo":
                pagina.formulario = formulario
            return conselheiro.analisar(pagina, **extras)

    def titulos(self, analise):
        return [i["titulo"] for i in analise["itens"]]

    def test_pagina_de_imagens_bem_montada_tira_nota_cheia(self):
        tiras = self.tiras()
        tiras[1]["acao"] = "formulario"
        analise = self.analisar(tiras + [BLOCOS[3]])
        self.assertEqual((analise["nota"], analise["itens"], analise["impede"]), (100, [], []))
        self.assertTrue(any("não lê texto dentro de imagem" in c for c in analise["certos"]))

    def test_o_conselheiro_pede_descricao_clique_e_avisa_do_peso(self):
        tiras = self.tiras()
        tiras[0]["alt"] = ""
        tiras[2]["alt"] = ""
        analise = self.analisar(tiras + [BLOCOS[3]], peso_das_imagens=4 * 1024 * 1024)
        titulos = self.titulos(analise)
        for esperado in ("Descreva a primeira imagem", "Faça uma imagem levar ao formulário", "Descreva as imagens", "A página está pesada"):
            self.assertIn(esperado, titulos)
        for nao in ("Inclua o bloco Topo", "Liste os benefícios", "Mostre uma prova", "Repita a chamada no fim"):
            self.assertNotIn(nao, titulos)
        descreva = next(i for i in analise["itens"] if i["titulo"] == "Descreva as imagens")
        self.assertEqual(descreva["nivel"], "importante")
        self.assertIn("2 imagens estão sem descrição", descreva["texto"])
        self.assertIn("4,0 MB", next(i["texto"] for i in analise["itens"] if i["titulo"] == "A página está pesada"))

    def test_peso_soma_as_imagens_da_biblioteca_sem_repetir(self):
        with usar_conta(self.aurora):
            a = imagens.guardar(arquivo_de_imagem(tamanho=(800, 600)), self.mel)
            b = imagens.guardar(arquivo_de_imagem(tamanho=(400, 300), cor=(10, 90, 200)), self.mel)
            blocos = [
                {"tipo": "imagem", "src": a.caminho}, {"tipo": "imagem", "src": a.caminho},
                dict(BLOCOS[0], imagem=b.caminho), {"tipo": "imagem", "src": "https://exemplo.test/fora.png"},
            ]
            self.assertEqual(imagens.peso(blocos), a.tamanho + b.tamanho)
            self.assertEqual(imagens.peso(BLOCOS), 0)

    def test_sem_formulario_so_publica_se_alguma_imagem_levar_a_um_endereco(self):
        entrar_em(self.client, self.mel, self.aurora)
        sem_saida = self.analisar(self.tiras(), formulario=None)
        self.assertEqual([i["titulo"] for i in sem_saida["impede"]], ["Escolha o formulário"])
        tiras = self.tiras(acao="endereco", link="https://wa.me/5511999990000")
        com_saida = self.analisar(tiras, formulario=None)
        self.assertEqual(com_saida["impede"], [])
        self.assertIn("A página não capta contatos", self.titulos(com_saida))
        with usar_conta(self.aurora):
            self.pagina.blocos = regras.limpar(tiras)
            self.pagina.formulario = None
            self.pagina.save()
            servicos.publicar(self.pagina, self.mel)
        publica = Client().get(self.url())
        self.assertContains(publica, 'href="https://wa.me/5511999990000"')
        self.assertNotContains(publica, "<form")
        self.assertContains(publica, 'class="pg-secao pg-figura l-tela a-centro colada"', count=3)
        self.assertEqual(self.enviar().status_code, 404)  # sem formulário, não há o que enviar

    def test_tira_comprida_nao_e_espremida(self):
        with usar_conta(self.aurora):
            tira = imagens.guardar(arquivo_de_imagem(tamanho=(1080, 5400), nome="tira.png"), self.mel)
            self.assertEqual((tira.largura, tira.altura), (1080, 5400))
            larga = imagens.guardar(arquivo_de_imagem(tamanho=(4000, 1000), nome="larga.png"), self.mel)
            self.assertEqual((larga.largura, larga.altura), (2000, 500))

    def test_tela_de_imagens_recebe_varias_de_uma_vez_e_nomeia_as_recusadas(self):
        entrar_em(self.client, self.mel, self.aurora)
        arquivos = [
            arquivo_de_imagem(nome="01-topo.png"), arquivo_de_imagem(nome="02-meio.png", cor=(1, 2, 3)),
            SimpleUploadedFile("03-ruim.png", b"nada"),
        ]
        resposta = self.client.post(reverse("paginas:imagem_enviar"), {"imagem": arquivos}, follow=True)
        self.assertContains(resposta, "2 imagens guardadas.")
        self.assertContains(resposta, "03-ruim.png: O arquivo não é uma imagem")
        with usar_conta(self.aurora):
            self.assertEqual(sorted(Imagem.objects.values_list("nome", flat=True)), ["01 topo", "02 meio"])
        muitas = [arquivo_de_imagem(nome=f"{n}.png") for n in range(21)]
        self.assertContains(self.client.post(reverse("paginas:imagem_enviar"), {"imagem": muitas}, follow=True), "Envie até 20 imagens por vez.")
        self.assertContains(self.client.post(reverse("paginas:imagem_enviar"), follow=True), "Escolha a imagem.")
        with usar_conta(self.aurora):
            self.assertEqual(Imagem.objects.count(), 2)
