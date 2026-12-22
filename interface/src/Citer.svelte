<script>
  // Panneau « Citer », à droite de la fiche (maquette acceptée par Kothor le 22/12), dans le mode Modifier seulement
  // (Kothor, 22/12) : appuyer une propriété ou un passage du texte sur une source (plus toute la fiche, Kothor 22/12) (cherchée parmi les
  // sources, ou nouvelle : une adresse collée ou un fichier joint). Avec « citation » : changer une citation existante
  // (une autre source pour une propriété : retirée et remplacée). Rien n'est écrit ici : « onfait » reçoit la citation, écrite par « Enregistrer ».
  import { api } from "./api.js";
  import Recherche from "./Recherche.svelte";
  import CopieSource from "./CopieSource.svelte";

  let { id, cible, citation = null, brouillon = null, onfermer, onfait } = $props();
  // brouillon : une citation ajoutée mais pas encore enregistrée, à changer avant « Enregistrer »
  const b = brouillon?.d ?? {};
  // cible : { libelle, sur?, passage? } ; sur = nom de la propriété (sa valeur se choisit si elle en a plusieurs)
  const SENS = ["confirme", "contredit", "nuance"];

  let source = $state(citation ? { id: citation.source_id, nom: citation.source, fiabilite: citation.fiabilite }
    : brouillon ? { id: b.source, nom: brouillon.source, nouvelle: !!brouillon.fichier || brouillon.nouvelle } : null);
  let fichier = $state(brouillon?.fichier ?? null);  // nouvelle source : un fichier, joint seulement au moment de « Citer »
  let identifiant = $state(citation?.localisation?.startsWith("http") ? "" : citation?.localisation ?? b.identifiant ?? "");
  let extrait = $state(citation?.extrait ?? b.extrait ?? "");
  let traduction = $state(citation?.traduction ?? b.traduction ?? "");
  let commentaire = $state(citation?.commentaire ?? b.commentaire ?? "");
  const roleDe = citation?.role ?? b.sens;
  let sens = $state(roleDe && SENS.includes(roleDe) ? roleDe : "confirme");
  let valeurCitee = $state(citation?.valeur_citee ?? b.valeur ?? "");
  let valeurs = $state([]);
  let estLien = $state(false);  // une fiche liée : pas d'« autre valeur » à donner (seulement date, texte, nombre)  // les valeurs de la propriété visée (une ligne par valeur ou fiche liée)
  let valeur = $state(citation?.valeur ?? (b.sur?.includes("=") ? b.sur.slice(b.sur.indexOf("=") + 1) : ""));
  let erreur = $state("");
  let choixFichier;

  // copie du texte de la source (Kothor 22/12) : lue sur la source, ou chargée depuis la page s'il n'y en a pas
  // (gardée alors par « Enregistrer », avec la citation)
  let copie = $state(null);
  let adresse = $state(null);
  let copieAGarder = $state(false);
  let chargement = $state(false);
  let erreurCopie = $state("");
  let demande = 0;

  $effect(() => {
    const s = source;
    copie = null; adresse = null; copieAGarder = false; erreurCopie = "";
    if (!s || fichier) return;
    const n = ++demande;
    api.copieSource(s.nouvelle ? { adresse: s.id } : { source: s.id }).then((r) => {
      if (n !== demande) return;
      adresse = r.adresse ?? (s.nouvelle ? s.id : null);
      if (s.nouvelle && r.source) source.nouvelle = false;  // adresse déjà connue : c'est une source existante
      if (r.copie) copie = r.copie;
      else if (adresse) charger();
    }).catch((e) => { if (n === demande) erreurCopie = e.message; });
  });

  async function charger() {
    const n = demande;
    chargement = true; erreurCopie = "";
    try {
      const r = await api.lirePage(adresse);
      if (n === demande) { copie = r; copieAGarder = true; }
    } catch (e) {
      if (n === demande) erreurCopie = e.message;
    } finally {
      chargement = false;
    }
  }

  function passageChoisi({ extrait: x, section }) {
    extrait = x;
    if (section) identifiant = "§ " + section;
  }

  const copieAEnregistrer = () => (copieAGarder && copie ? { source: source.id, texte: copie.texte, lien: copie.lien,
    chargee_le: copie.chargee_le, version: copie.version ?? null, titre: copie.titre ?? null } : null);

  $effect(() => {
    if (!cible.sur || citation) return;
    const voulue = valeur;
    api.citables(id).then((r) => {
      const lignes = r.filter((p) => p.nom.toLocaleLowerCase() === cible.sur.toLocaleLowerCase());
      valeurs = lignes.map((p) => p.valeur);
      estLien = lignes.length > 0 && lignes.every((p) => p.lien);
      valeur = valeurs.includes(voulue) ? voulue : valeurs[0] ?? "";
    }).catch(() => (valeurs = []));
  });

  const estAdresse = (t) => /^https?:\/\/\S+$/i.test(t.trim());
  async function chercherSource(t) {
    if (estAdresse(t)) return [{ cle: "adresse", nom: "+ Nouvelle source : " + t.trim(), quoi: "adresse", adresse: t.trim() }];
    const r = await api.chercherSources(t);
    return r.map((x) => ({ ...x, cle: x.id, quoi: x.type }));
  }
  function choisirSource(r) { source = r.adresse ? { id: r.adresse, nom: r.adresse, nouvelle: true } : r; fichier = null; }
  function prendreFichier(e) {
    const x = e.target.files?.[0];
    if (x) { fichier = x; source = { nom: x.name, nouvelle: true }; }
    e.target.value = "";
  }

  // une autre valeur ne peut pas « confirmer » : elle contredit (d'office) ou nuance (Kothor, 22/12)
  const sensVoulu = () => (valeurCitee.trim() && sens === "confirme" ? "contredit" : sens);
  const sur = () => (cible.sur ? (valeur ? `${cible.sur}=${valeur}` : cible.sur) : null);

  function valider() {
    erreur = "";
    try {
      // une citation enregistrée dont on change la source : retirée et remplacée par une nouvelle (Kothor, 22/12)
      const autreSource = citation && source?.id !== citation.source_id;
      const op = autreSource ? { ...citer(), remplace: citation } : citation ? changer() : citer();
      if (op) onfait(op); else onfermer();
    } catch (e) {
      erreur = e.message;
    }
  }

  function citer() {
    if (!source) throw new Error("choisir une source (ou coller son adresse, ou joindre un fichier)");
    if (cible.passage && valeurCitee.trim()) throw new Error("un passage du texte n'a pas de valeur à donner");
    return { sorte: "citer", fichier, source: source.nom, nouvelle: !!source.nouvelle, cible: cible.libelle, cibleObj: cible, d: {
      source: fichier ? null : source.id, sur: sur(), passage: cible.passage ?? null, identifiant, extrait, traduction,
      commentaire, sens: sensVoulu(), valeur: valeurCitee.trim() || null },
      copie: copieAEnregistrer() };
  }

  function changer() {
    const avant = { identifiant: citation.localisation?.startsWith("http") ? "" : citation.localisation ?? "",
      extrait: citation.extrait ?? "", traduction: citation.traduction ?? "", commentaire: citation.commentaire ?? "" };
    const d = { sur: citation.sur ? `${citation.sur}=${citation.valeur}` : null };
    for (const [k, v] of Object.entries({ identifiant, extrait, traduction, commentaire })) if (v !== avant[k]) d[k] = v;
    if (sens !== (citation.role ?? "confirme") && SENS.includes(sens)) d.sens = sens;
    const c = copieAEnregistrer();
    if (Object.keys(d).length > 1) return { sorte: "changer", rang: citation.rang, citation, d, copie: c };
    return c ? { sorte: "copie", citation, d: {}, copie: c } : null;
  }
</script>

{#if copie || chargement || erreurCopie}
  <CopieSource {copie} {chargement} erreur={erreurCopie} aGarder={copieAGarder}
               onrecharger={adresse ? charger : null} onselection={passageChoisi} />
{/if}

<aside class="panneau-citer" aria-label="Citer">
  <h3>{citation || brouillon ? "Changer la citation" : "Citer"}</h3>
  <div class="discret">Appuie :
    <strong class="cible">{cible.passage ? "« " + cible.passage + " »" : cible.libelle}</strong></div>

  {#if cible.sur && valeurs.length > 1}
    <label>Valeur appuyée
      <select bind:value={valeur}>{#each valeurs as v (v)}<option>{v}</option>{/each}</select></label>
  {/if}

  <label for="citer-source">Source citée</label>
  {#if source}
    <div class="source-choisie">
      <span>{source.nom}</span>
      {#if source.fiabilite}<span class="pastille-fiabilite">{source.fiabilite}</span>{/if}
      {#if source.nouvelle}<span class="discret">nouvelle source</span>{/if}
      {#if !citation || citation.sur}<button type="button" class="x" title="Choisir une autre source" onclick={() => { source = null; fichier = null; }}>×</button>{/if}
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
  {#if cible.sur && !citation && !estLien}
    <label>Valeur que donne la source <span class="discret">(si elle dit autre chose)</span>
      <input bind:value={valeurCitee} placeholder={valeur || ""} /></label>
  {/if}
  <div class="etiquette">Sens</div>
  <div class="sens" role="radiogroup" aria-label="Sens">
    {#each SENS as s (s)}
      <button type="button" class:choisi={sensVoulu() === s} disabled={s === "confirme" && !!valeurCitee.trim()}
              onclick={() => (sens = s)}>{s}</button>
    {/each}
  </div>
  {#if erreur}<p class="erreur">{erreur}</p>{/if}
  <div class="boutons">
    <button type="button" onclick={onfermer}>Annuler</button>
    <button type="button" class="principal" onclick={valider}>{citation || brouillon ? "Changer" : "Citer"}</button>
  </div>
  <p class="discret aide">Rien n'est écrit avant « Enregistrer », en bas de la fiche. La fiabilité se règle sur la fiche de la source. Si des sources donnent des valeurs différentes, celle qu'appuient le plus de sources indépendantes est retenue d'office.</p>
</aside>
