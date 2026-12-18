// Prospecsell — Páginas: editor da landing page em blocos, com a prévia ao lado.
// Os tipos de bloco e os campos de cada um vêm do servidor (paginas/blocos.py).
(function () {
  "use strict";

  var form = document.querySelector("form[data-pagina]");
  var atuais = document.getElementById("ps-blocos-atuais");
  var tipos = document.getElementById("ps-blocos-tipos");
  if (!form || !atuais || !tipos) return;

  var TIPOS = JSON.parse(tipos.textContent);
  var lista = form.querySelector("[data-blocos]");
  var escondido = form.querySelector('input[name="blocos"]');
  var previa = document.querySelector("form[data-previa]");
  var quadro = document.querySelector("iframe.ps-previa");
  var numero = 0;

  function botao(texto, rotulo, acao) {
    var b = document.createElement("button");
    b.type = "button";
    b.className = "ps-botao secundario pequeno";
    b.textContent = texto;
    b.setAttribute("aria-label", rotulo);
    b.addEventListener("click", acao);
    return b;
  }

  function valorInicial(bloco, chave) {
    var valor = bloco[chave];
    if (Array.isArray(valor)) return valor.join("\n");
    return valor || "";
  }

  function incluir(bloco, focar) {
    var definicao = TIPOS[bloco.tipo];
    if (!definicao) return;
    numero += 1;
    var caixa = document.createElement("div");
    caixa.className = "ps-bloco-email";
    caixa.setAttribute("data-tipo", bloco.tipo);

    var cabeca = document.createElement("div");
    cabeca.className = "ps-bloco-email-cabeca";
    var nome = document.createElement("strong");
    nome.textContent = definicao.nome;
    var acoes = document.createElement("div");
    acoes.className = "ps-ordem";
    acoes.appendChild(botao("↑", "Subir o bloco " + definicao.nome, function () {
      if (caixa.previousElementSibling) { lista.insertBefore(caixa, caixa.previousElementSibling); mudou(); }
    }));
    acoes.appendChild(botao("↓", "Descer o bloco " + definicao.nome, function () {
      if (caixa.nextElementSibling) { lista.insertBefore(caixa.nextElementSibling, caixa); mudou(); }
    }));
    acoes.appendChild(botao("×", "Tirar o bloco " + definicao.nome, function () { caixa.remove(); mudou(); }));
    cabeca.appendChild(nome);
    cabeca.appendChild(acoes);
    caixa.appendChild(cabeca);

    var primeiro = null;
    // campo: [chave, rótulo, controle, dica, tamanho máximo]
    definicao.campos.forEach(function (campo) {
      var id = "bloco-" + numero + "-" + campo[0];
      var envolve = document.createElement("div");
      envolve.className = "ps-campo";
      var rotulo = document.createElement("label");
      rotulo.htmlFor = id;
      rotulo.textContent = campo[1];
      var controle;
      if (campo[2] === "linha" || campo[2] === "endereco") {
        controle = document.createElement("input");
        controle.className = "ps-entrada";
        controle.type = campo[2] === "endereco" ? "url" : "text";
      } else {
        controle = document.createElement("textarea");
        controle.className = "ps-entrada ps-texto";
        controle.rows = campo[2] === "area" ? 3 : 4;
      }
      controle.id = id;
      controle.maxLength = campo[4];
      controle.value = valorInicial(bloco, campo[0]);
      controle.setAttribute("data-campo", campo[0]);
      envolve.appendChild(rotulo);
      envolve.appendChild(controle);
      if (campo[3]) {
        var dica = document.createElement("p");
        dica.className = "ps-ajuda";
        dica.id = id + "-dica";
        dica.textContent = campo[3];
        controle.setAttribute("aria-describedby", dica.id);
        envolve.appendChild(dica);
      }
      caixa.appendChild(envolve);
      if (!primeiro) primeiro = controle;
    });

    lista.appendChild(caixa);
    if (focar && primeiro) primeiro.focus();
  }

  function ler() {
    return Array.prototype.map.call(lista.querySelectorAll(".ps-bloco-email"), function (caixa) {
      var bloco = { tipo: caixa.getAttribute("data-tipo") };
      caixa.querySelectorAll("[data-campo]").forEach(function (c) { bloco[c.getAttribute("data-campo")] = c.value; });
      return bloco;
    });
  }

  var espera = null;

  function mostrar() {
    if (!previa) return;
    previa.querySelector('[name="blocos"]').value = escondido.value;
    previa.querySelector('[name="tema"]').value = form.querySelector('[name="tema"]').value;
    previa.querySelector('[name="formulario"]').value = form.querySelector('[name="formulario"]').value;
    previa.submit();
  }

  function mudou() {
    escondido.value = JSON.stringify(ler());
    clearTimeout(espera);
    espera = setTimeout(mostrar, 500);
  }

  form.querySelectorAll("[data-novo-bloco]").forEach(function (b) {
    b.addEventListener("click", function () {
      incluir({ tipo: b.getAttribute("data-novo-bloco") }, true);
      mudou();
    });
  });
  form.addEventListener("input", mudou);
  form.addEventListener("change", mudou);
  form.addEventListener("submit", function () { escondido.value = JSON.stringify(ler()); });

  // Prévia na largura do celular ou do computador.
  document.querySelectorAll("[data-largura]").forEach(function (b) {
    b.addEventListener("click", function () {
      var celular = b.getAttribute("data-largura") === "celular";
      if (quadro) quadro.classList.toggle("celular", celular);
      document.querySelectorAll("[data-largura]").forEach(function (outro) {
        outro.setAttribute("aria-pressed", outro === b ? "true" : "false");
      });
    });
  });

  JSON.parse(atuais.textContent).forEach(function (bloco) { incluir(bloco, false); });
  escondido.value = JSON.stringify(ler());
  mostrar();
})();
