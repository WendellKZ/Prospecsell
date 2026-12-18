// Prospecsell — Marketing: monta as regras do segmento e mostra quantos contatos entram,
// antes de salvar.
(function () {
  "use strict";

  var form = document.querySelector("form[data-segmento]");
  var dados = document.getElementById("ps-regras-definicoes");
  var atuais = document.getElementById("ps-regras-atuais");
  if (!form || !dados || !atuais) return;

  var definicoes = JSON.parse(dados.textContent);
  var porChave = {};
  definicoes.forEach(function (d) { porChave[d.chave] = d; });

  var lista = form.querySelector("[data-regras]");
  var escondido = form.querySelector('input[name="regras"]');
  var combinacao = form.querySelector('[name="combinacao"]');
  var total = document.querySelector("[data-contagem-total]");
  var recebem = document.querySelector("[data-contagem-recebem]");
  var numero = 0;

  function campoDoValor(definicao, valor, id) {
    var campo;
    if (definicao.tipo === "opcoes") {
      campo = document.createElement("select");
      campo.className = "ps-selecao";
      if (!definicao.opcoes.length) {
        var vazia = document.createElement("option");
        vazia.value = "";
        vazia.textContent = "Nenhuma etiqueta criada ainda";
        campo.appendChild(vazia);
      }
      definicao.opcoes.forEach(function (par) {
        var opcao = document.createElement("option");
        opcao.value = par[0];
        opcao.textContent = par[1];
        if (par[0] === valor) opcao.selected = true;
        campo.appendChild(opcao);
      });
    } else if (definicao.tipo === "nenhum") {
      return null;
    } else {
      campo = document.createElement("input");
      campo.className = "ps-entrada";
      if (definicao.tipo === "dias" || definicao.tipo === "pontos") {
        campo.type = "number";
        campo.min = "1";
        campo.max = definicao.tipo === "dias" ? "3650" : "100";
        campo.inputMode = "numeric";
        campo.value = valor || (definicao.tipo === "dias" ? "30" : "50");
      } else {
        campo.type = "text";
        campo.maxLength = 80;
        campo.value = valor || "";
      }
    }
    campo.id = id;
    campo.setAttribute("data-valor", "");
    campo.setAttribute("aria-label", "Valor da regra");
    return campo;
  }

  function incluir(regra) {
    numero += 1;
    var id = "regra-" + numero;
    var linha = document.createElement("div");
    linha.className = "ps-regra";

    var escolha = document.createElement("select");
    escolha.className = "ps-selecao";
    escolha.setAttribute("data-chave", "");
    escolha.setAttribute("aria-label", "Regra");
    definicoes.forEach(function (d) {
      var opcao = document.createElement("option");
      opcao.value = d.chave;
      opcao.textContent = d.rotulo;
      if (regra && regra.regra === d.chave) opcao.selected = true;
      escolha.appendChild(opcao);
    });

    var lugar = document.createElement("div");
    lugar.className = "ps-regra-valor";

    var tirar = document.createElement("button");
    tirar.type = "button";
    tirar.className = "ps-botao secundario pequeno";
    tirar.textContent = "Tirar";
    tirar.setAttribute("aria-label", "Tirar esta regra");

    function trocar(valor) {
      lugar.textContent = "";
      var campo = campoDoValor(porChave[escolha.value], valor, id);
      if (campo) lugar.appendChild(campo);
    }

    escolha.addEventListener("change", function () { trocar(""); mudou(); });
    tirar.addEventListener("click", function () { linha.remove(); mudou(); });
    lugar.addEventListener("input", mudou);
    lugar.addEventListener("change", mudou);

    linha.appendChild(escolha);
    linha.appendChild(lugar);
    linha.appendChild(tirar);
    lista.appendChild(linha);
    trocar(regra ? String(regra.valor || "") : "");
  }

  function ler() {
    return Array.prototype.map.call(lista.querySelectorAll(".ps-regra"), function (linha) {
      var valor = linha.querySelector("[data-valor]");
      return { regra: linha.querySelector("[data-chave]").value, valor: valor ? valor.value.trim() : "" };
    });
  }

  var espera = null;
  var pedido = 0;

  function contar() {
    var regras = ler();
    escondido.value = JSON.stringify(regras);
    var corpo = new FormData();
    corpo.append("regras", escondido.value);
    corpo.append("combinacao", combinacao ? combinacao.value : "todas");
    var meu = ++pedido;
    fetch(form.getAttribute("data-contar"), {
      method: "POST",
      body: corpo,
      headers: { "X-CSRFToken": form.querySelector('[name="csrfmiddlewaretoken"]').value },
      credentials: "same-origin"
    }).then(function (resposta) {
      return resposta.json().then(function (json) { return { ok: resposta.ok, json: json }; });
    }).then(function (r) {
      if (meu !== pedido) return; // chegou uma contagem mais nova
      if (!r.ok) {
        total.textContent = "—";
        recebem.textContent = r.json.erro || "Complete as regras para ver a contagem.";
        return;
      }
      total.textContent = String(r.json.total);
      recebem.textContent = regras.length
        ? r.json.recebem + " podem receber e-mail."
        : "Sem regra, o segmento pega todos os contatos. " + r.json.recebem + " podem receber e-mail.";
    }).catch(function () {
      if (meu !== pedido) return;
      total.textContent = "—";
      recebem.textContent = "Não deu para contar agora. A contagem aparece ao salvar.";
    });
  }

  function mudou() {
    escondido.value = JSON.stringify(ler());
    clearTimeout(espera);
    espera = setTimeout(contar, 350);
  }

  form.querySelector("[data-nova-regra]").addEventListener("click", function () {
    incluir(null);
    mudou();
  });
  if (combinacao) combinacao.addEventListener("change", mudou);
  form.addEventListener("submit", function () { escondido.value = JSON.stringify(ler()); });

  JSON.parse(atuais.textContent).forEach(incluir);
  contar();
})();
