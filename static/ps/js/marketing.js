// Prospecsell — Marketing: marcar todas as caixas de uma lista.
(function () {
  "use strict";

  document.querySelectorAll("[data-marcar-todas]").forEach(function (botao) {
    var nome = botao.getAttribute("data-marcar-todas");
    botao.addEventListener("click", function () {
      var caixas = document.querySelectorAll('input[type="checkbox"][name="' + nome + '"]');
      var falta = Array.prototype.some.call(caixas, function (c) { return !c.checked; });
      caixas.forEach(function (c) { c.checked = falta; });
      botao.textContent = falta ? "Desmarcar todas" : "Marcar todas";
    });
  });
})();
