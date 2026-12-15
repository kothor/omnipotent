// Modifications en cours, dans tous les onglets d'omnipotent (une fiche en mode Modifier, une nouvelle fiche,
// un modèle pas enregistré) : la mise à jour du code recharge chaque onglet, et ce qui n'est pas enregistré
// serait perdu. Chaque onglet note les siennes dans le navigateur (localStorage, partagé entre onglets) et
// les retire en se fermant ; l'avertissement de la mise à jour les lit toutes.
const CLE = "omnipotent:editions-en-cours";
const ONGLET = Math.random().toString(36).slice(2);
const PERIMEE = 12 * 3600 * 1000;  // un onglet fermé brutalement (plantage) n'a pas pu retirer les siennes

function lire() {
  try { return JSON.parse(localStorage.getItem(CLE)) ?? {}; } catch { return {}; }
}
function ecrire(toutes) {
  if (Object.keys(toutes).length) localStorage.setItem(CLE, JSON.stringify(toutes));
  else localStorage.removeItem(CLE);
}

// Note une modification en cours (« la fiche « Nestor Makhno » est en cours de modification ») ; renvoie de
// quoi la retirer.
export function signalerEdition(texte) {
  const cle = ONGLET + ":" + Math.random().toString(36).slice(2);
  ecrire({ ...lire(), [cle]: { texte, le: Date.now() } });
  return () => { const toutes = lire(); delete toutes[cle]; ecrire(toutes); };
}

// Les modifications en cours dans tous les onglets (textes), les plus anciennes d'abord.
export function editionsEnCours() {
  const maintenant = Date.now();
  return Object.values(lire()).filter((e) => maintenant - e.le < PERIMEE).sort((a, b) => a.le - b.le).map((e) => e.texte);
}

window.addEventListener("pagehide", () => {
  const toutes = lire();
  for (const cle of Object.keys(toutes)) if (cle.startsWith(ONGLET + ":")) delete toutes[cle];
  ecrire(toutes);
});
