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

As próximas fases estão na especificação: empresas, pessoas, negócios e funis; atividades; Speedio; páginas com IA; marketing.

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

## O que ficou para depois, de propósito

- **Reforço no banco (row level security do Postgres).** Hoje o isolamento é feito pelo servidor e
  coberto por testes. O reforço entra quando o Postgres de produção for definido.
- **Worker da fila de tarefas.** As tarefas (`django.tasks`) rodam na hora, dentro do próprio pedido.
  O worker entra com os conectores (Speedio, e-mail em massa); quem chama `.enqueue()` não muda.
- **Publicação** (hospedagem, domínio, arquivos estáticos em produção) e **planos e preços**: os nomes
  dos planos são provisórios.

## Produção (resumo)

No `.env`: `PS_DEBUG=0`, `PS_SECRET_KEY`, `PS_HOSTS`, `PS_ORIGENS_CONFIAVEIS`, `PS_URL_BASE`, os dados do
Postgres (`pip install -r requirements-producao.txt`) e do servidor de e-mail. Confira com
`python manage.py check --deploy`. Para criar o primeiro usuário da plataforma:
`python manage.py createsuperuser`.

## Origem e licenças

O Prospecsell foi construído em "clean-room": a partir de uma especificação própria, sem código, telas,
textos ou marcas de outros sistemas. A fonte Plus Jakarta Sans é distribuída sob a SIL Open Font License
(`static/ps/fontes/LICENCA-OFL.txt`).
