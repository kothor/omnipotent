// Univers choisi dans la barre de gauche : filtre les comptes, les listes et la recherche.
// Retenu d'une ouverture à l'autre (dans le navigateur).
const CLE = "omnipotent:univers";
export const univers = $state({ choix: localStorage.getItem(CLE) ?? "" });

export function choisirUnivers(u) {
  univers.choix = u ?? "";
  if (univers.choix) localStorage.setItem(CLE, univers.choix);
  else localStorage.removeItem(CLE);
}
