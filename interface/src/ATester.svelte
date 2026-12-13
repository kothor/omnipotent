<script>
  // Rubrique « À tester » de la PR (version d'essai) : chaque étape qui finit par une action
  // (`ouvrir: …`, `cliquer: …`…) a un bouton ▶ qui la fait ; ◀ ▶ avancent d'une étape ; « Tout faire » enchaîne.
  import { petitMarkdown } from "./format.js";
  import { executer } from "./etapes.js";

  let { rubriques } = $props();
  // toutes les étapes, dans l'ordre (les rubriques sans étapes restent en texte)
  let etapes = $derived(rubriques.flatMap((r, i) => (r.etapes ?? []).map((e) => ({ ...e, rubrique: i }))));
  let avecActions = $derived(etapes.some((e) => e.action));
  let courante = $state(-1);       // dernière étape faite (ou en cours)
  let resultats = $state({});      // index → "ok" | message d'erreur
  let enCours = $state(false);
  let arret = false;

  async function faire(i) {
    if (i < 0 || i >= etapes.length) return false;
    courante = i;
    const e = etapes[i];
    if (!e.action) { resultats[i] = "à la main"; return true; }
    resultats[i] = "…";
    try { await executer(e.action); resultats[i] = "ok"; return true; }
    catch (err) { resultats[i] = err.message; return false; }
  }
  async function un(i) { if (enCours) return; enCours = true; try { await faire(i); } finally { enCours = false; } }
  async function tout() {
    if (enCours) return;
    enCours = true; arret = false;
    try {
      for (let i = courante + 1 >= etapes.length ? 0 : courante + 1; i < etapes.length && !arret; i++) {
        if (!(await faire(i))) break;
        await new Promise((r) => setTimeout(r, 1200));  // le temps de regarder
      }
    } finally { enCours = false; }
  }
  const etat = (i) => resultats[i] === "ok" ? "✓" : resultats[i] === "…" ? "…" : resultats[i] === "à la main" ? "✋" : resultats[i] ? "✗" : "";
</script>

<details class="a-tester" open>
  <summary>À tester</summary>
  {#if avecActions}
    <div class="commandes">
      <button onclick={() => un(courante - 1)} disabled={enCours || courante <= 0} title="Refaire l'étape précédente">◀</button>
      <button onclick={() => un(courante + 1)} disabled={enCours || courante >= etapes.length - 1} title="Faire l'étape suivante">▶</button>
      {#if enCours}<button onclick={() => (arret = true)}>■ Arrêter</button>
      {:else}<button class="principal" onclick={tout} title="Faire toutes les étapes, une par une">▶▶ Tout faire</button>{/if}
      <span class="discret">Étape {Math.max(courante + 1, 0)} / {etapes.length}</span>
    </div>
  {/if}
  {#each rubriques as r, k}
    <div class="rubrique">
      {#if rubriques.length > 1}<div class="source">{r.source} :</div>{/if}
      {#if avecActions && r.etapes?.length}
        <ol class="etapes">
          {#each etapes as e, i}
            {#if e.rubrique === k}
              <li class:courante={i === courante}>
                {#if e.action}
                  <button class="faire" onclick={() => un(i)} disabled={enCours} title={`Faire : ${e.action.verbe} ${e.action.argument}`}>▶</button>
                {:else}<span class="faire main" title="À faire à la main">✋</span>{/if}
                <span class="texte">{@html petitMarkdown(e.texte)}</span>
                {#if etat(i) && etat(i) !== "✋"}<span class={"resultat " + (etat(i) === "✗" ? "echec" : "")} title={resultats[i]}>{etat(i)}{etat(i) === "✗" ? " " + resultats[i] : ""}</span>{/if}
              </li>
            {/if}
          {/each}
        </ol>
      {:else}
        {@html petitMarkdown(r.texte)}
      {/if}
    </div>
  {/each}
</details>
