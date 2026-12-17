<script>
  // Page d'une propriété (mode « Propriétés », adresse #/valeur/…), mise en page comme un modèle : les modèles qui l'utilisent, en blocs
  // Obligatoires / Facultatives / Interdites. En lecture : les valeurs partagées et réglables viendront ensuite.
  import { api } from "./api.js";
  import BlocsRegles from "./BlocsRegles.svelte";
  let { code } = $props();
  let v = $state(null);
  let erreur = $state("");
  api.valeur(code).then((x) => (v = x)).catch((e) => (erreur = e.message));
  const n = (x) => x.toLocaleString("fr");
</script>

<section class="detail-objet">
{#if erreur}<p class="erreur">{erreur}</p>
{:else if v}
  <p class="discret chemin-objet">Propriété</p>
  <h1>{v.libelle} <span class="type-valeur">{v.type}</span></h1>
  <p class="discret">{n(v.fiches)} fiche{v.fiches > 1 ? "s" : ""} ont cette propriété</p>
  <BlocsRegles titre="Modèles" entetes={["Nom dans ce modèle", "Au plus", "Fiches qui l'ont"]}
    aides={{ obligatoire: "Chaque fiche du modèle doit l'avoir.", facultatif: "Une fiche du modèle peut l'avoir.",
             interdit: "Aucune fiche du modèle ne doit l'avoir." }}
    lignes={v.modeles.map((m) => ({ cle: m.type, libelle: m.type, href: "#/modele/" + encodeURIComponent(m.type),
      regle: m.regle, verrouillee: m.verrouillee,
      colonnes: [m.libelle_champ, m.maximum ?? "∞", `${n(m.fiches_qui_ont)} / ${n(m.fiches)}`] }))} />
  <p class="discret">En lecture pour l'instant : une propriété partagée entre modèles, réglable ici, vient ensuite.</p>
{:else}<p class="discret">Chargement…</p>{/if}
</section>
