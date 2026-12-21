<script>
  import { nombre } from "./format.js";
  // Liste déroulante en haut de la barre de gauche (Kothor, 16/12) : sur quel type d'objet on travaille. Fiches
  // (un modèle ouvre ses fiches), Modèles (il ouvre son réglage), Tags. Le choix suit l'adresse. Plus de mode
  // « Propriétés » : une propriété appartient à son modèle ou à sa fiche, elle se règle là (Kothor, 17/12).
  let { mode, comptes = {}, onchoisir } = $props();
  // « Propriétés spéciales » : la liste fixée par l'appli, en consultation seule (Kothor, 20/12)
  const CHOIX = [["fiches", "Fiches"], ["modeles", "Modèles"], ["tags", "Tags"], ["speciales", "Propriétés spéciales"]];
  const AIDES = {
    fiches: "Un clic sur un modèle ouvre la liste de ses fiches.",
    modeles: "Un clic sur un modèle ouvre son réglage ; « + » crée un sous-modèle ; glisser un modèle sur un autre l'y range.",
    tags: "Les tags (termes de classement, sauf univers), rangés sous leur axe : un clic ouvre la page du tag.",
    speciales: "Les propriétés dont l'appli se sert elle-même (frise, carte, lignées) : liste fixe, en consultation.",
  };
  let ouvert = $state(false);
  let boite;
  const nom = $derived(CHOIX.find(([c]) => c === mode)?.[1] ?? "Fiches");
  function choisir(c) { ouvert = false; if (c !== mode) onchoisir(c); }
  // un clic ailleurs, ou Échap, referme la liste
  $effect(() => {
    if (!ouvert) return;
    const dehors = (e) => { if (!boite?.contains(e.target)) ouvert = false; };
    const echap = (e) => { if (e.key === "Escape") ouvert = false; };
    document.addEventListener("mousedown", dehors);
    document.addEventListener("keydown", echap);
    return () => { document.removeEventListener("mousedown", dehors); document.removeEventListener("keydown", echap); };
  });
</script>

<div class="choix-objet" bind:this={boite}>
  <button class="mode-barre" class:modeles={mode !== "fiches"} aria-haspopup="listbox" aria-expanded={ouvert}
          title={AIDES[mode] + " Cliquer pour changer de type d'objet."} onclick={() => (ouvert = !ouvert)}>
    <span>{nom}</span><span>▾</span></button>
  {#if ouvert}
    <div class="menu" role="listbox">
      {#each CHOIX as [c, libelle] (c)}
        <button class="ligne" class:actif={c === mode} role="option" aria-selected={c === mode} title={AIDES[c]}
                onclick={() => choisir(c)}>{libelle}{#if comptes[c] != null}<span>{nombre(comptes[c])}</span>{/if}</button>
      {/each}
    </div>
  {/if}
</div>
