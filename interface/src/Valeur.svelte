<script>
  // Page d'une valeur (mode « Valeurs ») : son nom, son type, combien de fiches l'ont et chaque modèle qui la
  // déclare, avec sa règle. En lecture : les valeurs partagées (une définition, réglée par modèle) viendront ensuite.
  import { api } from "./api.js";
  let { code } = $props();
  let v = $state(null);
  let erreur = $state("");
  api.valeur(code).then((x) => (v = x)).catch((e) => (erreur = e.message));
  const n = (x) => x.toLocaleString("fr");
</script>

<section class="detail-objet">
{#if erreur}<p class="erreur">{erreur}</p>
{:else if v}
  <p class="discret chemin-objet">Valeur</p>
  <h1>{v.libelle}</h1>
  <p class="discret">{n(v.fiches)} fiche{v.fiches > 1 ? "s" : ""} ont cette valeur</p>
  <div class="carte">
    <h3>Réglage</h3>
    <dl class="reglage-objet"><dt>Nom</dt><dd>{v.libelle}</dd><dt>Type</dt><dd><span class="type-valeur">{v.type}</span></dd></dl>
  </div>
  <div class="carte">
    <h3>Modèles qui l'utilisent</h3>
    <table><thead><tr><th>Modèle</th><th>Nom dans ce modèle</th><th>Règle</th><th>Au plus</th><th>Fiches qui l'ont</th></tr></thead><tbody>
      {#each v.modeles as m (m.type)}
        <tr><td><a href={"#/modele/" + encodeURIComponent(m.type)}>{m.type}</a></td>
          <td>{m.libelle_champ}</td>
          <td>{#if m.verrouillee}<span title={`Imposé par la famille ${m.verrouillee} : verrouillé`}>🔒</span> {/if}<span class={"pastille-regle " + m.regle}>{m.regle}</span></td>
          <td>{m.maximum ?? "∞"}</td>
          <td>{n(m.fiches_qui_ont)} / {n(m.fiches)}</td></tr>
      {/each}
    </tbody></table>
  </div>
  <p class="discret">Pour l'instant en lecture seule : une valeur partagée entre modèles et réglable ici vient ensuite.</p>
{:else}<p class="discret">Chargement…</p>{/if}
</section>
