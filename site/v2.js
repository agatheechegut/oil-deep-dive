/* Vues de la V2 : mouvements du jour, prévisions et saisonnalité, qui achète à qui, transmission,
   entreprises, trade finance, risques, rejeux de crises. Les séries longues viennent de data/deep.json,
   chargé à la première visite d'une de ces pages. Aucun chiffre n'est écrit à la main ici. */
const V2 = (() => {
  const {line, bars, hbars, nf, esc, css} = Charts;

  function make(h) {
    const {tile, src, seg, bindSeg, fr, signed, dayFr, monthFr, lastOf, $, chip, getM, getN, getD} = h;
    const URL = {
      yahoo: 'https://finance.yahoo.com/', eia: 'https://www.eia.gov/opendata/',
      bulletin: 'https://energy.ec.europa.eu/data-and-analysis/weekly-oil-bulletin_en',
      comtrade: 'https://comtradeplus.un.org/', imports: 'https://www.eia.gov/opendata/browser/crude-oil-imports',
      malaysia: 'https://www.eia.gov/todayinenergy/detail.php?id=64544',
      sofr: 'https://www.newyorkfed.org/markets/reference-rates/sofr', steo: 'https://www.eia.gov/outlooks/steo/',
    };
    const MOIS = ['janv.', 'févr.', 'mars', 'avr.', 'mai', 'juin', 'juil.', 'août', 'sept.', 'oct.', 'nov.', 'déc.'];
    const ml = ym => `${MOIS[+ym.slice(5, 7) - 1]} ${ym.slice(2, 4)}`;
    const hyp = '<span class="hyp" title="Hypothèse à saisir : aucune source gratuite ne publie cette valeur">hypothèse</span>';
    const num = (id, label, value, step = 'any', note = '', dec = 2) => `<label class="field"><span>${label}${note ? ` ${note}` : ''}</span>
      <input type="number" id="${id}" value="${value == null ? '' : +(+value).toFixed(dec)}" step="${step}" inputmode="decimal"></label>`;
    const val = id => { const v = parseFloat(String($('#' + id)?.value ?? '').replace(',', '.')); return Number.isFinite(v) ? v : null; };
    const money = v => v == null ? '—' : Math.abs(v) >= 1e6 ? `${signed(v / 1e6, 2)} M$` : `${signed(v / 1e3, 0)} k$`;
    const moneyU = v => v == null ? '—' : Math.abs(v) >= 1e6 ? `${fr(v / 1e6, 2)} M$` : `${fr(v / 1e3, 0)} k$`;
    const withDeep = (root, draw) => {
      root.innerHTML = '<div class="empty">Chargement des séries…</div>';
      getD().then(D => { if (!D) { root.innerHTML = '<div class="empty">Données détaillées indisponibles pour l\'instant (deep.json).</div>'; return; } draw(D); });
    };
    const toDate = d => d.length === 7 ? d + '-01' : d;

    /* ------------------------------------------------------------------ mouvements du jour */
    function mouvements(root) {
      const M = getM(), mv = M.move;
      withDeep(root, D => {
        const R = D.moves || {recent: [], top: []};
        const N = getN();
        const near = mv ? (N?.events || []).filter(e => e.event.date && Math.abs(Date.parse(e.event.date) - Date.parse(mv.date)) <= 2.5 * 864e5).slice(0, 5) : [];
        root.innerHTML = `<div class="head"><h1>Pourquoi le Brent a bougé</h1><p class="lede">Chaque séance, une partie du mouvement du Brent suit les autres marchés (dollar, actions, métaux) ; le reste est propre au pétrole. Le code sépare les deux, puis met en face les news vérifiées du jour : c'est là qu'il faut chercher l'explication de la part propre au pétrole.</p></div>
          ${mv ? `<div class="card"><h2>Séance du ${dayFr(mv.date)}</h2><p class="big">${esc(mv.sentence)}</p>
            <div class="tiles">${tile('Variation du Brent', signed(mv.move), ' $/b', `${signed(mv.move_pct)} %, à ${fr(mv.price)} $/b`)}
              ${mv.market != null ? tile('Part des marchés larges', signed(mv.market), ' $/b', 'dollar, actions, cuivre, or') : ''}
              ${mv.own != null ? tile('Part propre au pétrole', signed(mv.own), ' $/b', 'offre, stocks, géopolitique, positions') : ''}
              ${mv.r2 != null ? tile('Pouvoir explicatif des marchés', fr(mv.r2 * 100, 0), ' %', `R² sur ${mv.window} séances`) : ''}</div>
            ${mv.contrib ? `<table><thead><tr><th>Marché</th><th class="r">Variation du jour</th><th class="r">Bêta du Brent</th><th class="r">Effet sur le Brent</th></tr></thead><tbody>
              ${mv.contrib.map(c => `<tr><td>${esc(c.label)}</td><td class="r">${signed(c.factor_move)} %</td><td class="r">${fr(c.beta, 2)}</td><td class="r">${signed(c.usd)} $/b</td></tr>`).join('')}</tbody></table>` : ''}
            <h3 style="margin-top:16px">Ce qui a bougé autour</h3>
            <table><tbody>${mv.context.filter(c => c.value != null).map(c => `<tr><td>${esc(c.label)}</td><td class="r">${signed(c.value)} ${esc(c.unit)}</td></tr>`).join('')}</tbody></table>
            ${src('Yahoo Finance, calcul (régression sur 250 séances)', URL.yahoo, mv.date)}</div>`
          : '<div class="empty">Pas encore de séance à décomposer.</div>'}
          <div class="card" style="margin-top:16px"><h2>News vérifiées autour de cette séance</h2>
            ${near.length ? near.map(e => `<div class="event"><div class="meta">${chip(e.event.status)} ${e.event.date ? dayFr(e.event.date) : ''}</div><h3><a href="#news">${esc(e.event.title)}</a></h3>
              <ul class="bul">${(e.summary?.bullets || []).slice(0, 2).map(b => `<li>${esc(b.replace(/\s*\[[FDC]\d+\]/g, ''))}</li>`).join('')}</ul></div>`).join('')
              : '<div class="empty">Aucune news vérifiée à deux jours près. La part propre au pétrole reste à expliquer.</div>'}</div>
          <div class="card" style="margin-top:16px"><h2>Le dernier mois, séance par séance</h2><div class="sub">Variation du Brent premier mois. Survole une barre pour voir la part des marchés et la part propre au pétrole.</div>
            <div id="ch-mv"></div></div>
          <div class="card" style="margin-top:16px"><h2>Les plus fortes séances</h2><div class="sub">Plus fortes variations en % depuis que les bêtas peuvent être estimés, hors changements d'échéance.</div>
            <table><thead><tr><th>Séance</th><th class="r">Variation</th><th class="r">Marchés larges</th><th class="r">Propre au pétrole</th></tr></thead><tbody>
            ${[...R.top].sort((a, b) => Math.abs(b.move_pct) - Math.abs(a.move_pct)).map(x => `<tr><td>${dayFr(x.date)}</td><td class="r">${signed(x.move_pct)} % (${signed(x.move)} $)</td><td class="r">${x.market != null ? signed(x.market) + ' $' : '—'}</td><td class="r">${x.own != null ? signed(x.own) + ' $' : '—'}</td></tr>`).join('')}</tbody></table>
            <div class="note">${esc(R.method || '')} C'est une décomposition statistique, pas une causalité : elle dit quelle part du mouvement ressemble à un mouvement de marché général. Les jours de changement d'échéance du premier mois sont signalés, car la variation compare alors deux contrats.</div></div>`;
        bars($('#ch-mv'), {id: 'mv', unit: '$/b', valueLabel: 'Variation', xLabel: 'Séance', colorPos: '--s1', colorNeg: '--s2',
          items: R.recent.map(x => ({label: x.date.slice(8) + '/' + x.date.slice(5, 7), value: x.move,
            note: x.roll ? 'changement d\'échéance' : x.market != null ? `marchés ${signed(x.market)} $, pétrole ${signed(x.own)} $` : ''}))});
      });
    }

    /* ------------------------------------------------------------------ prévisions et saisonnalité */
    function previsions(root) {
      const M = getM();
      withDeep(root, D => {
        const S = D.seasonal || {};
        const imp = S.implied || [], impR = S.implied_realized || [];
        const fc = (M.balance?.price_forecast?.brent || []).filter(p => p[0].slice(0, 7) >= M.today.slice(0, 7)).slice(0, 13);
        root.innerHTML = `<div class="head"><h1>Prévisions et saisonnalité</h1><p class="lede">Personne ne connaît le prix de demain. On peut dire ce que le marché paie aujourd'hui pour chaque mois (la courbe), ce que prévoit l'EIA, quelle fourchette les options jugent probable, et ce qui revient chaque année à la même saison.</p></div>
          <div class="card"><h2>Fourchette implicite du Brent</h2><div class="sub">Si la volatilité implicite du jour${S.ovx ? ` (OVX ${fr(S.ovx[1], 1)} %)` : ''} s'appliquait au Brent, le prix aurait 68 % de chances d'être dans la bande foncée et 95 % dans la bande claire, à chaque échéance. Centre : le prix à terme.</div>
            <div id="ch-imp"></div>
            <table style="margin-top:10px"><thead><tr><th>Échéance</th><th class="r">Future</th><th class="r">68 %</th><th class="r">95 %</th><th class="r">95 % avec la volatilité réalisée${S.rv60 ? ` (${fr(S.rv60, 1)} %)` : ''}</th></tr></thead><tbody>
            ${imp.map((x, i) => `<tr><td>${monthFr(x.month)} (${esc(x.symbol || '')}, ${x.days} j)</td><td class="r">${fr(x.future)}</td><td class="r">${fr(x.p68[0])} à ${fr(x.p68[1])}</td><td class="r">${fr(x.p95[0])} à ${fr(x.p95[1])}</td><td class="r">${impR[i] ? `${fr(impR[i].p95[0])} à ${fr(impR[i].p95[1])}` : '—'}</td></tr>`).join('')}</tbody></table>
            <div class="note">Loi log-normale centrée sur le prix à terme. L'OVX mesure la volatilité des options sur le WTI (ETF USO) : c'est une approximation pour le Brent. Les queues réelles sont plus épaisses : mars 2026 est sorti de toutes ces fourchettes.</div>
            ${src('Yahoo Finance (courbe Brent, OVX), calcul', URL.yahoo, S.ovx?.[0])}</div>
          <div class="card" style="margin-top:16px"><h2>Prévision de l'EIA et courbe à terme</h2><div class="sub">Le Short-Term Energy Outlook prévoit un prix spot moyen mois par mois ; la courbe donne le prix auquel on peut traiter aujourd'hui.</div>
            <div id="ch-fc2"></div>${src('EIA, STEO (BREPUUS) et Yahoo Finance', URL.steo)}</div>
          <div class="card" style="margin-top:16px"><h2>Saisonnalité du Brent</h2><div class="sub">Variation moyenne du prix mensuel moyen, par mois calendaire, depuis ${S.brent_since ? monthFr(S.brent_since) : '—'}. La saisonnalité du brut est faible et instable : la dispersion d'une année à l'autre écrase la moyenne.</div>
            <div id="ch-sb"></div>
            <table style="margin-top:10px"><thead><tr><th>Mois</th><th class="r">Moyenne</th><th class="r">Médiane</th><th class="r">Années en hausse</th><th class="r">Cette année</th></tr></thead><tbody>
            ${(S.brent_by_month || []).map(x => `<tr><td>${esc(x.label)}</td><td class="r">${signed(x.mean)} %</td><td class="r">${signed(x.median)} %</td><td class="r">${x.up_pct != null ? fr(x.up_pct, 0) + ' %' : '—'} (${x.n} ans)</td><td class="r">${x.current != null ? signed(x.current) + ' %' : '—'}</td></tr>`).join('')}</tbody></table>
            ${src('EIA, Brent spot mensuel (RBRTE)', URL.eia)}</div>
          <div class="card" style="margin-top:16px"><h2>Saisonnalité des marges de raffinage</h2><div class="sub">Crack face au Brent, prix spot mensuels. L'essence est chère avant l'été (saison de conduite aux États-Unis), le diesel et le fioul en hiver. C'est là que la saisonnalité est la plus nette.</div>
            <div class="bar">${seg('ck', [['essence', 'Essence'], ['diesel', 'Diesel'], ['kerosene', 'Kérosène']], 'essence')}</div><div id="ch-ck2"></div>
            ${src('EIA, prix spot New York Harbor et golfe du Mexique, calcul 42 × produit − Brent', URL.eia)}</div>`;
        if (imp.length) {
          const cats = imp.map(x => ml(x.month));
          line($('#ch-imp'), {xType: 'cat', categories: cats, unit: '$/b', title: 'Fourchette implicite', table: false,
            band: {name: 'Fourchette à 95 %', lower: imp.map(x => [ml(x.month), x.p95[0]]), upper: imp.map(x => [ml(x.month), x.p95[1]])},
            series: [{name: 'Bas de la fourchette à 68 %', color: '--s2', data: imp.map(x => [ml(x.month), x.p68[0]]), markers: true},
                     {name: 'Prix à terme', color: '--s1', data: imp.map(x => [ml(x.month), x.future]), markers: true},
                     {name: 'Haut de la fourchette à 68 %', color: '--s3', data: imp.map(x => [ml(x.month), x.p68[1]]), markers: true}]});
        } else $('#ch-imp').innerHTML = '<div class="empty">Courbe ou OVX indisponible.</div>';
        const curve = M.curves.brent?.points || [];
        const months = [...new Set([...fc.map(p => p[0].slice(0, 7)), ...curve.map(p => p.month)])].sort().slice(0, 15);
        line($('#ch-fc2'), {xType: 'cat', categories: months.map(ml), unit: '$/b', title: 'EIA et courbe',
          series: [{name: 'Prévision EIA', color: '--s2', markers: true, data: fc.filter(p => months.includes(p[0].slice(0, 7))).map(p => [ml(p[0]), p[1]])},
                   {name: 'Courbe Brent (NYMEX)', color: '--s1', markers: true, data: curve.filter(p => months.includes(p.month)).map(p => [ml(p.month), p.price])}]});
        bars($('#ch-sb'), {id: 'sb', unit: '%', valueLabel: 'Variation moyenne', xLabel: 'Mois', table: false,
          items: (S.brent_by_month || []).map(x => ({label: x.label, value: x.mean, note: `médiane ${signed(x.median)} %, en hausse ${x.up_pct} % des années`}))});
        const drawCk = k => {
          const p = S.cracks?.[k] || [];
          const cats = p.map(x => x.label);
          line($('#ch-ck2'), {xType: 'cat', categories: cats, unit: '$/b', title: 'Crack par mois',
            band: {name: 'Plage des 10 dernières années', lower: p.filter(x => x.min != null).map(x => [x.label, x.min]), upper: p.filter(x => x.max != null).map(x => [x.label, x.max])},
            series: [{name: 'Moyenne sur 10 ans', color: '--s3', data: p.filter(x => x.mean != null).map(x => [x.label, x.mean])},
                     {name: 'Cette année', color: '--s1', markers: true, data: p.filter(x => x.current != null).map(x => [x.label, x.current])}]});
        };
        drawCk('essence'); bindSeg(root, 'ck', drawCk);
      });
    }

    /* ------------------------------------------------------------------ qui achète à qui */
    function clients(root) {
      withDeep(root, D => {
        const F = D.flows || {}, U = F.us, W = F.world || {}, codes = Object.keys(W);
        const my = F.malaysia;
        root.innerHTML = `<div class="head"><h1>Qui achète à qui</h1><p class="lede">Le pétrole va là où il vaut le plus, compte tenu du fret, de la qualité et des sanctions. Depuis 2022, la Russie vend surtout à l'Inde et à la Chine ; les États-Unis importent du brut lourd canadien tout en exportant leur brut léger.</p></div>
          <div class="card"><h2>Importations de brut des États-Unis</h2>
            ${U ? `<div class="sub">Douze mois de ${monthFr(U.from)} à ${monthFr(U.to)} : ${fr(U.total_mbd)} Mb/j au total. Entre parenthèses : part du total.</div>
            <div class="grid g2"><div><h3>Par pays d'origine</h3><div id="hb-us"></div></div><div><h3>Par qualité</h3><div id="hb-gr"></div>
              <div class="note">Les raffineries du golfe du Mexique sont conçues pour du brut lourd et soufré : elles achètent au Canada, au Mexique et en Colombie, alors que le pays produit surtout du brut léger.</div></div></div>
            <h3 style="margin-top:16px">Cinq premiers fournisseurs, mois par mois</h3><div id="ch-us"></div>` : '<div class="empty">Importations américaines indisponibles.</div>'}
            ${src('EIA, importations de brut par pays d\'origine et par qualité', URL.imports, U ? toDate(U.to) : null)}</div>
          <div class="card" style="margin-top:16px"><h2>Les grands importateurs</h2>
            ${codes.length ? `<div class="bar">${seg('rep', codes.map(c => [c, W[c].reporter]), codes[0])}</div><div id="w-out"></div>` : '<div class="empty">Données UN Comtrade indisponibles.</div>'}
            <div class="note">Données annuelles déclarées aux douanes par le pays importateur (code SH 2709, huiles brutes). Conversion en barils par jour avec un facteur moyen de ${fr(F.bpt || 7.33, 2)} barils par tonne : indicative, car un brut lourd compte moins de barils par tonne qu'un brut léger.</div>
            ${src('UN Comtrade, API publique', URL.comtrade)}</div>
          ${my ? `<div class="card" style="margin-top:16px"><h2>Le brut « malaisien » de la Chine</h2>
            <div class="tiles">${tile(`Importations chinoises déclarées de Malaisie, ${my.year}`, fr(my.imports_mbd), ' Mb/j', 'UN Comtrade, converti')}
              ${tile(`Production de brut de la Malaisie, ${my.year}`, fr(my.production_mbd), ' Mb/j', 'EIA, STEO (COPR_MY)')}
              ${tile('Rapport', fr(my.ratio, 1), ' ×', 'importations / production')}</div>
            <p>La Chine déclare importer de Malaisie plus de brut que la Malaisie n'en produit. Selon l'EIA, l'écart vient de cargaisons parties d'Iran puis réétiquetées ou transbordées pour contourner les sanctions.</p>
            ${src('EIA, Today in Energy (11 février 2025)', URL.malaysia)}</div>` : ''}`;
        if (U) {
          hbars($('#hb-us'), {unit: 'Mb/j', rows: U.origins.map(o => ({label: o.name, value: o.mbd, sub: `(${fr(o.share, 1)} %)`}))});
          hbars($('#hb-gr'), {unit: 'Mb/j', color: '--s3', rows: U.grades.map(o => ({label: o.name, value: o.mbd, sub: `(${fr(o.share, 1)} %)`}))});
          const cols = ['--s1', '--s2', '--s3', '--s4', '--muted'];
          line($('#ch-us'), {xType: 'date', unit: 'Mb/j', title: 'Importations par pays',
            series: Object.entries(U.monthly).map(([n, s], i) => ({name: n, color: cols[i], data: s}))});
        }
        if (codes.length) {
          const draw = c => {
            const r = W[c];
            $('#w-out').innerHTML = `<div class="tiles">${tile(`Importations de brut, ${r.year}`, fr(r.total_mt, 0), ' Mt', `environ ${fr(r.total_mbd)} Mb/j`)}
              ${tile('Premier fournisseur', esc(r.partners[0]?.name || '—'), '', r.partners[0] ? `${fr(r.partners[0].share, 1)} % du total` : '', true)}</div><div id="hb-w"></div>`;
            hbars($('#hb-w'), {unit: 'Mb/j', color: '--s2', rows: r.partners.slice(0, 12).map(p => ({label: p.name, value: p.mbd, sub: `(${fr(p.share, 1)} %)`}))});
          };
          draw(codes[0]); bindSeg(root, 'rep', draw);
        }
      });
    }

    /* ------------------------------------------------------------------ transmission */
    function transmission(root) {
      withDeep(root, D => {
        const T = D.transmission || {}, B = T.betas || [], L = T.lags || {}, P = T.pump || {};
        const lk = Object.keys(L), pk = Object.keys(P);
        root.innerHTML = `<div class="head"><h1>Transmission entre marchés</h1><p class="lede">Un choc sur le brut se propage : aux produits raffinés le jour même, au gaz s'il y a substitution, au fret quand les routes changent, et à la pompe avec quelques semaines de retard. Les chiffres ci-dessous mesurent ces liens sur les données récentes.</p></div>
          <div class="card"><h2>Quand le Brent prend 1 %, de combien bougent les autres ?</h2><div class="sub">Bêta sur rendements quotidiens, 250 dernières séances. Corrélation entre parenthèses : un bêta n'a de sens que si la corrélation est nette.</div>
            <div id="hb-beta"></div>
            <div class="note">Le fret n'a pas d'indice gratuit (Baltic Exchange) : les actions d'armateurs servent de proxy, imparfait, car elles intègrent aussi la valeur des navires et les dividendes.</div>
            ${src('Yahoo Finance, calcul', URL.yahoo)}</div>
          <div class="card" style="margin-top:16px"><h2>Qui réagit le premier ?</h2><div class="sub">Corrélation entre le Brent du jour J et l'autre marché à J + k. Un pic à k = 0 : réaction le jour même. Un pic à k = +1 : l'autre marché suit avec un jour de retard.</div>
            ${lk.length ? `<div class="bar">${seg('lag', lk.map(k => [k, L[k].label.replace(/ \(.*\)$/, '')]), lk[0])}</div><div id="ch-lag"></div>` : '<div class="empty">Pas assez de données.</div>'}
            ${src('Yahoo Finance, calcul sur 500 séances', URL.yahoo)}</div>
          <div class="card" style="margin-top:16px"><h2>Du Brent à la pompe : vite à la hausse, lentement à la baisse ?</h2>
            <div class="sub">Prix hors taxes à la pompe (bulletin pétrolier de la Commission européenne) face au Brent converti en €/L. Régression des variations hebdomadaires sur celles du Brent, avec quatre semaines de retard, séparément quand le Brent monte et quand il baisse.</div>
            ${pk.length ? `<div class="bar">${seg('pump', pk.map(k => [k, P[k].label]), pk[0])}</div><div id="pump-out"></div>` : '<div class="empty">Bulletin pétrolier indisponible.</div>'}
            ${src('Commission européenne, Weekly Oil Bulletin ; EIA (Brent) ; Yahoo Finance (euro-dollar)', URL.bulletin, T.bulletin_last)}</div>`;
        hbars($('#hb-beta'), {unit: '', decimals: 2, rows: B.map(b => ({label: b.label, value: b.beta, sub: `(corr. ${fr(b.corr, 2)})`, color: b.beta < 0 ? '--s2' : '--s1'}))});
        if (lk.length) {
          const drawL = k => bars($('#ch-lag'), {id: 'lag', unit: '', decimals: 2, tickDecimals: 1, valueLabel: 'Corrélation', xLabel: 'Décalage',
            items: L[k].lags.map(x => ({label: x.lag === 0 ? 'J' : `J${x.lag > 0 ? '+' : '−'}${Math.abs(x.lag)}`, value: x.corr, note: `${x.n} séances`}))});
          drawL(lk[0]); bindSeg(root, 'lag', drawL);
        }
        if (pk.length) {
          const drawP = k => {
            const p = P[k];
            $('#pump-out').innerHTML = `<div class="tiles">${tile('Répercussion la même semaine', fr(p.cumulative[0] * 100, 0), ' %', 'd\'une variation du Brent en c€/L')}
              ${tile('Après quatre semaines', fr(p.cumulative[p.cumulative.length - 1] * 100, 0), ' %', `R² ${fr(p.r2, 2)}, ${p.weeks} semaines`)}
              ${tile('Hausse du Brent, après 4 semaines', fr(p.up[p.up.length - 1] * 100, 0), ' %', 'répercutée à la pompe')}
              ${tile('Baisse du Brent, après 4 semaines', fr(p.down[p.down.length - 1] * 100, 0), ' %', 'répercutée à la pompe')}</div>
              <table><thead><tr><th>Semaines</th>${p.cumulative.map((_, i) => `<th class="r">${i}</th>`).join('')}</tr></thead><tbody>
              <tr><td>Toutes variations</td>${p.cumulative.map(v => `<td class="r">${fr(v * 100, 0)} %</td>`).join('')}</tr>
              <tr><td>Brent en hausse</td>${p.up.map(v => `<td class="r">${fr(v * 100, 0)} %</td>`).join('')}</tr>
              <tr><td>Brent en baisse</td>${p.down.map(v => `<td class="r">${fr(v * 100, 0)} %</td>`).join('')}</tr></tbody></table>
              <div class="grid g2" style="margin-top:12px"><div><h3>Prix hors taxes et Brent, en €/L</h3><div id="ch-pump"></div></div><div><h3>Écart : raffinage, logistique, distribution</h3><div id="ch-marg"></div></div></div>`;
            line($('#ch-pump'), {xType: 'date', unit: '€/L', decimals: 3, tickDecimals: 2, title: 'Pompe et Brent', table: false,
              series: [{name: 'Prix hors taxes', color: '--s1', data: p.pump}, {name: 'Brent en €/L', color: '--s2', data: p.brent_eur}]});
            line($('#ch-marg'), {xType: 'date', unit: '€/L', decimals: 3, tickDecimals: 2, title: 'Écart', series: [{name: 'Hors taxes − Brent', color: '--s3', data: p.margin}]});
          };
          drawP(pk[0]); bindSeg(root, 'pump', drawP);
        }
      });
    }

    /* ------------------------------------------------------------------ entreprises */
    function entreprises(root) {
      withDeep(root, D => {
        const C = D.companies || {rows: [], groups: [], traders: []}, R = C.rows;
        const groups = C.groups.filter(g => R.some(r => r.group === g));
        root.innerHTML = `<div class="head"><h1>Entreprises</h1><p class="lede">Toutes les entreprises du pétrole ne gagnent pas de la même façon. Un producteur vit du prix du brut, un raffineur de la marge entre brut et produits, un armateur du fret, une maison de négoce des écarts de prix et de la logistique. Leurs cours de Bourse le montrent.</p></div>
          <div class="card"><h2>Ce qui fait bouger chaque modèle</h2>
            <div class="scroll" style="max-height:none"><table><thead><tr><th>Entreprise</th><th class="r">Sur 1 an</th><th class="r">Bêta au Brent</th><th class="r">Corrélation au crack</th></tr></thead><tbody>
            ${groups.map(g => `<tr><td colspan="4" style="background:var(--bg)"><b>${esc(g)}</b> <span class="stamp">${esc(C.drivers[g] || '')}</span></td></tr>` +
              R.filter(r => r.group === g).map(r => `<tr><td>${esc(r.name)} <span class="stamp">${esc(r.ticker)}</span></td><td class="r">${signed(r.perf_1y, 1)} %</td><td class="r">${fr(r.beta_brent, 2)}</td><td class="r">${signed(r.corr_crack, 2)}</td></tr>`).join('')).join('')}
            <tr><td><b>Brent premier mois</b></td><td class="r">${signed(C.brent_perf_1y, 1)} %</td><td class="r">1,00</td><td></td></tr></tbody></table></div>
            <div class="note">Bêta : variation de l'action quand le Brent prend 1 %, sur 250 séances. Corrélation au crack : lien entre les rendements de l'action et les variations quotidiennes du crack 3-2-1. Un raffineur doit avoir un bêta faible au Brent et une corrélation positive au crack.</div>
            ${src('Yahoo Finance, calcul', URL.yahoo, R[0]?.date)}</div>
          <div class="card" style="margin-top:16px"><h2>Sur un an, base 100</h2><div class="bar">${seg('grp', groups.map(g => [g, g]), groups[0])}</div><div id="ch-eq"></div></div>
          <div class="card" style="margin-top:16px"><h2>Les maisons de négoce</h2><div class="sub">Non cotées : leurs chiffres viennent de leurs rapports et de la presse. Le bénéfice rapporté au baril traité donne un ordre de grandeur, car il inclut aussi le gaz, l'électricité et parfois les métaux.</div>
            <div class="scroll" style="max-height:none"><table><thead><tr><th>Maison</th><th>Période</th><th class="r">Chiffre d'affaires</th><th class="r">Bénéfice net</th><th class="r">Pétrole traité</th><th class="r">Bénéfice par baril</th><th class="r">Fonds propres</th><th>Source</th></tr></thead><tbody>
            ${C.traders.map(t => `<tr><td><b>${esc(t.name)}</b><div class="stamp">${esc(t.note)}</div></td><td>${esc(t.period)}</td><td class="r">${t.revenue_bn != null ? fr(t.revenue_bn, 1) + ' Md$' : '—'}</td><td class="r">${t.net_profit_bn != null ? fr(t.net_profit_bn, t.net_profit_bn < 1 ? 3 : 1) + ' Md$' : '—'}</td><td class="r">${t.oil_volume_mbd != null ? fr(t.oil_volume_mbd, 1) + ' Mb/j' : '—'}</td><td class="r">${t.profit_per_bbl != null ? fr(t.profit_per_bbl, 2) + ' $/b' : '—'}</td><td class="r">${t.equity_bn != null ? fr(t.equity_bn, 1) + ' Md$' : '—'}</td><td><a href="${esc(t.source_url)}" target="_blank" rel="noopener">${esc(t.source_label)}</a></td></tr>`).join('')}</tbody></table></div>
            <div class="note">Une maison de négoce gagne peu par baril, sur des volumes énormes et avec beaucoup de dette à court terme : sa marge vient des différentiels physiques, du fret, du stockage et des arbitrages, et la volatilité lui profite tant qu'elle peut financer ses appels de marge. Voir la page Trade finance.</div></div>`;
        const cols = ['--s1', '--s2', '--s3', '--s4', '--muted', '--accent'];
        const drawG = g => line($('#ch-eq'), {xType: 'date', unit: 'base 100', decimals: 1, title: g,
          series: [...R.filter(r => r.group === g).map((r, i) => ({name: r.name, color: cols[i % cols.length], data: r.rebased})),
                   {name: 'Brent', color: '--ink', data: C.brent_rebased, width: 1.5}]});
        if (groups.length) { drawG(groups[0]); bindSeg(root, 'grp', drawG); }
      });
    }

    /* ------------------------------------------------------------------ trade finance */
    function desk(root) {
      const M = getM(), F = M.finance || {}, sofr = F.sofr ? F.sofr[1] : (F.irx ? F.irx[1] : 4);
      const b = lastOf(M.prices.brent_spot);
      root.innerHTML = `<div class="head"><h1>Desk et trade finance</h1><p class="lede">Une maison de négoce achète une cargaison de 1 million de barils, soit souvent plus de 70 M$, et la revend quelques semaines plus tard. Elle ne paie presque jamais avec ses fonds propres : une banque ouvre une lettre de crédit, finance la cargaison, et le prix est couvert sur les futures. La marge se joue en cents par baril.</p></div>
        <div class="grid g2">
          <div class="card"><h2>Une cargaison, de l'achat au paiement</h2><ol class="steps-list">
            <li><b>Contrat.</b> Vendeur et acheteur fixent la qualité, le volume, la fenêtre de chargement, l'Incoterm et la formule de prix : souvent la moyenne du Brent daté sur cinq jours autour de la date du connaissement, plus un différentiel.</li>
            <li><b>Lettre de crédit.</b> La banque de l'acheteur s'engage à payer le vendeur sur présentation des documents (règles UCP 600 de la Chambre de commerce internationale). Le vendeur ne court plus le risque de l'acheteur, mais celui de la banque.</li>
            <li><b>Chargement.</b> Le capitaine signe le connaissement (bill of lading), titre de propriété de la cargaison. Un inspecteur certifie la quantité et la qualité.</li>
            <li><b>Couverture.</b> Dès que le prix d'achat est fixé, le négociant vend des futures pour le même volume : il ne garde que le risque de différentiel.</li>
            <li><b>Présentation des documents.</b> Connaissement, facture, certificats : la banque vérifie leur conformité, au mot près, et paie le vendeur, à vue ou à 30 jours.</li>
            <li><b>Revente et remboursement.</b> L'acheteur final paie ; la banque se rembourse ; le négociant rachète ses futures et encaisse la marge, moins les coûts de financement.</li></ol></div>
          <div class="card"><h2>FOB ou CIF : qui paie quoi</h2>
            <table><thead><tr><th></th><th>FOB (franco à bord)</th><th>CIF (coût, assurance, fret)</th></tr></thead><tbody>
              <tr><td>Navire et fret</td><td>Acheteur</td><td>Vendeur</td></tr>
              <tr><td>Assurance du transport</td><td>Acheteur</td><td>Vendeur</td></tr>
              <tr><td>Transfert du risque</td><td>Au chargement</td><td>Au chargement</td></tr>
              <tr><td>Prix</td><td>Au port de départ</td><td>Au port d'arrivée : FOB + fret + assurance</td></tr></tbody></table>
            <div class="note">En CIF, le vendeur paie le fret mais le risque passe à l'acheteur dès le chargement : une avarie en mer se règle avec l'assureur. En DAP ou DES, le vendeur garde le risque jusqu'à la livraison.</div>
            <h3 style="margin-top:14px">Taux de référence</h3>
            <div class="tiles">${tile('SOFR', F.sofr ? fr(F.sofr[1], 2) : '—', ' %', F.sofr ? `New York Fed, ${dayFr(F.sofr[0])}` : 'indisponible')}
              ${tile('Bons du Trésor à 13 semaines', F.irx ? fr(F.irx[1], 2) : '—', ' %', F.irx ? `Yahoo Finance, ${dayFr(F.irx[0])}` : '')}</div>
            <div id="ch-sofr"></div>${src('New York Fed, SOFR', URL.sofr, F.sofr?.[0])}</div>
        </div>
        <div class="card" style="margin-top:16px"><h2>Financer une cargaison</h2><div class="sub">La banque avance une part de la valeur ; le reste, et le dépôt de garantie des futures, sort des fonds propres du négociant. Les frais et taux marqués « hypothèse » se négocient banque par banque.</div>
          <div class="form">${num('f-vol', 'Volume (barils)', 1000000, 10000, '', 0)}${num('f-px', 'Prix ($/b)', b ? b[1] : 80, 0.01, b ? '<span class="stamp">Brent spot du jour</span>' : '')}
            ${num('f-days', 'Durée du financement (jours)', 60, 1, '', 0)}${num('f-lc', 'Commission de lettre de crédit (% par trimestre)', 0.15, 0.01, hyp)}
            ${num('f-adv', 'Part financée par la banque (%)', 90, 1, hyp, 0)}${num('f-sofr', 'SOFR (%)', sofr, 0.01, F.sofr ? '<span class="stamp">du jour</span>' : '')}
            ${num('f-spread', 'Marge de la banque (points)', 1.5, 0.05, hyp)}${num('f-im', 'Dépôt de garantie par contrat de 1 000 b ($)', 8000, 100, hyp, 0)}
            ${num('f-gross', 'Marge brute du négoce ($/b)', 1.5, 0.05, hyp)}${num('f-hedge', 'Part couverte par des futures (%)', 100, 5, '', 0)}</div>
          <div id="f-out"></div></div>
        <div class="card" style="margin-top:16px"><h2>D'où vient la marge d'un négociant</h2><ul class="hl">
          <li><b>Différentiels physiques</b> : acheter un brut sous sa valeur de raffinage et le vendre là où il manque. Voir « Valeur d'un brut » dans les Outils.</li>
          <li><b>Fret et logistique</b> : affréter au bon moment, combiner des cargaisons, choisir la route. Voir le simulateur de cargaison.</li>
          <li><b>Stockage</b> : en contango, stocker et vendre à terme rapporte l'écart de prix moins le coût du stockage.</li>
          <li><b>Mélange (blending)</b> : assembler des qualités pour atteindre une spécification qui vaut plus que ses composants.</li>
          <li><b>Optionalité</b> : un contrat qui laisse choisir la date, le port ou la qualité vaut plus en période de volatilité.</li></ul>
          <div class="note">Le risque principal n'est pas le prix, couvert, mais la liquidité : quand le prix flambe, les futures vendus en couverture déclenchent des appels de marge à payer tout de suite, alors que le gain sur la cargaison n'arrive qu'à la revente. En 2022, plusieurs maisons ont dû lever des milliards de lignes de crédit pour tenir.</div></div>`;
      if (F.sofr_series?.length) line($('#ch-sofr'), {xType: 'date', unit: '%', decimals: 2, height: 160, table: false, series: [{name: 'SOFR', color: '--s1', data: F.sofr_series}]});
      const calc = () => {
        const o = {volume: val('f-vol') ?? 0, price: val('f-px') ?? 0, days: Math.max(val('f-days') ?? 1, 1), lcPct: val('f-lc') ?? 0,
          advancePct: val('f-adv') ?? 0, sofr: val('f-sofr') ?? 0, spread: val('f-spread') ?? 0, initialMargin: val('f-im') ?? 0,
          grossMargin: val('f-gross') ?? 0, hedgedPct: val('f-hedge') ?? 0};
        const r = Tools.finance(o);
        $('#f-out').innerHTML = `<table><thead><tr><th>Poste</th><th class="r">Montant</th><th class="r">$/b</th></tr></thead><tbody>
          <tr><td>Valeur de la cargaison</td><td class="r">${moneyU(r.value)}</td><td class="r">${fr(o.price, 2)}</td></tr>
          <tr><td>Financé par la banque</td><td class="r">${moneyU(r.financed)}</td><td></td></tr>
          <tr><td>Commission de lettre de crédit</td><td class="r">${moneyU(r.lcFee)}</td><td class="r">${fr(r.lcFee / o.volume, 3)}</td></tr>
          <tr><td>Intérêts (SOFR + marge)</td><td class="r">${moneyU(r.interest)}</td><td class="r">${fr(r.interest / o.volume, 3)}</td></tr>
          <tr><td>Marge brute du négoce</td><td class="r">${moneyU(r.gross)}</td><td class="r">${fr(o.grossMargin, 3)}</td></tr>
          <tr><td><b>Marge nette</b></td><td class="r"><b class="${r.net >= 0 ? 'up' : 'down'}">${money(r.net)}</b></td><td class="r"><b>${signed(r.netPerBbl, 3)}</b></td></tr></tbody></table>
          <div class="tiles" style="margin-top:12px">${tile('Fonds propres mobilisés', moneyU(r.equity), '', 'part non financée + dépôt de garantie')}
            ${tile('Rendement annualisé des fonds propres', r.roe != null ? fr(r.roe * 100, 1) : '—', ' %', `sur ${o.days} jours`)}
            ${[10, 20, 40].map(s => tile(`Appel de marge si +${s} $/b`, moneyU(r.marginCall(s)), '', 'à payer tout de suite sur les futures vendus')).join('')}</div>`;
      };
      calc();
      ['f-vol', 'f-px', 'f-days', 'f-lc', 'f-adv', 'f-sofr', 'f-spread', 'f-im', 'f-gross', 'f-hedge'].forEach(id => $('#' + id).addEventListener('input', calc));
    }

    /* ------------------------------------------------------------------ risques */
    function risques(root) {
      withDeep(root, D => {
        const K = D.risk;
        if (!K || !K.prices?.length) { root.innerHTML = '<div class="empty">Historique de prix indisponible.</div>'; return; }
        const keys = K.keys, H = K.hedge;
        const def = {brent_phys: 1000000, brent_fut: -1000000};
        root.innerHTML = `<div class="head"><h1>Risk management</h1><p class="lede">Un négociant détient une cargaison physique et la couvre avec des futures. Combien peut-il perdre en une journée ? La VaR répond avec l'historique réel des prix ; les scénarios de stress rejouent les pires journées de 2020 et de 2026.</p></div>
          <div class="card"><h2>Portefeuille</h2><div class="sub">Positions en barils : positif = acheteur, négatif = vendeur. Par défaut : une cargaison de 1 million de barils de Brent physique, couverte par la vente de 1 000 futures Brent.</div>
            <div class="form">${keys.map(k => num('r-' + k, esc(K.labels[k] || k), def[k] ?? 0, 10000, '', 0)).join('')}
              <label class="field"><span>Niveau de confiance</span><select id="r-conf"><option value="0.95">95 %</option><option value="0.99" selected>99 %</option></select></label></div>
            <div id="r-out"></div>
            ${src(`Prix quotidiens alignés du ${dayFr(K.dates[0])} au ${dayFr(K.dates[K.dates.length - 1])} : Yahoo Finance (futures) et EIA (Brent spot)`, URL.yahoo, K.dates[K.dates.length - 1])}</div>
          <div class="card" style="margin-top:16px"><h2>Distribution des résultats quotidiens</h2><div id="ch-pnl"></div></div>
          <div class="card" style="margin-top:16px"><h2>Ratio de couverture</h2>
            ${H ? `<div class="tiles">${tile('Ratio de variance minimale', fr(H.ratio, 2), '', 'futures Brent par baril physique')}
              ${tile('Efficacité de la couverture', fr(H.effectiveness * 100, 0), ' %', 'part de la variance éliminée')}
              ${tile('Écart-type du physique', fr(H.sd_spot, 2), ' $/b', 'par jour')}
              ${tile('Écart-type de la base', fr(H.sd_basis, 2), ' $/b', 'physique − future, par jour')}</div>
              <div class="note">Ratio = covariance(Δspot, Δfuture) / variance(Δfuture) sur ${H.n} séances. Le risque qui reste après couverture est le risque de base : l'écart entre le Brent physique (EIA) et le future du NYMEX.</div>` : '<div class="empty">Pas assez de données.</div>'}</div>
          <div class="card" style="margin-top:16px"><h2>Scénarios de stress</h2><div class="sub">Résultat du portefeuille si chaque instrument bougeait comme ce jour-là (variations en $/b).</div><div id="r-stress"></div></div>`;
        const pos = () => keys.map(k => val('r-' + k) ?? 0);
        const calc = () => {
          const p = pos(), conf = +$('#r-conf').value;
          const pnl = Tools.pnlSeries(K.prices, p);
          const fut = keys.map((k, i) => /_fut$/.test(k) ? 0 : p[i]);
          const pnl0 = Tools.pnlSeries(K.prices, fut);
          const r = Tools.risk(pnl, conf), r0 = Tools.risk(pnl0, conf);
          const row = (lab, a, b2) => `<tr><td>${lab}</td><td class="r">${moneyU(a)}</td><td class="r">${moneyU(b2)}</td></tr>`;
          $('#r-out').innerHTML = `<table><thead><tr><th>Mesure (1 jour)</th><th class="r">Portefeuille saisi</th><th class="r">Sans les futures</th></tr></thead><tbody>
            ${row(`VaR historique à ${conf * 100} %`, r.varHist, r0.varHist)}${row(`VaR paramétrique à ${conf * 100} %`, r.varParam, r0.varParam)}
            ${row('Expected shortfall (moyenne au-delà de la VaR)', r.es, r0.es)}${row('VaR à 10 jours (racine du temps)', r.varHist * Math.sqrt(10), r0.varHist * Math.sqrt(10))}
            ${row('Pire journée de l\'historique', -r.worst, -r0.worst)}</tbody></table>
            <div class="note">VaR historique : perte que l'on ne dépasse que ${fr((1 - conf) * 100, 0)} % des jours, sur ${r.n} journées réelles. La VaR paramétrique suppose une loi normale et sous-estime les queues épaisses du pétrole. La racine du temps suppose des journées indépendantes.</div>`;
          const lo = Math.min(...pnl), hi = Math.max(...pnl), nb = 24, w = (hi - lo) / nb || 1;
          const cnt = Array(nb).fill(0);
          pnl.forEach(x => { cnt[Math.min(nb - 1, Math.floor((x - lo) / w))]++; });
          bars($('#ch-pnl'), {id: 'pnl', unit: 'jours', decimals: 0, tickDecimals: 0, valueLabel: 'Nombre de jours', xLabel: 'Résultat du jour', table: false, colorPos: '--s1',
            items: cnt.map((c, i) => ({label: moneyU(lo + (i + 0.5) * w), value: c, note: `de ${money(lo + i * w)} à ${money(lo + (i + 1) * w)}`}))});
          $('#r-stress').innerHTML = `<table><thead><tr><th>Scénario</th>${keys.map(k => `<th class="r">${esc(K.labels[k] || k)}</th>`).join('')}<th class="r">Résultat</th></tr></thead><tbody>
            ${K.scenarios.map(s => { const tot = keys.reduce((a, k, i) => a + (s.moves[k] ?? 0) * p[i], 0);
              return `<tr><td>${esc(s.label)}<div class="stamp">${esc(s.note)}</div></td>${keys.map(k => `<td class="r">${s.moves[k] != null ? signed(s.moves[k]) : '—'}</td>`).join('')}<td class="r"><b class="${tot >= 0 ? 'up' : 'down'}">${money(tot)}</b></td></tr>`; }).join('')}</tbody></table>`;
        };
        calc();
        [...keys.map(k => 'r-' + k), 'r-conf'].forEach(id => $('#' + id).addEventListener('input', calc));
      });
    }

    /* ------------------------------------------------------------------ rejeux */
    const REPLAY_CHARTS = {
      hormuz_2026: [{title: 'Prix', keys: ['brent_spot', 'brent_fut', 'wti_spot'], unit: '$/b'},
                    {title: 'Prime du Brent physique sur le Brent à terme', keys: ['premium'], unit: '$/b', zero: true},
                    {title: 'Volatilité implicite (OVX)', keys: ['ovx'], unit: '%'},
                    {title: 'Gaz européen (TTF)', keys: ['ttf'], unit: '€/MWh'}],
      wti_2020: [{title: 'Prix', keys: ['wti_spot', 'brent_spot', 'wti_m1'], unit: '$/b', zero: true},
                 {title: 'WTI premier mois moins deuxième mois (négatif : contango)', keys: ['m1m2'], unit: '$/b', zero: true}],
    };
    const REPLAY_WEEKLY = {hormuz_2026: [{title: 'Stocks américains', keys: ['crude', 'spr'], unit: 'Mb'}],
                           wti_2020: [{title: 'Stocks de Cushing', keys: ['cushing'], unit: 'Mb'}]};
    function rejeux(root) {
      withDeep(root, D => {
        const RP = D.replays || {}, ids = Object.keys(RP).filter(k => Object.keys(RP[k].daily || {}).length);
        if (!ids.length) { root.innerHTML = '<div class="empty">Données des rejeux indisponibles.</div>'; return; }
        root.innerHTML = `<div class="head"><h1>Rejeux de crises</h1><p class="lede">Deux crises opposées, rejouées jour par jour avec les vraies données : un choc d'offre (Ormuz, 2026) et un choc de demande avec un problème de stockage (WTI négatif, 2020). Fais glisser le curseur ou lance la lecture.</p></div>
          <div class="bar">${seg('rp', ids.map(k => [k, RP[k].title]), ids[0])}</div><div id="rp-out"></div>`;
        let timer = null;
        const show = id => {
          clearInterval(timer);
          const R = RP[id], charts = REPLAY_CHARTS[id] || [], wk = REPLAY_WEEKLY[id] || [];
          const dates = [...new Set(Object.values(R.daily).flatMap(s => s.data.map(p => p[0])))].sort();
          const st = R.stats || {}, main = st[charts[0]?.keys[0]];
          $('#rp-out').innerHTML = `<div class="card"><h2>${esc(R.title)}</h2><p>${esc(R.lesson)}</p>
            ${main ? `<div class="tiles">${tile('Plus haut', fr(main.high[1]), ' $/b', dayFr(main.high[0]))}${tile('Plus bas', fr(main.low[1]), ' $/b', dayFr(main.low[0]))}
              ${tile('Plus forte hausse sur un jour', signed(main.biggest_up[1]), ' $/b', dayFr(main.biggest_up[0]))}${tile('Plus forte baisse sur un jour', signed(main.biggest_down[1]), ' $/b', dayFr(main.biggest_down[0]))}</div>
              <div class="stamp">Série de référence : ${esc(R.daily[charts[0].keys[0]].label)}.</div>` : ''}
            <div class="player"><button id="rp-play">Lecture</button><input type="range" id="rp-r" min="0" max="${dates.length - 1}" value="${dates.length - 1}" aria-label="Date du rejeu"><b id="rp-d"></b></div>
            <div class="grid g2">${charts.map((c, i) => `<div><h3>${esc(c.title)}</h3><div id="rp-c${i}"></div></div>`).join('')}${wk.map((c, i) => `<div><h3>${esc(c.title)}</h3><div id="rp-w${i}"></div></div>`).join('')}</div></div>
            <div class="card" style="margin-top:16px"><h2>Chronologie</h2><ul class="timeline" id="rp-t">${R.events.map((e, i) => `<li data-d="${esc(e.date)}"><div class="d">${dayFr(e.date)}</div><div><b>${esc(e.title)}</b><br>${esc(e.text)} <a href="${esc(e.source_url)}" target="_blank" rel="noopener">${esc(e.source_label)}</a></div></li>`).join('')}</ul></div>`;
          const cols = ['--s1', '--s2', '--s3', '--s4'];
          const draw = idx => {
            const cut = dates[idx];
            $('#rp-d').textContent = dayFr(cut);
            charts.forEach((c, i) => line($('#rp-c' + i), {xType: 'date', unit: c.unit, zero: c.zero, table: false, height: 220,
              series: c.keys.filter(k => R.daily[k]).map((k, j) => ({name: R.daily[k].label, color: cols[j], data: R.daily[k].data.filter(p => p[0] <= cut)}))}));
            wk.forEach((c, i) => line($('#rp-w' + i), {xType: 'date', unit: c.unit, decimals: 1, table: false, height: 220,
              series: c.keys.filter(k => R.weekly[k]).map((k, j) => ({name: R.weekly[k].label, color: cols[j], data: R.weekly[k].data.filter(p => p[0] <= cut), markers: true}))}));
            let last = null;
            document.querySelectorAll('#rp-t li').forEach(li => { const on = li.dataset.d <= cut; li.classList.toggle('on', on); li.classList.remove('now'); if (on) last = li; });
            last?.classList.add('now');
          };
          draw(dates.length - 1);
          $('#rp-r').addEventListener('input', e => draw(+e.target.value));
          $('#rp-play').addEventListener('click', () => {
            clearInterval(timer);
            let i = +$('#rp-r').value >= dates.length - 1 ? 0 : +$('#rp-r').value;
            $('#rp-play').textContent = 'Lecture…';
            timer = setInterval(() => { $('#rp-r').value = i; draw(i); i++; if (i >= dates.length) { clearInterval(timer); $('#rp-play').textContent = 'Lecture'; } }, 120);
          });
        };
        show(ids[0]); bindSeg(root, 'rp', show);
      });
    }

    return {mouvements, previsions, clients, transmission, entreprises, desk, risques, rejeux};
  }
  return {make};
})();
