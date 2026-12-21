from django.test import TestCase
from django.urls import reverse

from identidade.models import Vinculo

from .apoio_testes import criar_conta, criar_pessoa, entrar_em
from .contexto import ContaErrada, SemConta, conta_atual, usar_conta
from .models import Registro, registrar


class IsolamentoDoModeloTests(TestCase):
    """A base DaConta: cada conta só enxerga e só grava o que é dela."""

    def setUp(self):
        self.aurora = criar_conta("aurora")
        self.boreal = criar_conta("boreal")
        registrar(self.aurora, None, Registro.Acao.PLATAFORMA, "linha da aurora")
        registrar(self.boreal, None, Registro.Acao.PLATAFORMA, "linha da boreal")

    def test_consulta_sem_conta_falha(self):
        with self.assertRaises(SemConta):
            Registro.objects.count()

    def test_consulta_so_traz_a_conta_em_uso(self):
        with usar_conta(self.aurora):
            self.assertEqual(
                list(Registro.objects.values_list("descricao", flat=True)), ["linha da aurora"]
            )
        with usar_conta(self.boreal):
            self.assertEqual(
                list(Registro.objects.values_list("descricao", flat=True)), ["linha da boreal"]
            )

    def test_registro_de_outra_conta_nao_existe_pelo_pk(self):
        da_boreal = Registro.todas.get(conta=self.boreal)
        with usar_conta(self.aurora):
            self.assertFalse(Registro.objects.filter(pk=da_boreal.pk).exists())
            with self.assertRaises(Registro.DoesNotExist):
                Registro.objects.get(pk=da_boreal.pk)

    def test_gravar_assume_a_conta_em_uso(self):
        with usar_conta(self.aurora):
            linha = Registro.objects.create(acao=Registro.Acao.PLATAFORMA, descricao="nova")
        self.assertEqual(linha.conta_id, self.aurora.pk)

    def test_gravar_sem_conta_falha(self):
        with self.assertRaises(SemConta):
            Registro(acao=Registro.Acao.PLATAFORMA, descricao="solta").save()

    def test_gravar_registro_de_outra_conta_falha(self):
        da_boreal = Registro.todas.get(conta=self.boreal)
        with usar_conta(self.aurora):
            da_boreal.descricao = "invadida"
            with self.assertRaises(ContaErrada):
                da_boreal.save()
        self.assertEqual(Registro.todas.get(pk=da_boreal.pk).descricao, "linha da boreal")

    def test_contexto_volta_ao_que_era(self):
        self.assertIsNone(conta_atual())
        with usar_conta(self.aurora):
            with usar_conta(self.boreal):
                self.assertEqual(conta_atual(), self.boreal)
            self.assertEqual(conta_atual(), self.aurora)
        self.assertIsNone(conta_atual())

    def test_pedido_nao_deixa_conta_para_o_proximo(self):
        ana = criar_pessoa("ana@aurora.test", self.aurora, Vinculo.Perfil.ADMIN)
        entrar_em(self.client, ana, self.aurora)
        self.assertEqual(self.client.get(reverse("nucleo:registro")).status_code, 200)
        self.assertIsNone(conta_atual())


class TelaDoRegistroTests(TestCase):
    def setUp(self):
        self.aurora = criar_conta("aurora")
        self.boreal = criar_conta("boreal")
        registrar(self.aurora, None, Registro.Acao.PLATAFORMA, "segredo da aurora")
        registrar(self.boreal, None, Registro.Acao.PLATAFORMA, "segredo da boreal")
        self.admin = criar_pessoa("ana@aurora.test", self.aurora, Vinculo.Perfil.ADMIN)
        self.vendedor = criar_pessoa("caio@aurora.test", self.aurora, Vinculo.Perfil.VENDEDOR)

    def test_mostra_so_a_conta_da_pessoa(self):
        entrar_em(self.client, self.admin, self.aurora)
        resposta = self.client.get(reverse("nucleo:registro"))
        self.assertContains(resposta, "segredo da aurora")
        self.assertNotContains(resposta, "segredo da boreal")

    def test_vendedor_nao_abre(self):
        entrar_em(self.client, self.vendedor, self.aurora)
        self.assertEqual(self.client.get(reverse("nucleo:registro")).status_code, 403)

    def test_sem_login_vai_para_o_entrar(self):
        resposta = self.client.get(reverse("nucleo:registro"))
        self.assertRedirects(resposta, "/entrar/?next=/registro/")


class IconesTests(TestCase):
    """Os ícones da barra lateral: desenhados aqui, sempre no mesmo formato."""

    def setUp(self):
        self.aurora = criar_conta("aurora")
        self.ana = criar_pessoa("ana@aurora.test", self.aurora, Vinculo.Perfil.ADMIN)

    def test_cada_item_do_menu_tem_o_icone_dele(self):
        from nucleo import icones

        entrar_em(self.client, self.ana, self.aurora)
        tela = self.client.get(reverse("inicio:inicio"))
        itens = tela.context["nav"]["principal"] + tela.context["nav"]["conta"]
        self.assertTrue(itens)
        for item in itens:
            self.assertTrue(item["icone"], item["rotulo"])
            self.assertTrue(icones.desenho(item["icone"]), item["icone"])
        self.assertEqual(tela.content.decode().count('class="ps-icone"'), len(itens))

    def test_icone_desconhecido_nao_desenha_nada(self):
        from nucleo import icones

        self.assertEqual(icones.desenho("inventado"), "")
        self.assertEqual(icones.desenho(""), "")

    def test_a_marca_entra_com_o_simbolo_nas_telas_de_dentro_e_na_de_entrada(self):
        entrar_em(self.client, self.ana, self.aurora)
        dentro = self.client.get(reverse("inicio:inicio"))
        self.assertContains(dentro, "ps-marca-simbolo")
        self.assertContains(dentro, "Prospecsell")
        self.client.logout()
        fora = self.client.get(reverse("identidade:entrar"))
        self.assertContains(fora, "ps-marca-simbolo")
