// Prospecsell — Páginas: mexer na imagem com o mouse, em cima da prévia do editor.
// Arrastar a imagem muda a posição (para os lados) ou a ordem dos blocos (para cima e para
// baixo); puxar um canto muda o tamanho, mantendo a proporção.
//
// A prévia é um quadro sem script, então o mouse não é ouvido lá dentro. Por isso cada imagem
// ganha uma moldura nesta tela, por cima do quadro, que acompanha a imagem quadro a quadro.
// O resultado vai para os campos do bloco ("Tamanho", "Posição" e os dois números), que são
// o que o servidor grava: quem usa o teclado chega ao mesmo lugar por eles.
(function () {
  "use strict";

  var form = document.querySelector("form[data-pagina]");
  var quadro = document.querySelector("iframe.ps-previa");
  var camada = document.querySelector("[data-previa-camada]");
  if (!form || !quadro || !camada) return;

  var lista = form.querySelector("[data-blocos]");
  var LARGURAS = ["l-media", "l-pequena", "l-pagina", "l-tela", "l-livre"];
  var POSICOES = ["a-centro", "a-esquerda", "a-direita", "a-livre"];
  var MINIMO = 10;  // % do conteúdo: menor que isso a imagem some
  var IMA = 3;      // a posição gruda em 0, 50 e 100 quando chega perto
  var molduras = {}; // número do bloco -> {el, secao, alvo, medida}
  var selecionada = null;
  var arrasto = null;
  var linha = null;

  function documentoDaPrevia() {
    try { return quadro.contentDocument; } catch (erro) { return null; }
  }

  function caixaDoBloco(n) { return lista.querySelectorAll(".ps-bloco-email")[n] || null; }

  function campo(n, chave) {
    var caixa = caixaDoBloco(n);
    return caixa ? caixa.querySelector('[data-campo="' + chave + '"]') : null;
  }

  function limitar(valor, minimo, maximo) { return Math.max(minimo, Math.min(maximo, valor)); }

  function trocarClasse(secao, grupo, nova) {
    grupo.forEach(function (classe) { secao.classList.remove(classe); });
    secao.classList.add(nova);
  }

  // --- molduras ----------------------------------------------------------------------------

  function montar() {
    camada.textContent = "";
    molduras = {};
    linha = document.createElement("div");
    linha.className = "ps-solta";
    linha.hidden = true;
    camada.appendChild(linha);
    var d = documentoDaPrevia();
    if (!d) return;
    d.querySelectorAll(".pg-figura[data-n]").forEach(function (secao) {
      var alvo = secao.querySelector(".pg-largura > *");
      if (!alvo) return;
      var n = Number(secao.getAttribute("data-n"));
      var el = document.createElement("div");
      el.className = "ps-pega";
      el.tabIndex = 0;
      el.setAttribute("role", "group");
      el.setAttribute("aria-label", "Imagem do bloco " + (n + 1) + ". Setas para os lados movem; com Shift, mudam o tamanho.");
      el.title = "Arraste para mover. Puxe um canto para mudar o tamanho.";
      ["nw", "ne", "sw", "se"].forEach(function (canto) {
        var alca = document.createElement("span");
        alca.className = "ps-alca " + canto;
        alca.setAttribute("data-alca", canto);
        el.appendChild(alca);
      });
      var medida = document.createElement("span");
      medida.className = "ps-medida";
      medida.hidden = true;
      el.appendChild(medida);
      var moldura = { n: n, el: el, secao: secao, alvo: alvo, medida: medida };
      el.addEventListener("pointerdown", function (e) { comecar(e, moldura); });
      el.addEventListener("pointermove", mover);
      el.addEventListener("pointerup", soltar);
      el.addEventListener("pointercancel", cancelar);
      el.addEventListener("keydown", function (e) { teclar(e, moldura); });
      el.addEventListener("focus", function () { selecionar(n, false); });
      // A roda do mouse em cima da moldura rola a prévia, como se a moldura não estivesse ali.
      el.addEventListener("wheel", function (e) {
        e.preventDefault();
        quadro.contentWindow.scrollBy(0, e.deltaY);
      }, { passive: false });
      camada.appendChild(el);
      molduras[n] = moldura;
    });
    marcar();
  }

  function marcar() {
    Object.keys(molduras).forEach(function (n) {
      molduras[n].el.classList.toggle("sel", Number(n) === selecionada);
    });
  }

  function selecionar(n, levar) {
    selecionada = n;
    marcar();
    lista.querySelectorAll(".ps-bloco-email.em-foco").forEach(function (c) { c.classList.remove("em-foco"); });
    var caixa = caixaDoBloco(n);
    if (!caixa) return;
    caixa.classList.add("em-foco");
    if (levar) caixa.scrollIntoView({ block: "nearest", behavior: "smooth" });
  }

  // A camada fica exatamente em cima do quadro, e cada moldura em cima da sua imagem.
  function acertar() {
    if (!document.hidden) {
      var estilo = camada.style;
      estilo.left = quadro.offsetLeft + "px";
      estilo.top = quadro.offsetTop + "px";
      estilo.width = quadro.clientWidth + "px";
      estilo.height = quadro.clientHeight + "px";
      Object.keys(molduras).forEach(function (n) {
        var m = molduras[n];
        var r;
        try { r = m.alvo.getBoundingClientRect(); } catch (erro) { return; }
        m.el.hidden = r.width < 2 || r.height < 2;
        m.el.style.transform = "translate(" + Math.round(r.left) + "px," + Math.round(r.top) + "px)";
        m.el.style.width = Math.round(r.width) + "px";
        m.el.style.height = Math.round(r.height) + "px";
      });
      if (arrasto && arrasto.modo === "mover" && arrasto.andou) rolarNaBorda();
    }
    requestAnimationFrame(acertar);
  }

  // --- medidas -----------------------------------------------------------------------------

  // Mede o conteúdo (o 100%) e onde a imagem está dentro dele, em pontos da tela. Para medir,
  // a seção passa para o modo livre; "guardado" permite voltar ao que era.
  function medir(m, comLargura) {
    var s = m.secao;
    var antes = m.alvo.getBoundingClientRect();
    var guardado = { classe: s.className, w: s.style.getPropertyValue("--w"), x: s.style.getPropertyValue("--x") };
    var medida = { guardado: guardado, comLargura: comLargura, W: antes.width };
    trocarClasse(s, POSICOES, "a-livre");
    s.style.setProperty("--x", "0");
    if (comLargura) {
      trocarClasse(s, LARGURAS, "l-livre");
      s.style.setProperty("--w", "100");
      var cheio = m.alvo.getBoundingClientRect();
      medida.C = cheio.width;
      medida.origem = cheio.left;
    } else {
      var zero = m.alvo.getBoundingClientRect();
      s.style.setProperty("--x", "100");
      medida.C = antes.width + (m.alvo.getBoundingClientRect().left - zero.left);
      medida.origem = zero.left;
    }
    medida.W = limitar(medida.W, medida.C * MINIMO / 100, medida.C);
    medida.L = limitar(antes.left - medida.origem, 0, medida.C - medida.W);
    return medida;
  }

  function voltar(m, medida) {
    m.secao.className = medida.guardado.classe;
    ["w", "x"].forEach(function (nome) {
      if (medida.guardado[nome]) m.secao.style.setProperty("--" + nome, medida.guardado[nome]);
      else m.secao.style.removeProperty("--" + nome);
    });
  }

  // Põe a imagem com W de largura e L de distância da esquerda, e devolve em % o que ficou.
  function aplicar(m, medida, W, L) {
    var w = 100;
    if (medida.comLargura) {
      w = limitar(Math.round(W / medida.C * 100), MINIMO, 100);
      W = medida.C * w / 100;
      m.secao.style.setProperty("--w", String(w));
    }
    var sobra = medida.C - W;
    var x = sobra < 1 ? 50 : limitar(Math.round(L / sobra * 100), 0, 100);
    [0, 50, 100].forEach(function (ponto) { if (Math.abs(x - ponto) <= IMA) x = ponto; });
    m.secao.style.setProperty("--x", String(x));
    return { w: w, x: x };
  }

  function definir(n, chave, valor) {
    var controle = campo(n, chave);
    if (!controle || String(controle.value) === String(valor)) return;
    controle.value = valor;
    controle.dispatchEvent(new Event("change", { bubbles: true }));
  }

  // Passa o resultado para os campos do bloco. Posição em 0, 50 ou 100 volta a ser a opção
  // de nome ("À esquerda", "No centro", "À direita"), que é mais fácil de entender depois.
  function gravar(m, medida, resultado) {
    if (medida.comLargura) {
      definir(m.n, "largura_livre", resultado.w);
      definir(m.n, "largura", "livre");
    }
    var nomes = { 0: "esquerda", 50: "centro", 100: "direita" };
    if (nomes[resultado.x] && !(medida.comLargura && resultado.w === 100)) {
      definir(m.n, "alinhamento", nomes[resultado.x]);
    } else {
      definir(m.n, "posicao_livre", resultado.x);
      definir(m.n, "alinhamento", resultado.w === 100 && medida.comLargura ? "centro" : "livre");
    }
  }

  // --- arrastar ----------------------------------------------------------------------------

  function comecar(e, m) {
    if (e.button !== undefined && e.button !== 0) return;
    e.preventDefault();
    m.el.focus({ preventScroll: true });
    selecionar(m.n, false);
    var alca = e.target.getAttribute && e.target.getAttribute("data-alca");
    arrasto = { m: m, modo: alca ? "tamanho" : "mover", canto: alca, x: e.clientX, y: e.clientY, andou: false, medida: null, resultado: null, destino: null, ponteiroY: e.clientY };
    m.el.setPointerCapture(e.pointerId);
  }

  function mover(e) {
    if (!arrasto) return;
    var dx = e.clientX - arrasto.x;
    var dy = e.clientY - arrasto.y;
    arrasto.ponteiroY = e.clientY;
    if (!arrasto.andou) {
      if (Math.abs(dx) < 4 && Math.abs(dy) < 4) return;
      arrasto.andou = true;
      arrasto.medida = medir(arrasto.m, arrasto.modo === "tamanho");
      arrasto.m.el.classList.add("mexendo");
    }
    var medida = arrasto.medida;
    if (arrasto.modo === "tamanho") {
      var W, L;
      if (arrasto.canto === "ne" || arrasto.canto === "se") {
        // Puxando pela direita, a beira esquerda fica onde está.
        W = limitar(medida.W + dx, medida.C * MINIMO / 100, medida.C - medida.L);
        L = medida.L;
      } else {
        // Puxando pela esquerda, quem fica parada é a beira direita.
        W = limitar(medida.W - dx, medida.C * MINIMO / 100, medida.L + medida.W);
        L = medida.L + medida.W - W;
      }
      arrasto.resultado = aplicar(arrasto.m, medida, W, L);
      arrasto.m.medida.hidden = false;
      arrasto.m.medida.textContent = arrasto.resultado.w + "%";
      return;
    }
    arrasto.resultado = aplicar(arrasto.m, medida, medida.W, medida.L + dx);
    procurarDestino();
  }

  // Com o ponteiro fora do próprio bloco, a imagem vai trocar de lugar: acha entre quais
  // blocos ela cai e mostra a linha ali.
  function procurarDestino() {
    var d = documentoDaPrevia();
    arrasto.destino = null;
    linha.hidden = true;
    if (!d) return;
    var topoDoQuadro = quadro.getBoundingClientRect().top + quadro.clientTop;
    var y = arrasto.ponteiroY - topoDoQuadro;
    var propria = arrasto.m.secao.getBoundingClientRect();
    if (y >= propria.top - 12 && y <= propria.bottom + 12) return;
    var secoes = Array.prototype.slice.call(d.querySelectorAll("main > [data-n]"));
    var eu = secoes.indexOf(arrasto.m.secao);
    for (var i = 0; i < secoes.length; i += 1) {
      if (i === eu) continue;
      var r = secoes[i].getBoundingClientRect();
      var primeira = i === 0 || (eu === 0 && i === 1);
      var ultima = i === secoes.length - 1 || (eu === secoes.length - 1 && i === secoes.length - 2);
      if ((y < r.top && !primeira) || (y > r.bottom && !ultima)) continue;
      var antes = y < r.top + r.height / 2;
      // Soltar encostado no próprio lugar não muda nada.
      if ((antes && i === eu + 1) || (!antes && i === eu - 1)) return;
      arrasto.destino = { n: Number(secoes[i].getAttribute("data-n")), antes: antes };
      linha.hidden = false;
      linha.style.top = Math.round(limitar((antes ? r.top : r.bottom) - 2, 0, quadro.clientHeight - 4)) + "px";
      return;
    }
  }

  // Perto da beira de cima ou de baixo, a prévia rola sozinha para dar caminho.
  function rolarNaBorda() {
    var r = quadro.getBoundingClientRect();
    var passo = 0;
    if (arrasto.ponteiroY < r.top + 48) passo = -14;
    else if (arrasto.ponteiroY > r.bottom - 48) passo = 14;
    if (!passo) return;
    quadro.contentWindow.scrollBy(0, passo);
    procurarDestino();
  }

  function encerrar() {
    var feito = arrasto;
    arrasto = null;
    linha.hidden = true;
    feito.m.medida.hidden = true;
    feito.m.el.classList.remove("mexendo");
    return feito;
  }

  function soltar(e) {
    if (!arrasto) return;
    try { arrasto.m.el.releasePointerCapture(e.pointerId); } catch (erro) { /* já solto */ }
    var feito = encerrar();
    if (!feito.andou) {
      selecionar(feito.m.n, true); // só um clique: mostra o bloco desta imagem no editor
      return;
    }
    if (feito.destino) {
      voltar(feito.m, feito.medida);
      var eu = caixaDoBloco(feito.m.n);
      var vizinho = caixaDoBloco(feito.destino.n);
      if (!eu || !vizinho) return;
      lista.insertBefore(eu, feito.destino.antes ? vizinho : vizinho.nextSibling);
      selecionada = Array.prototype.indexOf.call(lista.querySelectorAll(".ps-bloco-email"), eu);
      camada.textContent = ""; // as molduras voltam quando a prévia nova carregar
      molduras = {};
      form.dispatchEvent(new CustomEvent("ps:mostrar-ja"));
      return;
    }
    gravar(feito.m, feito.medida, feito.resultado);
  }

  function cancelar() {
    if (!arrasto) return;
    var feito = encerrar();
    if (feito.andou) voltar(feito.m, feito.medida);
  }

  // Pelo teclado: setas movem 2% por toque; com Shift, mudam a largura sem tirar a imagem
  // do lugar em que está (encostada num lado, no centro ou no ponto escolhido).
  function teclar(e, m) {
    if (e.key === "Escape" && arrasto) { cancelar(); return; }
    if (e.key !== "ArrowLeft" && e.key !== "ArrowRight") return;
    e.preventDefault();
    var passo = e.key === "ArrowRight" ? 2 : -2;
    var medida = medir(m, e.shiftKey);
    var sobra = medida.C - medida.W;
    var W = medida.W;
    var L = medida.L + (e.shiftKey ? 0 : sobra * passo / 100);
    if (e.shiftKey) {
      W = limitar(medida.W + medida.C * passo / 100, medida.C * MINIMO / 100, medida.C);
      L = sobra < 1 ? (medida.C - W) / 2 : medida.L / sobra * (medida.C - W);
    }
    gravar(m, medida, aplicar(m, medida, W, L));
  }

  document.addEventListener("pointerdown", function (e) {
    if (selecionada === null || (e.target.closest && e.target.closest(".ps-pega"))) return;
    selecionada = null;
    marcar();
    lista.querySelectorAll(".ps-bloco-email.em-foco").forEach(function (c) { c.classList.remove("em-foco"); });
  });

  quadro.addEventListener("load", montar);
  montar();
  requestAnimationFrame(acertar);
})();
