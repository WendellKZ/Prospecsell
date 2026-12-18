import io
import json
import os
import re
import tempfile
from pathlib import Path
from datetime import timedelta
from unittest import mock

from django.core import mail
from django.core.cache import cache
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from nucleo.apoio_testes import SENHA, criar_conta, criar_pessoa, entrar_em
from nucleo.middleware import CHAVE_DA_SESSAO
from nucleo.models import Registro

from . import servicos
from .models import Convite, Usuario, Vinculo

ADMIN = Vinculo.Perfil.ADMIN
GESTOR = Vinculo.Perfil.GESTOR
VENDEDOR = Vinculo.Perfil.VENDEDOR


class Base(TestCase):
    def setUp(self):
        cache.clear()
        self.aurora = criar_conta("aurora", limite_usuarios=4)
        self.boreal = criar_conta("boreal", limite_usuarios=4)
        self.ana = criar_pessoa("ana@aurora.test", self.aurora, ADMIN, nome="Ana Ribeiro")
        self.bruno = criar_pessoa("bruno@aurora.test", self.aurora, GESTOR)
        self.carla = criar_pessoa("carla@aurora.test", self.aurora, VENDEDOR)
        self.elisa = criar_pessoa("elisa@boreal.test", self.boreal, ADMIN)


class EntrarTests(Base):
    def test_entra_e_cai_na_unica_conta(self):
        resposta = self.client.post(
            reverse("identidade:entrar"), {"email": "ANA@aurora.test ", "senha": SENHA}
        )
        self.assertRedirects(resposta, reverse("inicio:inicio"))
        self.assertEqual(self.client.session[CHAVE_DA_SESSAO], self.aurora.pk)

    def test_senha_errada_nao_entra_e_nao_diz_qual_campo(self):
        resposta = self.client.post(
            reverse("identidade:entrar"), {"email": "ana@aurora.test", "senha": "errada"}
        )
        self.assertContains(resposta, "E-mail ou senha incorretos.")
        desconhecido = self.client.post(
            reverse("identidade:entrar"), {"email": "ninguem@aurora.test", "senha": "errada"}
        )
        self.assertContains(desconhecido, "E-mail ou senha incorretos.")

    def test_pausa_depois_de_muitas_tentativas(self):
        for _ in range(5):
            self.client.post(
                reverse("identidade:entrar"), {"email": "ana@aurora.test", "senha": "errada"}
            )
        resposta = self.client.post(
            reverse("identidade:entrar"), {"email": "ana@aurora.test", "senha": SENHA}
        )
        self.assertContains(resposta, "Muitas tentativas")
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_next_de_fora_e_ignorado(self):
        resposta = self.client.post(
            reverse("identidade:entrar") + "?next=https://malicioso.example/x",
            {"email": "ana@aurora.test", "senha": SENHA, "next": "https://malicioso.example/x"},
        )
        self.assertRedirects(resposta, reverse("inicio:inicio"))

    def test_quem_tem_duas_contas_escolhe(self):
        Vinculo.objects.create(usuario=self.ana, conta=self.boreal, perfil=VENDEDOR)
        resposta = self.client.post(
            reverse("identidade:entrar"), {"email": "ana@aurora.test", "senha": SENHA}
        )
        self.assertRedirects(resposta, reverse("identidade:contas"))
        self.assertNotIn(CHAVE_DA_SESSAO, self.client.session)

    def test_usuario_inativo_nao_entra(self):
        self.ana.is_active = False
        self.ana.save()
        resposta = self.client.post(
            reverse("identidade:entrar"), {"email": "ana@aurora.test", "senha": SENHA}
        )
        self.assertContains(resposta, "E-mail ou senha incorretos.")

    def test_sair_so_por_post(self):
        entrar_em(self.client, self.ana, self.aurora)
        self.assertEqual(self.client.get(reverse("identidade:sair")).status_code, 405)
        self.client.post(reverse("identidade:sair"))
        self.assertNotIn("_auth_user_id", self.client.session)


class EscolherContaTests(Base):
    def test_nao_escolhe_conta_de_que_nao_faz_parte(self):
        self.client.force_login(self.ana)
        resposta = self.client.post(reverse("identidade:contas"), {"conta": self.boreal.pk})
        self.assertEqual(resposta.status_code, 404)
        self.assertNotIn(CHAVE_DA_SESSAO, self.client.session)

    def test_conta_forjada_na_sessao_nao_vale(self):
        entrar_em(self.client, self.ana, self.boreal)  # sessão adulterada
        resposta = self.client.get(reverse("inicio:inicio"))
        self.assertRedirects(resposta, reverse("identidade:contas"))
        self.assertNotIn(CHAVE_DA_SESSAO, self.client.session)

    def test_vinculo_desativado_perde_o_acesso_na_hora(self):
        entrar_em(self.client, self.carla, self.aurora)
        self.assertEqual(self.client.get(reverse("inicio:inicio")).status_code, 200)
        Vinculo.objects.filter(usuario=self.carla).update(ativo=False)
        self.assertRedirects(
            self.client.get(reverse("inicio:inicio")), reverse("identidade:contas")
        )

    def test_conta_suspensa_nao_abre(self):
        entrar_em(self.client, self.ana, self.aurora)
        self.aurora.situacao = "suspensa"
        self.aurora.save()
        self.assertRedirects(
            self.client.get(reverse("inicio:inicio")), reverse("identidade:contas")
        )
        resposta = self.client.post(reverse("identidade:contas"), {"conta": self.aurora.pk})
        self.assertRedirects(resposta, reverse("identidade:contas"))
        self.assertContains(self.client.get(reverse("identidade:contas")), "suspensa")

    def test_troca_de_conta(self):
        Vinculo.objects.create(usuario=self.ana, conta=self.boreal, perfil=VENDEDOR)
        entrar_em(self.client, self.ana, self.aurora)
        self.client.post(reverse("identidade:contas"), {"conta": self.boreal.pk})
        resposta = self.client.get(reverse("inicio:inicio"))
        self.assertContains(resposta, "Boreal")
        # Na Boreal a Ana é vendedora: a equipe não abre.
        self.assertEqual(self.client.get(reverse("identidade:equipe")).status_code, 403)


class EquipeTests(Base):
    def test_lista_so_as_pessoas_da_conta(self):
        entrar_em(self.client, self.ana, self.aurora)
        resposta = self.client.get(reverse("identidade:equipe"))
        self.assertContains(resposta, "bruno@aurora.test")
        self.assertNotContains(resposta, "elisa@boreal.test")

    def test_vendedor_nao_abre_a_equipe(self):
        entrar_em(self.client, self.carla, self.aurora)
        self.assertEqual(self.client.get(reverse("identidade:equipe")).status_code, 403)

    def test_gestor_ve_mas_nao_convida(self):
        entrar_em(self.client, self.bruno, self.aurora)
        self.assertEqual(self.client.get(reverse("identidade:equipe")).status_code, 200)
        resposta = self.client.post(
            reverse("identidade:equipe"), {"email": "novo@aurora.test", "perfil": VENDEDOR}
        )
        self.assertEqual(resposta.status_code, 403)
        self.assertFalse(Convite.todas.exists())

    def test_gestor_nao_muda_perfil(self):
        entrar_em(self.client, self.bruno, self.aurora)
        vinculo = Vinculo.objects.get(usuario=self.carla)
        resposta = self.client.post(
            reverse("identidade:equipe_pessoa", args=[vinculo.pk]),
            {"acao": "perfil", "perfil": ADMIN},
        )
        self.assertEqual(resposta.status_code, 403)
        vinculo.refresh_from_db()
        self.assertEqual(vinculo.perfil, VENDEDOR)

    def test_admin_nao_mexe_em_pessoa_de_outra_conta(self):
        entrar_em(self.client, self.ana, self.aurora)
        da_boreal = Vinculo.objects.get(usuario=self.elisa)
        for acao in ("perfil", "desativar", "reativar"):
            resposta = self.client.post(
                reverse("identidade:equipe_pessoa", args=[da_boreal.pk]),
                {"acao": acao, "perfil": VENDEDOR},
            )
            self.assertEqual(resposta.status_code, 404, acao)
        da_boreal.refresh_from_db()
        self.assertTrue(da_boreal.ativo)
        self.assertEqual(da_boreal.perfil, ADMIN)

    def test_admin_nao_mexe_em_convite_de_outra_conta(self):
        convite, _ = Convite.emitir(self.boreal, "x@boreal.test", VENDEDOR)
        entrar_em(self.client, self.ana, self.aurora)
        for acao in ("cancelar", "reenviar"):
            resposta = self.client.post(
                reverse("identidade:equipe_convite", args=[convite.pk]), {"acao": acao}
            )
            self.assertEqual(resposta.status_code, 404, acao)
        convite.refresh_from_db()
        self.assertIsNone(convite.cancelado_em)

    def test_muda_perfil_desativa_e_reativa(self):
        entrar_em(self.client, self.ana, self.aurora)
        vinculo = Vinculo.objects.get(usuario=self.carla)
        url = reverse("identidade:equipe_pessoa", args=[vinculo.pk])
        self.client.post(url, {"acao": "perfil", "perfil": GESTOR})
        vinculo.refresh_from_db()
        self.assertEqual(vinculo.perfil, GESTOR)
        self.client.post(url, {"acao": "desativar"})
        vinculo.refresh_from_db()
        self.assertFalse(vinculo.ativo)
        self.client.post(url, {"acao": "reativar"})
        vinculo.refresh_from_db()
        self.assertTrue(vinculo.ativo)
        acoes = set(Registro.todas.filter(conta=self.aurora).values_list("acao", flat=True))
        self.assertLessEqual({"perfil", "desativou", "reativou"}, acoes)

    def test_ninguem_muda_o_proprio_perfil_nem_se_desativa(self):
        entrar_em(self.client, self.ana, self.aurora)
        vinculo = Vinculo.objects.get(usuario=self.ana)
        url = reverse("identidade:equipe_pessoa", args=[vinculo.pk])
        self.client.post(url, {"acao": "perfil", "perfil": VENDEDOR})
        self.client.post(url, {"acao": "desativar"})
        vinculo.refresh_from_db()
        self.assertEqual(vinculo.perfil, ADMIN)
        self.assertTrue(vinculo.ativo)

    def test_conta_nao_fica_sem_administrador(self):
        outro = criar_pessoa("dora@aurora.test", self.aurora, ADMIN)
        vinculo_ana = Vinculo.objects.get(usuario=self.ana)
        servicos.desativar(vinculo_ana, outro)  # sobra a Dora
        with self.assertRaises(servicos.RegraQuebrada):
            servicos.mudar_perfil(Vinculo.objects.get(usuario=outro), VENDEDOR, self.bruno)
        with self.assertRaises(servicos.RegraQuebrada):
            servicos.desativar(Vinculo.objects.get(usuario=outro), self.bruno)


class ConviteTests(Base):
    def _convidar(self, email="novo@aurora.test", perfil=VENDEDOR):
        entrar_em(self.client, self.ana, self.aurora)
        with self.captureOnCommitCallbacks(execute=True):
            resposta = self.client.post(
                reverse("identidade:equipe"), {"email": email, "perfil": perfil}, follow=True
            )
        achado = re.search(r'value="(http[^"]+/convite/[^"]+)"', resposta.content.decode())
        self.assertIsNotNone(achado, "o link do convite deveria aparecer uma vez")
        return achado.group(1)

    def test_convite_manda_email_e_guarda_so_o_resumo(self):
        link = self._convidar()
        segredo = link.rstrip("/").rsplit("/", 1)[1]
        convite = Convite.todas.get(email="novo@aurora.test")
        self.assertNotEqual(convite.resumo, segredo)
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].to, ["novo@aurora.test"])
        self.assertIn(link, mail.outbox[0].body)
        # O link aparece uma vez só.
        self.assertNotContains(self.client.get(reverse("identidade:equipe")), segredo)

    def test_pessoa_nova_aceita_cria_acesso_e_entra(self):
        link = self._convidar()
        self.client.post(reverse("identidade:sair"))
        caminho = "/" + link.split("/", 3)[3]
        self.assertContains(self.client.get(caminho), "Bem-vindo")
        resposta = self.client.post(
            caminho, {"nome": "Nina Lopes", "senha": SENHA, "confirmar": SENHA}
        )
        self.assertRedirects(resposta, reverse("inicio:inicio"))
        nina = Usuario.objects.get(email="novo@aurora.test")
        self.assertTrue(Vinculo.objects.filter(usuario=nina, conta=self.aurora, ativo=True).exists())
        self.assertEqual(self.client.session[CHAVE_DA_SESSAO], self.aurora.pk)
        # Usado uma vez, não vale de novo.
        self.client.post(reverse("identidade:sair"))
        self.assertEqual(self.client.get(caminho).status_code, 404)

    def test_senha_fraca_e_recusada(self):
        link = self._convidar()
        self.client.post(reverse("identidade:sair"))
        caminho = "/" + link.split("/", 3)[3]
        resposta = self.client.post(caminho, {"nome": "Nina", "senha": "12345678", "confirmar": "12345678"})
        self.assertEqual(resposta.status_code, 200)
        self.assertFalse(Usuario.objects.filter(email="novo@aurora.test").exists())

    def test_quem_ja_tem_cadastro_entra_e_aceita(self):
        link = self._convidar(email="elisa@boreal.test", perfil=GESTOR)
        self.client.post(reverse("identidade:sair"))
        caminho = "/" + link.split("/", 3)[3]
        resposta = self.client.get(caminho)
        self.assertRedirects(resposta, f"/entrar/?next={caminho}")
        resposta = self.client.post(
            reverse("identidade:entrar"),
            {"email": "elisa@boreal.test", "senha": SENHA, "next": caminho},
        )
        self.assertRedirects(resposta, caminho)
        self.client.post(caminho)
        vinculo = Vinculo.objects.get(usuario=self.elisa, conta=self.aurora)
        self.assertEqual(vinculo.perfil, GESTOR)
        # Continua na conta de origem também.
        self.assertTrue(Vinculo.objects.filter(usuario=self.elisa, conta=self.boreal).exists())

    def test_convite_de_outro_email_nao_serve(self):
        link = self._convidar()
        caminho = "/" + link.split("/", 3)[3]
        entrar_em(self.client, self.elisa)
        self.assertContains(self.client.get(caminho), "outro e-mail")
        self.client.post(caminho)
        self.assertFalse(Vinculo.objects.filter(usuario=self.elisa, conta=self.aurora).exists())

    def test_vencido_cancelado_e_inventado_nao_valem(self):
        convite, segredo = Convite.emitir(self.aurora, "v@aurora.test", VENDEDOR)
        caminho = reverse("identidade:convite", args=[segredo])
        self.assertEqual(self.client.get(caminho).status_code, 200)

        Convite.todas.filter(pk=convite.pk).update(expira_em=timezone.now() - timedelta(minutes=1))
        self.assertEqual(self.client.get(caminho).status_code, 404)

        Convite.todas.filter(pk=convite.pk).update(
            expira_em=timezone.now() + timedelta(days=1), cancelado_em=timezone.now()
        )
        self.assertEqual(self.client.get(caminho).status_code, 404)
        self.assertEqual(
            self.client.get(reverse("identidade:convite", args=["inventado"])).status_code, 404
        )

    def test_convite_de_conta_suspensa_nao_vale(self):
        _, segredo = Convite.emitir(self.aurora, "v@aurora.test", VENDEDOR)
        self.aurora.situacao = "suspensa"
        self.aurora.save()
        self.assertEqual(
            self.client.get(reverse("identidade:convite", args=[segredo])).status_code, 404
        )

    def test_limite_de_usuarios_conta_convites(self):
        # Limite 4: três pessoas ativas + um convite ocupam tudo.
        servicos.convidar(self.aurora, "um@aurora.test", VENDEDOR, self.ana)
        with self.assertRaises(servicos.RegraQuebrada):
            servicos.convidar(self.aurora, "dois@aurora.test", VENDEDOR, self.ana)
        entrar_em(self.client, self.ana, self.aurora)
        resposta = self.client.post(
            reverse("identidade:equipe"), {"email": "dois@aurora.test", "perfil": VENDEDOR}
        )
        self.assertContains(resposta, "limite de 4 usuários")

    def test_convite_novo_substitui_o_anterior(self):
        _, antigo = Convite.emitir(self.aurora, "um@aurora.test", VENDEDOR)
        _, link = servicos.convidar(self.aurora, "um@aurora.test", GESTOR, self.ana)
        self.assertEqual(servicos.convites_pendentes(self.aurora).count(), 1)
        self.assertEqual(
            self.client.get(reverse("identidade:convite", args=[antigo])).status_code, 404
        )

    def test_nao_convida_quem_ja_esta_na_conta(self):
        with self.assertRaises(servicos.RegraQuebrada):
            servicos.convidar(self.aurora, "CARLA@aurora.test", VENDEDOR, self.ana)

    def test_cancelar_convite(self):
        convite, segredo = Convite.emitir(self.aurora, "um@aurora.test", VENDEDOR)
        entrar_em(self.client, self.ana, self.aurora)
        self.client.post(
            reverse("identidade:equipe_convite", args=[convite.pk]), {"acao": "cancelar"}
        )
        convite.refresh_from_db()
        self.assertIsNotNone(convite.cancelado_em)


class ConfiguracoesTests(Base):
    def test_so_o_admin_abre(self):
        entrar_em(self.client, self.bruno, self.aurora)
        self.assertEqual(self.client.get(reverse("identidade:configuracoes")).status_code, 403)
        self.assertEqual(self.client.post(reverse("identidade:exportar")).status_code, 403)

    def test_admin_muda_o_nome_mas_nao_o_plano(self):
        entrar_em(self.client, self.ana, self.aurora)
        self.client.post(
            reverse("identidade:configuracoes"),
            {"nome": "Aurora Nova", "plano": "empresa", "limite_usuarios": 999},
        )
        self.aurora.refresh_from_db()
        self.assertEqual(self.aurora.nome, "Aurora Nova")
        self.assertEqual(self.aurora.plano, "teste")
        self.assertEqual(self.aurora.limite_usuarios, 4)

    def test_exportar_traz_so_a_propria_conta(self):
        entrar_em(self.client, self.ana, self.aurora)
        resposta = self.client.post(reverse("identidade:exportar"))
        self.assertEqual(resposta.status_code, 200)
        self.assertIn("attachment", resposta["Content-Disposition"])
        dados = json.loads(resposta.content)
        emails = {p["email"] for p in dados["equipe"]}
        self.assertEqual(emails, {"ana@aurora.test", "bruno@aurora.test", "carla@aurora.test"})
        self.assertNotIn("boreal", resposta.content.decode())


class MinhaContaTests(Base):
    def test_troca_o_nome_e_a_senha(self):
        entrar_em(self.client, self.carla, self.aurora)
        self.client.post(
            reverse("identidade:minha_conta"), {"acao": "dados", "dados-nome": "Carla N."}
        )
        self.carla.refresh_from_db()
        self.assertEqual(self.carla.nome, "Carla N.")
        nova = "outra-senha-forte-552"
        self.client.post(
            reverse("identidade:minha_conta"),
            {
                "acao": "senha",
                "senha-old_password": SENHA,
                "senha-new_password1": nova,
                "senha-new_password2": nova,
            },
        )
        self.carla.refresh_from_db()
        self.assertTrue(self.carla.check_password(nova))
        # Continua logada depois da troca.
        self.assertEqual(self.client.get(reverse("identidade:minha_conta")).status_code, 200)


class EsqueciSenhaTests(Base):
    def test_resposta_igual_para_email_que_existe_e_que_nao_existe(self):
        existe = self.client.post(reverse("identidade:senha_pedir"), {"email": "ana@aurora.test"})
        nao = self.client.post(reverse("identidade:senha_pedir"), {"email": "x@nada.test"})
        self.assertRedirects(existe, reverse("identidade:senha_enviada"))
        self.assertRedirects(nao, reverse("identidade:senha_enviada"))
        self.assertEqual(len(mail.outbox), 1)

    def test_link_cria_a_senha_nova(self):
        self.client.post(reverse("identidade:senha_pedir"), {"email": "ana@aurora.test"})
        caminho = re.search(r"https?://[^/]+(/senha/nova/\S+)", mail.outbox[0].body).group(1)
        resposta = self.client.get(caminho, follow=True)
        self.assertContains(resposta, "Crie a senha nova")
        nova = "senha-renovada-8812"
        self.client.post(
            resposta.redirect_chain[-1][0], {"new_password1": nova, "new_password2": nova}
        )
        self.ana.refresh_from_db()
        self.assertTrue(self.ana.check_password(nova))

    def test_limite_de_pedidos(self):
        for _ in range(7):
            self.client.post(reverse("identidade:senha_pedir"), {"email": "ana@aurora.test"})
        self.assertEqual(len(mail.outbox), 5)


class CabecalhosTests(Base):
    def test_politica_de_conteudo_e_sem_estilo_inline(self):
        entrar_em(self.client, self.ana, self.aurora)
        for nome in ("inicio:inicio", "identidade:equipe", "identidade:configuracoes",
                     "identidade:minha_conta", "nucleo:registro"):
            resposta = self.client.get(reverse(nome))
            self.assertEqual(resposta.status_code, 200, nome)
            self.assertIn("script-src 'self'", resposta["Content-Security-Policy"])
            html = resposta.content.decode()
            self.assertNotIn(" style=", html, nome)
            self.assertNotIn("<style", html, nome)
            self.assertNotRegex(html, r"<script(?![^>]*\bsrc=)", nome)


class SemearTests(TestCase):
    def _semear(self, pasta, *args):
        with override_settings(DEBUG=True, BASE_DIR=pasta):
            call_command("semear", *args, verbosity=0, stdout=open(os.devnull, "w"))
        return (Path(pasta) / "acessos-demo.txt").read_text(encoding="utf-8")

    def _senha(self, texto):
        return re.search(r"Senha de todos: (\S+)", texto).group(1)

    def test_nao_roda_fora_do_desenvolvimento(self):
        with self.assertRaises(CommandError):
            call_command("semear")
        self.assertFalse(Usuario.objects.exists())

    def _publicado(self, pasta, saida, **ambiente):
        ambiente.setdefault("PS_DEMO_SENHA", "")
        with (
            override_settings(DEBUG=False, PS_DEMONSTRACAO=True, BASE_DIR=pasta),
            mock.patch.dict(os.environ, ambiente),
        ):
            call_command("semear", verbosity=0, stdout=saida)

    def test_demonstracao_publicada_usa_a_senha_do_ambiente_sem_mostrar(self):
        saida = io.StringIO()
        with tempfile.TemporaryDirectory() as pasta:
            self._publicado(pasta, saida, PS_DEMO_SENHA="girassol-coral-4821")
            self.assertFalse((Path(pasta) / "acessos-demo.txt").exists())
        self.assertNotIn("girassol-coral-4821", saida.getvalue())
        self.assertIn("ana@aurora.local", saida.getvalue())
        self.assertTrue(Usuario.objects.get(email="ana@aurora.local").check_password("girassol-coral-4821"))

    def test_demonstracao_publicada_pede_senha_e_recusa_a_fraca(self):
        with tempfile.TemporaryDirectory() as pasta:
            with self.assertRaisesMessage(CommandError, "PS_DEMO_SENHA"):
                self._publicado(pasta, io.StringIO())
            with self.assertRaisesMessage(CommandError, "fraca"):
                self._publicado(pasta, io.StringIO(), PS_DEMO_SENHA="12345678")
        self.assertFalse(Usuario.objects.exists())

    def test_admin_geral_abre_a_plataforma_e_as_duas_contas(self):
        with tempfile.TemporaryDirectory() as pasta:
            senha = self._senha(self._semear(pasta))
        geral = Usuario.objects.get(email="admin@prospecsell.local")
        self.assertTrue(geral.is_staff)
        self.assertTrue(geral.check_password(senha))
        perfis = set(Vinculo.objects.filter(usuario=geral, ativo=True).values_list("perfil", flat=True))
        self.assertEqual(perfis, {ADMIN})
        self.assertEqual(Vinculo.objects.filter(usuario=geral).count(), 2)
        self.assertTrue(self.client.login(username="admin@prospecsell.local", password=senha))
        self.assertEqual(self.client.get(reverse("bastidores:contas")).status_code, 200)

    def test_rodar_de_novo_mantem_a_senha_e_nao_duplica(self):
        with tempfile.TemporaryDirectory() as pasta:
            primeira = self._senha(self._semear(pasta))
            pessoas = Usuario.objects.count()
            segunda = self._senha(self._semear(pasta))
            self.assertEqual(primeira, segunda)
            self.assertEqual(Usuario.objects.count(), pessoas)
            terceira = self._senha(self._semear(pasta, "--nova-senha"))
            self.assertNotEqual(primeira, terceira)
        self.assertTrue(Usuario.objects.get(email="ana@aurora.local").check_password(terceira))

    def test_banco_semeado_antes_ganha_lugar_para_o_admin_geral(self):
        boreal = criar_conta("boreal-demo", limite_usuarios=3)
        with tempfile.TemporaryDirectory() as pasta:
            self._semear(pasta)
        boreal.refresh_from_db()
        self.assertEqual(boreal.limite_usuarios, 4)
        self.assertEqual(Vinculo.objects.filter(conta=boreal, ativo=True).count(), 3)
