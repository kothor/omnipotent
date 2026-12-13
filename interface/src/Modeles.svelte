<script>
  // Écran « Modèles » : l'arbre des modèles à gauche, le modèle choisi à droite (sans changer de page).
  // Dans l'arbre : un clic ouvre un modèle ; « + » sur une ligne crée un sous-modèle ; on range un modèle sous
  // un autre en le glissant dessus (ou sur « Racine »).
  import { api } from "./api.js";
  import Modele from "./Modele.svelte";
  import { enfantsParParent, racines } from "./types.js";

  let { types = [], choisi = null, version = 0 } = $props();
  let ouverts = $state({});      // {code: true} branches dépliées
  let creationSous = $state(null); // code du parent où l'on crée un sous-modèle ("" : racine)
  let nom = $state("");
  let erreur = $state("");
  let message = $state("");
  let glisse = $state(null);     // code du modèle qu'on déplace
  let survol = $state(null);     // code de la ligne survolée pendant le glisser ("" : racine)

  const enfants = $derived(enfantsParParent(types));
  const parCode = $derived(Object.fromEntries(types.map((t) => [t.code, t])));
  // l'adresse peut donner le nom affiché (« #/modele/Histoire ») au lieu du code (« Événement »)
  const code = $derived(parCode[choisi] ? choisi : types.find((t) => t.libelle === choisi)?.code ?? choisi);

  // le modèle choisi et ses parents sont dépliés
  $effect(() => {
    let c = code;
    while (c && parCode[c]) { const p = parCode[c].parent; if (p) ouverts[p] = true; c = p; }
  });

  // total d'un modèle : ses fiches et celles de tous ses sous-modèles (comme la barre de gauche)
  const totaux = $derived.by(() => {
    const res = {};
    const compter = (code) => {
      if (code in res) return res[code];
      res[code] = parCode[code]?.objets ?? 0;  // garde contre une boucle
      res[code] += (enfants[code] ?? []).reduce((n, t) => n + compter(t.code), 0);
      return res[code];
    };
    for (const t of types) compter(t.code);
    return res;
  });

  // deux arbres, rangés comme la barre de gauche : les modèles ordinaires, puis les éléments spéciaux
  const lignes = $derived.by(() => {
    const deplier = (liste) => {
      const res = [];
      const parcourir = (ts, profondeur) => {
        for (const t of ts) {
          res.push({ ...t, profondeur, branche: !!enfants[t.code]?.length });
          if (ouverts[t.code]) parcourir(enfants[t.code] ?? [], profondeur + 1);
        }
      };
      parcourir(liste, 0);
      return res;
    };
    const { ordinaires, speciaux } = racines(types);
    return { ordinaires: deplier(ordinaires), speciaux: deplier(speciaux) };
  });

  const lien = (code) => "#/modele/" + encodeURIComponent(code);
  const ouvrir = (code) => (location.hash = lien(code));

  function commencerCreation(parent) {
    creationSous = parent; nom = ""; erreur = "";
    if (parent) ouverts[parent] = true;
  }

  async function creer() {
    const n = nom.trim().split(/\s+/).join(" ");
    if (!n) { creationSous = null; return; }
    erreur = "";
    try {
      await api.nouveauModele(n, creationSous || null);
      creationSous = null;
      window.dispatchEvent(new Event("omnipotent:change"));
      ouvrir(n);
    } catch (e) { erreur = e.message; }
  }

  // un modèle ne se range ni sous lui-même ni sous un de ses sous-modèles
  function descend(code, de) {
    for (let c = code; c; c = parCode[c]?.parent) if (c === de) return true;
    return false;
  }
  const accepte = (cible) => glisse && glisse !== cible && !(cible && descend(cible, glisse))
    && (parCode[glisse]?.parent ?? "") !== cible;

  async function deposer(cible) {
    const code = glisse;
    glisse = null; survol = null;
    if (!code || !accepte_(code, cible)) return;
    erreur = ""; message = "";
    try {
      await api.rangerModele(code, cible || null);
      message = cible ? `« ${nomDe(code)} » est maintenant sous « ${nomDe(cible)} ».` : `« ${nomDe(code)} » est maintenant un modèle racine.`;
      if (cible) ouverts[cible] = true;
      window.dispatchEvent(new Event("omnipotent:change"));
    } catch (e) { erreur = e.message; }
  }
  const accepte_ = (code, cible) => code !== cible && !(cible && descend(cible, code)) && (parCode[code]?.parent ?? "") !== cible;
  const nomDe = (code) => parCode[code]?.libelle ?? code;
</script>

<!-- une ligne de l'arbre (modèles ordinaires et éléments spéciaux) -->
{#snippet noeud(t)}
  <li class="noeud" class:choisi={t.code === code} class:survol={survol === t.code}
      style={`padding-left: ${4 + t.profondeur * 16}px`}
      draggable="true"
      ondragstart={(e) => { glisse = t.code; e.dataTransfer.effectAllowed = "move"; }}
      ondragend={() => { glisse = null; survol = null; }}
      ondragover={(e) => { if (accepte(t.code)) { e.preventDefault(); survol = t.code; } }}
      ondragleave={() => { if (survol === t.code) survol = null; }}
      ondrop={(e) => { e.preventDefault(); deposer(t.code); }}>
    {#if t.branche}
      <button class="pli" onclick={() => (ouverts[t.code] = !ouverts[t.code])}
              title={ouverts[t.code] ? "Replier" : "Déplier"}>{ouverts[t.code] ? "▾" : "▸"}</button>
    {:else}<span class="pli"></span>{/if}
    <a href={lien(t.code)}>{t.libelle ?? t.code}</a>
    <span class="discret" title={t.branche ? `${t.objets} directement dans ce modèle, le reste dans ses sous-modèles` : ""}>{totaux[t.code]}</span>
    <button class="plus" onclick={() => commencerCreation(t.code)} title={`Créer un sous-modèle de « ${t.libelle ?? t.code} »`}>+</button>
  </li>
  {#if creationSous === t.code}
    <li style={`padding-left: ${20 + (t.profondeur + 1) * 16}px`}>
      <!-- svelte-ignore a11y_autofocus -->
      <input class="nouveau-modele" placeholder="Nom du sous-modèle" bind:value={nom} autofocus
             onkeydown={(e) => { if (e.key === "Enter") creer(); if (e.key === "Escape") creationSous = null; }}
             onblur={() => { if (!nom.trim()) creationSous = null; }} />
    </li>
  {/if}
{/snippet}

<div class="ecran-modeles">
  <nav class="arbre-modeles">
    <h1>Modèles</h1>
    <p class="discret">Chaque fiche a un modèle. Un sous-modèle hérite de son parent. Glisser un modèle sur un
      autre pour l'y ranger.</p>
    {#if erreur}<p class="erreur">{erreur}</p>{/if}
    {#if message}<p class="ok">{message}</p>{/if}
    <ul>
      {#each lignes.ordinaires as t (t.code)}{@render noeud(t)}{/each}
      {#if creationSous === ""}
        <li>
          <!-- svelte-ignore a11y_autofocus -->
          <input class="nouveau-modele" placeholder="Nom du modèle" bind:value={nom} autofocus
                 onkeydown={(e) => { if (e.key === "Enter") creer(); if (e.key === "Escape") creationSous = null; }}
                 onblur={() => { if (!nom.trim()) creationSous = null; }} />
        </li>
      {/if}
    </ul>
    <div class="racine" class:survol={survol === ""}
         ondragover={(e) => { if (accepte("")) { e.preventDefault(); survol = ""; } }}
         ondragleave={() => { if (survol === "") survol = null; }}
         ondrop={(e) => { e.preventDefault(); deposer(""); }} role="list">
      {#if glisse}Déposer ici : modèle racine{:else}<button class="lien" onclick={() => commencerCreation("")}>+ Nouveau modèle racine</button>{/if}
    </div>
    {#if lignes.speciaux.length}
      <!-- même ordre que la barre de gauche ; « Type » = la fiche de chaque modèle (son nom, son historique) -->
      <h2 class="speciaux" title="Ils servent à décrire le monde sans en être des fiches">Éléments spéciaux</h2>
      <ul>
        {#each lignes.speciaux as t (t.code)}{@render noeud(t)}{/each}
      </ul>
    {/if}
  </nav>

  <section class="detail-modele">
    {#if choisi}
      {#key `${version}|${choisi}`}<Modele type={choisi} />{/key}
    {:else}
      <p class="discret">Choisir un modèle à gauche pour voir ce qu'il demande à ses fiches.</p>
    {/if}
  </section>
</div>
