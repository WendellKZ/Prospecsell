import hashlib
import json

from django.conf import settings
from django.contrib import messages
from django.contrib.auth import authenticate, login, logout, update_session_auth_hash
from django.contrib.auth import views as auth_views
from django.contrib.auth.decorators import login_required
from django.core.cache import cache
from django.core.exceptions import PermissionDenied
from django.http import Http404, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse, reverse_lazy
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.cache import never_cache
from django.views.decorators.debug import sensitive_post_parameters
from django.views.decorators.http import require_POST

from nucleo.acesso import exige_perfil
from nucleo.middleware import CHAVE_DA_SESSAO
from nucleo.models import Registro, registrar

from . import servicos
from .forms import (
    ContaForm,
    ConviteForm,
    EntrarForm,
    MeusDadosForm,
    NovaPessoaForm,
    NovaSenhaForm,
    PedirSenhaForm,
    TrocarSenhaForm,
)
from .models import Conta, Convite, Usuario, Vinculo

ADMIN = Vinculo.Perfil.ADMIN
GESTOR = Vinculo.Perfil.GESTOR


# ---------------------------------------------------------------- entrar e sair


def _chave_de_tentativas(request, email):
    ip = request.META.get("REMOTE_ADDR", "")
    resumo = hashlib.sha256(f"{email}|{ip}".encode()).hexdigest()
    return f"ps:entrar:{resumo}"


def _destino_seguro(request, destino):
    if destino and url_has_allowed_host_and_scheme(
        destino, allowed_hosts={request.get_host()}, require_https=request.is_secure()
    ):
        return destino
    return ""


def _depois_de_entrar(request, destino=""):
    """Escolhe a conta quando só há uma e decide para onde a pessoa vai."""
    vinculos = [v for v in servicos.contas_de(request.user) if v.conta.ativa]
    if len(vinculos) == 1 and request.session.get(CHAVE_DA_SESSAO) != vinculos[0].conta_id:
        _usar_conta(request, vinculos[0])
    if destino:
        return redirect(destino)
    if len(vinculos) == 1:
        return redirect("inicio:inicio")
    if not vinculos and request.user.is_staff:
        return redirect("bastidores:contas")
    return redirect("identidade:contas")


def _usar_conta(request, vinculo):
    request.session[CHAVE_DA_SESSAO] = vinculo.conta_id
    registrar(vinculo.conta, request.user, Registro.Acao.ENTROU, "Entrou na conta")


@sensitive_post_parameters("senha")
@never_cache
def entrar(request):
    destino = _destino_seguro(request, request.POST.get("next") or request.GET.get("next"))
    if request.user.is_authenticated:
        return _depois_de_entrar(request, destino)

    form = EntrarForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        email = form.cleaned_data["email"]
        chave = _chave_de_tentativas(request, email)
        if cache.get(chave, 0) >= settings.PS_ENTRAR_TENTATIVAS:
            form.add_error(None, "Muitas tentativas seguidas. Espere alguns minutos e tente de novo.")
        else:
            usuario = authenticate(request, username=email, password=form.cleaned_data["senha"])
            if usuario is None:
                cache.set(chave, cache.get(chave, 0) + 1, settings.PS_ENTRAR_PAUSA_SEGUNDOS)
                form.add_error(None, "E-mail ou senha incorretos.")
            else:
                cache.delete(chave)
                login(request, usuario)
                return _depois_de_entrar(request, destino)

    return render(request, "identidade/entrar.html", {"form": form, "next": destino})


@require_POST
def sair(request):
    logout(request)
    return redirect("identidade:entrar")


# ------------------------------------------------------------- escolher a conta


@login_required
def contas(request):
    vinculos = list(servicos.contas_de(request.user))
    if request.method == "POST":
        escolhido = next(
            (v for v in vinculos if str(v.conta_id) == request.POST.get("conta")), None
        )
        # Conta que não é da pessoa é tratada como inexistente.
        if escolhido is None:
            raise Http404
        if not escolhido.conta.ativa:
            messages.error(request, "Essa conta está suspensa. Fale com o administrador dela.")
            return redirect("identidade:contas")
        _usar_conta(request, escolhido)
        return redirect("inicio:inicio")
    return render(request, "identidade/contas.html", {"vinculos": vinculos})


# ---------------------------------------------------------------------- convite


@sensitive_post_parameters("senha", "confirmar")
@never_cache
def aceitar_convite(request, segredo):
    convite = Convite.pelo_segredo(segredo)
    if convite is None:
        return render(request, "identidade/convite.html", {"estado": "invalido"}, status=404)

    contexto = {"convite": convite, "conta": convite.conta}
    existente = servicos.usuario_do_email(convite.email)

    if request.user.is_authenticated:
        if request.user.email != convite.email:
            return render(request, "identidade/convite.html", {**contexto, "estado": "outro"})
        if request.method == "POST":
            return _aceitar(request, convite, request.user)
        return render(request, "identidade/convite.html", {**contexto, "estado": "confirmar"})

    if existente is not None:
        # Quem já tem cadastro entra com a própria senha e volta para aceitar.
        messages.info(request, f"Entre com {convite.email} para aceitar o convite.")
        return redirect(f"{reverse('identidade:entrar')}?next={request.path}")

    form = NovaPessoaForm(request.POST or None, email=convite.email)
    if request.method == "POST" and form.is_valid():
        usuario = Usuario.objects.create_user(
            convite.email, form.cleaned_data["senha"], nome=form.cleaned_data["nome"]
        )
        login(request, usuario, backend="django.contrib.auth.backends.ModelBackend")
        return _aceitar(request, convite, usuario)
    return render(request, "identidade/convite.html", {**contexto, "estado": "novo", "form": form})


def _aceitar(request, convite, usuario):
    try:
        vinculo = servicos.aceitar(convite, usuario)
    except servicos.RegraQuebrada as erro:
        messages.error(request, str(erro))
        return redirect("identidade:contas")
    request.session[CHAVE_DA_SESSAO] = vinculo.conta_id
    messages.success(request, f"Pronto. Você agora faz parte da conta {vinculo.conta.nome}.")
    return redirect("inicio:inicio")


# ------------------------------------------------------------------ minha conta


@login_required
@sensitive_post_parameters()
def minha_conta(request):
    dados = MeusDadosForm(instance=request.user, prefix="dados")
    senha = TrocarSenhaForm(request.user, prefix="senha")

    if request.method == "POST":
        if request.POST.get("acao") == "senha":
            senha = TrocarSenhaForm(request.user, request.POST, prefix="senha")
            if senha.is_valid():
                senha.save()
                update_session_auth_hash(request, senha.user)
                messages.success(request, "Senha alterada.")
                return redirect("identidade:minha_conta")
        else:
            dados = MeusDadosForm(request.POST, instance=request.user, prefix="dados")
            if dados.is_valid():
                dados.save()
                messages.success(request, "Dados salvos.")
                return redirect("identidade:minha_conta")

    return render(
        request,
        "identidade/minha_conta.html",
        {"dados": dados, "senha": senha, "vinculos": servicos.contas_de(request.user)},
    )


# ----------------------------------------------------------------------- equipe

CHAVE_DO_LINK = "ps_link_do_convite"


@exige_perfil(ADMIN, GESTOR)
def equipe(request):
    eh_admin = request.vinculo.perfil == ADMIN
    form = ConviteForm()

    if request.method == "POST":
        if not eh_admin:
            return _sem_permissao()
        form = ConviteForm(request.POST)
        if form.is_valid():
            try:
                convite, link = servicos.convidar(
                    request.conta,
                    form.cleaned_data["email"],
                    form.cleaned_data["perfil"],
                    por=request.user,
                    request=request,
                )
            except servicos.RegraQuebrada as erro:
                form.add_error(None, str(erro))
            else:
                request.session[CHAVE_DO_LINK] = {"email": convite.email, "link": link}
                messages.success(request, f"Convite enviado para {convite.email}.")
                return redirect("identidade:equipe")

    vinculos = Vinculo.objects.filter(conta=request.conta).select_related("usuario")
    return render(
        request,
        "identidade/equipe.html",
        {
            "form": form,
            "vinculos": vinculos,
            "convites": servicos.convites_pendentes(request.conta),
            "lugares": servicos.lugares(request.conta),
            "perfis": Vinculo.Perfil.choices,
            "eh_admin": eh_admin,
            "link_novo": request.session.pop(CHAVE_DO_LINK, None),
        },
    )


def _sem_permissao():
    raise PermissionDenied("Só o administrador da conta faz isso.")


@require_POST
@exige_perfil(ADMIN)
def equipe_pessoa(request, pk):
    """Muda o perfil, desativa ou reativa alguém da conta."""
    # O filtro pela conta faz o vínculo de outra conta não existir (404).
    vinculo = get_object_or_404(Vinculo, pk=pk, conta=request.conta)
    acao = request.POST.get("acao")
    try:
        if acao == "perfil":
            servicos.mudar_perfil(vinculo, request.POST.get("perfil"), request.user)
            messages.success(request, "Perfil alterado.")
        elif acao == "desativar":
            servicos.desativar(vinculo, request.user)
            messages.success(request, f"{vinculo.usuario} não entra mais nesta conta.")
        elif acao == "reativar":
            servicos.reativar(vinculo, request.user)
            messages.success(request, f"{vinculo.usuario} voltou a ter acesso.")
        else:
            raise Http404
    except servicos.RegraQuebrada as erro:
        messages.error(request, str(erro))
    return redirect("identidade:equipe")


@require_POST
@exige_perfil(ADMIN)
def equipe_convite(request, pk):
    """Cancela um convite pendente ou gera um link novo para ele."""
    convite = get_object_or_404(Convite, pk=pk)  # Convite.objects já é só da conta
    acao = request.POST.get("acao")
    try:
        if acao == "cancelar":
            servicos.cancelar_convite(convite, request.user)
            messages.success(request, "Convite cancelado.")
        elif acao == "reenviar":
            novo, link = servicos.convidar(
                request.conta, convite.email, convite.perfil, por=request.user, request=request
            )
            request.session[CHAVE_DO_LINK] = {"email": novo.email, "link": link}
            messages.success(request, f"Link novo enviado para {novo.email}. O anterior não vale mais.")
        else:
            raise Http404
    except servicos.RegraQuebrada as erro:
        messages.error(request, str(erro))
    return redirect("identidade:equipe")


# ---------------------------------------------------------------- configurações


@exige_perfil(ADMIN)
def configuracoes(request):
    form = ContaForm(request.POST or None, instance=request.conta)
    if request.method == "POST" and form.is_valid():
        if form.has_changed():
            form.save()
            registrar(
                request.conta,
                request.user,
                Registro.Acao.CONTA_EDITADA,
                f"Nome da conta alterado para {request.conta.nome}",
            )
        messages.success(request, "Configurações salvas.")
        return redirect("identidade:configuracoes")
    return render(
        request,
        "identidade/configuracoes.html",
        {"form": form, "lugares": servicos.lugares(request.conta)},
    )


@require_POST
@exige_perfil(ADMIN)
def exportar(request):
    dados = servicos.exportar(request.conta)
    registrar(request.conta, request.user, Registro.Acao.EXPORTOU, "Exportou os dados da conta")
    nome = f"prospecsell-{request.conta.identificador}-{timezone.localdate():%Y-%m-%d}.json"
    resposta = HttpResponse(
        json.dumps(dados, ensure_ascii=False, indent=2),
        content_type="application/json; charset=utf-8",
    )
    resposta["Content-Disposition"] = f'attachment; filename="{nome}"'
    resposta["X-Content-Type-Options"] = "nosniff"
    return resposta


# ------------------------------------------------------------- esqueci a senha


class PedirSenha(auth_views.PasswordResetView):
    template_name = "identidade/senha_pedir.html"
    email_template_name = "identidade/email/senha.txt"
    subject_template_name = "identidade/email/senha_assunto.txt"
    form_class = PedirSenhaForm
    success_url = reverse_lazy("identidade:senha_enviada")
    LIMITE_POR_HORA = 5

    def form_valid(self, form):
        ip = self.request.META.get("REMOTE_ADDR", "")
        chave = "ps:senha:" + hashlib.sha256(ip.encode()).hexdigest()
        pedidos = cache.get(chave, 0)
        if pedidos >= self.LIMITE_POR_HORA:
            # Mesma resposta de sempre: a tela não diz se o e-mail existe nem se houve limite.
            return redirect(self.success_url)
        cache.set(chave, pedidos + 1, 60 * 60)
        return super().form_valid(form)


class SenhaEnviada(auth_views.PasswordResetDoneView):
    template_name = "identidade/senha_enviada.html"


class NovaSenha(auth_views.PasswordResetConfirmView):
    template_name = "identidade/senha_nova.html"
    form_class = NovaSenhaForm
    success_url = reverse_lazy("identidade:senha_pronta")


class SenhaPronta(auth_views.PasswordResetCompleteView):
    template_name = "identidade/senha_pronta.html"
