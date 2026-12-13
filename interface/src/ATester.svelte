<script>
  // Rubrique « À tester » de la PR (version d'essai). Chaque étape peut contenir plusieurs actions entre
  // accents graves (`ouvrir: …`, `filtrer: …`, `cliquer: …`) : son bouton joue UNE action par clic, dans
  // l'ordre ; « Tout faire » joue toutes les actions de toutes les étapes, une par une.
  import { petitMarkdown } from "./format.js";
  import { executer } from "./etapes.js";

  let { rubriques } = $props();
  let etapes = $derived(rubriques.flatMap((r, k) => (r.etapes ?? []).map((e) => ({ ...e, actions: e.actions ?? [], rubrique: k }))));
  let avecActions = $derived(etapes.some((e) => e.actions.length));
  let faites = $state({});     // étape → nombre d'actions déjà jouées
  let erreurs = $state({});    // étape → message
  let courante = $state(-1);   // étape surlignée
  let enCours = $state(false);
  let arret = false;
  let scriptEnCours = false;   // vrai pendant qu'une action scriptée s'exécute

  // un geste de Kothor ailleurs que dans le cadre (clic, frappe, changement de page) qui n'est pas une action
  // scriptée remet les compteurs à 0 : la suite prévue ne correspond plus à ce qui est affiché
  function remettreAZero() { if (!scriptEnCours && !enCours) { faites = {}; erreurs = {}; courante = -1; } }
  function geste(ev) { if (!ev.target?.closest?.(".a-tester")) remettreAZero(); }
  $effect(() => {
    document.addEventListener("pointerdown", geste, true);
    document.addEventListener("keydown", geste, true);
    window.addEventListener("hashchange", remettreAZero);
    return () => {
      document.removeEventListener("pointerdown", geste, true);
      document.removeEventListener("keydown", geste, true);
      window.removeEventListener("hashchange", remettreAZero);
    };
  });

  const pauseRegard = () => new Promise((r) => setTimeout(r, 1000));

  // joue l'action suivante de l'étape i ; renvoie false en cas d'échec
  async function suivante(i) {
    const e = etapes[i];
    const n = (faites[i] ?? 0) >= e.actions.length ? 0 : (faites[i] ?? 0);  // tout fait : on recommence
    courante = i; erreurs[i] = "";
    scriptEnCours = true;
    try { await executer(e.actions[n]); faites[i] = n + 1; return true; }
    catch (err) { erreurs[i] = err.message; faites[i] = n; return false; }
    finally { await new Promise((r) => setTimeout(r, 50)); scriptEnCours = false; }
  }
  async function cliquerEtape(i) {
    if (enCours) return;
    enCours = true;
    try { await suivante(i); } finally { enCours = false; }
  }
  // « tout faire » d'une étape : ses actions restantes (toutes si elle était finie), une par une
  async function toutFaireEtape(i) {
    if (enCours) return;
    enCours = true; arret = false;
    try {
      if ((faites[i] ?? 0) >= etapes[i].actions.length) faites[i] = 0;
      while ((faites[i] ?? 0) < etapes[i].actions.length && !arret) {
        if (!(await suivante(i))) return;
        if ((faites[i] ?? 0) < etapes[i].actions.length) await pauseRegard();
      }
    } finally { enCours = false; }
  }
  async function toutFaire() {
    if (enCours) return;
    enCours = true; arret = false; faites = {}; erreurs = {};
    try {
      for (let i = 0; i < etapes.length && !arret; i++) {
        courante = i;
        if (!etapes[i].actions.length) { await pauseRegard(); continue; }  // étape à regarder
        for (let k = 0; k < etapes[i].actions.length && !arret; k++) {
          if (!(await suivante(i))) return;
          await pauseRegard();
        }
      }
    } finally { enCours = false; }
  }
</script>

<details class="a-tester" open>
  <summary>À tester</summary>
  {#if avecActions}
    <div class="commandes">
      {#if enCours}<button onclick={() => (arret = true)}>■ Arrêter</button>
      {:else}<button class="principal" onclick={toutFaire} title="Jouer toutes les actions de toutes les étapes, une par une">▶▶ Tout faire</button>{/if}
      <span class="discret">ou le bouton de chaque étape : une action par clic</span>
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
                {#if e.actions.length}
                  {@const n = faites[i] ?? 0}
                  {@const prochaine = e.actions[n >= e.actions.length ? 0 : n]}
                  <button class="faire" onclick={() => cliquerEtape(i)} disabled={enCours}
                          title={`Une action : ${prochaine.verbe} ${prochaine.argument}`}>
                    {n >= e.actions.length ? "↻" : "▶"}{#if e.actions.length > 1}{" "}{n}/{e.actions.length}{/if}
                  </button>
                  {#if e.actions.length > 1}
                    <button class="faire" onclick={() => toutFaireEtape(i)} disabled={enCours}
                            title="Toutes les actions de cette étape, une par une">▶▶</button>
                  {/if}
                {:else}<span class="faire main" title="À regarder ou à faire à la main">✋</span>{/if}
                <span class="texte">{@html petitMarkdown(e.texte)}</span>
                {#if erreurs[i]}<span class="resultat echec">✗ {erreurs[i]}</span>
                {:else if e.actions.length && (faites[i] ?? 0) >= e.actions.length}<span class="resultat">✓</span>{/if}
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
