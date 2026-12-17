// Calendriers déclarés (fiches « Calendrier ») : le même moteur que omnipotent/calendriers.py, pour afficher
// toutes les dates dans le calendrier actif choisi en haut de l'écran. Les données ne changent pas : elles
// restent en grégorien (AAAA-MM-JJ) ; seul l'affichage est converti. Rien de propre à un calendrier ici :
// tout vient de sa définition (voir omnipotent/calendriers.py).

const ANNEE_TERRESTRE = 365.2425; // jours d'une année grégorienne moyenne
const SECONDES_PAR_JOUR = 86400;
// une date connue à l'année (ou au mois) près est convertie depuis le milieu de cette période :
// « 1917 » en julien reste 1917 (son 1er janvier grégorien tombe encore en décembre 1916 julien)
const MILIEU_ANNEE = 182;
const MILIEU_MOIS = 14;

const plafond = (a, b) => -Math.floor(-a / b);

// jours depuis le 1/1/1970 d'une date grégorienne (années astronomiques ; algorithme de H. Hinnant)
export function joursDepuis1970(a, m, j) {
  a -= m <= 2 ? 1 : 0;
  const ere = Math.floor(a / 400);
  const ae = a - ere * 400;
  const jdA = Math.floor((153 * (m + (m > 2 ? -3 : 9)) + 2) / 5) + j - 1;
  const jdE = ae * 365 + Math.floor(ae / 4) - Math.floor(ae / 100) + jdA;
  return ere * 146097 + jdE - 719468;
}

function nombre(n) {
  const a = Math.abs(n);
  const texte = a < 10000 ? String(a) : a.toLocaleString("fr").replace(/[\s ]/g, " ");
  return (n < 0 ? "-" : "") + texte;
}

export function creerCalendrier(nom, d = {}) {
  const [oa, om, oj] = String(d.origine ?? "1970-01-01").match(/^(-?\d+)-(\d+)-(\d+)$/).slice(1).map(Number);
  const annee = d.annee ?? {};
  const c = {
    nom,
    origine: joursDepuis1970(oa, om, oj),
    premiere: Number(d.premiere_annee ?? 1),
    jours: annee.jours ? Number(annee.jours) : null,
    bissextile: (annee.bissextile ?? []).map(([x, y]) => [Number(x), Number(y)]),
    moisBissextile: annee.mois_bissextile ? Number(annee.mois_bissextile) : null,
    mois: (d.mois ?? []).map(([n, k]) => [String(n), Number(k)]),
    libelle: String(d.libelle_annee ?? ""),
    jour: Number(d.jour ?? SECONDES_PAR_JOUR),
  };
  c.incomplet = c.jours === null;
  const avant = (a) => a * c.jours + c.bissextile.reduce((s, [div, k]) => s + k * plafond(a, div), 0);
  const moyenne = () => c.jours + c.bissextile.reduce((s, [div, k]) => s + k / div, 0);

  // (année, mois, jour) du jour donné (jours depuis 1970) ; mois et jour à null s'il n'y en a pas
  c.depuisJours = (jours) => {
    if (c.incomplet) return { annee: c.premiere + Math.floor((jours - c.origine) / ANNEE_TERRESTRE), mois: null, jour: null };
    const n = Math.floor(((jours - c.origine) * SECONDES_PAR_JOUR) / c.jour) + avant(c.premiere);
    let a = Math.floor(n / moyenne());
    while (avant(a) > n) a--;
    while (avant(a + 1) <= n) a++;
    let reste = n - avant(a);
    if (!c.mois.length) return { annee: a, mois: null, jour: reste + 1 };
    const extra = avant(a + 1) - avant(a) - c.jours;
    for (let i = 0; i < c.mois.length; i++) {
      const longueur = c.mois[i][1] + (i + 1 === c.moisBissextile ? extra : 0);
      if (reste < longueur) return { annee: a, mois: i + 1, jour: reste + 1 };
      reste -= longueur;
    }
    return { annee: a, mois: c.mois.length, jour: reste + 1 };
  };

  // texte lisible selon la précision (« annee », « mois », « jour »)
  c.texteAnnee = (a) => (c.libelle ? c.libelle + " " : "") + nombre(a);
  c.afficher = (jours, precision) => {
    const { annee: a, mois, jour } = c.depuisJours(jours);
    const texteAnnee = c.texteAnnee(a);
    if (precision === "jour" && jour !== null) {
      if (mois === null) return `jour ${jour} de ${texteAnnee}`;
      return `${jour === 1 ? "1er" : jour} ${c.mois[mois - 1][0]} ${texteAnnee}`;
    }
    if (precision === "mois" && mois !== null) return `${c.mois[mois - 1][0]} ${texteAnnee}`;
    return texteAnnee + (c.incomplet ? " (années terrestres)" : "");
  };
  // jours depuis 1970 du début du jour (ou du mois, de l'année) donné dans ce calendrier ; null si impossible
  c.enJours = (a, mois = null, jour = null) => {
    if (c.incomplet) return mois || jour ? null : c.origine + Math.floor((a - c.premiere) * ANNEE_TERRESTRE);
    let n = avant(a) - avant(c.premiere);
    let limite = avant(a + 1) - avant(a);
    if (mois) {
      if (!c.mois.length || mois < 1 || mois > c.mois.length) return null;
      const extra = limite - c.jours;
      const longueurs = c.mois.map(([, k], i) => k + (i + 1 === c.moisBissextile ? extra : 0));
      n += longueurs.slice(0, mois - 1).reduce((x, y) => x + y, 0);
      limite = longueurs[mois - 1];
    }
    if (jour) {
      if (jour < 1 || jour > limite) return null;
      n += jour - 1;
    }
    return c.origine + Math.floor((n * c.jour) / SECONDES_PAR_JOUR);
  };
  // comment saisir une date dans ce calendrier
  c.format = c.incomplet ? "numéro d'année" : c.mois.length ? "AAAA, AAAA-MM ou AAAA-MM-JJ" : "AAAA";
  return c;
}

const GREGORIEN_DEF = {
  origine: "1970-01-01", premiere_annee: 1970, annee: { jours: 365, bissextile: [[4, 1], [100, -1], [400, 1]], mois_bissextile: 2 },
  mois: [["janvier", 31], ["février", 28], ["mars", 31], ["avril", 30], ["mai", 31], ["juin", 30], ["juillet", 31],
    ["août", 31], ["septembre", 30], ["octobre", 31], ["novembre", 30], ["décembre", 31]],
};
export const GREGORIEN = creerCalendrier("Grégorien", GREGORIEN_DEF);
const deux = (n) => String(n).padStart(2, "0");
const lireSaisie = (texte) => {
  const m = /^\s*(-?\d+)(?:-(\d{1,2})(?:-(\d{1,2}))?)?\s*$/.exec(texte ?? "");
  return m ? [Number(m[1]), m[2] ? Number(m[2]) : null, m[3] ? Number(m[3]) : null] : null;
};

// Saisie d'une date : « 1917-10-25 » écrit dans le calendrier « de » → le même jour écrit dans le calendrier
// « vers » (même précision : année, mois ou jour). Texte illisible ou impossible : rendu tel quel.
export function convertirSaisie(texte, de, vers) {
  if (!texte?.trim() || de === vers) return texte;
  const lu = lireSaisie(texte);
  if (!lu) return texte;
  const [a, m, j] = lu;
  let jours = de.enJours(a, m, j);
  if (jours === null) return texte;
  const precision = j ? "jour" : m ? "mois" : "annee";
  jours += precision === "annee" ? MILIEU_ANNEE : precision === "mois" ? MILIEU_MOIS : 0;
  const d = vers.depuisJours(jours);
  if (precision === "jour" && d.jour !== null && d.mois !== null) return `${d.annee}-${deux(d.mois)}-${deux(d.jour)}`;
  if (precision !== "annee" && d.mois !== null) return `${d.annee}-${deux(d.mois)}`;
  return String(d.annee);
}

// Saisie d'une date, pendant la frappe (Kothor, 17/12 : ne pas taper les tirets, suivre le calendrier choisi) :
// on ne garde que les chiffres (et un « - » devant pour une année négative) ; dans un calendrier à mois, les
// tirets se placent seuls après une année de 4 chiffres (« 18030518 » → « 1803-05-18 ») ; une année d'une
// autre longueur se termine par un « - » tapé soi-même (« 476-9 »). Sans mois : l'année seule.
const aDesMois = (cal) => !cal.incomplet && cal.mois.length > 0;
export const modeleSaisie = (cal) => (aDesMois(cal) ? "AAAA-MM-JJ" : "Année");
export function formaterSaisie(texte, cal) {
  const brut = String(texte ?? "").replace(/[^\d-]/g, "");
  const signe = brut.startsWith("-") ? "-" : "";
  const reste = brut.slice(signe.length);
  if (!aDesMois(cal)) return signe + reste.replace(/-/g, "");
  let morceaux = reste.split("-");
  if (morceaux.length === 1 && reste.length > 4) morceaux = [reste.slice(0, 4), reste.slice(4)];
  const [annee, ...suite] = morceaux;
  // mois et jour : 2 chiffres chacun, le surplus du mois passe au jour
  const mois = (suite[0] ?? "").slice(0, 2);
  const jour = ((suite[0] ?? "").slice(2) + (suite[1] ?? "")).slice(0, 2);
  let r = signe + annee;
  if (suite.length) r += "-" + mois;
  if (jour || (suite.length > 1 && mois.length)) r += "-" + jour;
  return r;
}

// Ce que dit une saisie, sous le champ : { texte } (la date en clair dans ce calendrier ; en jour près, aussi dans
// le calendrier actif de l'appli ``actif`` quand c'en est un autre, Kothor 17/12) ou { erreur } (format ou date
// impossible) ; null si vide.
export function lireDateSaisie(texte, cal, actif = GREGORIEN) {
  if (!String(texte ?? "").trim()) return null;
  const lu = lireSaisie(texte);
  if (!lu || (!aDesMois(cal) && (lu[1] || lu[2]))) return { erreur: `format attendu : ${modeleSaisie(cal)}` };
  const [a, m, j] = lu;
  if (m && (m < 1 || m > cal.mois.length)) return { erreur: `il n'y a que ${cal.mois.length} mois` };
  const jours = cal.enJours(a, m, j);
  if (jours === null) {
    let n = 31;
    while (n > 1 && cal.enJours(a, m, n) === null) n--;
    return { erreur: `${cal.mois[m - 1][0]} ${cal.texteAnnee(a)} n'a que ${n} jours` };
  }
  if (!m) return { texte: cal.libelle ? cal.afficher(jours + MILIEU_ANNEE, "annee") : `année ${cal.texteAnnee(a)}` };
  const precision = j ? "jour" : "mois";
  let lisible = cal.afficher(jours, precision);
  if (j && cal.nom !== actif.nom && !actif.incomplet && actif.mois.length)
    lisible += ` ${cal.nom.toLowerCase()} = ${actif.afficher(jours, "jour")} ${actif.nom.toLowerCase()}`;
  return { texte: lisible };
}

// Le calendrier actif : null = le grégorien d'origine (mise en forme habituelle de dateFr).
let actif = null;
export function activerCalendrier(nom, definition) {
  actif = !nom || /^gr[ée]gorien$/i.test(nom) || !definition ? null : creerCalendrier(nom, definition);
}
export function calendrierActif() {
  return actif ? actif.nom : "Grégorien";
}

// Axe du temps de la frise : une année grégorienne décimale (1870,67 = 4 septembre 1870, voir edition/frise.py).
const axeVersJours = (y) => {
  const a = Math.floor(y);
  return joursDepuis1970(a, 1, 1) + (y - a) * ANNEE_TERRESTRE;
};
const joursVersAxe = (j) => {
  const d = GREGORIEN.depuisJours(Math.floor(j));
  return d.annee + (d.mois - 1) / 12 + (d.jour - 1) / 365;
};

// Repères d'un axe du temps (frise) dans le calendrier actif : ses années rondes (tous les `pas` ans), ou ses
// mois quand le pas est sous l'année, entre de et a (années de l'axe), avec leur texte. null : grégorien
// d'origine (la frise fait alors ses repères elle-même).
export function reperesDansLeCalendrierActif(de, a, pas, max = 40) {
  if (!actif) return null;
  const premiere = actif.depuisJours(axeVersJours(de)).annee;
  const derniere = actif.depuisJours(axeVersJours(a)).annee;
  const res = [];
  const ajouter = (j, texte) => {
    if (j === null) return;
    const y = joursVersAxe(j);
    if (y >= de && y <= a && res.length < max) res.push({ y, texte: texte ?? actif.afficher(j, "mois") });
  };
  if (pas < 1 && actif.mois.length) {
    const tous = Math.max(1, Math.round(pas * actif.mois.length));  // pas en mois
    for (let an = premiere; an <= derniere && res.length < max; an++)
      for (let m = 1; m <= actif.mois.length; m += tous) ajouter(actif.enJours(an, m));
    return res;
  }
  const p = Math.max(1, Math.round(pas));
  for (let an = Math.ceil(premiere / p) * p; an <= derniere && res.length < max; an += p) ajouter(actif.enJours(an), actif.texteAnnee(an));
  return res;
}

// « 1917-11-07 » (grégorien) → texte dans le calendrier actif ; null s'il n'y a rien à convertir
export function dansLeCalendrierActif(texte) {
  if (!actif) return null;
  const m = /^(-?\d+)(?:-(\d{2}))?(?:-(\d{2}))?$/.exec(texte ?? "");
  if (!m) return null;
  const a = Number(m[1]);
  const precision = m[3] ? "jour" : m[2] ? "mois" : "annee";
  const jours = joursDepuis1970(a, Number(m[2] ?? 1), Number(m[3] ?? 1))
    + (precision === "annee" ? MILIEU_ANNEE : precision === "mois" ? MILIEU_MOIS : 0);
  return actif.afficher(jours, precision);
}
