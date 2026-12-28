// Calculs de la frise (Frise.svelte) : où poser les barres, les noms et les fusions de la lignée. Rien d'affiché ici.
// Toutes les positions sont en pixels, dans la partie visible (0 à `largeur`) ; `x(année)` donne la position d'une
// date et `mesurer(nom)` la largeur d'un nom.

export const BARRE = 19;    // hauteur d'une barre
export const RANG = 25;     // d'une ligne de la lignée à la suivante
export const VIRAGE = 26;   // largeur du virage d'une fusion ou d'une scission
const AMINCI = 5.5;         // demi-épaisseur d'un long virage en son milieu
const JOUR_ANNEE = 0.12;    // écart (en années) sous lequel deux régimes se suivent sans trou
const PRES = 14;            // fiches de la lignée montrées sans la déplier (les plus proches de la fiche ouverte)
const NOM_COUPE = 46;       // largeur sous laquelle un nom coupé ne dit plus rien
const NOM_COUPE_LISIBLE = 150;  // … et au-dessus de laquelle il vaut mieux le couper que le sortir de sa barre

const plusLourdDAbord = (p, q) => (q.poids ?? 0) - (p.poids ?? 0) || p.a0 - q.a0;
const separes = (occupes, d, f, ecart = 8) => occupes.every(([p, q]) => f + ecart <= p || d >= q + ecart);

// --- événements : un point et un nom, sur `lignes` lignes au plus ; ceux qui n'ont pas la place sont comptés ---
export function placerEvenements(evenements, { x, largeur, mesurer, lignes = 3, nomMax = 320 }) {
  const occupes = Array.from({ length: lignes }, () => []);
  const poses = [], restes = [];
  // les changements de régime d'abord, puis les fiches les plus lourdes
  const ordre = [...evenements].sort((p, q) => (q.passage ? 1 : 0) - (p.passage ? 1 : 0) || (q.poids ?? 0) - (p.poids ?? 0) || p.a - q.a);
  for (const e of ordre) {
    const px = x(e.a);
    if (px < 0 || px > largeur) continue;
    const l = Math.min(mesurer(e.nom), nomMax);
    const aGauche = px + 10 + l > largeur;
    const d = aGauche ? px - 10 - l : px - 5, f = aGauche ? px + 5 : px + 10 + l;
    const ligne = d < 0 ? -1 : occupes.findIndex((o) => separes(o, d, f));
    if (ligne < 0) { restes.push(e); continue; }
    occupes[ligne].push([d, f]);
    poses.push({ e, x: px, ligne, texte: aGauche ? px - 9 - l : px + 9, l });
  }
  return { poses, restes, lignes: occupes.filter((o) => o.length).length };
}

// les restes, comptés entre deux bornes (années) : « +12 »
export function compter(restes, bornes) {
  const res = [];
  for (let i = 0; i + 1 < bornes.length; i++) {
    const n = restes.filter((e) => e.a >= bornes[i] && (e.a < bornes[i + 1] || (i + 2 === bornes.length && e.a === bornes[i + 1]))).length;
    if (n) res.push({ de: bornes[i], a: bornes[i + 1], n });
  }
  return res;
}

// --- barres (guerres, crises…) d'un modèle : nom dedans, sinon à droite, sinon à gauche ---
// Repliée, une seule ligne : le reste en traits fins, et ce qui couvre toute la vue est seulement compté.
export function placerBarres(barres, { x, largeur, mesurer, deplie = false }) {
  const visibles = barres.filter((b) => x(b.a1) >= 0 && x(b.a0) <= largeur);
  const couvre = (b) => x(b.a0) <= 0 && x(b.a1) >= largeur;
  const poses = [], restes = [], lignes = [];
  for (const b of [...visibles].sort(plusLourdDAbord)) {
    if (!deplie && couvre(b)) continue;
    const x0 = Math.max(0, Math.min(x(b.a0), largeur - 4)), x1 = Math.min(largeur, Math.max(x(b.a1), x0 + 4)), w = x1 - x0, l = mesurer(b.nom);
    let texte = null, d = x0, f = x1;
    if (l + 12 <= w) texte = { x: x0 + 6, l };
    else if (x1 + 4 + l <= largeur) { texte = { x: x1 + 4, l }; f = x1 + 4 + l; }
    else if (x0 - 4 - l >= 0) { texte = { x: x0 - 4 - l, l }; d = x0 - 4 - l; }
    else if (w > NOM_COUPE) texte = { x: x0 + 6, l: w - 10 };
    let ligne = lignes.findIndex((o) => separes(o, d, f));
    if (ligne < 0 && (deplie || !lignes.length)) ligne = lignes.push([]) - 1;
    if (ligne < 0) { restes.push({ b, x0, x1 }); continue; }
    lignes[ligne].push([d, f]);
    poses.push({ b, x0, x1, ligne, texte });
  }
  return { poses, restes, lignes: lignes.length, total: visibles.length };
}

// Quelques vues réparties sur toute la frise, à plusieurs zooms (la vue de départ d'abord) : la place que chaque
// ligne y demande est réservée dès l'ouverture, pour que la frise garde la même hauteur quand on s'y déplace.
export function vuesTypes(depart, etendue, zooms = 10, combien = 10) {
  const total = etendue.a - etendue.de, petite = (depart.a - depart.de) / 4, vues = [depart];
  for (let z = 0; z < zooms; z++) {
    const l = total * (petite / total) ** (z / (zooms - 1));
    const n = z ? Math.min(combien, Math.ceil((2 * (total - l)) / l) + 1) : 1;
    for (let i = 0; i < n; i++) {
      const de = etendue.de + (n > 1 ? ((total - l) * i) / (n - 1) : 0);
      vues.push({ de, a: de + l });
    }
  }
  return vues;
}

// --- lignée : une barre par fiche, qui se fond dans la suivante (fusion) ou se divise (scission) ---

// Les fiches à montrer : celles d'où vient la fiche ouverte et celles qui viennent d'elle, les plus proches d'abord ;
// dépliée : toutes. `parent[id]` = { de, sens } : par où on y est arrivé (sens -1 : une origine ; 1 : une suite).
export function choisirLignee(blocs, liens, { visible, deplie = false }) {
  const N = new Map(blocs.map((b) => [b.id, b]));
  const ouverte = blocs.find((b) => b.ouverte && visible(b)) ?? blocs.filter(visible).sort(plusLourdDAbord)[0];
  if (!ouverte) return { ids: [], parent: {}, total: 0 };
  const parent = {}, ids = [ouverte.id], vus = new Set(ids);
  const prendre = (id, de, sens) => {
    if (vus.has(id) || !N.has(id) || !visible(N.get(id))) return;
    vus.add(id);
    parent[id] = { de, sens };
    ids.push(id);
  };
  for (const id of ids) {  // la liste grandit pendant qu'on la lit : de proche en proche
    const sens = parent[id]?.sens;
    for (const l of liens) {
      if (l.interlude) { if (l.de === id) prendre(l.vers, id, 1); if (deplie && l.vers === id) prendre(l.de, id, -1); continue; }
      if (l.vers === id && (deplie || sens !== 1)) prendre(l.de, id, -1);
      if (l.de === id && (deplie || sens !== -1)) prendre(l.vers, id, 1);
    }
  }
  if (deplie) for (const b of blocs) prendre(b.id, ouverte.id, b.a0 < ouverte.a0 ? -1 : 1);
  // des régimes qui se suivent simplement tiennent sur une ligne : ils ne comptent pas parmi les PRES
  const nb = (id, cote) => liens.filter((l) => !l.interlude && l[cote] === id).length;
  const simple = (id) => {
    const p = parent[id];
    const [de, vers] = p.sens < 0 ? [id, p.de] : [p.de, id];
    return nb(de, "de") === 1 && nb(vers, "vers") === 1;
  };
  let reste = PRES;
  const montres = new Set();
  if (!deplie) for (const id of ids) {
    const p = parent[id];
    if (p && !montres.has(p.de)) continue;  // sa voisine n'est pas montrée : la barre serait isolée
    if (p && simple(id)) montres.add(id);
    else if (reste > 0) { reste -= 1; montres.add(id); }
  }
  return { ids: deplie ? ids : ids.filter((id) => montres.has(id)), parent, total: blocs.filter(visible).length };
}

const melanger = (liste, hasard) => {
  const l = [...liste];
  for (let i = l.length - 1; i > 0; i--) {
    const j = Math.floor(hasard() * (i + 1));
    [l[i], l[j]] = [l[j], l[i]];
  }
  return l;
};
const secoupent = (r, s) => r[0] < s[1] && s[0] < r[1] && r[2] < s[3] && s[2] < r[3];

// Dispose la lignée. `rangs` (id → rang) : l'ordre des branches trouvé une fois pour toutes par un premier appel ;
// le redonner en zoomant garde les branches à leur place. Rend les barres, les noms, les virages et la hauteur.
export function placerLignee(blocs, liens, { x, largeur, mesurer, deplie = false, rangs = null }) {
  const visible = (b) => x(b.a1) >= 0 && x(b.a0) <= largeur;
  const { ids, parent, total } = choisirLignee(blocs, liens, { visible, deplie });
  if (!ids.length) return { barres: [], virages: [], hauteur: 0, racine: 0, total, caches: 0, rangs: rangs ?? {} };
  const N = Object.fromEntries(blocs.map((b) => [b.id, b]));
  const ici = new Set(ids);
  const suites = liens.filter((l) => !l.interlude && ici.has(l.de) && ici.has(l.vers));
  const avant = {}, apres = {};
  for (const l of suites) { (avant[l.vers] ??= []).push(l.de); (apres[l.de] ??= []).push(l.vers); }
  // deux régimes qui se suivent, sans autre origine ni autre suite : la même ligne, bout à bout
  const memeLigne = (p, s) => apres[p]?.length === 1 && avant[s]?.length === 1 && apres[p][0] === s
    && Math.abs(N[p].a1 - N[s].a0) < JOUR_ANNEE;
  const enfants = {}, suivi = {};
  for (const id of ids) {
    const p = parent[id];
    if (!p || !ici.has(p.de)) continue;
    (enfants[p.de] ??= []).push(id);
    if (memeLigne(id, p.de) || memeLigne(p.de, id)) suivi[id] = true;
  }
  // début dessiné : une fiche née presque en même temps que son origine est un peu décalée, pour voir le virage
  const debut = {}, fin = {};
  for (const id of ids) {
    let d = x(N[id].a0);
    if (!suivi[id]) for (const p of avant[id] ?? []) if (!suivi[p] && x(N[p].a0) > 0) d = Math.max(d, x(N[p].a0) + 19);
    debut[id] = Math.max(0, Math.min(d, largeur - 4));
    fin[id] = Math.min(largeur, Math.max(x(N[id].a1), debut[id] + 4));
  }
  const nom = Object.fromEntries(ids.map((id) => [id, mesurer(N[id].nom, N[id].ouverte)]));

  const essayer = (ordre) => {
    // les branches qui finissent (ou naissent) avec la fiche sont empilées sans trou, elle est au milieu ; une
    // branche qui part en cours de route se met au plus près, là où la place est libre
    const poser = (id, voulu) => {
      const bloc = { [id]: 0 };
      const es = (ordre[id] ?? []).filter((k) => voulu === null || parent[k].sens === voulu);
      const auBout = (k) => (id === ids[0] || parent[k].sens === parent[id].sens)
        && (parent[k].sens < 0 ? N[k].a1 <= N[id].a0 + JOUR_ANNEE : x(N[k].a0) >= x(N[id].a1) - VIRAGE);
      const bouts = es.filter(auBout), autres = es.filter((k) => !auBout(k));
      if (bouts.length) {
        const tout = {}, centres = [];
        let y = 0;
        for (const k of bouts) {
          const s = poser(k, null), ys = Object.values(s), haut = Math.min(...ys), bas = Math.max(...ys);
          for (const j in s) tout[j] = s[j] + y - haut;
          centres.push(y - haut);
          y += bas - haut + RANG;
        }
        const milieu = (centres[0] + centres.at(-1)) / 2;
        for (const j in tout) bloc[j] = tout[j] - milieu;
      }
      autres.forEach((k, n) => {
        const s = poser(k, null);
        const heurte = (c) => Object.keys(s).some((j) => Object.keys(bloc).some((q) =>
          debut[j] - VIRAGE - 4 < fin[q] && debut[q] - VIRAGE - 4 < fin[j] && Math.abs(s[j] + c - bloc[q]) < RANG - 1));
        for (let e = 2; ; e++) {
          const c = (n % 2 ? [1, -1] : [-1, 1]).map((cote) => (cote * e * RANG) / 2).find((v) => !heurte(v));
          if (c === undefined) continue;
          for (const j in s) bloc[j] = s[j] + c;
          break;
        }
      });
      return bloc;
    };
    const y = { ...poser(ids[0], -1), ...poser(ids[0], 1) };
    let cout = 0;
    const cadres = ids.map((id) => [debut[id], fin[id], y[id] - BARRE / 2, y[id] + BARRE / 2, id]);
    for (let p = 0; p < cadres.length; p++) for (let q = 0; q < p; q++)
      if (cadres[p][0] + 3 < cadres[q][1] && cadres[q][0] + 3 < cadres[p][1] && Math.abs(y[cadres[p][4]] - y[cadres[q][4]]) < RANG - 1) cout += 2000;
    const virages = [];
    for (const l of suites) {
      const bout = x(N[l.vers].a0);
      if (Math.abs(y[l.de] - y[l.vers]) < 1 || bout < 0 || bout > largeur) continue;
      const haut = Math.min(y[l.de], y[l.vers]), bas = Math.max(y[l.de], y[l.vers]);
      cout += bas - haut;
      virages.push([debut[l.vers] - VIRAGE, debut[l.vers] + 2, haut - BARRE / 2, bas + BARRE / 2]);
      for (const c of cadres) if (c[4] !== l.de && c[4] !== l.vers && secoupent([bout - VIRAGE + 6, bout - 8, haut + 1, bas - 1], c)) cout += 150;
    }
    // les noms : dedans, sinon à côté, au-dessus ou au-dessous, là où c'est libre ; sinon coupés
    const textes = {}, poses = [];
    const tri = [...ids].sort((p, q) => (N[q].ouverte ? 1 : 0) - (N[p].ouverte ? 1 : 0) || fin[q] - debut[q] - (fin[p] - debut[p]));
    for (const id of tri) {
      const d = debut[id], f = fin[id], yy = y[id], l = nom[id];
      const seFond = suites.some((s) => s.de === id && Math.abs(y[s.vers] - yy) > 1 && x(N[s.vers].a0) >= f - 4);
      const w = f - d - (seFond ? VIRAGE : 0);
      if (l + 14 <= w || w > NOM_COUPE_LISIBLE) { textes[id] = { x: d + 8, y: yy, l: Math.min(l, w - 10) }; continue; }
      const virage = !suivi[id] && avant[id] && x(N[id].a0) > 0 ? VIRAGE : 0;
      const gauche = [d - virage - 8 - l, yy], droite = [f + 8, yy];
      const dessus = [d + 2, yy - RANG + 6], dessous = [d + 2, yy + RANG - 6];
      const dessusFin = [f - l, yy - RANG + 6], dessousFin = [f - l, yy + RANG - 6];
      const places = seFond
        ? [dessus, dessous, [f - 10, dessus[1]], [f - 10, dessous[1]], gauche, dessusFin, dessousFin, droite]
        : [droite, gauche, dessus, dessous, dessusFin, dessousFin];
      const libre = places.find(([px, py]) => {
        if (px < 2 || px + l > largeur - 2) return false;
        const r = [px - 4, px + l + 4, py - 8, py + 8];
        return ![...cadres, ...poses, ...virages].some((c) => secoupent(r, c));
      });
      if (libre) {
        textes[id] = { x: libre[0], y: libre[1], l };
        poses.push([libre[0] - 4, libre[0] + l + 4, libre[1] - 8, libre[1] + 8]);
      } else {
        cout += w > 60 ? 120 : 260;
        if (w > NOM_COUPE) textes[id] = { x: d + 8, y: yy, l: w - 10 };
      }
    }
    const bords = [...cadres, ...poses].flatMap((c) => [c[2], c[3]]);
    const haut = Math.min(...bords), bas = Math.max(...bords);
    return { y, textes, haut, bas, cout: cout + (bas - haut) * 2, ordre };
  };

  let mieux;
  if (rangs) {
    const rang = (id) => rangs[id] ?? 1e6;
    mieux = essayer(Object.fromEntries(Object.entries(enfants).map(([k, l]) => [k, [...l].sort((p, q) => rang(p) - rang(q))])));
  } else {
    // on essaie d'autres ordres des branches, toujours les mêmes, et on garde le plus compact et le plus lisible
    let graine = 7;
    const hasard = () => (graine = (graine * 16807) % 2147483647) / 2147483647;
    mieux = essayer(enfants);
    const essais = Object.values(enfants).some((l) => l.length > 1) ? Math.min(300, Math.ceil(60000 / ids.length ** 2)) : 0;
    for (let n = 0; n < essais; n++) {
      const r = essayer(Object.fromEntries(Object.entries(enfants).map(([k, l]) => [k, melanger(l, hasard)])));
      if (r.cout < mieux.cout - 0.01) mieux = r;
    }
    rangs = {};
    for (const l of Object.values(mieux.ordre)) l.forEach((id, i) => (rangs[id] = i));
  }

  const Y = (id) => mieux.y[id] - mieux.haut;
  // les virages ; une barre qui se fond dans une autre s'arrête où son virage commence
  const arret = {}, virages = [];
  for (const l of suites) {
    const bout = x(N[l.vers].a0);
    if (Math.abs(mieux.y[l.de] - mieux.y[l.vers]) < 1 || bout < 0 || bout > largeur) continue;
    const finie = x(N[l.de].a1);
    const d = Math.max(x(N[l.de].a0) + 1, Math.min(finie, bout) - VIRAGE), f = Math.max(debut[l.vers], d + 18);
    if (finie <= bout + 4) arret[l.de] = Math.min(arret[l.de] ?? Infinity, d);
    virages.push({ de: l.de, vers: l.vers, x0: d, x1: f, chemin: ruban(d, Y(l.de), f, Y(l.vers)) });
  }
  return {
    barres: ids.map((id) => ({
      b: N[id], x0: debut[id], x1: Math.max(debut[id] + 3, Math.min(fin[id], arret[id] ?? fin[id])),
      y: Y(id), jointure: !suivi[id] ? null : N[id].a0 >= N[parent[id].de].a0 ? "gauche" : "droite", texte: mieux.textes[id] ? { ...mieux.textes[id], y: mieux.textes[id].y - mieux.haut } : null,
    })),
    virages, hauteur: mieux.bas - mieux.haut, racine: -mieux.haut,  // racine : hauteur de la fiche ouverte
    total, caches: total - ids.length, rangs,
  };
}

// Le contour d'un virage : toute la hauteur de la barre aux deux bouts, aminci en douceur au milieu.
export function ruban(x, y, x2, y2) {
  const e = BARRE / 2, s = Math.sign(y2 - y), dy = Math.abs(y2 - y), a = x - 0.6, z = x2 + 0.6;
  if (dy < 2 * RANG - 2) {
    const h = (x2 - x) / 2;
    return `M${a},${y - e} C${x + h},${y - e} ${x2 - h},${y2 - e} ${z},${y2 - e} V${y2 + e} C${x2 - h},${y2 + e} ${x + h},${y + e} ${a},${y + e} Z`;
  }
  const t = Math.min(AMINCI, (x2 - x) * 0.21), g = (x + x2) / 2 - t, d = (x + x2) / 2 + t, r = Math.min(16, dy / 2 - e);
  return `M${a},${y - s * e} C${x + (d - x) * 0.6},${y - s * e} ${d},${y - s * e * 0.55} ${d},${y + s * r * 0.75}`
    + ` V${y2 - s * (e + r * 0.7)} C${d},${y2 - s * (e + 1)} ${d + (x2 - d) * 0.4},${y2 - s * e} ${z},${y2 - s * e}`
    + ` V${y2 + s * e} C${x2 - (x2 - g) * 0.6},${y2 + s * e} ${g},${y2 + s * e * 0.55} ${g},${y2 - s * r * 0.75}`
    + ` V${y + s * (e + r * 0.7)} C${g},${y + s * (e + 1)} ${g - (g - x) * 0.4},${y + s * e} ${a},${y + s * e} Z`;
}

// --- suites : des fiches bout à bout (étapes d'une fiche, états datés) ---
// Une seule ligne ; celles qui en chevauchent une autre passent au-dessus (« voie »). Le nom est dedans, sinon au plus
// près, là où c'est libre (`cotes` : à droite et à gauche d'abord) ; à deux lignes de sa barre, un trait l'y rattache.
// Rend les barres (y = 0 : la ligne du bas) et la place prise au-dessus et au-dessous.
export function placerSuite(barres, { x, largeur, mesurer, cotes = false }) {
  const poses = barres.filter((b) => x(b.a1) >= 0 && x(b.a0) <= largeur).map((b) => {
    const x0 = Math.max(0, Math.min(x(b.a0), largeur - 3));
    return { b, x0, x1: Math.min(largeur, Math.max(x(b.a1), x0 + 3)), y: -b.voie * (BARRE + 4), texte: null };
  });
  const pris = poses.map((p) => [p.x0, p.x1, p.y - BARRE / 2, p.y + BARRE / 2]);
  let haut = Math.min(0, ...poses.map((p) => p.y)) - BARRE / 2, bas = BARRE / 2;
  for (const p of [...poses].sort((q, r) => r.x1 - r.x0 - (q.x1 - q.x0))) {
    const w = p.x1 - p.x0, l = mesurer(p.b.nom);
    if (l + 14 <= w || w > NOM_COUPE_LISIBLE) { p.texte = { x: p.x0 + 7, y: p.y, l: Math.min(l, w - 10) }; continue; }
    const places = cotes || p.b.voie ? [[p.x1 + 6, p.y], [p.x0 - 6 - l, p.y]] : [];
    for (const rang of [1, -1, 2, -2])
      for (const px of [p.x0, p.x1 - l, (p.x0 + p.x1 - l) / 2]) places.push([px, p.y + rang * BARRE]);
    const libre = places.find(([px, py]) => {
      if (px < 2 || px + l > largeur - 2) return false;
      const cadres = [[px - 4, px + l + 4, py - 8, py + 8]];
      if (Math.abs(py - p.y) > BARRE) cadres.push([p.x0 - 1, p.x0 + 4, Math.min(py, p.y) + 9, Math.max(py, p.y) - 9.6]);
      return !pris.some((q) => cadres.some((c) => secoupent(c, q)));
    });
    if (libre) {
      p.texte = { x: libre[0], y: libre[1], l, trait: Math.abs(libre[1] - p.y) > BARRE };
      pris.push([libre[0] - 4, libre[0] + l + 4, libre[1] - 8, libre[1] + 8]);
      haut = Math.min(haut, libre[1] - 9);
      bas = Math.max(bas, libre[1] + 9);
    } else if (w > NOM_COUPE) p.texte = { x: p.x0 + 7, y: p.y, l: w - 10 };
  }
  return { barres: poses, dessus: -haut, dessous: bas };
}

// Noms sans ce que la plupart répètent : « Bolivie (gouvernement de Villarroel) » → « Gouvernement de Villarroel ».
export function nomsSansRepetition(barres) {
  const parties = barres.map((b) => /^(.+?) \((.+)\)$/.exec(b.nom));
  const debuts = parties.map((p) => p?.[1]).filter(Boolean);
  const commun = debuts.find((d) => debuts.filter((v) => v === d).length > barres.length / 2);
  return new Map(barres.map((b, i) => [b.id, commun && parties[i]?.[1] === commun
    ? parties[i][2][0].toLocaleUpperCase("fr") + parties[i][2].slice(1) : b.nom]));
}

// Noms des périodes sans ce que la frise dit déjà : les dates entre parenthèses à la fin, et le début commun à la
// plupart de celles qui en ont un (« France — »).
export function nomsCourts(periodes) {
  const debuts = periodes.map((p) => /^(.+?) — /.exec(p.nom)?.[1]).filter(Boolean);
  const commun = debuts.find((d) => debuts.filter((v) => v === d).length > debuts.length / 2);
  return new Map(periodes.map((p) => {
    let n = p.nom.replace(/\s*\([^()]*\d[^()]*\)$/, "");
    if (commun && n.startsWith(commun + " — ")) n = n.slice(commun.length + 3);
    return [p.id, n || p.nom];
  }));
}
