<script>
  import { api } from "./api.js";
  import { route, aller } from "./route.svelte.js";
  import Recherche from "./Recherche.svelte";
  import Liste from "./Liste.svelte";
  import Fiche from "./Fiche.svelte";
  import Nouveau from "./Nouveau.svelte";

  let etat = $state(null);
  let types = $state([]);
  let ouverts = $state({});
  let synchro = $state({ message: "", erreur: "" });
  let resultats = $state([]);
  let quitter = $state("");  // "" | "confirmer" | "arrete"
  let version = $state(0);   // change quand la base a été mise à jour : la page se recharge
  let demarrage = $state(true);  // récupération de l'ouverture : la page attend qu'elle finisse
  let suivi = false;

  async function chargerTypes() {
    try { types = await api.types(); } catch { types = []; }
  }

  const heure = (iso) => iso ? new Date(iso).toLocaleTimeString("fr", { hour: "2-digit", minute: "2-digit" }) : "";
  const recu = (r) => r === true || r?.recupere === true;

  // suit une synchronisation (à l'ouverture, par le bouton, ou automatique) jusqu'à la fin
  async function suivre() {
    if (suivi) return;
    suivi = true;
    try {
      for (;;) {
        try { etat = await api.etat(); } catch (e) { synchro.erreur = e.message; return; }
        if (!etat.travail?.en_cours) break;
        await new Promise((r) => setTimeout(r, 400));
      }
      const t = etat.travail;
      if (t.erreur) synchro.erreur = t.erreur;
      else if (recu(t.resultat)) {
        if (t.auto) synchro.message = "Des changements venus d'ailleurs sont arrivés : ils s'afficheront en rouvrant les fiches.";
        else { synchro.message = ""; version++; }
      }
      await chargerTypes();
    } finally { suivi = false; demarrage = false; }
  }
  suivre();
  // coup d'œil régulier : sauvegarde automatique en cours, changements à synchroniser
  setInterval(async () => {
    if (suivi || quitter === "arrete") return;
    try { etat = await api.etat(); } catch { return; }
    if (etat.travail?.en_cours) suivre();
  }, 15000);

  // arbre des types : racines, puis sous-types ; total = objets du type et de ses sous-types
  let arbre = $derived.by(() => {
    const enfants = {};
    for (const t of types) (enfants[t.parent ?? ""] ??= []).push(t);
    const total = (t) => t.objets + (enfants[t.code] ?? []).reduce((s, e) => s + total(e), 0);
    return (enfants[""] ?? []).map((t) => ({ ...t, total: total(t), enfants: enfants[t.code] ?? [] }))
      .filter((t) => t.total > 0 && t.code !== "Type")
      .sort((a, b) => a.code.localeCompare(b.code, "fr"));
  });

  $effect(() => {
    if (route.page === "chercher" && route.param) api.chercher(route.param).then((r) => (resultats = r));
  });
  // les comptes de la barre de gauche suivent les créations ; l'état suit les modifications
  $effect(() => {
    route.page; route.param;
    if (!demarrage) { chargerTypes(); api.etat().then((e) => { if (!suivi) etat = e; }).catch(() => {}); }
  });

  async function synchroniser() {
    synchro = { message: "", erreur: "" };
    try { await api.synchroniser(); } catch (e) { synchro.erreur = e.message; return; }
    await suivre();
  }
  async function demanderQuitter(synchroniserAvant = false) {
    if (synchroniserAvant) { await synchroniser(); if (synchro.erreur) { quitter = ""; return; } }
    try { etat = await api.etat(); } catch {}
    if (etat?.a_envoyer && quitter !== "confirmer") { quitter = "confirmer"; return; }
    try { await api.arreter(); quitter = "arrete"; } catch (e) { synchro.erreur = e.message; quitter = ""; }
  }

  // la page attend seulement pendant la récupération de l'ouverture, ou quand toute la base est relue
  let attente = $derived(etat?.travail?.en_cours &&
    (demarrage || ["Lecture des fiches", "Construction de la base", "Index de recherche"].includes(etat.travail.etape)));
</script>

{#if quitter === "arrete"}
  <div class="arrete">
    <h1>omnipotent est arrêté</h1>
    <p>Tu peux fermer cet onglet. Pour reprendre : double-cliquer sur omnipotent.bat.</p>
  </div>
{:else}
<div class="cadre">
  <aside>
    <a class="logo" href="#/">omnipotent</a>
    <nav>
      {#each arbre as t (t.code)}
        <div class="type">
          {#if t.enfants.length}
            <button class="pli" onclick={() => (ouverts[t.code] = !ouverts[t.code])}>{ouverts[t.code] ? "▾" : "▸"}</button>
          {:else}<span class="pli"></span>{/if}
          <a href={"#/type/" + encodeURIComponent(t.code)} class:actif={route.page === "type" && route.param === t.code}>{t.code}</a>
          <span class="discret">{t.total}</span>
        </div>
        {#if ouverts[t.code]}
          {#each t.enfants.filter((e) => e.objets) as e (e.code)}
            <div class="type sous">
              <span class="pli"></span>
              <a href={"#/type/" + encodeURIComponent(e.code)} class:actif={route.page === "type" && route.param === e.code}>{e.code}</a>
              <span class="discret">{e.objets}</span>
            </div>
          {/each}
        {/if}
      {/each}
    </nav>
  </aside>

  <div class="principal-zone">
    <header class="barre">
      <Recherche placeholder="Chercher une fiche… (Entrée : tous les résultats)" autofocus
                 onchoisir={(r) => aller("objet", r.id)} onvalider={(t) => aller("chercher", t)} />
      <button onclick={() => aller("nouveau")}>+ Nouvelle fiche</button>
      {#if etat?.synchro}
        <div class="synchro">
          <button onclick={synchroniser} disabled={etat.travail?.en_cours}
                  title="Envoyer mes changements et récupérer ceux faits ailleurs (cloud)">⇅ Synchroniser</button>
          {#if etat.travail?.en_cours}<span class="discret">Synchronisation… {etat.travail.etape}</span>
          {:else if etat.a_envoyer}<span class="a-envoyer" title={etat.sauvegarde_auto ? `Synchronisation automatique toutes les ${Math.round(etat.sauvegarde_auto / 60)} minutes` : ""}>● Changements pas encore synchronisés</span>
          {:else if etat.travail?.fini_le && !etat.travail.erreur}<span class="discret">✓ Synchronisé à {heure(etat.travail.fini_le)}</span>{/if}
        </div>
      {/if}
      {#if etat}<span class="discret">auteur : {etat.auteur}</span>{/if}
      {#if etat?.quitter}<button class="quitter" onclick={() => demanderQuitter()} title="Arrêter omnipotent">Quitter</button>{/if}
    </header>
    {#if quitter === "confirmer"}
      <p class="erreur">Des changements ne sont pas encore synchronisés. Ils restent enregistrés sur ce PC, mais ne seront
        pas visibles dans le cloud tant qu'ils ne sont pas synchronisés.
        <button onclick={() => demanderQuitter(true)}>Synchroniser puis quitter</button>
        <button onclick={() => demanderQuitter()}>Quitter quand même</button> <button onclick={() => (quitter = "")}>Annuler</button></p>
    {/if}
    {#if synchro.message}<p class="ok">{synchro.message}</p>{/if}
    {#if synchro.erreur}<p class="erreur">{synchro.erreur}</p>{/if}

    <main>
      {#if attente}
        <div class="progression">
          <h1>Récupération des données…</h1>
          <p>{etat.travail.etape}{#if etat.travail.total} : {etat.travail.fait.toLocaleString("fr")} / {etat.travail.total.toLocaleString("fr")}{/if}</p>
          {#if etat.travail.total}<progress max={etat.travail.total} value={etat.travail.fait}></progress>{:else}<progress></progress>{/if}
          <p class="discret">Les changements faits dans le cloud arrivent sur ce PC. Seules les fiches modifiées sont relues.</p>
        </div>
      {:else if etat && !etat.base_presente}
        <p class="info">La base n'existe pas encore : cliquer sur « Synchroniser » pour la construire à partir des données.</p>
      {:else if route.page === "type" && route.param}
        {#key version}<Liste type={route.param} />{/key}
      {:else if route.page === "objet" && route.param}
        {#key version}<Fiche id={route.param} />{/key}
      {:else if route.page === "nouveau"}
        <Nouveau type={route.param} {types} />
      {:else if route.page === "chercher"}
        <h1>Résultats pour « {route.param} »</h1>
        <ul class="resultats">
          {#each resultats as r (r.id)}<li><a href={"#/objet/" + r.id}>{r.nom}</a> <span class="discret">{r.type}</span></li>{/each}
        </ul>
        {#if !resultats.length}<p class="discret">Aucun résultat.</p>{/if}
      {:else}
        <h1>Bienvenue</h1>
        <p>Choisir un type à gauche, ou chercher une fiche en haut.</p>
        <p class="discret">Les changements sont synchronisés avec le cloud automatiquement toutes les quelques minutes, et à la demande avec « Synchroniser ».</p>
      {/if}
    </main>
  </div>
</div>
{/if}
