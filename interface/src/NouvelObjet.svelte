<script>
  // Créer un modèle, un tag ou une propriété : la page qu'ouvre le bouton « + Nouveau… » de la barre du haut, qui suit
  // le mode (Kothor, 16/12 : on ne crée plus rien depuis la barre de gauche). Même présentation que « Nouvelle
  // fiche ». ``parent`` : celui qu'on regardait (un modèle, un tag), proposé par défaut.
  import { api } from "./api.js";
  import { aller } from "./route.svelte.js";
  import { TYPES_VALEUR } from "./modeles.js";
  let { quoi, parent = "", types = [] } = $props();
  let nom = $state("");
  let sous = $state(parent);
  let famille = $state("Article");
  let definition = $state("");
  let nature = $state("texte");
  let tags = $state([]);
  let erreur = $state("");
  const TITRES = { modele: "Nouveau modèle", tag: "Nouveau tag", propriete: "Nouvelle propriété" };
  if (quoi === "tag") api.tags().then((t) => (tags = t));
  const modeles = $derived(types.filter((t) => !t.cache).toSorted((a, b) =>
    (a.libelle ?? a.code).localeCompare(b.libelle ?? b.code, "fr")));

  async function creer(e) {
    e.preventDefault();
    erreur = "";
    try {
      if (quoi === "modele") {
        await api.nouveauModele(nom, sous || null, sous ? null : famille || null);
        window.dispatchEvent(new Event("omnipotent:change"));
        aller("modele", nom.trim().split(/\s+/).join(" "));
      } else if (quoi === "propriete") {
        const r = await api.creerPropriete({ nom, nature });
        window.dispatchEvent(new Event("omnipotent:change"));
        aller("valeur", r.code);
      } else {
        const r = await api.creerTag({ nom, sous: sous || null, definition: definition || null });
        aller("tag", r.id);
      }
    } catch (err) { erreur = err.message; }
  }
</script>

<h1>{TITRES[quoi]}</h1>
{#if erreur}<p class="erreur">{erreur}</p>{/if}
<form class="edition" onsubmit={creer}>
  <label>Nom <input bind:value={nom} required /></label>
  {#if quoi === "modele"}
    <label>Sous le modèle
      <select bind:value={sous}>
        <option value="">Aucun : modèle racine</option>
        {#each modeles as t (t.code)}<option value={t.code}>{t.libelle ?? t.code}</option>{/each}
      </select>
    </label>
    {#if !sous}
      <label>Famille
        <select bind:value={famille}>
          <option value="Article">Article (aucune date)</option>
          <option value="Événement">Événement (une date)</option>
          <option value="Entité">Entité (événements de début et de fin)</option>
        </select>
      </label>
    {:else}<p class="discret">Un sous-modèle hérite de la famille, des règles et de l'encart de son parent.</p>{/if}
  {:else if quoi === "tag"}
    <label>Sous le tag
      <select bind:value={sous}>
        <option value="">Aucun : tag racine</option>
        {#each tags as t (t.id)}<option value={t.id}>{"\u00a0\u00a0\u00a0".repeat(t.profondeur)}{t.libelle}</option>{/each}
      </select>
    </label>
    <label>Définition (facultatif) <input bind:value={definition} /></label>
  {:else if quoi === "propriete"}
    <label>Type
      <select bind:value={nature}>
        {#each Object.entries(TYPES_VALEUR) as [n, nom] (n)}<option value={n}>{nom}</option>{/each}
      </select>
    </label>
  {/if}
  <div class="boutons"><button type="submit" class="principal">Créer</button></div>
</form>
