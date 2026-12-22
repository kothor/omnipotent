<script>
  import { nombre } from "./format.js";
  // Barre de gauche en mode « Tags » : tous les tags (sauf univers) à plat, les plus utilisés d'abord, avec leur
  // nombre de fiches. Un clic ouvre la page du tag.
  import { api } from "./api.js";
  import { tagsDeLaBarre } from "./tags.js";
  let { actif = null } = $props();
  let tags = $state([]);
  let erreur = $state("");
  api.tags().then((t) => (tags = tagsDeLaBarre(t))).catch((e) => (erreur = e.message));
</script>

{#if erreur}<p class="erreur">{erreur}</p>{/if}
{#each tags as t (t.id)}
  <div class="type" class:modele-fiche={actif === t.id}>
    <span class="pli"></span>
    <a href={"#/tag/" + encodeURIComponent(t.id)} class:actif={actif === t.id} title={t.libelle}>{t.libelle}</a>
    {#if t.fiches}<span class="discret">{nombre(t.fiches)}</span>{/if}
  </div>
{/each}
