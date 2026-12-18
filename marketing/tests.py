import json
import smtplib
from datetime import timedelta
from decimal import Decimal
from unittest import mock

from django.core import mail
from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.test import Client
from django.urls import reverse
from django.utils import timezone

from comercial.models import Empresa, Negocio, Pessoa
from comercial.tests import Base
from comercial import servicos as comercial
from nucleo.contexto import SemConta, usar_conta
from nucleo.models import Registro

from . import blocos, envio, segmentos, servicos
from .demonstracao import semear_marketing
from .models import (
    Ajustes,
    Bloqueio,
    Campanha,
    Contato,
    Envio,
    Etiqueta,
    EventoDoContato,
    Marcacao,
    Segmento,
)

BL = Contato.BaseLegal.CONSENTIMENTO
BLOCOS = [
    {"tipo": "titulo", "texto": "Olá, {primeiro_nome}"},
    {"tipo": "texto", "texto": "Uma novidade para a {empresa}."},
    {"tipo": "botao", "texto": "Ver", "url": "https://destino.example/pagina?a=1&b=2"},
]


class BaseMarketing(Base):
    """Na Aurora: três contatos (Joana, do cadastro; Rui e Sara, avulsos). Na Boreal: um."""

    def setUp(self):
        super().setUp()
        with usar_conta(self.aurora):
            self.joana.email = "joana@acme.test"
            self.joana.save()
            self.c_joana = self.contato("joana@acme.test", nome="Joana Dias")
            self.rui = self.contato("rui@um.test", nome="Rui Lopes", empresa_nome="Um Ltda")
            self.sara = self.contato("sara@dois.test", nome="Sara Melo")
            ajustes = Ajustes.da_conta()
            ajustes.rodape = "Aurora · Rua Um, 10"
            ajustes.save()
        with usar_conta(self.boreal):
            self.da_boreal = self.contato("pedro@zeta.test", nome="Pedro Boreal")

    def contato(self, email, **campos):
        return servicos.criar_contato(email, BL, "Pediu no formulário", **campos)

    def campanha(self, segmento=None, **extras):
        dados = {"nome": "Novidades", "assunto": "Oi, {primeiro_nome}", "blocos": BLOCOS, "segmento": segmento}
        dados.update(extras)
        return Campanha.objects.create(**dados)

    def enviar(self, campanha):
        """Inicia e anda a fila, como a tela faz."""
        with usar_conta(self.aurora):
            envio.iniciar(campanha, self.ana)
        return envio.processar_fila(self.aurora)


class AcessoTests(BaseMarketing):
    def test_quem_abre_o_marketing(self):
        for pessoa, espera in ((self.ana, 200), (self.bruno, 200), (self.mel, 200), (self.carla, 403), (self.fin, 403)):
            self.como(pessoa)
            for nome in ("marketing:painel", "marketing:contatos", "marketing:segmentos", "marketing:emails"):
                self.assertEqual(self.client.get(reverse(nome)).status_code, espera, f"{pessoa.email} {nome}")

    def test_ajustes_nao_abrem_para_o_gestor(self):
        self.como(self.bruno)
        self.assertEqual(self.client.get(reverse("marketing:ajustes")).status_code, 403)
        self.como(self.mel)
        self.assertEqual(self.client.get(reverse("marketing:ajustes")).status_code, 200)

    def test_sem_login_vai_para_a_entrada(self):
        resposta = self.client.get(reverse("marketing:painel"))
        self.assertEqual(resposta.status_code, 302)

    def test_barra_lateral_mostra_o_marketing_so_para_quem_abre(self):
        self.como(self.mel)
        self.assertContains(self.client.get(reverse("inicio:inicio")), reverse("marketing:painel"))
        self.como(self.carla)
        self.assertNotContains(self.client.get(reverse("inicio:inicio")), reverse("marketing:painel"))


class IsolamentoTests(BaseMarketing):
    def test_modelos_falham_fora_de_uma_conta(self):
        for modelo in (Ajustes, Contato, Etiqueta, Marcacao, Bloqueio, Segmento, Campanha, Envio, EventoDoContato):
            with self.assertRaises(SemConta, msg=modelo.__name__):
                modelo.objects.count()

    def test_contato_de_outra_conta_nao_existe(self):
        self.como(self.ana)
        for nome in ("marketing:contato", "marketing:contato_editar", "marketing:contato_funil"):
            self.assertEqual(self.client.get(reverse(nome, args=[self.da_boreal.pk])).status_code, 404, nome)
        for nome, dados in (("marketing:contato_acao", {"acao": "excluir"}), ("marketing:contato_dados", {})):
            self.assertEqual(self.client.post(reverse(nome, args=[self.da_boreal.pk]), dados).status_code, 404, nome)
        self.assertTrue(Contato.todas.filter(pk=self.da_boreal.pk).exists())

    def test_lista_e_painel_so_tem_a_propria_conta(self):
        self.como(self.ana)
        resposta = self.client.get(reverse("marketing:contatos"))
        self.assertContains(resposta, "rui@um.test")
        self.assertNotContains(resposta, "pedro@zeta.test")
        self.assertEqual(self.client.get(reverse("marketing:painel")).context["contatos"]["total"], 3)

    def test_segmento_e_email_de_outra_conta_nao_existem(self):
        with usar_conta(self.boreal):
            segmento = Segmento.objects.create(nome="Da Boreal")
            campanha = Campanha.objects.create(nome="Da Boreal", assunto="x", blocos=BLOCOS)
        self.como(self.ana)
        self.assertEqual(self.client.get(reverse("marketing:segmento", args=[segmento.pk])).status_code, 404)
        for nome in ("marketing:email", "marketing:email_editar", "marketing:email_previa", "marketing:email_enviar"):
            self.assertEqual(self.client.get(reverse(nome, args=[campanha.pk])).status_code, 404, nome)

    def test_mesmo_email_pode_estar_em_duas_contas(self):
        with usar_conta(self.boreal):
            self.contato("rui@um.test")
        self.assertEqual(Contato.todas.filter(email="rui@um.test").count(), 2)

    def test_segmento_de_uma_conta_nao_pega_contato_de_outra(self):
        with usar_conta(self.aurora):
            self.assertEqual(segmentos.consulta("todas", []).count(), 3)

    def test_fila_de_uma_conta_nao_envia_a_de_outra(self):
        with usar_conta(self.boreal):
            ajustes = Ajustes.da_conta()
            ajustes.rodape = "Boreal"
            ajustes.save()
            envio.iniciar(Campanha.objects.create(nome="B", assunto="B", blocos=BLOCOS), self.elisa)
        self.assertEqual(envio.processar_fila(self.aurora), (0, 0))
        self.assertEqual(len(mail.outbox), 0)
        self.assertEqual(envio.processar_fila(self.boreal), (1, 0))
        self.assertEqual(mail.outbox[0].to, ["pedro@zeta.test"])


class ContatoTests(BaseMarketing):
    def test_criar_liga_a_pessoa_do_cadastro_pelo_email(self):
        self.assertEqual(self.c_joana.pessoa_id, self.joana.pk)
        self.assertIsNone(self.rui.pessoa_id)

    def test_cadastro_pela_tela_pede_base_legal_e_recusa_email_repetido(self):
        self.como(self.mel)
        url = reverse("marketing:contato_novo")
        dados = {"email": "Nova@Tres.test", "nome": "Nova", "base_legal": BL, "base_legal_detalhe": ""}
        self.assertContains(self.client.post(url, dados), "Este campo é obrigatório")
        dados["base_legal_detalhe"] = "Pediu no evento"
        self.assertEqual(self.client.post(url, dados).status_code, 302)
        with usar_conta(self.aurora):
            novo = Contato.objects.get(email="nova@tres.test")
            self.assertEqual(novo.eventos.filter(tipo="base_legal").count(), 1)
        self.assertContains(self.client.post(url, dados), "Já existe um contato com este e-mail")

    def test_editar_anota_a_mudanca_de_base_legal(self):
        self.como(self.mel)
        dados = {"email": "rui@um.test", "nome": "Rui", "base_legal": "contrato", "base_legal_detalhe": "Cliente desde 2024"}
        self.client.post(reverse("marketing:contato_editar", args=[self.rui.pk]), dados)
        rui = self.reler(self.rui)
        self.assertEqual(rui.base_legal, "contrato")
        with usar_conta(self.aurora):
            self.assertEqual(rui.eventos.filter(tipo="base_legal").count(), 2)

    def test_etiquetar_e_tirar(self):
        self.como(self.mel)
        url = reverse("marketing:contato_acao", args=[self.rui.pk])
        self.client.post(url, {"acao": "etiquetar", "nome": "  Evento  de março "})
        self.client.post(url, {"acao": "etiquetar", "nome": "evento de março"})
        with usar_conta(self.aurora):
            etiqueta = Etiqueta.objects.get()
            self.assertEqual(etiqueta.nome, "Evento de março")
            self.assertEqual(Marcacao.objects.count(), 1)
        self.client.post(url, {"acao": "tirar_etiqueta", "etiqueta": etiqueta.pk})
        with usar_conta(self.aurora):
            self.assertEqual(Marcacao.objects.count(), 0)

    def test_descadastrar_bloqueia_e_recadastrar_pede_o_pedido(self):
        self.como(self.mel)
        url = reverse("marketing:contato_acao", args=[self.rui.pk])
        self.client.post(url, {"acao": "descadastrar"})
        self.assertFalse(self.reler(self.rui).pode_receber)
        self.assertEqual(Bloqueio.todas.filter(conta=self.aurora).count(), 1)
        self.client.post(url, {"acao": "recadastrar", "detalhe": " "})
        self.assertFalse(self.reler(self.rui).pode_receber)
        self.client.post(url, {"acao": "recadastrar", "detalhe": "Pediu por e-mail em 10/12"})
        self.assertTrue(self.reler(self.rui).pode_receber)
        self.assertEqual(Bloqueio.todas.filter(conta=self.aurora).count(), 0)

    def test_quem_saiu_continua_fora_mesmo_excluido_e_importado_de_novo(self):
        with usar_conta(self.aurora):
            servicos.descadastrar(self.rui)
            servicos.excluir_contato(self.rui, self.ana)
            self.assertFalse(Contato.objects.filter(email="rui@um.test").exists())
            r = servicos.importar([{"email": "rui@um.test", "nome": "Rui"}], BL, "Planilha")
            self.assertEqual((r["novos"], r["bloqueados"]), (1, 1))
            self.assertFalse(Contato.objects.get(email="rui@um.test").pode_receber)
        # O bloqueio guarda só o resumo, não o endereço.
        self.assertNotIn("rui", Bloqueio.todas.get(conta=self.aurora).resumo)

    def test_bloqueio_e_por_conta(self):
        with usar_conta(self.aurora):
            servicos.descadastrar(self.rui)
        with usar_conta(self.boreal):
            self.assertTrue(self.contato("rui@um.test").pode_receber)

    def test_dados_do_titular_baixam_e_ficam_no_registro(self):
        self.como(self.mel)
        resposta = self.client.post(reverse("marketing:contato_dados", args=[self.rui.pk]))
        self.assertIn("attachment", resposta["Content-Disposition"])
        dados = json.loads(resposta.content)
        self.assertEqual(dados["email"], "rui@um.test")
        self.assertEqual(dados["base_legal"], "Consentimento")
        self.assertTrue(dados["historico"])
        with usar_conta(self.aurora):
            self.assertTrue(Registro.objects.filter(acao="exportou", descricao__contains="rui@um.test").exists())
        self.assertEqual(self.client.get(reverse("marketing:contato_dados", args=[self.rui.pk])).status_code, 405)

    def test_excluir_apaga_o_historico_e_registra(self):
        self.como(self.mel)
        self.client.post(reverse("marketing:contato_acao", args=[self.rui.pk]), {"acao": "excluir"})
        self.assertFalse(Contato.todas.filter(pk=self.rui.pk).exists())
        self.assertFalse(EventoDoContato.todas.filter(contato_id=self.rui.pk).exists())
        with usar_conta(self.aurora):
            self.assertTrue(Registro.objects.filter(acao="excluiu", descricao__contains="rui@um.test").exists())

    def test_exportar_lista_registra_quem_exportou_e_protege_a_planilha(self):
        with usar_conta(self.aurora):
            self.contato("formula@x.test", nome="=SOMA(A1:A9)")
        self.como(self.mel)
        resposta = self.client.post(reverse("marketing:contatos_exportar"))
        texto = resposta.content.decode("utf-8-sig")
        self.assertIn("rui@um.test", texto)
        self.assertIn("'=SOMA(A1:A9)", texto)
        self.assertNotIn("pedro@zeta.test", texto)
        with usar_conta(self.aurora):
            registro = Registro.objects.filter(acao="exportou").latest("quando")
            self.assertIn("4 contatos", registro.descricao)
            self.assertEqual(registro.quem, self.mel)

    def test_devolvidos_colados(self):
        self.como(self.mel)
        self.client.post(reverse("marketing:contatos_devolvidos"), {"enderecos": "RUI@um.test; nada@x.test\nsara@dois.test"})
        self.assertIsNotNone(self.reler(self.rui).devolvido_em)
        self.assertIsNotNone(self.reler(self.sara).devolvido_em)
        self.assertIsNone(self.reler(self.c_joana).devolvido_em)

    def test_trazer_do_cadastro(self):
        with usar_conta(self.aurora):
            Pessoa.objects.create(empresa=self.acme, nome="Novo Cadastro", email="Novo@Acme.test", cargo="Compras")
            Pessoa.objects.create(empresa=self.acme, nome="Sem E-mail")
        self.como(self.mel)
        url = reverse("marketing:contatos_do_cadastro")
        resposta = self.client.get(url)
        self.assertEqual(resposta.context["total"], 1)  # a Joana já é contato; quem não tem e-mail não entra
        pessoa = resposta.context["pessoas"][0]
        self.client.post(url, {"base_legal": "interesse", "base_legal_detalhe": "Clientes ativos", "pessoa": [pessoa.pk]})
        with usar_conta(self.aurora):
            novo = Contato.objects.get(email="novo@acme.test")
            self.assertEqual((novo.pessoa_id, novo.origem, novo.empresa_nome), (pessoa.pk, "cadastro", "Acme Aurora"))

    def test_importar_planilha(self):
        planilha = (
            "Nome;E-mail;Cargo;Empresa;Coluna que não conheço\n"
            "Rui Novo Nome;rui@um.test;Diretor;Outra;x\n"
            "Lia;LIA@quatro.test;Sócia;Quatro;x\n"
            "Lia de novo;lia@quatro.test;;;\n"
            "Sem arroba;invalido;;;\n"
        ).encode("latin-1")
        self.como(self.mel)
        resposta = self.client.post(
            reverse("marketing:contatos_importar"),
            {
                "planilha": SimpleUploadedFile("contatos.csv", planilha, "text/csv"),
                "base_legal": BL,
                "base_legal_detalhe": "Lista do evento",
                "etiqueta": "Evento",
            },
            follow=True,
        )
        self.assertContains(resposta, "1 contatos novos, 1 completados, 1 linhas com e-mail inválido, 1 repetidas")
        with usar_conta(self.aurora):
            lia = Contato.objects.get(email="lia@quatro.test")
            self.assertEqual((lia.nome, lia.cargo, lia.origem), ("Lia", "Sócia", "importacao"))
            rui = Contato.objects.get(email="rui@um.test")
            self.assertEqual((rui.nome, rui.cargo, rui.empresa_nome), ("Rui Lopes", "Diretor", "Um Ltda"))
            self.assertEqual(Marcacao.objects.filter(etiqueta__nome="Evento").count(), 2)

    def test_planilha_sem_coluna_de_email_e_recusada(self):
        self.como(self.mel)
        resposta = self.client.post(
            reverse("marketing:contatos_importar"),
            {
                "planilha": SimpleUploadedFile("c.csv", b"Nome,Telefone\nRui,11\n", "text/csv"),
                "base_legal": BL,
                "base_legal_detalhe": "x",
            },
        )
        self.assertContains(resposta, "Não achei a coluna de e-mail")


class FunilTests(BaseMarketing):
    def test_passar_ao_funil_cria_empresa_pessoa_e_negocio(self):
        self.como(self.mel)
        url = reverse("marketing:contato_funil", args=[self.rui.pk])
        self.assertContains(self.client.get(url), "Um Ltda")
        dados = {"titulo": "Interesse do Rui", "empresa_nome": "Um Ltda", "responsavel": self.carla.pk, "observacoes": "Pediu preço"}
        self.assertRedirects(self.client.post(url, dados), reverse("marketing:contato", args=[self.rui.pk]))
        with usar_conta(self.aurora):
            negocio = Negocio.objects.get(titulo="Interesse do Rui")
            self.assertEqual(negocio.origem, "marketing")
            self.assertEqual(negocio.etapa, self.etapas[0])
            self.assertEqual(negocio.responsavel, self.carla)
            self.assertEqual(negocio.empresa.nome, "Um Ltda")
            self.assertEqual(negocio.pessoa.email, "rui@um.test")
            self.assertEqual(self.reler(self.rui).pessoa_id, negocio.pessoa_id)
            self.assertEqual(negocio.historico.count(), 1)
            self.assertTrue(self.rui.eventos.filter(tipo="funil").exists())
        # A vendedora é avisada por e-mail.
        self.assertEqual(mail.outbox[-1].to, [self.carla.email])
        self.assertIn("Interesse do Rui", mail.outbox[-1].subject)

    def test_contato_do_cadastro_usa_a_empresa_dele(self):
        self.como(self.mel)
        url = reverse("marketing:contato_funil", args=[self.c_joana.pk])
        self.assertNotIn("empresa_nome", self.client.get(url).context["form"].fields)
        self.client.post(url, {"titulo": "Mais licenças"})
        with usar_conta(self.aurora):
            negocio = Negocio.objects.get(titulo="Mais licenças")
            self.assertEqual((negocio.empresa, negocio.pessoa, negocio.responsavel), (self.acme, self.joana, None))
            self.assertEqual(Empresa.objects.count(), 1)

    def test_responsavel_de_outra_conta_e_recusado(self):
        self.como(self.mel)
        url = reverse("marketing:contato_funil", args=[self.rui.pk])
        resposta = self.client.post(url, {"titulo": "x", "empresa_nome": "Um", "responsavel": self.elisa.pk})
        self.assertEqual(resposta.status_code, 200)
        self.assertFalse(Negocio.todas.filter(titulo="x").exists())


class SegmentoTests(BaseMarketing):
    def setUp(self):
        super().setUp()
        with usar_conta(self.aurora):
            self.vip = servicos.etiquetar(self.rui, "VIP")
            servicos.etiquetar(self.sara, "VIP")
            servicos.etiquetar(self.sara, "Evento")
            self.evento = Etiqueta.objects.get(nome="Evento")
            self.acme.setor, self.acme.uf = "Indústria metalúrgica", "SC"
            self.acme.save()

    def emails(self, combinacao, *regras):
        with usar_conta(self.aurora):
            limpas = segmentos.limpar([{"regra": r, "valor": v} for r, v in regras])
            return sorted(segmentos.consulta(combinacao, limpas).values_list("email", flat=True))

    def test_regras_de_etiqueta(self):
        self.assertEqual(self.emails("todas", ("etiqueta", str(self.vip.pk))), ["rui@um.test", "sara@dois.test"])
        self.assertEqual(
            self.emails("todas", ("etiqueta", str(self.vip.pk)), ("sem_etiqueta", str(self.evento.pk))), ["rui@um.test"]
        )
        self.assertEqual(
            self.emails("todas", ("etiqueta", str(self.vip.pk)), ("etiqueta", str(self.evento.pk))), ["sara@dois.test"]
        )
        self.assertEqual(self.emails("todas", ("sem_etiqueta", str(self.vip.pk))), ["joana@acme.test"])

    def test_qualquer_uma_das_regras(self):
        self.assertEqual(
            self.emails("qualquer", ("etiqueta", str(self.evento.pk)), ("empresa_uf", "SC")),
            ["joana@acme.test", "sara@dois.test"],
        )

    def test_regras_da_empresa_e_do_funil(self):
        self.assertEqual(self.emails("todas", ("empresa_setor", "metal")), ["joana@acme.test"])
        self.assertEqual(self.emails("todas", ("empresa_situacao", "prospect")), ["joana@acme.test"])
        with usar_conta(self.aurora):
            self.negocio.pessoa = self.joana
            self.negocio.save()
        self.assertEqual(self.emails("todas", ("negocio_aberto", "")), ["joana@acme.test"])
        self.assertEqual(self.emails("todas", ("sem_negocio_aberto", "")), ["rui@um.test", "sara@dois.test"])

    def test_regras_do_que_a_pessoa_abriu(self):
        with usar_conta(self.aurora):
            campanha = self.campanha()
        self.enviar(campanha)
        with usar_conta(self.aurora):
            e = Envio.objects.get(contato=self.rui)
            envio.registrar_abertura(e)
            Envio.objects.filter(contato=self.sara).update(aberto_em=timezone.now() - timedelta(days=40), aberturas=1)
        self.assertEqual(self.emails("todas", ("abriu_dias", "30")), ["rui@um.test"])
        self.assertEqual(self.emails("todas", ("nao_abriu_dias", "30")), ["joana@acme.test", "sara@dois.test"])
        self.assertEqual(self.emails("todas", ("nunca_recebeu", "")), [])

    def test_regras_invalidas_sao_recusadas(self):
        with usar_conta(self.aurora):
            for regras in (
                [{"regra": "inventada", "valor": "1"}],
                [{"regra": "criado_dias", "valor": "zero"}],
                [{"regra": "criado_dias", "valor": "0"}],
                [{"regra": "empresa_uf", "valor": "XX"}],
                [{"regra": "cargo", "valor": ""}],
                [{"regra": "etiqueta", "valor": "999999"}],
                "texto",
                [{"regra": "origem", "valor": "manual"}] * 13,
            ):
                with self.assertRaises(ValidationError, msg=str(regras)[:60]):
                    segmentos.limpar(regras)

    def test_etiqueta_de_outra_conta_nao_serve_de_regra(self):
        with usar_conta(self.boreal):
            de_fora = servicos.etiquetar(self.da_boreal, "Fora")
        with usar_conta(self.aurora), self.assertRaises(ValidationError):
            segmentos.limpar([{"regra": "etiqueta", "valor": str(de_fora.pk)}])

    def test_contagem_aparece_antes_de_salvar(self):
        self.como(self.mel)
        with usar_conta(self.aurora):
            servicos.descadastrar(self.sara)
        url = reverse("marketing:segmento_contar")
        regras = json.dumps([{"regra": "etiqueta", "valor": str(self.vip.pk)}])
        resposta = self.client.post(url, {"regras": regras, "combinacao": "todas"})
        self.assertEqual(resposta.json(), {"total": 2, "recebem": 1})
        self.assertEqual(Segmento.todas.count(), 0)  # contar não salva
        ruim = self.client.post(url, {"regras": json.dumps([{"regra": "cargo", "valor": ""}])})
        self.assertEqual(ruim.status_code, 400)
        self.assertIn("escreva o texto", ruim.json()["erro"])
        self.assertEqual(self.client.post(url, {"regras": "{"}).status_code, 400)

    def test_salvar_editar_e_excluir_pela_tela(self):
        self.como(self.mel)
        regras = json.dumps([{"regra": "etiqueta", "valor": str(self.vip.pk)}])
        self.client.post(reverse("marketing:segmento_novo"), {"nome": "Os VIP", "combinacao": "todas", "regras": regras})
        with usar_conta(self.aurora):
            segmento = Segmento.objects.get()
            self.assertEqual(segmento.criado_por, self.mel)
        resposta = self.client.get(reverse("marketing:segmento", args=[segmento.pk]))
        self.assertEqual((resposta.context["total"], resposta.context["frases"]), (2, ["Tem a etiqueta VIP"]))
        self.assertContains(
            self.client.post(reverse("marketing:segmento_novo"), {"nome": "os vip", "combinacao": "todas", "regras": "[]"}),
            "Já existe um segmento com este nome",
        )
        with usar_conta(self.aurora):
            self.campanha(segmento)
        self.client.post(reverse("marketing:segmento_excluir", args=[segmento.pk]))
        self.assertTrue(Segmento.todas.filter(pk=segmento.pk).exists())  # rascunho usa o segmento
        Campanha.todas.all().delete()
        self.client.post(reverse("marketing:segmento_excluir", args=[segmento.pk]))
        self.assertFalse(Segmento.todas.filter(pk=segmento.pk).exists())


class BlocosTests(BaseMarketing):
    def test_limpar_aceita_os_tipos_e_corta_o_resto(self):
        limpos = blocos.limpar(BLOCOS + [{"tipo": "divisor", "lixo": 1}, {"tipo": "imagem", "src": "https://x.example/a.png"}])
        self.assertEqual(limpos[3], {"tipo": "divisor"})
        self.assertEqual(limpos[4], {"tipo": "imagem", "src": "https://x.example/a.png", "alt": "", "url": ""})
        self.assertEqual(blocos.links(limpos), ["https://destino.example/pagina?a=1&b=2"])

    def test_enderecos_perigosos_e_blocos_estranhos_sao_recusados(self):
        for ruim in (
            [{"tipo": "botao", "texto": "x", "url": "javascript:alert(1)"}],
            [{"tipo": "botao", "texto": "x", "url": "/caminho"}],
            [{"tipo": "imagem", "src": "data:image/png;base64,AAAA"}],
            [{"tipo": "script", "texto": "x"}],
            [{"tipo": "texto", "texto": "  "}],
            {"tipo": "texto"},
            [{"tipo": "divisor"}] * 41,
        ):
            with self.assertRaises(ValidationError, msg=str(ruim)[:60]):
                blocos.limpar(ruim)

    def test_email_escapa_o_que_a_pessoa_escreveu(self):
        with usar_conta(self.aurora):
            campanha = self.campanha(blocos=[{"tipo": "texto", "texto": "<script>alert(1)</script> & pronto"}])
            _, texto, html, _ = envio.montar(campanha, Ajustes.da_conta(), self.aurora)
        self.assertNotIn("<script>", html)
        self.assertIn("&lt;script&gt;", html)
        self.assertIn("<script>alert(1)</script> & pronto", texto)

    def test_troca_dos_dados_do_contato(self):
        valores = {"nome": "Rui Lopes", "primeiro_nome": "Rui", "empresa": ""}
        self.assertEqual(envio._trocar("Olá, {primeiro_nome}! Para a {empresa}.", valores), "Olá, Rui! Para a.")
        self.assertEqual(envio._trocar("Olá, {primeiro_nome}!", {"primeiro_nome": ""}), "Olá!")


class EmailTelaTests(BaseMarketing):
    def dados(self, **trocas):
        base = {"nome": "Convite", "assunto": "Venha", "pre_cabecalho": "", "segmento": "", "blocos": json.dumps(BLOCOS)}
        base.update(trocas)
        return base

    def test_criar_e_editar_rascunho(self):
        self.como(self.mel)
        self.client.post(reverse("marketing:email_novo"), self.dados())
        with usar_conta(self.aurora):
            campanha = Campanha.objects.get()
            self.assertEqual((campanha.criada_por, campanha.situacao, len(campanha.blocos)), (self.mel, "rascunho", 3))
        self.client.post(reverse("marketing:email_editar", args=[campanha.pk]), self.dados(assunto="Novo assunto"))
        self.assertEqual(self.reler(campanha).assunto, "Novo assunto")

    def test_bloco_invalido_volta_com_o_erro_e_o_que_foi_montado(self):
        self.como(self.mel)
        ruins = json.dumps([{"tipo": "botao", "texto": "Ver", "url": "javascript:x"}])
        resposta = self.client.post(reverse("marketing:email_novo"), self.dados(blocos=ruins))
        self.assertContains(resposta, "o endereço precisa começar com http")
        self.assertEqual(resposta.context["blocos"][0]["texto"], "Ver")
        self.assertEqual(Campanha.todas.count(), 0)

    def test_segmento_de_outra_conta_e_recusado(self):
        with usar_conta(self.boreal):
            de_fora = Segmento.objects.create(nome="Fora")
        self.como(self.mel)
        self.client.post(reverse("marketing:email_novo"), self.dados(segmento=de_fora.pk))
        self.assertEqual(Campanha.todas.count(), 0)

    def test_previa_tem_regra_de_seguranca_propria_e_as_outras_telas_nao(self):
        with usar_conta(self.aurora):
            campanha = self.campanha()
        self.como(self.mel)
        previa = self.client.get(reverse("marketing:email_previa", args=[campanha.pk]))
        self.assertContains(previa, "Olá, Maria")  # contato de exemplo
        self.assertContains(previa, "https://destino.example/pagina?a=1&amp;b=2")  # link direto, sem rastreio
        regra = previa["Content-Security-Policy"]
        self.assertIn("default-src 'none'", regra)
        self.assertIn("style-src 'unsafe-inline'", regra)
        self.assertNotIn("script-src", regra)
        self.assertEqual(previa["X-Frame-Options"], "SAMEORIGIN")
        tela = self.client.get(reverse("marketing:email", args=[campanha.pk]))
        self.assertNotIn("unsafe-inline", tela["Content-Security-Policy"])
        self.assertEqual(tela["X-Frame-Options"], "DENY")

    def test_previa_do_editor_nao_grava_e_aguenta_bloco_pela_metade(self):
        self.como(self.mel)
        montando = json.dumps(BLOCOS + [{"tipo": "botao", "texto": "", "url": ""}, {"tipo": "imagem", "src": "x"}])
        resposta = self.client.post(reverse("marketing:email_previa_do_editor"), {"assunto": "A", "blocos": montando})
        self.assertContains(resposta, "Olá, Maria")
        self.assertEqual(self.client.post(reverse("marketing:email_previa_do_editor"), {"blocos": "{"}).status_code, 200)
        self.assertEqual(Campanha.todas.count(), 0)
        self.assertEqual(self.client.get(reverse("marketing:email_previa_do_editor")).status_code, 405)

    def test_teste_vai_so_para_quem_pediu(self):
        with usar_conta(self.aurora):
            campanha = self.campanha()
        self.como(self.mel)
        self.client.post(reverse("marketing:email_acao", args=[campanha.pk]), {"acao": "teste", "para": "outro@fora.test"})
        self.assertEqual(len(mail.outbox), 1)
        mensagem = mail.outbox[0]
        self.assertEqual(mensagem.to, [self.mel.email])
        self.assertTrue(mensagem.subject.startswith("[Teste] Oi, Maria"))
        self.assertEqual(Envio.todas.count(), 0)

    def test_enviado_nao_edita_nem_exclui_mas_duplica(self):
        with usar_conta(self.aurora):
            campanha = self.campanha()
        self.enviar(campanha)
        self.como(self.mel)
        self.assertEqual(self.client.get(reverse("marketing:email_editar", args=[campanha.pk])).status_code, 302)
        self.client.post(reverse("marketing:email_editar", args=[campanha.pk]), self.dados(assunto="Trocado"))
        self.assertEqual(self.reler(campanha).assunto, "Oi, {primeiro_nome}")
        acao = reverse("marketing:email_acao", args=[campanha.pk])
        self.client.post(acao, {"acao": "excluir"})
        self.assertTrue(Campanha.todas.filter(pk=campanha.pk).exists())
        self.client.post(acao, {"acao": "duplicar"})
        with usar_conta(self.aurora):
            copia = Campanha.objects.exclude(pk=campanha.pk).get()
            self.assertEqual((copia.situacao, copia.blocos, copia.envios.count()), ("rascunho", BLOCOS, 0))


class EnvioTests(BaseMarketing):
    def test_envio_pela_tela(self):
        with usar_conta(self.aurora):
            campanha = self.campanha()
            servicos.descadastrar(self.sara)
        self.como(self.mel)
        url = reverse("marketing:email_enviar", args=[campanha.pk])
        resposta = self.client.get(url)
        self.assertEqual(resposta.context["publico"], {"total": 3, "sairam": 1, "devolvidos": 0, "recebem": 2})
        self.assertRedirects(self.client.post(url), reverse("marketing:email", args=[campanha.pk]))
        self.assertEqual(sorted(m.to[0] for m in mail.outbox), ["joana@acme.test", "rui@um.test"])
        campanha = self.reler(campanha)
        self.assertEqual((campanha.situacao, campanha.publico_nome), ("enviada", "Todos os contatos"))
        with usar_conta(self.aurora):
            self.assertTrue(Registro.objects.filter(acao="marketing", descricao__contains="para 2 contatos").exists())
        # Enviar de novo não repete.
        self.client.post(url)
        self.assertEqual(len(mail.outbox), 2)
        tela = self.client.get(reverse("marketing:email", args=[campanha.pk]))
        self.assertEqual(tela.context["numeros"]["enviados"], 2)

    def test_mensagem_tem_dados_do_contato_rastreio_e_descadastro(self):
        with usar_conta(self.aurora):
            campanha = self.campanha()
        self.enviar(campanha)
        mensagem = next(m for m in mail.outbox if m.to == ["rui@um.test"])
        html = mensagem.alternatives[0][0]
        self.assertEqual(mensagem.subject, "Oi, Rui")
        self.assertIn("Olá, Rui", html)
        self.assertIn("Uma novidade para a Um Ltda.", mensagem.body)
        self.assertIn("Aurora · Rua Um, 10", html)
        self.assertIn("/m/c/", html)
        self.assertNotIn("destino.example", html)  # o link passa pelo contador de cliques
        self.assertIn("/m/a/", html)
        self.assertIn("/m/sair/", mensagem.body)
        self.assertIn("/m/sair/", mensagem.extra_headers["List-Unsubscribe"])
        self.assertEqual(mensagem.extra_headers["List-Unsubscribe-Post"], "List-Unsubscribe=One-Click")
        self.assertTrue(mensagem.from_email.startswith("Aurora <"))

    def test_cabecalho_de_descadastro_sai_inteiro_mesmo_com_endereco_longo(self):
        import email.policy

        with usar_conta(self.aurora), self.settings(PS_URL_BASE="https://aplicativo.um-dominio-bem-comprido.example"):
            campanha = self.campanha(assunto="Promoção de março para a sua empresa")
            envio.iniciar(campanha, self.ana)
        with self.settings(PS_URL_BASE="https://aplicativo.um-dominio-bem-comprido.example"):
            envio.processar_fila(self.aurora)
        for politica in (email.policy.default, email.policy.SMTP):
            bruto = mail.outbox[0].message(policy=politica).as_bytes().decode()
            linha = next(l for l in bruto.splitlines() if l.startswith("List-Unsubscribe:"))
            self.assertRegex(linha, r"^List-Unsubscribe: <https://aplicativo\.um-dominio-bem-comprido\.example/m/sair/\d+:[\w-]+/>$")
            self.assertNotIn("=?utf-8?", linha)
            self.assertIn("Subject: =?utf-8?", bruto)  # o assunto com acento segue codificado, como deve

    def test_sem_rodape_ou_sem_conteudo_nao_envia(self):
        with usar_conta(self.aurora):
            Ajustes.objects.update(rodape="")
            campanha = self.campanha()
            vazia = self.campanha(blocos=[{"tipo": "divisor"}])
            self.assertEqual(len(envio.conferir(campanha)), 1)
            self.assertEqual(len(envio.conferir(vazia)), 2)
        self.como(self.mel)
        resposta = self.client.post(reverse("marketing:email_enviar", args=[campanha.pk]), follow=True)
        self.assertContains(resposta, "Falta a identificação no rodapé")
        self.assertEqual((len(mail.outbox), Envio.todas.count()), (0, 0))

    def test_publico_vazio_nao_envia(self):
        with usar_conta(self.aurora):
            segmento = Segmento.objects.create(nome="Ninguém", regras=[{"regra": "cargo", "valor": "inexistente"}])
            campanha = self.campanha(segmento)
            with self.assertRaisesMessage(servicos.RegraQuebrada, "público está vazio"):
                envio.iniciar(campanha, self.ana)

    def test_so_o_segmento_recebe(self):
        with usar_conta(self.aurora):
            servicos.etiquetar(self.rui, "VIP")
            vip = Etiqueta.objects.get()
            segmento = Segmento.objects.create(nome="VIP", regras=[{"regra": "etiqueta", "valor": str(vip.pk)}])
            campanha = self.campanha(segmento)
        self.enviar(campanha)
        self.assertEqual([m.to for m in mail.outbox], [["rui@um.test"]])
        self.assertEqual(self.reler(campanha).publico_nome, "VIP")

    def test_teto_diario_segura_o_resto_para_o_dia_seguinte(self):
        with usar_conta(self.aurora):
            Ajustes.objects.update(teto_diario=2)
            campanha = self.campanha()
        self.assertEqual(self.enviar(campanha), (2, 1))
        self.assertEqual(self.reler(campanha).situacao, "enviando")
        self.assertEqual(envio.processar_fila(self.aurora), (0, 1))  # mesmo dia: nada sai
        self.assertEqual(len(mail.outbox), 2)
        # No dia seguinte o teto abre de novo.
        Envio.todas.filter(situacao="enviado").update(enviado_em=timezone.now() - timedelta(days=1))
        self.assertEqual(envio.processar_fila(self.aurora), (1, 0))
        self.assertEqual(len(mail.outbox), 3)
        self.assertEqual(self.reler(campanha).situacao, "enviada")

    def test_quem_sai_com_o_email_na_fila_nao_recebe(self):
        with usar_conta(self.aurora):
            Ajustes.objects.update(teto_diario=1)
            campanha = self.campanha()
        self.enviar(campanha)
        with usar_conta(self.aurora):
            na_fila = list(Envio.objects.filter(situacao="pendente").select_related("contato"))
            servicos.descadastrar(na_fila[0].contato)
            Ajustes.objects.update(teto_diario=100)
        self.assertEqual(envio.processar_fila(self.aurora), (1, 0))
        self.assertEqual(self.reler(na_fila[0]).situacao, "pulado")
        self.assertNotIn(na_fila[0].contato.email, [m.to[0] for m in mail.outbox])

    def test_comando_da_fila_anda_as_contas_com_fila(self):
        with usar_conta(self.aurora):
            envio.iniciar(self.campanha(), self.ana)
        call_command("marketing_fila", stdout=mock.MagicMock())
        self.assertEqual(len(mail.outbox), 3)

    def test_recusa_definitiva_marca_devolvido_e_falha_passageira_volta_a_fila(self):
        with usar_conta(self.aurora):
            campanha = self.campanha()
        original = mail.EmailMultiAlternatives.send

        def enviar(mensagem, *args, **kwargs):
            if mensagem.to == ["rui@um.test"]:
                raise smtplib.SMTPRecipientsRefused({"rui@um.test": (550, b"Caixa inexistente")})
            if mensagem.to == ["sara@dois.test"]:
                raise smtplib.SMTPServerDisconnected("caiu")
            return original(mensagem, *args, **kwargs)

        with mock.patch.object(mail.EmailMultiAlternatives, "send", enviar), self.assertLogs("prospecsell", "ERROR"):
            self.assertEqual(self.enviar(campanha), (1, 0))
        with usar_conta(self.aurora):
            numeros = envio.resultado(campanha)
            self.assertEqual((numeros["enviados"], numeros["devolvidos"], numeros["falharam"]), (1, 1, 1))
            rui = Contato.objects.get(pk=self.rui.pk)
            self.assertIsNotNone(rui.devolvido_em)
            self.assertIn("550", rui.motivo_devolucao)
            self.assertIsNone(Contato.objects.get(pk=self.sara.pk).devolvido_em)
        self.como(self.mel)
        self.client.post(reverse("marketing:email_acao", args=[campanha.pk]), {"acao": "tentar_de_novo"})
        self.assertEqual(mail.outbox[-1].to, ["sara@dois.test"])
        with usar_conta(self.aurora):
            self.assertEqual(envio.resultado(campanha)["falharam"], 0)
        # O devolvido não entra no próximo envio.
        with usar_conta(self.aurora):
            self.assertNotIn(self.rui.pk, envio.publico(self.campanha(nome="Outro")).values_list("pk", flat=True))

    def test_cancelar_para_a_fila(self):
        with usar_conta(self.aurora):
            Ajustes.objects.update(teto_diario=1)
            campanha = self.campanha()
        self.enviar(campanha)
        self.como(self.mel)
        self.client.post(reverse("marketing:email_acao", args=[campanha.pk]), {"acao": "cancelar"})
        self.assertEqual(self.reler(campanha).situacao, "cancelada")
        with usar_conta(self.aurora):
            Ajustes.objects.update(teto_diario=100)
        self.assertEqual(envio.processar_fila(self.aurora), (0, 0))
        self.assertEqual(len(mail.outbox), 1)

    def test_botao_da_fila_no_painel(self):
        with usar_conta(self.aurora):
            envio.iniciar(self.campanha(), self.ana)
        self.como(self.mel)
        resposta = self.client.post(reverse("marketing:fila"), follow=True)
        self.assertContains(resposta, "3 e-mails enviados agora")


class RetornoTests(BaseMarketing):
    def setUp(self):
        super().setUp()
        with usar_conta(self.aurora):
            self.campanha_enviada = self.campanha()
        self.enviar(self.campanha_enviada)
        with usar_conta(self.aurora):
            self.envio_rui = Envio.objects.get(contato=self.rui)
            self.envio_joana = Envio.objects.get(contato=self.c_joana)
        self.ficha = envio.ficha(self.envio_rui)
        self.fora = Client(enforce_csrf_checks=True)  # quem recebe o e-mail não tem login nem ficha de formulário

    def test_abertura_conta_uma_vez_na_linha_do_tempo(self):
        url = reverse("marketing_publico:abertura", args=[self.ficha])
        for _ in range(2):
            resposta = self.fora.get(url)
            self.assertEqual((resposta.status_code, resposta["Content-Type"]), (200, "image/gif"))
        e = self.reler(self.envio_rui)
        self.assertIsNotNone(e.aberto_em)
        self.assertEqual(e.aberturas, 2)
        self.assertEqual(EventoDoContato.todas.filter(contato=self.rui, tipo="abertura").count(), 1)
        # Ficha inválida devolve a imagem e não marca nada.
        self.assertEqual(self.fora.get(reverse("marketing_publico:abertura", args=["1:falsa"])).status_code, 200)

    def test_clique_leva_so_ao_endereco_do_proprio_email(self):
        resposta = self.fora.get(reverse("marketing_publico:clique", args=[self.ficha, 0]))
        self.assertEqual(resposta.status_code, 302)
        self.assertEqual(resposta["Location"], "https://destino.example/pagina?a=1&b=2")
        e = self.reler(self.envio_rui)
        self.assertEqual((e.cliques, e.aberturas), (1, 1))
        self.assertIsNotNone(e.aberto_em)
        self.assertEqual(self.fora.get(reverse("marketing_publico:clique", args=[self.ficha, 5])).status_code, 404)
        self.assertEqual(self.fora.get(reverse("marketing_publico:clique", args=[self.ficha + "x", 0])).status_code, 404)
        self.assertEqual(
            self.fora.get(reverse("marketing_publico:clique", args=[self.ficha, 0]) + "?para=https://mal.example").headers["Location"],
            "https://destino.example/pagina?a=1&b=2",
        )

    def test_descadastro_pede_confirmacao_e_vale_sem_login(self):
        url = reverse("marketing_publico:sair", args=[self.ficha])
        self.assertContains(self.fora.get(url), "Não quero mais receber")
        self.assertTrue(self.reler(self.rui).pode_receber)  # abrir o link não tira ninguém
        self.assertContains(self.fora.post(url, {"List-Unsubscribe": "One-Click"}), "não recebe mais")
        rui = self.reler(self.rui)
        self.assertFalse(rui.pode_receber)
        self.assertIsNotNone(self.reler(self.envio_rui).descadastrou_em)
        self.assertContains(self.fora.get(url), "não recebe mais")
        self.assertEqual(self.fora.get(reverse("marketing_publico:sair", args=["9:falsa"])).status_code, 404)
        self.assertContains(self.fora.get(reverse("marketing_publico:sair", args=["exemplo"])), "e-mail de teste")
        # E o próximo e-mail não vai para ele.
        with usar_conta(self.aurora):
            outro = self.campanha(nome="Outro")
        self.enviar(outro)
        self.assertNotIn(["rui@um.test"], [m.to for m in mail.outbox[3:]])
        self.assertEqual(len(mail.outbox), 5)

    def test_ficha_de_um_envio_nao_abre_outro(self):
        outra = envio.ficha(self.envio_joana)
        self.assertNotEqual(outra, self.ficha)
        pk, assinatura = self.ficha.split(":", 1)
        trocada = f"{self.envio_joana.pk}:{assinatura}"
        self.assertEqual(self.fora.post(reverse("marketing_publico:sair", args=[trocada])).status_code, 404)
        self.assertTrue(self.reler(self.c_joana).pode_receber)

    def test_negocios_e_vendas_gerados_pelo_email(self):
        with usar_conta(self.aurora):
            envio.registrar_abertura(self.envio_joana)
            antes = self.negocio  # criado antes do e-mail: não conta
            antes.pessoa = self.joana
            antes.save()
            Negocio.objects.filter(pk=antes.pk).update(criado_em=timezone.now() - timedelta(days=3))
            ganho = self.criar_negocio("Depois do e-mail", self.acme, self.carla, pessoa=self.joana, valor=Decimal("9000"))
            comercial.ganhar(ganho, self.carla)
            self.criar_negocio("Outro aberto", self.acme, self.carla, pessoa=self.joana, valor=Decimal("500"))
            gerados = envio.negocios_gerados([self.campanha_enviada])[self.campanha_enviada.pk]
        self.assertEqual(gerados, {"negocios": 2, "ganhos": 1, "vendas": Decimal("9000")})
        self.como(self.mel)
        tela = self.client.get(reverse("marketing:email", args=[self.campanha_enviada.pk]))
        self.assertEqual(tela.context["gerados"]["negocios"], 2)
        self.assertContains(self.client.get(reverse("marketing:emails")), "Novidades")

    def test_quem_nao_abriu_nao_gera_negocio(self):
        with usar_conta(self.aurora):
            self.criar_negocio("Sem abrir", self.acme, self.carla, pessoa=self.joana, valor=Decimal("100"))
            gerados = envio.negocios_gerados([self.campanha_enviada])[self.campanha_enviada.pk]
        self.assertEqual(gerados["negocios"], 0)


class PainelEDemonstracaoTests(BaseMarketing):
    def test_painel_e_telas_abrem_com_dados(self):
        with usar_conta(self.aurora):
            campanha = self.campanha()
            segmento = Segmento.objects.create(nome="Todos")
        self.enviar(campanha)
        self.como(self.mel)
        painel = self.client.get(reverse("marketing:painel"))
        self.assertEqual(painel.context["no_mes"]["enviados"], 3)
        self.assertEqual(painel.context["degraus"][1]["quantos"], 3)
        for nome, args in (
            ("marketing:contatos", []), ("marketing:contato", [self.rui.pk]), ("marketing:contato_novo", []),
            ("marketing:contatos_importar", []), ("marketing:contatos_devolvidos", []), ("marketing:segmentos", []),
            ("marketing:segmento_novo", []), ("marketing:segmento_editar", [segmento.pk]), ("marketing:emails", []),
            ("marketing:email_novo", []), ("marketing:email", [campanha.pk]), ("marketing:ajustes", []),
        ):
            self.assertEqual(self.client.get(reverse(nome, args=args)).status_code, 200, nome)

    def test_ajustes_salvam_e_recusam_cor_estranha(self):
        self.como(self.mel)
        dados = {"remetente_nome": "Aurora", "responder_para": "", "rodape": "Rua Dois", "cor_botao": "#FF6B4A", "teto_diario": 50}
        self.client.post(reverse("marketing:ajustes"), dados)
        with usar_conta(self.aurora):
            self.assertEqual((Ajustes.da_conta().cor_botao, Ajustes.da_conta().teto_diario), ("#FF6B4A", 50))
        dados["cor_botao"] = "red;background:url(x)"
        self.assertEqual(self.client.post(reverse("marketing:ajustes"), dados).status_code, 200)
        with usar_conta(self.aurora):
            self.assertEqual(Ajustes.da_conta().cor_botao, "#FF6B4A")

    def test_demonstracao_preenche_uma_vez(self):
        nova = self.boreal
        Contato.todas.filter(conta=nova).delete()
        with usar_conta(nova):
            Pessoa.objects.create(empresa=self.zeta, nome="Com E-mail", email="com@zeta.test")
        self.assertEqual(semear_marketing(nova, self.elisa), 11)
        self.assertEqual(semear_marketing(nova, self.elisa), 0)
        with usar_conta(nova):
            self.assertEqual(Campanha.objects.count(), 2)
            self.assertEqual(Segmento.objects.count(), 3)
            self.assertEqual(Contato.objects.filter(descadastrado_em__isnull=False).count(), 1)
            self.assertEqual(Contato.objects.filter(devolvido_em__isnull=False).count(), 1)
        self.assertEqual(len(mail.outbox), 0)  # a demonstração não envia nada de verdade

    def test_exportacao_da_conta_leva_o_marketing(self):
        from identidade.servicos import exportar

        with usar_conta(self.aurora):  # a tela de exportação roda dentro da conta
            dados = exportar(self.aurora)
        self.assertEqual(len(dados["marketing_contatos"]), 3)
        self.assertNotIn("pedro@zeta.test", json.dumps(dados))
