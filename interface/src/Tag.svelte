<script>
  // Page d'un tag (mode « Tags »), mise en page comme un modèle : ses règles avec d'autres tags et les modèles qui
  // le posent, ensemble dans les blocs Obligatoires / Facultatives / Interdites. Un axe (Nature, Sorte…) s'affiche comme un tag
  // parent. En lecture : on le règle encore par la CLI (« terme AXE TERME --avec … », « modele M --tag … »).
  import { api } from "./api.js";
  import BlocsRegles from "./BlocsRegles.svelte";
  let { id } = $props();
  let t = $state(null);
  let erreur = $state("");
  api.tag(id).then((x) => (t = x)).catch((e) => (erreur = e.message));
  const n = (x) => x.toLocaleString("fr");
  const lien = (tid) => "#/tag/" + encodeURIComponent(tid);
</script>

<section class="detail-objet">
{#if erreur}<p class="erreur">{erreur}</p>
{:else if t}
  <p class="discret chemin-objet">Tag{#each t.chemin as c, i (i)}&nbsp;› <a href={lien(c.id)}>{c.libelle}</a>{/each}</p>
  <h1>{t.libelle}</h1>
  <p class="discret">{n(t.fiches)} fiche{t.fiches > 1 ? "s" : ""} (classées ainsi, ou d'un modèle qui le rend obligatoire){#if t.definition}&nbsp;· {t.definition}{/if}</p>
  {#if t.sous_tags.length}
    <p class="sous-tags">Tags dessous : {#each t.sous_tags as s, i (s.id)}{i ? ", " : ""}<a href={lien(s.id)}>{s.libelle}</a>{/each}</p>
  {/if}
  <!-- un seul jeu de blocs (Kothor, 16/12) : les autres tags et les modèles ensemble, leur nature sur chaque ligne -->
  <BlocsRegles titre="Avec ce tag" entetes={["D'où vient la règle"]}
    aides={{ obligatoire: "Toujours avec ce tag.", facultatif: "Peut aller avec ce tag.",
             interdit: "Jamais avec ce tag." }}
    lignes={[
      ...t.regles.map((r) => ({ cle: r.id, libelle: r.libelle, href: lien(r.id), regle: r.regle, nature: "tag",
        colonnes: [r.pose_ici ? "posée sur ce tag" : `posée sur « ${r.libelle} » (vaut dans les deux sens)`] })),
      ...t.modeles.map((m) => ({ cle: "modele:" + m.type, libelle: m.libelle, href: "#/modele/" + encodeURIComponent(m.type),
        regle: m.regle, nature: "modèle", colonnes: ["posée sur le modèle"] })),
    ]} />
  <p class="discret">En lecture pour l'instant : le glisser d'un bloc à l'autre viendra avec la page modifiable.</p>
{:else}<p class="discret">Chargement…</p>{/if}
</section>
