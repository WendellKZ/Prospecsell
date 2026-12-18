// Prospecsell — Páginas: a prévia ao lado, nas telas do assistente e no editor.
// 1) Os botões "Celular" e "Largura toda" mudam a largura do quadro da prévia.
// 2) A prévia volta ao ponto em que estava a cada atualização, em vez de pular para o topo.
// 3) Nas telas do assistente, o que a pessoa digita é espelhado para a prévia a cada pausa.
(function () {
  "use strict";

  var quadro = document.querySelector("iframe.ps-previa");
  document.querySelectorAll("[data-largura]").forEach(function (b) {
    b.addEventListener("click", function () {
      var celular = b.getAttribute("data-largura") === "celular";
      if (quadro) quadro.classList.toggle("celular", celular);
      document.querySelectorAll("[data-largura]").forEach(function (outro) {
        outro.setAttribute("aria-pressed", outro === b ? "true" : "false");
      });
    });
  });

  var previa = document.querySelector("form[data-previa]");
  if (!previa || !quadro) return;

  // Guarda a rolagem da prévia antes de cada envio e devolve quando a página nova carrega.
  var rolagem = 0;
  var enviar = HTMLFormElement.prototype.submit.bind(previa);
  previa.submit = function () {
    try { rolagem = quadro.contentWindow.scrollY || 0; } catch (erro) { rolagem = 0; }
    enviar();
  };
  quadro.addEventListener("load", function () {
    try { quadro.contentWindow.scrollTo(0, rolagem); } catch (erro) { /* prévia sem acesso: fica no topo */ }
  });

  var origem = document.querySelector("form[data-previa-espelho]");
  if (!origem) return;

  var espera = null;

  function mostrar() {
    previa.querySelectorAll("[data-espelho]").forEach(function (antigo) { antigo.remove(); });
    new FormData(origem).forEach(function (valor, nome) {
      if (nome === "csrfmiddlewaretoken" || typeof valor !== "string") return;
      var campo = document.createElement("input");
      campo.type = "hidden";
      campo.name = nome;
      campo.value = valor;
      campo.setAttribute("data-espelho", "");
      previa.appendChild(campo);
    });
    previa.submit();
  }

  function mudou() {
    clearTimeout(espera);
    espera = setTimeout(mostrar, 500);
  }

  origem.addEventListener("input", mudou);
  origem.addEventListener("change", mudou);
  mostrar();
})();
