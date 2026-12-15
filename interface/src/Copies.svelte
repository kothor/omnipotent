<script>
  // Copies de sauvegarde datées : la liste, « Faire une copie maintenant » (avec un nom facultatif), et, pour
  // chaque copie, « Restaurer », « Nommer » (une copie nommée est gardée, hors ménage) et « Supprimer ».
  import { api } from "./api.js";

  let info = $state(null);
  let erreur = $state("");
  let message = $state("");
  let confirmer = $state(null);   // { nom, quoi: "restaurer" | "supprimer" } : la confirmation demandée
  let edition = $state(null);     // nom de la copie dont on change le nom
  let titreEdite = $state("");
  let titreNouvelle = $state("");  // nom de la prochaine copie faite à la main (facultatif)
  let occupe = $state(false);     // une demande (nommer, supprimer) attend la réponse
  let confirmerPret = $state(false);  // « Oui » cliquable seulement un instant après la question (pas de double clic)

  $effect(() => {
    confirmerPret = false;
    if (!confirmer) return;
    const minuterie = setTimeout(() => (confirmerPret = true), 600);
    return () => clearTimeout(minuterie);
  });

  async function charger() {
    try { info = await api.copies(); erreur = info.erreur || ""; } catch (e) { erreur = e.message; }
  }
  charger();

  // une copie en cours (quotidienne ou demandée) : on suit jusqu'à la fin
  $effect(() => {
    if (!info?.en_cours) return;
    const minuterie = setInterval(async () => {
      await charger();
      if (!info?.en_cours) {
        clearInterval(minuterie);
        if (!erreur && info.derniere) message = `Copie faite : ${info.derniere.titre ? `« ${info.derniere.titre} »` : info.derniere.nom}.`;
      }
    }, 1500);
    return () => clearInterval(minuterie);
  });

  // tant que la liste n'est pas chargée, ou qu'une copie se fait, on ne peut rien lancer
  const bloque = $derived(!info || info.en_cours || occupe);
  const nommees = $derived(info ? info.copies.filter((c) => c.titre).length : 0);
  const maxNommees = $derived(info?.garder?.nommees ?? 10);

  async function copier() {
    message = ""; erreur = "";
    try { await api.faireCopie(titreNouvelle.trim()); } catch (e) { erreur = e.message; return; }
    titreNouvelle = "";
    await charger();
  }

  async function restaurer(nom) {
    confirmer = null; message = ""; erreur = "";
    try { await api.restaurerCopie(nom); } catch (e) { erreur = e.message; return; }
    // l'avancement s'affiche comme une synchronisation, puis la page se recharge
    window.dispatchEvent(new Event("omnipotent:suivre"));
    message = "Restauration lancée : la copie de l'état actuel est faite d'abord, puis la base est reconstruite et envoyée.";
    setTimeout(charger, 3000);
  }

  async function supprimer(c) {
    confirmer = null; message = ""; erreur = ""; occupe = true;
    try {
      await api.supprimerCopie(c.nom);
      message = `Copie ${c.titre ? `« ${c.titre} »` : `du ${date(c.le)}`} supprimée.`;
    } catch (e) { erreur = e.message; }
    occupe = false;
    await charger();
  }

  function commencerNom(c) {
    confirmer = null; edition = c.nom; titreEdite = c.titre || "";
  }

  async function enregistrerNom(c, titre) {
    message = ""; erreur = ""; occupe = true;
    try {
      const r = await api.nommerCopie(c.nom, titre.trim());
      edition = null;
      if (r.efface) message = `Nom retiré : cette copie était en trop pour le ménage, elle a été effacée.`;
    } catch (e) { erreur = e.message; }
    occupe = false;
    await charger();
  }

  function touche(e, c) {
    if (e.key === "Enter") enregistrerNom(c, titreEdite);
    if (e.key === "Escape") edition = null;
  }

  // date courte, sur une seule ligne (la ligne de la copie reste d'une seule hauteur)
  const date = (iso) => iso ? new Date(iso).toLocaleString("fr", { weekday: "short", day: "numeric", month: "short", year: "numeric", hour: "2-digit", minute: "2-digit" }) : "?";
  const taille = (o) => o >= 1e6 ? `${Math.round(o / 1e6)} Mo` : `${Math.round(o / 1e3)} ko`;
</script>

<h1>Copies de sauvegarde</h1>
<p class="discret">
  Une copie datée de toutes les fiches (catalogues, historique et images compris) est faite <strong>chaque jour</strong>
  au premier lancement, et juste avant chaque restauration. On garde les {info?.garder?.par_sorte?.["quotidienne"] ?? 6}
  dernières quotidiennes plus une par semaine sur les {info?.garder?.semaines ?? 4} semaines d'avant, les
  {info?.garder?.par_sorte?.["à la demande"] ?? 5} dernières faites à la demande et les
  {info?.garder?.par_sorte?.["avant une restauration"] ?? 5} dernières faites avant une restauration : dès qu'une copie
  est faite, la plus ancienne de la même sorte est effacée. Une copie <strong>nommée</strong> est gardée : le ménage
  ne l'efface jamais ({maxNommees} copies nommées au plus).
  {#if info?.dossier}<br />Dossier : <code>{info.dossier}</code>{/if}
</p>
{#if info?.temoins}
  <p class="info">Version d'essai : ce sont des <strong>copies témoins</strong> de tes vraies copies (mêmes dates et
    noms, sans les fiches). Nommer, supprimer et faire de nouvelles copies s'essaient ici sans toucher tes vraies
    copies ; « Restaurer » n'est pas possible.</p>
{/if}
<p class="copie-nouvelle">
  <input type="text" placeholder="Nom (facultatif), ex. Avant le grand ménage" bind:value={titreNouvelle}
         maxlength={info?.garder?.longueur_nom ?? 80} disabled={bloque}
         onkeydown={(e) => e.key === "Enter" && !bloque && copier()} />
  <button class="principal" onclick={copier} disabled={bloque}>💾 Faire une copie maintenant</button>
  {#if !info && !erreur}<span class="discret">Chargement…</span>
  {:else if info?.en_cours}<span class="discret">Copie en cours…</span>{/if}
</p>
{#if message}<p class="ok">{message}</p>{/if}
{#if erreur}<p class="erreur" style="white-space: pre-wrap">{erreur}</p>{/if}

{#if info}
  {#if info.copies.length}
    <!-- largeurs fixes : nommer, confirmer… ne décalent jamais le reste de la page -->
    <table class="liste copies">
      <colgroup><col class="c-nom" /><col class="c-date" /><col class="c-fiches" /><col class="c-taille" />
        <col class="c-raison" /><col class="c-actions" /></colgroup>
      <thead><tr><th>Nom</th><th>Date</th><th>Fiches</th><th>Taille</th><th>Raison</th><th></th></tr></thead>
      <tbody>
        {#each info.copies as c (c.nom)}
          <tr class:nommee={c.titre}>
            <td class="nom-copie">
              {#if edition === c.nom}
                <!-- svelte-ignore a11y_autofocus -->
                <input type="text" bind:value={titreEdite} maxlength={info.garder?.longueur_nom ?? 80} autofocus
                       placeholder="Nom de la copie" onkeydown={(e) => touche(e, c)} />
                <button class="principal" onclick={() => enregistrerNom(c, titreEdite)} disabled={occupe}>Enregistrer</button>
                <button onclick={() => (edition = null)}>Annuler</button>
              {:else if c.titre}
                <strong>{c.titre}</strong> <span class="garde" title="Gardée : le ménage automatique ne l'efface jamais">📌 gardée</span>
                <button class="lien" onclick={() => commencerNom(c)} disabled={bloque}>Renommer</button>
                <button class="lien" onclick={() => enregistrerNom(c, "")} disabled={bloque}
                        title="La copie redevient soumise au ménage automatique">Retirer le nom</button>
              {:else}
                <button class="lien" onclick={() => commencerNom(c)} disabled={bloque || nommees >= maxNommees}
                        title={nommees >= maxNommees ? `Déjà ${maxNommees} copies nommées : retirer un nom d'abord` : "Donner un nom : la copie sera gardée"}>
                  ✎ Nommer</button>
              {/if}
            </td>
            <td class="date-copie" title={c.nom}>{date(c.le)}</td>
            <td>{c.fiches?.toLocaleString("fr") ?? "?"}</td>
            <td>{taille(c.taille)}</td>
            <td class="raison-copie">{c.raison}</td>
            <td class="actions-copie">
              <!-- la question prend la place des deux boutons (sous la souris : du texte, pas un bouton) ;
                   « Annuler » vient ensuite, « Oui » tout au bout, et « Oui » n'est cliquable qu'après un instant -->
              {#if confirmer?.nom === c.nom && confirmer.quoi === "restaurer"}
                <span class="erreur question-copie">Remplacer toute la base ?</span>
                <button onclick={() => (confirmer = null)}>Annuler</button>
                <button class="principal" onclick={() => restaurer(c.nom)} disabled={!confirmerPret}>Oui, restaurer</button>
              {:else if confirmer?.nom === c.nom && confirmer.quoi === "supprimer"}
                <span class="erreur question-copie">Supprimer définitivement ?</span>
                <button onclick={() => (confirmer = null)}>Annuler</button>
                <button class="danger" onclick={() => supprimer(c)} disabled={!confirmerPret}>Oui, supprimer</button>
              {:else}
                <button onclick={() => (confirmer = { nom: c.nom, quoi: "restaurer" })} disabled={bloque || info.temoins}
                        title={info.temoins ? "Pas de restauration dans une version d'essai" : ""}>Restaurer</button>
                <button class="supprimer" onclick={() => (confirmer = { nom: c.nom, quoi: "supprimer" })} disabled={bloque}
                        title="Supprimer cette copie (une confirmation est demandée)">Supprimer</button>
              {/if}
            </td>
          </tr>
        {/each}
      </tbody>
    </table>
    <p class="discret">Restaurer remet <strong>toutes</strong> les fiches dans l'état de la copie (seules celles qui ont
      changé depuis sont réécrites : c'est rapide), puis l'envoie au cloud comme un changement normal. L'état actuel est copié juste avant : pour annuler une restauration, restaurer
      cette copie-là (raison « avant la restauration… »). Supprimer une copie est définitif (pas de corbeille).</p>
  {:else}
    <p class="discret">Aucune copie pour l'instant.</p>
  {/if}
{/if}
