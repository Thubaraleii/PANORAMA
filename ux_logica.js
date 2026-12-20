/* Lógica pura das telas 3D do Taió (Panorama 3D e Modelo 3D): sem DOM e sem dependência de rede.
 * Os geradores (gerar_*.py) embutem este arquivo inteiro no HTML; os testes rodam no Node:
 *     node --test 4_GIT_TPS/_ux
 * A matriz fica em 4_GIT_TPS/_ux; panorama3d/ e mod3d/ têm cópia idêntica (o teste confere). */
(function (raiz, fabrica) {
  if (typeof module === 'object' && module.exports) module.exports = fabrica();
  else raiz.UX = fabrica();
})(typeof self !== 'undefined' ? self : this, function () {
  'use strict';

  // ------------------------------------------------------------------ juntar pedidos ao Plotly (Doherty)
  // Vários controles mudando de uma vez viram UM redesenho: os pedidos de restyle/relayout são juntados e enviados
  // com Plotly.update. "undefined" numa curva significa "não mexer" (comportamento do Plotly, conferido no navegador).
  function novoLote() {
    var restyles = [], relayouts = [];
    return {
      restyle: function (update, indices) { restyles.push({ update: update, indices: indices }); },
      relayout: function (obj) { relayouts.push(obj); },
      calcular: function (nCurvas) {
        var porCurva = {}, layout = {}, i, k, a;
        restyles.forEach(function (r) {
          var idx = r.indices;
          if (idx === undefined || idx === null) { idx = []; for (i = 0; i < nCurvas; i++) idx.push(i); }
          else if (typeof idx === 'number') idx = [idx];
          Object.keys(r.update).forEach(function (attr) {
            var val = r.update[attr];
            for (k = 0; k < idx.length; k++) {
              var v = Array.isArray(val) ? val[k % val.length] : val;
              if (v === undefined) continue;
              (porCurva[idx[k]] = porCurva[idx[k]] || {})[attr] = v;
            }
          });
        });
        relayouts.forEach(function (o) { Object.keys(o).forEach(function (c) { layout[c] = o[c]; }); });
        var indices = Object.keys(porCurva).map(Number).sort(function (x, y) { return x - y; });
        var attrs = {};
        indices.forEach(function (ix) { Object.keys(porCurva[ix]).forEach(function (n) { attrs[n] = true; }); });
        var update = {};
        Object.keys(attrs).forEach(function (n) { update[n] = indices.map(function (ix) { return porCurva[ix][n]; }); });
        var temDados = indices.length > 0, temLayout = Object.keys(layout).length > 0;
        return { indices: temDados ? indices : undefined, update: update, layout: layout,
                 temDados: temDados, temLayout: temLayout, vazio: !temDados && !temLayout };
      },
    };
  }

  function aplicarLote(Plotly, gd, lote) {
    var r = lote.calcular(gd.data.length);
    if (r.vazio) return Promise.resolve();
    if (r.temDados && r.temLayout) return Plotly.update(gd, r.update, r.layout, r.indices);
    if (r.temDados) return Plotly.restyle(gd, r.update, r.indices);
    return Plotly.relayout(gd, r.layout);
  }

  // ------------------------------------------------------------------ legenda lembrada (Tesler)
  // atual: visible de cada curva no gráfico (true, false, 'legendonly' ou undefined); permitido: o que os controles
  // (camadas, textura...) deixam ver; ocultas: curvas que o usuário escondeu pela legenda (lista de índices).
  // O que o usuário escondeu continua escondido mesmo se um controle desliga e religa a camada.
  function visibilidadeFinal(args) {
    var ocultas = {}, i;
    (args.ocultas || []).forEach(function (ix) { ocultas[ix] = true; });
    var visible = [];
    for (i = 0; i < args.atual.length; i++) {
      var v = args.atual[i];
      if (v === 'legendonly') ocultas[i] = true;
      else if (v === true || v === undefined) delete ocultas[i];   // usuário religou (ou nunca escondeu)
      visible.push(args.permitido[i] ? (ocultas[i] ? 'legendonly' : true) : false);
    }
    return { visible: visible, ocultas: Object.keys(ocultas).map(Number).sort(function (x, y) { return x - y; }) };
  }

  // ------------------------------------------------------------------ configuração: contar alterados e lembrar (Tesler)
  function ehObjeto(x) { return x !== null && typeof x === 'object' && !Array.isArray(x); }
  function clonar(x) { return JSON.parse(JSON.stringify(x)); }

  function contarAlterados(estado, padrao) {
    var n = 0;
    Object.keys(padrao).forEach(function (k) {
      if (ehObjeto(padrao[k])) n += contarAlterados(ehObjeto(estado && estado[k]) ? estado[k] : {}, padrao[k]);
      else if (!estado || JSON.stringify(estado[k]) !== JSON.stringify(padrao[k])) n += 1;
    });
    return n;
  }

  // Só mantém o que ainda existe no padrão, com o mesmo tipo e (se houver lista de opções) um valor válido.
  // validos: { 'caminho.com.pontos': [opções] }
  function normalizarEstado(salvo, padrao, validos, prefixo) {
    prefixo = prefixo || ''; validos = validos || {};
    var out = {};
    Object.keys(padrao).forEach(function (k) {
      var caminho = prefixo + k, p = padrao[k], s = ehObjeto(salvo) ? salvo[k] : undefined;
      if (ehObjeto(p)) { out[k] = normalizarEstado(s, p, validos, caminho + '.'); return; }
      var ok = s !== undefined && typeof s === typeof p;
      if (ok && validos[caminho] && validos[caminho].indexOf(s) < 0) ok = false;
      out[k] = ok ? s : clonar(p);
    });
    return out;
  }

  function lerConfig(armazenamento, chave, padrao, validos) {
    var bruto = null;
    try { if (armazenamento) bruto = armazenamento.getItem(chave); } catch (e) { bruto = null; }
    if (bruto === null || bruto === undefined) return clonar(padrao);
    var obj = null;
    try { obj = JSON.parse(bruto); } catch (e) { return clonar(padrao); }
    return normalizarEstado(obj, padrao, validos);
  }

  function gravarConfig(armazenamento, chave, estado) {
    try { if (armazenamento) armazenamento.setItem(chave, JSON.stringify(estado)); } catch (e) { /* bloqueado: segue sem lembrar */ }
  }

  // ------------------------------------------------------------------ legenda própria (Fitts, Miller)
  // Uma entrada por curva que aparece na legenda do Plotly; curvas escondidas do mesmo grupo (paredes, fundos)
  // entram na entrada do primeiro item visível do grupo. Ordem: legendrank (padrão 1000) e depois a ordem original.
  function corDe(t) {
    if (typeof t.color === 'string') return t.color;
    if (t.line && typeof t.line.color === 'string') return t.line.color;
    if (t.marker && typeof t.marker.color === 'string') return t.marker.color;
    return '#8A94A6';
  }
  function formaDe(t) {
    if (t.type === 'mesh3d' || t.type === 'surface') return 'area';
    if (t.mode && t.mode.indexOf('lines') < 0 && t.mode.indexOf('markers') >= 0) return 'ponto';
    return 'linha';
  }
  // Tipos de curva em que o Plotly NÃO mostra na legenda quando showlegend não foi informado.
  var SEM_LEGENDA_POR_PADRAO = { surface: 1, mesh3d: 1, cone: 1, streamtube: 1, volume: 1, isosurface: 1, heatmap: 1, contour: 1, image: 1 };
  function naLegenda(t) {
    if (t.showlegend === false) return false;
    if (t.showlegend === true) return true;
    return !SEM_LEGENDA_POR_PADRAO[t.type];
  }
  function entradasLegenda(curvas) {
    var entradas = [], porGrupo = {};
    curvas.forEach(function (t, i) {
      if (!naLegenda(t)) return;
      var e = { nome: t.name, cor: corDe(t), forma: formaDe(t), grupo: t.legendgroup || null, indices: [i],
                rank: typeof t.legendrank === 'number' ? t.legendrank : 1000, ordem: i };
      entradas.push(e);
      if (t.legendgroup && !porGrupo[t.legendgroup]) porGrupo[t.legendgroup] = e;
    });
    curvas.forEach(function (t, i) {
      if (naLegenda(t) || !t.legendgroup) return;
      var e = porGrupo[t.legendgroup];
      if (e && e.indices.indexOf(i) < 0) e.indices.push(i);
    });
    entradas.sort(function (a, b) { return a.rank - b.rank || a.ordem - b.ordem; });
    return entradas;
  }

  return { novoLote: novoLote, aplicarLote: aplicarLote, visibilidadeFinal: visibilidadeFinal,
           contarAlterados: contarAlterados, normalizarEstado: normalizarEstado, lerConfig: lerConfig,
           gravarConfig: gravarConfig, entradasLegenda: entradasLegenda };
});
