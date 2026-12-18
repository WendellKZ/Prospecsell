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

  // Envia um arquivo para a biblioteca e põe a imagem nova em todas as listas da tela.
  function enviarImagem(arquivo) {
    var dados = new FormData();
    dados.append("imagem", arquivo);
    return fetch(form.getAttribute("data-enviar-imagem"), {
      method: "POST",
      body: dados,
      credentials: "same-origin",
      headers: { "X-CSRFToken": form.querySelector('[name="csrfmiddlewaretoken"]').value, "X-Requested-With": "fetch" }
    }).then(function (r) {
      return r.json().then(function (j) { return { ok: r.ok, corpo: j }; }, function () {
        throw new Error("Não foi possível enviar a imagem.");
      });
    }).then(function (r) {
      if (!r.ok) throw new Error(r.corpo.erro || "Não foi possível enviar a imagem.");
      IMAGENS.unshift({ url: r.corpo.url, nome: r.corpo.nome });
      document.querySelectorAll("select[data-imagem]").forEach(function (s) { s.appendChild(opcao(r.corpo.url, r.corpo.nome)); });
      var logo = form.querySelector('select[name="logo"]');
      if (logo) logo.appendChild(opcao(String(r.corpo.id), r.corpo.nome));
      return r.corpo;
    });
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
      aviso.className = "ps-ajuda";
      aviso.textContent = "Enviando...";
      enviarImagem(arquivo.files[0]).then(function (nova) {
        escolha.value = nova.url;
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
    var grupo = null;
    // campo: [chave, rótulo, controle, dica, tamanho máximo, opções (só nas escolhas)]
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
      } else if (campo[2] === "escolha") {
        // campo[5]: as opções, [[valor, rótulo], ...]. A primeira é a padrão.
        controle = document.createElement("select");
        controle.className = "ps-selecao";
        campo[5].forEach(function (par) { controle.appendChild(opcao(par[0], par[1])); });
        controle.id = id;
        controle.value = bloco[campo[0]] !== undefined ? bloco[campo[0]] : campo[5][0][0];
        if (controle.selectedIndex < 0) controle.selectedIndex = 0;
        controle.setAttribute("data-campo", campo[0]);
        envolve.appendChild(controle);
      } else if (campo[2] === "numero") {
        // campo[5]: [mínimo, máximo, padrão, escolha que o liga]. Só aparece com a escolha em
        // "Personalizado"; é o que o mouse grava na prévia, e também dá para digitar.
        controle = document.createElement("input");
        controle.className = "ps-entrada";
        controle.type = "number";
        controle.min = campo[5][0];
        controle.max = campo[5][1];
        controle.step = 1;
        controle.id = id;
        controle.value = bloco[campo[0]] !== undefined && bloco[campo[0]] !== "" ? bloco[campo[0]] : campo[5][2];
        controle.setAttribute("data-campo", campo[0]);
        envolve.setAttribute("data-so-com", campo[5][3]);
        envolve.appendChild(controle);
      } else {
        if (campo[2] === "linha" || campo[2] === "endereco") {
          controle = document.createElement("input");
          controle.className = "ps-entrada";
          controle.type = campo[2] === "endereco" ? "url" : "text";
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
      // Os ajustes (escolhas) ficam lado a lado, para o bloco não virar uma lista comprida.
      if (campo[2] === "escolha" || campo[2] === "numero") {
        if (!grupo) {
          grupo = document.createElement("div");
          grupo.className = "ps-ajustes";
          caixa.appendChild(grupo);
        }
        grupo.appendChild(envolve);
      } else {
        grupo = null;
        caixa.appendChild(envolve);
      }
      if (!primeiro) primeiro = controle;
    });

    // Os números só aparecem quando a escolha deles está em "Personalizado".
    function mostrarNumeros() {
      caixa.querySelectorAll("[data-so-com]").forEach(function (envolve) {
        var manda = caixa.querySelector('[data-campo="' + envolve.getAttribute("data-so-com") + '"]');
        envolve.hidden = !manda || manda.value !== "livre";
      });
    }
    caixa.addEventListener("change", mostrarNumeros);
    mostrarNumeros();

    lista.appendChild(caixa);
    if (focar && primeiro) primeiro.focus();
    return caixa;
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
  // Várias imagens de uma vez: cada uma vira um bloco Imagem, de ponta a ponta e colado no
  // vizinho, na ordem dos arquivos. É o caminho de quem traz a página pronta em imagens.
  var varias = form.querySelector("[data-varias-imagens]");
  var avisoDasVarias = form.querySelector("[data-varias-aviso]");
  if (varias) {
    varias.addEventListener("change", function () {
      var arquivos = Array.prototype.slice.call(varias.files).sort(function (a, b) {
        return a.name.localeCompare(b.name, "pt-BR", { numeric: true });
      });
      var feitas = 0, falhas = [];
      var antes = lista.querySelector('.ps-bloco-email[data-tipo="formulario"], .ps-bloco-email[data-tipo="chamada"]');

      function proxima() {
        if (!arquivos.length) {
          avisoDasVarias.className = falhas.length ? "ps-erro" : "ps-ajuda";
          avisoDasVarias.textContent = feitas + (feitas === 1 ? " imagem incluída." : " imagens incluídas.") +
            (falhas.length ? " Não entraram: " + falhas.join("; ") + "." : " Descreva cada uma e escolha qual leva ao formulário.");
          varias.value = "";
          mudou();
          return;
        }
        var arquivo = arquivos.shift();
        avisoDasVarias.className = "ps-ajuda";
        avisoDasVarias.textContent = "Enviando " + arquivo.name + "...";
        enviarImagem(arquivo).then(function (nova) {
          var caixa = incluir({ tipo: "imagem", src: nova.url, largura: "tela", cantos: "retos", espaco: "colada" }, false);
          if (antes) lista.insertBefore(caixa, antes);
          feitas += 1;
        }).catch(function (erro) {
          falhas.push(arquivo.name + " (" + (erro.message || "erro") + ")");
        }).then(proxima);
      }
      proxima();
    });
  }

  form.addEventListener("input", mudou);
  form.addEventListener("change", mudou);
  // Pedido de quem mexe na prévia com o mouse (paginas_arrastar.js): mostrar já, sem esperar.
  form.addEventListener("ps:mostrar-ja", function () {
    escondido.value = JSON.stringify(ler());
    clearTimeout(espera);
    mostrar();
  });
  form.addEventListener("submit", function () { escondido.value = JSON.stringify(ler()); });

  JSON.parse(atuais.textContent).forEach(function (bloco) { incluir(bloco, false); });
  escondido.value = JSON.stringify(ler());
  mostrar();
})();
