import { mount, unmount } from "svelte";
// Polices de l'identité visuelle (licence libre OFL), livrées avec l'appli : elles marchent hors ligne.
import "@fontsource-variable/archivo/wdth.css";
import "@fontsource-variable/atkinson-hyperlegible-next/index.css";
import "@fontsource-variable/atkinson-hyperlegible-next/wght-italic.css";
import App from "./App.svelte";
import DejaOuvert from "./DejaOuvert.svelte";
import { prendreLaMain, compterLesAutres } from "./onglets.svelte.js";
import "./style.css";

// Un seul onglet qui marche (onglets.svelte.js) : le premier ouvert ; les suivants disent « déjà ouvert ».
const cible = document.getElementById("app");
let attente = null, relais = false;
const lancer = () => { compterLesAutres(); mount(App, { target: cible }); };
prendreLaMain(() => {  // l'onglet qui marchait s'est fermé : celui-ci prend le relais
  relais = true;
  if (attente) unmount(attente);
  document.title = "omnipotent";
  lancer();
}).then((premier) => {
  if (premier) lancer();
  else if (!relais) attente = mount(DejaOuvert, { target: cible });
});
