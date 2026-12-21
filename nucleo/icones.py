"""Os ícones do Prospecsell, desenhados aqui mesmo em SVG.

Geometria simples, traço de 2 px e cantos arredondados, no mesmo espírito dos blocos de cor
da marca. São nossos: nenhum vem de biblioteca de terceiros.

Cada valor é o miolo de um `<svg viewBox="0 0 24 24">`. A cor vem do texto (currentColor),
então o mesmo ícone serve na barra escura e nas telas claras.
"""

from django.utils.safestring import mark_safe

_DESENHOS = {
    # Balão com a pergunta dentro: a ajuda.
    "ajuda": '<path d="M20.5 12.3a8.2 8.2 0 1 1-4.3-7.2"/><path d="M20.5 4.5v4.3h-4.3"/>'
    '<path d="M9.8 9.6a2.3 2.3 0 1 1 3.1 2.2c-.6.2-.9.8-.9 1.4v.6"/><circle cx="12" cy="16.8" r="1"/>',
    # Quatro blocos: a visão geral.
    "inicio": '<rect x="3" y="3" width="7.5" height="7.5" rx="2"/><rect x="13.5" y="3" width="7.5" height="7.5" rx="2"/>'
    '<rect x="3" y="13.5" width="7.5" height="7.5" rx="2"/><rect x="13.5" y="13.5" width="7.5" height="7.5" rx="2"/>',
    # O funil, com a gota que sai embaixo.
    "funil": '<path d="M3.5 4.5h17l-6.2 7.4v6.3l-4.6 2.3v-8.6z"/>',
    # Dia marcado na agenda.
    "atividades": '<rect x="3" y="5" width="18" height="16" rx="3"/><path d="M8 3v4M16 3v4M3 10h18"/>'
    '<path d="M8.6 15.1l2 2 4-4.2"/>',
    # Prédio com janelas.
    "empresas": '<path d="M4 21V5.2a1.2 1.2 0 0 1 1.2-1.2h7.6A1.2 1.2 0 0 1 14 5.2V21"/>'
    '<path d="M14 10h4.8A1.2 1.2 0 0 1 20 11.2V21M2.5 21h19"/><path d="M7.4 8h3.2M7.4 12h3.2M7.4 16h3.2M17 14.5v2.5"/>',
    # Alvo: a empresa que ainda vai virar cliente.
    "prospeccao": '<circle cx="11" cy="11" r="7.5"/><circle cx="11" cy="11" r="2.6"/><path d="M16.4 16.4L21 21"/>',
    # Sinal que se espalha.
    "marketing": '<circle cx="6" cy="12" r="2.4"/><path d="M11.5 7.4a6.4 6.4 0 0 1 0 9.2M15.8 3.6a12 12 0 0 1 0 16.8"/>',
    # Página com o bloco do topo.
    "paginas": '<rect x="3.5" y="3.5" width="17" height="17" rx="3"/><path d="M7.2 8.4h9.6M7.2 12.6h6.4M7.2 16.3h4.2"/>',
    # Duas pessoas.
    "equipe": '<circle cx="9" cy="8" r="3.4"/><path d="M3 20.2c0-3.2 2.7-5.4 6-5.4s6 2.2 6 5.4"/>'
    '<path d="M16.2 5.2a3.4 3.4 0 0 1 0 6.1M17.6 14.9c2.1.6 3.6 2.4 3.6 4.6"/>',
    # Linhas com marca: o que aconteceu, em ordem.
    "registro": '<circle cx="5.2" cy="6.5" r="1.6"/><circle cx="5.2" cy="12" r="1.6"/><circle cx="5.2" cy="17.5" r="1.6"/>'
    '<path d="M10 6.5h10M10 12h10M10 17.5h6.5"/>',
    # Controles deslizantes.
    "configuracoes": '<path d="M3.5 7.5h12M19.5 7.5h1M3.5 16.5h5M12.5 16.5h8"/>'
    '<circle cx="17.2" cy="7.5" r="2.6"/><circle cx="10.2" cy="16.5" r="2.6"/>',
    # Blocos empilhados: as contas da plataforma.
    "contas": '<path d="M12 3l8.5 4.4L12 11.8 3.5 7.4z"/><path d="M3.5 12L12 16.4 20.5 12M3.5 16.6L12 21l8.5-4.4"/>',
    # Mais um.
    "nova": '<rect x="3.5" y="3.5" width="17" height="17" rx="4.5"/><path d="M12 8.2v7.6M8.2 12h7.6"/>',
    # Pessoa: a minha conta.
    "pessoa": '<circle cx="12" cy="8" r="3.6"/><path d="M5 20.4c0-3.5 3.1-5.8 7-5.8s7 2.3 7 5.8"/>',
}


def desenho(nome):
    """O SVG do ícone, pronto para entrar no template. Nome desconhecido devolve vazio."""
    miolo = _DESENHOS.get(nome)
    if not miolo:
        return ""
    return mark_safe(  # noqa: S308 - o conteúdo é este arquivo, não vem de fora
        '<svg class="ps-icone" viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" '
        f'stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" focusable="false">{miolo}</svg>'
    )
