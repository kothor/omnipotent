<script>
  // Bloc « Sous-éléments » d'une fiche (Kothor, 22/12) : ses enfants en arbre, à déplier niveau par niveau. En mode
  // Modifier de la fiche (et seulement là), on en rattache, on en détache, on en déplace, on en crée sous une fiche
  // de l'arbre (menu ⋯) : rien n'est
  // écrit avant « Enregistrer », comme le reste de la fiche (``attente``, envoyé avec lui ; « Annuler » l'oublie).
  // Tout vient du rôle « parent » des liens (côté serveur, edition/hierarchie.py) : aucun nom de modèle ni de lien
  // n'est écrit ici. Le titre est le nom d'en face du lien.
  import { api } from "./api.js";
  import { dateFr, nombre } from "./format.js";
  import Recherche from "./Recherche.svelte";

  // attente : {creer: [{mere, type, libelle, nom}], rattacher: [{id, nom}], detacher: [{id, nom}], deplacer: [{enfant, nom, nouvelle: {id, nom}}]}
  let { id, titre = "", edition = false, attente = null } = $props();
  let tri = $state("date");
  // un nœud de l'arbre par fiche déjà chargée : ses enfants, combien il en a, s'il est ouvert
  let noeuds = $state({});
  let racine = $state({ enfants: [], total: 0, en_tout: 0 });
  let erreur = $state("");
  let menu = $state(null);        // id de l'enfant direct dont le menu ⋯ est ouvert
  let deplacer = $state(null);    // enfant direct qu'on déplace : on cherche sa nouvelle fiche mère
  let rattacher = $state(false);  // recherche d'une fiche existante à ranger ici
  let creation = $state(null);    // {mere, modeles, type, nom} : le petit formulaire de création, sous une ligne
  let deplieTout = $state(false);

  async function page(mere, decalage = 0) {
    return api.sousElements(mere, tri, decalage, mere === id && decalage === 0);
  }
  async function charger() {
    try {
      racine = await page(id);
      noeuds = {};
      erreur = "";
      if (deplieTout) await toutDeplier();
    } catch (e) { erreur = e.message; }
  }
  $effect(() => { id; tri; charger(); });
  $effect(() => { if (!edition) { menu = deplacer = creation = null; rattacher = false; erreur = ""; } });

  async function basculer(o) {
    const n = noeuds[o.id];
    if (n?.ouvert) { noeuds[o.id] = { ...n, ouvert: false }; return; }
    if (n?.enfants) { noeuds[o.id] = { ...n, ouvert: true }; return; }
    try { const r = await page(o.id); noeuds[o.id] = { ouvert: true, enfants: r.enfants, total: r.total }; }
    catch (e) { erreur = e.message; }
  }
  async function suite(mere) {  // « voir les N autres » : la page suivante d'un niveau
    try {
      if (mere === id) {
        const r = await page(id, racine.enfants.length);
        racine = { ...racine, enfants: [...racine.enfants, ...r.enfants] };
      } else {
        const n = noeuds[mere];
        const r = await page(mere, n.enfants.length);
        noeuds[mere] = { ...n, enfants: [...n.enfants, ...r.enfants] };
      }
    } catch (e) { erreur = e.message; }
  }
  // tout déplier : chaque niveau chargé à son tour ; une fiche déjà vue (plusieurs parents, boucle) ne l'est qu'une fois
  const PLAFOND_DEPLIER = 1000;
  async function toutDeplier() {
    deplieTout = true;
    const vus = new Set([id]);
    let a_voir = racine.enfants.filter((o) => o.enfants);
    while (a_voir.length && vus.size < PLAFOND_DEPLIER) {
      const suivants = [];
      for (const o of a_voir) {
        if (vus.has(o.id)) continue;
        vus.add(o.id);
        if (!noeuds[o.id]?.enfants) {
          try { const r = await page(o.id); noeuds[o.id] = { ouvert: true, enfants: r.enfants, total: r.total }; }
          catch (e) { erreur = e.message; return; }
        } else noeuds[o.id] = { ...noeuds[o.id], ouvert: true };
        suivants.push(...noeuds[o.id].enfants.filter((x) => x.enfants));
      }
      a_voir = suivants;
    }
  }
  function toutReplier() {
    deplieTout = false;
    noeuds = Object.fromEntries(Object.entries(noeuds).map(([k, n]) => [k, { ...n, ouvert: false }]));
  }

  // --- changements en attente (mode Modifier) ---
  const retire = (o) => attente?.detacher.some((x) => x.id === o.id);
  const deplaceVers = (o) => attente?.deplacer.find((x) => x.enfant === o.id)?.nouvelle;
  function annuler(o) {  // l'enfant reste où il est
    attente.detacher = attente.detacher.filter((x) => x.id !== o.id);
    attente.deplacer = attente.deplacer.filter((x) => x.enfant !== o.id);
  }
  function detacher(o) {
    annuler(o);
    attente.detacher.push({ id: o.id, nom: o.nom });
    menu = null;
  }
  function deplacerSous(o, nouvelle) {
    if (nouvelle.id === id) { erreur = "C'est déjà sa fiche mère."; return; }
    annuler(o);
    attente.deplacer.push({ enfant: o.id, nom: o.nom, nouvelle: { id: nouvelle.id, nom: nouvelle.nom } });
    deplacer = null;
    erreur = "";
  }
  function rattacherIci(fiche) {
    if (fiche.id === id) { erreur = "Une fiche ne se range pas sous elle-même."; return; }
    if (racine.enfants.some((o) => o.id === fiche.id) || attente.rattacher.some((x) => x.id === fiche.id)) {
      erreur = `« ${fiche.nom} » est déjà rangée ici.`;
      return;
    }
    attente.rattacher.push({ id: fiche.id, nom: fiche.nom });
    rattacher = false;
    erreur = "";
  }
  // « Créer un sous-élément » : seulement depuis le menu ⋯ d'une fiche de l'arbre (Kothor, 22/12), créé sous elle
  async function ouvrirCreation(o) {
    menu = null;
    try {
      const modeles = await api.modelesEnfants(o.id);
      if (!modeles.length) { erreur = `Aucun modèle ne peut se ranger sous « ${o.nom} » : à régler sur la page d'un modèle.`; return; }
      creation = { mere: o.id, modeles, type: modeles[0].code, nom: "" };
      erreur = "";
    } catch (e) { erreur = e.message; }
  }
  function ajouter() {
    const nom = creation.nom.trim();
    if (!nom) { erreur = "Le nom est obligatoire."; return; }
    const m = creation.modeles.find((x) => x.code === creation.type);
    attente.creer.push({ mere: creation.mere, type: m.code, libelle: m.libelle, nom });
    creation = { ...creation, nom: "" };  // on peut en ajouter un autre tout de suite
    erreur = "";
  }
  let nAttente = $derived(attente ? attente.rattacher.length : 0);
  const aCreerSous = (o) => (attente ? attente.creer.map((x, i) => [x, i]).filter(([x]) => x.mere === o.id) : []);
</script>

{#snippet formulaire(o)}
    <form class="creer-arbre" onsubmit={(e) => { e.preventDefault(); ajouter(); }}>
      <span class="titre-creer">Nouveau sous-élément de « {o.nom} »</span>
      <label for="nom-sous-element">Nom</label>
      <!-- svelte-ignore a11y_autofocus -->
      <input id="nom-sous-element" bind:value={creation.nom} autofocus />
      <label for="modele-sous-element">Modèle</label>
      <select id="modele-sous-element" bind:value={creation.type}>
        {#each creation.modeles as m (m.code)}<option value={m.code}>{m.libelle}</option>{/each}
      </select>
      <span class="discret aide-creer">Modèles proposés : ceux qui acceptent de se ranger sous cette fiche (réglé sur la page de chaque modèle). La fiche est créée et rangée dessous à l'enregistrement.</span>
      <span class="boutons-creer">
        <button type="button" onclick={() => (creation = null)}>Fermer</button>
        <button type="submit" class="principal">Ajouter</button>
      </span>
    </form>
{/snippet}

{#snippet ligne(o, profondeur)}
  {@const n = noeuds[o.id]}
  {@const direct = profondeur === 0}
  {@const vers = direct && deplaceVers(o)}
  {@const barre = direct && (retire(o) || !!vers)}
  <li>
    <div class="ligne-arbre" class:survol={menu === o.id}>
      <button type="button" class="pli" disabled={!o.enfants} onclick={() => basculer(o)}
              title={o.enfants ? (n?.ouvert ? "Replier" : "Déplier") : ""}>{o.enfants ? (n?.ouvert ? "▾" : "▸") : ""}</button>
      <span class="date-arbre">{#if o.date}{dateFr(o.date)}{:else}<span class="discret">sans date</span>{/if}</span>
      <span class="nom-arbre"><a href={"#/objet/" + o.id} class:a-retirer={barre}>{o.nom}</a>{#if o.etat_a_montrer}{" "}<span class="badge etat-{o.etat.replace(' ', '-')}">{o.etat}</span>{/if}{#if vers}<span class="vers-arbre">→ sous « {vers.nom} »</span>{/if}</span>
      <span class="modele-arbre">{o.modele}</span>
      <span class="compte-arbre">{#if o.enfants}{nombre(o.enfants)} sous-élément{o.enfants > 1 ? "s" : ""}{/if}</span>
      {#if edition && barre}
        <button type="button" class="x" title="Garder (ne plus changer)" onclick={() => annuler(o)}>↺</button>
      {:else if edition}
        <button type="button" class="menu-arbre" title="Créer dessous, déplacer, détacher (à l'enregistrement)"
                onclick={() => (menu = menu === o.id ? null : o.id)}>⋯</button>
      {:else}<span></span>{/if}
      {#if menu === o.id}
        <div class="menu-ligne">
          <button type="button" onclick={() => ouvrirCreation(o)}>+ Créer un sous-élément</button>
          {#if direct}
            <button type="button" onclick={() => { deplacer = o.id; menu = null; }}>↪ Déplacer sous une autre fiche…</button>
            <button type="button" onclick={() => detacher(o)}>✕ Détacher <span class="discret">(la fiche reste)</span></button>
          {/if}
        </div>
      {/if}
    </div>
    {#if deplacer === o.id}
      <div class="saisie-arbre">
        <span>Déplacer « {o.nom} » sous :</span>
        <Recherche placeholder="Nouvelle fiche mère…" autofocus onchoisir={(r) => deplacerSous(o, r)} />
        <button type="button" onclick={() => (deplacer = null)}>Annuler</button>
      </div>
    {/if}
    {#if edition && creation?.mere === o.id}{@render formulaire(o)}{/if}
    {#if aCreerSous(o).length}
      <ul>
        {#each aCreerSous(o) as [x, i] (i)}
          <li><div class="ligne-arbre a-ajouter"><span></span><span class="discret">à créer</span>
            <span class="nom-arbre">{x.nom}</span><span class="modele-arbre">{x.libelle}</span><span></span>
            <button type="button" class="x" title="Ne pas créer" onclick={() => attente.creer.splice(i, 1)}>×</button></div></li>
        {/each}
      </ul>
    {/if}
    {#if n?.ouvert}
      <ul>
        {#each n.enfants as x (x.id)}{@render ligne(x, profondeur + 1)}{/each}
        {#if n.total > n.enfants.length}<li><button type="button" class="lien plus-arbre" onclick={() => suite(o.id)}>Voir les {nombre(n.total - n.enfants.length)} autres</button></li>{/if}
      </ul>
    {/if}
  </li>
{/snippet}

<section class="sous-elements">
  <h2>{titre || "Sous-éléments"}{#if racine.total}<span class="discret">{nombre(racine.total)} direct{racine.total > 1 ? "s" : ""}{#if racine.en_tout > racine.total}{" · " + nombre(racine.en_tout) + " en tout"}{/if}</span>{/if}</h2>
  <div class="outils-arbre">
    {#if racine.total}
      <label class="discret">Trier <select bind:value={tri}><option value="date">par date</option><option value="nom">par nom</option></select></label>
      {#if deplieTout}<button type="button" onclick={toutReplier}>Tout replier</button>{:else}<button type="button" onclick={toutDeplier}>Tout déplier</button>{/if}
    {/if}
    {#if edition}
      <button type="button" onclick={() => (rattacher = !rattacher)}>Rattacher une fiche…</button>
    {/if}
  </div>
  {#if erreur}<p class="erreur">{erreur}</p>{/if}
  {#if edition && rattacher}
    <div class="saisie-arbre">
      <span>Ranger ici une fiche existante :</span>
      <Recherche placeholder="Fiche à ranger ici…" autofocus onchoisir={rattacherIci} />
      <button type="button" onclick={() => (rattacher = false)}>Annuler</button>
    </div>
  {/if}
  {#if racine.enfants.length || nAttente}
    <ul class="arbre-sous-elements">
      {#if attente}
        {#each attente.rattacher as x, i (x.id)}
          <li><div class="ligne-arbre a-ajouter"><span></span><span class="discret">à rattacher</span>
            <span class="nom-arbre"><a href={"#/objet/" + x.id}>{x.nom}</a></span><span></span><span></span>
            <button type="button" class="x" title="Ne pas rattacher" onclick={() => attente.rattacher.splice(i, 1)}>×</button></div></li>
        {/each}
      {/if}
      {#each racine.enfants as o (o.id)}{@render ligne(o, 0)}{/each}
      {#if racine.total > racine.enfants.length}<li><button type="button" class="lien plus-arbre" onclick={() => suite(id)}>Voir les {nombre(racine.total - racine.enfants.length)} autres</button></li>{/if}
    </ul>
  {:else if !rattacher}
    <p class="discret">Aucun sous-élément pour l'instant.</p>
  {/if}
</section>
