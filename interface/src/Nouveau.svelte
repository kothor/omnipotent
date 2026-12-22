<script>
  import { api } from "./api.js";
  import { aller } from "./route.svelte.js";
  import { signalerEdition } from "./editions.js";

  let { type = "", types = [] } = $props();
  let d = $state({ type: "", nom: "", note: "", etat: "validée", source: "", extrait: "" });
  let erreur = $state("");
  $effect(() => { d.type = type || d.type; });
  // une fiche commencée : notée pour l'avertissement de la mise à jour d'omnipotent
  const commencee = $derived(Boolean(d.nom || d.note || d.source || d.extrait));
  $effect(() => { if (commencee) return signalerEdition("une nouvelle fiche est en cours de création"); });

  async function creer(e) {
    e.preventDefault();
    try {
      const r = await api.creer({
        type: d.type, nom: d.nom, note: d.note || null, etat: d.etat,
        sources: d.source.trim() ? [d.source.trim()] : [], extrait: d.extrait.trim() || null,
      });
      aller("objet", r.id);
    } catch (err) { erreur = err.message; }
  }
</script>

<p class="chemin-objet">Fiches</p>
<h1>Nouvelle fiche</h1>
{#if erreur}<p class="erreur">{erreur}</p>{/if}
<form class="edition" id="form-nouveau" onsubmit={creer}>
  <label>Type
    <select bind:value={d.type} required>
      <option value="">Choisir…</option>
      {#each types as t}<option value={t.code}>{t.libelle ?? t.code}</option>{/each}
    </select>
  </label>
  <label>Nom <input bind:value={d.nom} required /></label>
  <label>État
    <select bind:value={d.etat}><option>brouillon</option><option>à relire</option><option>validée</option></select>
  </label>
  <label>Note (Markdown) <textarea rows="8" bind:value={d.note}></textarea></label>
  <label>Source (URL ou fiche, facultatif) <input bind:value={d.source} placeholder="https://…" /></label>
  <label>Extrait <input bind:value={d.extrait} /></label>
  <p class="discret">Les champs, classements et liens s'ajoutent ensuite, depuis la fiche.</p>
</form>
<!-- même barre du bas que la modification d'une fiche, d'un modèle ou d'un tag (audit 21/12) : hors du
     formulaire, comme sur la fiche, pour rester collée tout en bas sans décalage (Kothor, 22/12) -->
<div class="barre-edition">
  <span class="discret">{d.type && d.nom.trim() ? "Prête à créer" : "Choisir le type et le nom"}</span>
  <button type="submit" form="form-nouveau" class="principal">Créer</button>
  <button type="button" onclick={() => history.back()}>Annuler</button>
</div>
