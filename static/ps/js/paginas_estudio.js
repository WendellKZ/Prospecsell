// Prospecsell — Páginas: o editor visual (a tela de fora).
//
// A página aparece num quadro e é editada nela mesma: clicar num texto e digitar, arrastar
// blocos, mexer na imagem. O que acontece dentro do quadro fica em paginas_canvas.js; este
// arquivo guarda a lista de blocos (a verdade da página), o desfazer, o salvamento automático,
// o painel de ajustes do bloco e o assistente.
//
// As duas partes se falam por duas portas: window.psEstudio (aqui, chamada pelo quadro) e
// quadro.contentWindow.psCanvas (lá, chamada daqui).
(function () {
  "use strict";

  var raiz = document.querySelector("[data-estudio]");
  if (!raiz) return;

  function dado(id) {
    var el = document.getElementById(id);
    return el ? JSON.parse(el.textContent) : null;
  }

  var TIPOS = dado("ps-blocos-tipos") || {};
  var DESCRICOES = dado("ps-blocos-descricoes") || {};
  var DICAS = dado("ps-blocos-dicas") || {};
  var MODELOS = dado("ps-blocos-modelos") || {};
  var IMAGENS = dado("ps-imagens") || [];
  var IDEIAS = dado("ps-ideias") || [];
  var blocos = dado("ps-blocos-atuais") || [];

  var quadro = raiz.querySelector("iframe.ps-estudio-quadro");
  var form = document.getElementById("ps-estudio-form");
  var escondido = form.querySelector('input[name="blocos"]');
  var estado = raiz.querySelector("[data-estado]");
  var MAXIMO_DE_BLOCOS = 30;

  var selecionado = null;
  var historia = [JSON.stringify(blocos)];
  var ponto = 0;
  var pendente = false;   // há mudança que ainda não foi ao servidor
  var salvando = false;
  var esperaDeSalvar = null;
  var esperaDeTexto = null;
  var pintura = 0;
  var pronto = false;
  var NOTAS = [];          // o que o revisor diz de cada bloco, pela posição
  var anterior = null;     // a análise de antes, para o assistente dizer o que mudou
  var adiados = {};        // conselhos que a pessoa deixou para depois, pelo título

  function canvas() {
    try { return quadro.contentWindow && quadro.contentWindow.psCanvas; } catch (erro) { return null; }
  }

  function ficha() { return form.querySelector('[name="csrfmiddlewaretoken"]').value; }

  function copia(valor) { return JSON.parse(JSON.stringify(valor)); }

  // --- desfazer e refazer ------------------------------------------------------------------

  function registrar() {
    var agora = JSON.stringify(blocos);
    if (agora === historia[ponto]) return;
    historia = historia.slice(0, ponto + 1);
    historia.push(agora);
    if (historia.length > 80) historia.shift();
    ponto = historia.length - 1;
    botoesDaHistoria();
  }

  function botoesDaHistoria() {
    raiz.querySelector("[data-desfazer]").disabled = ponto === 0;
    raiz.querySelector("[data-refazer]").disabled = ponto >= historia.length - 1;
  }

  function andar(passo) {
    clearTimeout(esperaDeTexto);
    registrar(); // o que estava sendo digitado entra na história antes de voltar
    var novo = ponto + passo;
    if (novo < 0 || novo >= historia.length) return;
    ponto = novo;
    blocos = JSON.parse(historia[ponto]);
    if (selecionado !== null && selecionado >= blocos.length) selecionado = null;
    botoesDaHistoria();
    pintar();
    mostrarBloco();
    mudou();
  }

  // --- mostrar a página no quadro -----------------------------------------------------------

  function dadosDaTela() {
    escondido.value = JSON.stringify(blocos);
    return new FormData(form);
  }

  // Pede ao servidor a página como está na tela e troca o conteúdo do quadro, sem recarregar.
  function pintar(opcoes) {
    var vez = ++pintura;
    return fetch(raiz.getAttribute("data-canvas"), {
      method: "POST", body: dadosDaTela(), credentials: "same-origin", headers: { "X-CSRFToken": ficha() }
    }).then(function (r) {
      if (!r.ok) throw new Error("A página não pôde ser mostrada.");
      return r.text();
    }).then(function (html) {
      if (vez !== pintura || !canvas()) return; // chegou uma pintura mais nova: esta fica de fora
      canvas().trocar(html, { selecionar: selecionado, focar: opcoes && opcoes.focar });
    }).catch(function () {
      dizer("Sem conexão com o servidor. O que você fez continua na tela.", "erro");
    });
  }

  // --- salvar sozinho ------------------------------------------------------------------------

  function dizer(texto, tom) {
    estado.textContent = texto;
    estado.className = "ps-estudio-estado" + (tom ? " " + tom : "");
  }

  function mudou() {
    pendente = true;
    dizer("Salvando...");
    clearTimeout(esperaDeSalvar);
    esperaDeSalvar = setTimeout(salvar, 900);
  }

  function salvar() {
    clearTimeout(esperaDeSalvar);
    if (salvando) { esperaDeSalvar = setTimeout(salvar, 400); return Promise.resolve(); }
    if (!pendente) return Promise.resolve();
    salvando = true;
    pendente = false;
    return fetch(raiz.getAttribute("data-rascunho"), {
      method: "POST", body: dadosDaTela(), credentials: "same-origin", headers: { "X-CSRFToken": ficha(), "X-Requested-With": "fetch" }
    }).then(function (r) {
      if (!r.ok) throw new Error();
      return r.json();
    }).then(function (resposta) {
      salvando = false;
      if (resposta.salvo) {
        var hora = new Date().toLocaleTimeString("pt-BR", { hour: "2-digit", minute: "2-digit" });
        dizer(pendente ? "Salvando..." : "Salvo às " + hora);
      } else {
        dizer("Ainda não salvo. " + resposta.erros.join(" "), "erro");
      }
      mostrarAnalise(resposta.analise);
    }).catch(function () {
      salvando = false;
      pendente = true;
      dizer("Sem conexão: não foi possível salvar. Tentando de novo...", "erro");
      esperaDeSalvar = setTimeout(salvar, 4000);
    });
  }

  window.addEventListener("beforeunload", function (e) {
    if (!pendente && !salvando) return;
    e.preventDefault();
    e.returnValue = "";
  });
  // Antes de sair pelos botões da tela, grava o que falta.
  raiz.querySelectorAll("[data-sair]").forEach(function (link) {
    link.addEventListener("click", function (e) {
      if (!pendente && !salvando) return;
      e.preventDefault();
      salvar().then(function () {
        if (pendente || estado.classList.contains("erro")) {
          if (!window.confirm("A página tem algo que ainda não pôde ser salvo. Sair assim mesmo?")) return;
          pendente = false;
        }
        window.location.href = link.href;
      });
    });
  });

  // --- mudanças na lista de blocos ----------------------------------------------------------

  function estrutura(opcoes) {
    clearTimeout(esperaDeTexto);
    registrar();
    NOTAS = [];
    if (canvas() && canvas().marcar) canvas().marcar([]);
    pintar(opcoes);
    mostrarBloco();
    mudou();
  }

  function selecionar(n, deFora) {
    selecionado = n === null || n === undefined || !blocos[n] ? null : n;
    mostrarBloco();
    if (deFora && canvas()) canvas().selecionar(selecionado, true);
  }

  function modeloDe(tipo) {
    return copia(MODELOS[tipo] || { tipo: tipo });
  }

  function inserir(tipo, posicao, extra) {
    if (!TIPOS[tipo]) return;
    if (blocos.length >= MAXIMO_DE_BLOCOS) { dizer("A página pode ter até " + MAXIMO_DE_BLOCOS + " blocos.", "erro"); return; }
    if (tipo === "formulario" && blocos.some(function (b) { return b.tipo === "formulario"; })) {
      selecionar(blocos.findIndex(function (b) { return b.tipo === "formulario"; }), true);
      dizer("A página aceita um formulário só. Ele já está selecionado.", "erro");
      return;
    }
    var novo = modeloDe(tipo);
    Object.keys(extra || {}).forEach(function (chave) { novo[chave] = extra[chave]; });
    posicao = Math.max(0, Math.min(blocos.length, posicao === undefined || posicao === null ? blocos.length : posicao));
    blocos.splice(posicao, 0, novo);
    selecionado = posicao;
    estrutura({ focar: true });
    return posicao;
  }

  function mover(de, para) {
    if (!blocos[de]) return;
    para = Math.max(0, Math.min(blocos.length, para));
    if (para === de || para === de + 1) return;
    var item = blocos.splice(de, 1)[0];
    var destino = para > de ? para - 1 : para;
    blocos.splice(destino, 0, item);
    selecionado = destino;
    estrutura();
  }

  function duplicar(n) {
    if (!blocos[n]) return;
    if (blocos[n].tipo === "formulario") { dizer("A página aceita um formulário só.", "erro"); return; }
    if (blocos.length >= MAXIMO_DE_BLOCOS) { dizer("A página pode ter até " + MAXIMO_DE_BLOCOS + " blocos.", "erro"); return; }
    blocos.splice(n + 1, 0, copia(blocos[n]));
    selecionado = n + 1;
    estrutura();
  }

  function excluir(n) {
    if (!blocos[n]) return;
    blocos.splice(n, 1);
    selecionado = null;
    estrutura();
    dizer("Bloco excluído. Desfazer traz de volta.");
  }

  // Ajustes que não são texto (imagem, tamanho, recorte...). Vêm do painel ou do mouse.
  function ajustar(n, valores) {
    if (!blocos[n]) return;
    var mudouAlgo = false;
    Object.keys(valores).forEach(function (chave) {
      if (String(blocos[n][chave]) !== String(valores[chave])) { blocos[n][chave] = valores[chave]; mudouAlgo = true; }
    });
    if (!mudouAlgo) return;
    selecionado = n;
    estrutura();
  }

  // Texto digitado na página. O quadro já mostra o que foi digitado: aqui só se guarda.
  function texto(n, campo, valor) {
    if (!blocos[n] || blocos[n][campo] === valor) return;
    blocos[n][campo] = valor;
    clearTimeout(esperaDeTexto);
    esperaDeTexto = setTimeout(registrar, 800);
    mudou();
  }

  // --- imagens -------------------------------------------------------------------------------

  function enviarImagem(arquivo) {
    var dados = new FormData();
    dados.append("imagem", arquivo);
    return fetch(raiz.getAttribute("data-enviar-imagem"), {
      method: "POST", body: dados, credentials: "same-origin", headers: { "X-CSRFToken": ficha(), "X-Requested-With": "fetch" }
    }).then(function (r) {
      return r.json().then(function (j) { return { ok: r.ok, corpo: j }; }, function () { throw new Error("Não foi possível enviar a imagem."); });
    }).then(function (r) {
      if (!r.ok) throw new Error(r.corpo.erro || "Não foi possível enviar a imagem.");
      IMAGENS.unshift({ url: r.corpo.url, nome: r.corpo.nome });
      var logo = form.querySelector('select[name="logo"]');
      if (logo) {
        var opcao = document.createElement("option");
        opcao.value = String(r.corpo.id);
        opcao.textContent = r.corpo.nome;
        logo.appendChild(opcao);
      }
      return r.corpo;
    });
  }

  // Arquivos soltos ou colados na página. "onde" diz se trocam a imagem de um bloco
  // ({n, campo}) ou se entram como blocos novos a partir de uma posição ({posicao}).
  function soltarArquivos(arquivos, onde) {
    var lista = Array.prototype.filter.call(arquivos || [], function (a) { return /^image\/(jpeg|png|webp)$/.test(a.type); });
    if (!lista.length) { dizer("Solte arquivos JPG, PNG ou WebP.", "erro"); return; }
    lista.sort(function (a, b) { return a.name.localeCompare(b.name, "pt-BR", { numeric: true }); });
    var posicao = onde && onde.posicao !== undefined ? onde.posicao : blocos.length;
    var falhas = [];
    var feitas = 0;

    function proxima() {
      if (!lista.length) {
        if (falhas.length) dizer("Não entraram: " + falhas.join("; ") + ".", "erro");
        return;
      }
      var arquivo = lista.shift();
      dizer("Enviando " + arquivo.name + "...");
      enviarImagem(arquivo).then(function (nova) {
        if (onde && onde.campo && blocos[onde.n] && !feitas) {
          var valores = {};
          valores[onde.campo] = nova.url;
          ajustar(onde.n, valores);
          posicao = onde.n + 1;
        } else {
          inserir("imagem", posicao, { src: nova.url });
          posicao += 1;
        }
        feitas += 1;
      }).catch(function (erro) {
        falhas.push(arquivo.name + " (" + (erro.message || "erro") + ")");
      }).then(proxima);
    }
    proxima();
  }

  // --- painel do bloco ----------------------------------------------------------------------

  var abas = raiz.querySelectorAll("[data-aba]");

  function abrirAba(nome) {
    abas.forEach(function (aba) {
      var ativa = aba.getAttribute("data-aba") === nome;
      if (ativa) aba.classList.remove("tem-novidade");
      aba.setAttribute("aria-selected", ativa ? "true" : "false");
      aba.tabIndex = ativa ? 0 : -1;
    });
    raiz.querySelectorAll("[data-painel]").forEach(function (painel) {
      painel.hidden = painel.getAttribute("data-painel") !== nome;
    });
  }
  abas.forEach(function (aba) {
    aba.addEventListener("click", function () { abrirAba(aba.getAttribute("data-aba")); });
    aba.addEventListener("keydown", function (e) {
      if (e.key !== "ArrowRight" && e.key !== "ArrowLeft") return;
      var lista = Array.prototype.slice.call(abas);
      var proxima = lista[(lista.indexOf(aba) + (e.key === "ArrowRight" ? 1 : lista.length - 1)) % lista.length];
      proxima.focus();
      abrirAba(proxima.getAttribute("data-aba"));
    });
  });

  function criar(marca, classe, textoDentro) {
    var el = document.createElement(marca);
    if (classe) el.className = classe;
    if (textoDentro !== undefined) el.textContent = textoDentro;
    return el;
  }

  function campoDeImagem(n, campo, atual) {
    var envolve = criar("div", "ps-estudio-imagens");
    var grade = criar("div", "ps-estudio-miniaturas");

    function miniatura(url, nome) {
      var b = criar("button", "ps-estudio-miniatura" + (url === atual ? " escolhida" : ""));
      b.type = "button";
      b.title = nome;
      b.setAttribute("aria-label", "Usar a imagem " + nome);
      b.setAttribute("aria-pressed", url === atual ? "true" : "false");
      var img = criar("img");
      img.src = url;
      img.alt = "";
      img.loading = "lazy";
      b.appendChild(img);
      b.addEventListener("click", function () {
        var valores = {};
        valores[campo] = url;
        ajustar(n, valores);
      });
      return b;
    }
    IMAGENS.slice(0, 60).forEach(function (i) { grade.appendChild(miniatura(i.url, i.nome)); });
    if (atual && !IMAGENS.some(function (i) { return i.url === atual; })) grade.insertBefore(miniatura(atual, "Imagem de outro endereço"), grade.firstChild);

    var acoes = criar("div", "ps-linha-acoes comeco ps-incluir");
    var enviar = criar("label", "ps-imagem-enviar ps-botao secundario pequeno", "Enviar do computador");
    var arquivo = criar("input");
    arquivo.type = "file";
    arquivo.accept = "image/jpeg,image/png,image/webp";
    arquivo.setAttribute("aria-label", "Enviar uma imagem do computador");
    arquivo.addEventListener("change", function () {
      if (arquivo.files.length) soltarArquivos([arquivo.files[0]], { n: n, campo: campo });
    });
    enviar.appendChild(arquivo);
    acoes.appendChild(enviar);
    if (atual) {
      var tirar = criar("button", "ps-botao secundario pequeno", "Sem imagem");
      tirar.type = "button";
      tirar.addEventListener("click", function () {
        var valores = {};
        valores[campo] = "";
        ajustar(n, valores);
      });
      acoes.appendChild(tirar);
    }
    envolve.appendChild(acoes);
    if (IMAGENS.length) envolve.appendChild(grade);
    else envolve.appendChild(criar("p", "ps-ajuda", "A biblioteca ainda está vazia. Envie a primeira imagem, ou solte um arquivo em cima da página."));
    return envolve;
  }

  // Os campos do painel: tudo que não se edita direto na página.
  function mostrarBloco() {
    var vazio = raiz.querySelector("[data-bloco-vazio]");
    var ajustes = raiz.querySelector("[data-bloco-ajustes]");
    var campos = raiz.querySelector("[data-bloco-campos]");
    var bloco = selecionado === null ? null : blocos[selecionado];
    vazio.hidden = !!bloco;
    ajustes.hidden = !bloco;
    mostrarSobre(bloco);
    if (!bloco) return;
    var n = selecionado;
    var definicao = TIPOS[bloco.tipo];
    raiz.querySelector("[data-bloco-nome]").textContent = definicao.nome;
    campos.textContent = "";
    var grupo = null;
    var quantos = 0;
    definicao.campos.forEach(function (campo) {
      var chave = campo[0], controle = campo[2];
      var naPagina = (controle === "linha" || controle === "area" || controle === "itens" || controle === "pares") && chave !== "alt";
      if (naPagina) return;
      if (controle === "numero" && bloco[campo[5][3]] !== "livre") return;
      quantos += 1;
      var id = "ajuste-" + chave;
      var envolve = criar("div", "ps-campo");
      var rotulo = criar("label", "", campo[1]);
      rotulo.htmlFor = id;
      envolve.appendChild(rotulo);
      var entrada;
      if (controle === "imagem") {
        envolve.appendChild(campoDeImagem(n, chave, bloco[chave] || ""));
      } else if (controle === "escolha") {
        entrada = criar("select", "ps-selecao");
        campo[5].forEach(function (par) {
          var o = criar("option", "", par[1]);
          o.value = par[0];
          entrada.appendChild(o);
        });
        entrada.value = bloco[chave] !== undefined ? bloco[chave] : campo[5][0][0];
      } else {
        entrada = criar("input", "ps-entrada");
        entrada.type = controle === "numero" ? "number" : (controle === "endereco" ? "url" : "text");
        if (controle === "numero") { entrada.min = campo[5][0]; entrada.max = campo[5][1]; }
        else entrada.maxLength = campo[4];
        entrada.value = bloco[chave] !== undefined ? bloco[chave] : "";
      }
      if (entrada) {
        entrada.id = id;
        entrada.addEventListener("change", function () {
          var valores = {};
          valores[chave] = entrada.value;
          ajustar(n, valores);
        });
        envolve.appendChild(entrada);
      }
      if (campo[3]) envolve.appendChild(criar("p", "ps-ajuda", campo[3]));
      if (controle === "escolha" || controle === "numero") {
        if (!grupo) { grupo = criar("div", "ps-ajustes"); campos.appendChild(grupo); }
        grupo.appendChild(envolve);
      } else {
        grupo = null;
        campos.appendChild(envolve);
      }
    });
    if (!quantos) campos.appendChild(criar("p", "ps-ajuda", bloco.tipo === "formulario"
      ? "Os campos do formulário são escolhidos na aba Página (qual formulário) e em Formulários (o que ele pede)."
      : "Este bloco só tem textos: clique neles, na página, para escrever."));
  }

  raiz.querySelectorAll("[data-bloco-acao]").forEach(function (b) {
    b.addEventListener("click", function () {
      if (selecionado === null) return;
      var acao = b.getAttribute("data-bloco-acao");
      if (acao === "subir") mover(selecionado, selecionado - 1);
      else if (acao === "descer") mover(selecionado, selecionado + 2);
      else if (acao === "duplicar") duplicar(selecionado);
      else if (acao === "excluir") excluir(selecionado);
    });
  });

  // --- assistente ---------------------------------------------------------------------------

  function mostrarSobre(bloco) {
    var caixa = raiz.querySelector("[data-sobre-o-bloco]");
    caixa.hidden = !bloco;
    if (!bloco) return;
    raiz.querySelector("[data-sobre-titulo]").textContent = "Neste bloco: " + TIPOS[bloco.tipo].nome;
    mostrarNotas(selecionado);
    var lista = raiz.querySelector("[data-sobre-dicas]");
    lista.textContent = "";
    (DICAS[bloco.tipo] || []).forEach(function (dica) {
      var li = criar("li");
      li.appendChild(criar("span", "", dica));
      lista.appendChild(li);
    });
    var ideias = raiz.querySelector("[data-ideias]");
    ideias.hidden = bloco.tipo !== "topo" || !IDEIAS.length;
    if (!ideias.hidden) {
      var onde = raiz.querySelector("[data-ideias-lista]");
      onde.textContent = "";
      var n = selecionado;
      IDEIAS.forEach(function (ideia) {
        var b = criar("button", "ps-estudio-ideia", ideia);
        b.type = "button";
        b.addEventListener("click", function () { ajustar(n, { titulo: ideia }); });
        onde.appendChild(b);
      });
    }
  }

  // Troca o texto de um campo por uma opção pronta do assistente.
  function usarOpcao(n, nota, opcao) {
    if (!blocos[n]) return;
    if (nota.i === null || nota.i === undefined) { ajustar(n, obj(nota.campo, opcao)); return; }
    var lista = (blocos[n][nota.campo] || []).slice();
    lista[nota.i] = opcao;
    ajustar(n, obj(nota.campo, lista));
  }

  function obj(chave, valor) { var o = {}; o[chave] = valor; return o; }

  // As notas do revisor sobre o bloco selecionado: o que ajustar, com saída pronta quando há.
  function mostrarNotas(n) {
    var lista = raiz.querySelector("[data-notas]");
    var notas = (n !== null && NOTAS[n]) || [];
    lista.textContent = "";
    raiz.querySelector("[data-notas-vazio]").hidden = notas.length > 0 || !NOTAS.length;
    notas.forEach(function (nota) {
      var li = criar("li");
      var titulo = criar("strong");
      titulo.appendChild(criar("span", "ps-selo " + SELOS[nota.nivel][1], SELOS[nota.nivel][0]));
      titulo.appendChild(document.createTextNode(" " + nota.titulo));
      li.appendChild(titulo);
      li.appendChild(criar("span", "", nota.texto));
      if (nota.opcoes.length) {
        var opcoes = criar("div", "ps-estudio-ideias");
        nota.opcoes.forEach(function (opcao) {
          var b = criar("button", "ps-estudio-ideia", opcao);
          b.type = "button";
          b.title = "Usar este texto. Dá para desfazer.";
          b.addEventListener("click", function () { usarOpcao(n, nota, opcao); });
          opcoes.appendChild(b);
        });
        li.appendChild(opcoes);
      }
      if (nota.campo) {
        var acoes = criar("div", "ps-linha-acoes comeco ps-incluir");
        var ver = criar("button", "ps-botao secundario pequeno", NO_PAINEL[nota.campo] ? "Abrir os ajustes" : "Mostrar o campo");
        ver.type = "button";
        ver.addEventListener("click", function () {
          if (NO_PAINEL[nota.campo]) { abrirAba("bloco"); return; }
          if (canvas()) canvas().focar(n, nota.campo, nota.i);
        });
        acoes.appendChild(ver);
        li.appendChild(acoes);
      }
      lista.appendChild(li);
    });
  }

  // Campos que não se escrevem na página: ficam nos ajustes do bloco.
  var NO_PAINEL = { alt: true, src: true, imagem: true, link: true };

  // O assistente diz em uma linha o que mudou desde a última análise.
  function falar(texto, tom) {
    var fala = raiz.querySelector("[data-fala]");
    fala.hidden = !texto;
    fala.textContent = texto || "";
    fala.className = "ps-estudio-fala" + (tom ? " " + tom : "");
    var aba = raiz.querySelector('[data-aba="assistente"]');
    if (texto && aba.getAttribute("aria-selected") !== "true") aba.classList.add("tem-novidade");
  }

  function oQueMudou(analise) {
    if (!anterior) return;
    var antes = {}, agora = {};
    anterior.itens.forEach(function (i) { antes[i.titulo] = i; });
    analise.itens.forEach(function (i) { agora[i.titulo] = i; });
    var resolvidos = anterior.itens.filter(function (i) { return !agora[i.titulo]; });
    var novos = analise.itens.filter(function (i) { return !antes[i.titulo]; });
    var ganho = analise.nota - anterior.nota;
    if (resolvidos.length) {
      falar("Resolvido: \u201c" + resolvidos[0].titulo + "\u201d" + (resolvidos.length > 1 ? " e mais " + (resolvidos.length - 1) : "") + "." + (ganho > 0 ? " A nota subiu " + ganho + "." : ""), "bom");
    } else if (novos.length) {
      falar("Reparei agora: \u201c" + novos[0].titulo + "\u201d. Está em \u201cO que fazer agora\u201d.", "atencao");
    } else if (ganho > 0) {
      falar("A nota subiu " + ganho + ".", "bom");
    } else if (ganho < 0) {
      falar("A nota caiu " + (-ganho) + " com a última mudança. Ctrl+Z desfaz.", "atencao");
    }
  }

  var SELOS = { impede: ["Antes de publicar", "alerta"], importante: ["Importante", "girassol"], melhoria: ["Melhoria", ""] };

  function mostrarAnalise(analise) {
    if (!analise) return;
    oQueMudou(analise);
    anterior = analise;
    NOTAS = analise.notas || [];
    if (canvas() && canvas().marcar) canvas().marcar(NOTAS);
    raiz.querySelector("[data-frase]").textContent = analise.frase || "";
    if (selecionado !== null && blocos[selecionado]) mostrarNotas(selecionado);
    // O que foi deixado para depois vai para o fim da lista.
    analise = Object.assign({}, analise, {
      itens: analise.itens.filter(function (i) { return !adiados[i.titulo]; }).concat(analise.itens.filter(function (i) { return adiados[i.titulo]; }))
    });
    var nota = raiz.querySelector("[data-nota]");
    nota.firstChild.nodeValue = String(analise.nota);
    nota.className = "ps-nota-valor" + (analise.nota >= 80 ? " boa" : (analise.nota < 50 ? " baixa" : ""));
    var lista = raiz.querySelector("[data-conselhos]");
    lista.textContent = "";
    raiz.querySelector("[data-conselhos-vazio]").hidden = analise.itens.length > 0;
    raiz.querySelector("[data-conselhos-titulo]").hidden = analise.itens.length === 0;
    analise.itens.forEach(function (item, ordem) {
      var li = criar("li", ordem === 0 ? "proximo" : "");
      var titulo = criar("strong");
      var selo = criar("span", "ps-selo " + SELOS[item.nivel][1], SELOS[item.nivel][0]);
      titulo.appendChild(selo);
      titulo.appendChild(document.createTextNode(" " + item.titulo));
      if (item.ganho) titulo.appendChild(criar("small", "", " +" + item.ganho));
      li.appendChild(titulo);
      li.appendChild(criar("span", "", item.texto));
      var acoes = criar("div", "ps-linha-acoes comeco ps-incluir");
      if (item.acao) {
        var aplicar = criar("button", "ps-botao secundario pequeno", item.rotulo || "Aplicar");
        aplicar.type = "button";
        aplicar.addEventListener("click", function () { aplicarConselho(item.acao, aplicar); });
        acoes.appendChild(aplicar);
      }
      if (item.alvo) {
        var ver = criar("button", "ps-botao secundario pequeno", item.alvo === "pagina" ? "Abrir os ajustes" : "Mostrar na página");
        ver.type = "button";
        ver.addEventListener("click", function () { irAte(item.alvo); });
        acoes.appendChild(ver);
      }
      if (adiados[item.titulo]) li.className = "adiado";
      if (ordem === 0 && analise.itens.length > 1 && !adiados[item.titulo]) {
        var depois = criar("button", "ps-botao secundario pequeno", "Deixar para depois");
        depois.type = "button";
        depois.addEventListener("click", function () { adiados[item.titulo] = true; mostrarAnalise(anterior); });
        acoes.appendChild(depois);
      }
      if (acoes.children.length) li.appendChild(acoes);
      lista.appendChild(li);
    });
  }

  function irAte(alvo) {
    if (alvo === "pagina") { abrirAba("pagina"); return; }
    var n;
    if (alvo === "imagens") {
      // A primeira imagem sem descrição: o campo fica nos ajustes do bloco.
      n = blocos.findIndex(function (b) { return (b.src || b.imagem) && !b.alt; });
      if (n >= 0) { selecionar(n, true); abrirAba("bloco"); }
      return;
    }
    if (alvo === "exemplos") {
      // O primeiro bloco que ainda tem um texto de exemplo, entre colchetes.
      n = blocos.findIndex(function (b) {
        return Object.keys(b).some(function (c) {
          if (c === "tipo") return false;
          return [].concat(b[c]).some(function (v) { return typeof v === "string" && /\[[^\]]+\]/.test(v); });
        });
      });
      if (n >= 0) selecionar(n, true);
      return;
    }
    n = blocos.findIndex(function (b) { return b.tipo === alvo; });
    if (n < 0) { dizer("A página ainda não tem esse bloco. Use o + para incluir.", "erro"); return; }
    selecionar(n, true);
  }

  // O assistente faz a mudança no servidor, sobre o rascunho salvo: primeiro grava o que está na tela.
  function aplicarConselho(acao, botao) {
    botao.disabled = true;
    pendente = true;
    salvar().then(function () {
      if (estado.classList.contains("erro")) { botao.disabled = false; return; }
      var dados = new FormData();
      dados.append("acao", acao);
      return fetch(raiz.getAttribute("data-conselho"), {
        method: "POST", body: dados, credentials: "same-origin", headers: { "X-CSRFToken": ficha(), "X-Requested-With": "fetch" }
      }).then(function (r) { return r.json().then(function (j) { return { ok: r.ok, corpo: j }; }); }).then(function (r) {
        if (!r.ok) { dizer(r.corpo.erro || "O assistente não conseguiu aplicar.", "erro"); botao.disabled = false; return; }
        blocos = r.corpo.blocos;
        selecionado = null;
        estrutura();
        dizer(r.corpo.feito);
      });
    }).catch(function () { botao.disabled = false; });
  }

  // --- barra de cima ------------------------------------------------------------------------

  raiz.querySelector("[data-desfazer]").addEventListener("click", function () { andar(-1); });
  raiz.querySelector("[data-refazer]").addEventListener("click", function () { andar(1); });

  function atalho(e) {
    if (!(e.ctrlKey || e.metaKey) || e.altKey) return false;
    var tecla = (e.key || "").toLowerCase();
    if (tecla === "z") { e.preventDefault(); andar(e.shiftKey ? 1 : -1); return true; }
    if (tecla === "y") { e.preventDefault(); andar(1); return true; }
    if (tecla === "s") { e.preventDefault(); pendente = true; salvar(); return true; }
    return false;
  }
  document.addEventListener("keydown", function (e) {
    // Dentro de um campo dos painéis, Ctrl+Z é o desfazer do próprio campo.
    if (e.target.matches && e.target.matches("input, textarea, select") && (e.key || "").toLowerCase() !== "s") return;
    atalho(e);
  });

  raiz.querySelectorAll("[data-largura]").forEach(function (b) {
    b.addEventListener("click", function () {
      quadro.classList.toggle("celular", b.getAttribute("data-largura") === "celular");
      raiz.querySelectorAll("[data-largura]").forEach(function (outro) {
        outro.setAttribute("aria-pressed", outro === b ? "true" : "false");
      });
    });
  });

  // Os ajustes da página (aba Página): cor, logo e formulário mudam o que se vê; o resto só é guardado.
  function ajusteDaPagina(e) {
    if (e.target.name === "blocos") return;
    if (["cor", "cor_botao", "logo", "formulario"].indexOf(e.target.name) >= 0) pintar();
    mudou();
  }
  form.addEventListener("input", ajusteDaPagina);
  form.addEventListener("change", ajusteDaPagina);
  form.addEventListener("submit", function (e) { e.preventDefault(); });

  // --- a porta para o quadro ----------------------------------------------------------------

  window.psEstudio = {
    pronto: function () {
      pronto = true;
      if (canvas()) { canvas().selecionar(selecionado, false); canvas().marcar(NOTAS); }
    },
    blocos: function () { return blocos; },
    tipos: function () {
      return Object.keys(TIPOS).map(function (tipo) { return { tipo: tipo, nome: TIPOS[tipo].nome, descricao: DESCRICOES[tipo] || "" }; });
    },
    selecionar: function (n) { selecionar(n, false); },
    abrirAjustes: function (n) { selecionar(n, false); abrirAba("bloco"); },
    abrirAssistente: function (n) { selecionar(n, false); abrirAba("assistente"); },
    notas: function () { return NOTAS; },
    texto: texto,
    ajustar: ajustar,
    inserir: inserir,
    mover: mover,
    duplicar: duplicar,
    excluir: excluir,
    soltarArquivos: soltarArquivos,
    atalho: atalho,
    dizer: dizer
  };

  mostrarAnalise(dado("ps-analise"));
  mostrarBloco();
  botoesDaHistoria();
  // Se o quadro carregou antes deste arquivo, ele está esperando a porta: avisa.
  if (canvas() && canvas().comecar) canvas().comecar();
})();
