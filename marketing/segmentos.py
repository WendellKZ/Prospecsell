"""Segmentos: regras combinadas que escolhem contatos.

Cada regra vira um filtro por "o contato está nesta lista" (pk__in), para que
regras sobre etiquetas, e-mails e negócios possam ser combinadas sem uma
atrapalhar a outra.
"""

from datetime import timedelta

from django.core.exceptions import ValidationError
from django.db.models import Q
from django.utils import timezone

from comercial.models import Empresa, Negocio

from .models import Contato, Envio, Etiqueta, Marcacao, Segmento

MAXIMO_DE_REGRAS = 12
UFS = [uf for uf, _ in Empresa._meta.get_field("uf").choices]

# chave -> (rótulo, tipo do valor). Tipos: texto, dias, etiqueta, nenhum ou uma lista de opções.
REGRAS = {
    "etiqueta": ("Tem a etiqueta", "etiqueta"),
    "sem_etiqueta": ("Não tem a etiqueta", "etiqueta"),
    "origem": ("Origem do contato é", list(Contato.Origem.choices)),
    "base_legal": ("Base legal é", list(Contato.BaseLegal.choices)),
    "cargo": ("Cargo contém", "texto"),
    "dominio": ("E-mail termina com", "texto"),
    "pontos_min": ("Tem pelo menos (pontos)", "pontos"),
    "criado_dias": ("Entrou na base nos últimos (dias)", "dias"),
    "abriu_dias": ("Abriu um e-mail nos últimos (dias)", "dias"),
    "clicou_dias": ("Clicou em um e-mail nos últimos (dias)", "dias"),
    "nao_abriu_dias": ("Não abriu nenhum e-mail nos últimos (dias)", "dias"),
    "nunca_recebeu": ("Nunca recebeu e-mail", "nenhum"),
    "empresa_setor": ("Setor da empresa contém", "texto"),
    "empresa_uf": ("Estado da empresa é", [(uf, uf) for uf in UFS]),
    "empresa_porte": ("Porte da empresa é", list(Empresa.Porte.choices)),
    "empresa_situacao": ("Situação da empresa é", list(Empresa.Situacao.choices)),
    "negocio_aberto": ("Tem negócio aberto no funil", "nenhum"),
    "sem_negocio_aberto": ("Não tem negócio aberto no funil", "nenhum"),
}


def definicoes():
    """As regras, no formato que a tela do segmento usa para montar os campos."""
    etiquetas = [[str(e.pk), e.nome] for e in Etiqueta.objects.all()]
    lista = []
    for chave, (rotulo, tipo) in REGRAS.items():
        if tipo == "etiqueta":
            item = {"chave": chave, "rotulo": rotulo, "tipo": "opcoes", "opcoes": etiquetas}
        elif isinstance(tipo, list):
            item = {"chave": chave, "rotulo": rotulo, "tipo": "opcoes", "opcoes": [[v, r] for v, r in tipo]}
        else:
            item = {"chave": chave, "rotulo": rotulo, "tipo": tipo}
        lista.append(item)
    return lista


def limpar(regras):
    """Confere as regras vindas da tela. Erro vira ValidationError com o motivo."""
    if not isinstance(regras, list):
        raise ValidationError("As regras não foram entendidas. Recarregue a página e tente de novo.")
    if len(regras) > MAXIMO_DE_REGRAS:
        raise ValidationError(f"O segmento pode ter até {MAXIMO_DE_REGRAS} regras.")
    limpas = []
    for n, item in enumerate(regras, 1):
        if not isinstance(item, dict) or item.get("regra") not in REGRAS:
            raise ValidationError(f"Regra {n}: escolha uma regra da lista.")
        chave = item["regra"]
        rotulo, tipo = REGRAS[chave]
        valor = str(item.get("valor") or "").strip()
        if tipo == "nenhum":
            valor = ""
        elif tipo == "texto":
            if not valor:
                raise ValidationError(f"Regra {n} ({rotulo}): escreva o texto.")
            valor = valor[:80]
        elif tipo == "dias":
            if not valor.isdigit() or not 1 <= int(valor) <= 3650:
                raise ValidationError(f"Regra {n} ({rotulo}): informe os dias, de 1 a 3650.")
            valor = str(int(valor))
        elif tipo == "pontos":
            if not valor.isdigit() or not 1 <= int(valor) <= 100:
                raise ValidationError(f"Regra {n} ({rotulo}): informe os pontos, de 1 a 100.")
            valor = str(int(valor))
        elif tipo == "etiqueta":
            if not valor.isdigit() or not Etiqueta.objects.filter(pk=int(valor)).exists():
                raise ValidationError(f"Regra {n} ({rotulo}): escolha uma etiqueta.")
        elif valor not in {v for v, _ in tipo}:
            raise ValidationError(f"Regra {n} ({rotulo}): escolha uma opção.")
        limpas.append({"regra": chave, "valor": valor})
    return limpas


def _ha(dias):
    return timezone.now() - timedelta(days=int(dias))


def _contatos(**filtros):
    return Contato.objects.filter(**filtros).values("pk")


def _filtro(chave, valor):
    if chave == "etiqueta":
        return Q(pk__in=Marcacao.objects.filter(etiqueta_id=int(valor)).values("contato_id"))
    if chave == "sem_etiqueta":
        return ~Q(pk__in=Marcacao.objects.filter(etiqueta_id=int(valor)).values("contato_id"))
    if chave == "origem":
        return Q(origem=valor)
    if chave == "base_legal":
        return Q(base_legal=valor)
    if chave == "cargo":
        return Q(cargo__icontains=valor) | Q(pk__in=_contatos(pessoa__cargo__icontains=valor))
    if chave == "dominio":
        return Q(email__iendswith=valor.lstrip("@").lower())
    if chave == "pontos_min":
        return Q(pontos__gte=int(valor))
    if chave == "criado_dias":
        return Q(criado_em__gte=_ha(valor))
    if chave == "abriu_dias":
        return Q(pk__in=Envio.objects.filter(aberto_em__gte=_ha(valor)).values("contato_id"))
    if chave == "clicou_dias":
        return Q(pk__in=Envio.objects.filter(clicado_em__gte=_ha(valor)).values("contato_id"))
    if chave == "nao_abriu_dias":
        return ~Q(pk__in=Envio.objects.filter(aberto_em__gte=_ha(valor)).values("contato_id"))
    if chave == "nunca_recebeu":
        return ~Q(pk__in=Envio.objects.filter(situacao=Envio.Situacao.ENVIADO).values("contato_id"))
    if chave == "empresa_setor":
        return Q(pk__in=_contatos(pessoa__empresa__setor__icontains=valor))
    if chave == "empresa_uf":
        return Q(pk__in=_contatos(pessoa__empresa__uf=valor))
    if chave == "empresa_porte":
        return Q(pk__in=_contatos(pessoa__empresa__porte=valor))
    if chave == "empresa_situacao":
        return Q(pk__in=_contatos(pessoa__empresa__situacao=valor))
    abertos = Negocio.objects.filter(situacao=Negocio.Situacao.ABERTO, pessoa__isnull=False).values("pessoa_id")
    com_negocio = Q(pk__in=_contatos(pessoa_id__in=abertos))
    return com_negocio if chave == "negocio_aberto" else ~com_negocio


def consulta(combinacao, regras):
    """Os contatos que cumprem as regras (já conferidas por limpar). Sem regra, todos."""
    base = Contato.objects.all()
    if not regras:
        return base
    filtros = [_filtro(r["regra"], r["valor"]) for r in regras]
    junto = filtros[0]
    for filtro in filtros[1:]:
        junto = junto | filtro if combinacao == Segmento.Combinacao.QUALQUER else junto & filtro
    return base.filter(junto)


def contatos_do(segmento):
    return consulta(segmento.combinacao, segmento.regras)


def descrever(regras):
    """As regras em texto, para a lista e a página do segmento."""
    etiquetas = None
    frases = []
    for r in regras:
        rotulo, tipo = REGRAS.get(r["regra"], ("Regra antiga", "nenhum"))
        valor = r.get("valor", "")
        if tipo == "etiqueta":
            if etiquetas is None:
                etiquetas = {str(e.pk): e.nome for e in Etiqueta.objects.all()}
            valor = etiquetas.get(valor, "etiqueta apagada")
        elif isinstance(tipo, list):
            valor = dict(tipo).get(valor, valor)
        if tipo == "dias":
            frases.append(rotulo.replace("(dias)", f"{valor} dias"))
        elif tipo == "pontos":
            frases.append(rotulo.replace("(pontos)", f"{valor} pontos"))
        elif tipo == "nenhum":
            frases.append(rotulo)
        else:
            frases.append(f"{rotulo} {valor}")
    return frases
