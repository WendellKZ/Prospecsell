// Prospecsell — arrastar negócios entre as etapas do quadro.
// Sem este script o quadro continua funcionando: o negócio é movido pela página dele.
(function () {
  "use strict";

  var quadro = document.querySelector("[data-quadro]");
  if (!quadro || !window.fetch) return;

  var aviso = document.querySelector("[data-quadro-aviso]");
  var token = quadro.getAttribute("data-csrf");
  var arrastado = null;

  function avisar(texto) {
    if (!aviso) return;
    aviso.textContent = texto;
    aviso.hidden = !texto;
    if (texto) aviso.scrollIntoView({ block: "nearest" });
  }

  quadro.querySelectorAll("[data-negocio]").forEach(function (cartao) {
    if (cartao.getAttribute("draggable") !== "true") return;
    cartao.addEventListener("dragstart", function (e) {
      arrastado = cartao;
      cartao.classList.add("arrastando");
      e.dataTransfer.effectAllowed = "move";
      e.dataTransfer.setData("text/plain", cartao.getAttribute("data-negocio"));
    });
    cartao.addEventListener("dragend", function () {
      cartao.classList.remove("arrastando");
      quadro.querySelectorAll(".alvo").forEach(function (c) { c.classList.remove("alvo"); });
      arrastado = null;
    });
  });

  quadro.querySelectorAll("[data-etapa]").forEach(function (coluna) {
    coluna.addEventListener("dragover", function (e) {
      if (!arrastado) return;
      e.preventDefault();
      e.dataTransfer.dropEffect = "move";
      coluna.classList.add("alvo");
    });
    coluna.addEventListener("dragleave", function (e) {
      if (!coluna.contains(e.relatedTarget)) coluna.classList.remove("alvo");
    });
    coluna.addEventListener("drop", function (e) {
      e.preventDefault();
      coluna.classList.remove("alvo");
      var cartao = arrastado;
      if (!cartao || cartao.closest("[data-etapa]") === coluna) return;

      var corpo = new URLSearchParams();
      corpo.set("etapa", coluna.getAttribute("data-etapa"));
      fetch(cartao.getAttribute("data-mover"), {
        method: "POST",
        credentials: "same-origin",
        headers: {
          "X-CSRFToken": token,
          "X-Requested-With": "fetch",
          "Content-Type": "application/x-www-form-urlencoded",
        },
        body: corpo.toString(),
      })
        .then(function (resposta) {
          return resposta.json().then(function (dados) { return { status: resposta.status, dados: dados }; });
        })
        .then(function (r) {
          if (r.dados && r.dados.ok) {
            window.location.reload(); // refaz as somas e os selos
          } else {
            // O cartão fica onde estava; a tela diz o que falta.
            avisar((cartao.getAttribute("data-titulo") || "O negócio") + ": " + ((r.dados && r.dados.erro) || "não foi possível mover."));
          }
        })
        .catch(function () {
          avisar("Não foi possível mover agora. Confira a conexão e tente de novo.");
        });
    });
  });
})();
