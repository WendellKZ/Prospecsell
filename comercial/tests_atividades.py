import json
from datetime import datetime, time, timedelta
from decimal import Decimal

from django.core import mail
from django.core.management import call_command
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from identidade.models import Conta
from nucleo.apoio_testes import criar_pessoa
from nucleo.contexto import usar_conta

from . import agenda, servicos
from .models import Atividade, Empresa, Etapa, Negocio, Pessoa, ResumoDiario
from .tests import Base, P, S


def quando(dias=0, hora=10):
    """Hoje + dias, na hora dada, no fuso do sistema."""
    dia = timezone.localdate() + timedelta(days=dias)
    return timezone.make_aware(datetime.combine(dia, time(hora, 0)), timezone.get_current_timezone())


class BaseAtividades(Base):
    def setUp(self):
        super().setUp()
        with usar_conta(self.aurora):
            self.ligar = self.criar("Ligar para a Joana", self.carla, negocio=self.negocio)
        with usar_conta(self.boreal):
            self.da_boreal = Atividade.objects.create(
                tipo="ligacao", titulo="Ligação da Boreal", inicio=quando(), responsavel=self.elisa,
                empresa=self.zeta, negocio=self.negocio_b,
            )

    def criar(self, titulo, dono, negocio=None, empresa=None, tipo="ligacao", dias=0, hora=10, feita=False, **extras):
        return Atividade.objects.create(
            tipo=tipo, titulo=titulo, inicio=quando(dias, hora), responsavel=dono,
            empresa=empresa or (negocio.empresa if negocio else self.acme), negocio=negocio,
            feita_em=timezone.now() if feita else None, **extras,
        )

    def dados(self, **trocas):
        base = {
            "tipo": "reuniao", "titulo": "Conversa", "data": str(timezone.localdate()), "hora": "14:30",
            "negocio": self.negocio.pk,
        }
        base.update(trocas)
        return base


class IsolamentoTests(BaseAtividades):
    def test_atividade_de_outra_conta_nao_existe(self):
        self.como(self.ana)
        for nome in ("comercial:atividade", "comercial:atividade_concluir"):
            self.assertEqual(self.client.get(reverse(nome, args=[self.da_boreal.pk])).status_code, 404, nome)
        for nome, dados in (
            ("comercial:atividade", self.dados()),
            ("comercial:atividade_concluir", {"resultado": "x"}),
            ("comercial:atividade_acao", {"acao": "excluir"}),
            ("comercial:atividade_acao", {"acao": "reabrir"}),
        ):
            resposta = self.client.post(reverse(nome, args=[self.da_boreal.pk]), dados)
            self.assertEqual(resposta.status_code, 404, nome)
        boreal = Atividade.todas.get(pk=self.da_boreal.pk)
        self.assertEqual((boreal.titulo, boreal.feita_em), ("Ligação da Boreal", None))

    def test_agenda_relatorio_e_paginas_nao_mostram_outra_conta(self):
        self.como(self.ana)
        urls = [reverse("comercial:atividades") + f"?vista={v}&quem=todos" for v in ("lista", "dia", "semana", "feitas")]
        urls += [reverse("comercial:atividades_relatorio"), reverse("comercial:funil"), reverse("inicio:inicio")]
        for url in urls:
            resposta = self.client.get(url)
            self.assertEqual(resposta.status_code, 200, url)
            self.assertNotContains(resposta, "Boreal", msg_prefix=url)

    def test_nao_aceita_negocio_empresa_pessoa_nem_responsavel_de_outra_conta(self):
        self.como(self.ana)
        for troca in (
            {"negocio": self.negocio_b.pk},
            {"negocio": "", "empresa": self.zeta.pk},
            {"pessoa": self.pessoa_b.pk},
            {"responsavel": self.elisa.pk},
        ):
            dados = self.dados(**{"titulo": "Cruzada", "responsavel": self.ana.pk, **troca})
            resposta = self.client.post(reverse("comercial:atividade_nova"), dados)
            self.assertEqual(resposta.status_code, 200, troca)
        self.assertFalse(Atividade.todas.filter(titulo="Cruzada").exists())

    def test_exportacao_e_exclusao_da_conta(self):
        self.como(self.ana)
        dados = json.loads(self.client.post(reverse("identidade:exportar")).content)
        self.assertEqual([a["assunto"] for a in dados["atividades"]], ["Ligar para a Joana"])
        equipe = criar_pessoa("plataforma@prospecsell.test", is_staff=True)
        self.client.force_login(equipe)
        self.client.post(reverse("bastidores:conta_excluir", args=[self.aurora.pk]), {"confirmar": "aurora"})
        self.assertFalse(Atividade.todas.filter(conta_id=self.aurora.pk).exists())
        self.assertTrue(Atividade.todas.filter(pk=self.da_boreal.pk).exists())


class CarteiraTests(BaseAtividades):
    def setUp(self):
        super().setUp()
        with usar_conta(self.aurora):
            self.beta = Empresa.objects.create(nome="Beta do Davi", responsavel=self.davi)
            self.do_davi = self.criar_negocio("Venda Beta", self.beta, self.davi)
            self.ativ_davi = self.criar("Visita Beta", self.davi, negocio=self.do_davi)
            # Atividade do gestor no negócio da Carla: ela vê, mas não muda.
            self.do_gestor = self.criar("Reunião com o gestor", self.bruno, negocio=self.negocio)

    def test_vendedor_nao_ve_atividade_fora_da_carteira(self):
        self.como(self.carla)
        self.assertEqual(self.client.get(reverse("comercial:atividade", args=[self.ativ_davi.pk])).status_code, 404)
        self.assertEqual(
            self.client.post(reverse("comercial:atividade_concluir", args=[self.ativ_davi.pk]), {}).status_code, 404
        )
        for vista in ("lista", "dia", "semana"):
            self.assertNotContains(self.client.get(reverse("comercial:atividades"), {"vista": vista}), "Visita Beta")

    def test_vendedor_ve_mas_nao_muda_atividade_de_outro_no_negocio_dele(self):
        self.como(self.carla)
        pagina = self.client.get(reverse("comercial:negocio", args=[self.negocio.pk]))
        self.assertContains(pagina, "Reunião com o gestor")
        for nome, dados in (("comercial:atividade_concluir", {}), ("comercial:atividade_acao", {"acao": "excluir"})):
            self.assertEqual(self.client.post(reverse(nome, args=[self.do_gestor.pk]), dados).status_code, 403, nome)
        self.assertIsNone(Atividade.todas.get(pk=self.do_gestor.pk).feita_em)

    def test_vendedor_nao_usa_o_filtro_para_ver_os_outros(self):
        self.como(self.carla)
        resposta = self.client.get(reverse("comercial:atividades"), {"quem": "todos"})
        self.assertNotContains(resposta, "Visita Beta")
        self.assertNotContains(resposta, "Reunião com o gestor")  # a agenda é só do que está com ela
        self.assertContains(resposta, "Ligar para a Joana")

    def test_gestor_ve_as_dele_as_de_alguem_e_as_de_todos(self):
        self.como(self.bruno)
        minhas = self.client.get(reverse("comercial:atividades"))
        self.assertContains(minhas, "Reunião com o gestor")
        self.assertNotContains(minhas, "Visita Beta")
        self.assertContains(self.client.get(reverse("comercial:atividades"), {"quem": self.davi.pk}), "Visita Beta")
        todos = self.client.get(reverse("comercial:atividades"), {"quem": "todos"})
        for titulo in ("Visita Beta", "Ligar para a Joana", "Reunião com o gestor"):
            self.assertContains(todos, titulo)

    def test_atividade_criada_pelo_vendedor_e_dele(self):
        self.como(self.carla)
        self.client.post(reverse("comercial:atividade_nova"), self.dados(titulo="Dela", responsavel=self.davi.pk))
        nova = Atividade.todas.get(titulo="Dela")
        self.assertEqual((nova.responsavel_id, nova.criada_por_id, nova.conta_id), (self.carla.pk, self.carla.pk, self.aurora.pk))

    def test_vendedor_nao_marca_atividade_em_negocio_de_outro(self):
        self.como(self.carla)
        resposta = self.client.post(reverse("comercial:atividade_nova"), self.dados(titulo="Furo", negocio=self.do_davi.pk))
        self.assertEqual(resposta.status_code, 200)
        self.assertFalse(Atividade.todas.filter(titulo="Furo").exists())

    def test_marketing_e_financeiro_nao_abrem_atividades(self):
        for usuario in (self.mel, self.fin):
            self.como(usuario)
            for nome in ("comercial:atividades", "comercial:atividade_nova", "comercial:atividades_relatorio"):
                self.assertEqual(self.client.get(reverse(nome)).status_code, 403, nome)
            self.assertEqual(self.client.get(reverse("comercial:atividade", args=[self.ligar.pk])).status_code, 403)

    def test_relatorio_e_so_da_gestao(self):
        self.como(self.carla)
        self.assertEqual(self.client.get(reverse("comercial:atividades_relatorio")).status_code, 403)


class AtividadeTests(BaseAtividades):
    def test_criar_com_negocio_usa_a_empresa_do_negocio_e_guarda_dia_e_hora(self):
        with usar_conta(self.aurora):
            outra = Empresa.objects.create(nome="Outra", responsavel=self.carla)
        self.como(self.carla)
        resposta = self.client.post(
            reverse("comercial:atividade_nova"), self.dados(titulo="Com negócio", empresa=outra.pk, duracao_min=45)
        )
        self.assertRedirects(resposta, reverse("comercial:negocio", args=[self.negocio.pk]))
        nova = Atividade.todas.get(titulo="Com negócio")
        self.assertEqual(nova.empresa_id, self.acme.pk)
        local = timezone.localtime(nova.inicio)
        self.assertEqual((local.date(), local.hour, local.minute), (timezone.localdate(), 14, 30))
        self.assertEqual(nova.duracao_min, 45)

    def test_sem_negocio_pede_a_empresa(self):
        self.como(self.carla)
        resposta = self.client.post(reverse("comercial:atividade_nova"), self.dados(negocio=""))
        self.assertContains(resposta, "Escolha o negócio ou a empresa.")
        resposta = self.client.post(reverse("comercial:atividade_nova"), self.dados(titulo="Só empresa", negocio="", empresa=self.acme.pk))
        self.assertRedirects(resposta, reverse("comercial:empresa", args=[self.acme.pk]))
        self.assertIsNone(Atividade.todas.get(titulo="Só empresa").negocio_id)

    def test_pessoa_de_outra_empresa_e_recusada(self):
        with usar_conta(self.aurora):
            outra = Empresa.objects.create(nome="Outra", responsavel=self.carla)
            alheia = Pessoa.objects.create(empresa=outra, nome="Alheia")
        self.como(self.carla)
        resposta = self.client.post(reverse("comercial:atividade_nova"), self.dados(pessoa=alheia.pk))
        self.assertContains(resposta, "Essa pessoa é de outra empresa.")

    def test_concluir_guarda_o_resultado_e_oferece_a_proxima(self):
        self.como(self.carla)
        url = reverse("comercial:atividade_concluir", args=[self.ligar.pk])
        self.assertContains(self.client.get(url), "Concluir e marcar a próxima")
        resposta = self.client.post(url, {"resultado": "Falei com ela.", "depois": "proxima"})
        feita = Atividade.todas.get(pk=self.ligar.pk)
        self.assertIsNotNone(feita.feita_em)
        self.assertEqual(feita.resultado, "Falei com ela.")
        self.assertEqual(resposta.status_code, 302)
        self.assertIn(reverse("comercial:atividade_nova"), resposta.url)
        self.assertIn(f"negocio={self.negocio.pk}", resposta.url)
        proxima = self.client.get(resposta.url)
        self.assertContains(proxima, "Marcar a próxima")
        self.assertEqual(proxima.context["form"].initial["negocio"], self.negocio.pk)

    def test_so_concluir_volta_ao_negocio(self):
        self.como(self.carla)
        resposta = self.client.post(reverse("comercial:atividade_concluir", args=[self.ligar.pk]), {"depois": ""})
        self.assertRedirects(resposta, reverse("comercial:negocio", args=[self.negocio.pk]))

    def test_reabrir_e_excluir(self):
        self.como(self.carla)
        self.client.post(reverse("comercial:atividade_concluir", args=[self.ligar.pk]), {})
        self.client.post(reverse("comercial:atividade_acao", args=[self.ligar.pk]), {"acao": "reabrir"})
        self.assertIsNone(Atividade.todas.get(pk=self.ligar.pk).feita_em)
        self.client.post(reverse("comercial:atividade_acao", args=[self.ligar.pk]), {"acao": "excluir"})
        self.assertFalse(Atividade.todas.filter(pk=self.ligar.pk).exists())

    def test_editar_muda_o_dia(self):
        self.como(self.carla)
        amanha = timezone.localdate() + timedelta(days=1)
        self.client.post(
            reverse("comercial:atividade", args=[self.ligar.pk]),
            self.dados(tipo="ligacao", titulo="Ligar para a Joana", data=str(amanha), hora="09:00"),
        )
        self.assertEqual(timezone.localtime(Atividade.todas.get(pk=self.ligar.pk).inicio).date(), amanha)


class AgendaTests(BaseAtividades):
    def setUp(self):
        super().setUp()
        with usar_conta(self.aurora):
            self.ontem = self.criar("De ontem", self.carla, negocio=self.negocio, dias=-1)
            self.depois = self.criar("De depois de amanhã", self.carla, negocio=self.negocio, dias=2)
            self.feita = self.criar("Já feita", self.carla, negocio=self.negocio, dias=-3, feita=True)

    def test_lista_separa_hoje_atrasadas_e_proximas(self):
        self.como(self.carla)
        contexto = self.client.get(reverse("comercial:atividades")).context
        self.assertEqual([a.titulo for a in contexto["hoje"]], ["Ligar para a Joana"])
        self.assertEqual([a.titulo for a in contexto["atrasadas"]], ["De ontem"])
        self.assertEqual([a.titulo for a in contexto["proximas"]], ["De depois de amanhã"])
        self.assertTrue(self.ontem.atrasada)
        self.assertFalse(self.ligar.atrasada)

    def test_dia_mostra_o_dia_pedido(self):
        self.como(self.carla)
        ontem = timezone.localdate() - timedelta(days=1)
        resposta = self.client.get(reverse("comercial:atividades"), {"vista": "dia", "data": str(ontem)})
        self.assertEqual([a.titulo for a in resposta.context["do_dia"]], ["De ontem"])
        hoje = self.client.get(reverse("comercial:atividades"), {"vista": "dia", "data": "data-ruim"})
        self.assertEqual([a.titulo for a in hoje.context["do_dia"]], ["Ligar para a Joana"])

    def test_semana_poe_cada_atividade_no_dia_certo(self):
        self.como(self.carla)
        resposta = self.client.get(reverse("comercial:atividades"), {"vista": "semana"})
        dias = resposta.context["dias"]
        self.assertEqual(len(dias), 7)
        self.assertEqual(dias[0]["dia"].weekday(), 0)
        hoje = next(d for d in dias if d["hoje"])
        self.assertIn("Ligar para a Joana", [a.titulo for a in hoje["atividades"]])
        todas = [a.titulo for d in dias for a in d["atividades"]]
        self.assertEqual(len(todas), len(set(todas)))
        # Semana que vem não traz as desta.
        proxima = self.client.get(
            reverse("comercial:atividades"),
            {"vista": "semana", "data": str(timezone.localdate() + timedelta(days=14))},
        )
        self.assertEqual([a for d in proxima.context["dias"] for a in d["atividades"]], [])

    def test_feitas(self):
        self.como(self.carla)
        resposta = self.client.get(reverse("comercial:atividades"), {"vista": "feitas"})
        self.assertEqual([a.titulo for a in resposta.context["pagina"]], ["Já feita"])

    def test_atividade_perto_da_meia_noite_cai_no_dia_local(self):
        with usar_conta(self.aurora):
            tarde = self.criar("Quase meia-noite", self.carla, negocio=self.negocio, hora=23)
        self.como(self.carla)
        hoje = self.client.get(reverse("comercial:atividades"), {"vista": "dia"})
        self.assertIn("Quase meia-noite", [a.titulo for a in hoje.context["do_dia"]])
        self.assertFalse(tarde.atrasada)

    def test_relatorio_conta_as_feitas_do_periodo_por_pessoa(self):
        with usar_conta(self.aurora):
            self.criar("Reunião feita", self.carla, negocio=self.negocio, tipo="reuniao", feita=True)
            antiga = self.criar("Antiga", self.davi, tipo="visita", feita=True)
            Atividade.objects.filter(pk=antiga.pk).update(feita_em=timezone.now() - timedelta(days=40))
        self.como(self.bruno)
        resposta = self.client.get(reverse("comercial:atividades_relatorio"), {"dias": 7})
        linhas = {linha["pessoa"].email: linha for linha in resposta.context["linhas"]}
        carla = linhas["carla@aurora.test"]
        self.assertEqual(carla["total"], 2)
        self.assertEqual((carla["pendentes"], carla["atrasadas"]), (3, 1))
        self.assertEqual(linhas["davi@aurora.test"]["total"], 0)
        longo = self.client.get(reverse("comercial:atividades_relatorio"), {"dias": 90})
        self.assertEqual({l["pessoa"].email: l["total"] for l in longo.context["linhas"]}["davi@aurora.test"], 1)


class ProximaAtividadeTests(BaseAtividades):
    def test_negocio_sem_atividade_pendente_aparece_como_sem_proxima(self):
        with usar_conta(self.aurora):
            self.criar_negocio("Sem passo", self.acme, self.carla)
        self.como(self.carla)
        resposta = self.client.get(reverse("comercial:funil"))
        self.assertEqual(resposta.context["resumo"]["sem_proxima"], 1)
        self.assertContains(resposta, "sem próxima atividade", count=1)
        self.assertContains(self.client.get(reverse("inicio:inicio")), "Sem próxima atividade")

    def test_atividade_feita_nao_conta_como_proxima(self):
        self.como(self.carla)
        self.client.post(reverse("comercial:atividade_concluir", args=[self.ligar.pk]), {})
        self.assertEqual(self.client.get(reverse("comercial:funil")).context["resumo"]["sem_proxima"], 1)
        self.assertContains(self.client.get(reverse("comercial:negocio", args=[self.negocio.pk])), "Sem próxima atividade.")

    def test_a_proxima_e_a_pendente_mais_antiga(self):
        with usar_conta(self.aurora):
            self.criar("Mais antiga", self.carla, negocio=self.negocio, dias=-2)
            self.assertEqual(agenda.proxima_por_negocio([self.negocio.pk])[self.negocio.pk].titulo, "Mais antiga")


class ExigenciaTests(BaseAtividades):
    """A etapa pode pedir uma atividade feita antes de deixar o negócio avançar."""

    def setUp(self):
        super().setUp()
        Etapa.todas.filter(pk=self.etapas[2].pk).update(atividades_exigidas=["reuniao"])  # Diagnóstico
        Negocio.todas.filter(pk=self.negocio.pk).update(
            etapa=self.etapas[2], pessoa=self.joana, valor=Decimal("9000")
        )

    def mover(self, etapa):
        return self.client.post(
            reverse("comercial:negocio_mover", args=[self.negocio.pk]),
            {"etapa": self.etapas[etapa].pk},
            headers={"X-Requested-With": "fetch"},
        )

    def test_sem_a_reuniao_feita_o_negocio_nao_sai_do_diagnostico(self):
        self.como(self.carla)
        resposta = self.mover(3)
        self.assertEqual(resposta.status_code, 409)
        self.assertIn("Reunião feita", resposta.json()["erro"])
        self.assertEqual(self.reler(self.negocio).etapa_id, self.etapas[2].pk)
        pagina = self.client.get(reverse("comercial:negocio", args=[self.negocio.pk]))
        self.assertContains(pagina, "Reunião feita")

    def test_reuniao_marcada_mas_nao_feita_nao_vale(self):
        with usar_conta(self.aurora):
            self.criar("Reunião marcada", self.carla, negocio=self.negocio, tipo="reuniao", dias=1)
        self.como(self.carla)
        self.assertEqual(self.mover(3).status_code, 409)

    def test_reuniao_de_outro_negocio_nao_vale(self):
        with usar_conta(self.aurora):
            outro = self.criar_negocio("Outro", self.acme, self.carla)
            self.criar("Reunião do outro", self.carla, negocio=outro, tipo="reuniao", feita=True)
        self.como(self.carla)
        self.assertEqual(self.mover(3).status_code, 409)

    def test_com_a_reuniao_feita_avanca(self):
        with usar_conta(self.aurora):
            reuniao = self.criar("Diagnóstico", self.carla, negocio=self.negocio, tipo="reuniao", dias=1)
        self.como(self.carla)
        self.client.post(reverse("comercial:atividade_concluir", args=[reuniao.pk]), {"resultado": "Feito"})
        self.assertEqual(self.mover(3).status_code, 200)
        self.assertEqual(self.reler(self.negocio).etapa_id, self.etapas[3].pk)

    def test_voltar_de_etapa_nao_pede_atividade(self):
        self.como(self.carla)
        self.assertEqual(self.mover(1).status_code, 200)

    def test_ganhar_tambem_pede_a_atividade(self):
        self.como(self.carla)
        self.client.post(reverse("comercial:negocio_acao", args=[self.negocio.pk]), {"acao": "ganhar"})
        self.assertEqual(self.reler(self.negocio).situacao, S.ABERTO)

    def test_administrador_configura_a_exigencia_e_tipo_invalido_e_recusado(self):
        self.como(self.ana)
        url = reverse("comercial:config_etapa", args=[self.etapas[0].pk])
        self.client.post(url, {"nome": "Novo", "probabilidade": 10, "atividades_exigidas": ["ligacao", "visita"]})
        self.assertEqual(self.reler(self.etapas[0]).atividades_exigidas, ["ligacao", "visita"])
        resposta = self.client.post(url, {"nome": "Novo", "probabilidade": 10, "atividades_exigidas": ["inventada"]})
        self.assertEqual(resposta.status_code, 200)
        self.assertEqual(self.reler(self.etapas[0]).atividades_exigidas, ["ligacao", "visita"])

    def test_conta_nova_pede_reuniao_no_diagnostico(self):
        nova = Conta.objects.create(nome="Cometa", identificador="cometa")
        exigem = list(Etapa.todas.filter(conta=nova).exclude(atividades_exigidas=[]).values_list("nome", "atividades_exigidas"))
        self.assertEqual(exigem, [("Diagnóstico", ["reuniao"])])


class ResumoDiarioTests(BaseAtividades):
    def test_cada_pessoa_recebe_o_dela_e_so_da_propria_conta(self):
        with usar_conta(self.aurora):
            self.criar("Atrasada da Carla", self.carla, negocio=self.negocio, dias=-2)
            self.criar_negocio("Parado sem passo", self.acme, self.davi)
        call_command("resumo_diario", verbosity=0, stdout=open("/dev/null", "w"))
        por_email = {m.to[0]: m.body for m in mail.outbox}
        self.assertEqual(set(por_email), {"carla@aurora.test", "davi@aurora.test", "elisa@boreal.test"})
        carla = por_email["carla@aurora.test"]
        self.assertIn("Ligar para a Joana", carla)
        self.assertIn("Atrasada da Carla", carla)
        self.assertNotIn("Boreal", carla)
        self.assertNotIn("Parado sem passo", carla)
        self.assertIn("Parado sem passo", por_email["davi@aurora.test"])
        self.assertIn("Ligação da Boreal", por_email["elisa@boreal.test"])
        self.assertNotIn("Joana", por_email["elisa@boreal.test"])

    def test_nao_manda_duas_vezes_no_mesmo_dia_nem_para_conta_suspensa(self):
        Conta.objects.filter(pk=self.boreal.pk).update(situacao="suspensa")
        call_command("resumo_diario", verbosity=0, stdout=open("/dev/null", "w"))
        self.assertEqual([m.to[0] for m in mail.outbox], ["carla@aurora.test"])
        call_command("resumo_diario", verbosity=0, stdout=open("/dev/null", "w"))
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(ResumoDiario.todas.count(), 1)
        call_command("resumo_diario", "--de-novo", verbosity=0, stdout=open("/dev/null", "w"))
        self.assertEqual(len(mail.outbox), 2)


class TelasTests(BaseAtividades):
    def test_telas_abrem_sem_estilo_nem_script_inline(self):
        self.como(self.ana)
        urls = [reverse("comercial:atividades") + f"?vista={v}&quem=todos" for v in ("lista", "dia", "semana", "feitas")]
        urls += [
            reverse("comercial:atividade_nova"), reverse("comercial:atividade", args=[self.ligar.pk]),
            reverse("comercial:atividade_concluir", args=[self.ligar.pk]), reverse("comercial:atividades_relatorio"),
            reverse("comercial:negocio", args=[self.negocio.pk]), reverse("comercial:empresa", args=[self.acme.pk]),
            reverse("comercial:funil"), reverse("inicio:inicio"), reverse("comercial:config_etapa", args=[self.etapas[2].pk]),
        ]
        for url in urls:
            resposta = self.client.get(url)
            self.assertEqual(resposta.status_code, 200, url)
            html = resposta.content.decode()
            self.assertNotIn(" style=", html, url)
            self.assertNotRegex(html, r'<script(?![^>]*\b(src=|type="application/json"))', url)
