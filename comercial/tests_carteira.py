"""Distribuir a carteira: quem reparte, como reparte e quem passa a enxergar."""

from django.core.cache import cache
from django.test import TestCase
from django.urls import reverse

from identidade.models import Vinculo
from nucleo.apoio_testes import criar_conta, criar_pessoa, entrar_em
from nucleo.contexto import usar_conta
from nucleo.models import Registro

from . import carteira
from .models import CadastroDeEmpresas, Empresa

P = Vinculo.Perfil


class Base(TestCase):
    def setUp(self):
        cache.clear()
        self.aurora = criar_conta("aurora", limite_usuarios=10)
        self.boreal = criar_conta("boreal", limite_usuarios=10)
        self.ana = criar_pessoa("ana@aurora.test", self.aurora, P.ADMIN)
        self.bruno = criar_pessoa("bruno@aurora.test", self.aurora, P.GESTOR)
        self.carla = criar_pessoa("carla@aurora.test", self.aurora, P.VENDEDOR)
        self.davi = criar_pessoa("davi@aurora.test", self.aurora, P.VENDEDOR)
        self.mel = criar_pessoa("mel@aurora.test", self.aurora, P.MARKETING)
        self.elisa = criar_pessoa("elisa@boreal.test", self.boreal, P.ADMIN)
        with usar_conta(self.aurora):
            CadastroDeEmpresas.objects.create(exigidos=[])
            self.empresas = [Empresa.objects.create(nome=f"Empresa {i:02d}") for i in range(10)]
        with usar_conta(self.boreal):
            CadastroDeEmpresas.objects.create(exigidos=[])
            self.da_boreal = Empresa.objects.create(nome="Só da Boreal")

    def distribuir(self, empresas, pessoas, acao="distribuir"):
        return self.client.post(reverse("comercial:empresas_distribuir"), {
            "empresa": [e.pk for e in empresas],
            "pessoa": [p.pk for p in pessoas],
            "acao": acao,
        }, follow=True)


class RepartirTests(Base):
    """A conta da divisão, sem banco no meio."""

    def test_divide_por_igual_e_a_sobra_vai_para_os_primeiros(self):
        pares = carteira.repartir(self.empresas, [self.carla, self.davi])
        quantas = {}
        for _, pessoa in pares:
            quantas[pessoa.pk] = quantas.get(pessoa.pk, 0) + 1
        self.assertEqual(sorted(quantas.values()), [5, 5])

    def test_dez_para_tres_sai_quatro_tres_tres(self):
        pares = carteira.repartir(self.empresas, [self.carla, self.davi, self.bruno])
        quantas = {}
        for _, pessoa in pares:
            quantas[pessoa.pk] = quantas.get(pessoa.pk, 0) + 1
        self.assertEqual(sorted(quantas.values(), reverse=True), [4, 3, 3])

    def test_a_volta_comeca_por_quem_tem_menos(self):
        """Distribuir duas vezes não pode empilhar tudo na mesma pessoa."""
        carga = {self.carla.pk: 40, self.davi.pk: 2}
        pares = carteira.repartir(self.empresas[:3], [self.carla, self.davi], carga)
        self.assertEqual(pares[0][1], self.davi)

    def test_sem_ninguem_escolhido_nao_reparte_nada(self):
        self.assertEqual(carteira.repartir(self.empresas, []), [])


class DistribuirTests(Base):
    def test_o_gestor_reparte_e_cada_um_fica_com_metade(self):
        entrar_em(self.client, self.bruno, self.aurora)
        self.distribuir(self.empresas, [self.carla, self.davi])
        with usar_conta(self.aurora):
            da_carla = Empresa.objects.filter(responsavel=self.carla).count()
            do_davi = Empresa.objects.filter(responsavel=self.davi).count()
        self.assertEqual((da_carla, do_davi), (5, 5))

    def test_o_vendedor_nao_distribui(self):
        entrar_em(self.client, self.carla, self.aurora)
        r = self.client.post(reverse("comercial:empresas_distribuir"), {
            "empresa": [self.empresas[0].pk], "pessoa": [self.carla.pk]})
        self.assertEqual(r.status_code, 403)
        with usar_conta(self.aurora):
            self.assertIsNone(Empresa.objects.get(pk=self.empresas[0].pk).responsavel)

    def test_o_marketing_tambem_nao(self):
        entrar_em(self.client, self.mel, self.aurora)
        r = self.client.post(reverse("comercial:empresas_distribuir"), {
            "empresa": [self.empresas[0].pk], "pessoa": [self.carla.pk]})
        self.assertEqual(r.status_code, 403)

    def test_empresa_de_outra_conta_nao_entra(self):
        entrar_em(self.client, self.ana, self.aurora)
        self.distribuir([self.da_boreal], [self.carla])
        with usar_conta(self.boreal):
            self.assertIsNone(Empresa.objects.get(pk=self.da_boreal.pk).responsavel)

    def test_quem_nao_vende_nao_recebe_carteira(self):
        entrar_em(self.client, self.ana, self.aurora)
        self.distribuir(self.empresas[:2], [self.mel])
        with usar_conta(self.aurora):
            self.assertEqual(Empresa.objects.filter(responsavel=self.mel).count(), 0)

    def test_sem_marcar_empresa_o_servidor_avisa(self):
        entrar_em(self.client, self.bruno, self.aurora)
        r = self.distribuir([], [self.carla])
        self.assertContains(r, "Marque pelo menos uma empresa")

    def test_sem_escolher_quem_o_servidor_avisa(self):
        entrar_em(self.client, self.bruno, self.aurora)
        r = self.distribuir(self.empresas[:2], [])
        self.assertContains(r, "Escolha quem vai atender")

    def test_acima_do_teto_pede_para_filtrar(self):
        entrar_em(self.client, self.bruno, self.aurora)
        with usar_conta(self.aurora):
            muitas = [Empresa.objects.create(nome=f"Massa {i}") for i in range(carteira.TETO + 1)]
        r = self.distribuir(muitas, [self.carla])
        self.assertContains(r, f"até {carteira.TETO} empresas")

    def test_a_distribuicao_vai_para_o_registro(self):
        entrar_em(self.client, self.bruno, self.aurora)
        self.distribuir(self.empresas[:4], [self.carla, self.davi])
        with usar_conta(self.aurora):
            linha = Registro.objects.filter(acao="empresa").latest("pk")
        self.assertIn("Distribuiu 4 empresas", linha.descricao)
        self.assertIn(self.carla.nome or self.carla.email, linha.descricao)

    def test_tirar_o_responsavel_devolve_para_a_fila(self):
        entrar_em(self.client, self.bruno, self.aurora)
        self.distribuir(self.empresas[:4], [self.carla])
        self.distribuir(self.empresas[:4], [], acao="soltar")
        with usar_conta(self.aurora):
            self.assertEqual(Empresa.objects.filter(responsavel=None).count(), 10)


class QuemVeTests(Base):
    """A regra que o usuário pediu: cada um vê o seu, o gerente vê de todos."""

    def setUp(self):
        super().setUp()
        entrar_em(self.client, self.bruno, self.aurora)
        self.distribuir(self.empresas, [self.carla, self.davi])
        self.client.logout()

    def _nomes_na_lista(self, pessoa):
        entrar_em(self.client, pessoa, self.aurora)
        r = self.client.get(reverse("comercial:empresas"))
        return {e.nome for e in r.context["pagina"].object_list}

    def test_o_vendedor_ve_so_a_carteira_dele(self):
        with usar_conta(self.aurora):
            dela = {e.nome for e in Empresa.objects.filter(responsavel=self.carla)}
        self.assertEqual(self._nomes_na_lista(self.carla), dela)
        self.assertEqual(len(dela), 5)

    def test_um_vendedor_nao_ve_a_carteira_do_outro(self):
        with usar_conta(self.aurora):
            do_davi = {e.nome for e in Empresa.objects.filter(responsavel=self.davi)}
        self.assertFalse(self._nomes_na_lista(self.carla) & do_davi)

    def test_o_gerente_ve_de_todos(self):
        self.assertEqual(len(self._nomes_na_lista(self.bruno)), 10)

    def test_o_admin_ve_de_todos(self):
        self.assertEqual(len(self._nomes_na_lista(self.ana)), 10)

    def test_a_empresa_do_outro_nao_abre_nem_pelo_endereco(self):
        with usar_conta(self.aurora):
            do_davi = Empresa.objects.filter(responsavel=self.davi).first()
        entrar_em(self.client, self.carla, self.aurora)
        self.assertEqual(self.client.get(reverse("comercial:empresa", args=[do_davi.pk])).status_code, 404)

    def test_o_filtro_por_responsavel_e_so_de_quem_gere(self):
        entrar_em(self.client, self.bruno, self.aurora)
        r = self.client.get(reverse("comercial:empresas"), {"responsavel": self.carla.pk})
        self.assertEqual(len(r.context["pagina"].object_list), 5)
        entrar_em(self.client, self.carla, self.aurora)
        r = self.client.get(reverse("comercial:empresas"), {"responsavel": self.davi.pk})
        self.assertEqual(r.context["responsavel"], "")
        self.assertEqual(len(r.context["pagina"].object_list), 5)

    def test_a_barra_de_distribuir_so_aparece_para_quem_gere(self):
        entrar_em(self.client, self.bruno, self.aurora)
        self.assertContains(self.client.get(reverse("comercial:empresas")), "data-carteira-barra")
        entrar_em(self.client, self.carla, self.aurora)
        self.assertNotContains(self.client.get(reverse("comercial:empresas")), "data-carteira-barra")
