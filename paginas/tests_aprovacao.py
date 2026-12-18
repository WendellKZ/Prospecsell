"""O link de aprovação: o rascunho mostrado a alguém de fora, que responde antes de a página ir ao ar."""

from datetime import timedelta

from django.core import mail
from django.core.cache import cache
from django.test import Client
from django.urls import reverse
from django.utils import timezone

from identidade.models import Conta
from identidade.servicos import RegraQuebrada
from nucleo.apoio_testes import entrar_em
from nucleo.contexto import usar_conta
from nucleo.models import Registro

from . import aprovacao, servicos
from .models import Aprovacao, Pagina
from .tests import BLOCOS, BasePaginas
from .tests_enviada import PAGINA, solto


class BaseAprovacao(BasePaginas):
    def setUp(self):
        super().setUp()
        cache.clear()

    def criar(self, pagina=None, **dados):
        with usar_conta(self.aurora):
            return aprovacao.criar(pagina or self.pagina, self.mel, **dados)

    def link(self, item):
        return reverse("paginas_publico:aprovar", args=[item.chave])

    def responder(self, item, cliente=None, **dados):
        envio = {"decisao": "aprovar", "nome": "Rita Cliente", "comentario": ""}
        envio.update(dados)
        return (cliente or Client()).post(self.link(item), envio)


class CriarLinkTests(BaseAprovacao):
    def test_link_guarda_o_retrato_do_rascunho_e_tem_segredo_comprido(self):
        item = self.criar(para="  Rita   Cliente ", recado="Confira o título")
        self.assertRegex(item.chave, r"^[A-Za-z0-9_-]{40,}$")
        self.assertEqual((item.para, item.recado, item.situacao), ("Rita Cliente", "Confira o título", "aguardando"))
        self.assertEqual(item.retrato["blocos"], BLOCOS)
        self.assertAlmostEqual((item.expira_em - timezone.now()).days, aprovacao.VALIDADE_DIAS - 1, delta=1)
        self.assertEqual(self.link(item), f"/p/aprovar-{item.chave}/")
        outro = self.criar()
        self.assertNotEqual(outro.chave, item.chave)
        with usar_conta(self.aurora):
            self.assertTrue(Registro.objects.filter(descricao__contains="link de aprovação da página Guia da frota para Rita Cliente").exists())

    def test_pela_tela_da_pagina(self):
        entrar_em(self.client, self.mel, self.aurora)
        resposta = self.client.post(reverse("paginas:aprovacao_nova", args=[self.pagina.pk]), {"para": "Rita", "recado": "Veja o topo"})
        self.assertRedirects(resposta, reverse("paginas:pagina", args=[self.pagina.pk]) + "#aprovacao", fetch_redirect_response=False)
        with usar_conta(self.aurora):
            item = Aprovacao.objects.get()
        tela = self.client.get(reverse("paginas:pagina", args=[self.pagina.pk]))
        self.assertContains(tela, f"http://testserver/p/aprovar-{item.chave}/")
        self.assertContains(tela, "Aguardando resposta")
        self.assertContains(tela, "A página aguarda aprovação")

    def test_quem_nao_e_do_marketing_nao_cria_nem_cancela(self):
        item = self.criar()
        entrar_em(self.client, self.carla, self.aurora)
        self.assertEqual(self.client.post(reverse("paginas:aprovacao_nova", args=[self.pagina.pk])).status_code, 403)
        self.assertEqual(self.client.post(reverse("paginas:aprovacao_cancelar", args=[self.pagina.pk, item.pk])).status_code, 403)
        entrar_em(self.client, self.elisa, self.boreal)  # outra conta não alcança a página nem o link
        self.assertEqual(self.client.post(reverse("paginas:aprovacao_nova", args=[self.pagina.pk])).status_code, 404)
        self.assertEqual(self.client.post(reverse("paginas:aprovacao_cancelar", args=[self.pagina.pk, item.pk])).status_code, 404)
        self.assertEqual(self.client.post(reverse("paginas:aprovacao_cancelar", args=[self.pagina_b.pk, item.pk])).status_code, 404)

    def test_pagina_vazia_e_limite_de_links_em_aberto(self):
        with usar_conta(self.aurora):
            vazia = self.criar_pagina(no_ar=False, endereco="vazia", blocos=[])
            with self.assertRaisesMessage(RegraQuebrada, "não tem conteúdo"):
                aprovacao.criar(vazia, self.mel)
        for _ in range(aprovacao.MAXIMO_EM_ABERTO):
            self.criar()
        with self.assertRaisesMessage(RegraQuebrada, "links aguardando"):
            self.criar()


class QuemRecebeTests(BaseAprovacao):
    """A tela de quem recebe o link, sem login."""

    def test_abre_sem_login_e_mostra_o_rascunho_num_quadro(self):
        item = self.criar(para="Rita", recado="Confira o título")
        tela = Client().get(self.link(item))
        self.assertEqual(tela.status_code, 200)
        for trecho in ("Aprovação da página", "Guia da frota", "Confira o título", "Aprovo esta página", "Peço ajustes", f"/p/aprovar-{item.chave}/pagina/", 'value="Rita"'):
            self.assertContains(tela, trecho)
        self.assertEqual(tela["X-Robots-Tag"], "noindex, nofollow")
        self.assertEqual(tela["Referrer-Policy"], "same-origin")
        self.assertEqual(tela["Cache-Control"], "no-store")
        self.assertIn("frame-ancestors 'none'", tela["Content-Security-Policy"])

    def test_o_quadro_mostra_a_versao_do_link_com_o_envio_desligado(self):
        item = self.criar()
        with usar_conta(self.aurora):
            self.pagina.blocos = [dict(BLOCOS[0], titulo="Título que veio depois do link")] + BLOCOS[1:]
            self.pagina.save()
        dentro = Client().get(self.link(item) + "pagina/")
        self.assertContains(dentro, BLOCOS[0]["titulo"])
        self.assertNotContains(dentro, "Título que veio depois do link")
        self.assertContains(dentro, "Versão para aprovação")
        self.assertNotContains(dentro, "Só a equipe vê")
        self.assertNotContains(dentro, "csrfmiddlewaretoken")
        self.assertNotContains(dentro, "/enviar/")
        self.assertContains(dentro, '<meta name="robots" content="noindex">')
        self.assertEqual(dentro["X-Frame-Options"], "SAMEORIGIN")
        self.assertIn("frame-ancestors 'self'", dentro["Content-Security-Policy"])
        self.assertEqual(dentro["X-Robots-Tag"], "noindex, nofollow")
        with usar_conta(self.aurora):
            self.assertEqual(servicos.numeros(self.pagina)["visitas"], 0)  # ver o link não conta visita

    def test_rascunho_de_pagina_que_nunca_foi_ao_ar(self):
        with usar_conta(self.aurora):
            rascunho = self.criar_pagina(no_ar=False, endereco="rascunho")
        item = self.criar(rascunho)
        self.assertEqual(Client().get(self.url(rascunho)).status_code, 404)  # no endereço público, nada
        self.assertContains(Client().get(self.link(item) + "pagina/"), BLOCOS[0]["titulo"])

    def test_pagina_enviada_pronta_tambem_vai_para_aprovacao(self):
        with usar_conta(self.aurora):
            pronta = servicos.criar_enviada("Pronta", solto(PAGINA), self.mel, self.aurora)
        item = self.criar(pronta)
        dentro = Client().get(self.link(item) + "pagina/")
        self.assertContains(dentro, "Custo por quilômetro sob controle")
        self.assertContains(dentro, "Versão para aprovação")
        self.assertNotContains(dentro, "csrfmiddlewaretoken")
        politica = dentro["Content-Security-Policy"]
        for trecho in ("default-src 'none'", "form-action 'none'", "frame-ancestors 'self'"):
            self.assertIn(trecho, politica)
        self.assertNotIn("allow-scripts", politica)

    def test_segredo_errado_ou_conta_suspensa_nao_abre(self):
        item = self.criar()
        for chave in ("x" * 43, item.chave[:-1] + ("A" if item.chave[-1] != "A" else "B"), "curta", "../../etc/passwd" + "a" * 30):
            self.assertEqual(Client().get(f"/p/aprovar-{chave}/").status_code, 404, chave)
        self.assertEqual(Client().get(f"/p/aprovar-{'x' * 43}/pagina/").status_code, 404)
        Conta.objects.filter(pk=self.aurora.pk).update(situacao=Conta.Situacao.SUSPENSA)
        self.assertEqual(Client().get(self.link(item)).status_code, 404)
        self.assertEqual(Client().get(self.link(item) + "pagina/").status_code, 404)

    def test_link_cancelado_ou_vencido_avisa_e_nao_mostra_a_pagina(self):
        cancelado, vencido = self.criar(), self.criar()
        entrar_em(self.client, self.mel, self.aurora)
        self.client.post(reverse("paginas:aprovacao_cancelar", args=[self.pagina.pk, cancelado.pk]))
        Aprovacao.todas.filter(pk=vencido.pk).update(expira_em=timezone.now() - timedelta(minutes=1))
        for item, texto in ((cancelado, "cancelado por quem enviou"), (vencido, "O prazo dele terminou")):
            tela = Client().get(self.link(item))
            self.assertEqual(tela.status_code, 410)
            self.assertContains(tela, "Este link não vale mais", status_code=410)
            self.assertContains(tela, texto, status_code=410)
            self.assertNotContains(tela, "<iframe", status_code=410)
            self.assertEqual(Client().get(self.link(item) + "pagina/").status_code, 404)
            self.assertEqual(self.responder(item).status_code, 400)
        with usar_conta(self.aurora):
            self.assertFalse(Aprovacao.objects.filter(situacao="aprovada").exists())


class RespostaTests(BaseAprovacao):
    def test_aprovar_grava_avisa_e_fecha_o_link(self):
        item = self.criar(para="Rita")
        visitante = Client(enforce_csrf_checks=True)
        self.assertEqual(visitante.post(self.link(item), {"decisao": "aprovar", "nome": "Rita"}).status_code, 403)  # sem a proteção do formulário
        # Como o navegador envia: com a proteção da tela e a origem do próprio site.
        tela = visitante.get(self.link(item))
        envio = {"decisao": "aprovar", "nome": "Rita Cliente", "comentario": "Pode publicar.", "csrfmiddlewaretoken": tela.context["csrf_token"]}
        self.assertEqual(visitante.post(self.link(item), envio, headers={"origin": "null"}).status_code, 403)  # origem vazia é recusada
        resposta = visitante.post(self.link(item), envio, headers={"origin": "http://testserver"})
        self.assertRedirects(resposta, self.link(item), fetch_redirect_response=False)
        with usar_conta(self.aurora):
            item.refresh_from_db()
            self.assertEqual((item.situacao, item.respondido_por, item.comentario), ("aprovada", "Rita Cliente", "Pode publicar."))
            self.assertIsNotNone(item.respondido_em)
            self.assertTrue(Registro.objects.filter(descricao="Rita Cliente aprovou a página Guia da frota pelo link de aprovação").exists())
            self.assertEqual(aprovacao.estado(self.pagina)[0], "aprovada")
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].to, [self.mel.email])
        self.assertEqual(mail.outbox[0].subject, "Rita Cliente aprovou a página Guia da frota")
        self.assertIn(f"/paginas/{self.pagina.pk}/", mail.outbox[0].body)
        depois = Client().get(self.link(item))
        self.assertContains(depois, "Resposta registrada")
        self.assertContains(depois, "Pode publicar.")
        self.assertNotContains(depois, "Aprovo esta página")
        segunda = self.responder(item, decisao="ajustes", comentario="Mudei de ideia")
        self.assertEqual(segunda.status_code, 400)
        with usar_conta(self.aurora):
            item.refresh_from_db()
            self.assertEqual(item.situacao, "aprovada")

    def test_pedir_ajustes_exige_dizer_o_que_mudar(self):
        item = self.criar()
        for dados, erro in (
            ({"decisao": "ajustes", "comentario": "   "}, "Diga o que precisa mudar."),
            ({"decisao": "aprovar", "nome": "  "}, "Escreva o seu nome."),
            ({"decisao": "apagar-tudo"}, "Escolha aprovar ou pedir ajustes."),
        ):
            resposta = self.responder(item, **dados)
            self.assertContains(resposta, erro, status_code=400)
        resposta = self.responder(item, decisao="ajustes", comentario="O título promete demais.\n<script>alert(1)</script>")
        self.assertEqual(resposta.status_code, 302)
        with usar_conta(self.aurora):
            self.assertEqual(aprovacao.estado(self.pagina)[0], "ajustes")
        self.assertEqual(mail.outbox[0].subject, "Rita Cliente pediu ajustes na página Guia da frota")
        tela = Client().get(self.link(item))
        self.assertContains(tela, "&lt;script&gt;alert(1)&lt;/script&gt;")
        self.assertNotContains(tela, "<script>alert(1)")
        entrar_em(self.client, self.mel, self.aurora)
        detalhe = self.client.get(reverse("paginas:pagina", args=[self.pagina.pk]))
        self.assertContains(detalhe, "Ajustes pedidos")
        self.assertContains(detalhe, "Pediram ajustes na página")
        self.assertNotContains(detalhe, "<script>alert(1)")

    def test_muitas_tentativas_seguidas_sao_seguradas(self):
        item = self.criar()
        cliente = Client()
        for _ in range(10):
            self.assertContains(self.responder(item, cliente, nome=""), "Escreva o seu nome.", status_code=400)
        self.assertContains(self.responder(item, cliente), "Muitas tentativas", status_code=400)
        with usar_conta(self.aurora):
            item.refresh_from_db()
            self.assertEqual(item.situacao, "aguardando")


class EstadoTests(BaseAprovacao):
    """A tela da página diz em que pé está a aprovação do rascunho de agora."""

    def estado(self):
        with usar_conta(self.aurora):
            self.pagina.refresh_from_db()
            return aprovacao.estado(self.pagina)[0]

    def mudar_o_rascunho(self, titulo="Outro título para o guia"):
        with usar_conta(self.aurora):
            self.pagina.blocos = [dict(BLOCOS[0], titulo=titulo)] + BLOCOS[1:]
            self.pagina.save()

    def test_do_link_a_aprovacao_e_a_mudanca_depois_dela(self):
        self.assertEqual(self.estado(), "nenhuma")
        item = self.criar()
        self.assertEqual(self.estado(), "aguardando")
        self.responder(item)
        self.assertEqual(self.estado(), "aprovada")
        self.mudar_o_rascunho()
        self.assertEqual(self.estado(), "aprovada_antes")
        with usar_conta(self.aurora):
            titulos = [i["titulo"] for i in servicos.analise(self.pagina)["itens"]]
        self.assertIn("O rascunho mudou depois da aprovação", titulos)
        novo = self.criar()
        self.assertEqual(self.estado(), "aguardando")  # link novo, mais recente que a resposta antiga
        self.responder(novo, decisao="ajustes", comentario="Volte o título de antes.")
        self.assertEqual(self.estado(), "ajustes")

    def test_aviso_nao_muda_a_nota_nem_impede_publicar(self):
        with usar_conta(self.aurora):
            antes = servicos.analise(self.pagina)
        self.criar()
        with usar_conta(self.aurora):
            depois = servicos.analise(self.pagina)
            self.assertEqual((depois["nota"], depois["impede"]), (antes["nota"], antes["impede"]))
            self.assertEqual(len(depois["itens"]), len(antes["itens"]) + 1)
            self.assertEqual(depois["aprovacao"], "aguardando")
            # A análise da versão que ainda está na tela do editor não fala de aprovação.
            self.assertNotIn("A página aguarda aprovação", [i["titulo"] for i in servicos.analise(self.pagina, blocos=BLOCOS)["itens"]])

    def test_publicar_sem_a_resposta_avisa(self):
        self.mudar_o_rascunho()
        self.criar(para="Rita")
        entrar_em(self.client, self.mel, self.aurora)
        resposta = self.client.post(reverse("paginas:pagina_acao", args=[self.pagina.pk]), {"acao": "publicar"}, follow=True)
        self.assertContains(resposta, "Página no ar.")
        self.assertContains(resposta, "foi ao ar sem a resposta de Rita")

    def test_excluir_a_pagina_leva_os_links(self):
        item = self.criar()
        with usar_conta(self.aurora):
            servicos.excluir(self.pagina, self.mel)
        self.assertEqual(Client().get(self.link(item)).status_code, 404)
        self.assertFalse(Aprovacao.todas.filter(pk=item.pk).exists())
