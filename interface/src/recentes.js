// Fiches ouvertes récemment (page d'accueil) : gardées dans ce navigateur, la plus récente d'abord, sans doublon.
// Seuls les identifiants sont gardés : nom et modèle sont relus à l'affichage (une fiche renommée suit).
const CLE = "omnipotent:fiches-recentes";
export const MAXIMUM_RECENTES = 30;

export function fichesRecentes() {
  try {
    const l = JSON.parse(localStorage.getItem(CLE) || "[]");
    return Array.isArray(l) ? l.filter((x) => typeof x === "string") : [];
  } catch { return []; }
}

export function noterOuverture(id) {
  const l = [id, ...fichesRecentes().filter((x) => x !== id)].slice(0, MAXIMUM_RECENTES);
  localStorage.setItem(CLE, JSON.stringify(l));
}

export function oublierRecentes() {
  localStorage.removeItem(CLE);
}
