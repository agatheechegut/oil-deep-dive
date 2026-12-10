/* Vues de la V1 : offre et demande, flux et détroits, chaîne de valeur, positions et corrélations, outils.
   Les chiffres viennent de data/market.json ; les outils ne font que des calculs, à partir des
   données du jour et d'hypothèses que l'utilisateur voit et modifie. */
const V1 = (() => {
  const {line, bars, hbars, nf, esc, css} = Charts;

  function make(h) {
    const {tile, src, seg, bindSeg, fr, signed, dayFr, monthFr, lastOf, sinceMonths, RANGES, $, getM, getN} = h;
    const STEO_URL = 'https://www.eia.gov/outlooks/steo/';
    const EIA_URL = 'https://www.eia.gov/opendata/';
    const YAHOO_URL = 'https://finance.yahoo.com/';
    const MOIS = ['janv.', 'févr.', 'mars', 'avr.', 'mai', 'juin', 'juil.', 'août', 'sept.', 'oct.', 'nov.', 'déc.'];
    const ml = ym => `${MOIS[+ym.slice(5, 7) - 1]} ${ym.slice(2, 4)}`;
    const qFr = q => q.replace(/^T(\d) (\d{4})$/, (_, n, y) => `${n === '1' ? '1er' : n + 'e'} trim. ${y}`);
    const q2 = q => q.replace(/^T(\d) \d\d(\d\d)$/, 'T$1 $2');
    const hyp = '<span class="hyp" title="Hypothèse à saisir : aucune source gratuite ne publie cette valeur">hypothèse</span>';
    const num = (id, label, value, step = 'any', note = '', dec = 2) => `<label class="field"><span>${label}${note ? ` ${note}` : ''}</span>
      <input type="number" id="${id}" value="${value == null ? '' : +(+value).toFixed(dec)}" step="${step}" inputmode="decimal"></label>`;
    const sel = (id, label, options, current) => `<label class="field"><span>${label}</span><select id="${id}">${options.map(([v, l]) =>
      `<option value="${esc(v)}"${String(v) === String(current) ? ' selected' : ''}>${esc(l)}</option>`).join('')}</select></label>`;
    const val = id => { const v = parseFloat(String($('#' + id)?.value ?? '').replace(',', '.')); return Number.isFinite(v) ? v : null; };
    const splitForecast = (s, from) => [s.filter(p => p[0].slice(0, 7) < from), s.filter(p => p[0].slice(0, 7) >= from)];
    const toDate = ym => ym.length === 7 ? ym + '-01' : ym;

    /* ------------------------------------------------------------------ offre et demande */
    function offre(root) {
      const M = getM(), B = M.balance || {}, W = B.world || {prod: [], cons: [], balance: []};
      const ref = B.ref_month, from = B.forecast_from;
      const at = (s, ym) => (s.find(p => p[0].slice(0, 7) === ym) || [])[1];
      const curQ = (B.quarters || []).find(q => q.forecast);
      const spare = B.opec?.spare_ref, prodUS = M.activity?.production?.latest, net = lastOf(M.trade?.net);
      const qs = (B.quarters || []).slice(-10);
      root.innerHTML = `<div class="head"><h1>Offre et demande</h1><p class="lede">Le prix suit le solde entre ce que le monde produit et ce qu'il consomme. Quand la production dépasse la consommation, les stocks montent et la courbe glisse vers le contango ; dans le cas contraire, le monde puise dans ses stocks et la courbe passe en backwardation.</p></div>
        ${ref ? `<div class="tiles">
          ${tile('Production mondiale', fr(at(W.prod, ref)), ' Mb/j', monthFr(ref) + ', estimation EIA')}
          ${tile('Consommation mondiale', fr(at(W.cons, ref)), ' Mb/j', monthFr(ref) + ', estimation EIA')}
          ${tile('Solde du trimestre', curQ ? signed(curQ.balance) : '—', ' Mb/j', curQ ? `${qFr(curQ.q)}, prévision EIA` : '')}
          ${tile('Capacité disponible OPEP', spare != null ? fr(spare) : '—', ' Mb/j', `spare capacity, ${monthFr(ref)}`)}
          ${tile('Production de brut US', prodUS ? fr(prodUS[1]) : '—', ' Mb/j', prodUS ? `semaine au ${dayFr(prodUS[0])}` : '')}
          ${tile('Importations nettes US', net ? fr(net[1]) : '—', ' Mb/j', net ? `semaine au ${dayFr(net[0])}` : '')}
        </div>` : '<div class="empty">Le Short-Term Energy Outlook de l\'EIA n\'a pas encore été chargé.</div>'}
        <div class="card"><h2>Solde mondial par trimestre</h2><div class="sub">Production moins consommation de pétrole et autres liquides. Positif : le monde stocke. Négatif : il déstocke. Les trimestres hachurés contiennent des mois prévus par l'EIA.</div>
          <div id="ch-bal"></div>${src('EIA, Short-Term Energy Outlook (PAPR_WORLD − PATC_WORLD)', STEO_URL, ref ? toDate(ref) : null)}
          <div class="src">Les mois récents sont des estimations, révisées à chaque publication mensuelle du STEO ; les mois à partir de ${from ? monthFr(from) : 'ce mois-ci'} sont des prévisions.</div></div>
        <div class="card" style="margin-top:16px"><h2>Production et consommation mondiales</h2><div class="sub">Moyennes mensuelles. Les traits pâles sont les prévisions de l'EIA.</div>
          <div id="ch-world"></div>${src('EIA, Short-Term Energy Outlook', STEO_URL, ref ? toDate(ref) : null)}</div>
        <div class="grid g2" style="margin-top:16px">
          <div class="card"><h2>Premiers producteurs</h2><div class="sub">Pétrole brut et autres liquides (condensats, liquides de gaz, biocarburants), ${ref ? monthFr(ref) : ''}. Entre parenthèses : variation sur un an.</div>
            <div id="hb-prod"></div>${src('EIA, Short-Term Energy Outlook (séries PAPR)', STEO_URL, ref ? toDate(ref) : null)}</div>
          <div class="card"><h2>OPEP+ : production de brut par pays</h2><div class="sub">Brut seul, ${ref ? monthFr(ref) : ''}. Les quotas de l'OPEP+ portent sur le brut, pas sur les autres liquides.</div>
            <div id="hb-opec"></div>${src('EIA, Short-Term Energy Outlook (séries COPR)', STEO_URL, ref ? toDate(ref) : null)}</div>
        </div>
        <div class="grid g2" style="margin-top:16px">
          <div class="card"><h2>OPEP : production, capacité et marge disponible</h2><div class="sub">La capacité disponible (spare capacity) est le coussin mobilisable vite en cas de panne ailleurs. Quand elle est faible, chaque perturbation pèse plus sur le prix.</div>
            <div id="ch-opec"></div>${src('EIA, Short-Term Energy Outlook (COPR_OPEC, COPC_OPEC)', STEO_URL, ref ? toDate(ref) : null)}</div>
          <div class="card"><h2>Demande par grande zone</h2><div class="sub">Consommation de pétrole et autres liquides, ${ref ? monthFr(ref) : ''}. Entre parenthèses : variation sur un an.</div>
            <div id="hb-cons"></div>${src('EIA, Short-Term Energy Outlook (séries PATC)', STEO_URL, ref ? toDate(ref) : null)}</div>
        </div>
        <div class="card" style="margin-top:16px"><h2>Le prix prévu par l'EIA face à la courbe à terme</h2>
          <div class="sub">L'EIA publie une prévision du Brent spot en moyenne mensuelle ; la courbe à terme donne le prix auquel le marché accepte de traiter aujourd'hui pour chaque mois de livraison. L'écart entre les deux dit si l'EIA voit le marché plus tendu, ou plus détendu, que les opérateurs.</div>
          <div id="ch-fc"></div>${src('EIA, STEO (BREPUUS) et Yahoo Finance (contrats Brent du NYMEX)', STEO_URL, ref ? toDate(ref) : null)}
          <div class="src">Comparaison indicative : le contrat d'échéance M cesse de coter avant le mois M, et la prévision EIA est une moyenne de prix spot.</div></div>
        <div class="card" style="margin-top:16px"><h2>Commerce de brut des États-Unis</h2><div class="sub">Premier producteur mondial, les États-Unis importent encore du brut lourd (Canada, Mexique) et exportent du brut léger de schiste.</div>
          <div id="ch-trade"></div>${src('EIA, séries WCRIMUS2, WCREXUS2 et WCRNTUS2', EIA_URL, lastOf(M.trade?.net)?.[0])}</div>`;
      if (!ref) return;
      bars($('#ch-bal'), {id: 'bal', items: qs.map(q => ({label: q2(q.q), value: q.balance, forecast: q.forecast,
          note: `Production ${fr(q.prod)} Mb/j, consommation ${fr(q.cons)} Mb/j`})), unit: 'Mb/j', valueLabel: 'Solde', xLabel: 'Trimestre',
        colorPos: '--s1', colorNeg: '--s2', legend: [{name: 'Excédent : le monde stocke', color: '--s1'}, {name: 'Déficit : le monde déstocke', color: '--s2'}, {name: 'Prévision EIA', color: '--muted', hatch: true}]});
      const [ph, pf] = splitForecast(W.prod, from), [chh, cf] = splitForecast(W.cons, from);
      const link = (hist, fc) => hist.length && fc.length ? [hist[hist.length - 1], ...fc] : fc;
      const d = s => s.map(p => [toDate(p[0]), p[1]]);
      line($('#ch-world'), {xType: 'date', unit: 'Mb/j', title: 'Production et consommation mondiales',
        series: [{name: 'Production', color: '--s1', data: d(ph)}, {name: 'Consommation', color: '--s2', data: d(chh)},
                 {name: 'Production, prévision', color: '--s1', data: d(link(ph, pf)), faint: true},
                 {name: 'Consommation, prévision', color: '--s2', data: d(link(chh, cf)), faint: true}]});
      const yo = r => r.yoy != null ? `(${signed(r.yoy)})` : '';
      hbars($('#hb-prod'), {unit: 'Mb/j', rows: (B.producers || []).slice(0, 12).map(r => ({label: r.name, value: r.value, sub: yo(r)}))});
      hbars($('#hb-opec'), {unit: 'Mb/j', color: '--s3', rows: (B.opecplus || []).slice(0, 12).map(r => ({label: r.name, value: r.value, sub: yo(r)}))});
      hbars($('#hb-cons'), {unit: 'Mb/j', color: '--s2', rows: (B.consumers || []).map(r => ({label: r.name, value: r.value, sub: yo(r)}))});
      const O = B.opec || {};
      line($('#ch-opec'), {xType: 'date', unit: 'Mb/j', title: 'OPEP',
        series: [{name: 'Capacité de production', color: '--s3', data: d(O.capacity || [])},
                 {name: 'Production de brut', color: '--s1', data: d(O.crude || [])},
                 {name: 'Capacité disponible', color: '--s2', data: d(O.spare || [])}]});
      // prévision EIA contre courbe
      const curve = (M.curves.brent?.points || []);
      const eia = (B.price_forecast?.brent || []).filter(p => p[0].slice(0, 7) >= (curve[0]?.month || from));
      const months = [...new Set([...eia.map(p => p[0].slice(0, 7)), ...curve.map(p => p.month)])].sort().slice(0, 18);
      line($('#ch-fc'), {xType: 'cat', categories: months.map(ml), unit: '$/b', xLabel: 'Mois', title: 'Prévision EIA et courbe',
        series: [{name: 'Prévision EIA (Brent spot, moyenne du mois)', color: '--s2', markers: true, data: eia.filter(p => months.includes(p[0].slice(0, 7))).map(p => [ml(p[0]), p[1]])},
                 {name: 'Courbe à terme Brent (NYMEX)', color: '--s1', markers: true, data: curve.filter(p => months.includes(p.month)).map(p => [ml(p.month), p.price])}]});
      line($('#ch-trade'), {xType: 'date', unit: 'Mb/j', title: 'Commerce de brut des États-Unis',
        series: [{name: 'Importations', color: '--s1', data: M.trade?.imports || []}, {name: 'Exportations', color: '--s2', data: M.trade?.exports || []},
                 {name: 'Importations nettes', color: '--s3', data: M.trade?.net || []}]});
    }

    /* ------------------------------------------------------------------ flux et détroits */
    function newsFor(keywords) {
      const N = getN();
      if (!N?.events?.length || !keywords.length) return [];
      return N.events.filter(e => {
        const txt = [e.event.title, ...(e.summary?.bullets || []), ...(e.facts || []).map(f => f.claim)].join(' ').toLowerCase();
        return keywords.some(k => txt.includes(k.toLowerCase()));
      });
    }
    function flux(root) {
      const M = getM(), C = M.reference.chokepoints, Q = C.quarters, last = Q[Q.length - 1], pre = Q.includes('4T25') ? '4T25' : Q[0];
      const tot = C.rows.filter(r => r.detail === 'total pétrole');
      const v = (r, q) => (r.values.find(x => x[0] === q) || [])[1];
      const h = id => C.rows.find(r => r.id === id);
      const qLab = q => `${q[0] === '1' ? '1er' : q[0] + 'e'} trim. 20${q.slice(-2)}`;
      const withNews = tot.map(r => ({r, ev: newsFor(r.keywords)})).filter(x => x.ev.length);
      root.innerHTML = `<div class="head"><h1>Flux et détroits</h1><p class="lede">Les trois quarts du pétrole mondial voyagent par la mer, et une grande partie passe par quelques passages étroits. Fermer l'un d'eux ne fait pas disparaître le pétrole : il rallonge les trajets, immobilise des navires, fait monter le fret et l'assurance, et coupe les barils qui n'ont pas d'autre sortie.</p></div>
        <div class="grid g2">
          <div class="card"><h2>Pétrole transitant par chaque passage</h2><div class="sub">${qLab(last)}, en millions de barils par jour (brut et produits). Entre parenthèses : le niveau du ${qLab(pre)}, avant la crise d'Ormuz.</div>
            <div id="hb-ck"></div>${src(C.source.label, C.source.url)}</div>
          <div class="card"><h2>Ormuz et ses contournements</h2>
            <div class="tiles" style="margin-bottom:10px">${tile('Ormuz, ' + qLab(last), fr(v(h('hormuz'), last), 1), ' Mb/j', `${fr(v(h('hormuz'), pre), 1)} Mb/j au ${qLab(pre)}`)}
              ${tile('Brut et condensats', fr(v(h('hormuz_crude'), last), 1), ' Mb/j', qLab(last))}${tile('Produits', fr(v(h('hormuz_products'), last), 1), ' Mb/j', qLab(last))}</div>
            <table><thead><tr><th>Oléoduc de contournement</th><th>Trajet</th><th class="r">Capacité</th></tr></thead><tbody>
            ${C.bypass.map(b => `<tr><td>${esc(b.name)}<div class="stamp">${esc(b.operator)}. ${esc(b.note)}.</div></td><td>${esc(b.route)}</td><td class="r">${fr(b.capacity_mbd, 1)} Mb/j</td></tr>`).join('')}</tbody></table>
            <div class="src">${esc(C.source.spare_note)} ${esc(C.source.share_note)} <a href="${esc(C.source.share_url)}" target="_blank" rel="noopener">EIA, Today in Energy</a>.</div></div>
        </div>
        <div class="card" style="margin-top:16px"><h2>Évolution par trimestre</h2><div class="sub">Quand Ormuz se ferme, moins de pétrole du Golfe part vers l'Asie par Malacca. Le principal contournement, l'oléoduc saoudien Est-Ouest, débouche sur la mer Rouge à Yanbu : de là, les cargaisons passent par Bab el-Mandeb ou par Suez.</div>
          <div id="ch-ck"></div>${src(C.source.label, C.source.url)}<div class="src">${esc(C.source.note)}</div></div>
        <div class="card" style="margin-top:16px"><h2>Dans l'actualité</h2><div class="sub">News vérifiées du dernier passage qui citent un de ces passages. Les volumes trimestriels arrivent avec un ou deux mois de retard : l'actualité dit ce qui a changé depuis.</div>
          ${withNews.length ? withNews.map(x => `<div class="event"><div class="meta"><span class="chip mod">${esc(x.r.name)}</span></div>${x.ev.map(e => `<h3><a href="#news">${esc(e.event.title)}</a></h3><ul class="bul">${(e.summary?.bullets || []).slice(0, 2).map(b => `<li>${esc(b.replace(/\s*\[[FDC]\d+\]/g, ''))}</li>`).join('')}</ul>`).join('')}</div>`).join('')
            : '<div class="empty">Aucune news vérifiée du dernier passage ne cite ces passages.</div>'}</div>
        <div class="card" style="margin-top:16px"><h2>Tableau des volumes</h2>
          <div class="scroll" style="max-height:none"><table><thead><tr><th>Passage</th><th>Détail</th>${Q.map(q => `<th class="r">${esc(q)}</th>`).join('')}</tr></thead>
          <tbody>${C.rows.map(r => `<tr><td>${esc(r.name)}</td><td>${esc(r.detail)}</td>${r.values.map(x => `<td class="r">${fr(x[1], 1)}</td>`).join('')}</tr>`).join('')}</tbody></table></div>
          ${src(C.source.label, C.source.url)}</div>`;
      hbars($('#hb-ck'), {unit: 'Mb/j', decimals: 1, rows: [...tot].sort((a, b) => v(b, last) - v(a, last)).map(r => ({label: r.name, value: v(r, last), sub: `(${fr(v(r, pre), 1)})`,
        color: r.id === 'hormuz' ? '--s2' : '--s1'}))});
      const pick = ['hormuz', 'malacca', 'cape', 'bab_el_mandeb'];
      line($('#ch-ck'), {xType: 'cat', categories: Q, unit: 'Mb/j', decimals: 1, xLabel: 'Trimestre', title: 'Volumes par trimestre',
        series: pick.map((id, i) => ({name: h(id).name, color: ['--s2', '--s1', '--s3', '--s4'][i], markers: true, data: h(id).values}))});
    }

    /* ------------------------------------------------------------------ chaîne de valeur */
    function chaine(box) {
      const M = getM(), b = lastOf(M.prices.brent_spot), p = M.activity?.production?.latest, spare = M.balance?.opec?.spare_ref;
      const C = M.reference.chokepoints, hz = C?.rows.find(r => r.id === 'hormuz'), hzl = hz ? hz.values[hz.values.length - 1] : null;
      const st = M.stocks.crude.latest, cu = M.stocks.cushing.latest, bm = M.curves.brent?.metrics || {}, pp = lastOf(M.spreads.physical_premium);
      const c3 = lastOf(M.spreads.cracks.c321), ut = M.activity?.utilisation?.latest, Y = M.yields || {};
      const yld = id => Y.items?.find(i => i.id === id)?.pct;
      const g = M.pump.fuels.gazole, eur = M.pump.eurusd;
      const brentL = b && eur ? b[1] / eur[1] / 158.987 : null;
      const stage = (n, title, what, rows, link) => `<div class="stage"><div class="sn">${n}</div><h3>${title}</h3><p>${what}</p>
        <ul>${rows.filter(Boolean).join('')}</ul>${link || ''}</div>`;
      const row = (lab, v, unit, s) => v == null ? '' : `<li><span>${esc(lab)}</span><b class="num">${v}<small> ${esc(unit)}</small></b>${s ? `<em>${esc(s)}</em>` : ''}</li>`;
      box.innerHTML = `<div class="card"><h2>La chaîne, maillon par maillon</h2><div class="sub">Chaque maillon avec un chiffre du jour et sa source. Le fret et les primes physiques sont payants (Baltic Exchange, Platts, Argus) : le simulateur de cargaison permet de les saisir.</div>
        <div class="flow">
          ${stage(1, 'Production', 'Le producteur vend son brut avec un différentiel contre une référence (Brent, Dubaï, WTI).', [
            row('Brent spot', b ? fr(b[1]) : null, '$/b', b ? `EIA, ${dayFr(b[0])}` : ''),
            row('Production US', p ? fr(p[1]) : null, 'Mb/j', p ? `EIA, ${dayFr(p[0])}` : ''),
            row('Capacité disponible OPEP', spare != null ? fr(spare) : null, 'Mb/j', 'EIA STEO')], '<a href="#offre">Offre et demande →</a>')}
          ${stage(2, 'Transport', 'Oléoduc ou pétrolier : le fret et l\'assurance s\'ajoutent au prix, et un détroit fermé rallonge le voyage.', [
            row('Passage par Ormuz', hzl ? fr(hzl[1], 1) : null, 'Mb/j', hzl ? `EIA, ${hzl[0]}` : ''),
            '<li><span>Fret</span><b>à saisir</b><em>indices payants</em></li>'], '<a href="#flux">Flux et détroits →</a> · <a href="#outils">Simulateur →</a>')}
          ${stage(3, 'Stockage', 'Les stocks absorbent les écarts entre offre et demande ; Cushing est le point de livraison du WTI.', [
            row('Brut commercial US', st ? fr(st.value, 1) : null, 'Mb', st && st.dev != null ? `${signed(st.dev, 1)} Mb face à 5 ans` : ''),
            row('Cushing', cu ? fr(cu.value, 1) : null, 'Mb', cu ? `EIA, ${dayFr(cu.date)}` : '')], '<a href="#stocks">Stocks →</a>')}
          ${stage(4, 'Marchés', 'Le prix se fixe sur les futures (ICE, NYMEX) et les évaluations physiques (Platts, Argus).', [
            row('Brent M1 − M6', bm.m1_m6 != null ? signed(bm.m1_m6) : null, '$/b', {backwardation: 'Backwardation', contango: 'Contango', plate: 'Courbe plate'}[bm.shape] || ''),
            row('Prime du physique', pp ? signed(pp[1]) : null, '$/b', 'Brent spot − M1')], '<a href="#spreads">Spreads →</a>')}
          ${stage(5, 'Raffinage', 'Le raffineur achète le brut et vend des produits : sa marge est le crack.', [
            row('Crack 3-2-1', c3 ? fr(c3[1]) : null, '$/b', 'NYMEX'),
            row('Utilisation US', ut ? fr(ut[1], 1) : null, '%', ut ? `EIA, ${dayFr(ut[0])}` : ''),
            row('Rendement essence / distillats', yld('MGFRYUS3') != null ? `${fr(yld('MGFRYUS3'), 1)} / ${fr(yld('MDIRYUS3'), 1)}` : null, '%', Y.month ? `EIA, ${monthFr(Y.month)}` : '')], '<a href="#outils">Valeur d\'un brut →</a>')}
          ${stage(6, 'Distribution et taxes', 'Logistique, stations, biocarburants, puis accise et TVA.', [
            row('Brut dans un litre', brentL != null ? fr(brentL, 3) : null, '€/L', 'Brent ÷ euro-dollar ÷ 159 L'),
            row('Gazole à la pompe', g ? fr(g.ttc, 3) : null, '€/L', g ? `dont ${fr(g.taxes_pct, 1)} % de taxes` : '')])}
        </div></div>`;
    }

    /* ------------------------------------------------------------------ positions et corrélations */
    function positions(root) {
      const M = getM(), P = M.positions || {}, keys = ['wti', 'brent', 'rbob', 'ulsd', 'gasoil'].filter(k => P[k]);
      const C = M.correlations || {}, T = C.table || {}, V = C.vol || {};
      const ckeys = Object.keys(T).filter(k => k !== 'wti');
      root.innerHTML = `<div class="head"><h1>Positions et corrélations</h1><p class="lede">Le rapport Commitments of Traders dit qui détient les futures : les producteurs et négociants (souvent vendeurs, ils couvrent leur production), les swap dealers (contrepartie des couvertures sur mesure) et les money managers (fonds spéculatifs). Une position spéculative extrême rend le marché fragile : quand tout le monde est déjà acheteur, il reste peu d'acheteurs.</p></div>
        ${keys.length ? `<div class="card"><div class="bar">${seg('cot', keys.map(k => [k, P[k].label]), keys[0])}</div><div id="cot-tiles"></div>
          <div class="grid g2"><div><h3>Position nette des money managers</h3><div id="ch-net"></div></div><div><h3>Positions longues et courtes des money managers</h3><div id="ch-ls"></div></div></div>
          <div id="cot-src"></div>
          <div class="src">Rapport « futures seulement », positions au mardi, publiées le vendredi suivant. Rang sur 3 ans : part des semaines où la position nette était inférieure ou égale à la dernière.</div></div>`
          : '<div class="empty">Positions indisponibles pour l\'instant.</div>'}
        <div class="card" style="margin-top:16px"><h2>Corrélations du Brent avec les autres marchés</h2>
          <div class="sub">Calculées sur les rendements quotidiens (jamais sur les niveaux de prix), aux dates communes aux deux marchés. Proche de +1 : ils bougent ensemble ; proche de −1 : en sens inverse ; proche de 0 : sans lien stable.</div>
          <table><thead><tr><th>Marché</th><th class="r">Sur ${C.short || 60} jours</th><th class="r">Sur ${C.long || 250} jours</th></tr></thead>
          <tbody>${ckeys.map(k => `<tr><td>${esc(T[k].label)}</td><td class="r">${signed(T[k].c_short)}</td><td class="r">${signed(T[k].c_long)}</td></tr>`).join('')}</tbody></table>
          ${ckeys.length ? `<h3 style="margin-top:16px">Corrélation glissante sur ${C.short || 60} jours</h3><div class="bar">${seg('cor', ckeys.map(k => [k, T[k].label.replace(/ \(.*\)$/, '')]), ckeys[0])}</div><div id="ch-cor"></div>` : ''}
          ${src('Yahoo Finance, calcul sur ' + esc(C.base || 'Brent'), YAHOO_URL)}</div>
        <div class="card" style="margin-top:16px"><h2>Volatilité</h2>
          <div class="tiles">${tile('Volatilité implicite (OVX)', V.ovx ? fr(V.ovx[1], 1) : '—', ' %', V.ovx ? `CBOE, au ${dayFr(V.ovx[0])}` : '')}
            ${tile('Volatilité réalisée Brent, 20 j', V.brent_20 != null ? fr(V.brent_20, 1) : '—', ' %', 'annualisée')}
            ${tile('Volatilité réalisée Brent, 60 j', V.brent_60 != null ? fr(V.brent_60, 1) : '—', ' %', 'annualisée')}</div>
          <div id="ch-ovx"></div>${src('Yahoo Finance (^OVX) ; volatilité réalisée calculée sur BZ=F', YAHOO_URL, V.ovx?.[0])}
          <div class="src">L'OVX mesure la volatilité implicite des options sur l'ETF USO (WTI), à 30 jours. Au-dessus de la volatilité réalisée, les options anticipent plus d'agitation qu'il n'y en a eu.</div></div>`;
      if (keys.length) {
        const draw = k => {
          const p = P[k];
          $('#cot-tiles').innerHTML = `<div class="tiles">${tile('Position nette des fonds', fr(p.mm_net, 0), ' contrats', p.mm_net_change != null ? `${signed(p.mm_net_change, 0)} sur la semaine` : '')}
            ${tile('Rang sur 3 ans', p.percentile != null ? fr(p.percentile, 0) : '—', ' %', `min ${fr(p.min, 0)}, max ${fr(p.max, 0)}`)}
            ${tile('Part de l\'intérêt ouvert', p.mm_net_pct_oi != null ? signed(p.mm_net_pct_oi, 1) : '—', ' %', `intérêt ouvert ${fr(p.oi, 0)}`)}
            ${tile('Ratio long / short des fonds', p.mm_ratio != null ? fr(p.mm_ratio, 2) : '—', '', `${fr(p.mm_long, 0)} / ${fr(p.mm_short, 0)}`)}
            ${tile('Producteurs, net', fr(p.prod_net, 0), ' contrats', 'couverture de production')}
            ${tile('Swap dealers, net', fr(p.swap_net, 0), ' contrats', '')}</div>`;
          line($('#ch-net'), {xType: 'date', unit: 'contrats', decimals: 0, zero: true, series: [{name: 'Position nette', color: '--s1', data: p.series.mm_net}]});
          line($('#ch-ls'), {xType: 'date', unit: 'contrats', decimals: 0, series: [{name: 'Longues', color: '--s1', data: p.series.mm_long}, {name: 'Courtes', color: '--s2', data: p.series.mm_short}]});
          $('#cot-src').innerHTML = src(`${p.label} : Commitments of Traders, semaine au ${dayFr(p.date)}`, p.source_url, p.date);
        };
        draw(keys[0]); bindSeg(root, 'cot', draw);
      }
      if (ckeys.length) {
        const drawC = k => line($('#ch-cor'), {xType: 'date', unit: '', decimals: 2, zero: true, series: [{name: T[k].label, color: '--s1', data: T[k].rolling}]});
        drawC(ckeys[0]); bindSeg(root, 'cor', drawC);
      }
      line($('#ch-ovx'), {xType: 'date', unit: '%', decimals: 1, series: [{name: 'OVX', color: '--s1', data: V.ovx_series || []}]});
    }

    /* ------------------------------------------------------------------ outils */
    function outils(root) {
      const M = getM(), today = M.today;
      const curves = Object.entries(M.curves).filter(([, c]) => c.points?.length);
      const ovx = M.correlations?.vol?.ovx, irx = M.correlations?.rate;
      const volDef = ovx ? ovx[1] : (M.correlations?.vol?.brent_60 ?? 35), rateDef = irx ? irx[1] : 4;
      const brentSpot = lastOf(M.prices.brent_spot), P = M.prices.products || {}, Y = M.yields || {};
      const yl = id => Y.items?.find(i => i.id === id)?.pct;
      const rb = P.rbob ? P.rbob[1] * 42 : null, ho = P.ulsd ? P.ulsd[1] * 42 : null;
      const yLight = yl('MGFRYUS3'), yMid = (yl('MDIRYUS3') ?? 0) + (yl('MKJRYUS3') ?? 0) || null;
      const yHeavy = ['MRERYUS3', 'MCKRYUS3', 'MAPRYUS3'].reduce((a, k) => a + (yl(k) ?? 0), 0) || null;
      const yGas = ['MSGRYUS3', 'M_EPL0_YRY_NUS_PER'].reduce((a, k) => a + (yl(k) ?? 0), 0) || null;
      const srcLine = `Données du jour : courbe Yahoo Finance${ovx ? `, OVX ${fr(ovx[1], 1)} % au ${dayFr(ovx[0])}` : ''}${irx ? `, taux à 13 semaines ${fr(irx[1], 2)} %` : ''}.`;
      if (!curves.length) { root.innerHTML = '<div class="empty">Les outils ont besoin de la courbe à terme, indisponible pour l\'instant.</div>'; return; }
      const monthsOf = k => M.curves[k].points.map(p => [p.month, `${monthFr(p.month)} (${p.symbol})`]);
      root.innerHTML = `<div class="head"><h1>Outils</h1><p class="lede">Trois calculateurs branchés sur les prix du jour. Les champs marqués « hypothèse » n'ont pas de source gratuite : la valeur proposée sert d'exemple et se remplace par la sienne.</p></div>
        <div class="card"><h2>Pricer d'options et de swaps sur futures</h2><div class="sub">Modèle de Black (1976) : option européenne sur un future. L'échéance de l'option est approchée par le dernier jour de cotation du future (les options expirent en réalité quelques jours avant).</div>
          <div class="form">${sel('o-curve', 'Courbe', curves.map(([k, c]) => [k, c.label]), curves[0][0])}<span id="o-mbox"></span>
            ${sel('o-type', 'Type', [['call', 'Call (droit d\'acheter)'], ['put', 'Put (droit de vendre)']], 'put')}
            ${num('o-k', 'Prix d\'exercice ($/b)', null)}${num('o-vol', 'Volatilité (%)', +(+volDef).toFixed(1), 0.5, ovx ? '<span class="stamp">OVX du jour</span>' : '')}
            ${num('o-r', 'Taux sans risque (%)', rateDef, 0.05, irx ? '<span class="stamp">T-bill 13 sem.</span>' : '')}${num('o-q', 'Nombre de contrats (1 000 b)', 10, 1)}</div>
          <div id="o-out"></div><div id="o-chart"></div>
          <h3 style="margin-top:16px">Tunnel à prime nulle (collar)</h3><div class="sub">Un producteur achète un put pour garantir un prix plancher et vend un call pour le financer : il renonce à la hausse au-delà du prix d'exercice du call.</div>
          <div class="form">${num('c-kp', 'Plancher : put acheté ($/b)', null)}</div><div id="c-out"></div>
          <h3 style="margin-top:16px">Swap sur moyenne</h3><div class="sub">Prix fixe échangé contre la moyenne des cours sur la période : approché par la moyenne des échéances couvertes.</div>
          <div class="form"><span id="s-box"></span>${num('s-vol', 'Volume par mois (barils)', 100000, 1000)}</div><div id="s-out"></div>
          <div class="src">${srcLine}</div></div>

        <div class="card" style="margin-top:16px"><h2>Simulateur de cargaison</h2><div class="sub">Acheter une cargaison, la transporter, la revendre : chaque coût en $/b, et l'effet de la couverture par un future vendu le jour de l'achat.</div>
          <div class="form">${sel('g-size', 'Navire', [['600000', 'Aframax, 600 000 b'], ['1000000', 'Suezmax, 1 000 000 b'], ['2000000', 'VLCC, 2 000 000 b']], '1000000')}
            ${num('g-buy', 'Référence à l\'achat ($/b)', brentSpot ? brentSpot[1] : M.curves.brent?.points[0]?.price, 0.01, '<span class="stamp">Brent spot du jour</span>')}
            ${num('g-bdiff', 'Différentiel d\'achat ($/b)', 0, 0.05, hyp)}${num('g-days', 'Durée du voyage (jours)', 35, 1)}
            ${num('g-freight', 'Fret ($/b)', 3, 0.05, hyp)}${num('g-ins', 'Assurance (% de la valeur)', 0.1, 0.01, hyp)}
            ${num('g-loss', 'Pertes en transit (%)', 0.2, 0.05, hyp)}${num('g-other', 'Autres frais ($/b)', 0.3, 0.05, hyp)}
            ${num('g-rate', 'Coût du financement (%/an)', +(rateDef + 1.5).toFixed(2), 0.05, '<span class="stamp">T-bill + 1,5 point (hypothèse)</span>')}
            <span id="g-mbox"></span>${num('g-sdiff', 'Différentiel de vente ($/b)', 0.5, 0.05, hyp)}${num('g-shock', 'Choc de prix pendant le voyage ($/b)', -5, 0.5)}</div>
          <div id="g-out"></div>
          <h3 style="margin-top:16px">Stockage en contango</h3><div class="sub">Acheter l'échéance proche, la stocker, revendre l'échéance lointaine : rentable seulement si l'écart de prix paie le stockage et le financement.</div>
          <div class="form"><span id="k-box"></span>${num('k-storage', 'Stockage ($/b par mois)', 0.5, 0.05, hyp)}</div><div id="k-out"></div>
          <div class="src">${srcLine} Fret, assurance, pertes et différentiels : hypothèses (indices Baltic, Platts et Argus payants).</div></div>

        <div class="card" style="margin-top:16px"><h2>Valeur d'un brut par ses produits</h2><div class="sub">Un raffineur paie un brut pour les produits qu'il en tire (gross product worth). Un brut léger donne plus d'essence et de diesel et vaut plus ; un brut lourd donne plus de fioul et de coke. Rendements par défaut : moyenne des raffineries américaines${Y.month ? ` (${monthFr(Y.month)})` : ''}, à remplacer par l'analyse (assay) du brut étudié.</div>
          <div class="form">${num('v-y1', 'Essence (%)', yLight, 0.1)}${num('v-p1', 'Prix de l\'essence ($/b)', rb, 0.01, '<span class="stamp">RBOB NYMEX × 42</span>')}
            ${num('v-y2', 'Distillats et kérosène (%)', yMid, 0.1)}${num('v-p2', 'Prix du diesel ($/b)', ho, 0.01, '<span class="stamp">ULSD NYMEX × 42</span>')}
            ${num('v-y3', 'Fioul lourd, coke, bitume (%)', yHeavy, 0.1)}${num('v-p3', 'Valeur des lourds (% du Brent)', 70, 1, hyp)}
            ${num('v-y4', 'Gaz et GPL (%)', yGas, 0.1)}${num('v-p4', 'Valeur du gaz et GPL (% du Brent)', 50, 1, hyp)}
            ${num('v-ref', 'Coût de raffinage ($/b)', 6, 0.1, hyp)}${num('v-frt', 'Fret jusqu\'à la raffinerie ($/b)', 2, 0.1, hyp)}
            ${num('v-brent', 'Brent ($/b)', brentSpot ? brentSpot[1] : null, 0.01, '<span class="stamp">Brent spot du jour</span>')}</div>
          <div id="v-out"></div>
          <div class="src">Rendements : EIA, rendements des raffineries américaines (séries MGFRYUS3, MDIRYUS3, MKJRYUS3, MRERYUS3, MCKRYUS3, MAPRYUS3, MSGRYUS3, M_EPL0_YRY_NUS_PER). Le total dépasse souvent 100 % : le raffinage augmente le volume (gain de raffinage). Prix des produits : Yahoo Finance${P.rbob ? `, au ${dayFr(P.rbob[0])}` : ''}.</div></div>`;

      /* --- pricer --- */
      const pts = k => M.curves[k].points;
      const yearsTo = iso => Math.max(0, (Date.parse(iso) - Date.parse(today)) / 864e5 / 365);
      const fillMonths = () => {
        const k = $('#o-curve').value, opts = monthsOf(k);
        $('#o-mbox').innerHTML = sel('o-m', 'Échéance', opts, opts[Math.min(2, opts.length - 1)][0]);
        $('#s-box').innerHTML = sel('s-from', 'Du mois', opts, opts[Math.min(1, opts.length - 1)][0]) + sel('s-to', 'Au mois', opts, opts[Math.min(6, opts.length - 1)][0]);
        const pt = pts(k).find(p => p.month === $('#o-m').value);
        $('#o-k').value = pt ? Math.round(pt.price) : '';
        $('#c-kp').value = pt ? Math.round(pt.price * 0.9) : '';
        ['#o-m', '#s-from', '#s-to'].forEach(s => $(s).addEventListener('input', s === '#o-m' ? () => { const p = pts(k).find(x => x.month === $('#o-m').value); if (p) { $('#o-k').value = Math.round(p.price); $('#c-kp').value = Math.round(p.price * 0.9); } price(); } : price));
      };
      const price = () => {
        const k = $('#o-curve').value, pt = pts(k).find(p => p.month === $('#o-m').value);
        if (!pt) return;
        const F = pt.price, K = val('o-k'), vol = (val('o-vol') ?? 0) / 100, r = (val('o-r') ?? 0) / 100, q = val('o-q') ?? 1, type = $('#o-type').value;
        const T = yearsTo(pt.last_trade || (pt.month + '-01'));
        const o = Tools.black76(type, F, K, T, vol, r);
        const intr = type === 'call' ? Math.max(F - K, 0) : Math.max(K - F, 0);
        $('#o-out').innerHTML = `<div class="tiles">${tile('Prime', fr(o.price, 2), ' $/b', `${fr(o.price * 1000 * q, 0)} $ pour ${fr(q, 0)} contrat(s)`)}
          ${tile('Future sous-jacent', fr(F, 2), ' $/b', `${pt.symbol}, ${Math.round(T * 365)} jours`)}
          ${tile('Delta', fr(o.delta, 3), '', `équivaut à ${fr(o.delta * q, 1)} contrat(s) de future`)}
          ${tile('Gamma', fr(o.gamma, 4), '', 'variation du delta pour 1 $')}
          ${tile('Vega', fr(o.vega, 3), ' $/b', 'pour 1 point de volatilité')}
          ${tile('Thêta', fr(o.theta, 3), ' $/b', 'par jour')}
          ${tile('Valeur intrinsèque / temps', `${fr(intr, 2)} / ${fr(o.price - intr, 2)}`, ' $/b', '')}</div>`;
        const lo = F * 0.6, hi = F * 1.4, n = 60, xs = [...new Set([...Array.from({length: n + 1}, (_, i) => +(lo + (hi - lo) * i / n).toFixed(2)), ...(K > lo && K < hi ? [K] : [])])].sort((a, b) => a - b);
        line($('#o-chart'), {xType: 'num', unit: '$/b', table: false, zero: true, title: 'Résultat de l\'option', xFormat: x => `Future à ${fr(x, 2)} $/b`,
          series: [{name: 'Résultat à l\'échéance (prime déduite)', color: '--s1', data: xs.map(x => [x, (type === 'call' ? Math.max(x - K, 0) : Math.max(K - x, 0)) - o.price])},
                   {name: 'Valeur aujourd\'hui moins la prime', color: '--s2', data: xs.map(x => [x, Tools.black76(type, x, K, T, vol, r).price - o.price])}]});
        const kp = val('c-kp'), kc = kp ? Tools.zeroCostCall(F, kp, T, vol, r) : null;
        const pp = kp ? Tools.black76('put', F, kp, T, vol, r).price : null;
        $('#c-out').innerHTML = kp ? (kc ? `<p>Pour un plancher à <b>${fr(kp, 2)} $/b</b> (put à ${fr(pp, 2)} $/b), le call à vendre a un prix d'exercice de <b>${fr(kc, 2)} $/b</b>. Le producteur est protégé sous ${fr(kp, 2)} $ et renonce aux gains au-delà de ${fr(kc, 2)} $, sans payer de prime.</p>`
          : '<p>Ce plancher est trop proche du prix à terme : aucun call ne rapporte assez pour financer le put.</p>') : '';
        const from = $('#s-from').value, to = $('#s-to').value, cov = pts(k).filter(p => p.month >= from && p.month <= to);
        const sp = Tools.swapPrice(cov), vol2 = val('s-vol') ?? 0;
        $('#s-out').innerHTML = sp != null ? `<p>Prix du swap sur ${cov.length} mois : <b>${fr(sp, 2)} $/b</b>. Un consommateur qui l'achète pour ${fr(vol2, 0)} b par mois fixe sa facture à ${fr(sp * vol2 * cov.length / 1e6, 2)} M$ ; à chaque règlement mensuel, il reçoit la différence si la moyenne dépasse ${fr(sp, 2)} $, et la paie si elle est en dessous.</p>
          <table><thead><tr><th>Moyenne réalisée</th><th class="r">Règlement mensuel pour l'acheteur</th></tr></thead><tbody>${[-20, -10, 0, 10, 20].map(dv => `<tr><td>${fr(sp + dv, 2)} $/b</td><td class="r">${signed(dv * vol2 / 1e6, 2)} M$</td></tr>`).join('')}</tbody></table>`
          : '<p>Choisis une période couverte par la courbe.</p>';
      };
      fillMonths(); price();
      $('#o-curve').addEventListener('input', () => { fillMonths(); price(); });
      ['o-type', 'o-k', 'o-vol', 'o-r', 'o-q', 'c-kp', 's-vol'].forEach(id => $('#' + id).addEventListener('input', price));

      /* --- cargaison --- */
      const bpts = (M.curves.brent || Object.values(M.curves)[0]).points;
      const arrival = () => new Date(Date.parse(today) + (val('g-days') ?? 30) * 864e5).toISOString().slice(0, 7);
      const fillCargoMonths = () => {
        const target = arrival(), opts = bpts.map(p => [p.month, `${monthFr(p.month)} : ${fr(p.price, 2)} $/b`]);
        const def = (bpts.find(p => p.month >= target) || bpts[0]).month;
        $('#g-mbox').innerHTML = sel('g-m', 'Revente : future Brent de l\'échéance', opts, def);
        $('#g-m').addEventListener('input', cargo);
        $('#k-box').innerHTML = sel('k-near', 'Achat : échéance', opts, bpts[0].month) + sel('k-far', 'Vente : échéance', opts, bpts[Math.min(6, bpts.length - 1)].month);
        ['#k-near', '#k-far'].forEach(s => $(s).addEventListener('input', carryCalc));
      };
      const cargo = () => {
        const fut = bpts.find(p => p.month === $('#g-m').value), vol = +$('#g-size').value;
        if (!fut) return;
        const o = {buyPrice: val('g-buy') ?? 0, buyDiff: val('g-bdiff') ?? 0, freight: val('g-freight') ?? 0, insurancePct: val('g-ins') ?? 0,
          lossPct: val('g-loss') ?? 0, other: val('g-other') ?? 0, rate: (val('g-rate') ?? 0) / 100, days: val('g-days') ?? 0,
          sellPrice: fut.price, sellDiff: val('g-sdiff') ?? 0, volume: vol};
        const c = Tools.cargo(o), shock = val('g-shock') ?? 0;
        const unhedged = c.margin + shock, hedged = c.margin;
        $('#g-out').innerHTML = `<table style="margin-top:8px"><thead><tr><th>Poste</th><th class="r">$/b</th><th class="r">Total</th></tr></thead><tbody>
          ${c.lines.map(([l, v]) => `<tr><td>${esc(l)}</td><td class="r">${fr(v, 2)}</td><td class="r">${fr(v * vol / 1e6, 2)} M$</td></tr>`).join('')}
          <tr><td><b>Coût rendu</b></td><td class="r"><b>${fr(c.cost, 2)}</b></td><td class="r"><b>${fr(c.cost * vol / 1e6, 2)} M$</b></td></tr>
          <tr><td>Revente (future ${esc(fut.symbol)} + différentiel)</td><td class="r">${fr(c.sell, 2)}</td><td class="r">${fr(c.sell * vol / 1e6, 2)} M$</td></tr>
          <tr><td><b>Marge</b></td><td class="r"><b class="${c.margin >= 0 ? 'up' : 'down'}">${signed(c.margin, 2)}</b></td><td class="r"><b>${signed(c.total / 1e6, 2)} M$</b></td></tr></tbody></table>
          <div class="tiles" style="margin-top:12px">${tile('Seuil de rentabilité', fr(c.breakEvenSell, 2), ' $/b', 'prix du future à la revente')}
            ${tile('Sans couverture, après le choc', signed(unhedged * vol / 1e6, 2), ' M$', `choc de ${signed(shock, 1)} $/b sur le brut transporté`)}
            ${tile('Couvert par un future vendu', signed(hedged * vol / 1e6, 2), ' M$', 'le gain ou la perte du future compense le choc')}</div>
          <div class="src">Couverture : vendre ${fr(vol / 1000, 0)} contrats Brent de l'échéance de revente le jour de l'achat. Le risque qui reste est celui des différentiels (base) : l'écart entre le prix physique et le future peut bouger pendant le voyage.</div>`;
      };
      const carryCalc = () => {
        const n = bpts.find(p => p.month === $('#k-near').value), f = bpts.find(p => p.month === $('#k-far').value);
        if (!n || !f) return;
        const months = (+f.month.slice(0, 4) - +n.month.slice(0, 4)) * 12 + (+f.month.slice(5) - +n.month.slice(5));
        if (months <= 0) { $('#k-out').innerHTML = '<p>Choisis une échéance de vente plus lointaine que celle d\'achat.</p>'; return; }
        const o = Tools.carry({near: n.price, far: f.price, months, rate: (val('g-rate') ?? 0) / 100, storage: val('k-storage') ?? 0});
        $('#k-out').innerHTML = `<p>Écart ${esc(f.symbol)} − ${esc(n.symbol)} sur ${months} mois : <b>${signed(o.spread, 2)} $/b</b>${o.spread < 0 ? ' (la courbe est en backwardation : le marché paie pour sortir le pétrole des cuves, pas pour l\'y garder)' : ''}. Coût du stockage ${fr(o.storage, 2)} $/b, financement ${fr(o.financing, 2)} $/b. Résultat : <b class="${o.profit >= 0 ? 'up' : 'down'}">${signed(o.profit, 2)} $/b</b>.</p>`;
      };
      fillCargoMonths(); cargo(); carryCalc();
      ['g-size', 'g-buy', 'g-bdiff', 'g-freight', 'g-ins', 'g-loss', 'g-other', 'g-rate', 'g-sdiff', 'g-shock'].forEach(id => $('#' + id).addEventListener('input', () => { cargo(); carryCalc(); }));
      $('#g-days').addEventListener('input', () => { fillCargoMonths(); cargo(); carryCalc(); });
      $('#k-storage').addEventListener('input', carryCalc);

      /* --- valeur d'un brut --- */
      const value = () => {
        const br = val('v-brent');
        if (br == null) { $('#v-out').innerHTML = '<p>Saisis un prix du Brent.</p>'; return; }
        const items = [{yieldPct: val('v-y1') ?? 0, price: val('v-p1') ?? 0}, {yieldPct: val('v-y2') ?? 0, price: val('v-p2') ?? 0},
          {yieldPct: val('v-y3') ?? 0, price: br * (val('v-p3') ?? 0) / 100}, {yieldPct: val('v-y4') ?? 0, price: br * (val('v-p4') ?? 0) / 100}];
        const g = Tools.gpw(items), netback = g.value - (val('v-ref') ?? 0) - (val('v-frt') ?? 0), diff = netback - br;
        $('#v-out').innerHTML = `<div class="tiles">${tile('Valeur des produits', fr(g.value, 2), ' $/b', `rendements totaux ${fr(g.totalYield, 1)} %`)}
          ${tile('Prix maximal payable', fr(netback, 2), ' $/b', 'produits − raffinage − fret')}
          ${tile('Différentiel implicite', signed(diff, 2), ' $/b', diff >= 0 ? 'au-dessus du Brent' : 'sous le Brent')}</div>
          <p>Avec ces rendements, un raffineur peut payer ce brut jusqu'à ${fr(netback, 2)} $/b, soit ${signed(diff, 2)} $/b face au Brent. Augmente la part de lourds pour voir la décote d'un brut lourd et soufré se creuser.</p>`;
      };
      value();
      ['v-y1', 'v-p1', 'v-y2', 'v-p2', 'v-y3', 'v-p3', 'v-y4', 'v-p4', 'v-ref', 'v-frt', 'v-brent'].forEach(id => $('#' + id).addEventListener('input', value));
    }

    return {offre, flux, chaine, positions, outils};
  }
  return {make};
})();
