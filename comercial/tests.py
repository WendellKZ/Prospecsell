import json
from datetime import timedelta
from decimal import Decimal

from django.core.cache import cache
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from identidade.models import Conta, Vinculo
from identidade.servicos import RegraQuebrada
from nucleo.apoio_testes import criar_conta, criar_pessoa, entrar_em
from nucleo.contexto import SemConta, usar_conta
from nucleo.models import Registro

from . import cnpj, servicos
from .forms import CampoDinheiro
from .models import CadastroDeEmpresas, Empresa, Etapa, Funil, HistoricoDoNegocio, MotivoDePerda, Negocio, Pessoa
from .templatetags.comercial import dinheiro, dinheiro_curto

P = Vinculo.Perfil
S = Negocio.Situacao


class Base(TestCase):
    """Duas contas. Na Aurora: Ana (admin), Bruno (gestor), Carla e Davi (vendedores), Mel (marketing)."""

    def setUp(self):
        cache.clear()
        self.aurora = criar_conta("aurora", limite_usuarios=10)
        self.boreal = criar_conta("boreal", limite_usuarios=10)
        self.ana = criar_pessoa("ana@aurora.test", self.aurora, P.ADMIN)
        self.bruno = criar_pessoa("bruno@aurora.test", self.aurora, P.GESTOR)
        self.carla = criar_pessoa("carla@aurora.test", self.aurora, P.VENDEDOR)
        self.davi = criar_pessoa("davi@aurora.test", self.aurora, P.VENDEDOR)
        self.mel = criar_pessoa("mel@aurora.test", self.aurora, P.MARKETING)
        self.fin = criar_pessoa("fin@aurora.test", self.aurora, P.FINANCEIRO)
        self.elisa = criar_pessoa("elisa@boreal.test", self.boreal, P.ADMIN)
        # Estes testes tratam dos campos exigidos; as atividades exigidas têm testes próprios.
        Etapa.todas.update(atividades_exigidas=[])

        # As regras do cadastro de empresa têm testes próprios (tests_cadastro.py): aqui, só o nome é exigido.
        for conta in (self.aurora, self.boreal):
            with usar_conta(conta):
                CadastroDeEmpresas.objects.create(exigidos=[])
        with usar_conta(self.aurora):
            self.funil = Funil.objects.get()
            self.etapas = list(Etapa.objects.filter(funil=self.funil).order_by("ordem"))
            self.acme = Empresa.objects.create(nome="Acme Aurora", responsavel=self.carla)
            self.joana = Pessoa.objects.create(empresa=self.acme, nome="Joana Dias")
            self.negocio = self.criar_negocio("Venda Acme", self.acme, self.carla)
        with usar_conta(self.boreal):
            self.funil_b = Funil.objects.get()
            self.etapas_b = list(Etapa.objects.filter(funil=self.funil_b).order_by("ordem"))
            self.zeta = Empresa.objects.create(nome="Zeta Boreal", responsavel=self.elisa)
            self.pessoa_b = Pessoa.objects.create(empresa=self.zeta, nome="Pedro Boreal")
            self.negocio_b = Negocio.objects.create(
                titulo="Venda Zeta", empresa=self.zeta, funil=self.funil_b,
                etapa=self.etapas_b[0], responsavel=self.elisa,
            )
            self.motivo_b = MotivoDePerda.objects.first()

    def criar_negocio(self, titulo, empresa, dono, etapa=0, **extras):
        return Negocio.objects.create(
            titulo=titulo, empresa=empresa, funil=self.funil,
            etapa=self.etapas[etapa], responsavel=dono, **extras,
        )

    def como(self, usuario, conta=None):
        entrar_em(self.client, usuario, conta or self.aurora)

    def reler(self, objeto):
        return type(objeto).todas.get(pk=objeto.pk)


class ContaNovaTests(Base):
    def test_nasce_com_funil_de_seis_etapas_e_motivos(self):
        nova = Conta.objects.create(nome="Cometa", identificador="cometa")
        self.assertEqual(Funil.todas.filter(conta=nova).count(), 1)
        self.assertEqual(Etapa.todas.filter(conta=nova).count(), 6)
        self.assertGreaterEqual(MotivoDePerda.todas.filter(conta=nova).count(), 5)
        # E nada disso é compartilhado com as outras contas.
        self.assertEqual(Etapa.todas.filter(conta=self.aurora).count(), 6)

    def test_modelos_falham_fora_de_uma_conta(self):
        for modelo in (Empresa, Pessoa, Funil, Etapa, Negocio, MotivoDePerda, HistoricoDoNegocio):
            with self.assertRaises(SemConta, msg=modelo.__name__):
                modelo.objects.count()


class IsolamentoTests(Base):
    """Nada da Boreal existe para quem está na Aurora, nem para o administrador."""

    def test_paginas_de_outra_conta_respondem_404(self):
        self.como(self.ana)
        rotas = [
            ("comercial:negocio", self.negocio_b.pk),
            ("comercial:negocio_editar", self.negocio_b.pk),
            ("comercial:empresa", self.zeta.pk),
            ("comercial:empresa_editar", self.zeta.pk),
            ("comercial:pessoa_nova", self.zeta.pk),
            ("comercial:pessoa_editar", self.pessoa_b.pk),
            ("comercial:config_funil", self.funil_b.pk),
            ("comercial:config_etapa_nova", self.funil_b.pk),
            ("comercial:config_etapa", self.etapas_b[0].pk),
        ]
        for nome, pk in rotas:
            self.assertEqual(self.client.get(reverse(nome, args=[pk])).status_code, 404, nome)

    def test_acoes_em_dados_de_outra_conta_respondem_404_e_nao_mudam_nada(self):
        self.como(self.ana)
        envios = [
            ("comercial:negocio_mover", self.negocio_b.pk, {"etapa": self.etapas_b[1].pk}),
            ("comercial:negocio_acao", self.negocio_b.pk, {"acao": "ganhar"}),
            ("comercial:negocio_acao", self.negocio_b.pk, {"acao": "excluir"}),
            ("comercial:negocio_editar", self.negocio_b.pk, {"titulo": "x"}),
            ("comercial:empresa_editar", self.zeta.pk, {"nome": "invadida"}),
            ("comercial:empresa_excluir", self.zeta.pk, {}),
            ("comercial:pessoa_nova", self.zeta.pk, {"nome": "Intruso"}),
            ("comercial:pessoa_editar", self.pessoa_b.pk, {"nome": "x"}),
            ("comercial:pessoa_excluir", self.pessoa_b.pk, {}),
            ("comercial:config_funil", self.funil_b.pk, {"nome": "x", "ativo": "on"}),
            ("comercial:config_funil_excluir", self.funil_b.pk, {}),
            ("comercial:config_etapa", self.etapas_b[0].pk, {"nome": "x", "probabilidade": 1}),
            ("comercial:config_etapa_acao", self.etapas_b[0].pk, {"acao": "excluir"}),
        ]
        for nome, pk, dados in envios:
            resposta = self.client.post(reverse(nome, args=[pk]), dados)
            self.assertEqual(resposta.status_code, 404, nome)
        self.assertEqual(self.reler(self.negocio_b).situacao, S.ABERTO)
        self.assertEqual(self.reler(self.negocio_b).etapa_id, self.etapas_b[0].pk)
        self.assertEqual(self.reler(self.zeta).nome, "Zeta Boreal")
        self.assertEqual(Pessoa.todas.filter(conta=self.boreal).count(), 1)
        self.assertEqual(self.reler(self.funil_b).nome, "Vendas")
        self.assertEqual(Etapa.todas.filter(conta=self.boreal).count(), 6)

    def test_motivo_de_outra_conta_nao_e_mexido(self):
        self.como(self.ana)
        resposta = self.client.post(
            reverse("comercial:config_motivos"),
            {"acao": "desativar", "motivo": self.motivo_b.pk},
        )
        self.assertEqual(resposta.status_code, 404)
        self.assertTrue(self.reler(self.motivo_b).ativo)

    def test_listas_e_quadro_mostram_so_a_conta(self):
        self.como(self.ana)
        for nome in ("comercial:funil", "comercial:negocios", "comercial:empresas", "comercial:pessoas",
                     "comercial:config_funis", "inicio:inicio"):
            resposta = self.client.get(reverse(nome))
            self.assertEqual(resposta.status_code, 200, nome)
            self.assertNotContains(resposta, "Zeta")
            self.assertNotContains(resposta, "Boreal")

    def test_negocio_nao_aceita_empresa_pessoa_nem_etapa_de_outra_conta(self):
        self.como(self.ana)
        base = {"titulo": "Cruzado", "empresa": self.acme.pk, "etapa": self.etapas[0].pk, "responsavel": self.ana.pk}
        for troca in ({"empresa": self.zeta.pk}, {"pessoa": self.pessoa_b.pk}, {"etapa": self.etapas_b[0].pk},
                      {"responsavel": self.elisa.pk}):
            resposta = self.client.post(reverse("comercial:negocio_novo"), {**base, **troca})
            self.assertEqual(resposta.status_code, 200, troca)
        self.assertFalse(Negocio.todas.filter(titulo="Cruzado").exists())

    def test_mover_para_etapa_de_outra_conta_ou_levar_para_funil_alheio(self):
        self.como(self.ana)
        for nome, dados in (
            ("comercial:negocio_mover", {"etapa": self.etapas_b[2].pk}),
            ("comercial:negocio_acao", {"acao": "funil", "etapa": self.etapas_b[2].pk}),
        ):
            resposta = self.client.post(reverse(nome, args=[self.negocio.pk]), dados)
            self.assertEqual(resposta.status_code, 404, nome)
        self.assertEqual(self.reler(self.negocio).etapa_id, self.etapas[0].pk)

    def test_perder_com_motivo_de_outra_conta_e_recusado(self):
        self.como(self.ana)
        self.client.post(
            reverse("comercial:negocio_acao", args=[self.negocio.pk]),
            {"acao": "perder", "motivo": self.motivo_b.pk},
        )
        self.assertEqual(self.reler(self.negocio).situacao, S.ABERTO)

    def test_mesmo_cnpj_pode_existir_em_contas_diferentes_mas_nao_duas_vezes_na_mesma(self):
        numero = "11222333000181"
        self.assertTrue(cnpj.valido(numero))
        with usar_conta(self.boreal):
            Empresa.objects.create(nome="Dona do CNPJ na Boreal", cnpj=numero)
        self.como(self.ana)
        resposta = self.client.post(reverse("comercial:empresa_nova"), {"nome": "Uma", "cnpj": "11.222.333/0001-81", "situacao": "prospect"})
        self.assertEqual(resposta.status_code, 302)
        resposta = self.client.post(reverse("comercial:empresa_nova"), {"nome": "Outra", "cnpj": numero, "situacao": "prospect"})
        self.assertContains(resposta, "Já existe uma empresa com este CNPJ")

    def test_exportacao_traz_a_parte_comercial_so_da_conta(self):
        self.como(self.ana)
        resposta = self.client.post(reverse("identidade:exportar"))
        dados = json.loads(resposta.content)
        self.assertEqual([e["nome"] for e in dados["empresas"]], ["Acme Aurora"])
        self.assertEqual([n["titulo"] for n in dados["negocios"]], ["Venda Acme"])
        self.assertEqual(len(dados["funis"][0]["etapas"]), 6)
        self.assertNotIn("Zeta", resposta.content.decode())

    def test_excluir_a_conta_leva_empresas_negocios_e_funis(self):
        equipe = criar_pessoa("plataforma@prospecsell.test", is_staff=True)
        with usar_conta(self.aurora):
            servicos.anotar_criacao(self.negocio, self.carla)
        self.client.force_login(equipe)
        self.client.post(reverse("bastidores:conta_excluir", args=[self.aurora.pk]), {"confirmar": "aurora"})
        for modelo in (Empresa, Pessoa, Funil, Etapa, Negocio, MotivoDePerda, HistoricoDoNegocio):
            self.assertFalse(modelo.todas.filter(conta_id=self.aurora.pk).exists(), modelo.__name__)
        self.assertTrue(Negocio.todas.filter(conta=self.boreal).exists())
        self.assertEqual(Etapa.todas.filter(conta=self.boreal).count(), 6)


class CarteiraTests(Base):
    """O vendedor só vê e mexe na carteira dele; a gestão vê tudo."""

    def setUp(self):
        super().setUp()
        with usar_conta(self.aurora):
            self.beta = Empresa.objects.create(nome="Beta do Davi", responsavel=self.davi)
            self.do_davi = self.criar_negocio("Venda Beta", self.beta, self.davi)

    def test_vendedor_nao_ve_negocio_nem_empresa_de_outro(self):
        self.como(self.carla)
        self.assertEqual(self.client.get(reverse("comercial:negocio", args=[self.do_davi.pk])).status_code, 404)
        self.assertEqual(self.client.get(reverse("comercial:empresa", args=[self.beta.pk])).status_code, 404)
        for nome in ("comercial:funil", "comercial:negocios", "comercial:empresas"):
            resposta = self.client.get(reverse(nome))
            self.assertContains(resposta, "Acme")
            self.assertNotContains(resposta, "Beta")
        # No início, os números são só os da carteira dela: um negócio, e nada do Davi.
        inicio = self.client.get(reverse("inicio:inicio"))
        self.assertEqual(inicio.context["resumo"]["quantos"], 1)
        self.assertNotContains(inicio, "Beta")

    def test_vendedor_nao_muda_negocio_de_outro(self):
        self.como(self.carla)
        for nome, dados in (
            ("comercial:negocio_mover", {"etapa": self.etapas[1].pk}),
            ("comercial:negocio_acao", {"acao": "congelar"}),
        ):
            self.assertEqual(self.client.post(reverse(nome, args=[self.do_davi.pk]), dados).status_code, 404)
        self.assertEqual(self.reler(self.do_davi).situacao, S.ABERTO)

    def test_gestor_ve_tudo_e_filtra_por_responsavel(self):
        self.como(self.bruno)
        resposta = self.client.get(reverse("comercial:funil"))
        self.assertContains(resposta, "Venda Acme")
        self.assertContains(resposta, "Venda Beta")
        resposta = self.client.get(reverse("comercial:funil"), {"responsavel": self.davi.pk})
        self.assertNotContains(resposta, "Venda Acme")
        self.assertContains(resposta, "Venda Beta")

    def test_vendedor_nao_usa_o_filtro_de_responsavel_para_ver_outros(self):
        self.como(self.carla)
        resposta = self.client.get(reverse("comercial:negocios"), {"responsavel": self.davi.pk, "aba": "todos"})
        self.assertNotContains(resposta, "Venda Beta")
        self.assertContains(resposta, "Venda Acme")

    def test_negocio_criado_pelo_vendedor_e_dele_mesmo_que_peca_outro_dono(self):
        self.como(self.carla)
        self.client.post(
            reverse("comercial:negocio_novo"),
            {"titulo": "Novo da Carla", "empresa": self.acme.pk, "etapa": self.etapas[0].pk, "responsavel": self.davi.pk},
        )
        novo = Negocio.todas.get(titulo="Novo da Carla")
        self.assertEqual(novo.responsavel_id, self.carla.pk)
        self.assertEqual(novo.conta_id, self.aurora.pk)
        self.assertTrue(HistoricoDoNegocio.todas.filter(negocio=novo, tipo="criado").exists())

    def test_vendedor_nao_cria_negocio_em_empresa_fora_da_carteira(self):
        self.como(self.carla)
        resposta = self.client.post(
            reverse("comercial:negocio_novo"),
            {"titulo": "Furo", "empresa": self.beta.pk, "etapa": self.etapas[0].pk},
        )
        self.assertEqual(resposta.status_code, 200)
        self.assertFalse(Negocio.todas.filter(titulo="Furo").exists())

    def test_empresa_cadastrada_pelo_vendedor_entra_na_carteira_dele(self):
        self.como(self.carla)
        self.client.post(reverse("comercial:empresa_nova"), {"nome": "Gama", "situacao": "prospect"})
        self.assertEqual(Empresa.todas.get(nome="Gama").responsavel_id, self.carla.pk)

    def test_gestor_passa_o_negocio_para_outro_vendedor(self):
        self.como(self.bruno)
        self.client.post(
            reverse("comercial:negocio_editar", args=[self.negocio.pk]),
            {"titulo": "Venda Acme", "empresa": self.acme.pk, "responsavel": self.davi.pk},
        )
        self.assertEqual(self.reler(self.negocio).responsavel_id, self.davi.pk)
        self.assertTrue(HistoricoDoNegocio.todas.filter(negocio=self.negocio, tipo="responsavel").exists())
        # A Carla deixa de ver o negócio; a empresa continua na carteira dela.
        self.como(self.carla)
        self.assertEqual(self.client.get(reverse("comercial:negocio", args=[self.negocio.pk])).status_code, 404)
        self.assertEqual(self.client.get(reverse("comercial:empresa", args=[self.acme.pk])).status_code, 200)

    def test_marketing_ve_empresas_e_pessoas_mas_nao_os_negocios(self):
        self.como(self.mel)
        self.assertEqual(self.client.get(reverse("comercial:empresas")).status_code, 200)
        resposta = self.client.get(reverse("comercial:empresa", args=[self.acme.pk]))
        self.assertContains(resposta, "Joana Dias")
        self.assertNotContains(resposta, "Venda Acme")
        for nome in ("comercial:funil", "comercial:negocios", "comercial:negocio_novo"):
            self.assertEqual(self.client.get(reverse(nome)).status_code, 403, nome)
        self.assertEqual(self.client.get(reverse("comercial:negocio", args=[self.negocio.pk])).status_code, 403)

    def test_financeiro_nao_abre_a_area_comercial(self):
        self.como(self.fin)
        for nome in ("comercial:funil", "comercial:negocios", "comercial:empresas", "comercial:pessoas"):
            self.assertEqual(self.client.get(reverse(nome)).status_code, 403, nome)
        self.assertEqual(self.client.get(reverse("inicio:inicio")).status_code, 200)

    def test_so_a_gestao_exclui_negocio_e_empresa(self):
        self.como(self.carla)
        self.assertEqual(
            self.client.post(reverse("comercial:negocio_acao", args=[self.negocio.pk]), {"acao": "excluir"}).status_code, 403
        )
        self.assertEqual(self.client.post(reverse("comercial:empresa_excluir", args=[self.acme.pk])).status_code, 403)
        self.como(self.bruno)
        # Empresa com negócio não sai.
        self.client.post(reverse("comercial:empresa_excluir", args=[self.acme.pk]))
        self.assertTrue(Empresa.todas.filter(pk=self.acme.pk).exists())
        self.client.post(reverse("comercial:negocio_acao", args=[self.negocio.pk]), {"acao": "excluir"})
        self.assertFalse(Negocio.todas.filter(pk=self.negocio.pk).exists())
        self.client.post(reverse("comercial:empresa_excluir", args=[self.acme.pk]))
        self.assertFalse(Empresa.todas.filter(pk=self.acme.pk).exists())
        self.assertEqual(Registro.todas.filter(conta=self.aurora, acao="excluiu").count(), 2)

    def test_sem_login_vai_para_o_entrar(self):
        resposta = self.client.get(reverse("comercial:funil"))
        self.assertRedirects(resposta, "/entrar/?next=/funil/")


class FunilTests(Base):
    """Mover, exigir campos, ganhar, perder, congelar e reabrir."""

    def mover(self, etapa, quadro=False):
        cabecalhos = {"headers": {"X-Requested-With": "fetch"}} if quadro else {}
        return self.client.post(
            reverse("comercial:negocio_mover", args=[self.negocio.pk]), {"etapa": self.etapas[etapa].pk}, **cabecalhos
        )

    def acao(self, **dados):
        return self.client.post(reverse("comercial:negocio_acao", args=[self.negocio.pk]), dados)

    def test_avanca_quando_nada_e_exigido_e_anota_no_historico(self):
        self.como(self.carla)
        resposta = self.mover(1, quadro=True)
        self.assertEqual(resposta.json(), {"ok": True})
        negocio = self.reler(self.negocio)
        self.assertEqual(negocio.etapa_id, self.etapas[1].pk)
        h = HistoricoDoNegocio.todas.get(negocio=negocio, tipo="etapa")
        self.assertEqual((h.de, h.para, h.quem_id), ("Novo", "Contato feito", self.carla.pk))

    def test_sem_campo_exigido_o_cartao_fica_e_a_resposta_diz_o_que_falta(self):
        self.como(self.carla)
        resposta = self.mover(4, quadro=True)  # Novo → Negociação: pede pessoa e valor
        self.assertEqual(resposta.status_code, 409)
        erro = resposta.json()["erro"]
        self.assertIn("Pessoa principal", erro)
        self.assertIn("Valor", erro)
        self.assertEqual(self.reler(self.negocio).etapa_id, self.etapas[0].pk)
        self.assertFalse(HistoricoDoNegocio.todas.filter(negocio=self.negocio, tipo="etapa").exists())

    def test_pelo_formulario_a_recusa_volta_como_aviso(self):
        self.como(self.carla)
        resposta = self.mover(4)
        self.assertRedirects(
            resposta, reverse("comercial:negocio", args=[self.negocio.pk]), fetch_redirect_response=False
        )
        self.assertContains(self.client.get(resposta.url), "Para avançar, falta")

    def test_com_os_campos_preenchidos_avanca(self):
        Negocio.todas.filter(pk=self.negocio.pk).update(pessoa=self.joana, valor=Decimal("1000"))
        self.como(self.carla)
        self.assertEqual(self.mover(4, quadro=True).status_code, 200)
        self.assertEqual(self.reler(self.negocio).etapa_id, self.etapas[4].pk)

    def test_voltar_de_etapa_nao_exige_nada(self):
        Negocio.todas.filter(pk=self.negocio.pk).update(etapa=self.etapas[4])
        self.como(self.carla)
        self.assertEqual(self.mover(1, quadro=True).status_code, 200)
        self.assertEqual(self.reler(self.negocio).etapa_id, self.etapas[1].pk)

    def test_mover_zera_a_contagem_de_dias_na_etapa(self):
        Negocio.todas.filter(pk=self.negocio.pk).update(etapa_desde=timezone.now() - timedelta(days=30))
        with usar_conta(self.aurora):
            self.assertTrue(Negocio.objects.select_related("etapa").get(pk=self.negocio.pk).parado)
        self.como(self.carla)
        self.mover(1)
        with usar_conta(self.aurora):
            negocio = Negocio.objects.select_related("etapa").get(pk=self.negocio.pk)
            self.assertEqual(negocio.dias_na_etapa, 0)
            self.assertFalse(negocio.parado)

    def test_negocio_parado_ganha_o_selo_no_quadro(self):
        self.como(self.carla)
        self.assertNotContains(self.client.get(reverse("comercial:funil")), "parado há")
        Negocio.todas.filter(pk=self.negocio.pk).update(etapa_desde=timezone.now() - timedelta(days=9))
        resposta = self.client.get(reverse("comercial:funil"))
        self.assertContains(resposta, "parado há 9 dias")
        self.assertEqual(resposta.context["resumo"]["parados"], 1)

    def test_ganhar_pede_o_que_as_etapas_exigem_menos_a_data_prevista(self):
        self.como(self.carla)
        self.acao(acao="ganhar")
        self.assertEqual(self.reler(self.negocio).situacao, S.ABERTO)
        Negocio.todas.filter(pk=self.negocio.pk).update(pessoa=self.joana, valor=Decimal("5000"))
        self.acao(acao="ganhar")
        negocio = self.reler(self.negocio)
        self.assertEqual(negocio.situacao, S.GANHO)
        self.assertIsNotNone(negocio.fechado_em)
        self.assertEqual(self.reler(self.acme).situacao, Empresa.Situacao.CLIENTE)

    def test_segundo_negocio_para_quem_ja_e_cliente(self):
        Negocio.todas.filter(pk=self.negocio.pk).update(pessoa=self.joana, valor=Decimal("5000"))
        self.como(self.carla)
        self.acao(acao="ganhar")
        self.client.post(
            reverse("comercial:negocio_novo"),
            {"titulo": "Renovação Acme", "empresa": self.acme.pk, "etapa": self.etapas[0].pk},
        )
        self.assertTrue(Negocio.todas.filter(titulo="Renovação Acme", situacao=S.ABERTO).exists())
        pagina = self.client.get(reverse("comercial:empresa", args=[self.acme.pk]))
        self.assertEqual([n.titulo for n in pagina.context["abertos"]], ["Renovação Acme"])
        self.assertEqual([n.titulo for n in pagina.context["fechados"]], ["Venda Acme"])

    def test_perder_pede_motivo(self):
        self.como(self.carla)
        self.acao(acao="perder")
        self.assertEqual(self.reler(self.negocio).situacao, S.ABERTO)
        with usar_conta(self.aurora):
            motivo = MotivoDePerda.objects.first()
        self.acao(acao="perder", motivo=motivo.pk, detalhe="Sem verba")
        negocio = self.reler(self.negocio)
        self.assertEqual((negocio.situacao, negocio.motivo_perda_id, negocio.detalhe_perda), (S.PERDIDO, motivo.pk, "Sem verba"))

    def test_motivo_inativo_nao_e_aceito(self):
        with usar_conta(self.aurora):
            motivo = MotivoDePerda.objects.first()
            motivo.ativo = False
            motivo.save()
        self.como(self.carla)
        self.acao(acao="perder", motivo=motivo.pk)
        self.assertEqual(self.reler(self.negocio).situacao, S.ABERTO)

    def test_congelado_sai_do_quadro_nao_se_move_e_volta_ao_reabrir(self):
        self.como(self.carla)
        self.acao(acao="congelar")
        self.assertEqual(self.reler(self.negocio).situacao, S.CONGELADO)
        self.assertNotContains(self.client.get(reverse("comercial:funil")), "Venda Acme")
        self.assertEqual(self.mover(1, quadro=True).status_code, 409)
        self.acao(acao="reabrir")
        self.assertEqual(self.reler(self.negocio).situacao, S.ABERTO)
        self.assertContains(self.client.get(reverse("comercial:funil")), "Venda Acme")

    def test_levar_para_outro_funil_escolhe_a_etapa(self):
        with usar_conta(self.aurora):
            outro = servicos.criar_funil("Renovação")
            destino = Etapa.objects.filter(funil=outro).order_by("ordem")[2]
        self.como(self.carla)
        self.acao(acao="funil", etapa=destino.pk)
        negocio = self.reler(self.negocio)
        self.assertEqual((negocio.funil_id, negocio.etapa_id), (outro.pk, destino.pk))
        self.assertTrue(HistoricoDoNegocio.todas.filter(negocio=negocio, tipo="funil").exists())

    def test_numeros_do_topo(self):
        with usar_conta(self.aurora):
            self.criar_negocio("B", self.acme, self.carla, etapa=3, valor=Decimal("10000"))  # 60%
            ganho = self.criar_negocio("C", self.acme, self.carla, etapa=5, valor=Decimal("3000"), pessoa=self.joana)
            servicos.ganhar(ganho, self.carla)
        Negocio.todas.filter(pk=self.negocio.pk).update(valor=Decimal("2000"))  # 10%
        self.como(self.carla)
        resumo = self.client.get(reverse("comercial:funil")).context["resumo"]
        self.assertEqual(resumo["quantos"], 2)
        self.assertEqual(resumo["em_aberto"], Decimal("12000"))
        self.assertEqual(resumo["previsao"], Decimal("6200"))
        self.assertEqual((resumo["ganhos"], resumo["ganhos_quantos"]), (Decimal("3000"), 1))

    def test_pessoa_de_outra_empresa_nao_entra_no_negocio(self):
        with usar_conta(self.aurora):
            outra = Empresa.objects.create(nome="Outra", responsavel=self.carla)
            alheia = Pessoa.objects.create(empresa=outra, nome="De outra empresa")
        self.como(self.carla)
        resposta = self.client.post(
            reverse("comercial:negocio_editar", args=[self.negocio.pk]),
            {"titulo": "Venda Acme", "empresa": self.acme.pk, "pessoa": alheia.pk},
        )
        self.assertContains(resposta, "Essa pessoa é de outra empresa.")


class ConfiguracaoTests(Base):
    def test_so_o_administrador_configura(self):
        for usuario in (self.bruno, self.carla, self.mel):
            self.como(usuario)
            for nome, args in (("comercial:config_funis", []), ("comercial:config_motivos", []),
                               ("comercial:config_funil", [self.funil.pk]), ("comercial:config_etapa", [self.etapas[0].pk])):
                self.assertEqual(self.client.get(reverse(nome, args=args)).status_code, 403, nome)
            self.assertEqual(
                self.client.post(reverse("comercial:config_etapa_acao", args=[self.etapas[0].pk]), {"acao": "excluir"}).status_code, 403
            )
        self.assertEqual(Etapa.todas.filter(conta=self.aurora).count(), 6)

    def test_cria_funil_edita_etapa_e_reordena(self):
        self.como(self.ana)
        self.client.post(reverse("comercial:config_funis"), {"nome": "Pós-venda"})
        novo = Funil.todas.get(conta=self.aurora, nome="Pós-venda")
        self.assertEqual(Etapa.todas.filter(funil=novo).count(), 6)

        etapa = self.etapas[0]
        self.client.post(
            reverse("comercial:config_etapa", args=[etapa.pk]),
            {"nome": "Entrada", "probabilidade": 15, "prazo_dias": 2, "objetivo": "x", "o_que_fazer": "y",
             "campos_exigidos": ["valor", "origem"]},
        )
        etapa = self.reler(etapa)
        self.assertEqual((etapa.nome, etapa.probabilidade, etapa.prazo_dias, etapa.campos_exigidos),
                         ("Entrada", 15, 2, ["valor", "origem"]))

        self.client.post(reverse("comercial:config_etapa_acao", args=[etapa.pk]), {"acao": "descer"})
        nomes = list(Etapa.todas.filter(funil=self.funil).order_by("ordem").values_list("nome", flat=True))
        self.assertEqual(nomes[:2], ["Contato feito", "Entrada"])
        self.assertTrue(Registro.todas.filter(conta=self.aurora, acao="config").exists())

    def test_probabilidade_fora_de_0_a_100_e_recusada(self):
        self.como(self.ana)
        resposta = self.client.post(
            reverse("comercial:config_etapa", args=[self.etapas[0].pk]), {"nome": "Novo", "probabilidade": 140}
        )
        self.assertEqual(resposta.status_code, 200)
        self.assertEqual(self.reler(self.etapas[0]).probabilidade, 10)

    def test_etapa_com_negocio_em_andamento_nao_e_excluida(self):
        self.como(self.ana)
        url = reverse("comercial:config_etapa_acao", args=[self.etapas[0].pk])
        self.client.post(url, {"acao": "excluir"})
        self.assertTrue(Etapa.todas.filter(pk=self.etapas[0].pk).exists())
        # Com o negócio fechado, a etapa sai e o negócio vai para a vizinha.
        with usar_conta(self.aurora):
            servicos.perder(self.negocio, MotivoDePerda.objects.first(), "", self.ana)
        self.client.post(url, {"acao": "excluir"})
        self.assertFalse(Etapa.todas.filter(pk=self.etapas[0].pk).exists())
        self.assertEqual(self.reler(self.negocio).etapa_id, self.etapas[1].pk)
        self.assertEqual(list(Etapa.todas.filter(funil=self.funil).order_by("ordem").values_list("ordem", flat=True)), [1, 2, 3, 4, 5])

    def test_funil_com_negocio_nao_e_excluido_e_o_ultimo_funil_fica(self):
        self.como(self.ana)
        self.client.post(reverse("comercial:config_funil_excluir", args=[self.funil.pk]))
        self.assertTrue(Funil.todas.filter(pk=self.funil.pk).exists())
        with usar_conta(self.aurora):
            vazio = servicos.criar_funil("Vazio")
        self.client.post(reverse("comercial:config_funil_excluir", args=[vazio.pk]))
        self.assertFalse(Funil.todas.filter(pk=vazio.pk).exists())
        with usar_conta(self.boreal):
            Negocio.objects.all().delete()
            with self.assertRaises(RegraQuebrada):
                servicos.excluir_funil(self.funil_b)

    def test_funil_inativo_nao_recebe_negocio_novo(self):
        with usar_conta(self.aurora):
            parado = servicos.criar_funil("Parado")
            parado.ativo = False
            parado.save()
            etapa = Etapa.objects.filter(funil=parado).first()
        self.como(self.ana)
        resposta = self.client.post(
            reverse("comercial:negocio_novo"),
            {"titulo": "No inativo", "empresa": self.acme.pk, "etapa": etapa.pk, "responsavel": self.ana.pk},
        )
        self.assertEqual(resposta.status_code, 200)
        self.assertFalse(Negocio.todas.filter(titulo="No inativo").exists())

    def test_motivos_criar_renomear_e_desativar(self):
        self.como(self.ana)
        self.client.post(reverse("comercial:config_motivos"), {"nome": "Mudou de prioridade"})
        motivo = MotivoDePerda.todas.get(conta=self.aurora, nome="Mudou de prioridade")
        self.client.post(reverse("comercial:config_motivos"), {"acao": "renomear", "motivo": motivo.pk, "nome": "Prioridade mudou"})
        self.client.post(reverse("comercial:config_motivos"), {"acao": "desativar", "motivo": motivo.pk})
        motivo = self.reler(motivo)
        self.assertEqual((motivo.nome, motivo.ativo), ("Prioridade mudou", False))
        self.assertFalse(MotivoDePerda.todas.filter(conta=self.boreal, nome__icontains="rioridade").exists())


class CadastroTests(Base):
    def test_cnpj_numerico_e_alfanumerico(self):
        self.assertTrue(cnpj.valido("11.222.333/0001-81"))
        self.assertFalse(cnpj.valido("11.222.333/0001-82"))
        self.assertFalse(cnpj.valido("00.000.000/0000-00"))
        self.assertFalse(cnpj.valido("123"))
        # Exemplo da Receita Federal para o formato com letras.
        self.assertTrue(cnpj.valido("12.ABC.345/01DE-35"))
        self.assertTrue(cnpj.valido("12abc34501de35"))
        self.assertFalse(cnpj.valido("12.ABC.345/01DE-36"))
        self.assertEqual(cnpj.formatar("12abc34501de35"), "12.ABC.345/01DE-35")

    def test_cnpj_invalido_e_recusado_e_o_valido_e_guardado_limpo(self):
        self.como(self.ana)
        resposta = self.client.post(reverse("comercial:empresa_nova"), {"nome": "X", "cnpj": "11.222.333/0001-99", "situacao": "prospect"})
        self.assertContains(resposta, "CNPJ inválido")
        self.client.post(reverse("comercial:empresa_nova"), {"nome": "Com letras", "cnpj": "12.abc.345/01de-35", "situacao": "prospect"})
        self.assertEqual(Empresa.todas.get(nome="Com letras").cnpj, "12ABC34501DE35")

    def test_busca_de_empresas(self):
        with usar_conta(self.aurora):
            Empresa.objects.create(nome="Delta Tintas", cidade="Santos", cnpj="11222333000181")
        self.como(self.ana)
        for termo in ("delta", "Santos", "11.222.333", "1122"):
            resposta = self.client.get(reverse("comercial:empresas"), {"q": termo})
            self.assertContains(resposta, "Delta Tintas", msg_prefix=termo)
            self.assertNotContains(resposta, "Acme Aurora", msg_prefix=termo)

    def test_pessoas_cadastrar_editar_excluir(self):
        self.como(self.carla)
        self.client.post(reverse("comercial:pessoa_nova", args=[self.acme.pk]), {"nome": "Rui Paz", "email": "rui@acme.test"})
        rui = Pessoa.todas.get(nome="Rui Paz")
        self.assertEqual((rui.empresa_id, rui.conta_id), (self.acme.pk, self.aurora.pk))
        self.client.post(reverse("comercial:pessoa_editar", args=[rui.pk]), {"nome": "Rui Paz", "cargo": "Compras"})
        self.assertEqual(self.reler(rui).cargo, "Compras")
        self.assertContains(self.client.get(reverse("comercial:pessoas"), {"q": "compras"}), "Rui Paz")
        self.client.post(reverse("comercial:pessoa_excluir", args=[rui.pk]))
        self.assertFalse(Pessoa.todas.filter(pk=rui.pk).exists())

    def test_excluir_a_pessoa_principal_nao_apaga_o_negocio(self):
        Negocio.todas.filter(pk=self.negocio.pk).update(pessoa=self.joana)
        self.como(self.carla)
        self.client.post(reverse("comercial:pessoa_excluir", args=[self.joana.pk]))
        self.assertIsNone(self.reler(self.negocio).pessoa_id)

    def test_dinheiro_entra_e_sai_no_formato_brasileiro(self):
        campo = CampoDinheiro()
        for texto, valor in (("12500", "12500.00"), ("12.500", "12500.00"), ("12.500,50", "12500.50"),
                             ("R$ 1.234,5", "1234.50"), ("12500.75", "12500.75"), ("", None)):
            esperado = Decimal(valor) if valor else None
            self.assertEqual(campo.clean(texto), esperado, texto)
        for ruim in ("abc", "-5", "1,2,3"):
            with self.assertRaises(Exception, msg=ruim):
                campo.clean(ruim)
        self.assertEqual(dinheiro(Decimal("1234567.5")), "R$ 1.234.567,50")
        self.assertEqual(dinheiro_curto(Decimal("12500")), "R$ 12.500")
        self.assertEqual(dinheiro(None), "—")

    def test_valor_do_negocio_pelo_formulario(self):
        self.como(self.carla)
        self.client.post(
            reverse("comercial:negocio_editar", args=[self.negocio.pk]),
            {"titulo": "Venda Acme", "empresa": self.acme.pk, "valor": "48.000,00", "fechamento_previsto": "2027-01-15"},
        )
        negocio = self.reler(self.negocio)
        self.assertEqual(negocio.valor, Decimal("48000.00"))
        self.assertEqual(str(negocio.fechamento_previsto), "2027-01-15")
        self.assertContains(self.client.get(reverse("comercial:negocio", args=[negocio.pk])), "R$ 48.000,00")


class TelasTests(Base):
    def test_telas_abrem_sem_estilo_nem_script_inline(self):
        self.como(self.ana)
        rotas = [
            ("comercial:funil", []), ("comercial:negocios", []), ("comercial:negocio_novo", []),
            ("comercial:negocio", [self.negocio.pk]), ("comercial:negocio_editar", [self.negocio.pk]),
            ("comercial:empresas", []), ("comercial:empresa_nova", []), ("comercial:empresa", [self.acme.pk]),
            ("comercial:empresa_editar", [self.acme.pk]), ("comercial:pessoas", []),
            ("comercial:pessoa_nova", [self.acme.pk]), ("comercial:pessoa_editar", [self.joana.pk]),
            ("comercial:config_funis", []), ("comercial:config_funil", [self.funil.pk]),
            ("comercial:config_etapa_nova", [self.funil.pk]), ("comercial:config_etapa", [self.etapas[0].pk]),
            ("comercial:config_motivos", []), ("inicio:inicio", []), ("identidade:configuracoes", []),
        ]
        for nome, args in rotas:
            resposta = self.client.get(reverse(nome, args=args))
            self.assertEqual(resposta.status_code, 200, nome)
            html = resposta.content.decode()
            self.assertNotIn(" style=", html, nome)
            self.assertNotIn("<style", html, nome)
            # Script só de arquivo; bloco de dados (JSON) não é executado.
            self.assertNotRegex(html, r'<script(?![^>]*\b(src=|type="application/json"))', nome)

    def test_navegacao_segue_o_perfil(self):
        for usuario, funil, empresas in ((self.carla, True, True), (self.mel, False, True), (self.fin, False, False)):
            self.como(usuario)
            html = self.client.get(reverse("inicio:inicio")).content.decode()
            self.assertEqual('href="/funil/"' in html, funil, usuario.email)
            self.assertEqual('href="/empresas/"' in html, empresas, usuario.email)
