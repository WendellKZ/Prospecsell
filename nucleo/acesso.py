"""Quem pode abrir o quê. O servidor confere sempre; a tela só esconde."""

from functools import wraps

from django.contrib.auth.views import redirect_to_login
from django.core.exceptions import PermissionDenied
from django.http import Http404
from django.shortcuts import redirect


def exige_conta(view):
    """Pessoa logada e dentro de uma conta ativa."""

    @wraps(view)
    def interna(request, *args, **kwargs):
        if not request.user.is_authenticated:
            return redirect_to_login(request.get_full_path())
        if request.conta is None:
            return redirect("identidade:contas")
        return view(request, *args, **kwargs)

    return interna


def exige_perfil(*perfis):
    """Dentro da conta e com um dos perfis. Fora deles, 403."""

    def decorador(view):
        @wraps(view)
        @exige_conta
        def interna(request, *args, **kwargs):
            if request.vinculo.perfil not in perfis:
                raise PermissionDenied("Seu perfil nesta conta não abre esta área.")
            return view(request, *args, **kwargs)

        return interna

    return decorador


def exige_plataforma(view):
    """Só a equipe do Prospecsell. Para os outros a página não existe (404)."""

    @wraps(view)
    def interna(request, *args, **kwargs):
        if not request.user.is_authenticated:
            return redirect_to_login(request.get_full_path())
        if not request.user.is_staff:
            raise Http404
        return view(request, *args, **kwargs)

    return interna
