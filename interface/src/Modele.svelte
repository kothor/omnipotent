<script>
  // Un modèle : ce qu'il demande à ses fiches, en trois blocs (obligatoire, facultatif, interdit). Une propriété
  // est un classement (Univers…), un champ (début…) ou un lien. Ce qui vient du modèle parent est en gris ; un
  // clic sur une autre règle la change pour ce modèle (et ses sous-modèles), tout de suite. Seules les propriétés
  // que des fiches ont, ou qui ont une règle, sont montrées ; « + Ajouter une propriété » cherche les autres.
  import { api } from "./api.js";
  import { CHOIX, blocs, aAjouter, deposable } from "./modeles.js";

  let { type } = $props();
  let m = $state(null);
  let erreur = $state("");
  let envoi = $state(false);
  let ajout = $state(null);      // texte cherché dans « Ajouter une propriété » (null : fermé)
  let ajoutees = $state([]);     // propriétés ajoutées pendant la visite (montrées même sans fiche)
  let ouverts = $state({});      // {propriété: {total, fiches} | "chargement"} : fiches en défaut dépliées
  let glisse = $state(null);     // propriété qu'on fait glisser d'un bloc à l'autre
  let survol = $state(null);     // bloc survolé pendant le glisser
  let depliees = $state({});     // {règle: true} : propriétés sans fiche montrées

  async function charger() {
    erreur = "";
    try { m = await api.modele(type); } catch (e) { erreur = e.message; }
  }
  charger();

  const TITRES = { obligatoire: "Obligatoires", facultatif: "Facultatives", interdit: "Interdites" };
  const AIDES = {
    obligatoire: "Chaque fiche doit l'avoir.",
    facultatif: "Une fiche peut l'avoir.",
    interdit: "Aucune fiche ne doit l'avoir : refusé à l'enregistrement.",
  };
  const AUTRES = { obligatoire: "obligatoires", facultatif: "facultatives", interdit: "interdites" };
  const groupes = $derived(m ? blocs(m.liens, ajoutees) : null);
  const candidates = $derived(m && ajout !== null ? aAjouter(m.liens, ajoutees, ajout) : []);
  const nombre = (n) => n.toLocaleString("fr");
  const chemin = $derived(m ? [...(m.ascendance_libelles ?? m.ascendance)].reverse() : []);

  async function regler(p, regle) {
    envoi = true; erreur = "";
    try {
      m = await api.reglerModele(type, { [p.lien]: regle });
      ouverts = {};
      window.dispatchEvent(new Event("omnipotent:change"));
    } catch (e) { erreur = e.message; }
    envoi = false;
  }

  async function ajouter(p) {
    ajoutees = [...ajoutees, p.lien];
    ajout = null;
    await regler(p, p.regle === "interdit" ? "facultatif" : p.regle);  // l'ajouter, c'est l'autoriser
  }

  // Sur un modèle racine, rien n'est hérité : pas d'origine à montrer. Sur un sous-modèle : réglé ici, ou
  // hérité du parent (en gris), ou imposé par lui (🔒).
  function origine(p) {
    if (!m.parent) return "";
    if (p.propre) return `réglé ici (le parent dit : ${p.heritee})`;
    if (p.imposee) return `🔒 imposé par ${nomType(p.heritee_de)}`;
    return `hérité de ${nomType(p.herite_de ?? m.parent)}`;
  }
  const nomType = (code) => {
    const i = m.ascendance.indexOf(code);
    return i >= 0 && m.ascendance_libelles ? m.ascendance_libelles[i] : code;
  };

  async function basculer(p) {
    if (ouverts[p.lien]) { delete ouverts[p.lien]; return; }
    ouverts[p.lien] = "chargement";
    try { ouverts[p.lien] = await api.defautsModele(type, p.lien); } catch (e) { delete ouverts[p.lien]; erreur = e.message; }
  }
</script>

{#if erreur}<p class="erreur">{erreur}</p>{/if}
{#if m}
  <p class="chemin discret">{#each chemin as c, i}{i ? " › " : ""}{c}{/each}</p>
  <h2 class="titre-modele">{m.libelle ?? m.type}</h2>
  <p class="discret">
    <a href={"#/type/" + encodeURIComponent(m.type)}>{nombre(m.fiches)} fiche{m.fiches > 1 ? "s" : ""}</a>
    {#if m.parent} · ce qui est en gris vient de « {nomType(m.parent)} » : le changer ici ne vaut que pour ce modèle{m.sous_types.length ? " et ses sous-modèles" : ""}.{/if}
  </p>
  {#if m.regles_en_defaut}
    <p class="erreur alerte-modele">⚠ {nombre(m.defauts)} fiche{m.defauts > 1 ? "s" : ""} en défaut : voir les lignes marquées ⚠.</p>
  {/if}

  <p class="discret aide-glisser">Glisser une ligne d'un bloc à l'autre pour changer sa règle.</p>
  {#each CHOIX as regle (regle)}
    {@const visibles = depliees[regle] ? [...groupes[regle], ...groupes.masquees[regle]] : groupes[regle]}
    <section class={"bloc-regle " + regle} class:survol={survol === regle}
             ondragover={(e) => { if (deposable(glisse, regle)) { e.preventDefault(); survol = regle; } }}
             ondragleave={(e) => { if (!e.currentTarget.contains(e.relatedTarget) && survol === regle) survol = null; }}
             ondrop={(e) => { e.preventDefault(); const p = glisse; glisse = null; survol = null; if (deposable(p, regle)) regler(p, regle); }}
             role="list">
      <h3>{TITRES[regle]} <span class="discret">{AIDES[regle]}</span></h3>
      {#if visibles.length}
        <div class="ligne-propriete entete discret"><span>Propriété</span><span>{m.parent ? "Origine" : ""}</span><span class="nombre">Fiches</span><span></span></div>
      {:else if !groupes.caches[regle]}
        <p class="discret vide">Aucune. Glisser une ligne ici.</p>
      {/if}
      {#each visibles as p (p.lien)}
        <div class="ligne-propriete" class:heritee={!!m.parent && !p.propre} class:glissee={glisse?.lien === p.lien}
             draggable={!envoi} role="listitem"
             title={p.imposee ? `Imposé par « ${nomType(p.heritee_de)} » : ne peut aller que vers un bloc plus strict` : "Glisser vers un autre bloc"}
             ondragstart={(e) => { glisse = p; e.dataTransfer.effectAllowed = "move"; }}
             ondragend={() => { glisse = null; survol = null; }}>
          <span class="nom"><span class="poignee">⠿</span>{p.libelle}{#if p.precision}&nbsp;<span class="discret">({p.precision})</span>{/if}</span>
          <span class="origine">{origine(p)}
            {#if p.propre && m.parent && !p.imposee}
              <button class="lien" disabled={envoi} onclick={() => regler(p, null)}
                      title={`Revenir à la règle de « ${nomType(m.parent)} » (${p.heritee})`}>↺</button>
            {/if}
          </span>
          <span class="nombre">{nombre(p.fiches)}</span>
          <span>
            {#if p.defauts}
              <button class="lien alerte" onclick={() => basculer(p)}>⚠ {nombre(p.defauts)} en défaut {ouverts[p.lien] ? "▾" : "▸"}</button>
            {/if}
          </span>
          {#if ouverts[p.lien]}
            <div class="fiches-defaut">
              {#if ouverts[p.lien] === "chargement"}<span class="discret">Chargement…</span>
              {:else}
                <ul class="resultats">
                  {#each ouverts[p.lien].fiches as f (f.id)}
                    <li><a href={"#/objet/" + f.id}>{f.nom}</a> <span class="discret">{f.regle === "interdit" ? "l'a" : "ne l'a pas"}</span></li>
                  {/each}
                </ul>
                {#if ouverts[p.lien].total > ouverts[p.lien].fiches.length}
                  <p class="discret">… et {nombre(ouverts[p.lien].total - ouverts[p.lien].fiches.length)} autres.</p>
                {/if}
              {/if}
            </div>
          {/if}
        </div>
      {/each}
      {#if groupes.caches[regle]}
        <button class="lien replier" onclick={() => (depliees[regle] = !depliees[regle])}>
          {depliees[regle] ? "▾ Cacher" : "▸ Voir"} les {groupes.caches[regle]} autres {AUTRES[regle]} (aucune fiche ne les a)</button>
      {/if}
    </section>
  {/each}

  <div class="ajout-propriete">
    {#if ajout === null}
      <button onclick={() => (ajout = "")}>+ Ajouter une propriété</button>
    {:else}
      <!-- svelte-ignore a11y_autofocus -->
      <input placeholder="Chercher un classement, un champ ou un lien…" bind:value={ajout} autofocus
             onkeydown={(e) => { if (e.key === "Escape") ajout = null; }} />
      <button class="lien" onclick={() => (ajout = null)}>Fermer</button>
      <ul class="resultats">
        {#each candidates as p (p.lien)}
          <li><button class="lien" onclick={() => ajouter(p)}>{p.libelle}</button>
            <span class="discret">{p.nature === "lien" ? p.code : p.nature}{p.regle === "interdit" ? " · interdite pour l'instant" : ""}</span></li>
        {/each}
        {#if !candidates.length}<li class="discret">Rien à ajouter.</li>{/if}
      </ul>
    {/if}
  </div>
{/if}
