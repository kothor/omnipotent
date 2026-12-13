// Calendrier actif (choisi en haut de l'écran, gardé dans ce navigateur) : toutes les dates affichées y sont
// converties par dateFr (format.js). Les données ne changent pas : elles restent en grégorien.
import { api } from "./api.js";
import { activerCalendrier } from "./calendriers.js";

const CLE = "omnipotent:calendrier";
export const calendrier = $state({ choix: localStorage.getItem(CLE) || "Grégorien", liste: [] });

function appliquer() {
  const c = calendrier.liste.find((x) => x.nom === calendrier.choix);
  if (!c && !/^gr[ée]gorien$/i.test(calendrier.choix)) calendrier.choix = "Grégorien"; // calendrier disparu
  activerCalendrier(calendrier.choix, c?.definition);
}

export async function chargerCalendriers() {
  try { calendrier.liste = await api.calendriers(); } catch { calendrier.liste = []; }
  appliquer();
}

export function choisirCalendrier(nom) {
  calendrier.choix = nom;
  localStorage.setItem(CLE, nom);
  appliquer();
}
