<script>
  // Page d'accueil : les dernières fiches changées (par qui : Kothor sur ce PC, Claude depuis le cloud…) et les
  // fiches ouvertes récemment dans ce navigateur.
  import { api } from "./api.js";
  import { jourDe, heureDe, nombre } from "./format.js";
  import { fichesRecentes, oublierRecentes } from "./recentes.js";

  let { auteur = "", synchro = false } = $props();  // auteur : celui de ce PC (ses changements sont soulignés)

  const PAS = 100;  // Kothor (16/12) : les 100 derniers
  let limite = $state(PAS);
  let qui = $state("");          // "" : tous les auteurs
  let donnees = $state(null);
  let erreur = $state("");
  let recentes = $state(null);

  $effect(() => {
    const l = limite, a = qui;
    api.derniersChangements(l, a).then((r) => { donnees = r; erreur = ""; }).catch((e) => (erreur = e.message));
  });
  $effect(() => {
    const ids = fichesRecentes();
    if (!ids.length) { recentes = []; return; }
    api.apercus(ids).then((r) => (recentes = r)).catch(() => (recentes = []));
  });

  // une rubrique par jour, dans l'ordre
  const parJour = $derived.by(() => {
    const groupes = [];
    for (const c of donnees?.changements ?? []) {
      const j = jourDe(c.le);
      if (groupes.at(-1)?.jour !== j) groupes.push({ jour: j, lignes: [] });
      groupes.at(-1).lignes.push(c);
    }
    return groupes;
  });

  function choisir(a) { qui = a; limite = PAS; }
  function effacer() { oublierRecentes(); recentes = []; }
</script>

<h1>Bienvenue</h1>
<p class="discret">Choisir un modèle à gauche, ou chercher une fiche en haut.
  {#if synchro}Les changements sont synchronisés avec le cloud automatiquement toutes les quelques minutes, et à la demande avec « Synchroniser ».{/if}</p>

<div class="accueil">
  <section class="bloc-accueil derniers-changements">
    <div class="tete-bloc">
      <h2>Derniers changements</h2>
      {#if donnees?.auteurs.length > 1}
        <div class="choix-auteur" role="group" aria-label="Auteur des changements">
          <button class:actif={qui === ""} onclick={() => choisir("")}>Tous</button>
          {#each donnees.auteurs as a (a)}
            <button class:actif={qui === a} onclick={() => choisir(a)}>{a}</button>
          {/each}
        </div>
      {/if}
    </div>
    {#if erreur}<p class="erreur">{erreur}</p>
    {:else if !donnees}<p class="discret">Chargement…</p>
    {:else if !donnees.changements.length}<p class="discret">Aucun changement depuis l'import de Notion.</p>
    {:else}
      {#each parJour as g (g.jour)}
        <h3 class="jour">{g.jour}</h3>
        <ul class="changements">
          {#each g.lignes as c (c.id)}
            <li>
              <span class="heure">{heureDe(c.le)}</span>
              <span class="auteur-changement" class:moi={c.auteur === auteur}
                    title={c.auteur === auteur ? "Changé sur ce PC" : "Changé par " + c.auteur}>{c.auteur}</span>
              <span class="quoi">
                {#if c.existe}<a href={"#/objet/" + c.id}>{c.nom}</a>{:else}<span>{c.nom}</span>{/if}
                <span class="discret">{c.type}{#if c.supprimee} · à la corbeille{/if}</span>
                <span class="resume">{c.resume}{#if c.nombre > 1} <span class="nombre-changements" title="Changements de cette fiche dans la période affichée : son historique les détaille">{nombre(c.nombre)} changements</span>{/if}</span>
              </span>
            </li>
          {/each}
        </ul>
      {/each}
      {#if donnees.suite}<button class="lien plus" onclick={() => (limite += PAS)}>Voir plus</button>{/if}
    {/if}
  </section>

  <section class="bloc-accueil fiches-recentes">
    <div class="tete-bloc">
      <h2>Fiches ouvertes récemment</h2>
      {#if recentes?.length}<button class="lien" onclick={effacer} title="Vider cette liste (les fiches ne changent pas)">Effacer</button>{/if}
    </div>
    {#if recentes === null}<p class="discret">Chargement…</p>
    {:else if !recentes.length}<p class="discret">Les fiches que tu ouvres apparaîtront ici.</p>
    {:else}
      <ul class="recentes">
        {#each recentes as r (r.id)}
          <li><a href={"#/objet/" + r.id}>{r.nom}</a> <span class="discret">{r.type}{#if r.supprimee} · à la corbeille{/if}</span></li>
        {/each}
      </ul>
    {/if}
  </section>
</div>
