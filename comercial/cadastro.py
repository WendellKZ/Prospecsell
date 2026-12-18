"""O cadastro manual de empresa: as regras da conta e o que acontece depois de salvar.

O CNPJ vem primeiro. Com ele, a tela busca os dados públicos da Receita (receita.py) e a
pessoa só confere. O que é exigido para salvar é da conta (CadastroDeEmpresas): o
administrador escolhe em Configurações. O nome é sempre exigido.

Estas regras valem para o cadastro feito à mão. As empresas que entram por outros caminhos
(Speedio, formulário de página, planilha) não passam por aqui.
"""

import logging

from django.core.cache import cache

from . import receita
from .models import CAMPOS_EXIGIVEIS, CadastroDeEmpresas, Empresa, Pessoa

registro = logging.getLogger("prospecsell")

CONSULTAS_POR_JANELA = 30
JANELA_SEGUNDOS = 10 * 60
ESPERA_AO_SALVAR = 4  # segundos por fonte: salvar não pode ficar preso numa fonte lenta


def regras():
    """As regras do cadastro na conta em uso. Na primeira vez, nascem com o padrão."""
    regra, _ = CadastroDeEmpresas.objects.get_or_create()
    validos = {campo for campo, _ in CAMPOS_EXIGIVEIS}
    regra.exigidos = [campo for campo in (regra.exigidos or []) if campo in validos]
    return regra


def pode_consultar(usuario):
    """Segura quem dispara consultas demais: as fontes são gratuitas e têm limite."""
    chave = f"receita-consultas:{usuario.pk}"
    feitas = cache.get(chave, 0)
    if feitas >= CONSULTAS_POR_JANELA:
        return False
    cache.set(chave, feitas + 1, JANELA_SEGUNDOS)
    return True


def resumo(lido):
    """O que a tela mostra da consulta, já em texto."""
    def dia(valor):
        return f"{valor[8:10]}/{valor[5:7]}/{valor[:4]}" if valor else ""

    cnae = lido.get("cnae") or ""
    if len(cnae) == 7:
        cnae = f"{cnae[:4]}-{cnae[4]}/{cnae[5:]}"
    regime = "MEI" if lido.get("mei") else ("Simples Nacional" if lido.get("simples") else ("Fora do Simples" if lido.get("simples") is False else ""))
    capital = ""
    if lido.get("capital_social"):
        inteiro, _, centavos = lido["capital_social"].partition(".")
        capital = "R$ " + f"{int(inteiro):,}".replace(",", ".") + "," + (centavos or "00")
    situacao = lido.get("na_receita") or ""
    return {
        "razao_social": lido.get("razao_social") or "",
        "na_receita": Empresa.NaReceita(situacao).label if situacao else "",
        "ativa": situacao == Empresa.NaReceita.ATIVA,
        "abertura": dia(lido.get("abertura")),
        "tipo": {True: "Matriz", False: "Filial"}.get(lido.get("matriz"), ""),
        "natureza_juridica": lido.get("natureza_juridica") or "",
        "porte": lido.get("porte_texto") or "",
        "atividade": " · ".join(p for p in (cnae, lido.get("setor") or "") if p),
        "regime": regime,
        "capital_social": capital,
        "socios": [" — ".join(p for p in (s.get("nome"), s.get("cargo")) if p) for s in lido.get("socios") or []],
        "fonte": lido.get("fonte") or "",
    }


def da_empresa(empresa):
    """O que a empresa tem guardado da Receita, no formato do resumo. None se nunca foi consultada."""
    if not empresa.receita_em:
        return None
    guardado = empresa.receita if isinstance(empresa.receita, dict) else {}
    return resumo(
        {
            "razao_social": "",  # já aparece nos dados da empresa
            "na_receita": empresa.na_receita,
            "abertura": empresa.abertura.isoformat() if empresa.abertura else "",
            "matriz": empresa.matriz,
            "natureza_juridica": empresa.natureza_juridica,
            "porte_texto": guardado.get("porte_texto") or "",
            "cnae": empresa.cnae,
            "setor": guardado.get("setor") or "",
            "simples": empresa.simples,
            "mei": empresa.mei,
            "capital_social": str(empresa.capital_social) if empresa.capital_social is not None else "",
            "socios": [s for s in guardado.get("socios") or [] if isinstance(s, dict)],
            "fonte": guardado.get("fonte") or "",
        }
    )


def com_a_receita(empresa, pode_buscar=True):
    """Depois de salvar pelo formulário: guarda na empresa o que a Receita informa.

    Se a tela já tinha buscado (está guardado), o formulário é a palavra final e só entram os
    dados que não se digitam. Se não tinha, busca agora e completa o que ficou vazio.
    Nunca impede o cadastro: fonte fora do ar só deixa a empresa sem os dados da Receita.
    Devolve o que foi lido, ou None.
    """
    if not empresa.cnpj:
        return None
    lido, completar = receita.guardada(empresa.cnpj), False
    if lido is None and pode_buscar:
        try:
            lido, completar = receita.consultar(empresa.cnpj, espera=ESPERA_AO_SALVAR), True
        except receita.Erro:
            return None
        except Exception:  # noqa: BLE001 - a consulta nunca derruba o cadastro
            registro.exception("Falha ao consultar o CNPJ da empresa %s", empresa.pk)
            return None
    if lido is None:
        return None
    receita.aplicar(empresa, lido, completar=completar)
    empresa.save()
    return lido


def sem_a_receita(empresa):
    """O CNPJ saiu ou mudou e não há consulta nova: os dados antigos não valem mais."""
    empresa.cnae = empresa.natureza_juridica = empresa.na_receita = ""
    empresa.abertura = empresa.capital_social = empresa.simples = empresa.mei = empresa.matriz = empresa.receita_em = None
    empresa.receita = {}
    empresa.save()


def socios_como_pessoas(empresa, lido):
    """Os sócios que são pessoas viram pessoas da empresa, com o cargo. Devolve quantas entraram."""
    ja_tem = {nome.strip().lower() for nome in empresa.pessoas.values_list("nome", flat=True)}
    criadas = 0
    for socio in (lido or {}).get("socios") or []:
        nome = (socio.get("nome") or "").strip()[:160]
        if not nome or not socio.get("pessoa") or nome.lower() in ja_tem:
            continue
        Pessoa.objects.create(empresa=empresa, nome=nome, cargo=(socio.get("cargo") or "")[:120])
        ja_tem.add(nome.lower())
        criadas += 1
    return criadas
