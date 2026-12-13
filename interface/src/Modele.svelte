<script>
  // Modèle d'un type : pour chaque lien (dans les deux sens), obligatoire / facultatif / interdit, ou hérité du
  // type parent (un archipel est un lieu). Une règle que des fiches ne respectent pas est signalée, avec la liste
  // des fiches en défaut. Les changements attendent « Enregistrer » (une ligne d'historique sur la fiche du type).
  import { api } from "./api.js";
  import { lignesVisibles, CHOIX } from "./modeles.js";

  let { type } = $props();
  let m = $state(null);
  let erreur = $state("");
  let message = $state("");
  let changements = $state({});   // {lien: règle ou null (= héritée)} pas encore enregistrés
  let filtre = $state("");
  let tout = $state(false);       // montrer aussi les liens jamais utilisés et interdits
  let ouverts = $state({});       // {lien: {total, fiches} | "chargement"} : fiches en défaut affichées
  let envoi = $state(false);

  async function charger() {
    erreur = "";
    try { m = await api.modele(type); } catch (e) { erreur = e.message; }
  }
  charger();

  const regleChoisie = (l) => (l.lien in changements ? changements[l.lien] : l.propre) ?? "";
  const nbChangements = $derived(Object.keys(changements).length);
  const visibles = $derived(m ? lignesVisibles(m.liens, { filtre, tout, changements }) : { lignes: [], caches: 0 });

  function choisir(l, valeur) {
    const v = valeur || null;
    if (v === (l.propre ?? null)) delete changements[l.lien];
    else changements[l.lien] = v;
  }

  async function enregistrer() {
    envoi = true; erreur = ""; message = "";
    try {
      m = await api.reglerModele(type, changements);
      const n = nbChangements;
      changements = {}; ouverts = {};
      message = `${n} règle${n > 1 ? "s" : ""} enregistrée${n > 1 ? "s" : ""}.`;
      window.dispatchEvent(new Event("omnipotent:change"));
    } catch (e) { erreur = e.message; }
    envoi = false;
  }

  // listes dépliées sous une ligne : « avec » (fiches qui ont le lien), « sans », « defaut » (en défaut)
  const cle = (l, quoi) => l.lien + "|" + quoi;
  const TITRES = { avec: "Fiches qui ont ce lien", sans: "Fiches qui n'ont pas ce lien", defaut: "Fiches en défaut" };
  async function basculer(l, quoi) {
    const k = cle(l, quoi);
    if (ouverts[k]) { delete ouverts[k]; return; }
    ouverts[k] = "chargement";
    try {
      ouverts[k] = quoi === "defaut" ? await api.defautsModele(type, l.lien) : await api.fichesLien(type, l.lien, quoi === "avec");
    } catch (e) { delete ouverts[k]; erreur = e.message; }
  }
  const depliees = (l) => ["defaut", "sans", "avec"].filter((q) => ouverts[cle(l, q)]);
  const nombre = (n) => n.toLocaleString("fr");
</script>

{#if erreur}<p class="erreur">{erreur}</p>{/if}
{#if m}
  <h1>Modèle : {m.libelle ?? m.type} <span class="discret">{m.fiches} fiches</span></h1>
  <p class="discret">
    {#if m.parent}Sous-type de <a href={"#/modele/" + encodeURIComponent(m.parent)}>{m.parent}</a> : il en hérite les règles,
      sauf celles réglées ici.{:else}Type principal : ses sous-types héritent de ses règles.{/if}
    {#if m.sous_types.length}Sous-types :
      {#each m.sous_types as s, i}{i ? ", " : ""}<a href={"#/modele/" + encodeURIComponent(s)}>{s}</a>{/each}.{/if}
    <a href={"#/type/" + encodeURIComponent(m.type)}>Voir les fiches</a> · <a href="#/modeles">Tous les modèles</a>
  </p>
  {#if m.regles_en_defaut}
    <p class="erreur alerte-modele">⚠ {m.regles_en_defaut} règle{m.regles_en_defaut > 1 ? "s" : ""} non respectée{m.regles_en_defaut > 1 ? "s" : ""} par des fiches existantes ({m.defauts} défaut{m.defauts > 1 ? "s" : ""}) : voir la colonne « En défaut ».</p>
  {:else}
    <p class="ok">✓ Toutes les fiches de ce type respectent son modèle.</p>
  {/if}
  {#if message}<p class="ok">{message}</p>{/if}

  <div class="outils">
    <input placeholder="Filtrer les liens…" bind:value={filtre} />
    <label><input type="checkbox" bind:checked={tout} /> Montrer aussi les liens jamais utilisés{visibles.caches ? ` (${visibles.caches} cachés)` : ""}</label>
  </div>

  <table class="liste modele">
    <thead><tr><th>Lien</th><th>Règle</th><th>Fiches qui l'ont</th><th>Qui ne l'ont pas</th><th>En défaut</th></tr></thead>
    <tbody>
      {#each visibles.lignes as l (l.lien)}
        <tr class:change={l.lien in changements} class:defaut={l.defauts}>
          <td>
            {l.libelle}
            <span class="discret" title={l.sens === "entrant" ? "Lien posé par l'autre fiche vers celle-ci" : "Lien posé par la fiche"}>
              {l.sens === "entrant" ? "← " : ""}{l.code}{l.calcule ? " · calculé" : ""}</span>
          </td>
          <td>
            <select value={regleChoisie(l)} onchange={(e) => choisir(l, e.target.value)}>
              <option value="">Hérité : {l.heritee} ({l.heritee_de ? "de " + l.heritee_de : "par défaut"})</option>
              {#each CHOIX as c}<option value={c}>{c[0].toUpperCase() + c.slice(1)}</option>{/each}
            </select>
          </td>
          {#each [["avec", l.fiches], ["sans", l.sans], ["defaut", l.defauts]] as [quoi, n] (quoi)}
            <td>
              {#if n}
                <button class="lien" class:alerte={quoi === "defaut"} onclick={() => basculer(l, quoi)}
                        title={TITRES[quoi]}>{ouverts[cle(l, quoi)] ? "▾" : "▸"} {nombre(n)}</button>
              {:else}<span class="discret">—</span>{/if}
            </td>
          {/each}
        </tr>
        {#each depliees(l) as quoi (quoi)}
          {@const o = ouverts[cle(l, quoi)]}
          <tr class="fiches-defaut"><td colspan="5">
            <strong>{TITRES[quoi]}</strong>
            {#if o === "chargement"}<span class="discret">Chargement…</span>
            {:else}
              <ul class="resultats">
                {#each o.fiches as f (f.id)}
                  <li><a href={"#/objet/" + f.id}>{f.nom}</a> <span class="discret">{f.type}{quoi === "defaut"
                    ? " · " + (f.regle === "interdit" ? "a ce lien, interdit" : "n'a pas ce lien, obligatoire") : ""}</span></li>
                {/each}
              </ul>
              {#if o.total > o.fiches.length}<p class="discret">… et {nombre(o.total - o.fiches.length)} autres.</p>{/if}
            {/if}
          </td></tr>
        {/each}
      {/each}
    </tbody>
  </table>
  {#if !visibles.lignes.length}<p class="discret">Aucun lien à montrer.</p>{/if}

  {#if nbChangements}
    <div class="barre-edition">
      <span class="discret">À enregistrer : {nbChangements} règle{nbChangements > 1 ? "s" : ""}</span>
      <button class="principal" onclick={enregistrer} disabled={envoi}>Enregistrer</button>
      <button onclick={() => (changements = {})} disabled={envoi}>Annuler</button>
    </div>
  {/if}
{/if}
