<script>
  // Liste des fiches d'un type, sous forme de tableau, avec des vues enregistrées (comme dans Notion) :
  // colonnes au choix, tri par en-tête, filtres. Les premiers onglets, un par état de rédaction (Validées, À relire,
  // Brouillons), ne sont pas des vues enregistrées ; une vue enregistrée masque les brouillons.
  import { untrack } from "svelte";
  import { api } from "./api.js";
  import { aller } from "./route.svelte.js";
  import { dateFr, sorte, nombre } from "./format.js";
  import { univers } from "./univers.svelte.js";
  import { introductions } from "./introductions.svelte.js";
  import BoutonIntroductions from "./BoutonIntroductions.svelte";
  import Pastille from "./Pastille.svelte";
  import Recherche from "./Recherche.svelte";
  import { suivreChangements } from "./changements.js";

  // dansUnivers : liste d'un univers (barre de gauche), toutes les fiches de cet univers, tous types confondus
  let { type, dansUnivers = "" } = $props();
  const tousTypes = $derived(type === "*");

  const cle = (c) => `${c.sorte}|${c.code ?? ""}|${c.sorte === "lien" ? (c.sens ?? "sortant") : ""}`;
  const triable = (c) => !c || ["champ", "etat", "type"].includes(c.sorte);
  const OPERATEURS = {
    champ: [["contient", "contient"], ["egal", "est égal à"], ["avant", "avant (date)"], ["apres", "à partir de (date)"], ["vide", "est vide"], ["non_vide", "n'est pas vide"]],
    lien: [["contient", "contient une fiche nommée"], ["sous", "contient une fiche rangée sous (ou nommée)"], ["vide", "n'a aucun lien"], ["non_vide", "a au moins un lien"]],
    axe: [["a", "a le terme"], ["na_pas", "n'a pas le terme"], ["vide", "n'a aucun terme"], ["non_vide", "a un terme"]],
    // plus de racines (Kothor, 18/12) : un seul filtre « Tag » ; compte aussi les tags entraînés et ceux du modèle
    tags: [["a", "a le tag"], ["na_pas", "n'a pas le tag"]],
    univers: [["a", "est dans l'univers"], ["na_pas", "n'est pas dans l'univers"], ["vide", "n'a pas d'univers"]],
    etat: [["egal", "est"]],
    type: [["contient", "contient"]],
    divergence: [["egal", "est"]],  // calculé par les dates : oui, non, sans date
  };
  const sansValeur = (op) => ["vide", "non_vide"].includes(op);

  let vues = $state([]);
  // un onglet par état de rédaction (Kothor, 21/12) : pas des vues enregistrées ; la liste des états vient du
  // serveur, rien en dur ici (Kothor, 22/12)
  let etats = $state([]);
  const ongletEtat = (id) => etats.some((o) => "etat:" + o.etat === id);
  let active = $state("");            // id de la vue enregistrée, "etat:<état>" pour un onglet d'état
  let def = $state({ colonnes: null, tri: null, filtres: [] });
  let dispo = $state([]);
  let page = $state({ total: 0, colonnes: [], lignes: [], brouillons: 0 });
  let recherche = $state("");
  let decalage = $state(0);
  let erreur = $state("");
  let panneau = $state("");           // "" | "colonnes" | "filtres" | "nouvelle" | "renommer"
  let nomVue = $state("");
  let modifiee = $state(false);       // onglet d'état modifié : proposer de l'enregistrer
  let minuteur, minuteurSauvegarde;

  // colonne d'une propriété obligatoire du modèle (le serveur les ajoute aux onglets d'état et les marque)
  const obligatoire = (c) => c.obligatoire || dispo.some((d) => d.obligatoire && cle(d) === cle(c));
  const libelle = (c) => dispo.find((d) => cle(d) === cle(c))?.libelle ?? c.code ?? c.sorte;
  const memoire = () => `omnipotent:vue:${type}${dansUnivers ? ":" + dansUnivers : ""}`;

  async function charger() {
    try {
      page = await api.tableau({ type, colonnes: def.colonnes, tri: def.tri, filtres: def.filtres.filter((f) => sansValeur(f.op) || (f.valeur ?? "").trim()),
                                 recherche, decalage, limite: 100, univers: dansUnivers || univers.choix, etat: ongletEtat(active) ? active.slice(5) : null });
      if (def.colonnes === null) def.colonnes = page.colonnes;  // colonnes de départ, calculées par le serveur
      erreur = "";
    } catch (e) { erreur = e.message; }
  }

  async function ouvrirType() {
    decalage = 0; recherche = ""; panneau = ""; modifiee = false; page = { total: 0, colonnes: [], lignes: [], brouillons: 0 };
    [vues, dispo, etats] = await Promise.all([api.vues(type).catch(() => []), api.colonnes(type).catch(() => []),
                                              api.ongletsEtats().catch(() => [])]);
    const memorisee = localStorage.getItem(memoire());
    choisir(vues.some((v) => v.id === memorisee) || ongletEtat(memorisee) ? memorisee : etats.length ? "etat:" + etats[0].etat : "");
  }
  $effect(() => { type; untrack(ouvrirType); });
  // un enregistrement ailleurs (aperçu, fiche…) : la même page de la liste se recharge (Kothor, 18/12)
  $effect(() => suivreChangements(null, charger));
  // changement d'univers dans la barre de gauche : on recharge la même vue
  let universCharge = univers.choix;
  $effect(() => {
    const u = univers.choix;
    if (u !== universCharge) { universCharge = u; untrack(() => { decalage = 0; charger(); }); }
  });

  function choisir(id) {
    active = id; panneau = ""; decalage = 0; modifiee = false;
    localStorage.setItem(memoire(), id);
    const v = vues.find((x) => x.id === id);
    def = { colonnes: v?.definition?.colonnes ?? null, tri: v?.definition?.tri ?? null, filtres: v?.definition?.filtres ?? [] };
    charger();
  }

  // un changement de colonnes, de tri ou de filtres : recharger, et l'enregistrer dans la vue active
  function changer() {
    decalage = 0;
    charger();
    if (!active || ongletEtat(active)) { modifiee = true; return; }
    clearTimeout(minuteurSauvegarde);
    const id = active, definition = $state.snapshot(def);
    minuteurSauvegarde = setTimeout(async () => {
      try { await api.modifierVue(id, { definition }); const v = vues.find((x) => x.id === id); if (v) v.definition = definition; }
      catch (e) { erreur = e.message; }
    }, 800);
  }

  function trier(c) {
    if (!triable(c)) return;
    const meme = def.tri && cle(def.tri.colonne ?? { sorte: "nom" }) === cle(c ?? { sorte: "nom" });
    def.tri = { colonne: c, sens: meme && def.tri.sens === "asc" ? "desc" : "asc" };
    changer();
  }
  const fleche = (c) => {
    if (!def.tri) return c === null ? " ↑" : "";
    return cle(def.tri.colonne ?? { sorte: "nom" }) === cle(c ?? { sorte: "nom" }) ? (def.tri.sens === "desc" ? " ↓" : " ↑") : "";
  };

  function basculer(c) {
    const i = def.colonnes.findIndex((x) => cle(x) === cle(c));
    if (i >= 0) def.colonnes.splice(i, 1);
    else def.colonnes.push({ sorte: c.sorte, ...(c.code ? { code: c.code } : {}), ...(c.sorte === "lien" ? { sens: c.sens } : {}) });
    changer();
  }
  function deplacer(i, d) {
    const j = i + d;
    if (j < 0 || j >= def.colonnes.length) return;
    [def.colonnes[i], def.colonnes[j]] = [def.colonnes[j], def.colonnes[i]];
    changer();
  }

  // termes proposés dans un filtre « a le terme » (axe, univers), chargés au premier besoin
  let termes = $state({});
  const axeDu = (f) => (f.sorte === "univers" ? "univers" : f.code);
  const termesDe = (f) => termes[axeDu(f)] ?? [];
  const demandes = new Set();
  $effect(() => {
    for (const f of def.filtres) {
      if (!["univers", "axe"].includes(f.sorte)) continue;
      const axe = axeDu(f);
      if (demandes.has(axe)) continue;
      demandes.add(axe);
      api.termes(axe).then((t) => (termes[axe] = t)).catch(() => demandes.delete(axe));
    }
  });

  // noms de tous les tags, proposés dans le filtre « Tag » ; la liste ne se recharge que sur un nom exact
  let nomsTags = $state([]);
  let tagsDemandes = false;
  $effect(() => {
    if (tagsDemandes || !def.filtres.some((f) => f.sorte === "tags")) return;
    tagsDemandes = true;
    api.tags().then((t) => (nomsTags = [...new Set(t.map((x) => x.libelle))].sort((a, b) => a.localeCompare(b, "fr"))));
  });
  const memeTag = (a, b) => a.localeCompare(b, "fr", { sensitivity: "base" }) === 0;
  function tagTape(f) {
    const exact = nomsTags.find((n) => memeTag(n, (f.valeur ?? "").trim()));
    if (exact || !(f.valeur ?? "").trim()) changer();
  }

  function ajouterFiltre() {
    const c = dispo.find((d) => d.sorte === "champ") ?? dispo[0];
    def.filtres.push({ sorte: c.sorte, code: c.code, sens: c.sens, op: OPERATEURS[c.sorte][0][0], valeur: "" });
  }
  // « À tester » d'une version d'essai : `filtrer: Colonne = valeur` (voir etapes.js)
  function filtrerDepuisEssai(e) {
    const voulu = e.detail.colonne.trim().toLocaleLowerCase("fr");
    if (voulu === "nom") { recherche = e.detail.valeur; e.detail.trouve = true; rechercher(); return; }
    const c = dispo.find((d) => (d.libelle ?? d.code ?? "").toLocaleLowerCase("fr") === voulu);
    if (!c) return;
    def.filtres.push({ sorte: c.sorte, code: c.code, sens: c.sens, op: OPERATEURS[c.sorte][0][0], valeur: e.detail.valeur });
    panneau = "filtres"; e.detail.trouve = true; changer();
  }
  $effect(() => { window.addEventListener("omnipotent:filtrer", filtrerDepuisEssai);
                  return () => window.removeEventListener("omnipotent:filtrer", filtrerDepuisEssai); });
  function colonneDuFiltre(f, k) {
    const c = dispo.find((d) => cle(d) === k);
    Object.assign(f, { sorte: c.sorte, code: c.code, sens: c.sens, op: OPERATEURS[c.sorte][0][0], valeur: "" });
    if (sansValeur(f.op)) changer();
  }
  function filtreChange() {
    clearTimeout(minuteur);
    minuteur = setTimeout(changer, 400);
  }
  function retirerFiltre(i) { def.filtres.splice(i, 1); changer(); }

  async function creerVue() {
    if (!nomVue.trim()) return;
    try {
      const definition = $state.snapshot(def);
      const { id } = await api.creerVue({ type, nom: nomVue.trim(), definition });
      vues = await api.vues(type);
      nomVue = ""; choisir(id);
    } catch (e) { erreur = e.message; }
  }
  async function renommerVue() {
    if (!nomVue.trim()) return;
    try { await api.modifierVue(active, { nom: nomVue.trim() }); vues = await api.vues(type); panneau = ""; nomVue = ""; }
    catch (e) { erreur = e.message; }
  }
  async function supprimerVue() {
    try { await api.supprimer(active); vues = await api.vues(type); choisir(""); }
    catch (e) { erreur = e.message; }
  }

  function rechercher() {
    clearTimeout(minuteur);
    minuteur = setTimeout(() => { decalage = 0; charger(); }, 250);
  }
  function pager(d) { decalage = Math.max(0, decalage + d); charger(); document.querySelector(".principal-zone")?.scrollTo(0, 0); }
</script>

{#snippet cellule(c, v)}
  {#if v === null || v === undefined}
  {:else if c.sorte === "lien"}
    {#each v.objets as o, i}{#if i}{", "}{/if}<a href={"#/objet/" + o.id} onclick={(e) => e.stopPropagation()}>{o.nom}</a>{/each}{#if v.total > v.objets.length}<span class="discret">{" "}+{v.total - v.objets.length}</span>{/if}
  {:else if c.sorte === "axe" || c.sorte === "tags"}
    {#each v as t}<span class="puce">{t}</span>{/each}
  {:else if c.sorte === "univers"}
    {#each v as u}<span class="puce univers">{u}</span>{/each}
  {:else if c.sorte === "type"}{sorte(v, type)}
  {:else if c.sorte === "etat"}<span class="badge etat-{v.replace(' ', '-')}">{v}</span>
  {:else if c.sorte === "divergence"}<span class="badge divergence-{v.replace(' ', '-')}">{v}</span>
  {:else if /^https?:\/\//.test(v)}<a href={v} target="_blank" rel="noreferrer" onclick={(e) => e.stopPropagation()}>{v}</a>
  {:else if /^-?\d+(-\d\d){0,2}$/.test(v)}<span class="date" title={dateFr(v) !== v ? v : ""}>{dateFr(v)}</span>
  {:else}{v}{/if}
{/snippet}

<h1>{page.libelle ?? type} <span class="discret">{nombre(page.total)} fiches</span>
  {#if !tousTypes}<a class="lien-modele" href={"#/modele/" + encodeURIComponent(type)} title="Liens obligatoires, facultatifs, interdits pour ce type">⚙ Modèle</a>{/if}</h1>

<div class="onglets">
  {#each etats as o (o.etat)}
    <button class:actif={active === "etat:" + o.etat} onclick={() => choisir("etat:" + o.etat)}>{o.libelle} <span class="discret">{page.etats?.[o.etat] ?? 0}</span></button>
  {/each}
  {#each vues as v (v.id)}<button class:actif={active === v.id} onclick={() => choisir(v.id)}>{v.nom}</button>{/each}
  {#if !tousTypes}<button class="lien" title="Nouvelle vue (reprend les colonnes, le tri et les filtres affichés)" onclick={() => { panneau = panneau === "nouvelle" ? "" : "nouvelle"; nomVue = ""; }}>+ Vue</button>{/if}
</div>

<div class="outils">
  <input placeholder="Filtrer par nom…" bind:value={recherche} oninput={rechercher} />
  <button class:actif={panneau === "colonnes"} onclick={() => (panneau = panneau === "colonnes" ? "" : "colonnes")}>Colonnes</button>
  <button class:actif={panneau === "filtres"} onclick={() => { panneau = panneau === "filtres" ? "" : "filtres"; if (panneau && !def.filtres.length) ajouterFiltre(); }}>
    Filtres{#if def.filtres.length}{" "}({def.filtres.length}){/if}</button>
  <BoutonIntroductions />
  {#if active && !ongletEtat(active)}
    <button class="lien" onclick={() => { panneau = "renommer"; nomVue = vues.find((v) => v.id === active)?.nom ?? ""; }}>Renommer la vue</button>
    <button class="lien" onclick={supprimerVue} title="Mettre la vue à la corbeille (restaurable)">Supprimer la vue</button>
  {:else if modifiee && !tousTypes}
    <button class="lien" onclick={() => { panneau = "nouvelle"; nomVue = ""; }}>Enregistrer comme vue…</button>
  {/if}
  {#if !tousTypes}<button onclick={() => aller("nouveau", type)}>+ Nouvelle fiche</button>{/if}
</div>

{#if panneau === "nouvelle" || panneau === "renommer"}
  <form class="panneau" onsubmit={(e) => { e.preventDefault(); panneau === "nouvelle" ? creerVue() : renommerVue(); }}>
    <input bind:value={nomVue} placeholder="Nom de la vue…" />
    <button type="submit" class="principal">{panneau === "nouvelle" ? "Créer la vue" : "Renommer"}</button>
    <button type="button" onclick={() => (panneau = "")}>Annuler</button>
  </form>
{/if}

{#if panneau === "colonnes" && def.colonnes}
  <div class="panneau colonnes">
    <div>
      <h3>Affichées</h3>
      {#each def.colonnes as c, i (cle(c))}
        <div class="ligne-colonne">
          <button class="x" onclick={() => deplacer(i, -1)} disabled={i === 0} title="Monter">↑</button>
          <button class="x" onclick={() => deplacer(i, 1)} disabled={i === def.colonnes.length - 1} title="Descendre">↓</button>
          <span>{libelle(c)}{#if obligatoire(c)}<span class="discret">{" "}(obligatoire)</span>{/if}</span>
          <button class="x" onclick={() => basculer(c)} title="Retirer">×</button>
        </div>
      {/each}
      {#if !def.colonnes.length}<p class="discret">Seulement le nom.</p>{/if}
    </div>
    <div>
      <h3>Disponibles</h3>
      {#each [["champ", "Champs"], ["lien", "Liens"], ["tags", "Tags"], ["etat", "Autres"]] as [s, titre]}
        {@const liste = dispo.filter((d) => (s === "etat" ? ["etat", "type", "divergence"].includes(d.sorte) : d.sorte === s) && !def.colonnes.some((x) => cle(x) === cle(d)))}
        {#if liste.length}
          <p class="discret groupe">{titre}</p>
          {#each liste as d}<button class="puce ajout" onclick={() => basculer(d)}>+ {d.libelle}{#if d.obligatoire}{" "}(obligatoire){/if}</button>{/each}
        {/if}
      {/each}
    </div>
  </div>
{/if}

{#if panneau === "filtres"}
  <div class="panneau">
    {#each def.filtres as f, i}
      <div class="ligne-filtre">
        <select value={cle(f)} onchange={(e) => colonneDuFiltre(f, e.target.value)}>
          {#each dispo as d}<option value={cle(d)}>{d.libelle}</option>{/each}
        </select>
        <select bind:value={f.op} onchange={() => (sansValeur(f.op) || f.valeur) && changer()}>
          {#each OPERATEURS[f.sorte] ?? [] as [op, texte]}<option value={op}>{texte}</option>{/each}
        </select>
        {#if !sansValeur(f.op)}
          {#if f.sorte === "etat"}
            <select bind:value={f.valeur} onchange={changer}><option></option><option>brouillon</option><option>à relire</option><option>validée</option></select>
          {:else if f.sorte === "divergence"}
            <select bind:value={f.valeur} onchange={changer}><option></option><option>oui</option><option>non</option><option>sans date</option></select>
          {:else if f.sorte === "tags"}
            <input class="tag-filtre-saisie" bind:value={f.valeur} oninput={() => tagTape(f)} list="liste-noms-tags" placeholder="nom du tag…" />
          {:else if ["univers", "axe"].includes(f.sorte)}
            <!-- les termes possibles, au lieu de devoir les taper exactement -->
            <select bind:value={f.valeur} onchange={changer}>
              <option value="">Choisir…</option>
              {#each termesDe(f) as t}<option>{t}</option>{/each}
            </select>
          {:else if f.op === "sous" && f.valeur}
            <!-- « rangée sous » : la fiche choisie dans la recherche (gardée par son id, son nom pour l'affichage) -->
            <span class="pastille-lien">{f.nom ?? f.valeur}<button class="x" title="Choisir une autre fiche" onclick={() => { f.valeur = ""; f.nom = undefined; changer(); }}>×</button></span>
          {:else if f.op === "sous"}
            <Recherche placeholder="Fiche du haut…" onchoisir={(r) => { f.valeur = r.id; f.nom = r.nom; changer(); }} />
          {:else}
            <input bind:value={f.valeur} oninput={filtreChange}
                   placeholder={["avant", "apres"].includes(f.op) ? "AAAA, AAAA-MM ou AAAA-MM-JJ" : "valeur…"} />
          {/if}
        {/if}
        <button class="x" onclick={() => retirerFiltre(i)} title="Retirer ce filtre">×</button>
      </div>
    {/each}
    {#if def.filtres.some((f) => f.sorte === "tags")}
      <datalist id="liste-noms-tags">{#each nomsTags as n}<option value={n}></option>{/each}</datalist>
      <p class="discret">« a le tag » compte aussi les fiches dont un tag l'entraîne, et celles dont le modèle l'a obligatoire.</p>
    {/if}
    <button class="lien" onclick={ajouterFiltre}>+ Ajouter un filtre</button>
    <span class="discret">Tous les filtres s'appliquent ensemble.</span>
  </div>
{/if}

{#if erreur}<p class="erreur">{erreur}</p>{/if}
<table class="liste">
  <thead><tr>
    <th class="col-pastilles" title="Univers"></th>
    <th class="triable" onclick={() => trier(null)}>Nom{fleche(null)}</th>
    {#each page.colonnes as c (cle(c))}
      <th class:triable={triable(c)} class:obligatoire={obligatoire(c)} onclick={() => trier(c)}
          title={(obligatoire(c) ? "Obligatoire dans le modèle. " : "") + (triable(c) ? "Trier" : "")}>{libelle(c)}{#if obligatoire(c)}<span class="marque-obligatoire">*</span>{/if}{fleche(c)}</th>
    {/each}
  </tr></thead>
  <tbody>
    {#each page.lignes as l (l.id)}
      <tr onclick={() => aller("objet", l.id)}>
        <td class="col-pastilles">{#each l.univers as u}<Pastille univers={u.libelle} pastille={u.pastille} />{/each}</td>
        <td><a href={"#/objet/" + l.id}>{l.nom}</a>{#if introductions.montrees && l.introduction}<div class="introduction">{l.introduction}</div>{/if}</td>
        {#each page.colonnes as c, i (cle(c))}<td class="discret">{#if c.obligatoire && (l.valeurs[i] == null || l.valeurs[i] === "" || (Array.isArray(l.valeurs[i]) && !l.valeurs[i].length))}<span class="a-remplir" title="Obligatoire dans le modèle : à remplir">à remplir</span>{:else}{@render cellule(c, l.valeurs[i])}{/if}</td>{/each}
      </tr>
    {/each}
  </tbody>
</table>
{#if !page.lignes.length && !erreur}<p class="discret">Aucune fiche.</p>{/if}
{#if !ongletEtat(active) && page.brouillons && !def.filtres.some((f) => f.sorte === "etat")}
  <p class="discret">{page.brouillons} brouillon{page.brouillons > 1 ? "s" : ""} masqué{page.brouillons > 1 ? "s" : ""} :
    <button class="lien" onclick={() => choisir("etat:brouillon")}>voir les brouillons</button></p>
{/if}
{#if page.total > 100}
  <div class="pagination">
    <button disabled={decalage === 0} onclick={() => pager(-100)}>← Précédentes</button>
    <span>{decalage + 1}–{nombre(Math.min(decalage + 100, page.total))} sur {nombre(page.total)}</span>
    <button disabled={decalage + 100 >= page.total} onclick={() => pager(100)}>Suivantes →</button>
  </div>
{/if}
