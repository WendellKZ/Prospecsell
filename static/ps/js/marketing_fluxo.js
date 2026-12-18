// Prospecsell — Marketing: no formulário do fluxo, mostra só o campo que o começo escolhido usa.
(function () {
  "use strict";

  var form = document.querySelector("form[data-fluxo]");
  if (!form) return;
  var gatilho = form.querySelector('[name="gatilho"]');
  var partes = form.querySelectorAll("[data-para]");

  function mostrar() {
    partes.forEach(function (parte) {
      parte.hidden = parte.getAttribute("data-para") !== gatilho.value;
    });
  }

  gatilho.addEventListener("change", mostrar);
  mostrar();
})();
