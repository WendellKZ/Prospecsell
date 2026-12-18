import io
import json
import urllib.error
import urllib.parse
from datetime import timedelta
from unittest import mock

from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.test import SimpleTestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from comercial import cnpj as regras_cnpj
from comercial.models import Empresa, Negocio, Pessoa
from comercial.tests import Base
from identidade.servicos import RegraQuebrada, exportar
from marketing.models import Contato
from nucleo import cofre
from nucleo.contexto import SemConta, usar_conta
from nucleo.models import Registro

from . import servicos, speedio
from .models import Conexao, Consulta, Ficha, Lote

S = Consulta.Situacao


def cnpj(n):
    """Um CNPJ válido a partir de um número, para os testes."""
    base = f"{n:08d}0001"
    primeiro = regras_cnpj._digito(base)
    return base + primeiro + regras_cnpj._digito(base + primeiro)


def empresa_da_speedio(numero, nome="ACME INDUSTRIA LTDA", **trocas):
    """Uma resposta no formato que a documentação da Speedio descreve."""
    dados = {
        "cnpj": numero,
        "name": nome,
        "fantasyName": "Acme",
        "foundedAt": "2010-05-15T00:00:00.000Z",
        "juridicalNature": "Sociedade Empresária Limitada",
        "area": "Indústria",
        "revenue": {"cnpjRevenue": "De 1 a 5 milhões", "companyRevenue": "De 5 a 10 milhões"},
        "address": {"cep": "09500-000", "neighborhood": "Centro", "city": "São Caetano do Sul", "state": "sp", "country": "Brasil"},
        "cnaes": {"primary": "Fabricação de peças", "primaryId": "2599-3/99", "secondary": "", "secondaryId": []},
        "cnpjsGroup": [numero],
        "totalCnpjs": 3,
        "additionalData": [
            {"full_qsa": [{"dt_society_entrance": "2010-05-15", "name": "MARIA SOCIA", "position": "Sócia-administradora"}]},
            {"pgfn_debts": {"data": [{"dividas_totais": {"valor": "R$ 12.000,00"}}]}},
        ],
        "additionalContactData": {
            "emails": [{"email": "Contato@Acme.test", "score": "80", "origins": [], "flags": []}],
            "address": [],
            "phones": [
                {"phone": "(11) 4000-1000", "score": "40", "origins": [], "flags": []},
                {"phone": "(11) 4000-2000", "score": "90", "origins": [], "flags": []},
            ],
        },
        "administrationData": {
            "decision_makers": [
                {"name": "Paulo Diretor", "position": "Diretor Comercial", "level": "Diretoria", "department": "Vendas",
                 "mchecker_email": "Paulo@Acme.test", "lkd_url": "https://www.linkedin.com/in/paulo", "summary": "", "location": "", "company_name": "Acme"},
                {"name": "Rita Sem Email", "position": "Compras", "level": "", "department": "", "mchecker_email": "", "lkd_url": "javascript:alert(1)"},
            ]
        },
    }
    dados.update(trocas)
    return dados


class SpeedioDeMentira:
    """Faz o papel da API: confere o token, gira o par de tokens e responde como a documentação."""

    def __init__(self):
        self.token, self.renovacao, self.giro = "tok-1", "ren-1", 1
        self.empresas = {}  # cnpj -> dados
        self.listas = []  # [{"id", "name"}]
        self.da_lista = {}  # lista_id -> [dados com "id"]
        self.pedidos = []
        self.quebrar = None  # código de erro para toda chamada de dados
        self.por_pagina = 2

    def _erro(self, pedido, codigo, corpo=None):
        raise urllib.error.HTTPError(pedido.full_url, codigo, "erro", {}, io.BytesIO(json.dumps(corpo or {}).encode()))

    def __call__(self, pedido):
        url = urllib.parse.urlsplit(pedido.full_url)
        consulta = dict(urllib.parse.parse_qsl(url.query))
        caminho = url.path.removeprefix("/api")
        self.pedidos.append((pedido.get_method(), caminho, consulta, pedido.get_header("Authorization")))
        assert url.netloc == "api.speedio.com.br", url.netloc
        if caminho == "/v3/auth/refresh_integration_token":
            if json.loads(pedido.data)["refresh_token"] != self.renovacao:
                self._erro(pedido, 401, {"error": 401, "message": "refresh inválido"})
            self.giro += 1
            self.token, self.renovacao = f"tok-{self.giro}", f"ren-{self.giro}"  # o antigo deixa de valer
            return 200, json.dumps({"token": self.token, "refresh_token": self.renovacao}).encode()
        if pedido.get_header("Authorization") != f"Bearer {self.token}":
            self._erro(pedido, 401, {"error": 401, "message": "Usuário não autenticado"})
        if self.quebrar:
            self._erro(pedido, self.quebrar, {"error": "fora", "details": "Tente mais tarde"})
        if caminho == "/v4/companies/find_by_cnpj":
            if consulta.get("cnpj") not in self.empresas:
                self._erro(pedido, 404, {"error": "not found", "details": "Empresa não encontrada", "code": 404})
            return 200, json.dumps([self.empresas[consulta["cnpj"]]]).encode()
        if caminho == "/v4/info_sets":
            return 200, json.dumps(self.listas if int(consulta.get("page", 1)) == 1 else []).encode()
        partes = caminho.split("/")  # ['', 'v4', 'info_sets', id, 'companies', (empresa)]
        lista = urllib.parse.unquote(partes[3])
        if lista not in self.da_lista:
            self._erro(pedido, 404, {"error": "nf", "details": "InfoSet não encontrado"})
        if len(partes) == 5:
            pagina = int(consulta.get("page", 1))
            fatia = self.da_lista[lista][(pagina - 1) * self.por_pagina : pagina * self.por_pagina]
            resumo = [{"id": e["id"], "name": e["name"], "number_cnpj": regras_cnpj.formatar(e["cnpj"])} for e in fatia]
            return 200, json.dumps({"total": len(self.da_lista[lista]), "name": "Minha lista", "companies": resumo}).encode()
        achada = next((e for e in self.da_lista[lista] if e["id"] == urllib.parse.unquote(partes[5])), None)
        if achada is None:
            self._erro(pedido, 404, {"error": 404, "message": "Empresa não encontrada"})
        return 200, json.dumps(achada).encode()

    def chamadas(self, trecho):
        return [p for p in self.pedidos if trecho in p[1]]


CHAVE = override_settings(SECRET_KEY="chave-de-teste-comprida-e-so-dos-testes", PS_CHAVE_INSEGURA=False)


@CHAVE
class BaseSpeedio(Base):
    def setUp(self):
        super().setUp()
        self.api = SpeedioDeMentira()
        troca = mock.patch.object(speedio, "_abrir", self.api)
        troca.start()
        self.addCleanup(troca.stop)
        self.c1, self.c2, self.c3 = cnpj(11222333), cnpj(22333444), cnpj(33444555)
        self.api.empresas[self.c1] = empresa_da_speedio(self.c1)
        with usar_conta(self.aurora):
            self.acme.cnpj = self.c1
            self.acme.save()

    def ligar(self, conta=None, por=None, **opcoes):
        with usar_conta(conta or self.aurora):
            certo, frase = servicos.conectar("tok-1", "ren-1", por or self.ana)
            self.assertTrue(certo, frase)
            if opcoes:
                Conexao.objects.update(**opcoes)
            return servicos.conexao()


@CHAVE
class CofreTests(SimpleTestCase):
    def test_chave_de_desenvolvimento_nao_guarda_segredo(self):
        with override_settings(PS_CHAVE_INSEGURA=True):
            with self.assertRaises(cofre.SemChave):
                cofre.cifrar("segredo")
            self.assertEqual(cofre.cifrar(""), "")

    def test_cifra_e_abre(self):
        cifrado = cofre.cifrar("segredo-da-speedio")
        self.assertNotIn("segredo", cifrado)
        self.assertEqual(cofre.abrir(cifrado), "segredo-da-speedio")
        self.assertEqual((cofre.cifrar(""), cofre.abrir("")), ("", ""))

    def test_outra_chave_nao_abre_e_a_antiga_em_reserva_abre(self):
        cifrado = cofre.cifrar("segredo")
        with override_settings(SECRET_KEY="outra-chave-bem-diferente"):
            with self.assertRaises(cofre.SegredoIlegivel):
                cofre.abrir(cifrado)
        with override_settings(SECRET_KEY="nova", SECRET_KEY_FALLBACKS=["chave-de-teste-comprida-e-so-dos-testes"]):
            self.assertEqual(cofre.abrir(cifrado), "segredo")
        with self.assertRaises(cofre.SegredoIlegivel):
            cofre.abrir("isto-nao-e-um-segredo-cifrado")


class ClienteTests(BaseSpeedio):
    def test_erros_viram_excecoes_com_a_explicacao(self):
        for codigo, tipo in ((403, speedio.SemPermissao), (429, speedio.Passageiro), (500, speedio.Passageiro), (400, speedio.Erro)):
            self.api.quebrar = codigo
            with self.assertRaises(tipo) as pego:
                speedio.empresa_por_cnpj("tok-1", self.c1)
            self.assertIn("Tente mais tarde", str(pego.exception))
            self.assertEqual(pego.exception.passageiro, codigo in (429, 500))
        self.api.quebrar = None
        with self.assertRaises(speedio.NaoAchou):
            speedio.empresa_por_cnpj("tok-1", self.c2)
        with self.assertRaises(speedio.NaoAutenticado):
            speedio.empresa_por_cnpj("token-errado", self.c1)

    def test_rede_fora_e_resposta_ilegivel_sao_passageiras(self):
        with mock.patch.object(speedio, "_abrir", side_effect=urllib.error.URLError("sem rede")):
            with self.assertRaises(speedio.Passageiro):
                speedio.listas("tok-1")
        with mock.patch.object(speedio, "_abrir", return_value=(200, b"<html>manutencao</html>")):
            with self.assertRaises(speedio.Passageiro):
                speedio.listas("tok-1")

    def test_listas_em_qualquer_formato_de_resposta(self):
        for resposta in (
            [{"id": "a1", "name": "Indústrias do ABC"}, {"name": "sem código"}],
            {"info_sets": [{"_id": "a1", "name": "Indústrias do ABC"}]},
            {"id": "a1", "name": "Indústrias do ABC"},
        ):
            with mock.patch.object(speedio, "_abrir", return_value=(200, json.dumps(resposta).encode())):
                self.assertEqual([(l["id"], l["nome"]) for l in speedio.listas("t")], [("a1", "Indústrias do ABC")], resposta)
        with mock.patch.object(speedio, "_abrir", return_value=(200, b"null")):
            self.assertEqual(speedio.listas("t"), [])

    def test_codigos_vindos_de_fora_nao_mudam_o_caminho_da_chamada(self):
        self.api.da_lista["a/../b?x=1"] = []
        speedio.empresas_da_lista("tok-1", "a/../b?x=1")
        metodo, caminho, consulta, _ = self.api.pedidos[-1]
        self.assertEqual(caminho, "/v4/info_sets/a%2F..%2Fb%3Fx%3D1/companies")
        self.assertEqual(consulta, {"page": "1"})

    def test_renovar_exige_o_par_completo(self):
        with mock.patch.object(speedio, "_abrir", return_value=(200, b'{"token": "so-um"}')):
            with self.assertRaises(speedio.Erro):
                speedio.renovar("ren")
        with mock.patch.object(speedio, "_abrir", return_value=(200, b'{"data": {"token": "t", "refresh_token": "r"}}')):
            self.assertEqual(speedio.renovar("ren"), ("t", "r"))


class ConexaoTests(BaseSpeedio):
    def test_ligar_guarda_cifrado_e_testa_sem_gastar_credito(self):
        con = self.ligar()
        self.assertEqual(con.situacao, "ativa")
        self.assertNotIn("tok-1", con.token_cifrado)
        self.assertNotIn("ren-1", con.renovacao_cifrada)
        self.assertEqual(cofre.abrir(con.token_cifrado), "tok-1")
        self.assertEqual([p[1] for p in self.api.pedidos], ["/v4/info_sets"])
        self.assertEqual(self.api.pedidos[0][3], "Bearer tok-1")
        with usar_conta(self.aurora):
            registro = Registro.objects.get(descricao__contains="Speedio")
            self.assertNotIn("tok", registro.descricao)

    def test_token_vencido_e_renovado_e_o_par_novo_fica_guardado(self):
        con = self.ligar()
        Conexao.todas.filter(pk=con.pk).update(token_ate=timezone.now() - timedelta(minutes=1))
        with usar_conta(self.aurora):
            servicos.enriquecer(self.acme, self.ana)
            con = servicos.conexao()
        self.assertEqual((cofre.abrir(con.token_cifrado), cofre.abrir(con.renovacao_cifrada)), ("tok-2", "ren-2"))
        self.assertEqual(len(self.api.chamadas("refresh_integration_token")), 1)
        self.assertEqual(self.api.chamadas("find_by_cnpj")[0][3], "Bearer tok-2")
        # Dentro da validade, não renova de novo.
        with usar_conta(self.aurora):
            servicos.testar(con)
        self.assertEqual(len(self.api.chamadas("refresh_integration_token")), 1)

    def test_token_recusado_antes_da_hora_renova_e_tenta_de_novo(self):
        self.ligar()
        self.api.token = "trocado-la"  # a Speedio invalidou o token antes de vencer
        with usar_conta(self.aurora):
            consulta = servicos.enriquecer(self.acme, self.ana)
        self.assertEqual(consulta.situacao, S.FEITA)
        self.assertEqual(len(self.api.chamadas("find_by_cnpj")), 2)

    def test_renovacao_recusada_marca_erro_e_pede_para_refazer(self):
        con = self.ligar()
        self.api.token, self.api.renovacao = "outro", "outra"
        with usar_conta(self.aurora):
            consulta = servicos.enriquecer(self.acme, self.ana)
            con = servicos.conexao()
            self.assertEqual(consulta.situacao, S.FALHOU)
            self.assertEqual(con.situacao, "erro")
            self.assertIn("refaça a conexão", con.ultimo_erro)
            self.assertFalse(Ficha.objects.exists())
            with self.assertRaisesMessage(RegraQuebrada, "não está ligada"):
                servicos.enriquecer(self.acme, self.ana)
            # Tokens novos resolvem.
            self.api.token, self.api.renovacao = "tok-1", "ren-1"
            self.assertTrue(servicos.conectar("tok-1", "ren-1", self.ana)[0])

    def test_tela_de_conexao_so_para_o_admin_e_sem_mostrar_os_tokens(self):
        for pessoa in (self.bruno, self.carla, self.mel):
            self.como(pessoa)
            self.assertEqual(self.client.get(reverse("prospeccao:conexao")).status_code, 403)
        self.como(self.ana)
        url = reverse("prospeccao:conexao")
        resposta = self.client.post(url, {"acao": "conectar", "c-token": "tok-1", "c-renovacao": "ren-1"}, follow=True)
        self.assertContains(resposta, "Conexão com a Speedio funcionando")
        for trecho in ("tok-1", "ren-1"):
            self.assertNotContains(resposta, trecho)
        self.client.post(url, {"acao": "opcoes", "o-teto_mensal": 7, "o-ao_cadastrar": "on"})
        with usar_conta(self.aurora):
            con = servicos.conexao()
            self.assertEqual((con.teto_mensal, con.ao_cadastrar, con.decisores_no_marketing), (7, True, False))
        self.assertContains(self.client.post(url, {"acao": "testar"}, follow=True), "funcionando")
        # Token errado: fica guardado, mas a tela avisa.
        erro = self.client.post(url, {"acao": "conectar", "c-token": "errado", "c-renovacao": "errada"}, follow=True)
        self.assertContains(erro, "recusou os tokens")
        self.client.post(url, {"acao": "desligar"})
        with usar_conta(self.aurora):
            con = servicos.conexao()
            self.assertEqual((con.situacao, con.token_cifrado, con.renovacao_cifrada), ("desligada", "", ""))

    def test_sem_chave_propria_o_sistema_nao_guarda_os_tokens(self):
        self.como(self.ana)
        url = reverse("prospeccao:conexao")
        with override_settings(PS_CHAVE_INSEGURA=True):
            self.assertContains(self.client.get(url), "Falta a chave do sistema")
            resposta = self.client.post(url, {"acao": "conectar", "c-token": "tok-1", "c-renovacao": "ren-1"}, follow=True)
            self.assertContains(resposta, "defina o PS_SECRET_KEY")
        with usar_conta(self.aurora):
            con = servicos.conexao()
            self.assertEqual((con.situacao, con.token_cifrado), ("desligada", ""))
        self.assertEqual(self.api.pedidos, [])
        self.assertNotContains(self.client.get(url), "Falta a chave do sistema")

    def test_exportacao_da_conta_nao_leva_os_tokens(self):
        self.ligar()
        with usar_conta(self.aurora):
            servicos.enriquecer(self.acme, self.ana)
            texto = json.dumps(exportar(self.aurora))
        self.assertIn("speedio_fichas", texto)
        for trecho in ("tok-1", "ren-1", "token_cifrado"):
            self.assertNotIn(trecho, texto)


class EnriquecerTests(BaseSpeedio):
    def test_preenche_so_o_vazio_guarda_a_ficha_e_traz_o_decisor(self):
        self.ligar()
        with usar_conta(self.aurora):
            self.acme.cidade = "Santo André"  # já preenchido: não muda
            self.acme.save()
            consulta = servicos.enriquecer(self.acme, self.carla)
            acme = Empresa.objects.get(pk=self.acme.pk)
            self.assertEqual(consulta.situacao, S.FEITA)
            self.assertTrue(consulta.cobrada)
            self.assertEqual((acme.nome, acme.cidade), ("Acme Aurora", "Santo André"))
            self.assertEqual((acme.razao_social, acme.setor, acme.uf, acme.telefone), ("ACME INDUSTRIA LTDA", "Indústria", "SP", "(11) 4000-2000"))
            ficha = Ficha.objects.get(empresa=acme).dados
            self.assertEqual(ficha["cnae"], "2599-3/99 · Fabricação de peças")
            self.assertEqual(ficha["emails"], ["contato@acme.test"])
            self.assertEqual(ficha["divida_ativa"], "R$ 12.000,00")
            self.assertEqual((ficha["socios"][0]["nome"], ficha["socios"][0]["desde"], ficha["fundada_em"]), ("MARIA SOCIA", "15/05/2010", "15/05/2010"))
            self.assertEqual([d["linkedin"] for d in ficha["decisores"]], ["https://www.linkedin.com/in/paulo", ""])
            paulo = Pessoa.objects.get(email="paulo@acme.test")
            self.assertEqual((paulo.empresa, paulo.cargo, consulta.pessoas_criadas), (acme, "Diretor Comercial", 1))
            self.assertFalse(Pessoa.objects.filter(nome="Rita Sem Email").exists())  # sem e-mail fica só na ficha
            self.assertFalse(Contato.objects.exists())  # Marketing só com a opção ligada
            # De novo: não repete a pessoa nem troca o que a equipe editou.
            paulo.cargo = "Diretor"
            paulo.save()
            servicos.enriquecer(acme, self.carla)
            self.assertEqual(Pessoa.objects.filter(email="paulo@acme.test").get().cargo, "Diretor")
            self.assertEqual(servicos.usadas_no_mes(), 2)

    def test_decisor_completa_a_pessoa_que_ja_existia_sem_email(self):
        self.ligar()
        with usar_conta(self.aurora):
            ja = Pessoa.objects.create(empresa=self.acme, nome="paulo diretor")
            servicos.enriquecer(self.acme, self.ana)
            ja.refresh_from_db()
            self.assertEqual((ja.email, ja.cargo), ("paulo@acme.test", "Diretor Comercial"))
            self.assertEqual(Pessoa.objects.filter(empresa=self.acme).count(), 2)  # Joana e Paulo

    def test_opcao_de_marketing_cria_o_contato_com_legitimo_interesse(self):
        self.ligar(decisores_no_marketing=True)
        with usar_conta(self.aurora):
            servicos.enriquecer(self.acme, self.ana)
            contato = Contato.objects.get()
            self.assertEqual((contato.email, contato.origem, contato.base_legal), ("paulo@acme.test", "speedio", "interesse"))
            self.assertEqual(contato.pessoa.nome, "Paulo Diretor")

    def test_nao_encontrada_nao_conta_para_o_teto(self):
        self.ligar()
        with usar_conta(self.aurora):
            outra = Empresa.objects.create(nome="Fantasma", cnpj=self.c2)
            consulta = servicos.enriquecer(outra, self.ana)
            self.assertEqual((consulta.situacao, consulta.cobrada, servicos.usadas_no_mes()), (S.NAO_ACHOU, False, 0))

    def test_teto_do_mes_segura_o_botao(self):
        self.ligar(teto_mensal=1)
        with usar_conta(self.aurora):
            servicos.enriquecer(self.acme, self.ana)
            with self.assertRaisesMessage(RegraQuebrada, "teto de 1 consultas"):
                servicos.enriquecer(self.acme, self.ana)
            # Consulta do mês passado não conta.
            Consulta.objects.update(feita_em=timezone.now() - timedelta(days=40))
            self.assertEqual(servicos.enriquecer(self.acme, self.ana).situacao, S.FEITA)

    def test_resposta_estranha_e_cortada_e_conferida(self):
        lido = servicos.ler(
            {
                "cnpj": self.c1, "name": "X" * 500, "fantasyName": ["lista"], "area": {"a": 1},
                "address": {"state": "ZZ", "city": 123}, "cnaes": "texto", "revenue": None,
                "additionalData": "x", "additionalContactData": {"phones": [{"phone": None}, "solto", {"phone": "11 5555", "score": "abc"}]},
                "administrationData": {"decision_makers": [{"name": "<b>Zé</b>", "mchecker_email": "nao-e-email", "lkd_url": "http://sem-https"}, {"name": ""}, 7]},
                "totalCnpjs": "muitos",
            }
        )
        self.assertEqual(len(lido["razao_social"]), 200)
        self.assertEqual((lido["fantasia"], lido["area"], lido["uf"], lido["cidade"], lido["total_cnpjs"]), ("", "", "", "123", None))
        self.assertEqual(lido["telefones"], ["11 5555"])
        self.assertEqual(lido["decisores"], [{"nome": "<b>Zé</b>", "cargo": "", "nivel": "", "departamento": "", "email": "nao-e-email", "linkedin": ""}])
        self.ligar()
        with usar_conta(self.aurora):
            servicos.aplicar(lido, servicos.conexao(), self.acme)
            self.assertEqual(Pessoa.objects.filter(empresa=self.acme).count(), 1)  # e-mail inválido não vira pessoa
        self.como(self.ana)
        tela = self.client.get(reverse("comercial:empresa", args=[self.acme.pk]))
        self.assertContains(tela, "&lt;b&gt;Zé&lt;/b&gt;")
        self.assertNotContains(tela, "<b>Zé</b>")

    def test_botao_na_pagina_da_empresa(self):
        self.como(self.carla)
        pagina = reverse("comercial:empresa", args=[self.acme.pk])
        self.assertContains(self.client.get(pagina), "A Speedio não está ligada nesta conta")
        self.ligar()
        self.assertContains(self.client.get(pagina), "Enriquecer agora")
        resposta = self.client.post(reverse("prospeccao:enriquecer", args=[self.acme.pk]), follow=True)
        self.assertContains(resposta, "Dados da Speedio aplicados")
        self.assertContains(resposta, "1 decisor entrou como pessoa")
        self.assertContains(resposta, "Atualizar pela Speedio")
        self.assertContains(resposta, "2599-3/99")
        self.assertContains(resposta, 'href="https://www.linkedin.com/in/paulo"')
        self.assertNotContains(resposta, "javascript:alert")
        self.assertEqual(self.client.get(reverse("prospeccao:enriquecer", args=[self.acme.pk])).status_code, 405)

    def test_quem_pode_usar_o_botao(self):
        self.ligar()
        url = reverse("prospeccao:enriquecer", args=[self.acme.pk])
        self.como(self.davi)  # vendedor, mas a empresa é da carteira da Carla
        self.assertEqual(self.client.post(url).status_code, 404)
        self.como(self.mel)
        self.assertEqual(self.client.post(url).status_code, 403)
        self.assertNotContains(self.client.get(reverse("comercial:empresa", args=[self.acme.pk])), "Enriquecer agora")
        self.como(self.elisa, self.boreal)
        self.assertEqual(self.client.post(url).status_code, 404)
        self.assertEqual(Consulta.todas.count(), 0)

    def test_empresa_sem_cnpj_e_falha_passageira(self):
        self.ligar()
        with usar_conta(self.aurora):
            sem = Empresa.objects.create(nome="Sem CNPJ")
            with self.assertRaisesMessage(RegraQuebrada, "Informe o CNPJ"):
                servicos.enriquecer(sem, self.ana)
        self.api.quebrar = 500
        self.como(self.ana)
        resposta = self.client.post(reverse("prospeccao:enriquecer", args=[self.acme.pk]), follow=True)
        self.assertContains(resposta, "A consulta à Speedio falhou")
        self.assertEqual(Consulta.todas.get().cobrada, False)


class AoCadastrarTests(BaseSpeedio):
    def dados(self, numero):
        return {"nome": "Nova Ltda", "cnpj": numero, "situacao": "prospect"}

    def test_empresa_nova_e_consultada_quando_a_conta_pede(self):
        self.api.empresas[self.c2] = empresa_da_speedio(self.c2, "NOVA COMERCIO LTDA")
        self.ligar(ao_cadastrar=True)
        self.como(self.carla)
        self.client.post(reverse("comercial:empresa_nova"), self.dados(self.c2))
        with usar_conta(self.aurora):
            nova = Empresa.objects.get(cnpj=self.c2)
            self.assertEqual((nova.nome, nova.razao_social, nova.responsavel), ("Nova Ltda", "NOVA COMERCIO LTDA", self.carla))
            consulta = Consulta.objects.get()
            self.assertEqual((consulta.origem, consulta.situacao, consulta.criada_por), ("cadastro", S.FEITA, self.carla))

    def test_opcao_desligada_nao_consulta(self):
        self.ligar()
        self.como(self.carla)
        self.client.post(reverse("comercial:empresa_nova"), self.dados(self.c2))
        self.assertEqual(Consulta.todas.count(), 0)
        self.assertEqual(self.api.chamadas("find_by_cnpj"), [])

    def test_speedio_fora_do_ar_nao_impede_o_cadastro(self):
        self.ligar(ao_cadastrar=True)
        self.como(self.carla)
        with mock.patch("prospeccao.servicos.ao_cadastrar", side_effect=RuntimeError("caiu")), self.assertLogs("prospecsell", "ERROR"):
            resposta = self.client.post(reverse("comercial:empresa_nova"), self.dados(self.c2))
        self.assertEqual(resposta.status_code, 302)
        self.assertTrue(Empresa.todas.filter(cnpj=self.c2).exists())
        self.api.quebrar = 500
        self.client.post(reverse("comercial:empresa_nova"), {**self.dados(self.c3), "nome": "Terceira"})
        consulta = Consulta.todas.get(cnpj=self.c3)
        self.assertEqual((consulta.situacao, consulta.tentativas), (S.FILA, 1))


class LevasTests(BaseSpeedio):
    def setUp(self):
        super().setUp()
        self.api.empresas[self.c2] = empresa_da_speedio(
            self.c2, "BETA SERVICOS LTDA", fantasyName="Beta",
            administrationData={"decision_makers": [{"name": "Bia Compras", "position": "Gerente", "mchecker_email": "bia@beta.test"}]},
        )
        self.api.empresas[self.c3] = empresa_da_speedio(self.c3, "GAMA LTDA", fantasyName="", administrationData={})

    def test_cnpjs_do_texto(self):
        texto = f"{regras_cnpj.formatar(self.c1)}; {self.c2}\n{self.c2} 11.111.111/1111-11 12345 texto {int(cnpj(1222333)):d}"
        validos, invalidos = servicos.cnpjs_do_texto(texto)
        self.assertEqual(validos, [self.c1, self.c2, cnpj(1222333)])  # o último veio sem o zero da frente
        self.assertEqual(invalidos, 1)

    def test_leva_pela_tela_cria_empresas_pessoas_e_negocios(self):
        self.ligar()
        self.como(self.bruno)
        resposta = self.client.post(
            reverse("prospeccao:painel"),
            {"nome": "Indústrias", "cnpjs": f"{self.c1}\n{self.c2}\n{self.c3}\n00.000.000/0000-00", "responsavel": self.davi.pk, "criar_negocio": "on"},
            follow=True,
        )
        self.assertContains(resposta, "3 empresas entraram na fila")
        self.assertContains(resposta, "3 consultas feitas agora")
        with usar_conta(self.aurora):
            lote = Lote.objects.get()
            self.assertEqual((lote.nome, lote.origem, lote.criado_por), ("Indústrias", "colados", self.bruno))
            beta = Empresa.objects.get(cnpj=self.c2)
            gama = Empresa.objects.get(cnpj=self.c3)
            self.assertEqual((beta.nome, beta.responsavel, beta.situacao), ("Beta", self.davi, "prospect"))
            self.assertEqual(gama.nome, "GAMA LTDA")  # sem nome fantasia, vale a razão social
            # A Acme já existia: é completada, continua com a Carla e não ganha negócio.
            acme = Empresa.objects.get(pk=self.acme.pk)
            self.assertEqual((acme.razao_social, acme.responsavel), ("ACME INDUSTRIA LTDA", self.carla))
            negocios = Negocio.objects.filter(origem="prospeccao")
            self.assertEqual(sorted(n.empresa.nome for n in negocios), ["Beta", "GAMA LTDA"])
            do_beta = negocios.get(empresa=beta)
            self.assertEqual((do_beta.responsavel, do_beta.etapa, do_beta.pessoa.nome), (self.davi, self.etapas[0], "Bia Compras"))
            self.assertEqual(do_beta.historico.get().quem, self.bruno)
            numeros = servicos.numeros_dos_lotes([lote])[lote.pk]
            self.assertEqual((numeros["total"], numeros["feitas"], numeros["novas"], numeros["fila"]), (3, 3, 2, 0))
            self.assertEqual(servicos.usadas_no_mes(), 3)
        pagina = self.client.get(reverse("prospeccao:lote", args=[lote.pk]))
        self.assertContains(pagina, "Nova no cadastro")
        self.assertContains(self.client.get(reverse("prospeccao:painel")), "Indústrias")

    def test_decisor_repetido_em_duas_empresas_entra_uma_vez(self):
        self.ligar()
        self.api.empresas[self.c3] = empresa_da_speedio(self.c3, "GAMA LTDA")  # mesmo decisor da Acme
        with usar_conta(self.aurora):
            servicos.criar_lote([self.c1, self.c3], "colados", self.ana)
        servicos.processar(self.aurora)
        self.assertEqual(Pessoa.todas.filter(email="paulo@acme.test").count(), 1)

    def test_quem_ja_tem_ficha_ou_esta_na_fila_fica_de_fora(self):
        self.ligar()
        with usar_conta(self.aurora):
            servicos.enriquecer(self.acme, self.ana)
            lote, pulados = servicos.criar_lote([self.c1, self.c2], "colados", self.ana)
            self.assertEqual((lote.consultas.count(), pulados), (1, 1))
            with self.assertRaisesMessage(RegraQuebrada, "já foram consultados ou já estão na fila"):
                servicos.criar_lote([self.c1, self.c2], "colados", self.ana)
            with self.assertRaisesMessage(RegraQuebrada, "até 2000"):
                servicos.criar_lote([cnpj(n) for n in range(1, 2002)], "colados", self.ana)

    def test_planilha_com_cnpj_em_qualquer_coluna(self):
        self.ligar()
        self.como(self.ana)
        planilha = f"Empresa;Documento;Cidade\nBeta;{regras_cnpj.formatar(self.c2)};SP\nGama;{self.c3};RJ\nSem;;MG\n".encode()
        resposta = self.client.post(
            reverse("prospeccao:painel"), {"planilha": SimpleUploadedFile("lista.csv", planilha, "text/csv")}, follow=True
        )
        self.assertContains(resposta, "2 empresas entraram na fila")
        self.assertEqual(Lote.todas.get().origem, "planilha")

    def test_sem_cnpj_valido_e_com_a_speedio_desligada(self):
        self.como(self.ana)
        url = reverse("prospeccao:painel")
        self.assertContains(self.client.get(url), "Ligue a Speedio para começar")
        self.assertContains(self.client.post(url, {"cnpjs": self.c2}), "A Speedio não está ligada")
        self.ligar()
        self.assertContains(self.client.post(url, {"cnpjs": "11.111.111/1111-11 e nada"}), "Nenhum CNPJ válido")
        self.assertEqual(Lote.todas.count(), 0)

    def test_teto_segura_a_fila_ate_o_mes_seguinte(self):
        self.ligar(teto_mensal=2)
        with usar_conta(self.aurora):
            servicos.criar_lote([self.c1, self.c2, self.c3], "colados", self.ana)
        self.assertEqual(servicos.processar(self.aurora), (2, 1, "O teto de consultas do mês foi atingido."))
        self.assertEqual(servicos.processar(self.aurora)[:2], (0, 1))
        self.assertEqual(len(self.api.chamadas("find_by_cnpj")), 2)
        Consulta.todas.filter(cobrada=True).update(feita_em=timezone.now() - timedelta(days=40))
        self.assertEqual(servicos.processar(self.aurora), (1, 0, ""))

    def test_speedio_fora_para_a_passagem_e_desiste_depois_de_cinco_vezes(self):
        self.ligar()
        with usar_conta(self.aurora):
            servicos.criar_lote([self.c2, self.c3], "colados", self.ana)
        self.api.quebrar = 429
        feitas, ficaram, motivo = servicos.processar(self.aurora)
        self.assertEqual((feitas, ficaram), (0, 2))
        self.assertIn("Tente mais tarde", motivo)
        self.assertEqual(len(self.api.chamadas("find_by_cnpj")), 1)  # parou na primeira: não insiste na mesma passagem
        for _ in range(4):
            servicos.processar(self.aurora)
        primeira, segunda = Consulta.todas.order_by("pk")
        self.assertEqual((primeira.situacao, primeira.tentativas, primeira.cobrada), (S.FALHOU, 5, False))
        self.assertEqual(segunda.situacao, S.FILA)
        self.api.quebrar = None
        self.assertEqual(servicos.processar(self.aurora)[:2], (1, 0))

    def test_fila_de_uma_conta_nao_usa_a_conexao_de_outra(self):
        self.ligar()
        with usar_conta(self.boreal):
            Consulta.objects.create(cnpj=self.c2, origem="lote")
        self.assertEqual(servicos.processar(self.boreal), (0, 1, "A Speedio não está ligada."))
        self.assertEqual(self.api.chamadas("find_by_cnpj"), [])
        saida = mock.MagicMock()
        call_command("rotina", stdout=saida, stderr=saida)
        self.assertIn("Boreal", "".join(c[0][0] for c in saida.write.call_args_list))

    def test_quem_abre_a_prospeccao_e_isolamento(self):
        self.ligar()
        with usar_conta(self.boreal):
            de_fora = Lote.objects.create(nome="Da Boreal", origem="colados")
        for pessoa, espera in ((self.ana, 200), (self.bruno, 200), (self.carla, 403), (self.mel, 403), (self.fin, 403)):
            self.como(pessoa)
            for nome in ("prospeccao:painel", "prospeccao:listas"):
                self.assertEqual(self.client.get(reverse(nome)).status_code, espera, f"{pessoa.email} {nome}")
        self.como(self.ana)
        self.assertEqual(self.client.get(reverse("prospeccao:lote", args=[de_fora.pk])).status_code, 404)
        self.assertNotContains(self.client.get(reverse("prospeccao:painel")), "Da Boreal")
        self.assertContains(self.client.get(reverse("inicio:inicio")), reverse("prospeccao:painel"))
        self.como(self.carla)
        self.assertNotContains(self.client.get(reverse("inicio:inicio")), reverse("prospeccao:painel"))
        for modelo in (Conexao, Lote, Consulta, Ficha):
            with self.assertRaises(SemConta, msg=modelo.__name__):
                modelo.objects.count()


class ListasDaSpeedioTests(BaseSpeedio):
    def setUp(self):
        super().setUp()
        self.api.listas = [{"id": "L1", "name": "Indústrias do ABC", "createdAt": "2026-05-15T18:47:44.251Z"}]
        self.api.da_lista["L1"] = [
            {**empresa_da_speedio(cnpj(40000000 + n), f"EMPRESA {n} LTDA", fantasyName=f"Empresa {n}", administrationData={}), "id": f"e{n}"}
            for n in range(1, 6)
        ]

    def test_tela_lista_e_traz_sem_gastar_consulta(self):
        self.ligar()
        self.como(self.bruno)
        self.assertContains(self.client.get(reverse("prospeccao:listas")), "Indústrias do ABC")
        resposta = self.client.post(
            reverse("prospeccao:listas"), {"lista": "L1", "nome": "Indústrias do ABC", "responsavel": self.carla.pk}, follow=True
        )
        self.assertContains(resposta, "5 empresas da lista entraram na fila")
        self.assertContains(resposta, "5 consultas feitas agora")
        with usar_conta(self.aurora):
            lote = Lote.objects.get()
            self.assertEqual((lote.origem, lote.nome), ("lista", "Indústrias do ABC"))
            self.assertEqual(Empresa.objects.filter(nome__startswith="Empresa ", responsavel=self.carla).count(), 5)
            self.assertEqual(Consulta.objects.filter(cobrada=True).count(), 0)
            self.assertEqual(servicos.usadas_no_mes(), 0)
        # Leu as páginas da lista (2 por página) e cada empresa pelo endereço da lista, nunca por CNPJ.
        self.assertEqual([p[2]["page"] for p in self.api.chamadas("/companies") if p[1].endswith("/companies")], ["1", "2", "3"])
        self.assertEqual(len([p for p in self.api.chamadas("/companies/")]), 5)
        self.assertEqual(self.api.chamadas("find_by_cnpj"), [])

    def test_lista_traz_mesmo_com_o_teto_do_mes_atingido(self):
        self.ligar(teto_mensal=1)
        with usar_conta(self.aurora):
            servicos.enriquecer(self.acme, self.ana)
            servicos.criar_lote_da_lista("L1", "ABC", self.ana)
        self.assertEqual(servicos.processar(self.aurora)[:2], (5, 0))

    def test_lista_vazia_inexistente_e_speedio_fora(self):
        self.ligar()
        self.api.da_lista["vazia"] = []
        with usar_conta(self.aurora):
            with self.assertRaisesMessage(RegraQuebrada, "está vazia"):
                servicos.criar_lote_da_lista("vazia", "x", self.ana)
        self.como(self.ana)
        resposta = self.client.post(reverse("prospeccao:listas"), {"lista": "nao-existe", "nome": "x"}, follow=True)
        self.assertContains(resposta, "Não deu para trazer a lista")
        self.api.quebrar = 500
        self.assertContains(self.client.get(reverse("prospeccao:listas")), "Não deu para ler as listas agora")
        self.assertEqual(Lote.todas.count(), 0)

    def test_pagina_repetida_nao_prende_a_leitura(self):
        self.ligar()
        self.api.por_pagina = 5
        original = self.api.__call__

        def sempre_a_primeira(pedido):  # API que ignora o número da página
            if pedido.full_url.split("?")[0].endswith("/companies"):
                pedido.full_url = pedido.full_url.replace("page=2", "page=1")
            return original(pedido)

        with mock.patch.object(speedio, "_abrir", sempre_a_primeira), usar_conta(self.aurora):
            self.api.da_lista["L1"].append({**self.api.da_lista["L1"][0], "id": "e6"})  # total 6, mas só vêm 5
            lote, total = servicos.criar_lote_da_lista("L1", "ABC", self.ana)
            self.assertEqual((lote.consultas.count(), total), (5, 6))
