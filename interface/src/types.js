// Rangement des modèles, le même dans la barre de gauche et dans l'écran « Modèles » : d'abord les modèles
// ordinaires (fiches du monde) par nom affiché, puis à part les éléments spéciaux (Calendrier, Ligne temporelle,
// Source : liste « types_speciaux » de la configuration, que l'API donne dans « special ») dans leur ordre. Les
// modèles cachés (« cache » : Type, la fiche de chaque modèle) ne sont montrés nulle part.

const nom = (t) => t.libelle ?? t.code;
const parNom = (a, b) => nom(a).localeCompare(nom(b), "fr");

// {parent ("" pour les racines): [sous-modèles par nom affiché]}
export function enfantsParParent(types) {
  const e = {};
  for (const t of types) (e[t.parent ?? ""] ??= []).push(t);
  for (const k in e) e[k].sort(parNom);
  return e;
}

// Les modèles racines, séparés : { ordinaires, speciaux }, chacun dans l'ordre d'affichage.
export function racines(types) {
  const tous = (enfantsParParent(types)[""] ?? []).filter((t) => !t.cache);
  return {
    ordinaires: tous.filter((t) => t.special == null),
    speciaux: tous.filter((t) => t.special != null).sort((a, b) => a.special - b.special),
  };
}

// Le chemin d'un modèle dans l'arbre, de sa racine jusqu'à lui : ["Événement", "Conquête ou occupation"].
// Sert à la barre de gauche pour déplier l'arbre jusqu'au modèle de la fiche ouverte. Modèle inconnu : [].
export function cheminModele(types, code) {
  const parCode = new Map(types.map((t) => [t.code, t]));
  const chemin = [];
  for (let t = parCode.get(code); t && !chemin.includes(t.code); t = parCode.get(t.parent)) chemin.unshift(t.code);
  return chemin;
}

// Barre de gauche : deux modes (Kothor, 15/12), au lieu d'un écran « Modèles » à part. En mode « Fiches », un
// clic sur un modèle ouvre la liste de ses fiches (#/type/…) ; en mode « Modèles », il ouvre son réglage
// (#/modele/…). Le mode suit l'adresse : ouvrir une fiche ou une liste revient en mode « Fiches ».
export const modeDe = (page) => (["modele", "modeles", "nouveau-modele"].includes(page) ? "modeles"
  : ["tag", "tags", "nouveau-tag"].includes(page) ? "tags"
  : ["valeur", "valeurs", "nouvelle-propriete"].includes(page) ? "valeurs" : "fiches");

// Le bouton « + Nouveau… » de la barre du haut suit le mode (Kothor, 16/12) : [texte, page du formulaire].
export const BOUTON_NOUVEAU = { fiches: ["+ Nouvelle fiche", "nouveau"], modeles: ["+ Nouveau modèle", "nouveau-modele"],
  tags: ["+ Nouveau tag", "nouveau-tag"], valeurs: ["+ Nouvelle propriété", "nouvelle-propriete"] };

export const adresseModele = (code, mode) => (mode === "modeles" ? "#/modele/" : "#/type/") + encodeURIComponent(code);

// Le code d'un modèle donné par l'adresse, qui peut porter le nom affiché (« #/modele/Histoire » : « Événement »).
export function codeModele(types, nomOuCode) {
  if (!nomOuCode) return null;
  if (types.some((t) => t.code === nomOuCode)) return nomOuCode;
  return types.find((t) => t.libelle === nomOuCode)?.code ?? nomOuCode;
}

// Passer d'un mode à l'autre en restant sur le même modèle : la liste des Personnages → le modèle Personnage, et
// inversement ; depuis une fiche, son modèle. Renvoie [page, param] pour aller(), ou null (déjà dans ce mode).
export function basculerMode(route, modeleFiche, vers) {
  if (vers === modeDe(route.page)) return null;
  if (vers === "tags" || vers === "valeurs") return [vers, ""];  // la barre montre les tags ou les valeurs
  if (vers === "modeles") {
    const code = route.page === "type" && route.param ? route.param : modeleFiche;
    return code ? ["modele", code] : ["modeles", ""];
  }
  return route.page === "modele" && route.param ? ["type", route.param] : ["", ""];
}

// Peut-on ranger le modèle `code` sous `cible` ("" : en faire un modèle racine) ? Pas sous lui-même, ni sous un de
// ses sous-modèles, ni là où il est déjà.
export function rangeable(types, code, cible) {
  if (!code || code === cible) return false;
  const parCode = new Map(types.map((t) => [t.code, t]));
  if (!parCode.has(code)) return false;
  const vu = new Set();
  for (let c = cible; c && !vu.has(c); c = parCode.get(c)?.parent) { if (c === code) return false; vu.add(c); }
  return (parCode.get(code).parent ?? "") !== (cible ?? "");
}
