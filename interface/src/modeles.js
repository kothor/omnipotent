// Page « Modèle » : quelles propriétés (classements, champs, liens) montrer, dans quel ordre.
export const CHOIX = ["obligatoire", "facultatif", "interdit"];

const simple = (t) => (t ?? "").normalize("NFD").replace(/[̀-ͯ]/g, "").toLowerCase();

// Une propriété jamais utilisée par les fiches du type, et qui n'est pas permis exprès (interdit, ou facultatif
// seulement par défaut), est caché tant que « tout » n'est pas coché : il y a ~150 liens possibles par type.
export function utile(l, changements = {}) {
  return l.defauts > 0 || l.fiches > 0 || l.lien in changements || l.regle === "obligatoire"
    || (l.propre && l.propre !== "interdit");
}

// Nature d'une propriété, telle qu'affichée
export const NATURES = { classement: "Classement", champ: "Champ", lien: "Lien" };

export function lignesVisibles(liens, { filtre = "", tout = false, changements = {}, nature = "" } = {}) {
  const f = simple(filtre.trim());
  const trouves = liens.filter((l) => (!nature || (l.nature ?? "lien") === nature)
    && (!f || simple(l.libelle).includes(f) || simple(l.code).includes(f)));
  const lignes = trouves.filter((l) => tout || f || utile(l, changements));
  // les règles non respectées d'abord, puis les liens utilisés (les plus courants en tête), puis le reste
  lignes.sort((a, b) => (b.defauts > 0) - (a.defauts > 0) || b.fiches - a.fiches
    || a.libelle.localeCompare(b.libelle, "fr"));
  return { lignes, caches: trouves.length - lignes.length };
}

// Écran d'un modèle : une propriété est montrée si des fiches l'ont, si elle est en défaut, si sa règle est
// posée sur ce modèle (sauf une interdiction), si elle est obligatoire, ou si on vient de l'ajouter. Les
// interdictions sans fiche ne sont que comptées (il y en a souvent une centaine).
export function montree(p, ajoutees = []) {
  if (p.fiches > 0 || p.defauts > 0 || p.regle === "obligatoire" || ajoutees.includes(p.lien)) return true;
  if (p.maximum_propre && p.regle !== "interdit") return true;  // une limite « au plus N » posée ici
  return !!p.propre && p.regle !== "interdit";  // une interdiction sans fiche n'est que comptée
}

// Les propriétés montrées, rangées par règle (les plus utilisées d'abord), et le nombre de cachées par règle.
// Deux propriétés de même nom (liens venus de deux bases Notion) reçoivent ``precision`` : le nom de la base.
export function blocs(liens, ajoutees = []) {
  const res = Object.fromEntries(CHOIX.map((c) => [c, []]));
  const caches = Object.fromEntries(CHOIX.map((c) => [c, 0]));
  const masquees = Object.fromEntries(CHOIX.map((c) => [c, []]));
  for (const p of liens) {
    if (montree(p, ajoutees)) res[p.regle].push({ ...p });
    else { caches[p.regle]++; masquees[p.regle].push(p); }
  }
  for (const c of CHOIX) masquees[c].sort((a, b) => a.libelle.localeCompare(b.libelle, "fr"));
  const vus = {};
  for (const c of CHOIX) for (const p of res[c]) vus[simple(p.libelle)] = (vus[simple(p.libelle)] ?? 0) + 1;
  const NATURE = { classement: "classement", champ: "champ" };
  for (const c of CHOIX) {
    for (const p of res[c]) {
      if (vus[simple(p.libelle)] > 1) p.precision = NATURE[p.nature] ?? (p.base ? `lien ${p.base}` : "lien");
    }
    res[c].sort((a, b) => b.defauts - a.defauts || b.fiches - a.fiches || a.libelle.localeCompare(b.libelle, "fr"));
  }
  return { ...res, caches, masquees };
}

// « + Ajouter une propriété » : les propriétés pas encore montrées dont le nom contient le texte (15 au plus).
export function aAjouter(liens, ajoutees = [], texte = "") {
  const f = simple(texte.trim());
  return liens.filter((p) => !montree(p, ajoutees) && (!f || simple(p.libelle).includes(f) || simple(p.code).includes(f)))
    .sort((a, b) => a.libelle.localeCompare(b.libelle, "fr")).slice(0, 15);
}

// Glisser une propriété dans un bloc : permis si la règle change et que le parent ne l'impose pas autrement.
export function deposable(p, regle) {
  return !!p && p.regle !== regle && (!p.imposee || p.imposee === regle);
}

// Colonne « Au plus » : ce qui est tapé → limite à envoyer (null : pas de limite propre, donc infinie ou celle
// du parent). Vide, « ∞ » ou un nombre sous le minimum (-1 pour une facultative, 0 pour une obligatoire…) : infinie.
// Refuse ce qui n'est pas un entier, « au plus 0 » (c'est l'interdire), et ce qui dépasse la limite imposée par le
// parent (un sous-modèle peut seulement la baisser) : { limite } ou { erreur }.
export function lireLimite(texte, impose = null, minimum = 0) {
  const t = String(texte ?? "").trim();
  if (!t || t === "∞") return { limite: null };
  if (!/^-?\d+$/.test(t)) return { erreur: "Un nombre entier (sous le minimum, ou vide : infini)." };
  const n = Number(t);
  if (n < minimum) return { limite: null };
  if (n < 1) return { erreur: "Au plus 0, c'est l'interdire : glisser la ligne dans « Interdites »." };
  if (impose && n > impose) return { erreur: `Au plus ${impose} imposé par le modèle parent : on peut seulement baisser.` };
  return { limite: n };
}

// Colonne « Au moins » : 0 = facultative, 1 = obligatoire, 2 ou plus. Vide : plus de minimum propre (null).
// Un nombre négatif vaut 0 ; sous le minimum imposé par le parent : refusé (on peut seulement monter).
export function lireMinimum(texte, plancher = 0) {
  const t = String(texte ?? "").trim();
  if (!t) return { minimum: null };
  if (!/^-?\d+$/.test(t)) return { erreur: "Un nombre entier, 0 ou plus." };
  const n = Math.max(0, Number(t));
  if (n < plancher) return { erreur: `Au moins ${plancher} imposé par le modèle parent : on peut seulement monter.` };
  return { minimum: n };
}

export const limiteGrise = (p) => (p.maximum ? String(p.maximum) : "∞");

// Encart du modèle : liste ordonnée de lignes {cle, libelle} (cle = clé de propriété, comme ``p.lien``).
export const dansEncart = (lignes, cle) => lignes.findIndex((l) => l.cle === cle);

// Cocher une propriété l'ajoute à la fin de l'encart ; décocher la retire.
export function basculerEncart(lignes, p) {
  return dansEncart(lignes, p.lien) >= 0 ? lignes.filter((l) => l.cle !== p.lien)
    : [...lignes, { cle: p.lien, libelle: p.libelle }];
}

// Glisser la ligne ``de`` à la place ``vers`` (les autres se décalent).
export function deplacerEncart(lignes, de, vers) {
  if (de === vers || de < 0 || vers < 0 || de >= lignes.length || vers >= lignes.length) return lignes;
  const res = [...lignes];
  const [l] = res.splice(de, 1);
  res.splice(vers, 0, l);
  return res;
}

// Ce que l'API attend : les clés dans l'ordre, avec le libellé choisi.
// ``details`` n'est envoyé que s'il change (sinon le serveur garde le réglage de la ligne).
export const lignesAEnvoyer = (lignes) => lignes.map((l) => (l.details !== undefined
  ? { cle: l.cle, libelle: l.libelle, details: l.details } : { cle: l.cle, libelle: l.libelle }));

// Déplier une ligne de lien : cocher ou décocher ce qu'elle montre de chaque fiche liée (ajouté à la fin).
export function basculerDetail(choisis, cle) {
  return choisis.includes(cle) ? choisis.filter((c) => c !== cle) : [...choisis, cle];
}

// Propriétés proposées en dépliant : celles déjà montrées d'abord, dans leur ordre, puis les autres.
export function detailsOrdonnes(proprietes, choisis) {
  const rang = (p) => (choisis.includes(p.cle) ? choisis.indexOf(p.cle) : choisis.length);
  return [...proprietes].sort((a, b) => rang(a) - rang(b));
}
