<script>
  // L'article d'une fiche en mode Modifier (maquette acceptée par Kothor le 23/12) : l'introduction, puis les sujets,
  // repliés ; ajouter, déplacer, retirer, écrire. Rien n'est écrit avant « Enregistrer ».
  let { article = $bindable(), certitudes = [], onselection } = $props();

  let ouverts = $state([]);  // les sujets ouverts (objets de ``article.sujets``)
  let nouveau = $state(null);  // le sujet ajouté : un seul à la fois, jusqu'à « Enregistrer » ou « Supprimer le sujet »
  const enCours = $derived(article.sujets.includes(nouveau));
  const lignes = (texte, min) => Math.min(40, Math.max(min, Math.ceil((texte ?? "").length / 85) + (texte ?? "").split("\n").length));
  const definition = (nom) => certitudes.find((c) => c.nom === nom)?.definition ?? "";
  function basculer(s) {
    ouverts = ouverts.includes(s) ? ouverts.filter((x) => x !== s) : [...ouverts, s];
  }
  function deplacer(i, pas) {
    const [s] = article.sujets.splice(i, 1);
    article.sujets.splice(i + pas, 0, s);
  }
  function retirer(i) {
    const [s] = article.sujets.splice(i, 1);
    ouverts = ouverts.filter((x) => x !== s);
  }
  // le nouveau sujet s'ouvre sous le bouton, en tête ; le texte sans titre d'une ancienne note reste le premier
  function ajouter() {
    const i = article.sujets.length && !article.sujets[0].titre.trim() ? 1 : 0;
    article.sujets.splice(i, 0, { titre: "", certitude: null, texte: "", raisonnement: "" });
    nouveau = article.sujets[i];
    ouverts = [...ouverts, nouveau];
  }
</script>

<label>Introduction : une phrase, affichée dans les listes
  <textarea rows={lignes(article.introduction, 2)} value={article.introduction}
    oninput={(e) => (article.introduction = e.currentTarget.value.replace(/\s*\n\s*/g, " "))}
    onselect={onselection} onmouseup={onselection} onkeyup={onselection}></textarea></label>
<fieldset class="sujets-saisie"><legend>Article</legend>
  <div><button type="button" onclick={ajouter} disabled={enCours}
    title={enCours ? "Un seul nouveau sujet à la fois : enregistrer la fiche, ou supprimer ce sujet" : null}>+ Ajouter un sujet</button></div>
  {#each article.sujets as s, i (s)}
    {@const ouvert = ouverts.includes(s)}
    <div class="sujet-saisie">
      <div class="sujet-ligne">
        <span class="sujet-nom"><strong>{s.titre || "(sans titre)"}</strong>
          {#if s.certitude}<span class="puce certitude">{s.certitude}</span>{/if}</span>
        <span class="boutons">
          <button type="button" title="Monter" disabled={i === 0} onclick={() => deplacer(i, -1)}>↑</button>
          <button type="button" title="Descendre" disabled={i === article.sujets.length - 1} onclick={() => deplacer(i, 1)}>↓</button>
          <button type="button" aria-expanded={ouvert} onclick={() => basculer(s)}>{ouvert ? "Replier" : "Ouvrir"}</button>
        </span>
      </div>
      {#if ouvert}
        <div class="sujet-duo">
          <label>Titre <input bind:value={s.titre} /></label>
          <label>Certitude
            <select value={s.certitude ?? ""} onchange={(e) => (s.certitude = e.currentTarget.value || null)}>
              <option value="">aucune</option>
              {#each certitudes as c (c.nom)}<option>{c.nom}</option>{/each}
              {#if s.certitude && !certitudes.some((c) => c.nom === s.certitude)}<option>{s.certitude}</option>{/if}
            </select></label>
        </div>
        {#if s.certitude && definition(s.certitude)}<p class="discret">{s.certitude} : {definition(s.certitude)}</p>{/if}
        <label>Texte <textarea rows={lignes(s.texte, 3)} bind:value={s.texte}
          onselect={onselection} onmouseup={onselection} onkeyup={onselection}></textarea></label>
        <label>Raisonnement (ce qui le montre, ce qui va contre) <textarea rows={lignes(s.raisonnement, 3)} bind:value={s.raisonnement}
          onselect={onselection} onmouseup={onselection} onkeyup={onselection}></textarea></label>
        <div class="boutons"><button type="button" onclick={() => retirer(i)}>Supprimer le sujet</button></div>
      {/if}
    </div>
  {/each}
</fieldset>
