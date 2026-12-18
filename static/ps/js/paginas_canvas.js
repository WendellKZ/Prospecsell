// Prospecsell — Páginas: o editor visual (dentro do quadro, na própria página).
//
// Aqui a página é a do visitante, com três coisas a mais: os textos podem ser escritos no
// lugar, cada bloco tem uma barrinha (mover, duplicar, excluir, ajustes) e um "+" entre os
// blocos inclui um novo. Nada é guardado aqui: cada mudança é contada à tela de fora
// (window.parent.psEstudio, em paginas_estudio.js), que é quem guarda, desfaz e salva.
(function () {
  "use strict";

  if (window.parent === window) return;
  var principal = document.querySelector("main");
  if (!principal) return;

  var pai = null;
  var comecou = false;
  var selecionado = null;
  var barra, mais, menu, linha, pega, vazio;
  var notas = [];   // o que o assistente apontou em cada bloco (vem da tela de fora)
  var dicas;        // o botão da barra que leva às notas do bloco selecionado
  var ponteiro = { x: 0, y: 0, dentro: false };
  var arrasto = null;
  var MAXIMO_DE_ITENS = 12;
  var LARGURAS = ["l-media", "l-pequena", "l-pagina", "l-tela", "l-livre"];
  var POSICOES = ["a-centro", "a-esquerda", "a-direita", "a-livre"];

  function criar(marca, classe, texto) {
    var el = document.createElement(marca);
    if (classe) el.className = classe;
    if (texto !== undefined) el.textContent = texto;
    return el;
  }

  function secoes() { return Array.prototype.slice.call(principal.children).filter(function (s) { return s.hasAttribute("data-n"); }); }
  function secaoDe(el) { while (el && el.parentNode !== principal) el = el.parentNode; return el && el.hasAttribute && el.hasAttribute("data-n") ? el : null; }
  function numero(secao) { return Number(secao.getAttribute("data-n")); }
  function secaoN(n) { return n === null || n === undefined ? null : principal.querySelector(':scope > [data-n="' + n + '"]'); }
  function limitar(v, a, b) { return Math.max(a, Math.min(b, v)); }

  // --- textos ------------------------------------------------------------------------------

  function valorDe(el) {
    var texto = (el.innerText || "").replace(/\u00a0/g, " ").replace(/\r/g, "");
    if (el.hasAttribute("data-uma-linha")) return texto.replace(/\s*\n\s*/g, " ").trim();
    return texto.replace(/\n{3,}/g, "\n\n").replace(/\s+$/, "");
  }

  // Lê a lista inteira (itens ou pares) do jeito que está na tela.
  function lerLista(secao, campo) {
    var valores = [];
    secao.querySelectorAll("[data-item]").forEach(function (item) {
      var partes = item.matches("[data-campo]") ? [item] : Array.prototype.slice.call(item.querySelectorAll('[data-campo="' + campo + '"]'));
      if (!partes.length) return;
      var textos = partes.map(function (p) { return valorDe(p).replace(/\|/g, "/"); });
      valores.push(partes.length > 1 ? textos.join(" | ") : textos[0]);
    });
    return valores;
  }

  function contarTexto(el) {
    var secao = secaoDe(el);
    if (!secao || !pai) return;
    var campo = el.getAttribute("data-campo");
    var valor = el.hasAttribute("data-i") ? lerLista(secao, campo) : valorDe(el);
    // Campo que ficou só com a quebra de linha que o navegador deixa: volta a mostrar o texto-guia.
    if (!valorDe(el) && el.firstChild) el.textContent = "";
    pai.texto(numero(secao), campo, valor);
  }

  function renumerar(lista) {
    Array.prototype.forEach.call(lista.querySelectorAll("[data-item]"), function (item, i) {
      (item.matches("[data-campo]") ? [item] : item.querySelectorAll("[data-campo]")).forEach(function (p) { p.setAttribute("data-i", i); });
    });
  }

  function focar(el, noFim) {
    if (!el) return;
    el.focus();
    var faixa = document.createRange();
    faixa.selectNodeContents(el);
    faixa.collapse(!noFim);
    var selecao = window.getSelection();
    selecao.removeAllRanges();
    selecao.addRange(faixa);
  }

  function primeiroCampo(item) { return item.matches("[data-campo]") ? item : item.querySelector("[data-campo]"); }

  function teclaNoTexto(e) {
    var el = e.target.closest ? e.target.closest("[data-campo]") : null;
    if (!el) return;
    var item = el.closest("[data-item]");
    if (e.key === "Enter" && !e.shiftKey && item) {
      // Enter num item da lista: abre um item novo logo abaixo.
      e.preventDefault();
      var lista = item.parentNode;
      if (lista.querySelectorAll("[data-item]").length >= MAXIMO_DE_ITENS) { pai.dizer("A lista aceita até " + MAXIMO_DE_ITENS + " itens.", "erro"); return; }
      var novo = item.cloneNode(true);
      (novo.matches("[data-campo]") ? [novo] : novo.querySelectorAll("[data-campo]")).forEach(function (p) { p.textContent = ""; });
      lista.insertBefore(novo, item.nextSibling);
      renumerar(lista);
      preparar(novo);
      focar(primeiroCampo(novo));
      contarTexto(el);
    } else if (e.key === "Enter" && el.hasAttribute("data-uma-linha")) {
      e.preventDefault();
      el.blur();
    } else if (e.key === "Backspace" && item) {
      // Apagar um item que já está vazio tira o item da lista.
      var partes = item.matches("[data-campo]") ? [item] : Array.prototype.slice.call(item.querySelectorAll("[data-campo]"));
      var todasVazias = partes.every(function (p) { return !valorDe(p); });
      var lista2 = item.parentNode;
      if (!todasVazias || lista2.querySelectorAll("[data-item]").length <= 1) return;
      e.preventDefault();
      var vizinho = item.previousElementSibling || item.nextElementSibling;
      var secao = secaoDe(item);
      var campo = el.getAttribute("data-campo");
      item.remove();
      renumerar(lista2);
      var destino = vizinho.matches("[data-campo]") ? vizinho : vizinho.querySelectorAll("[data-campo]")[vizinho.querySelectorAll("[data-campo]").length - 1];
      focar(destino, true);
      pai.texto(numero(secao), campo, lerLista(secao, campo));
    }
  }

  // Deixa prontos os textos de um trecho da página (a página inteira, ou um item novo).
  function preparar(trecho) {
    var textos = Array.prototype.slice.call(trecho.querySelectorAll("[data-campo]"));
    if (trecho.matches && trecho.matches("[data-campo]")) textos.push(trecho);
    textos.forEach(function (el) {
      el.setAttribute("contenteditable", "plaintext-only");
      if (el.contentEditable !== "plaintext-only") el.setAttribute("contenteditable", "true"); // navegador antigo
      el.setAttribute("role", "textbox");
      el.setAttribute("aria-label", el.getAttribute("data-vazio") || "Texto");
      if (!el.hasAttribute("data-uma-linha")) el.setAttribute("aria-multiline", "true");
      el.spellcheck = true;
    });
    trecho.querySelectorAll("img").forEach(function (img) { img.draggable = false; });
  }

  principal.addEventListener("input", function (e) {
    var el = e.target.closest ? e.target.closest("[data-campo]") : null;
    if (el) contarTexto(el);
  });
  principal.addEventListener("keydown", teclaNoTexto);
  // Colar: só o texto, sem a formatação de onde veio (para os navegadores sem "plaintext-only").
  principal.addEventListener("paste", function (e) {
    var el = e.target.closest ? e.target.closest("[data-campo]") : null;
    if (!el || el.contentEditable === "plaintext-only") return;
    e.preventDefault();
    var texto = (e.clipboardData || window.clipboardData).getData("text/plain");
    document.execCommand("insertText", false, el.hasAttribute("data-uma-linha") ? texto.replace(/\s*\n\s*/g, " ") : texto);
  });

  // --- seleção e barra do bloco ------------------------------------------------------------

  function selecionar(n, rolar) {
    if (!comecou) return;
    selecionado = n === null || n === undefined || !secaoN(n) ? null : Number(n);
    secoes().forEach(function (s) { s.classList.toggle("pc-sel", numero(s) === selecionado); });
    acertarDicas();
    var secao = secaoN(selecionado);
    if (secao && rolar) secao.scrollIntoView({ block: "center", behavior: "smooth" });
  }

  function botao(texto, rotulo, acao, classe) {
    var b = criar("button", "pc-botao" + (classe ? " " + classe : ""), texto);
    b.type = "button";
    b.title = rotulo;
    b.setAttribute("aria-label", rotulo);
    if (acao) b.addEventListener("click", function (e) { e.stopPropagation(); acao(e); });
    return b;
  }

  function montarEnfeites() {
    barra = criar("div", "pc-barra");
    barra.setAttribute("role", "toolbar");
    barra.setAttribute("aria-label", "Ações do bloco");
    barra.hidden = true;
    var alca = botao("⠿ Mover", "Arraste para mudar o bloco de lugar", null, "pc-mover");
    alca.addEventListener("pointerdown", comecarAMover);
    alca.addEventListener("pointermove", arrastando);
    alca.addEventListener("pointerup", soltarBloco);
    alca.addEventListener("pointercancel", cancelarArrasto);
    barra.appendChild(alca);
    barra.appendChild(botao("↑", "Subir o bloco", function () { pai.mover(selecionado, selecionado - 1); }));
    barra.appendChild(botao("↓", "Descer o bloco", function () { pai.mover(selecionado, selecionado + 2); }));
    barra.appendChild(botao("Duplicar", "Duplicar o bloco", function () { pai.duplicar(selecionado); }));
    barra.appendChild(botao("Ajustes", "Abrir os ajustes do bloco, ao lado", function () { pai.abrirAjustes(selecionado); }));
    dicas = botao("", "Ver o que o assistente apontou neste bloco", function () { pai.abrirAssistente(selecionado); }, "pc-dicas");
    dicas.hidden = true;
    barra.insertBefore(dicas, barra.firstChild);
    barra.appendChild(botao("Excluir", "Excluir o bloco", function () { pai.excluir(selecionado); }, "pc-perigo"));

    mais = botao("+", "Incluir um bloco aqui", function () { abrirMenu(Number(mais.getAttribute("data-posicao")), mais); }, "pc-mais");
    mais.hidden = true;

    linha = criar("div", "pc-linha");
    linha.hidden = true;

    menu = criar("div", "pc-menu");
    menu.setAttribute("role", "menu");
    menu.hidden = true;

    // A moldura da imagem do bloco Imagem: os quatro cantos mudam o tamanho; o meio move para os lados.
    pega = criar("div", "pc-pega");
    pega.hidden = true;
    pega.title = "Arraste para os lados para mover. Puxe um canto para mudar o tamanho.";
    ["nw", "ne", "sw", "se"].forEach(function (canto) {
      var a = criar("span", "pc-alca " + canto);
      a.setAttribute("data-alca", canto);
      pega.appendChild(a);
    });
    pega.appendChild(criar("span", "pc-medida"));
    pega.addEventListener("pointerdown", comecarNaImagem);
    pega.addEventListener("pointermove", arrastando);
    pega.addEventListener("pointerup", soltarImagem);
    pega.addEventListener("pointercancel", cancelarArrasto);
    pega.addEventListener("dblclick", function () { pai.abrirAjustes(selecionado); });

    vazio = criar("div", "pc-vazio");
    vazio.appendChild(criar("p", "", "A página está em branco."));
    vazio.appendChild(botao("+ Incluir o primeiro bloco", "Incluir o primeiro bloco", function (e) { abrirMenu(0, e.currentTarget); }, "pc-grande"));

    var fim = criar("div", "pc-fim");
    fim.appendChild(botao("+ Incluir bloco", "Incluir um bloco no fim da página", function (e) { abrirMenu(secoes().length, e.currentTarget); }, "pc-grande"));

    var camada = criar("div", "pc-camada");
    [barra, mais, linha, pega, menu].forEach(function (el) { camada.appendChild(el); });
    document.body.appendChild(camada);
    principal.parentNode.insertBefore(vazio, principal.nextSibling);
    vazio.parentNode.insertBefore(fim, vazio.nextSibling);
  }

  function abrirMenu(posicao, ancora) {
    menu.textContent = "";
    menu.appendChild(criar("p", "pc-menu-titulo", "Incluir bloco"));
    pai.tipos().forEach(function (t) {
      var item = criar("button", "pc-menu-item");
      item.type = "button";
      item.setAttribute("role", "menuitem");
      item.appendChild(criar("strong", "", t.nome));
      item.appendChild(criar("span", "", t.descricao));
      item.addEventListener("click", function () { fecharMenu(); pai.inserir(t.tipo, posicao); });
      menu.appendChild(item);
    });
    menu.hidden = false;
    var r = ancora.getBoundingClientRect();
    var largura = Math.min(520, document.documentElement.clientWidth - 16);
    menu.style.width = largura + "px";
    menu.style.left = limitar(r.left + r.width / 2 - largura / 2, 8, document.documentElement.clientWidth - largura - 8) + window.scrollX + "px";
    var altura = menu.offsetHeight;
    var abaixo = r.bottom + 8 + altura <= window.innerHeight;
    menu.style.top = (abaixo ? r.bottom + 8 : Math.max(8, r.top - 8 - altura)) + window.scrollY + "px";
    menu.querySelector("button").focus();
  }

  function fecharMenu() { menu.hidden = true; }

  // Põe a barra, o "+" e a moldura da imagem no lugar. Roda a cada quadro: é barato e dispensa
  // ouvir rolagem, mudança de tamanho e carregamento de imagem um por um.
  function acertar() {
    var secao = secaoN(selecionado);
    var lista = secoes();
    vazio.hidden = lista.length > 0;
    barra.hidden = !secao || !!arrasto && arrasto.modo === "bloco";
    if (secao && !barra.hidden) {
      var r = secao.getBoundingClientRect();
      var topo = limitar(r.top + 8, 8, Math.max(8, r.bottom - barra.offsetHeight - 8));
      barra.style.top = topo + window.scrollY + "px";
      barra.style.left = Math.max(8, r.right - barra.offsetWidth - 8) + window.scrollX + "px";
    }
    // Moldura da imagem: só no bloco Imagem selecionado e com imagem.
    var alvo = secao && secao.classList.contains("pg-figura") ? secao.querySelector(".pg-largura > *:not(.pg-sem-imagem)") : null;
    pega.hidden = !alvo;
    if (alvo) {
      var q = alvo.getBoundingClientRect();
      pega.style.top = q.top + window.scrollY + "px";
      pega.style.left = q.left + window.scrollX + "px";
      pega.style.width = q.width + "px";
      pega.style.height = q.height + "px";
    }
    // O "+" aparece na divisa de blocos mais perto do ponteiro.
    var mostra = false;
    if (ponteiro.dentro && !arrasto && menu.hidden && lista.length) {
      var melhor = null;
      for (var i = 0; i <= lista.length; i += 1) {
        var y = i < lista.length ? lista[i].getBoundingClientRect().top : lista[lista.length - 1].getBoundingClientRect().bottom;
        var distancia = Math.abs(y - ponteiro.y);
        if (distancia <= 28 && (!melhor || distancia < melhor.distancia)) melhor = { posicao: i, y: y, distancia: distancia };
      }
      if (melhor) {
        mostra = true;
        mais.setAttribute("data-posicao", melhor.posicao);
        mais.style.top = melhor.y - 16 + window.scrollY + "px";
        mais.style.left = document.documentElement.clientWidth / 2 - 16 + window.scrollX + "px";
      }
    }
    mais.hidden = !mostra;
    if (arrasto && arrasto.andou && arrasto.modo === "bloco") rolarNaBorda();
    requestAnimationFrame(acertar);
  }

  // --- arrastar o bloco para outro lugar ----------------------------------------------------

  function comecarAMover(e) {
    if (e.button !== undefined && e.button !== 0) return;
    e.preventDefault();
    arrasto = { modo: "bloco", n: selecionado, x: e.clientX, y: e.clientY, andou: false, destino: null, quem: e.currentTarget };
    e.currentTarget.setPointerCapture(e.pointerId);
  }

  function divisaMaisPerto(y) {
    var lista = secoes();
    var melhor = null;
    for (var i = 0; i <= lista.length; i += 1) {
      var borda = i < lista.length ? lista[i].getBoundingClientRect().top : lista[lista.length - 1].getBoundingClientRect().bottom;
      if (!melhor || Math.abs(borda - y) < Math.abs(melhor.y - y)) melhor = { posicao: i, y: borda };
    }
    return melhor;
  }

  function mostrarLinha(divisa, texto) {
    linha.hidden = !divisa;
    if (!divisa) return;
    linha.setAttribute("data-texto", texto);
    linha.style.top = limitar(divisa.y - 3, 0, window.innerHeight - 6) + window.scrollY + "px";
  }

  function arrastando(e) {
    if (!arrasto) return;
    arrasto.px = e.clientX;
    arrasto.py = e.clientY;
    var dx = e.clientX - arrasto.x, dy = e.clientY - arrasto.y;
    if (!arrasto.andou) {
      if (Math.abs(dx) < 4 && Math.abs(dy) < 4) return;
      arrasto.andou = true;
      if (arrasto.modo === "bloco") secaoN(arrasto.n).classList.add("pc-indo");
      else arrasto.medida = medir(arrasto.secao, arrasto.alvo, arrasto.modo === "tamanho");
    }
    if (arrasto.modo === "bloco") {
      var divisa = divisaMaisPerto(e.clientY);
      // Soltar encostado no próprio lugar não muda nada.
      arrasto.destino = divisa.posicao === arrasto.n || divisa.posicao === arrasto.n + 1 ? null : divisa;
      mostrarLinha(arrasto.destino, "O bloco vem para cá");
      return;
    }
    var m = arrasto.medida, W = m.W, L = m.L;
    if (arrasto.modo === "tamanho") {
      if (arrasto.canto === "ne" || arrasto.canto === "se") {
        W = limitar(m.W + dx, m.C * 0.1, m.C - m.L); // puxando pela direita, a beira esquerda fica
      } else {
        W = limitar(m.W - dx, m.C * 0.1, m.L + m.W); // pela esquerda, fica a direita
        L = m.L + m.W - W;
      }
    } else {
      L = m.L + dx;
    }
    arrasto.resultado = aplicar(arrasto.secao, m, W, L);
    pega.querySelector(".pc-medida").textContent = arrasto.modo === "tamanho" ? arrasto.resultado.w + "%" : "";
  }

  function rolarNaBorda() {
    var passo = arrasto.py < 56 ? -16 : (arrasto.py > window.innerHeight - 56 ? 16 : 0);
    if (!passo) return;
    window.scrollBy(0, passo);
    var divisa = divisaMaisPerto(arrasto.py);
    arrasto.destino = divisa.posicao === arrasto.n || divisa.posicao === arrasto.n + 1 ? null : divisa;
    mostrarLinha(arrasto.destino, "O bloco vem para cá");
  }

  function encerrar(e) {
    var feito = arrasto;
    arrasto = null;
    linha.hidden = true;
    pega.querySelector(".pc-medida").textContent = "";
    try { feito.quem.releasePointerCapture(e.pointerId); } catch (erro) { /* já solto */ }
    var indo = principal.querySelector(".pc-indo");
    if (indo) indo.classList.remove("pc-indo");
    return feito;
  }

  function soltarBloco(e) {
    if (!arrasto) return;
    var feito = encerrar(e);
    if (feito.andou && feito.destino) pai.mover(feito.n, feito.destino.posicao);
  }

  function cancelarArrasto(e) {
    if (!arrasto) return;
    var feito = encerrar(e);
    if (feito.medida) voltar(feito.secao, feito.medida);
  }

  // --- a imagem com o mouse ----------------------------------------------------------------

  function trocarClasse(secao, grupo, nova) {
    grupo.forEach(function (c) { secao.classList.remove(c); });
    secao.classList.add(nova);
  }

  // Mede o conteúdo (o 100%) e onde a imagem está dentro dele. Para medir, a seção passa para
  // o modo livre; "guardado" permite voltar ao que era.
  function medir(secao, alvo, comLargura) {
    var antes = alvo.getBoundingClientRect();
    var medida = {
      guardado: { classe: secao.className, w: secao.style.getPropertyValue("--w"), x: secao.style.getPropertyValue("--x") },
      comLargura: comLargura
    };
    trocarClasse(secao, POSICOES, "a-livre");
    secao.style.setProperty("--x", "0");
    if (comLargura) {
      trocarClasse(secao, LARGURAS, "l-livre");
      secao.style.setProperty("--w", "100");
      var cheio = alvo.getBoundingClientRect();
      medida.C = cheio.width;
      medida.origem = cheio.left;
    } else {
      var zero = alvo.getBoundingClientRect();
      secao.style.setProperty("--x", "100");
      medida.C = antes.width + (alvo.getBoundingClientRect().left - zero.left);
      medida.origem = zero.left;
    }
    medida.W = limitar(antes.width, medida.C * 0.1, medida.C);
    medida.L = limitar(antes.left - medida.origem, 0, medida.C - medida.W);
    return medida;
  }

  function voltar(secao, medida) {
    secao.className = medida.guardado.classe;
    ["w", "x"].forEach(function (nome) {
      if (medida.guardado[nome]) secao.style.setProperty("--" + nome, medida.guardado[nome]);
      else secao.style.removeProperty("--" + nome);
    });
  }

  function aplicar(secao, medida, W, L) {
    var w = 100;
    if (medida.comLargura) {
      w = limitar(Math.round(W / medida.C * 100), 10, 100);
      W = medida.C * w / 100;
      secao.style.setProperty("--w", String(w));
    }
    var sobra = medida.C - W;
    var x = sobra < 1 ? 50 : limitar(Math.round(L / sobra * 100), 0, 100);
    [0, 50, 100].forEach(function (ponto) { if (Math.abs(x - ponto) <= 3) x = ponto; });
    secao.style.setProperty("--x", String(x));
    return { w: w, x: x };
  }

  function comecarNaImagem(e) {
    if (e.button !== undefined && e.button !== 0) return;
    var secao = secaoN(selecionado);
    var alvo = secao && secao.querySelector(".pg-largura > *:not(.pg-sem-imagem)");
    if (!alvo) return;
    e.preventDefault();
    var canto = e.target.getAttribute && e.target.getAttribute("data-alca");
    arrasto = { modo: canto ? "tamanho" : "posicao", canto: canto, n: selecionado, secao: secao, alvo: alvo, x: e.clientX, y: e.clientY, andou: false, quem: pega };
    pega.setPointerCapture(e.pointerId);
  }

  function soltarImagem(e) {
    if (!arrasto) return;
    var feito = encerrar(e);
    if (!feito.andou || !feito.resultado) return;
    var r = feito.resultado, valores = {};
    var nomes = { 0: "esquerda", 50: "centro", 100: "direita" };
    if (feito.medida.comLargura) { valores.largura = "livre"; valores.largura_livre = r.w; }
    if (feito.medida.comLargura && r.w === 100) valores.alinhamento = "centro";
    else if (nomes[r.x]) valores.alinhamento = nomes[r.x];
    else { valores.alinhamento = "livre"; valores.posicao_livre = r.x; }
    pai.ajustar(feito.n, valores);
  }

  // --- cliques, teclado e arquivos soltos ---------------------------------------------------

  principal.addEventListener("click", function (e) {
    // No editor nada navega: link e botão da página só servem para escrever o texto deles.
    if (e.target.closest("a, summary, button")) e.preventDefault();
    var secao = secaoDe(e.target);
    if (!secao) return;
    if (numero(secao) !== selecionado) {
      selecionar(numero(secao));
      pai.selecionar(numero(secao));
    }
    if (e.target.closest("[data-imagem]")) pai.abrirAjustes(numero(secao));
  });
  // Entrar num texto pelo teclado (Tab) também seleciona o bloco dele.
  principal.addEventListener("focusin", function (e) {
    var secao = secaoDe(e.target);
    if (secao && numero(secao) !== selecionado) { selecionar(numero(secao)); pai.selecionar(numero(secao)); }
  });

  document.addEventListener("pointerdown", function (e) {
    if (!menu.hidden && !menu.contains(e.target) && !e.target.closest(".pc-mais, .pc-grande")) fecharMenu();
  });
  document.addEventListener("keydown", function (e) {
    if (e.key === "Escape") {
      if (!menu.hidden) { fecharMenu(); return; }
      if (arrasto) return;
      if (document.activeElement && document.activeElement.blur) document.activeElement.blur();
    }
    if (pai && pai.atalho(e)) return;
    // Com o bloco selecionado e fora de um texto: Delete exclui.
    if ((e.key === "Delete") && selecionado !== null && !(e.target.closest && e.target.closest("[data-campo]"))) {
      e.preventDefault();
      pai.excluir(selecionado);
    }
  });
  document.addEventListener("mousemove", function (e) { ponteiro.x = e.clientX; ponteiro.y = e.clientY; ponteiro.dentro = true; });
  document.addEventListener("mouseleave", function () { ponteiro.dentro = false; });

  function temArquivo(e) { return e.dataTransfer && Array.prototype.indexOf.call(e.dataTransfer.types || [], "Files") >= 0; }

  document.addEventListener("dragover", function (e) {
    if (!temArquivo(e)) return;
    e.preventDefault();
    e.dataTransfer.dropEffect = "copy";
    var sobre = e.target.closest ? e.target.closest("[data-imagem]") : null;
    principal.querySelectorAll(".pc-recebe").forEach(function (el) { if (el !== sobre) el.classList.remove("pc-recebe"); });
    if (sobre) { sobre.classList.add("pc-recebe"); mostrarLinha(null); return; }
    mostrarLinha(secoes().length ? divisaMaisPerto(e.clientY) : null, "A imagem entra aqui");
  });
  document.addEventListener("dragleave", function (e) {
    if (e.relatedTarget) return;
    linha.hidden = true;
    principal.querySelectorAll(".pc-recebe").forEach(function (el) { el.classList.remove("pc-recebe"); });
  });
  document.addEventListener("drop", function (e) {
    if (!temArquivo(e)) return;
    e.preventDefault();
    linha.hidden = true;
    var sobre = e.target.closest ? e.target.closest("[data-imagem]") : null;
    principal.querySelectorAll(".pc-recebe").forEach(function (el) { el.classList.remove("pc-recebe"); });
    if (sobre) pai.soltarArquivos(e.dataTransfer.files, { n: numero(secaoDe(sobre)), campo: sobre.getAttribute("data-imagem") });
    else pai.soltarArquivos(e.dataTransfer.files, { posicao: secoes().length ? divisaMaisPerto(e.clientY).posicao : 0 });
  });
  // Colar uma imagem (Ctrl+V) fora de um texto: entra como bloco, depois do selecionado.
  document.addEventListener("paste", function (e) {
    if (e.target.closest && e.target.closest("[data-campo]")) return;
    var arquivos = e.clipboardData && e.clipboardData.files;
    if (!arquivos || !arquivos.length) return;
    e.preventDefault();
    pai.soltarArquivos(arquivos, { posicao: selecionado === null ? secoes().length : selecionado + 1 });
  });

  // --- o que o assistente apontou -----------------------------------------------------------

  function camposDe(secao, nota) {
    if (!nota.campo) return [];
    var seletor = '[data-campo="' + nota.campo + '"]' + (nota.i === null || nota.i === undefined ? "" : '[data-i="' + nota.i + '"]');
    var achados = Array.prototype.slice.call(secao.querySelectorAll(seletor));
    // Nota da lista inteira (sem "i"): não sublinha item nenhum.
    if ((nota.i === null || nota.i === undefined) && achados.length && achados[0].hasAttribute("data-i")) return [];
    return achados;
  }

  // Sublinha na página os campos que o assistente apontou e conta as notas de cada bloco.
  function marcar(novas) {
    notas = novas || [];
    principal.querySelectorAll("[data-nota]").forEach(function (el) { el.removeAttribute("data-nota"); el.removeAttribute("title"); });
    secoes().forEach(function (secao) {
      var doBloco = notas[numero(secao)] || [];
      if (!doBloco.length) { secao.removeAttribute("data-avisos"); return; }
      secao.setAttribute("data-avisos", doBloco.length === 1 ? "1 nota do assistente" : doBloco.length + " notas do assistente");
      doBloco.forEach(function (nota) {
        camposDe(secao, nota).forEach(function (el) {
          if (el.hasAttribute("data-nota")) return;
          el.setAttribute("data-nota", nota.nivel);
          el.title = nota.titulo + ": " + nota.texto;
        });
      });
    });
    acertarDicas();
  }

  function acertarDicas() {
    if (!dicas) return;
    var quantas = selecionado === null ? 0 : (notas[selecionado] || []).length;
    dicas.hidden = !quantas;
    dicas.textContent = quantas === 1 ? "1 nota" : quantas + " notas";
  }

  // Leva o cursor ao campo de que o assistente está falando.
  function focarCampo(n, campo, i) {
    var secao = secaoN(n);
    if (!secao) return;
    var alvo = camposDe(secao, { campo: campo, i: i })[0] || secao.querySelector('[data-campo="' + campo + '"]');
    secao.scrollIntoView({ block: "center", behavior: "smooth" });
    if (alvo) focar(alvo, true);
  }

  // --- a porta para a tela de fora ----------------------------------------------------------

  function trocar(html, opcoes) {
    if (!comecou) return;
    var novo = new DOMParser().parseFromString(html, "text/html");
    var conteudo = novo.querySelector("main");
    if (!conteudo) return;
    var rolagem = window.scrollY;
    var ativo = document.activeElement && document.activeElement.closest ? document.activeElement.closest("[data-campo]") : null;
    var retomar = ativo && secaoDe(ativo) ? { n: numero(secaoDe(ativo)), campo: ativo.getAttribute("data-campo"), i: ativo.getAttribute("data-i"), parte: ativo.getAttribute("data-parte") } : null;
    while (principal.firstChild) principal.removeChild(principal.firstChild);
    Array.prototype.slice.call(conteudo.children).forEach(function (filho) { principal.appendChild(document.importNode(filho, true)); });
    var cores = novo.querySelector("link[data-cores]"), atuais = document.querySelector("link[data-cores]");
    if (cores && atuais && atuais.getAttribute("href") !== cores.getAttribute("href")) atuais.setAttribute("href", cores.getAttribute("href"));
    preparar(principal);
    marcar(notas);
    window.scrollTo(0, rolagem);
    selecionar(opcoes && opcoes.selecionar !== undefined ? opcoes.selecionar : selecionado, false);
    var secao = secaoN(selecionado);
    if (opcoes && opcoes.focar && secao) {
      secao.scrollIntoView({ block: "center" });
      focar(secao.querySelector("[data-campo]"));
      var primeiro = secao.querySelector("[data-campo]");
      if (primeiro) { var s = window.getSelection(); s.removeAllRanges(); var f = document.createRange(); f.selectNodeContents(primeiro); s.addRange(f); }
    } else if (retomar) {
      // Quem estava escrevendo continua no mesmo campo depois da troca.
      var seletor = '[data-campo="' + retomar.campo + '"]' + (retomar.i !== null ? '[data-i="' + retomar.i + '"]' : "") + (retomar.parte ? '[data-parte="' + retomar.parte + '"]' : "");
      var onde = secaoN(retomar.n);
      focar(onde && onde.querySelector(seletor), true);
    }
  }

  function comecar() {
    if (comecou) return;
    try { pai = window.parent.psEstudio; } catch (erro) { pai = null; }
    if (!pai) return; // a tela de fora ainda não está pronta: ela chama comecar() quando estiver
    comecou = true;
    montarEnfeites();
    preparar(principal);
    requestAnimationFrame(acertar);
    pai.pronto();
  }

  window.psCanvas = { comecar: comecar, trocar: trocar, selecionar: selecionar, marcar: function (novas) { if (comecou) marcar(novas); }, focar: function (n, campo, i) { if (comecou) focarCampo(n, campo, i); } };
  comecar();
})();
