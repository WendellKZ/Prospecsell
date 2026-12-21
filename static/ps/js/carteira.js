// Prospecsell — distribuir empresas entre os vendedores. Sem dependências.
(function () {
  "use strict";

  var form = document.querySelector("[data-carteira]");
  if (!form) return;

  var barra = form.querySelector("[data-carteira-barra]");
  var quantas = form.querySelector("[data-carteira-quantas]");
  var previa = form.querySelector("[data-carteira-previa]");
  var enviar = form.querySelector("[data-carteira-enviar]");
  var limpar = form.querySelector("[data-carteira-limpar]");

  function marcadas(seletor) {
    return Array.prototype.filter.call(form.querySelectorAll(seletor), function (c) { return c.checked; });
  }

  // Quem fica com quanto, antes de clicar: a divisão é a mesma do servidor.
  function contarPrevia(total, pessoas) {
    if (!total || !pessoas.length) return "";
    var base = Math.floor(total / pessoas.length);
    var sobra = total % pessoas.length;
    var partes = pessoas.map(function (p, i) {
      var nome = p.parentNode.querySelector("span").textContent;
      return nome + ": " + (base + (i < sobra ? 1 : 0));
    });
    return "Fica assim — " + partes.join(", ") + ".";
  }

  function conferir() {
    var itens = marcadas("[data-carteira-item]");
    var pessoas = marcadas("[data-carteira-pessoa]");
    barra.hidden = itens.length === 0;
    quantas.textContent = itens.length;
    enviar.disabled = pessoas.length === 0;
    previa.textContent = pessoas.length
      ? contarPrevia(itens.length, pessoas)
      : "Escolha quem vai atender.";
  }

  // O marcar todas do cabeçalho: aqui mesmo, porque mexer no .checked por código
  // não dispara change e a barra ficaria sem saber que a lista mudou.
  var todas = form.querySelector("[data-marcar-todas]");
  if (todas) {
    todas.addEventListener("click", function () {
      var caixas = form.querySelectorAll("[data-carteira-item]");
      var falta = Array.prototype.some.call(caixas, function (c) { return !c.checked; });
      caixas.forEach(function (c) { c.checked = falta; });
      todas.textContent = falta ? "Desmarcar todas" : "Marcar todas";
      conferir();
    });
  }

  form.addEventListener("change", function (e) {
    if (e.target.matches("[data-carteira-item], [data-carteira-pessoa]")) conferir();
  });
  if (limpar) {
    limpar.addEventListener("click", function () {
      marcadas("[data-carteira-item]").forEach(function (c) { c.checked = false; });
      if (todas) todas.textContent = "Marcar todas";
      conferir();
    });
  }
  // Tirar o responsável mexe na carteira de alguém: vale confirmar.
  form.querySelectorAll("[data-confirmar-lote]").forEach(function (b) {
    b.addEventListener("click", function (e) {
      if (!window.confirm(b.getAttribute("data-confirmar-lote"))) e.preventDefault();
    });
  });
  conferir();
})();
