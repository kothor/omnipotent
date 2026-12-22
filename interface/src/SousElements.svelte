<script>
  // Bloc « Sous-éléments » d'une fiche (Kothor, 22/12) : ses enfants en arbre, à déplier niveau par niveau, et de quoi
  // en créer, en rattacher, en déplacer ou en détacher. Tout vient du rôle « parent » des liens (côté serveur,
  // edition/hierarchie.py) : aucun nom de modèle ni de lien n'est écrit ici. Le titre est le nom d'en face du lien.
  import { api } from "./api.js";
  import { aller } from "./route.svelte.js";
  import { dateFr, nombre } from "./format.js";
  import Recherche from "./Recherche.svelte";

  let { id, titre = "", total = 0, onchange = () => {} } = $props();
  let tri = $state("date");
  // un nœud de l'arbre par fiche déjà chargée : ses enfants, combien il en a, s'il est ouvert
  let noeuds = $state({});
  let racine = $state({ enfants: [], total: 0, en_tout: 0 });
  let erreur = $state("");
  let menu = $state(null);        // ligne dont le menu ⋯ est ouvert : {enfant, mere}
  let deplacer = $state(null);    // ligne qu'on déplace : on cherche sa nouvelle fiche mère
  let rattacher = $state(false);  // recherche d'une fiche existante à ranger ici
  let creation = $state(null);    // {mere, nomMere, modeles, type, nom} : le petit formulaire de création
  let occupe = $state(false);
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

  async function agir(action) {
    occupe = true;
    try { await action(); erreur = ""; menu = null; deplacer = null; rattacher = false; await charger(); onchange(); }
    catch (e) { erreur = e.message; }
    finally { occupe = false; }
  }
  const detacher = (enfant, mere) => agir(() => api.detacherSousElement(mere, enfant.id));
  const deplacerSous = (enfant, ancienne, nouvelle) => agir(() => api.ranger(nouvelle.id, enfant.id, ancienne));
  const rattacherIci = (fiche) => agir(() => api.ranger(id, fiche.id, null));

  async function ouvrirCreation(mere, nomMere) {
    menu = null;
    try {
      const modeles = await api.modelesEnfants(mere);
      if (!modeles.length) { erreur = `Aucun modèle ne peut se ranger sous « ${nomMere || "cette fiche"} » : à régler sur la page d'un modèle.`; return; }
      creation = { mere, nomMere, modeles, type: modeles[0].code, nom: "" };
      erreur = "";
    } catch (e) { erreur = e.message; }
  }
  async function creer(ouvrir) {
    if (!creation.nom.trim()) { erreur = "Le nom est obligatoire."; return; }
    occupe = true;
    try {
      const r = await api.creerSousElement(creation.mere, { type: creation.type, nom: creation.nom.trim() });
      erreur = "";
      if (ouvrir) { creation = null; onchange(); aller("objet", r.id); return; }
      creation = { ...creation, nom: "" };
      if (creation.mere !== id) noeuds[creation.mere] = undefined;  // rechargé à la prochaine ouverture
      await charger();
      onchange();
    } catch (e) { erreur = e.message; }
    finally { occupe = false; }
  }
</script>

{#snippet ligne(o, mere)}
  {@const n = noeuds[o.id]}
  {@const enMenu = menu && menu.enfant.id === o.id && menu.mere === mere}
  <li>
    <div class="ligne-arbre" class:survol={enMenu}>
      <button type="button" class="pli" disabled={!o.enfants} onclick={() => basculer(o)}
              title={o.enfants ? (n?.ouvert ? "Replier" : "Déplier") : ""}>{o.enfants ? (n?.ouvert ? "▾" : "▸") : ""}</button>
      <span class="date-arbre">{#if o.date}{dateFr(o.date)}{:else}<span class="discret">sans date</span>{/if}</span>
      <span class="nom-arbre"><a href={"#/objet/" + o.id}>{o.nom}</a>{#if o.etat !== "validée"}{" "}<span class="badge etat-{o.etat.replace(' ', '-')}">{o.etat}</span>{/if}</span>
      <span class="modele-arbre">{o.modele}</span>
      <span class="compte-arbre">{#if o.enfants}{nombre(o.enfants)} sous-élément{o.enfants > 1 ? "s" : ""}{/if}</span>
      <button type="button" class="menu-arbre" title="Déplacer, détacher, créer dessous"
              onclick={() => (menu = enMenu ? null : { enfant: o, mere })}>⋯</button>
      {#if enMenu}
        <div class="menu-ligne">
          <button type="button" onclick={() => { deplacer = { enfant: o, mere }; menu = null; }}>↪ Déplacer sous une autre fiche…</button>
          <button type="button" onclick={() => ouvrirCreation(o.id, o.nom)}>+ Nouveau sous-élément ici</button>
          <button type="button" disabled={occupe} onclick={() => detacher(o, mere)}>✕ Détacher <span class="discret">(la fiche reste)</span></button>
        </div>
      {/if}
    </div>
    {#if deplacer && deplacer.enfant.id === o.id && deplacer.mere === mere}
      <div class="saisie-arbre">
        <span>Déplacer « {o.nom} » sous :</span>
        <Recherche placeholder="Nouvelle fiche mère…" autofocus onchoisir={(r) => deplacerSous(o, mere, r)} />
        <button type="button" onclick={() => (deplacer = null)}>Annuler</button>
      </div>
    {/if}
    {#if n?.ouvert}
      <ul>
        {#each n.enfants as x (x.id)}{@render ligne(x, o.id)}{/each}
        {#if n.total > n.enfants.length}<li><button type="button" class="lien plus-arbre" onclick={() => suite(o.id)}>Voir les {nombre(n.total - n.enfants.length)} autres</button></li>{/if}
      </ul>
    {/if}
  </li>
{/snippet}

<section class="sous-elements">
  <h2>
    {titre || "Sous-éléments"}
    {#if total}<span class="compte-titre">{nombre(racine.total)} direct{racine.total > 1 ? "s" : ""}{#if racine.en_tout > racine.total}{" · " + nombre(racine.en_tout) + " en tout"}{/if}</span>{/if}
    <span class="outils-arbre">
      {#if total}
        <label class="discret">Trier <select bind:value={tri}><option value="date">par date</option><option value="nom">par nom</option></select></label>
        {#if deplieTout}<button type="button" onclick={toutReplier}>Tout replier</button>{:else}<button type="button" onclick={toutDeplier}>Tout déplier</button>{/if}
      {/if}
      <button type="button" onclick={() => (rattacher = !rattacher)}>Rattacher une fiche…</button>
      <button type="button" class="principal" onclick={() => ouvrirCreation(id, "")}>+ Nouveau sous-élément</button>
    </span>
  </h2>
  {#if erreur}<p class="erreur">{erreur}</p>{/if}
  {#if rattacher}
    <div class="saisie-arbre">
      <span>Ranger ici une fiche existante :</span>
      <Recherche placeholder="Fiche à ranger ici…" autofocus onchoisir={rattacherIci} />
      <button type="button" onclick={() => (rattacher = false)}>Annuler</button>
    </div>
  {/if}
  {#if creation}
    <form class="creer-arbre" onsubmit={(e) => { e.preventDefault(); creer(true); }}>
      <span class="titre-creer">Nouveau sous-élément{#if creation.nomMere}{" de « " + creation.nomMere + " »"}{/if}</span>
      <label for="nom-sous-element">Nom</label>
      <!-- svelte-ignore a11y_autofocus -->
      <input id="nom-sous-element" bind:value={creation.nom} autofocus />
      <label for="modele-sous-element">Modèle</label>
      <select id="modele-sous-element" bind:value={creation.type}>
        {#each creation.modeles as m (m.code)}<option value={m.code}>{m.libelle}</option>{/each}
      </select>
      <span class="discret aide-creer">Modèles proposés : ceux qui acceptent de se ranger sous cette fiche (réglé sur la page de chaque modèle). Le lien est posé tout seul.</span>
      <span class="boutons-creer">
        <button type="button" onclick={() => (creation = null)}>Annuler</button>
        <button type="button" disabled={occupe} onclick={() => creer(false)}>Créer et en ajouter un autre</button>
        <button type="submit" class="principal" disabled={occupe}>Créer et ouvrir</button>
      </span>
    </form>
  {/if}
  {#if racine.enfants.length}
    <ul class="arbre-sous-elements">
      {#each racine.enfants as o (o.id)}{@render ligne(o, id)}{/each}
      {#if racine.total > racine.enfants.length}<li><button type="button" class="lien plus-arbre" onclick={() => suite(id)}>Voir les {nombre(racine.total - racine.enfants.length)} autres</button></li>{/if}
    </ul>
  {:else if !creation && !rattacher}
    <p class="discret">Aucun sous-élément pour l'instant.</p>
  {/if}
</section>
