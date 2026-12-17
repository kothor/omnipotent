<script>
  // panneau « Tests » : ouvrir un environnement de test (la version actuelle, numéro 0), ou choisir une demande de
  // fusion ouverte et ouvrir sa version, sur une copie de la base.
  import { api } from "./api.js";
  import Consigne from "./Consigne.svelte";

  // relancer : {numero, titre} — bouton « Mettre à jour les données » de la version d'essai (copie neuve)
  let { onfermer, relancer = null } = $props();
  let liste = $state(null);
  let erreur = $state("");
  let essai = $state(null);  // état de la préparation, suivi par /api/etat

  if (relancer) essayer(relancer, true);
  else api.essaisPrs().then((r) => (liste = r)).catch((e) => (erreur = e.message));

  const date = (iso) => iso ? new Date(iso).toLocaleString("fr", { day: "numeric", month: "long", hour: "2-digit", minute: "2-digit" }) : "";

  async function essayer(pr, rafraichir = false) {
    erreur = "";
    try { await api.lancerEssai({ numero: pr.numero, titre: pr.titre, rafraichir }); } catch (e) { erreur = e.message; return; }
    let perdu = 0;  // omnipotent a redémarré pendant la préparation : il ne la connaît plus
    for (;;) {
      await new Promise((r) => setTimeout(r, 700));
      let etat;
      try { etat = (await api.etat()).essais; } catch (e) { erreur = e.message; essai = null; return; }
      if (etat?.statut === "lance") { location.href = etat.url; return; }
      if (etat?.statut === "erreur") { erreur = etat.erreur; essai = null; return; }
      if (etat?.statut === "preparation") { essai = etat; perdu = 0; continue; }
      if (++perdu >= 8) {  // l'essai qui tournait déjà a été cherché au redémarrage : il n'y en a pas
        erreur = "La préparation de l'essai a été interrompue (omnipotent a redémarré entre-temps). Relance l'essai.";
        essai = null; return;
      }
    }
  }
</script>

<div class="fond-essais" onclick={(e) => { if (e.target === e.currentTarget && !essai) onfermer(); }} role="presentation">
  <div class="panneau-essais" role="dialog" aria-label="Tests">
    <h1>Tests</h1>
    {#if !essai}
      <p><button class="principal" onclick={() => essayer({ numero: 0, titre: "" })}>Ouvrir un environnement de test</button>
        <span class="discret">La version actuelle d'omnipotent, sur une copie de ta base, sans PR.</span></p>
    {/if}
    <h2>Essayer une PR avant de la fusionner</h2>
    <p class="discret">La version (de test ou de la PR) s'ouvre sur une <strong>copie</strong> de ta base : elle ne synchronise rien et
      n'envoie rien. Tu peux tout y modifier sans risque. La copie est gardée pour l'essai suivant (il démarre alors tout de
      suite) si tu n'y as rien changé ; sinon elle est effacée. « Mettre à jour les données », dans l'essai, en refait une neuve.</p>
    {#if essai}
      <div class="progression">
        <p>{#if essai.numero === 0}<strong>Environnement de test</strong>{:else}<strong>PR #{essai.numero}</strong> {essai.titre}{/if}</p>
        <p>{essai.etape}…</p>
        <progress></progress>
      </div>
    {:else if liste === null && !erreur}
      <p>Recherche des PR ouvertes…</p>
    {:else if liste}
      {#if liste.remarque}<p class="discret">{liste.remarque}</p>{/if}
      {#if liste.prs.length}
        <ul class="liste-essais">
          {#each liste.prs as pr (pr.numero)}
            <li>
              <button class="principal" onclick={() => essayer(pr)}>Essayer</button>
              <span><strong>#{pr.numero}</strong>
                {#if pr.url}<a class="lien-pr" href={pr.url} target="_blank" rel="noopener noreferrer"
                   title="Ouvrir la PR sur GitHub : description, fichiers changés, bouton de fusion">{pr.titre || "(titre indisponible)"} ↗</a>
                {:else}{pr.titre || "(titre indisponible)"}{/if}
                <Consigne valeur={pr.consigne} />
                {#if pr.brouillon}<span class="badge">brouillon</span>{/if}
                {#if pr.maj}<span class="discret">· mise à jour le {date(pr.maj)}</span>{/if}</span>
            </li>
          {/each}
        </ul>
      {:else}<p>Aucune PR ouverte en ce moment.</p>{/if}
    {/if}
    {#if erreur}<p class="erreur" style="white-space: pre-wrap">{erreur}</p>{/if}
    {#if !essai}<p><button onclick={onfermer}>Fermer</button></p>{/if}
  </div>
</div>
