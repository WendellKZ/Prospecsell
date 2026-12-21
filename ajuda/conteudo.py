"""O manual do Prospecsell: seções, tópicos e perguntas frequentes.

Uma tela nova pede um tópico novo aqui. O Tino lê este mesmo conteúdo:
mudou o tópico, muda o que ele responde.

- `perfis` vazio quer dizer "todo mundo vê".
- `rotas` liga o tópico às telas em que ele aparece como "Nesta tela".
"""

from dataclasses import dataclass, field


@dataclass(frozen=True)
class Topico:
    id: str
    titulo: str
    resumo: str
    passos: tuple[str, ...] = ()
    perfis: tuple[str, ...] = ()
    rotas: tuple[str, ...] = ()


@dataclass(frozen=True)
class Secao:
    id: str
    nome: str
    icone: str
    topicos: tuple[Topico, ...] = field(default_factory=tuple)


SECOES: tuple[Secao, ...] = (
    Secao("primeiros-passos", "Primeiros passos", "inicio", (
        Topico(
            "o-que-e", "O que dá para fazer aqui",
            "O Prospecsell junta a prospecção, o funil de vendas e o marketing num lugar só.",
            (
                "Em **Prospecção** você monta listas de empresas para abordar.",
                "Em **Funil** cada negócio anda de etapa em etapa até fechar.",
                "Em **Atividades** fica o que você combinou de fazer, com data e hora.",
                "Em **Marketing** saem os e-mails e os fluxos automáticos.",
                "Em **Landing pages** você publica as páginas que trazem contato novo.",
            ),
            rotas=("inicio:inicio",),
        ),
        Topico(
            "tela-inicio", "Entender a tela de Início",
            "Os cinco blocos do topo resumem a sua semana. Cada um abre a lista por trás dele.",
            (
                "**Em aberto** é a soma dos negócios que ainda não fecharam.",
                "**Previsão** pondera cada negócio pela chance da etapa em que ele está.",
                "**Parados** conta os que passaram do prazo da etapa. Comece por eles.",
                "**Sem próxima atividade** são negócios sem passo marcado: é onde se perde venda.",
            ),
            rotas=("inicio:inicio",),
        ),
        Topico(
            "perfis", "O que cada perfil enxerga",
            "O perfil define as telas e os dados que a pessoa alcança.",
            (
                "**Administrador** vê tudo e mexe nas configurações da conta.",
                "**Gestor** vê o funil inteiro da equipe, sem as configurações.",
                "**Vendedor** trabalha o próprio funil e as próprias atividades.",
                "**Marketing** usa contatos, e-mails, fluxos e páginas.",
                "**Financeiro** vê as empresas e os valores, sem o funil.",
            ),
        ),
    )),
    Secao("funil", "Funil e negócios", "funil", (
        Topico(
            "negocio-novo", "Abrir um negócio",
            "Todo negócio nasce ligado a uma empresa e entra na primeira etapa do funil.",
            (
                "Clique em **Novo negócio**, no alto da tela.",
                "Escolha a empresa. Se ela ainda não existe, dá para cadastrar na hora pelo CNPJ.",
                "Dê um título que você reconheça daqui a um mês, como “Plano anual de 40 usuários”.",
                "Informe o valor e a previsão de fechamento. Os dois alimentam a Previsão do Início.",
                "Marque logo a próxima atividade: negócio sem passo marcado esfria.",
            ),
            perfis=("admin", "gestor", "vendedor"),
            rotas=("comercial:funil", "comercial:negocio_novo", "comercial:negocio"),
        ),
        Topico(
            "negocio-mover", "Mover o negócio de etapa",
            "Arraste o cartão para a etapa seguinte, ou mude a etapa dentro do negócio.",
            (
                "No funil, arraste o cartão para a coluna da etapa nova.",
                "No celular, abra o negócio e use o seletor de etapa.",
                "Ao marcar **Ganho** ou **Perdido**, o sistema pede o motivo. Preencha: é o que vira relatório depois.",
            ),
            perfis=("admin", "gestor", "vendedor"),
            rotas=("comercial:funil", "comercial:negocio"),
        ),
        Topico(
            "funil-etapas", "Montar as etapas do funil",
            "As etapas são suas. Cada uma tem uma chance de fechamento e um prazo.",
            (
                "Vá em **Configurações › Funis**.",
                "Crie ou edite uma etapa e dê a ela um nome que a equipe use no dia a dia.",
                "A **chance** é o percentual que entra no cálculo da Previsão.",
                "O **prazo** é quantos dias um negócio pode ficar ali antes de contar como parado.",
                "Dá para ter mais de um funil, por exemplo um para vendas novas e outro para renovação.",
            ),
            perfis=("admin",),
            rotas=("comercial:config_funis", "comercial:config_funil"),
        ),
    )),
    Secao("atividades", "Atividades", "atividades", (
        Topico(
            "atividade-nova", "Marcar a próxima atividade",
            "A atividade é o compromisso com data e hora: ligação, reunião, envio de proposta.",
            (
                "Dentro do negócio, clique em **Nova atividade**.",
                "Escolha o tipo, a data e a hora. A duração ajuda a montar o seu dia.",
                "Ao concluir uma atividade, o sistema oferece marcar a seguinte. Aproveite.",
            ),
            perfis=("admin", "gestor", "vendedor"),
            rotas=("comercial:atividades", "comercial:negocio"),
        ),
        Topico(
            "atividade-atrasada", "O que fazer com as atrasadas",
            "Atividade atrasada aparece em vermelho no Início e no topo da agenda.",
            (
                "Conclua a que já aconteceu e registre o que foi dito.",
                "Remarque a que não aconteceu, em vez de deixá-la vencida.",
                "Se o negócio morreu, marque-o como perdido: a agenda limpa sozinha.",
            ),
            perfis=("admin", "gestor", "vendedor"),
            rotas=("comercial:atividades",),
        ),
    )),
    Secao("empresas", "Empresas e pessoas", "empresas", (
        Topico(
            "empresa-cnpj", "Cadastrar empresa pelo CNPJ",
            "Digite o CNPJ e o cadastro vem quase pronto, dos dados públicos da Receita.",
            (
                "Clique em **Nova empresa**.",
                "Digite o CNPJ no primeiro campo e espere a busca.",
                "Confira razão social, endereço e porte. O que veio da Receita fica marcado.",
                "A inscrição estadual vem quando a consulta acha: empresa isenta fica sem, e dá para digitar.",
                "Complete o que a Receita não tem: contato, telefone e responsável.",
                "O que é obrigatório sai de **Configurações › Cadastro**, e cada conta escolhe o seu.",
            ),
            rotas=("comercial:empresas", "comercial:empresa_nova", "comercial:empresa"),
        ),
        Topico(
            "distribuir", "Distribuir a carteira entre os vendedores",
            "O gerente marca as empresas e reparte por igual entre quem escolher. "
            "Cada vendedor passa a ver só a carteira dele; o gerente vê a de todos.",
            (
                "Em **Empresas**, filtre por **Sem responsável** para achar o que ainda não tem dono.",
                "Marque as empresas que quer repartir, ou use **Marcar todas**.",
                "Escolha quem vai atender. O número ao lado do nome é a carteira de hoje.",
                "A prévia mostra quanto cada um vai receber antes de você confirmar.",
                "**Distribuir** reparte por igual. A sobra começa por quem tem a carteira menor.",
                "**Tirar o responsável** devolve as marcadas para a fila sem dono.",
            ),
            perfis=("admin", "gestor"),
            rotas=("comercial:empresas",),
        ),
        Topico(
            "quem-ve", "Quem enxerga qual empresa",
            "A carteira define o que cada pessoa alcança no sistema.",
            (
                "**Vendedor** vê as empresas de que é responsável e aquelas em que tem negócio aberto.",
                "**Gestor** e **Administrador** veem todas as empresas da conta.",
                "**Marketing** vê o cadastro para trabalhar os contatos.",
                "Empresa de outro vendedor não abre nem pelo endereço direto.",
            ),
            rotas=("comercial:empresas", "comercial:empresa"),
        ),
        Topico(
            "pessoas", "Pessoas de contato",
            "Cada empresa tem as suas pessoas, com cargo, telefone e e-mail.",
            (
                "Abra a empresa e use **Nova pessoa**.",
                "Marque quem decide: é com essa pessoa que a proposta anda.",
                "O e-mail cadastrado aqui serve também para o Marketing, se a pessoa aceitar receber.",
            ),
            rotas=("comercial:empresa", "comercial:pessoa_nova"),
        ),
    )),
    Secao("prospeccao", "Prospecção", "prospeccao", (
        Topico(
            "lista-nova", "Montar uma lista para abordar",
            "A lista reúne empresas com o mesmo perfil, para você trabalhar em bloco.",
            (
                "Vá em **Prospecção › Listas** e crie uma lista.",
                "Escolha o filtro: ramo, porte, cidade.",
                "Trabalhe a fila em ordem; cada empresa aprovada vira negócio no funil.",
            ),
            perfis=("admin", "gestor"),
            rotas=("prospeccao:painel", "prospeccao:listas", "prospeccao:lote"),
        ),
    )),
    Secao("marketing", "Marketing", "marketing", (
        Topico(
            "email-novo", "Disparar um e-mail",
            "O e-mail sai para um segmento de contatos e volta com abertura e clique.",
            (
                "Vá em **Marketing › E-mails** e crie um e-mail.",
                "Escolha o segmento. Ele é uma regra, não uma lista fixa: cresce sozinho.",
                "Escreva o assunto pensando na caixa de entrada, não no seu produto.",
                "Mande um teste para você antes de disparar.",
            ),
            perfis=("admin", "gestor", "marketing"),
            rotas=("marketing:painel", "marketing:emails", "marketing:email_novo"),
        ),
        Topico(
            "fluxo", "Fluxos automáticos",
            "O fluxo é uma sequência que roda sozinha quando alguém entra num gatilho.",
            (
                "Em **Fluxos**, escolha o gatilho: contato novo, formulário respondido, etiqueta aplicada.",
                "Monte os passos com espera entre eles.",
                "Ligue o fluxo só depois de revisar todos os e-mails dele.",
            ),
            perfis=("admin", "gestor", "marketing"),
            rotas=("marketing:fluxos", "marketing:fluxo"),
        ),
    )),
    Secao("paginas", "Landing pages", "paginas", (
        Topico(
            "pagina-nova", "Criar uma landing page",
            "A página é publicada com endereço próprio e o formulário dela cai direto nos contatos.",
            (
                "Em **Landing pages**, clique em **Nova landing page**.",
                "Comece do modelo pronto e troque os textos no editor, com a prévia ao lado.",
                "Suba as imagens e posicione cada uma arrastando com o mouse.",
                "Escolha a cor da marca do cliente; o aviso de contraste diz se o texto fica legível.",
                "**Publicar** coloca a página no ar. Antes disso, dá para mandar um link de aprovação.",
            ),
            perfis=("admin", "gestor", "marketing"),
            rotas=("paginas:paginas", "paginas:pagina", "paginas:pagina_editar"),
        ),
        Topico(
            "pagina-layout", "Trocar o layout da landing page",
            "A mesma página, montada de outro jeito. Trocar não mexe em um texto sequer.",
            (
                "No editor, em **Layout**, escolha um dos quatro. A prévia ao lado muda na hora.",
                "**Clássico**: texto à esquerda, imagem à direita, seções uma embaixo da outra.",
                "**Formulário ao lado**: o formulário sobe para o topo e acompanha a rolagem. "
                "Costuma converter mais, porque quem chega já vê onde preencher.",
                "**Imagem em tela cheia**: a imagem do topo ocupa a tela, com o texto por cima.",
                "**Minimalista**: coluna estreita, sem faixas de fundo, texto maior.",
                "No celular, os quatro viram uma coluna só: o layout é para a tela grande.",
            ),
            perfis=("admin", "gestor", "marketing"),
            rotas=("paginas:pagina_editar",),
        ),
        Topico(
            "pagina-barras", "Cabeçalho e rodapé da landing page",
            "A barra do topo leva ao formulário; o rodapé dá à empresa um lugar de contato.",
            (
                "No editor, abra **Cabeçalho**. Marque **Mostrar o cabeçalho** e escolha o lado do logo.",
                "Os links vão um por linha, no formato **Rótulo | destino**. Até 4.",
                "O destino é um endereço https:// ou **#** mais uma seção da própria página. "
                "As seções da página aparecem embaixo do campo.",
                "O botão do cabeçalho leva sempre ao formulário, e acompanha a pessoa enquanto ela rola.",
                "Em **Rodapé**, preencha telefone, WhatsApp, e-mail e endereço. Só o que tem valor aparece.",
                "As redes e a política de privacidade fecham o rodapé. Até 6 links.",
            ),
            perfis=("admin", "gestor", "marketing"),
            rotas=("paginas:pagina_editar",),
        ),
    )),
    Secao("conta", "Conta e equipe", "equipe", (
        Topico(
            "convite", "Chamar alguém para a conta",
            "A pessoa recebe um convite por e-mail e escolhe a própria senha.",
            (
                "Vá em **Equipe** e clique em **Convidar**.",
                "Informe o e-mail e escolha o perfil.",
                "O convite vale por alguns dias; dá para reenviar enquanto a pessoa não entrou.",
                "Senha nunca vai por e-mail: quem define é a própria pessoa.",
            ),
            perfis=("admin", "gestor"),
            rotas=("identidade:equipe",),
        ),
        Topico(
            "registro", "Registro do que aconteceu",
            "Toda ação que muda dado fica registrada, com quem fez e quando.",
            ("Use os filtros por pessoa e por data para achar uma mudança.",),
            perfis=("admin", "gestor"),
            rotas=("nucleo:registro",),
        ),
    )),
)


@dataclass(frozen=True)
class Pergunta:
    pergunta: str
    resposta: str
    perfis: tuple[str, ...] = ()


PERGUNTAS: tuple[Pergunta, ...] = (
    Pergunta("Por que a Previsão é menor que o Em aberto?",
             "O Em aberto soma o valor cheio de cada negócio. A Previsão multiplica esse valor pela "
             "chance da etapa em que ele está. Negócio no começo do funil entra com pouco."),
    Pergunta("Um negócio sumiu do funil. Para onde foi?",
             "Negócio marcado como ganho ou perdido sai das colunas. Ele continua na lista de "
             "negócios e na página da empresa."),
    Pergunta("Posso ter mais de um funil?",
             "Pode. Em Configurações › Funis dá para criar quantos precisar, cada um com as suas "
             "etapas.", ("admin",)),
    Pergunta("De onde vêm os dados da empresa quando digito o CNPJ?",
             "De fontes públicas da Receita Federal. Elas trazem razão social, endereço, porte e "
             "situação. Telefone, e-mail e responsável você preenche."),
    Pergunta("Trocar o layout apaga o que eu escrevi?",
             "Não. O layout é só a moldura: os blocos e os textos ficam como estão, e dá para "
             "voltar ao anterior quando quiser."),
    Pergunta("Escolhi Formulário ao lado e ele não subiu. Por quê?",
             "Esse layout precisa do bloco do topo e do bloco do formulário na mesma página. "
             "Faltando um dos dois, a página fica no clássico."),
    Pergunta("O link do cabeçalho não vai para a seção. Por quê?",
             "O destino precisa ser # mais o nome da seção, e a seção precisa existir na página. "
             "O editor lista embaixo do campo as seções que a página tem; o título do bloco é "
             "que dá o nome. Link para seção que saiu some da página, sem quebrar nada."),
    Pergunta("Por que a inscrição estadual veio em branco?",
             "Ela é das Fazendas estaduais, não do cadastro federal, então nem toda consulta acha. "
             "Empresa isenta também não tem. Nesses casos, o campo fica livre para digitar."),
    Pergunta("Por que não vejo uma empresa que o meu colega vê?",
             "Empresa tem dono. O vendedor vê as de que é responsável e aquelas em que tem "
             "negócio aberto. Peça ao gerente para passar a empresa para você."),
    Pergunta("Como divido os leads novos entre a equipe?",
             "Em Empresas, filtre por Sem responsável, marque as linhas, escolha os vendedores "
             "e clique em Distribuir. O sistema reparte por igual.", ("admin", "gestor")),
    Pergunta("Quem consegue ver os meus negócios?",
             "Vendedor vê o próprio funil. Gestor e administrador veem o da equipe inteira."),
    Pergunta("Dá para usar no celular?",
             "Dá. As telas se ajustam, e no funil as colunas passam a rolar de lado."),
    Pergunta("O contato pediu para sair da lista de e-mails. E agora?",
             "Quem clica em sair para de receber na hora e fica marcado como descadastrado. Não "
             "remova o contato: o registro do pedido precisa existir.", ("admin", "gestor", "marketing")),
    Pergunta("Esqueci a minha senha.",
             "Na tela de entrada há o link Esqueci minha senha. O sistema manda um link por e-mail "
             "para você criar outra."),
)


def _pode(item, perfil):
    return not item.perfis or perfil in item.perfis


def secoes_para(perfil):
    """O manual filtrado pelo perfil, sem seção vazia."""
    saida = []
    for secao in SECOES:
        topicos = tuple(t for t in secao.topicos if _pode(t, perfil))
        if topicos:
            saida.append((secao, topicos))
    return saida


def perguntas_para(perfil):
    return tuple(p for p in PERGUNTAS if _pode(p, perfil))


def topicos_da_rota(rota, perfil):
    """Os tópicos que falam da tela em que a pessoa está."""
    return tuple(
        t for secao in SECOES for t in secao.topicos
        if _pode(t, perfil) and rota in t.rotas
    )
