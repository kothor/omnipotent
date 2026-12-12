<script>
  import { untrack } from "svelte";
  import { api } from "./api.js";
  import { aller } from "./route.svelte.js";
  import { dateFr, sorte } from "./format.js";

  let { type } = $props();
  let filtre = $state("");
  let decalage = $state(0);
  let page = $state({ total: 0, objets: [], colonnes: [], sous_types: false });
  let erreur = $state("");
  let minuteur;

  async function charger() {
    try { page = await api.lister(type, decalage, filtre); erreur = ""; }
    catch (e) { erreur = e.message; }
  }

  // Recharger seulement quand le type change. « untrack » : sans lui, l'effet dépendrait aussi du numéro
  // de page lu par charger(), et chaque clic sur « Suivantes » le remettrait aussitôt à zéro.
  $effect(() => {
    type;
    untrack(() => { decalage = 0; filtre = ""; charger(); });
  });

  function filtrer() {
    clearTimeout(minuteur);
    minuteur = setTimeout(() => { decalage = 0; charger(); }, 250);
  }
  function pager(d) { decalage = Math.max(0, decalage + d); charger(); window.scrollTo(0, 0); }
</script>

<h1>{type} <span class="discret">{page.total} fiches</span></h1>
<div class="outils">
  <input placeholder="Filtrer par nom…" bind:value={filtre} oninput={filtrer} />
  <button onclick={() => aller("nouveau", type)}>+ Nouvelle fiche</button>
</div>
{#if erreur}<p class="erreur">{erreur}</p>{/if}
<table class="liste">
  <thead><tr><th>Nom</th>{#if page.sous_types}<th>Sorte</th>{/if}{#each page.colonnes as c}<th class="date">{c}</th>{/each}</tr></thead>
  <tbody>
    {#each page.objets as o (o.id)}
      <tr onclick={() => aller("objet", o.id)}>
        <td><a href={"#/objet/" + o.id}>{o.nom}</a></td>
        {#if page.sous_types}<td class="discret date">{sorte(o.type, type)}</td>{/if}
        {#each page.colonnes as c}<td class="discret date">{dateFr(o.dates[c])}</td>{/each}
      </tr>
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
