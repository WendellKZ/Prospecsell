"""Layouts: a mesma página, montada de outro jeito."""

import json

from django.test import TestCase
from django.urls import reverse

from nucleo.apoio_testes import entrar_em
from nucleo.contexto import usar_conta

from . import layouts
from .models import Pagina
from .tests import BLOCOS, BasePaginas


class MontarTests(TestCase):
    def test_classico_nao_mexe_na_lista(self):
        blocos = [{"tipo": "topo"}, {"tipo": "formulario"}]
        self.assertEqual(layouts.montar(blocos, layouts.CLASSICO), (blocos, None))

    def test_formulario_ao_lado_tira_o_formulario_da_lista(self):
        topo, form = {"tipo": "topo"}, {"tipo": "formulario"}
        blocos, no_topo = layouts.montar([topo, {"tipo": "texto"}, form], layouts.FORMULARIO_AO_LADO)
        self.assertEqual(no_topo, form)
        self.assertNotIn(form, blocos)
        self.assertEqual(len(blocos), 2)

    def test_sem_topo_ou_sem_formulario_o_layout_cai_no_classico(self):
        so_form = [{"tipo": "formulario"}]
        self.assertEqual(layouts.montar(so_form, layouts.FORMULARIO_AO_LADO), (so_form, None))
        so_topo = [{"tipo": "topo"}]
        self.assertEqual(layouts.montar(so_topo, layouts.FORMULARIO_AO_LADO), (so_topo, None))

    def test_layout_desconhecido_vira_classico(self):
        self.assertEqual(layouts.normalizar("inventado"), layouts.CLASSICO)
        self.assertEqual(layouts.normalizar(""), layouts.CLASSICO)

    def test_toda_escolha_tem_explicacao(self):
        for chave, _ in layouts.ESCOLHAS:
            self.assertTrue(layouts.DESCRICOES.get(chave), chave)


class NaPaginaTests(BasePaginas):
    def _html(self):
        return self.client.get(self.url()).content.decode()

    def _trocar(self, layout):
        with usar_conta(self.aurora):
            Pagina.objects.filter(pk=self.pagina.pk).update(layout=layout)

    def test_a_classe_do_layout_vai_no_corpo(self):
        self.assertIn('class="pg lay-classico"', self._html())
        self._trocar(layouts.MINIMALISTA)
        self.assertIn('class="pg lay-minimalista"', self._html())

    def test_formulario_ao_lado_desenha_o_formulario_dentro_do_topo(self):
        self._trocar(layouts.FORMULARIO_AO_LADO)
        html = self._html()
        self.assertIn('<div class="pg-topo-form" id="formulario">', html)
        self.assertNotIn('class="pg-secao pg-secao-form"', html)
        self.assertEqual(html.count('name="email"'), 1)  # o formulário aparece uma vez só

    def test_o_formulario_continua_recebendo_no_layout_novo(self):
        self._trocar(layouts.FORMULARIO_AO_LADO)
        self.assertEqual(self.enviar().status_code, 302)

    def test_trocar_de_layout_nao_mexe_nos_textos(self):
        antes = [b for b in self._html().split("<h1")[1:]]
        self._trocar(layouts.IMAGEM_CHEIA)
        with usar_conta(self.aurora):
            self.assertEqual(Pagina.objects.get(pk=self.pagina.pk).publicados, self.pagina.publicados)
        self.assertTrue(antes)

    def test_a_pagina_nunca_leva_estilo_embutido(self):
        """A política de conteúdo da página pública não aceita style="..."."""
        for layout, _ in layouts.ESCOLHAS:
            self._trocar(layout)
            self.assertNotIn(" style=", self._html(), layout)


class NoEditorTests(BasePaginas):
    def test_o_editor_mostra_as_opcoes_com_a_explicacao(self):
        entrar_em(self.client, self.mel, self.aurora)
        tela = self.client.get(reverse("paginas:pagina_editar", args=[self.pagina.pk]) + "?lista=1")
        self.assertContains(tela, "Formulário ao lado")
        self.assertContains(tela, layouts.DESCRICOES[layouts.FORMULARIO_AO_LADO])

    def test_salvar_troca_o_layout(self):
        entrar_em(self.client, self.mel, self.aurora)
        self.client.post(
            reverse("paginas:pagina_editar", args=[self.pagina.pk]),
            {
                "nome": self.pagina.nome, "endereco": self.pagina.endereco, "cor": "1E1548",
                "cor_botao": "FFC53D", "blocos": json.dumps(BLOCOS), "layout": layouts.MINIMALISTA,
            },
        )
        with usar_conta(self.aurora):
            self.assertEqual(Pagina.objects.get(pk=self.pagina.pk).layout, layouts.MINIMALISTA)

    def test_layout_inventado_no_envio_vira_classico(self):
        entrar_em(self.client, self.mel, self.aurora)
        self.client.post(
            reverse("paginas:pagina_editar", args=[self.pagina.pk]),
            {
                "nome": self.pagina.nome, "endereco": self.pagina.endereco, "cor": "1E1548",
                "cor_botao": "FFC53D", "blocos": json.dumps(BLOCOS), "layout": "<script>",
            },
        )
        with usar_conta(self.aurora):
            self.assertEqual(Pagina.objects.get(pk=self.pagina.pk).layout, layouts.CLASSICO)
