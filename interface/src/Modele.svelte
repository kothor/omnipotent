<script>
  // Un modèle : ce qu'il demande à ses fiches, en trois blocs (obligatoire, facultatif, interdit). Une propriété
  // est un classement (Univers…), un champ (début…) ou un lien. Ce qui vient du modèle parent est en gris ; un
  // clic sur une autre règle la change pour ce modèle (et ses sous-modèles), tout de suite. Seules les propriétés
  // que des fiches ont, ou qui ont une règle, sont montrées ; « + Ajouter une propriété » cherche les autres.
  import { api } from "./api.js";
  import { CHOIX, blocs, aAjouter } from "./modeles.js";

  let { type } = $props();
  let m = $state(null);
  let erreur = $state("");
  let envoi = $state(false);
  let ajout = $state(null);      // texte cherché dans « Ajouter une propriété » (null : fermé)
  let ajoutees = $state([]);     // propriétés ajoutées pendant la visite (montrées même sans fiche)
  let ouverts = $state({});      // {propriété: {total, fiches} | "chargement"} : fiches en défaut dépliées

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
  const BOUTONS = { obligatoire: "Obligatoire", facultatif: "Facultative", interdit: "Interdite" };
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

  function origine(p) {
    if (p.propre) return m.parent ? `réglé ici (le parent dit : ${p.heritee})` : "réglé ici";
    if (p.imposee) return `🔒 imposé par ${nomType(p.heritee_de)}`;
    return p.herite_de ? `hérité de ${nomType(p.herite_de)}` : "aucune règle posée";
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
    {#if m.parent} · ce qui est en gris vient de « {nomType(m.parent)} » : le changer ici ne vaut que pour ce modèle
      {m.sous_types.length ? "et ses sous-modèles" : ""}.{/if}
  </p>
  {#if m.regles_en_defaut}
    <p class="erreur alerte-modele">⚠ {nombre(m.defauts)} fiche{m.defauts > 1 ? "s" : ""} en défaut : voir les lignes marquées ⚠.</p>
  {/if}

  {#each CHOIX as regle (regle)}
    <section class={"bloc-regle " + regle}>
      <h3>{TITRES[regle]} <span class="discret">{AIDES[regle]}</span></h3>
      {#if !groupes[regle].length && !groupes.caches[regle]}
        <p class="discret vide">Aucune.</p>
      {/if}
      <ul>
        {#each groupes[regle] as p (p.lien)}
          <li class="propriete" class:heritee={!p.propre}>
            <span class="nom" title={p.nature === "lien" ? p.code : p.nature === "classement" ? "classement" : "champ"}>
              {p.libelle}{#if p.precision}&nbsp;<span class="discret">({p.precision})</span>{/if}</span>
            <span class="origine">{origine(p)}</span>
            <span class="choix">
              {#each CHOIX as c (c)}
                <button class:actif={p.regle === c} disabled={envoi || p.regle === c || (p.imposee && c !== p.imposee)}
                        title={p.imposee && c !== p.imposee ? `Imposé par « ${nomType(p.heritee_de)} » : un sous-modèle ne peut pas l'assouplir` : ""}
                        onclick={() => regler(p, c)}>{BOUTONS[c]}</button>
              {/each}
              {#if p.propre && m.parent && !p.imposee}
                <button class="lien" disabled={envoi} onclick={() => regler(p, null)}
                        title={`Revenir à la règle de « ${nomType(m.parent)} » (${p.heritee})`}>↺ comme le parent</button>
              {/if}
            </span>
            <span class="compte discret">{nombre(p.fiches)} fiche{p.fiches > 1 ? "s" : ""} l'ont</span>
            {#if p.defauts}
              <button class="lien alerte" onclick={() => basculer(p)}>⚠ {nombre(p.defauts)} en défaut {ouverts[p.lien] ? "▾" : "▸"}</button>
            {/if}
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
          </li>
        {/each}
      </ul>
      {#if groupes.caches[regle] && regle === "interdit"}
        <p class="discret vide">… et {groupes.caches[regle]} autres qu'aucune fiche n'a (voir « + Ajouter une propriété »).</p>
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
