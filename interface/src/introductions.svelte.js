// Les introductions sous les noms, dans les listes et les résultats de recherche : montrées ou cachées par un bouton
// (Kothor, 27/12). Un seul choix pour tous ces écrans, gardé d'une fois sur l'autre.
const MEMOIRE = "omnipotent:introductions";

export const introductions = $state({ montrees: localStorage.getItem(MEMOIRE) !== "cachees" });

export function basculerIntroductions() {
  introductions.montrees = !introductions.montrees;
  localStorage.setItem(MEMOIRE, introductions.montrees ? "montrees" : "cachees");
}
