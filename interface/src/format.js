// Mise en forme pour l'affichage (les données gardent leur forme d'origine : AAAA-MM-JJ, heures UTC).
import { dansLeCalendrierActif } from "./calendriers.js";

const MOIS = ["janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août", "septembre",
  "octobre", "novembre", "décembre"];

// La seule fonction qui affiche une date (listes, fiches, chronologies) : à étendre ici, pas ailleurs.
// « 1917-11-07 » → « 7 novembre 1917 » ; « 1917-11 » → « novembre 1917 » ;
// très loin dans le passé : « -2857106000 » → « il y a 2,86 milliards d'années ».
// Un texte qui n'est pas une date grégorienne (déjà mis en forme, par exemple dans le calendrier d'un univers)
// est rendu tel quel. Si un autre calendrier est actif (choix en haut de l'écran), la date y est convertie.
export function dateFr(texte) {
  const converti = dansLeCalendrierActif(texte);
  if (converti !== null) return converti;
  const m = /^(-?\d+)(?:-(\d{2}))?(?:-(\d{2}))?$/.exec(texte ?? "");
  if (!m) return texte ?? "";
  const an = Number(m[1]);
  if (an <= LOINTAIN_PASSE) return `il y a ${duree(new Date().getFullYear() - an)}`;
  if (an >= LOINTAIN_FUTUR) return `an ${grandNombre(an)}`;
  const nombre = (n) => (n >= 10000 ? n.toLocaleString("fr") : String(n));
  // années négatives telles qu'enregistrées (numérotation astronomique, sans « av. J.-C. » : les univers
  // inventés ont leurs propres calendriers)
  const annee = an < 0 ? `-${nombre(-an)}` : nombre(an);
  if (!m[2]) return annee;
  const mois = MOIS[Number(m[2]) - 1];
  if (!m[3]) return `${mois} ${annee}`;
  return `${Number(m[3]) === 1 ? "1er" : Number(m[3])} ${mois} ${annee}`;
}

// Au-delà, une année n'est plus lisible telle quelle : on dit « il y a … » (passé) ou « an 1,2 million » (futur).
const LOINTAIN_PASSE = -10000;
const LOINTAIN_FUTUR = 1000000;

// 3 chiffres significatifs : 2 857 108 026 → 2,86 ; 52 026 → 52 000
function arrondi(n) {
  if (n < 1000) return Math.round(n);
  const pas = 10 ** (Math.floor(Math.log10(n)) - 2);
  return Math.round(n / pas) * pas;
}
// 2 857 108 026 → « 2,86 milliards » ; 65 000 000 → « 65 millions » ; 1 500 000 → « 1,5 million »
function grandNombre(n) {
  for (const [seuil, mot] of [[1e9, "milliard"], [1e6, "million"]]) {
    if (n >= seuil) {
      const x = Number((arrondi(n) / seuil).toPrecision(3));
      return `${x.toLocaleString("fr")} ${mot}${x >= 2 ? "s" : ""}`;
    }
  }
  return arrondi(n).toLocaleString("fr");
}
function duree(ans) {
  const texte = grandNombre(ans);
  return ans >= 1e6 ? `${texte} d'années` : `${texte} ans`;
}

// La seule façon d'écrire une heure : « 22h02 » (Kothor, 21/12), en heure locale.
export function heure(iso) {
  const d = new Date(iso);
  if (!iso || isNaN(d)) return iso ?? "";
  return `${d.getHours()}h${String(d.getMinutes()).padStart(2, "0")}`;
}

// La seule façon d'écrire un moment (modification, copie, essai…) : « 20 déc. 2026 à 22h02 ».
export function horodatage(iso) {
  const d = new Date(iso);
  if (!iso || isNaN(d)) return iso ?? "";
  return d.toLocaleDateString("fr", { day: "numeric", month: "short", year: "numeric" }) + " à " + heure(iso);
}

// La seule façon d'écrire un compte : « 15 407 » (espace fine dès 1 000).
export const nombre = (n) => (n === undefined || n === null ? "" : Number(n).toLocaleString("fr"));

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

// Petit Markdown (rubrique « À tester » venue de GitHub) → HTML sûr : le texte est échappé d'abord,
// puis listes (« - », « 1. »), **gras**, `code` et liens http(s).
// gras, code et liens d'un bout de texte (sans paragraphe), espaces gardés
export function markdownEnLigne(t) {
  const echapper = (x) => x.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;");
  return echapper(t ?? "")
    .replace(/\*\*(.+?)\*\*/g, "<strong>$1</strong>")
    .replace(/`([^`]+)`/g, "<code>$1</code>")
    .replace(/\[([^\]]+)\]\((https?:\/\/[^\s)]+)\)/g, '<a href="$2" target="_blank" rel="noopener">$1</a>');
}

export function petitMarkdown(texte) {
  const enLigne = markdownEnLigne;
  let html = "", liste = null;
  const fermer = () => { if (liste) { html += `</${liste}>`; liste = null; } };
  for (const brute of (texte ?? "").split("\n")) {
    const ligne = brute.trim();
    const m = ligne.match(/^(?:([-*])|(\d+)[.)])\s+(.*)$/);
    if (m) {
      const genre = m[1] ? "ul" : "ol";
      if (liste !== genre) { fermer(); html += `<${genre}>`; liste = genre; }
      html += `<li>${enLigne(m[3])}</li>`;
    } else if (ligne) { fermer(); html += `<p>${enLigne(ligne)}</p>`; }
    else fermer();
  }
  fermer();
  return html;
}

// Jour d'un horodatage UTC, en heure locale, pour regrouper (« Aujourd'hui », « Hier », « 12 décembre 2026 »)
export function jourDe(iso, maintenant = new Date()) {
  const d = new Date(iso);
  if (isNaN(d)) return "";
  const jour = (x) => x.toLocaleDateString("fr-CA");  // AAAA-MM-JJ local, pour comparer
  const hier = new Date(maintenant); hier.setDate(hier.getDate() - 1);
  if (jour(d) === jour(maintenant)) return "Aujourd'hui";
  if (jour(d) === jour(hier)) return "Hier";
  return d.toLocaleDateString("fr", { weekday: "long", day: "numeric", month: "long", year: "numeric" });
}

// Heure locale d'un horodatage UTC : « 14 h 02 »
export const heureDe = (iso) => heure(iso);
