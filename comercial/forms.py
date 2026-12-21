import re
from datetime import datetime
from decimal import Decimal, InvalidOperation

from django import forms
from django.utils import timezone

from nucleo.formularios import Estilo

from . import cnpj as regras_cnpj
from .models import CAMPOS_EXIGIVEIS, EXIGIVEIS, Atividade, CadastroDeEmpresas, Empresa, Etapa, Funil, MotivoDePerda, Negocio, Pessoa


class CampoDinheiro(forms.CharField):
    """Aceita 12500, 12.500, 12.500,00 e 12500.00. Devolve Decimal ou None."""

    def __init__(self, **kwargs):
        kwargs.setdefault("required", False)
        super().__init__(**kwargs)
        self.widget.attrs.setdefault("maxlength", 24)
        self.widget.attrs.setdefault("inputmode", "decimal")
        self.widget.attrs.setdefault("placeholder", "0,00")

    def to_python(self, valor):
        texto = (super().to_python(valor) or "").replace("R$", "").replace(" ", "")
        if not texto:
            return None
        if "," in texto:
            texto = texto.replace(".", "").replace(",", ".")
        elif re.fullmatch(r"\d{1,3}(\.\d{3})+", texto):
            texto = texto.replace(".", "")
        try:
            numero = Decimal(texto).quantize(Decimal("0.01"))
        except (InvalidOperation, ValueError):
            raise forms.ValidationError("Informe um valor em reais, como 12.500,00.")
        if numero < 0 or numero >= Decimal("1000000000000"):
            raise forms.ValidationError("Informe um valor entre zero e 999 bilhões.")
        return numero

    def prepare_value(self, valor):
        if isinstance(valor, Decimal):
            inteiro, centavos = divmod(int(valor * 100), 100)
            return f"{inteiro:,}".replace(",", ".") + f",{centavos:02d}"
        return valor


class EmpresaForm(Estilo, forms.ModelForm):
    """O cadastro manual de empresa. O CNPJ vem primeiro: é por ele que a tela busca o resto.

    regras: o CadastroDeEmpresas da conta, que diz o que é exigido para salvar.
    """

    responsavel = forms.ModelChoiceField(
        label="Responsável pela carteira", queryset=None, required=False, empty_label="Sem responsável"
    )
    socios = forms.BooleanField(
        label="Cadastrar os sócios como pessoas da empresa",
        required=False,
        help_text="Entram com o nome e o cargo que constam na Receita, sem e-mail nem telefone.",
    )

    class Meta:
        model = Empresa
        fields = [
            "cnpj", "inscricao_estadual", "nome", "razao_social", "situacao", "porte", "funcionarios", "setor",
            "cep", "logradouro", "numero", "complemento", "bairro", "cidade", "uf",
            "telefone", "email", "site", "observacoes",
        ]  # fmt: skip
        widgets = {
            "cnpj": forms.TextInput(attrs={"maxlength": 18, "placeholder": "00.000.000/0000-00", "autocomplete": "off", "inputmode": "text"}),
            "inscricao_estadual": forms.TextInput(attrs={"inputmode": "numeric", "autocomplete": "off"}),
            "cep": forms.TextInput(attrs={"maxlength": 9, "placeholder": "00000-000", "inputmode": "numeric"}),
            "telefone": forms.TextInput(attrs={"inputmode": "tel"}),
            "observacoes": forms.Textarea(attrs={"rows": 3}),
        }

    def __init__(self, *args, vendedores, escolhe_responsavel, regras=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.regras = regras
        # No banco ficam só os 14 caracteres do CNPJ e os 8 do CEP; na tela, eles vêm com a pontuação.
        for campo, tamanho in (("cnpj", 18), ("cep", 9)):
            self.fields[campo].max_length = tamanho
            self.fields[campo].validators = []
            self.fields[campo].widget.attrs["maxlength"] = tamanho
        if escolhe_responsavel:
            self.fields["responsavel"].queryset = vendedores
            self.fields["responsavel"].initial = self.instance.responsavel_id
        else:
            del self.fields["responsavel"]
        if self.instance.pk:
            del self.fields["socios"]
            if self.instance.cnpj:
                self.initial["cnpj"] = regras_cnpj.formatar(self.instance.cnpj)
            if len(self.instance.cep) == 8:
                self.initial["cep"] = f"{self.instance.cep[:5]}-{self.instance.cep[5:]}"
        # A opção vazia das listas, em português.
        for campo, vazio in (("porte", "Não informado"), ("funcionarios", "Não informado"), ("uf", "Escolha")):
            self.fields[campo].choices = [("", vazio)] + [o for o in self.fields[campo].choices if o[0] != ""]
        nomes = dict(CAMPOS_EXIGIVEIS)
        for campo in getattr(regras, "exigidos", None) or []:
            if campo in self.fields:
                self.fields[campo].required = True
                self.fields[campo].error_messages["required"] = f"Preencha o campo {nomes[campo]}: esta conta exige no cadastro."

    def clean_cnpj(self):
        cnpj = regras_cnpj.limpar(self.cleaned_data.get("cnpj"))
        if not cnpj:
            return ""
        if not regras_cnpj.valido(cnpj):
            raise forms.ValidationError("CNPJ inválido. Confira os números.")
        if Empresa.objects.filter(cnpj=cnpj).exclude(pk=self.instance.pk).exists():
            raise forms.ValidationError("Já existe uma empresa com este CNPJ nesta conta.")
        return cnpj

    def clean_cep(self):
        cep = re.sub(r"\D", "", self.cleaned_data.get("cep") or "")
        if cep and len(cep) != 8:
            raise forms.ValidationError("O CEP tem 8 números.")
        return cep

    def clean_email(self):
        return (self.cleaned_data.get("email") or "").strip().lower()

    def clean(self):
        dados = super().clean()
        if getattr(self.regras, "contato_exigido", False) and not self.errors.get("telefone") and not self.errors.get("email"):
            if not dados.get("telefone") and not dados.get("email"):
                self.add_error("telefone", "Informe o telefone ou o e-mail: esta conta exige um meio de contato.")
        return dados

    def save(self, commit=True):
        if "responsavel" in self.fields:
            self.instance.responsavel = self.cleaned_data["responsavel"]
        return super().save(commit)


class CadastroDeEmpresasForm(Estilo, forms.ModelForm):
    """O que a conta exige no cadastro manual de empresa."""

    exigidos = forms.MultipleChoiceField(
        label="Campos exigidos para salvar",
        choices=CAMPOS_EXIGIVEIS,
        required=False,
        widget=forms.CheckboxSelectMultiple,
        help_text="O nome é sempre exigido. Quanto mais campos, mais completo o cadastro e mais demorado cadastrar.",
    )

    class Meta:
        model = CadastroDeEmpresas
        fields = ["consultar_receita", "exigidos", "contato_exigido"]


class PessoaForm(Estilo, forms.ModelForm):
    class Meta:
        model = Pessoa
        fields = ["nome", "cargo", "email", "telefone", "observacoes"]
        widgets = {"observacoes": forms.Textarea(attrs={"rows": 3})}


class NegocioForm(Estilo, forms.ModelForm):
    """Criar e editar negócio. A etapa só se escolhe ao criar; depois, o negócio é movido."""

    empresa = forms.ModelChoiceField(label="Empresa", queryset=None, empty_label="Escolha a empresa")
    pessoa = forms.ModelChoiceField(
        label="Pessoa principal", queryset=None, required=False, empty_label="Sem pessoa definida"
    )
    etapa = forms.ChoiceField(label="Funil e etapa")
    responsavel = forms.ModelChoiceField(
        label="Responsável", queryset=None, required=False, empty_label="Sem responsável"
    )
    valor = CampoDinheiro(label="Valor (R$)")

    class Meta:
        model = Negocio
        fields = ["titulo", "fechamento_previsto", "origem", "observacoes"]
        widgets = {
            "fechamento_previsto": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
            "observacoes": forms.Textarea(attrs={"rows": 3}),
        }

    ordem = ["titulo", "empresa", "pessoa", "etapa", "responsavel", "valor",
             "fechamento_previsto", "origem", "observacoes"]  # fmt: skip

    def __init__(self, *args, empresas, pessoas, vendedores, escolhe_responsavel, **kwargs):
        super().__init__(*args, **kwargs)
        negocio = self.instance
        self.fields["empresa"].queryset = empresas
        self.fields["pessoa"].queryset = pessoas.select_related("empresa")
        self.fields["pessoa"].label_from_instance = lambda p: f"{p.nome} ({p.empresa.nome})"
        self.fields["valor"].initial = negocio.valor
        # O vazio do select de escolhas vem em inglês do Django.
        self.fields["origem"].choices = [("", "Sem origem")] + [
            (v, r) for v, r in self.fields["origem"].choices if v
        ]

        if negocio.pk:
            del self.fields["etapa"]
            self.fields["empresa"].initial = negocio.empresa_id
            self.fields["pessoa"].initial = negocio.pessoa_id
        else:
            self._etapas = {}
            grupos = []
            for funil in Funil.objects.filter(ativo=True).prefetch_related("etapas"):
                etapas = sorted(funil.etapas.all(), key=lambda e: (e.ordem, e.pk))
                for etapa in etapas:
                    self._etapas[str(etapa.pk)] = etapa
                grupos.append((funil.nome, [(str(e.pk), e.nome) for e in etapas]))
            self.fields["etapa"].choices = grupos

        if escolhe_responsavel:
            self.fields["responsavel"].queryset = vendedores
            self.fields["responsavel"].initial = negocio.responsavel_id
        else:
            del self.fields["responsavel"]

        self.order_fields(self.ordem)

    def clean_etapa(self):
        return self._etapas[self.cleaned_data["etapa"]]

    def clean(self):
        dados = super().clean()
        empresa, pessoa = dados.get("empresa"), dados.get("pessoa")
        if empresa and pessoa and pessoa.empresa_id != empresa.pk:
            self.add_error("pessoa", "Essa pessoa é de outra empresa.")
        return dados

    def save(self, commit=True):
        negocio = self.instance
        dados = self.cleaned_data
        negocio.empresa = dados["empresa"]
        negocio.pessoa = dados.get("pessoa")
        negocio.valor = dados.get("valor")
        if "etapa" in dados:
            negocio.etapa = dados["etapa"]
            negocio.funil = dados["etapa"].funil
        if "responsavel" in self.fields:
            negocio.responsavel = dados["responsavel"]
        return super().save(commit)


class PerderForm(Estilo, forms.Form):
    motivo = forms.ModelChoiceField(label="Motivo da perda", queryset=None, empty_label="Escolha o motivo")
    detalhe = forms.CharField(label="Detalhe (opcional)", max_length=300, required=False)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["motivo"].queryset = MotivoDePerda.objects.filter(ativo=True)


class FunilForm(Estilo, forms.ModelForm):
    class Meta:
        model = Funil
        fields = ["nome", "ativo"]


class NovoFunilForm(Estilo, forms.Form):
    nome = forms.CharField(label="Nome do funil", max_length=80)


class EtapaForm(Estilo, forms.ModelForm):
    campos_exigidos = forms.MultipleChoiceField(
        label="Para avançar desta etapa, o negócio precisa ter",
        choices=list(EXIGIVEIS.items()),
        required=False,
        widget=forms.CheckboxSelectMultiple,
    )

    atividades_exigidas = forms.MultipleChoiceField(
        label="E estas atividades feitas",
        choices=Atividade.Tipo.choices,
        required=False,
        widget=forms.CheckboxSelectMultiple,
    )

    class Meta:
        model = Etapa
        fields = [
            "nome", "probabilidade", "prazo_dias", "objetivo", "o_que_fazer",
            "campos_exigidos", "atividades_exigidas",
        ]  # fmt: skip
        widgets = {"o_que_fazer": forms.Textarea(attrs={"rows": 3})}


class MotivoForm(Estilo, forms.ModelForm):
    class Meta:
        model = MotivoDePerda
        fields = ["nome"]
        labels = {"nome": "Novo motivo"}


class AtividadeForm(Estilo, forms.ModelForm):
    """Criar e editar atividade. Com negócio escolhido, a empresa é a do negócio."""

    data = forms.DateField(label="Dia", widget=forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"))
    hora = forms.TimeField(label="Hora", widget=forms.TimeInput(attrs={"type": "time"}, format="%H:%M"))
    negocio = forms.ModelChoiceField(
        label="Negócio", queryset=None, required=False, empty_label="Sem negócio (só a empresa)"
    )
    empresa = forms.ModelChoiceField(
        label="Empresa", queryset=None, required=False, empty_label="Escolha a empresa"
    )
    pessoa = forms.ModelChoiceField(
        label="Pessoa", queryset=None, required=False, empty_label="Sem pessoa definida"
    )
    responsavel = forms.ModelChoiceField(label="Responsável", queryset=None, empty_label=None)

    class Meta:
        model = Atividade
        fields = ["tipo", "titulo", "duracao_min", "descricao"]
        widgets = {"descricao": forms.Textarea(attrs={"rows": 3})}

    ordem = ["tipo", "titulo", "data", "hora", "duracao_min", "negocio", "empresa", "pessoa",
             "responsavel", "descricao"]  # fmt: skip

    def __init__(self, *args, negocios, empresas, pessoas, vendedores, escolhe_responsavel, **kwargs):
        super().__init__(*args, **kwargs)
        atividade = self.instance
        self.fields["negocio"].queryset = negocios.select_related("empresa")
        self.fields["negocio"].label_from_instance = lambda n: f"{n.titulo} ({n.empresa.nome})"
        self.fields["empresa"].queryset = empresas
        self.fields["pessoa"].queryset = pessoas.select_related("empresa")
        self.fields["pessoa"].label_from_instance = lambda p: f"{p.nome} ({p.empresa.nome})"
        self.fields["duracao_min"].widget.attrs.update({"min": 5, "step": 5, "placeholder": "30"})

        if atividade.pk:
            inicio = timezone.localtime(atividade.inicio)
            self.fields["data"].initial = inicio.date()
            self.fields["hora"].initial = inicio.time()
            self.fields["negocio"].initial = atividade.negocio_id
            self.fields["empresa"].initial = atividade.empresa_id
            self.fields["pessoa"].initial = atividade.pessoa_id

        if escolhe_responsavel:
            self.fields["responsavel"].queryset = vendedores
            self.fields["responsavel"].initial = atividade.responsavel_id
        else:
            del self.fields["responsavel"]
        self.order_fields(self.ordem)

    def clean_duracao_min(self):
        minutos = self.cleaned_data.get("duracao_min")
        if minutos is not None and not 1 <= minutos <= 24 * 60:
            raise forms.ValidationError("Informe a duração em minutos, até 24 horas.")
        return minutos

    def clean(self):
        dados = super().clean()
        negocio, empresa, pessoa = dados.get("negocio"), dados.get("empresa"), dados.get("pessoa")
        if negocio:
            empresa = dados["empresa"] = negocio.empresa
        if not empresa and not self.errors.get("empresa"):
            self.add_error("empresa", "Escolha o negócio ou a empresa.")
        if empresa and pessoa and pessoa.empresa_id != empresa.pk:
            self.add_error("pessoa", "Essa pessoa é de outra empresa.")
        if dados.get("data") and dados.get("hora"):
            dados["inicio"] = timezone.make_aware(
                datetime.combine(dados["data"], dados["hora"]), timezone.get_current_timezone()
            )
        return dados

    def save(self, commit=True):
        atividade, dados = self.instance, self.cleaned_data
        atividade.inicio = dados["inicio"]
        atividade.negocio = dados.get("negocio")
        atividade.empresa = dados["empresa"]
        atividade.pessoa = dados.get("pessoa")
        if "responsavel" in self.fields:
            atividade.responsavel = dados["responsavel"]
        return super().save(commit)


class ConcluirForm(Estilo, forms.Form):
    resultado = forms.CharField(
        label="Resultado",
        required=False,
        max_length=2000,
        widget=forms.Textarea(attrs={"rows": 3, "placeholder": "O que ficou combinado ou o que aconteceu"}),
    )
