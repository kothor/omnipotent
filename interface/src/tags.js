// Les tags de la barre de gauche (mode « Tags ») : à plat, sans les axes, les plus utilisés d'abord, puis par
// ordre alphabétique (Kothor, 17/12 : la hiérarchie des tags n'existe plus).
export function tagsDeLaBarre(tags) {
  return tags.filter((t) => !t.axe)
    .sort((a, b) => (b.fiches || 0) - (a.fiches || 0) || a.libelle.localeCompare(b.libelle, "fr", { sensitivity: "base" }));
}
