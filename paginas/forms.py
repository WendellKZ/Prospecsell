import json
import time

from django import forms
from django.core import signing
from django.core.exceptions import ValidationError

from nucleo.formularios import Estilo

from . import ancoras, barras, layouts
from . import blocos as regras
from . import cores
from .models import CAMPOS, Formulario, Imagem, Pagina

SAL_DA_FICHA = "prospecsell.paginas.envio"
# Menos que isto entre abrir a página e enviar: quase sempre é robô.
SEGUNDOS_MINIMOS = 2
VALIDADE_DA_FICHA = 60 * 60 * 24
OCULTOS = ("utm_source", "utm_medium", "utm_campaign")


class _ComCores:
    """Os dois campos de cor, conferidos do mesmo jeito em todo formulário."""

    def clean_cor(self):
        return cores.normalizar(self.cleaned_data.get("cor") or cores.COR_PADRAO, "A cor da página")

    def clean_cor_botao(self):
        return cores.normalizar(self.cleaned_data.get("cor_botao") or cores.BOTAO_PADRAO, "A cor do botão")


def _campo_de_cor(rotulo, padrao):
    return forms.CharField(
        label=rotulo, max_length=7, required=False, initial=padrao,
        widget=forms.TextInput(attrs={"data-cor": "", "autocomplete": "off", "spellcheck": "false"}),
    )


class RespostasForm(Estilo, forms.Form):
    """O que o assistente pergunta para montar (ou refazer) a página."""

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
    problema = forms.CharField(
        label="Que problema resolve",
        max_length=200,
        required=False,
        help_text="Complete a frase \"É para quem...\". Ex.: perde venda por falta de acompanhamento.",
    )
    beneficios = forms.CharField(
        label="Benefícios, um por linha",
        required=False,
        max_length=1200,
        widget=forms.Textarea(attrs={"rows": 4}),
        help_text="De 3 a 6, cada um com um resultado concreto. Em branco, o assistente deixa exemplos para você trocar.",
    )
    depoimento = forms.CharField(
        label="Depoimento de um cliente",
        required=False,
        max_length=600,
        widget=forms.Textarea(attrs={"rows": 3}),
        help_text="Opcional. Só com a autorização de quem disse.",
    )
    autor = forms.CharField(label="Quem disse", max_length=120, required=False, help_text="Nome, cargo e empresa.")
    tom = forms.ChoiceField(label="Tom dos textos", choices=Pagina.Tom.choices, initial=Pagina.Tom.DIRETO)


class AssistenteForm(_ComCores, RespostasForm):
    """As respostas e as escolhas de aparência de uma página nova."""

    nome = forms.CharField(label="Nome da página", max_length=80, help_text="Só a equipe vê. Ex.: Guia da frota, campanha de janeiro.")
    cor = _campo_de_cor("Cor da página", cores.COR_PADRAO)
    cor_botao = _campo_de_cor("Cor do botão", cores.BOTAO_PADRAO)
    logo = forms.ModelChoiceField(label="Logo", queryset=None, required=False, empty_label="Sem logo (mostra o nome da conta)")
    formulario = forms.ModelChoiceField(
        label="Formulário",
        queryset=None,
        required=False,
        empty_label="Criar o formulário recomendado para o objetivo",
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["formulario"].queryset = Formulario.objects.all()
        self.fields["logo"].queryset = Imagem.objects.defer("conteudo")
        self.order_fields(["nome", "objetivo", "oferta", "publico", "problema", "beneficios", "depoimento", "autor", "tom"])


class PaginaForm(_ComCores, Estilo, forms.ModelForm):
    formulario = forms.ModelChoiceField(label="Formulário", queryset=None, required=False, empty_label="Escolha o formulário")
    logo = forms.ModelChoiceField(label="Logo", queryset=None, required=False, empty_label="Sem logo (mostra o nome da conta)")
    cor = _campo_de_cor("Cor da página", cores.COR_PADRAO)
    cor_botao = _campo_de_cor("Cor do botão", cores.BOTAO_PADRAO)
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
        fields = [
            "nome", "endereco", "layout", "cor", "cor_botao", "titulo_busca", "descricao_busca",
            "cabecalho", "cabecalho_logo", "cabecalho_links", "cabecalho_botao",
            "rodape", "rodape_texto", "rodape_telefone", "rodape_whatsapp", "rodape_email",
            "rodape_endereco", "rodape_links", "rodape_instagram", "rodape_linkedin",
            "rodape_facebook", "rodape_youtube", "rodape_privacidade",
        ]
        widgets = {
            "cabecalho_links": forms.Textarea(attrs={"rows": 4, "placeholder": "Como funciona | #como-funciona"}),
            "rodape_links": forms.Textarea(attrs={"rows": 4, "placeholder": "Termos de uso | https://..."}),
            "rodape_endereco": forms.TextInput(attrs={"placeholder": "Rua, número, cidade"}),
            "rodape_whatsapp": forms.TextInput(attrs={"inputmode": "tel", "placeholder": "(11) 99999-0000"}),
            "rodape_telefone": forms.TextInput(attrs={"inputmode": "tel"}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["formulario"].queryset = Formulario.objects.all()
        self.fields["formulario"].initial = self.instance.formulario_id
        self.fields["logo"].queryset = Imagem.objects.defer("conteudo")
        self.fields["logo"].initial = self.instance.logo_id
        # Tela antiga ou envio sem o campo: vale o padrão do modelo, não um erro.
        self.fields["cabecalho_logo"].required = False
        self.fields["layout"].required = False

    def clean_layout(self):
        return layouts.normalizar(self.cleaned_data.get("layout"))

    def clean_cabecalho_logo(self):
        return self.cleaned_data.get("cabecalho_logo") or "esquerda"

    def _ancoras(self):
        """As seções que os links podem apontar: as do que está sendo salvo, não as do banco."""
        enviados = self.data.get("blocos") if hasattr(self, "data") else None
        if enviados:
            try:
                return ancoras.ids(json.loads(enviados))
            except (TypeError, ValueError):
                pass
        return ancoras.ids(self.instance.blocos)

    def clean_cabecalho_links(self):
        barras.ler_links(self.cleaned_data["cabecalho_links"], barras.LINKS_DO_CABECALHO, self._ancoras())
        return self.cleaned_data["cabecalho_links"]

    def clean_rodape_links(self):
        barras.ler_links(self.cleaned_data["rodape_links"], barras.LINKS_DO_RODAPE, self._ancoras())
        return self.cleaned_data["rodape_links"]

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
        self.instance.logo = self.cleaned_data["logo"]
        return super().save(commit)


class EnviadaForm(Estilo, forms.Form):
    """Página pronta, enviada em arquivo (ver paginas/enviada.py)."""

    nome = forms.CharField(label="Nome da página", max_length=80, help_text="Só a equipe vê.")
    arquivo = forms.FileField(
        label="Arquivo da página",
        help_text="Um .html, ou um .zip com o .html, o estilo e as imagens (JPG, PNG ou WebP). Até 15 MB.",
        widget=forms.ClearableFileInput(attrs={"accept": ".html,.htm,.zip,text/html,application/zip"}),
    )
    formulario = forms.ModelChoiceField(
        label="Formulário que recebe os envios",
        queryset=None,
        required=False,
        empty_label="Criar um com os campos da página",
        help_text="Só vale se a página tiver formulário. Quem preencher vira contato no Marketing.",
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["formulario"].queryset = Formulario.objects.all()


class EnviadaEdicaoForm(Estilo, forms.ModelForm):
    """Os ajustes de uma página enviada pronta e, se a pessoa quiser, o arquivo novo."""

    formulario = forms.ModelChoiceField(label="Formulário que recebe os envios", queryset=None, required=False, empty_label="Nenhum")
    arquivo = forms.FileField(
        label="Trocar o arquivo (opcional)",
        required=False,
        help_text="Um .html ou .zip novo. Troca só o rascunho: o que está no ar muda quando você publicar.",
        widget=forms.FileInput(attrs={"accept": ".html,.htm,.zip,text/html,application/zip"}),
    )
    endereco = forms.RegexField(
        label="Endereço",
        max_length=60,
        regex=r"^[a-z0-9]+(?:-[a-z0-9]+)*$",
        error_messages={"invalid": "Use letras minúsculas, números e hífen (ex.: guia-de-frota)."},
        help_text="O fim do link da página. Letras minúsculas, números e hífen.",
    )

    class Meta:
        model = Pagina
        fields = ["nome", "endereco"]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["formulario"].queryset = Formulario.objects.all()
        self.fields["formulario"].initial = self.instance.formulario_id

    def _ancoras(self):
        """As seções que os links podem apontar: as do que está sendo salvo, não as do banco."""
        enviados = self.data.get("blocos") if hasattr(self, "data") else None
        if enviados:
            try:
                return ancoras.ids(json.loads(enviados))
            except (TypeError, ValueError):
                pass
        return ancoras.ids(self.instance.blocos)

    def clean_cabecalho_links(self):
        barras.ler_links(self.cleaned_data["cabecalho_links"], barras.LINKS_DO_CABECALHO, self._ancoras())
        return self.cleaned_data["cabecalho_links"]

    def clean_rodape_links(self):
        barras.ler_links(self.cleaned_data["rodape_links"], barras.LINKS_DO_RODAPE, self._ancoras())
        return self.cleaned_data["rodape_links"]

    def clean_endereco(self):
        endereco = self.cleaned_data["endereco"]
        if Pagina.objects.filter(endereco=endereco).exclude(pk=self.instance.pk).exists():
            raise ValidationError("Já existe uma página com este endereço nesta conta.")
        return endereco

    def save(self, commit=True):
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
            "sucesso_botao",
            "sucesso_link",
            "etiqueta",
        ]

    def clean_sucesso_link(self):
        link = self.cleaned_data.get("sucesso_link") or ""
        if link and not link.startswith("https://"):
            raise ValidationError("O endereço precisa começar com https://.")
        return link

    def clean(self):
        dados = super().clean()
        if dados.get("sucesso_botao") and not dados.get("sucesso_link") and "sucesso_link" not in self.errors:
            self.add_error("sucesso_link", "Informe para onde o botão leva.")
        if dados.get("sucesso_link") and not dados.get("sucesso_botao"):
            self.add_error("sucesso_botao", "Escreva o texto do botão.")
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
    # De onde a visita veio, copiado do link da página (utm_source e companhia).
    utm_source = forms.CharField(required=False, max_length=80, widget=forms.HiddenInput)
    utm_medium = forms.CharField(required=False, max_length=80, widget=forms.HiddenInput)
    utm_campaign = forms.CharField(required=False, max_length=80, widget=forms.HiddenInput)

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
        self.order_fields(antes + ["email"] + depois + ["consentimento", "site", "ficha"] + list(OCULTOS))
        preenchimento = {"nome": "name", "email": "email", "telefone": "tel", "empresa": "organization", "cargo": "organization-title"}
        for chave, campo in self.fields.items():
            if chave in ("consentimento", "site", "ficha") or chave in OCULTOS:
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
        return [self[c] for c in self.fields if c not in ("consentimento", "site", "ficha") and c not in OCULTOS]

    @property
    def ocultos(self):
        return [self[c] for c in OCULTOS]

    def origem(self):
        limpo = lambda v: " ".join((v or "").split())[:80]  # noqa: E731
        return {
            "fonte": limpo(self.cleaned_data.get("utm_source")),
            "meio": limpo(self.cleaned_data.get("utm_medium")),
            "campanha": limpo(self.cleaned_data.get("utm_campaign")),
        }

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
