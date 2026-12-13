<script>
  // Images jointes à une fiche (cartes, captures…) : rangées avec les données, elles voyagent avec la
  // synchronisation. Celles que la note affiche déjà (« ![légende](fichier:…) ») ne sont pas répétées ici.
  // En mode Modifier, comme le reste du formulaire : une image ajoutée ou retirée ne l'est qu'à
  // « Enregistrer » (« Annuler » n'ajoute rien). Seules les images sont acceptées.
  let { f, edition = false, form } = $props();
  const FORMATS = ".png,.jpg,.jpeg,.gif,.webp,.bmp,.avif";
  let erreur = $state("");
  let envoi = $state(false);
  let copie = $state("");
  const actuels = $derived(edition ? f.fichiers ?? [] : (f.fichiers ?? []).filter((x) => !x.dans_la_note));
  const ajoutes = $derived(edition ? form?.aJoindre ?? [] : []);
  const retire = (x) => edition && form?.aDetacher?.includes(x.chemin);

  async function ajouter(e) {
    const liste = [...e.target.files];
    e.target.value = "";
    envoi = true; erreur = "";
    for (const fichier of liste) {
      try {
        // l'image est mise de côté (hors des données) ; elle ne sera jointe qu'à « Enregistrer »
        const r = await fetch(`/api/fichiers?nom=${encodeURIComponent(fichier.name)}`, { method: "POST", body: fichier });
        const d = await r.json().catch(() => ({}));
        if (!r.ok) throw new Error(typeof d.detail === "string" ? d.detail : `« ${fichier.name} » n'a pas pu être ajoutée`);
        if (!form.aJoindre.some((x) => x.chemin === d.chemin) && !(f.fichiers ?? []).some((x) => x.chemin === d.chemin))
          form.aJoindre.push(d);
      } catch (err) { erreur = err.message; }
    }
    envoi = false;
  }
  function retirer(x) {
    const i = form.aDetacher.indexOf(x.chemin);
    if (i >= 0) form.aDetacher.splice(i, 1); else form.aDetacher.push(x.chemin);  // second clic : on la garde
  }
  const retirerAjout = (x) => form.aJoindre.splice(form.aJoindre.indexOf(x), 1);
  async function copier(x) {
    const texte = `![${x.legende ?? ""}](fichier:${x.chemin})`;
    try { await navigator.clipboard.writeText(texte); copie = x.chemin; erreur = ""; }
    catch { copie = ""; erreur = `Texte à coller dans la note : ${texte}`; }
  }
</script>

{#if actuels.length || edition}
  <section class="fichiers">
    <h3>Images</h3>
    {#if actuels.length || ajoutes.length}
      <div class="galerie">
        {#each actuels as x (x.chemin)}
          <figure class:retire={retire(x)}>
            <a href={x.url} target="_blank" rel="noopener" title="Ouvrir en grand"><img src={x.url} alt={x.legende ?? ""} loading="lazy" /></a>
            <figcaption>{x.legende ?? ""}
              {#if edition}
                <span class="actions">
                  {#if x.dans_la_note}<span class="discret">(dans la note)</span>{:else}
                    <button type="button" onclick={() => copier(x)} title="Pour l'afficher à un endroit précis de la note">{copie === x.chemin ? "Copié" : "Copier pour la note"}</button>{/if}
                  <button type="button" onclick={() => retirer(x)}>{retire(x) ? "Garder" : "Retirer"}</button>
                </span>
                {#if retire(x)}<span class="discret">retirée à l'enregistrement</span>{/if}
              {/if}
            </figcaption>
          </figure>
        {/each}
        {#each ajoutes as x (x.chemin)}
          <figure class="nouvelle">
            <img src={x.url} alt={x.legende ?? ""} />
            <figcaption>{x.legende ?? ""} <span class="discret">(ajoutée à l'enregistrement)</span>
              <span class="actions"><button type="button" onclick={() => retirerAjout(x)}>Retirer</button></span>
            </figcaption>
          </figure>
        {/each}
      </div>
    {/if}
    {#if edition}
      <label class="ajout">{envoi ? "Envoi…" : "Ajouter une image"}
        <input type="file" multiple accept={FORMATS} onchange={ajouter} disabled={envoi} />
      </label>
      <span class="discret">png, jpg, gif, webp, bmp, avif ; 20 Mo au plus. Jointe à « Enregistrer », elle part avec la synchronisation.</span>
    {/if}
    {#if erreur}<p class="erreur">{erreur}</p>{/if}
  </section>
{/if}

<style>
  .fichiers { margin: 12px 0; }
  .fichiers h3 { font-size: 15px; margin: 0 0 6px; }
  .galerie { display: flex; flex-wrap: wrap; gap: 12px; }
  figure { margin: 0; max-width: 320px; }
  figure img { max-width: 100%; max-height: 240px; border: 1px solid var(--bord); border-radius: 4px; display: block; }
  figure.retire img { opacity: 0.35; }
  figure.nouvelle img { outline: 2px dashed var(--accent, #7c5cbf); }
  figcaption { font-size: 13px; color: var(--discret); margin-top: 3px; }
  .actions { display: inline-flex; gap: 4px; margin-left: 4px; }
  .ajout { display: inline-block; cursor: pointer; text-decoration: underline; margin-right: 8px; }
  .ajout input { display: none; }
  /* images de la note (« ![légende](fichier:…) ») : à la largeur de la page au plus */
  :global(.note img) { max-width: 100%; height: auto; }
</style>
