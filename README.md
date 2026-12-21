# Prospecsell

CRM e marketing num sistema só, para várias empresas (cada empresa é uma **conta** com os dados separados).
Produto próprio, escrito do zero a partir da especificação do projeto.

## O que já existe (fase 1: fundação e multiempresa)

- **Contas com dados isolados.** Todo dado de negócio carrega a conta e só é lido dentro dela.
- **Entrar** por e-mail e senha, com pausa depois de tentativas erradas, e **esqueci minha senha**.
- **Convites**: a pessoa entra na conta por um link de uso único, que vale 7 dias.
- **Perfis** por conta: Administrador, Gestor, Vendedor, Marketing e Financeiro.
- **Equipe**: convidar, mudar perfil, desativar e reativar, com o limite de usuários do plano.
- **Configurações da conta** e **exportação dos dados** em JSON.
- **Registro** do que foi feito na conta.
- **Painel da plataforma** (`/bastidores/`), só para a equipe do Prospecsell: criar, ajustar, suspender e excluir contas.
- **Identidade visual própria** ("Bloco de cor"): índigo, girassol e coral, fonte Plus Jakarta Sans.

## Identidade e front

- **Bloco de cor**: índigo (#1A1440), girassol (#FFC53D) e coral (#FF6B4A) em campos chapados.
  O resto da tela é tinta e papel: a cor marca o que importa, nunca enfeita.
- **Símbolo**: o funil de blocos, em `templates/_marca.html`. As outras duas opções desenhadas
  ficam em `static/ps/img/marcas/`, com o passo a passo para trocar no `LEIA-ME.md` de lá.
  O desenho usa `currentColor`: fica índigo nas telas claras e branco na barra escura.
  A marca em PNG para uso fora do sistema está na mesma pasta.
- **Ícones** (`nucleo/icones.py`, tag `{% icone "nome" %}`): geometria simples de 24 px, traço de
  2 px, desenhados aqui — nenhum vem de biblioteca de terceiros. A barra lateral usa um por item.
- **Tipografia**: Instrument Sans, uma família só, servida pelo próprio servidor, com algarismo
  tabular em toda a aplicação (`font-variant-numeric: tabular-nums`) para coluna de valor alinhar.
  Pesos 400 corpo, 500 rótulo, 600 título. A Plus Jakarta Sans ficou só nas landing pages
  publicadas (`static/ps/css/pagina.css`), que são do cliente, não da aplicação.
- **Escala**: corpo de 15 px, título da tela 27 px, título de cartão 16 px, rótulos 13 px,
  botões e campos de 42 px (32 px os pequenos).
- **Canto**: diz a hierarquia, não é um valor só para tudo — 10 px painel (`--raio-g`),
  8 px controle (`--raio-m`), 6 px etiqueta (`--raio-p`).
- **Profundidade**: sombra só no que flutua de verdade (diálogo, menu, cartão em arraste,
  caixa do Entrar). O que está assentado na página se separa por régua de 1 px.
- **Movimento**: responde ao clique e não entra sozinho. O botão encolhe 3% ao ser pressionado
  (`:active`), e o efeito de passar o mouse só existe onde há mouse
  (`@media (hover: hover) and (pointer: fine)`).
- **O que não entra**: degradê, trama de fundo, disco de canto, barra de cor antes de cada
  título, rótulo em caixa-alta rastreada e trecho colorido no meio de uma frase. São os tiques
  que fazem uma tela parecer gerada, e cada um foi retirado de propósito.
- **Acessibilidade**: com `prefers-contrast: more` as réguas escurecem; com
  `prefers-reduced-motion` saem as transições; com `forced-colors` as telas ficam só com as
  bordas do sistema. Nada de estilo inline: a política de conteúdo só aceita o arquivo de CSS.

## Ajuda e o Tino

- **O Tino** é o personagem da ajuda: cabeça de bloco sobre o funil do logo, nas três cores
  da marca. Fica no canto inferior direito de toda tela da aplicação (fora do Entrar e das
  páginas públicas). O desenho é inline em `templates/ajuda/_tino.html`, porque o JS precisa
  alcançar as partes para animar: `tn-olho` pisca sozinho, `tn-boca` mexe enquanto ele fala.
  As outras versões desenhadas e o passo a passo para trocar estão em `static/ps/img/tino/`.
- **O painel do canto** mostra o que serve para a tela em que a pessoa está: os guias que
  começam ali e os tópicos do manual que falam dela.
- **A tela `/ajuda/`** tem três abas — Manual, Perguntas frequentes e Passo a passo — com
  busca que ignora acento e caixa. O conteúdo é filtrado pelo perfil: vendedor não vê o que
  é de administrador.
- **Passo a passo guiado** (`ajuda/guias.py`): o Tino destaca o alvo com um anel, escurece o
  resto sem bloquear o clique e anda de passo em passo, **inclusive entre telas** — o estado
  fica na sessionStorage, então clicar num botão que muda de página não interrompe o guia.
  Cada passo tem uma ação: `ver` (só mostra), `clicar` (anda quando a pessoa clica no alvo)
  ou `preencher` (o Próximo só libera com o campo cheio).
- **A voz** usa a fala do próprio navegador, em português. Vem desligada e a escolha fica na
  conta da pessoa, não na conta da empresa.
- **Os ganchos**: cada passo mira um `data-tino="..."` no template. **Mudou uma tela, mantenha
  o gancho**: `ajuda/tests.py` abre a página de cada passo e falha se ele sumiu. O atributo da
  raiz do widget é `data-aj-canto`, de propósito diferente do gancho, senão o JS pega o
  elemento errado numa tela que tenha gancho antes dele.
- **Conteúdo novo**: tela nova pede tópico novo em `ajuda/conteudo.py`. Nos textos dos tópicos,
  `**assim**` vira negrito (filtro `negrito` em `nucleo/templatetags/ps.py`).
- Os passos dos guias **não** vão inline em toda página: o JS busca em `/ajuda/guias.json`
  quando precisa. A política de conteúdo não aceita script inline, nem de dados.

## O mapa do sistema

`ajuda/mapa.py` tem **toda rota do sistema**: o que a tela é, o que se faz nela, onde ela fica
na navegação, quem alcança e as palavras que o cliente usa para falar dela ("cliente" quando
pensa em empresa, "oportunidade" quando pensa em negócio).

É a base de duas coisas: a resposta do Tino sobre "onde fica" e a consulta do suporte, que
olha o mapa em vez de abrir o código. Cada rota tem um `tipo`: `tela` (página de visitar),
`acao` (só envio ou chamada do JS), `publica` (fora do login) e `plataforma` (painel de vocês).

**Rota nova entra no mapa.** `ajuda/tests.py` percorre o resolver do Django e falha quando
acha rota fora do mapa — e também quando o mapa cita rota que não existe mais.

## Conversa com o Tino

O cliente escreve a dúvida no canto e recebe a resposta **escrita, falada e, quando cabe, com
o botão de fazer junto** — que começa o passo a passo guiado na própria tela.

A resposta sai de `ajuda/conversa.py`, **sem serviço de fora e sem custo por pergunta**: o que
já está escrito no manual, nas perguntas frequentes, nos guias e no mapa. Quatro passos:

1. **Limpar** — tira acento e pontuação, junta `e-mail`/`e mail`/`email` numa palavra só e
   descarta o que não ajuda a achar nada ("como", "preciso", "ajuda").
2. **Traduzir** — `SINONIMOS` liga a palavra do cliente à do sistema, nos dois sentidos.
3. **Pontuar** — cada candidato ganha pontos por palavra encontrada, com peso maior no título.
   A intenção inclina: "como faço" puxa guia, "onde fica" puxa tela, "o que é" puxa tópico.
4. **Decidir** — duas regras evitam resposta inventada: a pontuação tem de vir de **duas
   palavras diferentes da frase** (um sinônimo que o sistema acrescentou não conta como
   segunda palavra), e, quando só uma bate, ela precisa estar **no nome** do que foi achado.
   É o que separa "páginas publicadas", que acha a tela Páginas, de "receita de bolo", que não
   acha a Receita Federal.

Abaixo do piso o Tino diz que não sabe e mostra o que chegou perto. **Palavra nova que os
clientes usarem entra no `SINONIMOS`; assunto novo entra no `conteudo.py`** e a resposta
aparece sozinha.

`ajuda/tests.py` guarda a bateria: 18 perguntas de verdade que precisam ser respondidas e 6
que precisam **não** ser. Mexeu no motor, ela avisa.

**Da resposta à execução.** Quando existe passo a passo para o assunto, a resposta traz um
botão só, conforme onde a pessoa está:

- já na tela certa → **Fazer junto comigo**, começa ali mesmo;
- em outra tela → **Abrir a tela e fazer junto**, que leva até lá com `?guia=<id>` e começa
  a guiar na chegada. O endereço é limpo depois (`history.replaceState`), para recarregar a
  página mais tarde não recomeçar o passo a passo.

Nunca dois botões para a mesma ação. Sem guia para o assunto, sobra o **Abrir a tela**, que
só leva. A cobertura aumentou com uma regra a mais: mesmo quando nenhum guia casa pelas
palavras, a tela de destino que tem **um** guia próprio o empresta — a pessoa vai para lá de
qualquer jeito.

## Perguntas ao Tino (suporte)

`/bastidores/perguntas/`, só para a equipe do Prospecsell. Toda pergunta escrita fica
registrada com a conta, o perfil, a tela e se o Tino soube responder — **só isso: nada do
negócio do cliente**. A aba "Sem resposta", e o quadro das que mais se repetem, é a pauta do
que escrever no manual a seguir. Teto de 12 perguntas por minuto por pessoa.

## Fase 2: empresas, pessoas, negócios e funis

- **Empresas e pessoas**: cadastro com busca, CNPJ validado (numérico e alfanumérico) e único dentro da conta.
- **Negócios**: valor, fechamento previsto, origem, pessoa principal e responsável; ganhar marca a empresa
  como cliente, perder pede o motivo, congelar tira do quadro; tudo fica no histórico do negócio.
- **Funil em quadro**: arrastar o cartão muda a etapa. Se a etapa exige um campo que falta, o cartão fica
  na coluna e a tela diz o que falta. Negócio além do prazo da etapa ganha o selo de parado.
- **Carteira**: o vendedor vê só as empresas e os negócios dele; gestor e administrador veem tudo.
  Marketing vê empresas e pessoas, sem o funil; no contato, vê só os negócios daquela pessoa.
- **Configuração** (administrador): vários funis, etapas com chance, prazo, roteiro e campos exigidos, e a
  lista de motivos de perda. Toda conta nova nasce com um funil de seis etapas.

### Cadastro de empresa pelo CNPJ

- **O CNPJ vem primeiro.** Na tela de nova empresa, o cursor começa no CNPJ. Com os 14 caracteres
  (numérico ou alfanumérico), a tela busca os dados públicos da Receita e preenche o que estiver vazio:
  nome, razão social, porte, setor (atividade principal), CEP, endereço, número, complemento, bairro,
  cidade, UF, telefone e e-mail. Os campos preenchidos pela busca ficam em amarelo até a pessoa mexer;
  o que ela escreveu nunca é trocado. Sem JavaScript, o botão "Buscar dados" faz o mesmo.
- **O que a Receita informa** aparece para conferir: situação cadastral, abertura, matriz ou filial,
  atividade principal (CNAE), natureza jurídica, porte, regime (Simples, MEI), capital social e sócios.
  Empresa baixada, inapta, suspensa ou nula, e CNPJ de filial, geram aviso; o cadastro não é impedido.
  CNPJ que já existe na conta mostra o link da empresa (só para quem pode vê-la).
- **Sócios como pessoas**: uma caixa, desmarcada de saída, cadastra os sócios que são pessoas físicas
  como pessoas da empresa, com nome e cargo. São dados pessoais, ainda que públicos: confirme com o
  seu jurídico a base legal antes de usar para prospecção.
- **Campos novos**: funcionários (faixa), CEP, endereço, número, complemento, bairro e e-mail, que se
  editam; e os da Receita (CNAE, natureza jurídica, abertura, situação, capital, Simples, MEI, matriz,
  sócios), que só mudam pela consulta. A página da empresa ganhou o cartão "Na Receita", com o botão
  Atualizar, que completa o que estiver vazio e não troca o que já foi preenchido.
- **Regras por conta** (Configurações › Cadastro de empresas, só o administrador): quais campos são
  exigidos para salvar (o nome é sempre; de saída, CNPJ, razão social, cidade e UF), se telefone ou
  e-mail é exigido, e se a busca pelo CNPJ fica ligada. Valem para o cadastro à mão, ao criar e ao
  editar; empresa antiga pede o que falta na próxima edição. Speedio, planilha e formulário de página
  não passam por estas regras.
- **De onde vêm os dados** (`comercial/receita.py`): duas fontes gratuitas que publicam o cadastro da
  Receita, tentadas em ordem: BrasilAPI e a API pública do CNPJ.ws (esta, com até 3 consultas por
  minuto). Se uma falha ou não tem a empresa, vale a outra. O resultado fica guardado por um dia, e
  cada pessoa faz até 30 consultas a cada 10 minutos. Os dados podem estar alguns dias atrás da
  Receita, e empresa aberta há pouco pode não aparecer. Fonte fora do ar nunca impede o cadastro.
  `PS_CNPJ_FONTES` (padrão `brasilapi,cnpjws`) escolhe as fontes e a ordem; vazio desliga a rede.
- **Speedio como complemento**: continua como antes (botão na empresa e, se a conta ligar, consulta
  ao cadastrar). Agora ela também completa o e-mail, o bairro e o CEP quando estão vazios.

## Fase 3: atividades

- **Atividades**: ligação, reunião, visita, e-mail, mensagem e tarefa, com dia, hora, duração e responsável,
  ligadas à empresa e, se for o caso, ao negócio e à pessoa.
- **Agenda** em lista (para hoje, atrasadas e próximas), por dia e por semana, mais a lista das feitas.
- **Concluir** guarda o resultado e oferece marcar a próxima atividade.
- **Sem próxima atividade**: negócio aberto sem passo marcado aparece no quadro, no início e na página dele.
- **Atividades exigidas pela etapa**: a etapa pode pedir, por exemplo, uma reunião feita antes de avançar.
- **Atividades por vendedor**: a gestão vê o que cada pessoa fez no período.
- **Resumo do dia por e-mail**: `python manage.py resumo_diario` (ver abaixo).

A próxima fase da especificação são as páginas com IA.

## Marketing: contatos, segmentos, e-mails e fluxos

Abre para o administrador, o gestor e o perfil Marketing, no item **Marketing** da barra lateral.

- **Contatos**: e-mail único por conta, com origem, etiquetas e linha do tempo (entrada, base legal,
  e-mails enviados, aberturas, cliques, saída, passagem ao funil). Entram pelo cadastro manual, por
  planilha CSV ou vindo das pessoas do cadastro comercial ("Trazer do cadastro"). O contato se liga à
  pessoa do cadastro pelo e-mail.
- **LGPD**: base legal obrigatória em todo contato, descadastro pelo link do e-mail e pelo cabeçalho que
  os programas de e-mail usam (um clique), arquivo com os dados do titular, exclusão do contato e
  registro de quem exportou. Quem saiu ou voltou devolvido fica bloqueado por um resumo do endereço
  (sem guardar o e-mail): não volta a receber nem por planilha nova.
- **Segmentos**: regras combinadas (etiqueta, origem, base legal, cargo, domínio, quem abriu ou clicou,
  setor, porte, estado e situação da empresa, negócio aberto). A tela mostra a contagem antes de salvar.
- **E-mails**: montados em blocos (título, texto, botão, imagem, divisória), com a prévia ao lado, os
  dados do contato no texto (`{primeiro_nome}`, `{nome}`, `{empresa}`), teste para o próprio usuário e
  envio para um segmento ou para todos. O que passa do **teto diário** fica na fila.
- **Resultado**: entregues, abertura (estimativa), clique, saídas, devolvidos e, por e-mail, quantos
  **negócios e quanto em vendas** vieram de quem abriu (negócio criado até 90 dias depois da abertura).
- **Passar ao funil**: cria o negócio com origem "Campanha de marketing" (e a empresa e a pessoa, se
  faltarem) e avisa o vendedor por e-mail.
- **Painel**: contatos, entregas, funil de marketing (da base à venda) e de onde vêm os contatos.

### Fila de e-mails

Ao enviar, até 200 e-mails saem na hora; o resto (e o que passou do teto do dia) fica na fila. No seu
computador, use o botão **Enviar a fila agora** do painel ou:

```
python manage.py marketing_fila
```

Em produção, agende esse comando para rodar a cada poucos minutos. Sem servidor de e-mail no `.env`, os
e-mails aparecem no terminal em vez de sair de verdade. Os links dos e-mails usam o `PS_URL_BASE`.

### Fluxos de automação (parte 2)

Na aba **Fluxos**. Um fluxo tem um começo e uma fila de passos que cada contato percorre sozinho, uma vez.

- **Começo**: contato entrou na base (por qualquer origem ou por uma só), recebeu uma etiqueta, ou está
  num segmento. Só entra quem pode receber e-mail.
- **Passos**: enviar e-mail (mesmo editor em blocos), esperar dias, condição (abriu, clicou, tem etiqueta,
  pontos, sem negócio aberto: quem não cumpre sai do fluxo), pôr e tirar etiqueta, pontuar, passar ao
  funil e avisar alguém da equipe por e-mail.
- **Boas-vindas pronto**: o botão "Criar boas-vindas (3 e-mails)" monta um rascunho com três e-mails e as
  esperas, para revisar e ligar. O `semear` deixa um ligado, que começa quando um contato é cadastrado à mão.
- **Pontuação**: cada contato tem de 0 a 100 pontos, que mudam pelos passos "Pontuar" e servem de regra
  de segmento e de condição.
- Para mudar os passos, pause o fluxo. Quem sai da lista ou volta devolvido sai do fluxo. Os e-mails dos
  fluxos respeitam o mesmo teto diário e têm os mesmos números (entregues, abertura, clique, negócios).
- Os fluxos andam junto com a fila: `python manage.py marketing_fila` (agendado em produção) ou o botão
  **Andar os fluxos e a fila agora** do painel. Quem entra pela tela recebe o primeiro passo na hora.
- No seu computador (`PS_DEBUG=1`), a página do fluxo tem o botão **Adiantar as esperas**, para ver os
  próximos e-mails sem esperar os dias.

### O que ainda não tem no Marketing

Pontuação automática por perfil e por interesse (hoje os pontos mudam só pelos fluxos), teste de assunto,
rastreio de visitas do site, pop-ups e botão de WhatsApp. E dependem de decisão: o **provedor de e-mail em
massa** e o domínio do remetente (hoje todo e-mail sai pelo servidor do `.env`, com o nome do remetente
da conta), o aviso automático de e-mail devolvido pelo provedor (hoje: recusa na hora do envio e lista
colada) e o envio por WhatsApp (por isso o fluxo ainda não tem o passo "enviar WhatsApp").

## Páginas: landing pages com o assistente

Menu **Páginas**, para os perfis administrador, gestor e marketing (app `paginas`).

- **Assistente** (`paginas/assistente.py`): a pessoa informa o objetivo (entregar material, agendar
  demonstração, receber orçamento, inscrever em evento ou assinar novidades), o que oferece, para quem é,
  o tom e, se quiser, o problema que resolve, os benefícios e um depoimento. O assistente monta a página
  em blocos, escreve título, subtítulo e botão, sugere outros títulos (com o botão "Usar") e cria o
  formulário recomendado. O que não foi informado e só a empresa sabe fica **entre colchetes**, e a
  página não vai ao ar enquanto houver colchetes. "Refazer com o assistente" monta o rascunho de novo
  com respostas novas, sem mexer no que está no ar.
- **Nota e conselhos** (`paginas/conselheiro.py`): cada página recebe uma nota de 0 a 100 e a lista do
  que mudar, do que mais pesa ao detalhe: estrutura (título, botão, formulário, benefícios, prova, texto
  para o Google), escrita (maiúsculas e exclamações demais, adjetivo sem prova, título que fala da
  empresa, frase longa, botões com textos diferentes) e cores (botão que some no fundo). O que o
  assistente sabe resolver sozinho tem um botão que **aplica a sugestão no rascunho**. Com 50 visitas ou
  mais, entram os números: a conversão da página contra a média das outras páginas da conta.
- **É um motor de regras próprio**, não uma IA generativa: roda dentro do sistema, sem serviço externo,
  sem custo por uso, e nenhum dado sai do Prospecsell. Os modelos de texto estão no código e podem ser
  ampliados. Uma IA generativa pode ser ligada depois, como opção.
- **Cores livres** (`paginas/cores.py`): cor da página e cor do botão, cada uma escolhida numa grade de
  cores e numa faixa de tons (do mais claro ao mais escuro), ou em "Outra cor". O sistema escolhe a cor
  do texto por cima, sempre com contraste de 4,5 ou mais. As cores viram um arquivo de estilo
  (`/p/cores/<cor>-<botão>.css`), porque as páginas não usam estilo embutido.
- **Imagens** (`paginas/imagens.py`, aba Imagens): a conta envia JPG, PNG ou WebP de até 8 MB, pelo
  editor ou pela aba (várias de uma vez). Cada imagem é reaberta e regravada em WebP com até 2.000 pontos
  de largura (a altura pode ir a 8.000, para tiras compridas), sem os dados escondidos da foto. Servem de
  logo, de imagem do topo e nos blocos Imagem e Imagem com texto. Ficam guardadas no banco (até 200 por
  conta) e não podem ser excluídas enquanto uma página usa.
- **Ajustes da imagem, depois de enviada**: no próprio bloco, sem mexer no arquivo e podendo trocar a
  qualquer hora. No bloco Imagem: tamanho (pequena, média, largura do conteúdo ou de ponta a ponta da
  tela), posição, formato do recorte (como a imagem é, quadrada, 4:3, 16:9, faixa 3:1, retrato 3:4), a
  parte que o recorte mostra, cantos, espaço em volta e o que acontece ao clicar (nada, leva ao
  formulário ou abre um endereço https). No topo e no bloco Imagem com texto: tamanho, formato e foco.
- **Com o mouse, na prévia** (`static/ps/js/paginas_arrastar.js`): no bloco Imagem, arrastar a imagem
  para os lados muda a posição; para cima ou para baixo, troca o bloco de lugar (uma linha mostra onde
  ele cai); puxar um canto muda o tamanho, mantendo a proporção e com a beira oposta parada, como no
  Word. O que o mouse faz fica gravado como "Personalizado": a largura em % do conteúdo e a posição de
  0 a 100, que também podem ser digitadas no bloco. Pelo teclado, com a imagem em foco, as setas movem e
  Shift + setas mudam o tamanho. A página é fluida (ajusta-se ao celular), então a imagem não fica por
  cima de texto nem em ponto fixo da tela. No topo e no bloco Imagem com texto, o tamanho segue pelo menu.
- **Página feita de imagens**: "Enviar várias imagens", no editor, cria um bloco Imagem para cada
  arquivo, de ponta a ponta e colado no vizinho, na ordem do nome. O assistente reconhece esse tipo de
  página: em vez de pedir topo e benefícios, pede a descrição de cada imagem (é o texto que o Google e
  os leitores de tela enxergam), uma imagem clicável e avisa quando as imagens passam de 3 MB. Página
  sem formulário só vai ao ar se alguma imagem abrir um endereço (WhatsApp, loja); aí ela conta visitas,
  mas não capta contatos.
- **Página enviada pronta** (`paginas/enviada.py`): "Enviar página pronta" recebe um `.html`, ou um
  `.zip` com o `.html` (o `index.html`), o estilo e as imagens, de até 15 MB. Entra como rascunho, com
  prévia e a lista do que mudou. O arquivo é lido e reescrito só com o que está na lista de permitidos:
  - script, evento (`onclick`), quadro de outro site, vídeo e redirecionamento saem; o estilo (CSS) fica;
  - as imagens do `.zip` (JPG, PNG, WebP) vão para a biblioteca da conta; de outros sites, só por https;
  - o formulário passa a enviar para o Prospecsell, com os campos reconhecidos pelo nome (e-mail, nome,
    telefone, empresa, cargo, mensagem e a caixa de aceite); sem formulário escolhido, o sistema cria um
    com os campos da página; depois do envio, o visitante vê uma tela nossa com a mensagem do formulário;
  - a página é servida com uma política de conteúdo própria (`politica.DA_ENVIADA`), que proíbe qualquer
    script mesmo que algo escape da limpeza, e só deixa o formulário enviar para o próprio site.
  Para mudar o conteúdo, edita-se o arquivo e envia-se de novo em "Editar ou trocar o arquivo". Não
  funcionam nessas páginas: animação, carrossel e pixel de outras ferramentas (dependem de script).
- **Link de aprovação** (`paginas/aprovacao.py`): na tela da página, "Gerar link de aprovação" cria um
  endereço reservado (`/p/aprovar-<segredo>/`) com o rascunho de agora, para mandar a quem aprova
  (cliente ou gestor). A pessoa abre sem login, vê a página num quadro (também na largura do celular) e
  responde "Aprovo esta página" ou "Peço ajustes", com nome e comentário. O link mostra sempre a versão
  do momento em que foi criado, vale 14 dias, aceita uma resposta e pode ser cancelado. Nessa tela o
  formulário e os links da página ficam desligados, a visita não é contada e o Google não indexa. A
  resposta aparece na tela da página, entra na lista do assistente ("aguarda aprovação", "pediram
  ajustes", "o rascunho mudou depois da aprovação") e é avisada por e-mail a quem criou o link, se houver
  servidor de e-mail. Publicar sem a aprovação não é impedido: o sistema só avisa.
- **Prévia ao vivo nas telas do assistente**: em "Nova página" e em "Refazer com o assistente", a página
  aparece ao lado e muda enquanto a pessoa responde (texto, tom, cores, logo, formulário). A prévia fica
  parada na tela enquanto o formulário rola, não pula para o topo a cada atualização e pode ser vista na
  largura do celular. Nada é gravado antes de confirmar.
- **Editor visual** (o "Editar" da página): a página aparece inteira no meio da tela e é editada nela
  mesma. Clicar num texto e escrever; Enter num item de lista abre outro item, e apagar um item vazio
  tira o item. Cada bloco tem uma barra com Mover (arrastar), subir, descer, Duplicar, Ajustes e
  Excluir; o "+" que aparece entre dois blocos, e o botão no fim da página, incluem um bloco novo
  (topo, texto, benefícios, como funciona, números, depoimento, imagem, imagem com texto, perguntas
  frequentes, formulário e chamada final). No bloco Imagem, os cantos mudam o tamanho e o meio move
  para os lados; soltar um arquivo de imagem sobre a página (ou colar com Ctrl+V) cria o bloco, e
  soltar sobre uma imagem troca a imagem. Desfazer e Refazer (Ctrl+Z, Ctrl+Y) guardam 80 passos.
  O rascunho é salvo sozinho a cada mudança; com um campo obrigatório vazio, a tela avisa o que falta
  e não grava até ser preenchido. Ao lado ficam três abas: **Assistente** (nota ao vivo, o que fazer
  agora, dicas do bloco selecionado, ideias de título e botões que aplicam a sugestão ou mostram onde
  agir na página), **Bloco** (imagem e ajustes do bloco) e **Página** (nome, endereço, formulário,
  logo, cores e texto para o Google). Celular e Computador trocam a largura. O editor em lista, com
  todos os campos em formulário e a prévia ao lado, continua em "Abrir o editor em lista" (aba
  Página). Página enviada pronta não usa o editor visual.
- **Assistente que acompanha a edição** (regras escritas, sem serviço de fora e sem custo): além da
  nota da página, o revisor (`paginas/revisor.py`) olha cada bloco, campo a campo. Na página, o campo
  apontado fica sublinhado em ondas, como num corretor, e cada bloco mostra quantas notas tem. Com o
  bloco selecionado, a aba Assistente lista as notas dele (título curto, comprido ou que é só o nome
  da oferta; subtítulo que falta ou repete o título; botão vago, comprido ou diferente do topo; item
  repetido ou comprido; número sem número; pergunta sem resposta; depoimento sem nome; imagem sem
  descrição; texto de exemplo esquecido; texto em maiúsculas; frase comprida) e, onde há saída
  pronta, textos que entram no campo com um clique. "Mostrar o campo" leva o cursor até lá. A cada
  salvamento o assistente diz em uma linha o que mudou ("Resolvido", "Reparei agora", a nota subiu
  ou caiu); com outra aba aberta, a aba Assistente ganha um ponto de aviso. O primeiro conselho da
  lista pode ser deixado para depois. A página inteira também é avisada quando fala mais da empresa
  ("nós", "nosso") do que do visitante ("você", "seu").
- **Rascunho e no ar**: salvar muda só o rascunho. O visitante vê a última versão publicada, até você
  publicar de novo. Dá para tirar do ar, duplicar e descartar as mudanças.
- **Página pública** em `/p/<identificador da conta>/<endereço>/`, com estilo próprio
  (`static/ps/css/pagina.css`), sem script, e que pode ser achada pelo Google. Conta visitas e envios por
  dia, sem guardar nada do visitante; as visitas da própria equipe e de robôs não contam.
- **Formulários**: o e-mail entra sempre; nome, telefone, empresa, cargo e mensagem são opcionais. A
  caixa de consentimento nunca vem marcada. Quem marca vira contato do Marketing (origem "Formulário ou
  página", base legal consentimento), ganha a etiqueta do formulário e pode disparar um fluxo. Quem não
  marca tem o pedido guardado nas respostas, mas não entra nos contatos. Quem tinha saído da lista só
  volta se marcar a caixa.
- **Depois do envio**: a mensagem do formulário e, opcional, um botão (por exemplo, "Baixar o guia" com
  o endereço do arquivo). É o jeito mais simples de entregar o material prometido.
- **Origem dos envios**: a página lê `utm_source`, `utm_medium` e `utm_campaign` do link e guarda com a
  resposta. A tela da página dá os links prontos por canal (e-mail, WhatsApp, Instagram, anúncio) e
  mostra de onde vieram os envios.
- **Contra robôs**: campo-isca, tempo mínimo entre abrir e enviar, e limite de envios por endereço de rede.
- **LGPD**: as respostas entram na exportação dos dados do titular e são apagadas junto com o contato.

Para o material chegar a quem preenche, use o botão depois do envio ou crie no Marketing um fluxo que
comece pela etiqueta do formulário, com um e-mail que leve o link. O assistente avisa quando não há
nenhum dos dois.

O que ainda não tem: teste de duas versões da mesma página, formulário para embutir em outro site,
domínio próprio por conta, vídeo, pop-ups e botão de WhatsApp. As imagens ficam no banco de dados: serve
bem para começar; com muitas contas, o caminho é um serviço de arquivos, e a troca fica só em
`paginas/imagens.py` e na rota `/p/i/`.

## Prospecção: Speedio

Item **Prospecção** da barra lateral (administrador e gestor) e cartão **Speedio** na página de cada
empresa. Escrito a partir da documentação pública da API da Speedio (Atlas, v4).

- **Conexão** (Configurações › Integrações › Speedio, só o administrador): cole o token e o token de
  renovação gerados no painel da Speedio. Ficam cifrados no banco e não voltam para a tela. O sistema
  renova o token sozinho (ele vale uma hora; o de renovação só serve uma vez, e o par novo é gravado na
  hora). **Antes, defina o `PS_SECRET_KEY` no `.env`**: com a chave de desenvolvimento o sistema se recusa
  a guardar os tokens. Depois não troque essa chave, ou a conexão precisa ser refeita.
- **Enriquecer agora**, na página da empresa: busca pelo CNPJ e preenche só os campos vazios (razão
  social, setor, cidade, UF, telefone). O resto (CNAE, natureza jurídica, faturamento estimado, sócios,
  decisores, telefones e e-mails) fica na ficha da Speedio. Decisor com e-mail vira pessoa da empresa.
- **Por CNPJ**: cole a lista ou envie uma planilha CSV (CNPJ em qualquer coluna, até 2.000 por leva).
  Cada CNPJ vira empresa nova ou completa a que já existe. Opcional: responsável pelas empresas novas e
  um negócio de prospecção para cada uma.
- **Listas da Speedio**: traz as empresas de uma lista montada na plataforma dela. Segundo a
  documentação, isso não gasta crédito de consulta.
- **Teto do mês**: cada consulta por CNPJ conta (pode gastar um crédito lá). Chegou ao teto, a fila
  espera o mês seguinte. O teto e as opções ficam na tela da conexão: consultar sozinho toda empresa
  cadastrada com CNPJ, e criar o contato de Marketing dos decisores (legítimo interesse; confirme com o
  jurídico antes de ligar).
- **Fila**: 20 empresas por passagem. Anda com `python manage.py speedio_fila` ou pelo botão da tela.

**Não foi testado contra a API de verdade**: os testes usam uma API simulada, montada pela documentação.
Dois pontos em que a documentação é vaga e podem pedir ajuste no primeiro uso real: o formato da lista
de listas (o código de cada lista) e o tamanho da página das empresas de uma lista. O cliente
(`prospeccao/speedio.py`) aceita as variações mais prováveis.

### Um comando para o agendador

```
python manage.py rotina
```

Anda os fluxos de marketing, envia a fila de e-mails e anda a fila da Speedio. Em produção, agende a
cada poucos minutos (o resumo diário, `resumo_diario`, continua à parte, uma vez por dia).

## Rodar no seu computador (Windows)

Precisa do Python 3.12 ou mais novo.

```
cd C:\Prospecsell
py -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
copy ambiente.exemplo .env
python manage.py migrate
python manage.py semear
python manage.py runserver
```

Abra http://127.0.0.1:8000. O `semear` cria os usuários de demonstração e grava os e-mails e a senha
em `acessos-demo.txt` (o arquivo fica fora do Git). O acesso `admin@prospecsell.local` abre tudo: o painel
da plataforma e as duas contas, como administrador. Rodar o `semear` de novo mantém a mesma senha;
`python manage.py semear --nova-senha` gera outra.

Os e-mails (convite, senha nova) aparecem no terminal enquanto não houver servidor de e-mail no `.env`.

## Resumo do dia por e-mail

```
python manage.py resumo_diario
```

Manda a cada pessoa de vendas as atividades de hoje, as atrasadas e os negócios dela sem próxima
atividade. Rodar duas vezes no mesmo dia não repete o envio. Para sair sozinho toda manhã, agende o
comando no Agendador de Tarefas do Windows (ou no cron, no servidor). Sem servidor de e-mail no `.env`,
os e-mails aparecem no terminal.

## Testes

```
python manage.py test
```

Os testes cobrem o isolamento entre contas (cada rota é chamada com dados de outra conta e precisa
responder "não existe"), o Entrar, os convites, os perfis e o painel da plataforma.

## Como o projeto está organizado

| Pasta | O que tem |
|---|---|
| `prospecsell/` | Configuração e rotas raiz |
| `nucleo/` | Base multiempresa: a conta do pedido, o modelo `DaConta`, permissões, registro, fila de tarefas |
| `identidade/` | Usuário, conta, vínculo (pessoa na conta), convite, Entrar, equipe, configurações |
| `bastidores/` | Painel da plataforma |
| `comercial/` | Empresas, pessoas, negócios, funis, etapas e motivos de perda |
| `marketing/` | Contatos, segmentos, e-mails e fluxos de automação |
| `prospeccao/` | Speedio: conexão, enriquecimento por CNPJ, levas e listas |
| `paginas/` | Landing pages, formulários, o assistente e o conselheiro |
| `inicio/` | Tela inicial |
| `templates/`, `static/ps/` | Telas, folha de estilo, script e fonte |

## Regras para quem for programar aqui

1. **Todo modelo de negócio herda de `nucleo.modelos.DaConta`.** Ele ganha o campo `conta` e dois gerentes:
   `objects` (só a conta em uso; sem conta, dá erro) e `todas` (sem filtro).
2. **`todas` só se usa** no painel da plataforma, em rota pública com segredo próprio (convite) e em rotina
   que percorre todas as contas. Em view de conta, sempre `objects`.
3. **Toda view de conta usa** `@exige_conta` ou `@exige_perfil(...)` (`nucleo/acesso.py`). O painel da
   plataforma usa `@exige_plataforma`.
4. **Fora de um pedido** (comando, tarefa), abra a conta com `with usar_conta(conta):`.
5. **Cada entidade nova ganha um teste** que tenta ler e alterar o item por outra conta e espera 404.
6. **Sem estilo ou script inline** nas telas: a política de conteúdo (CSP) só aceita os arquivos de `static/`.
7. Regra de negócio fica em `servicos.py`; a view só chama.
8. **Formulário com campo que aponta para dado da conta** (empresa, pessoa, etapa): declare o campo à mão e
   passe a lista já filtrada (`comercial/forms.py` mostra como). Assim ninguém escolhe item de outra conta
   nem de fora da carteira.
9. **Quem vê o quê na área comercial** está em `comercial/acesso.py`. Toda consulta de tela parte de
   `negocios_visiveis`, `empresas_visiveis` ou `pessoas_visiveis`.

## O que ficou para depois, de propósito

- **Reforço no banco (row level security do Postgres).** Hoje o isolamento é feito pelo servidor e
  coberto por testes. O reforço entra quando o Postgres de produção for definido.
- **Worker da fila de tarefas.** As tarefas (`django.tasks`) rodam na hora, dentro do próprio pedido.
  O worker entra com os conectores (Speedio, e-mail em massa); quem chama `.enqueue()` não muda. Por
  isso o envio de marketing sai em lotes de 200 e o resto vai pelo comando `marketing_fila`.
- **Itens do negócio e venda aberta ao ganhar**: dependem do catálogo de serviços, que entra com a
  proposta. Hoje, ganhar fecha o negócio e marca a empresa como cliente.
- **Agenda em grade de horários** e ligação com calendário externo (Google, Outlook): a agenda hoje é
  uma lista por dia e por semana.
- **Escolha de empresa por busca** no formulário do negócio: hoje é uma lista; vira busca quando a base crescer.
- **Hospedagem definitiva e domínio** (hoje há a receita de teste no Render) e **planos e preços**: os
  nomes dos planos são provisórios.

## Publicar na internet

### Teste no Render (gratuito)

O arquivo `render.yaml` descreve tudo: um serviço web e um Postgres, os dois no plano gratuito.

1. Suba o projeto para o GitHub (`git push`).
2. Em render.com, entre com a conta do GitHub dona do repositório.
3. **New > Blueprint**, escolha o repositório e confirme.
4. O Render pede um valor para `PS_DEMO_SENHA`: é a senha dos acessos de demonstração. Escolha uma
   com 10 caracteres ou mais, que não seja só números. Ela fica só no painel do Render.
5. Espere a publicação terminar e abra o endereço `https://...onrender.com` que o Render mostra.

Entre com `admin@prospecsell.local` (abre a plataforma e as duas contas de demonstração) ou com os
outros acessos listados no fim do registro da publicação. A cada `git push` na `main`, o Render
publica a versão nova sozinho: roda o `publicar.sh` (dependências, arquivos estáticos, migrações e
dados de demonstração) e reinicia o serviço.

O que o plano gratuito não faz (conferido em 18/12/2026):

- O serviço dorme depois de 15 minutos sem visita; a primeira página depois disso leva cerca de 1 minuto.
- O banco gratuito expira 30 dias depois de criado. Para manter, passe o banco a um plano pago.
- Não há servidor de e-mail: convites, senhas e e-mails de marketing saem no registro (Logs) do serviço.
- A `rotina` não fica agendada. Os envios e os fluxos andam quando alguém usa as telas.
- É um ambiente de demonstração, aberto na internet: não ponha dados de clientes nem ligue a Speedio de
  verdade nele. Antes de usar com dados reais, tire `PS_DEMONSTRACAO` e `PS_DEMO_SENHA` do `render.yaml`.

### Produção (resumo)

Variáveis de ambiente (ou `.env`): `PS_DEBUG=0`, `PS_SECRET_KEY`, `PS_HOSTS`, `PS_ORIGENS_CONFIAVEIS`,
`PS_URL_BASE`, o banco (`PS_DATABASE_URL`, ou os campos `PS_DB_*`) e o servidor de e-mail. Atrás de um
proxy que recebe o HTTPS, `PS_ATRAS_DE_PROXY=1`.

```
pip install -r requirements-producao.txt
python manage.py collectstatic --noinput
python manage.py migrate
python manage.py check --deploy
gunicorn prospecsell.wsgi:application --workers 1 --threads 4 --timeout 120
```

Em servidor pequeno (512 MB), um processo com linhas de execução gasta menos memória que vários
processos, e o tempo limite maior não derruba o envio de imagem no meio. Com mais memória, aumente
`--workers`.

Os arquivos estáticos são entregues pelo próprio sistema (WhiteNoise), comprimidos e com o nome marcado
pelo conteúdo. Para criar o primeiro usuário da plataforma: `python manage.py createsuperuser`. Agende
`python manage.py rotina` a cada poucos minutos.

## Origem e licenças

O Prospecsell foi construído em "clean-room": a partir de uma especificação própria, sem código, telas,
textos ou marcas de outros sistemas. A fonte Plus Jakarta Sans é distribuída sob a SIL Open Font License
(`static/ps/fontes/LICENCA-OFL.txt`).
