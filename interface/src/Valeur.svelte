<script>
  // Page d'une valeur (mode « Valeurs »), mise en page comme un modèle. Une liste de tags se règle ici : ses choix
  // (tags pris un par un, jamais deux qui ne vont pas ensemble : grisés dans la recherche, avec la raison), combien
  // une fiche en choisit (au moins / au plus) ; rien n'est écrit avant « Enregistrer ». En lecture, un seul jeu de blocs
  // « Présence » : les autres tags (déduits des choix) et les modèles (réglés sur la page de chaque modèle).
  import { api } from "./api.js";
  import BlocsRegles from "./BlocsRegles.svelte";
  import Recherche from "./Recherche.svelte";
  let { code } = $props();
  let v = $state(null);
  let erreur = $state("");
  let message = $state("");
  let envoi = $state(false);
  let choix = $state([]);      // [{id, libelle, sous}] : la liste telle qu'à l'écran
  let auMoins = $state(0);
  let auPlus = $state("");     // "" : pas de limite
  let tousTags = $state([]);
  let axes = $state({});       // id de l'axe → libellé
  const n = (x) => x.toLocaleString("fr");
  const lienTag = (id) => "#/tag/" + encodeURIComponent(id);
  const AIDES = { obligatoire: "Toujours avec cette valeur.", facultatif: "Peut aller avec cette valeur.",
                  interdit: "Jamais avec cette valeur." };

  function charger(x) {
    v = x;
    if (x.liste) {
      choix = x.liste.tags.map((t) => ({ ...t }));
      auMoins = x.liste.au_moins; auPlus = x.liste.au_plus ?? "";
    }
  }
  api.valeur(code).then(charger).catch((e) => (erreur = e.message));
  api.tags().then((tg) => {
    tousTags = tg.filter((x) => !x.axe);
    axes = Object.fromEntries(tg.filter((x) => x.axe).map((x) => [x.id, x.libelle]));
  });

  const changements = $derived.by(() => {
    if (!v?.liste) return [];
    const avant = v.liste.tags.map((t) => t.id), apres = choix.map((t) => t.id);
    const res = [];
    for (const t of choix) if (!avant.includes(t.id)) res.push(`${t.libelle} ajouté`);
    for (const t of v.liste.tags) if (!apres.includes(t.id)) res.push(`${t.libelle} retiré`);
    if (Number(auMoins || 0) !== v.liste.au_moins) res.push(`au moins ${auMoins || 0}`);
    if (String(auPlus ?? "") !== String(v.liste.au_plus ?? "")) res.push(`au plus ${auPlus === "" || auPlus === null ? "∞" : auPlus}`);
    return res;
  });
  const nouveaux = $derived(new Set(v?.liste ? choix.map((t) => t.id).filter((id) => !v.liste.tags.some((t) => t.id === id)) : []));

  // un tag qui ne va pas avec un des choix (à l'écran, enregistrés ou non) est grisé, avec la raison
  function chercherTag(texte) {
    const q = texte.toLocaleLowerCase("fr");
    const deja = new Set(choix.map((t) => t.id));
    const nom = Object.fromEntries(tousTags.map((x) => [x.id, x.libelle]));
    const excl = v.liste.exclusions;
    return tousTags.filter((x) => !deja.has(x.id) && x.libelle.toLocaleLowerCase("fr").includes(q)).slice(0, 12)
      .map((x) => {
        const contre = choix.find((c) => excl[c.id]?.[x.id]);
        const sous = nom[x.parent] ?? axes[x.parent] ?? "—";
        return { cle: x.id, nom: x.libelle, sous,
          quoi: `tag, sous ${sous}${contre ? " · ne va pas avec " + contre.libelle : ""}`,
          raison: contre ? excl[contre.id][x.id] : null };
      });
  }
  function ajouter(c) {
    choix = [...choix, { id: c.cle, libelle: c.nom, sous: c.sous }];
    message = ""; erreur = "";
  }
  function retirer(id) { choix = choix.filter((t) => t.id !== id); message = ""; erreur = ""; }
  function annuler() { charger(v); erreur = ""; }
  async function enregistrer() {
    envoi = true; erreur = "";
    try {
      charger(await api.reglerListe(code, { tags: choix.map((t) => t.id), au_moins: Number(auMoins || 0),
        au_plus: auPlus === "" || auPlus === null ? null : Number(auPlus) }));
      message = "Enregistré.";
    } catch (e) { erreur = e.message; }
    envoi = false;
  }
</script>

<section class="detail-objet">
{#if erreur && !v}<p class="erreur">{erreur}</p>
{:else if v}
  <p class="discret chemin-objet">Valeur</p>
  <h1>{v.libelle} <span class="type-valeur">{v.type}</span></h1>
  {#if v.liste}
    <p class="discret">{n(v.fiches)} fiche{v.fiches > 1 ? "s" : ""} ont un de ces tags</p>
    <h2 class="titre-blocs">Choix <span class="discret">Les tags qu'une fiche peut choisir dans cette liste.</span></h2>
    <section class="choix-liste">
      {#each choix as t (t.id)}
        <div class="ligne-objet" class:en-attente={nouveaux.has(t.id)} style:grid-template-columns="minmax(160px, 1fr) minmax(70px, 220px) 28px">
          <span class="nom"><a href={lienTag(t.id)}>{t.libelle}</a><span class="nature-objet tag">tag</span></span>
          <span class="discret">{nouveaux.has(t.id) ? "à enregistrer" : "sous " + t.sous}</span>
          <button class="lien retirer-regle" title="Retirer de la liste" onclick={() => retirer(t.id)}>×</button>
        </div>
      {:else}<p class="discret vide">Aucun tag pour l'instant : en ajouter un ci-dessous.</p>{/each}
    </section>
    <div class="ajout-tag">
      <Recherche placeholder="Ajouter un tag à la liste…" source={chercherTag} onchoisir={ajouter} />
    </div>
    <p class="bornes-liste">Par fiche :
      <label>au moins <input type="number" min="0" bind:value={auMoins} /></label>
      <label>au plus <input type="number" min="1" placeholder="∞" bind:value={auPlus} /></label>
      <span class="discret">{auPlus === 1 || auPlus === "1" ? "un seul choix : ces tags s'excluent sur une fiche" : ""}</span>
    </p>
    <div class="barre-edition barre-modele" class:a-enregistrer={changements.length > 0}>
      <span class="discret" class:erreur={!!erreur}>{#if envoi}Enregistrement…{:else if erreur}Pas enregistré : {erreur}{:else if changements.length}À enregistrer : {changements.join(", ")}{:else if message}{message}{:else}Aucun changement pour l'instant{/if}</span>
      <button class="principal" disabled={!changements.length || envoi} onclick={enregistrer}>Enregistrer</button>
      <button disabled={!changements.length || envoi} onclick={annuler}>Annuler</button>
    </div>
  {:else}
    <p class="discret">{n(v.fiches)} fiche{v.fiches > 1 ? "s" : ""} ont cette valeur</p>
  {/if}
  <!-- un seul jeu de blocs « Présence » (Kothor, 16/12 : pareil partout) : les autres tags (déduits des choix, pour
       une liste) et les modèles (réglés sur la page de chaque modèle), leur nature sur chaque ligne -->
  <BlocsRegles titre="Présence" entetes={["D'où ça vient", "Au plus", "Fiches qui l'ont"]}
    aides={AIDES} vide="Aucun."
    lignes={[
      ...(v.liste?.presence ?? []).map((p) => ({ cle: p.id, libelle: p.libelle, href: lienTag(p.id), regle: p.regle,
        nature: "tag", colonnes: [p.raison, "", ""] })),
      ...v.modeles.map((m) => ({ cle: "modele:" + m.type, libelle: m.type, href: "#/modele/" + encodeURIComponent(m.type),
        regle: m.regle, verrouillee: m.verrouillee, nature: "modèle",
        colonnes: [m.libelle_champ !== v.libelle ? `réglée sur le modèle, nommée « ${m.libelle_champ} »` : "réglée sur le modèle",
          m.maximum ?? "∞", `${n(m.fiches_qui_ont)} / ${n(m.fiches)}`] })),
    ]} />
  <p class="discret">En lecture : la présence dans un modèle se règle sur la page du modèle{#if v.liste}{" ; "}celle des
    autres tags se déduit des choix (obligatoire : tous les choix l'exigent ; interdit : tous l'excluent ; sinon
    selon le choix){/if}.</p>
{:else}<p class="discret">Chargement…</p>{/if}
</section>
