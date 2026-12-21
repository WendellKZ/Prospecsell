"""Cabeçalho e rodapé da landing page: o que a pessoa escreve e o que o visitante vê."""

import json

from django.core.exceptions import ValidationError
from django.test import TestCase
from django.urls import reverse

from nucleo.apoio_testes import entrar_em
from nucleo.contexto import usar_conta

from . import ancoras, barras
from .models import Pagina
from .tests import BLOCOS, BasePaginas


class AncorasTests(TestCase):
    def test_cada_bloco_com_titulo_vira_uma_secao_com_endereco_legivel(self):
        blocos = [
            {"tipo": "topo", "titulo": "Guia da frota"},
            {"tipo": "passos", "titulo": "Como funciona"},
            {"tipo": "texto", "texto": "sem título"},
            {"tipo": "formulario", "titulo": "Quero receber"},
        ]
        self.assertEqual(
            ancoras.de(blocos),
            [
                {"id": "guia-da-frota", "rotulo": "Guia da frota"},
                {"id": "como-funciona", "rotulo": "Como funciona"},
                {"id": "formulario", "rotulo": "Quero receber"},
            ],
        )

    def test_titulo_repetido_nao_cria_duas_secoes_com_o_mesmo_endereco(self):
        blocos = [{"tipo": "texto", "titulo": "Dúvidas"}, {"tipo": "perguntas", "titulo": "Dúvidas"}]
        self.assertEqual([a["id"] for a in ancoras.de(blocos)], ["duvidas"])
        self.assertEqual(ancoras.por_posicao(blocos), {0: "duvidas"})

    def test_lixo_na_lista_nao_derruba(self):
        self.assertEqual(ancoras.de(["", None, 7]), [])
        self.assertEqual(ancoras.de(None), [])


class LinksTests(TestCase):
    def test_le_rotulo_e_destino_de_cada_linha(self):
        lidos = barras.ler_links("Como funciona | #como-funciona\nBlog | https://exemplo.test/blog", 4, {"como-funciona"})
        self.assertEqual(lidos[0], {"rotulo": "Como funciona", "destino": "#como-funciona", "fora": False})
        self.assertEqual(lidos[1]["fora"], True)

    def test_linha_em_branco_e_ignorada(self):
        self.assertEqual(len(barras.ler_links("\n\nBlog | https://exemplo.test\n\n", 4)), 1)

    def test_linha_sem_as_duas_partes_avisa(self):
        with self.assertRaisesMessage(ValidationError, "Rótulo | destino"):
            barras.ler_links("só o rótulo", 4)

    def test_destino_que_nao_e_https_nem_ancora_avisa(self):
        with self.assertRaisesMessage(ValidationError, "https://"):
            barras.ler_links("Blog | exemplo.test", 4)

    def test_ancora_que_a_pagina_nao_tem_avisa(self):
        with self.assertRaisesMessage(ValidationError, "não tem a seção"):
            barras.ler_links("Preços | #precos", 4, {"como-funciona"})

    def test_acima_do_limite_avisa(self):
        texto = "\n".join(f"L{n} | https://exemplo.test/{n}" for n in range(5))
        with self.assertRaisesMessage(ValidationError, "No máximo 4"):
            barras.ler_links(texto, 4)

    def test_whatsapp_vira_link_com_o_pais(self):
        self.assertEqual(barras.whatsapp("(11) 99999-0000"), "https://wa.me/5511999990000")
        self.assertEqual(barras.whatsapp("5511999990000"), "https://wa.me/5511999990000")
        self.assertEqual(barras.whatsapp("123"), "")

    def test_o_numero_aparece_como_se_le(self):
        self.assertEqual(barras.bonito("11999990000"), "(11) 99999-0000")
        self.assertEqual(barras.bonito("1142201234"), "(11) 4220-1234")
        self.assertEqual(barras.bonito("0800 123 4567"), "0800 123 4567")

    def test_telefone_vira_link_de_ligar(self):
        self.assertEqual(barras.telefone_link("(11) 4220-1234"), "tel:+551142201234")
        self.assertEqual(barras.telefone_link(""), "")


class NaPaginaTests(BasePaginas):
    """Da edição ao que o visitante enxerga."""

    def _ligar(self):
        with usar_conta(self.aurora):
            Pagina.objects.filter(pk=self.pagina.pk).update(
                cabecalho=True,
                cabecalho_links="O que tem | #o-que-tem\nBlog | https://exemplo.test/blog",
                cabecalho_botao="Quero o guia",
                rodape=True,
                rodape_texto="Gestão de frota sem planilha.",
                rodape_telefone="(11) 4220-1234",
                rodape_whatsapp="11999990000",
                rodape_email="contato@aurora.test",
                rodape_endereco="Rua das Flores, 10, São Paulo",
                rodape_links="Termos | https://exemplo.test/termos",
                rodape_instagram="https://instagram.com/aurora",
                rodape_privacidade="https://exemplo.test/privacidade",
            )

    def _no_ar(self):
        return self.client.get(
            reverse("paginas_publico:pagina", args=[self.aurora.identificador, self.pagina.endereco])
        ).content.decode()

    def test_desligados_a_pagina_sai_como_antes(self):
        html = self._no_ar()
        self.assertNotIn("pg-barra", html)
        self.assertIn('<footer class="pg-pe">', html)

    def test_ligados_a_barra_e_o_rodape_aparecem(self):
        self._ligar()
        html = self._no_ar()
        self.assertIn('class="pg-barra', html)
        self.assertIn(">O que tem</a>", html)
        self.assertIn('href="#formulario">Quero o guia</a>', html)
        self.assertIn("Gestão de frota sem planilha.", html)
        self.assertIn("WhatsApp (11) 99999-0000", html)
        self.assertIn('href="https://wa.me/5511999990000"', html)
        self.assertIn('href="tel:+551142201234"', html)
        self.assertIn('href="mailto:contato@aurora.test"', html)
        self.assertIn("Política de privacidade", html)
        self.assertIn(">Instagram</a>", html)
        self.assertNotIn('<footer class="pg-pe">', html)

    def test_o_link_do_cabecalho_chega_na_secao(self):
        """A seção precisa ter o id para onde o link aponta."""
        self._ligar()
        with usar_conta(self.aurora):
            ids = ancoras.ids(Pagina.objects.get(pk=self.pagina.pk).publicados)
        self.assertIn("o-que-tem", ids)
        self.assertIn('id="o-que-tem"', self._no_ar())

    def test_link_para_secao_que_saiu_da_pagina_e_ignorado_sem_quebrar(self):
        self._ligar()
        with usar_conta(self.aurora):
            p = Pagina.objects.get(pk=self.pagina.pk)
            p.cabecalho_links = "Preços | #precos-que-nao-existem\nBlog | https://exemplo.test/blog"
            p.save()
        html = self._no_ar()
        self.assertNotIn("precos-que-nao-existem", html)
        self.assertIn("https://exemplo.test/blog", html)

    def test_o_editor_recusa_ancora_que_a_pagina_nao_tem(self):
        entrar_em(self.client, self.mel, self.aurora)
        resposta = self.client.post(
            reverse("paginas:pagina_editar", args=[self.pagina.pk]),
            {
                "nome": self.pagina.nome, "endereco": self.pagina.endereco, "cor": "1E1548", "cor_botao": "FFC53D",
                "blocos": json.dumps(BLOCOS), "cabecalho": "1", "cabecalho_links": "Preços | #nao-existe",
            },
        )
        self.assertEqual(resposta.status_code, 200)
        self.assertContains(resposta, "não tem a seção")

    def test_o_editor_mostra_as_secoes_disponiveis(self):
        entrar_em(self.client, self.mel, self.aurora)
        tela = self.client.get(reverse("paginas:pagina_editar", args=[self.pagina.pk]) + "?lista=1")
        self.assertContains(tela, "Seções desta página:")
