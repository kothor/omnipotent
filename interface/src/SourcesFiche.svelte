<script>
  // Les sources d'une fiche (maquette acceptée par Kothor le 22/12) : les citations numérotées dans l'ordre où elles
  // apparaissent (passages du texte, puis propriétés), chacune avec ce qu'elle appuie et la fiabilité de sa source ;
  // puis les citations de toute la fiche (anciennes, sans numéro). Dans le mode Modifier seulement (Kothor, 22/12) :
  // ✎ pour changer une citation, ✕ pour la retirer (un second clic, ↺, la garde), celles à ajouter ; tout est écrit
  // par « Enregistrer ».
  let { f, edition = false, attente = [], onciter, onretirer, onannuler, onchanger } = $props();

  const cle = (c) => (c.sur ? `p:${c.sur}=${c.valeur}:${c.rang}` : `f:${c.rang}`);
  const enAttente = (c, sorte) => attente.find((op) => op.sorte === sorte && op.citation && cle(op.citation) === cle(c));
  let numerotees = $derived(f ? [...f.citations.filter((c) => c.numero), ...(f.citations_proprietes ?? [])]
    .sort((a, b) => a.numero - b.numero) : []);
  let fiche = $derived(f ? f.citations.filter((c) => !c.numero && !["non retenue", "provenance"].includes(c.role)) : []);
  let nonRetenues = $derived(f ? f.citations.filter((c) => c.role === "non retenue") : []);
  let provenance = $derived(f ? f.citations.filter((c) => c.role === "provenance") : []);
  let aAjouter = $derived(attente.filter((op) => op.sorte === "citer"));
</script>

{#snippet source(c)}
  {@const retiree = edition && enAttente(c, "retirer")}
  {#if edition && c.rang != null}
    <span class="outils-citation">
      {#if !retiree}<button type="button" class="lien" title="Changer cette citation" onclick={() => onciter(c)}>✎</button>{/if}
      <button type="button" class="lien" title={retiree ? "Garder cette citation" : "Retirer cette citation (à l'enregistrement)"}
              onclick={() => onretirer(c)}>{retiree ? "↺" : "✕"}</button>
    </span>
  {/if}
  <span class:a-retirer={retiree}>
    {#if c.sur}<span class="discret">{c.sur}{c.valeur ? " = " + c.valeur : ""}{" · "}</span>
    {:else if c.passage}<span class="discret">passage du texte · </span>{/if}
    {#if c.localisation?.startsWith("http")}<a href={c.localisation} target="_blank" rel="noreferrer">{c.source}</a>
    {:else}<a href={"#/objet/" + c.source_id}>{c.source}</a>{/if}
    {#if c.situee?.length}<span class="discret">{" · camp : "}</span>{#each c.situee as a, i}{#if i}{", "}{/if}<a href={"#/objet/" + a.id}>{a.nom}</a>{/each}{:else if c.numero}<span class="discret" title="Liée à aucune fiche (auteurs, liée à…) : elle compte pour un camp à elle seule">{" · non située"}</span>{/if}
    {#if c.fiabilite}<span class="pastille-fiabilite" title="Fiabilité de la source">{c.fiabilite}</span>{/if}
    {#if c.tableau}<span class="discret">{" · "}</span><a class="repere" href={"#/tableau/" + c.tableau + "?" + encodeURIComponent(c.localisation)}
      title="Ouvrir le jeu de données à cette ligne">ligne : {c.localisation}</a>
    {:else if c.localisation && !c.localisation.startsWith("http")}<span class="discret">{" · " + c.localisation}</span>{/if}
    {#if c.role && !["confirme", "non retenue"].includes(c.role)}<span class="badge">{c.role}</span>{/if}
    {#if edition && enAttente(c, "changer")}<span class="discret">{" · "}modifiée (à l'enregistrement)</span>{/if}
  </span>
  {#if c.valeur_citee}<div class="valeur-citee">donne : <strong>{c.valeur_citee}</strong></div>{/if}
  {#if c.extrait}<blockquote class="citation">{c.extrait}</blockquote>{/if}
  {#if c.traduction}<blockquote class="traduction">{c.traduction}</blockquote>{/if}
  {#if c.commentaire}<div class="commentaire">{c.commentaire}</div>{/if}
{/snippet}

{#if numerotees.length || fiche.length || aAjouter.length}
  <h2>Sources {#if numerotees.length}<span class="discret titre-ordre">(dans l'ordre où elles apparaissent)</span>{/if}</h2>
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
  {#if edition && aAjouter.length}
    <ul class="sources citations-a-ajouter">
      {#each aAjouter as op, i (i)}
        <li class="a-ajouter"><span class="outils-citation"><button type="button" class="lien" title="Changer cette citation" onclick={() => onchanger(op)}>✎</button>
          <button type="button" class="lien" title="Ne pas ajouter" onclick={() => onannuler(op)}>✕</button></span>
          <span class="discret">À ajouter · {op.cible}{" · "}</span>{op.source}{#if op.d.identifiant}<span class="discret">{" · " + op.d.identifiant}</span>{/if}</li>
      {/each}
    </ul>
  {/if}
{/if}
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
