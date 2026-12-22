// Appels à l'API locale. Une erreur de l'API (400) arrive avec un message lisible dans « detail ».
async function appel(methode, chemin, corps) {
  const r = await fetch(chemin, {
    method: methode,
    headers: corps ? { "Content-Type": "application/json" } : {},
    body: corps ? JSON.stringify(corps) : undefined,
  });
  const donnees = await r.json().catch(() => ({}));
  if (!r.ok) {
    // 404/405 sans message : l'interface demande une fonction que le serveur lancé ne connaît pas,
    // c'est-à-dire qu'une ancienne version d'omnipotent tourne encore.
    const inconnue = typeof donnees.detail !== "string" || ["Not Found", "Method Not Allowed"].includes(donnees.detail);
    if ((r.status === 404 || r.status === 405) && inconnue)
      throw new Error("omnipotent a été mis à jour mais l'ancienne version tourne encore : cliquer sur « Quitter » en haut à droite, puis relancer omnipotent.");
    const d = donnees.detail;
    throw new Error(typeof d === "string" ? d : JSON.stringify(d ?? r.statusText));
  }
  return donnees;
}

const q = (o) => new URLSearchParams(Object.entries(o).filter(([, v]) => v !== undefined && v !== "")).toString();

export const api = {
  etat: () => appel("GET", "/api/etat"),
  types: (univers) => appel("GET", `/api/types?${q({ univers })}`),
  univers: () => appel("GET", "/api/univers"),
  champs: (type) => appel("GET", `/api/types/${encodeURIComponent(type)}/champs`),
  axes: () => appel("GET", "/api/axes"),
  tags: () => appel("GET", "/api/tags"),
  entrainements: () => appel("GET", "/api/tags/entrainements"),
  speciales: () => appel("GET", "/api/speciales"),
  tag: (id) => appel("GET", `/api/tag?${q({ id })}`),
  enregistrerTag: (id, corps) => appel("POST", `/api/tag/enregistrer?${q({ id })}`, corps),
  calendriers: () => appel("GET", "/api/calendriers"),
  termes: (axe) => appel("GET", `/api/axes/${encodeURIComponent(axe)}/termes`),
  chercherTermes: (texte, axe) => appel("GET", `/api/termes?${q({ q: texte, axe })}`),
  auHasard: (univers, types) => appel("GET", `/api/au-hasard?${q({ univers, types })}`),
  chercher: (texte, type, univers, tags) => appel("GET", `/api/chercher?${q({ q: texte, type, univers, tags })}`),
  lister: (type, decalage, filtre) => appel("GET", `/api/objets?${q({ type, decalage, limite: 100, filtre })}`),
  fiche: (id, tout) => appel("GET", `/api/objets/${encodeURIComponent(id)}?${q({ tout: tout ? "true" : "" })}`),
  derniersChangements: (limite, auteur) => appel("GET", `/api/derniers-changements?${q({ limite, auteur })}`),
  apercus: (ids) => appel("POST", "/api/apercus", { ids }),
  frise: (id) => appel("GET", `/api/objets/${encodeURIComponent(id)}/frise`),
  historique: (id) => appel("GET", `/api/objets/${encodeURIComponent(id)}/historique`),
  typesRelation: (id) => appel("GET", `/api/objets/${encodeURIComponent(id)}/types-relation`),
  tousTypesRelation: () => appel("GET", "/api/types-relation"),
  modele: (type) => appel("GET", `/api/modeles/${encodeURIComponent(type)}`),
  defautsModele: (type, lien) => appel("GET", `/api/modeles/${encodeURIComponent(type)}/defauts?${q({ lien })}`),
  fichesLien: (type, lien, avec) => appel("GET", `/api/modeles/${encodeURIComponent(type)}/fiches?${q({ lien, avec: avec ? "true" : "false" })}`),
  nouveauModele: (nom, parent, famille = null) => appel("POST", "/api/modeles", { nom, parent, famille }),
  creerTag: (corps) => appel("POST", "/api/tag/creer", corps),
  rangerModele: (type, parent) => appel("POST", `/api/modeles/${encodeURIComponent(type)}/parent`, { parent }),
  reglerModele: (type, regles) => appel("POST", `/api/modeles/${encodeURIComponent(type)}/regles`, { regles }),
  enregistrerModele: (type, corps) => appel("POST", `/api/modeles/${encodeURIComponent(type)}/enregistrer`, corps),
  apercuCalcul: (type, corps) => appel("POST", `/api/modeles/${encodeURIComponent(type)}/calcul/apercu`, corps),
  suiteCalcul: (type, entree) => appel("GET", `/api/modeles/${encodeURIComponent(type)}/calcul/suite?${q({ entree })}`),
  refusRevers: (type, corps) => appel("POST", `/api/modeles/${encodeURIComponent(type)}/refus-revers`, corps),
  limiterModele: (type, corps) => appel("POST", `/api/modeles/${encodeURIComponent(type)}/limites`, corps),  // {limites?, minimums?}
  encartModele: (type, lignes) => appel("POST", `/api/modeles/${encodeURIComponent(type)}/encart`, { lignes }),
  creer: (d) => appel("POST", "/api/objets", d),
  // sous-éléments (rôle parent) : l'arbre d'une fiche, niveau par niveau, et son rangement
  sousElements: (id, tri, decalage, toutCompter) => appel("GET", `/api/objets/${encodeURIComponent(id)}/sous-elements?${q({ tri, decalage, tout_compter: toutCompter ? "true" : "" })}`),
  modelesEnfants: (id) => appel("GET", `/api/objets/${encodeURIComponent(id)}/modeles-enfants`),
  modifier: (id, d) => appel("PATCH", `/api/objets/${encodeURIComponent(id)}`, d),
  enregistrer: (id, d) => appel("POST", `/api/objets/${encodeURIComponent(id)}/enregistrer`, d),
  lier: (id, d) => appel("POST", `/api/objets/${encodeURIComponent(id)}/liens`, d),
  delier: (id, d) => appel("POST", `/api/objets/${encodeURIComponent(id)}/liens/retirer`, d),
  chercherSources: (texte) => appel("GET", `/api/sources?${q({ q: texte })}`),
  // une nouvelle source « fichier » : le fichier tel quel (pas de formulaire)
  sourceFichier: async (fichier) => {
    const r = await fetch(`/api/sources/fichier?${q({ nom: fichier.name })}`, { method: "POST", body: fichier });
    const d = await r.json().catch(() => ({}));
    if (!r.ok) throw new Error(typeof d.detail === "string" ? d.detail : "fichier refusé");
    return d;
  },
  // copie du texte d'une source (Kothor 22/12) : lue, chargée depuis la page (sans l'écrire), gardée par « Enregistrer »
  copieSource: (d) => appel("GET", `/api/sources/copie?${q(d)}`),
  lirePage: (adresse) => appel("POST", "/api/sources/copie/lire", { adresse }),
  garderCopie: (d) => appel("POST", "/api/sources/copie", d),
  citables: (id) => appel("GET", `/api/objets/${encodeURIComponent(id)}/citables`),
  citer: (id, d) => appel("POST", `/api/objets/${encodeURIComponent(id)}/citations`, d),
  changerCitation: (id, rang, d) => appel("POST", `/api/objets/${encodeURIComponent(id)}/citations/${rang}`, d),
  colonnes: (type) => appel("GET", `/api/types/${encodeURIComponent(type)}/colonnes`),
  tableau: (d) => appel("POST", "/api/tableau", d),
  ongletsEtats: () => appel("GET", "/api/onglets-etats"),
  vues: (type) => appel("GET", `/api/vues?${q({ type })}`),
  creerVue: (d) => appel("POST", "/api/vues", d),
  modifierVue: (id, d) => appel("PATCH", `/api/vues/${encodeURIComponent(id)}`, d),
  supprimer: (id) => appel("POST", `/api/objets/${encodeURIComponent(id)}/supprimer`),
  restaurer: (id) => appel("POST", `/api/objets/${encodeURIComponent(id)}/restaurer`),
  corbeille: () => appel("GET", "/api/corbeille"),
  synchroniser: () => appel("POST", "/api/synchro"),
  miseAJour: (forcer = false) => appel("POST", "/api/mise-a-jour", { forcer }),
  arreter: () => appel("POST", "/api/arreter"),
  copies: () => appel("GET", "/api/copies"),
  faireCopie: (titre = "") => appel("POST", "/api/copies", { titre }),
  nommerCopie: (nom, titre) => appel("POST", "/api/copies/nommer", { nom, titre }),
  supprimerCopie: (nom) => appel("POST", "/api/copies/supprimer", { nom }),
  restaurerCopie: (nom) => appel("POST", "/api/copies/restaurer", { nom }),
  essaisPrs: () => appel("GET", "/api/essais/prs"),
  lancerEssai: (d) => appel("POST", "/api/essais/lancer", d),
  fermerEssai: () => appel("POST", "/api/essais/fermer"),
  jeuDeDonnees: (chemin, repere, debut) => appel("GET", `/api/tableaux/${chemin}?${q({ repere, debut })}`),
};
