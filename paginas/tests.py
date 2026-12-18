import json
import time
from datetime import timedelta
from unittest import mock

from django.core import signing
from django.core.cache import cache
from django.core.exceptions import ValidationError
from django.test import Client
from django.urls import reverse
from django.utils import timezone

from identidade.models import Conta
from identidade.servicos import RegraQuebrada
from marketing import fluxos
from marketing.models import Contato, Etiqueta, EventoDoContato, Fluxo, Inscricao, Marcacao
from marketing.servicos import dados_do_titular, descadastrar, excluir_contato
from marketing.tests import BL, BaseMarketing
from nucleo.apoio_testes import entrar_em
from nucleo.contexto import usar_conta
from nucleo.models import Registro

from . import assistente, conselheiro, servicos
from . import blocos as regras
from .demonstracao import semear_paginas
from .forms import SAL_DA_FICHA, EnvioForm
from .models import Formulario, NumerosDoDia, Pagina, Resposta

O = Pagina.Objetivo
BLOCOS = [
    {"tipo": "topo", "titulo": "Guia prático de organização da frota", "subtitulo": "Receba no seu e-mail.", "botao": "Quero o guia"},
    {"tipo": "beneficios", "titulo": "O que tem", "itens": ["Um", "Dois", "Três"]},
    {"tipo": "prova", "texto": "Ajudou muito.", "autor": "Lia, Acme"},
    {"tipo": "formulario", "titulo": "Receba", "texto": ""},
]


def ficha(segundos_atras=10):
    """A marca de hora que a página manda junto, como se tivesse sido aberta há alguns segundos."""
    with mock.patch("time.time", return_value=time.time() - segundos_atras):
        return signing.dumps(int(time.time()), salt=SAL_DA_FICHA)


class BasePaginas(BaseMarketing):
    def setUp(self):
        super().setUp()
        with usar_conta(self.aurora):
            self.formulario = Formulario.objects.create(
                nome="Guia", campos=["nome", "telefone"], obrigatorios=["nome"], etiqueta="Baixou o guia",
                consentimento_obrigatorio=False,
            )
            self.pagina = self.criar_pagina()
        with usar_conta(self.boreal):
            self.formulario_b = Formulario.objects.create(nome="Da Boreal")
            self.pagina_b = self.criar_pagina(formulario=self.formulario_b, endereco="guia")

    def criar_pagina(self, no_ar=True, **campos):
        dados = {
            "nome": "Guia da frota",
            "endereco": "guia",
            "objetivo": O.MATERIAL,
            "oferta": "Guia de organização da frota",
            "formulario": getattr(self, "formulario", None),
            "blocos": BLOCOS,
            "titulo_busca": "Guia de organização da frota | Aurora",
            "descricao_busca": "Um guia direto ao ponto para organizar a frota e gastar menos com manutenção. Receba no seu e-mail.",
        }
        dados.update(campos)
        if no_ar:
            dados.update(publicados=dados["blocos"], situacao=Pagina.Situacao.PUBLICADA, publicada_em=timezone.now())
        return Pagina.objects.create(**dados)

    def url(self, pagina=None, conta=None):
        pagina = pagina or self.pagina
        return reverse("paginas_publico:pagina", args=[(conta or self.aurora).identificador, pagina.endereco])

    def enviar(self, cliente=None, pagina=None, conta=None, **dados):
        envio = {"email": "lia@nova.test", "nome": "Lia Prado", "consentimento": "on", "ficha": ficha()}
        envio.update(dados)
        envio = {k: v for k, v in envio.items() if v is not None}
        return (cliente or Client()).post(self.url(pagina, conta) + "enviar/", envio)


class AcessoTests(BasePaginas):
    def test_quem_abre_paginas(self):
        for pessoa, esperado in [(self.ana, 200), (self.bruno, 200), (self.mel, 200), (self.carla, 403), (self.fin, 403)]:
            entrar_em(self.client, pessoa, self.aurora)
            for rota in ("paginas:paginas", "paginas:formularios", "paginas:pagina_nova"):
                self.assertEqual(self.client.get(reverse(rota)).status_code, esperado, f"{pessoa.email} {rota}")

    def test_menu_mostra_paginas_so_para_quem_abre(self):
        entrar_em(self.client, self.mel, self.aurora)
        self.assertContains(self.client.get(reverse("inicio:inicio")), reverse("paginas:paginas"))
        entrar_em(self.client, self.carla, self.aurora)
        self.assertNotContains(self.client.get(reverse("inicio:inicio")), reverse("paginas:paginas"))

    def test_uma_conta_nao_ve_a_pagina_da_outra(self):
        entrar_em(self.client, self.ana, self.aurora)
        for rota in ("paginas:pagina", "paginas:pagina_editar", "paginas:pagina_previa"):
            self.assertEqual(self.client.get(reverse(rota, args=[self.pagina_b.pk])).status_code, 404)
        self.assertEqual(self.client.get(reverse("paginas:formulario", args=[self.formulario_b.pk])).status_code, 404)
        self.assertEqual(
            self.client.post(reverse("paginas:pagina_acao", args=[self.pagina_b.pk]), {"acao": "excluir"}).status_code, 404
        )
        self.assertTrue(Pagina.todas.filter(pk=self.pagina_b.pk).exists())

    def test_telas_sem_estilo_nem_script_embutidos(self):
        entrar_em(self.client, self.ana, self.aurora)
        telas = [
            reverse("paginas:paginas"),
            reverse("paginas:pagina_nova"),
            reverse("paginas:pagina", args=[self.pagina.pk]),
            reverse("paginas:pagina_editar", args=[self.pagina.pk]),
            reverse("paginas:pagina_previa", args=[self.pagina.pk]),
            reverse("paginas:formularios"),
            reverse("paginas:imagens"),
            reverse("paginas:pagina_refazer", args=[self.pagina.pk]),
            reverse("paginas:formulario", args=[self.formulario.pk]),
            reverse("paginas:formulario_editar", args=[self.formulario.pk]),
            self.url(),
        ]
        for tela in telas:
            html = self.client.get(tela).content.decode()
            self.assertNotIn(" style=", html, tela)
            self.assertNotIn("<style", html, tela)
            self.assertNotRegex(html, r"<script(?![^>]*\b(src|type=\"application/json\"))", tela)


class BlocosTests(BasePaginas):
    def test_limpar_aceita_o_que_o_editor_manda(self):
        limpos = regras.limpar(
            [
                {"tipo": "topo", "titulo": "  Um   título  ", "subtitulo": "Sub", "botao": "Ir", "extra": "<script>"},
                {"tipo": "beneficios", "titulo": "", "itens": "Um\n\n  Dois  \nTrês"},
                {"tipo": "numeros", "titulo": "", "itens": ["10 | clientes"]},
                {"tipo": "formulario", "titulo": "", "texto": ""},
            ]
        )
        self.assertEqual(
            limpos[0],
            {"tipo": "topo", "titulo": "Um título", "subtitulo": "Sub", "botao": "Ir", "imagem": "", "alt": "",
             "imagem_tamanho": "media", "formato": "original", "foco": "centro"},
        )
        self.assertEqual(limpos[1]["itens"], ["Um", "Dois", "Três"])
        self.assertEqual(regras.preparar(limpos)[2]["pares"], [{"a": "10", "b": "clientes"}])

    def test_limpar_recusa_o_que_nao_serve(self):
        for ruim in (
            "texto",
            [{"tipo": "video"}],
            [{"tipo": "topo", "titulo": ""}],
            [{"tipo": "imagem", "src": "http://sem-https.test/a.png"}],
            [{"tipo": "imagem", "src": "javascript:alert(1)"}],
            [{"tipo": "formulario"}, {"tipo": "formulario"}],
            [{"tipo": "texto", "texto": "x"}] * 31,
        ):
            with self.assertRaises(ValidationError, msg=str(ruim)[:40]):
                regras.limpar(ruim)

    def test_exemplos_entre_colchetes_sao_achados(self):
        blocos = [{"tipo": "beneficios", "titulo": "Lista", "itens": ["[Troque aqui]", "Pronto"]}]
        self.assertEqual(regras.exemplos(blocos), ["[Troque aqui]"])
        self.assertEqual(regras.exemplos(BLOCOS), [])


class AssistenteTests(BasePaginas):
    def test_monta_uma_pagina_valida_para_cada_objetivo_e_tom(self):
        for objetivo in O.values:
            for tom in Pagina.Tom.values:
                montada = assistente.montar(objetivo, "guia de organização da frota", "donos de transportadoras", tom, "Aurora")
                blocos = regras.limpar(montada["blocos"])  # o que o assistente entrega passa na conferência
                self.assertEqual(blocos[0]["tipo"], "topo", objetivo)
                self.assertTrue(regras.tem(blocos, "formulario"), objetivo)
                self.assertIn("uia de organização da frota", blocos[0]["titulo"])
                self.assertLessEqual(len(montada["titulo_busca"]), 70)
                self.assertLessEqual(len(montada["descricao_busca"]), 160)
                self.assertEqual(montada["endereco"], "guia-de-organizacao-da-frota")
                texto = json.dumps(montada, ensure_ascii=False)
                self.assertNotIn("{oferta", texto)  # nenhum modelo sem preencher
                self.assertNotIn("{publico", texto)

    def test_sem_publico_nao_sobra_frase_quebrada(self):
        for objetivo in O.values:
            for tom in Pagina.Tom.values:
                texto = json.dumps(assistente.montar(objetivo, "Encontro anual", "", tom, "Aurora"), ensure_ascii=False)
                self.assertNotIn("para :", texto)
                self.assertNotIn("para .", texto)
                self.assertNotIn("Para :", texto)
                self.assertTrue(assistente.ideias_de_titulo(objetivo, "Encontro anual", "", tom))

    def test_ideias_de_titulo_comecam_pelo_tom_escolhido(self):
        ideias = assistente.ideias_de_titulo(O.MATERIAL, "guia da frota", "gestores de frota", Pagina.Tom.PROXIMO)
        self.assertEqual(ideias[0], "Para gestores de frota: Guia da frota")
        self.assertGreaterEqual(len(ideias), 4)
        self.assertEqual(len(ideias), len(set(ideias)))

    def test_formulario_recomendado_pede_pouco(self):
        with usar_conta(self.aurora):
            sugerido = assistente.sugerir_formulario(O.MATERIAL, "guia da frota", Pagina.Tom.DIRETO, "Aurora")
        self.assertEqual(sugerido["campos"], ["nome"])
        self.assertEqual(sugerido["etiqueta"], "Baixou: Guia da frota")
        self.assertIn("Aurora", sugerido["texto_consentimento"])
        self.assertEqual(assistente.sugerir_formulario(O.NOVIDADES, "Frotas", "direto", "Aurora")["campos"], [])

    def test_tela_cria_a_pagina_e_o_formulario(self):
        entrar_em(self.client, self.mel, self.aurora)
        resposta = self.client.post(
            reverse("paginas:pagina_nova"),
            {"nome": "Orçamento", "objetivo": O.ORCAMENTO, "oferta": "Manutenção de frotas", "publico": "",
             "tom": "consultivo", "cor": "#0f5132", "cor_botao": "#ffc53d", "logo": "", "formulario": ""},
        )
        with usar_conta(self.aurora):
            pagina = Pagina.objects.get(nome="Orçamento")
            self.assertRedirects(resposta, reverse("paginas:pagina_editar", args=[pagina.pk]))
            self.assertEqual(pagina.situacao, Pagina.Situacao.RASCUNHO)
            self.assertEqual(pagina.endereco, "manutencao-de-frotas")
            self.assertEqual(pagina.formulario.campos, ["nome", "telefone", "empresa", "mensagem"])
            self.assertEqual(pagina.criado_por, self.mel)
            self.assertTrue(Registro.objects.filter(descricao__contains="Orçamento").exists())

    def test_endereco_repetido_ganha_numero(self):
        with usar_conta(self.aurora):
            self.assertEqual(servicos.endereco_livre("guia"), "guia-2")
            self.criar_pagina(endereco="guia-2", no_ar=False)
            self.assertEqual(servicos.endereco_livre("guia"), "guia-3")
            self.assertEqual(servicos.endereco_livre("outro"), "outro")
            self.assertEqual(servicos.endereco_livre("guia", exceto=self.pagina), "guia")


class ConselheiroTests(BasePaginas):
    def analisar(self, **mudancas):
        with usar_conta(self.aurora):
            pagina = Pagina.objects.select_related("formulario").get(pk=self.pagina.pk)
            for campo, valor in mudancas.items():
                setattr(pagina, campo, valor)
            return conselheiro.analisar(pagina)

    def titulos(self, analise):
        return [i["titulo"] for i in analise["itens"]]

    def test_pagina_completa_tira_nota_alta(self):
        analise = self.analisar()
        self.assertEqual(analise["nota"], 100, analise["itens"])
        self.assertEqual(analise["impede"], [])

    def test_o_que_falta_aparece_em_ordem_de_peso(self):
        analise = self.analisar(
            blocos=[{"tipo": "texto", "titulo": "", "texto": "x" * 700}, {"tipo": "formulario", "titulo": "", "texto": ""}],
            titulo_busca="curto",
        )
        titulos = self.titulos(analise)
        self.assertEqual(titulos[0], "Inclua o bloco Topo")
        self.assertIn("Liste os benefícios", titulos)
        self.assertIn("Mostre uma prova", titulos)
        self.assertIn("Quebre os textos longos", titulos)
        self.assertIn("Ajuste o texto para o Google", titulos)
        self.assertLess(analise["nota"], 40)

    def test_titulo_longo_botao_vago_e_formulario_grande(self):
        with usar_conta(self.aurora):
            self.formulario.campos = ["nome", "telefone", "empresa", "cargo", "mensagem"]
            self.formulario.save()
        topo = {"tipo": "topo", "titulo": "palavra " * 16, "subtitulo": "", "botao": "Enviar"}
        titulos = self.titulos(self.analisar(blocos=[topo] + BLOCOS[1:]))
        for esperado in ("Encurte o título", "Escreva o subtítulo", "Troque o texto do botão", "Peça menos no formulário"):
            self.assertIn(esperado, titulos)

    def test_colchetes_e_falta_de_formulario_impedem_publicar(self):
        com_exemplo = [dict(BLOCOS[0], subtitulo="[Escreva aqui]")] + BLOCOS[1:]
        analise = self.analisar(blocos=com_exemplo)
        self.assertEqual([i["titulo"] for i in analise["impede"]], ["Troque os textos de exemplo"])
        self.assertEqual(analise["nota"], 60)  # não passa de 60 enquanto não puder ir ao ar
        self.assertEqual([i["titulo"] for i in self.analisar(formulario=None)["impede"]], ["Escolha o formulário"])
        self.assertEqual([i["titulo"] for i in self.analisar(blocos=BLOCOS[:3])["impede"]], ["Inclua o bloco Formulário"])

    def test_numeros_da_conta_entram_com_visitas_suficientes(self):
        with usar_conta(self.aurora):
            pouco = conselheiro.analisar(self.pagina, numeros={"visitas": 10, "envios": 0})
            self.assertTrue(any("Ainda não há visitas suficientes" in c for c in pouco["certos"]))
            fraca = conselheiro.analisar(self.pagina, numeros={"visitas": 200, "envios": 2})
            self.assertIn("Poucas visitas viram envio", self.titulos(fraca))
            abaixo = conselheiro.analisar(self.pagina, numeros={"visitas": 200, "envios": 6}, media_da_conta=0.10)
            self.assertIn("Esta página converte menos que as outras", self.titulos(abaixo))
            boa = conselheiro.analisar(self.pagina, numeros={"visitas": 200, "envios": 30}, media_da_conta=0.10)
            self.assertEqual(boa["itens"], [])
            self.assertTrue(any("15,0" in c for c in boa["certos"]))

    def test_material_sem_fluxo_de_entrega_avisa(self):
        with usar_conta(self.aurora):
            self.assertIs(servicos.tem_fluxo_da_etiqueta(self.formulario), False)
            self.assertIn("Diga como o material chega", self.titulos(servicos.analise(self.pagina)))
            etiqueta = Etiqueta.objects.create(nome="baixou o guia")
            Fluxo.objects.create(nome="Entrega", gatilho=Fluxo.Gatilho.ETIQUETA, etiqueta=etiqueta, situacao=Fluxo.Situacao.ATIVO)
            self.assertIs(servicos.tem_fluxo_da_etiqueta(self.formulario), True)
            self.assertNotIn("Diga como o material chega", self.titulos(servicos.analise(self.pagina)))

    def test_media_da_conta_ignora_a_propria_pagina_e_as_sem_visitas(self):
        with usar_conta(self.aurora):
            outra = self.criar_pagina(endereco="outra")
            pequena = self.criar_pagina(endereco="pequena")
            hoje = timezone.localdate()
            NumerosDoDia.objects.create(pagina=self.pagina, dia=hoje, visitas=100, envios=50)
            NumerosDoDia.objects.create(pagina=outra, dia=hoje, visitas=60, envios=3)
            NumerosDoDia.objects.create(pagina=outra, dia=hoje - timedelta(days=1), visitas=40, envios=7)
            NumerosDoDia.objects.create(pagina=pequena, dia=hoje, visitas=5, envios=5)
            self.assertAlmostEqual(servicos.media_da_conta(exceto=self.pagina), 0.10)
            self.assertEqual(servicos.numeros(outra)["visitas"], 100)
            self.assertEqual(servicos.numeros(outra, dias=1)["visitas"], 60)


class EdicaoTests(BasePaginas):
    def salvar(self, pagina=None, **dados):
        pagina = pagina or self.pagina
        envio = {
            "nome": pagina.nome, "endereco": pagina.endereco, "cor": "#1e1548", "cor_botao": "#ffc53d", "logo": "",
            "formulario": self.formulario.pk,
            "titulo_busca": pagina.titulo_busca, "descricao_busca": pagina.descricao_busca, "blocos": json.dumps(BLOCOS),
        }
        envio.update(dados)
        return self.client.post(reverse("paginas:pagina_editar", args=[pagina.pk]), envio)

    def acao(self, acao, pagina=None):
        return self.client.post(reverse("paginas:pagina_acao", args=[(pagina or self.pagina).pk]), {"acao": acao}, follow=True)

    def setUp(self):
        super().setUp()
        entrar_em(self.client, self.mel, self.aurora)

    def test_salvar_muda_o_rascunho_e_nao_o_que_esta_no_ar(self):
        novos = [dict(BLOCOS[0], titulo="Título novo para a página do guia")] + BLOCOS[1:]
        self.assertRedirects(self.salvar(blocos=json.dumps(novos), cor="FF6B4A"), reverse("paginas:pagina", args=[self.pagina.pk]))
        with usar_conta(self.aurora):
            self.pagina.refresh_from_db()
            self.assertEqual(self.pagina.blocos[0]["titulo"], "Título novo para a página do guia")
            self.assertEqual(self.pagina.cor, "#ff6b4a")  # a cor vale na hora, com ou sem o "#"
            self.assertEqual(self.pagina.publicados[0]["titulo"], BLOCOS[0]["titulo"])
            self.assertTrue(self.pagina.tem_mudancas)
        self.assertNotContains(self.client.get(self.url()), "Título novo")
        self.acao("publicar")
        self.assertContains(self.client.get(self.url()), "Título novo para a página do guia")

    def test_descartar_volta_ao_que_esta_no_ar(self):
        self.salvar(blocos=json.dumps([dict(BLOCOS[0], titulo="Outro título qualquer aqui")] + BLOCOS[1:]))
        self.acao("descartar")
        with usar_conta(self.aurora):
            self.pagina.refresh_from_db()
            self.assertFalse(self.pagina.tem_mudancas)

    def test_bloco_invalido_volta_com_o_erro_e_o_que_foi_digitado(self):
        ruim = [{"tipo": "topo", "titulo": "", "subtitulo": "Meu subtitulo digitado", "botao": ""}]
        resposta = self.salvar(blocos=json.dumps(ruim))
        self.assertContains(resposta, "Bloco 1 (Topo)")
        self.assertContains(resposta, "Meu subtitulo digitado")

    def test_endereco_unico_na_conta_e_livre_entre_contas(self):
        with usar_conta(self.aurora):
            outra = self.criar_pagina(endereco="outra", no_ar=False)
        self.assertContains(self.salvar(outra, endereco="guia"), "Já existe uma página com este endereço")
        self.assertContains(self.salvar(outra, endereco="Com Espaço"), "letras minúsculas")
        self.assertEqual(self.salvar(outra, endereco="novo-endereco").status_code, 302)

    def test_nao_publica_com_texto_de_exemplo(self):
        with usar_conta(self.aurora):
            rascunho = servicos.criar_com_assistente(
                "Demo", {"objetivo": O.DEMONSTRACAO, "oferta": "Sistema de frotas"}, self.mel, self.aurora
            )
            with self.assertRaisesMessage(RegraQuebrada, "troque os textos de exemplo"):
                servicos.publicar(rascunho, self.mel)
        self.assertContains(self.acao("publicar", rascunho), "ainda não pode ir ao ar")
        with usar_conta(self.aurora):
            rascunho.refresh_from_db()
            self.assertEqual(rascunho.situacao, Pagina.Situacao.RASCUNHO)
        self.assertEqual(self.client.get(self.url(rascunho)).status_code, 404)

    def test_pausar_duplicar_e_excluir(self):
        self.acao("pausar")
        self.assertEqual(Client().get(self.url()).status_code, 404)
        self.acao("publicar")
        self.assertEqual(Client().get(self.url()).status_code, 200)
        self.acao("duplicar")
        with usar_conta(self.aurora):
            copia = Pagina.objects.get(nome="Guia da frota (cópia)")
            self.assertEqual((copia.endereco, copia.situacao, copia.publicados), ("guia-2", "rascunho", []))
            Resposta.objects.create(formulario=self.formulario, pagina=self.pagina, dados={"email": "a@a.test"})
        self.acao("excluir")
        with usar_conta(self.aurora):
            self.assertFalse(Pagina.objects.filter(pk=self.pagina.pk).exists())
            self.assertEqual(Resposta.objects.count(), 1)  # a resposta fica no formulário
            descricoes = list(Registro.objects.values_list("descricao", flat=True))
        for trecho in ("Tirou do ar a página", "Publicou a versão nova da página", "Excluiu a página"):
            self.assertTrue(any(trecho in d for d in descricoes), trecho)

    def test_previa_do_editor_nao_grava_e_aceita_quadro_da_propria_tela(self):
        blocos = [{"tipo": "topo", "titulo": "Só na prévia", "subtitulo": "", "botao": ""}, {"tipo": "texto", "titulo": "", "texto": ""}]
        resposta = self.client.post(
            reverse("paginas:previa_do_editor", args=[self.pagina.pk]),
            {"blocos": json.dumps(blocos), "cor": "#0f5132", "cor_botao": "#ffc53d"},
        )
        self.assertContains(resposta, "Só na prévia")
        self.assertContains(resposta, "/p/cores/0f5132-ffc53d.css")
        self.assertContains(resposta, "noindex")
        self.assertIn("frame-ancestors 'self'", resposta.headers["Content-Security-Policy"])
        self.assertEqual(resposta.headers["X-Frame-Options"], "SAMEORIGIN")
        with usar_conta(self.aurora):
            self.pagina.refresh_from_db()
            self.assertEqual(self.pagina.blocos, BLOCOS)
            self.assertEqual(self.pagina.cor, "#1e1548")

    def test_formulario_salva_campos_na_ordem_e_so_obrigatorios_marcados(self):
        resposta = self.client.post(
            reverse("paginas:formulario_novo"),
            {"nome": "Contato", "campos": ["mensagem", "nome"], "obrigatorios": ["nome", "cargo"], "texto_botao": "Falar",
             "texto_consentimento": "Aceito.", "mensagem_sucesso": "Ok.", "etiqueta": ""},
        )
        with usar_conta(self.aurora):
            novo = Formulario.objects.get(nome="Contato")
            self.assertRedirects(resposta, reverse("paginas:formulario", args=[novo.pk]))
            self.assertEqual((novo.campos, novo.obrigatorios), (["nome", "mensagem"], ["nome"]))

    def test_formulario_em_uso_nao_e_excluido(self):
        resposta = self.client.post(reverse("paginas:formulario_excluir", args=[self.formulario.pk]), follow=True)
        self.assertContains(resposta, "está em uso numa página")
        with usar_conta(self.aurora):
            self.assertTrue(Formulario.objects.filter(pk=self.formulario.pk).exists())
            livre = Formulario.objects.create(nome="Livre")
        self.client.post(reverse("paginas:formulario_excluir", args=[livre.pk]))
        with usar_conta(self.aurora):
            self.assertFalse(Formulario.objects.filter(pk=livre.pk).exists())


class PaginaPublicaTests(BasePaginas):
    def test_no_ar_abre_sem_login_e_pode_ser_achada_pelo_google(self):
        resposta = Client().get(self.url())
        self.assertContains(resposta, "Guia prático de organização da frota")
        self.assertContains(resposta, "<title>Guia de organização da frota | Aurora</title>", html=True)
        self.assertContains(resposta, 'name="description"')
        self.assertNotContains(resposta, "noindex")
        self.assertNotContains(resposta, "Prévia do rascunho")
        self.assertContains(resposta, 'name="csrfmiddlewaretoken"')
        politica = resposta.headers["Content-Security-Policy"]
        self.assertIn("script-src 'self'", politica)
        self.assertIn("frame-ancestors 'none'", politica)
        self.assertIn("img-src 'self' https: data:", politica)

    def test_cada_conta_tem_a_sua_pagina_no_mesmo_endereco(self):
        with usar_conta(self.boreal):
            self.pagina_b.publicados = [dict(BLOCOS[0], titulo="Página da Boreal aqui")] + BLOCOS[1:]
            self.pagina_b.save()
        self.assertContains(Client().get(self.url(self.pagina_b, self.boreal)), "Página da Boreal aqui")
        self.assertNotContains(Client().get(self.url()), "Página da Boreal aqui")

    def test_rascunho_pausada_inexistente_e_conta_suspensa_dao_404(self):
        with usar_conta(self.aurora):
            rascunho = self.criar_pagina(endereco="rascunho", no_ar=False)
        self.assertEqual(Client().get(self.url(rascunho)).status_code, 404)
        self.assertEqual(Client().get("/p/aurora/nao-existe/").status_code, 404)
        self.assertEqual(Client().get("/p/outra-conta/guia/").status_code, 404)
        Conta.objects.filter(pk=self.aurora.pk).update(situacao=Conta.Situacao.SUSPENSA)
        self.assertEqual(Client().get(self.url()).status_code, 404)
        self.assertEqual(self.enviar().status_code, 404)

    def test_visita_conta_uma_vez_por_abertura_menos_equipe_e_robo(self):
        Client().get(self.url())
        Client().get(self.url())
        Client(HTTP_USER_AGENT="Googlebot/2.1").get(self.url())
        entrar_em(self.client, self.mel, self.aurora)
        self.client.get(self.url())
        Client().get(self.url() + "?ok=1")  # a tela de "pronto" não é visita nova
        with usar_conta(self.aurora):
            self.assertEqual(servicos.numeros(self.pagina)["visitas"], 2)
            self.assertEqual(NumerosDoDia.objects.count(), 1)
        entrar_em(self.client, self.elisa, self.boreal)  # gente de outra conta é visitante
        self.client.get(self.url())
        with usar_conta(self.aurora):
            self.assertEqual(servicos.numeros(self.pagina)["visitas"], 3)


class EnvioTests(BasePaginas):
    def test_envio_com_consentimento_cria_contato_etiqueta_e_resposta(self):
        resposta = self.enviar(telefone="11 99999-0000")
        self.assertRedirects(resposta, self.url() + "?ok=1#formulario", fetch_redirect_response=False)
        with usar_conta(self.aurora):
            contato = Contato.objects.get(email="lia@nova.test")
            self.assertEqual((contato.nome, contato.telefone), ("Lia Prado", "11 99999-0000"))
            self.assertEqual(contato.origem, Contato.Origem.FORMULARIO)
            self.assertEqual(contato.base_legal, BL)
            self.assertIn("formulário Guia, página Guia da frota", contato.base_legal_detalhe)
            self.assertTrue(Marcacao.objects.filter(contato=contato, etiqueta__nome="Baixou o guia").exists())
            self.assertTrue(contato.eventos.filter(tipo=EventoDoContato.Tipo.FORMULARIO).exists())
            salva = Resposta.objects.get()
            self.assertEqual(salva.dados, {"email": "lia@nova.test", "nome": "Lia Prado", "telefone": "11 99999-0000"})
            self.assertTrue(salva.consentiu and salva.contato_novo)
            self.assertEqual((salva.contato, salva.pagina), (contato, self.pagina))
            self.assertEqual(servicos.numeros(self.pagina)["envios"], 1)
        self.assertContains(Client().get(self.url() + "?ok=1"), "Recebemos seus dados")

    def test_envio_dispara_o_fluxo_da_etiqueta(self):
        with usar_conta(self.aurora):
            etiqueta = Etiqueta.objects.create(nome="Baixou o guia")
            fluxo = Fluxo.objects.create(nome="Entrega", gatilho=Fluxo.Gatilho.ETIQUETA, etiqueta=etiqueta)
            fluxos.novo_passo(fluxo, "pontuar", pontos=10)
            fluxo.situacao = Fluxo.Situacao.ATIVO
            fluxo.save()
        self.enviar()
        with usar_conta(self.aurora):
            self.assertTrue(Inscricao.objects.filter(fluxo=fluxo, contato__email="lia@nova.test").exists())

    def test_sem_consentimento_o_pedido_chega_mas_nao_vira_contato(self):
        self.assertEqual(self.enviar(consentimento=None).status_code, 302)
        with usar_conta(self.aurora):
            self.assertFalse(Contato.objects.filter(email="lia@nova.test").exists())
            salva = Resposta.objects.get()
            self.assertIsNone(salva.contato)
            self.assertFalse(salva.consentiu)
            self.assertEqual(servicos.numeros(self.pagina)["envios"], 1)

    def test_consentimento_obrigatorio_recusa_sem_a_caixa(self):
        with usar_conta(self.aurora):
            self.formulario.consentimento_obrigatorio = True
            self.formulario.save()
        resposta = self.enviar(consentimento=None)
        self.assertContains(resposta, "Marque a caixa para enviar.", status_code=400)
        self.assertContains(resposta, 'value="Lia Prado"', status_code=400)  # o que a pessoa digitou volta
        with usar_conta(self.aurora):
            self.assertFalse(Resposta.objects.exists())

    def test_quem_ja_e_contato_tem_os_vazios_completados(self):
        self.enviar(email="RUI@um.test", nome="Outro Nome", telefone="11 4000-0000")
        with usar_conta(self.aurora):
            self.rui.refresh_from_db()
            self.assertEqual((self.rui.nome, self.rui.telefone), ("Rui Lopes", "11 4000-0000"))
            self.assertEqual(Contato.objects.filter(email="rui@um.test").count(), 1)
            salva = Resposta.objects.get()
            self.assertEqual(salva.contato, self.rui)
            self.assertFalse(salva.contato_novo)

    def test_quem_saiu_so_volta_se_marcar_a_caixa(self):
        with usar_conta(self.aurora):
            descadastrar(self.rui)
        self.enviar(email="rui@um.test", consentimento=None)
        with usar_conta(self.aurora):
            self.rui.refresh_from_db()
            self.assertIsNotNone(self.rui.descadastrado_em)
        self.enviar(email="rui@um.test")
        with usar_conta(self.aurora):
            self.rui.refresh_from_db()
            self.assertIsNone(self.rui.descadastrado_em)
            self.assertIn("Marcou a caixa de consentimento", self.rui.base_legal_detalhe)

    def test_obrigatorio_e_email_invalido_voltam_com_erro(self):
        resposta = self.enviar(nome="", email="nao-e-email")
        self.assertEqual(resposta.status_code, 400)
        self.assertContains(resposta, "pg-erro", status_code=400)
        with usar_conta(self.aurora):
            self.assertFalse(Resposta.objects.exists())
            self.assertEqual(servicos.numeros(self.pagina)["envios"], 0)

    def test_robo_cai_na_isca_no_tempo_e_na_ficha(self):
        self.assertEqual(self.enviar(site="http://spam.test").status_code, 400)
        self.assertContains(self.enviar(ficha=ficha(0)), "Envio rápido demais", status_code=400)
        self.assertContains(self.enviar(ficha="forjada"), "Recarregue e envie de novo", status_code=400)
        self.assertContains(self.enviar(ficha=ficha(60 * 60 * 25)), "Recarregue e envie de novo", status_code=400)
        with usar_conta(self.aurora):
            self.assertFalse(Resposta.objects.exists())

    def test_muitos_envios_do_mesmo_lugar_sao_segurados(self):
        cache.clear()
        for n in range(8):
            self.assertEqual(self.enviar(email=f"p{n}@nova.test").status_code, 302)
        self.assertContains(self.enviar(email="p9@nova.test"), "Muitos envios em pouco tempo", status_code=400)
        self.assertEqual(self.enviar(email="p10@nova.test", REMOTE_ADDR="10.9.9.9").status_code, 400)  # campo a mais não muda a origem
        self.assertEqual(Client(REMOTE_ADDR="10.9.9.9").post(self.url() + "enviar/", {"email": "p11@nova.test", "nome": "P", "ficha": ficha()}).status_code, 302)

    def test_envio_nao_cruza_contas(self):
        self.enviar(pagina=self.pagina_b, conta=self.boreal, email="so@boreal.test")
        with usar_conta(self.aurora):
            self.assertFalse(Contato.objects.filter(email="so@boreal.test").exists())
            self.assertFalse(Resposta.objects.exists())
        with usar_conta(self.boreal):
            self.assertTrue(Contato.objects.filter(email="so@boreal.test").exists())
            self.assertEqual(Resposta.objects.get().formulario, self.formulario_b)

    def test_previa_nao_envia_e_get_no_envio_nao_existe(self):
        entrar_em(self.client, self.mel, self.aurora)
        previa = self.client.get(reverse("paginas:pagina_previa", args=[self.pagina.pk]))
        self.assertContains(previa, "Prévia do rascunho")
        self.assertNotContains(previa, "enviar/")
        self.assertContains(previa, 'type="button"')
        self.assertEqual(Client().get(self.url() + "enviar/").status_code, 405)

    def test_titular_recebe_e_leva_embora_o_que_enviou(self):
        self.enviar(telefone="11 99999-0000")
        with usar_conta(self.aurora):
            contato = Contato.objects.get(email="lia@nova.test")
            dados = dados_do_titular(contato)
            self.assertEqual(dados["formularios"][0]["dados"]["telefone"], "11 99999-0000")
            self.assertEqual(dados["formularios"][0]["formulario"], "Guia")
            excluir_contato(contato, self.ana)
            self.assertFalse(Resposta.objects.exists())

    def test_tela_do_formulario_lista_as_respostas_e_exclui_uma(self):
        self.enviar(consentimento=None)
        entrar_em(self.client, self.mel, self.aurora)
        tela = self.client.get(reverse("paginas:formulario", args=[self.formulario.pk]))
        self.assertContains(tela, "lia@nova.test")
        self.assertContains(tela, "Sem consentimento para marketing")
        with usar_conta(self.aurora):
            resposta = Resposta.objects.get()
        self.client.post(reverse("paginas:resposta_excluir", args=[resposta.pk]))
        with usar_conta(self.aurora):
            self.assertFalse(Resposta.objects.exists())


class FormularioDoVisitanteTests(BasePaginas):
    def test_campos_seguem_o_formulario_e_o_nome_vem_primeiro(self):
        with usar_conta(self.aurora):
            form = EnvioForm(self.formulario)
            self.assertEqual([c.name for c in form.visiveis], ["nome", "email", "telefone"])
            self.assertTrue(form.fields["nome"].required)
            self.assertFalse(form.fields["telefone"].required)
            self.assertFalse(form.fields["consentimento"].required)
            self.assertNotIn("checked", str(form["consentimento"]))


class DemonstracaoTests(BasePaginas):
    def test_semear_cria_uma_no_ar_e_um_rascunho_uma_vez_so(self):
        nova = Conta.objects.create(identificador="nova", nome="Nova")
        self.assertEqual(semear_paginas(nova, self.elisa), 2)
        self.assertEqual(semear_paginas(nova, self.elisa), 0)
        with usar_conta(nova):
            guia = Pagina.objects.get(endereco="guia-do-funil")
            self.assertEqual(servicos.analise(guia)["impede"], [])
            self.assertEqual(servicos.numeros(guia)["envios"], 17)
            self.assertEqual(Resposta.objects.filter(pagina=guia).count(), 3)
            rascunho = Pagina.objects.get(situacao=Pagina.Situacao.RASCUNHO)
            self.assertTrue(regras.exemplos(rascunho.blocos))
        self.assertContains(Client().get("/p/nova/guia-do-funil/"), "Guia do funil de vendas")
