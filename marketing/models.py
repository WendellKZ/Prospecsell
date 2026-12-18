import hashlib

from django.conf import settings
from django.core.validators import MaxValueValidator, MinValueValidator, RegexValidator
from django.db import models
from django.utils import timezone

from nucleo.modelos import DaConta


def resumo_do_email(email):
    """Resumo (hash) do endereço: serve para bloquear sem guardar o e-mail."""
    return hashlib.sha256((email or "").strip().lower().encode()).hexdigest()


class Ajustes(DaConta):
    """Ajustes de marketing da conta. Um registro por conta (ver Ajustes.da_conta)."""

    remetente_nome = models.CharField("nome do remetente", max_length=80, blank=True)
    responder_para = models.EmailField("responder para", blank=True)
    rodape = models.CharField(
        "identificação no rodapé",
        max_length=200,
        blank=True,
        help_text="Nome e endereço da empresa. Vai no fim de todo e-mail, junto do link de descadastro.",
    )
    cor_botao = models.CharField(
        "cor dos botões",
        max_length=7,
        default="#1E1548",
        validators=[RegexValidator(r"^#[0-9a-fA-F]{6}$", "Use o código da cor, como #1E1548.")],
    )
    teto_diario = models.PositiveIntegerField(
        "teto de e-mails por dia",
        default=500,
        validators=[MinValueValidator(1), MaxValueValidator(100000)],
        help_text="Passou disso, o resto da fila sai no dia seguinte.",
    )

    class Meta:
        verbose_name_plural = "ajustes"
        constraints = [models.UniqueConstraint(fields=["conta"], name="ajustes_um_por_conta")]

    @classmethod
    def da_conta(cls):
        """Os ajustes da conta em uso (cria na primeira vez)."""
        ajustes = cls.objects.first()
        return ajustes or cls.objects.create()


class Contato(DaConta):
    """Quem recebe a comunicação de marketing. O e-mail é único dentro da conta."""

    class Origem(models.TextChoices):
        MANUAL = "manual", "Cadastro manual"
        IMPORTACAO = "importacao", "Importação de planilha"
        CADASTRO = "cadastro", "Cadastro comercial"
        FORMULARIO = "formulario", "Formulário ou página"
        SPEEDIO = "speedio", "Speedio"

    class BaseLegal(models.TextChoices):
        CONSENTIMENTO = "consentimento", "Consentimento"
        INTERESSE = "interesse", "Legítimo interesse"
        CONTRATO = "contrato", "Execução de contrato"

    email = models.EmailField("e-mail")
    nome = models.CharField("nome", max_length=160, blank=True)
    telefone = models.CharField("telefone", max_length=40, blank=True)
    cargo = models.CharField("cargo", max_length=120, blank=True)
    empresa_nome = models.CharField("empresa", max_length=160, blank=True)
    # A pessoa do cadastro comercial com o mesmo e-mail: é o elo entre marketing e vendas.
    pessoa = models.ForeignKey(
        "comercial.Pessoa", null=True, blank=True, on_delete=models.SET_NULL, related_name="contatos"
    )
    origem = models.CharField("origem", max_length=12, choices=Origem.choices, default=Origem.MANUAL)
    base_legal = models.CharField("base legal", max_length=14, choices=BaseLegal.choices)
    base_legal_detalhe = models.CharField(
        "como a base legal foi obtida",
        max_length=200,
        blank=True,
        help_text="Ex.: marcou a caixa no formulário do evento de março; cliente com contrato ativo.",
    )
    base_legal_em = models.DateTimeField(default=timezone.now)
    # Pontuação de 0 a 100. Hoje muda pelos fluxos de automação.
    pontos = models.PositiveSmallIntegerField(default=0)
    descadastrado_em = models.DateTimeField(null=True, blank=True)
    devolvido_em = models.DateTimeField(null=True, blank=True)
    motivo_devolucao = models.CharField(max_length=200, blank=True)
    criado_em = models.DateTimeField(auto_now_add=True)
    atualizado_em = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["nome", "email", "pk"]
        constraints = [
            models.UniqueConstraint(fields=["conta", "email"], name="email_unico_na_conta"),
        ]

    def __str__(self):
        return self.nome or self.email

    def save(self, *args, **kwargs):
        self.email = (self.email or "").strip().lower()
        super().save(*args, **kwargs)

    @property
    def pode_receber(self):
        return self.descadastrado_em is None and self.devolvido_em is None

    @property
    def primeiro_nome(self):
        return self.nome.split(" ")[0] if self.nome else ""


class Etiqueta(DaConta):
    nome = models.CharField(max_length=40)

    class Meta:
        ordering = ["nome"]
        constraints = [
            models.UniqueConstraint(fields=["conta", "nome"], name="etiqueta_unica_na_conta"),
        ]

    def __str__(self):
        return self.nome


class Marcacao(DaConta):
    """Uma etiqueta num contato."""

    contato = models.ForeignKey(Contato, on_delete=models.CASCADE, related_name="marcacoes")
    etiqueta = models.ForeignKey(Etiqueta, on_delete=models.CASCADE, related_name="marcacoes")

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["contato", "etiqueta"], name="etiqueta_uma_vez_por_contato"),
        ]


class Bloqueio(DaConta):
    """Endereço que não pode mais receber, guardado só como resumo.

    Fica mesmo depois de o contato ser excluído: quem saiu ou voltou devolvido não
    volta a receber por uma importação nova.
    """

    class Motivo(models.TextChoices):
        DESCADASTRO = "descadastro", "Descadastro"
        DEVOLVIDO = "devolvido", "E-mail devolvido"

    resumo = models.CharField(max_length=64)
    motivo = models.CharField(max_length=12, choices=Motivo.choices)
    quando = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["conta", "resumo"], name="bloqueio_unico_na_conta"),
        ]


class Segmento(DaConta):
    class Combinacao(models.TextChoices):
        TODAS = "todas", "Todas as regras"
        QUALQUER = "qualquer", "Qualquer uma das regras"

    nome = models.CharField("nome", max_length=80)
    combinacao = models.CharField(
        "o contato precisa cumprir", max_length=8, choices=Combinacao.choices, default=Combinacao.TODAS
    )
    # Lista de {"regra": chave, "valor": texto}. As regras estão em marketing/segmentos.py.
    regras = models.JSONField(default=list, blank=True)
    criado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+"
    )
    criado_em = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["nome", "pk"]

    def __str__(self):
        return self.nome


class Campanha(DaConta):
    """Um e-mail de marketing: o conteúdo em blocos, para quem vai e como foi."""

    class Situacao(models.TextChoices):
        RASCUNHO = "rascunho", "Rascunho"
        ENVIANDO = "enviando", "Enviando"
        ENVIADA = "enviada", "Enviado"
        CANCELADA = "cancelada", "Cancelado"

    nome = models.CharField("nome interno", max_length=120)
    assunto = models.CharField("assunto", max_length=150)
    pre_cabecalho = models.CharField(
        "texto de prévia",
        max_length=150,
        blank=True,
        help_text="Aparece ao lado do assunto na caixa de entrada.",
    )
    # Lista de blocos {"tipo": ..., ...}. Os tipos estão em marketing/blocos.py.
    blocos = models.JSONField(default=list, blank=True)
    segmento = models.ForeignKey(
        Segmento, null=True, blank=True, on_delete=models.SET_NULL, related_name="campanhas"
    )
    # E-mail de um passo de fluxo de automação: não tem público fixo, sai para quem chega ao passo.
    automatica = models.BooleanField(default=False)
    # O nome do público na hora do envio: fica mesmo se o segmento for apagado depois.
    publico_nome = models.CharField(max_length=80, blank=True)
    situacao = models.CharField(max_length=10, choices=Situacao.choices, default=Situacao.RASCUNHO)
    iniciada_em = models.DateTimeField(null=True, blank=True)
    concluida_em = models.DateTimeField(null=True, blank=True)
    criada_por = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+"
    )
    criada_em = models.DateTimeField(auto_now_add=True)
    atualizada_em = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-criada_em", "-pk"]

    def __str__(self):
        return self.nome

    @property
    def rascunho(self):
        return self.situacao == self.Situacao.RASCUNHO and not self.automatica


class Envio(DaConta):
    """O e-mail de uma campanha para um contato: a fila e o que aconteceu depois."""

    class Situacao(models.TextChoices):
        PENDENTE = "pendente", "Na fila"
        ENVIADO = "enviado", "Enviado"
        DEVOLVIDO = "devolvido", "Devolvido"
        FALHOU = "falhou", "Falhou"
        PULADO = "pulado", "Não enviado"

    campanha = models.ForeignKey(Campanha, on_delete=models.CASCADE, related_name="envios")
    contato = models.ForeignKey(Contato, on_delete=models.CASCADE, related_name="envios")
    situacao = models.CharField(max_length=10, choices=Situacao.choices, default=Situacao.PENDENTE)
    enviado_em = models.DateTimeField(null=True, blank=True)
    aberto_em = models.DateTimeField(null=True, blank=True)
    aberturas = models.PositiveIntegerField(default=0)
    clicado_em = models.DateTimeField(null=True, blank=True)
    cliques = models.PositiveIntegerField(default=0)
    descadastrou_em = models.DateTimeField(null=True, blank=True)
    erro = models.CharField(max_length=300, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["campanha", "contato"], name="um_envio_por_contato"),
        ]
        indexes = [models.Index(fields=["conta", "situacao", "enviado_em"])]


class EventoDoContato(DaConta):
    """Linha do tempo do contato."""

    class Tipo(models.TextChoices):
        CRIADO = "criado", "Contato criado"
        BASE_LEGAL = "base_legal", "Base legal registrada"
        ENVIADO = "enviado", "E-mail enviado"
        ABERTURA = "abertura", "Abriu o e-mail"
        CLIQUE = "clique", "Clicou no e-mail"
        DESCADASTRO = "descadastro", "Descadastrou"
        RECADASTRO = "recadastro", "Voltou a receber"
        DEVOLVIDO = "devolvido", "E-mail devolvido"
        FUNIL = "funil", "Passado ao funil"
        EXPORTADO = "exportado", "Dados exportados"
        FLUXO = "fluxo", "Fluxo de automação"
        PONTOS = "pontos", "Pontuação"
        FORMULARIO = "formulario", "Preencheu um formulário"

    contato = models.ForeignKey(Contato, on_delete=models.CASCADE, related_name="eventos")
    tipo = models.CharField(max_length=12, choices=Tipo.choices)
    detalhe = models.CharField(max_length=300, blank=True)
    campanha = models.ForeignKey(Campanha, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    quando = models.DateTimeField(default=timezone.now, db_index=True)

    class Meta:
        ordering = ["-quando", "-pk"]
        indexes = [models.Index(fields=["conta", "tipo", "quando"])]


class Fluxo(DaConta):
    """Fluxo de automação: um gatilho e uma fila de passos que cada contato percorre sozinho."""

    class Gatilho(models.TextChoices):
        CONTATO = "contato", "Contato entrou na base"
        ETIQUETA = "etiqueta", "Contato recebeu uma etiqueta"
        SEGMENTO = "segmento", "Contato está ou entrou num segmento"

    class Situacao(models.TextChoices):
        RASCUNHO = "rascunho", "Rascunho"
        ATIVO = "ativo", "Ativo"
        PAUSADO = "pausado", "Pausado"

    nome = models.CharField("nome", max_length=80)
    gatilho = models.CharField("começa quando", max_length=10, choices=Gatilho.choices, default=Gatilho.CONTATO)
    # Conforme o gatilho: a origem (vazio = qualquer uma), a etiqueta ou o segmento.
    origem = models.CharField(max_length=12, choices=Contato.Origem.choices, blank=True)
    etiqueta = models.ForeignKey(Etiqueta, null=True, blank=True, on_delete=models.SET_NULL, related_name="fluxos")
    segmento = models.ForeignKey(Segmento, null=True, blank=True, on_delete=models.SET_NULL, related_name="fluxos")
    situacao = models.CharField(max_length=10, choices=Situacao.choices, default=Situacao.RASCUNHO)
    criado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+"
    )
    criado_em = models.DateTimeField(auto_now_add=True)
    ativado_em = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["nome", "pk"]

    def __str__(self):
        return self.nome

    @property
    def ativo(self):
        return self.situacao == self.Situacao.ATIVO

    @property
    def gatilho_em_texto(self):
        if self.gatilho == self.Gatilho.ETIQUETA:
            return f"Quando o contato recebe a etiqueta {self.etiqueta.nome if self.etiqueta else '(apagada)'}"
        if self.gatilho == self.Gatilho.SEGMENTO:
            return f"Quando o contato está no segmento {self.segmento.nome if self.segmento else '(apagado)'}"
        if self.origem:
            return f"Quando um contato entra na base por: {self.get_origem_display()}"
        return "Quando um contato entra na base, por qualquer origem"


class Passo(DaConta):
    """Um passo do fluxo. Cada tipo usa só os campos dele."""

    class Tipo(models.TextChoices):
        EMAIL = "email", "Enviar e-mail"
        ESPERAR = "esperar", "Esperar"
        CONDICAO = "condicao", "Condição"
        ETIQUETAR = "etiquetar", "Pôr etiqueta"
        TIRAR_ETIQUETA = "tirar", "Tirar etiqueta"
        PONTUAR = "pontuar", "Pontuar"
        FUNIL = "funil", "Passar ao funil"
        AVISAR = "avisar", "Avisar alguém"

    class Condicao(models.TextChoices):
        ABRIU = "abriu", "Abriu algum e-mail deste fluxo"
        CLICOU = "clicou", "Clicou em algum e-mail deste fluxo"
        NAO_ABRIU = "nao_abriu", "Não abriu nenhum e-mail deste fluxo"
        TEM_ETIQUETA = "tem_etiqueta", "Tem a etiqueta"
        SEM_ETIQUETA = "sem_etiqueta", "Não tem a etiqueta"
        SEM_NEGOCIO = "sem_negocio", "Não tem negócio aberto no funil"
        PONTOS = "pontos", "Tem pelo menos tantos pontos"

    fluxo = models.ForeignKey(Fluxo, on_delete=models.CASCADE, related_name="passos")
    ordem = models.PositiveIntegerField(default=0)
    tipo = models.CharField(max_length=10, choices=Tipo.choices)
    campanha = models.OneToOneField(Campanha, null=True, blank=True, on_delete=models.CASCADE, related_name="passo")
    dias = models.PositiveIntegerField(null=True, blank=True)
    condicao = models.CharField(max_length=12, choices=Condicao.choices, blank=True)
    etiqueta = models.ForeignKey(Etiqueta, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    pontos = models.SmallIntegerField(null=True, blank=True)
    titulo = models.CharField(max_length=160, blank=True)
    usuario = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    texto = models.TextField(blank=True)

    class Meta:
        ordering = ["ordem", "pk"]

    @property
    def em_texto(self):
        """O passo numa frase, para a página do fluxo."""
        T, etiqueta = self.Tipo, self.etiqueta.nome if self.etiqueta else "(etiqueta apagada)"
        quem = (self.usuario.nome or self.usuario.email) if self.usuario else ""
        if self.tipo == T.EMAIL:
            return f"Envia o e-mail “{self.campanha.assunto}”" if self.campanha else "E-mail apagado"
        if self.tipo == T.ESPERAR:
            return f"Espera {self.dias} {'dia' if self.dias == 1 else 'dias'}"
        if self.tipo == T.CONDICAO:
            frase = self.get_condicao_display()
            if self.condicao in (self.Condicao.TEM_ETIQUETA, self.Condicao.SEM_ETIQUETA):
                frase += f" {etiqueta}"
            elif self.condicao == self.Condicao.PONTOS:
                frase = f"Tem pelo menos {self.pontos} pontos"
            return f"Só segue quem: {frase[0].lower()}{frase[1:]}. Os outros saem do fluxo"
        if self.tipo == T.ETIQUETAR:
            return f"Põe a etiqueta {etiqueta}"
        if self.tipo == T.TIRAR_ETIQUETA:
            return f"Tira a etiqueta {etiqueta}"
        if self.tipo == T.PONTUAR:
            return f"{'Soma' if self.pontos > 0 else 'Tira'} {abs(self.pontos)} pontos"
        if self.tipo == T.FUNIL:
            return f"Cria um negócio no funil{f', com {quem}' if quem else ', sem responsável'}"
        return f"Avisa {quem or '(pessoa removida)'} por e-mail"


class Inscricao(DaConta):
    """Um contato dentro de um fluxo: em que passo está e quando anda de novo."""

    class Situacao(models.TextChoices):
        ATIVA = "ativa", "Em andamento"
        CONCLUIDA = "concluida", "Concluiu"
        SAIU = "saiu", "Saiu"

    fluxo = models.ForeignKey(Fluxo, on_delete=models.CASCADE, related_name="inscricoes")
    contato = models.ForeignKey(Contato, on_delete=models.CASCADE, related_name="inscricoes")
    # Posição do próximo passo a fazer (0 = o primeiro).
    posicao = models.PositiveIntegerField(default=0)
    proxima_em = models.DateTimeField(default=timezone.now, db_index=True)
    situacao = models.CharField(max_length=10, choices=Situacao.choices, default=Situacao.ATIVA)
    motivo = models.CharField(max_length=200, blank=True)
    criada_em = models.DateTimeField(auto_now_add=True)
    encerrada_em = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-criada_em", "-pk"]
        constraints = [
            models.UniqueConstraint(fields=["fluxo", "contato"], name="uma_inscricao_por_contato"),
        ]
