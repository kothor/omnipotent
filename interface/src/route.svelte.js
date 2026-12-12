// Navigation par l'adresse (#/type/Faction, #/objet/<id>, #/nouveau, #/chercher/<texte>).
function lire() {
  const [, page = "", ...reste] = decodeURIComponent(location.hash.slice(1) || "/").split("/");
  return { page, param: reste.join("/") };
}

export const route = $state(lire());
window.addEventListener("hashchange", () => Object.assign(route, lire()));

export function aller(page, param = "") {
  location.hash = "/" + page + (param ? "/" + encodeURIComponent(param) : "");
}
