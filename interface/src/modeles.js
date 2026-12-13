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

// Encart du modèle : liste ordonnée de lignes {cle, libelle} (cle = clé de propriété, comme ``p.lien``).
export const dansEncart = (lignes, cle) => lignes.findIndex((l) => l.cle === cle);

// Cocher une propriété l'ajoute à la fin de l'encart ; décocher la retire.
export function basculerEncart(lignes, p) {
  return dansEncart(lignes, p.lien) >= 0 ? lignes.filter((l) => l.cle !== p.lien)
    : [...lignes, { cle: p.lien, libelle: p.libelle, lien: p.nature === "lien" }];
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

// --- Changements en attente (rien n'est écrit avant « Enregistrer ») -------------------------------------
// ``attente`` : { regles: {propriété: règle, ou null pour reprendre celle du parent}, encart: undefined (pas
// touché) | null (reprendre celui du parent) | [lignes] }. Le modèle reçu du serveur reste tel quel ; l'écran
// montre ``appliquerAttente(m, attente)`` : chaque glisser ou case cochée est donc immédiat, sans appel.
export const attenteVide = () => ({ regles: {}, encart: undefined });

// Fiches qui seraient en défaut avec cette règle (estimation : sans compter les règles des sous-modèles).
export function defautsEstimes(p, regle) {
  if (regle === "interdit") return p.fiches;
  if (regle === "obligatoire") return p.sans ?? 0;
  return 0;
}

const memesLignes = (a, b) => a.length === b.length
  && a.every((l, i) => l.cle === b[i].cle && l.libelle === b[i].libelle && JSON.stringify(l.details ?? null) === JSON.stringify(b[i].details ?? null));

export function appliquerAttente(m, attente) {
  if (!m) return m;
  const liens = m.liens.map((p) => {
    const base = { ...p, propre_enregistree: p.propre ?? null };
    if (!(p.lien in attente.regles)) return base;
    const propre = attente.regles[p.lien];
    const regle = propre ?? (m.parent ? p.heritee : "facultatif");
    return { ...base, regle, propre, enAttente: true, defauts: defautsEstimes(p, regle), estime: true };
  });
  let encart = m.encart;
  if (attente.encart === null && m.encart.du_parent) {
    encart = { ...m.encart, lignes: m.encart.du_parent.lignes, propre: false, herite_de: m.encart.du_parent.herite_de ?? m.parent, enAttente: true };
  } else if (attente.encart) {
    encart = { ...m.encart, lignes: attente.encart, propre: true, herite_de: null, enAttente: true };
  }
  return { ...m, liens, encart };
}

// Noter une règle : revenir à ce qui est enregistré retire le changement (rien à enregistrer).
export function noterRegle(attente, p, regle) {
  const regles = { ...attente.regles };
  if ((regle ?? null) === (p.propre_enregistree ?? null)) delete regles[p.lien];
  else regles[p.lien] = regle ?? null;
  return { ...attente, regles };
}

// Noter l'encart (lignes, ou null : celui du parent) ; identique à l'enregistré : plus rien en attente.
export function noterEncart(attente, encartEnregistre, lignes) {
  const pareil = lignes === null ? !encartEnregistre.propre
    : encartEnregistre.propre && memesLignes(lignes, encartEnregistre.lignes);
  return { ...attente, encart: pareil ? undefined : lignes };
}

export const nombreEnAttente = (attente) => Object.keys(attente.regles).length + (attente.encart !== undefined ? 1 : 0);

// Ce qui attend « Enregistrer », en clair (barre du bas) : « 2 règles, l'encart ».
export function resumeAttente(attente) {
  const r = [];
  const n = Object.keys(attente.regles).length;
  if (n) r.push(`${n} règle${n > 1 ? "s" : ""}`);
  if (attente.encart !== undefined) r.push("l'encart");
  return r;
}

// Ce que l'API attend à « Enregistrer » : l'encart n'est envoyé que s'il a changé.
export function corpsEnregistrement(attente) {
  const corps = { regles: attente.regles };
  if (attente.encart !== undefined) corps.encart = attente.encart === null ? null : lignesAEnvoyer(attente.encart);
  return corps;
}
