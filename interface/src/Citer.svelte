<script>
  // Panneau « Citer », à droite de la fiche (maquette acceptée par Kothor le 22/12) : appuyer une propriété, un
  // passage du texte ou toute la fiche sur une source (cherchée parmi les sources, ou nouvelle : une adresse collée ou
  // un fichier joint). Avec « citation » : changer une citation existante (sa source ne change pas).
  import { api } from "./api.js";
  import Recherche from "./Recherche.svelte";

  let { id, cible, citation = null, onfermer, onfait } = $props();
  // cible : { libelle, sur?, passage? } ; sur = nom de la propriété (sa valeur se choisit si elle en a plusieurs)
  const SENS = ["confirme", "contredit", "nuance"];

  let source = $state(citation ? { id: citation.source_id, nom: citation.source, fiabilite: citation.fiabilite } : null);
  let fichier = $state(null);  // nouvelle source : un fichier, joint seulement au moment de « Citer »
  let identifiant = $state(citation?.localisation?.startsWith("http") ? "" : citation?.localisation ?? "");
  let extrait = $state(citation?.extrait ?? "");
  let traduction = $state(citation?.traduction ?? "");
  let commentaire = $state(citation?.commentaire ?? "");
  let sens = $state(citation?.role && SENS.includes(citation.role) ? citation.role : "confirme");
  let valeurCitee = $state(citation?.valeur_citee ?? "");
  let valeurs = $state([]);  // les valeurs de la propriété visée (une ligne par valeur ou fiche liée)
  let valeur = $state(citation?.valeur ?? "");
  let erreur = $state("");
  let enCours = $state(false);
  let choixFichier;

  $effect(() => {
    if (!cible.sur || citation) return;
    api.citables(id).then((r) => {
      valeurs = r.filter((p) => p.nom.toLocaleLowerCase() === cible.sur.toLocaleLowerCase()).map((p) => p.valeur);
      if (!valeurs.includes(valeur)) valeur = valeurs[0] ?? "";
    }).catch(() => (valeurs = []));
  });

  const estAdresse = (t) => /^https?:\/\/\S+$/i.test(t.trim());
  async function chercherSource(t) {
    if (estAdresse(t)) return [{ cle: "adresse", nom: "+ Nouvelle source : " + t.trim(), quoi: "adresse", adresse: t.trim() }];
    const r = await api.chercher(t, "Source");
    return r.map((x) => ({ ...x, cle: x.id, quoi: x.type }));
  }
  function choisirSource(r) { source = r.adresse ? { id: r.adresse, nom: r.adresse, nouvelle: true } : r; fichier = null; }
  function prendreFichier(e) {
    const x = e.target.files?.[0];
    if (x) { fichier = x; source = { nom: x.name, nouvelle: true }; }
    e.target.value = "";
  }

  const sur = () => (cible.sur ? (valeur ? `${cible.sur}=${valeur}` : cible.sur) : null);

  async function valider() {
    erreur = "";
    enCours = true;
    try {
      if (citation) await changer();
      else await citer();
      onfait();
    } catch (e) {
      erreur = e.message;
    } finally {
      enCours = false;
    }
  }

  async function citer() {
    if (!source) throw new Error("choisir une source (ou coller son adresse, ou joindre un fichier)");
    let ref = source.id;
    if (fichier) {  // une source « fichier » : une fiche Source qui porte le fichier
      const s = await api.creer({ type: "Source", nom: fichier.name });
      const r = await fetch(`/api/objets/${encodeURIComponent(s.id)}/fichiers?nom=${encodeURIComponent(fichier.name)}`,
        { method: "POST", body: fichier });
      if (!r.ok) throw new Error((await r.json().catch(() => ({}))).detail ?? "fichier refusé");
      ref = s.id;
      fichier = null;
      source = { id: s.id, nom: s.nom ?? s.id };
    }
    await api.citer(id, {
      source: ref, sur: sur(), passage: cible.passage ?? null, identifiant, extrait, traduction, commentaire,
      sens: valeurCitee.trim() ? "contredit" : sens, valeur: valeurCitee.trim() || null,
    });
  }

  async function changer() {
    const avant = { identifiant: citation.localisation?.startsWith("http") ? "" : citation.localisation ?? "",
      extrait: citation.extrait ?? "", traduction: citation.traduction ?? "", commentaire: citation.commentaire ?? "" };
    const d = { sur: citation.sur ? `${citation.sur}=${citation.valeur}` : null };
    for (const [k, v] of Object.entries({ identifiant, extrait, traduction, commentaire })) if (v !== avant[k]) d[k] = v;
    if (sens !== (citation.role ?? "confirme") && SENS.includes(sens)) d.sens = sens;
    if (Object.keys(d).length > 1) await api.changerCitation(id, citation.rang, d);
  }
</script>

<aside class="panneau-citer" aria-label="Citer">
  <h3>{citation ? "Changer la citation" : "Citer"}</h3>
  <div class="discret">Appuie :
    <strong class="cible">{cible.passage ? "« " + cible.passage + " »" : cible.libelle}</strong></div>

  {#if cible.sur && valeurs.length > 1}
    <label>Valeur appuyée
      <select bind:value={valeur}>{#each valeurs as v (v)}<option>{v}</option>{/each}</select></label>
  {/if}

  <label for="citer-source">Source</label>
  {#if source}
    <div class="source-choisie">
      <span>{source.nom}</span>
      {#if source.fiabilite}<span class="pastille-fiabilite">{source.fiabilite}</span>{/if}
      {#if source.nouvelle}<span class="discret">nouvelle source</span>{/if}
      {#if !citation}<button type="button" class="x" title="Choisir une autre source" onclick={() => { source = null; fichier = null; }}>×</button>{/if}
    </div>
  {:else}
    <Recherche placeholder="Chercher une source, ou coller son adresse…" source={chercherSource} onchoisir={choisirSource}
               onvalider={(t) => { if (estAdresse(t)) { choisirSource({ adresse: t.trim() }); return true; } return false; }} />
    <button type="button" class="lien joindre" onclick={() => choixFichier.click()}>+ Nouvelle source : joindre un fichier (PDF, CSV…)</button>
    <input type="file" hidden bind:this={choixFichier} onchange={prendreFichier} />
  {/if}

  <label>Identifiant <span class="discret">(page, section, case, ligne)</span>
    <input bind:value={identifiant} placeholder="p. 12, § Histoire, B7…" /></label>
  <label>Citation originale <textarea rows="3" bind:value={extrait}></textarea></label>
  <label>Citation traduite <textarea rows="2" bind:value={traduction} placeholder="si la citation n'est pas en français"></textarea></label>
  <label>Commentaire <textarea rows="2" bind:value={commentaire} placeholder="facultatif"></textarea></label>
  {#if cible.sur && !citation}
    <label>Valeur que donne la source <span class="discret">(si elle dit autre chose)</span>
      <input bind:value={valeurCitee} placeholder={valeur || ""} /></label>
  {/if}
  <div class="etiquette">Sens</div>
  <div class="sens" role="radiogroup" aria-label="Sens">
    {#each SENS as s (s)}
      <button type="button" class:choisi={(valeurCitee.trim() ? "contredit" : sens) === s} disabled={!!valeurCitee.trim()}
              onclick={() => (sens = s)}>{s}</button>
    {/each}
  </div>
  {#if erreur}<p class="erreur">{erreur}</p>{/if}
  <div class="boutons">
    <button type="button" onclick={onfermer}>Annuler</button>
    <button type="button" class="principal" disabled={enCours} onclick={valider}>{citation ? "Enregistrer" : "Citer"}</button>
  </div>
  <p class="discret aide">La fiabilité se règle sur la fiche de la source. Si deux sources donnent des valeurs différentes, la plus fiable est retenue d'office.</p>
</aside>
