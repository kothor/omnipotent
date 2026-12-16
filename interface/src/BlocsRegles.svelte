<script>
  // Trois blocs Obligatoires / Facultatives / Interdites, comme sur la page d'un modèle, pour la page d'un tag
  // (ses règles avec d'autres tags, les modèles qui le posent) ou d'une valeur (les modèles qui l'utilisent).
  // En lecture pour l'instant : le glisser d'un bloc à l'autre viendra avec les pages modifiables.
  // lignes : [{cle, libelle, href, regle, nature? (« tag », « modèle »), verrouillee?, colonnes: [texte…]}] ; entetes : noms des colonnes en plus.
  let { titre, aides, lignes = [], entetes = [], vide = "Aucune." } = $props();
  const TITRES = { obligatoire: "Obligatoires", facultatif: "Facultatives", interdit: "Interdites" };
  const colonnes = $derived(`minmax(160px, 1fr) repeat(${entetes.length}, minmax(70px, 180px))`);
</script>

<h2 class="titre-blocs">{titre}</h2>
{#each ["obligatoire", "facultatif", "interdit"] as regle (regle)}
  {@const ici = lignes.filter((l) => l.regle === regle)}
  <section class={"bloc-regle " + regle}>
    <h3>{TITRES[regle]} <span class="discret">{aides[regle]}</span></h3>
    {#if ici.length}
      <div class="ligne-objet entete discret" style:grid-template-columns={colonnes}><span>Nom</span>{#each entetes as e (e)}<span>{e}</span>{/each}</div>
      {#each ici as l (l.cle)}
        <div class="ligne-objet" style:grid-template-columns={colonnes}>
          <span class="nom">{#if l.verrouillee}<span class="cadenas" title={`Imposé par la famille ${l.verrouillee} : verrouillé`}>🔒</span>{/if}<a href={l.href}>{l.libelle}</a>{#if l.nature}<span class={"nature-objet " + l.nature}>{l.nature}</span>{/if}</span>
          {#each l.colonnes ?? [] as c, i (i)}<span class="discret">{c}</span>{/each}
        </div>
      {/each}
    {:else}<p class="discret vide">{vide}</p>{/if}
  </section>
{/each}
