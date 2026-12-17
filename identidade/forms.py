from django import forms
from django.contrib.auth import password_validation
from django.contrib.auth.forms import PasswordChangeForm, PasswordResetForm, SetPasswordForm

from nucleo.formularios import Estilo

from .models import Conta, Usuario, Vinculo, normalizar_email


class EntrarForm(Estilo, forms.Form):
    email = forms.EmailField(
        label="E-mail",
        widget=forms.EmailInput(attrs={"autocomplete": "username", "autofocus": True}),
    )
    senha = forms.CharField(
        label="Senha",
        strip=False,
        widget=forms.PasswordInput(attrs={"autocomplete": "current-password"}),
    )

    def clean_email(self):
        return normalizar_email(self.cleaned_data["email"])


class NovaPessoaForm(Estilo, forms.Form):
    """Quem aceita um convite e ainda não tem cadastro."""

    nome = forms.CharField(
        label="Seu nome", max_length=120, widget=forms.TextInput(attrs={"autocomplete": "name"})
    )
    senha = forms.CharField(
        label="Crie uma senha",
        strip=False,
        widget=forms.PasswordInput(attrs={"autocomplete": "new-password"}),
        help_text="Pelo menos 10 caracteres. Evite senhas óbvias ou só com números.",
    )
    confirmar = forms.CharField(
        label="Repita a senha",
        strip=False,
        widget=forms.PasswordInput(attrs={"autocomplete": "new-password"}),
    )

    def __init__(self, *args, email="", **kwargs):
        self.email = email
        super().__init__(*args, **kwargs)

    def clean(self):
        dados = super().clean()
        senha, confirmar = dados.get("senha"), dados.get("confirmar")
        if senha and confirmar and senha != confirmar:
            self.add_error("confirmar", "As duas senhas não são iguais.")
        if senha:
            provisorio = Usuario(email=self.email, nome=dados.get("nome", ""))
            try:
                password_validation.validate_password(senha, provisorio)
            except forms.ValidationError as erro:
                self.add_error("senha", erro)
        return dados


class MeusDadosForm(Estilo, forms.ModelForm):
    class Meta:
        model = Usuario
        fields = ["nome"]
        labels = {"nome": "Nome"}


class TrocarSenhaForm(Estilo, PasswordChangeForm):
    pass


class PedirSenhaForm(Estilo, PasswordResetForm):
    pass


class NovaSenhaForm(Estilo, SetPasswordForm):
    pass


class ConviteForm(Estilo, forms.Form):
    email = forms.EmailField(label="E-mail da pessoa")
    perfil = forms.ChoiceField(
        label="Perfil", choices=Vinculo.Perfil.choices, initial=Vinculo.Perfil.VENDEDOR
    )

    def clean_email(self):
        return normalizar_email(self.cleaned_data["email"])


class ContaForm(Estilo, forms.ModelForm):
    """O que o administrador da conta pode mudar. Plano e limites são da plataforma."""

    class Meta:
        model = Conta
        fields = ["nome"]
        labels = {"nome": "Nome da conta"}
