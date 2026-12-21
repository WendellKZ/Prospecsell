from django.conf import settings
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.db.models import Q
from django.utils import timezone

from nucleo.modelos import DaConta

UFS = [
    "AC", "AL", "AP", "AM", "BA", "CE", "DF", "ES", "GO", "MA", "MT", "MS", "MG", "PA",
    "PB", "PR", "PE", "PI", "RJ", "RN", "RS", "RO", "RR", "SC", "SP", "SE", "TO",
]  # fmt: skip


class Empresa(DaConta):
    """Quem compra. Tem várias pessoas e vários negócios ao longo do tempo."""

    class Situacao(models.TextChoices):
        PROSPECT = "prospect", "Prospect"
        CLIENTE = "cliente", "Cliente"
        EX_CLIENTE = "ex_cliente", "Ex-cliente"

    class Porte(models.TextChoices):
        MEI = "mei", "MEI"
        MICRO = "micro", "Microempresa"
        PEQUENA = "pequena", "Pequena"
        MEDIA = "media", "Média"
        GRANDE = "grande", "Grande"

    class Funcionarios(models.TextChoices):
        ATE_9 = "1_9", "1 a 9"
        ATE_49 = "10_49", "10 a 49"
        ATE_99 = "50_99", "50 a 99"
        ATE_499 = "100_499", "100 a 499"
        MAIS = "500_mais", "500 ou mais"

    class NaReceita(models.TextChoices):
        ATIVA = "ativa", "Ativa"
        SUSPENSA = "suspensa", "Suspensa"
        INAPTA = "inapta", "Inapta"
        BAIXADA = "baixada", "Baixada"
        NULA = "nula", "Nula"

    nome = models.CharField("nome", max_length=160, help_text="Como a empresa é conhecida.")
    razao_social = models.CharField("razão social", max_length=200, blank=True)
    cnpj = models.CharField("CNPJ", max_length=14, blank=True)
    inscricao_estadual = models.CharField(
        "inscrição estadual", max_length=20, blank=True,
        help_text="Do estado onde a empresa fica. Vazio quando é isenta ou quando a consulta não traz.",
    )
    porte = models.CharField("porte", max_length=10, choices=Porte.choices, blank=True)
    funcionarios = models.CharField("funcionários", max_length=10, choices=Funcionarios.choices, blank=True)
    setor = models.CharField("setor", max_length=120, blank=True, help_text="A atividade principal. Vem da Receita, e pode ser trocada.")
    cep = models.CharField("CEP", max_length=8, blank=True)
    logradouro = models.CharField("endereço", max_length=160, blank=True, help_text="Rua, avenida, rodovia.")
    numero = models.CharField("número", max_length=20, blank=True)
    complemento = models.CharField("complemento", max_length=80, blank=True)
    bairro = models.CharField("bairro", max_length=100, blank=True)
    cidade = models.CharField("cidade", max_length=120, blank=True)
    uf = models.CharField("UF", max_length=2, choices=[(uf, uf) for uf in UFS], blank=True)
    telefone = models.CharField("telefone", max_length=40, blank=True)
    email = models.EmailField("e-mail", max_length=254, blank=True, help_text="O e-mail geral da empresa.")
    site = models.CharField("site", max_length=200, blank=True)
    # O que a Receita informa (comercial/receita.py). Não se digita: vem da consulta pelo CNPJ.
    cnae = models.CharField("CNAE principal", max_length=7, blank=True)
    natureza_juridica = models.CharField("natureza jurídica", max_length=120, blank=True)
    abertura = models.DateField("abertura", null=True, blank=True)
    na_receita = models.CharField("situação na Receita", max_length=10, choices=NaReceita.choices, blank=True)
    capital_social = models.DecimalField("capital social", max_digits=16, decimal_places=2, null=True, blank=True)
    simples = models.BooleanField("optante pelo Simples", null=True, blank=True)
    mei = models.BooleanField("MEI", null=True, blank=True)
    matriz = models.BooleanField("matriz", null=True, blank=True)
    # Sócios, atividades secundárias e o que mais veio e não tem campo próprio.
    receita = models.JSONField(default=dict, blank=True)
    receita_em = models.DateTimeField(null=True, blank=True)
    situacao = models.CharField(
        "situação", max_length=12, choices=Situacao.choices, default=Situacao.PROSPECT
    )
    # Dono da carteira: o vendedor só vê as empresas dele.
    responsavel = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="responsável",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="+",
    )
    observacoes = models.TextField("observações", blank=True)
    criada_em = models.DateTimeField(auto_now_add=True)
    atualizada_em = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["nome", "pk"]
        constraints = [
            models.UniqueConstraint(
                fields=["conta", "cnpj"], condition=~Q(cnpj=""), name="cnpj_unico_na_conta"
            )
        ]
        indexes = [models.Index(fields=["conta", "nome"])]

    def __str__(self):
        return self.nome

    @property
    def local(self):
        return " / ".join(p for p in (self.cidade, self.uf) if p)

    @property
    def endereco(self):
        """O endereço em uma linha, para mostrar."""
        rua = ", ".join(p for p in (self.logradouro, self.numero) if p)
        if self.complemento and rua:
            rua += f" ({self.complemento})"
        cep = f"CEP {self.cep[:5]}-{self.cep[5:]}" if len(self.cep) == 8 else ""
        return " · ".join(p for p in (rua, self.bairro, self.local, cep) if p)


# O que a conta pode exigir no cadastro manual de empresa. O nome é sempre exigido.
CAMPOS_EXIGIVEIS = [
    ("cnpj", "CNPJ"),
    ("razao_social", "Razão social"),
    ("inscricao_estadual", "Inscrição estadual"),
    ("porte", "Porte"),
    ("funcionarios", "Funcionários"),
    ("setor", "Setor"),
    ("cep", "CEP"),
    ("logradouro", "Endereço"),
    ("numero", "Número"),
    ("bairro", "Bairro"),
    ("cidade", "Cidade"),
    ("uf", "UF"),
    ("telefone", "Telefone"),
    ("email", "E-mail"),
    ("site", "Site"),
]
EXIGIDOS_DE_SAIDA = ["cnpj", "razao_social", "cidade", "uf"]


def _exigidos_de_saida():
    return list(EXIGIDOS_DE_SAIDA)


class CadastroDeEmpresas(DaConta):
    """As regras do cadastro manual de empresa nesta conta. Uma por conta (ver comercial.cadastro)."""

    exigidos = models.JSONField("campos exigidos", default=_exigidos_de_saida, blank=True)
    contato_exigido = models.BooleanField(
        "exigir telefone ou e-mail",
        default=False,
        help_text="Pelo menos um dos dois. Use quando a equipe só deve cadastrar empresa com meio de contato.",
    )
    consultar_receita = models.BooleanField(
        "buscar os dados pelo CNPJ",
        default=True,
        help_text="Ao digitar o CNPJ, o sistema busca os dados públicos da Receita e preenche o cadastro.",
    )

    class Meta:
        verbose_name = "cadastro de empresas"
        verbose_name_plural = "cadastros de empresas"
        constraints = [models.UniqueConstraint(fields=["conta"], name="cadastro_de_empresas_um_por_conta")]


class Pessoa(DaConta):
    """Com quem se fala dentro da empresa."""

    empresa = models.ForeignKey(Empresa, on_delete=models.CASCADE, related_name="pessoas")
    nome = models.CharField("nome", max_length=160)
    cargo = models.CharField("cargo", max_length=120, blank=True)
    email = models.EmailField("e-mail", blank=True)
    telefone = models.CharField("telefone", max_length=40, blank=True)
    observacoes = models.TextField("observações", blank=True)
    criada_em = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["nome", "pk"]

    def __str__(self):
        return self.nome


class Funil(DaConta):
    nome = models.CharField("nome", max_length=80)
    ativo = models.BooleanField("ativo", default=True)
    ordem = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ["ordem", "pk"]
        verbose_name_plural = "funis"

    def __str__(self):
        return self.nome


class TipoDeAtividade(models.TextChoices):
    LIGACAO = "ligacao", "Ligação"
    REUNIAO = "reuniao", "Reunião"
    VISITA = "visita", "Visita"
    EMAIL = "email", "E-mail"
    MENSAGEM = "mensagem", "Mensagem"
    TAREFA = "tarefa", "Tarefa"


# Campos do negócio que uma etapa pode exigir antes de deixar avançar.
EXIGIVEIS = {
    "valor": "Valor",
    "fechamento_previsto": "Fechamento previsto",
    "pessoa": "Pessoa principal",
    "origem": "Origem",
}


class Etapa(DaConta):
    funil = models.ForeignKey(Funil, on_delete=models.CASCADE, related_name="etapas")
    nome = models.CharField("nome", max_length=80)
    ordem = models.PositiveIntegerField(default=0)
    probabilidade = models.PositiveIntegerField(
        "probabilidade de fechamento (%)",
        default=50,
        validators=[MinValueValidator(0), MaxValueValidator(100)],
    )
    prazo_dias = models.PositiveIntegerField(
        "prazo máximo na etapa (dias)",
        null=True,
        blank=True,
        help_text="Passou disso, o negócio ganha o selo de parado. Vazio = sem prazo.",
    )
    objetivo = models.CharField("objetivo da etapa", max_length=200, blank=True)
    o_que_fazer = models.TextField("o que fazer", blank=True)
    # Chaves de EXIGIVEIS: o que precisa estar preenchido para o negócio sair daqui para frente.
    campos_exigidos = models.JSONField(default=list, blank=True)
    # Tipos de atividade (TipoDeAtividade) que precisam estar feitos no negócio para ele avançar.
    atividades_exigidas = models.JSONField(default=list, blank=True)

    class Meta:
        ordering = ["funil", "ordem", "pk"]

    def __str__(self):
        return self.nome

    @property
    def exigidos(self):
        return [(chave, EXIGIVEIS[chave]) for chave in self.campos_exigidos if chave in EXIGIVEIS]

    @property
    def atividades(self):
        rotulos = dict(TipoDeAtividade.choices)
        return [(tipo, rotulos[tipo]) for tipo in self.atividades_exigidas if tipo in rotulos]


class MotivoDePerda(DaConta):
    nome = models.CharField("motivo", max_length=80)
    ativo = models.BooleanField("ativo", default=True)
    ordem = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ["ordem", "pk"]
        verbose_name = "motivo de perda"
        verbose_name_plural = "motivos de perda"

    def __str__(self):
        return self.nome


class Negocio(DaConta):
    """Uma oportunidade de venda para uma empresa."""

    class Situacao(models.TextChoices):
        ABERTO = "aberto", "Aberto"
        GANHO = "ganho", "Ganho"
        PERDIDO = "perdido", "Perdido"
        CONGELADO = "congelado", "Congelado"

    class Origem(models.TextChoices):
        PROSPECCAO = "prospeccao", "Prospecção ativa"
        INDICACAO = "indicacao", "Indicação"
        SITE = "site", "Site ou formulário"
        MARKETING = "marketing", "Campanha de marketing"
        EVENTO = "evento", "Evento"
        BASE = "base", "Cliente da base"
        OUTRA = "outra", "Outra"

    titulo = models.CharField("título", max_length=160)
    # RESTRICT: não se apaga empresa, funil ou etapa com negócio; excluir a conta inteira leva tudo.
    empresa = models.ForeignKey(Empresa, on_delete=models.RESTRICT, related_name="negocios")
    pessoa = models.ForeignKey(
        Pessoa, null=True, blank=True, on_delete=models.SET_NULL, related_name="negocios"
    )
    funil = models.ForeignKey(Funil, on_delete=models.RESTRICT, related_name="negocios")
    etapa = models.ForeignKey(Etapa, on_delete=models.RESTRICT, related_name="negocios")
    responsavel = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="+",
    )
    valor = models.DecimalField("valor", max_digits=14, decimal_places=2, null=True, blank=True)
    fechamento_previsto = models.DateField("fechamento previsto", null=True, blank=True)
    origem = models.CharField("origem", max_length=12, choices=Origem.choices, blank=True)
    situacao = models.CharField(
        "situação", max_length=10, choices=Situacao.choices, default=Situacao.ABERTO
    )
    motivo_perda = models.ForeignKey(
        MotivoDePerda, null=True, blank=True, on_delete=models.RESTRICT, related_name="+"
    )
    detalhe_perda = models.CharField("detalhe da perda", max_length=300, blank=True)
    observacoes = models.TextField("observações", blank=True)
    criado_em = models.DateTimeField(auto_now_add=True)
    atualizado_em = models.DateTimeField(auto_now=True)
    etapa_desde = models.DateTimeField(default=timezone.now)
    fechado_em = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-criado_em", "-pk"]
        verbose_name = "negócio"
        indexes = [
            models.Index(fields=["conta", "situacao", "funil"]),
            models.Index(fields=["conta", "responsavel", "situacao"]),
        ]

    def __str__(self):
        return self.titulo

    @property
    def aberto(self):
        return self.situacao == self.Situacao.ABERTO

    @property
    def dias_na_etapa(self):
        return max((timezone.now() - self.etapa_desde).days, 0)

    @property
    def parado(self):
        """Aberto e há mais dias na etapa do que o prazo dela permite."""
        prazo = self.etapa.prazo_dias
        return self.aberto and prazo is not None and self.dias_na_etapa > prazo

    def preenchido(self, chave):
        if chave == "pessoa":
            return self.pessoa_id is not None
        return getattr(self, chave) not in (None, "")


class HistoricoDoNegocio(DaConta):
    class Tipo(models.TextChoices):
        CRIADO = "criado", "Negócio criado"
        ETAPA = "etapa", "Mudou de etapa"
        FUNIL = "funil", "Mudou de funil"
        RESPONSAVEL = "responsavel", "Mudou de responsável"
        GANHO = "ganho", "Ganho"
        PERDIDO = "perdido", "Perdido"
        CONGELADO = "congelado", "Congelado"
        REABERTO = "reaberto", "Reaberto"

    negocio = models.ForeignKey(Negocio, on_delete=models.CASCADE, related_name="historico")
    tipo = models.CharField(max_length=12, choices=Tipo.choices)
    de = models.CharField(max_length=160, blank=True)
    para = models.CharField(max_length=160, blank=True)
    quem = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+"
    )
    quem_nome = models.CharField(max_length=160, blank=True)
    quando = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-quando", "-pk"]

    def __str__(self):
        return f"{self.get_tipo_display()} · {self.negocio_id}"


class Atividade(DaConta):
    """Um compromisso ou tarefa: ligação, reunião, visita, e-mail, mensagem ou tarefa.

    Sempre ligada a uma empresa; pode apontar também o negócio e a pessoa.
    Feita quando tem feita_em; antes disso, está pendente.
    """

    Tipo = TipoDeAtividade

    tipo = models.CharField("tipo", max_length=10, choices=TipoDeAtividade.choices)
    titulo = models.CharField("assunto", max_length=160)
    inicio = models.DateTimeField("início", db_index=True)
    duracao_min = models.PositiveIntegerField("duração (minutos)", null=True, blank=True)
    responsavel = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    empresa = models.ForeignKey(Empresa, on_delete=models.CASCADE, related_name="atividades")
    negocio = models.ForeignKey(
        Negocio, null=True, blank=True, on_delete=models.CASCADE, related_name="atividades"
    )
    pessoa = models.ForeignKey(
        Pessoa, null=True, blank=True, on_delete=models.SET_NULL, related_name="atividades"
    )
    descricao = models.TextField("descrição", blank=True)
    resultado = models.TextField("resultado", blank=True)
    feita_em = models.DateTimeField(null=True, blank=True)
    criada_em = models.DateTimeField(auto_now_add=True)
    criada_por = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+"
    )

    class Meta:
        ordering = ["inicio", "pk"]
        indexes = [
            models.Index(fields=["conta", "responsavel", "feita_em", "inicio"]),
            models.Index(fields=["conta", "negocio", "feita_em"]),
        ]

    def __str__(self):
        return self.titulo

    @property
    def feita(self):
        return self.feita_em is not None

    @property
    def atrasada(self):
        """Pendente e de um dia que já passou."""
        return not self.feita and timezone.localtime(self.inicio).date() < timezone.localdate()

    @property
    def fim(self):
        from datetime import timedelta

        return self.inicio + timedelta(minutes=self.duracao_min) if self.duracao_min else None


class ResumoDiario(DaConta):
    """Marca que o resumo do dia já foi enviado à pessoa, para não mandar duas vezes."""

    usuario = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="+")
    dia = models.DateField()
    enviado_em = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["conta", "usuario", "dia"], name="um_resumo_por_dia"),
        ]
