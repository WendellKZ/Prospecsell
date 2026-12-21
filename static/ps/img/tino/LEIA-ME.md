# O Tino

O personagem da ajuda, no canto inferior direito de toda tela da aplicação.
Cabeça de bloco e corpo de funil: as três cores da marca.

O desenho que está no ar fica em `templates/ajuda/_tino.html`, não aqui.
Ele é inline no HTML de propósito: o JS precisa alcançar as partes para animar
(`tn-olho` pisca sozinho, `tn-boca` mexe enquanto ele lê em voz alta), e um
`<img>` não permitiria isso. A cabeça usa `currentColor`, então o mesmo desenho
serve no fundo claro e na barra escura.

## Trocar de versão

As quatro desenhadas em 21/12/2026:

| Arquivo | Como é |
|---|---|
| `tino-gola-amarela.svg` | Cabeça, barra amarela, barra coral. |
| `tino-bone-amarelo.svg` | Faixa amarela no alto da cabeça. |
| `tino-funil-inteiro.svg` | **No ar.** As três barras do logo inteiras embaixo da cabeça. |
| `tino-sem-amarelo.svg` | Só coral e índigo no corpo. |

Para trocar, copie o miolo do SVG escolhido para dentro do `<svg>` de
`templates/ajuda/_tino.html`, trocando `#1a1440` por `currentColor` nas peças da
cabeça, e mantenha as classes `tn-antena`, `tn-ponta`, `tn-olhos`, `tn-olho` e
`tn-boca`: são elas que o `static/ps/js/tino.js` e o `ajuda.css` animam.
