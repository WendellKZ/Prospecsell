"""Configuração do Prospecsell.

Tudo o que muda de um ambiente para o outro vem do arquivo .env (ver ambiente.exemplo).
"""

import os
import sys
from pathlib import Path
from urllib.parse import parse_qsl, unquote, urlsplit

from django.core.exceptions import ImproperlyConfigured
from django.utils.csp import CSP

BASE_DIR = Path(__file__).resolve().parent.parent


def _carregar_env(caminho):
    """Lê CHAVE=valor do .env, sem dependência externa. Não sobrescreve o ambiente."""
    if not caminho.exists():
        return
    for linha in caminho.read_text(encoding="utf-8").splitlines():
        linha = linha.strip()
        if not linha or linha.startswith("#") or "=" not in linha:
            continue
        chave, valor = linha.split("=", 1)
        os.environ.setdefault(chave.strip(), valor.strip().strip('"').strip("'"))


_carregar_env(BASE_DIR / ".env")


def _env(nome, padrao=""):
    return os.environ.get(nome, padrao)


def _ligado(nome, padrao=False):
    valor = os.environ.get(nome)
    if valor is None:
        return padrao
    return valor.strip().lower() in {"1", "true", "sim", "on"}


def _lista(nome):
    return [item.strip() for item in _env(nome).split(",") if item.strip()]


DEBUG = _ligado("PS_DEBUG")

SECRET_KEY = _env("PS_SECRET_KEY")
if not SECRET_KEY:
    if not DEBUG:
        raise ImproperlyConfigured(
            "Defina PS_SECRET_KEY no arquivo .env (copie o ambiente.exemplo para começar)."
        )
    SECRET_KEY = "chave-insegura-so-para-desenvolvimento"
# Com a chave de desenvolvimento (que está no código, à vista de todos) o cofre não guarda
# tokens de outros serviços: ver nucleo/cofre.py.
PS_CHAVE_INSEGURA = SECRET_KEY == "chave-insegura-so-para-desenvolvimento"

EM_TESTE = "test" in sys.argv[1:2]

ALLOWED_HOSTS = _lista("PS_HOSTS") or (["localhost", "127.0.0.1", "[::1]"] if DEBUG else [])
CSRF_TRUSTED_ORIGINS = _lista("PS_ORIGENS_CONFIAVEIS")

# Endereço público, usado nos links dos e-mails (convite, senha).
PS_URL_BASE = _env("PS_URL_BASE").rstrip("/")

# Hospedagem que informa o próprio endereço (o Render faz isso): o endereço entra sozinho
# nos domínios aceitos, sem precisar repetir no painel dela.
_endereco_da_hospedagem = _env("RENDER_EXTERNAL_HOSTNAME")
if _endereco_da_hospedagem:
    if _endereco_da_hospedagem not in ALLOWED_HOSTS:
        ALLOWED_HOSTS.append(_endereco_da_hospedagem)
    if f"https://{_endereco_da_hospedagem}" not in CSRF_TRUSTED_ORIGINS:
        CSRF_TRUSTED_ORIGINS.append(f"https://{_endereco_da_hospedagem}")
    PS_URL_BASE = PS_URL_BASE or f"https://{_endereco_da_hospedagem}"

# Ambiente de demonstração publicado: libera o "semear" fora do desenvolvimento, com a
# senha vinda de PS_DEMO_SENHA. Nunca ligue onde houver dados de clientes.
PS_DEMONSTRACAO = _ligado("PS_DEMONSTRACAO")
# Endereço da API da Speedio. Só mude se a Speedio mudar o dela.
PS_SPEEDIO_URL = _env("PS_SPEEDIO_URL") or "https://api.speedio.com.br/api"
# De onde vêm os dados públicos do CNPJ (comercial/receita.py), na ordem em que são tentadas.
# Vazio desliga a busca na rede. Nos testes fica vazio: teste nenhum chama serviço de fora.
PS_CNPJ_FONTES = [] if EM_TESTE else [f.strip() for f in os.environ.get("PS_CNPJ_FONTES", "brasilapi,cnpjws").split(",") if f.strip()]
# Os endereços das fontes. Só mude se o serviço mudar o dele; "{cnpj}" marca onde vai o número.
PS_CNPJ_BRASILAPI_URL = _env("PS_CNPJ_BRASILAPI_URL") or "https://brasilapi.com.br/api/cnpj/v1/{cnpj}"
PS_CNPJ_CNPJWS_URL = _env("PS_CNPJ_CNPJWS_URL") or "https://publica.cnpj.ws/cnpj/{cnpj}"

INSTALLED_APPS = [
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "django.contrib.humanize",
    "nucleo",
    "identidade",
    "bastidores",
    "comercial",
    "marketing",
    "prospeccao",
    "paginas",
    "inicio",
    "ajuda",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    # Fora do desenvolvimento, o WhiteNoise entra aqui (ver "Arquivos estáticos", abaixo).
    "django.middleware.csp.ContentSecurityPolicyMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "nucleo.middleware.ContaDaSessao",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "prospecsell.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "templates"],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
                "nucleo.navegacao.contexto",
                "ajuda.contexto.contexto",
            ],
        },
    },
]

WSGI_APPLICATION = "prospecsell.wsgi.application"



def _banco_da_url(url):
    """Lê postgres://usuario:senha@host:porta/nome?opcao=valor, como as hospedagens entregam."""
    partes = urlsplit(url)
    if partes.scheme not in {"postgres", "postgresql"}:
        raise ImproperlyConfigured("DATABASE_URL precisa começar com postgres:// ou postgresql://.")
    banco = {
        "ENGINE": "django.db.backends.postgresql",
        "NAME": unquote(partes.path.lstrip("/")),
        "USER": unquote(partes.username or ""),
        "PASSWORD": unquote(partes.password or ""),
        "HOST": partes.hostname or "",
        "PORT": str(partes.port or ""),
        "CONN_MAX_AGE": 60,
        "CONN_HEALTH_CHECKS": True,
    }
    opcoes = dict(parse_qsl(partes.query))
    if opcoes:
        banco["OPTIONS"] = opcoes
    return banco


# Banco: a URL da hospedagem (PS_DATABASE_URL ou DATABASE_URL) vem primeiro; depois, o
# Postgres descrito campo a campo (PS_DB_NOME); sem nenhum, SQLite (desenvolvimento).
_url_do_banco = _env("PS_DATABASE_URL") or _env("DATABASE_URL")
if _url_do_banco:
    DATABASES = {"default": _banco_da_url(_url_do_banco)}
elif _env("PS_DB_NOME"):
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.postgresql",
            "NAME": _env("PS_DB_NOME"),
            "USER": _env("PS_DB_USUARIO"),
            "PASSWORD": _env("PS_DB_SENHA"),
            "HOST": _env("PS_DB_HOST", "localhost"),
            "PORT": _env("PS_DB_PORTA", "5432"),
        }
    }
else:
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.sqlite3",
            "NAME": BASE_DIR / "db.sqlite3",
        }
    }

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

AUTH_USER_MODEL = "identidade.Usuario"
LOGIN_URL = "identidade:entrar"
LOGIN_REDIRECT_URL = "inicio:inicio"
LOGOUT_REDIRECT_URL = "identidade:entrar"

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {
        "NAME": "django.contrib.auth.password_validation.MinimumLengthValidator",
        "OPTIONS": {"min_length": 10},
    },
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]
PASSWORD_RESET_TIMEOUT = 60 * 60  # o link de senha vale 1 hora

LANGUAGE_CODE = "pt-br"
TIME_ZONE = "America/Sao_Paulo"
USE_I18N = True
USE_TZ = True

# Arquivos estáticos. No desenvolvimento, o runserver entrega. Fora dele, o WhiteNoise
# entrega o que o "collectstatic" juntou, comprimido e com o nome marcado pelo conteúdo
# (o navegador guarda por muito tempo e troca sozinho quando o arquivo muda).
STATIC_URL = "static/"
STATICFILES_DIRS = [BASE_DIR / "static"]
STATIC_ROOT = BASE_DIR / "staticfiles"
if not DEBUG and not EM_TESTE:
    MIDDLEWARE.insert(1, "whitenoise.middleware.WhiteNoiseMiddleware")
    STORAGES = {
        "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
        "staticfiles": {"BACKEND": "whitenoise.storage.CompressedManifestStaticFilesStorage"},
    }

# Sessão e cookies
SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SAMESITE = "Lax"
SESSION_COOKIE_AGE = 60 * 60 * 24 * 14
CSRF_COOKIE_SAMESITE = "Lax"
X_FRAME_OPTIONS = "DENY"
SECURE_CONTENT_TYPE_NOSNIFF = True
SECURE_REFERRER_POLICY = "same-origin"
if not DEBUG:
    SESSION_COOKIE_SECURE = True
    CSRF_COOKIE_SECURE = True
    SECURE_SSL_REDIRECT = _ligado("PS_FORCAR_HTTPS", True)
    SECURE_HSTS_SECONDS = int(_env("PS_HSTS_SEGUNDOS", "0") or 0)
    SECURE_PROXY_SSL_HEADER = (
        ("HTTP_X_FORWARDED_PROTO", "https") if _ligado("PS_ATRAS_DE_PROXY") else None
    )

# Política de conteúdo: nada de script ou estilo fora dos arquivos do próprio app.
SECURE_CSP = {
    "default-src": [CSP.SELF],
    "script-src": [CSP.SELF],
    "style-src": [CSP.SELF],
    "font-src": [CSP.SELF],
    "img-src": [CSP.SELF, "data:"],
    "form-action": [CSP.SELF],
    "base-uri": [CSP.SELF],
    "frame-ancestors": [CSP.NONE],
    "object-src": [CSP.NONE],
}

# E-mail: com PS_EMAIL_HOST vai por SMTP; sem ele, sai no terminal.
if _env("PS_EMAIL_HOST"):
    EMAIL_BACKEND = "django.core.mail.backends.smtp.EmailBackend"
    EMAIL_HOST = _env("PS_EMAIL_HOST")
    EMAIL_PORT = int(_env("PS_EMAIL_PORTA", "587"))
    EMAIL_HOST_USER = _env("PS_EMAIL_USUARIO")
    EMAIL_HOST_PASSWORD = _env("PS_EMAIL_SENHA")
    EMAIL_USE_TLS = _ligado("PS_EMAIL_TLS", True)
else:
    EMAIL_BACKEND = "django.core.mail.backends.console.EmailBackend"
DEFAULT_FROM_EMAIL = _env("PS_EMAIL_REMETENTE", "Prospecsell <nao-responda@prospecsell.local>")

# Fila de tarefas. Nesta fase roda na hora, no próprio pedido. Quando houver
# conectores (Speedio, e-mail em massa), troca-se o backend por um com worker,
# sem mudar quem chama .enqueue().
TASKS = {
    "default": {
        "BACKEND": "django.tasks.backends.immediate.ImmediateBackend",
    }
}

# Entrar: tentativas erradas antes da pausa, e o tamanho da pausa.
PS_ENTRAR_TENTATIVAS = 5
PS_ENTRAR_PAUSA_SEGUNDOS = 15 * 60

# Convite: validade do link.
PS_CONVITE_DIAS = 7

# Nos testes, um hash rápido de senha (o padrão é lento de propósito).
if EM_TESTE:
    PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "handlers": {"console": {"class": "logging.StreamHandler"}},
    "loggers": {"prospecsell": {"handlers": ["console"], "level": "INFO"}},
}
