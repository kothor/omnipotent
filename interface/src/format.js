// Mise en forme pour l'affichage (les données gardent leur forme d'origine : AAAA-MM-JJ, heures UTC).
const MOIS = ["janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août", "septembre",
  "octobre", "novembre", "décembre"];

// « 1917-11-07 » → « 7 novembre 1917 » ; « 1917-11 » → « novembre 1917 » ; « -2857106000 » → « -2 857 106 000 »
export function dateFr(texte) {
  const m = /^(-?\d+)(?:-(\d{2}))?(?:-(\d{2}))?$/.exec(texte ?? "");
  if (!m) return texte ?? "";
  const an = Number(m[1]);
  const nombre = (n) => (n >= 10000 ? n.toLocaleString("fr") : String(n));  // 2 857 106 001
  // années négatives telles qu'enregistrées (numérotation astronomique, sans « av. J.-C. » : les univers
  // inventés ont leurs propres calendriers)
  const annee = an < 0 ? `-${nombre(-an)}` : nombre(an);
  if (!m[2]) return annee;
  const mois = MOIS[Number(m[2]) - 1];
  if (!m[3]) return `${mois} ${annee}`;
  return `${Number(m[3]) === 1 ? "1er" : Number(m[3])} ${mois} ${annee}`;
}

// horodatage UTC (« 2026-12-12T18:24:00Z ») → heure locale lisible
export function horodatage(iso) {
  const d = new Date(iso);
  if (isNaN(d)) return iso;
  return d.toLocaleDateString("fr", { day: "numeric", month: "short", year: "numeric" }) + " à "
    + d.toLocaleTimeString("fr", { hour: "2-digit", minute: "2-digit" });
}

// Ce qui a changé entre deux photos d'une fiche (historique) : [{ quoi, avant, apres }]
const NOMS_PARTIES = { noms: "noms", etat_redaction: "état", champs: "champs", classements: "classements",
  note: "note", relations: "liens", citations: "sources", type: "type", supprimee: "corbeille" };
export function differences(avant, apres) {
  const a = avant ? JSON.parse(avant) : {};
  const b = apres ? JSON.parse(apres) : {};
  const res = [];
  for (const cle of new Set([...Object.keys(a), ...Object.keys(b)])) {
    const x = JSON.stringify(a[cle] ?? null), y = JSON.stringify(b[cle] ?? null);
    if (x !== y) res.push({ quoi: NOMS_PARTIES[cle] ?? cle, avant: lisible(a[cle]), apres: lisible(b[cle]) });
  }
  return res;
}
function lisible(v) {
  if (v === undefined || v === null || v === "") return "—";
  if (typeof v === "string") return v;
  if (Array.isArray(v)) return v.map((x) => (typeof x !== "object" ? x : x.champ ? `${x.champ} : ${x.valeur}` : (x.texte ?? JSON.stringify(x)))).join(" ; ") || "—";
  if (typeof v === "object") return Object.entries(v).map(([k, x]) => `${k} : ${Array.isArray(x) ? x.length + " lien(s)" : x}`).join(" ; ");
  return String(v);
}

// « Événement ponctuel » listé sous « Événement » → « Ponctuel »
export function sorte(sousType, type) {
  if (!sousType || sousType === type) return "";
  if (sousType.startsWith(type + " ")) {
    const reste = sousType.slice(type.length + 1);
    return reste.charAt(0).toUpperCase() + reste.slice(1);
  }
  return sousType;
}

// « 14000000 » → « 14 000 000 » ; un texte reste tel quel
export function nombreFr(v) {
  if (v === undefined || v === null) return "";
  return /^-?\d+(\.\d+)?$/.test(v) ? Number(v).toLocaleString("fr") : v;
}
