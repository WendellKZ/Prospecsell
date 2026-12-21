// Prospecsell — o Tino: a ajuda do canto e o passo a passo guiado. Sem dependências.
(function () {
  "use strict";

  var canto = document.querySelector("[data-aj-canto]");
  if (!canto) return;

  var painel = canto.querySelector("[data-aj-painel]");
  var botao = canto.querySelector("[data-aj-botao]");
  var balao = document.querySelector("[data-aj-balao]");
  var anel = document.querySelector("[data-aj-anel]");
  var rota = canto.getAttribute("data-rota") || "";
  var guias = null;           // chega sob encomenda, não em toda página
  var buscando = null;

  var CHAVE = "ps-tino-guia";
  var voz = canto.getAttribute("data-voz") === "1";
  var atual = null;   // {guia, passo}
  var solto = null;   // função que desfaz o que o passo pendurou na tela

  function ficha() {
    var campo = canto.querySelector('[name="csrfmiddlewaretoken"]');
    return campo ? campo.value : "";
  }
  function mandar(url, corpo) {
    var dados = new FormData();
    Object.keys(corpo || {}).forEach(function (k) { dados.append(k, corpo[k]); });
    dados.append("csrfmiddlewaretoken", ficha());
    return fetch(url, { method: "POST", body: dados, headers: { "X-CSRFToken": ficha() } });
  }

  /* ---------- A voz ---------- */
  var falante = window.speechSynthesis || null;
  function vozEmPortugues() {
    if (!falante) return null;
    var todas = falante.getVoices() || [];
    return todas.filter(function (v) { return /^pt(-|_)?BR/i.test(v.lang); })[0]
        || todas.filter(function (v) { return /^pt/i.test(v.lang); })[0] || null;
  }
  function calar() {
    if (falante) falante.cancel();
    document.querySelectorAll(".aj-falando").forEach(function (e) { e.classList.remove("aj-falando"); });
  }
  function falar(texto) {
    if (!voz || !falante || !texto) return;
    calar();
    var fala = new SpeechSynthesisUtterance(texto);
    var escolhida = vozEmPortugues();
    if (escolhida) fala.voice = escolhida;
    fala.lang = (escolhida && escolhida.lang) || "pt-BR";
    fala.rate = 1.02;
    var bonecos = balao ? balao.querySelectorAll(".aj-tino") : [];
    fala.onstart = function () { bonecos.forEach(function (b) { b.classList.add("aj-falando"); }); };
    fala.onend = fala.onerror = function () { bonecos.forEach(function (b) { b.classList.remove("aj-falando"); }); };
    try { falante.speak(fala); } catch (e) { /* o navegador não deixou; o texto está na tela */ }
  }
  function trocarVoz() {
    voz = !voz;
    canto.setAttribute("data-voz", voz ? "1" : "0");
    document.querySelectorAll("[data-aj-voz]").forEach(function (b) {
      b.setAttribute("aria-pressed", voz ? "true" : "false");
    });
    mandar(canto.getAttribute("data-url-voz"), { voz: voz ? "1" : "0" });
    if (!voz) calar();
    else if (atual) falar(textoDoPasso());
  }
  document.querySelectorAll("[data-aj-voz]").forEach(function (b) {
    b.addEventListener("click", trocarVoz);
  });

  /* ---------- O painel ---------- */
  function abrirPainel(abrir) {
    painel.hidden = !abrir;
    botao.setAttribute("aria-expanded", abrir ? "true" : "false");
    if (abrir) {
      var primeiro = painel.querySelector("button, a");
      if (primeiro) primeiro.focus();
    }
  }
  botao.addEventListener("click", function () { abrirPainel(painel.hidden); });
  canto.querySelector("[data-aj-fechar]").addEventListener("click", function () {
    abrirPainel(false); botao.focus();
  });
  canto.querySelectorAll("[data-aj-comecar]").forEach(function (b) {
    b.addEventListener("click", function () { comecar(b.getAttribute("data-aj-comecar")); });
  });
  document.addEventListener("click", function (e) {
    if (!painel.hidden && !canto.contains(e.target)) abrirPainel(false);
  });

  /* ---------- O passo a passo ---------- */
  function guardar() {
    if (atual) sessionStorage.setItem(CHAVE, JSON.stringify({ id: atual.guia.id, passo: atual.passo }));
    else sessionStorage.removeItem(CHAVE);
  }
  function passoAtual() { return atual ? atual.guia.passos[atual.passo] : null; }
  function textoDoPasso() {
    var p = passoAtual();
    return p ? p.titulo + ". " + p.texto : "";
  }
  function pegarGuias() {
    if (guias) return Promise.resolve(guias);
    if (!buscando) {
      buscando = fetch(canto.getAttribute("data-url-guias"), { headers: { "Accept": "application/json" } })
        .then(function (r) { return r.json(); })
        .then(function (d) {
          guias = {};
          (d.guias || []).forEach(function (g) { guias[g.id] = g; });
          return guias;
        })
        .catch(function () { guias = {}; return guias; });
    }
    return buscando;
  }

  function comecar(ident, passo) {
    pegarGuias().then(function (todos) { abrirGuia(todos[ident], passo); });
  }
  function abrirGuia(g, passo) {
    if (!g) return;
    atual = { guia: g, passo: passo || 0 };
    abrirPainel(false);
    document.body.classList.add("aj-guiando");
    guardar();
    mostrar();
  }
  function sair(concluido) {
    calar();
    if (solto) { solto(); solto = null; }
    atual = null;
    sessionStorage.removeItem(CHAVE);
    document.body.classList.remove("aj-guiando");
    balao.hidden = true;
    anel.hidden = true;
    if (concluido) botao.focus();
  }
  function andar(quanto) {
    if (!atual) return;
    var destino = atual.passo + quanto;
    if (destino < 0) return;
    if (destino >= atual.guia.passos.length) { concluir(); return; }
    atual.passo = destino;
    guardar();
    mostrar();
  }
  function concluir() {
    var ident = atual.guia.id;
    var url = canto.getAttribute("data-url-concluir").replace("ID", ident);
    mandar(url, {});
    var titulo = atual.guia.titulo;
    sair(true);
    recado("Pronto: " + titulo + ".", "Quando precisar, estou aqui no canto.");
  }
  function recado(titulo, texto) {
    balao.hidden = false;
    balao.querySelector("[data-aj-conta]").textContent = "Tino";
    balao.querySelector("[data-aj-titulo]").textContent = titulo;
    balao.querySelector("[data-aj-texto]").textContent = texto;
    balao.querySelector("[data-aj-espera]").hidden = true;
    balao.querySelector("[data-aj-proximo]").hidden = true;
    balao.querySelector("[data-aj-voltar]").hidden = true;
    var fim = balao.querySelector("[data-aj-sair]");
    fim.textContent = "Fechar";
    porBalaoNoCanto();
    falar(titulo + " " + texto);
  }

  function alvoDoPasso() {
    var p = passoAtual();
    if (!p || !p.alvo) return null;
    var raiz = document.querySelector('[data-tino="' + p.alvo + '"]');
    if (raiz && p.campo) {
      var dentro = raiz.querySelector('[name="' + p.campo + '"]');
      if (dentro) return dentro;
    }
    return raiz;
  }

  function porAnel(alvo) {
    if (!alvo) { anel.hidden = true; return; }
    var r = alvo.getBoundingClientRect();
    if (r.width === 0 && r.height === 0) { anel.hidden = true; return; }
    anel.hidden = false;
    anel.style.left = Math.max(2, r.left - 6) + "px";
    anel.style.top = Math.max(2, r.top - 6) + "px";
    anel.style.width = r.width + 12 + "px";
    anel.style.height = r.height + 12 + "px";
  }
  function porBalao(alvo) {
    var largura = balao.offsetWidth || 360;
    var altura = balao.offsetHeight || 190;
    var folga = 16;
    if (!alvo) { porBalaoNoCanto(); return; }
    var r = alvo.getBoundingClientRect();
    var topo = r.bottom + folga;
    if (topo + altura > window.innerHeight - folga) topo = r.top - altura - folga;
    if (topo < folga) topo = Math.min(window.innerHeight - altura - folga, r.bottom + folga);
    var esquerda = r.left;
    if (esquerda + largura > window.innerWidth - folga) esquerda = window.innerWidth - largura - folga;
    balao.style.left = Math.max(folga, esquerda) + "px";
    balao.style.top = Math.max(folga, topo) + "px";
  }
  function porBalaoNoCanto() {
    var largura = balao.offsetWidth || 360;
    balao.style.left = Math.max(16, window.innerWidth - largura - 24) + "px";
    balao.style.top = Math.max(16, window.innerHeight - (balao.offsetHeight || 190) - 96) + "px";
  }

  function mostrar() {
    if (solto) { solto(); solto = null; }
    var p = passoAtual();
    if (!p) return;
    balao.hidden = false;
    balao.querySelector("[data-aj-conta]").textContent =
      "Passo " + (atual.passo + 1) + " de " + atual.guia.passos.length;
    balao.querySelector("[data-aj-titulo]").textContent = p.titulo;
    balao.querySelector("[data-aj-texto]").textContent = p.texto;
    var proximo = balao.querySelector("[data-aj-proximo]");
    var voltar = balao.querySelector("[data-aj-voltar]");
    var fim = balao.querySelector("[data-aj-sair]");
    proximo.hidden = false;
    fim.textContent = "Sair";
    voltar.hidden = atual.passo === 0;
    proximo.textContent = atual.passo === atual.guia.passos.length - 1 ? "Terminar" : "Próximo";

    var espera = balao.querySelector("[data-aj-espera]");
    var naTela = !p.pagina || p.pagina === rota;
    var alvo = naTela ? alvoDoPasso() : null;

    if (!naTela) {
      espera.hidden = false;
      espera.textContent = "Este passo é em outra tela. Siga o caminho e eu continuo lá.";
      proximo.hidden = true;
      anel.hidden = true;
      porBalaoNoCanto();
      falar(textoDoPasso());
      return;
    }
    if (!alvo) {
      espera.hidden = false;
      espera.textContent = "Não achei esse ponto nesta tela. Dá para seguir mesmo assim.";
      porBalaoNoCanto();
      anel.hidden = true;
      falar(textoDoPasso());
      return;
    }

    espera.hidden = true;
    alvo.scrollIntoView({ block: "center", behavior: "smooth" });
    window.setTimeout(function () { porAnel(alvo); porBalao(alvo); }, 180);

    if (p.acao === "clicar") {
      proximo.hidden = true;
      espera.hidden = false;
      espera.textContent = "Clique onde está marcado. Eu sigo com você.";
      var aoClicar = function () { andar(1); };
      alvo.addEventListener("click", aoClicar, { once: true });
      solto = function () { alvo.removeEventListener("click", aoClicar); };
    } else if (p.acao === "preencher") {
      var campo = alvo;
      if (!("value" in campo)) campo = alvo.querySelector("input, select, textarea") || alvo;
      var conferir = function () { proximo.disabled = !String(campo.value || "").trim(); };
      conferir();
      campo.addEventListener("input", conferir);
      campo.addEventListener("change", conferir);
      solto = function () {
        campo.removeEventListener("input", conferir);
        campo.removeEventListener("change", conferir);
        proximo.disabled = false;
      };
    }
    falar(textoDoPasso());
  }

  balao.querySelector("[data-aj-proximo]").addEventListener("click", function () { andar(1); });
  balao.querySelector("[data-aj-voltar]").addEventListener("click", function () { andar(-1); });
  balao.querySelector("[data-aj-sair]").addEventListener("click", function () { sair(true); });
  document.addEventListener("keydown", function (e) {
    if (e.key === "Escape" && atual) { sair(true); }
  });
  var recolocar = function () {
    if (!atual) return;
    var alvo = alvoDoPasso();
    porAnel(alvo); porBalao(alvo);
  };
  window.addEventListener("resize", recolocar);
  window.addEventListener("scroll", recolocar, { passive: true });

  /* ---------- Começar ou retomar ---------- */
  var pedido = new URLSearchParams(window.location.search).get("guia");
  var guardado = null;
  try { guardado = JSON.parse(sessionStorage.getItem(CHAVE) || "null"); } catch (e) { guardado = null; }
  if (pedido) comecar(pedido);
  else if (guardado && guardado.id) comecar(guardado.id, guardado.passo);
})();
