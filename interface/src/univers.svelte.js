// Le sélecteur d'univers de la barre de gauche est retiré pour l'instant (choix de Kothor, 13/12) : on filtre
// par les filtres de colonnes (« Univers » a : …, héritage des lignes temporelles compris). L'état reste vide,
// et un ancien choix mémorisé dans le navigateur est oublié, pour ne pas filtrer sans qu'on le voie.
localStorage.removeItem("omnipotent:univers");
export const univers = $state({ choix: "" });

export function choisirUnivers(_u) {
  univers.choix = "";
}
