<script>
  import { nombre } from "./format.js";
  // Un jeu de données joint à une source (Archigos, Correlates of War…), en tableau. Adresse :
  // #/tableau/<chemin du fichier>?<repère> ; le repère (« obsid=GUA-1978 », « ligne 12 ») est celui d'une
  // citation : la ou les lignes désignées sont surlignées, avec leurs voisines et les en-têtes des colonnes.
  import { api } from "./api.js";

  let { param } = $props();
  const coupe = $derived(param.indexOf("?"));
  const chemin = $derived(coupe < 0 ? param : param.slice(0, coupe));
  const repere = $derived(coupe < 0 ? "" : param.slice(coupe + 1));
  let t = $state(null);
  let erreur = $state("");
  let debut = $state(undefined);

  async function charger() {
    erreur = "";
    try { t = await api.jeuDeDonnees(chemin, repere, debut); } catch (e) { erreur = e.message; t = null; }
  }
  $effect(() => { chemin; repere; debut; charger(); });

  const PAGE = 100;
  const aller = (n) => { debut = Math.max(1, Math.min(n, (t?.total ?? 1) - PAGE + 1)); };
  const trouvee = (n) => t?.trouvees?.includes(n);
  function voir(n) {  // la première ligne trouvée vient à l'écran
    // seul le tableau défile : le titre et le repère restent visibles en haut de la page
    if (n === t?.trouvees?.[0]) return (el) => {
      const d = el.closest(".defile");
      d.scrollTop += el.getBoundingClientRect().top - d.getBoundingClientRect().top - d.clientHeight / 2;
    };
    return () => {};
  }
</script>

{#if erreur}
  <h1>Jeu de données</h1>
  <p class="erreur">{erreur}</p>
{:else if t}
  <h1>{t.fiches[0]?.legende ?? chemin}</h1>
  <p class="discret">
    {#if t.fiches.length}Joint à {#each t.fiches as x, i}{#if i}{", "}{/if}<a href={"#/objet/" + x.id}>{x.nom}</a>{/each} · {/if}
    {nombre(t.total)} lignes, {t.entete.length} colonnes ·
    <a href={t.url} download>télécharger le fichier</a>
  </p>
  {#if t.repere}
    <p class={t.erreur ? "erreur" : "info"}>Repère de la citation : <b>{t.repere}</b>
      {#if t.erreur} : {t.erreur}{:else} : {t.trouvees.length > 1 ? `${t.trouvees.length} lignes` : `ligne ${t.trouvees[0]}`}{/if}</p>
  {/if}
  <div class="pages">
    <button disabled={t.debut <= 1} onclick={() => aller(t.debut - PAGE)}>← Précédentes</button>
    <span class="discret">lignes {t.lignes[0]?.[0] ?? 0} à {t.lignes.at(-1)?.[0] ?? 0}</span>
    <button disabled={(t.lignes.at(-1)?.[0] ?? 0) >= t.total} onclick={() => aller(t.debut + PAGE)}>Suivantes →</button>
  </div>
  <div class="defile">
    <table class="jeu">
      <thead><tr><th class="num">n°</th>{#each t.entete as c}<th>{c}</th>{/each}</tr></thead>
      <tbody>
        {#each t.lignes as [n, cellules] (n)}
          <tr class:trouvee={trouvee(n)} {@attach voir(n)}><td class="num">{n}</td>{#each t.entete as _, i}<td>{cellules[i] ?? ""}</td>{/each}</tr>
        {/each}
      </tbody>
    </table>
  </div>
{:else}
  <p class="discret">Chargement…</p>
{/if}

<style>
  .pages { display: flex; gap: 10px; align-items: center; margin: 8px 0; }
  .defile { overflow: auto; max-height: calc(100vh - 220px); border: 1px solid var(--bord); border-radius: 4px; }
  table.jeu { border-collapse: collapse; font-size: 13px; }
  .jeu th { position: sticky; top: 0; background: var(--panneau); text-align: left;
    border-bottom: 1px solid var(--bord); padding: 4px 8px; white-space: nowrap; }
  .jeu td { padding: 3px 8px; border-bottom: 1px solid var(--bord); white-space: nowrap; max-width: 360px;
    overflow: hidden; text-overflow: ellipsis; }
  .jeu .num { color: var(--discret); text-align: right; }
  .jeu tr.trouvee td { background: var(--accent-clair); font-weight: 600; }
</style>
