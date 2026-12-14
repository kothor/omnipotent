// Navigation par l'adresse (#/type/Faction, #/objet/<id>, #/nouveau, #/chercher/<texte>).
function lire() {
  const [, page = "", ...reste] = decodeURIComponent(location.hash.slice(1) || "/").split("/");
  return { page, param: reste.join("/") };
}

export const route = $state(lire());

// Une page peut retenir le départ (changements pas enregistrés) : ``garder(f)`` ; f() dit si l'on peut partir
// (elle demande à la personne). Refusé : l'adresse revient à la précédente, la page reste affichée.
let garde = null;
let precedente = location.hash;
export function garder(f) {
  garde = f;
  return () => { if (garde === f) garde = null; };
}
window.addEventListener("hashchange", () => {
  if (garde && location.hash !== precedente && !garde()) { history.replaceState(null, "", precedente || "#/"); return; }
  precedente = location.hash;
  Object.assign(route, lire());
});

export function aller(page, param = "") {
  location.hash = "/" + page + (param ? "/" + encodeURIComponent(param) : "");
}

// Le modèle (type) de la fiche affichée, que la fiche donne une fois chargée : la barre de gauche déplie
// l'arbre des modèles jusqu'à lui et le surligne. null : pas de fiche ouverte.
export const ficheOuverte = $state({ type: null });
