<script>
  // Barre de gauche en mode « Tags » : tous les tags (sauf univers) à plat, par ordre alphabétique, avec le
  // nombre de fiches classées. Un clic ouvre la page du tag.
  import { api } from "./api.js";
  let { actif = null } = $props();
  let tags = $state([]);
  let erreur = $state("");
  api.tags().then((t) => (tags = t)).catch((e) => (erreur = e.message));
  const a_plat = $derived(tags.filter((t) => !t.axe)
    .sort((x, y) => x.libelle.localeCompare(y.libelle, "fr", { sensitivity: "base" })));
</script>

{#if erreur}<p class="erreur">{erreur}</p>{/if}
{#each a_plat as t (t.id)}
  <div class="type" class:modele-fiche={actif === t.id}>
    <span class="pli"></span>
    <a href={"#/tag/" + encodeURIComponent(t.id)} class:actif={actif === t.id} title={t.libelle}>{t.libelle}</a>
    {#if t.fiches}<span class="discret">{t.fiches.toLocaleString("fr")}</span>{/if}
  </div>
{/each}
