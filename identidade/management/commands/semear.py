import os
import secrets
import string
from pathlib import Path

from django.conf import settings
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from identidade.models import Conta, Usuario, Vinculo
from nucleo.models import Registro, registrar

NOME_DO_ARQUIVO = "acessos-demo.txt"
MARCA_DA_SENHA = "Senha de todos:"

ADMIN_GERAL = "admin@prospecsell.local"


def arquivo_de_acessos():
    """Onde ficam os acessos de demonstração. Fora do Git (ver .gitignore)."""
    return Path(settings.BASE_DIR) / NOME_DO_ARQUIVO


def _senha_guardada():
    caminho = arquivo_de_acessos()
    if not caminho.exists():
        return ""
    for linha in caminho.read_text(encoding="utf-8").splitlines():
        if linha.strip().startswith(MARCA_DA_SENHA):
            return linha.split(MARCA_DA_SENHA, 1)[1].strip()
    return ""


def _senha_nova():
    letras = string.ascii_letters + string.digits
    return "".join(secrets.choice(letras) for _ in range(14))


class Command(BaseCommand):
    help = (
        "Cria dados de demonstração: um administrador geral, um usuário da plataforma e duas "
        f"contas com pessoas. No desenvolvimento (PS_DEBUG=1) os acessos ficam em {NOME_DO_ARQUIVO}. "
        "Num ambiente de demonstração publicado (PS_DEMONSTRACAO=1) a senha vem de PS_DEMO_SENHA "
        "e não é mostrada nem gravada em arquivo."
    )

    def add_arguments(self, parser):
        parser.add_argument(
            "--senha",
            help="Define a senha de todos os usuários de demonstração.",
        )
        parser.add_argument(
            "--nova-senha",
            action="store_true",
            help="Gera uma senha nova no lugar da que está guardada.",
        )

    @transaction.atomic
    def handle(self, *args, **opcoes):
        publicado = not settings.DEBUG
        if publicado and not settings.PS_DEMONSTRACAO:
            raise CommandError(
                "O semear só roda em desenvolvimento (PS_DEBUG=1) ou num ambiente de "
                "demonstração (PS_DEMONSTRACAO=1)."
            )

        if publicado:
            # Na internet, a senha é escolhida por quem publica, no painel da hospedagem.
            senha = opcoes["senha"] or os.environ.get("PS_DEMO_SENHA", "")
            if not senha:
                raise CommandError(
                    "Defina PS_DEMO_SENHA no painel da hospedagem: é a senha dos acessos de demonstração."
                )
            try:
                validate_password(senha)
            except ValidationError as erro:
                raise CommandError("PS_DEMO_SENHA é fraca: " + " ".join(erro.messages)) from erro
        else:
            # A senha se mantém de uma execução para a outra: vem do arquivo de acessos.
            senha = (
                opcoes["senha"] or ("" if opcoes["nova_senha"] else _senha_guardada()) or _senha_nova()
            )

        def pessoa(email, nome, **extras):
            usuario, _ = Usuario.objects.get_or_create(email=email, defaults={"nome": nome})
            usuario.nome = nome
            usuario.is_active = True
            for campo, valor in extras.items():
                setattr(usuario, campo, valor)
            usuario.set_password(senha)
            usuario.save()
            return usuario

        def conta(identificador, nome, plano, limite):
            obj, _ = Conta.objects.get_or_create(
                identificador=identificador,
                defaults={"nome": nome, "plano": plano, "limite_usuarios": limite},
            )
            return obj

        def vincular(usuario, obj, perfil):
            vinculo, criado = Vinculo.objects.get_or_create(
                usuario=usuario, conta=obj, defaults={"perfil": perfil}
            )
            if criado:
                registrar(
                    obj,
                    usuario,
                    Registro.Acao.CONVITE_ACEITO,
                    f"{usuario.nome} entrou como {vinculo.get_perfil_display()}",
                )

        aurora = conta("aurora-demo", "Aurora Demonstração", Conta.Plano.EQUIPE, 8)
        boreal = conta("boreal-demo", "Boreal Demonstração", Conta.Plano.INICIAL, 4)
        # Bancos semeados antes do administrador geral tinham a Boreal com 3 lugares.
        if boreal.limite_usuarios < 4:
            boreal.limite_usuarios = 4
            boreal.save(update_fields=["limite_usuarios"])

        # Um acesso que abre tudo: o painel da plataforma e as duas contas, como administrador.
        geral = pessoa(ADMIN_GERAL, "Administrador Geral", is_staff=True, is_superuser=True)
        vincular(geral, aurora, Vinculo.Perfil.ADMIN)
        vincular(geral, boreal, Vinculo.Perfil.ADMIN)

        pessoa("plataforma@prospecsell.local", "Equipe Prospecsell", is_staff=True, is_superuser=True)

        ana = pessoa("ana@aurora.local", "Ana Ribeiro")
        vincular(ana, aurora, Vinculo.Perfil.ADMIN)
        bruno = pessoa("bruno@aurora.local", "Bruno Tavares")
        vincular(bruno, aurora, Vinculo.Perfil.GESTOR)
        carla = pessoa("carla@aurora.local", "Carla Nogueira")
        vincular(carla, aurora, Vinculo.Perfil.VENDEDOR)
        vincular(pessoa("diego@aurora.local", "Diego Faria"), aurora, Vinculo.Perfil.MARKETING)

        elisa = pessoa("elisa@boreal.local", "Elisa Prado")
        vincular(elisa, boreal, Vinculo.Perfil.ADMIN)
        # A Ana está nas duas contas, para testar a troca de conta.
        vincular(ana, boreal, Vinculo.Perfil.VENDEDOR)

        # Empresas, pessoas e negócios inventados, só em conta que ainda não tem empresa.
        from comercial.demonstracao import semear_atividades, semear_conta

        semear_conta(aurora, admin=ana, gestor=bruno, vendedor=carla)
        semear_conta(boreal, admin=elisa, vendedor=ana)
        # Atividades de demonstração, só em conta que ainda não tem nenhuma.
        semear_atividades(aurora)
        semear_atividades(boreal)
        # Contatos, segmentos e e-mails de demonstração, só em conta que ainda não tem contatos.
        from marketing.demonstracao import semear_fluxos, semear_marketing

        semear_marketing(aurora, admin=ana)
        semear_marketing(boreal, admin=elisa)
        # Um fluxo de boas-vindas ligado, só em conta que ainda não tem fluxo.
        semear_fluxos(aurora, admin=ana)
        semear_fluxos(boreal, admin=elisa)
        # Uma página no ar e um rascunho do assistente, só em conta que ainda não tem página.
        from paginas.demonstracao import semear_paginas

        semear_paginas(aurora, admin=ana)
        semear_paginas(boreal, admin=elisa)

        linhas = [
            "Prospecsell: acessos de demonstração (só para desenvolvimento)",
            "Este arquivo fica fora do Git. Não use estes acessos em produção.",
            "",
            f"{MARCA_DA_SENHA} {senha}",
            "",
            f"Administrador geral .. {ADMIN_GERAL}   (plataforma e as duas contas)",
            "Plataforma ........... plataforma@prospecsell.local   (abre /bastidores/)",
            "Aurora, admin ........ ana@aurora.local   (também está na Boreal)",
            "Aurora, gestor ....... bruno@aurora.local",
            "Aurora, vendedora .... carla@aurora.local",
            "Aurora, marketing .... diego@aurora.local",
            "Boreal, admin ........ elisa@boreal.local",
            "",
            "Para trocar a senha de todos: python manage.py semear --nova-senha",
        ]
        if publicado:
            # Nada de senha em arquivo nem no registro da hospedagem.
            self.stdout.write(self.style.SUCCESS("Dados de demonstração prontos."))
            for linha in linhas[5:12]:
                self.stdout.write("  " + linha)
            self.stdout.write("  A senha de todos é a de PS_DEMO_SENHA.")
            return

        arquivo_de_acessos().write_text("\n".join(linhas) + "\n", encoding="utf-8")

        self.stdout.write(self.style.SUCCESS("Dados de demonstração prontos."))
        self.stdout.write("")
        for linha in linhas[3:]:
            self.stdout.write("  " + linha if linha else "")
        self.stdout.write("")
        self.stdout.write(f"  Os acessos também ficaram em {NOME_DO_ARQUIVO}.")
