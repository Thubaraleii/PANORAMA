/* Legenda HTML das telas 3D do Taió (Panorama 3D e Modelo 3D), no lugar da legenda do Plotly.
 * Fitts: cada linha é um botão de 28 px de altura (a do Plotly tem 19 px); Miller: o painel recolhe e mostra "ligadas/total";
 * Tesler: o que o usuário escondeu continua escondido (quem guarda o estado é a tela, via UX.visibilidadeFinal).
 * Código de navegador (usa document); a lógica pura que o alimenta (UX.entradasLegenda) é testada no Node. */
(function (raiz) {
  'use strict';
  var CSS =
    '#ux-legenda{position:fixed;left:10px;z-index:900;min-width:176px;max-width:260px;max-height:calc(100vh - 150px);overflow-y:auto;' +
    'background:var(--barra-bg,var(--painel,#2D0A4A));color:var(--barra-txt,var(--txt,#E8EAF0));border:1px solid var(--ac,#13BBE6);' +
    'border-radius:6px;font:12px/1.2 system-ui,sans-serif}' +
    '#ux-legenda summary{display:flex;align-items:center;justify-content:space-between;gap:10px;min-height:28px;padding:0 8px;cursor:pointer;' +
    'list-style:none;font-weight:600;text-transform:uppercase;font-size:10px;letter-spacing:.06em;user-select:none}' +
    '#ux-legenda summary::-webkit-details-marker{display:none}' +
    '#ux-legenda summary::before{content:"▸";color:var(--ac,#13BBE6);margin-right:2px}' +
    '#ux-legenda[open] summary::before{content:"▾"}' +
    '#ux-legenda summary .cont{margin-left:auto;font-weight:400;opacity:.7}' +
    '#ux-legenda .item{display:flex;align-items:center;gap:8px;width:100%;min-height:28px;padding:0 8px;border:0;background:transparent;' +
    'color:inherit;font:inherit;text-align:left;cursor:pointer}' +
    '#ux-legenda .item:hover{background:rgba(127,127,127,.18)}' +
    '#ux-legenda .item.off{opacity:.45;text-decoration:line-through}' +
    '#ux-legenda .sw{flex:none;display:inline-block;background:var(--c)}' +
    '#ux-legenda .sw.area{width:12px;height:12px;border-radius:2px}' +
    '#ux-legenda .sw.linha{width:16px;height:4px;border-radius:2px}' +
    '#ux-legenda .sw.ponto{width:9px;height:9px;border-radius:50%;margin:0 3px}';

  // o: {entradas, pai, topo():px, existe(entrada):bool, oculta(entrada):bool, alternar(entrada), aberta:bool}
  function montar(o) {
    if (!document.getElementById('ux-legenda-css')) {
      var st = document.createElement('style'); st.id = 'ux-legenda-css'; st.textContent = CSS; document.head.appendChild(st);
    }
    var caixa = document.createElement('details'); caixa.id = 'ux-legenda'; caixa.open = o.aberta !== false;
    var sum = document.createElement('summary');
    var tit = document.createElement('span'); tit.textContent = 'Legenda';
    var cont = document.createElement('span'); cont.className = 'cont';
    sum.appendChild(tit); sum.appendChild(cont); caixa.appendChild(sum);
    var lista = document.createElement('div'); caixa.appendChild(lista);
    o.pai.appendChild(caixa);

    function posicionar() { caixa.style.top = Math.round(o.topo() + 10) + 'px'; }
    function renderizar() {
      lista.textContent = '';
      var ligadas = 0, total = 0;
      o.entradas.forEach(function (e) {
        if (!o.existe(e)) return;   // curva escondida por um controle (camada desligada): o Plotly também não a listava
        var off = o.oculta(e); total++; if (!off) ligadas++;
        var b = document.createElement('button'); b.type = 'button'; b.className = 'item' + (off ? ' off' : '');
        b.setAttribute('aria-pressed', String(!off));
        var sw = document.createElement('i'); sw.className = 'sw ' + e.forma; sw.style.setProperty('--c', e.cor);
        var nm = document.createElement('span'); nm.textContent = e.nome;
        b.appendChild(sw); b.appendChild(nm);
        b.onclick = function () { o.alternar(e); renderizar(); };
        lista.appendChild(b);
      });
      cont.textContent = ligadas + '/' + total;
    }
    posicionar(); renderizar();
    window.addEventListener('resize', posicionar);
    if (window.ResizeObserver && o.observar) new ResizeObserver(posicionar).observe(o.observar);
    return { renderizar: renderizar, posicionar: posicionar, caixa: caixa };
  }

  raiz.UXLegenda = { montar: montar };
})(typeof self !== 'undefined' ? self : this);
