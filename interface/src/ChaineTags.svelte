<script>
  // Une chaîne de tags (pages Modèle et Tag, même dessin partout : Kothor, 16/12) : le premier tag, puis ceux qu'il
  // entraîne de proche en proche, collés. Un clic sur un nom ouvre le tag dans l'aperçu à droite. Premier : vert et retirable (×) s'il est posé ici, orange s'il est hérité.
  // Le tag du modèle lui-même (même nom que lui) : rouge, jamais retirable.
  // Suivants : bleus ; leur point vert dit qu'ils sont AUSSI posés ici (ils restent si on retire celui qui les
  // entraîne) ; un clic sur le point le pose ou l'enlève. Les tags qu'un ajout entraînera sont montrés d'avance.
  // lecture (page d'une fiche) : même dessin, sans bouton (le point vert dit seulement « posé ici aussi »)
  let { chaine, origine, envoi = false, lecture = false, titreRetirer = "Retirer", titrePoser = "Le poser aussi ici",
        titreDeposer = "Ne plus le poser ici", onretirer, onbasculer } = $props();
</script>

<li class="chaine">
  {#each chaine as x, i (x.id + ":" + i)}
    {@const attache = i > 0}
    <div class="tag-modele" class:en-attente={x.enAttente} class:apercu={x.apercu}
         class:du-modele={x.modele} class:propre={!x.modele && !attache && x.propre}
         class:herite={!x.modele && !attache && !x.propre && !!x.herite_de}
         class:entraine={!x.modele && (attache || (!x.propre && !x.herite_de))}>
      <span class="nom-tag">
        {#if attache && !x.apercu}
          {#if x.herite_de && !x.propre}<span class="point-tag herite" title="Aussi hérité de {x.herite_de}"></span>
          {:else if lecture}{#if x.propre}<span class="point-tag pose" title="Aussi posé ici"></span>{/if}
          {:else}<button class="point-tag" class:pose={x.propre} disabled={envoi} title={x.propre ? titreDeposer : titrePoser}
                          aria-label={x.propre ? titreDeposer : titrePoser} onclick={() => onbasculer?.(x)}></button>{/if}
        {/if}
        <a class="lien-tag" href={"#/tag/" + encodeURIComponent(x.id)} draggable="false">{x.libelle}</a>
        {#if !attache && x.propre && !lecture}<button class="lien retirer-tag" disabled={envoi} title={titreRetirer} onclick={() => onretirer?.(x)}>×</button>{/if}
      </span>
      <span class="origine-tag">{origine(x, attache)}</span>
    </div>
  {/each}
</li>
