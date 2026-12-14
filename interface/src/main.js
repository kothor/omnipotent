import { mount } from "svelte";
// Polices de l'identité visuelle (licence libre OFL), livrées avec l'appli : elles marchent hors ligne.
import "@fontsource-variable/archivo/wdth.css";
import "@fontsource-variable/atkinson-hyperlegible-next/index.css";
import "@fontsource-variable/atkinson-hyperlegible-next/wght-italic.css";
import App from "./App.svelte";
import "./style.css";

mount(App, { target: document.getElementById("app") });
