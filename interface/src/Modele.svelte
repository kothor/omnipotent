<script>
  // Un modèle : ce qu'il demande à ses fiches, en trois blocs (obligatoire, facultatif, interdit). Une propriété
  // est un classement (Univers…), un champ (début…) ou un lien. Ce qui vient du modèle parent est en gris ;
  // glisser une ligne dans un autre bloc change sa règle pour ce modèle (et ses sous-modèles). Comme pour les
  // fiches, chaque changement (règles, encart) reste EN ATTENTE, marqué, jusqu'à « Enregistrer » dans la barre du
  // bas, qui envoie tout d'un bloc (une ligne d'historique) ; « Annuler » oublie tout. Seules les propriétés
  // que des fiches ont, ou qui ont une règle, sont montrées ; « + Ajouter une propriété » cherche les autres.
  // La colonne « Encart » range une propriété dans l'encart des fiches (à droite, dans l'ordre choisi en glissant
  // les lignes) ; ce qui n'y est pas va dans le corps de la page. Un sous-modèle prend l'encart de son parent
  // tant qu'on ne change pas le sien.
  import { api } from "./api.js";
  import { CHOIX, TYPES_VALEUR, provenance, blocs, aAjouter, deposable, dansEncart, basculerEncart, deplacerEncart, attenteVide,
    appliquerAttente, noterRegle, noterEncart, noterLimite, noterMinimum, nombreEnAttente, resumeAttente,
    corpsEnregistrement, garderAjoutees, sansInformation, origineLigne, noterOrdre, noterTag, noterNouveauTag, noterNouvelle, noterRetrait, chainesTags, ancienAxe, reordonner, basculerDetail, detailsOrdonnes, entreeEncart, sortieEncart, lireLimite, lireMinimum, limiteGrise } from "./modeles.js";
  import Recherche from "./Recherche.svelte";
  import ChaineTags from "./ChaineTags.svelte";
  import { garder } from "./route.svelte.js";
  import { garderApercu } from "./apercu.svelte.js";
  import { signalerEdition } from "./editions.js";

  let { type, apercu = false } = $props();  // apercu : montré dans le panneau de droite
  let m = $state(null);           // le modèle tel qu'enregistré
  let attente = $state(attenteVide()); // changements pas encore enregistrés
  let message = $state("");
  let erreur = $state("");
  let envoi = $state(false);
  let ajout = $state(null);      // « Ajouter un modèle lié » ouvert : {regle (le bloc où on l'a ouvert), texte}
  let nouvelle = $state(null);   // « Ajouter une propriété » ouvert (bloc Obligatoires) : {nom, type}
  let ajoutees = $state([]);     // propriétés ajoutées pendant la visite (montrées même sans fiche)
  let ouverts = $state({});      // {propriété: {total, fiches} | "chargement"} : fiches en défaut dépliées
  let glisse = $state(null);     // propriété qu'on fait glisser d'un bloc à l'autre
  let survol = $state(null);     // bloc survolé pendant le glisser
  let cibleLigne = $state(null); // ligne du même bloc sur laquelle on lâcherait la ligne glissée (changer l'ordre)
  let depliees = $state({});     // {règle: true} : propriétés sans fiche montrées
  let glisseEncart = $state(-1); // ligne de l'encart qu'on fait glisser (son rang)
  let cibleEncart = $state(-1);  // rang où elle irait
  let survolEncart = $state(false); // une ligne de propriété survole l'encart (glisser pour l'y mettre)
  let renomme = $state(-1);      // ligne de l'encart dont on change le libellé
  let dansChamp = $state(null);  // propriété dont la souris est sur une case « Au moins » / « Au plus »
  let saisie = $state(null);     // propriété dont on tape la limite « au plus » (sa ligne ne se glisse plus)
  let deplie = $state(null);     // ligne de lien de l'encart dépliée : {cle, modele, proprietes, choisis} ou "chargement"

  async function charger() {
    erreur = "";
    try { m = await api.modele(type); } catch (e) { erreur = e.message; }
  }
  charger();

  const TITRES = { obligatoire: "Obligatoires", facultatif: "Facultatives", interdit: "Interdites" };
  const AIDES = {
    obligatoire: "Chaque fiche doit l'avoir.",
    facultatif: "Une fiche peut l'avoir.",
    interdit: "Aucune fiche ne doit l'avoir : refusé à l'enregistrement.",
  };
  const AUTRES = { obligatoire: "obligatoires", facultatif: "facultatives", interdit: "interdites" };
  const vue = $derived(appliquerAttente(m, attente));  // ce que l'écran montre : l'enregistré + l'attente
  const nAttente = $derived(nombreEnAttente(attente));
  // changements pas enregistrés : notés pour l'avertissement de la mise à jour d'omnipotent
  $effect(() => { if (nAttente) return signalerEdition(`le modèle « ${m?.libelle ?? type} » a des changements pas enregistrés`); });
  const encart = $derived(vue?.encart?.lignes ?? []);
  // les anciennes lignes « classement » par axe sans règle ne sont plus montrées : ce sont des tags (bande « Tags »)
  const proprietes = $derived(vue ? vue.liens.filter((p) => !ancienAxe(p)) : []);
  const groupes = $derived(vue ? blocs(proprietes, [...ajoutees, ...encart.map((l) => l.cle)], vue.ordre.cles) : null);
  // ses tags (seulement obligatoires) : posés ici (retirables), hérités d'un parent ou entraînés par un autre tag
  let nomsTags = $state({});  // id → nom, pour les tags ajoutés pas encore enregistrés
  let listeTags = $state([]);  // tous les tags, racines comprises (ranger un tag nouveau sous l'un d'eux)
  const tousTags = $derived(listeTags.filter((x) => !x.axe));
  // la liste des tags sert à « + Ajouter un tag »
  api.tags().then((tg) => (listeTags = tg)).catch(() => {});
  // par chaînes : un tag, puis ceux qu'il entraîne de proche en proche, collés (Kothor, 16/12)
  // qui entraîne quoi : les chaînes se recalculent avant d'enregistrer (ce qu'un changement entraînera, en pâle)
  let graphe = $state(null);
  api.entrainements().then((g) => (graphe = g)).catch(() => {});
  const chaines = $derived(m ? chainesTags(m.tags, attente, nomsTags, graphe) : []);
  const lignesTags = $derived(chaines.flat());
  function origineTag(x, attache) {
    if (x.apercu) return `sera entraîné par « ${x.entraine_par} »`;
    if (x.modele) return "🔒 tag du modèle";
    if (String(x.id).startsWith("nouveau:")) return "nouveau tag, créé à l'enregistrement";
    if (!attache) {
      if (x.enAttente) return x.propre ? "ajouté, à enregistrer" : "retiré, à enregistrer";
      if (x.herite_de) return `🔒 hérité de ${nomType(x.herite_de)}`;
      if (x.entraine_par) return `🔒 entraîné par « ${x.entraine_par} »`;
      return "réglé ici";
    }
    const aussi = x.propre ? " · aussi réglé ici" : x.herite_de ? ` · aussi hérité de ${nomType(x.herite_de)}` : "";
    return `${x.propre ? "" : "🔒 "}entraîné par « ${x.entraine_par} »${aussi}${x.enAttente ? " · à enregistrer" : ""}`;
  }
  function reglerTag(id, regle, nom) {
    if (nom) nomsTags = { ...nomsTags, [id]: nom };
    attente = noterTag(attente, m.tags, id, regle);
    message = "";
  }
  // « + Ajouter un tag » : même champ à suggestions que pour ajouter un lien (Recherche.svelte)
  function chercherTag(texte) {
    const q = texte.toLocaleLowerCase("fr");
    const deja = new Set(lignesTags.map((x) => x.id));
    const trouves = tousTags.filter((x) => !x.modele && !deja.has(x.id) && x.libelle.toLocaleLowerCase("fr").includes(q))
      .slice(0, 12).map((x) => ({ cle: x.id, nom: x.libelle, quoi: "" }));
    const nom = texte.split(/\s+/).filter(Boolean).join(" ");
    const existe = tousTags.some((x) => memeNom(x.libelle, nom)) || Object.values(nomsTags).some((n) => memeNom(n, nom));
    return existe ? trouves : [...trouves, { cle: "nouveau:" + nom, nom: `+ Créer le tag « ${nom} »`, quoi: "nouveau", nomTag: nom }];
  }
  const memeNom = (a, b) => a.localeCompare(b, "fr", { sensitivity: "base" }) === 0;
  // un nom qui n'est pas dans la liste : le tag sera créé à « Enregistrer », rangé sous le tag qu'on choisit
  // (un tag racine ne se pose pas sur un modèle : il faut un parent)
  let aCreer = $state(null);  // {nom, sous}
  const parentsPossibles = $derived(listeTags.filter((x) => !x.modele && x.id !== "axe:modele"));
  function choisirTag(c) {
    if (String(c.cle).startsWith("nouveau:")) { aCreer = { nom: c.nomTag, sous: "" }; return; }
    reglerTag(c.cle, "obligatoire", c.nomTag ?? c.nom);
  }
  function poserNouveau() {
    if (!aCreer?.sous) return;
    attente = noterNouveauTag(attente, aCreer.nom, aCreer.sous);
    nomsTags = { ...nomsTags, ["nouveau:" + aCreer.nom]: aCreer.nom };
    aCreer = null; message = "";
  }
  function validerTag(texte) {
    const r = chercherTag(texte);
    const exact = r.find((x) => memeNom(x.nomTag ?? x.nom, texte.trim()));
    if (!exact) return false;
    choisirTag(exact);
    return true;
  }
  // début et fin sont montrés par la ligne calculée « Dates » quand elle est dans l'encart (comme sur la fiche)
  // et un lien calculé (« Lieu de naissance ») par la ligne qui le montre déjà (« Naissance » : date et lieu)
  const couvreur = (p) => (["champ:début", "champ:fin"].includes(p.lien) && dansEncart(encart, "sorte:periode") >= 0
    ? "Dates" : vue?.encart?.couverts?.[p.lien] ?? null);
  const couvert = (p) => !!couvreur(p);
  // une ligne de propriété qu'on glisse peut entrer dans l'encart : pas déjà dedans, ni montrée par une autre,
  // ni interdite (comme la case « Encart »)
  const peutEntrer = (p) => !!p && dansEncart(encart, p.lien) < 0 && !couvert(p) && p.regle !== "interdit";
  function deposerDansEncart(e) {
    e.preventDefault();
    const p = glisse, rang = cibleEncart;
    glisse = null; survol = null; survolEncart = false; cibleEncart = -1;
    if (peutEntrer(p)) reglerEncart(entreeEncart(encart, p, rang));
  }
  const rangDe = (regle, p) => (p ? (groupes?.[regle] ?? []).findIndex((x) => x.lien === p.lien) : -1);
  const calculees = $derived((vue?.encart?.calculees ?? []).filter((c) => dansEncart(encart, c.cle) < 0));
  // dans un bloc, seulement ce qui peut y aller (le parent peut l'imposer ailleurs)
  const candidates = $derived(vue && ajout !== null ? aAjouter(proprietes, ajoutees, ajout.texte, ajout.regle) : []);
  const nombre = (n) => n.toLocaleString("fr");
  const chemin = $derived(m ? [...(m.ascendance_libelles ?? m.ascendance)].reverse() : []);

  // Changer une règle ou l'encart : noté en attente, rien n'est envoyé (aucune attente, aucun recalcul).
  function regler(p, regle) {
    attente = noterRegle(attente, p, regle);
    // une propriété interdite ne peut pas rester dans l'encart : elle en sort aussi (en attente)
    if (regle === "interdit" && dansEncart(encart, p.lien) >= 0) reglerEncart(encart.filter((l) => l.cle !== p.lien));
    delete ouverts[p.lien];
    message = "";
  }

  // Lâcher une ligne sur une autre du même bloc : elle prend sa place (en attente, comme le reste). Une ligne
  // verrouillée par la famille aussi : elle ne change pas de bloc, mais elle change de place.
  function ranger(regle, de, vers) {
    const cles = reordonner(groupes, regle, de, vers, vue.ordre.cles);
    if (cles) { attente = noterOrdre(attente, m.ordre, cles); message = ""; }
  }

  function reglerEncart(lignes) {
    attente = noterEncart(attente, m.encart, lignes);
    message = "";
  }

  // « Enregistrer » : tout d'un bloc ; le modèle revient recalculé (fiches en défaut comprises).
  async function enregistrer() {
    if (!nAttente || envoi) return;
    envoi = true; erreur = ""; message = "";
    try {
      m = await api.enregistrerModele(type, corpsEnregistrement(attente));
      attente = attenteVide();
      ajoutees = garderAjoutees(m.liens, ajoutees);
      ouverts = {}; deplie = null;
      message = "Modèle enregistré.";
      window.dispatchEvent(new Event("omnipotent:change"));
    } catch (e) { erreur = e.message; }
    envoi = false;
  }

  function annuler() {
    attente = attenteVide();
    ajoutees = []; renomme = -1; deplie = null; erreur = ""; message = ""; nomsTags = {}; nouvelle = null; aCreer = null;
  }

  // Colonne « Au plus » : combien de fois une fiche peut avoir la propriété (vide : pas de limite propre).
  // Sous le minimum (-1 pour une facultative), ou vide : infini. En attente, comme le reste.
  function limiter(p, champ) {
    const lu = lireLimite(champ.value, p.maximum_impose, p.minimum ?? 0);
    if (lu.erreur) { erreur = `« ${p.libelle} » : ${lu.erreur}`; champ.value = p.maximum_propre ?? ""; return; }
    erreur = "";
    champ.value = lu.limite ?? "";
    if (lu.limite === (p.maximum_propre ?? null)) return;
    attente = noterLimite(attente, p, lu.limite);
    message = "";
  }
  // Colonne « Au moins » : 0 rend la propriété facultative, 1 obligatoire, 2 ou plus obligatoire « au moins N ».
  function minimiser(p, champ) {
    const lu = lireMinimum(champ.value, p.minimum_impose ?? 0);
    if (lu.erreur) { erreur = `« ${p.libelle} » : ${lu.erreur}`; champ.value = p.minimum ?? 0; return; }
    erreur = "";
    if (lu.minimum === null ? !p.minimum_propre : lu.minimum === p.minimum) { champ.value = p.minimum ?? 0; return; }
    attente = noterMinimum(attente, p, lu.minimum);
    message = "";
  }
  function titreMinimum(p) {
    const base = "Au moins combien de fois chaque fiche doit l'avoir : 0 = facultative, 1 = obligatoire, 2 ou plus.";
    if (p.minimum_impose) return `Au moins ${p.minimum_impose} imposé par « ${nomType(p.minimum_impose_de)} » : on peut seulement monter. ${base}`;
    if (p.minimum_de && p.minimum > 1) return `Au moins ${p.minimum} : vient de « ${nomType(p.minimum_de)} ». ${base}`;
    return base;
  }
  function titreLimite(p) {
    const base = "Au plus combien de fois une fiche peut l'avoir. Vide, ou sous le minimum (-1…) : infini. Refusé à l'enregistrement au-delà.";
    if (p.maximum_impose) return `Au plus ${p.maximum_impose} imposé par « ${nomType(p.maximum_impose_de)} » : on peut seulement baisser. ${base}`;
    if (p.maximum_de) return `Au plus ${p.maximum} : vient de « ${nomType(p.maximum_de)} ». ${base}`;
    return base;
  }

  // Quitter le modèle (autre modèle, autre page, fermer l'onglet) avec des changements pas enregistrés : on
  // demande d'abord.
  const DEPART = "Des changements de ce modèle ne sont pas enregistrés. Les abandonner ?";
  $effect(() => {
    if (!nAttente) return;
    const avantFermeture = (e) => { e.preventDefault(); e.returnValue = DEPART; };
    window.addEventListener("beforeunload", avantFermeture);
    const demander = () => confirm(DEPART);
    // dans l'aperçu : aussi avant d'y ouvrir autre chose ou de le fermer
    const lacher = garder(demander), lacherApercu = apercu ? garderApercu(demander) : () => {};
    return () => { window.removeEventListener("beforeunload", avantFermeture); lacher(); lacherApercu(); };
  });

  // Déplier une ligne de lien : ce qu'elle montre de chaque fiche liée. Les propriétés proposées viennent du
  // serveur ; ce qui est coché tient compte d'un changement pas encore enregistré.
  async function deplier(l) {
    if (deplie && deplie !== "chargement" && deplie.cle === l.cle) { deplie = null; return; }
    deplie = "chargement";
    try {
      const d = await api.detailsEncart(type, l.cle);
      const ligne = encart.find((x) => x.cle === l.cle);
      if (vue.encart.enAttente && ligne && ligne.details !== undefined) {
        d.choisis = ligne.details ?? d.defaut ?? d.choisis;
        d.par_defaut = ligne.details === null;
      }
      deplie = avecAutresChoisis(d);
    } catch (e) { deplie = null; erreur = e.message; }
  }

  // une propriété « plus rare » cochée remonte avec les autres (sinon elle disparaîtrait de la liste)
  function avecAutresChoisis(d) {
    const montes = (d.autres ?? []).filter((x) => d.choisis.includes(x.cle));
    if (!montes.length) return d;
    return { ...d, proprietes: [...d.proprietes, ...montes], autres: d.autres.filter((x) => !d.choisis.includes(x.cle)) };
  }

  // ce que la ligne montre de chaque fiche liée (null : l'affichage par défaut) : en attente, comme le reste
  function reglerDetails(cle, details) {
    reglerEncart(encart.map((l) => (l.cle === cle ? { ...l, details } : l)));
    if (deplie && deplie !== "chargement" && deplie.cle === cle) {
      deplie = avecAutresChoisis({ ...deplie, choisis: details ?? deplie.defaut ?? [], par_defaut: details === null });
    }
  }

  function renommer(i, texte) {
    renomme = -1;
    const libelle = texte.trim();
    if (!libelle || libelle === encart[i].libelle) return;
    reglerEncart(encart.map((l, j) => (j === i ? { ...l, libelle } : l)));
  }

  // « + Ajouter une propriété » : une propriété du modèle (nom et type), toujours obligatoire, déclarée ici à
  // « Enregistrer » (Kothor, 17/12).
  function creerPropriete() {
    const r = noterNouvelle(attente, vue.liens, nouvelle.nom, nouvelle.type);
    if (r.erreur) { erreur = r.erreur; return; }
    attente = r.attente; nouvelle = null; erreur = ""; message = "";
  }

  // Ajoutée depuis un bloc : elle y va (si le parent le permet).
  function ajouter(p) {
    const regle = ajout?.regle;
    ajoutees = [...garderAjoutees(vue.liens, ajoutees), p.lien];
    ajout = null;
    if (deposable(p, regle)) regler(p, regle);
  }

  // Sur un modèle racine, rien n'est hérité : pas d'origine à montrer. Sur un sous-modèle : réglé ici, ou
  // hérité du parent (en gris), ou imposé par lui (🔒).
  const origine = (p) => origineLigne(p, m, nomType, ajoutees);
  const typeValeur = (nature) => TYPES_VALEUR[nature] ?? nature ?? "";
  const nomType = (code) => {
    const i = m.ascendance.indexOf(code);
    return i >= 0 && m.ascendance_libelles ? m.ascendance_libelles[i] : code;
  };

  async function basculer(p) {
    if (ouverts[p.lien]) { delete ouverts[p.lien]; return; }
    ouverts[p.lien] = "chargement";
    try { ouverts[p.lien] = await api.defautsModele(type, p.lien); } catch (e) { delete ouverts[p.lien]; erreur = e.message; }
  }
</script>

{#snippet ajoutPropriete(regle)}
  <!-- sous le titre de chaque bloc : « + Ajouter un modèle lié », et dans Obligatoires seulement « + Ajouter une
       propriété » (une propriété est toujours obligatoire, Kothor 17/12) -->
  <div class="ajout-propriete">
    {#if nouvelle && regle === "obligatoire"}
      <form class="nouvelle-propriete" onsubmit={(e) => { e.preventDefault(); creerPropriete(); }}>
        <!-- svelte-ignore a11y_autofocus -->
        <label>Nom <input bind:value={nouvelle.nom} autofocus onkeydown={(e) => { if (e.key === "Escape") nouvelle = null; }} /></label>
        <label>Type <select bind:value={nouvelle.type}>
          {#each Object.entries(TYPES_VALEUR) as [v, t] (v)}<option value={v}>{t}</option>{/each}
        </select></label>
        <button type="submit" class="principal">Ajouter</button>
        <button type="button" class="lien" onclick={() => (nouvelle = null)}>Fermer</button>
      </form>
    {:else if ajout === null || ajout.regle !== regle}
      {#if regle === "obligatoire"}
        <button onclick={() => { nouvelle = { nom: "", type: "texte" }; ajout = null; }}>+ Ajouter une propriété</button>
      {/if}
      <button onclick={() => { ajout = { regle, texte: "" }; nouvelle = null; ajoutees = garderAjoutees(vue.liens, ajoutees); }}>+ Ajouter un modèle lié</button>
    {:else}
      <!-- svelte-ignore a11y_autofocus -->
      <input placeholder="Chercher un modèle lié…" bind:value={ajout.texte} autofocus
             onkeydown={(e) => { if (e.key === "Escape") ajout = null; }} />
      <button class="lien" onclick={() => (ajout = null)}>Fermer</button>
      <ul class="resultats">
        {#each candidates as p (p.lien)}
          <li><button class="lien" onclick={() => ajouter(p)}>{p.libelle}</button>
            <span class="discret">{p.nature === "lien" ? p.code : p.nature}{p.regle === "interdit" && regle !== "interdit" ? " · interdite pour l'instant" : ""}</span></li>
        {/each}
        {#if !candidates.length}<li class="discret">Rien à ajouter.</li>{/if}
      </ul>
    {/if}
  </div>
{/snippet}

{#if erreur}<p class="erreur">{erreur}</p>{/if}
{#if m}
  <!-- les modèles parents : un clic ouvre l'aperçu à droite -->
  {@const codes = [...m.ascendance].reverse()}
  <p class="chemin discret">{#each chemin as c, i}{i ? " › " : ""}{#if i < chemin.length - 1}<a href={"#/modele/" + encodeURIComponent(codes[i])}>{c}</a>{:else}{c}{/if}{/each}</p>
  <h2 class="titre-modele">{m.libelle ?? m.type}</h2>
  <p class="discret">
    <a href={"#/type/" + encodeURIComponent(m.type)}>{nombre(m.fiches)} fiche{m.fiches > 1 ? "s" : ""}</a>
    {#if m.parent} · ce qui est en gris vient de « {nomType(m.parent)} » : le changer ici ne vaut que pour ce modèle{m.sous_types.length ? " et ses sous-modèles" : ""}.{/if}
  </p>
  {#if m.regles_en_defaut}
    <p class="erreur alerte-modele">⚠ {nombre(m.defauts)} fiche{m.defauts > 1 ? "s" : ""} en défaut : voir les lignes marquées ⚠.</p>
  {/if}

  <div class="modele-et-encart">
  <aside class="encart-modele" class:en-attente={vue.encart.enAttente} class:survol={survolEncart} aria-label="Encart des fiches"
         ondragover={(e) => { if (peutEntrer(glisse)) { e.preventDefault(); survolEncart = true; } }}
         ondragleave={(e) => { if (!e.currentTarget.contains(e.relatedTarget)) { survolEncart = false; cibleEncart = -1; } }}
         ondrop={deposerDansEncart}>
    <div class="encart-titre">Encart{#if vue.encart.enAttente} <span class="marque-attente">à enregistrer</span>{/if}</div>
    <p class="discret encart-origine">
      {#if vue.encart.herite_de}Celui de « {nomType(vue.encart.herite_de)} »{vue.encart.enAttente ? "" : " : le changer ici en fait un propre à ce modèle"}.
      {:else if m.parent}Propre à ce modèle.
        <button class="lien" disabled={envoi} onclick={() => reglerEncart(null)} title={`Reprendre l'encart de « ${nomType(m.parent)} »`}>↺ Reprendre celui du parent</button>
      {:else}Les fiches de ce modèle et de ses sous-modèles l'affichent en haut à droite.{/if}
    </p>
    {#if encart.length}
      <ol class="lignes-encart" ondragleave={(e) => { if (!e.currentTarget.contains(e.relatedTarget)) cibleEncart = -1; }}>
        {#each encart as l, i (l.cle)}
          <li class:glissee={glisseEncart === i} class:cible={cibleEncart === i && glisseEncart !== i}
              class:avant={cibleEncart === i && (glisseEncart > i || (glisseEncart < 0 && !!glisse))}
              class:apres={cibleEncart === i && glisseEncart >= 0 && glisseEncart < i}
              draggable={!envoi && renomme !== i}
              ondragstart={(e) => { glisseEncart = i; e.dataTransfer.effectAllowed = "move"; }}
              ondragend={() => { glisseEncart = -1; cibleEncart = -1; }}
              ondragover={(e) => { if (glisseEncart >= 0 || peutEntrer(glisse)) { e.preventDefault(); cibleEncart = i; } }}
              ondrop={(e) => { if (glisseEncart < 0) return;  /* une propriété glissée : l'encart la reçoit (avant cette ligne) */
                e.preventDefault(); e.stopPropagation(); const de = glisseEncart; glisseEncart = -1; cibleEncart = -1; if (de !== i) reglerEncart(deplacerEncart(encart, de, i)); }}
              title="Glisser pour changer l'ordre">
            <span class="poignee">⠿</span>
            {#if renomme === i}
              <!-- svelte-ignore a11y_autofocus -->
              <input class="renommer" value={l.libelle} autofocus
                     onkeydown={(e) => { if (e.key === "Enter") renommer(i, e.currentTarget.value); if (e.key === "Escape") renomme = -1; }}
                     onblur={(e) => renommer(i, e.currentTarget.value)} />
            {:else}
              <button class="libelle-encart" title="Cliquer pour changer le libellé" onclick={() => (renomme = i)}>{l.libelle}</button>
              {#if l.propriete && l.propriete !== l.libelle}<span class="discret propriete-encart">{l.propriete}</span>{/if}
            {/if}
            {#if l.lien}
              <button class="lien deplier" title="Choisir ce que la ligne montre de chaque fiche liée (date, lieu…)"
                      onclick={() => deplier(l)}>{deplie?.cle === l.cle ? "▾" : "▸"}</button>
            {/if}
            <button class="x" disabled={envoi} title="Retirer de l'encart (va dans le corps de la page)"
                    onclick={() => reglerEncart(encart.filter((x) => x.cle !== l.cle))}>×</button>
          </li>
          {#if deplie && deplie !== "chargement" && deplie.cle === l.cle}
            <li class="details-encart">
              <p class="discret">Montrer de chaque fiche liée{deplie.modele ? ` (modèle « ${deplie.modele} »)` : ""} :</p>
              {#each detailsOrdonnes(deplie.proprietes, deplie.choisis) as d (d.cle)}
                <label class:obligatoire={d.regle === "obligatoire" && d.cle !== "nom"}>
                  <input type="checkbox" checked={deplie.choisis.includes(d.cle)} disabled={envoi}
                         onchange={() => reglerDetails(l.cle, basculerDetail(deplie.choisis, d.cle))} />
                  {d.libelle}{#if d.regle === "obligatoire" && d.cle !== "nom"} <span class="discret">obligatoire</span>{/if}
                  {#if deplie.choisis.includes(d.cle)}<span class="discret rang">{deplie.choisis.indexOf(d.cle) + 1}</span>{/if}
                </label>
              {/each}
              {#if deplie.autres?.length}
                {#if deplie.voirAutres}
                  {#each deplie.autres as d (d.cle)}
                    <label>
                      <input type="checkbox" checked={false} disabled={envoi}
                             onchange={() => reglerDetails(l.cle, basculerDetail(deplie.choisis, d.cle))} />
                      {d.libelle} <span class="discret">{nombre(d.fiches)} fiches</span>
                    </label>
                  {/each}
                {:else}
                  <button class="lien" onclick={() => (deplie.voirAutres = true)}>▸ {deplie.autres.length} autres, plus rares</button>
                {/if}
              {/if}
              {#if !deplie.par_defaut}
                <button class="lien" disabled={envoi} onclick={() => reglerDetails(l.cle, null)}>↺ Affichage par défaut</button>
              {/if}
            </li>
          {/if}
        {/each}
      </ol>
    {:else}
      <p class="discret vide">Vide : tout va dans le corps de la page. Glisser des lignes ici, ou les cocher dans la colonne « Encart ».</p>
    {/if}
    {#if calculees.length}
      <p class="discret calculees">Lignes calculées :
        {#each calculees as c (c.cle)}<button class="lien" disabled={envoi} onclick={() => reglerEncart([...encart, { cle: c.cle, libelle: c.libelle }])}>+ {c.libelle}</button>{/each}
      </p>
    {/if}
    <p class="discret aide-encart">Glisser une ligne pour la déplacer ; cliquer sur son nom pour le changer. On peut aussi y glisser une ligne des blocs, ou l'en sortir en la glissant vers un bloc.</p>
  </aside>

  <div class="blocs-modele">
  <!-- les tags du modèle : à part des propriétés (Kothor, 16/12 : aucun doute visuel possible) -->
  <section class="tags-modele">
    <h3>Tags <span class="discret">Toutes les fiches du modèle et de ses sous-modèles les ont d'office.</span></h3>
    <div class="ajout-tag">
      <Recherche placeholder="+ Ajouter ou créer un tag…" source={chercherTag} onchoisir={choisirTag} onvalider={validerTag} />
      {#if aCreer}
        <p class="creer-tag">Nouveau tag « {aCreer.nom} », sous le tag
          <select bind:value={aCreer.sous}>
            <option value="" disabled>choisir…</option>
            {#each parentsPossibles as t (t.id)}<option value={t.id}>{"\u00a0\u00a0\u00a0".repeat(t.profondeur)}{t.libelle}</option>{/each}
          </select>
          <button disabled={!aCreer.sous} onclick={poserNouveau}>Ajouter</button>
          <button class="lien" onclick={() => (aCreer = null)}>Annuler</button>
        </p>
      {/if}
    </div>
    {#if chaines.length}
      <ul>
        {#each chaines as c (c[0].id)}
          <ChaineTags chaine={c} origine={origineTag} {envoi} titreRetirer="Retirer ce tag du modèle"
            titrePoser="Le poser aussi sur ce modèle : il restera si on retire le tag qui l'entraîne"
            titreDeposer="Ne plus le poser sur ce modèle (il reste entraîné)"
            onretirer={(x) => reglerTag(x.id, null)} onbasculer={(x) => reglerTag(x.id, x.propre ? null : "obligatoire")} />
        {/each}
      </ul>
    {:else}<p class="discret vide">Aucun tag.</p>{/if}
  </section>
  <p class="discret aide-glisser">Glisser une ligne d'un bloc à l'autre pour changer sa règle, ou sur une ligne du même bloc pour changer l'ordre. Pour la mettre dans l'encart : la glisser dedans, ou cocher « Encart ».</p>
  {#each CHOIX as regle (regle)}
    {@const visibles = depliees[regle] ? [...groupes[regle], ...groupes.masquees[regle]] : groupes[regle]}
    <section class={"bloc-regle " + regle} class:survol={survol === regle}
             ondragover={(e) => { if (deposable(glisse, regle) || glisseEncart >= 0) { e.preventDefault(); survol = regle; } }}
             ondragleave={(e) => { if (!e.currentTarget.contains(e.relatedTarget) && survol === regle) survol = null; }}
             ondrop={(e) => { e.preventDefault(); const p = glisse, de = glisseEncart; glisse = null; survol = null; glisseEncart = -1; cibleEncart = -1;
               if (de >= 0) reglerEncart(sortieEncart(encart, de));  /* une ligne de l'encart lâchée ici : elle en sort */
               else if (deposable(p, regle)) regler(p, regle); }}
             role="list">
      <h3>{TITRES[regle]} <span class="discret">{AIDES[regle]}</span></h3>
      {@render ajoutPropriete(regle)}
      {#if visibles.length}
        <div class="ligne-propriete entete discret"><span>Propriété</span><span>{m.parent ? "Origine" : ""}</span><span class="nombre">Fiches</span><span class="au-plus" title="Au moins combien de fois chaque fiche doit avoir la propriété">{regle === "obligatoire" ? "Au moins" : ""}</span><span class="au-plus" title="Au plus combien de fois une fiche peut avoir la propriété">{regle === "interdit" ? "" : "Au plus"}</span><span class="case-encart" title="Cocher pour mettre la propriété dans l'encart des fiches">Encart</span><span></span></div>
      {:else if !groupes.caches[regle]}
        <p class="discret vide">Aucune. Glisser une ligne ici.</p>
      {/if}
      {#each visibles as p, i (p.lien)}
        <div class={"ligne-propriete " + provenance(p, !!m.parent)} class:glissee={glisse?.lien === p.lien}
             class:en-attente={p.enAttente}
             class:verrouillee={!!p.verrouillee}
             draggable={!envoi && saisie !== p.lien && dansChamp !== p.lien} role="listitem"
             title={p.verrouillee ? `Règle fondamentale de la famille ${p.verrouillee} (change de place dans son bloc ou va dans l'encart, mais ne change pas de bloc)`
               : p.nature === "champ" ? "Une propriété est toujours obligatoire : glisser sur une ligne de ce bloc pour changer l'ordre"
               : p.imposee ? `Imposé par « ${nomType(p.heritee_de)} » : ne peut aller que vers un bloc plus strict` : "Glisser vers un autre bloc, ou sur une ligne de ce bloc pour changer l'ordre"}
             class:cible-avant={cibleLigne === p.lien && rangDe(regle, glisse) > i}
             class:cible-apres={cibleLigne === p.lien && rangDe(regle, glisse) < i && rangDe(regle, glisse) >= 0}
             ondragstart={(e) => { glisse = p; e.dataTransfer.effectAllowed = "move"; }}
             ondragend={() => { glisse = null; survol = null; cibleLigne = null; }}
             ondragover={(e) => { if (glisse && glisse.regle === regle && glisse.lien !== p.lien) { e.preventDefault(); e.stopPropagation(); cibleLigne = p.lien; } }}
             ondragleave={() => { if (cibleLigne === p.lien) cibleLigne = null; }}
             ondrop={(e) => { if (!glisse || glisse.regle !== regle) return;  /* autre bloc : le bloc s'en occupe */
               e.preventDefault(); e.stopPropagation(); const de = rangDe(regle, glisse);
               glisse = null; survol = null; cibleLigne = null; ranger(regle, de, i); }}>
          <span class="nom">{#if p.verrouillee}<span class="cadenas" title={`Règle fondamentale de la famille ${p.verrouillee}`}>🔒</span>{:else}<span class="poignee">⠿</span>{/if}<span class="nom-propriete">{#if p.vers?.length}<a href={"#/modele/" + encodeURIComponent(p.vers[0])} draggable="false" title={"Mène à : " + p.vers.map(nomType).join(", ")}>{p.libelle}</a>{:else}{p.libelle}{/if}</span>{#if p.nature === "champ"}<span class="type-valeur" title="Type de la propriété">{typeValeur(p.valeur)}</span>{:else if p.precision}&nbsp;<span class="discret">({p.precision})</span>{/if}</span>
          <span class="origine">{origine(p)}
            <!-- ni ↶ ni ↺ sur une ligne (Kothor, 17/12 : bizarres) : glisser la ligne, × pour une propriété
                 déclarée ici, ou « Annuler » en bas pour tout ce qui n'est pas enregistré -->
            {#if p.nature === "champ" && (p.nouvelle || p.propre) && !p.verrouillee}
              <button class="lien retirer-propriete" disabled={envoi || (!p.nouvelle && p.fiches > 0)}
                      onclick={() => { attente = noterRetrait(attente, p); message = ""; }}
                      title={!p.nouvelle && p.fiches > 0 ? `${nombre(p.fiches)} fiche${p.fiches > 1 ? "s ont" : " a"} une valeur : la retirer d'abord des fiches`
                        : "Retirer cette propriété du modèle"}>×</button>
            {/if}
          </span>
          <span class="nombre">{nombre(p.fiches)}</span>
          <span class="au-plus" role="presentation" onpointerenter={() => (dansChamp = p.lien)} onpointerleave={() => (dansChamp = null)}>
            {#if regle === "obligatoire" && p.nature !== "champ"}
              <input type="text" inputmode="numeric" autocomplete="off"
                     class:propre={!!p.minimum_propre || (p.minimum > 0 && !!p.propre)} value={p.minimum ?? 0}
                     disabled={envoi || !!p.verrouillee} title={titreMinimum(p)} aria-label={`Au moins, pour ${p.libelle}`}
                     onfocus={(e) => { saisie = p.lien; e.currentTarget.select(); }} onblur={() => (saisie = null)}
                     onkeydown={(e) => { if (e.key === "Enter") e.currentTarget.blur(); if (e.key === "Escape") { e.currentTarget.value = p.minimum ?? 0; e.currentTarget.blur(); } }}
                     onchange={(e) => minimiser(p, e.currentTarget)} />
            {/if}
          </span>
          <span class="au-plus" role="presentation" onpointerenter={() => (dansChamp = p.lien)} onpointerleave={() => (dansChamp = null)}>
            {#if regle !== "interdit" && p.nature !== "champ"}
              <input type="text" inputmode="numeric" autocomplete="off"
                     class:propre={!!p.maximum_propre} value={p.maximum_propre ?? ""} placeholder={limiteGrise(p)}
                     disabled={envoi || !!p.verrouillee} title={titreLimite(p)} aria-label={`Au plus, pour ${p.libelle}`}
                     onfocus={(e) => { saisie = p.lien; e.currentTarget.select(); }} onblur={() => (saisie = null)}
                     onkeydown={(e) => { if (e.key === "Enter") e.currentTarget.blur(); if (e.key === "Escape") { e.currentTarget.value = p.maximum_propre ?? ""; e.currentTarget.blur(); } }}
                     onchange={(e) => limiter(p, e.currentTarget)} />
            {/if}
          </span>
          <span class="case-encart">
            <input type="checkbox" checked={dansEncart(encart, p.lien) >= 0 || couvert(p)}
                   disabled={envoi || couvert(p) || (p.regle === "interdit" && dansEncart(encart, p.lien) < 0)}
                   title={couvert(p) ? `Déjà montré par la ligne « ${couvreur(p)} » de l'encart` : p.regle === "interdit" ? "Interdite : ne peut pas aller dans l'encart" : dansEncart(encart, p.lien) >= 0 ? "Dans l'encart : décocher pour la mettre dans le corps de la page" : "Mettre dans l'encart"}
                   onchange={() => reglerEncart(basculerEncart(encart, p))} />
          </span>
          <span>
            {#if p.defauts && p.estime}
              <span class="alerte discret" title="Estimation : la liste et le compte exact viennent après « Enregistrer »">⚠ ~{nombre(p.defauts)} en défaut</span>
            {:else if p.defauts}
              <button class="lien alerte" onclick={() => basculer(p)}>⚠ {nombre(p.defauts)} en défaut {ouverts[p.lien] ? "▾" : "▸"}</button>
            {/if}
          </span>
          {#if ouverts[p.lien]}
            <div class="fiches-defaut">
              {#if ouverts[p.lien] === "chargement"}<span class="discret">Chargement…</span>
              {:else}
                <ul class="resultats">
                  {#each ouverts[p.lien].fiches as f (f.id)}
                    <li><a href={"#/objet/" + f.id}>{f.nom}</a> <span class="discret">{f.regle === "trop" ? `en a ${f.nombre} (au plus ${f.maximum})` : f.regle === "trop_peu" ? `en a ${f.nombre} (au moins ${f.minimum})` : f.regle === "interdit" ? "l'a" : "ne l'a pas"}</span></li>
                  {/each}
                </ul>
                {#if ouverts[p.lien].total > ouverts[p.lien].fiches.length}
                  <p class="discret">… et {nombre(ouverts[p.lien].total - ouverts[p.lien].fiches.length)} autres.</p>
                {/if}
              {/if}
            </div>
          {/if}
        </div>
      {/each}
      {#if groupes.caches[regle]}
        <button class="lien replier" onclick={() => (depliees[regle] = !depliees[regle])}>
          {depliees[regle] ? "▾ Cacher" : "▸ Voir"} les {groupes.caches[regle]} autres {AUTRES[regle]} (aucune fiche ne les a)</button>
      {/if}
    </section>
  {/each}

  </div>
  </div>

  <!-- toujours visible en bas de l'écran : rien n'est écrit avant « Enregistrer » (comme pour les fiches) -->
  <div class="barre-edition barre-modele" class:a-enregistrer={nAttente > 0}>
    <span class="discret" class:erreur={!!erreur && nAttente > 0}>{#if envoi}Enregistrement…{:else if erreur && nAttente}Pas enregistré : {erreur}{:else if nAttente}À enregistrer : {resumeAttente(attente).join(", ")}{:else if message}{message}{:else}Aucun changement pour l'instant{/if}</span>
    <button class="principal" disabled={!nAttente || envoi} onclick={enregistrer}>Enregistrer</button>
    <!-- Annuler oublie aussi les lignes ajoutées qui n'apprennent rien (Enregistrer reste grisé : rien à envoyer) -->
    <button disabled={(!nAttente && !ajoutees.length) || envoi} onclick={annuler}>Annuler</button>
  </div>
{/if}
