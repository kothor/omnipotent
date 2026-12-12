<script>
  import { api } from "./api.js";
  import { aller } from "./route.svelte.js";

  let { type } = $props();
  let filtre = $state("");
  let decalage = $state(0);
  let page = $state({ total: 0, objets: [] });
  let erreur = $state("");
  let minuteur;

  async function charger() {
    try { page = await api.lister(type, decalage, filtre); erreur = ""; }
    catch (e) { erreur = e.message; }
  }

  $effect(() => { type; decalage = 0; filtre = ""; charger(); });

  function filtrer() {
    clearTimeout(minuteur);
    minuteur = setTimeout(() => { decalage = 0; charger(); }, 250);
  }
  function pager(d) { decalage = Math.max(0, decalage + d); charger(); }
</script>

<h1>{type} <span class="discret">{page.total} fiches</span></h1>
<div class="outils">
  <input placeholder="Filtrer par nom…" bind:value={filtre} oninput={filtrer} />
  <button onclick={() => aller("nouveau", type)}>+ Nouvelle fiche</button>
</div>
{#if erreur}<p class="erreur">{erreur}</p>{/if}
<table class="liste">
  <thead><tr><th>Nom</th><th>Type</th></tr></thead>
  <tbody>
    {#each page.objets as o (o.id)}
      <tr onclick={() => aller("objet", o.id)}><td><a href={"#/objet/" + o.id}>{o.nom}</a></td><td class="discret">{o.type}</td></tr>
    {/each}
  </tbody>
</table>
{#if page.total > 100}
  <div class="pagination">
    <button disabled={decalage === 0} onclick={() => pager(-100)}>← Précédentes</button>
    <span>{decalage + 1}–{Math.min(decalage + 100, page.total)} sur {page.total}</span>
    <button disabled={decalage + 100 >= page.total} onclick={() => pager(100)}>Suivantes →</button>
  </div>
{/if}
