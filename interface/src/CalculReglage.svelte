<script>
  // Réglage d'une propriété calculée nouvelle (ou enregistrée, qu'on change), sous sa ligne dans l'écran du modèle (Kothor, 21/12, PR 3) : une
  // recette du menu, ce qu'elle lit (des propriétés du modèle, par leur nom) et, pour Compter et Le plus ancien /
  // récent, des tags qui ne gardent que certaines fiches (l'un ou l'autre). Un aperçu sur deux fiches du modèle se
  // met à jour à chaque changement ; rien n'est écrit avant « Enregistrer ».
  import { untrack } from "svelte";
  import { api } from "./api.js";
  import { dateFr } from "./format.js";
  import Recherche from "./Recherche.svelte";
  import { RECETTES, SUR_DES_FICHES, AVEC_TAGS, entreesCalcul } from "./modeles.js";

  let { type, liens, reglage = $bindable(), tousTags = [], nomsDeTags = {} } = $props();
  const uid = $props.id();  // deux réglages ouverts (nouveau calcul, calcul changé) : des boutons radio à part

  // les propriétés qu'une recette peut lire : celles du modèle (des fiches seulement pour Compter et Le plus ancien)
  // (comme le serveur : déclarées, héritées, spéciales, ou que des fiches ont ; Kothor 22/12 : une propriété proposée
  // puis refusée à « Enregistrer »)
  const choix = $derived((liens ?? []).filter((p) => !p.nouvelle && !p.calcul && p.nature !== "classement"
    && (p.propre || p.herite_de || p.speciale_imposee || p.declaree || p.fiches > 0)
    && (AVEC_TAGS.includes(reglage.recette) ? p.nature === "lien" : ["lien", "champ", "speciale"].includes(p.nature)))
    .map((p) => p.libelle).filter((x, i, t) => x && t.indexOf(x) === i).sort((a, b) => a.localeCompare(b, "fr")));

  // une entrée est un chemin (Kothor, 21/12 : « remonter plus, pas que de 1 niveau ») : « Naissance › Géographie ›
  // Élément parent » ; chaque « › » propose les propriétés des fiches où mène le chemin jusque-là
  const SEP = " › ";
  const etapes = (e) => (e ? e.split(SEP) : [""]);
  if (reglage.suite) reglage = { ...reglage, entrees: entreesCalcul(reglage).concat(reglage.entrees.slice(1)), suite: "" };
  // Remonter : un « jusqu'au tag » par entrée (Kothor, 22/12) : ``tags`` = [[tags de l'entrée 1], …]
  const parEntree = (r, tags, n) => (r === "remonter"
    ? Array.from({ length: n }, (_, i) => (Array.isArray(tags[i]) ? [...tags[i]] : i === 0 && tags.length && !Array.isArray(tags[0]) ? [...tags] : []))
    : tags.flat());
  if (reglage.recette === "remonter" && reglage.tags.length !== reglage.entrees.length || reglage.tags.some((t) => Array.isArray(t)) !== (reglage.recette === "remonter"))
    reglage = { ...reglage, tags: parEntree(reglage.recette, reglage.tags, reglage.entrees.length) };

  function changerRecette(r) {
    const n = r === "ecart" || r === "de-a" ? 2 : 1;
    const garder = r === "ecart" || r === "de-a" ? n : Math.max(1, reglage.entrees.length);
    reglage = { recette: r, entrees: Array.from({ length: garder }, (_, i) => reglage.entrees[i] ?? ""), suite: "",
      tags: AVEC_TAGS.includes(r) ? parEntree(r, reglage.tags, garder) : [] };
  }
  const changer = (i, v) => (reglage = { ...reglage, entrees: reglage.entrees.map((x, j) => (j === i ? v : x)) });
  // l'étape k de l'entrée i prend la valeur v (vide : le chemin s'arrête avant)
  const changerEtape = (i, k, v) => changer(i, [...etapes(reglage.entrees[i]).slice(0, k), ...(v ? [v] : [])].join(SEP));

  // ce qu'on peut lire au bout d'un chemin, gardé une fois demandé
  let suites = $state({});
  const prefixes = $derived([...new Set(reglage.entrees.flatMap((e) => {
    const t = etapes(e).filter((x) => x);
    return t.map((_, k) => t.slice(0, k + 1).join(SEP));
  }))]);
  $effect(() => {
    for (const p of prefixes) {
      if (untrack(() => p in suites)) continue;
      suites[p] = [];
      api.suiteCalcul(type, p).then((r) => (suites[p] = r)).catch(() => {});
    }
  });
  const suitesDe = (i, k) => suites[etapes(reglage.entrees[i]).slice(0, k).join(SEP)] ?? [];

  // ``deja`` : les tags déjà choisis à cet endroit (une autre ligne de Remonter peut reprendre le même tag)
  function chercherTag(texte, deja = reglage.tags.flat()) {
    const q = texte.toLocaleLowerCase("fr");
    return tousTags.filter((x) => !deja.includes(x.id) && x.libelle.toLocaleLowerCase("fr").includes(q))
      .sort((a, b) => a.libelle.localeCompare(b.libelle, "fr")).slice(0, 12)
      .map((x) => ({ cle: x.id, nom: x.libelle, quoi: "" }));
  }

  // aperçu sur deux fiches du modèle (rien n'est écrit) ; ``refus`` : pourquoi le calcul ne marche pas encore
  let apercu = $state(null);
  $effect(() => {
    const corps = { recette: reglage.recette, entrees: entreesCalcul(reglage), tags: reglage.tags.map((t) => (Array.isArray(t) ? [...t] : t)) };
    if (!corps.entrees.length || corps.entrees.length < reglage.entrees.length) { apercu = null; return; }
    let fini = false;
    apercu = { chargement: true, exemples: [] };  // l'ancien aperçu ne vaut plus
    const t = setTimeout(async () => {
      try { const r = await api.apercuCalcul(type, corps); if (!fini) apercu = r; } catch { /* rien */ }
    }, 250);
    return () => { fini = true; clearTimeout(t); };
  });
  // une valeur : des dates seules (« De … à … ») bout à bout, sinon le nom suivi de sa date entre parenthèses
  function texteValeur(v) {
    const dates = v.filter((m) => m.date).map((m) => dateFr(m.texte)), autres = v.filter((m) => !m.date).map((m) => m.texte);
    if (!autres.length) return dates.join(" – ");
    return autres.join(" ") + (dates.length ? ` (${dates.join(" – ")})` : "");
  }
</script>

<div class="reglage-calcul">
  <h4>Ce que la propriété calcule</h4>
  <div class="recettes" role="radiogroup">
    {#each Object.entries(RECETTES) as [r, d] (r)}
      <label class="recette" class:choisie={reglage.recette === r}>
        <input type="radio" name={"recette-calcul-" + uid} checked={reglage.recette === r} onchange={() => changerRecette(r)} />
        <b>{d.nom}</b><span class="discret">{d.aide}</span>
      </label>
    {/each}
  </div>
  <h4>Réglage</h4>
  {#snippet liste(i, valeurs, valeur)}
    <select value={valeur} aria-label="Propriété lue" onchange={(e) => changerEtape(i, 0, e.currentTarget.value)}>
      <option value="">choisir…</option>
      {#each valeurs as v (v)}<option value={v}>{v}</option>{/each}
    </select>
  {/snippet}
  <!-- une entrée : sa première propriété, puis « › » autant d'étapes qu'on veut -->
  {#snippet chemin(i)}
    {@const t = etapes(reglage.entrees[i])}
    {@render liste(i, choix, t[0])}
    {#each t.slice(1) as x, k (k)}
      <span class="chemin">›</span>
      <select value={x} aria-label="Ce qu'on lit sur la fiche liée" onchange={(e) => changerEtape(i, k + 1, e.currentTarget.value)}>
        <option value="">rien de plus</option>
        {#each [...new Set([x, ...suitesDe(i, k + 1)])] as v (v)}<option value={v}>{v}</option>{/each}
      </select>
    {/each}
    {#if t[0] && suitesDe(i, t.length).length}
      <span class="chemin">›</span>
      <select value="" aria-label="Lire encore sur la fiche liée" onchange={(e) => changerEtape(i, t.length, e.currentTarget.value)}>
        <option value="">rien de plus</option>
        {#each suitesDe(i, t.length) as v (v)}<option value={v}>{v}</option>{/each}
      </select>
    {/if}
  {/snippet}
  {#snippet plusieurs()}
    {#each reglage.entrees as _, i (i)}
      {#if i}<span>+</span>{/if}
      <span class="entree">{@render chemin(i)}{#if i}{@render retirerEntree(i)}{/if}</span>
    {/each}
    {@render plusEntree()}
  {/snippet}
  {#snippet retirerEntree(i)}<button type="button" class="x" title="Ne plus lire cette propriété"
    onclick={() => (reglage = { ...reglage, entrees: reglage.entrees.filter((_, j) => j !== i),
      tags: reglage.recette === "remonter" ? reglage.tags.filter((_, j) => j !== i) : reglage.tags })}>×</button>{/snippet}
  {#snippet plusEntree()}<button type="button" class="plus" onclick={() => (reglage = { ...reglage, entrees: [...reglage.entrees, ""],
    tags: reglage.recette === "remonter" ? [...reglage.tags, []] : reglage.tags })}>+ autre propriété</button>{/snippet}
  <!-- les tags d'une liste (ids) : pastilles ×, et « + tag » ; ``changer`` reçoit la nouvelle liste -->
  {#snippet tagsDe(liste, changerTags, facultatif)}
    {#each liste as id (id)}<span class="tag-filtre">{nomsDeTags[id] ?? id}<button type="button" class="x"
      title="Retirer ce tag" onclick={() => changerTags(liste.filter((x) => x !== id))}>×</button></span>{/each}
    <span class="choix-tag"><Recherche placeholder={liste.length ? "+ tag" : facultatif} source={(t) => chercherTag(t, liste)}
      onchoisir={(c) => changerTags([...liste, c.cle])} /></span>
  {/snippet}
  {#snippet remonter()}
    {#each reglage.entrees as _, i (i)}
      <div class="entree-remonter">
        <span class="entree">{#if i}<span>+</span>{/if} {@render chemin(i)}</span>
        <span class="jusqu-au-tag"><span class="discret">jusqu'au tag</span>
          {@render tagsDe(reglage.tags[i] ?? [], (l) => (reglage = { ...reglage, tags: reglage.tags.map((t, j) => (j === i ? l : t)) }), "+ tag (sinon tout en haut)")}</span>
        {#if i}{@render retirerEntree(i)}{/if}
      </div>
    {/each}
    {@render plusEntree()}
  {/snippet}
  <div class="ligne-reglage">
    {#if SUR_DES_FICHES.includes(reglage.recette)}
      {RECETTES[reglage.recette].debut} {@render plusieurs()}
    {:else if reglage.recette === "reprendre"}
      Reprendre {@render plusieurs()}
    {:else if reglage.recette === "remonter"}
      <div class="remonter">Remonter {@render remonter()}</div>
    {:else}
      {RECETTES[reglage.recette].debut} {@render chemin(0)} {RECETTES[reglage.recette].milieu} {@render chemin(1)}
    {/if}
  </div>
  {#if AVEC_TAGS.includes(reglage.recette)}
    {#if reglage.entrees.length > 1}<p class="discret">Une fiche présente dans plusieurs ne compte qu'une fois.</p>{/if}
    {#if reglage.recette === "remonter"}
      <p class="discret">Chaque ligne suit sa dernière propriété encore et encore, et s'arrête à la première fiche qui a l'un
        de ses tags (sans tag : tout en haut). Plusieurs lignes : plusieurs résultats (ex. macro-région et planète).</p>
    {:else}
      <div class="ligne-reglage">seulement celles qui ont le tag
        {@render tagsDe(reglage.tags, (l) => (reglage = { ...reglage, tags: l }), "+ tag (facultatif)")}</div>
      {#if reglage.tags.length > 1}<p class="discret">Une fiche est gardée si elle a l'un de ces tags.</p>{/if}
    {/if}
  {/if}
  {#if reglage.recette === "reprendre" && reglage.entrees.some((e) => e.includes(SEP))}
    <p class="discret">« › » : ce qu'on lit sur la fiche mise dans la propriété d'avant.</p>
  {/if}
  {#if apercu}
    <p class="apercu-calcul">
      {#if apercu.chargement}<span class="discret">Aperçu : calcul en cours…</span>
      {:else if apercu.refus}<span class="refus">{apercu.refus}</span>
      {:else if !apercu.exemples.length}<span class="discret">Aperçu : aucune fiche du modèle ne donne de résultat.</span>
      {:else}<span class="discret">Aperçu :</span>
        {#each apercu.exemples as x, k (x.id)}{#if k}{" · "}{/if}<a href={"#/fiche/" + x.id}>{x.nom}</a> → <b>{x.valeurs.map(texteValeur).join(", ")}</b>{/each}
      {/if}
    </p>
  {/if}
</div>

<style>
  .remonter { display: flex; flex-direction: column; gap: 8px; align-items: flex-start; min-width: 0; max-width: 100%; }
  .entree-remonter { max-width: 100%; display: flex; flex-wrap: wrap; gap: 6px 14px; align-items: center; }
  .jusqu-au-tag { display: inline-flex; gap: 6px; align-items: center; flex-wrap: wrap; }
  .reglage-calcul { margin: 6px 0 14px 28px; padding: 14px 18px; border: 1px solid var(--bord); border-radius: 8px;
    max-width: 900px; }
  h4 { margin: 0 0 8px; font-size: 0.8em; letter-spacing: 0.06em; text-transform: uppercase; color: var(--discret); }
  .recettes { display: flex; flex-direction: column; gap: 4px; margin-bottom: 12px; }
  .recette { display: flex; gap: 10px; align-items: baseline; padding: 4px 8px; border-radius: 6px; cursor: pointer; }
  .recette.choisie { outline: 1px solid var(--accent); }
  .recette b { min-width: 180px; }
  .ligne-reglage { display: flex; flex-wrap: wrap; gap: 8px; align-items: center; margin: 6px 0; }
  /* un long chemin passe à la ligne au lieu de sortir du cadre */
  .entree { display: inline-flex; flex-wrap: wrap; row-gap: 6px; align-items: center; max-width: 100%; }
  .x { border: none; background: none; color: var(--discret); cursor: pointer; }
  .plus { border: 1px dashed var(--bord); border-radius: 6px; background: none; color: inherit; padding: 3px 10px;
    cursor: pointer; }
  .chemin { font-size: 1.2em; }
  .apercu-calcul { margin: 10px 0 0; padding-top: 8px; border-top: 1px solid var(--bord); }
  .refus { color: var(--erreur); }
</style>
