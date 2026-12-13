// Page « Modèle d'un type » : quelles lignes montrer, dans quel ordre.
export const CHOIX = ["obligatoire", "facultatif", "interdit"];

const simple = (t) => (t ?? "").normalize("NFD").replace(/[̀-ͯ]/g, "").toLowerCase();

// Un lien jamais utilisé par les fiches du type, et qui n'est pas permis exprès (interdit, ou facultatif
// seulement par défaut), est caché tant que « tout » n'est pas coché : il y a ~150 liens possibles par type.
export function utile(l, changements = {}) {
  return l.defauts > 0 || l.fiches > 0 || l.lien in changements || l.regle === "obligatoire"
    || (l.propre && l.propre !== "interdit");
}

export function lignesVisibles(liens, { filtre = "", tout = false, changements = {} } = {}) {
  const f = simple(filtre.trim());
  const trouves = liens.filter((l) => !f || simple(l.libelle).includes(f) || simple(l.code).includes(f));
  const lignes = trouves.filter((l) => tout || f || utile(l, changements));
  // les règles non respectées d'abord, puis les liens utilisés (les plus courants en tête), puis le reste
  lignes.sort((a, b) => (b.defauts > 0) - (a.defauts > 0) || b.fiches - a.fiches
    || a.libelle.localeCompare(b.libelle, "fr"));
  return { lignes, caches: trouves.length - lignes.length };
}

// Colonne « Vers » : vers quelles fiches va un lien. Une cible : {type, sorte?}.
export const texteCible = (v) => v.type + (v.sorte ? ` (${v.sorte})` : "");
const meme = (a, b) => a.type === b.type && (a.sorte ?? "") === (b.sorte ?? "");
export function ajouterCible(liste, v) {
  const x = v.sorte ? { type: v.type, sorte: v.sorte } : { type: v.type };
  return liste.some((y) => meme(y, x)) ? liste : [...liste, x];
}
export const retirerCible = (liste, v) => liste.filter((y) => !meme(y, v));
