// Prospecsell — comportamento pequeno das telas. Sem dependências.
(function () {
  "use strict";

  document.documentElement.classList.add("js");

  // Menu da barra lateral em telas estreitas.
  var botao = document.querySelector("[data-menu]");
  var lado = document.querySelector(".ps-lado");
  if (botao && lado) {
    botao.addEventListener("click", function () {
      var aberto = lado.classList.toggle("aberto");
      botao.setAttribute("aria-expanded", aberto ? "true" : "false");
    });
  }

  // Copiar um texto (o link do convite) com um clique.
  document.querySelectorAll("[data-copiar]").forEach(function (b) {
    b.addEventListener("click", function () {
      var alvo = document.getElementById(b.getAttribute("data-copiar"));
      if (!alvo) return;
      var feito = function () {
        var antes = b.textContent;
        b.textContent = "Copiado";
        setTimeout(function () { b.textContent = antes; }, 1800);
      };
      if (navigator.clipboard && window.isSecureContext) {
        navigator.clipboard.writeText(alvo.value).then(feito, function () { alvo.select(); });
      } else {
        alvo.select();
        try { document.execCommand("copy"); feito(); } catch (e) { /* a pessoa copia à mão */ }
      }
    });
  });

  // Ações que pedem confirmação.
  document.querySelectorAll("form[data-confirmar]").forEach(function (f) {
    f.addEventListener("submit", function (e) {
      if (!window.confirm(f.getAttribute("data-confirmar"))) e.preventDefault();
    });
  });

  // Selecionar o conteúdo ao focar um campo só de leitura.
  document.querySelectorAll("input[readonly]").forEach(function (i) {
    i.addEventListener("focus", function () { i.select(); });
  });
})();
