<script>
  // Barre de gauche en mode « Tags » : les axes de classement (sauf univers) et leurs tags en arbre, avec le
  // nombre de fiches classées. Un clic ouvre la page du tag. En lecture : ils se règlent encore par la CLI.
  import { api } from "./api.js";
  let { actif = null } = $props();
  let tags = $state([]);
  let erreur = $state("");
  let ouverts = $state({});
  api.tags().then((t) => (tags = t)).catch((e) => (erreur = e.message));
  const parent = $derived(Object.fromEntries(tags.map((x) => [x.id, x.parent])));
  // le tag ouvert : ses parents dépliés
  $effect(() => { for (let p = parent[actif]; p; p = parent[p]) ouverts[p] = true; });
  const visible = (t) => { for (let p = t.parent; p; p = parent[p]) if (!ouverts[p]) return false; return true; };
</script>

{#if erreur}<p class="erreur">{erreur}</p>{/if}
{#each tags.filter(visible) as t (t.id)}
  <div class="type" class:sous={t.profondeur > 0} class:modele-fiche={actif === t.id}
       style={t.profondeur > 1 ? `padding-left: ${t.profondeur * 16}px` : undefined}>
    {#if t.enfants}
      <button class="pli" onclick={() => (ouverts[t.id] = !ouverts[t.id])}>{ouverts[t.id] ? "▾" : "▸"}</button>
    {:else}<span class="pli"></span>{/if}
    {#if t.axe}<span class="titre-axe" title="Axe : ses tags sont dessous">{t.libelle}</span>
    {:else}<a href={"#/tag/" + encodeURIComponent(t.id)} class:actif={actif === t.id} title={t.libelle}>{t.libelle}</a>{/if}
    {#if !t.axe && t.fiches}<span class="discret">{t.fiches.toLocaleString("fr")}</span>{/if}
  </div>
{/each}
