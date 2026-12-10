# Oil Deep Dive

Un outil de suivi du marché du pétrole, du puits à la pompe : prix, courbe à terme, spreads, cracks de raffinage, stocks, prix à la pompe en France, calendrier du marché et news vérifiées par une chaîne d'agents.

Règle de base : **les chiffres viennent du code, jamais d'un modèle de langage.** Chaque chiffre publié garde sa source et sa date. Une source en panne laisse un bloc vide, jamais une valeur inventée.

## Ce que contient le site

| Onglet | Contenu | Sources |
|---|---|---|
| Aperçu | Chiffres du jour, phrases écrites par le code, dernières news | toutes |
| Prix et courbe | Brent et WTI spot, courbes à terme sur 24 mois, backwardation ou contango | EIA, Yahoo Finance |
| Spreads | Brent − WTI (spot et même échéance à terme), prime du Brent physique sur le Brent à terme, cracks 3-2-1, essence et diesel, spreads calendaires | EIA, Yahoo Finance |
| Qualités et marchés | API et soufre de neuf bruts, bourses et contrats, méthode du Brent daté | référentiel, S&P Global |
| Offre et demande (V1) | Solde mondial par trimestre (estimations et prévisions), production et consommation, premiers producteurs, OPEP+ par pays, capacité disponible de l'OPEP, demande par zone, prévision de prix de l'EIA face à la courbe, commerce de brut des États-Unis | EIA (STEO, API v2) |
| Flux et détroits (V1) | Volumes par détroit et par trimestre, détail d'Ormuz, oléoducs de contournement, news vérifiées qui citent un détroit | EIA (Global Energy Security, Today in Energy) |
| Stocks | Stocks américains face à leur bande sur 5 ans, raffineries, production | EIA |
| Du puits à la pompe | Les six maillons de la chaîne avec un chiffre du jour chacun (V1), puis la décomposition du litre de gazole et d'essence : brut, aval, accise, TVA | data.gouv.fr, EIA, Yahoo Finance |
| Positions et corrélations (V1) | Positions des money managers, producteurs et swap dealers (WTI, Brent, RBOB, ULSD, gasoil) avec leur rang sur 3 ans ; corrélations du Brent avec le dollar, le S&P 500, l'or, le cuivre, le gaz et l'OVX ; volatilités implicite et réalisée | CFTC, ICE, Yahoo Finance |
| Outils (V1) | Pricer Black-76 (prime, grecques, profil), tunnel à prime nulle, swap sur moyenne ; simulateur de cargaison avec couverture ; stockage en contango ; valeur d'un brut par ses produits | courbe et prix du jour, hypothèses affichées |
| Mouvements du jour (V2) | Variation du Brent séparée en part des marchés larges (dollar, actions, cuivre, or) et part propre au pétrole, news vérifiées du jour, plus fortes séances | Yahoo Finance, calcul |
| Prévisions et saisonnalité (V2) | Fourchette implicite du Brent (OVX), prévision de l'EIA face à la courbe, saisonnalité du Brent depuis 2005, saisonnalité des cracks essence, diesel et kérosène | Yahoo Finance, EIA |
| Qui achète à qui (V2) | Importations américaines par pays et par qualité, grands importateurs mondiaux par fournisseur, le brut « malaisien » de la Chine | EIA, UN Comtrade |
| Transmission (V2) | Bêtas des produits, du gaz et du fret (proxy boursier) au Brent, décalages, répercussion du Brent sur la pompe à la hausse et à la baisse | Yahoo Finance, EIA, bulletin pétrolier de l'UE |
| Entreprises (V2) | Majors, compagnies nationales, raffineurs, armateurs, services : bêta au Brent et lien au crack ; chiffres des maisons de négoce | Yahoo Finance, rapports des entreprises |
| Trade finance (V2) | Cargaison de l'achat au paiement, lettre de crédit, FOB et CIF, financement d'une cargaison (SOFR, marge, fonds propres, appels de marge) | New York Fed |
| Risques (V2) | VaR historique et paramétrique d'un portefeuille physique couvert, expected shortfall, ratio de couverture, stress sur les journées de 2020 et 2026 | Yahoo Finance, EIA |
| Rejeux de crises (V2) | Mars 2026 (Ormuz) et avril 2020 (WTI négatif), jour par jour, avec chronologie sourcée | EIA, Yahoo Finance, presse et agences citées |
| Calendrier | Publications de la semaine (heure de Paris) et expirations des futures | règles des publications et des bourses |
| News | Faits vérifiés, résumé puis analyse contrôlée | GDELT, flux RSS, agents |
| Méthode et sources | État de chaque source, données citables, limites | |

## Démarrer sur ton PC

```bash
pip install -r requirements.txt
pytest -q                                # 105 tests : calculs, connecteurs, garde-fous des agents, outils du site
python -m oil.run --offline --to-site    # aperçu avec des données de test fictives (bandeau sur le site)
cd site && python -m http.server 8000    # ouvre http://localhost:8000
```

Avec les vraies données :

```bash
set EIA_API_KEY=ta_cle                    # PowerShell : $env:EIA_API_KEY="ta_cle"
python -m oil.smoke                      # vérifie chaque source et écrit smoke-report.txt
python -m oil.run --data-only            # données de marché seules, sans LLM
set GROQ_API_KEY=ta_cle_groq
python -m oil.run                        # données + news
```

Si une ligne de `smoke-report.txt` est en erreur, envoie le fichier : il suffit pour corriger la configuration. Pour retrouver un identifiant de série EIA : `python -m oil.smoke --eia-facets petroleum/pri/fut` (ou `--eia-facets steo` pour le Short-Term Energy Outlook).

## Mise en ligne sur GitHub

1. Crée un dépôt public `oil-deep-dive`, puis *Add file → Upload files* et glisse tout le contenu du dossier, y compris le dossier `.github`.
2. *Settings → Secrets and variables → Actions → New repository secret* :
   - `EIA_API_KEY` : clé gratuite, à demander sur [eia.gov/opendata](https://www.eia.gov/opendata/) (onglet Register) ;
   - `GROQ_API_KEY` : clé gratuite sur console.groq.com ;
   - `GEMINI_API_KEY` (optionnel) : secours quand Groq atteint son quota.
3. *Settings → Pages* : source **GitHub Actions**.
4. *Actions → Pipeline quotidien → Run workflow* pour le premier passage. Ensuite il tourne du lundi au vendredi à 21 h 41 UTC et à chaque modification du code, publie les données et redéploie le site. Les news ne sont relancées qu'au passage planifié ou manuel : une modification du code ne consomme pas les quotas gratuits des modèles.

## Comment c'est construit

```
config/oil.yaml          tout ce qui est propre au pétrole : séries, contrats, flux de news, accise
oil/sources/             un connecteur par source ; aucun ne fait planter le passage
oil/compute/             courbe, spreads, cracks, stocks sur 5 ans, cascade du prix, calendrier,
                         bilan offre-demande, positions COT, corrélations et volatilités
oil/market.py            assemble les données → site/data/market.json, avec les « données citables » [D1]…
oil/market_v2.py         blocs de la V2 → site/data/deep.json (séries longues, chargées à la demande)
oil/news/                six agents (collecteur, extracteur, vérificateur, résumeur, analyste, contrôleur)
oil/run.py               point d'entrée
oil/smoke.py             vérification des sources en conditions réelles
site/                    le site (HTML, CSS, JavaScript sans dépendance) ; tools.js : calculs des outils
data/reference/          fiches des bruts et des contrats, volumes par détroit, oléoducs de contournement
data/history/            relevés quotidiens des courbes : l'historique des spreads calendaires se construit
tests/                   tests ; les données de test fictives sont générées à la volée
```

### Les garde-fous

- Chaque fait d'une news porte une citation mot pour mot, retrouvée par le code dans la page. Sinon, il est rejeté et listé.
- « Confirmé » exige deux origines indépendantes. Une dépêche reprise par plusieurs sites compte pour une : groupes connus (`syndication_groups` dans la configuration), et titre ou texte quasi identiques sur deux sites.
- Les ordres de grandeur sont recalés sur la citation (« 716 million tons » ne devient jamais « 716 milliards de tonnes ») et les textes publiés gardent la virgule décimale.
- L'analyste ne peut citer que les faits vérifiés et les données calculées par le code. Ses calculs sont des formules exécutées par `safe_eval`, qui refuse tout nombre non sourcé.
- Le contrôleur vérifie que chaque chiffre du texte existe dans une source ; sinon l'analyse est retirée et le résumé reste.
- Le contrôleur relit aussi le raisonnement, sur une autre famille de modèle que l'analyste (Qwen contre gpt-oss). Chaque erreur (texte faux ou trompeur) cite son passage : la phrase est retirée par le code et signalée sur le site. Si une erreur ne peut pas être localisée, si l'analyse est en anglais ou s'il ne reste pas l'essentiel, l'analyse est révisée une fois puis retirée. Une simple remarque ne bloque rien.
- Substitution : l'analyste nomme d'abord le flux touché ; le relecteur répond à part à la question « l'alternative proposée est-elle elle-même perturbée ou hors sujet ? », et le code retire toute phrase de substitution sans fait, sans donnée ni hypothèse annoncée. Dans ces cas, la section indique que les faits n'établissent pas d'alternative.
- Un même lieu nommé de plusieurs façons (« Strait of Hormuz », « détroit d'Ormuz », « Hormuz ») ne donne qu'un événement, et une ancienne analyse n'est pas reprise si le sujet est déjà couvert dans la journée.
- Deux articles qui se confirment sur au moins deux faits forment un seul événement ; deux faits ne sont fusionnés que si le vérificateur a retrouvé le même passage dans les deux articles (la ressemblance des phrases ne suffit pas : « les prix ont baissé » et « les prix ont augmenté » se ressemblent à plus de 90 %).
- Le collecteur lit les flux RSS à tour de rôle et écarte tout de suite les pages illisibles ou payantes : les articles viennent de plusieurs médias, ce qui permet de confirmer un fait par une seconde origine.
- Un passage où toutes les sources échouent n'efface pas les données déjà publiées ; un passage sans news n'efface pas les news publiées.
- Priorité d'analyse : l'extracteur note l'effet de chaque fait sur le marché (0 à 3) ; les événements sont classés par effet, modules, confirmations et fraîcheur, et un article de contexte reste une brève. Les histoires reprises par plusieurs médias sont lues en premier.
- Si le quota est épuisé et qu'aucune analyse n'a pu être faite, les analyses déjà publiées restent en ligne.
- Une analyse validée reste en ligne trois jours si le passage suivant n'en produit pas pour le même événement ; elle garde les chiffres du jour où elle a été écrite. Un événement à faible effet (impact 0 ou 1) reste une brève.
- Quotas gratuits : chaque famille d'agents a son modèle (quotas séparés) ; un modèle surchargé ou au quota du jour passe la main à un autre modèle du même fournisseur ; au plus 8 articles et 6 appels de corroboration par passage ; les incidents (quota atteint, réponse invalide) sont écrits dans `site/data/run.json`.

### Les approximations, signalées sur le site

- Les cracks utilisent les premiers mois NYMEX du brut et des produits, dont les échéances ne coïncident pas exactement.
- La courbe du Brent est celle du contrat financier du NYMEX (BZ) fourni par Yahoo Finance, proche de l'ICE Brent mais pas identique.
- Dans le prix à la pompe, le bloc « raffinage, logistique, distribution » est calculé par différence avec le Brent du jour.
- Les dates d'expiration sont calculées à partir des règles des bourses et des jours fériés principaux ; elles servent aussi à écarter les contrats expirés des courbes.
- Les premiers mois du Brent et du WTI ne portent pas sur le même mois de livraison : l'écart Brent − WTI à terme est aussi donné sur une même échéance.
- Les API et teneurs en soufre des bruts sont indicatives.
- Le bilan offre-demande est celui du Short-Term Energy Outlook : les mois récents sont des estimations révisées chaque mois, les mois à venir des prévisions (hachurées sur le site).
- Les corrélations sont calculées sur les rendements quotidiens, aux dates communes aux deux marchés.
- Le pricer prend l'échéance du future comme échéance de l'option (les options expirent quelques jours avant) ; la volatilité par défaut est l'OVX, calculée sur des options de l'ETF USO (WTI).
- Dans les outils, le fret, l'assurance, les pertes, les différentiels physiques, le coût de raffinage et la valeur des produits lourds sont des hypothèses marquées comme telles : leurs sources (Baltic Exchange, Platts, Argus) sont payantes.
- Mouvements du jour : la part « marchés larges » vient d'une régression sur 250 séances ; c'est une décomposition statistique, pas une causalité. Les jours de changement d'échéance du premier mois sont signalés.
- Fourchettes implicites : loi log-normale avec la volatilité de l'OVX (options sur le WTI), une approximation pour le Brent.
- Comtrade : données annuelles déclarées par l'importateur, converties en barils avec 7,33 barils par tonne en moyenne.
- Fret : pas d'indice gratuit ; les actions d'armateurs servent de proxy.
- Trade finance : commission de lettre de crédit, part financée, marge de la banque et dépôt de garantie sont des hypothèses à saisir.
- VaR : 500 journées réelles ; les scénarios de 2020 appliquent la variation du Brent spot aux futures et aux produits, faute de série quotidienne gratuite de cette époque.

## Sources

| Donnée | Source | Accès |
|---|---|---|
| Prix spot, stocks, raffinage, production, commerce, rendements | [EIA, API v2](https://www.eia.gov/opendata/documentation.php) | gratuit, clé |
| Bilan mondial, producteurs, OPEP+, demande, prévisions | [EIA, Short-Term Energy Outlook](https://www.eia.gov/outlooks/steo/) (route `steo` de l'API v2) | gratuit, clé |
| Volumes par détroit | [EIA, Global Energy Security](https://www.eia.gov/outlooks/steo/report/energysecurity/article.php), [EIA, Today in Energy](https://www.eia.gov/todayinenergy/detail.php?id=65504) | gratuit |
| Positions COT (NYMEX) | [CFTC, rapport désagrégé](https://www.cftc.gov/MarketReports/CommitmentsofTraders/index.htm), API publique `72hh-3qpy` | gratuit, sans clé |
| Positions COT (Brent, gasoil) | [ICE Futures Europe](https://www.ice.com/report/122) | gratuit, CSV annuel |
| Dollar, S&P 500, or, cuivre, OVX, taux à 13 semaines, gaz TTF, actions | Yahoo Finance via yfinance | gratuit, non officiel, usage personnel |
| Importations américaines par pays | [EIA, crude-oil-imports](https://www.eia.gov/opendata/browser/crude-oil-imports) | gratuit, clé |
| Importations mondiales par fournisseur | [UN Comtrade](https://comtradeplus.un.org/), API publique (SH 2709) | gratuit, sans clé |
| Prix hors taxes à la pompe en Europe | [Commission européenne, Weekly Oil Bulletin](https://energy.ec.europa.eu/data-and-analysis/weekly-oil-bulletin_en) | gratuit |
| SOFR | [New York Fed](https://www.newyorkfed.org/markets/reference-rates/sofr) | gratuit, sans clé |
| Chronologies des rejeux, chiffres des maisons de négoce | sources citées ligne par ligne dans `data/reference/replay_events.csv` et `traders.csv` | |
| Courbes à terme, produits, euro-dollar | Yahoo Finance via yfinance | gratuit, non officiel, usage personnel |
| Prix à la pompe | [data.gouv.fr, flux instantané](https://www.data.gouv.fr/datasets/prix-des-carburants-en-france-flux-instantane-v2-amelioree/informations) | Licence ouverte 2.0 |
| Accise 2026 | [TotalEnergies](https://services.totalenergies.fr/fr/particuliers/conseils/energies-vehicules/carburants-thermiques/fixation-des-prix-du-carburant), [Service-public.fr](https://entreprendre.service-public.gouv.fr/vosdroits/F31222) | |
| Note hebdomadaire | DGEC (ecologie.gouv.fr) | PDF gratuit |
| Méthode du Brent daté | [S&P Global Platts](https://spglobal.com/commodityinsights/en/our-methodology/price-assessments/oil/dated-brent-price-assessment-explained) | |
| News | [GDELT DOC 2.0](https://blog.gdeltproject.org/gdelt-doc-2-0-api-debuts/), flux RSS | gratuit, sans clé |

## Suite prévue

- **V1 (en ligne)** : offre et demande, flux et détroits, chaîne de valeur, positions COT, corrélations, outils (pricer, cargaison, valeur d'un brut). JODI, le rapport mensuel de l'OPEP et le comptage des forages Baker Hughes ne sont pas repris : le Short-Term Energy Outlook de l'EIA couvre le bilan mondial, l'OPEP+ et les producteurs avec une API gratuite.
- **V2 (en ligne)** : mouvements du jour, prévisions et saisonnalité, qui achète à qui, transmission entre marchés, entreprises, trade finance, risk management, rejeux de mars 2026 et d'avril 2020. Reste à faire : version anglaise.
