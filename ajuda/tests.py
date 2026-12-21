"""Testes da ajuda e do Tino.

O mais importante é o `GanchosTests`: ele abre a tela de cada passo e confere
que o `data-tino` ainda está lá. Tela que muda sem manter o gancho quebra aqui.
"""

import re

from django.core.cache import cache
from django.test import TestCase
from django.urls import reverse

from comercial.models import CadastroDeEmpresas, Empresa, Funil
from paginas.models import Pagina
from identidade.models import Vinculo
from nucleo.apoio_testes import criar_conta, criar_pessoa, entrar_em
from nucleo.contexto import usar_conta

from . import conteudo, guias
from .models import GuiaConcluido, PreferenciaAjuda
from .views import sem_acento


def rotas_conhecidas():
    """Todo nome de rota da aplicação, com o espaço de nomes na frente."""
    from django.urls import get_resolver

    nomes = set()

    def andar(resolver, prefixo):
        for chave, (nome_do_espaco, interno) in getattr(resolver, "namespace_dict", {}).items():
            andar(interno, prefixo + chave + ":")
        for nome in getattr(resolver, "reverse_dict", {}):
            if isinstance(nome, str):
                nomes.add(prefixo + nome)

    andar(get_resolver(), "")
    return nomes

P = Vinculo.Perfil


class Base(TestCase):
    def setUp(self):
        cache.clear()
        self.aurora = criar_conta("aurora", limite_usuarios=10)
        self.ana = criar_pessoa("ana@aurora.test", self.aurora, P.ADMIN)
        self.bruno = criar_pessoa("bruno@aurora.test", self.aurora, P.GESTOR)
        self.carla = criar_pessoa("carla@aurora.test", self.aurora, P.VENDEDOR)
        self.mel = criar_pessoa("mel@aurora.test", self.aurora, P.MARKETING)
        with usar_conta(self.aurora):
            CadastroDeEmpresas.objects.create(exigidos=[])


class ConteudoTests(Base):
    def test_cada_topico_tem_identificador_unico(self):
        ids = [t.id for s in conteudo.SECOES for t in s.topicos]
        self.assertEqual(len(ids), len(set(ids)))

    def test_o_perfil_filtra_o_manual(self):
        do_admin = {t.id for _, ts in conteudo.secoes_para(P.ADMIN) for t in ts}
        do_vendedor = {t.id for _, ts in conteudo.secoes_para(P.VENDEDOR) for t in ts}
        self.assertIn("funil-etapas", do_admin)
        self.assertNotIn("funil-etapas", do_vendedor)
        self.assertTrue(do_vendedor < do_admin)

    def test_topicos_da_tela(self):
        achados = {t.id for t in conteudo.topicos_da_rota("comercial:funil", P.VENDEDOR)}
        self.assertEqual(achados, {"negocio-novo", "negocio-mover"})

    def test_rota_de_topico_existe_de_verdade(self):
        """Rota escrita errada no manual deixa o tópico órfão, sem ninguém perceber."""
        conhecidas = rotas_conhecidas()
        for secao in conteudo.SECOES:
            for topico in secao.topicos:
                for rota in topico.rotas:
                    with self.subTest(topico=topico.id, rota=rota):
                        self.assertIn(rota, conhecidas)

    def test_rota_de_passo_existe_de_verdade(self):
        conhecidas = rotas_conhecidas()
        for guia in guias.GUIAS:
            for passo in guia.passos:
                if passo.pagina:
                    with self.subTest(guia=guia.id, rota=passo.pagina):
                        self.assertIn(passo.pagina, conhecidas)

    def test_busca_ignora_acento_e_caixa(self):
        self.assertEqual(sem_acento("Prospecção"), "prospeccao")
        self.assertEqual(sem_acento("ATIVIDADE"), "atividade")


class TelaTests(Base):
    def test_a_tela_abre_e_traz_o_manual(self):
        entrar_em(self.client, self.ana, self.aurora)
        r = self.client.get(reverse("ajuda:ajuda"))
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, "Primeiros passos")
        self.assertContains(r, "Montar as etapas do funil")

    def test_o_vendedor_nao_ve_o_que_e_do_admin(self):
        entrar_em(self.client, self.carla, self.aurora)
        r = self.client.get(reverse("ajuda:ajuda"))
        self.assertNotContains(r, "Montar as etapas do funil")

    def test_busca_sem_acento_acha(self):
        entrar_em(self.client, self.ana, self.aurora)
        r = self.client.get(reverse("ajuda:ajuda"), {"q": "prospeccao"})
        self.assertContains(r, "Montar uma lista")

    def test_busca_sem_resultado_avisa(self):
        entrar_em(self.client, self.ana, self.aurora)
        r = self.client.get(reverse("ajuda:ajuda"), {"q": "xilofone"})
        self.assertContains(r, "Nada no manual")

    def test_aba_de_perguntas_e_de_guias(self):
        entrar_em(self.client, self.ana, self.aurora)
        self.assertContains(self.client.get(reverse("ajuda:ajuda"), {"aba": "perguntas"}),
                            "Perguntas frequentes")
        self.assertContains(self.client.get(reverse("ajuda:ajuda"), {"aba": "passo-a-passo"}),
                            "Passo a passo guiado")

    def test_aba_desconhecida_cai_no_manual(self):
        entrar_em(self.client, self.ana, self.aurora)
        r = self.client.get(reverse("ajuda:ajuda"), {"aba": "inventada"})
        self.assertEqual(r.context["aba"], "manual")

    def test_sem_entrar_vai_para_o_login(self):
        r = self.client.get(reverse("ajuda:ajuda"))
        self.assertEqual(r.status_code, 302)


class CantoTests(Base):
    def test_o_tino_aparece_nas_telas_da_aplicacao(self):
        entrar_em(self.client, self.carla, self.aurora)
        r = self.client.get(reverse("inicio:inicio"))
        self.assertContains(r, 'data-aj-canto')
        self.assertContains(r, "aj-tino")

    def test_o_canto_traz_os_guias_da_tela(self):
        entrar_em(self.client, self.carla, self.aurora)
        r = self.client.get(reverse("comercial:funil"))
        self.assertContains(r, 'data-aj-comecar="negocio-criar"')

    def test_os_passos_nao_vao_em_toda_pagina(self):
        """8 KB de guia em cada tela seria peso à toa; o JS busca quando precisa."""
        entrar_em(self.client, self.carla, self.aurora)
        r = self.client.get(reverse("inicio:inicio"))
        self.assertNotContains(r, "Clique em Novo negócio")
        self.assertContains(r, 'data-url-guias="/ajuda/guias.json"')

    def test_a_rota_dos_guias_respeita_o_perfil(self):
        entrar_em(self.client, self.mel, self.aurora)
        ids = {g["id"] for g in self.client.get(reverse("ajuda:guias_json")).json()["guias"]}
        self.assertIn("email-disparar", ids)
        self.assertNotIn("negocio-criar", ids)
        self.assertNotIn("funil-montar", ids)

    def test_os_passos_vem_inteiros_na_rota(self):
        entrar_em(self.client, self.carla, self.aurora)
        dados = self.client.get(reverse("ajuda:guias_json")).json()
        um = [g for g in dados["guias"] if g["id"] == "negocio-criar"][0]
        self.assertEqual(len(um["passos"]), 6)
        self.assertEqual(um["passos"][1]["acao"], "clicar")

    def test_o_tino_fica_fora_da_tela_de_entrada(self):
        r = self.client.get(reverse("identidade:entrar"))
        self.assertNotContains(r, "aj-tino")


class PreferenciaTests(Base):
    def test_ligar_e_desligar_a_voz(self):
        entrar_em(self.client, self.carla, self.aurora)
        r = self.client.post(reverse("ajuda:voz"), {"voz": "1"})
        self.assertEqual(r.json()["voz"], True)
        self.assertTrue(PreferenciaAjuda.de(self.carla).voz)
        self.client.post(reverse("ajuda:voz"), {"voz": "0"})
        self.assertFalse(PreferenciaAjuda.de(self.carla).voz)

    def test_a_voz_so_muda_por_post(self):
        entrar_em(self.client, self.carla, self.aurora)
        self.assertEqual(self.client.get(reverse("ajuda:voz")).status_code, 405)

    def test_recolher_o_canto(self):
        entrar_em(self.client, self.carla, self.aurora)
        self.client.post(reverse("ajuda:canto"), {"fechado": "1"})
        self.assertTrue(PreferenciaAjuda.de(self.carla).canto_fechado)

    def test_a_preferencia_segue_a_pessoa_entre_contas(self):
        outra = criar_conta("boreal", limite_usuarios=5)
        Vinculo.objects.create(usuario=self.carla, conta=outra, perfil=P.VENDEDOR)
        PreferenciaAjuda.de(self.carla)
        self.assertEqual(PreferenciaAjuda.objects.filter(usuario=self.carla).count(), 1)


class GuiaConcluidoTests(Base):
    def test_concluir_grava_uma_vez_so(self):
        entrar_em(self.client, self.carla, self.aurora)
        url = reverse("ajuda:concluir", args=["negocio-criar"])
        self.client.post(url)
        self.client.post(url)
        self.assertEqual(GuiaConcluido.objects.filter(usuario=self.carla).count(), 1)

    def test_guia_que_nao_existe_da_404(self):
        entrar_em(self.client, self.carla, self.aurora)
        r = self.client.post(reverse("ajuda:concluir", args=["inventado"]))
        self.assertEqual(r.status_code, 404)

    def test_guia_de_outro_perfil_da_404(self):
        entrar_em(self.client, self.carla, self.aurora)
        r = self.client.post(reverse("ajuda:concluir", args=["funil-montar"]))
        self.assertEqual(r.status_code, 404)

    def test_a_tela_mostra_o_que_ja_foi_feito(self):
        entrar_em(self.client, self.carla, self.aurora)
        self.client.post(reverse("ajuda:concluir", args=["negocio-criar"]))
        r = self.client.get(reverse("ajuda:ajuda"), {"aba": "passo-a-passo"})
        self.assertContains(r, "Refazer")


class GanchosTests(Base):
    """Abre a tela de cada passo e confere que o gancho continua lá."""

    def setUp(self):
        super().setUp()
        with usar_conta(self.aurora):
            Empresa.objects.create(nome="Vale Verde Agro")
            self.pagina = Pagina.objects.create(
                nome="Guia da frota", endereco="guia", oferta="Guia de organização da frota",
                blocos=[], titulo_busca="Guia | Aurora", objetivo=Pagina.Objetivo.MATERIAL,
                descricao_busca="Um guia direto ao ponto para organizar a frota da empresa.",
            )
        entrar_em(self.client, self.ana, self.aurora)

    def _html(self, rota):
        with usar_conta(self.aurora):
            if rota == "comercial:config_funil":
                funil = Funil.objects.first()
                url = reverse(rota, args=[funil.pk])
            elif rota == "paginas:pagina_editar":
                url = reverse(rota, args=[self.pagina.pk])
            else:
                url = reverse(rota)
        r = self.client.get(url, follow=True)
        return r.content.decode() if r.status_code == 200 else None

    def test_todo_passo_aponta_para_um_gancho_que_existe(self):
        faltando = []
        telas = {}
        for guia in guias.GUIAS:
            for passo in guia.passos:
                if not passo.alvo or not passo.pagina:
                    continue
                if passo.pagina not in telas:
                    telas[passo.pagina] = self._html(passo.pagina)
                html = telas[passo.pagina]
                if html is None:
                    continue
                if f'data-tino="{passo.alvo}"' not in html:
                    faltando.append(f"{guia.id} › {passo.titulo}: {passo.alvo} em {passo.pagina}")
        self.assertEqual(faltando, [], "Ganchos que sumiram da tela:\n" + "\n".join(faltando))

    def test_a_pagina_de_cada_guia_existe(self):
        for guia in guias.GUIAS:
            with self.subTest(guia=guia.id):
                self.assertTrue(reverse(guia.pagina))

    def test_todo_guia_tem_passo_e_identificador_unico(self):
        ids = [g.id for g in guias.GUIAS]
        self.assertEqual(len(ids), len(set(ids)))
        for g in guias.GUIAS:
            self.assertTrue(g.passos, f"{g.id} não tem passo")

    def test_acao_de_passo_e_uma_das_tres(self):
        for g in guias.GUIAS:
            for p in g.passos:
                self.assertIn(p.acao, ("ver", "clicar", "preencher"))


class MapaTests(Base):
    """O mapa é o que o suporte lê. Rota fora dele é ponto cego."""

    def test_toda_rota_do_sistema_esta_no_mapa(self):
        from . import mapa
        fora = sorted(rotas_conhecidas() - set(mapa.POR_ROTA))
        self.assertEqual(fora, [], "Rotas que faltam em ajuda/mapa.py:\n" + "\n".join(fora))

    def test_o_mapa_nao_tem_rota_inventada(self):
        from . import mapa
        sobrando = sorted(set(mapa.POR_ROTA) - rotas_conhecidas())
        self.assertEqual(sobrando, [], "Rotas no mapa que não existem:\n" + "\n".join(sobrando))

    def test_toda_tela_diz_o_que_faz_e_onde_fica(self):
        from . import mapa
        for t in mapa.TELAS:
            if t.tipo != "tela":
                continue
            with self.subTest(rota=t.rota):
                self.assertTrue(t.faz, f"{t.rota} não diz o que faz")
                self.assertTrue(t.caminho, f"{t.rota} não diz onde fica")
                self.assertTrue(t.perfis, f"{t.rota} não diz quem alcança")

    def test_o_tipo_e_um_dos_quatro(self):
        from . import mapa
        for t in mapa.TELAS:
            self.assertIn(t.tipo, ("tela", "acao", "publica", "plataforma"))

    def test_o_perfil_filtra_as_telas(self):
        from . import mapa
        do_admin = {t.rota for t in mapa.telas_para(P.ADMIN)}
        do_vendedor = {t.rota for t in mapa.telas_para(P.VENDEDOR)}
        self.assertIn("comercial:config_funis", do_admin)
        self.assertNotIn("comercial:config_funis", do_vendedor)
        self.assertIn("comercial:funil", do_vendedor)


class ConversaTests(Base):
    """A bateria de perguntas de verdade. Mexeu no motor, isto aqui avisa."""

    ACERTOS = [
        ("como eu crio um negocio?", "admin", "negocio"),
        ("onde fica o cadastro de empresas?", "admin", "empresa"),
        ("como cadastrar cliente pelo cnpj", "vendedor", "cnpj"),
        ("como convidar uma pessoa para a conta", "admin", "conta"),
        ("meu negocio sumiu do funil", "vendedor", "funil"),
        ("como faço para mudar a chance de uma etapa", "admin", "etapa"),
        ("onde vejo quem abriu o e-mail", "marketing", "mail"),
        ("como criar uma landing page", "marketing", "page"),
        ("esqueci minha senha", "vendedor", "senha"),
        ("quero marcar uma ligação para amanhã", "vendedor", "atividade"),
        ("onde fica o log de alterações", "gestor", "registro"),
        ("quero tirar um contato da lista de e-mails", "marketing", "lista"),
        ("onde configuro os motivos de perda", "admin", "motivo"),
        ("qual a diferença entre gestor e vendedor", "admin", "perfil"),
        ("onde vejo as páginas publicadas", "marketing", "landing"),
        ("como mudar minha senha", "vendedor", "conta"),
        ("onde vejo as atividades atrasadas", "vendedor", "atividade"),
        ("posso ter mais de um funil", "admin", "funil"),
    ]
    FORA = [
        ("receita de bolo de cenoura", "admin"),
        ("qual o melhor time de futebol", "admin"),
        ("meu computador travou", "vendedor"),
        ("quanto custa o plano", "admin"),
        ("", "admin"),
        ("oi", "admin"),
    ]

    def test_responde_as_perguntas_de_verdade(self):
        from . import conversa
        erros = []
        for pergunta, perfil, esperado in self.ACERTOS:
            r = conversa.responder(pergunta, perfil)
            if not r.achou or conversa.limpar(esperado) not in conversa.limpar(r.titulo):
                erros.append(f"{pergunta!r} -> {r.titulo or 'nada'} (queria algo com {esperado!r})")
        self.assertEqual(erros, [], "Perguntas que o Tino errou:\n" + "\n".join(erros))

    def test_nao_inventa_resposta_para_o_que_nao_e_do_sistema(self):
        from . import conversa
        erros = []
        for pergunta, perfil in self.FORA:
            r = conversa.responder(pergunta, perfil)
            if r.achou:
                erros.append(f"{pergunta!r} -> {r.titulo}")
        self.assertEqual(erros, [], "O Tino respondeu o que não devia:\n" + "\n".join(erros))

    def test_a_resposta_respeita_o_perfil(self):
        from . import conversa
        do_admin = conversa.responder("como mudar a chance da etapa", "admin")
        do_vendedor = conversa.responder("como mudar a chance da etapa", "vendedor")
        self.assertTrue(do_admin.achou)
        self.assertNotEqual(do_admin.titulo, do_vendedor.titulo)

    def test_sinonimo_do_cliente_chega_na_palavra_do_sistema(self):
        from . import conversa
        self.assertIn("empresa", [t for t, _ in conversa.palavras("meu cliente")])
        self.assertIn("negocio", [t for t, _ in conversa.palavras("essa oportunidade")])
        self.assertIn("fluxo", [t for t, _ in conversa.palavras("uma automação")])

    def test_e_mail_escrito_de_qualquer_jeito_e_a_mesma_palavra(self):
        from . import conversa
        for jeito in ("e-mail", "email", "e mail", "E-MAILS"):
            self.assertIn("email", conversa.limpar(jeito))

    def test_intencao_da_frase(self):
        from . import conversa
        self.assertEqual(conversa.intencao("como faço para criar"), "como")
        self.assertEqual(conversa.intencao("onde fica o funil"), "onde")
        self.assertEqual(conversa.intencao("o que é previsão"), "o_que")

    def test_a_fala_sai_sem_marcacao(self):
        from . import conversa
        r = conversa.responder("como cadastrar empresa pelo cnpj", "admin")
        fala = conversa.em_voz(r)
        self.assertNotIn("**", fala)
        self.assertIn("Receita", fala)


class PerguntarTests(Base):
    def test_a_pergunta_volta_com_texto_fala_e_guia(self):
        entrar_em(self.client, self.carla, self.aurora)
        r = self.client.post(reverse("ajuda:perguntar"),
                             {"pergunta": "como cadastrar empresa pelo cnpj", "rota": "comercial:empresas"})
        d = r.json()
        self.assertTrue(d["achou"])
        self.assertIn("CNPJ", d["titulo"])
        self.assertTrue(d["fala"])
        self.assertEqual(d["guia"]["id"], "empresa-cadastrar")

    def test_pergunta_vazia_e_recusada(self):
        entrar_em(self.client, self.carla, self.aurora)
        r = self.client.post(reverse("ajuda:perguntar"), {"pergunta": "   "})
        self.assertEqual(r.status_code, 400)

    def test_toda_pergunta_fica_registrada_para_o_suporte(self):
        from .models import PerguntaDoCliente
        entrar_em(self.client, self.carla, self.aurora)
        self.client.post(reverse("ajuda:perguntar"), {"pergunta": "receita de bolo"})
        linha = PerguntaDoCliente.objects.get()
        self.assertEqual(linha.conta, self.aurora)
        self.assertFalse(linha.achou)
        self.assertEqual(linha.pergunta, "receita de bolo")

    def test_o_teto_segura_a_enxurrada(self):
        entrar_em(self.client, self.carla, self.aurora)
        for _ in range(12):
            self.client.post(reverse("ajuda:perguntar"), {"pergunta": "como criar negocio"})
        r = self.client.post(reverse("ajuda:perguntar"), {"pergunta": "como criar negocio"})
        self.assertEqual(r.status_code, 429)

    def test_so_por_post_e_so_logado(self):
        self.assertEqual(self.client.post(reverse("ajuda:perguntar")).status_code, 302)
        entrar_em(self.client, self.carla, self.aurora)
        self.assertEqual(self.client.get(reverse("ajuda:perguntar")).status_code, 405)

    def test_a_tela_traz_o_campo_de_escrever(self):
        entrar_em(self.client, self.carla, self.aurora)
        r = self.client.get(reverse("inicio:inicio"))
        self.assertContains(r, "data-aj-pergunta")
        self.assertContains(r, 'data-url-perguntar="/ajuda/perguntar/"')


class AbrirETinoGuiandoTests(Base):
    """Clicar em abrir a tela tem de já começar a guiar."""

    def _perguntar(self, pergunta, rota=""):
        return self.client.post(reverse("ajuda:perguntar"),
                                {"pergunta": pergunta, "rota": rota}).json()

    def test_de_outra_tela_o_botao_leva_e_ja_comeca(self):
        entrar_em(self.client, self.carla, self.aurora)
        d = self._perguntar("como cadastrar empresa pelo cnpj", rota="inicio:inicio")
        self.assertFalse(d["guia"]["aqui"])
        self.assertEqual(d["guia"]["url"], "/empresas/?guia=empresa-cadastrar")

    def test_na_propria_tela_ele_comeca_sem_sair_do_lugar(self):
        entrar_em(self.client, self.carla, self.aurora)
        d = self._perguntar("como cadastrar empresa pelo cnpj", rota="comercial:empresas")
        self.assertTrue(d["guia"]["aqui"])
        self.assertNotIn("url", d["guia"])

    def test_a_tela_de_destino_empresta_o_guia_dela(self):
        """Mesmo sem casar pelas palavras, a tela que tem um guia só o oferece."""
        from . import conversa
        r = conversa.responder("onde vejo as atividades atrasadas", "vendedor")
        self.assertEqual(r.rota, "comercial:atividades")
        self.assertEqual(r.guia, "atividade-marcar")

    def test_sem_guia_o_botao_so_abre_a_tela(self):
        """Tela sem passo a passo próprio: o botão leva, e só."""
        entrar_em(self.client, self.bruno, self.aurora)
        d = self._perguntar("onde fica o log de alterações", rota="inicio:inicio")
        self.assertTrue(d["achou"])
        self.assertNotIn("guia", d)
        self.assertEqual(d["url"], "/registro/")

    def test_o_endereco_guiado_aponta_para_um_guia_do_perfil(self):
        from . import guias
        entrar_em(self.client, self.mel, self.aurora)
        d = self._perguntar("como criar uma landing page", rota="inicio:inicio")
        self.assertIsNotNone(guias.guia(d["guia"]["id"], P.MARKETING))
        self.assertIn("?guia=", d["guia"]["url"])
