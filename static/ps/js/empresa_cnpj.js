// Prospecsell — cadastro de empresa: o CNPJ primeiro.
//
// Com os 14 caracteres do CNPJ, a tela pergunta ao servidor os dados públicos da Receita
// (comercial:consulta_cnpj) e preenche os campos vazios. O que a pessoa já escreveu não é
// trocado. Campo preenchido pela busca fica marcado até ela mexer nele; numa busca nova
// (CNPJ corrigido), só os marcados são trocados. Sem JavaScript, o botão "Buscar dados"
// envia o formulário e o servidor devolve a mesma tela preenchida.
(function () {
  "use strict";

  var form = document.querySelector("[data-cadastro]");
  if (!form) return;
  var campoCnpj = form.elements.cnpj;
  var campoCep = form.elements.cep;
  var endereco = form.getAttribute("data-consulta");
  var estado = form.querySelector("[data-cnpj-estado]");
  var avisos = form.querySelector("[data-cnpj-avisos]");
  var resumo = form.querySelector("[data-cnpj-resumo]");
  var resumoDados = form.querySelector("[data-cnpj-resumo-dados]");
  var socios = form.querySelector("[data-cnpj-socios]");
  var botao = form.querySelector("[data-cnpj-buscar]");
  var ultimo = "";
  var pedido = 0;

  function limpo(valor) { return (valor || "").replace(/[^0-9A-Za-z]/g, "").toUpperCase().slice(0, 14); }

  function mascaraDoCnpj(valor) {
    var c = limpo(valor), saida = c.slice(0, 2);
    if (c.length > 2) saida += "." + c.slice(2, 5);
    if (c.length > 5) saida += "." + c.slice(5, 8);
    if (c.length > 8) saida += "/" + c.slice(8, 12);
    if (c.length > 12) saida += "-" + c.slice(12, 14);
    return saida;
  }

  function mascaraDoCep(valor) {
    var c = (valor || "").replace(/\D/g, "").slice(0, 8);
    return c.length > 5 ? c.slice(0, 5) + "-" + c.slice(5) : c;
  }

  function criar(marca, classe, texto) {
    var el = document.createElement(marca);
    if (classe) el.className = classe;
    if (texto !== undefined) el.textContent = texto;
    return el;
  }

  function dizer(texto, erro, link) {
    estado.hidden = !texto;
    estado.textContent = texto || "";
    estado.className = "ps-cnpj-estado" + (erro ? " erro" : "");
    if (link && typeof link.url === "string" && link.url.charAt(0) === "/" && link.url.charAt(1) !== "/") {
      var a = criar("a", "ps-link", "Abrir " + link.nome);
      a.href = link.url;
      estado.appendChild(document.createTextNode(" "));
      estado.appendChild(a);
    }
  }

  function linha(lista, nome, valor) {
    if (!valor || (Array.isArray(valor) && !valor.length)) return;
    var caixa = criar("div");
    caixa.appendChild(criar("dt", "", nome));
    var dd = criar("dd");
    if (Array.isArray(valor)) {
      var ul = criar("ul", "ps-socios");
      valor.forEach(function (item) { ul.appendChild(criar("li", "", item)); });
      dd.appendChild(ul);
    } else if (valor.nodeType) {
      dd.appendChild(valor);
    } else {
      dd.textContent = valor;
    }
    caixa.appendChild(dd);
    lista.appendChild(caixa);
  }

  function mostrarResumo(r) {
    resumo.hidden = !r;
    resumoDados.textContent = "";
    if (socios) socios.hidden = !r || !r.socios.length;
    if (!r) return;
    var lista = criar("dl", "ps-dados");
    linha(lista, "Razão social", r.razao_social);
    if (r.na_receita) linha(lista, "Situação na Receita", criar("span", "ps-selo " + (r.ativa ? "certo" : "alerta"), r.na_receita));
    linha(lista, "Abertura", r.abertura);
    linha(lista, "Tipo", r.tipo);
    linha(lista, "Atividade principal", r.atividade);
    linha(lista, "Natureza jurídica", r.natureza_juridica);
    linha(lista, "Porte na Receita", r.porte);
    linha(lista, "Regime", r.regime);
    linha(lista, "Capital social", r.capital_social);
    linha(lista, "Sócios e administradores", r.socios);
    resumoDados.appendChild(lista);
  }

  function mostrarAvisos(lista) {
    avisos.textContent = "";
    avisos.hidden = !lista || !lista.length;
    (lista || []).forEach(function (texto) { avisos.appendChild(criar("li", "", texto)); });
  }

  // Preenche o que está vazio ou o que a busca anterior tinha posto. Devolve quantos mudou.
  function preencher(dados) {
    var quantos = 0;
    Object.keys(dados).forEach(function (nome) {
      var campo = form.elements[nome];
      if (!campo || campo.type === "hidden" || nome === "cnpj") return;
      var daBusca = campo.getAttribute("data-da-receita") === "1";
      if (campo.value.trim() !== "" && !daBusca) return;
      var valor = dados[nome] || "";
      if (nome === "cep") valor = mascaraDoCep(valor);
      if (campo.tagName === "SELECT" && valor && !Array.prototype.some.call(campo.options, function (o) { return o.value === valor; })) return;
      if (!valor && !daBusca) return;
      campo.value = valor;
      if (valor) {
        campo.setAttribute("data-da-receita", "1");
        campo.classList.add("da-receita");
        quantos += 1;
      } else {
        soltar(campo);
      }
    });
    return quantos;
  }

  function soltar(campo) {
    campo.removeAttribute("data-da-receita");
    campo.classList.remove("da-receita");
  }

  function buscar(deProposito) {
    var cnpj = limpo(campoCnpj.value);
    if (!endereco) return;
    if (cnpj.length !== 14) {
      if (deProposito) dizer("Digite os 14 caracteres do CNPJ.", true);
      return;
    }
    if (cnpj === ultimo && !deProposito) return;
    ultimo = cnpj;
    var vez = ++pedido;
    dizer("Buscando os dados na Receita...");
    mostrarAvisos([]);
    if (botao) botao.disabled = true;
    var url = endereco + "?cnpj=" + encodeURIComponent(cnpj) + (form.getAttribute("data-empresa") ? "&empresa=" + encodeURIComponent(form.getAttribute("data-empresa")) : "");
    fetch(url, { credentials: "same-origin", headers: { "X-Requested-With": "fetch", Accept: "application/json" } })
      .then(function (r) { return r.json().then(function (corpo) { return { ok: r.ok, corpo: corpo }; }); })
      .then(function (r) {
        if (vez !== pedido) return; // já há uma busca mais nova
        if (botao) botao.disabled = false;
        if (!r.ok || r.corpo.erro) {
          mostrarResumo(null);
          dizer(r.corpo.erro || "Não foi possível buscar agora. Preencha à mão.", true, r.corpo.existe);
          return;
        }
        var quantos = preencher(r.corpo.dados || {});
        mostrarResumo(r.corpo.resumo);
        mostrarAvisos(r.corpo.avisos);
        dizer(quantos
          ? "Encontramos a empresa e preenchemos " + (quantos === 1 ? "1 campo" : quantos + " campos") + ", em amarelo. Confira antes de salvar."
          : "Encontramos a empresa. Os campos já estavam preenchidos e ficaram como estavam.");
      })
      .catch(function () {
        if (vez !== pedido) return;
        if (botao) botao.disabled = false;
        dizer("Não foi possível buscar agora. Preencha à mão ou tente de novo.", true);
      });
  }

  campoCnpj.addEventListener("input", function () {
    var fim = campoCnpj.selectionStart === campoCnpj.value.length;
    campoCnpj.value = mascaraDoCnpj(campoCnpj.value);
    if (fim) campoCnpj.setSelectionRange(campoCnpj.value.length, campoCnpj.value.length);
    if (limpo(campoCnpj.value).length === 14) buscar(false);
  });
  campoCnpj.addEventListener("paste", function () { setTimeout(function () { campoCnpj.dispatchEvent(new Event("input")); }, 0); });
  if (campoCep) campoCep.addEventListener("input", function () { campoCep.value = mascaraDoCep(campoCep.value); });
  if (botao) botao.addEventListener("click", function (e) { e.preventDefault(); buscar(true); });
  // Mexeu num campo que a busca tinha preenchido: agora o valor é da pessoa.
  form.addEventListener("input", function (e) { if (e.isTrusted && e.target.hasAttribute && e.target.hasAttribute("data-da-receita")) soltar(e.target); });
  form.addEventListener("change", function (e) { if (e.isTrusted && e.target.hasAttribute && e.target.hasAttribute("data-da-receita")) soltar(e.target); });
  // No cadastro novo, o cursor começa no CNPJ.
  if (!form.getAttribute("data-empresa") && !campoCnpj.value) campoCnpj.focus();
  ultimo = limpo(campoCnpj.value);
})();
