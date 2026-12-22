<script>
  import { nombre } from "./format.js";
  // Page d'un tag (mode « Tags ») : les tags qu'il ENTRAÎNE (ce qui reçoit ce tag reçoit aussi ceux-là ; sens
  // unique, ↔ quand c'est aussi vrai en retour). Même présentation que la bande « Tags » d'un modèle : « + Ajouter »
  // en haut, une pastille par tag, × pour retirer ; rien n'est écrit avant « Enregistrer » (Kothor, 16/12).
  // Un axe (Nature, Sorte…) s'affiche comme un tag parent, en lecture (il n'a pas de règles à lui).
  import { api } from "./api.js";
  import Recherche from "./Recherche.svelte";
  import ChaineTags from "./ChaineTags.svelte";
  import { chainesDepuis } from "./modeles.js";
  import { annoncerChangement, suivreChangements } from "./changements.js";
  import { basculerVers } from "./apercu.svelte.js";
  let { id, apercu = false } = $props();  // apercu : montré dans le panneau de droite
  let t = $state(null);
  let erreur = $state("");
  let message = $state("");
  let envoi = $state(false);
  let attente = $state({});    // id du tag entraîné → "obligatoire" (ajouté) ou null (retiré)
  let noms = $state({});       // id → nom, pour les tags ajoutés
  let tousTags = $state([]);
  const chargerTag = () => api.tag(id).then((x) => { t = x; erreur = ""; }).catch((e) => (erreur = e.message));
  const chargerTags = () => api.tags().then((tg) => (tousTags = tg.filter((x) => !x.axe))).catch(() => {});  // pour l'ajout seulement
  chargerTag();
  chargerTags();
  const n = nombre;
  const lien = (tid) => "#/tag/" + encodeURIComponent(tid);

  // ce que la bande montre (Kothor, 16/12) : chaque tag entraîné ici (vert, retirable), suivi des tags qu'il entraîne
  // à son tour, collés (bleus ; point vert : aussi entraîné directement par ce tag) ; puis les ajouts en attente,
  // avec ce qu'ils entraîneront
  // qui entraîne quoi (tous les tags) : les chaînes se recalculent avant d'enregistrer
  let graphe = $state(null);
  const chargerGraphe = () => api.entrainements().then((g) => (graphe = g)).catch(() => {});
  chargerGraphe();
  // un enregistrement ailleurs (aperçu, page, modèle…) : le tag se recharge sur place ; les ajouts et retraits pas
  // encore enregistrés (attente) sont gardés (Kothor, 18/12)
  const moi = {};
  $effect(() => suivreChangements(moi, () => { chargerTag(); chargerTags(); chargerGraphe(); }));
  const lignes = $derived((t?.entraine ?? []).flatMap((e) => [
    { id: e.id, libelle: e.libelle, niveau: 0, propre: true },
    ...(e.suite ?? []).map((x) => ({ id: x.id, libelle: x.libelle, niveau: x.niveau, propre: x.direct, entraine_par: x.par })),
  ]));
  const directs = $derived(new Set(lignes.filter((x) => x.propre).map((x) => x.id)));
  const chaines = $derived.by(() => {
    if (!t) return [];
    const retour = new Set(t.retour ?? []);
    let res;
    if (!graphe) {  // pas encore chargé : les chaînes telles que le serveur les a calculées
      res = [];
      for (const x of lignes) if (x.niveau && res.length) res.at(-1).push(x); else res.push([x]);
    } else {
      // les tags entraînés directement, après les changements en attente
      const poses = [...directs].filter((k) => attente[k] !== null).map((k) => ({ id: k, libelle: lignes.find((x) => x.id === k)?.libelle, propre: true }));
      for (const [k, r] of Object.entries(attente)) if (r === "obligatoire" && !directs.has(k)) poses.push({ id: k, libelle: lignes.find((x) => x.id === k)?.libelle ?? noms[k] ?? k, propre: true });
      // ce tag-ci entraîne déjà ceux-là : le graphe enregistré, moins ce qu'on retire ici, plus ce qu'on ajoute
      const g = { noms: graphe.noms, entraine: { ...graphe.entraine, [id]: poses.map((p) => p.id) } };
      res = chainesDepuis(poses, g, new Set(lignes.map((x) => x.id)), new Set(Object.keys(attente)), id);
    }
    // on ne précise le sens que s'il y a déjà un lien en retour (↔)
    return res.map((c) => c.map((x) => ({ ...x, double: retour.has(x.id) })));
  });
  const nAttente = $derived(Object.keys(attente).length);
  // à l'ajout, on ne précise le sens que s'il y a déjà un lien (l'autre tag entraîne celui-ci : ↔) (Kothor, 16/12)
  const sensDe = (double) => (double ? "↔ dans les deux sens" : "→ sens unique");
  function sens(x, attache) {
    if (x.apercu) return `sera entraîné par « ${x.entraine_par} »`;
    if (attache) {
      return `${x.propre ? "" : "🔒 "}entraîné par « ${x.entraine_par} »${x.propre ? " · aussi entraîné ici" : ""}${x.enAttente ? " · à enregistrer" : ""}`;
    }
    if (x.enAttente) return x.double ? "↔ dans les deux sens · à enregistrer" : "ajouté, à enregistrer";
    return sensDe(x.double);
  }
  // ajouter / retirer un tag entraîné directement par celui-ci (× sur le premier, point vert sur un suivant)
  function regler(cle, regle) {
    const a = { ...attente };
    if ((regle === "obligatoire") === directs.has(cle)) delete a[cle]; else a[cle] = regle;
    attente = a; message = ""; erreur = "";
  }
  const retirer = (cle) => regler(cle, null);
  function ajouter(c) {
    noms = { ...noms, [c.cle]: c.nom };
    regler(c.cle, "obligatoire");
  }
  function resume() {
    return Object.entries(attente).map(([cle, r]) => {
      const nom = lignes.find((e) => e.id === cle)?.libelle ?? noms[cle] ?? cle;
      return r === null ? `${nom} retiré` : `${nom} ajouté`;
    });
  }
  async function enregistrer() {
    envoi = true; erreur = "";
    try {
      t = await api.enregistrerTag(id, { tags: { ...attente } });
      attente = {}; message = "Enregistré.";
      chargerGraphe();
      annoncerChangement(moi);  // la page ou l'aperçu de l'autre côté se met à jour
    } catch (e) { erreur = e.message; }
    envoi = false;
  }
  // « + Ajouter un tag entraîné » : même champ à suggestions que pour ajouter un lien (Recherche.svelte)
  function chercherAjout(texte) {
    const q = texte.toLocaleLowerCase("fr");
    // dans les suggestions : le sens qu'aurait le lien, et un tag déjà entraîné est grisé
    const deja = directs;
    const retour = new Set(t.retour ?? []);
    return tousTags.filter((x) => !x.modele && x.id !== id && x.libelle.toLocaleLowerCase("fr").includes(q)).slice(0, 12)
      .map((x) => deja.has(x.id)
        ? { cle: x.id, nom: x.libelle, quoi: "déjà entraîné", raison: "Déjà entraîné par ce tag" }
        : { cle: x.id, nom: x.libelle, quoi: retour.has(x.id) ? "↔ dans les deux sens" : "" });
  }
</script>

<section class="detail-objet">
{#if erreur && !t}<p class="erreur">{erreur}</p>
{:else if t}
  <p class="discret chemin-objet">Tag</p>  <!-- plus de chemin : les tags n'ont plus de parent (Kothor, 17/12) -->
  <div class="titre-bascule">
    <h1>{t.libelle}</h1>
    {#if t.modele}<button class="bascule" onclick={() => basculerVers("modele", t.modele, apercu)}
      title="Ouvrir le modèle dont c'est le tag">Passer au modèle correspondant</button>
    {:else}<button class="bascule" disabled title="Ce tag n'est le tag d'aucun modèle">Pas de modèle correspondant</button>{/if}
  </div>
  <p class="discret">{n(t.fiches)} fiche{t.fiches > 1 ? "s" : ""} (classées ainsi, ou d'un modèle qui le rend obligatoire){#if t.definition}&nbsp;· {t.definition}{/if}</p>
  {#if t.sous_tags.length}
    <p class="sous-tags">Tags dessous : {#each t.sous_tags as s, i (s.id)}{i ? ", " : ""}<a href={lien(s.id)}>{s.libelle}</a>{/each}</p>
  {/if}
  {#if t.axe}
    <!-- un axe n'a pas de règles à lui : on règle ses tags un par un -->
    <p class="discret">Tag parent : ses règles se posent sur chacun des tags dessous.</p>
  {:else}
    <section class="tags-modele">
      <h2>Entraîne <span class="discret">Ce qui reçoit « {t.libelle} » reçoit aussi ces tags.</span></h2>
      <div class="ajout-tag">
        <Recherche placeholder="+ Ajouter un tag entraîné…" source={chercherAjout} onchoisir={ajouter} />
      </div>
      {#if chaines.length}
        <ul>
          {#each chaines as c (c[0].id)}
            <ChaineTags chaine={c} origine={sens} {envoi} titreRetirer="Ne plus l'entraîner"
              titrePoser="L'entraîner aussi directement : il restera si on retire le tag qui l'entraîne"
              titreDeposer="Ne plus l'entraîner directement (il reste entraîné)"
              onretirer={(x) => retirer(x.id)} onbasculer={(x) => regler(x.id, x.propre ? null : "obligatoire")} />
          {/each}
        </ul>
      {:else}<p class="discret vide">Aucun tag.</p>{/if}
    </section>
    <!-- en lecture (Kothor, 16/12) : du simple texte, pour ne pas ressembler au bloc « Entraîne » -->
    <div class="lecture-tag">
      <h2>Entraîné par</h2>
      <p>{#if t.entraine_par.length}{#each t.entraine_par as e, i (e.id)}{i ? ", " : ""}<a href={lien(e.id)}>{e.libelle}</a>{e.double ? " ↔" : ""}{/each}{:else}<span class="discret">Aucun tag.</span>{/if}</p>
    </div>
    <div class="lecture-tag">
      <h2>Modèles qui l'ont obligatoire</h2>
      <p>{#if t.obligatoire_dans.length}{#each t.obligatoire_dans as code, i (code)}{i ? ", " : ""}<a href={"#/modele/" + encodeURIComponent(code)}>{code}</a>{/each} <span class="discret">(et leurs sous-modèles ; se règle sur la page du modèle)</span>{:else}<span class="discret">Aucun modèle.</span>{/if}</p>
    </div>
    <div class="barre-edition barre-modele" class:a-enregistrer={nAttente > 0}>
      <span class="discret" class:erreur={!!erreur}>{#if envoi}Enregistrement…{:else if erreur}Pas enregistré : {erreur}{:else if nAttente}À enregistrer : {resume().join(", ")}{:else if message}{message}{:else}Aucun changement pour l'instant{/if}</span>
      <button class="principal" disabled={!nAttente || envoi} onclick={enregistrer}>Enregistrer</button>
      <button disabled={!nAttente || envoi} onclick={() => { attente = {}; erreur = ""; }}>Annuler</button>
    </div>
  {/if}
{:else}<p class="discret">Chargement…</p>{/if}
</section>
