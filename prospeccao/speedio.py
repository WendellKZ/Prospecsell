"""Cliente da API da Speedio (Atlas), escrito a partir da documentação pública dela.

Só fala HTTP e devolve dicionários: quem guarda token, conta crédito e grava no
banco é o servicos.py. O endereço da API vem das configurações; os pedaços
variáveis do caminho são sempre codificados.
"""

import json
import urllib.error
import urllib.parse
import urllib.request

from django.conf import settings

ESPERA = 15  # segundos por chamada


class Erro(Exception):
    """A Speedio recusou ou não respondeu. `passageiro` diz se vale tentar de novo depois."""

    passageiro = False

    def __init__(self, mensagem, codigo=None):
        super().__init__(mensagem)
        self.codigo = codigo


class NaoAutenticado(Erro):
    """Token vencido ou inválido (401)."""


class SemPermissao(Erro):
    """A Speedio não deixa consultar isto (403)."""


class NaoAchou(Erro):
    """Empresa ou lista não encontrada (404)."""


class Passageiro(Erro):
    """Rede fora, limite de chamadas ou erro do lado de lá: vale tentar depois."""

    passageiro = True


def _base():
    return getattr(settings, "PS_SPEEDIO_URL", "https://api.speedio.com.br/api").rstrip("/")


def _abrir(pedido):
    """Faz a chamada. Fica separado para os testes trocarem por respostas prontas."""
    with urllib.request.urlopen(pedido, timeout=ESPERA) as resposta:  # noqa: S310 - o endereço é fixo, das configurações
        return resposta.status, resposta.read()


def _mensagem(corpo):
    """A explicação que veio no erro, nos dois formatos que a documentação mostra."""
    try:
        dados = json.loads(corpo or b"{}")
    except ValueError:
        return ""
    if not isinstance(dados, dict):
        return ""
    for chave in ("details", "message", "error"):
        valor = dados.get(chave)
        if isinstance(valor, str) and valor.strip():
            return valor.strip()[:200]
    return ""


def _pedir(metodo, caminho, token=None, corpo=None, consulta=None):
    url = _base() + caminho
    if consulta:
        url += "?" + urllib.parse.urlencode({k: v for k, v in consulta.items() if v not in (None, "")})
    cabecalhos = {"Accept": "application/json", "User-Agent": "Prospecsell"}
    if token:
        cabecalhos["Authorization"] = f"Bearer {token}"
    dados = None
    if corpo is not None:
        dados = json.dumps(corpo).encode()
        cabecalhos["Content-Type"] = "application/json"
    pedido = urllib.request.Request(url, data=dados, headers=cabecalhos, method=metodo)  # noqa: S310
    try:
        codigo, bruto = _abrir(pedido)
    except urllib.error.HTTPError as erro:
        codigo, texto = erro.code, _mensagem(erro.read())
        if codigo == 401:
            raise NaoAutenticado(texto or "A Speedio não aceitou o token.", codigo)
        if codigo == 403:
            raise SemPermissao(texto or "A Speedio não autorizou esta consulta.", codigo)
        if codigo == 404:
            raise NaoAchou(texto or "Não encontrado na Speedio.", codigo)
        if codigo == 429 or codigo >= 500:
            raise Passageiro(texto or f"A Speedio respondeu {codigo}. Tente de novo em alguns minutos.", codigo)
        raise Erro(texto or f"A Speedio respondeu {codigo}.", codigo)
    except (urllib.error.URLError, TimeoutError, OSError) as erro:
        raise Passageiro(f"Não deu para falar com a Speedio ({type(erro).__name__}).")
    try:
        return json.loads(bruto or b"null")
    except ValueError:
        raise Passageiro("A Speedio devolveu uma resposta que não deu para ler.")


def _texto(valor, limite=200):
    return str(valor).strip()[:limite] if isinstance(valor, (str, int, float)) and not isinstance(valor, bool) else ""


# ------------------------------------------------------------------- tokens


def renovar(renovacao):
    """Troca o token de renovação por um par novo. O de renovação só vale uma vez."""
    dados = _pedir("POST", "/v3/auth/refresh_integration_token", corpo={"refresh_token": renovacao})
    if isinstance(dados, dict) and isinstance(dados.get("data"), dict):
        dados = dados["data"]
    token = _texto((dados or {}).get("token"), 4000) if isinstance(dados, dict) else ""
    nova = _texto((dados or {}).get("refresh_token"), 4000) if isinstance(dados, dict) else ""
    if not token or not nova:
        raise Erro("A Speedio não devolveu os tokens novos.")
    return token, nova


# ----------------------------------------------------------------- empresas


def empresa_por_cnpj(token, cnpj):
    """Os dados da empresa. Pode gastar um crédito da Speedio. Não achou: NaoAchou."""
    dados = _pedir("GET", "/v4/companies/find_by_cnpj", token, consulta={"cnpj": cnpj})
    if isinstance(dados, list):
        dados = next((item for item in dados if isinstance(item, dict)), None)
    if not isinstance(dados, dict) or not dados:
        raise NaoAchou("A Speedio não tem esta empresa.", 404)
    return dados


# ------------------------------------------------------------------- listas


def _itens(dados, *chaves):
    """A lista dentro da resposta, venha ela solta ou dentro de um objeto."""
    if isinstance(dados, list):
        return [item for item in dados if isinstance(item, dict)]
    if isinstance(dados, dict):
        for chave in chaves:
            if isinstance(dados.get(chave), list):
                return [item for item in dados[chave] if isinstance(item, dict)]
        if dados.get("name") or dados.get("id") or dados.get("_id"):
            return [dados]
    return []


def listas(token, pagina=1, busca=""):
    """As listas (InfoSets) que a pessoa montou na Speedio."""
    dados = _pedir("GET", "/v4/info_sets", token, consulta={"page": pagina, "query": busca})
    saida = []
    for item in _itens(dados, "info_sets", "data", "items", "results"):
        codigo = _texto(item.get("id") or item.get("_id"), 80)
        if codigo:
            saida.append(
                {"id": codigo, "nome": _texto(item.get("name")) or "Lista sem nome", "criada_em": _texto(item.get("createdAt"), 40)}
            )
    return saida


def empresas_da_lista(token, lista_id, pagina=1):
    """Uma página das empresas de uma lista: o total e, de cada uma, código, nome e CNPJ."""
    caminho = f"/v4/info_sets/{urllib.parse.quote(str(lista_id), safe='')}/companies"
    dados = _pedir("GET", caminho, token, consulta={"page": pagina})
    total = dados.get("total") if isinstance(dados, dict) else None
    empresas = []
    for item in _itens(dados, "companies", "data"):
        codigo = _texto(item.get("id") or item.get("_id"), 80)
        if codigo:
            empresas.append({"id": codigo, "nome": _texto(item.get("name")), "cnpj": _texto(item.get("number_cnpj"), 30)})
    return {
        "total": total if isinstance(total, int) and total >= 0 else None,
        "nome": _texto(dados.get("name")) if isinstance(dados, dict) else "",
        "empresas": empresas,
    }


def empresa_da_lista(token, lista_id, empresa_id):
    """Os dados de uma empresa de uma lista. Segundo a documentação, não gasta crédito."""
    caminho = "/v4/info_sets/{}/companies/{}".format(
        urllib.parse.quote(str(lista_id), safe=""), urllib.parse.quote(str(empresa_id), safe="")
    )
    dados = _pedir("GET", caminho, token)
    if not isinstance(dados, dict) or not dados:
        raise NaoAchou("A Speedio não devolveu esta empresa.", 404)
    return dados
