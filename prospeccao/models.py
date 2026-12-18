from django.conf import settings
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models

from comercial.models import Empresa
from nucleo.modelos import DaConta


class Conexao(DaConta):
    """A ligação da conta com a Speedio. Uma por conta (ver servicos.conexao)."""

    class Situacao(models.TextChoices):
        DESLIGADA = "desligada", "Desligada"
        ATIVA = "ativa", "Ligada"
        ERRO = "erro", "Com erro"

    # Os dois tokens ficam cifrados (nucleo.cofre). Nunca voltam para a tela.
    token_cifrado = models.TextField(blank=True)
    renovacao_cifrada = models.TextField(blank=True)
    token_ate = models.DateTimeField(null=True, blank=True)
    situacao = models.CharField(max_length=10, choices=Situacao.choices, default=Situacao.DESLIGADA)
    ultimo_erro = models.CharField(max_length=300, blank=True)
    conectada_em = models.DateTimeField(null=True, blank=True)
    conectada_por = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    teto_mensal = models.PositiveIntegerField(
        "teto de consultas por mês",
        default=100,
        validators=[MinValueValidator(1), MaxValueValidator(100000)],
        help_text="Cada consulta por CNPJ pode gastar um crédito da Speedio. Chegou ao teto, a fila espera o mês seguinte.",
    )
    ao_cadastrar = models.BooleanField(
        "consultar ao cadastrar empresa",
        default=False,
        help_text="Toda empresa cadastrada com CNPJ é consultada sozinha. Gasta uma consulta por empresa.",
    )
    decisores_no_marketing = models.BooleanField(
        "decisores viram contatos do Marketing",
        default=False,
        help_text="Com base legal de legítimo interesse. Confirme com o seu jurídico antes de ligar.",
    )

    class Meta:
        verbose_name = "conexão"
        verbose_name_plural = "conexões"
        constraints = [models.UniqueConstraint(fields=["conta"], name="conexao_uma_por_conta")]

    @property
    def ativa(self):
        return self.situacao == self.Situacao.ATIVA


class Lote(DaConta):
    """Uma leva de empresas pedida à Speedio: CNPJs colados, planilha ou uma lista de lá."""

    class Origem(models.TextChoices):
        COLADOS = "colados", "CNPJs colados"
        PLANILHA = "planilha", "Planilha"
        LISTA = "lista", "Lista da Speedio"

    nome = models.CharField(max_length=120)
    origem = models.CharField(max_length=10, choices=Origem.choices)
    # Para as empresas novas da leva.
    responsavel = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    criar_negocio = models.BooleanField(default=False)
    criado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+"
    )
    criado_em = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-criado_em", "-pk"]

    def __str__(self):
        return self.nome


class Consulta(DaConta):
    """Uma empresa pedida à Speedio: a fila, o resultado e o que conta para o teto do mês."""

    class Origem(models.TextChoices):
        BOTAO = "botao", "Botão na empresa"
        CADASTRO = "cadastro", "Cadastro da empresa"
        LOTE = "lote", "Lista de CNPJs"
        LISTA = "lista", "Lista da Speedio"

    class Situacao(models.TextChoices):
        FILA = "fila", "Na fila"
        FEITA = "feita", "Feita"
        NAO_ACHOU = "nao_achou", "Não encontrada"
        FALHOU = "falhou", "Falhou"

    cnpj = models.CharField(max_length=14, blank=True)
    origem = models.CharField(max_length=10, choices=Origem.choices)
    lote = models.ForeignKey(Lote, null=True, blank=True, on_delete=models.CASCADE, related_name="consultas")
    empresa = models.ForeignKey(Empresa, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    # Só para empresa de uma lista da Speedio: os códigos dela lá.
    ref_lista = models.CharField(max_length=80, blank=True)
    ref_empresa = models.CharField(max_length=80, blank=True)
    nome = models.CharField(max_length=200, blank=True)
    situacao = models.CharField(max_length=10, choices=Situacao.choices, default=Situacao.FILA)
    # Conta para o teto do mês (a consulta por CNPJ pode gastar crédito; a de lista, não).
    cobrada = models.BooleanField(default=False)
    empresa_nova = models.BooleanField(default=False)
    pessoas_criadas = models.PositiveSmallIntegerField(default=0)
    tentativas = models.PositiveSmallIntegerField(default=0)
    erro = models.CharField(max_length=300, blank=True)
    criada_por = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    criada_em = models.DateTimeField(auto_now_add=True)
    feita_em = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["pk"]
        indexes = [models.Index(fields=["conta", "situacao"]), models.Index(fields=["conta", "cobrada", "feita_em"])]


class Ficha(DaConta):
    """O que a Speedio informou sobre a empresa e não tem campo no cadastro."""

    empresa = models.OneToOneField(Empresa, on_delete=models.CASCADE, related_name="ficha_speedio")
    dados = models.JSONField(default=dict)
    atualizada_em = models.DateTimeField(auto_now=True)
