"""Quem abre o Marketing: o administrador, o gestor e o perfil Marketing."""

from identidade.models import Vinculo

PERFIS = (Vinculo.Perfil.ADMIN, Vinculo.Perfil.GESTOR, Vinculo.Perfil.MARKETING)
# Ajustes do envio (remetente, teto diário) ficam com quem administra.
AJUSTES = (Vinculo.Perfil.ADMIN, Vinculo.Perfil.MARKETING)
