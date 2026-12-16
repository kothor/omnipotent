<script>
  // Page d'un tag (mode « Tags ») : les tags qu'il ENTRAÎNE (ce qui reçoit ce tag, fiche ou modèle, reçoit aussi
  // ceux-là ; sens unique, ↔ quand c'est aussi vrai en retour) se modifient ici : « + Ajouter » en haut du bloc,
  // × pour retirer, rien n'est écrit avant « Enregistrer ». En lecture, plus bas : les tags qui l'entraînent, et
  // les modèles qui l'ont obligatoire (ça se règle sur la page du modèle). Kothor, 16/12.
  // Un axe (Nature, Sorte…) s'affiche comme un tag parent, en lecture (il n'a pas de règles à lui).
  import { api } from "./api.js";
  import Recherche from "./Recherche.svelte";
  let { id } = $props();
  let t = $state(null);
  let erreur = $state("");
  let message = $state("");
  let envoi = $state(false);
  let attente = $state({});    // id du tag entraîné → "obligatoire" (ajouté) ou null (retiré)
  let noms = $state({});       // id → libellé, pour les tags ajoutés
  let tousTags = $state([]);
  let tousAxes = $state([]);
  let tousModeles = $state([]);
  api.tag(id).then((x) => (t = x)).catch((e) => (erreur = e.message));
  const n = (x) => x.toLocaleString("fr");
  const lien = (tid) => "#/tag/" + encodeURIComponent(tid);
  const lienModele = (code) => "#/modele/" + encodeURIComponent(code);

  // ce que le bloc montre : l'enregistré, moins les retirés, plus les ajoutés (marqués « à enregistrer »)
  const entraine = $derived.by(() => {
    if (!t?.entraine) return [];
    const res = t.entraine.filter((e) => attente[e.id] !== null).map((e) => ({ ...e }));
    const retour = new Set((t.entraine_par ?? []).map((e) => e.id));
    for (const [cle, r] of Object.entries(attente)) {
      if (r !== null && !t.entraine.some((e) => e.id === cle)) {
        res.push({ id: cle, libelle: noms[cle] ?? cle, double: retour.has(cle), fiches: null, enAttente: true });
      }
    }
    return res;
  });
  const nAttente = $derived(Object.keys(attente).length);

  function retirer(cle) {
    const a = { ...attente };
    if (t.entraine.some((e) => e.id === cle)) a[cle] = null; else delete a[cle];
    attente = a; message = ""; erreur = "";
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
  // les tags, chargés une fois ; recherche dans les noms
  api.tags().then((tg) => { tousTags = tg.filter((x) => !x.axe); tousAxes = tg.filter((x) => x.axe); });
  function chercherAjout(texte) {
    const q = texte.toLocaleLowerCase("fr");
    const deja = new Set(entraine.map((e) => e.id).concat([id]));
    const nomTag = Object.fromEntries(tousTags.concat(tousAxes).map((x) => [x.id, x.libelle]));
    const md = tousModeles.filter((x) => !deja.has("modele:" + x.code) && x.libelle.toLocaleLowerCase("fr").includes(q))
      .map((x) => {
        const imp = t.imposes?.[x.code];
        const deja_ = imp ? `déjà ${imp.regle === "obligatoire" ? "obligatoire" : "interdit"}, hérité de ${imp.par}` : "";
        return { cle: "modele:" + x.code, nom: x.libelle,
          quoi: `modèle${x.parent ? ", sous " + x.parent : ""}${deja_ ? " · " + deja_ : ""}`,
          raison: imp ? `Déjà ${imp.regle === "obligatoire" ? "obligatoire" : "interdit"} : hérité de « ${imp.par} » (à changer sur « ${imp.par} »)` : null };
      });
    const tg = tousTags.filter((x) => !deja.has(x.id) && x.libelle.toLocaleLowerCase("fr").includes(q))
      .map((x) => ({ cle: x.id, nom: x.libelle, quoi: `tag, sous ${nomTag[x.parent] ?? "—"}` }));
    return [...md, ...tg].slice(0, 12);
  }
  function ajouter(c) {
    noms = { ...noms, [c.cle]: c.nom };
    attente = { ...attente, [c.cle]: "obligatoire" };
    message = ""; erreur = "";
  }
</script>

<section class="detail-objet">
{#if erreur && !t}<p class="erreur">{erreur}</p>
{:else if t}
  <p class="discret chemin-objet">Tag{#each t.chemin as c, i (i)}&nbsp;› <a href={lien(c.id)}>{c.libelle}</a>{/each}</p>
  <h1>{t.libelle}<span class="type-valeur nature-tag">tag</span></h1>
  <p class="discret">{n(t.fiches)} fiche{t.fiches > 1 ? "s" : ""} (classées ainsi, ou d'un modèle qui le donne d'office){#if t.definition}&nbsp;· {t.definition}{/if}</p>
  {#if t.sous_tags.length}
    <p class="sous-tags">Tags dessous : {#each t.sous_tags as s, i (s.id)}{i ? ", " : ""}<a href={lien(s.id)}>{s.libelle}</a>{/each}</p>
  {/if}
  {#if t.axe}
    <!-- un axe n'a pas de règles à lui : on règle ses tags un par un -->
    <p class="discret">Tag parent : ses règles se posent sur chacun des tags dessous.</p>
  {:else}
    <section class="bloc-regle obligatoire bloc-entraine">
      <h3>Entraîne <span class="discret">Ce qui reçoit « {t.libelle} » reçoit aussi ces tags.</span></h3>
      <div class="ajout-tag">
        <Recherche placeholder="+ Ajouter un tag entraîné…" source={chercherAjout} onchoisir={ajouter} />
      </div>
      {#if entraine.length}
        <div class="ligne-objet entete discret ligne-entraine"><span>Tag</span><span>Sens</span><span class="nombre">Fiches</span><span></span></div>
        {#each entraine as e (e.id)}
          <div class="ligne-objet ligne-entraine" class:en-attente={e.enAttente}>
            <span class="nom"><a href={lien(e.id)}>{e.libelle}</a><span class="nature-objet tag">tag</span></span>
            <span class="discret">{e.double ? "↔ dans les deux sens" : "→ sens unique"}{e.enAttente ? " · à enregistrer" : ""}</span>
            <span class="nombre">{e.fiches === null ? "" : n(e.fiches)}</span>
            <button class="lien retirer-regle" title="Ne plus l'entraîner" onclick={() => retirer(e.id)}>×</button>
          </div>
        {/each}
      {:else}<p class="discret vide">Aucun tag.</p>{/if}
    </section>
    <div class="lecture-objet">
      <h4>Entraîné par</h4>
      {#if t.entraine_par.length}
        <p>{#each t.entraine_par as e, i (e.id)}{i ? " · " : ""}<a href={lien(e.id)}>{e.libelle}</a><span class="nature-objet tag">tag</span> {e.double ? "↔" : "→"}{/each}</p>
        <p class="note">Se règle sur la page de chacun de ces tags.</p>
      {:else}<p class="discret">Aucun tag.</p>{/if}
    </div>
    <div class="lecture-objet">
      <h4>Modèles qui l'ont obligatoire</h4>
      {#if t.obligatoire_dans.length}
        <p>{#each t.obligatoire_dans as m, i (m.type)}{i ? " · " : ""}<a href={lienModele(m.type)}>{m.type}</a><span class="nature-objet">modèle</span> <span class="discret">{n(m.fiches)}</span>{/each}</p>
        <p class="note">Ses fiches et ses sous-modèles l'ont d'office. Se règle sur la page de chaque modèle.</p>
      {:else}<p class="discret">Aucun modèle.</p>{/if}
    </div>
    <div class="barre-edition barre-modele" class:a-enregistrer={nAttente > 0}>
      <span class="discret" class:erreur={!!erreur}>{#if envoi}Enregistrement…{:else if erreur}Pas enregistré : {erreur}{:else if nAttente}À enregistrer : {resume().join(", ")}{:else if message}{message}{:else}Aucun changement pour l'instant{/if}</span>
      <button class="principal" disabled={!nAttente || envoi} onclick={enregistrer}>Enregistrer</button>
      <button disabled={!nAttente || envoi} onclick={() => { attente = {}; erreur = ""; }}>Annuler</button>
    </div>
  {/if}
{:else}<p class="discret">Chargement…</p>{/if}
</section>
