from django.conf import settings
from django.core.validators import RegexValidator
from django.db import models
from django.urls import reverse

from nucleo.modelos import DaConta

from . import layouts

# Campos que um formulário pode pedir. O e-mail entra sempre.
CAMPOS = {
    "nome": "Nome",
    "telefone": "Telefone ou WhatsApp",
    "empresa": "Empresa",
    "cargo": "Cargo",
    "mensagem": "Mensagem",
}


class Formulario(DaConta):
    """O formulário de uma página: o que pede, o que diz e o que faz com quem preenche."""

    nome = models.CharField("nome", max_length=80, help_text="Só a equipe vê. Ex.: Pedido de orçamento.")
    campos = models.JSONField("campos", default=list, blank=True)
    obrigatorios = models.JSONField("campos obrigatórios", default=list, blank=True)
    texto_botao = models.CharField("texto do botão", max_length=40, default="Enviar")
    texto_consentimento = models.CharField(
        "texto do consentimento",
        max_length=300,
        default="Aceito receber comunicações por e-mail. Posso sair quando quiser.",
        help_text="A frase ao lado da caixa de marcar. Diga o que a pessoa vai receber e de quem.",
    )
    consentimento_obrigatorio = models.BooleanField(
        "só aceitar o envio com a caixa marcada",
        default=False,
        help_text="Desmarcado, quem não marca a caixa ainda envia o pedido, mas não entra nos contatos de marketing.",
    )
    mensagem_sucesso = models.CharField(
        "mensagem depois do envio",
        max_length=300,
        default="Recebemos seus dados. Em breve entramos em contato.",
    )
    sucesso_botao = models.CharField(
        "botão depois do envio",
        max_length=40,
        blank=True,
        help_text="Opcional. Ex.: Baixar o guia. Aparece junto da mensagem, para quem acabou de enviar.",
    )
    sucesso_link = models.URLField(
        "endereço do botão depois do envio",
        max_length=500,
        blank=True,
        help_text="Para onde o botão leva: o arquivo do material, a agenda, o grupo. Começa com https://.",
    )
    etiqueta = models.CharField(
        "etiqueta do contato",
        max_length=40,
        blank=True,
        help_text="Opcional. Quem preencher ganha esta etiqueta no Marketing (serve de gatilho para fluxos).",
    )
    criado_em = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "formulário"
        ordering = ["nome", "pk"]

    def __str__(self):
        return self.nome

    @property
    def campos_ordenados(self):
        return [c for c in CAMPOS if c in (self.campos or [])]

    @property
    def quantos_campos(self):
        """Conta o e-mail, que entra sempre."""
        return 1 + len(self.campos_ordenados)


class Imagem(DaConta):
    """Uma imagem da biblioteca da conta, já tratada e guardada em WebP."""

    nome = models.CharField("nome", max_length=120)
    # Parte do endereço público da imagem. Sorteada: não dá para adivinhar as de outra conta.
    chave = models.CharField(max_length=24, unique=True)
    conteudo = models.BinaryField()
    largura = models.PositiveIntegerField()
    altura = models.PositiveIntegerField()
    tamanho = models.PositiveIntegerField()
    criado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+"
    )
    criado_em = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name_plural = "imagens"
        ordering = ["-criado_em", "-pk"]

    def __str__(self):
        return self.nome

    @property
    def caminho(self):
        return f"/p/i/{self.chave}.webp"


class Pagina(DaConta):
    """Uma landing page. O que o visitante vê é sempre a última versão publicada."""

    class Objetivo(models.TextChoices):
        MATERIAL = "material", "Entregar um material"
        DEMONSTRACAO = "demonstracao", "Agendar demonstração ou reunião"
        ORCAMENTO = "orcamento", "Receber pedidos de orçamento"
        EVENTO = "evento", "Inscrever em um evento"
        NOVIDADES = "novidades", "Assinar novidades"

    class Tom(models.TextChoices):
        DIRETO = "direto", "Direto"
        CONSULTIVO = "consultivo", "Consultivo"
        PROXIMO = "proximo", "Próximo"

    class Situacao(models.TextChoices):
        RASCUNHO = "rascunho", "Rascunho"
        PUBLICADA = "publicada", "Publicada"
        PAUSADA = "pausada", "Pausada"

    class Modo(models.TextChoices):
        BLOCOS = "blocos", "Montada no editor"
        ARQUIVO = "arquivo", "Enviada pronta"

    nome = models.CharField("nome", max_length=80, help_text="Só a equipe vê.")
    endereco = models.SlugField(
        "endereço",
        max_length=60,
        validators=[
            RegexValidator(
                r"^[a-z0-9]+(?:-[a-z0-9]+)*$", "Use letras minúsculas, números e hífen (ex.: guia-de-frota)."
            )
        ],
        help_text="O fim do link da página. Letras minúsculas, números e hífen.",
    )
    objetivo = models.CharField("objetivo", max_length=14, choices=Objetivo.choices)
    publico = models.CharField("para quem é", max_length=160, blank=True)
    oferta = models.CharField("o que a página oferece", max_length=200, blank=True)
    tom = models.CharField("tom", max_length=12, choices=Tom.choices, default=Tom.DIRETO)
    problema = models.CharField(
        "que problema resolve", max_length=200, blank=True,
        help_text="Complete a frase \"Para quem...\". Ex.: perde venda por falta de acompanhamento.",
    )
    layout = models.CharField(
        "layout", max_length=12, choices=layouts.ESCOLHAS, default=layouts.CLASSICO,
        help_text="A moldura da página. Trocar não mexe nos textos.",
    )
    cor = models.CharField("cor da página", max_length=7, default="#1e1548")
    cor_botao = models.CharField("cor do botão", max_length=7, default="#ffc53d")
    logo = models.ForeignKey(
        Imagem, null=True, blank=True, on_delete=models.SET_NULL, related_name="+", verbose_name="logo",
    )
    titulo_busca = models.CharField(
        "título no Google e na aba", max_length=70, blank=True, help_text="Entre 30 e 60 letras."
    )
    descricao_busca = models.CharField(
        "descrição no Google", max_length=160, blank=True, help_text="Entre 70 e 155 letras."
    )
    formulario = models.ForeignKey(
        Formulario, null=True, blank=True, on_delete=models.PROTECT, related_name="paginas",
        verbose_name="formulário",
    )
    # Lista de blocos (ver paginas/blocos.py). "blocos" é o rascunho; "publicados", o que está no ar.
    blocos = models.JSONField(default=list, blank=True)
    publicados = models.JSONField(default=list, blank=True)
    # Página enviada pronta (ver paginas/enviada.py): em vez de blocos, guarda o HTML do arquivo
    # já limpo. "html" é o rascunho; "html_publicado", o que está no ar.
    modo = models.CharField(max_length=8, choices=Modo.choices, default=Modo.BLOCOS)
    html = models.TextField(blank=True)
    html_publicado = models.TextField(blank=True)
    arquivo_nome = models.CharField(max_length=160, blank=True)
    # O que a leitura do arquivo achou: título, campos de cada formulário, avisos e contagens.
    arquivo_notas = models.JSONField(default=dict, blank=True)
    # --- Cabeçalho e rodapé: as duas barras que emolduram a página (barras.py) ---
    cabecalho = models.BooleanField("mostrar o cabeçalho", default=False)
    cabecalho_logo = models.CharField(
        "posição do logo", max_length=8, choices=[("esquerda", "À esquerda"), ("centro", "No centro")],
        default="esquerda",
    )
    cabecalho_links = models.TextField(
        "links do cabeçalho", blank=True,
        help_text="Um por linha, no formato Rótulo | destino. Até 4.",
    )
    cabecalho_botao = models.CharField(
        "botão do cabeçalho", max_length=40, blank=True,
        help_text="Leva ao formulário. Vazio, o cabeçalho fica sem botão.",
    )
    rodape = models.BooleanField("mostrar o rodapé", default=False)
    rodape_texto = models.CharField(
        "frase do rodapé", max_length=200, blank=True,
        help_text="Uma linha sobre a empresa. Vazio, aparece só o nome da conta.",
    )
    rodape_telefone = models.CharField("telefone", max_length=40, blank=True)
    rodape_whatsapp = models.CharField(
        "WhatsApp", max_length=40, blank=True, help_text="Só os números, com DDD.",
    )
    rodape_email = models.EmailField("e-mail", max_length=254, blank=True)
    rodape_endereco = models.CharField("endereço", max_length=200, blank=True)
    rodape_links = models.TextField(
        "links do rodapé", blank=True, help_text="Um por linha, no formato Rótulo | destino. Até 6.",
    )
    rodape_instagram = models.URLField("Instagram", max_length=200, blank=True)
    rodape_linkedin = models.URLField("LinkedIn", max_length=200, blank=True)
    rodape_facebook = models.URLField("Facebook", max_length=200, blank=True)
    rodape_youtube = models.URLField("YouTube", max_length=200, blank=True)
    rodape_privacidade = models.URLField(
        "política de privacidade", max_length=200, blank=True,
        help_text="O link da sua política. Aparece no fim do rodapé.",
    )
    situacao = models.CharField(max_length=10, choices=Situacao.choices, default=Situacao.RASCUNHO)
    publicada_em = models.DateTimeField(null=True, blank=True)
    criado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+"
    )
    criado_em = models.DateTimeField(auto_now_add=True)
    atualizado_em = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "página"
        ordering = ["-atualizado_em", "-pk"]
        constraints = [
            models.UniqueConstraint(fields=["conta", "endereco"], name="endereco_unico_na_conta"),
        ]

    def __str__(self):
        return self.nome

    @property
    def no_ar(self):
        return self.situacao == self.Situacao.PUBLICADA

    @property
    def tem_mudancas(self):
        """Há edição salva que ainda não foi publicada. Campo vazio ou ajuste padrão a mais não conta."""
        from .blocos import essencia

        if self.situacao == self.Situacao.RASCUNHO:
            return False
        if self.enviada:
            return self.html != self.html_publicado
        return essencia(self.blocos) != essencia(self.publicados)

    @property
    def enviada(self):
        """Veio pronta, em arquivo, em vez de ser montada com blocos."""
        return self.modo == self.Modo.ARQUIVO

    def caminho_publico(self):
        return reverse("paginas_publico:pagina", args=[self.conta.identificador, self.endereco])


class Aprovacao(DaConta):
    """Um link para alguém de fora ver o rascunho e responder, antes de a página ir ao ar.

    Guarda o retrato do rascunho no momento em que o link foi criado: quem aprova responde
    sobre aquela versão, mesmo que o rascunho mude depois (ver paginas/aprovacao.py).
    """

    class Situacao(models.TextChoices):
        AGUARDANDO = "aguardando", "Aguardando resposta"
        APROVADA = "aprovada", "Aprovada"
        AJUSTES = "ajustes", "Pediu ajustes"
        CANCELADA = "cancelada", "Cancelado"

    pagina = models.ForeignKey(Pagina, on_delete=models.CASCADE, related_name="aprovacoes")
    # O segredo do link: sorteado, comprido e sem relação com o número da página.
    chave = models.CharField(max_length=64, unique=True)
    retrato = models.JSONField(default=dict)
    para = models.CharField("para quem", max_length=120, blank=True)
    recado = models.CharField("recado", max_length=300, blank=True)
    situacao = models.CharField(max_length=10, choices=Situacao.choices, default=Situacao.AGUARDANDO)
    expira_em = models.DateTimeField()
    respondido_por = models.CharField(max_length=120, blank=True)
    comentario = models.TextField(blank=True)
    respondido_em = models.DateTimeField(null=True, blank=True)
    criado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+"
    )
    criado_em = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "aprovação"
        verbose_name_plural = "aprovações"
        ordering = ["-criado_em", "-pk"]

    def __str__(self):
        return f"Aprovação de {self.pagina.nome}"

    def caminho(self):
        return reverse("paginas_publico:aprovar", args=[self.chave])


class NumerosDoDia(DaConta):
    """Visitas e envios de uma página, somados por dia. Não guarda nada do visitante."""

    pagina = models.ForeignKey(Pagina, on_delete=models.CASCADE, related_name="numeros")
    dia = models.DateField()
    visitas = models.PositiveIntegerField(default=0)
    envios = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ["dia"]
        constraints = [models.UniqueConstraint(fields=["pagina", "dia"], name="numeros_um_por_dia")]


class Resposta(DaConta):
    """O que uma pessoa enviou por um formulário."""

    formulario = models.ForeignKey(Formulario, on_delete=models.CASCADE, related_name="respostas")
    pagina = models.ForeignKey(Pagina, null=True, blank=True, on_delete=models.SET_NULL, related_name="respostas")
    # Excluído o contato (pedido do titular), a resposta dele vai junto.
    contato = models.ForeignKey(
        "marketing.Contato", null=True, blank=True, on_delete=models.CASCADE, related_name="respostas"
    )
    dados = models.JSONField(default=dict)
    consentiu = models.BooleanField(default=False)
    contato_novo = models.BooleanField(default=False)
    # De onde a pessoa veio: {"fonte", "meio", "campanha"}, lidos do link (utm_source e companhia).
    origem = models.JSONField(default=dict, blank=True)
    quando = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ["-quando", "-pk"]
