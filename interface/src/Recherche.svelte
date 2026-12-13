<script>
  // Champ de recherche avec suggestions. « onchoisir » reçoit l'objet choisi ({id, nom, type}).
  import { api } from "./api.js";
  import { univers } from "./univers.svelte.js";

  let { onchoisir, onvalider = null, placeholder = "Chercher…", type = "", autofocus = false, parUnivers = false } = $props();
  let texte = $state("");
  let resultats = $state([]);
  let actif = $state(-1);
  let minuteur;

  function saisir() {
    clearTimeout(minuteur);
    if (texte.trim().length < 2) { resultats = []; return; }
    minuteur = setTimeout(async () => {
      try { resultats = await api.chercher(texte, type, parUnivers ? univers.choix : ""); actif = -1; } catch { resultats = []; }
    }, 200);
  }

  function choisir(r) {
    onchoisir(r);
    texte = "";
    resultats = [];
  }

  function touche(e) {
    if (e.key === "ArrowDown") { actif = Math.min(actif + 1, resultats.length - 1); e.preventDefault(); }
    else if (e.key === "ArrowUp") { actif = Math.max(actif - 1, -1); e.preventDefault(); }
    else if (e.key === "Escape") { resultats = []; }
    else if (e.key === "Enter") {
      if (actif >= 0 && resultats[actif]) choisir(resultats[actif]);
      else if (onvalider && texte.trim()) { onvalider(texte.trim()); resultats = []; }
      e.preventDefault();
    }
  }
</script>

<div class="recherche">
  <!-- svelte-ignore a11y_autofocus -->
  <input bind:value={texte} oninput={saisir} onkeydown={touche} {placeholder} {autofocus}
         onblur={() => setTimeout(() => (resultats = []), 150)} />
  {#if resultats.length}
    <ul class="suggestions">
      {#each resultats as r, i (r.id)}
        <li class:actif={i === actif}>
          <button type="button" onmousedown={() => choisir(r)}>
            {r.nom} <span class="discret">{r.type}</span>{#if r.herite} <span class="badge herite" title={`hérité de « ${r.herite} »`}>hérité</span>{/if}
          </button>
        </li>
      {/each}
    </ul>
  {/if}
</div>
