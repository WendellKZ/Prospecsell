"""O mapa do sistema: toda rota, o que ela é e o que se faz nela.

É daqui que o Tino tira a resposta de "onde fica" e "como chego em", e é daqui
que o suporte de vocês olha para responder um cliente sem abrir o código.

**Rota nova entra aqui.** O `ajuda/tests.py` percorre o resolver do Django e
falha quando acha uma rota fora do mapa — assim ele não envelhece sozinho.

Cada entrada tem um `tipo`:
- `tela`: a pessoa navega até ela e vê uma página;
- `acao`: só responde a envio ou a chamada do JS, não é página de visitar;
- `publica`: fora do login (landing page, link de e-mail, convite);
- `plataforma`: o painel da equipe do Prospecsell, invisível para o cliente.

`termos` são as palavras que a pessoa realmente digita: "cliente" quando pensa
em empresa, "oportunidade" quando pensa em negócio. É o que faz a busca achar.
"""

from dataclasses import dataclass

from identidade.models import Vinculo

P = Vinculo.Perfil
TODOS = (P.ADMIN, P.GESTOR, P.VENDEDOR, P.MARKETING, P.FINANCEIRO)
GESTAO = (P.ADMIN, P.GESTOR)
VENDAS = (P.ADMIN, P.GESTOR, P.VENDEDOR)
CADASTRO = (P.ADMIN, P.GESTOR, P.VENDEDOR, P.MARKETING)
MKT = (P.ADMIN, P.GESTOR, P.MARKETING)
SO_ADMIN = (P.ADMIN,)


@dataclass(frozen=True)
class Tela:
    rota: str
    nome: str
    tipo: str = "tela"
    faz: str = ""
    caminho: str = ""
    perfis: tuple[str, ...] = ()
    acoes: tuple[str, ...] = ()
    termos: tuple[str, ...] = ()


def _t(rota, nome, faz="", caminho="", perfis=(), acoes=(), termos=(), tipo="tela"):
    return Tela(rota, nome, tipo, faz, caminho, perfis, acoes, termos)


def _a(rota, nome=""):
    return Tela(rota, nome or rota, "acao")


def _p(rota, nome, faz=""):
    return Tela(rota, nome, "publica", faz)


def _pl(rota, nome):
    return Tela(rota, nome, "plataforma")


TELAS: tuple[Tela, ...] = (
    # ---------- Começo ----------
    _t("inicio:inicio", "Início",
       "O resumo da semana: cinco números no topo, as atividades de hoje e as atrasadas, "
       "os negócios parados e os próximos fechamentos.",
       "Início", TODOS,
       ("abrir o funil", "criar negócio", "abrir a agenda"),
       ("painel", "dashboard", "home", "resumo", "visao geral", "tela inicial", "previsao", "em aberto")),

    # ---------- Funil e negócios ----------
    _t("comercial:funil", "Funil",
       "O quadro de etapas. Cada coluna é uma etapa e cada cartão é um negócio; "
       "arrastar o cartão muda a etapa.",
       "Funil", VENDAS,
       ("arrastar o cartão de etapa", "filtrar por funil e por responsável", "abrir um negócio"),
       ("kanban", "quadro", "pipeline", "etapas", "coluna", "arrastar", "oportunidade")),
    _t("comercial:negocios", "Negócios em lista",
       "Os mesmos negócios do funil em tabela, com busca, filtro e ordenação.",
       "Funil › Ver em lista", VENDAS,
       ("buscar negócio", "filtrar por situação"),
       ("lista de negocios", "tabela", "oportunidades", "ganhos", "perdidos")),
    _t("comercial:negocio_novo", "Novo negócio",
       "O formulário que abre um negócio: empresa, título, valor, previsão de fechamento e etapa.",
       "Funil › Novo negócio", VENDAS,
       ("escolher a empresa", "informar valor e previsão", "escolher o funil e a etapa"),
       ("criar negocio", "abrir oportunidade", "nova venda", "cadastrar negocio")),
    _t("comercial:negocio", "Página do negócio",
       "Tudo de um negócio: dados, atividades marcadas, histórico de etapas e as pessoas da empresa.",
       "Funil › clique no cartão", VENDAS,
       ("marcar atividade", "mudar de etapa", "marcar ganho ou perdido", "editar"),
       ("detalhe do negocio", "ficha", "historico", "ganho", "perdido", "motivo de perda")),
    _t("comercial:negocio_editar", "Editar negócio", "Muda os dados do negócio.",
       "Negócio › Editar", VENDAS, (), ("alterar negocio", "corrigir valor")),

    # ---------- Atividades ----------
    _t("comercial:atividades", "Atividades",
       "A agenda do que foi combinado: ligação, reunião, proposta, com data e hora. "
       "As atrasadas sobem para o topo.",
       "Atividades", VENDAS,
       ("marcar atividade", "concluir", "remarcar", "ver por dia ou por semana"),
       ("agenda", "compromisso", "tarefa", "ligacao", "reuniao", "atrasada", "calendario", "follow up")),
    _t("comercial:atividade_nova", "Nova atividade",
       "Marca um compromisso com tipo, data, hora e duração, ligado a um negócio ou a uma empresa.",
       "Atividades › Nova atividade", VENDAS,
       ("escolher tipo, data e hora", "ligar a um negócio"),
       ("marcar ligacao", "agendar reuniao", "criar tarefa", "lembrete")),
    _t("comercial:atividade", "Página da atividade", "Os dados de uma atividade e o resultado dela.",
       "Atividades › clique na linha", VENDAS, (), ("detalhe da atividade",)),
    _t("comercial:atividade_concluir", "Concluir atividade",
       "Registra o que aconteceu e oferece marcar a próxima.",
       "Atividade › Concluir", VENDAS, ("escrever o resultado", "marcar a próxima"),
       ("finalizar atividade", "dar baixa", "registrar resultado")),
    _t("comercial:atividades_relatorio", "Feitas por vendedor",
       "Quantas atividades cada pessoa concluiu no período.",
       "Atividades › Feitas por vendedor", GESTAO, (),
       ("relatorio de atividades", "produtividade", "quantas ligacoes")),

    # ---------- Empresas e pessoas ----------
    _t("comercial:empresas", "Empresas",
       "O cadastro de empresas, com busca por nome, CNPJ e cidade.",
       "Empresas", CADASTRO,
       ("cadastrar empresa", "buscar", "distribuir a carteira", "tirar o responsável"),
       ("clientes", "contas", "cnpj", "inscricao estadual", "carteira", "base de clientes", "distribuir",
        "repartir", "dividir", "lead", "leads", "dono", "responsavel", "sem dono")),
    _t("comercial:empresa_nova", "Nova empresa",
       "Cadastra uma empresa. O CNPJ vem primeiro: com ele o sistema busca os dados públicos "
       "da Receita e preenche o que estiver vazio.",
       "Empresas › Nova empresa", CADASTRO,
       ("digitar o CNPJ e buscar", "conferir o que veio da Receita", "completar contato"),
       ("cadastrar cliente", "criar empresa", "consultar cnpj", "receita federal", "importar dados")),
    _t("comercial:empresa", "Página da empresa",
       "A ficha da empresa: dados, pessoas de contato, negócios e atividades.",
       "Empresas › clique no nome", CADASTRO,
       ("cadastrar pessoa", "abrir negócio", "editar", "atualizar pela Receita"),
       ("ficha do cliente", "detalhe da empresa", "contatos da empresa")),
    _t("comercial:empresa_editar", "Editar empresa", "Muda os dados cadastrais da empresa.",
       "Empresa › Editar", CADASTRO, (), ("alterar cadastro", "corrigir endereco")),
    _t("comercial:pessoas", "Pessoas",
       "Todas as pessoas de contato das empresas, com busca.",
       "Empresas › Pessoas", CADASTRO, (),
       ("contatos", "quem decide", "telefone", "lista de pessoas")),
    _t("comercial:pessoa_nova", "Nova pessoa",
       "Cadastra uma pessoa de contato numa empresa, com cargo, telefone e e-mail.",
       "Empresa › Nova pessoa", CADASTRO, ("marcar quem decide",),
       ("adicionar contato", "cadastrar pessoa", "decisor")),
    _t("comercial:pessoa_editar", "Editar pessoa", "Muda os dados de uma pessoa de contato.",
       "Pessoa › Editar", CADASTRO),

    # ---------- Prospecção ----------
    _t("prospeccao:painel", "Prospecção",
       "Quanto já foi buscado no mês, o teto contratado e o que virou negócio.",
       "Prospecção", GESTAO, ("pedir empresas", "ver o crédito"),
       ("speedio", "buscar empresas", "lead", "enriquecimento", "base de leads")),
    _t("prospeccao:listas", "Listas da Speedio",
       "As listas montadas na plataforma da Speedio, prontas para trazer para cá.",
       "Prospecção › Listas", GESTAO, ("buscar lista", "trazer uma leva"),
       ("lista speedio", "importar lista", "segmentacao de mercado")),
    _t("prospeccao:lote", "Leva de prospecção",
       "As empresas que vieram numa leva, uma a uma, para aprovar ou descartar.",
       "Prospecção › abrir uma leva", VENDAS,
       ("aprovar e virar negócio", "descartar"),
       ("fila de prospeccao", "aprovar empresa", "triagem")),
    _t("prospeccao:fila", "Fila de prospecção",
       "A próxima empresa da leva, para trabalhar em sequência.",
       "Prospecção › Fila", VENDAS, (), ("proxima empresa", "trabalhar a fila")),
    _t("prospeccao:conexao", "Conexão e teto",
       "A chave da Speedio e o teto de consultas por mês.",
       "Prospecção › Conexão e teto", SO_ADMIN, ("guardar a chave", "definir o teto"),
       ("api speedio", "chave", "token", "limite", "credito")),

    # ---------- Marketing ----------
    _t("marketing:painel", "Marketing",
       "O resumo do marketing: contatos, envios do período, abertura, clique e o que virou negócio.",
       "Marketing", MKT, (),
       ("painel de marketing", "resultado dos emails", "metricas")),
    _t("marketing:contatos", "Contatos",
       "A base de contatos de marketing, com filtro por origem, etiqueta e situação.",
       "Marketing › Contatos", MKT,
       ("cadastrar contato", "importar", "exportar", "levar ao Funil"),
       ("mailing", "base de emails", "lista de contatos", "etiquetas", "tags")),
    _t("marketing:contato_novo", "Novo contato", "Cadastra um contato com e-mail, origem e base legal.",
       "Contatos › Novo contato", MKT, (), ("adicionar email", "cadastrar lead")),
    _t("marketing:contato", "Página do contato",
       "O histórico de um contato: envios, aberturas, cliques e a ligação com o funil.",
       "Contatos › clique no nome", MKT, ("levar ao Funil", "editar", "ver os dados"),
       ("historico do contato", "o que ele abriu")),
    _t("marketing:contato_editar", "Editar contato", "Muda os dados do contato.",
       "Contato › Editar", MKT),
    _t("marketing:contatos_importar", "Importar contatos",
       "Sobe uma planilha de contatos e casa as colunas com os campos.",
       "Contatos › Importar", MKT, ("subir o arquivo", "conferir antes de gravar"),
       ("csv", "planilha", "excel", "importacao em massa")),
    _t("marketing:contatos_exportar", "Exportar contatos",
       "Baixa a base filtrada em planilha.", "Contatos › Exportar", MKT, (),
       ("baixar contatos", "csv", "lgpd")),
    _t("marketing:contatos_devolvidos", "Devolvidos",
       "Os e-mails que voltaram e por quê. Quem voltou para de receber.",
       "Contatos › Devolvidos", MKT, (), ("bounce", "email invalido", "voltou")),
    _t("marketing:contatos_do_cadastro", "Contatos vindos do cadastro",
       "As pessoas das empresas que viraram contato de marketing.",
       "Contatos › Do cadastro", MKT, (), ("sincronizar", "pessoas do comercial")),
    _t("marketing:segmentos", "Segmentos",
       "As regras que agrupam contatos. Segmento não é lista fixa: quem passa a se encaixar entra sozinho.",
       "Marketing › Segmentos", MKT, ("criar segmento", "contar quantos entram"),
       ("filtro", "publico", "regra", "quem recebe")),
    _t("marketing:segmento_novo", "Novo segmento", "Monta as regras de um segmento.",
       "Segmentos › Novo segmento", MKT, (), ("criar regra", "montar publico")),
    _t("marketing:segmento", "Página do segmento", "Quem está dentro do segmento agora.",
       "Segmentos › clique no nome", MKT),
    _t("marketing:segmento_editar", "Editar segmento", "Muda as regras do segmento.",
       "Segmento › Editar", MKT),
    _t("marketing:emails", "E-mails",
       "Os envios de e-mail marketing, com entrega, abertura, clique e negócios gerados.",
       "Marketing › E-mails", MKT, ("criar e-mail", "enviar", "ver o resultado"),
       ("campanha", "disparo", "newsletter", "email marketing", "abertura", "clique")),
    _t("marketing:email_novo", "Novo e-mail",
       "Monta um envio: segmento, assunto e corpo em blocos.",
       "E-mails › Novo e-mail", MKT, ("escolher o segmento", "escrever o assunto"),
       ("criar campanha", "escrever email", "assunto")),
    _t("marketing:email", "Página do e-mail", "O e-mail e o resultado dele depois do envio.",
       "E-mails › clique no nome", MKT, ("mandar teste", "enviar", "duplicar"),
       ("resultado do envio", "quantos abriram")),
    _t("marketing:email_editar", "Editar e-mail", "Muda o conteúdo do e-mail antes do envio.",
       "E-mail › Editar", MKT),
    _t("marketing:email_enviar", "Enviar e-mail",
       "A confirmação antes do disparo, com o número de destinatários.",
       "E-mail › Enviar", MKT, (), ("disparar", "mandar agora", "confirmar envio")),
    _t("marketing:fluxos", "Fluxos",
       "As sequências automáticas: um gatilho começa, e os passos rodam sozinhos com espera entre eles.",
       "Marketing › Fluxos", MKT, ("criar fluxo", "ligar e desligar"),
       ("automacao", "automatico", "gatilho", "sequencia", "nutricao", "cadencia")),
    _t("marketing:fluxo_novo", "Novo fluxo", "Cria um fluxo e escolhe o gatilho.",
       "Fluxos › Novo fluxo", MKT, (), ("criar automacao",)),
    _t("marketing:fluxo", "Página do fluxo", "Os passos do fluxo e quem está em cada um.",
       "Fluxos › clique no nome", MKT, ("acrescentar passo", "ligar"), ("passos", "quem esta dentro")),
    _t("marketing:fluxo_editar", "Editar fluxo", "Muda o nome e o gatilho do fluxo.",
       "Fluxo › Editar", MKT),
    _t("marketing:fluxo_boas_vindas", "Fluxo de boas-vindas",
       "Monta um fluxo pronto de boas-vindas.", "Fluxos › Boas-vindas", MKT, (),
       ("fluxo pronto", "modelo de automacao")),
    _t("marketing:passo_novo", "Novo passo do fluxo", "Acrescenta um passo com espera e ação.",
       "Fluxo › Novo passo", MKT),
    _t("marketing:passo_editar", "Editar passo do fluxo", "Muda a espera ou a ação de um passo.",
       "Fluxo › Editar passo", MKT),
    _t("marketing:ajustes", "Ajustes do marketing",
       "Remetente, assinatura e o endereço de descadastro.",
       "Marketing › Ajustes", (P.ADMIN, P.MARKETING), (),
       ("remetente", "quem envia", "assinatura", "descadastro", "configuracao de email")),

    # ---------- Landing pages ----------
    _t("paginas:paginas", "Landing pages",
       "As landing pages da conta: rascunho e publicada, com o número de respostas de cada uma.",
       "Landing pages", MKT, ("criar página", "publicar", "duplicar"),
       ("landing page", "lp", "site", "pagina", "paginas", "pagina de captura", "hotsite")),
    _t("paginas:pagina_nova", "Nova landing page",
       "Começa uma página do modelo pronto, em branco ou como cópia de outra.",
       "Landing pages › Nova página", MKT, (), ("criar landing", "modelo", "duplicar pagina")),
    _t("paginas:pagina_editar", "Editor da landing page",
       "O editor com prévia ao vivo: textos à esquerda, resultado à direita. "
       "Imagens arrastáveis, cor da marca, cabeçalho e rodapé.",
       "Landing pages › Editar", MKT,
       ("trocar textos", "subir imagem", "escolher a cor", "ligar o cabeçalho e o rodapé", "publicar"),
       ("editor", "previa", "imagem", "cor", "arrastar imagem", "montar pagina",
        "cabecalho", "rodape", "menu", "barra do topo", "whatsapp", "redes sociais",
        "layout", "modelo de pagina", "formulario ao lado", "minimalista")),
    _t("paginas:pagina", "Página da landing page",
       "O resumo de uma página: visitas, respostas e o link público.",
       "Landing pages › clique no nome", MKT, ("publicar", "pedir aprovação", "ver respostas"),
       ("respostas", "link da pagina", "resultados")),
    _t("paginas:pagina_enviar", "Enviar página pronta",
       "Sobe um HTML já pronto no lugar de montar aqui.",
       "Landing pages › Enviar página pronta", MKT, (), ("subir html", "importar pagina")),
    _t("paginas:pagina_refazer", "Refazer a página",
       "Reescreve a página a partir do objetivo e da oferta.",
       "Página › Refazer", MKT, (), ("recomecar", "gerar de novo")),
    _t("paginas:pagina_previa", "Prévia da página",
       "A página como o visitante vai ver, sem publicar.",
       "Página › Prévia", MKT, (), ("ver antes", "testar")),
    _t("paginas:imagens", "Imagens",
       "As imagens enviadas, para usar nas landing pages.", "Landing pages › Imagens", MKT,
       ("enviar imagem", "excluir"), ("banco de imagens", "upload", "foto")),
    _t("paginas:formularios", "Formulários",
       "Os formulários das landing pages e os campos de cada um.", "Landing pages › Formulários", MKT,
       ("criar formulário",), ("campos", "captura", "o que o visitante preenche")),
    _t("paginas:formulario_novo", "Novo formulário", "Monta um formulário com os campos.",
       "Formulários › Novo", MKT),
    _t("paginas:formulario", "Página do formulário", "As respostas recebidas.",
       "Formulários › clique no nome", MKT, (), ("respostas", "quem preencheu")),
    _t("paginas:formulario_editar", "Editar formulário", "Muda os campos do formulário.",
       "Formulário › Editar", MKT),

    # ---------- Conta ----------
    _t("identidade:equipe", "Equipe",
       "Quem está na conta, com qual perfil, e os convites em aberto.",
       "Equipe", GESTAO, ("convidar", "mudar o perfil", "desativar"),
       ("usuarios", "pessoas da conta", "convite", "perfil", "permissao", "acesso")),
    _t("identidade:equipe_pessoa", "Pessoa da equipe", "Muda o perfil ou desativa alguém.",
       "Equipe › clique na pessoa", GESTAO, (), ("tirar acesso", "mudar perfil")),
    _t("nucleo:registro", "Registro",
       "Tudo o que mudou na conta, com quem fez e quando.",
       "Registro", GESTAO, ("filtrar por pessoa e por data",),
       ("log", "auditoria", "historico da conta", "quem mexeu")),
    _t("identidade:configuracoes", "Configurações",
       "O centro das configurações da conta: funis, motivos de perda, campos do cadastro e dados.",
       "Configurações", SO_ADMIN, (),
       ("ajustes", "preferencias", "configurar")),
    _t("comercial:config_funis", "Funis e etapas",
       "Os funis da conta. Dá para ter mais de um, por exemplo vendas novas e renovação.",
       "Configurações › Funis", SO_ADMIN, ("criar funil",),
       ("etapas", "fases", "configurar funil", "pipeline")),
    _t("comercial:config_funil", "Etapas de um funil",
       "As etapas, cada uma com nome, chance de fechamento e prazo em dias.",
       "Configurações › Funis › clique no funil", SO_ADMIN,
       ("criar etapa", "mudar a ordem", "definir chance e prazo"),
       ("chance", "probabilidade", "prazo", "parado", "ordem das etapas")),
    _t("comercial:config_etapa_nova", "Nova etapa", "Cria uma etapa no funil.",
       "Funil › Nova etapa", SO_ADMIN),
    _t("comercial:config_etapa", "Editar etapa", "Muda o nome, a chance ou o prazo da etapa.",
       "Funil › clique na etapa", SO_ADMIN),
    _t("comercial:config_motivos", "Motivos de perda",
       "A lista de motivos que aparece quando um negócio é marcado como perdido.",
       "Configurações › Motivos de perda", SO_ADMIN, ("criar motivo",),
       ("por que perdeu", "motivo", "perdido")),
    _t("comercial:config_cadastro", "Campos do cadastro",
       "Quais campos da empresa são obrigatórios nesta conta e se a busca na Receita fica ligada.",
       "Configurações › Cadastro", SO_ADMIN, ("marcar obrigatórios",),
       ("campos obrigatorios", "exigir", "validacao", "receita")),
    _t("identidade:minha_conta", "Minha conta",
       "Os seus dados e a sua senha.", "Minha conta", TODOS,
       ("mudar a senha", "mudar o nome"), ("perfil", "senha", "meus dados", "trocar senha")),
    _t("identidade:contas", "Minhas contas",
       "As contas a que você tem acesso, para trocar de uma para a outra.",
       "Trocar de conta", TODOS, (), ("trocar de conta", "outra empresa", "multiempresa")),
    _t("identidade:exportar", "Exportar dados",
       "Baixa os dados da conta em planilha.", "Configurações › Exportar", SO_ADMIN, (),
       ("backup", "baixar tudo", "lgpd", "levar meus dados")),
    _t("ajuda:ajuda", "Ajuda",
       "O manual, as perguntas frequentes e o passo a passo guiado pelo Tino.",
       "Ajuda", TODOS, ("buscar", "começar um passo a passo"),
       ("manual", "tutorial", "como faz", "suporte", "duvida", "tino")),

    # ---------- Entrar e sair ----------
    _p("identidade:entrar", "Entrar", "A tela de entrada, com e-mail e senha."),
    _p("identidade:senha_pedir", "Esqueci minha senha", "Pede o link de troca de senha por e-mail."),
    _p("identidade:senha_enviada", "Link enviado", "Avisa que o e-mail saiu."),
    _p("identidade:senha_nova", "Criar senha nova", "A tela do link recebido por e-mail."),
    _p("identidade:senha_pronta", "Senha trocada", "Confirma a troca."),
    _p("identidade:convite", "Aceitar convite", "Quem foi convidado cria a própria senha aqui."),
    _a("identidade:sair", "Sair"),

    # ---------- Ações, prévias e rotas internas ----------
    _a("comercial:empresas_distribuir"),
    _a("comercial:negocio_mover"), _a("comercial:negocio_acao"),
    _a("comercial:atividade_acao"), _a("comercial:consulta_cnpj"),
    _a("comercial:empresa_receita"), _a("comercial:empresa_excluir"),
    _a("comercial:pessoa_excluir"), _a("comercial:config_etapa_acao"),
    _a("comercial:config_funil_excluir"),
    _a("prospeccao:enriquecer"),
    _a("marketing:contato_acao"), _a("marketing:contato_dados"), _a("marketing:contato_funil"),
    _a("marketing:email_acao"), _a("marketing:email_previa"), _a("marketing:email_previa_do_editor"),
    _a("marketing:fila"), _a("marketing:fluxo_acao"), _a("marketing:passo_acao"),
    _a("marketing:segmento_contar"), _a("marketing:segmento_excluir"),
    _a("paginas:pagina_acao"), _a("paginas:pagina_conselho"), _a("paginas:pagina_titulo"),
    _a("paginas:estudio_canvas"), _a("paginas:estudio_rascunho"),
    _a("paginas:previa_do_editor"), _a("paginas:previa_da_nova"), _a("paginas:previa_do_refazer"),
    _a("paginas:imagem_enviar"), _a("paginas:imagem_excluir"),
    _a("paginas:formulario_excluir"), _a("paginas:resposta_excluir"),
    _a("paginas:aprovacao_nova"), _a("paginas:aprovacao_cancelar"),
    _a("identidade:equipe_convite"),
    _a("ajuda:voz"), _a("ajuda:canto"), _a("ajuda:concluir"), _a("ajuda:guias_json"),
    _a("ajuda:perguntar"),

    # ---------- Fora do login ----------
    _p("paginas_publico:pagina", "Landing page publicada", "A página como o visitante vê."),
    _p("paginas_publico:enviar", "Envio do formulário", "Recebe o que o visitante preencheu."),
    _p("paginas_publico:imagem", "Imagem da página", "Serve as imagens da landing page."),
    _p("paginas_publico:cores", "Cores da página", "O CSS com a paleta escolhida."),
    _p("paginas_publico:aprovar", "Aprovação do cliente", "O link de aprovação da página."),
    _p("paginas_publico:aprovar_pagina", "Página em aprovação", "A página mostrada ao cliente."),
    _p("marketing_publico:abertura", "Pixel de abertura", "Marca que o e-mail foi aberto."),
    _p("marketing_publico:clique", "Clique do e-mail", "Conta o clique e leva ao destino."),
    _p("marketing_publico:sair", "Descadastro", "Tira o contato dos envios, num clique."),

    # ---------- Painel da plataforma ----------
    _pl("bastidores:contas", "Contas da plataforma"),
    _pl("bastidores:conta", "Conta na plataforma"),
    _pl("bastidores:nova", "Nova conta"),
    _pl("bastidores:conta_situacao", "Situação da conta"),
    _pl("bastidores:conta_convidar", "Convidar para a conta"),
    _pl("bastidores:conta_excluir", "Excluir conta"),
    _pl("bastidores:perguntas", "Perguntas ao Tino"),
)

POR_ROTA = {t.rota: t for t in TELAS}


def telas_para(perfil):
    """As telas que este perfil alcança."""
    return tuple(t for t in TELAS if t.tipo == "tela" and (not t.perfis or perfil in t.perfis))


def tela(rota):
    return POR_ROTA.get(rota)
