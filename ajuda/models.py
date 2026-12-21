"""O que o Tino guarda: a voz ligada ou não, e o passo a passo já concluído.

Preferência e progresso são da pessoa, não da conta: quem está em duas contas
leva a mesma escolha para as duas.
"""

from django.conf import settings
from django.db import models


class PreferenciaAjuda(models.Model):
    usuario = models.OneToOneField(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="ajuda"
    )
    voz = models.BooleanField("ler em voz alta", default=False)
    canto_fechado = models.BooleanField("Tino recolhido", default=False)

    class Meta:
        verbose_name = "preferência de ajuda"
        verbose_name_plural = "preferências de ajuda"

    def __str__(self):
        return f"Ajuda de {self.usuario_id}"

    @classmethod
    def de(cls, usuario):
        return cls.objects.get_or_create(usuario=usuario)[0]


class GuiaConcluido(models.Model):
    usuario = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="guias_concluidos"
    )
    guia = models.CharField(max_length=60)
    em = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "guia concluído"
        verbose_name_plural = "guias concluídos"
        constraints = [
            models.UniqueConstraint(fields=["usuario", "guia"], name="ajuda_guia_por_pessoa")
        ]

    def __str__(self):
        return self.guia


class PerguntaDoCliente(models.Model):
    """Toda pergunta escrita ao Tino, respondida ou não.

    É o que diz ao suporte de vocês onde o manual está furado: a lista das
    perguntas sem resposta é a pauta do que escrever a seguir.
    Guarda o texto da pergunta, a conta e a tela. Não guarda resposta nenhuma
    do cliente nem dado de negócio dele.
    """

    conta = models.ForeignKey("identidade.Conta", on_delete=models.CASCADE,
                              related_name="perguntas_ajuda")
    usuario = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL,
                                null=True, related_name="perguntas_ajuda")
    pergunta = models.CharField(max_length=300)
    perfil = models.CharField(max_length=20, blank=True)
    rota = models.CharField("tela de onde perguntou", max_length=80, blank=True)
    achou = models.BooleanField(default=False)
    resposta = models.CharField("o que o Tino respondeu", max_length=200, blank=True)
    pontos = models.FloatField(default=0)
    em = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "pergunta ao Tino"
        verbose_name_plural = "perguntas ao Tino"
        ordering = ["-em"]
        indexes = [models.Index(fields=["achou", "-em"])]

    def __str__(self):
        return self.pergunta
