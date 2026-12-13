<script>
  // Rubrique « À tester » de la PR (version d'essai). Les actions écrites dans les étapes entre accents
  // graves (`ouvrir: …`, `filtrer: …`, `cliquer: …`) sont affichées à leur place comme des liens : un clic
  // sur le lien joue son action. Les étapes à regarder restent du texte.
  import { markdownEnLigne, petitMarkdown } from "./format.js";
  import { executer } from "./etapes.js";

  let { rubriques } = $props();
  let erreur = $state("");      // dernière action qui n'a pas pu se faire
  let derniere = $state("");    // lien de la dernière action jouée (k-i-n)

  async function jouer(ev, action, cle) {
    ev.preventDefault();
    erreur = ""; derniere = cle;
    try { await executer(action); }
    catch (err) { erreur = `${action.verbe} ${action.argument} : ${err.message}`; }
  }
</script>

<details class="a-tester" open>
  <summary>À tester</summary>
  {#each rubriques as r, k}
    <div class="rubrique">
      {#if rubriques.length > 1}<div class="source">{r.source} :</div>{/if}
      {#if r.etapes?.length && r.etapes.every((e) => e.morceaux)}
        <ol class="etapes">
          {#each r.etapes as e, i}
            <li>
              {#each e.morceaux as m}
                {#if m.action !== undefined}
                  {@const a = e.actions[m.action]}
                  {@const cle = `${k}-${i}-${m.action}`}
                  <a href="#/" class="action" class:jouee={derniere === cle} onclick={(ev) => jouer(ev, a, cle)}
                     title={`Cliquer pour ${a.verbe} : ${a.argument}`}>{a.argument}</a>
                {:else}{@html markdownEnLigne(m.texte)}{/if}
              {/each}
            </li>
          {/each}
        </ol>
      {:else}
        {@html petitMarkdown(r.texte)}
      {/if}
    </div>
  {/each}
  {#if erreur}<div class="echec">✗ {erreur}</div>{/if}
</details>
