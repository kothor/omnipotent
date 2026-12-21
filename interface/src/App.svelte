<script>
  import { untrack } from "svelte";
  import { api } from "./api.js";
  import { route, aller, ficheOuverte } from "./route.svelte.js";
  import Recherche from "./Recherche.svelte";
  import Liste from "./Liste.svelte";
  import Fiche from "./Fiche.svelte";
  import Tableau from "./Tableau.svelte";
  import Nouveau from "./Nouveau.svelte";
  import NouvelObjet from "./NouvelObjet.svelte";
  import Modele from "./Modele.svelte";
  import ChoixObjet from "./ChoixObjet.svelte";
  import Speciales from "./Speciales.svelte";
  import BarreTags from "./BarreTags.svelte";
  import Tag from "./Tag.svelte";
  import Apercu from "./Apercu.svelte";
  import BordLargeur from "./BordLargeur.svelte";
  import { apercu, intercepter, pageChangee, PAGES_EDITION } from "./apercu.svelte.js";
  import { enfantsParParent, racines, cheminModele, modeDe, adresseModele, codeModele, basculerMode, rangeable, BOUTON_NOUVEAU } from "./types.js";
  import Essais from "./Essais.svelte";
  import Consigne from "./Consigne.svelte";
  import Copies from "./Copies.svelte";
  import Pastille from "./Pastille.svelte";
  import Accueil from "./Accueil.svelte";
  import ATester from "./ATester.svelte";
  import Frise from "./Frise.svelte";
  import { editionsEnCours } from "./editions.js";
  import { auHasard, modelesDesBranches } from "./hasard.js";
  import { tagsDeLaBarre } from "./tags.js";
  import { onglets } from "./onglets.svelte.js";
  import { univers, choisirUnivers } from "./univers.svelte.js";
  import { calendrier, chargerCalendriers, choisirCalendrier } from "./calendrier.svelte.js";
  import { annoncerChangement } from "./changements.js";

  let etat = $state(null);
  let types = $state([]);
  // nombres montrés dans la liste déroulante Fiches / Modèles / Tags
  let comptes = $state({});
  $effect(() => { version;
    api.tags().then((t) => (comptes.tags = t.filter((x) => !x.axe).length)).catch(() => {}); });
  let ouverts = $state({});
  let synchro = $state({ message: "", erreur: "" });
  let resultats = $state([]);
  let corbeille = $state([]);
  let quitter = $state("");  // "" | "confirmer" | "arrete"
  // nouvelle version du code (PR fusionnée) : annoncée après chaque synchronisation ; « Mettre à jour » la prend
  // et redémarre omnipotent, puis la page se recharge. Ce qui pourrait gêner est dit avant, et demande confirmation.
  let maj = $state("");  // "" | "confirmer" | "redemarrage"
  let editions = $state(editionsEnCours());  // fiches en cours de modification, dans tous les onglets
  window.addEventListener("storage", (e) => { if (e.key === "omnipotent:editions-en-cours") editions = editionsEnCours(); });
  const nouvelle = $derived(etat?.mise_a_jour?.disponible || etat?.mise_a_jour?.en_preparation ? etat.mise_a_jour : null);
  const risquesMaj = $derived([...editions.map((t) => t + " : ce qui n'est pas enregistré serait perdu"),
    ...(nouvelle?.risques ?? [])]);
  const prsMaj = $derived(nouvelle ? (nouvelle.prs.length
    ? nouvelle.prs.slice().reverse().map((p) => `PR #${p.numero}${p.titre ? " " + p.titre : ""}`).join(" ; ")
    : `${nouvelle.changements} changement${nouvelle.changements > 1 ? "s" : ""}`) : "");
  let version = $state(0);   // change quand la base a été mise à jour : la page se recharge
  let demarrage = $state(true);  // récupération de l'ouverture : la page attend qu'elle finisse
  let suivi = false;
  let listeUnivers = $state([]);  // univers en arbre, pour la barre de gauche
  const chargerUnivers = () => api.univers().then((u) => (listeUnivers = u)).catch(() => {});
  chargerUnivers();
  let universCharge = univers.choix;
  $effect(() => {
    const u = univers.choix;
    if (u !== universCharge) {
      universCharge = u; chargerTypes();
      if (route.page === "chercher" && route.param) api.chercher(route.param, undefined, u).then((r) => (resultats = r));
    }
  });
  // frise du bas : la fiche ouverte, et elle seule (rien gardé en mémoire). Ailleurs (accueil, recherche,
  // listes, modèles…) ou sur une fiche sans date, la frise est repliée et son bouton grisé.
  const ficheFrise = $derived(route.page === "objet" && route.param ? route.param : "");
  let essais = $state(false);  // panneau « Tests » ouvert (ou {numero, titre} : essai à relancer)
  // date de la copie de la base d'un essai : « 15/12 à 21 h 05 »
  const dateEssai = (iso) => {
    const d = new Date(iso);
    return `${d.toLocaleDateString("fr", { day: "2-digit", month: "2-digit" })} à ${d.getHours()} h ${String(d.getMinutes()).padStart(2, "0")}`;
  };
  // bouton « Mettre à jour les données » d'une version d'essai : on relance le même essai sur une copie neuve
  {
    const p = new URLSearchParams(location.search);
    if (p.has("rafraichir-essai")) {
      history.replaceState(null, "", location.pathname + location.hash);
      essais = { numero: Number(p.get("rafraichir-essai")), titre: p.get("titre") || "" };
    }
  }
  // retour d'une version d'essai (bouton « Fermer l'essai ») : on l'arrête et on efface sa copie
  if (new URLSearchParams(location.search).has("fermer-essai")) {
    history.replaceState(null, "", location.pathname + location.hash);
    api.fermerEssai().then(async () => {
      synchro.message = "Version d'essai fermée : tu es revenu à la version normale.";
      try { etat = await api.etat(); } catch {}
    })
      .catch((e) => (synchro.erreur = "Fermeture de l'essai : " + e.message));
  }
  chargerCalendriers();
  let codeServeur = null;  // empreinte du code du serveur : si elle change (mise à jour), on recharge

  // propriétés spéciales (Kothor, 20/12) : la liste du mode « Propriétés spéciales », et les modèles qui en imposent
  // une (🔒 devant leur nom dans la barre de gauche, tous modes ; pas sur ceux qui en héritent)
  let speciales = $state({ speciales: [], imposent: {} });
  const chargerSpeciales = () => api.speciales().then((r) => (speciales = r)).catch(() => {});
  chargerSpeciales();
  async function chargerTypes() {
    try { types = await api.types(univers.choix); } catch (e) {
      // univers disparu (renommé ailleurs…) : on revient à tous les univers
      if (univers.choix && /univers inconnu/.test(e.message)) { choisirUnivers(""); return chargerTypes(); }
      types = [];
    }
  }

  const heure = (iso) => iso ? new Date(iso).toLocaleTimeString("fr", { hour: "2-digit", minute: "2-digit" }) : "";
  const recu = (r) => r === true || r?.recupere === true;

  // suit une synchronisation (à l'ouverture, par le bouton, ou automatique) jusqu'à la fin
  async function suivre() {
    if (suivi) return;
    suivi = true;
    try {
      for (;;) {
        try { etat = await api.etat(); } catch (e) { synchro.erreur = e.message; return; }
        if (!etat.travail?.en_cours) break;
        await new Promise((r) => setTimeout(r, 400));
      }
      const t = etat.travail;
      const nouveauCode = t.resultat?.mise_a_jour;
      if (nouveauCode?.code === "relance") { attendreNouvelleVersion(); return; }
      if (nouveauCode?.code === "erreur") synchro.erreur = "Mise à jour d'omnipotent impossible : " + nouveauCode.erreur;
      if (nouveauCode?.code === "a-jour") synchro.message = "omnipotent est à jour (rien à recharger).";
      if (t.erreur) synchro.erreur = (etat.voyant?.couleur === "rouge" && etat.voyant.detail) || t.erreur;  // détail complet au survol du voyant
      else if (recu(t.resultat)) {
        if (t.auto) synchro.message = "Des changements venus d'ailleurs sont arrivés : ils s'afficheront en rouvrant les fiches.";
        else { synchro.message = ""; version++; }
      }
      await chargerTypes();
      chargerUnivers();
      await chargerCalendriers();  // un calendrier déclaré ou modifié ailleurs
    } finally { suivi = false; demarrage = false; }
  }
  suivre();
  // coup d'œil régulier : sauvegarde automatique en cours, changements à synchroniser
  setInterval(async () => {
    if (suivi || quitter === "arrete" || maj === "redemarrage") return;
    try { etat = await api.etat(); } catch { return; }
    editions = editionsEnCours();
    if (etat.version && codeServeur && etat.version !== codeServeur) { location.reload(); return; }
    codeServeur ??= etat.version;
    if (etat.travail?.en_cours) suivre();
  }, 15000);

  // Mode de la barre de gauche (Kothor, 15/12) : « Fiches », un modèle ouvre la liste de ses fiches ; « Modèles »,
  // il ouvre son réglage à droite (plus d'écran « Modèles » à part). Le mode suit l'adresse.
  const mode = $derived(modeDe(route.page));
  const modeModeles = $derived(mode === "modeles");
  // modèle réglé à droite (l'adresse peut donner le nom affiché : « #/modele/Histoire »)
  const modeleRegle = $derived(route.page === "modele" ? codeModele(types, route.param) : null);
  function changerMode(vers) {
    const cible = basculerMode({ page: route.page, param: route.page === "modele" ? modeleRegle : route.param },
      route.page === "objet" ? ficheOuverte.type : null, vers);
    if (cible) aller(...cible);
  }

  // en mode « Modèles », on range un modèle en le glissant sur un autre (le créer : bouton « + Nouveau modèle » de la
  // barre du haut ; plus rien ne se crée depuis la barre de gauche, Kothor 16/12)
  let glisse = $state(null);        // modèle qu'on fait glisser
  let survol = $state(null);        // ligne survolée pendant le glisser ("" : la zone « modèle racine »)
  let avisModeles = $state({ ok: "", erreur: "" });
  const nomDe = (code) => types.find((t) => t.code === code)?.libelle ?? code;
  async function deposerModele(cible) {
    const code = glisse;
    glisse = null; survol = null;
    if (!rangeable(types, code, cible)) return;
    try {
      await api.rangerModele(code, cible || null);
      avisModeles = { erreur: "", ok: cible ? `« ${nomDe(code)} » est maintenant sous « ${nomDe(cible)} ».`
        : `« ${nomDe(code)} » est maintenant un modèle racine.` };
      if (cible) ouverts[cible] = true;
      annoncerChangement();
    } catch (e) { avisModeles = { ok: "", erreur: e.message }; }
  }
  $effect(() => { route.page; route.param; untrack(() => pageChangee()); });  // quitter la page principale ferme l'aperçu (sauf « Passer au … correspondant »)
  $effect(() => { route.page; route.param; if (!modeModeles) avisModeles = { ok: "", erreur: "" }; });

  // arbre des types : racines, puis sous-types ; total = objets du type et de ses sous-types. Les éléments
  // spéciaux (Calendrier, Ligne temporelle, Source) sont à part, sous les univers, même ordre que « Modèles »
  // (à toute profondeur : Faction › Organisation spécifique › Parti)
  let arbre = $derived.by(() => {
    const enfants = enfantsParParent(types);
    const total = (t) => t.objets + (enfants[t.code] ?? []).reduce((s, e) => s + total(e), 0);
    // en mode « Fiches », un modèle sans fiche est caché ; en mode « Modèles », tous sont là (pour les régler)
    const garde = (t) => modeModeles || t.total > 0;
    const avecTotal = (t) => ({ ...t, total: total(t), enfants: (enfants[t.code] ?? []).map(avecTotal).filter(garde) });
    const { ordinaires, speciaux } = racines(types);
    return {
      ordinaires: ordinaires.map(avecTotal).filter(garde),
      speciaux: speciaux.map(avecTotal),  // un élément spécial vide reste visible
    };
  });

  // fiche ouverte : l'arbre se déplie jusqu'à son modèle (ses ascendants sont ouverts), qui est surligné et
  // amené à la vue. Les plis ouverts ou fermés à la main ne sont pas touchés ensuite.
  // en mode « Modèles », c'est le modèle réglé à droite qui est surligné, de la même façon
  let modeleFiche = $derived(route.page === "objet" ? ficheOuverte.type : modeleRegle);
  let cheminFiche = $derived(modeleFiche ? cheminModele(types, modeleFiche) : []);
  let deplie = "";  // fiche et modèle déjà dépliés : replier à la main tient jusqu'à la fiche suivante
  $effect(() => {
    const chemin = cheminFiche, cle = route.param + "|" + chemin.at(-1);
    if (!chemin.length || cle === deplie) return;
    deplie = cle;
    for (const c of chemin.slice(0, -1)) ouverts[c] = true;
    requestAnimationFrame(() => document.querySelector("aside .modele-fiche")?.scrollIntoView({ block: "nearest" }));
  });
  $effect(() => { if (!modeleFiche) deplie = ""; });

  // les plis de la barre (modèles qui ont des sous-modèles, à toute profondeur ; liste des univers) : boutons
  // « Tout déplier » / « Tout replier »
  let plis = $derived.by(() => {
    const codes = [];
    const parcourir = (t) => { if (t.enfants.length) { codes.push(t.code); t.enfants.forEach(parcourir); } };
    [...arbre.ordinaires, ...arbre.speciaux].forEach(parcourir);
    if (listeUnivers.length) codes.push("*univers");
    return codes;
  });
  function plier(ouvrir) { for (const c of plis) ouverts[c] = ouvrir; }

  $effect(() => {
    if (route.page === "chercher" && route.param) api.chercher(route.param, undefined, univers.choix).then((r) => (resultats = r));
  });
  function rafraichir() {
    chargerTypes();
    api.corbeille().then((r) => (corbeille = r)).catch(() => {});
    api.etat().then((e) => { if (!suivi) etat = e; }).catch(() => {});
  }
  window.addEventListener("omnipotent:change", rafraichir);
  let restauration = $state(false);  // restauration d'une copie de sauvegarde : la page attend la fin
  window.addEventListener("omnipotent:suivre", async () => { restauration = true; try { await suivre(); } finally { restauration = false; } });
  $effect(() => {
    route.page; route.param;
    if (!demarrage) api.corbeille().then((r) => (corbeille = r)).catch(() => {});
  });
  // les comptes de la barre de gauche suivent les créations ; l'état suit les modifications
  $effect(() => {
    route.page; route.param;
    if (!demarrage) { chargerTypes(); api.etat().then((e) => { if (!suivi) etat = e; }).catch(() => {}); }
  });

  // « Page aléatoire » suit le mode de la barre (Kothor, 18/12) : en mode « Fiches », une fiche du monde tirée au
  // hasard (dans l'univers choisi, s'il y en a un) parmi les modèles cochés ; en mode « Modèles », un modèle des
  // branches cochées ; en mode « Tags », un tag, sans choix (plus de hiérarchie des tags). Les cases cochées sont
  // gardées dans le navigateur, à part pour chaque mode ; jamais choisi : tout coché.
  const CLES_HASARD = { fiches: "omnipotent:au-hasard-modeles", modeles: "omnipotent:au-hasard-mode-modeles" };
  const memorise = (cle) => { const m = localStorage.getItem(cle); return m ? JSON.parse(m) : null; };
  let hasardParMode = $state({ fiches: memorise(CLES_HASARD.fiches), modeles: memorise(CLES_HASARD.modeles) });
  // les cases : les modèles racines de la barre (en mode « Modèles », aussi les vides et les éléments spéciaux)
  let racinesHasard = $derived(modeModeles ? [...arbre.ordinaires, ...arbre.speciaux] : arbre.ordinaires);
  $effect(() => {
    if (mode !== "tags" && hasardParMode[mode] === null && racinesHasard.length)
      hasardParMode[mode] = racinesHasard.map((t) => t.code);
  });
  let choixHasard = $state(false);
  $effect(() => { if (mode === "tags" || mode === "speciales") choixHasard = false; });
  let hasardValide = $derived((hasardParMode[mode] ?? []).filter((c) => racinesHasard.some((t) => t.code === c)));  // modèle disparu : oublié
  function majHasard(codes) { hasardParMode[mode] = codes; localStorage.setItem(CLES_HASARD[mode], JSON.stringify(codes)); }
  const basculerHasard = (code) =>
    majHasard(hasardValide.includes(code) ? hasardValide.filter((c) => c !== code) : [...hasardValide, code]);
  // la molette sur la partie fixe (logo, bouton, menu des modèles) fait défiler la liste des modèles en dessous
  let teteBarre = $state();
  $effect(() => {
    const tete = teteBarre;
    if (!tete) return;
    const defiler = (e) => { e.preventDefault(); tete.parentElement.scrollBy(0, e.deltaY * (e.deltaMode === 1 ? 16 : 1)); };
    tete.addEventListener("wheel", defiler, { passive: false });
    return () => tete.removeEventListener("wheel", defiler);
  });
  async function pageAleatoire() {
    try {
      if (mode === "tags") {
        const t = auHasard(tagsDeLaBarre(await api.tags()));
        if (t) aller("tag", t.id); else synchro.erreur = "Aucun tag à tirer au hasard.";
        return;
      }
      // rien de coché : tout se coche d'abord, pour que le tirage sur tous les modèles se voie
      if (!hasardValide.length) majHasard(racinesHasard.map((t) => t.code));
      if (modeModeles) {
        const code = auHasard(modelesDesBranches(types, hasardValide));
        if (code) aller("modele", code); else synchro.erreur = "Aucun modèle à tirer au hasard.";
        return;
      }
      const f = await api.auHasard(univers.choix, hasardValide.join(","));
      if (f) aller("objet", f.id); else synchro.erreur = "Aucune fiche à tirer au hasard.";
    } catch (e) { synchro.erreur = e.message; }
  }

  async function synchroniser() {
    synchro = { message: "", erreur: "" };
    // une nouvelle version du code est seulement annoncée (encadré) : elle se prend avec « Mettre à jour »,
    // jamais toute seule (Kothor, 15/12)
    try { await api.synchroniser(); } catch (e) { synchro.erreur = e.message; return; }
    await suivre();
  }
  async function mettreAJour(confirme = false) {
    editions = editionsEnCours();
    if (!confirme && risquesMaj.length) { maj = "confirmer"; return; }
    maj = "";
    synchro = { message: "", erreur: "" };
    try { await api.miseAJour(confirme); } catch (e) { synchro.erreur = e.message; return; }
    await suivre();
  }
  // le serveur a lancé la nouvelle version, qui remplace l'ancienne : on attend qu'elle réponde, puis on recharge
  async function attendreNouvelleVersion() {
    const avant = etat?.version;
    maj = "redemarrage";
    const fin = Date.now() + 5 * 60 * 1000;  // installer de nouveaux composants peut prendre quelques minutes
    while (Date.now() < fin) {
      await new Promise((r) => setTimeout(r, 1000));
      try { const e = await api.etat(); if (e.version && e.version !== avant && !e.arret) { location.reload(); return; } } catch {}
    }
    maj = "";
    synchro.erreur = "La nouvelle version d'omnipotent n'a pas démarré : relancer omnipotent (raccourci du bureau). Le détail est dans omnipotent.log.";
  }
  async function demanderQuitter(synchroniserAvant = false) {
    if (synchroniserAvant) { await synchroniser(); if (synchro.erreur) { quitter = ""; return; } }
    try { etat = await api.etat(); } catch {}
    if (etat?.a_envoyer && quitter !== "confirmer") { quitter = "confirmer"; return; }
    try { await api.arreter(); quitter = "arrete"; } catch (e) { synchro.erreur = e.message; quitter = ""; }
  }

  // la page attend seulement pendant la récupération de l'ouverture, ou quand toute la base est relue
  let attente = $derived(etat?.travail?.en_cours &&
    (demarrage || restauration || ["Lecture des fiches", "Construction de la base", "Index de recherche", "Restauration des fichiers"].includes(etat.travail.etape)));
</script>

{#if quitter === "arrete"}
  <div class="arrete">
    <h1>omnipotent est arrêté</h1>
    <p>Tu peux fermer cet onglet. Pour reprendre : double-cliquer sur le raccourci « omnipotent » (ou sur omnipotent.bat).</p>
  </div>
{:else}
{#if etat?.essai}
  <div class="bandeau-essai">
    {#if etat.essai.numero === 0}
    🧪 <strong>Environnement de test : version actuelle.</strong>
    {:else}
    🧪 <strong>Version d'essai : {#if etat.essai.url}<a class="lien-pr" href={etat.essai.url} target="_blank" rel="noopener noreferrer"
      title="Ouvrir la PR sur GitHub : description, fichiers changés, bouton de fusion">PR #{etat.essai.numero} ↗</a>{:else}PR #{etat.essai.numero}{/if}</strong>{etat.essai.titre ? " — " + etat.essai.titre : ""}.
    <Consigne valeur={etat.essai.consigne} />
    {/if}
    Tes changements ne seront pas gardés (copie de ta base, rien n'est synchronisé).
    {#if etat.essai.donnees_le}
      <span class="donnees-essai">Données du {dateEssai(etat.essai.donnees_le)}
        <button onclick={() => (location.href = etat.essai.retour + "?rafraichir-essai=" + etat.essai.numero + "&titre="
          + encodeURIComponent(etat.essai.titre || ""))}
          title="Recopier ta base telle qu'elle est maintenant (l'essai redémarre ; ce que tu as changé dans l'essai est perdu)">↻ Mettre à jour les données</button></span>
    {/if}
    <a class="bouton" href={etat.essai.retour + "?fermer-essai=1"}>{etat.essai.numero === 0 ? "Fermer le test" : "Fermer l'essai"} et revenir</a>
    {#if etat.essai.a_tester?.length}
      <ATester rubriques={etat.essai.a_tester} />
    {:else if etat.essai.numero !== 0}
      <span class="discret">(La PR ne dit pas quoi tester : pas de rubrique « À tester » sur GitHub.)</span>
    {/if}
  </div>
{/if}
{#if essais}<Essais relancer={essais === true ? null : essais} onfermer={() => (essais = false)} />{/if}
<div class="cadre">
  <aside>
    <div class="tete-barre" bind:this={teteBarre}>
    <a class="logo" href="#/"><img src="/logo.svg" alt="" />omnipotent</a>
    <!-- type d'objet sur lequel on travaille (liste déroulante, Kothor 16/12) : Fiches, clair, par défaut (un clic
         sur un modèle ouvre ses fiches) ; Modèles (un clic ouvre son réglage), Tags : sombres -->
    <ChoixObjet {mode} comptes={{ modeles: types.length, tags: comptes.tags }}
                onchoisir={changerMode} />
    <div class="au-hasard">
      <button class="tirer" onclick={pageAleatoire}
              title={mode === "tags" ? "Ouvrir un tag tiré au hasard"
                : modeModeles ? "Ouvrir un modèle tiré au hasard (parmi les modèles cochés et leurs sous-modèles)"
                : "Ouvrir une fiche tirée au hasard (hors corbeille, brouillons et éléments spéciaux)"}>Page aléatoire</button>
      <!-- même dessin que « Page aléatoire », jamais orange (Kothor, 17/12) ; pas de choix en mode « Tags » -->
      {#if mode !== "tags" && mode !== "speciales"}
      <button class="choisir" onclick={() => (choixHasard = !choixHasard)}
              title={modeModeles ? "Choisir les modèles qui peuvent sortir" : "Choisir les modèles dont les fiches peuvent sortir"}>{choixHasard ? "▴" : "▾"}</button>
      {/if}
    </div>
    <!-- tout déplier / tout replier les modèles de la barre (comme « Tout cocher » / « Tout décocher ») -->
    {#if mode !== "tags" && mode !== "speciales"}
    <p class="plis">
      {#if plis.some((c) => !ouverts[c])}<button class="lien" onclick={() => plier(true)}>Tout déplier</button>{/if}
      {#if plis.some((c) => ouverts[c])}<button class="lien" onclick={() => plier(false)}>Tout replier</button>{/if}
    </p>
    {/if}
    {#if choixHasard}
      <div class="choix-hasard">
        <p class="discret">{modeModeles ? "Modèles tirés parmi :" : "Fiches tirées parmi :"}</p>
        {#each racinesHasard as t (t.code)}
          <label><input type="checkbox" checked={hasardValide.includes(t.code)} onchange={() => basculerHasard(t.code)} />
            {t.libelle ?? t.code}</label>
        {/each}
        <p class="discret">
          {#if hasardValide.length}<button class="lien" onclick={() => majHasard([])}>Tout décocher</button>{/if}
          {#if hasardValide.length < racinesHasard.length}<button class="lien"
            onclick={() => majHasard(racinesHasard.map((t) => t.code))}>Tout cocher</button>{/if}</p>
      </div>
    {/if}
    </div>
    <nav>
      {#if mode === "tags"}<BarreTags actif={route.page === "tag" ? route.param : null} />
      {:else if mode === "speciales"}
        <p class="discret aide-speciales">Fixées par l'appli : on ne peut pas en créer. Un modèle en prend une et lui donne son nom.</p>
        {#each speciales.speciales as s (s.code)}
          <div class="type"><span class="pli"></span><a href={"#/speciales/" + s.code} title={s.usage}
             class:actif={route.page === "speciales" && route.param === s.code}>{s.libelle}</a></div>
        {/each}
      {:else}
      <!-- un modèle et, dépliés, ses sous-modèles (à toute profondeur). Fiche ouverte : son modèle est surligné
           (« modele-fiche »), ses ascendants marqués (« chemin-fiche »). -->
      {#snippet ligneType(t, profondeur = 0)}
        {@const surligne = modeleFiche === t.code}
        <div class="type" class:sous={profondeur > 0} class:modele-fiche={surligne}
             class:chemin-fiche={!surligne && cheminFiche.includes(t.code)} class:survol={survol === t.code}
             style={profondeur > 1 ? `padding-left: ${profondeur * 16}px` : undefined}
             title={surligne ? (modeModeles ? "Modèle réglé à droite" : "Modèle de la fiche ouverte") : undefined}
             draggable={modeModeles ? "true" : undefined} role="listitem"
             ondragstart={(e) => { if (!modeModeles) return; glisse = t.code; e.dataTransfer.effectAllowed = "move"; }}
             ondragend={() => { glisse = null; survol = null; }}
             ondragover={(e) => { if (glisse && rangeable(types, glisse, t.code)) { e.preventDefault(); survol = t.code; } }}
             ondragleave={() => { if (survol === t.code) survol = null; }}
             ondrop={(e) => { e.preventDefault(); deposerModele(t.code); }}>
          {#if t.enfants.length}
            <button class="pli" onclick={() => (ouverts[t.code] = !ouverts[t.code])}>{ouverts[t.code] ? "▾" : "▸"}</button>
          {:else}<span class="pli"></span>{/if}
          <a href={adresseModele(t.code, mode)} title={t.libelle ?? t.code}
             class:actif={modeModeles ? modeleRegle === t.code : route.page === "type" && route.param === t.code}>{t.libelle ?? t.code}{#if speciales.imposent[t.code]}<span class="cadenas-modele"
             title={`Impose à ses fiches et à ses sous-modèles : ${speciales.imposent[t.code].join(", ")}`}> 🔒</span>{/if}</a>
          <span class="discret" title={modeModeles && t.enfants.length ? `${t.objets} directement dans ce modèle, le reste dans ses sous-modèles` : undefined}>{t.total}</span>
        </div>
        {#if ouverts[t.code]}
          {#each t.enfants as e (e.code)}{@render ligneType(e, profondeur + 1)}{/each}
        {/if}
      {/snippet}
      {#if modeModeles && (avisModeles.ok || avisModeles.erreur)}
        <p class={avisModeles.erreur ? "erreur avis-modeles" : "ok avis-modeles"}>{avisModeles.erreur || avisModeles.ok}</p>
      {/if}
      {#each arbre.ordinaires as t (t.code)}{@render ligneType(t)}{/each}
      {#if modeModeles && glisse}
        <!-- pendant un glisser : déposer ici en fait un modèle racine (créer : le bouton de la barre du haut) -->
        <div class="type racine-modeles" class:survol={survol === ""} role="listitem"
             ondragover={(e) => { if (glisse && rangeable(types, glisse, "")) { e.preventDefault(); survol = ""; } }}
             ondragleave={() => { if (survol === "") survol = null; }}
             ondrop={(e) => { e.preventDefault(); deposerModele(""); }}>
          <span class="pli"></span>
          <span class="discret">Déposer ici : modèle racine</span>
        </div>
      {/if}
      <!-- éléments spéciaux : ils décrivent le monde sans en être des fiches ; même ordre que dans « Modèles » -->
      <div class="speciaux" title="Univers, calendriers, lignes temporelles, sources : ils servent à décrire le monde">Éléments spéciaux</div>
      <!-- les univers, comme les types : chacun ouvre la liste de ses fiches (tous types, sous-univers compris) -->
      {#if listeUnivers.length}
        <div class="type">
          <button class="pli" onclick={() => (ouverts["*univers"] = !ouverts["*univers"])}>{ouverts["*univers"] ? "▾" : "▸"}</button>
          <span class="titre-univers">Univers</span>
        </div>
        {#if ouverts["*univers"]}
          {#each listeUnivers as u (u.libelle)}
            <div class="type sous" style={`padding-left: ${16 + u.profondeur * 12}px`}>
              <span class="pli"></span>
              <a href={"#/univers/" + encodeURIComponent(u.libelle)} class:actif={route.page === "univers" && route.param === u.libelle}><Pastille univers={u.libelle} pastille={u.pastille} />{u.libelle}</a>
              <span class="discret">{u.total}</span>
            </div>
          {/each}
        {/if}
      {/if}
      {#each arbre.speciaux as t (t.code)}{@render ligneType(t)}{/each}
      <div class="separateur"></div>
      <!-- version d'essai : la page des copies montre des copies témoins (les vraies ne sont pas touchées) -->
      {#if etat?.synchro || etat?.essai}
        <div class="type">
          <span class="pli"></span>
          <a href="#/copies" class:actif={route.page === "copies"}>💾 Copies de sauvegarde</a>
        </div>
      {/if}
      {#if corbeille.length}
        <div class="type corbeille-lien">
          <span class="pli"></span>
          <a href="#/corbeille" class:actif={route.page === "corbeille"}>🗑 Corbeille</a>
          <span class="discret">{corbeille.length}</span>
        </div>
      {/if}
      {/if}
    </nav>
  </aside>
  <BordLargeur variable="--largeur-barre" cle="omnipotent:largeur-barre" cote="gauche" min={160} max={0.3}
    libelle="Largeur de la barre de gauche" />

  <div class="principal-zone" class:avec-apercu={apercu.pile.length > 0}>
    <header class="barre">
      <!-- « + Nouveau… » suit le mode (fiche, modèle, tag), à gauche de la recherche (Kothor, 16/12) ; le
           modèle ou le tag regardé est proposé comme parent -->
      {#if BOUTON_NOUVEAU[mode]}
        <button class="bouton-nouveau" onclick={() => aller(BOUTON_NOUVEAU[mode][1],
          mode === "modeles" ? modeleRegle ?? "" : mode === "tags" && route.page === "tag" ? route.param
          : mode === "fiches" && route.page === "type" ? route.param : "")}>{BOUTON_NOUVEAU[mode][0]}</button>
      {:else}
        <button class="bouton-nouveau" disabled title="Fixées par l'appli : on ne peut pas en créer">+ Nouvelle propriété</button>
      {/if}
      <Recherche placeholder="Chercher une fiche…" autofocus parUnivers
                 onchoisir={(r) => aller("objet", r.id)} onvalider={(t) => aller("chercher", t)} />
      {#if calendrier.liste.length}
        <label class="calendrier-actif" title="Toutes les dates s'affichent dans ce calendrier (les données ne changent pas)">
          Calendrier
          <select value={calendrier.choix} onchange={(e) => choisirCalendrier(e.target.value)}>
            {#if !calendrier.liste.some((c) => /^gr[ée]gorien$/i.test(c.nom))}<option>Grégorien</option>{/if}
            {#each calendrier.liste as c (c.id)}<option>{c.nom}</option>{/each}
          </select>
        </label>
      {/if}
      {#if etat?.synchro}
        <div class="synchro">
          <button onclick={synchroniser} disabled={etat.travail?.en_cours || maj === "redemarrage"}
                  title="Envoyer mes changements et récupérer ceux faits ailleurs (cloud)">⇅ Synchroniser</button>
          {#if maj === "redemarrage"}
            <span class="voyant en-cours"><span class="pastille" aria-hidden="true"></span>Nouvelle version d'omnipotent : redémarrage…</span>
          {:else if etat.voyant}
            {@const v = etat.voyant}
            <span class={"voyant " + v.couleur}
                  title={[v.detail, v.complet && v.complet !== v.detail ? v.complet : ""].filter(Boolean).join("\n\n")}>
              <span class="pastille" aria-hidden="true"></span>
              {#if v.couleur === "en-cours"}Synchronisation… {etat.travail.etape}
              {:else}{v.texte + (v.le ? " à " + heure(v.le) : "")}{/if}
            </span>
          {:else if etat.travail?.en_cours}<span class="discret">Synchronisation… {etat.travail.etape}</span>{/if}
        </div>
      {/if}
      {#each etat?.presences ?? [] as p (p.poste)}
        <span class="presence" title={`Marque posée à ${heure(p.depuis)}, dernier signe de vie à ${heure(p.vu_le)}. Éviter de modifier les mêmes fiches en même temps.`}>
          {p.poste === "cloud" ? "☁" : "🖥"} {p.libelle} depuis {heure(p.depuis)}</span>
      {/each}
      {#if etat}<span class="discret">auteur : {etat.auteur}</span>{/if}
      {#if etat?.essais}
        {#if etat.essais.statut === "lance"}
          <a class="bouton" href={etat.essais.url} title="Une version d'essai tourne : la rouvrir">🧪 {etat.essais.numero === 0 ? "Test" : "Essai PR #" + etat.essais.numero} en cours</a>
          <button onclick={async () => { try { await api.fermerEssai(); etat = await api.etat(); } catch (e) { synchro.erreur = e.message; } }}
                  title="Arrêter la version d'essai et effacer sa copie de la base">Arrêter l'essai</button>
        {:else}
          <button onclick={() => (essais = true)} title="Ouvrir un environnement de test ou la version d'une PR, sur une copie de la base">🧪 Tests</button>
        {/if}
      {/if}
      {#if etat?.quitter && !etat?.essai}<button class="quitter" onclick={() => demanderQuitter()} title="Arrêter omnipotent">Quitter</button>{/if}
      <!-- dans la barre du haut : reste visible quand la page défile -->
      {#if onglets.autres}
        <p class="autres-onglets">⚠ {onglets.autres === 1 ? "1 autre onglet d'omnipotent est ouvert" : `${onglets.autres} autres onglets d'omnipotent sont ouverts`} :
          {onglets.autres === 1 ? "ferme-le" : "ferme-les"}, il{onglets.autres === 1 ? "" : "s"} ne sert{onglets.autres === 1 ? "" : "ent"} à rien (seul celui-ci marche).</p>
      {/if}
    </header>
    {#if quitter === "confirmer"}
      <p class="erreur">Pas encore synchronisé{etat?.en_attente ? ` : ${etat.en_attente}` : ""}. C'est enregistré sur ce PC, mais ne sera
        pas visible dans le cloud tant que ce n'est pas synchronisé.
        <button onclick={() => demanderQuitter(true)}>Synchroniser puis quitter</button>
        <button onclick={() => demanderQuitter()}>Quitter quand même</button> <button onclick={() => (quitter = "")}>Annuler</button></p>
    {/if}
    {#if nouvelle && maj !== "redemarrage"}
      <div class="nouvelle-version">
        <p><strong>⬆ {nouvelle.en_preparation ? "Nouvelle version d'omnipotent en préparation" : "Nouvelle version d'omnipotent disponible"}</strong>
          {nouvelle.prs.length > 1 ? `(${nouvelle.prs.length} PR fusionnées)` : ""} : {prsMaj}.
          {#if nouvelle.en_preparation}
            <span class="discret">GitHub construit l'interface : le bouton « Mettre à jour » apparaîtra dans quelques minutes.</span>
          {:else if !risquesMaj.length}
            <button class="principal" onclick={() => mettreAJour()} disabled={etat.travail?.en_cours}
                    title="Synchroniser, prendre la nouvelle version et redémarrer omnipotent (la page se recharge seule)">⬆ Mettre à jour</button>
          {/if}</p>
        {#if risquesMaj.length && !nouvelle.en_preparation}
          <p class="attention">⚠ Mettre à jour maintenant pose problème : {risquesMaj.join(" ; ")}.
            {#if maj !== "confirmer"}<button onclick={() => mettreAJour()} disabled={etat.travail?.en_cours}>⬆ Mettre à jour</button>{/if}</p>
          {#if maj === "confirmer"}
            <p class="attention">Mettre à jour quand même ?
              <button class="principal" onclick={() => mettreAJour(true)}>Oui, mettre à jour</button>
              <button onclick={() => (maj = "")}>Annuler</button></p>
          {/if}
        {/if}
      </div>
    {/if}
    {#if synchro.message}<p class="ok">{synchro.message}</p>{/if}
    {#if synchro.erreur}<p class="erreur">{synchro.erreur}</p>{/if}

    <!-- pages d'édition (modèle, tag, valeur) et fiches : un lien ouvre l'aperçu à droite au lieu d'emmener ailleurs -->
    <!-- svelte-ignore a11y_click_events_have_key_events, a11y_no_static_element_interactions -->
    <main onclick={(e) => { if (PAGES_EDITION.includes(route.page)) intercepter(e); }}>
      {#if attente}
        <div class="progression">
          <h1>{restauration ? "Restauration d'une copie de sauvegarde…" : "Récupération des données…"}</h1>
          <p>{etat.travail.etape}{#if etat.travail.total} : {etat.travail.fait.toLocaleString("fr")} / {etat.travail.total.toLocaleString("fr")}{/if}</p>
          {#if etat.travail.total}<progress max={etat.travail.total} value={etat.travail.fait}></progress>{:else}<progress></progress>{/if}
          {#if !restauration}<p class="discret">Les changements faits dans le cloud arrivent sur ce PC. Seules les fiches modifiées sont relues.</p>{/if}
        </div>
      {:else if etat && !etat.base_presente}
        <p class="info">La base n'existe pas encore : cliquer sur « Synchroniser » pour la construire à partir des données.</p>
      {:else if route.page === "type" && route.param}
        {#key `${version}|${calendrier.choix}`}<Liste type={route.param} />{/key}
      {:else if route.page === "univers" && route.param}
        {#key `${version}|${calendrier.choix}|${route.param}`}<Liste type="*" dansUnivers={route.param} />{/key}
      {:else if route.page === "objet" && route.param}
        {#key `${version}|${calendrier.choix}`}<Fiche id={route.param} />{/key}
      {:else if route.page === "modele" || route.page === "modeles"}
        <!-- mode « Modèles » : le modèle choisi dans la barre de gauche, sur toute la largeur -->
        <section class="detail-modele">
          {#if modeleRegle}
            {#key `${version}|${modeleRegle}`}<Modele type={modeleRegle} />{/key}
          {:else}
            <h1>Modèles</h1>
            <p class="discret">Chaque fiche a un modèle ; un sous-modèle hérite de son parent. Choisir un modèle à
              gauche pour régler ce qu'il demande à ses fiches. « + » au survol d'un modèle crée un sous-modèle ;
              glisser un modèle sur un autre l'y range. « Fiches », en haut à gauche, revient aux listes.</p>
          {/if}
        </section>
      {:else if route.page === "speciales"}
        <Speciales liste={speciales.speciales} choisie={route.param} />
      {:else if route.page === "tag" || route.page === "tags"}
        {#if route.param}{#key `${version}|${route.param}`}<Tag id={route.param} />{/key}
        {:else}<section class="detail-objet"><h1>Tags</h1><p class="discret">Les tags sont les termes de classement
          (sauf les univers), rangés sous leur axe. Choisir un tag à gauche pour voir ses fiches, ses règles avec
          d'autres tags et les modèles qui le posent.</p></section>{/if}
      {:else if route.page === "nouveau"}
        <Nouveau type={route.param} {types} />
      {:else if route.page === "nouveau-modele"}
        {#key route.param}<NouvelObjet quoi="modele" parent={route.param} {types} />{/key}
      {:else if route.page === "nouveau-tag"}
        {#key route.param}<NouvelObjet quoi="tag" parent={route.param} />{/key}
      {:else if route.page === "tableau" && route.param}
        {#key route.param}<Tableau param={route.param} />{/key}
      {:else if route.page === "copies"}
        {#key version}<Copies />{/key}
      {:else if route.page === "corbeille"}
        <h1>Corbeille</h1>
        <p class="discret">Fiches supprimées : masquées partout, gardées avec leur historique et leurs liens.
          Ouvrir une fiche pour la restaurer.</p>
        <ul class="resultats">
          {#each corbeille as r (r.id)}<li><a href={"#/objet/" + r.id}>{r.nom}</a> <span class="discret">{r.type} · supprimée le {r.supprime_le.slice(0, 10)}</span></li>{/each}
        </ul>
        {#if !corbeille.length}<p class="discret">La corbeille est vide.</p>{/if}
      {:else if route.page === "chercher"}
        <h1>Résultats pour « {route.param} »</h1>
        <ul class="resultats">
          {#each resultats as r (r.id)}<li><a href={"#/objet/" + r.id}>{r.nom}</a> <span class="discret">{r.type}</span></li>{/each}
        </ul>
        {#if !resultats.length}<p class="discret">Aucun résultat.</p>{/if}
      {:else}
        {#key version}<Accueil auteur={etat?.auteur} synchro={etat?.synchro} />{/key}
      {/if}
    </main>
  </div>
  <Apercu />
  {#if apercu.pile.length > 0}
    <BordLargeur variable="--largeur-apercu" cle="omnipotent:largeur-apercu" cote="droite" min={320} max={0.55}
      libelle="Largeur de l'aperçu" />
  {/if}
  <!-- toute la largeur, sous la barre de gauche, la page et l'aperçu (Kothor, 18/12) -->
  {#if etat?.base_presente && !attente}{#key `${version}|${calendrier.choix}`}<Frise id={ficheFrise} />{/key}{/if}
</div>
{/if}
