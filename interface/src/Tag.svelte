<script>
  // Page d'un tag (mode « Tags »), mise en page comme un modèle : sa présence avec d'autres tags et dans les modèles,
  // ensemble dans les blocs Obligatoires / Facultatives / Interdites. La présence avec les autres tags se modifie
  // comme un modèle : glisser une ligne d'un bloc à l'autre, la retirer (×), ajouter un tag ; rien n'est écrit avant
  // « Enregistrer ». Les modèles sont en lecture (🔒) : ils se règlent sur la page du modèle (Kothor, 16/12). Deux
  // tags d'une même liste de tags ne peuvent pas s'exclure : le bloc Interdites leur est fermé.
  // Un axe (Nature, Sorte…) s'affiche comme un tag parent, en lecture (il n'a pas de règles à lui).
  import { api } from "./api.js";
  import BlocsRegles from "./BlocsRegles.svelte";
  import Recherche from "./Recherche.svelte";
  let { id } = $props();
  let t = $state(null);
  let erreur = $state("");
  let message = $state("");
  let envoi = $state(false);
  let attente = $state({});    // clé de ligne (id du tag, « modele:Code ») → règle voulue, null : retirée
  let noms = $state({});       // clé → libellé, pour les lignes ajoutées
  let tousTags = $state([]);
  let tousAxes = $state([]);
  api.tag(id).then((x) => (t = x)).catch((e) => (erreur = e.message));
  const n = (x) => x.toLocaleString("fr");
  const lien = (tid) => "#/tag/" + encodeURIComponent(tid);
  const lienModele = (code) => "#/modele/" + encodeURIComponent(code);
  const REGLE = { obligatoire: "obligatoire", facultatif: "facultatif", interdit: "interdit" };

  // tag → liste qu'il partage avec ce tag : ces deux-là ne peuvent pas s'exclure
  const memeListe = $derived(Object.fromEntries((t?.listes ?? []).flatMap((li) => li.autres.map((a) => [a, li.libelle]))));
  const refus = (cle) => memeListe[cle] ? { interdit: `pas interdit : les deux sont dans la liste « ${memeListe[cle]} »` } : null;
  const base = $derived(t ? [
    ...t.regles.map((r) => ({ cle: r.id, libelle: r.libelle, href: lien(r.id), regle: r.regle, nature: "tag",
      refuse: refus(r.id),
      colonnes: [r.pose_ici ? "posée sur ce tag" : `posée sur « ${r.libelle} » (vaut dans les deux sens)`] })),
    // en lecture : la présence d'un tag dans un modèle se règle sur la page du modèle
    ...t.modeles.map((m) => ({ cle: "modele:" + m.type, libelle: m.libelle, href: lienModele(m.type),
      regle: m.regle, nature: "modèle",
      verrou: `Se règle sur la page du modèle « ${m.type} »`
        + (m.impose ? ` (déjà ${m.impose.regle}, hérité de « ${m.impose.par} »)` : ""),
      colonnes: [m.impose ? `hérité de « ${m.impose.par} »` : "posée sur le modèle"] })),
  ] : []);
  const lignes = $derived.by(() => {
    const res = [];
    for (const l of base) {
      if (!(l.cle in attente)) { res.push(l); continue; }
      if (attente[l.cle] !== null) res.push({ ...l, regle: attente[l.cle], enAttente: true, colonnes: ["à enregistrer"] });
    }
    for (const [cle, regle] of Object.entries(attente)) {
      if (regle === null || base.some((l) => l.cle === cle)) continue;
      res.push({ cle, libelle: noms[cle] ?? cle, regle, enAttente: true, nature: "tag", refuse: refus(cle),
        href: lien(cle), colonnes: ["à enregistrer"] });
    }
    return res;
  });
  const nAttente = $derived(Object.keys(attente).length);

  function deplacer(cle, regle) {
    // deux tags d'une même liste ne s'excluent jamais : refusé ici aussi (pas seulement pendant le glisser)
    if (regle === "interdit" && refus(cle)) { erreur = refus(cle).interdit; message = ""; return; }
    const avant = base.find((l) => l.cle === cle);
    const a = { ...attente };
    if (avant && avant.regle === regle) delete a[cle]; else a[cle] = regle;
    attente = a; message = ""; erreur = "";
  }
  function retirer(cle) {
    const a = { ...attente };
    if (base.some((l) => l.cle === cle)) a[cle] = null; else delete a[cle];
    attente = a; message = ""; erreur = "";
  }
  function resume() {
    return Object.entries(attente).map(([cle, r]) => {
      const nom = base.find((l) => l.cle === cle)?.libelle ?? noms[cle] ?? cle;
      return r === null ? `${nom} retiré` : `${nom} ${REGLE[r]}`;
    });
  }
  async function enregistrer() {
    envoi = true; erreur = "";
    const corps = { tags: { ...attente } };
    try {
      t = await api.enregistrerTag(id, corps);
      attente = {}; message = "Enregistré.";
    } catch (e) { erreur = e.message; }
    envoi = false;
  }
  // les tags, chargés une fois ; recherche dans les noms (même champ que pour ajouter un lien)
  api.tags().then((tg) => { tousTags = tg.filter((x) => !x.axe); tousAxes = tg.filter((x) => x.axe); });
  function chercherAjout(texte) {
    const q = texte.toLocaleLowerCase("fr");
    const deja = new Set(lignes.map((l) => l.cle).concat([id]));
    const nomTag = Object.fromEntries(tousTags.concat(tousAxes).map((x) => [x.id, x.libelle]));
    return tousTags.filter((x) => !deja.has(x.id) && x.libelle.toLocaleLowerCase("fr").includes(q))
      .map((x) => ({ cle: x.id, nom: x.libelle, quoi: `tag, sous ${nomTag[x.parent] ?? "—"}` })).slice(0, 12);
  }
  function ajouter(c) {
    noms = { ...noms, [c.cle]: c.nom };
    attente = { ...attente, [c.cle]: "facultatif" };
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
    <!-- un seul jeu de blocs (Kothor, 16/12) : les autres tags et les modèles ensemble, leur nature sur chaque ligne -->
    <BlocsRegles titre="Présence" entetes={["D'où vient la règle"]} {lignes} {deplacer} {retirer}
      aides={{ obligatoire: "Toujours avec ce tag.", facultatif: "Peut aller avec ce tag.",
               interdit: "Jamais avec ce tag." }} />
    <div class="ajout-tag">
      <Recherche placeholder="Ajouter un tag…" source={chercherAjout} onchoisir={ajouter} />
    </div>
    <p class="discret">Un tag placé ici va avec lui dans un modèle (obligatoire : le modèle reçoit aussi l'autre ;
      interdit : jamais ensemble, dans les deux sens). Les modèles sont en lecture : leur présence se règle sur la
      page du modèle.</p>
    {#if t.listes.length}
      <p class="sous-tags">Dans les listes de tags : {#each t.listes as li, i (li.code)}{i ? ", " : ""}<a href={"#/valeur/" + encodeURIComponent(li.code)}>{li.libelle}</a>{li.au_plus === 1 ? " (un seul choix : exclut " + li.autres.length + " autre" + (li.autres.length > 1 ? "s tags" : " tag") + " sur une fiche)" : ""}{/each}</p>
    {/if}
    <div class="barre-edition barre-modele" class:a-enregistrer={nAttente > 0}>
      <span class="discret" class:erreur={!!erreur}>{#if envoi}Enregistrement…{:else if erreur}Pas enregistré : {erreur}{:else if nAttente}À enregistrer : {resume().join(", ")}{:else if message}{message}{:else}Aucun changement pour l'instant{/if}</span>
      <button class="principal" disabled={!nAttente || envoi} onclick={enregistrer}>Enregistrer</button>
      <button disabled={!nAttente || envoi} onclick={() => { attente = {}; erreur = ""; }}>Annuler</button>
    </div>
  {/if}
{:else}<p class="discret">Chargement…</p>{/if}
</section>
