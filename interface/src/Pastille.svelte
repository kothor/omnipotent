<script>
  // Pastille d'un univers, comme dans Notion : un rond de couleur (et un symbole s'il y en a un) ; son nom au
  // survol. La pastille vient du catalogue des univers : « #c0392b » ou « #c0392b ☭ ».
  let { univers, pastille } = $props();
  const morceaux = $derived((pastille ?? "").trim().split(/\s+(.*)/));
</script>

<span class="pastille" class:symbole={morceaux[1]} style:background={morceaux[0] || "var(--bord)"}
      title={univers} aria-label={univers}>{morceaux[1] ?? ""}</span>
