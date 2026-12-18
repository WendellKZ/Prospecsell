import json
import time

from django import forms
from django.core import signing
from django.core.exceptions import ValidationError

from nucleo.formularios import Estilo

from . import blocos as regras
from .models import CAMPOS, Formulario, Pagina

SAL_DA_FICHA = "prospecsell.paginas.envio"
# Menos que isto entre abrir a página e enviar: quase sempre é robô.
SEGUNDOS_MINIMOS = 2
VALIDADE_DA_FICHA = 60 * 60 * 24


class AssistenteForm(Estilo, forms.Form):
    """As respostas que o assistente usa para montar a página."""

    nome = forms.CharField(label="Nome da página", max_length=80, help_text="Só a equipe vê. Ex.: Guia da frota, campanha de janeiro.")
    objetivo = forms.ChoiceField(label="O que a página precisa conseguir", choices=Pagina.Objetivo.choices)
    oferta = forms.CharField(
        label="O que a página oferece",
        max_length=200,
        help_text="O nome do material, do evento, do produto ou do serviço. Ex.: Guia de organização da frota.",
    )
    publico = forms.CharField(
        label="Para quem é",
        max_length=160,
        required=False,
        help_text="No plural e sem artigo. Ex.: donos de pequenas transportadoras.",
    )
    tom = forms.ChoiceField(label="Tom dos textos", choices=Pagina.Tom.choices, initial=Pagina.Tom.DIRETO)
    tema = forms.ChoiceField(label="Cor da página", choices=Pagina.Tema.choices, initial=Pagina.Tema.INDIGO)
    formulario = forms.ModelChoiceField(
        label="Formulário",
        queryset=None,
        required=False,
        empty_label="Criar o formulário recomendado para o objetivo",
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["formulario"].queryset = Formulario.objects.all()


class PaginaForm(Estilo, forms.ModelForm):
    formulario = forms.ModelChoiceField(label="Formulário", queryset=None, required=False, empty_label="Escolha o formulário")
    blocos = forms.CharField(widget=forms.HiddenInput, required=False)
    endereco = forms.RegexField(
        label="Endereço",
        max_length=60,
        regex=r"^[a-z0-9]+(?:-[a-z0-9]+)*$",
        error_messages={"invalid": "Use letras minúsculas, números e hífen (ex.: guia-de-frota)."},
        help_text="O fim do link da página. Letras minúsculas, números e hífen.",
    )

    class Meta:
        model = Pagina
        fields = ["nome", "endereco", "tema", "titulo_busca", "descricao_busca"]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["formulario"].queryset = Formulario.objects.all()
        self.fields["formulario"].initial = self.instance.formulario_id
        self.order_fields(["nome", "endereco", "formulario", "tema", "titulo_busca", "descricao_busca", "blocos"])

    def clean_endereco(self):
        endereco = self.cleaned_data["endereco"]
        if Pagina.objects.filter(endereco=endereco).exclude(pk=self.instance.pk).exists():
            raise ValidationError("Já existe uma página com este endereço nesta conta.")
        return endereco

    def clean_blocos(self):
        try:
            lista = json.loads(self.cleaned_data.get("blocos") or "[]")
        except ValueError:
            raise ValidationError("O conteúdo não foi entendido. Recarregue a página e tente de novo.")
        return regras.limpar(lista)

    def save(self, commit=True):
        self.instance.blocos = self.cleaned_data["blocos"]
        self.instance.formulario = self.cleaned_data["formulario"]
        return super().save(commit)


class FormularioForm(Estilo, forms.ModelForm):
    campos = forms.MultipleChoiceField(
        label="Além do e-mail, pedir",
        choices=list(CAMPOS.items()),
        required=False,
        widget=forms.CheckboxSelectMultiple,
    )
    obrigatorios = forms.MultipleChoiceField(
        label="Destes, são obrigatórios",
        choices=list(CAMPOS.items()),
        required=False,
        widget=forms.CheckboxSelectMultiple,
    )

    class Meta:
        model = Formulario
        fields = [
            "nome",
            "campos",
            "obrigatorios",
            "texto_botao",
            "texto_consentimento",
            "consentimento_obrigatorio",
            "mensagem_sucesso",
            "etiqueta",
        ]

    def clean(self):
        dados = super().clean()
        campos = dados.get("campos") or []
        dados["campos"] = [c for c in CAMPOS if c in campos]
        dados["obrigatorios"] = [c for c in dados["campos"] if c in (dados.get("obrigatorios") or [])]
        return dados


def nova_ficha():
    """Marca a hora em que o formulário foi mostrado, assinada."""
    return signing.dumps(int(time.time()), salt=SAL_DA_FICHA)


class EnvioForm(forms.Form):
    """O formulário que o visitante preenche. Os campos vêm do Formulario escolhido na página."""

    email = forms.EmailField(label="E-mail", max_length=254)
    # Isca: fica fora da tela. Gente não preenche; robô costuma preencher.
    site = forms.CharField(required=False, max_length=200)
    ficha = forms.CharField(widget=forms.HiddenInput)

    def __init__(self, formulario, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.formulario = formulario
        obrigatorios = set(formulario.obrigatorios or [])
        tamanhos = {"nome": 160, "telefone": 40, "empresa": 160, "cargo": 120, "mensagem": 2000}
        ordem = []
        for chave in formulario.campos_ordenados:
            widget = forms.Textarea(attrs={"rows": 4}) if chave == "mensagem" else forms.TextInput
            self.fields[chave] = forms.CharField(
                label=CAMPOS[chave], max_length=tamanhos[chave], required=chave in obrigatorios, widget=widget
            )
            ordem.append(chave)
        self.fields["consentimento"] = forms.BooleanField(
            label=formulario.texto_consentimento, required=formulario.consentimento_obrigatorio
        )
        # O nome vem antes do e-mail, como as pessoas esperam.
        antes = [c for c in ordem if c == "nome"]
        depois = [c for c in ordem if c != "nome"]
        self.order_fields(antes + ["email"] + depois + ["consentimento", "site", "ficha"])
        preenchimento = {"nome": "name", "email": "email", "telefone": "tel", "empresa": "organization", "cargo": "organization-title"}
        for chave, campo in self.fields.items():
            if chave in ("consentimento", "site", "ficha"):
                continue
            campo.widget.attrs["class"] = "pg-entrada"
            if chave in preenchimento:
                campo.widget.attrs["autocomplete"] = preenchimento[chave]
            if campo.required:
                campo.widget.attrs["required"] = True
        self.fields["email"].widget.attrs["inputmode"] = "email"
        if "telefone" in self.fields:
            self.fields["telefone"].widget.attrs["inputmode"] = "tel"
        self.fields["site"].widget.attrs.update({"tabindex": "-1", "autocomplete": "off"})
        self.fields["consentimento"].error_messages["required"] = "Marque a caixa para enviar."

    @property
    def visiveis(self):
        return [self[c] for c in self.fields if c not in ("consentimento", "site", "ficha")]

    def clean(self):
        dados = super().clean()
        if dados.get("site"):
            raise ValidationError("Não foi possível enviar. Recarregue a página e tente de novo.", code="robo")
        try:
            mostrado = signing.loads(dados.get("ficha") or "", salt=SAL_DA_FICHA, max_age=VALIDADE_DA_FICHA)
        except signing.BadSignature:
            raise ValidationError("A página ficou aberta por muito tempo. Recarregue e envie de novo.", code="ficha")
        if time.time() - int(mostrado) < SEGUNDOS_MINIMOS:
            raise ValidationError("Envio rápido demais. Confira os dados e envie de novo.", code="rapido")
        return dados

    def dados(self):
        """Só o que a pessoa preencheu, com espaços aparados."""
        limpos = {"email": self.cleaned_data["email"].strip().lower()}
        for chave in self.formulario.campos_ordenados:
            valor = (self.cleaned_data.get(chave) or "").strip()
            if chave != "mensagem":
                valor = " ".join(valor.split())
            if valor:
                limpos[chave] = valor
        return limpos
