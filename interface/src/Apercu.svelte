<script>
  // Panneau d'aperçu à droite (voir apercu.svelte.js) : la même mise en page que la page, en lecture seule (rien
  // ne se modifie : champs et boutons inactifs, barres d'enregistrement cachées). Ses liens font naviguer l'aperçu.
  import { apercu, intercepter, retourApercu, fermerApercu } from "./apercu.svelte.js";
  import Fiche from "./Fiche.svelte";
  import Liste from "./Liste.svelte";
  import Modele from "./Modele.svelte";
  import Tag from "./Tag.svelte";
  import Valeur from "./Valeur.svelte";
  const cible = $derived(apercu.pile.at(-1));
</script>

{#if cible}
  <aside class="apercu" aria-label="Aperçu">
    <div class="apercu-tete">
      <span class="discret">Aperçu (lecture)</span>
      <span class="espace"></span>
      {#if apercu.pile.length > 1}<button onclick={retourApercu} title="Revenir à l'aperçu précédent">← Retour</button>{/if}
      <button onclick={fermerApercu} title="Fermer l'aperçu">×</button>
    </div>
    <!-- svelte-ignore a11y_click_events_have_key_events, a11y_no_static_element_interactions -->
    <div class="apercu-corps" onclick={intercepter}>
      {#key `${cible.page}|${cible.param}`}
        {#if cible.page === "objet"}<Fiche id={cible.param} apercu={true} />
        {:else if cible.page === "modele"}<Modele type={cible.param} />
        {:else if cible.page === "tag"}<Tag id={cible.param} />
        {:else if cible.page === "valeur"}<Valeur code={cible.param} />
        {:else if cible.page === "type"}<Liste type={cible.param} />{/if}
      {/key}
    </div>
  </aside>
{/if}
