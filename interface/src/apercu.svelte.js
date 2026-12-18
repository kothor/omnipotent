// Aperçu latéral (Kothor, 16/12) : dans les pages d'édition (modèle, tag) et sur une fiche (17/12), un clic sur un lien n'emmène
// nulle part : il ouvre la cible à droite (modifiable comme la page : Kothor, 17/12), et la page principale se
// rétrécit. Un clic dans l'aperçu
// fait naviguer l'aperçu (pas de « Retour » : Kothor, 16/12) ; quitter la page principale le ferme.
export const PAGES_APERCU = ["objet", "modele", "tag", "type"];  // ce qu'un aperçu sait montrer
export const PAGES_EDITION = ["modele", "tag", "objet"];  // pages où les liens ouvrent l'aperçu

export const apercu = $state({ pile: [] });  // [{page, param}] : la dernière est montrée

// « #/tag/terme%3A… » → {page, param} si l'aperçu sait la montrer, sinon null (le lien marche comme avant).
export function lireLien(href) {
  if (!href || !href.startsWith("#/")) return null;
  const [page = "", ...reste] = href.slice(2).split("/");
  const param = decodeURIComponent(reste.join("/"));
  return PAGES_APERCU.includes(page) && param ? { page, param } : null;
}

// Une page de l'aperçu peut retenir le départ (changements pas enregistrés) : ``garderApercu(f)`` ; f() dit si
// l'on peut changer ou fermer l'aperçu (elle demande à la personne).
const gardes = new Set();
export function garderApercu(f) {
  gardes.add(f);
  return () => gardes.delete(f);
}
const peutPartir = () => [...gardes].every((f) => f());

export function ouvrirApercu(cible) {
  const haut = apercu.pile.at(-1);
  if (haut && haut.page === cible.page && haut.param === cible.param) return;
  if (!peutPartir()) return;
  apercu.pile = [cible];
}
// sansDemander : la page principale a déjà demandé (changement de page : la garde de l'adresse vaut pour les deux)
export function fermerApercu(sansDemander = false) {
  if (!apercu.pile.length || (!sansDemander && !peutPartir())) return;
  apercu.pile = [];
}

// « Passer au tag correspondant » / « … au modèle correspondant » (Kothor, 18/12) : dans l'aperçu, l'aperçu montre
// l'autre ; sur la page, la page passe à l'autre (sans ouvrir l'aperçu).
// La page qui bascule garde l'aperçu ouvert (Kothor, 18/12) : changer de page ne le ferme pas cette fois-ci.
// (l'adresse visée est retenue : si la bascule est refusée, la page suivante ferme l'aperçu comme d'habitude)
let garderPour = null;
export function basculerVers(page, param, dansApercu) {
  if (dansApercu) { ouvrirApercu({ page, param }); return; }
  const adresse = "#/" + page + "/" + encodeURIComponent(param);
  garderPour = apercu.pile.length ? adresse : null;
  location.hash = adresse;
}
// La page principale a changé : ferme l'aperçu, sauf à l'arrivée d'une bascule.
export function pageChangee() {
  const garder = garderPour !== null && location.hash === garderPour;
  garderPour = null;
  if (!garder) fermerApercu(true);
}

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
