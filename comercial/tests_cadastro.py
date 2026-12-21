"""O cadastro manual de empresa: o CNPJ primeiro, a busca na Receita e as regras da conta."""

import contextlib
import io
import json
import urllib.error
from unittest import mock

from django.core.cache import cache
from django.test import override_settings
from django.urls import reverse

from nucleo.contexto import usar_conta
from nucleo.models import Registro

from . import cadastro, receita
from . import cnpj as regras_cnpj
from .models import EXIGIDOS_DE_SAIDA, CadastroDeEmpresas, Empresa, Pessoa
from .tests import Base


def cnpj(raiz):
    base = f"{raiz:08d}0001"
    primeiro = regras_cnpj._digito(base)
    return base + primeiro + regras_cnpj._digito(base + primeiro)


def da_brasilapi(numero, **trocas):
    dados = {
        "cnpj": numero, "identificador_matriz_filial": 1, "razao_social": "ACME COMERCIO DE PECAS LTDA",
        "nome_fantasia": "ACME PECAS", "situacao_cadastral": 2, "descricao_situacao_cadastral": "ATIVA",
        "data_situacao_cadastral": "2015-03-10", "data_inicio_atividade": "2015-03-10", "cnae_fiscal": 4530703,
        "cnae_fiscal_descricao": "Comércio a varejo de peças e acessórios novos para veículos automotores",
        "cnaes_secundarios": [{"codigo": 4520001, "descricao": "Serviços de manutenção e reparação mecânica"}, {"codigo": 0, "descricao": ""}],
        "natureza_juridica": "Sociedade Empresária Limitada", "codigo_porte": 3, "porte": "EMPRESA DE PEQUENO PORTE",
        "capital_social": 150000, "opcao_pelo_simples": True, "opcao_pelo_mei": False,
        "descricao_tipo_de_logradouro": "AVENIDA", "logradouro": "GOIAS", "numero": "1500", "complemento": "SALA 12",
        "bairro": "CENTRO", "municipio": "SAO CAETANO DO SUL", "uf": "SP", "cep": "09521300",
        "ddd_telefone_1": "1142201234", "ddd_telefone_2": "", "email": "CONTATO@ACME.TEST",
        "qsa": [
            {"identificador_de_socio": 2, "nome_socio": "MARIA DA SILVA", "qualificacao_socio": "Sócio-Administrador", "data_entrada_sociedade": "2015-03-10", "cnpj_cpf_do_socio": "***123456**"},
            {"identificador_de_socio": 1, "nome_socio": "HOLDING ACME SA", "qualificacao_socio": "Sócio", "data_entrada_sociedade": "2018-01-02"},
        ],
    }  # fmt: skip
    dados.update(trocas)
    return dados


def da_cnpjws(numero, **trocas):
    dados = {
        "razao_social": "ACME COMERCIO DE PECAS LTDA", "capital_social": "150000.00",
        "porte": {"id": "01", "descricao": "Micro Empresa"}, "natureza_juridica": {"id": "2062", "descricao": "Sociedade Empresária Limitada"},
        "socios": [{"nome": "JOAO SOUZA", "tipo": "Pessoa Física", "data_entrada": "2016-05-01", "qualificacao_socio": {"id": 49, "descricao": "Sócio-Administrador"}}],
        "simples": {"simples": "Sim", "mei": "Não"},
        "estabelecimento": {
            "cnpj": numero, "tipo": "Filial", "nome_fantasia": None, "situacao_cadastral": "Baixada",
            "data_situacao_cadastral": "2024-02-01", "data_inicio_atividade": "2016-05-01", "tipo_logradouro": "Rua",
            "logradouro": "das Flores", "numero": "10", "complemento": None, "bairro": "Jardim", "cep": "01310100",
            "ddd1": "11", "telefone1": "999990000", "ddd2": None, "telefone2": None, "email": "fiscal@acme.test",
            "atividade_principal": {"id": "4530703", "descricao": "Comércio a varejo de peças"},
            "atividades_secundarias": [{"id": "4520001", "descricao": "Manutenção mecânica"}],
            "estado": {"sigla": "SP"}, "cidade": {"nome": "São Paulo"},
            "inscricoes_estaduais": [{"inscricao_estadual": "114.606.919.117", "ativo": True, "estado": {"sigla": "SP"}}],
        },
    }  # fmt: skip
    dados.update(trocas)
    return dados


class FontesDeMentira:
    """No lugar de receita._abrir: responde como as duas fontes, sem rede."""

    def __init__(self):
        self.brasilapi = {}
        self.cnpjws = {}
        self.chamadas = []

    def __call__(self, pedido, espera):
        url = pedido.full_url
        nome = "brasilapi" if "brasilapi" in url else "cnpjws"
        numero = url.rstrip("/").rsplit("/", 1)[1]
        self.chamadas.append((nome, numero))
        resposta = getattr(self, nome).get(numero, 404)
        if isinstance(resposta, Exception):
            raise resposta
        if isinstance(resposta, int):
            raise urllib.error.HTTPError(url, resposta, "erro", {}, io.BytesIO(b"{}"))
        return 200, resposta if isinstance(resposta, bytes) else json.dumps(resposta).encode()


@override_settings(PS_CNPJ_FONTES=["brasilapi", "cnpjws"])
class BaseCadastro(Base):
    def setUp(self):
        super().setUp()
        self.fontes = FontesDeMentira()
        troca = mock.patch.object(receita, "_abrir", self.fontes)
        troca.start()
        self.addCleanup(troca.stop)
        self.c1, self.c2, self.c3 = cnpj(11222333), cnpj(22333444), cnpj(33444555)
        self.fontes.brasilapi[self.c1] = da_brasilapi(self.c1)

    def regras(self, **valores):
        with usar_conta(self.aurora):
            CadastroDeEmpresas.objects.update(**valores)

    def envio(self, numero="", **outros):
        dados = {"nome": "Acme Peças", "cnpj": numero, "situacao": "prospect", "razao_social": "ACME COMERCIO DE PECAS LTDA", "cidade": "São Caetano do Sul", "uf": "SP"}
        dados.update(outros)
        return dados

    def empresa(self, **filtro):
        with usar_conta(self.aurora):
            return Empresa.objects.get(**filtro)


class LeituraTests(BaseCadastro):
    def test_brasilapi_vira_o_dicionario_comum(self):
        lido = receita.consultar(self.c1)
        esperado = {
            "cnpj": self.c1, "razao_social": "ACME COMERCIO DE PECAS LTDA", "nome": "Acme Pecas", "matriz": True,
            "na_receita": "ativa", "abertura": "2015-03-10", "porte": "pequena", "cnae": "4530703",
            "capital_social": "150000.00", "simples": True, "mei": False, "cep": "09521300", "logradouro": "AVENIDA GOIAS",
            "numero": "1500", "complemento": "SALA 12", "bairro": "Centro", "cidade": "Sao Caetano do Sul", "uf": "SP",
            "telefone": "(11) 4220-1234", "telefone_2": "", "email": "contato@acme.test", "fonte": "BrasilAPI",
        }  # fmt: skip
        for chave, valor in esperado.items():
            self.assertEqual(lido[chave], valor, chave)
        self.assertEqual(lido["atividades"], [{"codigo": "4520001", "descricao": "Serviços de manutenção e reparação mecânica"}])
        self.assertEqual([(s["nome"], s["pessoa"]) for s in lido["socios"]], [("Maria da Silva", True), ("Holding Acme SA", False)])
        self.assertNotIn("***", json.dumps(lido))  # o CPF do sócio, mesmo mascarado, não é guardado

    def test_cnpjws_vira_o_mesmo_dicionario(self):
        self.fontes.brasilapi[self.c2] = 404
        self.fontes.cnpjws[self.c2] = da_cnpjws(self.c2)
        lido = receita.consultar(self.c2)
        esperado = {
            "cnpj": self.c2, "nome": "Acme Comercio de Pecas LTDA", "matriz": False, "na_receita": "baixada",
            "na_receita_desde": "2024-02-01", "porte": "micro", "cnae": "4530703", "simples": True, "mei": False,
            "cep": "01310100", "logradouro": "Rua das Flores", "cidade": "São Paulo", "uf": "SP",
            "telefone": "(11) 99999-0000", "email": "fiscal@acme.test", "fonte": "CNPJ.ws",
        }  # fmt: skip
        for chave, valor in esperado.items():
            self.assertEqual(lido[chave], valor, chave)
        self.assertEqual(set(lido), set(receita.consultar(self.c1)))
        self.assertEqual(receita.avisos(lido), ["Na Receita, esta empresa está baixada desde 01/02/2024.", "Este CNPJ é de uma filial."])

    def test_mei_vale_mais_que_o_porte(self):
        self.fontes.brasilapi[self.c2] = da_brasilapi(self.c2, opcao_pelo_mei=True, codigo_porte=1)
        self.assertEqual(receita.consultar(self.c2)["porte"], "mei")

    def test_porte_pelo_texto_quando_o_codigo_nao_vem(self):
        self.assertEqual(receita._porte(None, "EMPRESA DE PEQUENO PORTE"), "pequena")
        self.assertEqual(receita._porte("", "Micro Empresa"), "micro")
        self.assertEqual(receita._porte(5, "DEMAIS"), "")  # "demais" não diz se é média ou grande
        self.assertEqual(receita._porte("03", "qualquer"), "pequena")

    def test_resposta_torta_nao_quebra_nem_passa_adiante(self):
        torta = da_brasilapi(
            self.c2, nome_fantasia={"x": 1}, cnae_fiscal="abc", capital_social="muito", uf="XX", cep=None, qsa="nada",
            cnaes_secundarios=[1, "a"], email="<script>alert(1)</script>", ddd_telefone_1="12", data_inicio_atividade="2999-01-01",
            municipio="A" * 500, opcao_pelo_simples="talvez", situacao_cadastral=99, descricao_situacao_cadastral="INVENTADA",
        )  # fmt: skip
        self.fontes.brasilapi[self.c2] = torta
        lido = receita.consultar(self.c2)
        self.assertEqual((lido["cnae"], lido["capital_social"], lido["uf"], lido["cep"], lido["email"], lido["telefone"]), ("", "", "", "", "", ""))
        self.assertEqual((lido["abertura"], lido["simples"], lido["na_receita"], lido["socios"], lido["atividades"]), ("", None, "", [], []))
        self.assertEqual(len(lido["cidade"]), 120)

    def test_nome_proprio_e_telefone(self):
        self.assertEqual(receita.nome_proprio("PADARIA E CONFEITARIA DO JOAO LTDA ME"), "Padaria e Confeitaria do Joao LTDA ME")
        self.assertEqual(receita.nome_proprio("Padaria do João"), "Padaria do João")
        self.assertEqual(receita.nome_proprio("SANTA-CRUZ"), "Santa-Cruz")
        self.assertEqual(receita._telefone("11", "30229503"), "(11) 3022-9503")
        self.assertEqual(receita._telefone("011 99999 0000"), "(11) 99999-0000")
        self.assertEqual(receita._telefone("123"), "")


class ConsultaTests(BaseCadastro):
    def test_segunda_fonte_quando_a_primeira_falha_ou_nao_tem(self):
        for falha in (503, 429, 404, urllib.error.URLError("fora"), TimeoutError()):
            cache.clear()
            self.fontes.chamadas.clear()
            self.fontes.brasilapi[self.c2] = falha
            self.fontes.cnpjws[self.c2] = da_cnpjws(self.c2)
            with self.assertLogs("prospecsell", level="WARNING") if falha != 404 else contextlib.nullcontext():
                self.assertEqual(receita.consultar(self.c2)["fonte"], "CNPJ.ws", falha)
            self.assertEqual(self.fontes.chamadas, [("brasilapi", self.c2), ("cnpjws", self.c2)])

    def test_resultado_fica_guardado_e_nao_volta_a_rede(self):
        self.assertIsNone(receita.guardada(self.c1))
        receita.consultar(self.c1)
        receita.consultar(regras_cnpj.formatar(self.c1))
        # Duas chamadas na primeira vez: a BrasilAPI respondeu e o CNPJ.ws deu a inscrição estadual.
        self.assertEqual(self.fontes.chamadas, [("brasilapi", self.c1), ("cnpjws", self.c1)])
        self.assertEqual(receita.guardada(self.c1)["cnpj"], self.c1)

    def test_nao_achou_fica_guardado_por_pouco_tempo(self):
        with self.assertRaises(receita.NaoAchou):
            receita.consultar(self.c3)
        with self.assertRaises(receita.NaoAchou):
            receita.consultar(self.c3)
        self.assertEqual(len(self.fontes.chamadas), 2)  # só a primeira vez foi às duas fontes
        self.assertIsNone(receita.guardada(self.c3))

    def test_fontes_fora_do_ar_nao_guardam_nada(self):
        self.fontes.brasilapi[self.c3] = 500
        self.fontes.cnpjws[self.c3] = 429
        with self.assertLogs("prospecsell", level="WARNING"), self.assertRaises(receita.ForaDoAr):
            receita.consultar(self.c3)
        self.fontes.brasilapi[self.c3] = da_brasilapi(self.c3)
        self.assertEqual(receita.consultar(self.c3)["cnpj"], self.c3)

    def test_recusa_resposta_de_outra_empresa_grande_demais_ou_ilegivel(self):
        for ruim in (da_brasilapi(self.c1), b"<html>", b" " * (receita.TAMANHO_MAXIMO + 5), da_brasilapi(self.c2, razao_social="")):
            cache.clear()
            self.fontes.brasilapi[self.c2] = ruim
            self.fontes.cnpjws[self.c2] = 503
            with self.assertLogs("prospecsell", level="WARNING"), self.assertRaises(receita.ForaDoAr):
                receita.consultar(self.c2)

    def test_cnpj_invalido_nem_sai_para_a_rede(self):
        with self.assertRaises(receita.NaoAchou):
            receita.consultar("11.222.333/0001-99")
        self.assertEqual(self.fontes.chamadas, [])

    def test_cnpj_com_letras_e_consultado_como_veio(self):
        letras = "12ABC34501DE35"
        self.assertTrue(regras_cnpj.valido(letras))
        self.fontes.brasilapi[letras] = da_brasilapi(letras)
        self.assertEqual(receita.consultar("12.abc.345/01de-35")["cnpj"], letras)

    @override_settings(PS_CNPJ_FONTES=[])
    def test_sem_fontes_a_busca_fica_desligada(self):
        with self.assertRaises(receita.ForaDoAr):
            receita.consultar(self.c1)
        self.assertEqual(self.fontes.chamadas, [])


class TelaDaConsultaTests(BaseCadastro):
    def pedir(self, numero, **outros):
        return self.client.get(reverse("comercial:consulta_cnpj"), {"cnpj": numero, **outros})

    def test_devolve_os_campos_o_resumo_e_os_avisos(self):
        self.como(self.carla)
        resposta = self.pedir(regras_cnpj.formatar(self.c1))
        self.assertEqual(resposta.status_code, 200)
        self.assertEqual(resposta["Cache-Control"], "no-store")
        corpo = resposta.json()
        self.assertEqual(set(corpo), {"dados", "resumo", "avisos"})
        self.assertEqual(corpo["dados"]["cidade"], "Sao Caetano do Sul")
        self.assertEqual(corpo["dados"]["porte"], "pequena")
        self.assertEqual(set(corpo["dados"]), set(receita.CAMPOS_DO_FORMULARIO))
        self.assertEqual(corpo["resumo"]["atividade"], "4530-7/03 · Comércio a varejo de peças e acessórios novos para veículos automotores")
        self.assertEqual((corpo["resumo"]["capital_social"], corpo["resumo"]["regime"], corpo["resumo"]["tipo"]), ("R$ 150.000,00", "Simples Nacional", "Matriz"))
        self.assertEqual(corpo["resumo"]["socios"], ["Maria da Silva — Sócio-Administrador", "Holding Acme SA — Sócio"])
        self.assertEqual(corpo["avisos"], [])

    def test_erros_dizem_o_que_fazer(self):
        self.como(self.carla)
        self.fontes.brasilapi[self.c3] = 500
        self.fontes.cnpjws[self.c3] = 500
        casos = [("11.222.333/0001-99", 400, "inválido"), (self.c2, 404, "Não encontramos"), (self.c3, 503, "fora do ar")]
        for numero, codigo, trecho in casos:
            with self.assertLogs("prospecsell", level="WARNING") if codigo == 503 else contextlib.nullcontext():
                resposta = self.pedir(numero)
            self.assertEqual(resposta.status_code, codigo, numero)
            self.assertIn(trecho, resposta.json()["erro"])

    def test_empresa_que_ja_existe_so_mostra_o_link_a_quem_pode_ver(self):
        with usar_conta(self.aurora):
            do_davi = Empresa.objects.create(nome="Do Davi", cnpj=self.c1, responsavel=self.davi)
        self.como(self.davi)
        corpo = self.pedir(self.c1).json()
        self.assertEqual(corpo["existe"], {"nome": "Do Davi", "url": reverse("comercial:empresa", args=[do_davi.pk])})
        self.assertEqual(self.pedir(self.c1, empresa=do_davi.pk).status_code, 200)  # editando a própria, não é repetida
        self.como(self.carla)
        resposta = self.pedir(self.c1)
        self.assertEqual(resposta.status_code, 409)
        self.assertIsNone(resposta.json()["existe"])
        # Só a consulta de quem editava: a BrasilAPI respondeu e o CNPJ.ws deu a inscrição estadual.
        self.assertEqual(self.fontes.chamadas, [("brasilapi", self.c1), ("cnpjws", self.c1)])

    def test_quem_pode_e_limite_de_consultas(self):
        for pessoa, codigo in ((self.fin, 403), (self.mel, 200), (self.ana, 200)):
            self.como(pessoa)
            self.assertEqual(self.pedir(self.c1).status_code, codigo)
        self.client.logout()
        self.assertEqual(self.pedir(self.c1).status_code, 302)
        self.como(self.carla)
        self.assertEqual(self.client.post(reverse("comercial:consulta_cnpj"), {"cnpj": self.c1}).status_code, 405)
        with mock.patch.object(cadastro, "CONSULTAS_POR_JANELA", 2):
            self.assertEqual([self.pedir(self.c1).status_code for _ in range(3)], [200, 200, 429])

    def test_outra_conta_nao_e_denunciada_e_busca_desligada_some(self):
        with usar_conta(self.boreal):
            Empresa.objects.create(nome="Da Boreal", cnpj=self.c1)
        self.como(self.carla)
        self.assertEqual(self.pedir(self.c1).status_code, 200)  # o CNPJ existe na outra conta: aqui, é novo
        self.regras(consultar_receita=False)
        self.assertEqual(self.pedir(self.c1).status_code, 404)
        self.assertNotContains(self.client.get(reverse("comercial:empresa_nova")), "data-consulta")


class RegrasDaContaTests(BaseCadastro):
    def setUp(self):
        super().setUp()
        self.regras(exigidos=list(EXIGIDOS_DE_SAIDA))

    def test_conta_nova_nasce_com_o_padrao(self):
        with usar_conta(self.aurora):
            CadastroDeEmpresas.objects.all().delete()
            regra = cadastro.regras()
            self.assertEqual((regra.exigidos, regra.contato_exigido, regra.consultar_receita), (["cnpj", "razao_social", "cidade", "uf"], False, True))
            self.assertEqual(cadastro.regras().pk, regra.pk)

    def test_cadastro_recusa_sem_o_que_a_conta_exige(self):
        self.como(self.carla)
        resposta = self.client.post(reverse("comercial:empresa_nova"), {"nome": "Só o nome", "situacao": "prospect"})
        self.assertEqual(resposta.status_code, 200)
        for campo in ("CNPJ", "Razão social", "Cidade", "UF"):
            self.assertContains(resposta, f"Preencha o campo {campo}: esta conta exige no cadastro.")
        with usar_conta(self.aurora):
            self.assertFalse(Empresa.objects.filter(nome="Só o nome").exists())
        resposta = self.client.post(reverse("comercial:empresa_nova"), self.envio(self.c1))
        self.assertEqual(resposta.status_code, 302)

    def test_tela_marca_o_que_e_exigido_e_poe_o_cnpj_primeiro(self):
        self.como(self.carla)
        tela = self.client.get(reverse("comercial:empresa_nova")).content.decode()
        self.assertLess(tela.index('name="cnpj"'), tela.index('name="nome"'))
        self.assertIn(f'data-consulta="{reverse("comercial:consulta_cnpj")}"', tela)
        self.assertEqual(tela.count('class="ps-exigido" title='), 6)  # nome, situação e os quatro do padrão
        self.assertIn("empresa_cnpj.js", tela)
        self.assertRegex(tela, r'<input[^>]*name="cnpj"[^>]*maxlength="18"')  # cabe o CNPJ com a pontuação
        self.assertRegex(tela, r'<input[^>]*name="cep"[^>]*maxlength="9"')
        self.assertNotIn("<script>", tela)
        self.assertNotIn("Select an option", tela)  # as listas vazias falam português

    def test_contato_cep_e_email(self):
        self.regras(exigidos=[], contato_exigido=True)
        self.como(self.carla)
        resposta = self.client.post(reverse("comercial:empresa_nova"), self.envio())
        self.assertContains(resposta, "Informe o telefone ou o e-mail")
        resposta = self.client.post(reverse("comercial:empresa_nova"), self.envio(email="Contato@Acme.Test", cep="0131"))
        self.assertContains(resposta, "O CEP tem 8 números.")
        self.client.post(reverse("comercial:empresa_nova"), self.envio(email="Contato@Acme.Test", cep="01310-100"))
        empresa = self.empresa(nome="Acme Peças")
        self.assertEqual((empresa.email, empresa.cep), ("contato@acme.test", "01310100"))
        tela = self.client.get(reverse("comercial:empresa_editar", args=[empresa.pk]))
        self.assertContains(tela, 'value="01310-100"')

    def test_administrador_muda_as_regras_e_fica_no_registro(self):
        for pessoa in (self.bruno, self.carla, self.mel):
            self.como(pessoa)
            self.assertEqual(self.client.get(reverse("comercial:config_cadastro")).status_code, 403)
        self.como(self.ana)
        self.assertContains(self.client.get(reverse("identidade:configuracoes")), reverse("comercial:config_cadastro"))
        resposta = self.client.post(reverse("comercial:config_cadastro"), {"exigidos": ["cnpj", "telefone", "inventado"], "consultar_receita": "on"})
        self.assertContains(resposta, "inventado")  # opção que não existe é recusada
        resposta = self.client.post(reverse("comercial:config_cadastro"), {"exigidos": ["cnpj", "telefone"], "contato_exigido": "on"})
        self.assertEqual(resposta.status_code, 302)
        with usar_conta(self.aurora):
            regra = cadastro.regras()
            self.assertEqual((regra.exigidos, regra.contato_exigido, regra.consultar_receita), (["cnpj", "telefone"], True, False))
            self.assertTrue(Registro.objects.filter(descricao__contains="Cadastro de empresas alterado. Exigidos: CNPJ, Telefone").exists())
        with usar_conta(self.boreal):
            self.assertEqual(cadastro.regras().exigidos, [])  # a outra conta segue com as regras dela

    def test_empresa_antiga_pede_o_que_falta_ao_editar(self):
        self.como(self.carla)
        resposta = self.client.post(reverse("comercial:empresa_editar", args=[self.acme.pk]), {"nome": "Acme Aurora", "situacao": "cliente"})
        self.assertContains(resposta, "Preencha o campo CNPJ: esta conta exige no cadastro.")


class SalvarComAReceitaTests(BaseCadastro):
    def test_com_a_busca_feita_na_tela_o_formulario_e_a_palavra_final(self):
        self.como(self.carla)
        self.client.get(reverse("comercial:consulta_cnpj"), {"cnpj": self.c1})
        # A pessoa apagou o telefone que veio (era do contador) e trocou a cidade: fica como ela deixou.
        self.client.post(reverse("comercial:empresa_nova"), self.envio(self.c1, telefone="", cidade="São Caetano do Sul"))
        empresa = self.empresa(cnpj=self.c1)
        self.assertEqual((empresa.telefone, empresa.cidade, empresa.responsavel), ("", "São Caetano do Sul", self.carla))
        self.assertEqual((empresa.na_receita, empresa.cnae, empresa.simples, empresa.mei, empresa.matriz), ("ativa", "4530703", True, False, True))
        self.assertEqual((str(empresa.capital_social), empresa.abertura.isoformat(), empresa.natureza_juridica), ("150000.00", "2015-03-10", "Sociedade Empresária Limitada"))
        self.assertEqual(empresa.receita["fonte"], "BrasilAPI")
        self.assertEqual(len(empresa.receita["socios"]), 2)
        self.assertIsNotNone(empresa.receita_em)
        # A tela preenche a inscrição estadual; o envio veio sem ela, e o formulário é a palavra final.
        self.assertEqual(empresa.inscricao_estadual, "")
        self.assertEqual(len(self.fontes.chamadas), 2)  # a inscrição estadual custa a segunda fonte

    def test_sem_a_busca_na_tela_o_salvar_busca_e_completa_o_vazio(self):
        self.como(self.carla)
        self.fontes.cnpjws[self.c1] = da_cnpjws(self.c1)  # é dele que vem a inscrição estadual
        self.client.post(reverse("comercial:empresa_nova"), self.envio(self.c1, cidade="Santo André"))
        empresa = self.empresa(cnpj=self.c1)
        self.assertEqual((empresa.cidade, empresa.telefone, empresa.email, empresa.cep, empresa.porte), ("Santo André", "(11) 4220-1234", "contato@acme.test", "09521300", "pequena"))
        self.assertEqual(empresa.na_receita, "ativa")
        self.assertEqual(empresa.inscricao_estadual, "114606919117")  # a BrasilAPI não tem: veio do CNPJ.ws

    def test_fonte_fora_do_ar_ou_busca_desligada_nao_impedem_o_cadastro(self):
        self.como(self.carla)
        self.fontes.brasilapi[self.c2] = 500
        self.fontes.cnpjws[self.c2] = 500
        with self.assertLogs("prospecsell", level="WARNING"):
            resposta = self.client.post(reverse("comercial:empresa_nova"), self.envio(self.c2))
        self.assertEqual(resposta.status_code, 302)
        self.assertIsNone(self.empresa(cnpj=self.c2).receita_em)
        self.regras(consultar_receita=False)
        self.fontes.chamadas.clear()
        self.client.post(reverse("comercial:empresa_nova"), self.envio(self.c1, nome="Sem busca"))
        self.assertEqual(self.fontes.chamadas, [])
        self.assertIsNone(self.empresa(cnpj=self.c1).receita_em)

    def test_empresa_baixada_e_cadastrada_com_aviso(self):
        self.fontes.brasilapi[self.c2] = da_brasilapi(self.c2, situacao_cadastral=8, data_situacao_cadastral="2024-02-01")
        self.como(self.carla)
        resposta = self.client.post(reverse("comercial:empresa_nova"), self.envio(self.c2), follow=True)
        self.assertContains(resposta, "Empresa cadastrada.")
        self.assertContains(resposta, "Na Receita, esta empresa está baixada desde 01/02/2024.")

    def test_socios_viram_pessoas_so_se_pedido_e_sem_repetir(self):
        self.como(self.carla)
        self.client.post(reverse("comercial:empresa_nova"), self.envio(self.c1))
        with usar_conta(self.aurora):
            self.assertEqual(Pessoa.objects.filter(empresa__cnpj=self.c1).count(), 0)
        self.fontes.brasilapi[self.c2] = da_brasilapi(self.c2)
        resposta = self.client.post(reverse("comercial:empresa_nova"), self.envio(self.c2, nome="Outra", socios="on"), follow=True)
        self.assertContains(resposta, "1 sócio entrou como pessoa da empresa.")
        outra = self.empresa(cnpj=self.c2)
        with usar_conta(self.aurora):
            self.assertEqual(list(outra.pessoas.values_list("nome", "cargo", "email")), [("Maria da Silva", "Sócio-Administrador", "")])
            self.assertEqual(cadastro.socios_como_pessoas(outra, receita.guardada(self.c2)), 0)
            self.assertEqual(Pessoa.objects.filter(empresa=outra).count(), 1)

    def test_sem_javascript_o_botao_buscar_devolve_a_tela_preenchida(self):
        self.como(self.carla)
        resposta = self.client.post(reverse("comercial:empresa_nova"), {"acao": "buscar", "cnpj": regras_cnpj.formatar(self.c1), "nome": "Nome que eu escrevi", "situacao": "prospect"})
        self.assertEqual(resposta.status_code, 200)
        self.assertContains(resposta, 'value="Nome que eu escrevi"')
        self.assertContains(resposta, 'value="ACME COMERCIO DE PECAS LTDA"')
        self.assertContains(resposta, 'value="09521300"')
        self.assertContains(resposta, "Maria da Silva — Sócio-Administrador")
        self.assertContains(resposta, "Encontramos a empresa.")
        self.assertNotContains(resposta, "esta conta exige")  # buscar não valida
        with usar_conta(self.aurora):
            self.assertFalse(Empresa.objects.filter(cnpj=self.c1).exists())
        resposta = self.client.post(reverse("comercial:empresa_nova"), {"acao": "buscar", "cnpj": self.c2, "nome": "X"})
        self.assertContains(resposta, "Não encontramos este CNPJ na Receita.")

    def test_editar_trocando_ou_tirando_o_cnpj(self):
        self.como(self.carla)
        self.client.post(reverse("comercial:empresa_nova"), self.envio(self.c1))
        empresa = self.empresa(cnpj=self.c1)
        self.fontes.brasilapi[self.c2] = da_brasilapi(self.c2, razao_social="BETA SERVICOS LTDA", situacao_cadastral=4)
        chamadas = len(self.fontes.chamadas)
        self.client.post(reverse("comercial:empresa_editar", args=[empresa.pk]), self.envio(self.c1, nome="Acme renomeada"))
        self.assertEqual(len(self.fontes.chamadas), chamadas)  # o CNPJ não mudou: não busca de novo
        self.client.post(reverse("comercial:empresa_editar", args=[empresa.pk]), self.envio(self.c2))
        empresa.refresh_from_db()
        self.assertEqual((empresa.cnpj, empresa.na_receita, empresa.razao_social), (self.c2, "inapta", "ACME COMERCIO DE PECAS LTDA"))
        self.client.post(reverse("comercial:empresa_editar", args=[empresa.pk]), self.envio(""))
        empresa.refresh_from_db()
        self.assertEqual((empresa.cnpj, empresa.na_receita, empresa.cnae, empresa.receita, empresa.receita_em), ("", "", "", {}, None))

    def test_botao_atualizar_completa_o_vazio_e_guarda_o_resto(self):
        with usar_conta(self.aurora):
            self.acme.cnpj = self.c1
            self.acme.cidade = "Santo André"
            self.acme.save()
        self.como(self.carla)
        pagina = self.client.get(reverse("comercial:empresa", args=[self.acme.pk]))
        self.assertContains(pagina, "Buscar pelo CNPJ")
        self.assertEqual(self.client.get(reverse("comercial:empresa_receita", args=[self.acme.pk])).status_code, 405)
        resposta = self.client.post(reverse("comercial:empresa_receita", args=[self.acme.pk]), follow=True)
        self.assertContains(resposta, "Dados da Receita atualizados.")
        self.assertContains(resposta, "Maria da Silva — Sócio-Administrador")
        self.assertContains(resposta, "pela BrasilAPI")
        self.acme.refresh_from_db()
        self.assertEqual((self.acme.nome, self.acme.cidade, self.acme.razao_social, self.acme.uf), ("Acme Aurora", "Santo André", "ACME COMERCIO DE PECAS LTDA", "SP"))
        self.assertEqual(self.acme.endereco, "AVENIDA GOIAS, 1500 (SALA 12) · Centro · Santo André / SP · CEP 09521-300")
        self.como(self.davi)  # a empresa é da carteira da Carla
        self.assertEqual(self.client.post(reverse("comercial:empresa_receita", args=[self.acme.pk])).status_code, 404)
        self.como(self.elisa, self.boreal)
        self.assertEqual(self.client.post(reverse("comercial:empresa_receita", args=[self.acme.pk])).status_code, 404)

    def test_exportacao_leva_os_campos_novos(self):
        from .exportacao import dados_da_conta

        self.como(self.carla)
        self.client.post(reverse("comercial:empresa_nova"), self.envio(self.c1))
        with usar_conta(self.aurora):
            linha = next(e for e in dados_da_conta(self.aurora)["empresas"] if e["cnpj"] == regras_cnpj.formatar(self.c1))
        self.assertEqual((linha["na_receita"], linha["cnae"], linha["email"], linha["cep"], linha["abertura"]), ("Ativa", "4530703", "contato@acme.test", "09521300", "2015-03-10"))
        self.assertEqual(len(linha["socios"]), 2)
        json.dumps(linha)  # tudo o que sai é texto, número ou lista


@override_settings(PS_CNPJ_FONTES=["brasilapi", "cnpjws"])
class InscricaoEstadualTests(Base):
    """A inscrição estadual vem da consulta: é das Fazendas estaduais, não do cadastro federal."""

    def _local(self, inscricoes, uf="SP"):
        return {"estado": {"sigla": uf}, "inscricoes_estaduais": inscricoes}

    def test_pega_a_ativa_do_estado_da_empresa(self):
        local = self._local([
            {"inscricao_estadual": "283242809", "ativo": True, "estado": {"sigla": "MS"}},
            {"inscricao_estadual": "111222333", "ativo": True, "estado": {"sigla": "SP"}},
        ])
        self.assertEqual(receita._inscricao_estadual(local), "111222333")

    def test_sem_a_do_estado_fica_com_outra_ativa(self):
        local = self._local([{"inscricao_estadual": "283242809", "ativo": True, "estado": {"sigla": "MS"}}])
        self.assertEqual(receita._inscricao_estadual(local), "283242809")

    def test_a_do_estado_vale_mesmo_inativa_antes_da_de_fora(self):
        local = self._local([
            {"inscricao_estadual": "999", "ativo": True, "estado": {"sigla": "MS"}},
            {"inscricao_estadual": "777", "ativo": False, "estado": {"sigla": "SP"}},
        ])
        self.assertEqual(receita._inscricao_estadual(local), "777")

    def test_empresa_isenta_fica_sem_inscricao(self):
        self.assertEqual(receita._inscricao_estadual(self._local([])), "")

    def test_a_pontuacao_sai_e_o_tamanho_e_cortado(self):
        local = self._local([{"inscricao_estadual": "111.222.333.444", "ativo": True, "estado": {"sigla": "SP"}}])
        self.assertEqual(receita._inscricao_estadual(local), "111222333444")

    def test_lixo_no_lugar_da_lista_nao_derruba(self):
        self.assertEqual(receita._inscricao_estadual({"estado": {"sigla": "SP"}, "inscricoes_estaduais": "x"}), "")
        self.assertEqual(receita._inscricao_estadual({}), "")

    def test_a_fonte_sem_inscricao_e_completada_pela_que_tem(self):
        """A primeira fonte responde o resto; a inscrição vem de uma segunda chamada."""
        pedidos = []

        def falso(nome, cnpj, espera):
            pedidos.append(nome)
            if nome == "brasilapi":
                return receita._montar(cnpj=cnpj, razao_social="Empresa Exemplo", fonte="BrasilAPI")
            return receita._montar(cnpj=cnpj, razao_social="Empresa Exemplo", inscricao_estadual="111222333", fonte="CNPJ.ws")

        with mock.patch.object(receita, "_pedir", falso):
            lido = receita.consultar("19131243000197")
        self.assertEqual(lido["inscricao_estadual"], "111222333")
        self.assertEqual(pedidos, ["brasilapi", "cnpjws"])

    def test_quem_ja_trouxe_a_inscricao_nao_leva_outra_chamada(self):
        pedidos = []

        def falso(nome, cnpj, espera):
            pedidos.append(nome)
            return receita._montar(cnpj=cnpj, razao_social="Empresa Exemplo", inscricao_estadual="999", fonte="CNPJ.ws")

        with mock.patch.object(receita, "_pedir", falso), override_settings(PS_CNPJ_FONTES=["cnpjws", "brasilapi"]):
            lido = receita.consultar("19131243000197")
        self.assertEqual((lido["inscricao_estadual"], pedidos), ("999", ["cnpjws"]))

    def test_a_segunda_fonte_fora_do_ar_nao_derruba_a_consulta(self):
        def falso(nome, cnpj, espera):
            if nome == "cnpjws":
                raise receita.ForaDoAr("sem resposta")
            return receita._montar(cnpj=cnpj, razao_social="Empresa Exemplo", fonte="BrasilAPI")

        with mock.patch.object(receita, "_pedir", falso):
            lido = receita.consultar("19131243000197")
        self.assertEqual((lido["razao_social"], lido["inscricao_estadual"]), ("Empresa Exemplo", ""))

    def test_entra_no_formulario_e_na_empresa(self):
        lido = receita._montar(cnpj="19131243000197", razao_social="Empresa Exemplo", inscricao_estadual="111222333")
        self.assertEqual(receita.para_o_formulario(lido)["inscricao_estadual"], "111222333")
        empresa = Empresa(nome="Exemplo")
        receita.aplicar(empresa, lido)
        self.assertEqual(empresa.inscricao_estadual, "111222333")

    def test_o_que_a_pessoa_digitou_nao_e_trocado(self):
        empresa = Empresa(nome="Exemplo", inscricao_estadual="000111222")
        receita.aplicar(empresa, receita._montar(cnpj="1", razao_social="X", inscricao_estadual="111222333"))
        self.assertEqual(empresa.inscricao_estadual, "000111222")
