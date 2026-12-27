<script>
  // L'article d'une fiche en lecture (maquette acceptée par Kothor le 23/12) : l'introduction, puis chaque sujet avec sa
  // certitude à droite du titre et son raisonnement replié sous le texte. Les notes de travail restent repliées.
  let { article, citations = [], certitudes = [], html, onclic } = $props();

  const definition = (nom) => certitudes.find((c) => c.nom === nom)?.definition ?? "";
  // sources différentes citées par un sujet (texte et raisonnement)
  function nombreSources(s) {
    const rangs = new Set([...`${s.texte}\n${s.raisonnement}`.matchAll(/\[\^(\d+)\]/g)].map((m) => Number(m[1])));
    return new Set(citations.filter((c) => rangs.has(c.rang)).map((c) => c.source_id)).size;
  }
</script>

<!-- svelte-ignore a11y_click_events_have_key_events, a11y_no_static_element_interactions -->
<div class="note note-haut article" onclick={onclic}>
  {@html html(article.introduction)}
  {#each article.sujets as s, i (i)}
    {#if s.travail}
      <details class="suite-note"><summary>{s.titre}</summary>{@html html(s.texte)}</details>
    {:else}
      {@const n = nombreSources(s)}
      <section class="sujet">
        {#if s.titre}
          <div class="sujet-tete">
            <h2>{s.titre}</h2>
            {#if s.certitude}<span class="puce certitude" title={definition(s.certitude)}>{s.certitude}</span>{/if}
          </div>
        {/if}
        {@html html(s.texte)}
        {#if s.raisonnement}
          <details class="raisonnement">
            <summary>Raisonnement{#if n}{" · "}{n} source{n > 1 ? "s" : ""}{/if}</summary>
            <div class="raisonnement-texte">{@html html(s.raisonnement)}</div>
          </details>
        {/if}
      </section>
    {/if}
  {/each}
</div>
