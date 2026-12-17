from django import forms

from identidade.models import Conta, Vinculo, normalizar_email
from nucleo.formularios import Estilo


class _Limites:
    """Os limites começam em 1 também no campo do navegador."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for nome in ("limite_usuarios", "limite_contatos"):
            self.fields[nome].widget.attrs["min"] = 1


class NovaContaForm(_Limites, Estilo, forms.ModelForm):
    email_admin = forms.EmailField(
        label="E-mail do primeiro administrador",
        help_text="Essa pessoa recebe o convite e cuida da conta daí em diante.",
    )

    class Meta:
        model = Conta
        fields = ["nome", "identificador", "plano", "limite_usuarios", "limite_contatos"]

    def clean_email_admin(self):
        return normalizar_email(self.cleaned_data["email_admin"])


class EditarContaForm(_Limites, Estilo, forms.ModelForm):
    class Meta:
        model = Conta
        fields = ["nome", "plano", "limite_usuarios", "limite_contatos"]

    def clean_limite_usuarios(self):
        limite = self.cleaned_data["limite_usuarios"]
        ativos = Vinculo.objects.filter(conta=self.instance, ativo=True).count()
        if limite < ativos:
            raise forms.ValidationError(
                f"A conta tem {ativos} pessoas ativas. O limite não pode ficar abaixo disso."
            )
        return limite


class SuspenderForm(Estilo, forms.Form):
    motivo = forms.CharField(label="Motivo", max_length=200)


class ConviteAdminForm(Estilo, forms.Form):
    email = forms.EmailField(label="E-mail")

    def clean_email(self):
        return normalizar_email(self.cleaned_data["email"])


class ExcluirForm(Estilo, forms.Form):
    confirmar = forms.CharField(label="Digite o identificador da conta para confirmar")

    def __init__(self, *args, conta=None, **kwargs):
        self.conta = conta
        super().__init__(*args, **kwargs)

    def clean_confirmar(self):
        valor = self.cleaned_data["confirmar"].strip()
        if valor != self.conta.identificador:
            raise forms.ValidationError("O identificador não confere. Nada foi excluído.")
        return valor
