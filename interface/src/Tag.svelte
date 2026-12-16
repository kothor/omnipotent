<script>
  // Page d'un tag (mode « Tags ») : les tags qu'il ENTRAÎNE (ce qui reçoit ce tag reçoit aussi ceux-là ; sens
  // unique, ↔ quand c'est aussi vrai en retour). Même présentation que la bande « Tags » d'un modèle : « + Ajouter »
  // en haut, une pastille par tag, × pour retirer ; rien n'est écrit avant « Enregistrer » (Kothor, 16/12).
  // Un axe (Nature, Sorte…) s'affiche comme un tag parent, en lecture (il n'a pas de règles à lui).
  import { api } from "./api.js";
  import Recherche from "./Recherche.svelte";
  let { id } = $props();
  let t = $state(null);
  let erreur = $state("");
  let message = $state("");
  let envoi = $state(false);
  let attente = $state({});    // id du tag entraîné → "obligatoire" (ajouté) ou null (retiré)
  let noms = $state({});       // id → nom, pour les tags ajoutés
  let tousTags = $state([]);
  api.tag(id).then((x) => (t = x)).catch((e) => (erreur = e.message));
  api.tags().then((tg) => (tousTags = tg.filter((x) => !x.axe))).catch(() => {});
  const n = (x) => x.toLocaleString("fr");
  const lien = (tid) => "#/tag/" + encodeURIComponent(tid);

  // ce que la bande montre : l'enregistré, moins les retirés, plus les ajoutés (marqués « à enregistrer »)
  const entraine = $derived.by(() => {
    if (!t?.entraine) return [];
    const res = t.entraine.filter((e) => attente[e.id] !== null).map((e) => ({ ...e }));
    for (const [cle, r] of Object.entries(attente)) {
      if (r !== null && !t.entraine.some((e) => e.id === cle)) {
        res.push({ id: cle, libelle: noms[cle] ?? cle, enAttente: true, double: (t.retour ?? []).includes(cle) });
      }
    }
    return res;
  });
  const nAttente = $derived(Object.keys(attente).length);
  // à l'ajout, on ne précise le sens que s'il y a déjà un lien (l'autre tag entraîne celui-ci : ↔) (Kothor, 16/12)
  const sensDe = (double) => (double ? "↔ dans les deux sens" : "→ sens unique");
  const sens = (e) => (e.enAttente ? (e.double ? "↔ dans les deux sens · à enregistrer" : "ajouté, à enregistrer") : sensDe(e.double));

  function retirer(cle) {
    const a = { ...attente };
    if (t.entraine.some((e) => e.id === cle)) a[cle] = null; else delete a[cle];
    attente = a; message = ""; erreur = "";
  }
  function ajouter(c) {
    noms = { ...noms, [c.cle]: c.nom };
    attente = { ...attente, [c.cle]: "obligatoire" };
    message = ""; erreur = "";
  }
  function resume() {
    return Object.entries(attente).map(([cle, r]) => {
      const nom = t.entraine.find((e) => e.id === cle)?.libelle ?? noms[cle] ?? cle;
      return r === null ? `${nom} retiré` : `${nom} ajouté`;
    });
  }
  async function enregistrer() {
    envoi = true; erreur = "";
    try {
      t = await api.enregistrerTag(id, { tags: { ...attente } });
      attente = {}; message = "Enregistré.";
    } catch (e) { erreur = e.message; }
    envoi = false;
  }
  // « + Ajouter un tag entraîné » : même champ à suggestions que pour ajouter un lien (Recherche.svelte)
  function chercherAjout(texte) {
    const q = texte.toLocaleLowerCase("fr");
    // dans les suggestions : le sens qu'aurait le lien, et un tag déjà entraîné est grisé
    const deja = new Set(entraine.map((e) => e.id));
    const retour = new Set(t.retour ?? []);
    return tousTags.filter((x) => x.id !== id && x.libelle.toLocaleLowerCase("fr").includes(q)).slice(0, 12)
      .map((x) => deja.has(x.id)
        ? { cle: x.id, nom: x.libelle, quoi: "déjà entraîné", raison: "Déjà entraîné par ce tag" }
        : { cle: x.id, nom: x.libelle, quoi: retour.has(x.id) ? "↔ dans les deux sens" : "" });
  }
</script>

<section class="detail-objet">
{#if erreur && !t}<p class="erreur">{erreur}</p>
{:else if t}
  <p class="discret chemin-objet">Tag{#each t.chemin as c, i (i)}&nbsp;› <a href={lien(c.id)}>{c.libelle}</a>{/each}</p>
  <h1>{t.libelle}</h1>
  <p class="discret">{n(t.fiches)} fiche{t.fiches > 1 ? "s" : ""} (classées ainsi, ou d'un modèle qui le rend obligatoire){#if t.definition}&nbsp;· {t.definition}{/if}</p>
  {#if t.sous_tags.length}
    <p class="sous-tags">Tags dessous : {#each t.sous_tags as s, i (s.id)}{i ? ", " : ""}<a href={lien(s.id)}>{s.libelle}</a>{/each}</p>
  {/if}
  {#if t.axe}
    <!-- un axe n'a pas de règles à lui : on règle ses tags un par un -->
    <p class="discret">Tag parent : ses règles se posent sur chacun des tags dessous.</p>
  {:else}
    <section class="tags-modele">
      <h3>Entraîne <span class="discret">Ce qui reçoit « {t.libelle} » reçoit aussi ces tags.</span></h3>
      <div class="ajout-tag">
        <Recherche placeholder="+ Ajouter un tag entraîné…" source={chercherAjout} onchoisir={ajouter} />
      </div>
      {#if entraine.length}
        <ul>
          {#each entraine as e (e.id)}
            <!-- le tag entraîné ici (vert, retirable), puis ceux qu'il entraîne à son tour, collés (bleus) -->
            <li class="chaine">
              <div class="tag-modele propre" class:en-attente={e.enAttente}><span class="nom-tag">{e.libelle}<button class="lien retirer-tag" disabled={envoi} title="Ne plus l'entraîner" onclick={() => retirer(e.id)}>×</button></span>
                <span class="origine-tag">{sens(e)}</span></div>
              {#each e.suite ?? [] as s (s.id)}
                <div class="tag-modele entraine"><span class="nom-tag">{s.libelle}</span>
                  <span class="origine-tag">🔒 entraîné par « {s.par} »</span></div>
              {/each}
            </li>
          {/each}
        </ul>
      {:else}<p class="discret vide">Aucun tag.</p>{/if}
    </section>
    <!-- en lecture (Kothor, 16/12) : du simple texte, pour ne pas ressembler au bloc « Entraîne » -->
    <div class="lecture-tag">
      <h4>Entraîné par</h4>
      <p>{#if t.entraine_par.length}{#each t.entraine_par as e, i (e.id)}{i ? ", " : ""}{e.libelle}{e.double ? " ↔" : ""}{/each}{:else}<span class="discret">Aucun tag.</span>{/if}</p>
    </div>
    <div class="lecture-tag">
      <h4>Modèles qui l'ont obligatoire</h4>
      <p>{#if t.obligatoire_dans.length}{t.obligatoire_dans.join(", ")} <span class="discret">(et leurs sous-modèles ; se règle sur la page du modèle)</span>{:else}<span class="discret">Aucun modèle.</span>{/if}</p>
    </div>
    <div class="barre-edition barre-modele" class:a-enregistrer={nAttente > 0}>
      <span class="discret" class:erreur={!!erreur}>{#if envoi}Enregistrement…{:else if erreur}Pas enregistré : {erreur}{:else if nAttente}À enregistrer : {resume().join(", ")}{:else if message}{message}{:else}Aucun changement pour l'instant{/if}</span>
      <button class="principal" disabled={!nAttente || envoi} onclick={enregistrer}>Enregistrer</button>
      <button disabled={!nAttente || envoi} onclick={() => { attente = {}; erreur = ""; }}>Annuler</button>
    </div>
  {/if}
{:else}<p class="discret">Chargement…</p>{/if}
</section>
