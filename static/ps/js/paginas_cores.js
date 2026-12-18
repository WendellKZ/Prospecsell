// Prospecsell — Páginas: seletor de cor e tom.
// A pessoa escolhe a cor de base e depois o tom (do mais claro ao mais escuro), ou abre
// "Outra cor" para qualquer cor. As amostras são pintadas por aqui: a página não tem estilo embutido.
(function () {
  "use strict";

  var TONS = [92, 84, 74, 64, 54, 45, 37, 29, 21, 13]; // luminosidade de cada tom, em %
  var HEX = /^#?([0-9a-f]{6})$/i;

  function normal(valor) {
    var achado = HEX.exec((valor || "").trim());
    return achado ? "#" + achado[1].toLowerCase() : null;
  }
  function rgb(cor) { return [1, 3, 5].map(function (i) { return parseInt(cor.substr(i, 2), 16); }); }
  function hsl(cor) {
    var c = rgb(cor).map(function (v) { return v / 255; });
    var max = Math.max.apply(null, c), min = Math.min.apply(null, c), d = max - min;
    var l = (max + min) / 2, s = d === 0 ? 0 : d / (1 - Math.abs(2 * l - 1)), h = 0;
    if (d !== 0) {
      if (max === c[0]) h = ((c[1] - c[2]) / d) % 6;
      else if (max === c[1]) h = (c[2] - c[0]) / d + 2;
      else h = (c[0] - c[1]) / d + 4;
    }
    return [(h * 60 + 360) % 360, s, l];
  }
  function deHsl(h, s, l) {
    var c = (1 - Math.abs(2 * l - 1)) * s, x = c * (1 - Math.abs((h / 60) % 2 - 1)), m = l - c / 2;
    var p = h < 60 ? [c, x, 0] : h < 120 ? [x, c, 0] : h < 180 ? [0, c, x] : h < 240 ? [0, x, c] : h < 300 ? [x, 0, c] : [c, 0, x];
    return "#" + p.map(function (v) {
      var n = Math.round((v + m) * 255).toString(16);
      return n.length === 1 ? "0" + n : n;
    }).join("");
  }
  function luminancia(cor) {
    var c = rgb(cor).map(function (v) { v /= 255; return v <= 0.03928 ? v / 12.92 : Math.pow((v + 0.055) / 1.055, 2.4); });
    return 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2];
  }
  function contraste(a, b) {
    var la = luminancia(a), lb = luminancia(b);
    return (Math.max(la, lb) + 0.05) / (Math.min(la, lb) + 0.05);
  }

  document.querySelectorAll("[data-seletor-cor]").forEach(function (caixa) {
    var campo = caixa.querySelector("input[data-cor]");
    var livre = caixa.querySelector("[data-cor-livre]");
    var amostra = caixa.querySelector("[data-cor-amostra]");
    var leitura = caixa.querySelector("[data-cor-leitura]");
    var faixa = caixa.querySelector("[data-cor-tons]");
    var bases = caixa.querySelectorAll("[data-cor-base]");
    if (!campo || !faixa) return;

    bases.forEach(function (b) { b.style.backgroundColor = b.getAttribute("data-cor-base"); });

    function marcar(cor) {
      caixa.querySelectorAll(".ps-cor-botao").forEach(function (b) {
        var dele = b.getAttribute("data-cor-base") || b.getAttribute("data-cor-tom");
        b.setAttribute("aria-pressed", dele === cor ? "true" : "false");
      });
    }

    function mostrar(cor) {
      // A mesma regra do servidor (paginas/cores.py): branco se der 4,5; senão escuro; senão o melhor.
      var branco = contraste(cor, "#ffffff"), tinta = contraste(cor, "#1c1a2b"), preto = contraste(cor, "#000000");
      var texto = branco >= 4.5 ? "#ffffff" : tinta >= 4.5 ? "#1c1a2b" : branco >= preto ? "#ffffff" : "#000000";
      amostra.style.backgroundColor = cor;
      amostra.style.color = texto;
      if (livre) livre.value = cor;
      leitura.textContent = "Por cima desta cor o texto fica " + (texto === "#ffffff" ? "branco" : "escuro") +
        " (contraste " + contraste(cor, texto).toFixed(1).replace(".", ",") + " para 1).";
      marcar(cor);
    }

    // A faixa de tons da mesma cor: clicar num tom não refaz a faixa, para dar para comparar.
    function tons(cor) {
      var base = hsl(cor);
      faixa.textContent = "";
      TONS.forEach(function (l, n) {
        var tom = deHsl(base[0], base[1], l / 100);
        var b = document.createElement("button");
        b.type = "button";
        b.className = "ps-cor-botao";
        b.setAttribute("data-cor-tom", tom);
        b.setAttribute("aria-label", "Tom " + (n + 1) + " de " + TONS.length);
        b.setAttribute("aria-pressed", "false");
        b.style.backgroundColor = tom;
        b.addEventListener("click", function () { escolher(tom, false); });
        faixa.appendChild(b);
      });
    }

    function escolher(cor, refazer) {
      campo.value = cor;
      if (refazer) tons(cor);
      mostrar(cor);
      campo.dispatchEvent(new Event("input", { bubbles: true })); // avisa a prévia do editor
    }

    bases.forEach(function (b) {
      b.addEventListener("click", function () { escolher(b.getAttribute("data-cor-base"), true); });
    });
    if (livre) livre.addEventListener("input", function () { escolher(livre.value, true); });
    campo.addEventListener("input", function (evento) {
      if (!evento.isTrusted) return; // já tratado em escolher()
      var cor = normal(campo.value);
      if (cor) { tons(cor); mostrar(cor); }
    });
    campo.addEventListener("blur", function () {
      var cor = normal(campo.value);
      if (cor) campo.value = cor;
    });

    var inicial = normal(campo.value) || "#1e1548";
    campo.value = inicial;
    tons(inicial);
    mostrar(inicial);
  });
})();
