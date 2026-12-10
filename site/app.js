{
const {line, scatter, nf, esc, dateFr, css} = Charts;
const $ = s => document.querySelector(s);
const SOURCE_URL = {
  eia: 'https://www.eia.gov/opendata/', yahoo: 'https://finance.yahoo.com/',
  carburants: 'https://www.data.gouv.fr/datasets/prix-des-carburants-en-france-flux-instantane-v2-amelioree/informations',
  platts: 'https://spglobal.com/commodityinsights/en/our-methodology/price-assessments/oil/dated-brent-price-assessment-explained',
};
let M = null, N = null, RUN = null;

/* ---------- utilitaires ---------- */
const load = u => fetch(u, {cache: 'no-store'}).then(r => (r.ok ? r.json() : null)).catch(() => null);
const lastOf = s => (s && s.length ? s[s.length - 1] : null);
const fr = (v, d = 2) => nf(v, d);
const signed = (v, d = 2) => v == null ? '—' : (v > 0 ? '+' : '') + nf(v, d);
const dayFr = iso => iso ? dateFr(iso.slice(0, 10)) : '—';
const MOIS_LONG = ['janvier', 'février', 'mars', 'avril', 'mai', 'juin', 'juillet', 'août', 'septembre', 'octobre', 'novembre', 'décembre'];
const monthFr = ym => `${MOIS_LONG[+ym.slice(5, 7) - 1]} ${ym.slice(0, 4)}`;
function changeOver(s, days) {
  const l = lastOf(s);
  if (!l) return null;
  const cut = new Date(Date.parse(l[0]) - days * 864e5).toISOString().slice(0, 10);
  let prev = null;
  for (const p of s) { if (p[0] <= cut) prev = p; else break; }
  return prev ? l[1] - prev[1] : null;
}
const sinceMonths = (s, months) => {
  if (!s || !s.length || !months) return s || [];
  const end = Date.parse(lastOf(s)[0]);
  const cut = new Date(end - months * 30.44 * 864e5).toISOString().slice(0, 10);
  return s.filter(p => p[0] >= cut);
};
const src = (label, url, date) => `<div class="src">Source : <a href="${esc(url)}" target="_blank" rel="noopener">${esc(label)}</a>${date ? `, données au ${dayFr(date)}` : ''}.</div>`;
const tile = (lab, val, unit, delta = '', word = false) => `<div class="tile"><div class="lab">${esc(lab)}</div><div class="val${word ? ' word' : ''}">${val}<small>${esc(unit)}</small></div>${delta ? `<div class="delta">${delta}</div>` : ''}</div>`;
const dir = v => v == null ? '' : v > 0 ? 'up' : v < 0 ? 'down' : '';
const SHAPE = {backwardation: 'Backwardation', contango: 'Contango', plate: 'Plate'};
const seg = (name, options, current) => `<div class="seg" role="group" data-seg="${name}">${options.map(([v, l]) =>
  `<button data-v="${v}" aria-pressed="${v == current}">${esc(l)}</button>`).join('')}</div>`;
function bindSeg(root, name, cb) {
  root.querySelector(`[data-seg="${name}"]`)?.addEventListener('click', e => {
    const b = e.target.closest('button');
    if (!b) return;
    b.parentElement.querySelectorAll('button').forEach(x => x.setAttribute('aria-pressed', x === b));
    cb(b.dataset.v);
  });
}
const RANGES = [['6', '6 mois'], ['12', '1 an'], ['36', '3 ans']];

/* ---------- navigation (deux niveaux : groupes, puis pages du groupe) ---------- */
const GROUPS = [
  ['Marché', [['apercu', 'Aperçu'], ['prix', 'Prix et courbe'], ['spreads', 'Spreads'], ['mouvements', 'Mouvements du jour'], ['previsions', 'Prévisions et saisonnalité']]],
  ['Fondamentaux', [['offre', 'Offre et demande'], ['clients', 'Qui achète à qui'], ['flux', 'Flux et détroits'], ['stocks', 'Stocks'], ['qualites', 'Qualités et marchés']]],
  ['Chaîne', [['pompe', 'Du puits à la pompe'], ['transmission', 'Transmission'], ['entreprises', 'Entreprises']]],
  ['Desk', [['positions', 'Positions et corrélations'], ['desk', 'Trade finance'], ['risques', 'Risques'], ['outils', 'Outils']]],
  ['Histoire', [['rejeux', 'Rejeux de crises']]],
  ['Infos', [['news', 'News'], ['calendrier', 'Calendrier'], ['methode', 'Méthode et sources']]],
];
const VIEWS = GROUPS.flatMap(g => g[1].map(v => v[0]));
const groupOf = v => GROUPS.find(g => g[1].some(x => x[0] === v));
const rendered = new Set();
function route() {
  const v = VIEWS.includes(location.hash.slice(1)) ? location.hash.slice(1) : 'apercu';
  const g = groupOf(v);
  $('#groups').innerHTML = GROUPS.map(([name, views]) => `<button class="grp" role="tab" data-view="${views[0][0]}" aria-selected="${name === g[0]}">${esc(name)}</button>`).join('');
  $('#subtabs').innerHTML = g[1].map(([id, label]) => `<button class="tab" role="tab" data-view="${id}" aria-selected="${id === v}">${esc(label)}</button>`).join('');
  VIEWS.forEach(x => { const s = $('#v-' + x); if (s) s.hidden = x !== v; });
  if (M && !rendered.has(v)) { rendered.add(v); RENDER[v]($('#v-' + v)); }
  window.scrollTo({top: 0});
}
document.addEventListener('click', e => { const b = e.target.closest('.grp, .tab'); if (b?.dataset.view) location.hash = b.dataset.view; });
addEventListener('hashchange', route);
$('#theme').addEventListener('click', () => {
  const cur = document.documentElement.dataset.theme;
  const next = cur === 'light' ? 'dark' : cur === 'dark' ? '' : 'light';
  if (next) document.documentElement.dataset.theme = next; else delete document.documentElement.dataset.theme;
  try { localStorage.setItem('theme', next); } catch (e) {}
  rendered.clear(); route();
});
try { const t = localStorage.getItem('theme'); if (t) document.documentElement.dataset.theme = t; } catch (e) {}

/* ---------- vues ---------- */
const RENDER = {
  apercu(root) {
    const p = M.prices, b = lastOf(p.brent_spot), w = lastOf(p.wti_spot), bw = lastOf(M.spreads.brent_wti);
    const bm = M.curves.brent?.metrics || {}, st = M.stocks.crude.latest, c3 = lastOf(M.spreads.cracks.c321);
    const g = M.pump.fuels.gazole, sm = M.spreads.brent_wti_same_month;
    const chB = changeOver(p.brent_spot, 7), chW = changeOver(p.wti_spot, 7);
    const errs = M.sources.filter(s => s.status === 'erreur' && !s.optional).length, part = M.sources.filter(s => s.status === 'partiel').length, okN = M.sources.filter(s => s.status === 'ok').length;
    const ev = (N?.events || []).slice(0, 3);
    root.innerHTML = `<div class="head"><h1>Le marché du pétrole, du puits à la pompe</h1>
      <p class="lede">Prix, courbe, spreads, stocks et prix à la pompe calculés chaque jour à partir de sources publiques. Chaque chiffre garde sa source et sa date ; les news sont vérifiées avant d'être analysées.</p>
      <div class="stamp">Mis à jour le ${dayFr(M.updated)}.</div></div>
      <div class="tiles">
        ${tile('Brent spot', b ? fr(b[1]) : '—', ' $/b', chB != null ? `<span class="${dir(chB)}">${signed(chB)} $</span> sur une semaine` : '')}
        ${tile('WTI spot', w ? fr(w[1]) : '—', ' $/b', chW != null ? `<span class="${dir(chW)}">${signed(chW)} $</span> sur une semaine` : '')}
        ${tile('Brent − WTI spot', bw ? fr(bw[1]) : '—', ' $/b', sm ? `${fr(sm.spread)} $/b à terme, même échéance` : bw ? `au ${dayFr(bw[0])}` : '')}
        ${tile('Courbe du Brent', bm.shape ? SHAPE[bm.shape] : '—', '', bm.m1_m6 != null ? `M1 − M6 : ${signed(bm.m1_m6)} $/b` : '', true)}
        ${tile('Stocks de brut US', st ? fr(st.value, 1) : '—', ' Mb', st && st.dev != null ? `${signed(st.dev, 1)} Mb face à la moyenne 5 ans` : '')}
        ${tile('Crack 3-2-1', c3 ? fr(c3[1]) : '—', ' $/b', c3 ? `NYMEX, au ${dayFr(c3[0])}` : '')}
        ${tile('Gazole en France', g ? fr(g.ttc, 3) : '—', ' €/L', g ? `dont ${fr(g.taxes_pct, 1)} % de taxes` : '')}
      </div>
      <div class="grid g2">
        <div class="card"><h2>À retenir</h2><div class="sub">Phrases écrites par le code à partir des chiffres du jour, sans modèle de langage.</div>
          ${M.highlights.length ? `<ul class="hl">${M.highlights.map(h => `<li>${esc(h)}</li>`).join('')}</ul>` : '<div class="empty">Pas encore de données.</div>'}</div>
        <div class="card"><h2>Dernières news vérifiées</h2><div class="sub">Résumées puis analysées seulement si leurs faits sont retrouvés dans les sources.</div>
          ${ev.length ? ev.map(e => `<div class="event"><div class="meta">${chip(e.event.status)} ${e.event.date ? dayFr(e.event.date) : ''}</div><h3><a href="#news">${esc(e.event.title)}</a></h3></div>`).join('')
            : '<div class="empty">Aucune news publiée pour l\'instant.</div>'}</div>
      </div>
      <div class="card" style="margin-top:16px"><h2>État des sources</h2>
        <div class="sub">${M.mode === 'test' ? 'Mode test : aucune source réelle interrogée.' : `${okN} source(s) à jour, ${part} partielle(s), ${errs} en erreur.`} <a href="#methode">Voir le détail</a>.</div></div>`;
  },

  prix(root) {
    const c = M.curves, months = [...new Set(Object.values(c).flatMap(x => x.points.map(p => p.month)))].sort();
    const MOIS = ['janv.', 'févr.', 'mars', 'avr.', 'mai', 'juin', 'juil.', 'août', 'sept.', 'oct.', 'nov.', 'déc.'];
    const ml = ym => `${MOIS[+ym.slice(5) - 1]} ${ym.slice(2, 4)}`;
    const cats = months.map(ml);
    const curveSeries = Object.entries(c).map(([k, x], i) => ({name: x.label, color: i ? '--s1' : '--s2', markers: true,
      data: x.points.map(p => [ml(p.month), p.price])}));
    const row = (k, x) => { const m = x.metrics; return `<tr><td>${esc(x.label)}</td><td class="r">${fr(m.m1)}</td><td class="r">${fr(m.m2)}</td><td class="r">${fr(m.m6)}</td><td class="r">${fr(m.m12)}</td><td class="r">${signed(m.m1_m6)}</td><td>${m.shape ? SHAPE[m.shape] : '—'}</td></tr>`; };
    root.innerHTML = `<div class="head"><h1>Prix et courbe à terme</h1><p class="lede">Le prix spot dit ce que vaut un baril aujourd'hui ; la courbe dit ce que le marché paie pour le recevoir plus tard. En backwardation, le premier mois est le plus cher : le marché manque de barils disponibles.</p></div>
      <div class="card"><h2>Brent et WTI, prix spot</h2><div class="bar">${seg('r1', RANGES, 12)}</div><div id="ch-spot"></div>${src('EIA, séries RBRTE et RWTC', SOURCE_URL.eia, lastOf(M.prices.brent_spot)?.[0])}</div>
      <div class="card" style="margin-top:16px"><h2>Courbes à terme</h2><div class="sub">Dernier cours de chaque échéance. Une échéance absente chez Yahoo Finance est sautée, jamais interpolée.</div>
        <div id="ch-curve"></div>
        <table style="margin-top:12px"><thead><tr><th>Courbe</th><th class="r">M1</th><th class="r">M2</th><th class="r">M6</th><th class="r">M12</th><th class="r">M1 − M6</th><th>Forme</th></tr></thead>
        <tbody>${Object.entries(c).map(([k, x]) => row(k, x)).join('')}</tbody></table>
        ${src('Yahoo Finance (contrats NYMEX)', SOURCE_URL.yahoo, Object.values(c)[0]?.metrics.date)}
        <div class="src">Le Brent fourni par Yahoo Finance est le contrat financier du NYMEX (BZ), proche du Brent d'ICE mais pas identique.</div></div>`;
    const drawSpot = mo => line($('#ch-spot'), {xType: 'date', unit: '$/b', title: 'Brent et WTI spot',
      series: [{name: 'Brent', color: '--s1', data: sinceMonths(M.prices.brent_spot, +mo), endLabel: true},
               {name: 'WTI', color: '--s2', data: sinceMonths(M.prices.wti_spot, +mo), endLabel: true}]});
    drawSpot(12); bindSeg(root, 'r1', drawSpot);
    line($('#ch-curve'), {xType: 'cat', categories: cats, unit: '$/b', xLabel: 'Échéance', title: 'Courbes à terme', series: curveSeries});
  },

  spreads(root) {
    const cr = M.spreads.cracks, sm = M.spreads.brent_wti_same_month;
    const cal = Object.values(M.curves);
    const hist = M.curves.brent?.history || [];
    root.innerHTML = `<div class="head"><h1>Spreads et marges de raffinage</h1><p class="lede">Un spread en dit plus qu'un prix : l'écart Brent − WTI mesure le coût pour envoyer le brut américain vers l'Europe, les cracks mesurent ce que rapporte le raffinage, les spreads calendaires mesurent la tension immédiate.</p></div>
      <div class="grid g2">
        <div class="card"><h2>Brent − WTI</h2><div class="sub">${sm ? `Sur les futures de même échéance (${monthFr(sm.month)}) : <b>${fr(sm.spread)} $/b</b> (${esc(sm.brent_symbol)} − ${esc(sm.wti_symbol)}).` : ''}</div>
          <div class="bar">${seg('r2', RANGES, 12)}</div><div id="ch-bw"></div>${src('EIA (spot, RBRTE − RWTC) et Yahoo Finance (premiers mois, BZ=F − CL=F)', SOURCE_URL.eia, lastOf(M.spreads.brent_wti)?.[0])}
          <div class="src">Les premiers mois du Brent et du WTI ne portent pas sur le même mois de livraison : l'écart de même échéance est la comparaison propre.</div></div>
        <div class="card"><h2>Cracks de raffinage (NYMEX)</h2><div class="bar">${seg('r3', RANGES, 12)}</div><div id="ch-cracks"></div>
          ${src('Yahoo Finance, calcul', SOURCE_URL.yahoo, lastOf(cr.c321)?.[0])}
          <div class="src">Crack 3-2-1 = (2 × 42 × RBOB + 42 × ULSD − 3 × WTI) / 3. Premiers mois des trois contrats : leurs échéances ne coïncident pas exactement, c'est une approximation courante.</div></div>
      </div>
      <div class="card" style="margin-top:16px"><h2>Prime du Brent physique sur le Brent à terme</h2>
        <div class="sub">Brent spot (EIA) moins Brent premier mois (NYMEX BZ). Positive, elle signale que le baril disponible tout de suite se paie plus cher que le baril papier.</div>
        <div class="bar">${seg('r4', RANGES, 12)}</div><div id="ch-prem"></div>${src('EIA et Yahoo Finance, calcul RBRTE − BZ=F', SOURCE_URL.eia, lastOf(M.spreads.physical_premium)?.[0])}</div>
      <div class="card" style="margin-top:16px"><h2>Spreads calendaires</h2><div class="sub">Positif : backwardation (le proche vaut plus que le lointain). Négatif : contango.</div>
        <table><thead><tr><th>Courbe</th><th class="r">M1 − M2</th><th class="r">M1 − M6</th><th class="r">M1 − M12</th><th>Forme</th></tr></thead>
        <tbody>${cal.map(x => `<tr><td>${esc(x.label)}</td><td class="r">${signed(x.metrics.m1_m2)}</td><td class="r">${signed(x.metrics.m1_m6)}</td><td class="r">${signed(x.metrics.m1_m12)}</td><td>${x.metrics.shape ? SHAPE[x.metrics.shape] : '—'}</td></tr>`).join('')}</tbody></table>
        <h3 style="margin-top:16px">Historique du M1 − M6 du Brent</h3><div id="ch-hist"></div>
        ${src('Yahoo Finance, relevé à chaque passage du pipeline', SOURCE_URL.yahoo)}</div>`;
    const drawBW = mo => line($('#ch-bw'), {xType: 'date', unit: '$/b', zero: true, title: 'Brent moins WTI',
      series: [{name: 'Spot (EIA)', color: '--s1', data: sinceMonths(M.spreads.brent_wti, +mo)},
               {name: 'Premiers mois à terme', color: '--s2', data: sinceMonths(M.spreads.brent_wti_futures, +mo)}]});
    const drawPrem = mo => line($('#ch-prem'), {xType: 'date', unit: '$/b', zero: true, title: 'Prime du physique',
      series: [{name: 'Brent spot − Brent M1', color: '--s1', data: sinceMonths(M.spreads.physical_premium, +mo)}]});
    const drawCr = mo => line($('#ch-cracks'), {xType: 'date', unit: '$/b', zero: true, title: 'Cracks',
      series: [{name: 'Crack 3-2-1', color: '--s1', data: sinceMonths(cr.c321, +mo)},
               {name: 'Essence (RBOB − WTI)', color: '--s2', data: sinceMonths(cr.essence, +mo)},
               {name: 'Diesel (ULSD − WTI)', color: '--s3', data: sinceMonths(cr.diesel, +mo)}]});
    drawBW(12); drawCr(12); drawPrem(12); bindSeg(root, 'r2', drawBW); bindSeg(root, 'r3', drawCr); bindSeg(root, 'r4', drawPrem);
    if (hist.length >= 5) line($('#ch-hist'), {xType: 'date', unit: '$/b', zero: true, series: [{name: 'M1 − M6', color: '--s1', data: hist.map(h => [h.date, h.m1_m6])}]});
    else $('#ch-hist').innerHTML = `<div class="empty">L'historique se construit à chaque passage du pipeline (${hist.length} relevé${hist.length > 1 ? 's' : ''} pour l'instant). Le graphique apparaît à partir de cinq.</div>`;
  },

  qualites(root) {
    const G = M.reference.grades, E = M.reference.exchanges;
    const fam = {'léger peu soufré': '--s1', 'moyen soufré': '--s2', 'lourd soufré': '--s3'};
    root.innerHTML = `<div class="head"><h1>Qualités de brut et marchés</h1><p class="lede">Il n'existe pas un pétrole mais des centaines de bruts. Plus un brut est léger (API élevé) et peu soufré, plus il donne d'essence et de diesel, et plus il vaut cher. Chaque cargaison se vend avec un différentiel contre un prix de référence.</p></div>
      <div class="grid g2">
        <div class="card"><h2>Densité et soufre des principaux bruts</h2>
          <div class="legend">${Object.entries(fam).map(([f, c]) => `<span><i class="sw" style="background:${css(c)}"></i>${esc(f)}</span>`).join('')}</div>
          <div id="ch-grades"></div><div class="src">Valeurs indicatives, à remplacer par les fiches d'analyse (assays) publiées par les producteurs.</div></div>
        <div class="card"><h2>Le Brent daté, prix physique de référence</h2>
          <p>Platts retient chaque jour le plus compétitif de six bruts : Brent, Forties, Oseberg, Ekofisk, Troll et WTI Midland. L'évaluation porte sur des cargaisons chargées de 10 jours à un mois plus tard, à la valeur de 16 h 30, heure de Londres.</p>
          <p style="margin-top:8px">Le future ICE Brent, réglé en cash, et le Brent daté physique peuvent s'écarter : en période de tension, le baril disponible tout de suite vaut plus que le baril papier.</p>
          ${src('S&P Global Platts, méthodologie du Brent daté', SOURCE_URL.platts)}</div>
      </div>
      <div class="card" style="margin-top:16px"><h2>Fiches des bruts</h2>
        <table><thead><tr><th>Brut</th><th>Origine</th><th class="r">API (°)</th><th class="r">Soufre (%)</th><th>Prix de référence</th></tr></thead>
        <tbody>${G.map(g => `<tr><td>${esc(g.name)}</td><td>${esc(g.origin)}</td><td class="r">${nf(g.api, 0)}</td><td class="r">${nf(g.sulfur_pct, 1)}</td><td>${esc(g.price_reference)}</td></tr>`).join('')}</tbody></table></div>
      <div class="card" style="margin-top:16px"><h2>Où le pétrole se traite</h2>
        <table><thead><tr><th>Contrat</th><th>Bourse</th><th>Taille</th><th>Règlement</th><th>Rôle</th></tr></thead>
        <tbody>${E.map(e => `<tr><td>${esc(e.contract)}</td><td>${esc(e.exchange)}</td><td>${esc(e.size)}</td><td>${esc(e.settlement)}</td><td>${esc(e.role)}</td></tr>`).join('')}</tbody></table></div>`;
    const place = {brent: [0, 20, 'middle'], wti: [0, -11, 'middle'], wti_midland: [-9, 4, 'end'], murban: [9, 4], arab_light: [9, -3], dubai: [9, 13], oman: [-9, 4, 'end'], urals: [0, 20, 'middle'], wcs: [-9, 4, 'end']};
    scatter($('#ch-grades'), {xLabel: 'Soufre (%)', yLabel: 'Densité API (°)', yMin: 15, height: 320,
      points: G.map(g => ({x: g.sulfur_pct, y: g.api, label: g.name, color: fam[g.family], dx: place[g.id]?.[0], dy: place[g.id]?.[1], anchor: place[g.id]?.[2]}))});
  },

  stocks(root) {
    const K = [['crude', 'Brut commercial'], ['cushing', 'Cushing'], ['spr', 'Réserve stratégique'], ['gasoline', 'Essence'], ['distillate', 'Distillats']];
    const a = M.activity;
    root.innerHTML = `<div class="head"><h1>Stocks</h1><p class="lede">Les stocks sont le thermomètre du bilan offre-demande. On les compare à la même semaine des cinq années précédentes, parce qu'ils suivent un cycle saisonnier.</p></div>
      <div class="card"><div class="bar">${seg('stk', K, 'crude')}</div><div id="stk-tiles"></div><div id="ch-stk"></div><div id="stk-src"></div></div>
      <div class="grid g2" style="margin-top:16px">
        <div class="card"><h2>${esc(a.utilisation.label)}</h2><div id="ch-util"></div>${src('EIA, série WPULEUS3', SOURCE_URL.eia, a.utilisation.latest?.[0])}</div>
        <div class="card"><h2>${esc(a.production.label)}</h2><div id="ch-prod"></div>${src('EIA, série WCRFPUS2', SOURCE_URL.eia, a.production.latest?.[0])}</div>
      </div>
      <div class="card" style="margin-top:16px"><h2>Hubs hors États-Unis</h2><p>ARA (Amsterdam, Rotterdam, Anvers), Fujairah et Singapour publient des stocks hebdomadaires repris par la presse, sans fichier gratuit : ils arrivent par les news, avec leur source.</p></div>`;
    const draw = key => {
      const s = M.stocks[key], lt = s.latest, se = s.seasonal || {};
      $('#stk-tiles').innerHTML = lt ? `<div class="tiles">${tile('Dernière semaine', fr(lt.value, 1), ' Mb', `semaine au ${dayFr(lt.date)}`)}
        ${tile('Variation sur la semaine', signed(lt.change_week, 1), ' Mb')}
        ${tile('Écart à la moyenne 5 ans', lt.dev != null ? signed(lt.dev, 1) : '—', ' Mb', lt.dev_pct != null ? `${signed(lt.dev_pct, 1)} %` : '')}
        ${tile('Plage des 5 ans', lt.min5 != null ? `${fr(lt.min5, 0)} à ${fr(lt.max5, 0)}` : '—', ' Mb', 'même semaine')}</div>` : '';
      const band = se.band || [];
      line($('#ch-stk'), {xType: 'week', unit: 'Mb', decimals: 1, xLabel: 'Semaine', xFormat: w => `Semaine ${w}`, title: s.label,
        band: band.length ? {name: `Plage ${se.year - se.years_back} à ${se.year - 1}`, lower: band.map(b => [b.week, b.min]), upper: band.map(b => [b.week, b.max])} : null,
        series: [{name: `${se.year}`, color: '--s1', data: (se.current || []).map(p => [p.week, p.value]), endLabel: true},
                 {name: `${se.year - 1}`, color: '--s2', data: (se.previous || []).map(p => [p.week, p.value]), faint: true},
                 {name: 'Moyenne 5 ans', color: '--s3', data: band.map(b => [b.week, b.avg])}]});
      $('#stk-src').innerHTML = src(`EIA, série ${s.series_id}`, SOURCE_URL.eia, lt?.date);
    };
    draw('crude'); bindSeg(root, 'stk', draw);
    line($('#ch-util'), {xType: 'date', unit: '%', decimals: 1, series: [{name: 'Taux d\'utilisation', color: '--s1', data: a.utilisation.series}]});
    line($('#ch-prod'), {xType: 'date', unit: 'Mb/j', decimals: 2, series: [{name: 'Production', color: '--s1', data: a.production.series}]});
  },

  pompe(root) {
    const F = M.pump.fuels, keys = Object.keys(F);
    const COL = {brut: '--s1', aval: '--s2', accise: '--s3', tva: '--s4'};
    root.innerHTML = `<div class="head"><h1>Du puits à la pompe</h1><p class="lede">Entre le puits et le réservoir, le pétrole passe par six maillons : production, transport, stockage, marchés, raffinage, distribution. Chacun ajoute un coût ou prend une marge. En bout de chaîne, le prix à la pompe se décompose en quatre blocs : le brut, le raffinage et la distribution, l'accise, la TVA.</p></div>
      <div id="chain"></div>
      ${keys.length ? `<div class="card" style="margin-top:16px"><h2>Du baril au litre</h2><div class="sub">La TVA et l'accise sont fixées par la loi ; le brut se convertit à partir du Brent ; le reste, par différence, rémunère le raffinage, la logistique, la distribution et les biocarburants.</div><div class="bar">${seg('fuel', keys.map(k => [k, F[k].label]), 'gazole')}</div><div id="pump"></div>
        <div class="src">Prix moyen des stations : <a href="${SOURCE_URL.carburants}" target="_blank" rel="noopener">flux officiel des prix des carburants</a> (${dayFr(M.pump.date)}). Brent : ${M.pump.brent ? `${fr(M.pump.brent[1])} $/b au ${dayFr(M.pump.brent[0])}` : '—'}. Euro-dollar : ${M.pump.eurusd ? fr(M.pump.eurusd[1], 4) : '—'}. Accise en vigueur depuis le ${dayFr(M.pump.accise_since)} : ${M.pump.tax_sources.map(s => `<a href="${esc(s.url)}" target="_blank" rel="noopener">${esc(s.label)}</a>`).join(', ')}.</div>
        <div class="src">Le bloc « raffinage, logistique, distribution » est calculé par différence avec le Brent du jour : les stations achètent leur carburant plusieurs jours avant, donc ce bloc absorbe aussi les décalages de prix.${M.dgec?.url ? ` Dernière note de la DGEC : <a href="${esc(M.dgec.url)}" target="_blank" rel="noopener">${dayFr(M.dgec.date)}</a>.` : ''}</div></div>`
      : '<div class="empty">Prix à la pompe indisponibles pour l\'instant.</div>'}`;
    const draw = k => {
      const f = F[k];
      $('#pump').innerHTML = `<div class="tiles">${tile(`Prix moyen du ${f.label}`, fr(f.ttc, 3), ' €/L', `${nf(f.stations, 0)} stations`)}${tile('Part des taxes', fr(f.taxes_pct, 1), ' %', 'accise et TVA')}</div>
        <div class="stack" role="img" aria-label="Décomposition du prix">${f.steps.map(s => `<span style="flex:${Math.max(s.eur_l, 0)};background:${css(COL[s.key])}" title="${esc(s.label)}"></span>`).join('')}</div>
        <table class="steps" style="margin-top:12px"><thead><tr><th></th><th>Bloc</th><th class="r">€/L</th><th class="r">Part</th><th>Calcul</th></tr></thead>
        <tbody>${f.steps.map(s => `<tr><td><i class="sw" style="display:inline-block;width:12px;height:12px;border-radius:3px;background:${css(COL[s.key])}"></i></td><td>${esc(s.label)}</td><td class="r">${fr(s.eur_l, 3)}</td><td class="r">${fr(s.share_pct, 1)} %</td><td>${esc(s.formula)}</td></tr>`).join('')}
        <tr><td></td><td><b>Prix à la pompe</b></td><td class="r"><b>${fr(f.ttc, 3)}</b></td><td class="r">100 %</td><td></td></tr></tbody></table>`;
    };
    if (keys.length) { draw(keys.includes('gazole') ? 'gazole' : keys[0]); bindSeg(root, 'fuel', draw); }
    V1V.chaine($('#chain'));
  },

  calendrier(root) {
    const up = M.calendar.upcoming;
    root.innerHTML = `<div class="head"><h1>Calendrier</h1><p class="lede">Les publications des trois prochaines semaines et les prochaines expirations des contrats. Heures converties en heure de Paris.</p></div>
      <div class="card"><ul class="cal">${up.map(e => `<li class="${e.kind === 'expiration' ? 'exp' : ''}"><div class="d">${esc(e.date_fr)}${e.time ? `<div class="stamp">${esc(e.time)}</div>` : ''}</div>
        <div><div class="n">${esc(e.name)}</div><div class="stamp">${esc(e.what)}. ${esc(e.source)}.</div></div></li>`).join('')}</ul>
        <div class="src">Dates calculées par le code à partir des règles de chaque publication et des fiches contrats. Les jours fériés principaux sont pris en compte ; les fermetures exceptionnelles ne le sont pas.</div></div>
      <div class="card" style="margin-top:16px"><h2>Chaque mois</h2><ul class="cal">${M.calendar.monthly.map(e => `<li><div class="d">${esc(e.when)}</div><div><div class="n">${esc(e.name)}</div><div class="stamp">${esc(e.what)}. ${esc(e.source)}.</div></div></li>`).join('')}</ul></div>`;
  },

  news(root) {
    const evs = N?.events || [];
    const dps = new Map((N?.datapoints || M.datapoints).map(d => [d.id, d]));
    root.innerHTML = `<div class="head"><h1>News vérifiées</h1><p class="lede">Chaque fait porte une citation exacte, retrouvée par le code dans la page source. Un fait est « confirmé » quand deux origines indépendantes le rapportent. Le résumé vient d'abord ; l'analyse n'est publiée que si chaque chiffre existe dans un fait ou dans les données.</p>
      ${N ? `<div class="stamp">Mis à jour le ${dayFr(N.updated)}.</div>` : ''}</div>
      <div class="card">${evs.length ? evs.map(e => eventHtml(e, dps)).join('') : '<div class="empty">Aucune news publiée pour l\'instant.</div>'}</div>
      ${RUN?.news?.rejected?.length ? `<div class="card" style="margin-top:16px"><h2>Faits rejetés au dernier passage</h2><ul class="facts">${RUN.news.rejected.map(r => `<li>${chip('rejete')} ${esc(r.claim)} <span class="stamp">${esc(r.reason || '')}, <a href="${esc(r.url)}" target="_blank" rel="noopener">source</a></span></li>`).join('')}</ul></div>` : ''}`;
  },

  methode(root) {
    root.innerHTML = `<div class="head"><h1>Méthode et sources</h1><p class="lede">Les chiffres viennent du code, jamais d'un modèle de langage. Les agents lisent l'actualité, la résument et l'expliquent ; des contrôles par code vérifient chaque citation et chaque chiffre.</p></div>
      <div class="card"><h2>État des sources au dernier passage</h2>
        <table><thead><tr><th>Source</th><th>État</th><th>Dernière donnée</th><th>Détail</th></tr></thead>
        <tbody>${M.sources.map(s => `<tr><td><a href="${esc(s.url)}" target="_blank" rel="noopener">${esc(s.label)}</a></td><td>${chip(s.status)}${s.optional ? ' <span class="stamp">optionnelle</span>' : ''}</td><td>${s.last_period ? dayFr(s.last_period) : '—'}</td><td>${esc(s.detail || '')}</td></tr>`).join('')}</tbody></table></div>
      <div class="grid g2" style="margin-top:16px">
        <div class="card"><h2>Règles</h2><ul class="hl">
          <li>Chaque chiffre affiché garde sa source et sa date. Une source en panne laisse un bloc vide, jamais une valeur inventée.</li>
          <li>Chaque fait d'une news porte une citation mot pour mot, retrouvée par le code dans la page.</li>
          <li>« Confirmé » exige deux origines indépendantes : une dépêche reprise par trois sites compte pour une.</li>
          <li>Un chiffre de l'analyse doit exister dans un fait ou dans les données ; les calculs sont exécutés par le code.</li>
          <li>Le résumé est publié avant l'analyse. Une analyse qui échoue au contrôle est retirée.</li>
          <li>Les outils ne calculent qu'à partir des prix du jour et d'hypothèses affichées : une valeur sans source gratuite est marquée « hypothèse ».</li></ul></div>
        <div class="card"><h2>Limites</h2><ul class="hl">
          <li>Platts, Argus, Kpler, Vortexa et Baltic Exchange sont payants : pas de prix physiques évalués, pas de suivi des navires, pas d'indices de fret.</li>
          <li>Yahoo Finance est une source non officielle ; l'EIA fait foi quand les deux divergent.</li>
          <li>Les cracks sur premiers mois et la décomposition du prix à la pompe par différence sont des approximations, signalées là où elles servent.</li>
          <li>Le bilan offre-demande vient du Short-Term Energy Outlook de l'EIA : les mois récents sont des estimations révisées chaque mois, les suivants des prévisions. JODI et le rapport mensuel de l'OPEP ne publient pas de fichier gratuit exploitable.</li>
          <li>Les positions (Commitments of Traders) décrivent le mardi précédent ; l'ICE publie ses fichiers avec quelques semaines de retard.</li>
          <li>Mouvements du jour : la part des marchés larges vient d'une régression ; c'est une décomposition statistique, pas une causalité.</li>
          <li>Pas d'indice de fret gratuit : les actions d'armateurs servent de proxy. Les importations mondiales (UN Comtrade) sont annuelles.</li>
          <li>Les agents peuvent se tromper : chaque analyse reste « à relire ».</li></ul></div>
      </div>
      <div class="card" style="margin-top:16px"><h2>Données citables par les agents</h2><div class="sub">Les agents ne peuvent citer que ces chiffres et les faits vérifiés.</div>
        <table><thead><tr><th>Réf.</th><th>Donnée</th><th class="r">Valeur</th><th>Source</th></tr></thead>
        <tbody>${M.datapoints.map(d => `<tr><td>${esc(d.id)}</td><td>${esc(d.label)}</td><td class="r">${nf(d.value, 2)} ${esc(d.unit)}</td><td><a href="${esc(d.source_url)}" target="_blank" rel="noopener">${esc(d.source_label)}</a>${d.formula ? ` (${esc(d.formula)})` : ''}</td></tr>`).join('')}</tbody></table></div>`;
  },
};

const V1V = V1.make({tile, src, seg, bindSeg, fr, signed, dayFr, monthFr, lastOf, sinceMonths, RANGES, $, getM: () => M, getN: () => N});
Object.assign(RENDER, {offre: V1V.offre, flux: V1V.flux, positions: V1V.positions, outils: V1V.outils});
let D = null;   // deep.json : séries longues des pages V2, chargées à la première visite
const getD = () => D ? Promise.resolve(D) : load('data/deep.json').then(x => (D = x));
const V2V = V2.make({tile, src, seg, bindSeg, fr, signed, dayFr, monthFr, lastOf, sinceMonths, RANGES, $, chip, getM: () => M, getN: () => N, getD});
Object.assign(RENDER, V2V);

/* ---------- news ---------- */
const STATUS = {confirme: '✓ Confirmé', source_unique: '◐ Source unique', rejete: '✕ Rejeté', ok: '✓ À jour', partiel: '◐ Partiel', erreur: '✕ Erreur', test: '◐ Données de test'};
function chip(s) { return `<span class="chip ${esc(s)}">${esc(STATUS[s] || s)}</span>`; }
const MODS = {prix: 'Prix', spreads: 'Spreads', offre: 'Offre', demande: 'Demande', stocks: 'Stocks', flux: 'Flux', raffinage: 'Raffinage', geopolitique: 'Géopolitique', politique: 'Politique'};
function withRefs(text, facts, dps, comp) {
  return esc(text).replace(/\[([FDC]\d+)\]/g, (_, id) => {
    let t = '';
    if (id[0] === 'F' && facts.has(id)) { const f = facts.get(id); t = `${f.claim} (${f.evidence?.[0]?.domain || ''})`; }
    else if (id[0] === 'D' && dps.has(id)) { const d = dps.get(id); t = `${d.label} : ${nf(d.value, 2)} ${d.unit}`; }
    else if (id[0] === 'C' && comp.has(id)) { const c = comp.get(id); t = `${c.label} = ${c.formula}`; }
    return `<span class="ref" title="${esc(t)}">${id}</span>`;
  });
}
function eventHtml(e, dps) {
  if (e.data_snapshot) dps = new Map([...dps, ...e.data_snapshot.map(d => [d.id, d])]);   // chiffres du jour de l'analyse
  const facts = new Map(e.facts.map(f => [f.id, f])), comp = new Map((e.computed || []).map(c => [c.id, c]));
  const a = e.analysis;
  return `<div class="event"><div class="meta">${chip(e.event.status)} ${e.event.date ? dayFr(e.event.date) : ''} ${(e.event.modules || []).map(m => `<span class="chip mod">${esc(MODS[m] || m)}</span>`).join('')} <span class="chip">À relire</span>${e.carried_over ? ` <span class="chip">Analyse du passage du ${dayFr(e.carried_over)}</span>` : ''}</div>
    <h3>${esc(e.event.title)}</h3>
    <ul class="bul">${e.summary.bullets.map(b => `<li>${withRefs(b, facts, dps, comp)}</li>`).join('')}</ul>
    ${a ? `<div class="ana"><div class="meta" style="margin-bottom:6px">Analyse : impact ${esc(a.impact_direction)}, ${esc(a.horizon)}, confiance ${nf(a.confidence * 100, 0)} %</div>
      ${a.sections.map(s => `<h4>${esc(s.title)}</h4><p>${withRefs(s.text, facts, dps, comp)}</p>`).join('')}
      ${e.control?.pruned?.length ? `<div class="stamp">${e.control.pruned.length} phrase(s) retirée(s) au contrôle : ${esc(e.control.pruned.join(' / '))}</div>` : ''}</div>`
      : e.analysis_withheld_reason ? `<div class="withheld">${esc(e.analysis_withheld_reason)}</div>` : ''}
    <details class="data"><summary>Faits et sources (${e.facts.length})</summary><ul class="facts">${e.facts.map(f => `<li>${chip(f.status)} <b>${f.id}</b> ${esc(f.claim)}<br>${f.evidence.map(ev => `<q>${esc(ev.quote)}</q> <a href="${esc(ev.url)}" target="_blank" rel="noopener">${esc(ev.domain)}</a>`).join('<br>')}</li>`).join('')}</ul></details></div>`;
}

/* ---------- démarrage ---------- */
Promise.all([load('data/market.json'), load('data/news.json'), load('data/run.json')]).then(([m, n, r]) => {
  M = m; N = n; RUN = r;
  if (!M) {
    $('#main').innerHTML = `<div class="card"><h1>Pas encore de données</h1><p class="lede">Lance le workflow « Pipeline quotidien » dans l'onglet Actions du dépôt GitHub, ou en local : <code>python -m oil.run --offline --to-site</code> pour un aperçu avec des données de test.</p></div>`;
    return;
  }
  const notes = [];
  if (M.mode === 'test') notes.push('Aperçu avec des données de test fictives : ces chiffres ne décrivent pas le marché réel.');
  const errs = M.sources.filter(s => s.status === 'erreur' && !s.optional);
  if (errs.length && M.mode !== 'test') notes.push(`${errs.length} source(s) en erreur au dernier passage : voir « Méthode et sources ».`);
  if (notes.length) { $('#banner').hidden = false; $('#banner div').textContent = notes.join(' '); }
  route();
});
}
