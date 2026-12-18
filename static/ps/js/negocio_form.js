// Prospecsell — nos formulários de negócio e de atividade, a lista de pessoas acompanha a
// empresa escolhida; na atividade, escolher o negócio já escolhe a empresa dele.
(function () {
  "use strict";

  var dados = document.getElementById("ps-pessoas");
  var empresa = document.getElementById("id_empresa");
  var pessoa = document.getElementById("id_pessoa");
  if (!dados || !empresa || !pessoa) return;

  var porEmpresa = JSON.parse(dados.textContent);
  var vazio = pessoa.options.length ? pessoa.options[0].textContent : "Sem pessoa definida";

  function montar() {
    var escolhida = pessoa.value;
    var lista = porEmpresa[empresa.value] || [];
    pessoa.textContent = "";
    var primeira = document.createElement("option");
    primeira.value = "";
    primeira.textContent = empresa.value && !lista.length ? "Nenhuma pessoa cadastrada nesta empresa" : vazio;
    pessoa.appendChild(primeira);
    lista.forEach(function (item) {
      var opcao = document.createElement("option");
      opcao.value = String(item[0]);
      opcao.textContent = item[1];
      if (String(item[0]) === escolhida) opcao.selected = true;
      pessoa.appendChild(opcao);
    });
  }

  empresa.addEventListener("change", montar);

  var negocio = document.getElementById("id_negocio");
  var mapa = document.getElementById("ps-negocios");
  if (negocio && mapa) {
    var empresaDoNegocio = JSON.parse(mapa.textContent);
    negocio.addEventListener("change", function () {
      var dona = empresaDoNegocio[negocio.value];
      if (dona) {
        empresa.value = String(dona);
        montar();
      }
    });
  }

  montar();
})();
