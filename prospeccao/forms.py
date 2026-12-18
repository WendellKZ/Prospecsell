from django import forms

from nucleo.formularios import Estilo

from . import servicos
from .models import Conexao


class ConectarForm(Estilo, forms.Form):
    """Os dois tokens gerados no painel da Speedio. Entram e nunca mais aparecem na tela."""

    token = forms.CharField(
        label="Token",
        max_length=4000,
        widget=forms.PasswordInput(attrs={"autocomplete": "off"}),
    )
    renovacao = forms.CharField(
        label="Token de renovação (refresh token)",
        max_length=4000,
        widget=forms.PasswordInput(attrs={"autocomplete": "off"}),
        help_text="Com ele o sistema renova o token sozinho a cada hora.",
    )


class OpcoesForm(Estilo, forms.ModelForm):
    class Meta:
        model = Conexao
        fields = ["teto_mensal", "ao_cadastrar", "decisores_no_marketing"]


class _Destino(forms.Form):
    """Para onde vão as empresas novas de uma leva."""

    responsavel = forms.ModelChoiceField(
        label="Responsável pelas empresas novas", queryset=None, required=False, empty_label="Sem responsável"
    )
    criar_negocio = forms.BooleanField(
        label="Criar um negócio de prospecção para cada empresa nova", required=False
    )

    def __init__(self, *args, vendedores, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["responsavel"].queryset = vendedores
        self.fields["responsavel"].label_from_instance = lambda u: u.nome or u.email


class CnpjsForm(Estilo, _Destino):
    nome = forms.CharField(label="Nome da leva", max_length=120, required=False, help_text="Opcional. Ajuda a achar depois.")
    cnpjs = forms.CharField(
        label="CNPJs",
        required=False,
        widget=forms.Textarea(attrs={"rows": 6, "placeholder": "Um por linha, com ou sem pontuação"}),
    )
    planilha = forms.FileField(
        label="Ou uma planilha (CSV)", required=False, help_text="Os CNPJs podem estar em qualquer coluna. Até 2 MB."
    )
    field_order = ["nome", "cnpjs", "planilha", "responsavel", "criar_negocio"]

    def clean(self):
        dados = super().clean()
        arquivo = dados.get("planilha")
        if arquivo and arquivo.size > 2 * 1024 * 1024:
            self.add_error("planilha", "A planilha pode ter até 2 MB.")
            return dados
        if arquivo:
            validos, invalidos = servicos.cnpjs_da_planilha(arquivo.read())
            dados["origem"] = "planilha"
        else:
            validos, invalidos = servicos.cnpjs_do_texto(dados.get("cnpjs", ""))
            dados["origem"] = "colados"
        if not validos:
            raise forms.ValidationError(
                "Nenhum CNPJ válido encontrado." + (f" {invalidos} não passaram na conferência dos dígitos." if invalidos else "")
            )
        dados["validos"], dados["invalidos"] = validos, invalidos
        return dados


class ListaForm(Estilo, _Destino):
    lista = forms.CharField(widget=forms.HiddenInput, max_length=80)
    nome = forms.CharField(widget=forms.HiddenInput, max_length=120, required=False)
