"""Os dados públicos do CNPJ (cadastro da Receita Federal), lidos de serviços gratuitos.

Escrito a partir da documentação pública de cada serviço. São duas fontes, tentadas em ordem;
se a primeira falha ou não tem a empresa, vale a segunda:

- BrasilAPI: GET https://brasilapi.com.br/api/cnpj/v1/<cnpj>
- CNPJ.ws, API pública: GET https://publica.cnpj.ws/cnpj/<cnpj> (até 3 consultas por minuto)

As duas respostas viram o mesmo dicionário (ver `_ler_brasilapi` e `_ler_cnpjws`), já conferido
e cortado: o que vem de fora nunca vai direto para o banco nem para a tela.

O resultado fica guardado por um dia (cache), para a mesma empresa não ser consultada de novo
a cada tecla e para o cadastro usar, ao salvar, o que a tela já buscou.
"""

import json
import logging
import re
import urllib.error
import urllib.request
from datetime import date, datetime
from decimal import Decimal, InvalidOperation

from django.conf import settings
from django.core.cache import cache
from django.utils import timezone

from . import cnpj as regras_cnpj
from .models import UFS, Empresa

ESPERA = 6  # segundos por fonte
TAMANHO_MAXIMO = 512 * 1024
GUARDA = 24 * 60 * 60
GUARDA_DO_NAO_ACHOU = 30 * 60
MAXIMO_DE_SOCIOS = 30
MAXIMO_DE_ATIVIDADES = 20

registro = logging.getLogger("prospecsell")


class Erro(Exception):
    """A consulta não deu certo."""


class NaoAchou(Erro):
    """Nenhuma fonte tem este CNPJ."""


class ForaDoAr(Erro):
    """As fontes não responderam, ou recusaram por limite de consultas. Vale tentar depois."""


# --------------------------------------------------------------------------- limpeza


def _t(valor, limite=200):
    """Texto de fora: só letra, número e pontuação comum, com espaços simples e cortado."""
    if isinstance(valor, bool) or not isinstance(valor, (str, int, float)):
        return ""
    return " ".join(str(valor).split())[:limite]


def _d(valor):
    return valor if isinstance(valor, dict) else {}


def _lista(valor):
    return [item for item in valor if isinstance(item, dict)] if isinstance(valor, list) else []


def _digitos(valor, tamanho=None):
    numeros = re.sub(r"\D", "", _t(valor, 40))
    if tamanho and numeros:
        numeros = numeros.zfill(tamanho)[-tamanho:]
    return numeros


def _data(valor):
    """A data em aaaa-mm-dd. O que não for data, ou for data impossível, fica vazio."""
    texto = _t(valor, 40)[:10]
    try:
        lida = datetime.strptime(texto, "%Y-%m-%d").date()
    except ValueError:
        return ""
    return lida.isoformat() if date(1800, 1, 1) <= lida <= timezone.localdate() else ""


def _sim(valor):
    """Sim, não ou não informado, nos jeitos em que as fontes escrevem."""
    if isinstance(valor, bool):
        return valor
    texto = _t(valor, 10).lower()
    if texto in ("sim", "s", "true", "1"):
        return True
    if texto in ("não", "nao", "n", "false", "0"):
        return False
    return None


def _dinheiro(valor):
    try:
        numero = Decimal(str(valor).replace(",", ".")) if not isinstance(valor, bool) and valor not in (None, "") else None
    except (InvalidOperation, ValueError):
        return ""
    if numero is None or not numero.is_finite() or numero < 0 or numero >= Decimal("1e13"):
        return ""
    return str(numero.quantize(Decimal("0.01")))


_MINUSCULAS = {"de", "da", "do", "das", "dos", "e", "em", "para", "com"}
_SIGLAS = {"ltda", "sa", "s/a", "s.a", "s.a.", "me", "epp", "eireli", "mei", "slu", "cia", "ss"}


def nome_proprio(texto):
    """"ACME COMERCIO DE PECAS LTDA" vira "Acme Comercio de Pecas LTDA". Texto que já vem misto fica."""
    texto = _t(texto, 200)
    if not texto or texto != texto.upper():
        return texto
    partes = []
    for n, palavra in enumerate(texto.lower().split(" ")):
        if palavra in _SIGLAS:
            partes.append(palavra.upper())
        elif n and palavra in _MINUSCULAS:
            partes.append(palavra)
        else:
            partes.append("-".join(p[:1].upper() + p[1:] for p in palavra.split("-")))
    return " ".join(partes)


def _telefone(ddd, numero=""):
    """(11) 3022-9503 ou (11) 99999-0000. O que não tiver cara de telefone fica vazio."""
    digitos = _digitos(f"{_t(ddd, 20)}{_t(numero, 20)}")
    if digitos.startswith("0"):
        digitos = digitos.lstrip("0")
    if len(digitos) == 10:
        return f"({digitos[:2]}) {digitos[2:6]}-{digitos[6:]}"
    if len(digitos) == 11:
        return f"({digitos[:2]}) {digitos[2:7]}-{digitos[7:]}"
    return ""


def _email(valor):
    texto = _t(valor, 254).lower()
    return texto if re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", texto) else ""


_NA_RECEITA = {
    "nula": Empresa.NaReceita.NULA, "ativa": Empresa.NaReceita.ATIVA, "suspensa": Empresa.NaReceita.SUSPENSA,
    "inapta": Empresa.NaReceita.INAPTA, "baixada": Empresa.NaReceita.BAIXADA,
}  # fmt: skip
_NA_RECEITA_POR_CODIGO = {1: "nula", 2: "ativa", 3: "suspensa", 4: "inapta", 8: "baixada"}
# O porte da Receita só separa micro (01), pequena (03) e "demais" (05): média e grande não vêm.
_PORTE_POR_CODIGO = {1: Empresa.Porte.MICRO, 3: Empresa.Porte.PEQUENA}


def _porte(codigo, texto):
    """O porte pelo código; se o código não veio, pelo que está escrito."""
    porte = _PORTE_POR_CODIGO.get(_inteiro(codigo), "")
    if not porte and _inteiro(codigo) is None:
        texto = _t(texto, 60).lower()
        porte = Empresa.Porte.MICRO if "micro" in texto else (Empresa.Porte.PEQUENA if "pequeno" in texto else "")
    return porte


def _inteiro(valor):
    try:
        return int(str(valor).strip())
    except (TypeError, ValueError):
        return None


def _montar(**partes):
    """O dicionário comum às fontes, com os mesmos nomes e sempre com todas as chaves."""
    lido = {
        "cnpj": "", "razao_social": "", "fantasia": "", "inscricao_estadual": "", "matriz": None, "na_receita": "", "na_receita_desde": "",
        "abertura": "", "natureza_juridica": "", "porte": "", "porte_texto": "", "cnae": "", "setor": "",
        "atividades": [], "capital_social": "", "simples": None, "mei": None, "cep": "", "logradouro": "",
        "numero": "", "complemento": "", "bairro": "", "cidade": "", "uf": "", "telefone": "", "telefone_2": "",
        "email": "", "socios": [], "fonte": "",
    }  # fmt: skip
    lido.update(partes)
    if lido["mei"]:
        lido["porte"] = Empresa.Porte.MEI
    if lido["uf"] not in UFS:
        lido["uf"] = ""
    lido["nome"] = nome_proprio(lido["fantasia"] or lido["razao_social"])[:160]
    lido["consultada_em"] = timezone.now().isoformat()
    return lido


# ----------------------------------------------------------------------------- fontes


def _inscricao_estadual(local):
    """A inscrição estadual que vale para o cadastro.

    Uma empresa pode ter inscrição em vários estados; a do cadastro é a do estado onde o
    estabelecimento fica. Entre as desse estado, a ativa. Sem nenhuma, fica vazio: isenta ou
    fonte que não informa.
    """
    uf = _t(_d(local.get("estado")).get("sigla"), 2).upper()
    todas = _lista(local.get("inscricoes_estaduais"))
    daqui = [i for i in todas if _t(_d(i.get("estado")).get("sigla"), 2).upper() == uf]
    for grupo in ([i for i in daqui if i.get("ativo")], daqui, [i for i in todas if i.get("ativo")]):
        if grupo:
            return _digitos(grupo[0].get("inscricao_estadual"))[:20]
    return ""


def _ler_brasilapi(dados):
    socios = []
    for socio in _lista(dados.get("qsa"))[:MAXIMO_DE_SOCIOS]:
        nome = _t(socio.get("nome_socio"), 160)
        if nome:
            socios.append(
                {
                    "nome": nome_proprio(nome),
                    "cargo": _t(socio.get("qualificacao_socio"), 120),
                    "desde": _data(socio.get("data_entrada_sociedade")),
                    "pessoa": _inteiro(socio.get("identificador_de_socio")) == 2,
                }
            )
    atividades = []
    for item in _lista(dados.get("cnaes_secundarios"))[:MAXIMO_DE_ATIVIDADES]:
        codigo, descricao = _digitos(item.get("codigo"), 7), _t(item.get("descricao"), 160)
        if descricao and codigo.strip("0"):
            atividades.append({"codigo": codigo, "descricao": descricao})
    tipo = _inteiro(dados.get("identificador_matriz_filial"))
    situacao = _NA_RECEITA_POR_CODIGO.get(_inteiro(dados.get("situacao_cadastral")), "")
    situacao = situacao or _t(dados.get("descricao_situacao_cadastral"), 20).lower()
    rua = " ".join(p for p in (_t(dados.get("descricao_tipo_de_logradouro"), 30), _t(dados.get("logradouro"), 130)) if p)
    cnae = _digitos(dados.get("cnae_fiscal"), 7)
    return _montar(
        cnpj=regras_cnpj.limpar(_t(dados.get("cnpj"), 30)),
        razao_social=_t(dados.get("razao_social")),
        fantasia=_t(dados.get("nome_fantasia"), 160),
        matriz={1: True, 2: False}.get(tipo),
        na_receita=_NA_RECEITA.get(situacao, ""),
        na_receita_desde=_data(dados.get("data_situacao_cadastral")),
        abertura=_data(dados.get("data_inicio_atividade")),
        natureza_juridica=_t(dados.get("natureza_juridica"), 120),
        porte=_porte(dados.get("codigo_porte"), dados.get("porte")),
        porte_texto=_t(dados.get("porte"), 60),
        cnae=cnae if cnae.strip("0") else "",
        setor=_t(dados.get("cnae_fiscal_descricao"), 120),
        atividades=atividades,
        capital_social=_dinheiro(dados.get("capital_social")),
        simples=_sim(dados.get("opcao_pelo_simples")),
        mei=_sim(dados.get("opcao_pelo_mei")),
        cep=_digitos(dados.get("cep"), 8),
        logradouro=rua[:160],
        numero=_t(dados.get("numero"), 20),
        complemento=_t(dados.get("complemento"), 80),
        bairro=nome_proprio(_t(dados.get("bairro"), 100)),
        cidade=nome_proprio(_t(dados.get("municipio"), 120)),
        uf=_t(dados.get("uf"), 2).upper(),
        telefone=_telefone(dados.get("ddd_telefone_1")),
        telefone_2=_telefone(dados.get("ddd_telefone_2")),
        email=_email(dados.get("email")),
        socios=socios,
        fonte="BrasilAPI",  # o cadastro federal não tem inscrição estadual
    )


def _ler_cnpjws(dados):
    local = _d(dados.get("estabelecimento"))
    principal = _d(local.get("atividade_principal"))
    simples = _d(dados.get("simples"))
    socios = []
    for socio in _lista(dados.get("socios"))[:MAXIMO_DE_SOCIOS]:
        nome = _t(socio.get("nome"), 160)
        if nome:
            socios.append(
                {
                    "nome": nome_proprio(nome),
                    "cargo": _t(_d(socio.get("qualificacao_socio")).get("descricao"), 120),
                    "desde": _data(socio.get("data_entrada")),
                    "pessoa": "física" in _t(socio.get("tipo"), 40).lower() or "fisica" in _t(socio.get("tipo"), 40).lower(),
                }
            )
    atividades = []
    for item in _lista(local.get("atividades_secundarias"))[:MAXIMO_DE_ATIVIDADES]:
        codigo, descricao = _digitos(item.get("id"), 7), _t(item.get("descricao"), 160)
        if descricao and codigo:
            atividades.append({"codigo": codigo, "descricao": descricao})
    tipo = _t(local.get("tipo"), 20).lower()
    rua = " ".join(p for p in (_t(local.get("tipo_logradouro"), 30), _t(local.get("logradouro"), 130)) if p)
    return _montar(
        cnpj=regras_cnpj.limpar(_t(local.get("cnpj"), 30)),
        razao_social=_t(dados.get("razao_social")),
        fantasia=_t(local.get("nome_fantasia"), 160),
        inscricao_estadual=_inscricao_estadual(local),
        matriz={"matriz": True, "filial": False}.get(tipo),
        na_receita=_NA_RECEITA.get(_t(local.get("situacao_cadastral"), 20).lower(), ""),
        na_receita_desde=_data(local.get("data_situacao_cadastral")),
        abertura=_data(local.get("data_inicio_atividade")),
        natureza_juridica=_t(_d(dados.get("natureza_juridica")).get("descricao"), 120),
        porte=_porte(_d(dados.get("porte")).get("id"), _d(dados.get("porte")).get("descricao")),
        porte_texto=_t(_d(dados.get("porte")).get("descricao"), 60),
        cnae=_digitos(principal.get("id"), 7),
        setor=_t(principal.get("descricao"), 120),
        atividades=atividades,
        capital_social=_dinheiro(dados.get("capital_social")),
        simples=_sim(simples.get("simples")),
        mei=_sim(simples.get("mei")),
        cep=_digitos(local.get("cep"), 8),
        logradouro=rua[:160],
        numero=_t(local.get("numero"), 20),
        complemento=_t(local.get("complemento"), 80),
        bairro=nome_proprio(_t(local.get("bairro"), 100)),
        cidade=nome_proprio(_t(_d(local.get("cidade")).get("nome"), 120)),
        uf=_t(_d(local.get("estado")).get("sigla"), 2).upper(),
        telefone=_telefone(local.get("ddd1"), local.get("telefone1")),
        telefone_2=_telefone(local.get("ddd2"), local.get("telefone2")),
        email=_email(local.get("email")),
        socios=socios,
        fonte="CNPJ.ws",
    )


FONTES = {
    "brasilapi": ("PS_CNPJ_BRASILAPI_URL", "https://brasilapi.com.br/api/cnpj/v1/{cnpj}", _ler_brasilapi),
    "cnpjws": ("PS_CNPJ_CNPJWS_URL", "https://publica.cnpj.ws/cnpj/{cnpj}", _ler_cnpjws),
}


# A inscrição estadual é das Fazendas estaduais: o cadastro federal não a tem, então só a
# fonte que enriquece com os estados informa. Quem responder primeiro sem ela é completado.
FONTES_COM_IE = ("cnpjws",)


def _ordem():
    pedidas = getattr(settings, "PS_CNPJ_FONTES", None)
    return [nome for nome in (list(FONTES) if pedidas is None else pedidas) if nome in FONTES]


def _abrir(pedido, espera):
    """Faz a chamada. Fica separado para os testes trocarem por respostas prontas."""
    with urllib.request.urlopen(pedido, timeout=espera) as resposta:  # noqa: S310 - endereço fixo, das configurações
        return resposta.status, resposta.read(TAMANHO_MAXIMO + 1)


def _pedir(nome, cnpj, espera):
    """Uma fonte. Devolve o dicionário comum; levanta NaoAchou ou ForaDoAr."""
    chave, padrao, leitor = FONTES[nome]
    # O CNPJ já chega conferido (14 posições de 0-9 e A-Z): não há o que escapar no endereço.
    modelo = getattr(settings, chave, "") or padrao
    url = modelo.replace("{cnpj}", cnpj) if "{cnpj}" in modelo else padrao.replace("{cnpj}", cnpj)
    pedido = urllib.request.Request(url, headers={"Accept": "application/json", "User-Agent": "Prospecsell"})  # noqa: S310
    try:
        codigo, bruto = _abrir(pedido, espera)
    except urllib.error.HTTPError as erro:
        if erro.code in (400, 404):
            raise NaoAchou(f"{nome} não tem este CNPJ.")
        raise ForaDoAr(f"{nome} respondeu {erro.code}.")
    except (urllib.error.URLError, TimeoutError, OSError) as erro:
        raise ForaDoAr(f"{nome} não respondeu ({type(erro).__name__}).")
    if codigo != 200 or len(bruto) > TAMANHO_MAXIMO:
        raise ForaDoAr(f"{nome} devolveu uma resposta fora do esperado.")
    try:
        dados = json.loads(bruto)
    except ValueError:
        raise ForaDoAr(f"{nome} devolveu uma resposta que não deu para ler.")
    lido = leitor(_d(dados))
    # A resposta precisa ser da empresa pedida: sem isso, não serve.
    if lido["cnpj"] != cnpj or not lido["razao_social"]:
        raise ForaDoAr(f"{nome} devolveu outra empresa ou uma resposta vazia.")
    return lido


def _completar_inscricao(lido, cnpj, espera, ja_tentadas):
    """Busca só a inscrição estadual numa fonte que a tenha, quando a que respondeu não trouxe.

    Uma chamada a mais por CNPJ novo, e só nesse caso: o resultado inteiro fica guardado
    depois. Falha aqui não muda nada — o campo continua vazio e a pessoa digita.
    """
    if lido.get("inscricao_estadual"):
        return
    for nome in _ordem():
        if nome in ja_tentadas or nome not in FONTES_COM_IE:
            continue
        try:
            outra = _pedir(nome, cnpj, espera)
        except (NaoAchou, ForaDoAr) as erro:
            registro.info("Inscrição estadual não veio: %s", erro)
            continue
        if outra.get("inscricao_estadual"):
            lido["inscricao_estadual"] = outra["inscricao_estadual"]
            return


def _chave(cnpj):
    return f"receita:{cnpj}"


def guardada(cnpj):
    """O que já foi consultado hoje para este CNPJ, sem ir à rede. None se não há."""
    lido = cache.get(_chave(regras_cnpj.limpar(cnpj)))
    return lido if isinstance(lido, dict) and lido.get("razao_social") else None


def consultar(cnpj, espera=ESPERA):
    """Os dados públicos da empresa. Levanta NaoAchou ou ForaDoAr.

    Quem chama confere antes se o CNPJ é válido (cnpj.valido).
    """
    cnpj = regras_cnpj.limpar(cnpj)
    if not regras_cnpj.valido(cnpj):
        raise NaoAchou("CNPJ inválido.")
    lido = cache.get(_chave(cnpj))
    if isinstance(lido, dict):
        if lido.get("nao_achou"):
            raise NaoAchou("Nenhuma fonte tem este CNPJ.")
        return lido
    achou_em_alguma = False
    for nome in _ordem():
        try:
            lido = _pedir(nome, cnpj, espera)
        except NaoAchou:
            achou_em_alguma = True  # a fonte respondeu: só não tem a empresa
            continue
        except ForaDoAr as erro:
            registro.warning("Consulta de CNPJ: %s", erro)
            continue
        _completar_inscricao(lido, cnpj, espera, ja_tentadas=_ordem()[: _ordem().index(nome) + 1])
        cache.set(_chave(cnpj), lido, GUARDA)
        return lido
    if achou_em_alguma:
        cache.set(_chave(cnpj), {"nao_achou": True}, GUARDA_DO_NAO_ACHOU)
        raise NaoAchou("Nenhuma fonte tem este CNPJ.")
    raise ForaDoAr("As fontes de consulta não responderam.")


# ------------------------------------------------------------------------ no cadastro

# O que o cadastro deixa a pessoa trocar: a consulta só preenche o que estiver vazio.
CAMPOS_DO_FORMULARIO = (
    "nome", "razao_social", "inscricao_estadual", "porte", "setor", "cep", "logradouro", "numero", "complemento", "bairro", "cidade",
    "uf", "telefone", "email",
)  # fmt: skip


def para_o_formulario(lido):
    """Os valores que entram nos campos do cadastro."""
    return {campo: lido.get(campo) or "" for campo in CAMPOS_DO_FORMULARIO}


def avisos(lido):
    """O que a pessoa precisa saber antes de cadastrar."""
    saida = []
    situacao = lido.get("na_receita")
    if situacao and situacao != Empresa.NaReceita.ATIVA:
        desde = lido.get("na_receita_desde")
        quando = f" desde {desde[8:10]}/{desde[5:7]}/{desde[:4]}" if desde else ""
        saida.append(f"Na Receita, esta empresa está {Empresa.NaReceita(situacao).label.lower()}{quando}.")
    if lido.get("matriz") is False:
        saida.append("Este CNPJ é de uma filial.")
    return saida


def aplicar(empresa, lido, completar=True):
    """Põe na empresa o que veio da Receita. Não grava: quem chama salva.

    Os dados que só a Receita tem (situação, abertura, natureza, CNAE, capital, Simples, sócios)
    são sempre trocados pelos novos. Os campos do formulário só são preenchidos se estiverem
    vazios (completar=True): o que a pessoa escreveu vale mais.
    """
    if completar:
        for campo, valor in para_o_formulario(lido).items():
            if valor and not getattr(empresa, campo):
                setattr(empresa, campo, valor)
    empresa.cnae = lido.get("cnae") or ""
    empresa.natureza_juridica = lido.get("natureza_juridica") or ""
    empresa.abertura = date.fromisoformat(lido["abertura"]) if lido.get("abertura") else None
    empresa.na_receita = lido.get("na_receita") or ""
    empresa.capital_social = Decimal(lido["capital_social"]) if lido.get("capital_social") else None
    empresa.simples = lido.get("simples")
    empresa.mei = lido.get("mei")
    empresa.matriz = lido.get("matriz")
    empresa.receita = {
        chave: lido.get(chave)
        for chave in ("fantasia", "porte_texto", "setor", "atividades", "socios", "telefone_2", "na_receita_desde", "fonte")
    }
    empresa.receita_em = timezone.now()
    return empresa
