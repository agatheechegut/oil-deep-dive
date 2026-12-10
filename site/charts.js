/* Graphiques en SVG, sans dépendance : lignes (dates, semaines ou catégories), bande min-max,
   nuage de points étiqueté. Survol avec réticule et infobulle, légende dès deux séries,
   tableau des données sous chaque graphique. */
const Charts = (() => {
  const NS = 'http://www.w3.org/2000/svg';
  const MOIS = ['janv.', 'févr.', 'mars', 'avr.', 'mai', 'juin', 'juil.', 'août', 'sept.', 'oct.', 'nov.', 'déc.'];
  const el = (tag, attrs = {}, parent) => {
    const e = document.createElementNS(NS, tag);
    for (const [k, v] of Object.entries(attrs)) e.setAttribute(k, v);
    if (parent) parent.appendChild(e);
    return e;
  };
  const css = v => getComputedStyle(document.documentElement).getPropertyValue(v).trim();
  const nf = (v, d = 2) => {
    if (v == null || Number.isNaN(v)) return '—';
    const t = v.toLocaleString('fr-FR', {minimumFractionDigits: d, maximumFractionDigits: d});
    return (/^-0(,0+)?$/.test(t) ? t.slice(1) : t).replace(/^-/, '−');   // pas de « −0,0 »
  };
  const esc = v => String(v ?? '').replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
  const dateFr = iso => { const [y, m, d] = iso.split('-').map(Number); return `${d === 1 ? '1er' : d} ${MOIS[m - 1]} ${y}`; };

  function niceTicks(lo, hi, n = 5) {
    if (lo === hi) { lo -= 1; hi += 1; }
    const span = hi - lo, step0 = span / n, mag = 10 ** Math.floor(Math.log10(step0));
    const step = [1, 2, 2.5, 5, 10].map(k => k * mag).find(s => span / s <= n) || 10 * mag;
    const a = Math.floor(lo / step + 1e-9) * step, b = Math.ceil(hi / step - 1e-9) * step, out = [];
    for (let v = a; v <= b + step / 2; v += step) out.push(+v.toFixed(10));
    return {ticks: out, step};
  }

  function xMapper(xType, allX, categories) {
    if (xType === 'date') {
      const t = s => Date.parse(s + 'T00:00:00Z');
      const xs = allX.map(t);
      return {lo: Math.min(...xs), hi: Math.max(...xs), v: t};
    }
    if (xType === 'cat') return {lo: 0, hi: Math.max(categories.length - 1, 1), v: c => categories.indexOf(c)};
    return {lo: Math.min(...allX), hi: Math.max(...allX), v: x => x};
  }

  function xTicks(xType, lo, hi, categories, width) {
    const max = Math.max(2, Math.floor(width / 95));
    if (xType === 'date') {
      const days = (hi - lo) / 864e5, out = [];
      const stepM = days > 900 ? 6 : days > 400 ? 3 : days > 150 ? 2 : 1;
      const d = new Date(lo); d.setUTCDate(1); d.setUTCMonth(d.getUTCMonth() + 1);
      while (d.getTime() <= hi) {
        if (d.getUTCMonth() % stepM === 0) out.push([d.getTime(), `${MOIS[d.getUTCMonth()]} ${String(d.getUTCFullYear()).slice(2)}`]);
        d.setUTCMonth(d.getUTCMonth() + 1);
      }
      const k = Math.ceil(out.length / max);
      return out.filter((_, i) => i % k === 0);
    }
    if (xType === 'week') return [[1, 'janv.'], [9, 'mars'], [18, 'mai'], [27, 'juil.'], [36, 'sept.'], [44, 'nov.']];
    if (xType === 'cat') {
      const k = Math.max(1, Math.ceil(categories.length / max));
      return categories.map((c, i) => [i, c]).filter((_, i) => i % k === 0);
    }
    return niceTicks(lo, hi, max).ticks.filter(v => v >= lo - 1e-9 && v <= hi + 1e-9).map(v => [v, nf(v, 0)]);
  }

  function table(container, cfg) {
    const det = document.createElement('details');
    det.className = 'data';
    const xs = [...new Set(cfg.series.flatMap(s => s.data.map(p => p[0])))];
    if (cfg.xType === 'date') xs.sort();
    const maps = cfg.series.map(s => new Map(s.data));
    const rows = xs.slice(-400).reverse().map(x => `<tr><td>${cfg.xType === 'date' ? dateFr(x) : esc(x)}</td>${
      maps.map(m => `<td class="r">${nf(m.get(x), cfg.decimals ?? 2)}</td>`).join('')}</tr>`).join('');
    det.innerHTML = `<summary>Voir les données${xs.length > 400 ? ' (400 dernières lignes)' : ''}</summary><div class="scroll"><table>
      <thead><tr><th>${esc(cfg.xLabel || 'Date')}</th>${cfg.series.map(s => `<th class="r">${esc(s.name)}</th>`).join('')}</tr></thead>
      <tbody>${rows}</tbody></table></div>`;
    container.appendChild(det);
  }

  function line(container, cfg) {
    container.innerHTML = '';
    const series = cfg.series.filter(s => s.data && s.data.length);
    if (!series.length) { container.innerHTML = '<div class="empty">Pas encore de données pour ce graphique.</div>'; return; }
    if (series.length > 1 || cfg.band) {
      const lg = document.createElement('div');
      lg.className = 'legend';
      lg.innerHTML = (cfg.band ? `<span><i class="sw" style="background:${css(cfg.band.color || '--s1-wash')}"></i>${esc(cfg.band.name)}</span>` : '') +
        series.map(s => `<span><i class="key" style="background:${css(s.color)}"></i>${esc(s.name)}</span>`).join('');
      container.appendChild(lg);
    }
    const box = document.createElement('div');
    box.className = 'chart';
    container.appendChild(box);
    const tip = document.createElement('div');
    tip.className = 'tipbox';
    box.appendChild(tip);
    const H = cfg.height || 260, m = {t: 10, r: 14, b: 26, l: 46};

    const draw = () => {
      box.querySelector('svg')?.remove();
      const W = Math.max(280, box.clientWidth);
      const svg = el('svg', {viewBox: `0 0 ${W} ${H}`, role: 'img', 'aria-label': cfg.title || ''});
      box.insertBefore(svg, tip);
      const allX = series.flatMap(s => s.data.map(p => p[0])).concat(cfg.band ? cfg.band.upper.map(p => p[0]) : []);
      const xm = xMapper(cfg.xType === 'week' ? 'num' : cfg.xType, allX, cfg.categories || []);
      if (cfg.xType === 'week') { xm.lo = 1; xm.hi = 52; }
      let ys = series.flatMap(s => s.data.map(p => p[1])).concat(cfg.band ? [...cfg.band.lower, ...cfg.band.upper].map(p => p[1]) : []);
      let lo = Math.min(...ys), hi = Math.max(...ys);
      if (cfg.zero) { lo = Math.min(lo, 0); hi = Math.max(hi, 0); }
      const pad = (hi - lo) * 0.02 || 1;
      const {ticks} = niceTicks(lo === 0 ? 0 : lo - pad, hi === 0 ? 0 : hi + pad, Math.max(3, Math.floor(H / 55)));
      const y0 = ticks[0], y1 = ticks[ticks.length - 1];
      const X = x => m.l + (xm.v(x) - xm.lo) / ((xm.hi - xm.lo) || 1) * (W - m.l - m.r);
      const Xn = n => m.l + (n - xm.lo) / ((xm.hi - xm.lo) || 1) * (W - m.l - m.r);
      const Y = v => m.t + (y1 - v) / ((y1 - y0) || 1) * (H - m.t - m.b);
      const g = el('g', {}, svg);
      for (const t of ticks) {
        el('line', {x1: m.l, x2: W - m.r, y1: Y(t), y2: Y(t), class: t === 0 && y0 < 0 ? 'zero' : 'gridl'}, g);
        el('text', {x: m.l - 8, y: Y(t) + 4, 'text-anchor': 'end'}, g).textContent = nf(t, cfg.tickDecimals ?? (Math.abs(y1 - y0) < 5 ? 1 : 0));
      }
      for (const [v, lab] of xTicks(cfg.xType, xm.lo, xm.hi, cfg.categories || [], W)) {
        el('text', {x: Xn(v), y: H - 6, 'text-anchor': 'middle'}, g).textContent = lab;
      }
      if (cfg.band) {
        const up = cfg.band.upper, dn = [...cfg.band.lower].reverse();
        const d = 'M' + up.map(p => `${X(p[0])},${Y(p[1])}`).join('L') + 'L' + dn.map(p => `${X(p[0])},${Y(p[1])}`).join('L') + 'Z';
        el('path', {d, fill: css(cfg.band.color || '--s1-wash'), stroke: 'none'}, g);
      }
      for (const s of series) {
        const pts = s.data.map(p => `${X(p[0]).toFixed(1)},${Y(p[1]).toFixed(1)}`);
        el('path', {d: 'M' + pts.join('L'), class: 'ln', stroke: css(s.color), 'stroke-width': s.width || 2,
          'stroke-opacity': s.faint ? 0.55 : 1}, g);
        if (s.markers) for (const p of s.data) el('circle', {cx: X(p[0]), cy: Y(p[1]), r: 4, class: 'dot', fill: css(s.color)}, g);
        if (s.endLabel) {
          const p = s.data[s.data.length - 1];
          el('circle', {cx: X(p[0]), cy: Y(p[1]), r: 4, class: 'dot', fill: css(s.color)}, g);
        }
      }
      // survol
      const cross = el('line', {y1: m.t, y2: H - m.b, class: 'cross', visibility: 'hidden'}, g);
      const dots = series.map(s => el('circle', {r: 4.5, class: 'dot', fill: css(s.color), visibility: 'hidden'}, g));
      const maps = series.map(s => new Map(s.data.map(p => [p[0], p[1]])));
      const bandMaps = cfg.band ? [new Map(cfg.band.lower), new Map(cfg.band.upper)] : null;
      const xsAll = [...new Set(series.flatMap(s => s.data.map(p => p[0])))].sort((a, b) => xm.v(a) - xm.v(b));
      const hit = el('rect', {x: m.l, y: m.t, width: W - m.l - m.r, height: H - m.t - m.b, fill: 'transparent'}, svg);
      const move = ev => {
        const r = svg.getBoundingClientRect(), px = (ev.clientX - r.left) * W / r.width;
        let best = xsAll[0], bd = Infinity;
        for (const x of xsAll) { const d = Math.abs(X(x) - px); if (d < bd) { bd = d; best = x; } }
        cross.setAttribute('x1', X(best)); cross.setAttribute('x2', X(best)); cross.setAttribute('visibility', 'visible');
        let html = `<b>${cfg.xType === 'date' ? dateFr(best) : cfg.xFormat ? cfg.xFormat(best) : esc(best)}</b>`;
        series.forEach((s, i) => {
          const v = maps[i].get(best);
          dots[i].setAttribute('visibility', v == null ? 'hidden' : 'visible');
          if (v != null) { dots[i].setAttribute('cx', X(best)); dots[i].setAttribute('cy', Y(v)); }
          html += `<div><i class="key" style="background:${css(s.color)}"></i>${esc(s.name)} : <span class="num">${nf(v, cfg.decimals ?? 2)}</span> ${esc(cfg.unit || '')}</div>`;
        });
        if (bandMaps && bandMaps[0].has(best)) html += `<div>${esc(cfg.band.name)} : ${nf(bandMaps[0].get(best), cfg.decimals ?? 2)} à ${nf(bandMaps[1].get(best), cfg.decimals ?? 2)}</div>`;
        tip.innerHTML = html;
        const left = (X(best) / W) * r.width;
        tip.style.left = Math.min(Math.max(0, left + 12), r.width - tip.offsetWidth) + 'px';
        tip.style.top = '8px';
        tip.classList.add('on');
      };
      hit.addEventListener('pointermove', move);
      hit.addEventListener('pointerleave', () => { tip.classList.remove('on'); cross.setAttribute('visibility', 'hidden'); dots.forEach(d => d.setAttribute('visibility', 'hidden')); });
    };
    draw();
    new ResizeObserver(() => draw()).observe(box);
    if (cfg.table !== false) table(container, {...cfg, series});
  }

  function scatter(container, cfg) {
    container.innerHTML = '';
    const box = document.createElement('div');
    box.className = 'chart';
    container.appendChild(box);
    const tip = document.createElement('div');
    tip.className = 'tipbox';
    box.appendChild(tip);
    const H = cfg.height || 300, m = {t: 14, r: 20, b: 40, l: 50};
    const draw = () => {
      box.querySelector('svg')?.remove();
      const W = Math.max(280, box.clientWidth);
      const svg = el('svg', {viewBox: `0 0 ${W} ${H}`, role: 'img', 'aria-label': cfg.title || ''});
      box.insertBefore(svg, tip);
      const xs = niceTicks(cfg.xMin ?? 0, Math.max(...cfg.points.map(p => p.x)) * 1.05, 5).ticks;
      const ys = niceTicks(cfg.yMin ?? 0, Math.max(...cfg.points.map(p => p.y)) * 1.08, 5).ticks;
      const X = v => m.l + (v - xs[0]) / (xs[xs.length - 1] - xs[0]) * (W - m.l - m.r);
      const Y = v => m.t + (ys[ys.length - 1] - v) / (ys[ys.length - 1] - ys[0]) * (H - m.t - m.b);
      const g = el('g', {}, svg);
      for (const t of ys) { el('line', {x1: m.l, x2: W - m.r, y1: Y(t), y2: Y(t), class: 'gridl'}, g); el('text', {x: m.l - 8, y: Y(t) + 4, 'text-anchor': 'end'}, g).textContent = nf(t, 0); }
      for (const t of xs) el('text', {x: X(t), y: H - 22, 'text-anchor': 'middle'}, g).textContent = nf(t, 0);
      el('text', {x: (m.l + W - m.r) / 2, y: H - 4, 'text-anchor': 'middle'}, g).textContent = cfg.xLabel;
      el('text', {x: 12, y: m.t + (H - m.t - m.b) / 2, transform: `rotate(-90 12 ${m.t + (H - m.t - m.b) / 2})`, 'text-anchor': 'middle'}, g).textContent = cfg.yLabel;
      for (const p of cfg.points) {
        const c = el('circle', {cx: X(p.x), cy: Y(p.y), r: 6, class: 'dot', fill: css(p.color || '--s1')}, g);
        const t = el('text', {x: X(p.x) + (p.dx ?? 9), y: Y(p.y) + (p.dy ?? 4), 'text-anchor': p.anchor || 'start'}, g);
        t.textContent = p.label;
        t.style.fill = css('--ink');
        c.addEventListener('pointerenter', () => {
          tip.innerHTML = `<b>${esc(p.label)}</b>${esc(cfg.xLabel)} : ${nf(p.x, 0)}<br>${esc(cfg.yLabel)} : ${nf(p.y, 1)}`;
          const r = svg.getBoundingClientRect();
          tip.style.left = Math.min(X(p.x) / W * r.width + 10, r.width - 180) + 'px';
          tip.style.top = Math.max(0, Y(p.y) / H * r.height - 50) + 'px';
          tip.classList.add('on');
        });
        c.addEventListener('pointerleave', () => tip.classList.remove('on'));
      }
    };
    draw();
    new ResizeObserver(() => draw()).observe(box);
  }

  /* Barres verticales autour de zéro (soldes, variations). Les catégories marquées « forecast »
     sont hachurées : prévision, pas une donnée observée. */
  function bars(container, cfg) {
    container.innerHTML = '';
    const items = cfg.items.filter(i => i.value != null);
    if (!items.length) { container.innerHTML = '<div class="empty">Pas encore de données pour ce graphique.</div>'; return; }
    if (cfg.legend) {
      const lg = document.createElement('div');
      lg.className = 'legend';
      lg.innerHTML = cfg.legend.map(l => `<span><i class="sw${l.hatch ? ' hatch' : ''}" style="background-color:${css(l.color)}"></i>${esc(l.name)}</span>`).join('');
      container.appendChild(lg);
    }
    const box = document.createElement('div');
    box.className = 'chart';
    container.appendChild(box);
    const tip = document.createElement('div');
    tip.className = 'tipbox';
    box.appendChild(tip);
    const H = cfg.height || 240, m = {t: 10, r: 10, b: 26, l: 46};
    const draw = () => {
      box.querySelector('svg')?.remove();
      const W = Math.max(280, box.clientWidth);
      const svg = el('svg', {viewBox: `0 0 ${W} ${H}`, role: 'img', 'aria-label': cfg.title || ''});
      box.insertBefore(svg, tip);
      const defs = el('defs', {}, svg);
      const vs = items.map(i => i.value);
      const {ticks} = niceTicks(Math.min(0, ...vs), Math.max(0, ...vs), Math.max(3, Math.floor(H / 55)));
      const y0 = ticks[0], y1 = ticks[ticks.length - 1];
      const Y = v => m.t + (y1 - v) / ((y1 - y0) || 1) * (H - m.t - m.b);
      const g = el('g', {}, svg);
      for (const t of ticks) {
        el('line', {x1: m.l, x2: W - m.r, y1: Y(t), y2: Y(t), class: t === 0 ? 'zero' : 'gridl'}, g);
        el('text', {x: m.l - 8, y: Y(t) + 4, 'text-anchor': 'end'}, g).textContent = nf(t, cfg.tickDecimals ?? 1);
      }
      const n = items.length, slot = (W - m.l - m.r) / n, bw = Math.max(4, Math.min(42, slot - 2));
      const k = Math.max(1, Math.ceil(n / Math.floor((W - m.l) / 70)));
      items.forEach((it, i) => {
        const x = m.l + i * slot + (slot - bw) / 2, v = it.value;
        const top = Y(Math.max(v, 0)), h = Math.max(1, Math.abs(Y(v) - Y(0)));
        const color = css(v >= 0 ? (cfg.colorPos || '--s1') : (cfg.colorNeg || '--s2'));
        const r = Math.min(4, bw / 2, h / 2);
        // extrémité arrondie côté donnée, base droite sur l'axe zéro
        const d = v >= 0
          ? `M${x},${top + h}V${top + r}Q${x},${top} ${x + r},${top}H${x + bw - r}Q${x + bw},${top} ${x + bw},${top + r}V${top + h}Z`
          : `M${x},${top}V${top + h - r}Q${x},${top + h} ${x + r},${top + h}H${x + bw - r}Q${x + bw},${top + h} ${x + bw},${top + h - r}V${top}Z`;
        const bar = el('path', {d, fill: color}, g);
        if (it.forecast) {
          const pid = 'hatch-' + (cfg.id || 'b') + '-' + i;
          const pp = el('pattern', {id: pid, width: 6, height: 6, patternUnits: 'userSpaceOnUse', patternTransform: 'rotate(45)'}, defs);
          el('rect', {width: 6, height: 6, fill: color, 'fill-opacity': 0.35}, pp);
          el('line', {x1: 0, y1: 0, x2: 0, y2: 6, stroke: color, 'stroke-width': 3}, pp);
          bar.setAttribute('fill', `url(#${pid})`);
        }
        if (i % k === 0) el('text', {x: x + bw / 2, y: H - 6, 'text-anchor': 'middle'}, g).textContent = it.label;
        const hit = el('rect', {x: m.l + i * slot, y: m.t, width: slot, height: H - m.t - m.b, fill: 'transparent'}, svg);
        hit.addEventListener('pointerenter', () => {
          tip.innerHTML = `<b>${esc(it.label)}${it.forecast ? ' (prévision)' : ''}</b>${esc(cfg.valueLabel || '')} : <span class="num">${nf(v, cfg.decimals ?? 2)}</span> ${esc(cfg.unit || '')}${it.note ? `<br>${esc(it.note)}` : ''}`;
          const rr = svg.getBoundingClientRect();
          tip.style.left = Math.min(Math.max(0, (x + bw) / W * rr.width + 8), rr.width - tip.offsetWidth) + 'px';
          tip.style.top = '8px';
          tip.classList.add('on');
        });
        hit.addEventListener('pointerleave', () => tip.classList.remove('on'));
      });
    };
    draw();
    new ResizeObserver(() => draw()).observe(box);
    if (cfg.table !== false) table(container, {xLabel: cfg.xLabel || 'Période', decimals: cfg.decimals, xType: 'cat',
      series: [{name: cfg.valueLabel || 'Valeur', data: items.map(i => [i.label + (i.forecast ? ' (prévision)' : ''), i.value])}]});
  }

  /* Barres horizontales classées (producteurs, détroits) : étiquette et valeur écrites en clair. */
  function hbars(container, cfg) {
    const rows = cfg.rows.filter(r => r.value != null);
    if (!rows.length) { container.innerHTML = '<div class="empty">Pas encore de données.</div>'; return; }
    const max = Math.max(...rows.map(r => Math.abs(r.value))) || 1;
    container.innerHTML = `<div class="hbars">${rows.map(r => `<div class="hb"><div class="hl">${esc(r.label)}</div>
      <div class="ht"><span style="width:${(Math.abs(r.value) / max * 100).toFixed(1)}%;background:${css(r.color || cfg.color || '--s1')}"></span></div>
      <div class="hv num">${nf(r.value, cfg.decimals ?? 2)}<small> ${esc(cfg.unit || '')}</small>${r.sub ? `<div class="hs">${esc(r.sub)}</div>` : ''}</div></div>`).join('')}</div>`;
  }

  return {line, scatter, bars, hbars, nf, esc, dateFr, css};
})();
