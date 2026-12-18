// « Page aléatoire » selon le mode de la barre de gauche (Kothor, 18/12) : en mode « Fiches », une fiche (tirée par
// le serveur) ; en mode « Modèles », un modèle des branches cochées ; en mode « Tags », un tag (sans choix : les
// tags n'ont plus de hiérarchie).
import { enfantsParParent } from "./types.js";

// Un élément de la liste pris au hasard, null si elle est vide.
export const auHasard = (liste, aleat = Math.random) =>
  (liste.length ? liste[Math.min(liste.length - 1, Math.floor(aleat() * liste.length))] : null);

// Les modèles qu'on peut tirer en mode « Modèles » : les racines cochées et tous leurs sous-modèles, à toute
// profondeur (les modèles cachés jamais). Rien de coché : aucun.
export function modelesDesBranches(types, racinesCochees) {
  const enfants = enfantsParParent(types);
  const codes = [];
  const parcourir = (t) => {
    if (t.cache || codes.includes(t.code)) return;
    codes.push(t.code);
    (enfants[t.code] ?? []).forEach(parcourir);
  };
  types.filter((t) => racinesCochees.includes(t.code)).forEach(parcourir);
  return codes;
}
