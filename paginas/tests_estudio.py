"""O editor visual: a página editada nela mesma, com salvamento automático e o assistente ao lado."""

import json

from django.urls import reverse

from nucleo.apoio_testes import entrar_em
from nucleo.contexto import usar_conta

from . import blocos as regras
from . import conselheiro, estudio, servicos
from .models import Pagina
from .tests import BLOCOS, BasePaginas
from .tests_enviada import PAGINA, solto


class BaseEstudio(BasePaginas):
    def setUp(self):
        super().setUp()
        entrar_em(self.client, self.mel, self.aurora)

    def rota(self, nome, pagina=None):
        return reverse(f"paginas:{nome}", args=[(pagina or self.pagina).pk])

    def envio(self, blocos=BLOCOS, **outros):
        pagina = self.pagina
        dados = {
            "nome": pagina.nome, "endereco": pagina.endereco, "formulario": pagina.formulario_id or "", "logo": "",
            "cor": pagina.cor, "cor_botao": pagina.cor_botao, "titulo_busca": pagina.titulo_busca,
            "descricao_busca": pagina.descricao_busca, "blocos": json.dumps(blocos),
        }
        dados.update(outros)
        return dados

    def do_banco(self):
        with usar_conta(self.aurora):
            return Pagina.objects.get(pk=self.pagina.pk)


class RascunhoToleranteTests(BaseEstudio):
    """regras.rascunho: o que está pela metade na tela não pode derrubar o editor."""

    def test_aceita_bloco_incompleto_sem_reclamar(self):
        blocos = regras.rascunho([{"tipo": "topo", "titulo": "", "botao": ""}, {"tipo": "beneficios", "titulo": "", "itens": []}])
        self.assertEqual([b["tipo"] for b in blocos], ["topo", "beneficios"])
        self.assertEqual(blocos[0]["titulo"], "")
        with self.assertRaises(Exception):
            regras.limpar([{"tipo": "topo", "titulo": "", "botao": ""}])

    def test_descarta_o_que_nao_conhece_e_o_que_e_perigoso(self):
        blocos = regras.rascunho(
            [
                {"tipo": "inventado", "titulo": "x"},
                "texto solto",
                {"tipo": "imagem", "src": "javascript:alert(1)", "link": "javascript:alert(1)", "largura": "gigante", "largura_livre": "abc"},
                {"tipo": "topo", "titulo": "<script>alert(1)</script>", "botao": "Ok", "campo_de_fora": "x"},
            ]
        )
        self.assertEqual([b["tipo"] for b in blocos], ["imagem", "topo"])
        self.assertEqual((blocos[0]["src"], blocos[0]["link"]), ("", ""))
        self.assertNotEqual(blocos[0]["largura"], "gigante")
        self.assertNotIn("campo_de_fora", blocos[1])
        self.assertEqual(regras.rascunho("não é lista"), [])
        self.assertEqual(regras.rascunho(None), [])

    def test_corta_no_limite_de_blocos(self):
        muitos = [{"tipo": "texto", "titulo": f"Bloco {n}", "texto": "x"} for n in range(80)]
        self.assertLessEqual(len(regras.rascunho(muitos)), 30)


class TelaDoEditorTests(BaseEstudio):
    def test_editar_abre_o_editor_visual_e_a_lista_continua_no_endereco_dela(self):
        tela = self.client.get(self.rota("pagina_editar"))
        self.assertTemplateUsed(tela, "paginas/pagina_estudio.html")
        self.assertContains(tela, "paginas_estudio.js")
        self.assertContains(tela, self.rota("estudio_canvas"))
        self.assertContains(tela, self.rota("estudio_rascunho"))
        self.assertContains(tela, 'id="ps-blocos-atuais"')
        self.assertNotContains(tela, "sandbox")  # o quadro do editor roda o script do próprio sistema
        lista = self.client.get(self.rota("pagina_editar") + "?lista=1")
        self.assertTemplateNotUsed(lista, "paginas/pagina_estudio.html")
        self.assertContains(lista, "paginas_editor.js")

    def test_salvar_pela_lista_continua_funcionando(self):
        blocos = [dict(BLOCOS[0], titulo="Título novo pela lista")] + BLOCOS[1:]
        resposta = self.client.post(self.rota("pagina_editar"), self.envio(blocos))
        self.assertEqual(resposta.status_code, 302)
        self.assertEqual(self.do_banco().blocos[0]["titulo"], "Título novo pela lista")

    def test_modelos_e_dicas_cobrem_todos_os_tipos_de_bloco(self):
        tipos = set(regras.definicoes())
        self.assertEqual(set(estudio.DESCRICOES), tipos)
        self.assertEqual(set(estudio.DICAS), tipos)
        modelos = estudio.modelos(self.pagina)
        self.assertEqual(set(modelos), tipos)
        for tipo, modelo in modelos.items():
            self.assertEqual(regras.rascunho([modelo])[0]["tipo"], tipo)

    def test_quem_nao_e_do_marketing_e_outra_conta_ficam_de_fora(self):
        rotas = [("get", "pagina_editar"), ("get", "estudio_canvas"), ("post", "estudio_canvas"), ("post", "estudio_rascunho")]
        entrar_em(self.client, self.carla, self.aurora)
        for metodo, nome in rotas:
            self.assertEqual(getattr(self.client, metodo)(self.rota(nome)).status_code, 403, nome)
        entrar_em(self.client, self.elisa, self.boreal)
        for metodo, nome in rotas:
            self.assertEqual(getattr(self.client, metodo)(self.rota(nome)).status_code, 404, nome)
        self.client.logout()
        self.assertEqual(self.client.get(self.rota("estudio_canvas")).status_code, 302)

    def test_pagina_enviada_pronta_nao_tem_editor_visual(self):
        with usar_conta(self.aurora):
            enviada = servicos.criar_enviada("Pronta", solto(PAGINA), self.mel, self.aurora)
        for metodo, nome in (("get", "estudio_canvas"), ("post", "estudio_canvas"), ("post", "estudio_rascunho")):
            self.assertEqual(getattr(self.client, metodo)(self.rota(nome, enviada)).status_code, 404, nome)


class QuadroDoEditorTests(BaseEstudio):
    def test_a_pagina_vem_marcada_para_editar_no_lugar(self):
        quadro = self.client.get(self.rota("estudio_canvas"))
        self.assertContains(quadro, 'data-n="0" data-tipo="topo"')
        self.assertContains(quadro, 'data-n="3" data-tipo="formulario"')
        self.assertContains(quadro, 'data-campo="titulo"')
        self.assertContains(quadro, 'data-lista="itens"')
        self.assertContains(quadro, "paginas_canvas.js")
        self.assertContains(quadro, "pagina_canvas.css")
        self.assertNotContains(quadro, "Prévia")  # sem a faixa de aviso da prévia: aqui é o editor
        politica = quadro.headers["Content-Security-Policy"]
        self.assertIn("frame-ancestors 'self'", politica)
        self.assertNotIn("unsafe-inline", politica)
        self.assertEqual(quadro.headers["X-Frame-Options"], "SAMEORIGIN")

    def test_o_formulario_dentro_do_editor_nao_envia(self):
        quadro = self.client.get(self.rota("estudio_canvas")).content.decode()
        self.assertIn("inert", quadro)

    def test_post_mostra_o_que_esta_na_tela_sem_gravar(self):
        blocos = [{"tipo": "topo", "titulo": "Só na tela", "botao": ""}, {"tipo": "imagem", "src": ""}, {"tipo": "beneficios", "titulo": "", "itens": []}]
        quadro = self.client.post(self.rota("estudio_canvas"), {"blocos": json.dumps(blocos), "cor": "#0b3d91", "cor_botao": "#ffc53d"})
        self.assertContains(quadro, "Só na tela")
        self.assertContains(quadro, 'data-n="1" data-tipo="imagem"')  # bloco vazio aparece: é ali que se escreve
        self.assertContains(quadro, "pg-sem-imagem")
        self.assertContains(quadro, 'data-n="2" data-tipo="beneficios"')
        self.assertContains(quadro, "/p/cores/0b3d91-ffc53d.css")
        self.assertEqual(self.do_banco().blocos, BLOCOS)

    def test_post_com_lixo_nao_quebra(self):
        for lixo in ("", "{", '"texto"', "[1, 2, null]", json.dumps([{"tipo": "nada"}])):
            quadro = self.client.post(self.rota("estudio_canvas"), {"blocos": lixo, "cor": "azul-que-nao-existe"})
            self.assertEqual(quadro.status_code, 200, lixo)
            self.assertNotContains(quadro, "data-n=")

    def test_texto_digitado_sai_escapado(self):
        blocos = [{"tipo": "topo", "titulo": '<img src=x onerror="alert(1)">', "botao": "Ok"}]
        quadro = self.client.post(self.rota("estudio_canvas"), {"blocos": json.dumps(blocos)})
        self.assertNotContains(quadro, "<img src=x")
        self.assertContains(quadro, "&lt;img src=x")

    def test_pagina_do_visitante_e_previa_nao_levam_nada_do_editor(self):
        with usar_conta(self.aurora):
            servicos.publicar(self.pagina, self.mel)
        publica = self.client.get(reverse("paginas_publico:pagina", args=[self.aurora.identificador, self.pagina.endereco]))
        previa = self.client.get(self.rota("pagina_previa"))
        for resposta in (publica, previa):
            self.assertEqual(resposta.status_code, 200)
            for marca in ("data-campo", "data-n=", "paginas_canvas", "pagina_canvas", "contenteditable", "pg-pergunta", "inert"):
                self.assertNotContains(resposta, marca)


class SalvamentoAutomaticoTests(BaseEstudio):
    def test_grava_quando_esta_tudo_certo_e_devolve_a_analise(self):
        blocos = [dict(BLOCOS[0], titulo="Guia novo de organização da frota")] + BLOCOS[1:]
        resposta = self.client.post(self.rota("estudio_rascunho"), self.envio(blocos, nome="Nome novo"))
        dados = resposta.json()
        self.assertTrue(dados["salvo"])
        self.assertEqual(dados["erros"], [])
        self.assertIn("nota", dados["analise"])
        pagina = self.do_banco()
        self.assertEqual((pagina.nome, pagina.blocos[0]["titulo"]), ("Nome novo", "Guia novo de organização da frota"))

    def test_nao_grava_pela_metade_mas_analisa_o_que_esta_na_tela(self):
        blocos = [dict(BLOCOS[0], titulo="")] + BLOCOS[1:]
        resposta = self.client.post(self.rota("estudio_rascunho"), self.envio(blocos))
        dados = resposta.json()
        self.assertFalse(dados["salvo"])
        self.assertTrue(dados["erros"])
        self.assertIn("Título", dados["erros"][0])
        self.assertIsInstance(dados["analise"]["nota"], int)
        self.assertEqual(self.do_banco().blocos, BLOCOS)

    def test_pagina_publicada_nao_muda_com_o_rascunho(self):
        with usar_conta(self.aurora):
            servicos.publicar(self.pagina, self.mel)
        blocos = [dict(BLOCOS[0], titulo="Rascunho que ainda não foi ao ar")] + BLOCOS[1:]
        dados = self.client.post(self.rota("estudio_rascunho"), self.envio(blocos)).json()
        self.assertTrue(dados["salvo"])
        self.assertTrue(dados["mudancas"])
        pagina = self.do_banco()
        self.assertEqual(pagina.publicados[0]["titulo"], BLOCOS[0]["titulo"])
        publica = self.client.get(reverse("paginas_publico:pagina", args=[self.aurora.identificador, pagina.endereco]))
        self.assertNotContains(publica, "Rascunho que ainda não foi ao ar")

    def test_so_aceita_post(self):
        self.assertEqual(self.client.get(self.rota("estudio_rascunho")).status_code, 405)


class AssistenteNoEditorTests(BaseEstudio):
    def test_conselhos_dizem_onde_agir(self):
        analise = estudio.para_a_tela(conselheiro.analisar(self.pagina, blocos=[{"tipo": "texto", "titulo": "Olá", "texto": "Só isso."}]))
        self.assertIsInstance(analise["nota"], int)
        alvos = {item["alvo"] for item in analise["itens"]}
        self.assertTrue(alvos & {"topo", "formulario"}, alvos)
        for item in analise["itens"]:
            self.assertEqual(set(item) >= {"nivel", "titulo", "texto", "acao", "rotulo", "alvo"}, True)

    def test_aplicar_conselho_pelo_editor_devolve_o_rascunho(self):
        with usar_conta(self.aurora):
            analise = servicos.analise(self.pagina)
        acao = next((i["acao"] for i in analise["itens"] if i.get("acao")), "")
        if not acao:  # a página de apoio já tem prova e chamada: tira a prova para o conselho aparecer
            with usar_conta(self.aurora):
                self.pagina.blocos = [b for b in BLOCOS if b["tipo"] != "prova"]
                self.pagina.save()
                analise = servicos.analise(self.pagina)
            acao = next(i["acao"] for i in analise["itens"] if i.get("acao"))
        resposta = self.client.post(self.rota("pagina_conselho"), {"acao": acao}, headers={"X-Requested-With": "fetch"})
        dados = resposta.json()
        self.assertTrue(dados["feito"])
        self.assertEqual(dados["blocos"], regras.rascunho(self.do_banco().blocos))
        erro = self.client.post(self.rota("pagina_conselho"), {"acao": "inventada"}, headers={"X-Requested-With": "fetch"})
        self.assertEqual(erro.status_code, 400)
        self.assertIn("erro", erro.json())
        comum = self.client.post(self.rota("pagina_conselho"), {"acao": "inventada"})
        self.assertEqual(comum.status_code, 302)
