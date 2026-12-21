<script>
  // Réglage d'une propriété calculée nouvelle (ou enregistrée, qu'on change), sous sa ligne dans l'écran du modèle (Kothor, 21/12, PR 3) : une
  // recette du menu, ce qu'elle lit (des propriétés du modèle, par leur nom) et, pour Compter et Le plus ancien /
  // récent, des tags qui ne gardent que certaines fiches (l'un ou l'autre). Un aperçu sur deux fiches du modèle se
  // met à jour à chaque changement ; rien n'est écrit avant « Enregistrer ».
  import { api } from "./api.js";
  import { dateFr } from "./format.js";
  import Recherche from "./Recherche.svelte";
  import { RECETTES, SUR_DES_FICHES, AVEC_TAGS, entreesCalcul } from "./modeles.js";

  let { type, liens, reglage = $bindable(), tousTags = [], nomsDeTags = {} } = $props();
  const uid = $props.id();  // deux réglages ouverts (nouveau calcul, calcul changé) : des boutons radio à part

  // les propriétés qu'une recette peut lire : celles du modèle (des fiches seulement pour Compter et Le plus ancien)
  const choix = $derived((liens ?? []).filter((p) => !p.nouvelle && !p.calcul && p.nature !== "classement"
    && (AVEC_TAGS.includes(reglage.recette) ? p.nature === "lien" : ["lien", "champ", "speciale"].includes(p.nature)))
    .map((p) => p.libelle).filter((x, i, t) => x && t.indexOf(x) === i).sort((a, b) => a.localeCompare(b, "fr")));

  function changerRecette(r) {
    const n = r === "ecart" || r === "de-a" ? 2 : 1;
    reglage = { recette: r, entrees: Array.from({ length: n }, (_, i) => reglage.entrees[i] ?? ""), suite: "",
      tags: AVEC_TAGS.includes(r) ? reglage.tags : [] };
  }
  const changer = (i, v) => (reglage = { ...reglage, entrees: reglage.entrees.map((x, j) => (j === i ? v : x)),
    suite: i === 0 ? "" : reglage.suite });

  // « Reprendre » : ce qu'on lit sur la fiche liée (étape suivante), proposé selon la première propriété
  let suites = $state([]);
  $effect(() => {
    const e = ["reprendre", "remonter"].includes(reglage.recette) ? reglage.entrees[0] : "";
    if (!e) { suites = []; return; }
    let fini = false;
    api.suiteCalcul(type, e).then((r) => { if (!fini) suites = r; }).catch(() => (suites = []));
    return () => { fini = true; };
  });

  function chercherTag(texte) {
    const q = texte.toLocaleLowerCase("fr");
    return tousTags.filter((x) => !reglage.tags.includes(x.id) && x.libelle.toLocaleLowerCase("fr").includes(q))
      .sort((a, b) => a.libelle.localeCompare(b.libelle, "fr")).slice(0, 12)
      .map((x) => ({ cle: x.id, nom: x.libelle, quoi: "" }));
  }

  // aperçu sur deux fiches du modèle (rien n'est écrit) ; ``refus`` : pourquoi le calcul ne marche pas encore
  let apercu = $state(null);
  $effect(() => {
    const corps = { recette: reglage.recette, entrees: entreesCalcul(reglage), tags: [...reglage.tags] };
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
  {#snippet liste(i, valeurs = choix)}
    <select value={reglage.entrees[i]} aria-label="Propriété lue" onchange={(e) => changer(i, e.currentTarget.value)}>
      <option value="">choisir…</option>
      {#each valeurs as v (v)}<option value={v}>{v}</option>{/each}
    </select>
  {/snippet}
  <div class="ligne-reglage">
    {#if SUR_DES_FICHES.includes(reglage.recette)}
      {RECETTES[reglage.recette].debut}
      {#each reglage.entrees as _, i (i)}
        {#if i}<span>+</span>{/if}
        <span class="entree">{@render liste(i)}{#if i}<button type="button" class="x" title="Ne plus lire cette propriété"
          onclick={() => (reglage = { ...reglage, entrees: reglage.entrees.filter((_, j) => j !== i) })}>×</button>{/if}</span>
      {/each}
      <button type="button" class="plus" onclick={() => (reglage = { ...reglage, entrees: [...reglage.entrees, ""] })}>+ autre propriété</button>
    {:else if reglage.recette === "reprendre" || reglage.recette === "remonter"}
      {reglage.recette === "reprendre" ? "Reprendre" : "Remonter"} {@render liste(0)}
      {#if suites.length}
        <span class="chemin">›</span>
        <select value={reglage.suite} aria-label="Ce qu'on lit sur la fiche liée"
                onchange={(e) => (reglage = { ...reglage, suite: e.currentTarget.value })}>
          <option value="">rien de plus</option>
          {#each suites as v (v)}<option value={v}>{v}</option>{/each}
        </select>
      {/if}
    {:else}
      {RECETTES[reglage.recette].debut} {@render liste(0)} {RECETTES[reglage.recette].milieu} {@render liste(1)}
    {/if}
  </div>
  {#if AVEC_TAGS.includes(reglage.recette)}
    {#if reglage.entrees.length > 1}<p class="discret">Une fiche présente dans plusieurs ne compte qu'une fois.</p>{/if}
    <div class="ligne-reglage">
      {reglage.recette === "remonter" ? "jusqu'au tag" : "seulement celles qui ont le tag"}
      {#each reglage.tags as id (id)}<span class="tag-filtre">{nomsDeTags[id] ?? id}<button type="button" class="x"
        title="Retirer ce tag" onclick={() => (reglage = { ...reglage, tags: reglage.tags.filter((x) => x !== id) })}>×</button></span>{/each}
      <span class="choix-tag"><Recherche placeholder={reglage.tags.length ? "+ tag" : "+ tag (facultatif)"} source={chercherTag}
        onchoisir={(c) => (reglage = { ...reglage, tags: [...reglage.tags, c.cle] })} /></span>
    </div>
    {#if reglage.recette === "remonter"}<p class="discret">On suit {reglage.suite || reglage.entrees[0] || "la propriété"}
      encore et encore : {reglage.tags.length ? "on s'arrête à la première fiche qui a l'un de ces tags" : "sans tag, jusqu'en haut"}.</p>
    {:else if reglage.tags.length > 1}<p class="discret">Une fiche est gardée si elle a l'un de ces tags.</p>{/if}
  {/if}
  {#if reglage.recette === "reprendre" && reglage.entrees[0]}
    <p class="discret">D'abord la propriété de la fiche ({reglage.entrees[0]}){#if reglage.suite}, puis ce qu'on lit sur
      la fiche liée ({reglage.suite}){/if}.</p>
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
  .reglage-calcul { margin: 6px 0 14px 28px; padding: 14px 18px; border: 1px solid var(--bord); border-radius: 8px;
    max-width: 900px; }
  h4 { margin: 0 0 8px; font-size: 0.8em; letter-spacing: 0.06em; text-transform: uppercase; color: var(--discret); }
  .recettes { display: flex; flex-direction: column; gap: 4px; margin-bottom: 12px; }
  .recette { display: flex; gap: 10px; align-items: baseline; padding: 4px 8px; border-radius: 6px; cursor: pointer; }
  .recette.choisie { outline: 1px solid var(--accent); }
  .recette b { min-width: 180px; }
  .ligne-reglage { display: flex; flex-wrap: wrap; gap: 8px; align-items: center; margin: 6px 0; }
  .entree { display: inline-flex; align-items: center; }
  .x { border: none; background: none; color: var(--discret); cursor: pointer; }
  .plus { border: 1px dashed var(--bord); border-radius: 6px; background: none; color: inherit; padding: 3px 10px;
    cursor: pointer; }
  .chemin { font-size: 1.2em; }
  .apercu-calcul { margin: 10px 0 0; padding-top: 8px; border-top: 1px solid var(--bord); }
  .refus { color: var(--erreur); }
</style>
