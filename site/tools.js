/* Calculs des outils (pricer, cargaison, valeur d'un brut). Fonctions pures, sans DOM :
   testées avec Node (tests/test_tools_js.py). Prix en $/b, volatilités et taux en décimales. */
const Tools = (() => {
  // Loi normale : densité et fonction de répartition (Abramowitz et Stegun 26.2.17, erreur < 7,5e-8).
  const phi = x => Math.exp(-0.5 * x * x) / Math.sqrt(2 * Math.PI);
  function N(x) {
    const k = 1 / (1 + 0.2316419 * Math.abs(x));
    const poly = k * (0.319381530 + k * (-0.356563782 + k * (1.781477937 + k * (-1.821255978 + k * 1.330274429))));
    const p = 1 - phi(x) * poly;
    return x >= 0 ? p : 1 - p;
  }

  /* Black-76 : option européenne sur un future. F future, K prix d'exercice, T années, vol et r en décimales. */
  function black76(type, F, K, T, vol, r) {
    if (!(F > 0 && K > 0 && T > 0 && vol > 0)) {
      const intrinsic = type === 'call' ? Math.max(F - K, 0) : Math.max(K - F, 0);
      return {price: intrinsic, delta: type === 'call' ? +(F > K) : -(F < K), gamma: 0, vega: 0, theta: 0, d1: null, d2: null};
    }
    const sT = vol * Math.sqrt(T), df = Math.exp(-r * T);
    const d1 = (Math.log(F / K) + 0.5 * vol * vol * T) / sT, d2 = d1 - sT;
    const call = df * (F * N(d1) - K * N(d2));
    const put = df * (K * N(-d2) - F * N(-d1));
    const price = type === 'call' ? call : put;
    const gamma = df * phi(d1) / (F * sT);
    const vega = F * df * phi(d1) * Math.sqrt(T) / 100;                 // pour 1 point de volatilité
    const theta = (-F * df * phi(d1) * vol / (2 * Math.sqrt(T)) + r * price) / 365;   // par jour calendaire
    const delta = type === 'call' ? df * N(d1) : -df * N(-d1);
    return {price, delta, gamma, vega, theta, d1, d2};
  }

  /* Volatilité implicite par dichotomie (le prix croît avec la volatilité). */
  function impliedVol(type, price, F, K, T, r) {
    let lo = 1e-4, hi = 5;
    for (let i = 0; i < 100; i++) {
      const mid = (lo + hi) / 2;
      if (black76(type, F, K, T, mid, r).price > price) hi = mid; else lo = mid;
    }
    return (lo + hi) / 2;
  }

  /* Tunnel à prime nulle : prix d'exercice du call vendu qui finance le put acheté. */
  function zeroCostCall(F, Kput, T, vol, r) {
    const target = black76('put', F, Kput, T, vol, r).price;
    let lo = F, hi = F * 4;
    if (black76('call', F, lo, T, vol, r).price < target) return null;   // put trop cher : pas de tunnel à prime nulle
    for (let i = 0; i < 100; i++) {
      const mid = (lo + hi) / 2;
      if (black76('call', F, mid, T, vol, r).price > target) lo = mid; else hi = mid;
    }
    return (lo + hi) / 2;
  }

  /* Swap : moyenne des échéances couvertes (approximation du swap sur moyenne mensuelle). */
  function swapPrice(points) {
    const v = points.map(p => p.price).filter(x => x != null);
    return v.length ? v.reduce((a, b) => a + b, 0) / v.length : null;
  }

  /* Cargaison : coûts et marge en $/b. Toutes les entrées sont visibles dans le formulaire. */
  function cargo(o) {
    const buy = o.buyPrice + o.buyDiff;                          // prix d'achat du brut livré au chargement
    const financing = buy * o.rate * o.days / 360;              // portage du capital pendant le voyage
    const insurance = buy * o.insurancePct / 100;
    const losses = buy * o.lossPct / 100;                        // pertes en transit, valorisées au prix d'achat
    const cost = buy + o.freight + financing + insurance + losses + o.other;
    const sell = o.sellPrice + o.sellDiff;
    const margin = sell - cost;
    const lines = [
      ['Achat (référence + différentiel)', buy], ['Fret', o.freight], ['Financement', financing],
      ['Assurance', insurance], ['Pertes en transit', losses], ['Autres frais (inspection, port, courtage)', o.other],
    ];
    return {buy, financing, insurance, losses, cost, sell, margin, total: margin * o.volume, lines,
            breakEvenSell: cost - o.sellDiff};
  }

  /* Stockage en contango : acheter le proche, vendre le lointain, payer le stockage et le financement. */
  function carry(o) {
    const spread = o.far - o.near;                               // > 0 en contango
    const financing = o.near * o.rate * o.months / 12;
    const storage = o.storage * o.months;
    return {spread, financing, storage, profit: spread - financing - storage};
  }

  /* Valeur d'un brut par ses produits (gross product worth). yields en %, prix en $/b. */
  function gpw(items) {
    let value = 0, total = 0;
    for (const it of items) { value += it.yieldPct / 100 * it.price; total += it.yieldPct; }
    return {value, totalYield: total};
  }

  return {N, phi, black76, impliedVol, zeroCostCall, swapPrice, cargo, carry, gpw};
})();
if (typeof module !== 'undefined') module.exports = Tools;
