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
  function falar(texto, forcar) {
    // O botão Ouvir fala mesmo com a voz desligada: ali a pessoa pediu.
    if ((!voz && !forcar) || !falante || !texto) return;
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

  /* ---------- A conversa ---------- */
  var conversa = canto.querySelector("[data-aj-conversa]");
  var formulario = canto.querySelector("[data-aj-form]");
  var campo = canto.querySelector("[data-aj-pergunta]");
  var CHAVE_CONVERSA = "ps-tino-conversa";

  function bolha(classe) {
    var d = document.createElement("div");
    d.className = "aj-fala " + classe;
    conversa.appendChild(d);
    conversa.scrollTop = conversa.scrollHeight;
    return d;
  }
  function paragrafo(pai, texto, classe) {
    var p = document.createElement("p");
    if (classe) p.className = classe;
    p.textContent = texto;
    pai.appendChild(p);
    return p;
  }
  function guardarConversa() {
    try {
      var falas = [];
      conversa.querySelectorAll(".aj-fala[data-guardar]").forEach(function (f) {
        falas.push(f.getAttribute("data-guardar"));
      });
      sessionStorage.setItem(CHAVE_CONVERSA, JSON.stringify(falas.slice(-12)));
    } catch (e) { /* sem espaço: a conversa só não sobrevive à troca de tela */ }
  }

  function mostrarResposta(d) {
    var caixa = bolha("aj-dele");
    caixa.setAttribute("data-guardar", JSON.stringify({ tipo: "dele", dados: d }));
    if (!d.achou) {
      paragrafo(caixa, "Essa eu ainda não sei responder. Já anotei para quem cuida da ajuda.");
      if (d.relacionados && d.relacionados.length) {
        paragrafo(caixa, "Talvez seja um destes:", "aj-menor");
        var lista = document.createElement("ul");
        lista.className = "aj-perto";
        d.relacionados.forEach(function (r) {
          var li = document.createElement("li");
          li.textContent = r.titulo;
          lista.appendChild(li);
        });
        caixa.appendChild(lista);
      }
      conversa.scrollTop = conversa.scrollHeight;
      falar("Essa eu ainda não sei responder.");
      return;
    }

    var titulo = document.createElement("strong");
    titulo.textContent = d.titulo;
    caixa.appendChild(titulo);
    if (d.texto) paragrafo(caixa, d.texto);
    if (d.caminho) paragrafo(caixa, "Fica em " + d.caminho + ".", "aj-menor");
    if (d.passos && d.passos.length) {
      var ol = document.createElement("ol");
      ol.className = "aj-passos";
      d.passos.forEach(function (html) {
        var li = document.createElement("li");
        li.innerHTML = html;     // vem escapado do servidor, só com <strong>
        ol.appendChild(li);
      });
      caixa.appendChild(ol);
    }
    if (!d.certo) paragrafo(caixa, "Se não era isso, escreva de outro jeito.", "aj-menor");

    var pe = document.createElement("div");
    pe.className = "aj-fala-pe";

    // Um botão por coisa a fazer. Com guia, abrir a tela e começar a guiar são
    // a mesma ação: dois botões iguais só fariam a pessoa escolher à toa.
    if (d.guia && d.guia.aqui) {
      var aqui = document.createElement("button");
      aqui.type = "button";
      aqui.className = "ps-botao pequeno";
      aqui.textContent = "Fazer junto comigo";
      aqui.addEventListener("click", function () { comecar(d.guia.id); });
      pe.appendChild(aqui);
    } else if (d.guia && d.guia.url) {
      var la = document.createElement("a");
      la.className = "ps-botao pequeno";
      la.href = d.guia.url;
      la.textContent = "Abrir a tela e fazer junto";
      pe.appendChild(la);
    } else if (d.url) {
      var ir = document.createElement("a");
      ir.className = "ps-botao secundario pequeno";
      ir.href = d.url;
      ir.textContent = "Abrir a tela";
      pe.appendChild(ir);
    }

    if (d.fala) {
      var ouvir = document.createElement("button");
      ouvir.type = "button";
      ouvir.className = "ps-botao secundario pequeno";
      ouvir.textContent = "Ouvir";
      ouvir.addEventListener("click", function () { falar(d.fala, true); });
      pe.appendChild(ouvir);
    }
    if (pe.children.length) caixa.appendChild(pe);
    conversa.scrollTop = conversa.scrollHeight;
    falar(d.fala);
  }

  function perguntar(texto) {
    var minha = bolha("aj-minha");
    minha.setAttribute("data-guardar", JSON.stringify({ tipo: "minha", texto: texto }));
    paragrafo(minha, texto);
    var esperando = bolha("aj-dele aj-pensando");
    paragrafo(esperando, "Deixa eu ver…");

    var dados = new FormData();
    dados.append("pergunta", texto);
    dados.append("rota", rota);
    dados.append("csrfmiddlewaretoken", ficha());
    fetch(canto.getAttribute("data-url-perguntar"),
          { method: "POST", body: dados, headers: { "X-CSRFToken": ficha() } })
      .then(function (r) { return r.json().then(function (d) { return { ok: r.ok, d: d }; }); })
      .then(function (volta) {
        esperando.remove();
        if (!volta.ok) {
          var erro = bolha("aj-dele");
          paragrafo(erro, volta.d.erro || "Não consegui responder agora. Tente de novo.");
          return;
        }
        mostrarResposta(volta.d);
        guardarConversa();
      })
      .catch(function () {
        esperando.remove();
        paragrafo(bolha("aj-dele"), "Não consegui responder agora. Tente de novo.");
      });
  }

  if (formulario) {
    formulario.addEventListener("submit", function (e) {
      e.preventDefault();
      var texto = (campo.value || "").trim();
      if (!texto) return;
      campo.value = "";
      perguntar(texto);
      guardarConversa();
    });
  }
  // A conversa volta depois de trocar de tela.
  (function retomar() {
    var falas = [];
    try { falas = JSON.parse(sessionStorage.getItem(CHAVE_CONVERSA) || "[]"); } catch (e) { return; }
    if (!falas.length) return;
    var calado = voz; voz = false;        // retomar não é motivo para falar de novo
    falas.forEach(function (cru) {
      var f = JSON.parse(cru);
      if (f.tipo === "minha") {
        var m = bolha("aj-minha");
        m.setAttribute("data-guardar", cru);
        paragrafo(m, f.texto);
      } else {
        mostrarResposta(f.dados);
      }
    });
    voz = calado;
  })();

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

    // O alvo existe mas ainda não apareceu: a barra de distribuir, por exemplo,
    // só surge depois de marcar uma linha. Em vez de dizer que não achou, espera.
    var tamanho = alvo.getBoundingClientRect();
    if (tamanho.width === 0 && tamanho.height === 0) {
      espera.hidden = false;
      espera.textContent = "Assim que isso aparecer na tela, eu sigo com você.";
      anel.hidden = true;
      porBalaoNoCanto();
      var olhando = window.setInterval(function () {
        var agora = alvo.getBoundingClientRect();
        if (agora.width > 0 || agora.height > 0) { window.clearInterval(olhando); mostrar(); }
      }, 400);
      solto = function () { window.clearInterval(olhando); };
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
  if (pedido) {
    comecar(pedido);
    // Tira o ?guia= do endereço: recarregar a página mais tarde não deve
    // recomeçar o passo a passo do zero.
    if (window.history && window.history.replaceState) {
      var limpo = new URL(window.location.href);
      limpo.searchParams.delete("guia");
      window.history.replaceState({}, "", limpo.pathname + limpo.search + limpo.hash);
    }
  } else if (guardado && guardado.id) {
    comecar(guardado.id, guardado.passo);
  }
})();
