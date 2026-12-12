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
  let synchro = $state({ enCours: "", message: "", erreur: "", texte: "" });
  let resultats = $state([]);

  async function chargerTypes() {
    try { types = await api.types(); } catch { types = []; }
  }
  api.etat().then((e) => (etat = e));
  chargerTypes();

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

  async function recuperer() {
    synchro = { ...synchro, enCours: "Récupération…", message: "", erreur: "" };
    try {
      const r = await api.recuperer();
      synchro.message = r.reconstruite ? "Données récupérées, base reconstruite." : "Déjà à jour.";
      await chargerTypes();
      if (r.reconstruite) location.reload();
    } catch (e) { synchro.erreur = e.message; }
    synchro.enCours = "";
  }
  async function envoyer() {
    if (!synchro.texte.trim()) { synchro.erreur = "Écrire en quelques mots ce qui a changé."; return; }
    synchro = { ...synchro, enCours: "Envoi…", message: "", erreur: "" };
    try {
      const r = await api.envoyer(synchro.texte);
      synchro.message = r.envoye ? "Changements envoyés." : "Aucun changement à envoyer.";
      synchro.texte = "";
    } catch (e) { synchro.erreur = e.message; }
    synchro.enCours = "";
  }
</script>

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
          <button onclick={recuperer} disabled={!!synchro.enCours} title="Récupérer les changements faits ailleurs (cloud)">⇣ Récupérer</button>
          <input bind:value={synchro.texte} placeholder="Ce qui a changé…" />
          <button onclick={envoyer} disabled={!!synchro.enCours} title="Enregistrer et envoyer mes changements">⇡ Envoyer</button>
        </div>
      {/if}
      {#if etat}<span class="discret">auteur : {etat.auteur}</span>{/if}
    </header>
    {#if synchro.enCours}<p class="info">{synchro.enCours}</p>{/if}
    {#if synchro.message}<p class="ok">{synchro.message}</p>{/if}
    {#if synchro.erreur}<p class="erreur">{synchro.erreur}</p>{/if}

    <main>
      {#if etat && !etat.base_presente}
        <p class="info">La base n'existe pas encore : cliquer sur « Récupérer » pour la construire à partir des données.</p>
      {:else if route.page === "type" && route.param}
        <Liste type={route.param} />
      {:else if route.page === "objet" && route.param}
        <Fiche id={route.param} />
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
        <p class="discret">Sur le PC : « Récupérer » avant de travailler, « Envoyer » après, pour retrouver les changements dans le cloud (et inversement).</p>
      {/if}
    </main>
  </div>
</div>
