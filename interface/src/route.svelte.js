// Navigation par l'adresse (#/type/Faction, #/objet/<id>, #/nouveau, #/chercher/<texte>).
function lire() {
  const [, page = "", ...reste] = decodeURIComponent(location.hash.slice(1) || "/").split("/");
  return { page, param: reste.join("/") };
}

export const route = $state(lire());

// Une page peut retenir le départ (changements pas enregistrés) : ``garder(f)`` ; f() dit si l'on peut partir
// (elle demande à la personne). Refusé : l'adresse revient à la précédente, la page reste affichée.
// Plusieurs gardes à la fois : la page et l'aperçu à droite (Kothor, 17/12) ; il faut l'accord de chacune.
const gardes = new Set();
let precedente = location.hash;
export function garder(f) {
  gardes.add(f);
  return () => gardes.delete(f);
}
window.addEventListener("hashchange", () => {
  if (location.hash !== precedente && ![...gardes].every((f) => f())) { history.replaceState(null, "", precedente || "#/"); return; }
  precedente = location.hash;
  Object.assign(route, lire());
});

export function aller(page, param = "") {
  location.hash = "/" + page + (param ? "/" + encodeURIComponent(param) : "");
}

// Le modèle (type) de la fiche affichée, que la fiche donne une fois chargée : la barre de gauche déplie
// l'arbre des modèles jusqu'à lui et le surligne. null : pas de fiche ouverte.
export const ficheOuverte = $state({ type: null });
