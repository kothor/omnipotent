// Exécution des actions écrites en fin d'étape dans la rubrique « À tester » d'une PR
// (version d'essai) : `ouvrir: Nom de fiche`, `liste: Type`, `chercher: texte`, `cliquer: Texte du bouton`,
// `filtrer: Colonne = valeur`, `page: #/adresse`.
import { api } from "./api.js";
import { aller, route } from "./route.svelte.js";

const pause = (ms) => new Promise((r) => setTimeout(r, ms));
const norme = (t) => (t ?? "").replace(/\s+/g, " ").trim().toLocaleLowerCase("fr");

// bouton, lien, onglet… dont le texte est celui demandé (hors du bandeau de l'essai)
export function trouverCliquable(texte, racine = document) {
  const voulu = norme(texte);
  const candidats = [...racine.querySelectorAll("button, a, summary, [role=tab], label, th")]
    .filter((el) => !el.closest(".bandeau-essai") && el.offsetParent !== null);
  return candidats.find((el) => norme(el.textContent) === voulu)
      ?? candidats.find((el) => norme(el.getAttribute("title")) === voulu)
      ?? candidats.find((el) => norme(el.textContent).includes(voulu));
}

async function attendre(trouver, delai = 6000) {
  const fin = Date.now() + delai;
  for (;;) {
    const r = trouver();
    if (r) return r;
    if (Date.now() > fin) return null;
    await pause(150);
  }
}

export async function executer(action) {
  const arg = (action.argument ?? "").trim();
  switch (action.verbe) {
    case "ouvrir": {
      const r = await api.chercher(arg);
      const fiche = r.find((x) => norme(x.nom) === norme(arg)) ?? r[0];
      if (!fiche) throw new Error(`aucune fiche « ${arg} »`);
      aller("objet", fiche.id);
      break;
    }
    case "liste": aller("type", arg); break;
    case "chercher": aller("chercher", arg); break;
    case "page": location.hash = arg.replace(/^#/, ""); break;
    case "cliquer": {
      const el = await attendre(() => trouverCliquable(arg));
      if (!el) throw new Error(`rien à cliquer qui s'appelle « ${arg} »`);
      el.click();
      break;
    }
    case "filtrer": {
      const m = arg.match(/^(.+?)\s*=\s*(.*)$/);
      if (!m) throw new Error("écrire `filtrer: Colonne = valeur`");
      if (route.page !== "type") throw new Error("ouvrir d'abord une liste (`liste: Type`)");
      const detail = { colonne: m[1], valeur: m[2], trouve: false };
      // la liste affichée applique le filtre ; on attend qu'elle soit prête (colonnes chargées)
      const ok = await attendre(() => { window.dispatchEvent(new CustomEvent("omnipotent:filtrer", { detail })); return detail.trouve; }, 4000);
      if (!ok) throw new Error(`pas de colonne « ${m[1]} » dans cette liste`);
      break;
    }
    default: throw new Error(`action inconnue « ${action.verbe} »`);
  }
  await pause(600);  // laisser la page s'afficher
}
