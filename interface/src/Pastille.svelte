<script>
  // Pastille d'un univers, comme dans Notion : l'icône de sa page (un émoji : 🟣) ou un rond de couleur
  // (« #9b59b6 », avec un symbole éventuel : « #9b59b6 ⇄ ») ; son nom au survol. Elle vient du catalogue.
  let { univers, pastille } = $props();
  const texte = $derived((pastille ?? "").trim());
  const couleur = $derived(/^(#[0-9a-fA-F]{3,8}|[a-zA-Z]+)(\s|$)/.test(texte));
  const morceaux = $derived(texte.split(/\s+(.*)/));
</script>

{#if couleur}
  <span class="pastille" class:symbole={morceaux[1]} style:background={morceaux[0]} title={univers}
        aria-label={univers}>{morceaux[1] ?? ""}</span>
{:else if texte}
  <span class="pastille emoji" title={univers} aria-label={univers}>{texte}</span>
{:else}
  <span class="pastille vide" title={univers} aria-label={univers}></span>
{/if}
