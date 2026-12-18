import json
from datetime import timedelta
from unittest import mock

from django.core import mail
from django.core.management import call_command
from django.test import override_settings
from django.urls import reverse
from django.utils import timezone

from comercial.models import Negocio
from nucleo.contexto import SemConta, usar_conta
from nucleo.models import Registro

from . import envio, fluxos, segmentos, servicos
from .demonstracao import semear_fluxos
from .models import Campanha, Contato, Envio, Etiqueta, EventoDoContato, Fluxo, Inscricao, Marcacao, Passo, Segmento
from .tests import BL, BLOCOS, BaseMarketing

T = Passo.Tipo
S = Inscricao.Situacao


class BaseFluxos(BaseMarketing):
    def fluxo(self, nome="Fluxo", ligado=True, **campos):
        fluxo = Fluxo.objects.create(nome=nome, criado_por=self.ana, **campos)
        if ligado:
            fluxo.situacao = Fluxo.Situacao.ATIVO
            fluxo.save()
        return fluxo

    def email(self, fluxo, assunto="Olá"):
        """Inclui um passo de e-mail (o fluxo precisa estar parado para mudar)."""
        return self.parado(fluxo, lambda: fluxos.novo_passo_de_email(fluxo, assunto, "", BLOCOS, self.ana))

    def passo(self, fluxo, tipo, **campos):
        return self.parado(fluxo, lambda: fluxos.novo_passo(fluxo, tipo, **campos))

    def parado(self, fluxo, faz):
        antes, fluxo.situacao = fluxo.situacao, Fluxo.Situacao.PAUSADO
        try:
            return faz()
        finally:
            fluxo.situacao = antes

    def andar(self, dias=0):
        """Uma passagem do agendador, como se fosse daqui a tantos dias."""
        agora = timezone.now() + timedelta(days=dias, minutes=1)
        fluxos.processar(self.aurora, agora=agora)
        return envio.processar_fila(self.aurora)

    def inscricao(self, fluxo, contato):
        return Inscricao.todas.get(fluxo=fluxo, contato=contato)


class BoasVindasTests(BaseFluxos):
    """O critério de aceite: um fluxo de boas-vindas com três e-mails roda sozinho."""

    def test_tres_emails_saem_sozinhos_com_as_esperas(self):
        with usar_conta(self.aurora):
            fluxo = fluxos.criar_boas_vindas(self.ana)
            self.assertEqual([p.tipo for p in fluxos.passos_do(fluxo)], ["email", "esperar", "email", "esperar", "email", "etiquetar"])
            fluxos.ativar(fluxo, self.ana)
            novo = self.contato("lia@novo.test", nome="Lia Prado")
        self.andar()
        self.assertEqual([m.to for m in mail.outbox], [["lia@novo.test"]])
        self.assertEqual(mail.outbox[0].subject, "Lia, que bom ter você por aqui")
        self.andar(dias=1)  # ainda na espera de 2 dias
        self.assertEqual(len(mail.outbox), 1)
        self.andar(dias=2)
        self.assertEqual(mail.outbox[1].subject, "Três perguntas que ajudam a começar")
        self.andar(dias=4)  # a espera de 3 dias conta do segundo e-mail (dia 2): ainda falta
        self.assertEqual(len(mail.outbox), 2)
        self.andar(dias=5)
        self.assertEqual(len(mail.outbox), 3)
        self.assertEqual(mail.outbox[2].subject, "Lia, vamos conversar?")
        inscricao = self.inscricao(fluxo, novo)
        self.assertEqual(inscricao.situacao, S.CONCLUIDA)
        with usar_conta(self.aurora):
            self.assertTrue(Marcacao.objects.filter(contato=novo, etiqueta__nome="Recebeu as boas-vindas").exists())
            self.assertEqual(novo.eventos.filter(tipo="fluxo").count(), 2)  # entrou e concluiu
        # Mais passagens não repetem nada, e quem já estava na base não entrou.
        self.andar(dias=30)
        self.assertEqual(len(mail.outbox), 3)
        self.assertEqual(Inscricao.todas.count(), 1)

    def test_email_do_fluxo_tem_rastreio_e_descadastro(self):
        with usar_conta(self.aurora):
            fluxo = fluxos.criar_boas_vindas(self.ana)
            fluxos.ativar(fluxo, self.ana)
            self.contato("lia@novo.test", nome="Lia")
        self.andar()
        mensagem = mail.outbox[0]
        self.assertIn("/m/sair/", mensagem.extra_headers["List-Unsubscribe"])
        self.assertIn("/m/a/", mensagem.alternatives[0][0])

    def test_quem_sai_da_lista_sai_do_fluxo(self):
        with usar_conta(self.aurora):
            fluxo = fluxos.criar_boas_vindas(self.ana)
            fluxos.ativar(fluxo, self.ana)
            novo = self.contato("lia@novo.test")
        self.andar()
        with usar_conta(self.aurora):
            envio.registrar_saida(Envio.objects.get(contato=novo))
        self.andar(dias=10)
        self.assertEqual(len(mail.outbox), 1)
        inscricao = self.inscricao(fluxo, novo)
        self.assertEqual((inscricao.situacao, inscricao.motivo), (S.SAIU, "saiu da lista ou voltou devolvido"))

    def test_pausado_nao_anda_e_volta_de_onde_parou(self):
        with usar_conta(self.aurora):
            fluxo = fluxos.criar_boas_vindas(self.ana)
            fluxos.ativar(fluxo, self.ana)
            novo = self.contato("lia@novo.test")
            self.andar()
            fluxos.pausar(fluxo, self.ana)
            depois = self.contato("rita@novo.test")  # fluxo pausado: não entra
        self.andar(dias=10)
        self.assertEqual(len(mail.outbox), 1)
        self.assertFalse(Inscricao.todas.filter(contato=depois).exists())
        with usar_conta(self.aurora):
            fluxos.ativar(fluxo, self.ana)
        self.andar(dias=10)
        self.assertEqual(len(mail.outbox), 2)
        self.assertEqual(self.inscricao(fluxo, novo).situacao, S.ATIVA)

    def test_teto_diario_vale_para_o_fluxo(self):
        from .models import Ajustes

        with usar_conta(self.aurora):
            Ajustes.objects.update(teto_diario=1)
            fluxo = fluxos.criar_boas_vindas(self.ana)
            fluxos.ativar(fluxo, self.ana)
            self.contato("a@novo.test")
            self.contato("b@novo.test")
        self.assertEqual(self.andar(), (1, 1))
        self.assertEqual(len(mail.outbox), 1)

    def test_comando_anda_os_fluxos(self):
        with usar_conta(self.aurora):
            fluxo = fluxos.criar_boas_vindas(self.ana)
            fluxos.ativar(fluxo, self.ana)
            self.contato("lia@novo.test")
        saida = mock.MagicMock()
        call_command("marketing_fila", stdout=saida)
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn("1 contatos andaram", saida.write.call_args[0][0])


class GatilhoTests(BaseFluxos):
    def test_origem_escolhida_filtra_quem_entra(self):
        with usar_conta(self.aurora):
            fluxo = self.fluxo(origem="formulario")
            self.contato("manual@x.test")
            do_form = servicos.criar_contato("form@x.test", BL, "x", Contato.Origem.FORMULARIO)
            self.assertEqual(list(Inscricao.objects.values_list("contato_id", flat=True)), [do_form.pk])
            self.assertEqual(fluxo.gatilho_em_texto, "Quando um contato entra na base por: Formulário ou página")

    def test_quem_nao_pode_receber_nao_entra(self):
        with usar_conta(self.aurora):
            servicos.descadastrar(self.rui)
            servicos.excluir_contato(self.rui, self.ana)
            self.fluxo()
            volta = self.contato("rui@um.test")  # entra bloqueado
            self.assertFalse(Inscricao.objects.filter(contato=volta).exists())

    def test_etiqueta_comeca_o_fluxo_uma_vez(self):
        with usar_conta(self.aurora):
            vip = Etiqueta.objects.create(nome="VIP")
            fluxo = self.fluxo(gatilho="etiqueta", etiqueta=vip)
            servicos.etiquetar(self.rui, "Outra")
            self.assertEqual(Inscricao.objects.count(), 0)
            servicos.etiquetar(self.rui, "vip")
            servicos.tirar_etiqueta(self.rui, vip.pk)
            servicos.etiquetar(self.rui, "VIP")
            self.assertEqual(Inscricao.objects.filter(fluxo=fluxo, contato=self.rui).count(), 1)

    def test_segmento_inscreve_quem_esta_e_quem_entra_depois(self):
        with usar_conta(self.aurora):
            vip = Etiqueta.objects.create(nome="VIP")
            servicos.etiquetar(self.rui, "VIP")
            segmento = Segmento.objects.create(nome="Os VIP", regras=[{"regra": "etiqueta", "valor": str(vip.pk)}])
            fluxo = self.fluxo(gatilho="segmento", segmento=segmento)
            self.passo(fluxo, T.ESPERAR, dias=5)
        self.andar()
        self.assertEqual(list(Inscricao.todas.values_list("contato_id", flat=True)), [self.rui.pk])
        with usar_conta(self.aurora):
            servicos.etiquetar(self.sara, "VIP")
            servicos.descadastrar(self.c_joana)
            servicos.etiquetar(self.c_joana, "VIP")  # está no segmento, mas saiu da lista
        self.andar()
        self.assertEqual(sorted(Inscricao.todas.values_list("contato_id", flat=True)), sorted([self.rui.pk, self.sara.pk]))

    def test_fluxo_de_uma_conta_nao_pega_contato_de_outra(self):
        with usar_conta(self.aurora):
            self.fluxo()
        with usar_conta(self.boreal):
            self.contato("novo@boreal.test")
        self.assertEqual(Inscricao.todas.count(), 0)
        for modelo in (Fluxo, Passo, Inscricao):
            with self.assertRaises(SemConta, msg=modelo.__name__):
                modelo.objects.count()


class PassosTests(BaseFluxos):
    def novo_no_fluxo(self, fluxo, email="novo@x.test", **campos):
        return self.contato(email, **campos)

    def test_etiqueta_pontos_e_aviso(self):
        with usar_conta(self.aurora):
            fluxo = self.fluxo()
            quente = Etiqueta.objects.create(nome="Quente")
            fria = Etiqueta.objects.create(nome="Fria")
            self.passo(fluxo, T.ETIQUETAR, etiqueta=quente)
            self.passo(fluxo, T.TIRAR_ETIQUETA, etiqueta=fria)
            self.passo(fluxo, T.PONTUAR, pontos=70)
            self.passo(fluxo, T.PONTUAR, pontos=70)  # não passa de 100
            self.passo(fluxo, T.PONTUAR, pontos=-30)
            self.passo(fluxo, T.AVISAR, usuario=self.carla, texto="Ligar hoje")
            novo = self.novo_no_fluxo(fluxo, nome="Lia")
            Marcacao.objects.create(contato=novo, etiqueta=fria)
        self.andar()
        novo = self.reler(novo)
        self.assertEqual(novo.pontos, 70)
        with usar_conta(self.aurora):
            self.assertEqual(list(novo.marcacoes.values_list("etiqueta__nome", flat=True)), ["Quente"])
            self.assertEqual(novo.eventos.filter(tipo="pontos").count(), 3)
        aviso = mail.outbox[-1]
        self.assertEqual(aviso.to, [self.carla.email])
        self.assertIn("Ligar hoje", aviso.body)
        self.assertIn(f"/marketing/contatos/{novo.pk}/", aviso.body)
        self.assertEqual(self.inscricao(fluxo, novo).situacao, S.CONCLUIDA)

    def test_condicao_de_abertura_separa_quem_segue(self):
        with usar_conta(self.aurora):
            fluxo = self.fluxo()
            self.email(fluxo, "Primeiro")
            self.passo(fluxo, T.ESPERAR, dias=2)
            self.passo(fluxo, T.CONDICAO, condicao="abriu")
            self.email(fluxo, "Só para quem abriu")
            abriu = self.contato("abriu@x.test")
            nao = self.contato("nao@x.test")
        self.andar()
        with usar_conta(self.aurora):
            envio.registrar_abertura(Envio.objects.get(contato=abriu))
        self.andar(dias=2)
        self.assertEqual([m.to[0] for m in mail.outbox[2:]], ["abriu@x.test"])
        fora = self.inscricao(fluxo, nao)
        self.assertEqual(fora.situacao, S.SAIU)
        self.assertIn("Abriu algum e-mail deste fluxo", fora.motivo)
        self.assertEqual(self.inscricao(fluxo, abriu).situacao, S.CONCLUIDA)

    def test_condicoes_de_etiqueta_pontos_e_negocio(self):
        with usar_conta(self.aurora):
            vip = Etiqueta.objects.create(nome="VIP")
            servicos.etiquetar(self.rui, "VIP")
            Contato.objects.filter(pk=self.rui.pk).update(pontos=40)
            self.rui.refresh_from_db()
            self.negocio.pessoa = self.joana
            self.negocio.save()
            casos = [
                ("tem_etiqueta", {"etiqueta": vip}, self.rui, True), ("tem_etiqueta", {"etiqueta": vip}, self.sara, False),
                ("sem_etiqueta", {"etiqueta": vip}, self.sara, True), ("pontos", {"pontos": 40}, self.rui, True),
                ("pontos", {"pontos": 41}, self.rui, False), ("sem_negocio", {}, self.c_joana, False),
                ("sem_negocio", {}, self.rui, True), ("nao_abriu", {}, self.rui, True), ("clicou", {}, self.rui, False),
            ]
            fluxo = self.fluxo(ligado=False)
            for condicao, campos, contato, espera in casos:
                passo = Passo(fluxo=fluxo, tipo=T.CONDICAO, condicao=condicao, **campos)
                self.assertEqual(fluxos._cumpre(passo, contato), espera, f"{condicao} {contato.email}")

    def test_passar_ao_funil_cria_negocio_e_nao_repete(self):
        with usar_conta(self.aurora):
            fluxo = self.fluxo()
            self.passo(fluxo, T.FUNIL, titulo="Pedido de {nome}", usuario=self.carla)
            novo = self.novo_no_fluxo(fluxo, nome="Lia Prado", empresa_nome="Prado Ltda")
            sem_empresa = self.contato("solo@dominio.test")
            self.negocio.pessoa = self.joana
            self.negocio.save()
        self.andar()
        with usar_conta(self.aurora):
            negocio = Negocio.objects.get(titulo="Pedido de Lia Prado")
            self.assertEqual((negocio.origem, negocio.responsavel, negocio.empresa.nome), ("marketing", self.carla, "Prado Ltda"))
            self.assertIn("fluxo de automação", negocio.observacoes)
            self.assertEqual(negocio.historico.get().quem, self.ana)  # quem montou o fluxo
            self.assertEqual(Negocio.objects.get(titulo="Pedido de solo@dominio.test").empresa.nome, "dominio.test")
            # Quem já tem negócio aberto não ganha outro.
            fluxos.inscrever(fluxo, self.c_joana)
            antes = Negocio.objects.count()
        self.andar()
        with usar_conta(self.aurora):
            self.assertEqual(Negocio.objects.count(), antes)
        self.assertIn("passou um contato do marketing", mail.outbox[0].body)  # a vendedora é avisada

    def test_pontos_servem_de_regra_de_segmento(self):
        with usar_conta(self.aurora):
            fluxos.pontuar(self.rui, 60, "teste")
            regras = segmentos.limpar([{"regra": "pontos_min", "valor": "50"}])
            self.assertEqual(list(segmentos.consulta("todas", regras)), [self.rui])
            self.assertEqual(segmentos.descrever(regras), ["Tem pelo menos 50 pontos"])


class MontagemTests(BaseFluxos):
    def test_fluxo_ligado_nao_muda_de_passos(self):
        with usar_conta(self.aurora):
            fluxo = self.fluxo()
            with self.assertRaisesMessage(servicos.RegraQuebrada, "Pause o fluxo"):
                fluxos.novo_passo(fluxo, T.ESPERAR, dias=1)
        self.como(self.mel)
        self.assertEqual(self.client.get(reverse("marketing:passo_novo", args=[fluxo.pk]) + "?tipo=esperar").status_code, 302)
        self.client.post(reverse("marketing:passo_novo", args=[fluxo.pk]) + "?tipo=esperar", {"dias": 3})
        self.assertEqual(Passo.todas.count(), 0)

    def test_ligar_confere_o_que_falta(self):
        with usar_conta(self.aurora):
            from .models import Ajustes

            fluxo = self.fluxo(ligado=False, gatilho="etiqueta")
            self.assertEqual(len(fluxos.conferir(fluxo)), 2)  # sem passos e sem etiqueta
            fluxos.novo_passo_de_email(fluxo, "Oi", "", [{"tipo": "divisor"}], self.ana)
            Ajustes.objects.update(rodape="")
            faltas = " ".join(fluxos.conferir(fluxo))
            self.assertIn("sem conteúdo", faltas)
            self.assertIn("rodapé", faltas)
        self.como(self.mel)
        resposta = self.client.post(reverse("marketing:fluxo_acao", args=[fluxo.pk]), {"acao": "ativar"}, follow=True)
        self.assertContains(resposta, "Escolha a etiqueta que começa o fluxo")
        self.assertEqual(self.reler(fluxo).situacao, "rascunho")

    def test_montar_pela_tela(self):
        self.como(self.mel)
        self.client.post(reverse("marketing:fluxo_novo"), {"nome": "Nutrição", "gatilho": "etiqueta", "etiqueta_nome": "Baixou o guia"})
        with usar_conta(self.aurora):
            fluxo = Fluxo.objects.get()
            self.assertEqual((fluxo.etiqueta.nome, fluxo.criado_por, fluxo.situacao), ("Baixou o guia", self.mel, "rascunho"))
        novo = reverse("marketing:passo_novo", args=[fluxo.pk])
        for tipo in Passo.Tipo.values:
            self.assertEqual(self.client.get(f"{novo}?tipo={tipo}").status_code, 200, tipo)
        self.assertEqual(self.client.get(f"{novo}?tipo=inventado").status_code, 404)
        dados_do_email = {"assunto": "Seu guia", "pre_cabecalho": "", "blocos": json.dumps(BLOCOS)}
        self.client.post(f"{novo}?tipo=email", dados_do_email)
        self.client.post(f"{novo}?tipo=esperar", {"dias": 2})
        self.client.post(f"{novo}?tipo=condicao", {"condicao": "tem_etiqueta", "etiqueta_nome": ""})  # recusado
        self.client.post(f"{novo}?tipo=condicao", {"condicao": "clicou"})
        self.client.post(f"{novo}?tipo=pontuar", {"pontos": 0})  # recusado
        self.client.post(f"{novo}?tipo=pontuar", {"pontos": 20})
        self.client.post(f"{novo}?tipo=funil", {"titulo": "Interesse de {nome}", "usuario": self.carla.pk})
        self.client.post(f"{novo}?tipo=avisar", {"usuario": self.elisa.pk, "texto": "x"})  # pessoa de outra conta: recusado
        self.client.post(f"{novo}?tipo=avisar", {"usuario": self.bruno.pk, "texto": "Olhar este contato"})
        with usar_conta(self.aurora):
            passos = fluxos.passos_do(fluxo)
            self.assertEqual([p.tipo for p in passos], ["email", "esperar", "condicao", "pontuar", "funil", "avisar"])
            self.assertTrue(passos[0].campanha.automatica)
            self.assertEqual(passos[4].em_texto, "Cria um negócio no funil, com carla")
        # Mover, editar e excluir.
        self.client.post(reverse("marketing:passo_acao", args=[passos[3].pk]), {"acao": "subir"})
        self.client.post(reverse("marketing:passo_editar", args=[passos[1].pk]), {"dias": 7})
        self.client.post(reverse("marketing:passo_editar", args=[passos[0].pk]), {**dados_do_email, "assunto": "Guia novo"})
        self.client.post(reverse("marketing:passo_acao", args=[passos[5].pk]), {"acao": "excluir"})
        with usar_conta(self.aurora):
            passos = fluxos.passos_do(fluxo)
            self.assertEqual([p.tipo for p in passos], ["email", "esperar", "pontuar", "condicao", "funil"])
            self.assertEqual((passos[1].dias, passos[0].campanha.assunto), (7, "Guia novo"))
        tela = self.client.get(reverse("marketing:fluxo", args=[fluxo.pk]))
        self.assertContains(tela, "Envia o e-mail “Guia novo”")
        self.assertEqual(tela.context["faltas"], [])
        self.client.post(reverse("marketing:fluxo_acao", args=[fluxo.pk]), {"acao": "ativar"})
        self.assertEqual(self.reler(fluxo).situacao, "ativo")
        with usar_conta(self.aurora):
            self.assertTrue(Registro.objects.filter(acao="marketing", descricao__contains="Ligou o fluxo").exists())
        # Etiquetar pela tela já dispara o primeiro e-mail.
        self.client.post(reverse("marketing:contato_acao", args=[self.rui.pk]), {"acao": "etiquetar", "nome": "Baixou o guia"})
        self.assertEqual([m.to for m in mail.outbox], [["rui@um.test"]])
        self.assertEqual(mail.outbox[0].subject, "Guia novo")

    def test_email_do_fluxo_fica_fora_da_lista_de_emails_e_nao_edita_por_la(self):
        with usar_conta(self.aurora):
            fluxo = self.fluxo(ligado=False)
            passo = fluxos.novo_passo_de_email(fluxo, "Do fluxo", "", BLOCOS, self.ana)
            avulso = self.campanha(nome="Avulso")
        self.como(self.mel)
        lista = self.client.get(reverse("marketing:emails"))
        self.assertContains(lista, "Avulso")
        self.assertNotContains(lista, "Do fluxo")
        self.assertRedirects(
            self.client.get(reverse("marketing:email_editar", args=[passo.campanha_id])),
            reverse("marketing:passo_editar", args=[passo.pk]),
        )
        self.assertContains(self.client.get(reverse("marketing:email", args=[passo.campanha_id])), "E-mail de fluxo")
        for acao in ("cancelar", "excluir"):
            self.client.post(reverse("marketing:email_acao", args=[passo.campanha_id]), {"acao": acao})
        self.assertEqual(Campanha.todas.get(pk=passo.campanha_id).situacao, "enviando")
        self.assertEqual(self.client.get(reverse("marketing:email_enviar", args=[passo.campanha_id])).status_code, 302)
        self.assertEqual(Campanha.todas.filter(pk=avulso.pk).count(), 1)

    def test_excluir_passo_de_email_guarda_o_que_ja_saiu(self):
        with usar_conta(self.aurora):
            fluxo = self.fluxo()
            usado = self.email(fluxo, "Usado")
            novo = self.contato("lia@x.test")
        self.andar()
        with usar_conta(self.aurora):
            sem_uso = self.email(fluxo, "Sem uso")
            fluxos.pausar(fluxo, self.ana)
            fluxos.excluir(fluxo, self.ana)
            self.assertFalse(Campanha.objects.filter(pk=sem_uso.campanha_id).exists())
            guardada = Campanha.objects.get(pk=usado.campanha_id)
            self.assertEqual(guardada.situacao, "cancelada")
            self.assertEqual(guardada.envios.count(), 1)
            self.assertTrue(novo.eventos.filter(tipo="enviado").exists())
        self.assertEqual((Fluxo.todas.count(), Inscricao.todas.count()), (0, 0))
        self.como(self.mel)
        self.assertEqual(self.client.get(reverse("marketing:email", args=[guardada.pk])).status_code, 200)

    def test_segmento_usado_por_fluxo_nao_e_excluido(self):
        with usar_conta(self.aurora):
            segmento = Segmento.objects.create(nome="Base")
            self.fluxo(gatilho="segmento", segmento=segmento)
        self.como(self.mel)
        self.client.post(reverse("marketing:segmento_excluir", args=[segmento.pk]))
        self.assertTrue(Segmento.todas.filter(pk=segmento.pk).exists())

    def test_fluxo_de_outra_conta_nao_existe(self):
        with usar_conta(self.boreal):
            fluxo = Fluxo.objects.create(nome="Da Boreal")
            passo = Passo.objects.create(fluxo=fluxo, tipo=T.ESPERAR, dias=1)
        self.como(self.ana)
        for nome, pk in (("marketing:fluxo", fluxo.pk), ("marketing:fluxo_editar", fluxo.pk), ("marketing:passo_editar", passo.pk)):
            self.assertEqual(self.client.get(reverse(nome, args=[pk])).status_code, 404, nome)
        self.assertEqual(self.client.get(reverse("marketing:passo_novo", args=[fluxo.pk]) + "?tipo=esperar").status_code, 404)
        for nome, pk, dados in (
            ("marketing:fluxo_acao", fluxo.pk, {"acao": "excluir"}),
            ("marketing:passo_acao", passo.pk, {"acao": "excluir"}),
        ):
            self.assertEqual(self.client.post(reverse(nome, args=[pk]), dados).status_code, 404, nome)
        self.assertNotContains(self.client.get(reverse("marketing:fluxos")), "Da Boreal")

    def test_quem_abre_os_fluxos(self):
        for pessoa, espera in ((self.mel, 200), (self.bruno, 200), (self.carla, 403)):
            self.como(pessoa)
            self.assertEqual(self.client.get(reverse("marketing:fluxos")).status_code, espera)

    def test_adiantar_esperas_so_em_desenvolvimento(self):
        with usar_conta(self.aurora):
            fluxo = fluxos.criar_boas_vindas(self.ana)
            fluxos.ativar(fluxo, self.ana)
            self.contato("lia@x.test")
        self.andar()
        self.como(self.mel)
        url = reverse("marketing:fluxo_acao", args=[fluxo.pk])
        with override_settings(DEBUG=False):
            self.assertEqual(self.client.post(url, {"acao": "adiantar"}).status_code, 404)
            self.assertNotContains(self.client.get(reverse("marketing:fluxo", args=[fluxo.pk])), "Adiantar as esperas")
        self.assertEqual(len(mail.outbox), 1)
        with override_settings(DEBUG=True):
            self.assertContains(self.client.get(reverse("marketing:fluxo", args=[fluxo.pk])), "Adiantar as esperas")
            self.client.post(url, {"acao": "adiantar"})
        self.assertEqual(len(mail.outbox), 2)

    def test_boas_vindas_pela_tela_e_demonstracao(self):
        self.como(self.mel)
        self.client.post(reverse("marketing:fluxo_boas_vindas"))
        self.client.post(reverse("marketing:fluxo_boas_vindas"))
        with usar_conta(self.aurora):
            self.assertEqual(sorted(Fluxo.objects.values_list("nome", "situacao")), [("Boas-vindas", "rascunho"), ("Boas-vindas (2)", "rascunho")])
        self.assertIsNone(semear_fluxos(self.aurora, self.ana))  # já tem fluxo
        ligado = semear_fluxos(self.boreal, self.elisa)
        self.assertEqual((ligado.situacao, ligado.origem), ("ativo", "manual"))
        self.assertContains(self.client.get(reverse("marketing:painel")), "fluxos ligados")
