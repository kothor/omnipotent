<script>
  // Barre de gauche en mode « Valeurs » : chaque valeur (champ des modèles, une par code) avec son type. Un clic
  // ouvre sa page. « + Nouvelle valeur » (en bas, comme « + Nouveau modèle ») : son nom et son type (texte, nombre,
  // date, oui / non, liste de tags), puis Entrée ouvre sa page (pour une liste : y choisir ses tags).
  import { api } from "./api.js";
  let { actif = null } = $props();
  let valeurs = $state([]);
  let erreur = $state("");
  import { TYPES_VALEUR as TYPES } from "./modeles.js";
  let nouveau = $state(null);  // null : bouton ; texte : champ du nom ouvert
  let nature = $state("texte");
  api.valeurs().then((v) => (valeurs = v)).catch((e) => (erreur = e.message));
  async function creer() {
    const nom = (nouveau ?? "").trim();
    if (!nom) { nouveau = null; return; }
    try {
      const v = await api.creerValeur({ libelle: nom, nature });
      nouveau = null; erreur = "";
      valeurs = await api.valeurs();
      location.hash = "#/valeur/" + encodeURIComponent(v.code);
    } catch (e) { erreur = e.message; }
  }
</script>

{#if erreur}<p class="erreur">{erreur}</p>{/if}
{#each valeurs as v (v.code)}
  <div class="type" class:modele-fiche={actif === v.code}>
    <span class="pli"></span>
    <a href={"#/valeur/" + encodeURIComponent(v.code)} class:actif={actif === v.code} title={v.libelle}>{v.libelle}</a>
    <span class="discret type-valeur-barre">{v.type}</span>
  </div>
{/each}
<!-- nouvelle valeur, comme « + Nouveau modèle » : en bas de la liste, son nom et son type, puis Entrée -->
<div class="type racine-modeles">
  <span class="pli"></span>
  {#if nouveau === null}<button class="lien" onclick={() => (nouveau = "")}>+ Nouvelle valeur</button>
  {:else}
    <span class="nouvelle-valeur">
      <!-- svelte-ignore a11y_autofocus -->
      <input class="nouveau-modele" placeholder="Nom de la valeur" bind:value={nouveau} autofocus
             onkeydown={(e) => { if (e.key === "Enter") creer(); else if (e.key === "Escape") nouveau = null; }} />
      <select bind:value={nature} title="Type de la valeur">
        {#each Object.entries(TYPES) as [code, nom] (code)}<option value={code}>{nom}</option>{/each}
      </select>
    </span>
  {/if}
</div>
