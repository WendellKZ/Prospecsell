import json

from django import forms
from django.core.exceptions import ValidationError

from nucleo.formularios import Estilo

from . import blocos as regras_dos_blocos
from . import segmentos, servicos
from .models import Ajustes, Campanha, Contato, Etiqueta, Fluxo, Passo, Segmento

AVISO_DA_BASE = (
    "Só cadastre quem pode receber a sua comunicação. A base legal fica guardada "
    "no contato e vai junto quando a pessoa pede os dados dela."
)


class BaseLegal(forms.Form):
    """Os dois campos de base legal, usados onde entram contatos em quantidade."""

    base_legal = forms.ChoiceField(label="Base legal", choices=Contato.BaseLegal.choices)
    base_legal_detalhe = forms.CharField(
        label="Como a base legal foi obtida",
        max_length=200,
        help_text="Ex.: marcaram a caixa no formulário do evento de março; clientes com contrato ativo.",
    )


class ContatoForm(Estilo, forms.ModelForm):
    class Meta:
        model = Contato
        fields = ["email", "nome", "telefone", "cargo", "empresa_nome", "base_legal", "base_legal_detalhe"]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["base_legal_detalhe"].required = True
        self.fields["base_legal"].choices = [("", "Escolha a base legal")] + list(Contato.BaseLegal.choices)
        self._email_antes = self.instance.email if self.instance.pk else None
        self._base_antes = (self.instance.base_legal, self.instance.base_legal_detalhe)

    def clean_email(self):
        email = self.cleaned_data["email"].strip().lower()
        repetido = Contato.objects.filter(email=email)
        if self.instance.pk:
            repetido = repetido.exclude(pk=self.instance.pk)
        if repetido.exists():
            raise ValidationError("Já existe um contato com este e-mail.")
        return email

    def save(self, commit=True):
        dados = self.cleaned_data
        if not self.instance.pk:
            return servicos.criar_contato(
                dados["email"],
                dados["base_legal"],
                dados["base_legal_detalhe"],
                nome=dados["nome"],
                telefone=dados["telefone"],
                cargo=dados["cargo"],
                empresa_nome=dados["empresa_nome"],
            )
        contato = self.instance
        if contato.email != self._email_antes:
            servicos.mudar_email(contato, contato.email)
        base, detalhe = dados["base_legal"], dados["base_legal_detalhe"]
        contato.base_legal, contato.base_legal_detalhe = self._base_antes
        contato.save()
        servicos.mudar_base_legal(contato, base, detalhe)
        return contato


class ImportarForm(Estilo, BaseLegal):
    planilha = forms.FileField(
        label="Planilha (CSV)",
        help_text="A primeira linha traz os títulos. Colunas lidas: E-mail, Nome, Telefone, Cargo e Empresa.",
    )
    etiqueta = forms.CharField(
        label="Etiqueta para os contatos desta planilha",
        max_length=40,
        required=False,
        help_text="Opcional. Ajuda a achar depois quem veio desta importação.",
    )
    field_order = ["planilha", "base_legal", "base_legal_detalhe", "etiqueta"]

    def clean_planilha(self):
        arquivo = self.cleaned_data["planilha"]
        if arquivo.size > 2 * 1024 * 1024:
            raise ValidationError("A planilha pode ter até 2 MB.")
        return arquivo


class DoCadastroForm(Estilo, BaseLegal):
    pass


class DevolvidosForm(Estilo, forms.Form):
    enderecos = forms.CharField(
        label="E-mails devolvidos",
        widget=forms.Textarea(attrs={"rows": 8}),
        help_text="Um por linha. Eles deixam de receber qualquer e-mail de marketing.",
    )


class RecadastrarForm(Estilo, forms.Form):
    detalhe = forms.CharField(
        label="Como a pessoa pediu para voltar a receber",
        max_length=200,
        help_text="Ex.: pediu por e-mail em 12/01; marcou a caixa no formulário novo.",
    )


class FunilForm(Estilo, forms.Form):
    titulo = forms.CharField(label="Título do negócio", max_length=160)
    empresa_nome = forms.CharField(label="Empresa", max_length=160)
    responsavel = forms.ModelChoiceField(
        label="Vendedor responsável", queryset=None, required=False, empty_label="Sem responsável"
    )
    observacoes = forms.CharField(
        label="Recado para o vendedor", required=False, widget=forms.Textarea(attrs={"rows": 3})
    )

    def __init__(self, *args, contato, vendedores, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["responsavel"].queryset = vendedores
        self.fields["responsavel"].label_from_instance = lambda u: u.nome or u.email
        if contato.pessoa_id:
            del self.fields["empresa_nome"]  # a pessoa já está numa empresa do cadastro


class _ComJson:
    """Campo escondido que traz uma lista em JSON, montada pela tela."""

    def _lista(self, campo):
        try:
            return json.loads(self.cleaned_data.get(campo) or "[]")
        except ValueError:
            raise ValidationError("O conteúdo não foi entendido. Recarregue a página e tente de novo.")


class SegmentoForm(Estilo, _ComJson, forms.ModelForm):
    regras = forms.CharField(widget=forms.HiddenInput, required=False)

    class Meta:
        model = Segmento
        fields = ["nome", "combinacao"]

    def clean_nome(self):
        nome = " ".join(self.cleaned_data["nome"].split())
        repetido = Segmento.objects.filter(nome__iexact=nome)
        if self.instance.pk:
            repetido = repetido.exclude(pk=self.instance.pk)
        if repetido.exists():
            raise ValidationError("Já existe um segmento com este nome.")
        return nome

    def clean_regras(self):
        return segmentos.limpar(self._lista("regras"))

    def save(self, commit=True):
        self.instance.regras = self.cleaned_data["regras"]
        return super().save(commit)


class CampanhaForm(Estilo, _ComJson, forms.ModelForm):
    segmento = forms.ModelChoiceField(
        label="Para quem",
        queryset=None,
        required=False,
        empty_label="Todos os contatos que podem receber",
    )
    blocos = forms.CharField(widget=forms.HiddenInput, required=False)

    class Meta:
        model = Campanha
        fields = ["nome", "assunto", "pre_cabecalho"]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["segmento"].queryset = Segmento.objects.all()
        self.fields["segmento"].initial = self.instance.segmento_id
        self.order_fields(["nome", "segmento", "assunto", "pre_cabecalho", "blocos"])

    def clean_blocos(self):
        return regras_dos_blocos.limpar(self._lista("blocos"))

    def save(self, commit=True):
        self.instance.blocos = self.cleaned_data["blocos"]
        self.instance.segmento = self.cleaned_data["segmento"]
        return super().save(commit)


class AjustesForm(Estilo, forms.ModelForm):
    class Meta:
        model = Ajustes
        fields = ["remetente_nome", "responder_para", "rodape", "cor_botao", "teto_diario"]
        widgets = {"cor_botao": forms.TextInput(attrs={"type": "color"})}


# ------------------------------------------------------------------ fluxos


def _etiqueta_de(nome):
    """A etiqueta com este nome (sem diferença de maiúsculas); cria se não houver."""
    nome = " ".join(nome.split())[:40]
    return Etiqueta.objects.filter(nome__iexact=nome).first() or Etiqueta.objects.create(nome=nome)


class FluxoForm(Estilo, forms.ModelForm):
    origem = forms.ChoiceField(
        label="Por qual origem",
        required=False,
        choices=[("", "Qualquer origem")] + list(Contato.Origem.choices),
        help_text="Só para o começo “Contato entrou na base”. Importar uma planilha também conta como entrada.",
    )
    etiqueta_nome = forms.CharField(
        label="Etiqueta", max_length=40, required=False, help_text="Só para o começo “Contato recebeu uma etiqueta”."
    )
    segmento = forms.ModelChoiceField(
        label="Segmento",
        queryset=None,
        required=False,
        empty_label="Escolha o segmento",
        help_text="Só para o começo por segmento. Quem já está nele entra quando o fluxo é ligado.",
    )

    class Meta:
        model = Fluxo
        fields = ["nome", "gatilho"]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        fluxo = self.instance
        self.fields["segmento"].queryset = Segmento.objects.all()
        self.fields["segmento"].initial = fluxo.segmento_id
        self.fields["origem"].initial = fluxo.origem
        self.fields["etiqueta_nome"].initial = fluxo.etiqueta.nome if fluxo.etiqueta_id else ""
        self.fields["etiqueta_nome"].widget.attrs["list"] = "etiquetas-da-conta"

    def clean_nome(self):
        nome = " ".join(self.cleaned_data["nome"].split())
        repetido = Fluxo.objects.filter(nome__iexact=nome)
        if self.instance.pk:
            repetido = repetido.exclude(pk=self.instance.pk)
        if repetido.exists():
            raise ValidationError("Já existe um fluxo com este nome.")
        return nome

    def clean(self):
        dados = super().clean()
        gatilho = dados.get("gatilho")
        if gatilho == Fluxo.Gatilho.ETIQUETA and not (dados.get("etiqueta_nome") or "").strip():
            self.add_error("etiqueta_nome", "Escreva a etiqueta que começa o fluxo.")
        if gatilho == Fluxo.Gatilho.SEGMENTO and not dados.get("segmento"):
            self.add_error("segmento", "Escolha o segmento que começa o fluxo.")
        return dados

    def save(self, commit=True):
        fluxo, dados = self.instance, self.cleaned_data
        G = Fluxo.Gatilho
        fluxo.origem = dados["origem"] if fluxo.gatilho == G.CONTATO else ""
        fluxo.etiqueta = _etiqueta_de(dados["etiqueta_nome"]) if fluxo.gatilho == G.ETIQUETA else None
        fluxo.segmento = dados["segmento"] if fluxo.gatilho == G.SEGMENTO else None
        return super().save(commit)


class PassoEmailForm(Estilo, _ComJson, forms.Form):
    """O e-mail de um passo do fluxo: o mesmo editor em blocos do e-mail avulso."""

    assunto = forms.CharField(label="Assunto", max_length=150)
    pre_cabecalho = forms.CharField(
        label="Texto de prévia", max_length=150, required=False, help_text="Aparece ao lado do assunto na caixa de entrada."
    )
    blocos = forms.CharField(widget=forms.HiddenInput, required=False)

    def clean_blocos(self):
        limpos = regras_dos_blocos.limpar(self._lista("blocos"))
        if not regras_dos_blocos.tem_conteudo(limpos):
            raise ValidationError("O e-mail está sem conteúdo. Inclua ao menos um bloco.")
        return limpos


class PassoForm(Estilo, forms.Form):
    """Os campos de um passo que não é e-mail. Cada tipo mostra só os seus."""

    def __init__(self, *args, tipo, conta, passo=None, **kwargs):
        super().__init__(*args, **kwargs)
        from comercial.acesso import vendedores
        from identidade.models import Usuario

        T, self.tipo = Passo.Tipo, tipo
        p = passo
        etiqueta = p.etiqueta.nome if p is not None and p.etiqueta_id else ""
        campo_etiqueta = forms.CharField(label="Etiqueta", max_length=40, initial=etiqueta)
        campo_etiqueta.widget.attrs["list"] = "etiquetas-da-conta"
        if tipo == T.ESPERAR:
            self.fields["dias"] = forms.IntegerField(label="Quantos dias", min_value=1, max_value=365, initial=p.dias if p else 2)
        elif tipo == T.CONDICAO:
            self.fields["condicao"] = forms.ChoiceField(
                label="Só segue quem", choices=Passo.Condicao.choices, initial=p.condicao if p else None,
                help_text="Quem não cumpre sai do fluxo. Para olhar abertura ou clique, ponha uma espera antes.",
            )
            campo_etiqueta.required = False
            campo_etiqueta.help_text = "Só para as condições de etiqueta."
            self.fields["etiqueta_nome"] = campo_etiqueta
            self.fields["pontos"] = forms.IntegerField(
                label="Pontos", min_value=1, max_value=100, required=False, initial=p.pontos if p else None,
                help_text="Só para a condição de pontos.",
            )
        elif tipo in (T.ETIQUETAR, T.TIRAR_ETIQUETA):
            self.fields["etiqueta_nome"] = campo_etiqueta
        elif tipo == T.PONTUAR:
            self.fields["pontos"] = forms.IntegerField(
                label="Pontos", min_value=-100, max_value=100, initial=p.pontos if p else 10,
                help_text="Número negativo tira pontos. A pontuação do contato fica sempre entre 0 e 100.",
            )
        elif tipo == T.FUNIL:
            self.fields["titulo"] = forms.CharField(
                label="Título do negócio", max_length=160, initial=(p.titulo if p else "") or "Interesse de {nome}",
                help_text="{nome} vira o nome do contato. Quem já tem negócio aberto não ganha outro.",
            )
            self.fields["usuario"] = forms.ModelChoiceField(
                label="Vendedor responsável", queryset=vendedores(conta), required=False, empty_label="Sem responsável",
                initial=p.usuario_id if p else None,
            )
        elif tipo == T.AVISAR:
            pessoas = Usuario.objects.filter(is_active=True, vinculos__conta=conta, vinculos__ativo=True).order_by("nome")
            self.fields["usuario"] = forms.ModelChoiceField(
                label="Quem é avisado", queryset=pessoas, empty_label="Escolha a pessoa", initial=p.usuario_id if p else None
            )
            self.fields["texto"] = forms.CharField(
                label="Recado", required=False, widget=forms.Textarea(attrs={"rows": 3}), initial=p.texto if p else "",
                help_text="Vai por e-mail, com o nome do contato e o link para abri-lo.",
            )
        else:
            raise ValueError(tipo)
        if "usuario" in self.fields:
            self.fields["usuario"].label_from_instance = lambda u: u.nome or u.email
        # Os campos nascem depois do Estilo: recebem a classe aqui.
        for campo in self.fields.values():
            classe = "ps-selecao" if isinstance(campo.widget, forms.Select) else (
                "ps-entrada ps-texto" if isinstance(campo.widget, forms.Textarea) else "ps-entrada"
            )
            campo.widget.attrs["class"] = classe

    def clean(self):
        dados = super().clean()
        C = Passo.Condicao
        if self.tipo == Passo.Tipo.CONDICAO:
            condicao = dados.get("condicao")
            if condicao in (C.TEM_ETIQUETA, C.SEM_ETIQUETA) and not (dados.get("etiqueta_nome") or "").strip():
                self.add_error("etiqueta_nome", "Escreva a etiqueta da condição.")
            if condicao == C.PONTOS and not dados.get("pontos"):
                self.add_error("pontos", "Informe os pontos da condição.")
        if self.tipo == Passo.Tipo.PONTUAR and dados.get("pontos") == 0:
            self.add_error("pontos", "Zero não muda nada. Use um número diferente de zero.")
        return dados

    def campos_do_passo(self):
        """Os dados já no formato do modelo Passo."""
        dados, C = dict(self.cleaned_data), Passo.Condicao
        nome = (dados.pop("etiqueta_nome", "") or "").strip()
        campos = {"dias": None, "condicao": "", "etiqueta": None, "pontos": None, "titulo": "", "usuario": None, "texto": ""}
        campos.update(dados)
        usa_etiqueta = self.tipo != Passo.Tipo.CONDICAO or campos["condicao"] in (C.TEM_ETIQUETA, C.SEM_ETIQUETA)
        if nome and usa_etiqueta:
            campos["etiqueta"] = _etiqueta_de(nome)
        if self.tipo == Passo.Tipo.CONDICAO and campos["condicao"] != C.PONTOS:
            campos["pontos"] = None
        return campos
