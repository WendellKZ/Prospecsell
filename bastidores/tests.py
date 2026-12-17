from django.core import mail
from django.core.cache import cache
from django.test import TestCase
from django.urls import reverse

from identidade import servicos
from identidade.models import Conta, Convite, Usuario, Vinculo
from nucleo.apoio_testes import criar_conta, criar_pessoa, entrar_em
from nucleo.models import Registro, registrar

from .models import AcaoDaPlataforma

ADMIN = Vinculo.Perfil.ADMIN


class Base(TestCase):
    def setUp(self):
        cache.clear()
        self.aurora = criar_conta("aurora")
        self.boreal = criar_conta("boreal")
        self.ana = criar_pessoa("ana@aurora.test", self.aurora, ADMIN)
        self.elisa = criar_pessoa("elisa@boreal.test", self.boreal, ADMIN)
        self.equipe = criar_pessoa("plataforma@prospecsell.test", is_staff=True)


class AcessoTests(Base):
    ROTAS = [
        ("bastidores:contas", []),
        ("bastidores:nova", []),
        ("bastidores:conta", [1]),
    ]

    def test_para_quem_nao_e_da_plataforma_o_painel_nao_existe(self):
        entrar_em(self.client, self.ana, self.aurora)
        for nome, args in self.ROTAS:
            self.assertEqual(self.client.get(reverse(nome, args=args)).status_code, 404, nome)
        for nome in ("conta_situacao", "conta_convidar", "conta_excluir"):
            resposta = self.client.post(
                reverse(f"bastidores:{nome}", args=[self.boreal.pk]),
                {"acao": "suspender", "motivo": "x", "confirmar": "boreal", "email": "a@b.test"},
            )
            self.assertEqual(resposta.status_code, 404, nome)
        self.boreal.refresh_from_db()
        self.assertTrue(self.boreal.ativa)

    def test_sem_login_vai_para_o_entrar(self):
        resposta = self.client.get(reverse("bastidores:contas"))
        self.assertRedirects(resposta, "/entrar/?next=/bastidores/")

    def test_equipe_da_plataforma_nao_entra_nos_dados_das_contas(self):
        entrar_em(self.client, self.equipe, self.aurora)  # sessão forjada
        self.assertRedirects(
            self.client.get(reverse("identidade:equipe")), reverse("identidade:contas")
        )


class ContasTests(Base):
    def setUp(self):
        super().setUp()
        self.client.force_login(self.equipe)

    def test_lista_e_filtra(self):
        resposta = self.client.get(reverse("bastidores:contas"))
        self.assertContains(resposta, "Aurora")
        self.assertContains(resposta, "Boreal")
        resposta = self.client.get(reverse("bastidores:contas"), {"q": "bore"})
        self.assertNotContains(resposta, "Aurora")

    def test_cria_conta_com_convite_para_o_primeiro_admin(self):
        with self.captureOnCommitCallbacks(execute=True):
            resposta = self.client.post(
                reverse("bastidores:nova"),
                {
                    "nome": "Cometa Ltda",
                    "identificador": "cometa",
                    "plano": "inicial",
                    "limite_usuarios": 3,
                    "limite_contatos": 500,
                    "email_admin": "Dono@Cometa.test",
                },
            )
        conta = Conta.objects.get(identificador="cometa")
        self.assertRedirects(
            resposta, reverse("bastidores:conta", args=[conta.pk]), fetch_redirect_response=False
        )
        convite = Convite.todas.get(conta=conta)
        self.assertEqual((convite.email, convite.perfil), ("dono@cometa.test", ADMIN))
        self.assertEqual(mail.outbox[0].to, ["dono@cometa.test"])
        self.assertContains(self.client.get(resposta.url), "/convite/")
        self.assertTrue(AcaoDaPlataforma.objects.filter(conta_nome__contains="cometa").exists())

    def test_identificador_repetido_ou_invalido_e_recusado(self):
        for identificador in ("aurora", "Com Espaço", "-x"):
            resposta = self.client.post(
                reverse("bastidores:nova"),
                {
                    "nome": "X",
                    "identificador": identificador,
                    "plano": "teste",
                    "limite_usuarios": 3,
                    "limite_contatos": 500,
                    "email_admin": "a@b.test",
                },
            )
            self.assertEqual(resposta.status_code, 200, identificador)
        self.assertEqual(Conta.objects.count(), 2)

    def test_limite_nao_fica_abaixo_das_pessoas_ativas(self):
        criar_pessoa("b@aurora.test", self.aurora)
        resposta = self.client.post(
            reverse("bastidores:conta", args=[self.aurora.pk]),
            {"nome": "Aurora", "plano": "teste", "limite_usuarios": 1, "limite_contatos": 1000},
        )
        self.assertContains(resposta, "2 pessoas ativas")

    def test_suspender_tira_o_acesso_e_reativar_devolve(self):
        cliente_ana = self.client_class()
        entrar_em(cliente_ana, self.ana, self.aurora)
        self.assertEqual(cliente_ana.get(reverse("inicio:inicio")).status_code, 200)

        url = reverse("bastidores:conta_situacao", args=[self.aurora.pk])
        self.client.post(url, {"acao": "suspender", "motivo": "Pagamento em atraso"})
        self.aurora.refresh_from_db()
        self.assertFalse(self.aurora.ativa)
        self.assertRedirects(
            cliente_ana.get(reverse("inicio:inicio")), reverse("identidade:contas")
        )

        self.client.post(url, {"acao": "reativar"})
        self.aurora.refresh_from_db()
        self.assertTrue(self.aurora.ativa)
        self.assertEqual(self.aurora.motivo_suspensao, "")

    def test_suspender_pede_motivo(self):
        url = reverse("bastidores:conta_situacao", args=[self.aurora.pk])
        self.client.post(url, {"acao": "suspender", "motivo": ""})
        self.aurora.refresh_from_db()
        self.assertTrue(self.aurora.ativa)

    def test_excluir_pede_o_identificador(self):
        url = reverse("bastidores:conta_excluir", args=[self.aurora.pk])
        self.client.post(url, {"confirmar": "errado"})
        self.assertTrue(Conta.objects.filter(pk=self.aurora.pk).exists())

    def test_excluir_leva_tudo_da_conta_e_nada_da_outra(self):
        registrar(self.aurora, self.ana, Registro.Acao.PLATAFORMA, "da aurora")
        registrar(self.boreal, self.elisa, Registro.Acao.PLATAFORMA, "da boreal")
        servicos.convidar(self.aurora, "x@aurora.test", ADMIN)
        servicos.convidar(self.boreal, "y@boreal.test", ADMIN)
        # A Elisa também está na Aurora: ela continua existindo, pela Boreal.
        Vinculo.objects.create(usuario=self.elisa, conta=self.aurora)

        url = reverse("bastidores:conta_excluir", args=[self.aurora.pk])
        self.client.post(url, {"confirmar": "aurora"})

        self.assertFalse(Conta.objects.filter(identificador="aurora").exists())
        self.assertFalse(Registro.todas.filter(conta_id=self.aurora.pk).exists())
        self.assertFalse(Convite.todas.filter(conta_id=self.aurora.pk).exists())
        self.assertFalse(Vinculo.objects.filter(conta_id=self.aurora.pk).exists())
        self.assertFalse(Usuario.objects.filter(email="ana@aurora.test").exists())

        self.assertTrue(Usuario.objects.filter(email="elisa@boreal.test").exists())
        self.assertTrue(Usuario.objects.filter(pk=self.equipe.pk).exists())
        self.assertEqual(Registro.todas.filter(conta=self.boreal).count(), 2)
        self.assertEqual(Convite.todas.filter(conta=self.boreal).count(), 1)
        self.assertTrue(AcaoDaPlataforma.objects.filter(descricao__contains="excluída").exists())
