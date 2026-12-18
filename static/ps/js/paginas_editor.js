// Prospecsell — Páginas: editor da landing page em blocos, com a prévia ao lado.
// Os tipos de bloco e os campos de cada um vêm do servidor (paginas/blocos.py).
(function () {
  "use strict";

  var form = document.querySelector("form[data-pagina]");
  var atuais = document.getElementById("ps-blocos-atuais");
  var tipos = document.getElementById("ps-blocos-tipos");
  if (!form || !atuais || !tipos) return;

  var TIPOS = JSON.parse(tipos.textContent);
  var biblioteca = document.getElementById("ps-imagens");
  var IMAGENS = biblioteca ? JSON.parse(biblioteca.textContent) : []; // [{url, nome}]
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

  // --- campo de imagem: escolhe da biblioteca ou envia uma nova ---------------------------

  function opcao(valor, texto) {
    var o = document.createElement("option");
    o.value = valor;
    o.textContent = texto;
    return o;
  }

  function campoDeImagem(id, chave, atual) {
    var envolve = document.createElement("div");
    envolve.className = "ps-imagem-campo";
    var miniatura = document.createElement("img");
    miniatura.className = "ps-miniatura";
    miniatura.alt = "";
    var lado = document.createElement("div");
    lado.className = "ps-imagem-lado";
    var escolha = document.createElement("select");
    escolha.className = "ps-selecao";
    escolha.id = id;
    escolha.setAttribute("data-campo", chave);
    escolha.setAttribute("data-imagem", "");
    escolha.appendChild(opcao("", "Sem imagem"));
    IMAGENS.forEach(function (i) { escolha.appendChild(opcao(i.url, i.nome)); });
    if (atual && !IMAGENS.some(function (i) { return i.url === atual; })) {
      escolha.appendChild(opcao(atual, "Imagem de outro endereço"));
    }
    escolha.value = atual || "";

    function mostrarMiniatura() {
      miniatura.hidden = !escolha.value;
      if (escolha.value) miniatura.src = escolha.value;
    }
    escolha.addEventListener("change", mostrarMiniatura);
    mostrarMiniatura();

    var enviar = document.createElement("label");
    enviar.className = "ps-imagem-enviar ps-botao secundario pequeno";
    enviar.appendChild(document.createTextNode("Enviar imagem"));
    var arquivo = document.createElement("input");
    arquivo.type = "file";
    arquivo.accept = "image/jpeg,image/png,image/webp";
    arquivo.setAttribute("aria-label", "Enviar uma imagem do computador");
    enviar.appendChild(arquivo);
    var aviso = document.createElement("p");
    aviso.className = "ps-ajuda";
    aviso.setAttribute("role", "status");

    arquivo.addEventListener("change", function () {
      if (!arquivo.files.length) return;
      var dados = new FormData();
      dados.append("imagem", arquivo.files[0]);
      aviso.className = "ps-ajuda";
      aviso.textContent = "Enviando...";
      fetch(form.getAttribute("data-enviar-imagem"), {
        method: "POST",
        body: dados,
        credentials: "same-origin",
        headers: { "X-CSRFToken": form.querySelector('[name="csrfmiddlewaretoken"]').value, "X-Requested-With": "fetch" }
      }).then(function (r) {
        return r.json().then(function (j) { return { ok: r.ok, corpo: j }; });
      }).then(function (r) {
        if (!r.ok) throw new Error(r.corpo.erro || "Não foi possível enviar a imagem.");
        IMAGENS.unshift({ url: r.corpo.url, nome: r.corpo.nome });
        // A imagem nova entra em todos os campos de imagem e na lista do logo.
        document.querySelectorAll("select[data-imagem]").forEach(function (s) { s.appendChild(opcao(r.corpo.url, r.corpo.nome)); });
        var logo = form.querySelector('select[name="logo"]');
        if (logo) logo.appendChild(opcao(String(r.corpo.id), r.corpo.nome));
        escolha.value = r.corpo.url;
        mostrarMiniatura();
        aviso.textContent = "Imagem enviada.";
        mudou();
      }).catch(function (erro) {
        aviso.className = "ps-erro";
        aviso.textContent = erro.message || "Não foi possível enviar a imagem.";
      }).then(function () { arquivo.value = ""; });
    });

    lado.appendChild(escolha);
    lado.appendChild(enviar);
    lado.appendChild(aviso);
    envolve.appendChild(miniatura);
    envolve.appendChild(lado);
    return { envolve: envolve, controle: escolha };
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
      envolve.appendChild(rotulo);
      if (campo[2] === "imagem") {
        var imagem = campoDeImagem(id, campo[0], valorInicial(bloco, campo[0]));
        controle = imagem.controle;
        envolve.appendChild(imagem.envolve);
      } else {
        if (campo[2] === "linha") {
          controle = document.createElement("input");
          controle.className = "ps-entrada";
          controle.type = "text";
        } else {
          controle = document.createElement("textarea");
          controle.className = "ps-entrada ps-texto";
          controle.rows = campo[2] === "area" ? 3 : 4;
        }
        controle.id = id;
        controle.maxLength = campo[4];
        controle.value = valorInicial(bloco, campo[0]);
        controle.setAttribute("data-campo", campo[0]);
        envolve.appendChild(controle);
      }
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
    ["cor", "cor_botao", "logo", "formulario"].forEach(function (nome) {
      previa.querySelector('[name="' + nome + '"]').value = form.querySelector('[name="' + nome + '"]').value;
    });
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
