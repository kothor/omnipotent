<script>
  // Barre de gauche en mode « Propriétés » : chaque propriété (champ des modèles, une par code) avec son type. Un clic
  // ouvre sa page. En lecture : les valeurs partagées et leur réglage viendront ensuite.
  import { api } from "./api.js";
  let { actif = null } = $props();
  let valeurs = $state([]);
  let erreur = $state("");
  api.valeurs().then((v) => (valeurs = v)).catch((e) => (erreur = e.message));
</script>

{#if erreur}<p class="erreur">{erreur}</p>{/if}
{#each valeurs as v (v.code)}
  <div class="type" class:modele-fiche={actif === v.code}>
    <span class="pli"></span>
    <a href={"#/valeur/" + encodeURIComponent(v.code)} class:actif={actif === v.code} title={v.libelle}>{v.libelle}</a>
    <span class="discret type-valeur-barre">{v.type}</span>
  </div>
{/each}
