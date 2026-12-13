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

// Part d'usage au-delà de laquelle un type de lien l'emporte sans question (ex. 95 % des liens d'un personnage
// vers une culture sont « Culture ») : il est choisi, et reste modifiable dans la liste « À ajouter ».
export const DOMINANT = 0.9;

// Le lien à ajouter quand on choisit une fiche. Type : celui du filtre s'il y en a un ; sinon le seul qui
// mène à ce type de fiche, ou celui qui y mène presque toujours ; sinon vide, à choisir (« aChoisir ») parmi
// « possibles » (vraiment plusieurs types possibles, ou aucun type connu vers ce type de fiche).
export function nouveauLien(types, filtre, cible) {
  const possibles = typesPossibles(types, cible);
  const type = cible.racine ?? cible.type;
  const n = (t) => t.cibles?.find((c) => c.type === type)?.n ?? 0;
  const total = possibles.reduce((s, t) => s + n(t), 0);
  const dominant = total && n(possibles[0]) >= DOMINANT * total ? possibles[0].code : "";
  const relation = filtre || (possibles.length === 1 ? possibles[0].code : dominant);
  return { relation, cible, possibles, aChoisir: !relation };
}

// Zone unique « Liens et classements » : une recherche propose termes de classement et fiches. Les termes
// d'abord ; une fiche qui est la page d'un terme (« classement ») devient ce terme (elle n'est pas proposée
// deux fois). Chaque résultat a une clé unique « cle ».
export function fusionnerResultats(termes, fiches) {
  const vus = new Set();
  const res = [];
  const terme = (t) => {
    if (vus.has(t.ref)) return;
    vus.add(t.ref);
    res.push({ ...t, cle: "terme:" + t.ref, nom: t.terme, quoi: "classement · " + t.axe });
  };
  termes.forEach(terme);
  for (const f of fiches) {
    if (f.classement) terme({ ref: f.classement, axe: f.axe, axe_code: f.classement.split(":")[0],
      terme: f.classement.slice(f.classement.indexOf(":") + 1), page: f.id });
    else res.push({ ...f, cle: f.id, quoi: f.type });
  }
  return res;
}

// Le lien à ajouter d'après la réponse du serveur (/api/objets/{id}/type-lien), qui regarde le sous-type et la
// sorte de la fiche visée (« Naissance de Makhno » → Naissance) : son type s'il l'a trouvé, sinon à choisir
// parmi les types qu'il a vus (ou, s'il n'en a vu aucun, ceux que donne nouveauLien).
export function lienDevine(types, cible, devine) {
  if (!devine?.possibles?.length) return nouveauLien(types, "", cible);
  const possibles = devine.possibles.map((p) => types.find((t) => t.code === p.code) ?? p);
  return { relation: devine.relation, cible, possibles, aChoisir: !devine.relation };
}
