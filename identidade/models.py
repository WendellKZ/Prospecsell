import hashlib
import secrets
from datetime import timedelta

from django.conf import settings
from django.contrib.auth.models import AbstractBaseUser, BaseUserManager, PermissionsMixin
from django.core.validators import MinValueValidator, RegexValidator
from django.db import models
from django.utils import timezone

from nucleo.modelos import DaConta


def normalizar_email(email):
    return (email or "").strip().lower()


class GerenteDeUsuarios(BaseUserManager):
    use_in_migrations = True

    def _criar(self, email, password, **extras):
        email = normalizar_email(email)
        if not email:
            raise ValueError("Informe o e-mail.")
        usuario = self.model(email=email, **extras)
        usuario.set_password(password)
        usuario.save(using=self._db)
        return usuario

    def create_user(self, email, password=None, **extras):
        extras.setdefault("is_staff", False)
        extras.setdefault("is_superuser", False)
        return self._criar(email, password, **extras)

    def create_superuser(self, email, password=None, **extras):
        extras["is_staff"] = True
        extras["is_superuser"] = True
        return self._criar(email, password, **extras)

    def get_by_natural_key(self, email):
        return self.get(email=normalizar_email(email))


class Usuario(AbstractBaseUser, PermissionsMixin):
    """Uma pessoa. O e-mail é a entrada; o mesmo e-mail pode estar em várias contas.

    is_staff marca a equipe do Prospecsell (painel da plataforma), não um perfil de conta.
    """

    email = models.EmailField("e-mail", unique=True)
    nome = models.CharField("nome", max_length=120)
    is_active = models.BooleanField("ativo", default=True)
    is_staff = models.BooleanField("equipe da plataforma", default=False)
    criado_em = models.DateTimeField(auto_now_add=True)

    objects = GerenteDeUsuarios()

    USERNAME_FIELD = "email"
    EMAIL_FIELD = "email"
    REQUIRED_FIELDS = ["nome"]

    class Meta:
        verbose_name = "usuário"
        verbose_name_plural = "usuários"

    def save(self, *args, **kwargs):
        self.email = normalizar_email(self.email)
        super().save(*args, **kwargs)

    def __str__(self):
        return self.nome or self.email

    @property
    def primeiro_nome(self):
        return (self.nome or self.email).split(" ")[0]

    @property
    def iniciais(self):
        partes = [p for p in (self.nome or self.email).split(" ") if p]
        letras = partes[0][:1] + (partes[-1][:1] if len(partes) > 1 else "")
        return letras.upper()


class Conta(models.Model):
    """Uma empresa cliente do Prospecsell. Os dados de cada conta não se misturam."""

    class Plano(models.TextChoices):
        # Nomes provisórios: planos e preços ainda estão em aberto na especificação.
        TESTE = "teste", "Teste"
        INICIAL = "inicial", "Inicial"
        EQUIPE = "equipe", "Equipe"
        EMPRESA = "empresa", "Empresa"

    class Situacao(models.TextChoices):
        ATIVA = "ativa", "Ativa"
        SUSPENSA = "suspensa", "Suspensa"

    nome = models.CharField("nome", max_length=120)
    identificador = models.SlugField(
        "identificador",
        max_length=40,
        unique=True,
        validators=[
            RegexValidator(
                r"^[a-z0-9]+(?:-[a-z0-9]+)*$",
                "Use letras minúsculas, números e hífen (ex.: minha-empresa).",
            )
        ],
        help_text="Nome curto, sem espaços. Vai aparecer nos endereços das páginas da conta.",
    )
    plano = models.CharField("plano", max_length=16, choices=Plano.choices, default=Plano.TESTE)
    limite_usuarios = models.PositiveIntegerField(
        "limite de usuários", default=5, validators=[MinValueValidator(1)]
    )
    limite_contatos = models.PositiveIntegerField(
        "limite de contatos", default=1000, validators=[MinValueValidator(1)]
    )
    situacao = models.CharField(
        "situação", max_length=12, choices=Situacao.choices, default=Situacao.ATIVA
    )
    motivo_suspensao = models.CharField("motivo da suspensão", max_length=200, blank=True)
    suspensa_em = models.DateTimeField(null=True, blank=True)
    criada_em = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["nome"]

    def __str__(self):
        return self.nome

    @property
    def ativa(self):
        return self.situacao == self.Situacao.ATIVA


class Vinculo(models.Model):
    """A pessoa dentro de uma conta, com o perfil que ela tem ali."""

    class Perfil(models.TextChoices):
        ADMIN = "admin", "Administrador"
        GESTOR = "gestor", "Gestor"
        VENDEDOR = "vendedor", "Vendedor"
        MARKETING = "marketing", "Marketing"
        FINANCEIRO = "financeiro", "Financeiro"

    usuario = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="vinculos"
    )
    conta = models.ForeignKey(Conta, on_delete=models.CASCADE, related_name="vinculos")
    perfil = models.CharField(max_length=16, choices=Perfil.choices, default=Perfil.VENDEDOR)
    ativo = models.BooleanField(default=True)
    criado_em = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["usuario", "conta"], name="um_vinculo_por_conta"),
        ]
        ordering = ["usuario__nome", "pk"]

    def __str__(self):
        return f"{self.usuario} em {self.conta} ({self.get_perfil_display()})"


def _resumo(token):
    return hashlib.sha256(token.encode()).hexdigest()


class Convite(DaConta):
    """Convite para entrar na conta. O link vale uma vez e por poucos dias.

    Só o resumo (hash) do segredo fica no banco: quem lê o banco não consegue usar o convite.
    """

    email = models.EmailField("e-mail")
    perfil = models.CharField(
        max_length=16, choices=Vinculo.Perfil.choices, default=Vinculo.Perfil.VENDEDOR
    )
    resumo = models.CharField(max_length=64, unique=True, editable=False)
    criado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+"
    )
    criado_em = models.DateTimeField(auto_now_add=True)
    expira_em = models.DateTimeField()
    aceito_em = models.DateTimeField(null=True, blank=True)
    cancelado_em = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-criado_em"]

    def __str__(self):
        return f"Convite para {self.email}"

    @classmethod
    def emitir(cls, conta, email, perfil, por=None):
        """Cria o convite e devolve (convite, segredo). O segredo só existe aqui."""
        segredo = secrets.token_urlsafe(32)
        convite = cls.todas.create(
            conta=conta,
            email=normalizar_email(email),
            perfil=perfil,
            resumo=_resumo(segredo),
            criado_por=por if getattr(por, "pk", None) else None,
            expira_em=timezone.now() + timedelta(days=settings.PS_CONVITE_DIAS),
        )
        return convite, segredo

    @classmethod
    def pelo_segredo(cls, segredo):
        """O convite ainda utilizável desse segredo, ou None."""
        convite = (
            cls.todas.select_related("conta").filter(resumo=_resumo(segredo or "")).first()
        )
        if convite is None or not convite.pendente or not convite.conta.ativa:
            return None
        return convite

    @property
    def pendente(self):
        return (
            self.aceito_em is None
            and self.cancelado_em is None
            and self.expira_em > timezone.now()
        )

    @property
    def expirado(self):
        return self.aceito_em is None and self.cancelado_em is None and not self.pendente
