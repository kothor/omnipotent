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

// Un modèle lié ajouté en facultatif sans « au plus » n'apprend rien (Kothor, 17/12) : rien à enregistrer. Montré
// le temps de lui mettre un « Au plus », il disparaît à l'ajout suivant, à « Enregistrer » ou « Annuler ».
export const sansInformation = (p) => !!p && p.regle === "facultatif" && p.maximum_propre == null && !p.enAttente;
export function garderAjoutees(liens, ajoutees) {
  return ajoutees.filter((l) => !sansInformation(liens.find((p) => p.lien === l)));
}

// Colonne « Origine » d'une ligne. Tout ce qui vient d'un parent se dit pareil, « hérité de X », un seul mot sans accord
// (Kothor, 17/12 : « imposé par », « famille X » et « héritée de » disaient la même chose) ; le 🔒 devant le nom suffit à
// montrer une propriété de la famille. Sur un modèle sans parent : rien. ``nom`` : code d'un modèle → son nom.
export function origineLigne(p, m, nom = (x) => x, ajoutees = []) {
  const racine = m.ascendance?.at(-1) ?? m.parent;
  if (p.verrouillee) return m.parent ? `hérité de ${nom(racine)}` : "";
  if (p.speciale_imposee) return `imposée par la famille ${p.speciale_imposee}` + (p.enAttente ? " · à enregistrer" : "");
  if (ajoutees.includes(p.lien) && sansInformation(p) && !p.fiches) return "rien à enregistrer sans « Au plus »";
  if (p.nature === "champ") {  // une propriété : déclarée sur ce modèle, ou héritée de celui qui la déclare
    if (p.nouvelle) return "ajoutée, à enregistrer";
    return p.propre ? "déclarée ici" : `hérité de ${nom(p.herite_de ?? m.parent)}`;
  }
  if (p.enAttente) return p.propre === null ? `reprendra la règle de ${nom(m.parent)}` : "changé, à enregistrer";
  if (!m.parent) return "";
  const d = provenance(p, true);
  if (d === "neutre") return "";  // facultative sans « au plus » : rien à hériter
  if (p.regle === "facultatif") return d === "propre" ? "au plus réglé ici" : `au plus hérité de ${nom(p.maximum_de ?? m.parent)}`;
  if (p.propre) return `réglé ici (le parent dit : ${p.heritee})`;
  return `hérité de ${nom((p.imposee ? p.heritee_de : p.herite_de) ?? m.parent)}`;
}

// D'où vient l'information d'une ligne, pour sa couleur (celles des tags) : « neutre » quand elle n'en porte
// aucune (facultative sans « au plus » : rien à hériter, Kothor 17/12), « racine » sur un modèle sans parent,
// « propre » si elle est réglée sur ce modèle, « heritee » si elle vient d'un parent.
export function provenance(p, aParent) {
  // imposée par la famille (la Date d'un événement) : rouge sur la racine de la famille, orange (héritée) sur ses
  // sous-modèles (Kothor, 17/12 : la Date de Naissance vient d'Événement)
  if (p.verrouillee) return aParent ? "heritee" : "famille";
  // une propriété (champ) : déclarée sur ce modèle (vert, même sur une racine) ou héritée d'un parent (orange)
  if (p.nature === "champ") return p.nouvelle || p.propre ? "propre" : "heritee";
  if (p.regle === "facultatif" && p.maximum == null) return "neutre";
  if (!aParent) return "racine";
  if (p.regle === "facultatif") return p.maximum_propre != null ? "propre" : "heritee";  // seulement l'« au plus »
  return p.propre ? "propre" : "heritee";
}

// Les propriétés montrées, rangées par règle (les plus utilisées d'abord), et le nombre de cachées par règle.
// Deux propriétés de même nom (liens venus de deux bases Notion) reçoivent ``precision`` : le nom de la base.
export function blocs(liens, ajoutees = [], ordre = []) {
  const rang = new Map(ordre.map((cle, i) => [cle, i]));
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
    // l'ordre choisi en glissant d'abord (type.ordre), puis le reste dans l'ordre par défaut
    res[c].sort((a, b) => (rang.get(a.lien) ?? Infinity) - (rang.get(b.lien) ?? Infinity) || b.defauts - a.defauts
      || b.fiches - a.fiches || a.libelle.localeCompare(b.libelle, "fr"));
  }
  return { ...res, caches, masquees };
}

// « + Ajouter une propriété » : les propriétés pas encore montrées dont le nom contient le texte (15 au plus).
// ``regle`` : le bloc où on ajoute ; seulement ce qui peut y aller (Kothor, 17/12 : un « + Ajouter » par bloc).
export function aAjouter(liens, ajoutees = [], texte = "", regle = null) {
  const f = simple(texte.trim());
  // « + Ajouter un modèle lié » : les liens (une propriété se crée avec « + Ajouter une propriété »)
  return liens.filter((p) => p.nature !== "champ" && !montree(p, ajoutees) && (!f || simple(p.libelle).includes(f) || simple(p.code).includes(f))
    && (!regle || p.regle === regle || deposable(p, regle)))
    .sort((a, b) => a.libelle.localeCompare(b.libelle, "fr")).slice(0, 15);
}

// Glisser une propriété dans un bloc : permis si la règle change et que le parent ne l'impose pas autrement.
// Le type d'une valeur (champ) tel qu'on l'affiche à côté de son nom dans le modèle.
export const TYPES_VALEUR = { texte: "texte", nombre: "nombre", date: "date", "booléen": "oui / non" };
// les types d'une propriété du modèle : ceux d'une valeur, et « choix » (une liste d'options définie sur le modèle,
// Kothor 21/12) ; pas pour une propriété propre à une fiche (elle n'a pas de liste)
export const TYPES_MODELE = { ...TYPES_VALEUR, choix: "choix" };

export function deposable(p, regle) {
  // Une règle verrouillée par la famille reste dans son bloc (elle peut seulement aller dans l'encart), et une
  // propriété (champ) est toujours obligatoire (Kothor, 17/12).
  return !!p && !p.verrouillee && p.nature !== "champ" && p.regle !== regle && (!p.imposee || p.imposee === regle);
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
    : [...lignes, { cle: p.lien, libelle: p.libelle, lien: p.nature === "lien" }];
}

// Glisser une propriété d'un bloc dans l'encart : elle y entre à la place ``rang`` (avant la ligne survolée),
// ou à la fin (rang -1) ; déjà dedans : rien ne change.
export function entreeEncart(lignes, p, rang = -1) {
  if (dansEncart(lignes, p.lien) >= 0) return lignes;
  const res = [...lignes];
  const ligne = { cle: p.lien, libelle: p.libelle, lien: p.nature === "lien" };
  res.splice(rang >= 0 && rang <= res.length ? rang : res.length, 0, ligne);
  return res;
}

// Glisser une ligne de l'encart (rang ``de``) vers un bloc : elle sort de l'encart (sa règle ne change pas).
export const sortieEncart = (lignes, de) => (de >= 0 && de < lignes.length ? lignes.filter((_, j) => j !== de) : lignes);

// Glisser la ligne ``de`` à la place ``vers`` (les autres se décalent).
export function deplacerEncart(lignes, de, vers) {
  if (de === vers || de < 0 || vers < 0 || de >= lignes.length || vers >= lignes.length) return lignes;
  const res = [...lignes];
  const [l] = res.splice(de, 1);
  res.splice(vers, 0, l);
  return res;
}

// Glisser la ligne n° de d'un bloc à la place de la ligne n° vers du même bloc : le nouvel ordre des propriétés
// (toutes les lignes montrées, bloc par bloc, puis les clés déjà rangées qui ne sont pas montrées).
export function reordonner(groupes, regle, de, vers, ordre = []) {
  const lignes = groupes[regle] ?? [];
  if (de === vers || de < 0 || vers < 0 || de >= lignes.length || vers >= lignes.length) return null;
  const cles = CHOIX.flatMap((c) => (c === regle ? deplacerEncart(lignes, de, vers) : groupes[c] ?? []).map((p) => p.lien));
  return [...cles, ...ordre.filter((c) => !cles.includes(c))];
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
export const attenteVide = () => ({ regles: {}, encart: undefined, limites: {}, minimums: {}, ordre: undefined, tags: {},
  proprietes: [], retraits: [], cibles: {}, valeurs: {} });

// Double type (Kothor, 18/12) : « fiches ou date », « fiches ou nombre », « fiches ou texte » : une propriété de fiches
// qui accepte aussi une valeur tapée à la place d'une fiche.
export const OU_VALEURS = ["date", "nombre", "texte"];
export const estFiches = (type) => String(type ?? "").startsWith("fiches");
// sur une ligne de lien : une valeur (« date »…) à ajouter, ou null pour l'enlever ; rien si c'est déjà ainsi
export function noterValeur(attente, p, nature) {
  const valeurs = { ...(attente.valeurs ?? {}) };
  if ((nature ?? null) === (p.ou_valeur_enregistree ?? null)) delete valeurs[p.lien]; else valeurs[p.lien] = nature;
  return { ...attente, valeurs };
}

// Propriétés du modèle : en créer une (nom et type, déclarée ici à « Enregistrer ») ou retirer une propriété
// déclarée ici (une nouvelle pas encore enregistrée est simplement oubliée). Refus : { erreur }.
// Jamais deux propriétés de même nom dans un modèle (Kothor, 18/12) : champs, liens montrés (déclarés ou utilisés,
// revers compris) et propriétés ajoutées pas encore enregistrées. ``nombre`` et ``tags`` (pour « fiches ») : facultatifs.
// Le nom d'une nouvelle propriété déjà pris dans le modèle (Kothor, 18/12 : jamais deux fois le même nom) : le refus,
// en clair, dit dès la frappe ; "" s'il est libre.
export function nomPris(attente, liens, nom) {
  const n = String(nom ?? "").trim().split(/\s+/).join(" ");
  if (!n) return "";
  const pris = (x) => simple(x) === simple(n);
  if (liens.some((p) => (p.nature === "champ" || montreeListe(p)) && (pris(p.code) || pris(p.libelle)))
    || (attente.proprietes ?? []).some((x) => pris(x.nom)))
    return `Le modèle a déjà une propriété « ${n} » : choisir un autre nom.`;
  return "";
}
// Propriétés calculées (Kothor, 21/12) : les recettes du menu, leur aide et les mots du réglage ; Compter et Le plus
// ancien / récent lisent des fiches (une propriété ou plus) et peuvent ne garder que celles d'un tag.
export const RECETTES = {
  compter: { nom: "Compter", aide: "combien de fiches — ex. nombre d'événements d'une faction", debut: "Compter les fiches de" },
  reprendre: { nom: "Reprendre", aide: "une propriété d'une fiche liée — ex. Lieu de naissance" },
  ecart: { nom: "Écart en années", aide: "entre deux dates — ex. Âge à la mort, Durée", debut: "Années entre", milieu: "et" },
  "de-a": { nom: "De … à …", aide: "deux dates mises bout à bout — ex. Date d'une période", debut: "De", milieu: "à" },
  "plus-ancien": { nom: "Le plus ancien", aide: "la fiche liée à la date la plus ancienne — ex. premier événement",
    debut: "La fiche la plus ancienne parmi" },
  "plus-recent": { nom: "Le plus récent", aide: "la fiche liée à la date la plus récente — ex. dernier événement",
    debut: "La fiche la plus récente parmi" },
  remonter: { nom: "Remonter", aide: "suivre une propriété jusqu'en haut, ou jusqu'à un tag — ex. macro-région d'un lieu",
    debut: "Remonter" },
};
export const SUR_DES_FICHES = ["compter", "plus-ancien", "plus-recent"];
// recettes qui prennent des tags : pour Remonter, ceux où s'arrêter (Macro-région…), Kothor 21/12
export const AVEC_TAGS = [...SUR_DES_FICHES, "remonter"];
const EN_CHEMIN = ["reprendre", "remonter"];  // une propriété, puis « › » ce qu'on lit sur la fiche liée
// ce qu'un réglage lit, comme le serveur l'attend : des noms (« Naissance › Géographie » pour Reprendre)
export function entreesCalcul(reglage) {
  const e = (reglage?.entrees ?? []).filter((x) => x);
  if (EN_CHEMIN.includes(reglage?.recette) && e.length && reglage.suite) return [`${e[0]} › ${reglage.suite}`];
  return e;
}

// Un calcul enregistré qu'on change (Kothor, 21/12) : son réglage tel que l'écran le montre (``p.reglage`` vient du
// serveur, entrées par leur nom), et l'attente qui garde le nouveau ; revenu à l'enregistré, il n'est plus en attente.
export function reglageDe(p) {
  const r = p?.reglage ?? { recette: "compter", entrees: [], tags: [] };
  const entrees = [...(r.entrees ?? [])];
  if (EN_CHEMIN.includes(r.recette) && entrees.length) {
    const [premiere, ...suite] = entrees[0].split(" › ");
    return { recette: r.recette, entrees: [premiere], suite: suite.join(" › "), tags: [...(r.tags ?? [])] };
  }
  return { recette: r.recette, entrees: entrees.length ? entrees : [""], suite: "", tags: [...(r.tags ?? [])] };
}
export function noterCalcul(attente, p, reglage) {
  const calculs = { ...(attente.calculs ?? {}) };
  const x = { recette: reglage.recette, entrees: entreesCalcul(reglage),
    tags_calcul: AVEC_TAGS.includes(reglage.recette) ? [...(reglage.tags ?? [])] : [] };
  const avant = p.reglage ?? {};
  const pareil = x.recette === avant.recette && JSON.stringify(x.entrees) === JSON.stringify(avant.entrees ?? [])
    && JSON.stringify([...x.tags_calcul].sort()) === JSON.stringify([...(avant.tags ?? [])].sort());
  if (pareil) delete calculs[p.lien];
  else calculs[p.lien] = x;
  return { ...attente, calculs };
}

export function noterNouvelle(attente, liens, nom, type, nombre = null, tags = [], revers = "", options = [], calcul = null) {
  const n = String(nom ?? "").trim().split(/\s+/).join(" ");
  if (!n) return { erreur: "Donner un nom à la propriété." };
  const refus = nomPris(attente, liens, n);
  if (refus) return { erreur: refus };
  const x = { nom: n, type };
  if (type === "calcul") {
    const entrees = entreesCalcul(calcul);
    if (!entrees.length || entrees.length < (calcul?.entrees ?? []).length) return { erreur: "Choisir ce que le calcul lit." };
    return { attente: { ...attente, proprietes: [...(attente.proprietes ?? []), { ...x, recette: calcul.recette, entrees,
      tags_calcul: AVEC_TAGS.includes(calcul.recette) ? [...(calcul.tags ?? [])] : [] }] } };
  }
  if (nombre) x.nombre = nombre;
  if (estFiches(type) && tags.length) x.tags = tags;
  if (type === "choix") x.options = [...options];  // une propriété choix : sa liste d'options (Kothor, 21/12)
  // lien double (Kothor, 18/12) : son nom sur l'autre fiche, facultatif ; il faut savoir quelles fiches (le tag)
  const r = String(revers ?? "").trim().split(/\s+/).join(" ");
  if (estFiches(type) && r) {
    if (!tags.length) return { erreur: "Choisir le tag des fiches pour donner un nom sur l'autre fiche." };
    // (le même nom des deux côtés : un lien symétrique, Alliés ↔ Alliés)
    x.revers = r;
  }
  return { attente: { ...attente, proprietes: [...(attente.proprietes ?? []), x] } };
}
export function noterRetrait(attente, p) {
  if (p.nouvelle) return { ...attente, proprietes: (attente.proprietes ?? []).filter((x) => x.nom !== p.code) };
  return { ...attente, retraits: [...new Set([...(attente.retraits ?? []), p.lien])] };
}

// Tags du modèle (seulement obligatoires) : ajouter un tag (« obligatoire ») ou retirer un tag réglé ici (null).
// Revenir à l'état enregistré efface l'attente.
export function noterTag(attente, tagsEnregistres, id, regle) {
  const tags = { ...(attente.tags ?? {}) };
  const pose = (tagsEnregistres ?? []).some((t) => t.id === id && t.propre);
  if ((regle === "obligatoire") === pose) delete tags[id]; else tags[id] = regle;
  const nouveaux = { ...(attente.nouveauxTags ?? {}) };
  if (String(id).startsWith("nouveau:") && !tags[id]) delete nouveaux[id.slice("nouveau:".length)];
  return { ...attente, tags, nouveauxTags: nouveaux };
}

// Un tag qui n'existe pas encore, tapé dans « + Ajouter ou créer un tag… » : créé à « Enregistrer », puis posé sur
// le modèle (clé « nouveau:Nom » dans les tags en attente). Les tags sont à plat (Kothor, 17/12) : rien à choisir.
export function noterNouveauTag(attente, nom) {
  return { ...attente, tags: { ...(attente.tags ?? {}), ["nouveau:" + nom]: "obligatoire" },
    nouveauxTags: { ...(attente.nouveauxTags ?? {}), [nom]: true } };
}

// Ligne « classement » d'un ancien axe : ses termes sont maintenant des tags. Seules restent celles qui ont une
// règle (Univers, ou un axe rendu obligatoire) ; les autres, facultatives sans règle propre, ne sont plus montrées.
export const ancienAxe = (p) => p.nature === "classement" && p.code !== "univers" && p.regle === "facultatif" && !p.propre;

// Les tags par chaînes (pages Modèle et Tag), recalculées à chaque changement pas encore enregistré (Kothor, 16/12) :
// chaque tag posé ici (ou hérité) qu'aucun autre n'entraîne ouvre une chaîne, suivi des tags qu'il entraîne de proche
// en proche, collés. ``poses`` : [{id, libelle, propre, herite_de}] après les changements en attente ; ``graphe`` :
// api.entrainements() ; ``enregistres`` : les tags montrés tels qu'enregistrés (un autre, qui n'apparaîtra qu'après
// l'enregistrement, est montré en pâle : « apercu ») ; ``changes`` : ids changés pas encore enregistrés ;
// ``exclure`` : le tag de la page (page Tag), jamais dans ses propres chaînes.
export function chainesDepuis(poses, graphe, enregistres = new Set(), changes = new Set(), exclure = null) {
  const parId = Object.fromEntries((poses ?? []).map((p) => [p.id, p]));
  const nom = (k) => parId[k]?.libelle ?? graphe?.noms?.[k] ?? k;
  const tri = (ids) => [...ids].sort((a, b) => nom(a).localeCompare(nom(b), "fr", { sensitivity: "base" }));
  const ent = (k) => (graphe?.entraine?.[k] ?? []).filter((x) => x !== exclure);
  const presents = new Set(Object.keys(parId));
  for (const a = [...presents]; a.length;) for (const c of ent(a.pop())) if (!presents.has(c)) { presents.add(c); a.push(c); }
  const entraine = (k) => [...presents].some((p) => p !== k && ent(p).includes(k));
  const ligne = (k, par, niveau) => {
    const p = parId[k];
    return { id: k, libelle: nom(k), niveau, entraine_par: par ? nom(par) : null, propre: !!p?.propre, modele: !!p?.modele,
             herite_de: p?.herite_de ?? null, enAttente: changes.has(k), apercu: !p && (!enregistres.has(k) || changes.has(k)) };
  };
  const vus = new Set(), chaines = [];
  const suite = (k, niveau, chaine) => {
    for (const c of tri(ent(k))) {
      if (!presents.has(c) || vus.has(c)) continue;
      vus.add(c); chaine.push(ligne(c, k, niveau)); suite(c, niveau + 1, chaine);
    }
  };
  const depart = (k) => { vus.add(k); const c = [ligne(k, null, 0)]; chaines.push(c); suite(k, 1, c); };
  for (const k of tri(Object.keys(parId))) if (!entraine(k)) depart(k);
  for (const k of tri(Object.keys(parId))) if (!vus.has(k)) depart(k);  // boucle de tags tous posés ici
  return chaines;
}

// Page Modèle : ses tags posés ou hérités, avec les changements en attente (attente.tags : id → "obligatoire" | null)
export function chainesTags(tagsEnregistres, attente, noms = {}, graphe = null) {
  const t = attente.tags ?? {};
  const lignes = tagsEnregistres ?? [];
  const poses = lignes.filter((x) => (x.propre && t[x.id] !== null) || x.herite_de || x.modele)
    .map((x) => ({ id: x.id, libelle: x.libelle, propre: x.propre && t[x.id] !== null, herite_de: x.herite_de, modele: !!x.modele }));
  for (const [id, r] of Object.entries(t)) {
    if (r !== "obligatoire") continue;
    const deja = poses.find((p) => p.id === id);
    if (deja) deja.propre = true;
    else poses.push({ id, libelle: lignes.find((x) => x.id === id)?.libelle ?? noms[id] ?? id, propre: true });
  }
  if (!graphe) {  // graphe pas encore chargé : les chaînes telles que le serveur les a calculées
    const res = [];
    for (const x of lignes) if (x.niveau && res.length) res.at(-1).push(x); else res.push([x]);
    return res;
  }
  return chainesDepuis(poses, graphe, new Set(lignes.map((x) => x.id)), new Set(Object.keys(t)));
}

// Fiches qui seraient en défaut avec cette règle (estimation : sans compter les règles des sous-modèles).
export function defautsEstimes(p, regle) {
  if (regle === "interdit") return p.fiches;
  if (regle === "obligatoire") return p.sans ?? 0;
  return 0;
}

const memesLignes = (a, b) => a.length === b.length
  && a.every((l, i) => l.cle === b[i].cle && l.libelle === b[i].libelle && JSON.stringify(l.details ?? null) === JSON.stringify(b[i].details ?? null));

export function appliquerAttente(m, attente, noms = {}) {
  if (!m) return m;
  const tagsDe = (ids) => ids.map((id) => ({ id, libelle: noms[id] ?? id }));
  const liens = m.liens.map((p) => {
    let q = { ...p, propre_enregistree: p.propre ?? null, minimum_propre_enregistre: p.minimum_propre ?? null,
      maximum_propre_enregistre: p.maximum_propre ?? null, cibles_enregistrees: p.cibles ?? null,
      ou_valeur_enregistree: p.ou_valeur_propre ? p.ou_valeur : null,
      revers_enregistre: reversActuel(p), nom_enregistre: p.libelle, options_enregistrees: p.options ?? [],
      multiple_enregistre: !!p.multiple };
    if (p.lien in (attente.choix ?? {})) q = { ...q, ...attente.choix[p.lien], enAttente: true };  // options changées
    if (p.lien in (attente.noms ?? {})) q = { ...q, libelle: attente.noms[p.lien], enAttente: true };  // renommée ici
    if (p.lien in (attente.calculs ?? {})) {  // un calcul déclaré ici, changé : ce qu'il lit maintenant
      const x = attente.calculs[p.lien];
      q = { ...q, recette: x.recette, entrees: [...x.entrees], formule: null, enAttente: true,
        seulement_tags: x.tags_calcul.map((id) => noms[id] ?? id), calcul: `${RECETTES[x.recette]?.nom ?? x.recette} · ${x.entrees.join(" + ")}` };
    }
    if (p.lien in (attente.valeurs ?? {})) {  // double type ajouté ou enlevé ici
      const v = attente.valeurs[p.lien];
      q = { ...q, ou_valeur: v, ou_valeur_propre: !!v, enAttente: true };
    }
    if (p.lien in (attente.cibles ?? {})) {  // filtre « fiches · tag X » changé ici (null : celui du parent)
      const ids = attente.cibles[p.lien], parent = p.cibles?.du_parent ?? [];
      const cibles = ids ? { tags: tagsDe(ids), propre: true, du_parent: parent, de: m.type }
        : parent.length ? { tags: parent, propre: false, du_parent: parent, de: p.cibles?.de_parent ?? m.parent } : null;
      q = { ...q, cibles, enAttente: true };
    }
    const bornes = attente.limites ?? {}, minis = attente.minimums ?? {};
    if (p.lien in attente.regles) {
      const propre = attente.regles[p.lien];
      const regle = propre ?? (m.parent ? p.heritee : "facultatif");
      q = { ...q, regle, propre, enAttente: true };
    }
    if (p.lien in minis) {  // « au moins N » : 1 ou plus rend obligatoire, 0 facultative (une interdite le reste)
      const n = minis[p.lien];
      const minimum = n ?? p.minimum_impose ?? (q.regle === "obligatoire" ? 1 : 0);
      const regle = minimum >= 1 ? "obligatoire" : q.regle === "interdit" ? "interdit" : "facultatif";
      q = { ...q, minimum, minimum_propre: n, regle, propre: regle === p.regle ? q.propre : regle, enAttente: true };
    }
    if (p.lien in bornes) {
      const n = bornes[p.lien];
      q = { ...q, maximum_propre: n, maximum: n ?? p.maximum_impose ?? null, enAttente: true };
    }
    if (p.lien in (attente.revers ?? {})) {  // nom sur l'autre fiche changé (vide : lien simple)
      const nom = attente.revers[p.lien];
      const modeles = p.double?.modeles?.length ? p.double.modeles : (q.cibles?.tags ?? []).map((x) => x.libelle);
      const double = !nom ? null : memeNom(nom, p.libelle) ? { nom, modeles: [], symetrique: true }
        : { nom, modeles, symetrique: false };
      q = { ...q, double, revers_attente: nom, enAttente: true };
    }
    if (q.enAttente && q.regle !== p.regle) q = { ...q, defauts: defautsEstimes(p, q.regle), estime: true };
    return q;
  });
  let encart = m.encart;
  if (attente.encart === null && m.encart.du_parent) {
    encart = { ...m.encart, lignes: m.encart.du_parent.lignes, propre: false, herite_de: m.encart.du_parent.herite_de ?? m.parent, enAttente: true };
  } else if (attente.encart) {
    encart = { ...m.encart, lignes: attente.encart, propre: true, herite_de: null, enAttente: true };
  }
  const ordre = attente.ordre !== undefined ? { cles: attente.ordre, propre: true, herite_de: null, enAttente: true }
    : m.ordre ?? { cles: [], propre: false, herite_de: null };
  const retraits = new Set(attente.retraits ?? []);
  const nouvelles = (attente.proprietes ?? []).map((x) => {
    const regle = (x.nombre ?? (estFiches(x.type) ? "0+" : "1")).startsWith("1") && x.type !== "booléen" ? "obligatoire" : "facultatif";
    const commun = { code: x.nom, libelle: x.nom, regle, propre: regle, nouvelle: true, enAttente: true, fiches: 0,
      defauts: regle === "obligatoire" ? m.fiches ?? 0 : 0, estime: true, minimum: regle === "obligatoire" ? 1 : 0 };
    if (x.type === "calcul") return { ...commun, regle: "facultatif", propre: "facultatif", defauts: 0, minimum: 0,
      lien: "nouveau-calcul:" + x.nom, nature: "calcul", sens: null, maximum: null, recette: x.recette,
      entrees: [...x.entrees], seulement_tags: (x.tags_calcul ?? []).map((id) => noms[id] ?? id), calcul: `${RECETTES[x.recette]?.nom ?? x.recette} · ${x.entrees.join(" + ")}` };
    if (estFiches(x.type)) return { ...commun, lien: "nouveau:" + x.nom, nature: "lien", sens: "sortant",
      ou_valeur: x.type.startsWith("fiches ou ") ? x.type.slice("fiches ou ".length) : null, ou_valeur_propre: true,
      maximum: ["0-1", "1"].includes(x.nombre) ? 1 : null, cibles: x.tags?.length ? { tags: tagsDe(x.tags), propre: true } : null };
    return { ...commun, lien: "champ:" + x.nom, nature: "champ", sens: null, valeur: x.type, maximum: null,
      options: x.options ?? [], multiple: ["0+", "1+"].includes(x.nombre) };
  });
  return { ...m, liens: [...liens.filter((p) => !retraits.has(p.lien)), ...nouvelles], encart, ordre };
}

// L'ordre des lignes des blocs changé en glissant : en attente (rien si c'est l'ordre déjà enregistré).
export function noterOrdre(attente, ordreEnregistre, cles) {
  const avant = ordreEnregistre?.cles ?? [];
  const pareil = ordreEnregistre?.propre && cles.length === avant.length && cles.every((c, i) => c === avant[i]);
  return { ...attente, ordre: pareil ? undefined : cles };
}

// Noter une règle : revenir à ce qui est enregistré retire le changement (rien à enregistrer).
export function noterRegle(attente, p, regle) {
  const regles = { ...attente.regles };
  const minimums = { ...(attente.minimums ?? {}) };
  delete minimums[p.lien];  // glisser la ligne remplace un « au moins » en attente
  // facultatif là où le parent ne dit rien de plus (ou sur une racine) : rien à enregistrer (Kothor, 17/12), comme
  // une règle propre retirée
  if (regle === "facultatif" && (p.heritee ?? "facultatif") === "facultatif") regle = null;
  if ((regle ?? null) === (p.propre_enregistree ?? null)) delete regles[p.lien];
  else regles[p.lien] = regle ?? null;
  return { ...attente, regles, minimums };
}

// Noter une borne « au plus » ou « au moins » (null : plus de borne propre) ; comme l'enregistré : retirée.
export function noterLimite(attente, p, n) {
  const limites = { ...(attente.limites ?? {}) };
  if ((n ?? null) === (p.maximum_propre_enregistre ?? null)) delete limites[p.lien];
  else limites[p.lien] = n ?? null;
  return { ...attente, limites };
}

// « Au moins » décide aussi de la règle (0 facultative, 1 ou plus obligatoire) : il remplace un glisser en attente
// sur la même propriété (et inversement, voir ``noterRegle``).
export function noterMinimum(attente, p, n) {
  const minimums = { ...(attente.minimums ?? {}) };
  const regles = { ...attente.regles };
  delete regles[p.lien];
  if ((n ?? null) === (p.minimum_propre_enregistre ?? null)) delete minimums[p.lien];
  else minimums[p.lien] = n ?? null;
  return { ...attente, regles, minimums };
}

// Noter l'encart (lignes, ou null : celui du parent) ; identique à l'enregistré : plus rien en attente.
export function noterEncart(attente, encartEnregistre, lignes) {
  const pareil = lignes === null ? !encartEnregistre.propre
    : encartEnregistre.propre && memesLignes(lignes, encartEnregistre.lignes);
  return { ...attente, encart: pareil ? undefined : lignes };
}

const ciblesEnAttente = (attente) => Object.keys(attente.cibles ?? {}).length + Object.keys(attente.valeurs ?? {}).length;
const bornesEnAttente = (attente) => new Set([...Object.keys(attente.limites ?? {}), ...Object.keys(attente.minimums ?? {})]).size;
export const nombreEnAttente = (attente) => Object.keys(attente.regles).length + bornesEnAttente(attente)
  + (attente.encart !== undefined ? 1 : 0) + (attente.ordre !== undefined ? 1 : 0) + Object.keys(attente.tags ?? {}).length
  + (attente.proprietes ?? []).length + (attente.retraits ?? []).length + ciblesEnAttente(attente)
  + Object.keys(attente.revers ?? {}).length + Object.keys(attente.noms ?? {}).length
  + Object.keys(attente.fiches ?? {}).length + Object.keys(attente.choix ?? {}).length
  + Object.keys(attente.calculs ?? {}).length;

// Ce qui attend « Enregistrer », en clair (barre du bas) : « 2 règles, l'encart ».
export function resumeAttente(attente) {
  const r = [];
  // une propriété dont le nombre (règle, au plus, au moins) ou le filtre a changé compte une fois
  const n = new Set([...Object.keys(attente.regles), ...Object.keys(attente.limites ?? {}), ...Object.keys(attente.minimums ?? {}),
    ...Object.keys(attente.cibles ?? {}), ...Object.keys(attente.valeurs ?? {}), ...Object.keys(attente.choix ?? {})]).size;
  if (n) r.push(`${n} propriété${n > 1 ? "s" : ""} changée${n > 1 ? "s" : ""}`);
  if (attente.encart !== undefined) r.push("l'encart");
  if (attente.ordre !== undefined) r.push("l'ordre des lignes");
  const t = Object.keys(attente.tags ?? {}).length;
  if (t) r.push(`${t} tag${t > 1 ? "s" : ""}`);
  const a = (attente.proprietes ?? []).length, x = (attente.retraits ?? []).length;
  if (a) r.push(`${a} propriété${a > 1 ? "s" : ""} ajoutée${a > 1 ? "s" : ""}`);
  if (x) r.push(`${x} propriété${x > 1 ? "s" : ""} retirée${x > 1 ? "s" : ""}`);
  const v = Object.keys(attente.revers ?? {}).length;
  if (v) r.push(`${v} nom${v > 1 ? "s" : ""} sur l'autre fiche`);
  const nr = Object.keys(attente.noms ?? {}).length;
  if (nr) r.push(`${nr} propriété${nr > 1 ? "s" : ""} renommée${nr > 1 ? "s" : ""}`);
  const nf = Object.keys(attente.fiches ?? {}).length;
  if (nf) r.push(`${nf} valeur${nf > 1 ? "s" : ""} qui accepte${nf > 1 ? "nt" : ""} aussi une fiche`);
  const nc = Object.keys(attente.calculs ?? {}).length;
  if (nc) r.push(`${nc} calcul${nc > 1 ? "s" : ""} changé${nc > 1 ? "s" : ""}`);
  return r;
}

// Ce que l'API attend à « Enregistrer » : l'encart n'est envoyé que s'il a changé.
export function corpsEnregistrement(attente) {
  const corps = { regles: attente.regles };
  if (Object.keys(attente.limites ?? {}).length) corps.limites = attente.limites;
  if (Object.keys(attente.minimums ?? {}).length) corps.minimums = attente.minimums;
  if (attente.encart !== undefined) corps.encart = attente.encart === null ? null : lignesAEnvoyer(attente.encart);
  if (attente.ordre !== undefined) corps.ordre = attente.ordre;
  if (Object.keys(attente.tags ?? {}).length) corps.tags = attente.tags;
  const nouveaux = Object.entries(attente.nouveauxTags ?? {});
  if (nouveaux.length) corps.nouveaux_tags = nouveaux.map(([nom]) => ({ nom }));
  if ((attente.proprietes ?? []).length) corps.proprietes = attente.proprietes;
  if ((attente.retraits ?? []).length) corps.retirer = attente.retraits;
  if (Object.keys(attente.cibles ?? {}).length) corps.cibles = attente.cibles;
  if (Object.keys(attente.valeurs ?? {}).length) corps.valeurs = attente.valeurs;
  if (Object.keys(attente.revers ?? {}).length) corps.revers = attente.revers;
  if (Object.keys(attente.noms ?? {}).length) corps.noms = attente.noms;
  if (Object.keys(attente.fiches ?? {}).length) corps.fiches = attente.fiches;
  if (Object.keys(attente.choix ?? {}).length) corps.choix = attente.choix;
  if (Object.keys(attente.calculs ?? {}).length) corps.calculs = attente.calculs;
  return corps;
}

// --- Une seule liste « Propriétés » (Kothor, 18/12) ----------------------------------------------------------
// Plus de blocs Obligatoires / Facultatives / Interdites : chaque propriété a un NOMBRE, à 4 choix. Une valeur
// (texte, nombre, date) : « 0 ou 1 » ou « exactement 1 » ; une case à cocher : rien (vide veut dire « non ») ; un
// lien (fiches) : les 4. Ce qui n'est pas déclaré n'est pas prévu (« interdit » n'a plus de sens).
export const NOMBRES = { "0-1": "0 ou 1", "1": "exactement 1", "0+": "0 ou plus", "1+": "1 ou plus" };

export function choixNombre(p) {
  if (p.calcule) return [];  // calculée : rien à saisir, donc pas de nombre
  if (p.nature === "speciale") return ["0-1"];
  // un choix : une option ou plusieurs ; « une ou plusieurs » se règle sur le modèle qui le déclare
  if (p.nature === "champ" && p.valeur === "choix") return p.declaree || p.nouvelle ? ["0-1", "1", "0+", "1+"]
    : p.multiple ? ["0+", "1+"] : ["0-1", "1"];
  if (p.nature === "champ") return p.valeur === "booléen" ? [] : ["0-1", "1"];
  return ["0-1", "1", "0+", "1+"];
}

// Une ligne de lien que rien ne déclare (ni ici ni chez un parent) : montrée parce que des fiches l'ont.
export const nonDeclaree = (p) => p.nature !== "champ" && p.nature !== "calcul" && !p.nouvelle && !p.verrouillee && !p.propre && !p.herite_de
  && p.regle === "facultatif" && p.maximum == null && !p.cibles?.tags?.length;

// Le nombre d'une ligne (clé de ``NOMBRES``), "" : ancienne interdiction, null : case à cocher. Un lien que des
// fiches ont sans que le modèle l'écrive vaut « 0 ou plus » d'office (Kothor, 18/12 : « pas déclarée » ne sert à rien).
export function nombreDe(p) {
  if (p.nature === "champ" && p.multiple) return p.regle === "obligatoire" ? "1+" : "0+";
  if (p.nature === "champ") return p.valeur === "booléen" ? null : p.regle === "obligatoire" ? "1" : "0-1";
  if (p.regle === "interdit") return "";
  if (nonDeclaree(p)) return "0+";
  const un = p.maximum === 1;
  return p.regle === "obligatoire" ? (un ? "1" : "1+") : (un ? "0-1" : "0+");
}

// Un sous-modèle peut seulement durcir (Kothor, 18/12) : un choix plus souple que celui du parent est impossible
// (la raison, en clair), sinon null.
export function nombreImpossible(p, v) {
  if (p.verrouillee) return v === nombreDe(p) ? null : `règle fondamentale de la famille ${p.verrouillee}`;
  if (p.imposee === "obligatoire" && v.startsWith("0")) return "le modèle parent en demande au moins 1";
  if (p.maximum_impose === 1 && v.endsWith("+")) return "le modèle parent en permet au plus 1";
  return null;
}

// Choisir un nombre : la règle (obligatoire dès « 1 ») et la limite « au plus 1 », en attente comme le reste. Ce que
// le parent dit déjà ne s'écrit pas ici ; « 0 ou plus » sur une ligne pas déclarée la déclare.
export function noterNombre(attente, p, v, aParent = false) {
  const regle = v.startsWith("1") ? "obligatoire" : "facultatif";
  const regles = { ...attente.regles }, limites = { ...(attente.limites ?? {}) }, minimums = { ...(attente.minimums ?? {}) };
  delete minimums[p.lien];
  let propre = regle;
  if (p.nature === "champ" ? !p.declaree && !p.nouvelle && p.heritee === regle
    : aParent && p.heritee === regle && !!p.heritee_de) propre = null;  // hérité tel quel
  if (p.nouvelle) {  // pas encore enregistrée : son nombre part avec elle
    const proprietes = (attente.proprietes ?? []).map((x) => (x.nom === p.code ? { ...x, nombre: v } : x));
    return { ...attente, proprietes };
  }
  if (propre === (p.propre_enregistree ?? null)) delete regles[p.lien]; else regles[p.lien] = propre;
  if (p.nature === "champ" && p.valeur === "choix")  // « 0 ou plus », « 1 ou plus » : plusieurs options par fiche
    return noterChoix({ ...attente, regles, limites, minimums }, p, { multiple: v.endsWith("+") });
  if (p.nature !== "champ") {
    const voulu = v === "0-1" || v === "1" ? 1 : null;
    const maxi = voulu === (p.maximum_impose ?? null) ? null : voulu;
    if (maxi === (p.maximum_propre_enregistre ?? null)) delete limites[p.lien]; else limites[p.lien] = maxi;
  }
  return { ...attente, regles, limites, minimums };
}

// Une propriété choix (Kothor, 21/12) : sa liste d'options (``options``) ou « une ou plusieurs » (``multiple``) changés
// sur le modèle qui la déclare ; revenir à l'enregistré retire le changement. Une nouvelle, pas encore enregistrée :
// ses options partent avec elle.
export function noterChoix(attente, p, change) {
  if (p.nouvelle) {
    const proprietes = (attente.proprietes ?? []).map((x) => (x.nom === p.code && change.options ? { ...x, options: change.options } : x));
    return { ...attente, proprietes };
  }
  const choix = { ...(attente.choix ?? {}) };
  const d = { options: p.options_enregistrees ?? p.options ?? [], multiple: p.multiple_enregistre ?? !!p.multiple,
    ...choix[p.lien], ...change };
  const memes = d.options.length === (p.options_enregistrees ?? []).length
    && d.options.every((o, i) => o === p.options_enregistrees[i]) && d.multiple === !!p.multiple_enregistre;
  if (memes) delete choix[p.lien]; else choix[p.lien] = d;
  return { ...attente, choix };
}
// Une option de plus (refus en clair : vide, virgule, déjà là), ou une option retirée (refus : des fiches l'ont).
export function refusOption(p, nom) {
  const n = String(nom ?? "").trim().split(/\s+/).join(" ");
  if (!n) return "Taper le nom de l'option.";
  if (n.includes(",")) return "Une option ne contient pas de virgule (elle sépare les options choisies).";
  if ((p.options ?? []).some((o) => simple(o) === simple(n))) return `« ${n} » est déjà une option.`;
  return "";
}

// × sur un lien déclaré ici : il ne l'est plus (règle, limite et filtre posés ici retirés).
export function noterRetraitLien(attente, p) {
  const regles = { ...attente.regles }, limites = { ...(attente.limites ?? {}) }, cibles = { ...(attente.cibles ?? {}) };
  if (p.propre_enregistree != null) regles[p.lien] = null; else delete regles[p.lien];
  if (p.maximum_propre_enregistre != null) limites[p.lien] = null; else delete limites[p.lien];
  if (p.cibles_enregistrees?.propre) cibles[p.lien] = null; else delete cibles[p.lien];
  return { ...attente, regles, limites, cibles };
}

// Filtre « fiches · tag X » d'une ligne de lien : [ids], ou null pour reprendre celui du parent (ou le déduit).
export function noterCibles(attente, p, ids) {
  const cibles = { ...(attente.cibles ?? {}) };
  const avant = p.cibles_enregistrees?.propre ? p.cibles_enregistrees.tags.map((t) => t.id) : null;
  const apres = ids && ids.length ? ids : null;
  if (JSON.stringify(apres) === JSON.stringify(avant)) delete cibles[p.lien]; else cibles[p.lien] = apres;
  return { ...attente, cibles };
}

// Ce que dit la colonne « Type » d'une ligne : « texte », « fiches · tag Événement, Faction » (« déduit » : aucun
// filtre posé, pris des liens qui existent).
export function typeLigne(p, nomTag = (id) => id) {
  // Une seule forme pour la case Type (Kothor, 20-21/12) : un mot gris (``mot`` : « fiches de », « choix »,
  // « calcul de »…), puis ce qu'elle vise en pastilles neutres (``pastilles``), et ``ou`` : la valeur qui peut remplacer
  // une fiche (« date ») ; ``formule`` : le calcul exact (montré au clic) ; ``texte`` : le tout en une ligne.
  const ou = p.ou_valeur ? TYPES_VALEUR[p.ou_valeur] ?? p.ou_valeur : null;
  const r = (mot, pastilles = [], extra = {}) => ({ mot, pastilles, ou: null, ...extra,
    texte: [mot, pastilles.join(", ")].filter(Boolean).join(" ") + (extra.ou ? " ou " + extra.ou : "") });
  if (p.nature === "speciale") return r(p.valeur);
  // un calcul qui ne garde que les fiches d'un tag : « tag X » en plus de ce qu'il lit (Kothor, 21/12)
  if (p.calcul) return { ...r("calcul de", [...(p.entrees ?? []), ...(p.seulement_tags ?? []).map((t) => "tag " + t)]),
    formule: p.formule ?? p.calcul, texte: "calcul · " + p.calcul };
  if (p.nature === "champ") return r(TYPES_MODELE[p.valeur] ?? p.valeur ?? "", p.valeur === "choix" ? p.options ?? [] : []);
  if (p.nature === "classement") return r("classement");
  // ``modeles`` : le modèle de chaque pastille (son nom ouvre sa page, en orange comme tous les liens)
  if (p.cibles?.tags?.length) return r("fiches de", p.cibles.tags.map((t) => t.libelle ?? nomTag(t.id)),
    { ou, modeles: p.cibles.tags.map((t) => t.modele ?? null) });
  if (p.vers?.length) return r("fiches de", [...p.vers], { ou, deduit: true, modeles: [...p.vers] });
  return r("fiches", [], { ou, deduit: true });
}

// Une ligne est montrée si c'est une propriété (champ), si elle est déclarée (ici ou chez un parent), si des fiches
// l'ont (même pas déclarée : elle reste visible, en gris), ou si on vient de l'ajouter. Une ancienne interdiction ne
// l'est que si des fiches l'ont (elles sont en défaut).
export function montreeListe(p, ajoutees = []) {
  if (p.nouvelle || ajoutees.includes(p.lien)) return true;
  if (p.regle === "interdit") return p.fiches > 0;
  if (p.nature === "champ" || p.nature === "speciale" || p.nature === "calcul") return true;
  return p.fiches > 0 || p.defauts > 0 || p.regle === "obligatoire" || !!p.propre || !!p.herite_de
    || p.maximum != null || !!p.cibles?.tags?.length || !!p.enAttente;
}

// La liste unique, dans l'ordre choisi en glissant (type.ordre), puis le reste : en défaut, déclarées, les plus
// utilisées. Deux lignes de même nom reçoivent ``precision`` (anciens doublons, réglés plus tard).
export function liste(liens, ajoutees = [], ordre = []) {
  const rang = new Map(ordre.map((cle, i) => [cle, i]));
  const lignes = liens.filter((p) => montreeListe(p, ajoutees)).map((p) => ({ ...p }));
  const vus = {};
  for (const p of lignes) vus[simple(p.libelle)] = (vus[simple(p.libelle)] ?? 0) + 1;
  for (const p of lignes) {
    if (vus[simple(p.libelle)] > 1 && p.nature !== "speciale") p.precision = p.nature === "champ" ? "champ" : p.base ? `lien ${p.base}` : "lien";
  }
  const declaree = (p) => (nonDeclaree(p) || p.regle === "interdit" ? 0 : 1);
  lignes.sort((a, b) => (rang.get(a.lien) ?? Infinity) - (rang.get(b.lien) ?? Infinity) || declaree(b) - declaree(a)
    || (b.regle === "obligatoire") - (a.regle === "obligatoire") || b.fiches - a.fiches
    || a.libelle.localeCompare(b.libelle, "fr"));
  return lignes;
}

// Les règles de la famille qui interdisent une propriété sans qu'aucune fiche ne l'ait : pas dans la liste,
// seulement nommées sous elle (🔒).
export const exclueParFamille = (liens) => liens.filter((p) => p.verrouillee && p.regle === "interdit" && !p.fiches);

// Glisser la ligne n° de à la place de la ligne n° vers : le nouvel ordre des propriétés.
export function reordonnerListe(lignes, de, vers, ordre = []) {
  if (de === vers || de < 0 || vers < 0 || de >= lignes.length || vers >= lignes.length) return null;
  const cles = deplacerEncart(lignes, de, vers).map((p) => p.lien);
  return [...cles, ...ordre.filter((c) => !cles.includes(c))];
}

// Couleur d'une ligne (Kothor, 18/12) : vert déclarée ici, orange héritée, gris un lien que rien ne déclare, rouge 🔒
// une propriété de la famille sur sa racine. La couleur dit seulement où c'est déclaré : le retour d'un lien double est
// déclaré sur son modèle, donc vert (plus de bleu) ; la colonne Origine dit que c'est un lien double. Plus de contour
// « durcie ici » (Kothor, 20/12 : la colonne Nombre le dit déjà).
export function couleur(p, aParent) {
  if (p.verrouillee) return { classe: aParent ? "heritee" : "famille" };
  // début et fin d'une Entité (Kothor, 20/12) : imposés par la famille, en orange sur ses modèles
  if (p.speciale_imposee) return { classe: "heritee" };
  if (p.nouvelle) return { classe: "propre" };
  if (p.nature === "champ" || p.nature === "calcul") return { classe: p.declaree ? "propre" : "heritee" };
  if (p.regle === "interdit") return { classe: "neutre" };
  if (nonDeclaree(p)) return { classe: "deduite" };
  const duParent = aParent && (!!p.heritee_de || p.maximum_impose != null || !!p.cibles?.du_parent?.length);
  return { classe: duParent ? "heritee" : "propre" };
}

// Colonne « Origine » de la liste unique.
// ``sansNom`` : le nom d'en face est déjà dans le champ de la colonne, pas besoin de le répéter (Kothor, 19/12).
export function origineListe(p, m, nom = (x) => x, sansNom = false) {
  if (p.nouvelle) return "ajoutée, à enregistrer";
  const racine = m.ascendance?.at(-1) ?? m.parent;
  if (p.nature === "speciale") return `${p.speciale.usage} · tous les modèles de la famille ${p.verrouillee} l'ont, sous leur nom`;
  if (p.verrouillee) return m.parent ? `hérité de ${nom(racine)}` : "";
  if (p.speciale_imposee) return `imposée par la famille ${p.speciale_imposee}` + (p.enAttente ? " · à enregistrer" : "");
  if (p.regle === "interdit") return `ancienne interdiction : ${p.fiches} fiche${p.fiches > 1 ? "s l'ont" : " l'a"}`;
  const c = couleur(p, !!m.parent);
  // lien double (Kothor, 18/12) : on dit son nom et son modèle de l'autre côté
  const d = p.calcule ? null : p.double;  // un lien calculé : « calculée » suffit (maquette PR 8)
  const ailleurs = d ? d.modeles.join(", ") : "";
  const attente = p.enAttente ? " · à enregistrer" : "";
  if (p.nature === "calcul") return (p.declaree ? "déclarée ici" : `hérité de ${nom(p.herite_de)}`) + " · calculée" + attente;
  const calc = p.calcule ? " · calculée" : "";  // un lien calculé (Lieu de naissance)
  // symétrique (Alliés ↔ Alliés) : un seul lien, le même des deux côtés, même vers son propre modèle
  const double = !d ? "" : d.symetrique ? " · lien symétrique" + (d.modeles.length ? `, aussi sur ${ailleurs}` : "")
    : !d.modeles.length
    // l'autre côté n'est déclaré nulle part (liens venus de Notion) : son nom, et d'où viennent les fiches
    ? (p.sens === "entrant" && c.classe === "deduite" ? ` · revers de « ${d.nom} »` + (p.vers?.length ? `, depuis ${p.vers.map(nom).join(", ")}` : "") : "")
    : sansNom ? ` · lien double sur ${ailleurs}` : ` · lien double : « ${d.nom} » sur ${ailleurs}`;
  if (c.classe === "deduite") return "déduite des fiches" + double + calc;
  if (c.classe === "propre") return "déclarée ici" + calc + double + attente;
  const de = p.nature === "champ" ? p.herite_de ?? m.parent : p.heritee_de ?? p.maximum_impose_de ?? p.cibles?.de ?? m.parent;
  return `hérité de ${nom(de)}` + calc + double + attente;
}

// --- Le nom sur l'autre fiche d'une propriété « fiches » déclarée ici (Kothor, 18/12) ----------------------------
// Modifiable dans la colonne Origine : un autre nom, lien double ; le même, lien symétrique ; vide, lien simple.
const memeNom = (a, b) => String(a ?? "").trim().toLocaleLowerCase("fr") === String(b ?? "").trim().toLocaleLowerCase("fr");

// Le nom enregistré sur l'autre fiche ("" : lien simple, l'autre côté n'est déclaré nulle part).
export function reversActuel(p) {
  const d = p.double;
  if (!d || !(d.symetrique || d.modeles.length)) return "";
  return d.symetrique ? p.libelle : d.nom;
}

// Ligne dont on peut changer le nom sur l'autre fiche : un lien déclaré sur ce modèle.
export const reversModifiable = (p, aParent) => p.nature === "lien" && !p.nouvelle && !p.verrouillee && !p.calcule
  && p.regle !== "interdit" && (couleur(p, aParent).classe === "propre" || !!p.speciale_imposee && !!p.propre);

export function noterRevers(attente, p, nom) {
  const n = String(nom ?? "").trim().split(/\s+/).join(" ");
  const revers = { ...(attente.revers ?? {}) };
  if (memeNom(n, p.revers_enregistre ?? reversActuel(p))) delete revers[p.lien];
  else revers[p.lien] = String(nom ?? "");  // tel que tapé (le serveur resserre les espaces)
  return { ...attente, revers };
}

// --- Renommer une propriété déclarée ici, d'un clic sur son nom (Kothor, 19/12) --------------------------------
export const renommable = (p, aParent) => !p.nouvelle && !p.verrouillee
  && (p.nature === "champ" || p.nature === "calcul" ? !!p.declaree : reversModifiable(p, aParent)
    // un lien calculé déclaré ici (Lieu de naissance, Lieu de mort) se renomme aussi : son calcul suit le code,
    // pas le nom (Kothor, 21/12)
    || (p.nature === "lien" && !!p.calcule && p.sens === "sortant" && couleur(p, aParent).classe === "propre"));

export function noterNom(attente, p, nom) {
  const noms = { ...(attente.noms ?? {}) };
  if (memeTexte(nom, p.nom_enregistre ?? p.libelle) || !String(nom ?? "").trim()) delete noms[p.lien];
  else noms[p.lien] = String(nom ?? "");
  return { ...attente, noms };
}
const memeTexte = (a, b) => String(a ?? "").trim().split(/\s+/).join(" ") === String(b ?? "").trim();

// Ce que donne le nom sur l'autre fiche, dit pendant la frappe (Kothor, 19/12) : vide, lien simple ; le même nom,
// lien symétrique ; un autre, lien double.
export function sorteLien(nom, revers) {
  const r = String(revers ?? "").trim();
  if (!r) return "→ lien simple";
  return memeNom(r, nom) ? "→ lien symétrique" : "→ lien double";
}

// Double type dans l'autre sens (Kothor, 20/12) : une propriété texte, nombre ou date déclarée ici accepte aussi une
// fiche (des modèles choisis) ; à « Enregistrer », elle devient « fiches ou date ». ``ids`` vide : plus en attente.
export const ouFichesPossible = (p) => p.nature === "champ" && !!p.declaree && !p.verrouillee && !p.nouvelle
  && OU_VALEURS.includes(p.valeur);

export function noterFiches(attente, p, ids) {
  const fiches = { ...(attente.fiches ?? {}) };
  if (ids?.length) fiches[p.lien] = ids; else delete fiches[p.lien];
  return { ...attente, fiches };
}
