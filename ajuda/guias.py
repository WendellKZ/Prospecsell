"""Passo a passo guiado: o Tino aponta onde clicar, tela por tela.

Cada passo mira um `data-tino="..."` do template. Mudou a tela, mantenha o
gancho: `ajuda/tests.py` abre a página de cada passo e confere se ele existe.

- `acao`:
  - "clicar": o anel fica no alvo e o passo anda quando a pessoa clica nele;
  - "preencher": o Próximo libera quando o campo tem conteúdo;
  - "ver": só mostra, e o Próximo está sempre livre.
- `pagina`: o nome da rota em que o passo vive. Em outra tela, o balão espera.
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class Passo:
    titulo: str
    texto: str
    alvo: str = ""
    acao: str = "ver"
    pagina: str = ""
    campo: str = ""


@dataclass(frozen=True)
class Guia:
    id: str
    titulo: str
    resumo: str
    grupo: str
    pagina: str
    passos: tuple[Passo, ...]
    perfis: tuple[str, ...] = ()


GUIAS: tuple[Guia, ...] = (
    Guia(
        "negocio-criar", "Abrir um negócio no funil",
        "Do botão ao cartão na primeira etapa.", "Funil", "comercial:funil",
        (
            Passo("O funil", "Cada coluna é uma etapa. O negócio anda da esquerda para a direita até fechar.",
                  "funil-colunas", "ver", "comercial:funil"),
            Passo("Começar", "Clique em Novo negócio. Vou junto.",
                  "negocio-novo", "clicar", "comercial:funil"),
            Passo("A empresa", "Escolha a empresa do negócio. Se ela ainda não existe, cadastre pelo CNPJ e volte aqui.",
                  "negocio-empresa", "preencher", "comercial:negocio_novo"),
            Passo("O título", "Dê um nome que você reconheça daqui a um mês. Nada de 'proposta 2'.",
                  "negocio-titulo", "preencher", "comercial:negocio_novo"),
            Passo("Valor e data", "Os dois alimentam a Previsão da tela de Início. Chute consciente vale mais que campo vazio.",
                  "negocio-valor", "ver", "comercial:negocio_novo"),
            Passo("Salvar", "Pronto. O cartão entra na primeira etapa do funil.",
                  "negocio-salvar", "clicar", "comercial:negocio_novo"),
        ),
        ("admin", "gestor", "vendedor"),
    ),
    Guia(
        "negocio-andar", "Mover o negócio e fechar",
        "Arrastar de etapa e registrar ganho ou perda.", "Funil", "comercial:funil",
        (
            Passo("Arrastar", "Pegue o cartão e solte na coluna da etapa seguinte. No celular, abra o negócio e troque a etapa por lá.",
                  "funil-colunas", "ver", "comercial:funil"),
            Passo("Parado", "O selo de parado aparece quando o negócio passa do prazo da etapa. É o primeiro lugar para olhar de manhã.",
                  "funil-colunas", "ver", "comercial:funil"),
            Passo("Fechar", "Ganho ou perdido, o sistema pede o motivo. Preencher é o que faz o relatório prestar.",
                  "funil-colunas", "ver", "comercial:funil"),
        ),
        ("admin", "gestor", "vendedor"),
    ),
    Guia(
        "empresa-cadastrar", "Cadastrar empresa pelo CNPJ",
        "O cadastro vem quase pronto da Receita.", "Empresas", "comercial:empresas",
        (
            Passo("Começar", "Clique em Nova empresa.",
                  "empresa-nova", "clicar", "comercial:empresas"),
            Passo("O CNPJ", "Digite o CNPJ aqui. Assim que ele fica completo, eu busco os dados públicos.",
                  "empresa-cnpj", "preencher", "comercial:empresa_nova"),
            Passo("Conferir", "O que veio da Receita fica marcado. Confira razão social, endereço e porte.",
                  "empresa-dados", "ver", "comercial:empresa_nova"),
            Passo("Completar", "Telefone, e-mail e responsável a Receita não tem. Essa parte é sua.",
                  "empresa-contato", "ver", "comercial:empresa_nova"),
            Passo("Salvar", "Salve e a empresa já pode receber negócio, pessoa e atividade.",
                  "empresa-salvar", "clicar", "comercial:empresa_nova"),
        ),
    ),
    Guia(
        "carteira-distribuir", "Distribuir os leads entre a equipe",
        "Marcar, escolher quem atende e repartir por igual.", "Empresas", "comercial:empresas",
        (
            Passo("Quem ainda não tem dono", "Filtre por Sem responsável: é a fila de quem chegou e ninguém pegou.",
                  "empresa-filtros", "ver", "comercial:empresas"),
            Passo("Marcar", "Marque as empresas que quer repartir. O botão do cabeçalho marca todas de uma vez.",
                  "empresa-lista", "ver", "comercial:empresas"),
            Passo("Quem atende", "Escolha os vendedores. O número ao lado do nome é a carteira que cada um já tem.",
                  "carteira-barra", "ver", "comercial:empresas"),
            Passo("Conferir antes", "A prévia diz quanto cada um recebe. A sobra começa por quem tem menos.",
                  "carteira-barra", "ver", "comercial:empresas"),
            Passo("Repartir", "Distribuir faz a divisão. Cada vendedor passa a ver a parte dele na hora.",
                  "carteira-barra", "ver", "comercial:empresas"),
        ),
        ("admin", "gestor"),
    ),
    Guia(
        "atividade-marcar", "Marcar a próxima atividade",
        "O compromisso que mantém o negócio vivo.", "Atividades", "comercial:atividades",
        (
            Passo("A agenda", "Aqui fica tudo o que você combinou de fazer, por dia.",
                  "atividades-lista", "ver", "comercial:atividades"),
            Passo("Atrasadas", "O que venceu sobe para o topo em vermelho. Conclua ou remarque, não deixe parado.",
                  "atividades-lista", "ver", "comercial:atividades"),
            Passo("Nova atividade", "Marque uma nova com tipo, data e hora.",
                  "atividade-nova", "clicar", "comercial:atividades"),
            Passo("O essencial", "Tipo, data e hora. A duração ajuda a montar o dia sem buraco.",
                  "atividade-campos", "ver", "comercial:atividade_nova"),
        ),
        ("admin", "gestor", "vendedor"),
    ),
    Guia(
        "funil-montar", "Montar as etapas do funil",
        "Chance de fechamento e prazo de cada etapa.", "Configurações", "comercial:config_funis",
        (
            Passo("Os funis", "Dá para ter mais de um: vendas novas e renovação, por exemplo.",
                  "funis-lista", "ver", "comercial:config_funis"),
            Passo("Novo funil", "Crie um funil ou abra o que já existe.",
                  "funil-novo", "clicar", "comercial:config_funis"),
            Passo("As etapas", "Cada etapa tem nome, chance de fechamento e prazo em dias.",
                  "etapas-lista", "ver", "comercial:config_funil"),
            Passo("A chance", "É o percentual que multiplica o valor na Previsão. Seja realista: otimismo aqui vira meta furada.",
                  "etapas-lista", "ver", "comercial:config_funil"),
        ),
        ("admin",),
    ),
    Guia(
        "equipe-convidar", "Chamar alguém para a conta",
        "Convite por e-mail, com perfil.", "Equipe", "identidade:equipe",
        (
            Passo("A equipe", "Quem já está na conta e com qual perfil.",
                  "equipe-lista", "ver", "identidade:equipe"),
            Passo("O convite", "O convite sai daqui: e-mail e perfil.",
                  "equipe-convite", "ver", "identidade:equipe"),
            Passo("O perfil", "Escolha pensando no que a pessoa precisa alcançar. Vendedor vê o próprio funil; gestor, o da equipe.",
                  "equipe-convite", "ver", "identidade:equipe"),
            Passo("A senha", "Não existe senha enviada por e-mail. A pessoa recebe um link e escolhe a dela.",
                  "equipe-convite", "ver", "identidade:equipe"),
        ),
        ("admin",),
    ),
    Guia(
        "email-disparar", "Disparar um e-mail marketing",
        "Do segmento ao envio, com teste antes.", "Marketing", "marketing:emails",
        (
            Passo("Os e-mails", "Cada linha é um envio, com abertura e clique depois que sai.",
                  "emails-lista", "ver", "marketing:emails"),
            Passo("Novo e-mail", "Comece um envio.",
                  "email-novo", "clicar", "marketing:emails"),
            Passo("O segmento", "O segmento é uma regra, não uma lista fixa: quem passa a se encaixar entra sozinho.",
                  "email-campos", "ver", "marketing:email_novo"),
            Passo("O assunto", "Escreva pensando na caixa de entrada lotada de quem vai receber.",
                  "email-campos", "ver", "marketing:email_novo"),
        ),
        ("admin", "gestor", "marketing"),
    ),
    Guia(
        "pagina-criar", "Criar uma landing page",
        "Do modelo ao link no ar.", "Landing pages", "paginas:paginas",
        (
            Passo("As landing pages", "Rascunho e publicada ficam aqui, com o número de respostas de cada uma.",
                  "paginas-lista", "ver", "paginas:paginas"),
            Passo("Nova página", "Comece uma. O modelo pronto já vem com todas as seções.",
                  "pagina-nova", "clicar", "paginas:paginas"),
            Passo("O editor", "Troque os textos à esquerda e veja o resultado à direita, na hora.",
                  "pagina-editor", "ver", "paginas:pagina_editar"),
            Passo("A cor", "Escolha a cor da marca do cliente. O aviso diz se o texto por cima continua legível.",
                  "pagina-editor", "ver", "paginas:pagina_editar"),
            Passo("Publicar", "Publicar põe no ar. Antes, dá para mandar um link de aprovação para o cliente.",
                  "pagina-editor", "ver", "paginas:pagina_editar"),
        ),
        ("admin", "gestor", "marketing"),
    ),
    Guia(
        "prospeccao-lista", "Montar uma lista de prospecção",
        "Empresas do mesmo perfil, para trabalhar em bloco.", "Prospecção", "prospeccao:painel",
        (
            Passo("O painel", "Quanto já foi abordado e quanto virou negócio.",
                  "prospeccao-painel", "ver", "prospeccao:painel"),
            Passo("As listas", "Abra as listas.",
                  "prospeccao-listas", "clicar", "prospeccao:painel"),
            Passo("A fila", "Trabalhe em ordem. Empresa aprovada vira negócio no funil, sem redigitar nada.",
                  "prospeccao-listas", "ver", "prospeccao:listas"),
        ),
        ("admin", "gestor"),
    ),
)


def guias_para(perfil):
    return tuple(g for g in GUIAS if not g.perfis or perfil in g.perfis)


def guias_da_rota(rota, perfil):
    """Os guias que começam na tela em que a pessoa está."""
    return tuple(g for g in guias_para(perfil) if g.pagina == rota)


def guia(ident, perfil):
    for g in guias_para(perfil):
        if g.id == ident:
            return g
    return None


def como_dicionario(g):
    return {
        "id": g.id,
        "titulo": g.titulo,
        "passos": [
            {"titulo": p.titulo, "texto": p.texto, "alvo": p.alvo,
             "acao": p.acao, "pagina": p.pagina, "campo": p.campo}
            for p in g.passos
        ],
    }
