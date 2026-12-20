<script>
  // Mode « Propriétés spéciales » (Kothor, 20/12) : la liste fixée par l'appli, en consultation seule. On ne peut
  // pas en créer ; un modèle en prend une (« + Ajouter une propriété » › Propriétés spéciales) et lui donne son nom.
  let { liste = [], choisie = "" } = $props();
  const TYPES = { date: "date", "booléen": "case à cocher", fiches: "fiches", "fiches ou date": "fiches ou date" };
  function typeDe(s) {
    const t = TYPES[s.type] ?? s.type;
    if (!s.vers) return t + (s.calculee ? " (calculée)" : "");
    const vers = s.vers === "ici" ? "fiches du même modèle" : `fiches de ${s.vers}`;
    return t.replace("fiches", vers) + (s.calculee ? " (calculée)" : "");
  }
  const MONTRES = 6;
  // la ligne choisie à gauche : en vue
  function enVue(code) {
    return (el) => { if (code === choisie) el.scrollIntoView({ block: "nearest" }); };
  }
</script>

<section class="speciales">
  <h1>Propriétés spéciales</h1>
  <p class="discret">Les propriétés dont l'appli se sert elle-même (frise, carte, lignées, sous-éléments). La liste est
    fixe ; on la consulte ici. Sur un modèle : « + Ajouter une propriété », puis le type « Propriétés spéciales » ; on
    peut alors la renommer et régler son nombre, pas son type. 🔒 : imposée par une famille de modèles.</p>
  <table class="table-speciales">
    <thead><tr><th>Propriété</th><th>Type</th><th>À quoi elle sert</th><th>Imposée par</th>
      <th>Modèles qui l'ont (son nom sur le modèle)</th></tr></thead>
    <tbody>
      {#each liste as s (s.code)}
        <tr class:choisie={s.code === choisie} {@attach enVue(s.code)}>
          <td class="nom-speciale">{s.imposee_par.length ? "🔒 " : ""}{s.libelle}</td>
          <td>{typeDe(s)}</td>
          <td>{s.usage}{s.plusieurs ? " (plusieurs par modèle)" : ""}</td>
          <td>{#each s.imposee_par as c, i (c)}{#if i}{", "}{/if}<a href={"#/modele/" + encodeURIComponent(c)}>{c}</a>{:else}<span class="discret">—</span>{/each}</td>
          <td>{#each s.modeles.slice(0, MONTRES) as x, i (x.modele + x.nom)}{#if i}{" · "}{/if}<a href={"#/modele/" + encodeURIComponent(x.modele)}>{x.modele}</a>{#if x.nom !== s.libelle}{` « ${x.nom} »`}{/if}{/each}{#if s.modeles.length > MONTRES}<span class="discret">{` … et ${s.modeles.length - MONTRES} autres`}</span>{/if}{#if !s.modeles.length}<span class="discret">aucun pour l'instant</span>{/if}</td>
        </tr>
      {/each}
    </tbody>
  </table>
</section>

<style>
  .speciales { padding: 1rem 1.6rem; }
  .table-speciales { border-collapse: collapse; width: 100%; }
  .table-speciales th { text-align: left; font-weight: normal; font-size: 0.8rem; color: var(--discret);
    padding: 0.4rem 0.6rem; border-bottom: 1px solid var(--bord); }
  .table-speciales td { padding: 0.55rem 0.6rem; border-bottom: 1px solid var(--bord); vertical-align: top; }
  .nom-speciale { font-weight: 600; white-space: nowrap; }
  tr.choisie { background: var(--panneau); }
</style>
