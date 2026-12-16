<script>
  // Trois blocs Obligatoires / Facultatives / Interdites, comme sur la page d'un modèle, pour la page d'un tag
  // (ses règles avec d'autres tags, les modèles qui le posent) ou d'une valeur (les modèles qui l'utilisent).
  // lignes : [{cle, libelle, href, regle, nature? (« tag », « modèle »), verrouillee? (famille), verrou? (pourquoi la
  // ligne ne peut pas changer de bloc : 🔒, pas de glisser), refuse? ({règle: pourquoi} : blocs où elle ne peut pas
  // aller), enAttente?, colonnes: [texte…]}] ;
  // entetes : noms des colonnes en plus. Avec ``deplacer`` (page modifiable) : glisser une ligne dans un autre bloc
  // appelle deplacer(cle, regle) ; ``retirer`` : bouton × (la règle disparaît, rien n'est écrit avant « Enregistrer »).
  let { titre, aides, lignes = [], entetes = [], vide = "Aucune.", deplacer = null, retirer = null } = $props();
  const TITRES = { obligatoire: "Obligatoires", facultatif: "Facultatives", interdit: "Interdites" };
  const modifiable = $derived(!!deplacer);
  const colonnes = $derived(`minmax(160px, 1fr) repeat(${entetes.length}, minmax(70px, 180px))${modifiable ? " 28px" : ""}`);
  let glisse = $state(null);
  const raison = (l) => l.verrou ?? (l.verrouillee ? `Imposé par la famille ${l.verrouillee} : verrouillé` : "");
  const bloquee = (l) => !!raison(l);
  let survol = $state(null);
</script>

<h2 class="titre-blocs">{titre}</h2>
{#each ["obligatoire", "facultatif", "interdit"] as regle (regle)}
  {@const ici = lignes.filter((l) => l.regle === regle)}
  <section class={"bloc-regle " + regle} class:survol={survol === regle} role="list"
           ondragover={(e) => { if (glisse && glisse.regle !== regle && !bloquee(glisse) && !glisse.refuse?.[regle]) { e.preventDefault(); survol = regle; } }}
           ondragleave={() => { if (survol === regle) survol = null; }}
           ondrop={(e) => { e.preventDefault(); const l = glisse; glisse = null; survol = null;
             if (l && l.regle !== regle && !bloquee(l) && !l.refuse?.[regle]) deplacer(l.cle, regle); }}>
    <h3>{TITRES[regle]} <span class="discret">{aides[regle]}</span></h3>
    {#if glisse && glisse.regle !== regle && (bloquee(glisse) || glisse.refuse?.[regle])}
      <!-- pendant un glisser, le bloc où la ligne ne peut pas aller le dit en clair (Kothor, 16/12) -->
      <p class="refus-bloc">🔒 « {glisse.libelle} » ne peut pas aller ici : {glisse.refuse?.[regle] ?? raison(glisse)}</p>
    {/if}
    {#if ici.length}
      <div class="ligne-objet entete discret" style:grid-template-columns={colonnes}><span>Nom</span>{#each entetes as e (e)}<span>{e}</span>{/each}{#if modifiable}<span></span>{/if}</div>
      {#each ici as l (l.cle)}
        <div class="ligne-objet" class:en-attente={l.enAttente} class:glissee={glisse?.cle === l.cle} role="listitem"
             style:grid-template-columns={colonnes} draggable={modifiable && !bloquee(l)}
             title={raison(l) || (modifiable ? "Glisser vers un autre bloc" + (l.refuse ? " (" + Object.values(l.refuse).join(" ; ") + ")" : "") : "")}
             ondragstart={(e) => { glisse = l; e.dataTransfer.effectAllowed = "move"; }}
             ondragend={() => { glisse = null; survol = null; }}>
          <span class="nom">{#if bloquee(l)}<span class="cadenas" title={raison(l)}>🔒</span>{:else if modifiable}<span class="poignee">⠿</span>{/if}<a href={l.href} draggable="false">{l.libelle}</a>{#if l.nature}<span class={"nature-objet " + l.nature}>{l.nature}</span>{/if}</span>
          {#each l.colonnes ?? [] as c, i (i)}<span class="discret">{c}</span>{/each}
          {#if modifiable}{#if bloquee(l)}<span></span>{:else}<button class="lien retirer-regle" title="Retirer cette règle" onclick={() => retirer(l.cle)}>×</button>{/if}{/if}
          <!-- pourquoi la ligne ne bouge pas (ou pas partout), écrit en clair sous son nom, pas seulement au survol -->
          {#if raison(l)}<span class="raison-ligne">{raison(l)}</span>
          {:else if l.refuse}<span class="raison-ligne">🔒 {Object.entries(l.refuse).map(([r, t]) => `Jamais ${TITRES[r].toLowerCase().replace(/s$/, "")} : ${t}`).join(" ; ")}</span>{/if}
        </div>
      {/each}
    {:else}<p class="discret vide">{modifiable ? "Aucune. Glisser une ligne ici." : vide}</p>{/if}
  </section>
{/each}
