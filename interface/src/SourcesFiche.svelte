<script>
  // Les sources d'une fiche (maquette acceptée par Kothor le 22/12) : les citations numérotées dans l'ordre où elles
  // apparaissent (passages du texte, puis propriétés), chacune avec ce qu'elle appuie, la fiabilité de sa source,
  // ✎ pour la changer et ✕ pour la retirer ; puis les citations de toute la fiche (anciennes, sans numéro).
  import { api } from "./api.js";

  let { f, onchanger, onciter } = $props();
  let aRetirer = $state(null);  // la citation dont on demande « Retirer ? »
  let erreur = $state("");

  const sur = (c) => (c.sur ? `${c.sur}=${c.valeur}` : null);
  const cle = (c) => (c.sur ? `p:${c.sur}=${c.valeur}:${c.rang}` : `f:${c.rang}`);
  let numerotees = $derived(f ? [...f.citations.filter((c) => c.numero), ...(f.citations_proprietes ?? [])]
    .sort((a, b) => a.numero - b.numero) : []);
  let fiche = $derived(f ? f.citations.filter((c) => !c.numero && !["non retenue", "provenance"].includes(c.role)) : []);
  let nonRetenues = $derived(f ? f.citations.filter((c) => c.role === "non retenue") : []);
  let provenance = $derived(f ? f.citations.filter((c) => c.role === "provenance") : []);

  async function retirer(c) {
    erreur = "";
    try {
      await api.changerCitation(f.id, c.rang, { sur: sur(c), retirer: true });
      aRetirer = null;
      onchanger();
    } catch (e) { erreur = e.message; }
  }
</script>

{#snippet source(c)}
  {#if c.rang != null}
    <span class="outils-citation">
      {#if aRetirer === cle(c)}<span class="discret">Retirer ?</span>
        <button type="button" class="lien" onclick={() => retirer(c)}>oui</button>
        <button type="button" class="lien" onclick={() => (aRetirer = null)}>non</button>
      {:else}
        <button type="button" class="lien" title="Changer cette citation" onclick={() => onciter(c)}>✎</button>
        <button type="button" class="lien" title="Retirer cette citation" onclick={() => (aRetirer = cle(c))}>✕</button>
      {/if}
    </span>
  {/if}
  {#if c.sur}<span class="discret">{c.sur}{c.valeur ? " = " + c.valeur : ""}{" · "}</span>
  {:else if c.passage}<span class="discret">passage du texte · </span>{/if}
  {#if c.localisation?.startsWith("http")}<a href={c.localisation} target="_blank" rel="noreferrer">{c.source}</a>
  {:else}<a href={"#/objet/" + c.source_id}>{c.source}</a>{/if}
  {#if c.fiabilite}<span class="pastille-fiabilite" title="Fiabilité de la source">{c.fiabilite}</span>{/if}
  {#if c.tableau}<span class="discret">{" · "}</span><a class="repere" href={"#/tableau/" + c.tableau + "?" + encodeURIComponent(c.localisation)}
    title="Ouvrir le jeu de données à cette ligne">ligne : {c.localisation}</a>
  {:else if c.localisation && !c.localisation.startsWith("http")}<span class="discret">{" · " + c.localisation}</span>{/if}
  {#if c.role && !["confirme", "non retenue"].includes(c.role)}<span class="badge">{c.role}</span>{/if}
  {#if c.valeur_citee}<div class="valeur-citee">donne : <strong>{c.valeur_citee}</strong></div>{/if}
  {#if c.extrait}<blockquote class="citation">{c.extrait}</blockquote>{/if}
  {#if c.traduction}<blockquote class="traduction">{c.traduction}</blockquote>{/if}
  {#if c.commentaire}<div class="commentaire">{c.commentaire}</div>{/if}
{/snippet}

{#if numerotees.length || fiche.length}
  <h2>Sources {#if numerotees.length}<span class="discret titre-ordre">(dans l'ordre où elles apparaissent)</span>{/if}</h2>
  {#if erreur}<p class="erreur">{erreur}</p>{/if}
  {#if numerotees.length}
    <ol class="sources">
      {#each numerotees as c (cle(c))}<li id={"source-" + c.numero} value={c.numero}>{@render source(c)}</li>{/each}
    </ol>
  {/if}
  {#if fiche.length}
    {#if numerotees.length}<h3 class="discret">Sources de toute la fiche</h3>{/if}
    <ul class="sources sources-fiche">
      {#each fiche as c (cle(c))}<li>{@render source(c)}</li>{/each}
    </ul>
  {/if}
{/if}
<button type="button" class="lien citer-fiche" onclick={() => onciter(null)}>+ Citer une source pour toute la fiche</button>
{#if nonRetenues.length}
  <h3 class="discret">Sources non retenues</h3>
  <ul class="sources">
    {#each nonRetenues as c, i (i)}<li>{@render source(c)}</li>{/each}
  </ul>
{/if}
{#if provenance.length}
  <p class="discret provenance">Provenance :
    {#each provenance as c, i}{#if i}{", "}{/if}<a href={"#/objet/" + c.source_id}>{c.source}</a>{#if c.commentaire}{" · " + c.commentaire}{/if}{/each}
  </p>
{/if}
