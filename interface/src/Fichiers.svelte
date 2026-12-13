<script>
  // Fichiers joints à une fiche (images, cartes…) : rangés avec les données, ils voyagent avec la
  // synchronisation. Ceux que la note affiche déjà (« ![légende](fichier:…) ») ne sont pas répétés ici.
  // En mode Modifier : ajouter un fichier, en retirer un, copier le texte à coller dans la note.
  let { f, edition = false, onchange } = $props();
  let erreur = $state("");
  let envoi = $state(false);
  let copie = $state("");
  const visibles = $derived(edition ? f.fichiers ?? [] : (f.fichiers ?? []).filter((x) => !x.dans_la_note));

  async function lire(r) {
    const d = await r.json().catch(() => ({}));
    if (!r.ok) throw new Error(typeof d.detail === "string" ? d.detail : "l'envoi du fichier a échoué");
    return d;
  }
  async function ajouter(e) {
    const liste = [...e.target.files];
    e.target.value = "";
    envoi = true; erreur = "";
    try {
      for (const fichier of liste)
        await lire(await fetch(`/api/objets/${encodeURIComponent(f.id)}/fichiers?nom=${encodeURIComponent(fichier.name)}`,
          { method: "POST", body: fichier }));
      window.dispatchEvent(new Event("omnipotent:change"));
      await onchange?.();
    } catch (err) { erreur = err.message; }
    envoi = false;
  }
  async function retirer(x) {
    erreur = "";
    try {
      await lire(await fetch(`/api/objets/${encodeURIComponent(f.id)}/fichiers/retirer`,
        { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ chemin: x.chemin }) }));
      window.dispatchEvent(new Event("omnipotent:change"));
      await onchange?.();
    } catch (err) { erreur = err.message; }
  }
  async function copier(x) {
    const texte = `![${x.legende ?? ""}](fichier:${x.chemin})`;
    try { await navigator.clipboard.writeText(texte); copie = x.chemin; erreur = ""; }
    catch { copie = ""; erreur = `Texte à coller dans la note : ${texte}`; }
  }
</script>

{#if visibles.length || edition}
  <section class="fichiers">
    <h3>Fichiers joints</h3>
    {#if visibles.length}
      <div class="galerie">
        {#each visibles as x (x.chemin)}
          <figure>
            {#if x.image}
              <a href={x.url} target="_blank" rel="noopener" title="Ouvrir en grand"><img src={x.url} alt={x.legende ?? ""} loading="lazy" /></a>
            {:else}
              <a href={x.url} target="_blank" rel="noopener" class="document">📄 Ouvrir</a>
            {/if}
            <figcaption>{x.legende ?? ""}
              {#if edition}
                <span class="actions">
                  {#if x.dans_la_note}<span class="discret">(dans la note)</span>{:else}
                    <button type="button" onclick={() => copier(x)} title="Pour l'afficher à un endroit précis de la note">{copie === x.chemin ? "Copié" : "Copier pour la note"}</button>{/if}
                  <button type="button" onclick={() => retirer(x)}>Retirer</button>
                </span>
              {/if}
            </figcaption>
          </figure>
        {/each}
      </div>
    {/if}
    {#if edition}
      <label class="ajout">{envoi ? "Envoi…" : "Ajouter une image ou un fichier"}
        <input type="file" multiple onchange={ajouter} disabled={envoi} />
      </label>
      <span class="discret">20 Mo au plus par fichier ; il part avec la prochaine synchronisation.</span>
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
  figcaption { font-size: 13px; color: var(--discret); margin-top: 3px; }
  .actions { display: inline-flex; gap: 4px; margin-left: 4px; }
  .ajout { display: inline-block; cursor: pointer; text-decoration: underline; margin-right: 8px; }
  .ajout input { display: none; }
  .document { display: inline-block; padding: 20px; border: 1px solid var(--bord); border-radius: 4px; }
  /* images de la note (« ![légende](fichier:…) ») : à la largeur de la page au plus */
  :global(.note img) { max-width: 100%; height: auto; }
</style>
