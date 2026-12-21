# As três opções de símbolo

O Prospecsell está com a **A (funil de blocos)**. As outras duas ficam aqui prontas para trocar.

- `a-funil.svg` — três barras que estreitam e o contato que sai embaixo.
- `b-monograma.svg` — o P do nome com o alvo no miolo.
- `c-alvo.svg` — dois anéis quadrados e o centro.

## Como trocar

1. Copie o miolo do SVG escolhido para dentro de `templates/_marca.html`, mantendo a classe
   `ps-marca-simbolo` e o `aria-hidden="true"` do `<svg>`.
2. Em `static/ps/img/icone.svg` (o ícone da aba do navegador), troque o desenho pelo mesmo,
   dentro do quadrado índigo — ali o fundo é fixo, então o que é `currentColor` vira branco.

O `currentColor` é de propósito: o símbolo fica índigo nas telas claras e branco na barra
escura, sem precisar de dois arquivos.
