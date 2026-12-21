<script>
  // Un modèle : ses propriétés, en UNE liste (Kothor, 18/12 : plus de blocs Obligatoires / Facultatives /
  // Interdites). Chaque propriété a un type (texte, nombre, date, oui / non, « fiches · tag X ») et un nombre
  // (0 ou 1, exactement 1, 0 ou plus, 1 ou plus) ; ce qui n'est pas déclaré n'est pas prévu. Vert : déclarée ici ;
  // orange : héritée (un sous-modèle peut seulement la durcir) ; gris :
  // pas déclarée, mais des fiches l'ont. Comme pour les fiches, chaque changement reste EN ATTENTE, marqué, jusqu'à
  // « Enregistrer » dans la barre du bas, qui envoie tout d'un bloc (une ligne d'historique) ; « Annuler » oublie
  // tout. L'ordre de la liste (glisser une ligne) est celui de la fiche. La colonne « Encart » range une propriété
  // dans l'encart des fiches (à droite, dans l'ordre choisi en glissant les lignes). Un sous-modèle prend l'encart
  // de son parent tant qu'on ne change pas le sien.
  import { api } from "./api.js";
  import { TYPES_VALEUR, TYPES_MODELE, noterChoix, refusOption, dansEncart, basculerEncart, deplacerEncart, attenteVide,
    appliquerAttente, noterEncart, nombreEnAttente, resumeAttente, corpsEnregistrement, noterOrdre, noterTag,
    noterNouveauTag, noterNouvelle, nomPris, noterRetrait, chainesTags, ancienAxe, basculerDetail, detailsOrdonnes, entreeEncart, sortieEncart,
    NOMBRES, choixNombre, nombreDe, nombreImpossible, noterNombre, noterRetraitLien, noterCibles, typeLigne, liste,
    montreeListe, exclueParFamille, reordonnerListe, couleur, origineListe, OU_VALEURS, estFiches, noterValeur, reversModifiable, noterRevers, renommable, noterNom, sorteLien, ouFichesPossible, noterFiches, reglageDe, noterCalcul } from "./modeles.js";
  import { untrack } from "svelte";
  import Recherche from "./Recherche.svelte";
  import CalculReglage from "./CalculReglage.svelte";
  import ChaineTags from "./ChaineTags.svelte";
  import { garder } from "./route.svelte.js";
  import { garderApercu, basculerVers } from "./apercu.svelte.js";
  import { signalerEdition } from "./editions.js";
  import { annoncerChangement, suivreChangements } from "./changements.js";

  let { type, apercu = false } = $props();  // apercu : montré dans le panneau de droite
  let m = $state(null);           // le modèle tel qu'enregistré
  let attente = $state(attenteVide()); // changements pas encore enregistrés
  let message = $state("");
  let erreur = $state("");
  let envoi = $state(false);
  let nouvelle = $state(null);   // « + Ajouter une propriété » ouvert : {nom, type, nombre, tags (pour « fiches »)}
  let editeCibles = $state(null); // ligne de lien dont on règle le filtre « fiches · tag X »
  let ajoutOption = $state("");
  // un calcul déclaré ici qu'on change (Kothor, 21/12) : sa ligne (clé) et son réglage, montré sous elle
  let calculOuvert = $state(null), reglageCalcul = $state(null);
  $effect(() => {
    const r = reglageCalcul, p = untrack(() => vue?.liens.find((x) => x.lien === calculOuvert));
    if (r && p) untrack(() => { attente = noterCalcul(attente, { ...p, reglage: m.liens.find((x) => x.lien === p.lien)?.reglage }, r); });
  });
  function ouvrirCalcul(p) {
    if (calculOuvert === p.lien) { calculOuvert = null; reglageCalcul = null; return; }
    const enCours = attente.calculs?.[p.lien];
    calculOuvert = p.lien;
    reglageCalcul = reglageDe(enCours ? { reglage: { recette: enCours.recette, entrees: enCours.entrees, tags: enCours.tags_calcul } } : p);
  }
  let formuleOuverte = $state(null); // ligne calculée dont la formule exacte est montrée (clic sur « calcul de ») // une option tapée dans « + option » (ligne choix ouverte : editeCibles)
  let ajoutees = $state([]);     // propriétés ajoutées pendant la visite (montrées même sans fiche)
  let ouverts = $state({});      // {propriété: {total, fiches} | "chargement"} : fiches en défaut dépliées
  let glisse = $state(null);     // propriété qu'on fait glisser (changer l'ordre, ou la mettre dans l'encart)
  let survol = $state(false);    // la liste survolée par une ligne de l'encart (l'en sortir)
  let cibleLigne = $state(null); // ligne sur laquelle on lâcherait la ligne glissée (changer l'ordre)
  let glisseEncart = $state(-1); // ligne de l'encart qu'on fait glisser (son rang)
  let cibleEncart = $state(-1);  // rang où elle irait
  let survolEncart = $state(false); // une ligne de propriété survole l'encart (glisser pour l'y mettre)
  let renomme = $state(-1);      // ligne de l'encart dont on change le libellé
  let renommeProp = $state(null); // propriété dont on change le nom (clé), d'un clic sur son nom
  let dansChamp = $state(null);  // propriété dont la souris est sur sa liste « Nombre » (sa ligne ne se glisse plus)
  let deplie = $state(null);     // ligne de lien de l'encart dépliée : {cle, modele, proprietes, choisis} ou "chargement"

  async function charger() {
    erreur = "";
    try { m = await api.modele(type); } catch (e) { erreur = e.message; }
  }
  charger();

  let tousTags = $state([]);
  // id → nom de chaque tag (filtres « fiches · tag X » pas encore enregistrés)
  const nomsDeTags = $derived(Object.fromEntries(tousTags.map((x) => [x.id, x.libelle])));
  const vue = $derived(appliquerAttente(m, attente, nomsDeTags));  // ce que l'écran montre : l'enregistré + l'attente
  // la propriété en cours d'ajout compte déjà : « Enregistrer » l'écrit avec le reste (pas de bouton « Ajouter »,
  // Kothor 18/12)
  const remplie = $derived(!!nouvelle && !!(nouvelle.nom ?? "").trim());
  const nAttente = $derived(nombreEnAttente(attente) + (remplie ? 1 : 0));
  // changements pas enregistrés : notés pour l'avertissement de la mise à jour d'omnipotent
  $effect(() => { if (nAttente) return signalerEdition(`le modèle « ${m?.libelle ?? type} » a des changements pas enregistrés`); });
  const encart = $derived(vue?.encart?.lignes ?? []);
  // les anciennes lignes « classement » par axe sans règle ne sont plus montrées : ce sont des tags (bande « Tags »)
  const proprietes = $derived(vue ? vue.liens.filter((p) => !ancienAxe(p)) : []);
  const lignes = $derived(vue ? liste(proprietes, [...ajoutees, ...encart.map((l) => l.cle)], vue.ordre.cles) : []);
  const exclues = $derived(vue ? exclueParFamille(proprietes) : []);
  // ses tags (seulement obligatoires) : posés ici (retirables), hérités d'un parent ou entraînés par un autre tag
  let nomsTags = $state({});  // id → nom, pour les tags ajoutés pas encore enregistrés
  // la liste des tags sert à « + Ajouter un tag » et aux filtres « fiches · tag X »
  const chargerTags = () => api.tags().then((tg) => (tousTags = tg.filter((x) => !x.axe))).catch(() => {});
  chargerTags();
  // par chaînes : un tag, puis ceux qu'il entraîne de proche en proche, collés (Kothor, 16/12)
  // qui entraîne quoi : les chaînes se recalculent avant d'enregistrer (ce qu'un changement entraînera, en pâle)
  let graphe = $state(null);
  const chargerGraphe = () => api.entrainements().then((g) => (graphe = g)).catch(() => {});
  chargerGraphe();
  // un enregistrement ailleurs (aperçu, page, fiche…) : le modèle se recharge sur place ; les changements pas
  // encore enregistrés (attente) sont gardés et s'appliquent au modèle rechargé (Kothor, 18/12)
  const moi = {};
  $effect(() => suivreChangements(moi, () => { charger(); chargerTags(); chargerGraphe(); }));
  const chaines = $derived(m ? chainesTags(m.tags, attente, nomsTags, graphe) : []);
  const lignesTags = $derived(chaines.flat());
  function origineTag(x, attache) {
    if (x.apercu) return `sera entraîné par « ${x.entraine_par} »`;
    if (x.modele) return "🔒";  // Kothor, 18/12 : plus de « tag du modèle » (inutile)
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
  // un nom qui n'est pas dans la liste : le tag sera créé à « Enregistrer », puis posé sur le modèle
  function choisirTag(c) {
    if (!String(c.cle).startsWith("nouveau:")) return reglerTag(c.cle, "obligatoire", c.nomTag ?? c.nom);
    attente = noterNouveauTag(attente, c.nomTag);
    nomsTags = { ...nomsTags, [c.cle]: c.nomTag };
    message = "";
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
  // un tag (Sorte, Forme…) ou l'univers ne va pas dans l'encart (Kothor, 20/12) : seulement des propriétés
  const horsEncart = (p) => !!p?.lien?.startsWith("axe:");
  const peutEntrer = (p) => !!p && !p.nouvelle && !horsEncart(p) && dansEncart(encart, p.lien) < 0 && !couvert(p) && p.regle !== "interdit";
  function deposerDansEncart(e) {
    e.preventDefault();
    const p = glisse, rang = cibleEncart;
    glisse = null; survol = false; survolEncart = false; cibleEncart = -1;
    if (peutEntrer(p)) reglerEncart(entreeEncart(encart, p, rang));
  }
  const rangDe = (p) => (p ? lignes.findIndex((x) => x.lien === p.lien) : -1);
  const nombre = (n) => n.toLocaleString("fr");
  const chemin = $derived(m ? [...(m.ascendance_libelles ?? m.ascendance)].reverse() : []);

  // Changer le nombre d'une propriété : noté en attente, rien n'est envoyé.
  function choisirNombre(p, champ) {
    if (!champ.value) return;
    attente = noterNombre(attente, p, champ.value, !!m.parent);
    delete ouverts[p.lien];
    message = "";
  }

  // Lâcher une ligne sur une autre : elle prend sa place (en attente, comme le reste). Une ligne verrouillée par la
  // famille aussi.
  function ranger(de, vers) {
    const cles = reordonnerListe(lignes, de, vers, vue.ordre.cles);
    if (cles) { attente = noterOrdre(attente, m.ordre, cles); message = ""; }
  }

  // Filtre « fiches · tag X » d'une ligne : ses tags propres (hérités ou déduits : on repart de rien pour resserrer)
  const idsFiltre = (p) => (p.cibles?.propre ? p.cibles.tags.map((t) => t.id) : []);
  // ce à quoi « + modèle » ajoute : le filtre posé ici, ou, s'il n'y en a pas, les modèles montrés (ceux des fiches
  // liées) : un 2e modèle s'ajoute au premier au lieu de le remplacer (Kothor, 21/12)
  const idsBase = (p) => (p.cibles?.propre || p.cibles?.tags?.length ? idsFiltre(p)
    : (p.vers ?? []).map((v) => tousTags.find((x) => x.modele === v)?.id).filter(Boolean));
  function reglerCibles(p, ids) { attente = noterCibles(attente, p, ids); message = ""; }
  function chercherTagFiltre(deja) {
    return (texte) => {
      const q = texte.toLocaleLowerCase("fr");
      // comme Notion, une propriété « fiches » vise des modèles (Kothor, 18/12) : seuls les tags de modèle sont
      // proposés ; le nom exact d'abord, puis ceux qui commencent ainsi
      const rang = (x) => { const l = x.libelle.toLocaleLowerCase("fr"); return l === q ? 0 : l.startsWith(q) ? 1 : 2; };
      return tousTags.filter((x) => x.modele && !deja.includes(x.id) && x.libelle.toLocaleLowerCase("fr").includes(q))
        .sort((a, b) => rang(a) - rang(b) || a.libelle.localeCompare(b.libelle, "fr"))
        .slice(0, 12).map((x) => ({ cle: x.id, nom: x.libelle, quoi: "" }));
    };
  }

  // × : une propriété déclarée ici (un champ) ou un lien déclaré ici, ou une ajoutée pas encore enregistrée
  function retirable(p) {
    if (p.verrouillee || p.speciale_imposee || p.calcule && p.nature !== "calcul") return false;
    if (p.nouvelle) return true;
    if (p.nature === "calcul") return !!p.declaree;  // un calcul déclaré ici (Kothor, 21/12)
    if (p.nature === "champ") return !!p.declaree;
    return p.nature === "lien" && couleur(p, !!m.parent).classe === "propre"
      && (p.propre_enregistree != null || p.maximum_propre_enregistre != null || !!p.cibles_enregistrees?.propre);
  }
  // un retrait impossible est refusé dès le clic, dans la barre d'Enregistrer (Kothor, 20/12), pas après l'envoi
  let refusClic = $state("");
  $effect(() => { attente; refusClic = ""; });
  const fichesQui = (n, verbe) => `${nombre(n)} fiche${n > 1 ? "s " + verbe[1] : " " + verbe[0]}`;
  function retirerValeur(p) {
    if (p.ou_valeur_fiches > 0) {
      refusClic = `${fichesQui(p.ou_valeur_fiches, ["a", "ont"])} une valeur pour « ${p.libelle} » : la retirer d'abord `
        + (p.ou_valeur_fiches > 1 ? "de ces fiches" : "de cette fiche");
      return;
    }
    attente = noterValeur(attente, p, null);
  }
  // une propriété choix (Kothor, 21/12) : × d'une option refusé dès le clic si des fiches l'ont choisie
  function retirerOption(p, o) {
    const n = p.options_fiches?.[o] ?? 0;
    if (n > 0) {
      refusClic = `${fichesQui(n, ["a", "ont"])} choisi « ${o} » : le retirer d'abord ${n > 1 ? "de ces fiches" : "de cette fiche"}`;
      return;
    }
    attente = noterChoix(attente, p, { options: (p.options ?? []).filter((x) => x !== o) });
  }
  function ajouterOption(p, nom, fini = false) {
    const refus = refusOption(p, nom);
    if (refus) { refusClic = refus; return; }
    attente = noterChoix(attente, p, { options: [...(p.options ?? []), nom.trim().split(/\s+/).join(" ")] });
    ajoutOption = "";
    if (fini) editeCibles = null;
  }
  function ajouterOptionNouvelle(nom) {
    const refus = refusOption(nouvelle, nom);
    if (refus) { erreur = refus; return; }
    nouvelle = { ...nouvelle, options: [...nouvelle.options, nom.trim().split(/\s+/).join(" ")] };
    ajoutOption = ""; erreur = "";
  }
  function retirer(p) {
    if (p.sert_a?.length) {  // un calcul la lit (Naissance, pour Lieu de naissance) : Kothor, 20/12
      refusClic = `« ${p.libelle} » sert au calcul de ${p.sert_a.map((x) => `« ${x} »`).join(", ")} : on ne peut pas la retirer`;
      return;
    }
    if (p.nature === "calcul") {  // un calcul ne garde rien sur les fiches : il se retire toujours
      attente = noterRetrait(attente, p);
      message = "";
      return;
    }
    if (!p.nouvelle && p.fiches > 0) {
      refusClic = `${fichesQui(p.fiches, ["l'a", "l'ont"])} : la retirer d'abord des fiches`;
      return;
    }
    attente = p.nature === "lien" && !p.nouvelle ? noterRetraitLien(attente, p) : noterRetrait(attente, p);
    message = "";
  }

  function reglerEncart(lignes) {
    attente = noterEncart(attente, m.encart, lignes);
    message = "";
  }

  // « Enregistrer » : tout d'un bloc ; le modèle revient recalculé (fiches en défaut comprises).
  async function enregistrer() {
    if (!nAttente || envoi || refusNouvelle || refusLigne) return;
    if (remplie && !creerPropriete()) return;
    envoi = true; erreur = ""; message = "";
    try {
      m = await api.enregistrerModele(type, corpsEnregistrement(attente));
      attente = attenteVide();
      ajoutees = [];
      ouverts = {}; deplie = null; editeCibles = null; calculOuvert = null; reglageCalcul = null;
      message = "Modèle enregistré.";
      annoncerChangement(moi);
    } catch (e) { erreur = e.message; }
    envoi = false;
  }

  function annuler() {
    attente = attenteVide();
    ajoutees = []; renomme = -1; deplie = null; erreur = ""; message = ""; nomsTags = {}; nouvelle = null; editeCibles = null;
    calculOuvert = null; reglageCalcul = null;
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

  // « + Ajouter une propriété » : nom, type, nombre (et le modèle visé) ; déclarée ici à « Enregistrer ». Chaque
  // modèle a ses propres propriétés : un nom pris ailleurs n'est jamais repris (Kothor, 20/12).
  function nouvelleVide() { return { nom: "", type: "texte", nombre: "1", tags: [], revers: "", options: [],
    calcul: { recette: "compter", entrees: [""], suite: "", tags: [] } }; }
  function changerType(type) {
    nouvelle = { ...nouvelle, type, nombre: type === "fiches" ? "0+" : estFiches(type) ? "0-1" : type === "booléen" || type === "calcul" ? null : "1" };
  }
  // nom déjà pris : dit dès la frappe, « Enregistrer » grisé (Kothor, 18/12)
  const refusNom = $derived(nouvelle && vue ? nomPris(attente, vue.liens, nouvelle.nom) : "");
  // nom sur l'autre fiche déjà pris en face (ou sans tag) : demandé au serveur pendant la frappe, sans rien écrire
  let refusRevers = $state("");
  $effect(() => {
    const n = nouvelle;
    const corps = n && estFiches(n.type) && (n.revers ?? "").trim()
      ? { nom: n.nom ?? "", tags: [...n.tags], revers: n.revers } : null;
    if (!corps) { refusRevers = ""; return; }
    let fini = false;
    const t = setTimeout(async () => {
      try { const r = await api.refusRevers(type, corps); if (!fini) refusRevers = r.refus ?? ""; } catch { /* rien */ }
    }, 250);
    return () => { fini = true; clearTimeout(t); };
  });
  // le nom sur l'autre fiche d'une ligne déclarée ici, changé dans la colonne Origine (Kothor, 18/12) : refus
  // demandés au serveur pendant la frappe (nom pris en face, fiches liées dans les deux sens…), rien d'écrit
  let refusLignes = $state({});
  $effect(() => {
    const changes = { ...(attente.revers ?? {}) }, noms = { ...(attente.noms ?? {}) };
    if (!Object.keys(changes).length && !Object.keys(noms).length) { refusLignes = {}; return; }
    let fini = false;
    const t = setTimeout(async () => {
      const r = {};
      for (const cle of Object.keys(changes)) {
        try { const x = await api.refusRevers(type, { cle, revers: changes[cle] }); if (x.refus) r[cle] = x.refus; } catch { /* rien */ }
      }
      for (const cle of Object.keys(noms)) {  // propriété renommée : le nom refusé se dit sous la ligne
        try { const x = await api.refusRevers(type, { cle, nom: noms[cle], renommer: true }); if (x.refus) r[cle] = x.refus; } catch { /* rien */ }
      }
      if (!fini) refusLignes = r;
    }, 250);
    return () => { fini = true; clearTimeout(t); };
  });
  const refusLigne = $derived(Object.values(refusLignes)[0] ?? "");
  const refusNouvelle = $derived(refusNom || refusRevers);
  // ce qui empêche d'enregistrer, dit dans la barre du bas (un refus au clic d'abord)
  const refusBarre = $derived(refusClic || (remplie && refusNouvelle) || refusLigne);
  // la propriété du formulaire passe dans l'attente (une ligne « à enregistrer ») ; false : refusée (erreur dite)
  function creerPropriete() {
    if (refusNouvelle) { erreur = refusNouvelle; return false; }
    const nom = (nouvelle.nom ?? "").trim();
    const r = noterNouvelle(attente, vue.liens, nom, nouvelle.type, nouvelle.nombre, nouvelle.tags, nouvelle.revers,
                            nouvelle.options, nouvelle.calcul);
    if (r.erreur) { erreur = r.erreur; return false; }
    attente = r.attente;
    nouvelle = null; erreur = ""; message = "";
    return true;
  }
  // « + Ajouter une propriété » avec une propriété déjà commencée : elle rejoint la liste, et une autre s'ouvre
  function ajouterUneAutre() {
    if (remplie && !creerPropriete()) return;
    nouvelle = nouvelleVide();
  }

  // une propriété spéciale n'est montrée comme telle que là où une famille l'impose (verrouillée, Kothor 20/12)
  const origine = (p) => (p.speciale && (p.verrouillee || p.speciale_imposee) && p.nature !== "speciale" ? `spéciale « ${p.speciale.libelle} » · ` : "")
    + origineListe(p, m, nomType, reversModifiable(p, !!m.parent));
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

{#snippet ajoutPropriete()}
  <!-- « + Ajouter une propriété » : une ligne à remplir s'ouvre en tête du tableau (Kothor, 18/12) -->
  <div class="ajout-propriete">
    <button onclick={ajouterUneAutre} disabled={remplie && !!refusNouvelle}>+ Ajouter une propriété</button>
  </div>
{/snippet}

<!-- toutes les erreurs de la page vont dans la barre d'Enregistrer, en bas (Kothor, 20/12) ; ici, seulement un modèle
     qui ne se charge pas (pas de barre) -->
{#if erreur && !m}<p class="erreur">{erreur}</p>{/if}
{#if m}
  <!-- les modèles parents : un clic ouvre l'aperçu à droite -->
  {@const codes = [...m.ascendance].reverse()}
  <p class="chemin discret">{#each chemin as c, i}{i ? " › " : ""}{#if i < chemin.length - 1}<a href={"#/modele/" + encodeURIComponent(codes[i])}>{c}</a>{:else}{c}{/if}{/each}</p>
  <div class="titre-bascule">
    <h2 class="titre-modele">{m.libelle ?? m.type}</h2>
    {#if m.tag_du_modele}<button class="bascule" onclick={() => basculerVers("tag", m.tag_du_modele, apercu)}
      title="Ouvrir le tag du même nom (posé d'office sur ce modèle, ses sous-modèles et leurs fiches)">Passer au tag correspondant</button>{/if}
  </div>
  <p class="discret">
    <a href={"#/type/" + encodeURIComponent(m.type)}>{nombre(m.fiches)} fiche{m.fiches > 1 ? "s" : ""}</a>
    {#if m.parent} · ce qui est en orange vient de « {nomType(m.parent)} » : ici, on peut seulement le durcir{m.sous_types.length ? " (et cela vaut pour ses sous-modèles)" : ""}.{/if}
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
    <p class="discret encart-univers"><b>Univers</b> : toujours en tête de l'encart des fiches (à part, pas une propriété).</p>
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

    <p class="discret aide-encart">Glisser une ligne pour la déplacer ; cliquer sur son nom pour le changer. On peut aussi y glisser une ligne des propriétés, ou l'en sortir en la glissant vers la liste.</p>
  </aside>

  <div class="blocs-modele">
  <!-- les tags du modèle : à part des propriétés (Kothor, 16/12 : aucun doute visuel possible) -->
  <section class="tags-modele">
    <h3>Tags <span class="discret">Toutes les fiches du modèle et de ses sous-modèles les ont d'office.</span></h3>
    <div class="ajout-tag">
      <Recherche placeholder="+ Ajouter ou créer un tag…" source={chercherTag} onchoisir={choisirTag} onvalider={validerTag} />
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
  <p class="discret aide-glisser">Glisser une ligne pour changer l'ordre (c'est celui de la fiche). Pour la mettre dans l'encart : la glisser dedans, ou cocher « Encart ».</p>
  <section class="bloc-regle proprietes-modele" class:survol={survol}
           ondragover={(e) => { if (glisseEncart >= 0) { e.preventDefault(); survol = true; } }}
           ondragleave={(e) => { if (!e.currentTarget.contains(e.relatedTarget)) survol = false; }}
           ondrop={(e) => { e.preventDefault(); const de = glisseEncart; glisse = null; survol = false; glisseEncart = -1; cibleEncart = -1;
             if (de >= 0) reglerEncart(sortieEncart(encart, de)); /* une ligne de l'encart lâchée ici : elle en sort */ }}
           role="list">
    <!-- le haut du bloc suit quand on fait défiler (Kothor, 18/12) : titre, « + Ajouter une propriété », colonnes -->
    <div class="tete-proprietes">
    <h3>Propriétés <span class="discret">Ce que chaque fiche du modèle a. Une fiche peut en ajouter pour elle seule.</span></h3>
    {@render ajoutPropriete()}
    {#if lignes.length || nouvelle}
      <div class="ligne-propriete liste entete discret"><span>Propriété</span><span>Type</span><span title="Combien de fois chaque fiche l'a">Nombre</span><span>{m.parent ? "Origine" : ""}</span><span class="nombre">Fiches</span><span class="case-encart" title="Cocher pour mettre la propriété dans l'encart des fiches">Encart</span><span></span><span></span></div>
    {/if}
    </div>
    {#if !lignes.length && !nouvelle}<p class="discret vide">Aucune propriété.</p>{/if}
    {#if nouvelle}
      <!-- la propriété en cours d'ajout : une ligne en grisé en tête du tableau, qu'on remplit sur place ; écrite à
           « Enregistrer » avec le reste (Kothor, 18/12) -->
      {@const doubleOk = estFiches(nouvelle.type)}
      <div class="ligne-propriete liste brouillon-propriete" title="Pas encore enregistrée : écrite à « Enregistrer », avec les autres changements">
        <span class="nom"><span class="poignee">⠿</span>
          <!-- svelte-ignore a11y_autofocus -->
          <input class="nom-nouvelle" bind:value={nouvelle.nom} autofocus placeholder="Nom de la propriété"
                 aria-label="Nom de la nouvelle propriété"
                 onkeydown={(e) => { if (e.key === "Escape") { nouvelle = null; erreur = ""; } }} /></span>
        <span class="type-ligne">
          <span class="type-fiches">
            <select value={nouvelle.type} aria-label="Type de la nouvelle propriété" onchange={(e) => changerType(e.currentTarget.value)}>
              {#each Object.entries(TYPES_MODELE) as [v, t] (v)}<option value={v}>{t}</option>{/each}
              <option value="fiches">fiches</option>
              {#each OU_VALEURS as v (v)}<option value={"fiches ou " + v}>fiches ou {TYPES_VALEUR[v]}</option>{/each}
              <option value="calcul">calcul</option>
            </select>
            {#if estFiches(nouvelle.type)}
              {#each nouvelle.tags as id (id)}<span class="tag-filtre">{nomsDeTags[id] ?? id}<button type="button" class="x"
                title="Retirer ce modèle" onclick={() => (nouvelle.tags = nouvelle.tags.filter((x) => x !== id))}>×</button></span>{/each}
              <span class="choix-tag"><Recherche placeholder="+ modèle…" source={chercherTagFiltre(nouvelle.tags)} onchoisir={(c) => (nouvelle.tags = [...nouvelle.tags, c.cle])} /></span>
            {:else if nouvelle.type === "choix"}
              <!-- ses options, en pastilles ; Entrée dans « + option » en ajoute une -->
              {#each nouvelle.options as o (o)}<span class="tag-filtre option-choix">{o}<button type="button" class="x"
                title="Retirer cette option" onclick={() => (nouvelle.options = nouvelle.options.filter((x) => x !== o))}>×</button></span>{/each}
              <input class="ajout-option" bind:value={ajoutOption} placeholder="+ option" aria-label="Nouvelle option"
                     onkeydown={(e) => { if (e.key === "Enter") { e.preventDefault(); ajouterOptionNouvelle(ajoutOption); } }} />
            {/if}
          </span>
        </span>
        <span class="nombre-choix">
          {#if nouvelle.type === "calcul"}<span class="discret">calculée</span>
          {:else if nouvelle.type !== "booléen"}
            <select bind:value={nouvelle.nombre} aria-label="Nombre de la nouvelle propriété">
              {#each estFiches(nouvelle.type) || nouvelle.type === "choix" ? Object.keys(NOMBRES) : ["0-1", "1"] as v (v)}<option value={v}>{NOMBRES[v]}</option>{/each}
            </select>
          {:else}<span class="discret">—</span>{/if}
        </span>
        <span class="origine">
          {#if doubleOk}
            <!-- lien double (comme Notion) : son nom sur l'autre fiche ; vide, lien simple -->
            <input class="revers-nouvelle" bind:value={nouvelle.revers} placeholder="Nom sur l'autre fiche (facultatif)"
                   aria-label="Nom sur l'autre fiche"
                   title="Facultatif : la propriété apparaît aussi sur les fiches d'en face, sous ce nom (lien double). Le même nom des deux côtés (Alliés) : un seul lien, symétrique. Vide : lien simple ; elles le voient quand même dans « Pointent ici »." />
            <span class="sorte-lien">{sorteLien(nouvelle.nom, nouvelle.revers)}</span>
          {:else}à enregistrer{/if}
        </span>
        <span class="nombre">0</span><span class="case-encart"></span>
        <span class="x-ligne"><button class="lien retirer-propriete" title="Ne pas ajouter cette propriété"
          onclick={() => { nouvelle = null; erreur = ""; }}>×</button></span><span></span>
      </div>
      {#if nouvelle.type === "calcul"}
        <!-- une propriété calculée : sa recette et ce qu'elle lit, sous la ligne (Kothor, 21/12) -->
        <CalculReglage {type} liens={vue.liens} bind:reglage={nouvelle.calcul} {tousTags} {nomsDeTags} />
      {/if}
    {/if}
    {#each lignes as p, i (p.lien)}
      {@const c = couleur(p, !!m.parent)}
      {@const t = typeLigne(p, (id) => nomsDeTags[id] ?? id)}
      {@const choix = choixNombre(p)}
      <div class={"ligne-propriete liste " + c.classe} class:glissee={glisse?.lien === p.lien}
           class:en-attente={p.enAttente} class:verrouillee={!!p.verrouillee}
           draggable={!envoi && dansChamp !== p.lien && p.nature !== "speciale"} role="listitem"
           title={p.verrouillee ? `Règle fondamentale de la famille ${p.verrouillee} : son nombre ne change pas (elle change de place ou va dans l'encart)`
             : "Glisser sur une autre ligne pour changer l'ordre, ou dans l'encart"}
           class:cible-avant={cibleLigne === p.lien && rangDe(glisse) > i}
           class:cible-apres={cibleLigne === p.lien && rangDe(glisse) < i && rangDe(glisse) >= 0}
           ondragstart={(e) => { glisse = p; e.dataTransfer.effectAllowed = "move"; }}
           ondragend={() => { glisse = null; survol = false; cibleLigne = null; }}
           ondragover={(e) => { if (glisse && glisse.lien !== p.lien) { e.preventDefault(); e.stopPropagation(); cibleLigne = p.lien; } }}
           ondragleave={() => { if (cibleLigne === p.lien) cibleLigne = null; }}
           ondrop={(e) => { if (!glisse) return;
             e.preventDefault(); e.stopPropagation(); const de = rangDe(glisse);
             glisse = null; survol = false; cibleLigne = null; ranger(de, i); }}>
        <span class="nom">{#if p.verrouillee || p.speciale_imposee}<span class="cadenas" title={`Règle fondamentale de la famille ${p.verrouillee ?? p.speciale_imposee}`}>🔒</span>{:else}<span class="poignee">⠿</span>{/if}{#if renommeProp === p.lien}<input class="renommer-propriete" value={p.libelle} autofocus
            aria-label={`Nouveau nom de ${p.libelle}`}
            oninput={(e) => { attente = noterNom(attente, p, e.currentTarget.value); message = ""; }}
            onkeydown={(e) => { if (e.key === "Enter" || e.key === "Escape") { if (e.key === "Escape") attente = noterNom(attente, p, p.nom_enregistre); renommeProp = null; } }}
            onblur={() => (renommeProp = null)} />{:else if renommable(p, !!m.parent)}<span class="nom-propriete renommable">{p.libelle}</span><button class="crayon" disabled={envoi}
            title="Renommer" aria-label={`Renommer ${p.libelle}`} onclick={() => (renommeProp = p.lien)}>✎</button>{:else}<span class="nom-propriete">{p.libelle}</span>{/if}{#if p.precision}&nbsp;<span class="discret">({p.precision})</span>{/if}</span>
        <span class="type-ligne">
          {#if p.nature === "lien" && !p.verrouillee && !p.speciale_imposee && !p.nouvelle && !p.calcul}
            <!-- « fiches », puis les tags qu'elles doivent avoir, en pastilles, et « + tag » (Kothor, 18/12 : plus
                 intuitif qu'un clic sur le type) ; retirer le dernier tag posé ici reprend celui du parent -->
            <span class="type-fiches">
              <span class="mot-type">{t.mot}</span>
              {#each (p.cibles?.tags ?? []) as x (x.id)}
                <span class="tag-filtre" class:herite={!p.cibles?.propre}
                      title={p.cibles?.propre ? "Seules les fiches de ce modèle (ou d'un autre de la ligne), sous-modèles compris" : `Hérité de ${p.cibles?.de ?? "parent"} : ici, on peut seulement resserrer (choisir un sous-modèle)`}><a class="lien-tag" href={x.modele ? "#/modele/" + encodeURIComponent(x.modele) : "#/tag/" + encodeURIComponent(x.id)}>{x.libelle}</a>{#if p.cibles?.propre}<button class="x" disabled={envoi}
                  title="Retirer ce modèle" onclick={() => reglerCibles(p, p.cibles.tags.map((y) => y.id).filter((y) => y !== x.id))}>×</button>{/if}</span>
              {/each}
              {#if !p.cibles?.tags?.length && p.vers?.length}{#each p.vers as v (v)}<span class="tag-filtre herite deduit" title="Aucun modèle choisi : modèle des fiches liées aujourd'hui"><a class="lien-tag" href={"#/modele/" + encodeURIComponent(v)}>{nomType(v)}</a></span>{/each}{/if}
              {#if !p.cibles?.tags?.length && !p.vers?.length}<span class="toutes" title="Aucun modèle : n'importe quelle fiche">toutes</span>{/if}
              <!-- double type : « ou date » (× si posé ici) ; au survol, « + ou … » pour l'ajouter -->
              {#if p.ou_valeur}<span class="mot-type">ou</span><span class="tag-filtre ou-valeur" title="Une valeur tapée peut remplacer une fiche (elle compte dans le nombre)">{TYPES_VALEUR[p.ou_valeur] ?? p.ou_valeur}{#if p.ou_valeur_propre}<button class="x" disabled={envoi}
                  title="N'accepter que des fiches (refusé si des fiches ont une valeur)" onclick={() => retirerValeur(p)}>×</button>{/if}</span>
              {:else if !p.calcule}
                <select class="plus-valeur" disabled={envoi} title="Accepter aussi une valeur tapée à la place d'une fiche"
                        value="" onchange={(e) => { attente = noterValeur(attente, p, e.currentTarget.value); e.currentTarget.value = ""; }}>
                  <option value="">+ ou…</option>{#each OU_VALEURS as v (v)}<option value={v}>ou {TYPES_VALEUR[v]}</option>{/each}
                </select>
              {/if}
              {#if editeCibles === p.lien}
                <span class="choix-tag"><Recherche autofocus placeholder="Modèle…" source={chercherTagFiltre(idsBase(p))}
                  onchoisir={(x) => { reglerCibles(p, [...idsBase(p), x.cle]); editeCibles = null; }} /><button class="x" title="Fermer"
                  onclick={() => (editeCibles = null)}>×</button></span>
              {:else}
                <button class="lien plus-tag" disabled={envoi} title="Seules les fiches de ce modèle (ou de ses sous-modèles) pourront y être mises"
                        onclick={() => (editeCibles = p.lien)}>+ modèle</button>
              {/if}
            </span>
          {:else if p.nature === "champ" && p.valeur === "choix"}
            <!-- une propriété choix (Kothor, 21/12) : ses options en pastilles ; sur le modèle qui la déclare, × pour
                 en retirer une (refusé si des fiches l'ont choisie) et « + option » -->
            {@const ici = p.declaree || p.nouvelle}
            <span class="type-fiches">
              <span class="mot-type" title="Type de la propriété">choix</span>
              {#each (p.options ?? []) as o (o)}<span class="tag-filtre option-choix"
                  title={`${nombre(p.options_fiches?.[o] ?? 0)} fiche(s) l'ont choisie`}>{o}{#if ici}<button class="x" disabled={envoi}
                  title="Retirer cette option" onclick={() => retirerOption(p, o)}>×</button>{/if}</span>{/each}
              {#if ici}
                {#if editeCibles === p.lien}
                  <!-- svelte-ignore a11y_autofocus -->
                  <input class="ajout-option" bind:value={ajoutOption} autofocus placeholder="Nouvelle option" aria-label="Nouvelle option"
                         onkeydown={(e) => { if (e.key === "Enter") { e.preventDefault(); ajouterOption(p, ajoutOption); }
                                             else if (e.key === "Escape") { editeCibles = null; ajoutOption = ""; } }}
                         onblur={() => { if (ajoutOption.trim()) ajouterOption(p, ajoutOption, true); else editeCibles = null; }} />
                {:else}
                  <button class="lien plus-tag" disabled={envoi} title="Ajouter une option à la liste"
                          onclick={() => { editeCibles = p.lien; ajoutOption = ""; }}>+ option</button>
                {/if}
              {/if}
            </span>
          {:else if ouFichesPossible(p)}
            <!-- une valeur qui accepte aussi une fiche (Kothor, 20/12) : au survol, « + ou fiches de… » -->
            {@const choisis = attente.fiches?.[p.lien] ?? []}
            <span class="type-fiches">
              <span class="mot-type" title="Type de la propriété">{t.mot}</span>
              {#if choisis.length}<span class="mot-type">ou fiches de</span>{/if}
              {#each choisis as id (id)}<span class="tag-filtre">{nomsDeTags[id] ?? id}<button class="x" disabled={envoi}
                  title="Retirer ce modèle" onclick={() => (attente = noterFiches(attente, p, choisis.filter((y) => y !== id)))}>×</button></span>{/each}
              {#if editeCibles === p.lien}
                <span class="choix-tag"><Recherche autofocus placeholder="Modèle…" source={chercherTagFiltre(choisis)}
                  onchoisir={(x) => { attente = noterFiches(attente, p, [...choisis, x.cle]); editeCibles = null; }} /><button class="x" title="Fermer"
                  onclick={() => (editeCibles = null)}>×</button></span>
              {:else}
                <button class="lien plus-tag" disabled={envoi} title="Accepter aussi une fiche de ce modèle à la place de la valeur"
                        onclick={() => (editeCibles = p.lien)}>{choisis.length ? "+ modèle" : "+ ou fiches de…"}</button>
              {/if}
            </span>
          {:else}
            <!-- même forme partout (Kothor, 20-21/12) : un mot gris, puis des pastilles neutres sans × ; un calcul ne
                 montre que ce qu'il lit sur la fiche, sa formule exacte au clic sur « calcul de » -->
            <span class="type-fiches">
              {#if p.nature === "calcul" && p.reglage}<button class="lien mot-type" disabled={envoi}
                title="Changer ce que la propriété calcule" onclick={() => ouvrirCalcul(p)}>{t.mot}</button>
              {:else if t.formule}<button class="lien mot-type" title="Voir la formule exacte"
                onclick={() => (formuleOuverte = formuleOuverte === p.lien ? null : p.lien)}>{t.mot}</button>
              {:else}<span class="mot-type" title="Type de la propriété">{t.mot}</span>{/if}
              {#each t.pastilles as x, i (i)}<span class="tag-filtre sans-x">{#if t.modeles?.[i]}<a class="lien-tag" href={"#/modele/" + encodeURIComponent(t.modeles[i])}>{x}</a>{:else}{x}{/if}</span>{/each}
              {#if t.ou}<span class="mot-type">ou</span><span class="tag-filtre sans-x">{t.ou}</span>{/if}
              {#if t.formule && formuleOuverte === p.lien}<span class="formule">= {t.formule}</span>{/if}
            </span>
          {/if}
        </span>
        <span class="nombre-choix" role="presentation" onpointerenter={() => (dansChamp = p.lien)} onpointerleave={() => (dansChamp = null)}>
          {#if choix.length}
            {@const actuel = nombreDe(p)}
            <select value={actuel} disabled={envoi || !!p.verrouillee} aria-label={`Nombre, pour ${p.libelle}`}
                    title={p.verrouillee ? `Règle fondamentale de la famille ${p.verrouillee}` : "Combien de fois chaque fiche l'a (un sous-modèle peut seulement durcir)"}
                    onchange={(e) => choisirNombre(p, e.currentTarget)}>
              {#if actuel === ""}<option value="" disabled>— interdite</option>{/if}
              {#each choix as v (v)}<option value={v} disabled={!!nombreImpossible(p, v)}>{NOMBRES[v]}{nombreImpossible(p, v) ? ` (${nombreImpossible(p, v)})` : ""}</option>{/each}
            </select>
          {:else if p.calcule}<span class="discret calculee" title="Elle se calcule toute seule : rien à saisir">calculée</span>
          {:else}<span class="discret" title="Une case vide veut dire « non » : jamais en défaut">—</span>{/if}
        </span>
        <span class="origine">{origine(p)}{#if reversModifiable(p, !!m.parent)}
            <input class="revers-ligne" class:vide={!(p.revers_attente ?? p.revers_enregistre)} disabled={envoi} value={p.revers_attente ?? p.revers_enregistre ?? ""}
                   placeholder="nom sur l'autre fiche (vide : lien simple)" aria-label={`Nom sur l'autre fiche, pour ${p.libelle}`}
                   title="Son nom sur les fiches d'en face : un autre nom, lien double ; le même, lien symétrique ; vide, lien simple"
                   oninput={(e) => { attente = noterRevers(attente, p, e.currentTarget.value); message = ""; }} />
            {#if p.revers_attente !== undefined}<span class="sorte-lien">{sorteLien(p.libelle, p.revers_attente)}</span>{/if}
{/if}</span>
        <span class="nombre">{nombre(p.fiches)}</span>
        <span class="case-encart">
          <input type="checkbox" checked={dansEncart(encart, p.lien) >= 0 || couvert(p)}
                 disabled={envoi || couvert(p) || !!p.nouvelle || p.nature === "speciale" || horsEncart(p) || (p.regle === "interdit" && dansEncart(encart, p.lien) < 0)}
                 title={horsEncart(p) ? "Un tag est sur la ligne « Tags » de la fiche, pas dans l'encart" : couvert(p) ? `Déjà montré par la ligne « ${couvreur(p)} » de l'encart` : p.nouvelle ? "À enregistrer d'abord" : dansEncart(encart, p.lien) >= 0 ? "Dans l'encart : décocher pour la mettre dans le corps de la page" : "Mettre dans l'encart"}
                 onchange={() => reglerEncart(basculerEncart(encart, p))} />
        </span>
        <span class="x-ligne">
          {#if retirable(p)}
            <!-- × seulement pour une propriété qu'aucune fiche n'utilise (Kothor, 18/12) -->
            <button class="lien retirer-propriete" disabled={envoi}
                    onclick={() => retirer(p)}
                    title={!p.nouvelle && p.fiches > 0 ? `${nombre(p.fiches)} fiche${p.fiches > 1 ? "s l'ont" : " l'a"} : la retirer d'abord des fiches`
                      : p.nature === "lien" ? "Ne plus déclarer ce lien sur ce modèle (les liens des fiches restent)" : "Retirer cette propriété du modèle"}>×</button>
          {/if}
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
      {#if calculOuvert === p.lien && reglageCalcul}
        <!-- un calcul enregistré qu'on change : le même réglage qu'à sa création, rempli (Kothor, 21/12) -->
        <CalculReglage {type} liens={vue.liens} bind:reglage={reglageCalcul} {tousTags} {nomsDeTags} />
      {/if}
    {/each}
    {#if exclues.length}
      <p class="discret exclues">🔒 Pas prévu par la famille {exclues[0].verrouillee} : {exclues.map((p) => p.libelle).join(", ")}.</p>
    {/if}
    <p class="discret legende-couleurs">Vert : déclarée ici · orange : héritée. Un lien double est déclaré des deux côtés : l'Origine donne son nom de l'autre côté.</p>
  </section>

  </div>
  </div>

  <!-- toujours visible en bas de l'écran : rien n'est écrit avant « Enregistrer » (comme pour les fiches) -->
  <div class="barre-edition barre-modele" class:a-enregistrer={nAttente > 0}>
    <span class="discret" class:erreur={!!refusBarre || !!erreur}>{#if envoi}Enregistrement…{:else if refusBarre}⚠ {refusBarre}{:else if erreur}{nAttente ? "Pas enregistré : " : ""}{erreur}{:else if nAttente}À enregistrer : {[...resumeAttente(attente), ...(remplie ? [`la propriété « ${nouvelle.nom.trim()} »`] : [])].join(", ")}{:else if message}{message}{:else}Aucun changement pour l'instant{/if}</span>
    <button class="principal" disabled={!nAttente || envoi || (remplie && !!refusNouvelle) || !!refusLigne} title={refusLigne || (remplie && refusNouvelle ? refusNouvelle : "")} onclick={enregistrer}>Enregistrer</button>
    <!-- Annuler oublie aussi les lignes ajoutées qui n'apprennent rien (Enregistrer reste grisé : rien à envoyer) -->
    <button disabled={(!nAttente && !ajoutees.length) || envoi} onclick={annuler}>Annuler</button>
  </div>
{/if}
