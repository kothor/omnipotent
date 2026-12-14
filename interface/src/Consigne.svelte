<script>
  // Ce que la PR dit en tête : à fusionner sans tester, ou à tester avant de fusionner.
  let { valeur } = $props();
</script>

{#if valeur === "sans tester"}
  <span class="badge consigne-sans" title="La PR dit qu'on peut la fusionner sans l'essayer">à fusionner sans tester</span>
{:else if valeur === "tester avant"}
  <span class="badge consigne-avant" title="La PR demande de l'essayer avant de la fusionner">à tester avant de fusionner</span>
{:else}
  <span class="badge consigne-aucune" title="La PR ne dit pas s'il faut l'essayer">consigne de test absente</span>
{/if}
