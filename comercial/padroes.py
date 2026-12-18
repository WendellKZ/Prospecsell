"""O que toda conta nova recebe. Só dados, para servir também às migrações."""

FUNIL_PADRAO = "Vendas"

# nome, probabilidade (%), prazo em dias, objetivo, o que fazer, campos exigidos para avançar
ETAPAS_PADRAO = [
    (
        "Novo",
        10,
        3,
        "Confirmar que vale a pena abordar a empresa.",
        "Conferir os dados da empresa e achar a pessoa certa para o primeiro contato.",
        [],
    ),
    (
        "Contato feito",
        20,
        5,
        "Conseguir uma conversa de verdade com quem decide ou influencia.",
        "Ligar ou escrever, apresentar o motivo do contato e marcar a conversa de diagnóstico.",
        ["pessoa"],
    ),
    (
        "Diagnóstico",
        40,
        7,
        "Entender o problema, o tamanho dele e quem participa da decisão.",
        "Fazer as perguntas do diagnóstico e registrar o que a empresa precisa e para quando.",
        ["pessoa"],
    ),
    (
        "Proposta",
        60,
        7,
        "Entregar uma proposta que responde ao que foi levantado.",
        "Montar a proposta, apresentar em conversa e combinar a data da resposta.",
        ["valor"],
    ),
    (
        "Negociação",
        80,
        10,
        "Resolver as objeções e chegar a um acordo.",
        "Tratar preço, prazo e condições, e confirmar quem assina.",
        ["valor", "fechamento_previsto"],
    ),
    (
        "Fechamento",
        90,
        5,
        "Formalizar o acordo.",
        "Recolher o aceite e passar o que foi combinado para quem vai entregar.",
        ["valor", "pessoa"],
    ),
]

MOTIVOS_PADRAO = [
    "Preço",
    "Fechou com concorrente",
    "Sem orçamento agora",
    "Sem resposta",
    "Não era o perfil",
    "Outro",
]

# Atividade que precisa estar feita para o negócio sair da etapa (só nos funis novos).
ATIVIDADES_PADRAO = {"Diagnóstico": ["reuniao"]}
