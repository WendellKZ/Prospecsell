// Prospecsell — Marketing: editor do e-mail em blocos, com a prévia ao lado.
(function () {
  "use strict";

  var form = document.querySelector("form[data-email]");
  var atuais = document.getElementById("ps-blocos-atuais");
  if (!form || !atuais) return;

  var lista = form.querySelector("[data-blocos]");
  var escondido = form.querySelector('input[name="blocos"]');
  var previa = document.querySelector("form[data-previa]");
  var numero = 0;

  var NOMES = { titulo: "Título", texto: "Texto", botao: "Botão", imagem: "Imagem", divisor: "Linha divisória" };
  // tipo -> campos [chave, rótulo, controle, dica]
  var CAMPOS = {
    titulo: [["texto", "Título", "linha", "Ex.: Novidades de março"]],
    texto: [["texto", "Texto", "area", "Escreva o parágrafo. Linhas em branco separam parágrafos."]],
    botao: [["texto", "Texto do botão", "linha", "Ex.: Quero saber mais"], ["url", "Endereço do botão", "endereco", "https://"]],
    imagem: [
      ["src", "Endereço da imagem", "endereco", "https://"],
      ["alt", "Descrição da imagem", "linha", "Lida por quem não vê a imagem"],
      ["url", "Endereço ao clicar (opcional)", "endereco", "https://"]
    ],
    divisor: []
  };

  function botao(texto, rotulo, acao) {
    var b = document.createElement("button");
    b.type = "button";
    b.className = "ps-botao secundario pequeno";
    b.textContent = texto;
    b.setAttribute("aria-label", rotulo);
    b.addEventListener("click", acao);
    return b;
  }

  function incluir(bloco, focar) {
    var tipo = bloco.tipo;
    if (!CAMPOS[tipo]) return;
    numero += 1;
    var caixa = document.createElement("div");
    caixa.className = "ps-bloco-email";
    caixa.setAttribute("data-tipo", tipo);

    var cabeca = document.createElement("div");
    cabeca.className = "ps-bloco-email-cabeca";
    var nome = document.createElement("strong");
    nome.textContent = NOMES[tipo];
    var acoes = document.createElement("div");
    acoes.className = "ps-ordem";
    acoes.appendChild(botao("↑", "Subir o bloco " + NOMES[tipo], function () {
      if (caixa.previousElementSibling) { lista.insertBefore(caixa, caixa.previousElementSibling); mudou(); }
    }));
    acoes.appendChild(botao("↓", "Descer o bloco " + NOMES[tipo], function () {
      if (caixa.nextElementSibling) { lista.insertBefore(caixa.nextElementSibling, caixa); mudou(); }
    }));
    acoes.appendChild(botao("×", "Tirar o bloco " + NOMES[tipo], function () { caixa.remove(); mudou(); }));
    cabeca.appendChild(nome);
    cabeca.appendChild(acoes);
    caixa.appendChild(cabeca);

    var primeiro = null;
    CAMPOS[tipo].forEach(function (campo) {
      var id = "bloco-" + numero + "-" + campo[0];
      var envolve = document.createElement("div");
      envolve.className = "ps-campo";
      var rotulo = document.createElement("label");
      rotulo.htmlFor = id;
      rotulo.textContent = campo[1];
      if (CAMPOS[tipo].length === 1) rotulo.className = "ps-so-leitor"; // o nome do bloco já diz o que é
      var controle;
      if (campo[2] === "area") {
        controle = document.createElement("textarea");
        controle.className = "ps-entrada ps-texto";
        controle.rows = 5;
        controle.maxLength = 5000;
      } else {
        controle = document.createElement("input");
        controle.className = "ps-entrada";
        controle.type = campo[2] === "endereco" ? "url" : "text";
        controle.maxLength = campo[2] === "endereco" ? 500 : 200;
      }
      controle.id = id;
      controle.placeholder = campo[3];
      controle.value = bloco[campo[0]] || "";
      controle.setAttribute("data-campo", campo[0]);
      envolve.appendChild(rotulo);
      envolve.appendChild(controle);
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
    previa.querySelector('[name="assunto"]').value = form.querySelector('[name="assunto"]').value;
    previa.querySelector('[name="pre_cabecalho"]').value = form.querySelector('[name="pre_cabecalho"]').value;
    previa.querySelector('[name="blocos"]').value = escondido.value;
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
  form.addEventListener("submit", function () { escondido.value = JSON.stringify(ler()); });

  JSON.parse(atuais.textContent).forEach(function (bloco) { incluir(bloco, false); });
  escondido.value = JSON.stringify(ler());
  mostrar();
})();
