<script>
  import { api } from "./api.js";
  import { route, aller } from "./route.svelte.js";
  import Recherche from "./Recherche.svelte";
  import Liste from "./Liste.svelte";
  import Fiche from "./Fiche.svelte";
  import Nouveau from "./Nouveau.svelte";
  import Essais from "./Essais.svelte";
  import { petitMarkdown, dateFr } from "./format.js";
  import { univers, choisirUnivers } from "./univers.svelte.js";

  let etat = $state(null);
  let types = $state([]);
  let ouverts = $state({});
  let synchro = $state({ message: "", erreur: "" });
  let resultats = $state([]);
  let corbeille = $state([]);
  let quitter = $state("");  // "" | "confirmer" | "arrete"
  let version = $state(0);   // change quand la base a été mise à jour : la page se recharge
  let demarrage = $state(true);  // récupération de l'ouverture : la page attend qu'elle finisse
  let suivi = false;
  let listeUnivers = $state([]);
  api.univers().then((u) => (listeUnivers = u)).catch(() => {});
  let universCharge = univers.choix;
  $effect(() => {
    const u = univers.choix;
    if (u !== universCharge) {
      universCharge = u; chargerTypes();
      if (route.page === "chercher" && route.param) api.chercher(route.param, undefined, u).then((r) => (resultats = r));
    }
  });
  let essais = $state(false);  // panneau « Essayer une PR » ouvert
  // retour d'une version d'essai (bouton « Fermer l'essai ») : on l'arrête et on efface sa copie
  if (new URLSearchParams(location.search).has("fermer-essai")) {
    history.replaceState(null, "", location.pathname + location.hash);
    api.fermerEssai().then(async () => {
      synchro.message = "Version d'essai fermée : tu es revenu à la version normale.";
      try { etat = await api.etat(); } catch {}
    })
      .catch((e) => (synchro.erreur = "Fermeture de l'essai : " + e.message));
  }
  let codeServeur = null;  // empreinte du code du serveur : si elle change (mise à jour), on recharge

  async function chargerTypes() {
    try { types = await api.types(univers.choix); } catch (e) {
      // univers disparu (renommé ailleurs…) : on revient à tous les univers
      if (univers.choix && /univers inconnu/.test(e.message)) { choisirUnivers(""); return chargerTypes(); }
      types = [];
    }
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
      if (t.erreur) synchro.erreur = (etat.voyant?.couleur === "rouge" && etat.voyant.detail) || t.erreur;  // détail complet au survol du voyant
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
    if (etat.version && codeServeur && etat.version !== codeServeur) { location.reload(); return; }
    codeServeur ??= etat.version;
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
    if (route.page === "chercher" && route.param) api.chercher(route.param, undefined, univers.choix).then((r) => (resultats = r));
  });
  function rafraichir() {
    chargerTypes();
    api.corbeille().then((r) => (corbeille = r)).catch(() => {});
    api.etat().then((e) => { if (!suivi) etat = e; }).catch(() => {});
  }
  window.addEventListener("omnipotent:change", rafraichir);
  $effect(() => {
    route.page; route.param;
    if (!demarrage) api.corbeille().then((r) => (corbeille = r)).catch(() => {});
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
    <p>Tu peux fermer cet onglet. Pour reprendre : double-cliquer sur le raccourci « omnipotent » (ou sur omnipotent.bat).</p>
  </div>
{:else}
{#if etat?.essai}
  <div class="bandeau-essai">
    🧪 <strong>Version d'essai : PR #{etat.essai.numero}</strong>{etat.essai.titre ? " — " + etat.essai.titre : ""}.
    Tes changements ne seront pas gardés (copie de ta base, rien n'est synchronisé).
    <a class="bouton" href={etat.essai.retour + "?fermer-essai=1"}>Fermer l'essai et revenir</a>
    {#if etat.essai.a_tester?.length}
      <details class="a-tester" open>
        <summary>À tester</summary>
        {#each etat.essai.a_tester as r}
          <div class="rubrique">
            {#if etat.essai.a_tester.length > 1}<div class="source">{r.source} :</div>{/if}
            {@html petitMarkdown(r.texte)}
          </div>
        {/each}
      </details>
    {:else}
      <span class="discret">(La PR ne dit pas quoi tester : pas de rubrique « À tester » sur GitHub.)</span>
    {/if}
  </div>
{/if}
{#if essais}<Essais onfermer={() => (essais = false)} />{/if}
<div class="cadre">
  <aside>
    <a class="logo" href="#/"><img src="/logo.svg" alt="" />omnipotent</a>
    {#if listeUnivers.length}
      <label class="choix-univers" title="N'afficher que les fiches de cet univers (et de ses sous-univers) : comptes, listes, recherche">
        <span>{listeUnivers.some((u) => u.parente || u.a_part) ? "Ligne temporelle" : "Univers"}</span>
        <select value={univers.choix} onchange={(e) => choisirUnivers(e.currentTarget.value)}>
          <option value="">Tout</option>
          {#each listeUnivers as u}<option value={u.libelle}>{"\u00a0\u00a0".repeat(u.profondeur)}{u.libelle}</option>{/each}
          <option value="(sans univers)">(sans univers)</option>
        </select>
      </label>
      {@const ligne = listeUnivers.find((u) => u.libelle === univers.choix)}
      {#if ligne?.parente}
        <p class="ligne-temporelle discret" title="Ligne temporelle : ses propres fiches, plus celles de sa ligne parente qui commencent avant la divergence (ou n'ont pas de date), marquées « hérité »">
          Hérite de {ligne.parente}{ligne.divergence ? ` avant le ${dateFr(ligne.divergence)}` : " (date de divergence à fixer : seulement ses fiches sans date)"}</p>
      {:else if ligne?.a_part}
        <p class="ligne-temporelle discret" title="Ligne à part : ses fiches ne se mélangent pas à l'univers au-dessus, et elle n'hérite de rien">Ligne à part</p>
      {/if}
    {/if}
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
      {#if corbeille.length}
        <div class="type corbeille-lien">
          <span class="pli"></span>
          <a href="#/corbeille" class:actif={route.page === "corbeille"}>🗑 Corbeille</a>
          <span class="discret">{corbeille.length}</span>
        </div>
      {/if}
    </nav>
  </aside>

  <div class="principal-zone">
    <header class="barre">
      <Recherche placeholder="Chercher une fiche… (Entrée : tous les résultats)" autofocus parUnivers
                 onchoisir={(r) => aller("objet", r.id)} onvalider={(t) => aller("chercher", t)} />
      <button onclick={() => aller("nouveau")}>+ Nouvelle fiche</button>
      {#if etat?.synchro}
        <div class="synchro">
          <button onclick={synchroniser} disabled={etat.travail?.en_cours}
                  title="Envoyer mes changements et récupérer ceux faits ailleurs (cloud)">⇅ Synchroniser</button>
          {#if etat.voyant}
            {@const v = etat.voyant}
            <span class={"voyant " + v.couleur}
                  title={[v.detail, v.complet && v.complet !== v.detail ? v.complet : ""].filter(Boolean).join("\n\n")}>
              <span class="pastille" aria-hidden="true"></span>
              {#if v.couleur === "en-cours"}Synchronisation… {etat.travail.etape}
              {:else}{v.texte + (v.le ? " à " + heure(v.le) : "")}{/if}
            </span>
          {:else if etat.travail?.en_cours}<span class="discret">Synchronisation… {etat.travail.etape}</span>{/if}
        </div>
      {/if}
      {#each etat?.presences ?? [] as p (p.poste)}
        <span class="presence" title={`Marque posée à ${heure(p.depuis)}, dernier signe de vie à ${heure(p.vu_le)}. Éviter de modifier les mêmes fiches en même temps.`}>
          {p.poste === "cloud" ? "☁" : "🖥"} {p.libelle} depuis {heure(p.depuis)}</span>
      {/each}
      {#if etat}<span class="discret">auteur : {etat.auteur}</span>{/if}
      {#if etat?.essais}
        {#if etat.essais.statut === "lance"}
          <a class="bouton" href={etat.essais.url} title="Une version d'essai tourne : la rouvrir">🧪 Essai PR #{etat.essais.numero} en cours</a>
          <button onclick={async () => { try { await api.fermerEssai(); etat = await api.etat(); } catch (e) { synchro.erreur = e.message; } }}
                  title="Arrêter la version d'essai et effacer sa copie de la base">Arrêter l'essai</button>
        {:else}
          <button onclick={() => (essais = true)} title="Ouvrir la version d'une PR sur une copie de la base, avant de la fusionner">🧪 Essayer une PR</button>
        {/if}
      {/if}
      {#if etat?.quitter && !etat?.essai}<button class="quitter" onclick={() => demanderQuitter()} title="Arrêter omnipotent">Quitter</button>{/if}
    </header>
    {#if quitter === "confirmer"}
      <p class="erreur">Pas encore synchronisé{etat?.en_attente ? ` : ${etat.en_attente}` : ""}. C'est enregistré sur ce PC, mais ne sera
        pas visible dans le cloud tant que ce n'est pas synchronisé.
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
      {:else if route.page === "corbeille"}
        <h1>Corbeille</h1>
        <p class="discret">Fiches supprimées : masquées partout, gardées avec leur historique et leurs liens.
          Ouvrir une fiche pour la restaurer.</p>
        <ul class="resultats">
          {#each corbeille as r (r.id)}<li><a href={"#/objet/" + r.id}>{r.nom}</a> <span class="discret">{r.type} · supprimée le {r.supprime_le.slice(0, 10)}</span></li>{/each}
        </ul>
        {#if !corbeille.length}<p class="discret">La corbeille est vide.</p>{/if}
      {:else if route.page === "chercher"}
        <h1>Résultats pour « {route.param} »</h1>
        <ul class="resultats">
          {#each resultats as r (r.id)}<li><a href={"#/objet/" + r.id}>{r.nom}</a> <span class="discret">{r.type}</span>{#if r.herite} <span class="badge herite" title={`Visible ici par héritage de la ligne « ${r.herite} »`}>hérité</span>{/if}</li>{/each}
        </ul>
        {#if !resultats.length}<p class="discret">Aucun résultat.</p>{/if}
      {:else}
        <h1>Bienvenue</h1>
        <p>Choisir un type à gauche, ou chercher une fiche en haut.</p>
        {#if etat?.synchro}<p class="discret">Les changements sont synchronisés avec le cloud automatiquement toutes les quelques minutes, et à la demande avec « Synchroniser ».</p>{/if}
      {/if}
    </main>
  </div>
</div>
{/if}
