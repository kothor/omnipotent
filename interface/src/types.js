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
