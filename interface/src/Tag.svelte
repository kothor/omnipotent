<script>
  // Page d'un tag (mode « Tags ») : son chemin, ses fiches, ses règles avec d'autres tags et les modèles qui le
  // posent. En lecture : on le règle encore par la CLI (« terme AXE TERME --avec … », « modele M --tag … »).
  import { api } from "./api.js";
  let { id } = $props();
  let t = $state(null);
  let erreur = $state("");
  api.tag(id).then((x) => (t = x)).catch((e) => (erreur = e.message));
  const n = (x) => x.toLocaleString("fr");
</script>

<section class="detail-objet">
{#if erreur}<p class="erreur">{erreur}</p>
{:else if t}
  <p class="discret chemin-objet">Tag · {t.chemin.join(" › ")}</p>
  <h1>{t.libelle}</h1>
  <p class="discret">{n(t.fiches)} fiche{t.fiches > 1 ? "s" : ""} (classées ainsi, ou d'un modèle qui le rend obligatoire){#if t.definition}&nbsp;· {t.definition}{/if}</p>
  <div class="carte">
    <h3>Avec d'autres tags</h3>
    {#if t.regles.length}
      <table><thead><tr><th>Tag</th><th>Règle</th><th>D'où elle vient</th></tr></thead><tbody>
        {#each t.regles as r (r.id)}
          <tr><td><a href={"#/tag/" + encodeURIComponent(r.id)}>{r.libelle}</a></td>
            <td><span class={"pastille-regle " + r.regle}>{r.regle}</span></td>
            <td class="discret">{r.pose_ici ? "posée sur ce tag" : `posée sur « ${r.libelle} » (un interdit vaut dans les deux sens)`}</td></tr>
        {/each}
      </tbody></table>
    {:else}<p class="discret">Aucune règle avec d'autres tags.</p>{/if}
  </div>
  <div class="carte">
    <h3>Modèles qui le posent</h3>
    {#if t.modeles.length}
      <table><thead><tr><th>Modèle</th><th>Règle</th></tr></thead><tbody>
        {#each t.modeles as m (m.type)}
          <tr><td><a href={"#/modele/" + encodeURIComponent(m.type)}>{m.libelle}</a></td>
            <td><span class={"pastille-regle " + m.regle}>{m.regle}</span></td></tr>
        {/each}
      </tbody></table>
    {:else}<p class="discret">Aucun modèle ne le rend obligatoire, facultatif ou interdit.</p>{/if}
  </div>
  <p class="discret">Pour l'instant en lecture seule : la page modifiable vient ensuite.</p>
{:else}<p class="discret">Chargement…</p>{/if}
</section>
