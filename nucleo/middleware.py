from .contexto import definir_conta, restaurar

CHAVE_DA_SESSAO = "ps_conta_id"


class ContaDaSessao:
    """Põe a conta escolhida no pedido (request.conta, request.vinculo) e no contexto.

    A conta só vale se a pessoa tem vínculo ativo nela e a conta está ativa.
    Qualquer outra situação deixa o pedido sem conta.
    """

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        request.conta = None
        request.vinculo = None

        usuario = getattr(request, "user", None)
        if usuario is not None and usuario.is_authenticated:
            conta_id = request.session.get(CHAVE_DA_SESSAO)
            if conta_id:
                from identidade.models import Conta, Vinculo

                vinculo = (
                    Vinculo.objects.select_related("conta")
                    .filter(usuario=usuario, conta_id=conta_id, ativo=True)
                    .first()
                )
                if vinculo is None:
                    request.session.pop(CHAVE_DA_SESSAO, None)
                elif vinculo.conta.situacao == Conta.Situacao.ATIVA:
                    request.conta = vinculo.conta
                    request.vinculo = vinculo

        ficha = definir_conta(request.conta)
        try:
            return self.get_response(request)
        finally:
            restaurar(ficha)
