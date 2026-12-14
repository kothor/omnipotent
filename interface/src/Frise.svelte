<script>
  // Frise du temps, en bas de l'écran, toujours ouverte : l'histoire de la dernière fiche ouverte (sa lignée,
  // ses durées, ses événements ; calculée par le serveur, voir omnipotent/edition/frise.py). Elle reste
  // affichée sur les autres pages et suit la fiche suivante. Un clic sur un bloc ou un trait ouvre la fiche.
  import { api } from "./api.js";
  import { aller } from "./route.svelte.js";
  import { dateFr } from "./format.js";

  let { id } = $props();
  let f = $state(null);
  let erreur = $state("");

  $effect(() => {
    const ici = id;
    if (!ici) return;
    erreur = "";
    api.frise(ici).then((r) => { if (id === ici) f = r; }).catch((e) => (erreur = e.message));
  });

  const de = $derived(f?.axe?.de ?? 0);
  const etendue = $derived(f?.axe ? Math.max(f.axe.a - f.axe.de, 1e-6) : 1);
  const pos = (a) => ((a - de) / etendue) * 100;
  const larg = (a0, a1) => Math.max(pos(a1) - pos(Math.max(a0, de)), 0.25);

  const voies = (elements) => {
    const n = elements.length ? Math.max(0, ...elements.map((e) => e.voie ?? 0)) + 1 : 0;
    return Array.from({ length: n }, (_, i) => elements.filter((e) => e.voie === i));
  };
  const lignee = $derived(f ? voies(f.blocs) : []);
  const durees = $derived(f ? voies(f.durees) : []);

  // années repères de l'axe : un pas rond (1, 2, 5, 10, 25, 50, 100…) pour une dizaine de graduations
  const graduations = $derived.by(() => {
    if (!f?.axe) return [];
    const brut = etendue / 10;
    const puissance = 10 ** Math.floor(Math.log10(brut));
    const pas = [1, 2, 2.5, 5, 10].map((k) => k * puissance).find((p) => p >= brut) ?? brut;
    const res = [];
    for (let y = Math.ceil(f.axe.de / pas) * pas; y <= f.axe.a; y += pas) res.push(Math.round(y));
    return res;
  });

  const an = (texte) => (texte ? dateFr(/^-?\d+/.exec(texte)?.[0] ?? texte) : "");
  const bornes = (b) => `${an(b.debut)} – ${b.en_cours ? "aujourd'hui" : b.fin ? an(b.fin) : "?"}`;
  const titre = (b) => `${b.nom} (${b.type})\n${dateFr(b.debut)} – ${b.en_cours ? "en cours" : b.fin ? dateFr(b.fin) : "fin inconnue"}`;
</script>

<section class="frise-dock" aria-label="Frise du temps">
  {#if erreur}
    <p class="erreur">Frise : {erreur}</p>
  {:else if f}
    <div class="frise-tete"><b>Frise : {f.nom}</b>
      {#if !f.axe}<span class="discret">aucune date pour cette fiche ni pour ce qui lui est lié</span>{/if}
    </div>
    {#if f.axe}
      <div class="frise-corps">
        <div class="frise-reperes">{#each graduations as y (y)}<div class="frise-repere" style:left={pos(y) + "%"}></div>{/each}</div>
        {#each lignee as voie, i (i)}
          <div class="frise-voie" class:mince={i > 0}>
            <span class="frise-etiquette">{i === 0 ? (f.blocs.length > 1 ? "Lignée" : "Fiche") : ""}</span>
            <div class="frise-piste">
              {#each voie as b (b.id)}
                <button class="frise-bloc" class:alterne={f.blocs.indexOf(b) % 2} class:interlude={b.interlude}
                        class:ouverte={b.ouverte} class:coupe={b.a0 < de} class:sans-fin={b.fin_inconnue}
                        style:left={pos(Math.max(b.a0, de)) + "%"} style:width={larg(b.a0, b.a1) + "%"}
                        title={titre(b)} onclick={() => aller("objet", b.id)}>
                  {b.a0 < de ? "← " : ""}{b.nom}{#if b.voie === 0}<small>{bornes(b)}</small>{/if}
                </button>
              {/each}
            </div>
          </div>
        {/each}
        {#each durees as voie, i (i)}
          <div class="frise-voie mince">
            <span class="frise-etiquette">{i === 0 ? "Durées" : ""}</span>
            <div class="frise-piste">
              {#each voie as d (d.id)}
                <button class="frise-bloc duree" style:left={pos(Math.max(d.a0, de)) + "%"} style:width={larg(d.a0, d.a1) + "%"}
                        title={titre(d)} onclick={() => aller("objet", d.id)}>{d.nom}</button>
              {/each}
            </div>
          </div>
        {/each}
        {#if f.durees_cachees}<div class="frise-voie mince"><span class="frise-etiquette"></span><span class="discret">+ {f.durees_cachees} autres durées</span></div>{/if}
        {#if f.evenements.length}
          <div class="frise-voie mince">
            <span class="frise-etiquette">Événements</span>
            <div class="frise-piste">
              {#each f.evenements as e (e.id)}
                <button class="frise-trait" class:passage={e.passage} style:left={pos(e.a) + "%"}
                        title={`${e.nom} (${e.type})\n${dateFr(e.date)}`} aria-label={e.nom}
                        onclick={() => aller("objet", e.id)}></button>
              {/each}
            </div>
          </div>
        {/if}
        <div class="frise-voie frise-axe">
          <span class="frise-etiquette"></span>
          <div class="frise-piste">{#each graduations as y (y)}<span style:left={pos(y) + "%"}>{an(String(y))}</span>{/each}</div>
        </div>
      </div>
    {/if}
  {/if}
</section>
