<script>
  // Copie du texte d'une source (maquette acceptée par Kothor le 22/12), à gauche du panneau « Citer » : le texte
  // gardé dans l'appli, avec le lien, la date de chargement et la version (Wikipédia). Sélectionner un passage le
  // donne à « onselection » ({ extrait, section }) ; « Recharger » refait la copie (gardée par « Enregistrer »).
  import { horodatage } from "./format.js";

  let { copie, chargement = false, erreur = "", aGarder = false, onrecharger = null, onselection } = $props();

  let terme = $state("");
  let courant = $state(0);
  let texteEl;

  // blocs : titres de section (« ## … ») et paragraphes
  const blocs = $derived.by(() => {
    const r = [];
    let paragraphe = [];
    const finir = () => { const x = paragraphe.join("\n").trim(); if (x) r.push({ texte: x }); paragraphe = []; };
    for (const ligne of (copie?.texte ?? "").split("\n")) {
      const m = ligne.match(/^(#{1,6}) (.+)$/);
      if (m) { finir(); r.push({ titre: m[2].trim(), niveau: m[1].length }); }
      else if (!ligne.trim()) finir();
      else paragraphe.push(ligne);
    }
    finir();
    return r;
  });
  const signes = $derived((copie?.texte ?? "").length);
  const bas = (s) => s.toLocaleLowerCase();
  const trouves = $derived(terme.trim().length < 2 ? [] : blocs.flatMap((b, i) => (bas(b.texte ?? b.titre).includes(bas(terme.trim())) ? [i] : [])));

  function morceaux(t) {
    const x = terme.trim();
    if (x.length < 2) return [{ t }];
    const r = [];
    let i = 0;
    for (;;) {
      const j = bas(t).indexOf(bas(x), i);
      if (j < 0) break;
      if (j > i) r.push({ t: t.slice(i, j) });
      r.push({ t: t.slice(j, j + x.length), m: true });
      i = j + x.length;
    }
    if (i < t.length) r.push({ t: t.slice(i) });
    return r;
  }

  function aller(sens) {
    if (!trouves.length) return;
    courant = (courant + sens + trouves.length) % trouves.length;
    texteEl?.querySelector(`[data-bloc="${trouves[courant]}"]`)?.scrollIntoView({ block: "center" });
  }
  $effect(() => { trouves; courant = 0; });

  function selectionner() {
    const s = window.getSelection();
    const extrait = s?.toString().replace(/\s+/g, " ").trim();
    if (!extrait || !texteEl?.contains(s.anchorNode)) return;
    // la section : le dernier titre avant le début de la sélection
    let el = s.anchorNode.nodeType === 1 ? s.anchorNode : s.anchorNode.parentElement;
    el = el?.closest("[data-bloc]");
    let section = null;
    for (let i = Number(el?.dataset.bloc ?? -1); i >= 0; i--) if (blocs[i].titre) { section = blocs[i].titre; break; }
    onselection({ extrait, section });
  }
</script>

<aside class="panneau-copie" aria-label="Copie de la source">
  <h3>Copie de la source</h3>
  {#if copie}
    <div class="discret tete-copie">
      {#if copie.titre}{copie.titre + " · "}{/if}{#if copie.lien}<a class="lien" href={copie.lien} target="_blank" rel="noopener noreferrer">{copie.lien}</a>{:else if copie.nom}{copie.nom}{/if}<br />
      {#if copie.chargee_le}Chargée le {horodatage(copie.chargee_le)}{:else}Fichier joint{/if}{#if copie.version}{" · version " + copie.version}{/if}{" · " + signes.toLocaleString("fr-FR") + " signes"}
      {#if onrecharger}{" · "}<button type="button" class="lien" onclick={onrecharger} disabled={chargement}>Recharger</button>{/if}
      {#if aGarder}<br /><span class="a-garder">Nouvelle copie : gardée sur la source à « Enregistrer ».</span>{/if}
    </div>
    <input class="chercher-copie" placeholder="Chercher dans le texte…" bind:value={terme}
           onkeydown={(e) => { if (e.key === "Enter") { e.preventDefault(); aller(e.shiftKey ? -1 : 1); } }} />
    {#if terme.trim().length >= 2}
      <div class="discret resultats">{trouves.length} résultat{trouves.length > 1 ? "s" : ""}{#if trouves.length > 1}{" · "}<button type="button" class="lien" onclick={() => aller(-1)}>▲</button> <button type="button" class="lien" onclick={() => aller(1)}>▼</button>{/if}</div>
    {/if}
    <div class="discret consigne">Sélectionner un passage : il remplit « Citation originale », et sa section remplit « Identifiant ».</div>
    <!-- svelte-ignore a11y_no_static_element_interactions -->
    <div class="texte-copie" bind:this={texteEl} onmouseup={selectionner} onkeyup={selectionner}>
      {#each blocs as b, i (i)}
        {#if b.titre}<h4 data-bloc={i}>{#each morceaux(b.titre) as m, k (k)}{#if m.m}<mark>{m.t}</mark>{:else}{m.t}{/if}{/each}</h4>
        {:else}<p data-bloc={i} class:trouve={trouves[courant] === i}>{#each morceaux(b.texte) as m, k (k)}{#if m.m}<mark>{m.t}</mark>{:else}{m.t}{/if}{/each}</p>{/if}
      {/each}
    </div>
  {:else if chargement}
    <p class="discret">Chargement de la page…</p>
  {/if}
  {#if erreur}<p class="erreur">{erreur}</p>{/if}
</aside>
