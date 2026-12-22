<script>
  // Champ de recherche avec suggestions. « onchoisir » reçoit l'objet choisi ({id, nom, type}).
  // « termes » (mode Modifier) : propose aussi les termes de classement (tous les axes si "", sinon cet axe ;
  // null : aucun) ; un terme choisi arrive avec « ref » et « terme ». « fiches » = false : termes seulement.
  // « source » : fonction texte → [{cle, nom, quoi, raison?}] qui remplace la recherche des fiches (page d'un tag :
  // tags et modèles) ; une suggestion avec « raison » est grisée (pas choisissable), la raison en infobulle.
  // « tags » : ids de tags séparés par des virgules, seules les fiches qui ont l'un d'eux (propriété « fiches · tag X »).
  import { api } from "./api.js";
  import { fusionnerResultats } from "./liens.js";
  import { univers } from "./univers.svelte.js";

  let { onchoisir, onvalider = null, placeholder = "Chercher…", type = "", autofocus = false, parUnivers = false,
    termes = null, fiches = true, source = null, tags = "" } = $props();
  let texte = $state("");
  let resultats = $state([]);
  let actif = $state(-1);
  let minuteur;

  function saisir() {
    clearTimeout(minuteur);
    // « source » peut répondre tout de suite ou plus tard (promesse) : seule la réponse au dernier texte compte
    if (source) {
      const t = texte.trim();
      Promise.resolve(t ? source(t) : []).then((r) => { if (texte.trim() === t) { resultats = r; actif = -1; } })
        .catch(() => (resultats = []));
      return;
    }
    if (texte.trim().length < 2) { resultats = []; return; }
    minuteur = setTimeout(async () => {
      try {
        const [t, f] = await Promise.all([
          termes === null ? [] : api.chercherTermes(texte, termes),
          fiches ? api.chercher(texte, type, parUnivers ? univers.choix : "", tags) : [],
        ]);
        resultats = termes === null ? f.map((x) => ({ ...x, cle: x.id, quoi: x.type })) : fusionnerResultats(t, f);
        actif = -1;
      } catch { resultats = []; }
    }, 200);
  }

  function choisir(r) {
    if (r.raison) return;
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
      else if (onvalider && texte.trim()) {
        const t = texte.trim();
        Promise.resolve(onvalider(t)).then((ok) => { if (ok === true && texte.trim() === t) texte = ""; });
        resultats = [];
      }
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
      {#each resultats as r, i (r.cle)}
        <li class:actif={i === actif}>
          <button type="button" onmousedown={() => choisir(r)} disabled={!!r.raison} title={r.raison ?? ""}>
            {#if r.raison}🔒 {/if}{r.nom} <span class="discret">{r.quoi}{#if r.sous}{" · sous " + r.sous}{/if}</span>
          </button>
        </li>
      {/each}
    </ul>
  {/if}
</div>
