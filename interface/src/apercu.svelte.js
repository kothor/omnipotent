// Aperçu latéral (Kothor, 16/12) : dans les pages d'édition (modèle, tag, valeur) et sur une fiche (17/12), un clic sur un lien n'emmène
// nulle part : il ouvre la cible à droite, en lecture, et la page principale se rétrécit. Un clic dans l'aperçu
// fait naviguer l'aperçu (pas de « Retour » : Kothor, 16/12) ; quitter la page principale le ferme.
export const PAGES_APERCU = ["objet", "modele", "tag", "valeur", "type"];  // ce qu'un aperçu sait montrer
export const PAGES_EDITION = ["modele", "tag", "valeur", "objet"];  // pages où les liens ouvrent l'aperçu

export const apercu = $state({ pile: [] });  // [{page, param}] : la dernière est montrée

// « #/tag/terme%3A… » → {page, param} si l'aperçu sait la montrer, sinon null (le lien marche comme avant).
export function lireLien(href) {
  if (!href || !href.startsWith("#/")) return null;
  const [page = "", ...reste] = href.slice(2).split("/");
  const param = decodeURIComponent(reste.join("/"));
  return PAGES_APERCU.includes(page) && param ? { page, param } : null;
}

export function ouvrirApercu(cible) {
  const haut = apercu.pile.at(-1);
  if (haut && haut.page === cible.page && haut.param === cible.param) return;
  apercu.pile = [cible];
}
export const fermerApercu = () => { if (apercu.pile.length) apercu.pile = []; };

// À poser sur un conteneur (clic) : un lien interne vers une page que l'aperçu sait montrer l'y ouvre.
export function intercepter(e) {
  if (e.defaultPrevented || e.button !== 0 || e.ctrlKey || e.metaKey || e.shiftKey) return;
  const a = e.target.closest?.("a[href]");
  // data-naviguer : un lien qui garde son effet d'avant (ex. le badge d'univers d'une fiche, qui choisit l'univers)
  const cible = a && !a.hasAttribute("data-naviguer") ? lireLien(a.getAttribute("href")) : null;
  if (!cible) return;
  e.preventDefault();
  ouvrirApercu(cible);
}
