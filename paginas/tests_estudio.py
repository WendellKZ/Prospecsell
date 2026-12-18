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


class RevisorTests(BaseEstudio):
    """revisor.revisar: o que o assistente aponta em cada bloco, campo a campo."""

    def notas(self, blocos, **da_pagina):
        from . import revisor

        for campo, valor in da_pagina.items():
            setattr(self.pagina, campo, valor)
        return revisor.revisar(self.pagina, blocos)

    def titulos(self, notas):
        return [n["titulo"] for n in notas]

    def test_uma_lista_por_bloco_e_pagina_boa_sem_notas(self):
        notas = self.notas(BLOCOS)
        self.assertEqual(len(notas), len(BLOCOS))
        self.assertEqual(notas[0], [])
        self.assertEqual(notas[1], [])
        self.assertEqual(notas[3], [])

    def test_topo_aponta_titulo_subtitulo_e_botao_com_saida_pronta(self):
        topo = {"tipo": "topo", "titulo": "Guia", "subtitulo": "", "botao": "Enviar"}
        notas = self.notas([topo], oferta="Guia da frota")[0]
        self.assertEqual(self.titulos(notas), ["Título curto demais", "Falta o subtítulo", "Botão vago"])
        por_campo = {n["campo"]: n for n in notas}
        self.assertTrue(por_campo["titulo"]["opcoes"])
        self.assertTrue(por_campo["subtitulo"]["opcoes"])
        self.assertTrue(por_campo["botao"]["opcoes"])
        self.assertNotIn("Enviar", por_campo["botao"]["opcoes"])
        for nota in notas:
            self.assertEqual(set(nota), {"campo", "i", "nivel", "titulo", "texto", "opcoes"})
            self.assertLessEqual(len(nota["opcoes"]), 4)

    def test_titulo_que_e_so_o_nome_da_oferta_grito_e_adjetivo(self):
        so_o_nome = self.notas([{"tipo": "topo", "titulo": "Guia da frota.", "subtitulo": "Receba no e-mail.", "botao": "Quero o guia"}], oferta="Guia da frota")[0]
        self.assertEqual(self.titulos(so_o_nome), ["O título é só o nome da oferta"])
        self.assertNotIn("Guia da frota", so_o_nome[0]["opcoes"])
        outros = self.notas([{"tipo": "topo", "titulo": "SOMOS A MELHOR EMPRESA DE FROTAS DO BRASIL", "subtitulo": "Receba no e-mail.", "botao": "Quero o guia"}])[0]
        self.assertEqual(set(self.titulos(outros)), {"Adjetivo no lugar de prova", "Começa pela empresa", "Parece grito"})

    def test_subtitulo_que_repete_o_titulo(self):
        topo = {"tipo": "topo", "titulo": "Reduza o custo da sua frota em 90 dias", "subtitulo": "Reduza o custo da frota em 90 dias.", "botao": "Quero reduzir"}
        self.assertIn("O subtítulo repete o título", self.titulos(self.notas([topo])[0]))

    def test_texto_de_exemplo_impede_e_aponta_o_item(self):
        notas = self.notas([{"tipo": "beneficios", "titulo": "O que tem", "itens": ["Um resultado", "[Segundo ponto do material]", "Três"]}])[0]
        self.assertEqual([(n["titulo"], n["nivel"], n["campo"], n["i"]) for n in notas], [("Texto de exemplo", "impede", "itens", 1)])

    def test_listas(self):
        poucos = self.notas([{"tipo": "beneficios", "titulo": "", "itens": ["Só um"]}])[0]
        self.assertEqual(self.titulos(poucos), ["Poucos benefícios"])
        self.assertIsNone(poucos[0]["i"])
        longo = "palavra " * 20
        varios = self.notas([{"tipo": "beneficios", "titulo": "", "itens": ["Menos custo", "menos custo", longo, "Nossa equipe é experiente"]}])[0]
        self.assertEqual([(n["titulo"], n["i"]) for n in varios], [("Item repetido", 1), ("Benefício comprido", 2), ("Fala da empresa", 3)])
        passos = self.notas([{"tipo": "passos", "titulo": "", "itens": [f"Passo {n}" for n in range(7)]}])[0]
        self.assertEqual(self.titulos(passos), ["Passos demais"])

    def test_numeros_perguntas_e_depoimento(self):
        numeros = self.notas([{"tipo": "numeros", "titulo": "", "itens": ["muitos | clientes", "320"]}])[0]
        self.assertEqual([(n["titulo"], n["i"]) for n in numeros], [("Número sem número", 0), ("Diga o que o número conta", 1)])
        perguntas = self.notas([{"tipo": "perguntas", "titulo": "", "itens": ["Tem custo? | Não.", "Quanto demora?"]}])[0]
        self.assertEqual([(n["titulo"], n["i"]) for n in perguntas], [("Pergunta sem resposta", 1), ("Poucas perguntas", None)])
        prova = self.notas([{"tipo": "prova", "texto": "Ajudou muito.", "autor": ""}, {"tipo": "prova", "texto": "Ajudou.", "autor": "Lia"}])
        self.assertEqual(self.titulos(prova[0]), ["Depoimento sem nome"])
        self.assertEqual(self.titulos(prova[1]), ["Diga quem é a pessoa"])

    def test_imagens_chamada_e_blocos_repetidos(self):
        imagens = self.notas([{"tipo": "imagem", "src": ""}, {"tipo": "imagem", "src": "/p/i/abc.webp", "alt": ""}, {"tipo": "imagem", "src": "/p/i/abc.webp", "alt": "Painel", "acao": "endereco", "link": ""}])
        self.assertEqual([self.titulos(n) for n in imagens], [["Falta a imagem"], ["Imagem sem descrição"], ["Falta o endereço"]])
        blocos = [
            {"tipo": "topo", "titulo": "Reduza o custo da frota", "subtitulo": "Em 90 dias.", "botao": "Quero o guia"},
            {"tipo": "formulario", "titulo": "Receba", "texto": ""},
            {"tipo": "chamada", "titulo": "Reduza o custo da frota", "botao": "Baixar agora"},
            {"tipo": "topo", "titulo": "Outra promessa bem clara", "subtitulo": "Em 30 dias.", "botao": "Quero o guia"},
            {"tipo": "formulario", "titulo": "De novo", "texto": ""},
        ]
        notas = self.notas(blocos)
        self.assertEqual(self.titulos(notas[2]), ["Igual ao título do topo", "Dois textos de botão"])
        self.assertEqual(notas[2][1]["opcoes"], ["Quero o guia"])
        self.assertEqual(self.titulos(notas[3]), ["Segundo topo"])
        self.assertEqual(self.titulos(notas[4])[0], "Segundo formulário")

    def test_aguenta_bloco_pela_metade_e_limita_as_notas(self):
        from . import revisor

        ruins = regras.rascunho([{"tipo": t} for t in regras.definicoes()])
        notas = revisor.revisar(self.pagina, ruins)
        self.assertEqual(len(notas), len(ruins))
        gritos = [f"ITEM TODO EM MAIÚSCULAS NÚMERO {n}!!" for n in range(12)]
        muitas = revisor.revisar(self.pagina, [{"tipo": "beneficios", "titulo": "", "itens": gritos}])[0]
        self.assertEqual(len(muitas), revisor.MAXIMO_POR_BLOCO)

    def test_frase_do_resumo(self):
        from . import revisor

        self.assertEqual(revisor.frase({"impede": [1], "itens": [1]}, []), "Falta 1 ajuste para poder publicar.")
        self.assertEqual(revisor.frase({"impede": [1, 2], "itens": [1, 2]}, [[{"titulo": "Falta o título", "nivel": "impede"}]]), "Faltam 3 ajustes para poder publicar.")
        self.assertEqual(revisor.frase({"impede": [], "itens": [1, 2]}, []), "Pronta para publicar. Ainda dá para melhorar 2 pontos.")
        self.assertIn("não tem mais nada a apontar", revisor.frase({"impede": [], "itens": []}, []))

    def test_salvamento_devolve_as_notas_pela_posicao_da_tela(self):
        blocos = [dict(BLOCOS[0], botao="Enviar"), {"tipo": "imagem", "src": ""}] + BLOCOS[1:]
        dados = self.client.post(self.rota("estudio_rascunho"), self.envio(blocos)).json()
        notas = dados["analise"]["notas"]
        self.assertEqual(len(notas), len(blocos))
        self.assertEqual([n["titulo"] for n in notas[0]], ["Botão vago"])
        self.assertEqual([n["titulo"] for n in notas[1]], ["Falta a imagem"])
        self.assertTrue(dados["analise"]["frase"])
        tela = self.client.get(self.rota("pagina_editar"))
        self.assertContains(tela, "data-frase")
        self.assertContains(tela, "data-notas")

    def test_conselheiro_pede_para_falar_do_visitante(self):
        blocos = BLOCOS + [{"tipo": "texto", "titulo": "Quem somos", "texto": "Nós somos a maior. Nossa equipe cuida de tudo. Nosso time atende rápido."}]
        titulos = [i["titulo"] for i in conselheiro.analisar(self.pagina, blocos=blocos)["itens"]]
        self.assertIn("Fale mais do visitante", titulos)
        titulos = [i["titulo"] for i in conselheiro.analisar(self.pagina, blocos=BLOCOS)["itens"]]
        self.assertNotIn("Fale mais do visitante", titulos)
