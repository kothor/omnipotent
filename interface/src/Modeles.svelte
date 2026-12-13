<script>
  // Tous les modèles, en arbre (racines, puis sous-modèles) : chacun ouvre sa page ; on peut en créer un.
  import { api } from "./api.js";

  let { types = [] } = $props();
  let nouveau = $state("");
  let erreur = $state("");
  async function creer() {
    const nom = nouveau.trim();
    if (!nom) return;
    erreur = "";
    try {
      await api.nouveauModele(nom, null);
      window.dispatchEvent(new Event("omnipotent:change"));
      location.hash = "#/modele/" + encodeURIComponent(nom.split(/\s+/).join(" "));
    } catch (e) { erreur = e.message; }
  }
  const lignes = $derived.by(() => {
    const enfants = {};
    for (const t of types) (enfants[t.parent ?? ""] ??= []).push(t);
    const res = [];
    const parcourir = (parent, profondeur) => {
      for (const t of (enfants[parent] ?? []).sort((a, b) => a.code.localeCompare(b.code, "fr"))) {
        res.push({ ...t, profondeur });
        parcourir(t.code, profondeur + 1);
      }
    };
    parcourir("", 0);
    return res;
  });
</script>

<h1>Modèles</h1>
<p class="discret">Chaque fiche a un modèle. Un modèle dit quelles propriétés (classements, champs, liens) sont
  obligatoires, facultatives ou interdites. Un sous-modèle hérite des règles de son parent (une naissance est un
  événement), sauf celles qu'il change.</p>
{#if erreur}<p class="erreur">{erreur}</p>{/if}
<div class="outils">
  <input placeholder="Nouveau modèle racine…" bind:value={nouveau} onkeydown={(e) => { if (e.key === "Enter") creer(); }} />
  <button onclick={creer} disabled={!nouveau.trim()}>＋ Créer</button>
</div>
<ul class="arbre-modeles">
  {#each lignes as t (t.code)}
    <li style={`padding-left: ${t.profondeur * 18}px`}>
      <a href={"#/modele/" + encodeURIComponent(t.code)}>{t.libelle ?? t.code}</a>
      <span class="discret">{t.objets} fiche{t.objets > 1 ? "s" : ""}</span>
    </li>
  {/each}
</ul>
