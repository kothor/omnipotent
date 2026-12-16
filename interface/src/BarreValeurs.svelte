<script>
  // Barre de gauche en mode « Valeurs » : chaque valeur (champ des modèles, une par code) avec son type. Un clic
  // ouvre sa page. « + Nouvelle liste de tags » en crée une (son nom), puis ouvre sa page pour choisir ses tags.
  import { api } from "./api.js";
  let { actif = null } = $props();
  let valeurs = $state([]);
  let erreur = $state("");
  let nouveau = $state(null);  // null : bouton ; texte : champ du nom ouvert
  api.valeurs().then((v) => (valeurs = v)).catch((e) => (erreur = e.message));
  async function creer() {
    const nom = (nouveau ?? "").trim();
    if (!nom) { nouveau = null; return; }
    try {
      const v = await api.creerValeur({ libelle: nom, nature: "tags" });
      nouveau = null; erreur = "";
      valeurs = await api.valeurs();
      location.hash = "#/valeur/" + encodeURIComponent(v.code);
    } catch (e) { erreur = e.message; }
  }
</script>

{#if nouveau === null}
  <button class="lien nouvelle-valeur" onclick={() => (nouveau = "")}>+ Nouvelle liste de tags</button>
{:else}
  <!-- svelte-ignore a11y_autofocus -->
  <input class="nouvelle-valeur" placeholder="Nom de la liste, puis Entrée" bind:value={nouveau} autofocus
         onkeydown={(e) => { if (e.key === "Enter") creer(); else if (e.key === "Escape") nouveau = null; }} />
{/if}

{#if erreur}<p class="erreur">{erreur}</p>{/if}
{#each valeurs as v (v.code)}
  <div class="type" class:modele-fiche={actif === v.code}>
    <span class="pli"></span>
    <a href={"#/valeur/" + encodeURIComponent(v.code)} class:actif={actif === v.code} title={v.libelle}>{v.libelle}</a>
    <span class="discret type-valeur-barre">{v.type}</span>
  </div>
{/each}
