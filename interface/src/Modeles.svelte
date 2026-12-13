<script>
  // Tous les modèles : l'arbre des types (principaux, puis sous-types), chacun ouvre son modèle.
  let { types = [] } = $props();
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

<h1>Modèles des types</h1>
<p class="discret">Pour chaque type, quels liens sont obligatoires, facultatifs ou interdits. Un sous-type hérite
  des règles de son type (un archipel est un lieu), sauf celles qu'il change.</p>
<ul class="arbre-modeles">
  {#each lignes as t (t.code)}
    <li style={`padding-left: ${t.profondeur * 18}px`}>
      <a href={"#/modele/" + encodeURIComponent(t.code)}>{t.libelle ?? t.code}</a>
      <span class="discret">{t.objets} fiche{t.objets > 1 ? "s" : ""}</span>
    </li>
  {/each}
</ul>
