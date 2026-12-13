<script>
  // Copies de sauvegarde datées : la liste, « Faire une copie maintenant », et « Restaurer ».
  import { api } from "./api.js";

  let info = $state(null);
  let erreur = $state("");
  let message = $state("");
  let confirmer = $state(null);  // nom de la copie dont on demande confirmation de la restauration

  async function charger() {
    try { info = await api.copies(); erreur = info.erreur || ""; } catch (e) { erreur = e.message; }
  }
  charger();

  // une copie en cours (quotidienne ou demandée) : on suit jusqu'à la fin
  $effect(() => {
    if (!info?.en_cours) return;
    const minuterie = setInterval(async () => {
      await charger();
      if (!info?.en_cours) { clearInterval(minuterie); if (!erreur && info.derniere) message = `Copie faite : ${info.derniere.nom}.`; }
    }, 1500);
    return () => clearInterval(minuterie);
  });

  async function copier() {
    message = ""; erreur = "";
    try { await api.faireCopie(); } catch (e) { erreur = e.message; return; }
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

  const date = (iso) => iso ? new Date(iso).toLocaleString("fr", { weekday: "long", day: "numeric", month: "long", year: "numeric", hour: "2-digit", minute: "2-digit" }) : "?";
  const taille = (o) => o >= 1e6 ? `${Math.round(o / 1e6)} Mo` : `${Math.round(o / 1e3)} ko`;
</script>

<h1>Copies de sauvegarde</h1>
<p class="discret">
  Une copie datée de toutes les fiches (catalogues, historique et images compris) est faite <strong>chaque jour</strong>
  au premier lancement, et juste avant chaque restauration. On garde les {info?.garder?.par_sorte?.["quotidienne"] ?? 6}
  dernières quotidiennes plus une par semaine sur les {info?.garder?.semaines ?? 4} semaines d'avant, les
  {info?.garder?.par_sorte?.["à la demande"] ?? 5} dernières faites à la demande et les
  {info?.garder?.par_sorte?.["avant une restauration"] ?? 5} dernières faites avant une restauration : dès qu'une copie
  est faite, la plus ancienne de la même sorte est effacée.
  {#if info?.dossier}<br />Dossier : <code>{info.dossier}</code>{/if}
</p>
<p>
  <button class="principal" onclick={copier} disabled={info?.en_cours}>💾 Faire une copie maintenant</button>
  {#if info?.en_cours}<span class="discret">Copie en cours…</span>{/if}
</p>
{#if message}<p class="ok">{message}</p>{/if}
{#if erreur}<p class="erreur" style="white-space: pre-wrap">{erreur}</p>{/if}

{#if info}
  {#if info.copies.length}
    <table class="liste copies">
      <thead><tr><th>Date</th><th>Fiches</th><th>Taille</th><th>Raison</th><th></th></tr></thead>
      <tbody>
        {#each info.copies as c (c.nom)}
          <tr>
            <td title={c.nom}>{date(c.le)}</td>
            <td>{c.fiches?.toLocaleString("fr") ?? "?"}</td>
            <td>{taille(c.taille)}</td>
            <td>{c.raison}</td>
            <td>
              {#if confirmer === c.nom}
                <span class="erreur">Remplacer toute la base par cette copie ?</span>
                <button class="principal" onclick={() => restaurer(c.nom)}>Oui, restaurer</button>
                <button onclick={() => (confirmer = null)}>Annuler</button>
              {:else}
                <button onclick={() => (confirmer = c.nom)} disabled={info.en_cours}>Restaurer</button>
              {/if}
            </td>
          </tr>
        {/each}
      </tbody>
    </table>
    <p class="discret">Restaurer remet <strong>toutes</strong> les fiches dans l'état de la copie (seules celles qui ont
      changé depuis sont réécrites : c'est rapide), puis l'envoie au cloud comme un changement normal. L'état actuel est copié juste avant : pour annuler une restauration, restaurer
      cette copie-là (raison « avant la restauration… »).</p>
  {:else}
    <p class="discret">Aucune copie pour l'instant.</p>
  {/if}
{/if}
