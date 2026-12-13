// Ajout d'un lien en mode Modifier : le type de lien est facultatif, c'est un simple filtre.
// « types » : types de lien saisissables de la fiche, chacun avec « cibles » = [{type, n}] (types racines des
// fiches vers lesquelles il mène déjà, et combien de fois), comme les donne /api/objets/{id}/types-relation.

// Types de fiches proposés par la recherche quand un type de lien est choisi (« Faction,Lieu ») ;
// "" = aucune restriction (pas de type choisi, ou type encore jamais utilisé).
export function typesCibles(types, filtre) {
  return (types.find((t) => t.code === filtre)?.cibles ?? []).map((c) => c.type).join(",");
}

// Types de lien possibles vers une fiche : ceux qui mènent déjà à des fiches de son type, le plus courant
// d'abord ; à défaut, tous.
export function typesPossibles(types, cible) {
  const type = cible.racine ?? cible.type;
  const n = (t) => t.cibles?.find((c) => c.type === type)?.n ?? 0;
  const vus = types.filter((t) => n(t) > 0).sort((a, b) => n(b) - n(a));
  return vus.length ? vus : types;
}

// Le lien à ajouter quand on choisit une fiche. Type : celui du filtre s'il y en a un ; sinon le seul qui
// mène à ce type de fiche ; sinon vide, à choisir (« aChoisir ») parmi « possibles ».
export function nouveauLien(types, filtre, cible) {
  const possibles = typesPossibles(types, cible);
  const relation = filtre || (possibles.length === 1 ? possibles[0].code : "");
  return { relation, cible, possibles, aChoisir: !relation };
}
