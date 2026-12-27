<script>
  import { marked } from "marked";
  import { api } from "./api.js";
  import { aller, ficheOuverte } from "./route.svelte.js";
  import { signalerEdition } from "./editions.js";
  import { annoncerChangement, suivreChangements, reprendreFormulaire } from "./changements.js";
  import Recherche from "./Recherche.svelte";
  import Pastille from "./Pastille.svelte";
  import { typesCibles } from "./liens.js";
  import Fichiers from "./Fichiers.svelte";
  import Citer from "./Citer.svelte";
  import SourcesFiche from "./SourcesFiche.svelte";
  import Article from "./Article.svelte";
  import ArticleSaisie from "./ArticleSaisie.svelte";
  import ChaineTags from "./ChaineTags.svelte";
  import SousElements from "./SousElements.svelte";
  import { dateFr, horodatage, differences, nombreFr, nombre } from "./format.js";
  import { calendrier } from "./calendrier.svelte.js";
  import { GREGORIEN, creerCalendrier, convertirSaisie, calendrierActif, formaterSaisie, lireDateSaisie, modeleSaisie } from "./calendriers.js";
  import { choisirUnivers } from "./univers.svelte.js";
  import { noterOuverture } from "./recentes.js";
  import { TYPES_VALEUR, TYPES_MODELE, NOMBRES } from "./modeles.js";
  // types d'une propriété propre à la fiche : ceux d'une valeur, et « fiches » (un lien nommé, Kothor 21/12)
  const TYPES_PROPRIETE_FICHE = { ...TYPES_VALEUR, fiches: "fiches" };
  const LIGNES_DEFILE = 10; // une liste qui défile dans l'encart montre au moins 10 lignes à la fois

  const INVERSE = "~";
  let { id, apercu = false } = $props();  // apercu : montrée dans le panneau de droite (ne touche pas la barre)
  let f = $state(null);
  // naissance, mort, apparition… : affichés à part, par leur date et leur lieu
  let evenements = $derived(f ? Object.entries(f.relations).filter(([, g]) => g.role)
    .sort(([, a], [, b]) => (a.role === "debut" ? 0 : 1) - (b.role === "debut" ? 0 : 1)) : []);
  // ce que l'encart montre déjà n'est pas répété dans la page (sauf en édition)
  let cache = $derived.by(() => {
    const c = { lien: new Set(), inverse: new Set(), axe: new Set(), champ: new Set(), sorte: new Set() };
    if (f && !edition) for (const e of f.encart ?? []) for (const [k, v] of Object.entries(e.cache ?? {})) c[k]?.add(v);
    return c;
  });
  // listes de la page, sans ce que l'encart montre déjà
  // l'encart montre ses propriétés telles quelles (« Naissance de … ») : les dates restent sous le titre, sauf
  // si la ligne calculée « Date » est dans l'encart
  let datesDansEncart = $derived(cache.sorte.has("periode"));
  let champsPage = $derived(f ? f.champs.filter((c) => !cache.champ.has(c.champ)
    && !(cache.sorte.has("periode") && ["début", "fin"].includes(c.champ))) : []);
  // les tags (classements posés à la main, sauf univers) sont montrés en chaînes dans « Tags », pas répétés ici
  // tags calculés automatiquement (rangés hors des chaînes) : une ligne sous les tags
  let tagsCalcules = $derived(f ? f.classements_detail.filter((c) => c.calcule && c.axe_code !== "univers") : []);
  let classementsPage = $derived(f ? f.classements_detail.filter((c) => !cache.axe.has(c.axe_code)
    && !(cache.sorte.has("univers") && c.axe_code === "univers") && (c.calcule || c.axe_code === "univers")) : []);
  // tags de la fiche, en chaînes comme sur la page d'un modèle (Kothor, 16/12) : posés ici (vert), donnés par le
  // modèle (orange), entraînés (bleus, collés derrière celui qui les entraîne)
  let chainesFiche = $derived.by(() => {
    const res = [];
    for (const x of f?.tags ?? []) if (x.niveau && res.length) res.at(-1).push(x); else res.push([x]);
    return res;
  });
  function origineTagFiche(x, attache) {
    if (!attache) return x.propre ? "posé sur la fiche" : x.herite_de ? `🔒 du modèle ${x.herite_de}` : "";
    const aussi = x.propre ? " · aussi posé sur la fiche" : x.herite_de ? ` · aussi du modèle ${x.herite_de}` : "";
    return `entraîné par « ${x.entraine_par} »${aussi}`;
  }
  // bloc « Propriétés » (Kothor, 18/12 : tout devient propriété) : ce que le modèle déclare, dans son ordre, champs
  // et liens (« fiches · tag X ») mêlés ; un lien que le modèle ne déclare pas est une propriété de la fiche
  let proprietes = $derived(f?.proprietes ?? []);
  // les propriétés choix (Kothor, 21/12) : leurs options, et si une fiche peut en choisir plusieurs
  let defsChoix = $derived(Object.fromEntries([...champsType.filter((c) => c.nature === "choix"),
    ...proprietes.filter((p) => p.nature === "champ" && p.type === "choix")].map((c) => [c.code, c])));
  const optionsDe = (v) => String(v ?? "").split(",").map((x) => x.trim()).filter(Boolean);
  let liensDeclares = $derived(new Set(proprietes.filter((p) => p.nature === "lien").map((p) => p.cle)));
  // (la valeur d'un double type, « fiches ou date », fait partie de la ligne de son lien)
  let champsDeclares = $derived(new Set([...proprietes.filter((p) => p.nature === "champ").map((p) => p.code),
    ...proprietes.filter((p) => p.ou_valeur).map((p) => p.ou_valeur.code)]));
  // (un lien symétrique se lit dans les deux sens : déclaré une fois, il couvre aussi ceux qui arrivent ici)
  const declare = (g, sens) => liensDeclares.has(sens + g.type_relation)
    || (!!sens && proprietes.some((p) => p.nature === "lien" && p.symetrique && p.code === g.type_relation));
  // en lecture : une propriété vide n'est montrée que si elle manque (« à remplir ») ; ce que l'encart montre déjà
  // n'est pas répété
  // une propriété calculée (Kothor, 21/12 : visible même hors de l'encart) n'est montrée que si elle donne quelque chose
  let proprietesPage = $derived(proprietes.filter((p) => p.nature === "calcul" ? !cache.sorte.has(p.code) && p.valeurs.length
    : p.nature === "champ"
    ? !cache.champ.has(p.code) && (p.valeur || p.manque)
    : !(p.sens === "entrant" ? cache.inverse : cache.lien).has(p.code) && (p.objets.length || p.ou_valeur?.valeur || p.manque)));
  // les champs que le modèle ne déclare pas (propriétés de la fiche, anciens champs) : à la suite, en lecture
  let autresChamps = $derived(champsPage.filter((c) => !champsDeclares.has(c.champ)));
  let sortantesPage = $derived(f ? Object.entries(f.relations).filter(([, g]) => !declare(g, "")
    && (edition || (!g.role && !cache.lien.has(g.type_relation)))) : []);
  // (en lecture, les liens qui arrivent ici sont tous dans « Pointent ici » : ici, seulement en mode Modifier, pour
  // pouvoir les retirer)
  let entrantesPage = $derived(f && edition ? Object.entries(f.relations_entrantes)
    .filter(([, g]) => !declare(g, INVERSE) && !f.sous_elements?.types?.includes(g.type_relation)) : []);  // ceux-là : bloc Sous-éléments
  // propriétés obligatoires du modèle que la fiche n'a pas encore : montrées quand même (« à remplir »),
  // dans les champs ou dans les liens et classements, pour voir ce qu'il reste à remplir
  let manquants = $derived(f ? (f.obligatoires ?? []).filter((o) => !o.nombre) : []);
  let champsManquants = $derived(manquants.filter((o) => o.nature === "champ" && !champsDeclares.has(o.code)));
  let liensManquants = $derived(manquants.filter((o) => o.nature !== "champ" && !liensDeclares.has(o.propriete)));
  let obligatoiresChamps = $derived(new Set((f?.obligatoires ?? []).filter((o) => o.nature === "champ").map((o) => o.code)));
  // en mode Modifier : les champs obligatoires d'abord
  // (ceux du bloc Propriétés y sont déjà : ici, seulement un champ du modèle qu'il ne montre pas)
  let champsSaisis = $derived([...champsType.filter((c) => obligatoiresChamps.has(c.code)),
    ...champsType.filter((c) => !obligatoiresChamps.has(c.code))].filter((c) => !champsDeclares.has(c.code)));
  // images jointes : affichées dans l'encart (gérées dans « Images » en mode Modifier)
  let images = $derived(f ? (f.fichiers ?? []).filter((x) => x.image) : []);
  // jeux de données (CSV, TSV, TAB) joints à une source : ouverts en tableau (Tableau.svelte)
  let jeux = $derived(f ? (f.fichiers ?? []).filter((x) => x.tableau) : []);
  let erreur = $state("");
  let message = $state("");
  let edition = $state(false);
  // mode Modifier : noté pour l'avertissement de la mise à jour d'omnipotent (qui recharge tous les onglets)
  $effect(() => { if (edition && f) return signalerEdition(`la fiche « ${f.noms[0]?.texte ?? f.id} » est en cours de modification`); });
  let tout = $state(false);
  let historique = $state(null);

  // formulaire d'édition
  let form = $state({});
  let champsType = $state([]);
  // propriétés propres à la fiche (Kothor, 17/12) : celles enregistrées (moins celles à retirer), puis celles à
  // déclarer à « Enregistrer »
  // celles enregistrées (moins celles à retirer) ; les nouvelles sont des lignes à part (form.aDeclarer), où l'on
  // tape tout de suite nom, type et valeur (Kothor, 17/12 : pas de bouton pour valider le type)
  let proprietesFiche = $derived(edition && f && form.aRetirerProprietes
    ? (f.proprietes_fiche ?? []).filter((p) => !form.aRetirerProprietes.includes(p.code)) : []);
  let avisPropriete = $state("");
  let nNouvelles = 0;
  let axes = $state([]);
  let typesRelation = $state([]);
  let avisLien = $state(""); // message affiché juste sous la zone d'ajout de lien (là où on regarde)
  let avisTag = $state("");  // même chose sous le bloc Tags
  const saisissables = $derived(typesRelation.filter((t) => !t.calcule));
  let confirmerSuppression = $state(false);

  // prévient le reste de l'interface (comptes, corbeille, état de synchronisation ; page ou aperçu de l'autre côté)
  const moi = {};
  const signaler = () => annoncerChangement(moi);
  // la page ou l'aperçu à droite : une fiche peut être en modification des deux côtés à la fois (Kothor, 17/12)
  const cadre = () => document.querySelector(apercu ? ".apercu-corps" : "main");
  async function supprimer() {
    try { await api.supprimer(id); confirmerSuppression = false; message = "Fiche mise à la corbeille."; await charger(); signaler(); }
    catch (e) { erreur = e.message; }
  }
  async function restaurer() {
    try { await api.restaurer(id); message = "Fiche restaurée, avec tous ses liens."; await charger(); signaler(); }
    catch (e) { erreur = e.message; }
  }

  async function charger() {
    try { f = await api.fiche(id, tout); erreur = ""; historique = null; noterOuverture(f.id); }
    catch (e) { erreur = e.message; f = null; }
    if (!apercu) ficheOuverte.type = f?.type ?? null;  // la barre de gauche déplie l'arbre jusqu'à ce modèle
  }
  $effect(() => () => { if (!apercu) ficheOuverte.type = null; });  // fiche fermée : plus rien de surligné
  $effect(() => { id; edition = false; tout = false; message = ""; confirmerSuppression = false; charger(); });

  // un enregistrement ailleurs (l'aperçu, la page, un autre modèle…) : la fiche se recharge sur place ; en mode
  // Modifier, ce qui n'est pas encore enregistré est gardé, le reste prend les valeurs nouvelles (Kothor, 18/12)
  async function recharger() {
    const avant = f;
    await charger();
    if (!edition || !avant || !f) return;
    const conv = (code, v) => code in form.calendriers
      ? convertirSaisie(v, GREGORIEN, calendrierNomme(form.calendriers[code])) : v;
    reprendreFormulaire(form, avant, f, conv);
    const [c, t] = await Promise.all([api.champs(f.type), api.typesRelation(id)]).catch(() => [champsType, typesRelation]);
    champsType = c;
    typesRelation = t;
    preparerDates([...c, ...(f.proprietes_fiche ?? [])]);  // une date nouvelle dans le modèle
  }
  $effect(() => suivreChangements(moi, recharger));

  // Les liens des notes importées pointent vers les pages Notion : on les ouvre dans omnipotent
  // (l'identifiant Notion suffit pour retrouver la fiche).
  // Les repères « [^R] » d'une citation de passage : son numéro (ordre d'apparition), en exposant cliquable.
  function noteHtml(md) {
    const numeros = new Map((f?.citations ?? []).filter((c) => c.numero).map((c) => [String(c.rang), c.numero]));
    const html = marked.parse(md || "", { breaks: true }).replace(/\[\^(\d+)\]/g, (m, r) => numeros.has(r)
      ? `<sup class="renvoi" data-numero="${numeros.get(r)}" title="Voir la source">${numeros.get(r)}</sup>` : "");
    return html.replace(/href="([^"]*?)([0-9a-f]{32})(\.md|\?[^"]*)?"/g, (m, debut, notion) =>
      /^https?:\/\/(?!app\.notion\.com|www\.notion\.so)/.test(debut) ? m : `href="#/objet/${notion}"`);
  }

  // Une note longue : le début s'affiche, les sections suivantes (« ## À revoir »…) sont repliées.
  const NOTE_LONGUE = 1200;
  function decouperNote(md) {
    const i = md.search(/^#{1,3} /m);
    if (md.length <= NOTE_LONGUE || i <= 0) return { debut: md, suite: "", titres: [] };
    const suite = md.slice(i);
    const titres = [...suite.matchAll(/^#{1,3} +(.+)$/gm)].map((m) => m[1].trim());
    return { debut: md.slice(0, i), suite, titres: [...new Set(titres)] };
  }

  async function commencerEdition() {
    form = {
      nom: f.noms[0]?.texte ?? "", alias: "", etat: f.etat_redaction, statut: f.statut_canonique,
      article: structuredClone($state.snapshot(f.article)),  // introduction et sujets
      champs: Object.fromEntries(f.champs.map((c) => [c.champ, c.valeur])),
      axe: "", terme: "", calendriers: {}, initiaux: {},
      // classements et liens changés : rien n'est écrit avant « Enregistrer » (« Annuler » les oublie)
      aClasser: [], aDeclasser: [], aRetirerAlias: [], aLier: [], aDelier: [], aJoindre: [], aDetacher: [],
      // propriétés propres à la fiche : à déclarer ({cle, nom, type, valeur, calendrier}), à retirer (codes)
      aDeclarer: [], aRetirerProprietes: [],
      // sous-éléments changés (bloc « Sous-éléments ») : créés, rattachés, détachés, déplacés à « Enregistrer »
      sousElements: { creer: [], rattacher: [], detacher: [], deplacer: [] },
      citations: [],  // citations à ajouter, changer, retirer, valeurs à retenir (panneau « Citer », ✎ ✕)
    };
    passage = "";
    avisPropriete = "";
    edition = true;
    avisLien = "";
    avisTag = "";
    const [c, a, t] = await Promise.all([api.champs(f.type), api.axes(), api.typesRelation(id)]);
    champsType = c;
    preparerDates([...c, ...(f.proprietes_fiche ?? [])]);
    axes = a;
    typesRelation = t;  // déjà filtrés par le modèle du type (liens interdits retirés)
  }

  // dates : saisies dans un calendrier choisi dans une liste (par défaut, le calendrier actif), au format
  // AAAA-MM-JJ de ce calendrier ; envoyées au serveur sous la forme « Julien:1917-10-25 » (une date déjà préparée
  // garde son calendrier)
  function preparerDates(champs) {
    for (const ch of champs.filter((x) => x.nature === "date" && !(x.code in form.calendriers))) {
      const nom = calendrierActif();
      form.calendriers[ch.code] = nom;
      form.champs[ch.code] = convertirSaisie(form.champs[ch.code], GREGORIEN, calendrierNomme(nom));
      form.initiaux[ch.code] = form.champs[ch.code];
    }
  }

  // « à remplir » : ouvre le mode Modifier sur cette propriété (case du champ, ou ajout du lien / classement)
  async function remplir(o) {
    if (!edition) await commencerEdition();
    preparer(o);
  }
  function preparer(o) {
    if (o.nature === "champ") {
      setTimeout(() => { const x = cadre()?.querySelector("#" + CSS.escape("champ-" + o.code)); x?.scrollIntoView({ block: "center" }); x?.focus(); });
      return;
    }
    const ligne = cadre()?.querySelector(`[data-propriete="${CSS.escape(o.propriete ?? "")}"] input`);
    if (ligne) { setTimeout(() => { ligne.scrollIntoView({ block: "center" }); ligne.focus(); }); return; }
    if (o.nature === "axe" && o.code !== "univers") {  // un tag : le bloc Tags, en haut
      setTimeout(() => { const x = cadre()?.querySelector(".tags-saisie input"); x?.scrollIntoView({ block: "center" }); x?.focus(); });
      return;
    }
    // l'univers : son bloc ; un lien sans ligne : la nouvelle propriété « fiches » de la fiche, à son nom
    if (o.nature === "axe") {
      setTimeout(() => { const x = cadre()?.querySelector(".univers-saisie input"); x?.scrollIntoView({ block: "center" }); x?.focus(); });
      return;
    }
    ajouterPropriete();
    const x = form.aDeclarer.at(-1);
    x.nom = o.libelle ?? "";
    x.type = "fiches";
  }
  // un lien ou un classement obligatoire déjà mis dans « À ajouter »
  const enCours = (o) => edition && (o.nature === "axe" ? form.aClasser?.some((c) => c.ref.startsWith(o.code + ":"))
    : form.aLier?.some((x) => x.relation === o.propriete));

  async function action(fn, ok) {
    try { await fn(); message = ok; erreur = ""; await charger(); }
    catch (e) { erreur = e.message; message = ""; }
  }

  // calendriers proposés pour saisir une date : le grégorien et ceux qui sont déclarés
  const calendriersSaisie = $derived([GREGORIEN, ...calendrier.liste.filter((x) => !/^gr[ée]gorien$/i.test(x.nom))
    .map((x) => creerCalendrier(x.nom, x.definition))]);
  const calendrierNomme = (nom) => calendriersSaisie.find((x) => x.nom === nom) ?? GREGORIEN;
  function changerCalendrier(code, nom) {
    const avantCal = calendrierNomme(form.calendriers[code]), apresCal = calendrierNomme(nom);
    const inchange = form.champs[code] === form.initiaux[code];
    form.champs[code] = convertirSaisie(form.champs[code], avantCal, apresCal);
    if (inchange) form.initiaux[code] = form.champs[code];  // simple changement d'écriture : rien à enregistrer
    form.calendriers[code] = nom;
  }

  // une date pendant la frappe : chiffres seuls, tirets placés selon le calendrier (formaterSaisie) ; le curseur
  // reste après le même nombre de chiffres
  function saisirDate(e, cal, ecrire) {
    const el = e.target, brut = el.value, pos = el.selectionStart ?? brut.length;
    const v = formaterSaisie(brut, cal);
    ecrire(v);
    if (v === brut) return;
    const avant = brut.slice(0, pos), n = avant.replace(/\D/g, "").length;
    let i = v.startsWith("-") && avant.startsWith("-") ? 1 : 0;
    for (let k = 0; i < v.length && k < n; i++) if (/\d/.test(v[i])) k++;
    if (avant.endsWith("-") && v[i] === "-") i++;
    el.value = v;
    el.setSelectionRange(i, i);
  }

  function enregistrer() {
    // les sources passent toutes par « Citer » : un passage ou une propriété (Kothor, 22/12)
    const d = {};
    if (form.nom !== (f.noms[0]?.texte ?? "")) d.nom = form.nom;
    if (form.alias.trim()) d.alias = [form.alias.trim()];
    if (form.aRetirerAlias.length) d.retirer_alias = form.aRetirerAlias;
    if (form.etat !== f.etat_redaction) d.etat = form.etat;
    if (form.statut !== f.statut_canonique) d.statut = form.statut;
    if (articleChange()) d.article = form.article;
    const avant = Object.fromEntries(f.champs.map((c) => [c.champ, c.valeur]));
    d.champs = {}; d.retirer_champs = [];
    const nouvelles = lireNouvelles();
    if (nouvelles === null) return;  // nom manquant ou déjà pris : avisPropriete le dit
    // une propriété « fiches » (Kothor, 21/12) : juste des liens portant son nom (type de lien trouvé ou créé)
    d.proprietes = nouvelles.filter((x) => x.type !== "fiches").map((x) => ({ nom: x.nom, type: x.type }));
    d.retirer_proprietes = form.aRetirerProprietes;
    for (const [k, v] of Object.entries(form.champs)) {
      if ((v ?? "") === (form.initiaux[k] ?? avant[k] ?? "")) continue;
      const cal = form.calendriers[k];
      const texte = (v ?? "").trim();
      if (texte) d.champs[k] = cal && !/^gr[ée]gorien$/i.test(cal) ? `${cal}:${texte}` : texte;
      else if (avant[k] !== undefined) d.retirer_champs.push(k);
    }
    for (const x of nouvelles) {
      const texte = (x.valeur ?? "").trim();
      if (texte) d.champs[x.nom] = x.type === "date" && !/^gr[ée]gorien$/i.test(x.calendrier) ? `${x.calendrier}:${texte}` : texte;
    }
    d.classer = form.aClasser.map((c) => c.ref);
    d.declasser = form.aDeclasser;
    d.delier = form.aDelier.map((x) => ({ relation: x.relation, cible: x.cible }));
    d.lier = form.aLier.map((x) => ({ relation: x.relation, cible: x.cible.id }));
    for (const x of nouvelles.filter((y) => y.type === "fiches"))
      for (const c of x.fiches) d.lier.push({ relation: "nouveau:" + x.nom, cible: c.id });
    d.joindre = form.aJoindre.map((x) => ({ chemin: x.chemin, nom: x.legende, legende: x.legende }));
    d.detacher = form.aDetacher;
    const se = form.sousElements;
    if (se.creer.length || se.rattacher.length || se.detacher.length || se.deplacer.length)
      d.sous_elements = { creer: se.creer.map((x) => ({ type: x.type, nom: x.nom, mere: x.mere })), rattacher: se.rattacher.map((x) => x.id),
        detacher: se.detacher.map((x) => x.id), deplacer: se.deplacer.map((x) => ({ enfant: x.enfant, nouvelle: x.nouvelle.id })) };
    if (!enAttente.length) { edition = false; return; }  // rien de changé : on referme
    // tout part d'un bloc : si une partie est refusée, rien n'est écrit et le formulaire reste ouvert ; les citations
    // suivent (une passe-t-elle mal : elle reste dans le formulaire, avec celles d'après)
    const fiche = enAttenteFiche.length;
    action(async () => {
      if (fiche) await api.enregistrer(id, d);
      await appliquerCitations();
      edition = false;
      signaler();
    }, "Modifications enregistrées.");
  }

  // Classements, autres noms et liens : ajoutés ou retirés dans le formulaire, écrits par « Enregistrer »
  // seulement, comme le reste (un second clic sur la croix d'un élément barré le garde).
  const basculer = (liste, v) => (liste.includes(v) ? liste.splice(liste.indexOf(v), 1) : liste.push(v));
  const cleLien = (relation, cible) => `${relation}|${cible}`;
  // plus de racines (Kothor, 18/12) : les classements sont des tags, sauf l'univers qui reste à part
  const groupe = (axe) => (axe === "univers" ? axes.find((a) => a.code === axe)?.libelle ?? "Univers" : "Tags");
  function classer(axe, terme) {
    const ref = `${axe}:${terme}`;
    if (f.classements_detail.some((c) => c.ref.replace(" (calculé)", "") === ref)) {
      if (axe === "univers") avisLien = `« ${terme} » est déjà dans « ${groupe(axe)} » : rien d'ajouté.`;
      else avisTag = `La fiche a déjà le tag « ${terme} » : rien d'ajouté.`;
      return;
    }
    avisLien = avisTag = "";
    if (!form.aClasser.some((c) => c.ref === ref)) form.aClasser.push({ ref, axe: groupe(axe), terme });
  }
  // Bloc Tags, en haut du formulaire (Kothor, 21/12) : comme sur la page d'un modèle, la dernière suggestion
  // crée le tag (« + Créer le tag « X » ») quand aucun tag n'a ce nom ; il est créé à l'enregistrement
  // (« nouveau:Nom »). Univers : en bas, avec les autres liens.
  const TOUS_LES_TAGS = "*tags";
  const memeNom = (a, b) => a.localeCompare(b, "fr", { sensitivity: "base" }) === 0;
  const universFiche = $derived(edition && f ? f.classements_detail.filter((c) => c.axe_code === "univers") : []);
  const tagsFiche = $derived(edition && f ? f.classements_detail.filter((c) => c.axe_code !== "univers") : []);
  async function chercherTag(texte) {
    const nom = texte.split(/\s+/).filter(Boolean).join(" ");
    const trouves = await api.chercherTermes(nom, TOUS_LES_TAGS);
    const pris = new Set([...f.classements_detail.map((c) => c.ref.replace(" (calculé)", "")), ...form.aClasser.map((c) => c.ref)]);
    const res = trouves.filter((t) => !pris.has(t.ref)).map((t) => ({ ...t, cle: "terme:" + t.ref, nom: t.terme, quoi: "tag" }));
    const existe = trouves.some((t) => memeNom(t.terme, nom)) || form.aClasser.some((c) => memeNom(c.terme, nom));
    return existe ? res : [...res, { cle: "nouveau:" + nom, nom: `+ Créer le tag « ${nom} »`, quoi: "nouveau", nomTag: nom }];
  }
  function choisirTag(r) {
    if (!r.nomTag) return classer(r.axe_code, r.terme);
    avisTag = "";
    const ref = "nouveau:" + r.nomTag;
    if (!form.aClasser.some((c) => c.ref === ref)) form.aClasser.push({ ref, axe: "Tags", terme: r.nomTag, nouveau: true });
  }
  // Entrée sans suggestion choisie : le tag de ce nom s'il existe, sinon il est créé
  async function validerTag(texte) {
    const r = await chercherTag(texte);
    const exact = r.find((x) => memeNom(x.nomTag ?? x.nom, texte.trim()));
    if (exact) choisirTag(exact);
    else avisTag = `La fiche a déjà le tag « ${texte.trim()} » : rien d'ajouté.`;
    return true;
  }
  // un univers choisi dans son bloc
  const choisir = (r) => r.terme && classer(r.axe_code, r.terme);
  const retirerClassementAjoute = (c) => form.aClasser.splice(form.aClasser.indexOf(c), 1);
  const declasser = (ref) => basculer(form.aDeclasser, ref.replace(" (calculé)", ""));
  const retirerAlias = (t) => basculer(form.aRetirerAlias, t);
  // « sens » : "" pour un lien de cette fiche, INVERSE (« ~ ») pour un lien qui arrive d'une autre fiche : il
  // se retire aussi d'ici (le serveur le retire de la fiche d'où il part)
  const delier = (g, o, sens) => {
    const relation = sens + g.type_relation;
    const i = form.aDelier.findIndex((x) => x.cle === cleLien(relation, o.id));
    if (i >= 0) form.aDelier.splice(i, 1);
    else form.aDelier.push({ cle: cleLien(relation, o.id), relation, cible: o.id, nom: o.nom });
  };
  const lienRetire = (g, o, sens) => edition && form.aDelier?.some((x) => x.cle === cleLien(sens + g.type_relation, o.id));
  // déjà lié par ce type ? Le dit sous la zone d'ajout. (Un code « ~… » = lien pris dans l'autre sens :
  // il est parmi les relations entrantes.)
  function dejaLie(relation, cible) {
    if (!relation) return false;
    const inverse = relation.startsWith("~");
    const code = inverse ? relation.slice(1) : relation;
    const deja = Object.values(inverse ? f.relations_entrantes : f.relations)
      .some((g) => g.type_relation === code && g.objets.some((o) => o.id === cible.id));
    if (deja) avisLien = `« ${cible.nom} » est déjà dans « ${libelleLien(relation)} » : rien d'ajouté.`;
    return deja;
  }
  // « + une fiche… » sur un lien que le modèle ne déclare pas : même type de lien, rien à choisir
  function lierAutre(relation, cible) {
    if (cible.id === id) return;
    if (dejaLie(relation, cible)) { avisPropriete = avisLien; avisLien = ""; return; }
    if (!form.aLier.some((x) => x.cible.id === cible.id && x.relation === relation))
      form.aLier.push({ relation, cible: { id: cible.id, nom: cible.nom }, possibles: [] });
  }
  const libelleLien = (code) => typesRelation.find((x) => x.code === code)?.libelle ?? code;
  // une ligne « fiches » du bloc Propriétés : la clé du lien (« ~code » : il arrive d'une autre fiche)
  const relationDe = (p) => (p.sens === "entrant" ? INVERSE : "") + p.code;
  const sensDe = (p) => (p.sens === "entrant" ? INVERSE : "");
  const ajoutes = (p) => (form.aLier ?? []).filter((x) => x.relation === relationDe(p));
  // « + une fiche » : seulement s'il en manque (« 0 ou 1 », « exactement 1 » : une seule) ; un lien calculé se lit
  // double type (« fiches ou date ») : la valeur tapée compte comme une fiche liée
  const valeurTapee = (p) => (p.ou_valeur ? (form.champs[p.ou_valeur.code] ?? "").trim() : "");
  const nFiches = (p) => p.objets.filter((o) => !lienRetire({ type_relation: p.code }, o, sensDe(p))).length + ajoutes(p).length;
  const peutAjouter = (p) => !p.calcule && (!["0-1", "1"].includes(p.nombre) || nFiches(p) + (valeurTapee(p) ? 1 : 0) < 1);
  const peutTaper = (p) => !!p.ou_valeur && (!["0-1", "1"].includes(p.nombre) || !nFiches(p));
  // les fiches proposées : celles qui ont l'un des tags du filtre ; sans filtre, les types que ce lien relie d'habitude
  const ciblesDe = (p) => (p.tags.length ? "" : typesCibles(saisissables, relationDe(p)));
  const texteAjout = (p) => "+ une fiche" + (p.tags.length ? " de " + p.tags.map((t) => t.libelle).join(", ") : "") + "…";
  function lierPropriete(p, cible) {
    const relation = relationDe(p);
    if (dejaLie(relation, cible)) return;
    avisLien = "";
    if (!form.aLier.some((x) => x.cible.id === cible.id && x.relation === relation)) form.aLier.push({ relation, cible, possibles: [] });
  }
  // en lecture, « à remplir » d'une propriété du bloc (même geste que celui des obligatoires)
  const manque = (p) => ({ nature: p.nature, code: p.code, propriete: p.nature === "champ" ? "champ:" + p.code : p.cle,
    minimum: p.minimum, modele_libelle: p.modele });
  // « + Ajouter une propriété à cette fiche » : une ligne où taper nom, type et valeur, déclarée à « Enregistrer »
  function ajouterPropriete() {
    form.aDeclarer.push({ cle: ++nNouvelles, nom: "", type: "texte", valeur: "", fiches: [], calendrier: calendrierActif() });
    setTimeout(() => [...(cadre()?.querySelectorAll(".propriete-a-declarer") ?? [])].at(-1)?.querySelector("input")?.focus());
  }
  // Les nouvelles lignes, vérifiées avant l'envoi : sans nom ni valeur, ignorée ; nom vide ou déjà pris : refus
  // (null, avec le message).
  function lireNouvelles() {
    const res = [];
    const pareil = (a, b) => a.toLocaleLowerCase("fr") === b.toLocaleLowerCase("fr");
    for (const x of form.aDeclarer) {
      const nom = x.nom.trim();
      if (!nom && !(x.valeur ?? "").trim() && !x.fiches?.length) continue;
      let avis = "";
      if (!nom) avis = "Donner un nom à la nouvelle propriété.";
      else if (x.type === "fiches" && !x.fiches.length) avis = `Choisir au moins une fiche pour « ${nom} ».`;
      else if (champsType.some((c) => pareil(c.code, nom) || pareil(c.libelle ?? "", nom))
        || proprietes.some((p) => pareil(p.libelle ?? "", nom))) avis = `Le modèle a déjà la propriété « ${nom} » : la remplir dans « Propriétés du modèle ».`;
      else if (proprietesFiche.some((p) => pareil(p.code, nom)) || res.some((r) => pareil(r.nom, nom))) avis = `La fiche a déjà la propriété « ${nom} ».`;
      if (avis) {
        avisPropriete = avis;
        setTimeout(() => cadre()?.querySelector(".avis-propriete")?.scrollIntoView({ block: "center", behavior: "smooth" }));
        return null;
      }
      res.push({ ...x, nom });
    }
    avisPropriete = "";
    return res;
  }
  function retirerPropriete(code) {
    form.aRetirerProprietes.push(code);
    delete form.champs[code];
  }

  const retirerLienAjoute = (x) => form.aLier.splice(form.aLier.indexOf(x), 1);
  // ce qui attend « Enregistrer », en clair (barre du bas)
  // citations (mode Modifier) : écrites par « Enregistrer », après le reste de la fiche
  let enAttenteCitations = $derived.by(() => {
    if (!edition || !form.citations) return [];
    const r = [];
    const n = (k, un, plusieurs) => k && r.push(`${k} ${k > 1 ? plusieurs : un}`);
    const de = (s) => form.citations.filter((op) => op.sorte === s).length;
    n(de("citer"), "citation ajoutée", "citations ajoutées");
    n(de("changer"), "citation changée", "citations changées");
    n(de("retirer"), "citation retirée", "citations retirées");
    n(de("retenir"), "valeur retenue", "valeurs retenues");
    n(de("copie"), "copie de source rechargée", "copies de sources rechargées");
    return r;
  });
  let enAttente = $derived([...enAttenteFiche, ...enAttenteCitations]);
  let enAttenteFiche = $derived.by(() => {
    if (!edition || !f || !form.aLier) return [];
    const r = [];
    const n = (k, un, plusieurs) => k && r.push(`${k} ${k > 1 ? plusieurs : un}`);
    const avant = Object.fromEntries(f.champs.map((c) => [c.champ, c.valeur]));
    const champs = Object.entries(form.champs).filter(([k, v]) => (v ?? "") !== (form.initiaux[k] ?? avant[k] ?? "")).length;
    n(form.aDeclarer.filter((x) => x.nom.trim() || (x.valeur ?? "").trim() || x.fiches?.length).length, "propriété ajoutée", "propriétés ajoutées");
    n(form.aRetirerProprietes.length, "propriété retirée", "propriétés retirées");
    if (form.nom !== (f.noms[0]?.texte ?? "")) r.push("nom");
    if (form.etat !== f.etat_redaction) r.push("état");
    if (form.statut !== f.statut_canonique) r.push("statut");
    if (articleChange()) r.push("article");
    n(champs, "champ", "champs");
    n((form.alias.trim() ? 1 : 0) + form.aRetirerAlias.length, "autre nom", "autres noms");
    n(form.aClasser.length + form.aDeclasser.length, "tag", "tags");
    n(form.aLier.length, "lien ajouté", "liens ajoutés");
    n(form.aDelier.length, "lien retiré", "liens retirés");
    n(form.aJoindre.length, "image ajoutée", "images ajoutées");
    n(form.aDetacher.length, "image retirée", "images retirées");
    const se = form.sousElements;
    n(se.creer.length + se.rattacher.length + se.detacher.length + se.deplacer.length, "sous-élément", "sous-éléments");
    return r;
  });

  // citations (maquette du 22/12) : numéros et sources en lecture ; dans le mode Modifier seulement (Kothor, 22/12),
  // « + Citer » sur une propriété ou un passage sélectionné de la note, panneau « Citer » à droite, ✎ ✕, « retenir
  // celle-ci » ; rien n'est écrit avant « Enregistrer »
  let citer = $state(null);  // { cible: { libelle, sur?, passage? }, citation? }
  let passage = $state("");  // le texte sélectionné dans la note (mode Modifier)
  const nomsDe = (p) => [p.libelle, p.code].filter(Boolean).map((x) => x.toLocaleLowerCase());
  const citationsDe = (p) => (f?.citations_proprietes ?? []).filter((c) => nomsDe(p).includes(c.sur.toLocaleLowerCase()));
  const desaccordsDe = (p) => (f?.desaccords ?? []).filter((d) => nomsDe(p).includes(d.sur.toLocaleLowerCase()));
  const surDe = (c) => (c.sur ? `${c.sur}=${c.valeur}` : null);
  const aCiterSur = (p) => (form.citations ?? []).filter((op) => op.sorte === "citer" && op.d.sur
    && nomsDe(p).includes(op.d.sur.split("=")[0].toLocaleLowerCase()));
  function voirSource(e, n) {
    const racine = e.currentTarget.closest(".apercu-corps") ?? document;
    racine.querySelector("#source-" + n)?.scrollIntoView({ behavior: "smooth", block: "center" });
  }
  function clicNote(e) {
    const s = e.target.closest?.("sup.renvoi");
    if (s) voirSource(e, s.dataset.numero);
  }
  function selectionNote(e) {
    const el = e.currentTarget;
    passage = el.value.slice(el.selectionStart, el.selectionEnd).trim();
  }
  const articleChange = () => JSON.stringify(form.article) !== JSON.stringify(f.article);
  const occurrences = (texte, morceau) => texte.split(morceau).length - 1;
  function citerPassage() {
    const a = form.article;
    const n = [a.introduction, ...a.sujets.flatMap((s) => [s.titre, s.texte, s.raisonnement])]
      .reduce((total, texte) => total + occurrences(texte ?? "", passage), 0);
    if (n !== 1) { erreur = n ? "Ce passage est plusieurs fois dans la note : en sélectionner un plus long." : "Passage introuvable dans la note."; return; }
    ouvrirCiter({ libelle: "passage du texte", passage });
  }
  function ouvrirCiter(cible, citation = null) { if (edition) citer = { cible, citation }; }
  // une citation ajoutée, pas encore enregistrée : la changer (Kothor, 22/12)
  function changerBrouillon(op) { if (edition) citer = { cible: op.cibleObj ?? { libelle: op.cible }, citation: null, brouillon: op }; }
  function citationPreparee(op) {
    const avant = citer?.brouillon;
    citer = null;
    if (avant) { form.citations[form.citations.indexOf(avant)] = op; return; }
    // une citation enregistrée dont la source change : retirée, et la nouvelle ajoutée (à l'enregistrement)
    if (op.remplace) {
      form.citations = form.citations.filter((x) => !(x.citation && memeCitation(x.citation, op.remplace)));
      form.citations.push({ sorte: "retirer", citation: op.remplace });
    }
    if (op.sorte === "changer") form.citations = form.citations.filter((x) => !(x.sorte === "changer" && x.citation === op.citation));
    form.citations.push(op);
  }
  const aRetirer = (c) => form.citations?.some((op) => op.sorte === "retirer" && memeCitation(op.citation, c));
  const memeCitation = (a, b) => a.rang === b.rang && surDe(a) === surDe(b);
  function basculerRetrait(c) {
    const i = form.citations.findIndex((op) => op.sorte === "retirer" && memeCitation(op.citation, c));
    if (i >= 0) form.citations.splice(i, 1);
    else form.citations = [...form.citations.filter((op) => !(op.citation && memeCitation(op.citation, c))), { sorte: "retirer", citation: c }];
  }
  const aRetenir = (d, a) => form.citations?.some((op) => op.sorte === "retenir" && op.rang === a.rang && op.sur === `${d.sur}=${d.retenue}`);
  // « retenir celle-ci » : à l'enregistrement ; une autre valeur de la même propriété la remplace, un second clic l'annule
  function basculerRetenue(d, a) {
    const sur = `${d.sur}=${d.retenue}`;
    const deja = aRetenir(d, a);
    form.citations = form.citations.filter((op) => !(op.sorte === "retenir" && op.sur === sur));
    if (!deja) form.citations.push({ sorte: "retenir", rang: a.rang, sur });
  }
  async function appliquerCitations() {
    const ordre = ["retirer", "changer", "citer", "retenir", "copie"];
    for (const op of [...form.citations].sort((a, b) => ordre.indexOf(a.sorte) - ordre.indexOf(b.sorte))) {
      if (op.sorte === "citer") {
        let source = op.d.source;
        if (op.fichier) {  // une source « fichier » : une fiche de source qui porte le fichier (créée par le serveur)
          source = (await api.sourceFichier(op.fichier)).id;
          op.fichier = null;
          op.d.source = source;
        }
        await api.citer(id, { ...op.d, source });
      } else if (op.sorte === "changer") await api.changerCitation(id, op.rang, op.d);
      else if (op.sorte === "retirer") await api.changerCitation(id, op.citation.rang, { sur: surDe(op.citation), retirer: true });
      else if (op.sorte === "retenir") await api.changerCitation(id, op.rang, { sur: op.sur, retenir: true });
      // la copie du texte de la source, chargée dans le panneau « Citer » : gardée sur la source
      if (op.copie) { await api.garderCopie(op.copie); op.copie = null; }
      form.citations.splice(form.citations.indexOf(op), 1);
    }
  }

  async function voirHistorique() { historique = await api.historique(id); }
</script>

<!-- croix de retrait en mode Modifier : barre l'élément ; un second clic (↺) le garde -->
{#snippet aRemplir(o)}
  {#if enCours(o)}<span class="discret">à ajouter (voir « À ajouter »)</span>
  {:else}<button type="button" class="lien remplir" title={"Obligatoire dans le modèle « " + o.modele_libelle + " » : cliquer pour remplir"}
    onclick={() => remplir(o)}>à remplir</button><span class="discret">{" · obligatoire"}{#if o.minimum > 1}{", au moins " + o.minimum}{/if}</span>{/if}
{/snippet}

<!-- sous une date en saisie : la date en clair, ou ce qui ne va pas, ou ce qui manque (maquette 17/12) -->
{#snippet aideDate(valeur, cal, obligatoire)}
  {@const lu = lireDateSaisie(valeur, cal, calendrierNomme(calendrierActif()))}
  {@const manque = [obligatoire && !lu ? "à remplir · obligatoire" : "", !lu && modeleSaisie(cal) === "Année" ? "ce calendrier n'a que des années" : ""].filter(Boolean).join(" · ")}
  {#if lu?.erreur}<div class="aide-date erreur-date">{lu.erreur}</div>
  {:else if lu}<div class="aide-date">{lu.texte}</div>
  {:else if manque}<div class="aide-date manque-date">{manque}</div>{/if}
{/snippet}

<!-- la saisie d'une valeur selon son type (date dans un calendrier, case à cocher, nombre, texte) -->
{#snippet champSaisi(code, nature, obligatoire)}
    {#if nature === "date"}
      <span class="saisie-date">
        <select value={form.calendriers[code]} onchange={(e) => changerCalendrier(code, e.target.value)}
                title={`Calendrier dans lequel la date est écrite (${calendrierNomme(form.calendriers[code]).format})`}>
          {#each calendriersSaisie as cal (cal.nom)}<option>{cal.nom}</option>{/each}
        </select>
        <input id={"champ-" + code} class:a-remplir={obligatoire && !(form.champs[code] ?? "").trim()}
               class:date-impossible={lireDateSaisie(form.champs[code], calendrierNomme(form.calendriers[code]))?.erreur}
               value={form.champs[code] ?? ""} placeholder={modeleSaisie(calendrierNomme(form.calendriers[code]))} inputmode="numeric"
               oninput={(e) => saisirDate(e, calendrierNomme(form.calendriers[code]), (v) => (form.champs[code] = v))} />
      </span>
    {:else if nature === "choix"}
      <!-- une option de la liste du modèle ; plusieurs (« 0 ou plus ») : en pastilles, × pour en retirer une -->
      {@const d = defsChoix[code] ?? { options: [], multiple: false }}
      {@const choisies = optionsDe(form.champs[code])}
      {#if d.multiple}
        <span class="saisie-choix" class:a-remplir={obligatoire && !choisies.length}>
          {#each choisies as o (o)}<span class="tag-filtre option-choix">{o}<button type="button" class="x" title="Retirer cette option"
            onclick={() => (form.champs[code] = choisies.filter((x) => x !== o).join(", "))}>×</button></span>{/each}
          {#if d.options.some((o) => !choisies.includes(o))}
            <select id={"champ-" + code} value="" aria-label="Ajouter une option"
                    onchange={(e) => { const v = e.currentTarget.value; if (v) form.champs[code] = d.options.filter((o) => o === v || choisies.includes(o)).join(", "); e.currentTarget.value = ""; }}>
              <option value="">+ option…</option>
              {#each d.options.filter((o) => !choisies.includes(o)) as o (o)}<option value={o}>{o}</option>{/each}
            </select>
          {/if}
        </span>
      {:else}
        <select id={"champ-" + code} class:a-remplir={obligatoire && !choisies.length} bind:value={form.champs[code]}>
          <option value="">—</option>
          {#each d.options as o (o)}<option value={o}>{o}</option>{/each}
          {#if choisies.length && !d.options.includes(form.champs[code])}<option value={form.champs[code]}>{form.champs[code]}</option>{/if}
        </select>
      {/if}
    {:else if nature === "booléen"}
      <!-- case à cocher : « oui » si cochée, rien sinon -->
      <span><input id={"champ-" + code} type="checkbox" checked={(form.champs[code] ?? "") === "oui"}
        onchange={(e) => (form.champs[code] = e.target.checked ? "oui" : "")} /></span>
    {:else}
      <input id={"champ-" + code} class:a-remplir={obligatoire && !(form.champs[code] ?? "").trim()} bind:value={form.champs[code]}
             inputmode={nature === "nombre" ? "decimal" : undefined} />
    {/if}
{/snippet}

<!-- une ligne de saisie d'une propriété : nom, saisie selon le type, type ; × pour une propriété de la fiche -->
{#snippet saisiePropriete(code, nature, obligatoire, propre, libelle = code, nombre = null)}
  <div class="ligne-saisie" data-propriete={"champ:" + code}>
    <label for={"champ-" + code}>{libelle || code}{#if nombre}<span class="nombre-propriete">{NOMBRES[nombre]}</span>{/if}{#if !propre || f.champs.some((c) => c.champ === code)}{@render renvois({ libelle: libelle || code, code })}{/if}</label>
    {@render champSaisi(code, nature, obligatoire)}
    <span class="discret">{TYPES_MODELE[nature] ?? nature}</span>
    {#if propre}<button type="button" class="x" title="Retirer cette propriété de la fiche (à l'enregistrement)"
      onclick={() => retirerPropriete(code)}>×</button>{:else}<span></span>{/if}
    {#if nature === "date"}{@render aideDate(form.champs[code], calendrierNomme(form.calendriers[code]), obligatoire)}{/if}
    {#if desaccordsDe({ libelle: libelle || code, code }).length}<div class="desaccords-saisie">{@render desaccords({ libelle: libelle || code, code })}</div>{/if}
  </div>
{/snippet}

<!-- une propriété « fiches » en saisie : ses fiches en pastilles (× pour retirer), puis « + une fiche · tag X… », qui
     ne propose que les fiches qui ont l'un de ses tags (Kothor, 18/12) ; plus de « + » quand le nombre est atteint -->
{#snippet saisieFiches(p)}
  <div class="ligne-saisie ligne-fiches" data-propriete={p.cle}>
    <span class="nom-propriete">{p.libelle}<span class="nombre-propriete">{NOMBRES[p.nombre]}</span>{#if p.objets.length || p.ou_valeur?.valeur}{@render renvois(p)}{/if}</span>
    <span class="pastilles-lien">
      {#each p.objets as o (o.id)}
        {@const retire = lienRetire({ type_relation: p.code }, o, sensDe(p))}
        <span class="pastille-lien" class:a-retirer={retire}>{#if o.date}<span class="date-lien">{dateFr(o.date)}</span>{/if}<a href={"#/objet/" + o.id}>{o.nom}</a>{#if !p.calcule}{@render croix(retire, () => delier({ type_relation: p.code }, o, sensDe(p)))}{/if}</span>
      {/each}
      {#each ajoutes(p) as x (x.cible.id)}
        <span class="pastille-lien a-ajouter" title="À ajouter (à l'enregistrement)">{x.cible.nom}<button type="button" class="x" title="Ne pas ajouter" onclick={() => retirerLienAjoute(x)}>×</button></span>
      {/each}
      {#if p.total > p.objets.length}<span class="discret">… et {nombre(p.total - p.objets.length)} autres</span>{/if}
      <!-- double type (Kothor, 18/12) : une valeur tapée OU une fiche liée -->
      {#if peutTaper(p)}<span class="ou-valeur">{@render champSaisi(p.ou_valeur.code, p.ou_valeur.type, false)}</span>{/if}
      {#if peutTaper(p) && peutAjouter(p)}<span class="discret">ou</span>{/if}
      {#if peutAjouter(p)}
        <span class="ajout-lien" class:a-remplir={p.manque && !ajoutes(p).length}>
          <Recherche placeholder={texteAjout(p)} type={ciblesDe(p)} tags={p.tags.map((t) => t.id).join(",")} onchoisir={(r) => lierPropriete(p, r)} />
        </span>
      {/if}
      {#if p.calcule}<span class="discret">calculé (se lit, ne se saisit pas)</span>{/if}
    </span>
    <span class="discret">{p.tags.length ? "fiches de " + p.tags.map((t) => t.libelle).join(", ") : "fiches"}{#if p.ou_valeur}{" ou " + (TYPES_VALEUR[p.ou_valeur.type] ?? p.ou_valeur.type).toLowerCase()}{/if}</span>
    <span></span>
    {#if p.ou_valeur?.type === "date" && peutTaper(p)}{@render aideDate(form.champs[p.ou_valeur.code], calendrierNomme(form.calendriers[p.ou_valeur.code]), false)}{/if}
    {#if desaccordsDe(p).length}<div class="desaccords-saisie">{@render desaccords(p)}</div>{/if}
  </div>
{/snippet}

<!-- un lien que le modèle ne déclare pas, en saisie comme une propriété « fiches » de la fiche : ses fiches (×),
     celles à ajouter, « + une fiche… » ; un lien qui arrive d'une autre fiche se retire aussi d'ici -->
{#snippet saisieAutreLien(libelle, g, sens)}
  <div class="ligne-saisie ligne-fiches" data-propriete={sens + g.type_relation}>
    <span class="nom-propriete">{libelle}{@render renvois({ libelle })}</span>
    <span class="pastilles-lien">
      {#each g.objets as o (o.id)}
        {@const retire = lienRetire(g, o, sens)}
        <span class="pastille-lien" class:a-retirer={retire}>{#if o.date}<span class="date-lien">{dateFr(o.date)}</span>{/if}<a href={"#/objet/" + o.id}>{o.nom}</a>{@render croix(retire, () => delier(g, o, sens))}</span>
      {/each}
      {#each form.aLier.filter((x) => x.relation === sens + g.type_relation) as x (x.cible.id)}
        <span class="pastille-lien a-ajouter" title="À ajouter (à l'enregistrement)">{x.cible.nom}<button type="button" class="x" title="Ne pas ajouter" onclick={() => retirerLienAjoute(x)}>×</button></span>
      {/each}
      {#if g.total > g.objets.length}<span class="discret">… et {g.total - g.objets.length} autres</span>{/if}
      <span class="ajout-lien"><Recherche placeholder="+ une fiche…" onchoisir={(c) => lierAutre(sens + g.type_relation, c)} /></span>
    </span>
    <span class="discret">{sens ? "fiches (lien qui arrive ici)" : "fiches"}</span>
    <span></span>
  </div>
{/snippet}

<!-- la valeur d'un champ en lecture : lien web, date, ou texte -->
<!-- les numéros des sources d'une propriété, « sources en désaccord », la valeur retenue et les autres, « + Citer » -->
{#snippet citations(p)}
  {@render renvois(p)}{@render desaccords(p)}
{/snippet}
{#snippet renvois(p)}
  {#if edition}<button type="button" class="lien citer-propriete" title="Appuyer cette propriété sur une source"
    onclick={() => ouvrirCiter({ libelle: p.libelle, sur: p.libelle })}>+ Citer</button>
    <!-- en mode Modifier, chaque citation, enregistrée ou à ajouter, a la même pastille avec ✎ et ✕ (Kothor, 22/12) -->
    {#each citationsDe(p) as c (c.numero)}{@render citationEnregistree(c, { libelle: p.libelle, sur: p.libelle })}{/each}
    {#each aCiterSur(p) as op (op)}{@render citationAjoutee(op)}{/each}
  {:else}{#each citationsDe(p) as c (c.numero)}<button type="button" class="renvoi" title={"Source : " + c.source} onclick={(e) => voirSource(e, c.numero)}>{c.numero}</button>{/each}{@render camps(p)}{/if}
{/snippet}
{#snippet camps(p)}
  <!-- des sources indépendantes recoupent-elles la propriété ? (camps : sources qui ne remontent à aucune fiche commune) -->
  {#each (f?.recoupements ?? []).filter((r) => r.sources >= 2 && nomsDe(p).includes(r.sur.toLocaleLowerCase())) as r (r.valeur)}
    <span class={"pastille-camps " + (r.camps >= 2 ? "recoupee" : "meme-camp")}
      title={r.valeur + " : " + (r.camps >= 2 ? r.sources + " sources de " + r.camps + " camps différents (elles ne remontent à aucune fiche commune)" : r.sources + " sources, mais toutes remontent à une même fiche : un seul point de vue")}>{r.camps >= 2 ? r.camps + " camps" : "1 seul camp"}</span>
  {/each}
{/snippet}
{#snippet citationAjoutee(op)}
  <span class="pastille-citation a-ajouter" title="Citation à ajouter (à l'enregistrement)"><span class="nom-source">+ {op.source}{#if op.d.valeur}{" (donne : " + op.d.valeur + ")"}{/if}</span><button type="button" class="lien" title="Changer cette citation" onclick={() => changerBrouillon(op)}>✎</button><button type="button" class="lien" title="Ne pas ajouter" onclick={() => form.citations.splice(form.citations.indexOf(op), 1)}>✕</button></span>
{/snippet}
{#snippet citationEnregistree(c, cible)}
  {@const retiree = aRetirer(c)}
  <span class="pastille-citation" class:a-retirer={retiree} title={"Source : " + c.source}><span class="numero">{c.numero}</span><span class="nom-source">{c.source}{#if c.valeur_citee}{" (donne : " + c.valeur_citee + ")"}{/if}</span>{#if !retiree}<button type="button" class="lien" title="Changer cette citation" onclick={() => ouvrirCiter(cible, c)}>✎</button>{/if}<button type="button" class="lien" title={retiree ? "Garder cette citation" : "Retirer cette citation (à l'enregistrement)"} onclick={() => basculerRetrait(c)}>{retiree ? "↺" : "✕"}</button></span>
{/snippet}
{#snippet desaccords(p)}
  {#each desaccordsDe(p) as d (d.retenue)}
    <span class="desaccord">sources en désaccord</span>
    <div class="valeurs-concurrentes">retenue : {d.retenue}
      {#each d.autres as a (a.rang)}<span class="valeur-ecartee">{a.valeur}</span><button type="button" class="renvoi" onclick={(e) => voirSource(e, a.numero)}>{a.numero}</button>{#if edition}{#if aRetenir(d, a)}<span class="discret"> retenue à l'enregistrement</span><button type="button" class="x" title="Ne pas la retenir" onclick={() => basculerRetenue(d, a)}>×</button>{:else}<button type="button" class="lien retenir" onclick={() => basculerRetenue(d, a)}>retenir celle-ci</button>{/if}{/if}{/each}
    </div>
  {/each}
{/snippet}

<!-- ce que montre une ligne de l'encart ou une propriété calculée : une valeur par ligne, ses morceaux séparés par « · » -->
{#snippet morceaux(valeurs)}
{#each valeurs as v, i}{#if i}<br />{/if}{#each v as seg, j}{#if j && !seg.option}{" · "}{/if}{#if seg.option}<span class="tag-filtre option-choix">{seg.texte}</span>{:else}{#if seg.pastille !== undefined}<Pastille univers={seg.texte} pastille={seg.pastille} />{/if}{#if seg.id}<a href={"#/objet/" + seg.id}>{seg.date ? dateFr(seg.texte) : seg.texte}</a>{:else}{seg.date ? dateFr(seg.texte) : nombreFr(seg.texte)}{/if}{/if}{/each}{/each}
{/snippet}
{#snippet valeurChamp(v)}
  {#if /^https?:\/\//.test(v)}<a href={v} target="_blank" rel="noreferrer">{v}</a>{:else if /^-?\d+(-\d\d){0,2}$/.test(v)}{dateFr(v)}{:else}{v}{/if}
{/snippet}

{#snippet croix(retire, basculer)}
  <button type="button" class="x" title={retire ? "Garder (ne plus retirer)" : "Retirer (à l'enregistrement)"} onclick={basculer}>{retire ? "↺" : "×"}</button>
{/snippet}

<!-- fiches liées : en chronologie (date devant le nom) dès qu'une d'elles est datée, sinon à la suite -->
{#snippet liens(g, retirable, sens)}
  {#if g.tableau}
    <!-- longue liste : petit tableau, avec la date et les champs que la plupart des fiches ont -->
    <table class="tableau-liens">
      <thead><tr><th>Date</th><th>Nom</th>{#each g.colonnes as c}<th>{c}</th>{/each}</tr></thead>
      <tbody>
        {#each g.objets as o}
          <tr>
            <td class="date-lien">{#if o.date}{dateFr(o.date)}{:else if o.debut || o.fin}{o.debut ? dateFr(o.debut) : "?"} – {o.fin ? dateFr(o.fin) : ""}{:else}{o.date_nom ?? ""}{/if}</td>
            <td><a class:a-retirer={lienRetire(g, o, sens)} href={"#/objet/" + o.id} title={o.nom}>{o.nom_court ?? o.nom}</a>{#if retirable}{@render croix(lienRetire(g, o, sens), () => delier(g, o, sens))}{/if}</td>
            {#each g.colonnes as c}<td class="nombre">{nombreFr(o.champs?.[c])}</td>{/each}
          </tr>
        {/each}
      </tbody>
    </table>
  {:else if g.objets.some((o) => o.date)}
    <ul class="chrono">
      {#each g.objets as o}
        <li><span class="date-lien">{o.date ? dateFr(o.date) : "sans date"}</span><a class:a-retirer={lienRetire(g, o, sens)} href={"#/objet/" + o.id}>{o.nom}</a>{#if retirable}{@render croix(lienRetire(g, o, sens), () => delier(g, o, sens))}{/if}</li>
      {/each}
    </ul>
  {:else}
    {#each g.objets as o, i}{#if i}{", "}{/if}<a class:a-retirer={lienRetire(g, o, sens)} href={"#/objet/" + o.id}>{o.nom}</a>{#if retirable}{@render croix(lienRetire(g, o, sens), () => delier(g, o, sens))}{/if}{/each}
  {/if}
{/snippet}

{#if erreur}<p class="erreur">{erreur}</p>{/if}
{#if message}<p class="ok">{message}</p>{/if}

{#if f}
  <p class="chemin-objet">Fiche · <a href={"#/modele/" + encodeURIComponent(f.type)} title="Ouvrir le modèle">{f.type_libelle ?? f.type}</a></p>
  <header class="entete-fiche">
    <h1 class="titre-fiche">{#each f.univers ?? [] as u}<Pastille univers={u} pastille={f.pastilles?.[u]} />{/each}{f.noms[0]?.texte ?? f.id}</h1>
    <div class="meta">
      <span class="badge etat-{f.etat_redaction.replace(' ', '-')}">{f.etat_redaction}</span>
      {#if f.statut_canonique !== "réel"}<span class="badge">{f.statut_canonique}</span>{/if}
      <span class="discret">modifiée le {horodatage(f.modifie_le)}</span>
    </div>
    {#if (!datesDansEncart && (f.periode?.debut || f.periode?.fin)) || (!cache.sorte.has("univers") && f.univers?.length)}
      <div class="periode">
        {#if !datesDansEncart && (f.periode.debut || f.periode.fin)}<span class="dates">{#if f.periode.propre && !f.periode.fin}{dateFr(f.periode.debut)}{:else}{f.periode.debut ? dateFr(f.periode.debut) : "?"} – {f.periode.fin ? dateFr(f.periode.fin) : ""}{/if}</span>{/if}
        {#each cache.sorte.has("univers") ? [] : f.univers as u}<a class="badge univers" href={"#/type/" + f.type} data-naviguer onclick={() => choisirUnivers(u)} title="Afficher cet univers"><Pastille univers={u} pastille={f.pastilles?.[u]} />{u}</a>{/each}
      </div>
    {/if}
    {#if !edition && !f.supprime_le}
      <span class="actions-fiche">
        <button onclick={commencerEdition}>Modifier</button>
        <button class="supprimer" onclick={() => (confirmerSuppression = true)} title="Mettre à la corbeille (restaurable)">Supprimer</button>
      </span>
    {/if}
  </header>
  <!-- où la fiche se range (rôle parent, Kothor 22/12) : un fil par chemin vers le haut -->
  {#if f.parents?.length && !edition}
    <div class="fil-parents">
      {#each f.parents as chemin, k (k)}
        <div><span class="discret">Sous :</span>{#each chemin as p, i (p.id + i)}{#if i}<span class="sep-fil">›</span>{/if}<a href={"#/objet/" + p.id}>{p.nom}</a>{/each}</div>
      {/each}
    </div>
  {/if}
  {#if confirmerSuppression}
    <p class="erreur">Mettre « {f.noms[0]?.texte} » à la corbeille ? Elle sera masquée partout (listes, recherche, liens),
      mais gardée avec son historique et restaurable à tout moment.
      <button onclick={supprimer}>Mettre à la corbeille</button> <button onclick={() => (confirmerSuppression = false)}>Annuler</button></p>
  {/if}
  {#if f.supprime_le}
    <p class="bandeau-corbeille">Cette fiche est dans la corbeille depuis le {horodatage(f.supprime_le)}.
      Ses liens sont masqués ailleurs, et reviendront si elle est restaurée.
      <button onclick={restaurer}>Restaurer</button></p>
  {/if}

  <!-- ce que la fiche ne respecte pas dans le modèle de son type (obligatoire, interdit, au moins / au plus) -->
  {#if f.defauts?.length && !edition}
    <section class="ecarts-modele">
      <div class="ecarts-titre">⚠ {f.defauts.length === 1 ? "Un écart" : f.defauts.length + " écarts"} au modèle</div>
      <ul>
        {#each f.defauts as d}
          <li class="ecart-{d.regle}">{d.message}<span class="discret">{" · modèle "}<a href={"#/modele/" + encodeURIComponent(d.modele)} title="Voir les règles de ce modèle">{d.modele_libelle}</a></span></li>
        {/each}
      </ul>
    </section>
  {/if}

  {#if f.noms.length > 1}
    <p class="discret">Autres noms :
      {#each f.noms.slice(1) as n}{@const retire = edition && form.aRetirerAlias?.includes(n.texte)}<span class="puce" class:a-retirer={retire}>{n.texte}{#if edition}{@render croix(retire, () => retirerAlias(n.texte))}{/if}</span>{/each}
    </p>
  {/if}

  <!-- encart, comme l'infobox de Wikipédia : l'essentiel, selon le type (défini dans le catalogue des types) -->
  {#if (f.encart?.length || images.length) && !edition}
    <aside class="encart">
      <div class="encart-titre">{f.noms[0]?.texte}</div>
      <!-- images jointes, en haut de l'encart comme sur Wikipédia ; un clic l'ouvre en grand -->
      {#each images as x (x.chemin)}
        <figure class="encart-image">
          <a href={x.url} target="_blank" rel="noopener" title="Ouvrir en grand"><img src={x.url} alt={x.legende ?? ""} /></a>
          {#if x.legende}<figcaption>{x.legende}</figcaption>{/if}
        </figure>
      {/each}
      <dl>
        {#each f.encart as e}
          <!-- une longue liste défile dans l'encart au lieu d'être coupée -->
          {@const visibles = Math.max(e.max ?? 0, LIGNES_DEFILE)}
          {@const longue = e.max && e.valeurs.length > visibles}
          <dt>{e.libelle}</dt>
          <dd>
            <div class={longue ? "defile" : ""} style={longue ? `max-height: ${visibles * 1.5}em` : ""}>
            {@render morceaux(e.valeurs)}{#if e.cache?.lien || e.cache?.champ}{@render citations({ libelle: e.libelle, code: e.cache.lien ?? e.cache.champ })}{/if}
            </div>
            {#if longue}<span class="discret defile-compte">{e.valeurs.length} au total, faire défiler</span>{/if}
            {#if e.reste}<span class="discret"> et {e.reste} autre{e.reste > 1 ? "s" : ""}</span>{/if}
          </dd>
        {/each}
      </dl>
    </aside>
  {/if}

  <!-- la note juste sous le titre, comme dans Notion ; une longue note garde ses sections de travail
       (À revoir, Ancienne note…) repliées -->
  {#if f.article_affiche && !edition}
    <Article article={f.article_affiche} citations={f.citations} certitudes={f.certitudes} html={noteHtml} onclic={clicNote} />
  {:else if f.note && !edition}
    {@const parties = decouperNote(f.note_affichee ?? f.note)}
    <!-- svelte-ignore a11y_click_events_have_key_events, a11y_no_static_element_interactions -->
    <div class="note note-haut" onclick={clicNote}>{@html noteHtml(parties.debut)}</div>
    {#if parties.suite}
      <details class="suite-note"><summary>Suite de la note{#if parties.titres.length}{" : " + parties.titres.join(", ")}{/if}</summary>
        <!-- svelte-ignore a11y_click_events_have_key_events, a11y_no_static_element_interactions -->
        <div class="note" onclick={clicNote}>{@html noteHtml(parties.suite)}</div>
      </details>
    {/if}
  {/if}

  <Fichiers {f} {edition} {form} />

  {#if edition}
    <form id="form-edition" class="edition" onsubmit={(e) => { e.preventDefault(); enregistrer(); }}>
      <label>Nom <input bind:value={form.nom} /></label>
      <label>Ajouter un autre nom <input bind:value={form.alias} placeholder="(facultatif)" /></label>
      <label>État
        <select bind:value={form.etat}>
          <option>brouillon</option><option>à relire</option><option>validée</option>
        </select>
      </label>
      <label title="Réel : arrivé dans notre monde. Canon : inventé, vrai dans son univers. Hypothèse : canon incertain.">Statut
        <select bind:value={form.statut}>
          <option>réel</option><option>canon</option><option>hypothèse</option><option>prédiction</option>
        </select>
      </label>
      <!-- les tags en haut (Kothor, 21/12) : posés sur la fiche (× pour retirer), à ajouter, et un seul champ
           pour ajouter un tag ou le créer (dernière suggestion, comme sur la page d'un modèle) -->
      <fieldset class="tags-saisie"><legend>Tags</legend>
        {#if tagsFiche.length || form.aClasser.some((c) => c.axe === "Tags")}
          <p class="pastilles-tags">
            {#each tagsFiche as c (c.ref)}{@const retire = form.aDeclasser?.includes(c.ref.replace(" (calculé)", ""))}<span class="puce" class:a-retirer={retire} title={c.calcule ? "calculé automatiquement" : "tag"}>{c.terme}{#if c.calcule}<span class="discret">{" "}(calculé)</span>{/if}{@render croix(retire, () => declasser(c.ref))}</span>{/each}
            {#each form.aClasser.filter((c) => c.axe === "Tags") as c (c.ref)}<span class="puce a-ajouter">{c.terme}{#if c.nouveau}<span class="discret">{" "}(nouveau tag)</span>{/if}<button type="button" class="x" title="Ne pas ajouter" onclick={() => retirerClassementAjoute(c)}>×</button></span>{/each}
          </p>
        {/if}
        <Recherche placeholder="+ Ajouter ou créer un tag…" source={chercherTag} onchoisir={choisirTag} onvalider={validerTag} />
        {#if avisTag}<p class="erreur avis-tag">{avisTag}</p>{/if}
      </fieldset>
      <!-- l'univers, à part des tags (Kothor, 21/12) : une fiche peut en avoir plusieurs -->
      <fieldset class="univers-saisie"><legend>Univers</legend>
        {#if universFiche.length || form.aClasser.some((c) => c.axe !== "Tags")}
          <p class="pastilles-tags">
            {#each universFiche as c (c.ref)}{@const retire = form.aDeclasser?.includes(c.ref)}<span class="puce" class:a-retirer={retire}>{c.terme}{@render croix(retire, () => declasser(c.ref))}</span>{/each}
            {#each form.aClasser.filter((c) => c.axe !== "Tags") as c (c.ref)}<span class="puce a-ajouter">{c.terme}<button type="button" class="x" title="Ne pas ajouter" onclick={() => retirerClassementAjoute(c)}>×</button></span>{/each}
          </p>
        {/if}
        <Recherche placeholder="+ Ajouter un univers…" termes="univers" fiches={false} onchoisir={choisir} onvalider={(t) => { classer("univers", t); return true; }} />
        {#if avisLien}<p class="erreur avis-lien">{avisLien}</p>{/if}
      </fieldset>
      <!-- les propriétés en deux parties (Kothor, 17/12) : celles que le modèle déclare (chaque fiche doit les
           remplir), puis celles que la fiche déclare elle-même ; chacune avec une saisie selon son type -->
      {#if proprietes.length || champsSaisis.length}
        <fieldset class="proprietes-saisie"><legend>Propriétés du modèle</legend>
          <p class="discret">Déclarées par le modèle ({f.type} et ses parents), dans son ordre ; sous chaque nom, combien la fiche doit en avoir.</p>
          {#each proprietes.filter((p) => p.nature !== "calcul") as p (p.cle)}
            {#if p.nature === "champ"}{@render saisiePropriete(p.code, p.type, p.nombre === "1", false, p.libelle, p.nombre)}
            {:else}{@render saisieFiches(p)}{/if}
          {/each}
          {#each champsSaisis as c (c.code)}{@render saisiePropriete(c.code, c.nature, obligatoiresChamps.has(c.code), false, c.libelle)}{/each}
        </fieldset>
      {/if}
      <fieldset class="proprietes-saisie"><legend>Propriétés de la fiche</legend>
        <p class="discret">Propres à cette fiche : aucune autre fiche ne les a.</p>
        {#each proprietesFiche as p (p.code)}{@render saisiePropriete(p.code, p.nature, false, true)}{/each}
        <!-- les liens que le modèle ne déclare pas : des propriétés « fiches » de la fiche (Kothor, 21/12) -->
        {#each sortantesPage as [libelle, g] (g.type_relation)}{@render saisieAutreLien(libelle, g, "")}{/each}
        {#each entrantesPage as [libelle, g] (g.type_relation)}{@render saisieAutreLien(libelle, g, INVERSE)}{/each}
        <!-- une nouvelle propriété : nom, valeur (selon le type choisi, tout de suite), type, × -->
        {#each form.aDeclarer as x (x.cle)}
          <div class="ligne-saisie propriete-a-declarer">
            <input placeholder="Nom de la propriété" aria-label="Nom de la nouvelle propriété" bind:value={x.nom} />
            {#if x.type === "date"}
              <span class="saisie-date">
                <select bind:value={x.calendrier} title="Calendrier dans lequel la date est écrite">
                  {#each calendriersSaisie as cal (cal.nom)}<option>{cal.nom}</option>{/each}
                </select>
                <input aria-label="Valeur" class:date-impossible={lireDateSaisie(x.valeur, calendrierNomme(x.calendrier))?.erreur}
                       value={x.valeur} placeholder={modeleSaisie(calendrierNomme(x.calendrier))} inputmode="numeric"
                       oninput={(e) => saisirDate(e, calendrierNomme(x.calendrier), (v) => (x.valeur = v))} />
              </span>
            {:else if x.type === "fiches"}
              <!-- une propriété « fiches » : un nom et la ou les fiches, sans type de lien à choisir (Kothor, 21/12) -->
              <span class="fiches-a-lier">
                {#each x.fiches as c (c.id)}<span class="puce a-ajouter">{c.nom}<button type="button" class="x" title="Ne pas lier" onclick={() => x.fiches.splice(x.fiches.indexOf(c), 1)}>×</button></span>{/each}
                <Recherche placeholder="+ une fiche…" onchoisir={(c) => { if (c.id !== id && !x.fiches.some((y) => y.id === c.id)) x.fiches.push({ id: c.id, nom: c.nom }); }} />
              </span>
            {:else if x.type === "booléen"}
              <span><input type="checkbox" aria-label="Valeur" checked={x.valeur === "oui"} onchange={(e) => (x.valeur = e.target.checked ? "oui" : "")} /></span>
            {:else}
              <input aria-label="Valeur" placeholder={x.type === "nombre" ? "Valeur (un nombre)" : "Valeur de la propriété"} bind:value={x.valeur} inputmode={x.type === "nombre" ? "decimal" : undefined} />
            {/if}
            <select aria-label="Type" bind:value={x.type} onchange={() => { x.valeur = ""; x.fiches = []; }}>
              {#each Object.entries(TYPES_PROPRIETE_FICHE) as [v, t] (v)}<option value={v}>{t}</option>{/each}
            </select>
            <button type="button" class="x" title="Ne pas ajouter cette propriété" onclick={() => form.aDeclarer.splice(form.aDeclarer.indexOf(x), 1)}>×</button>
            {#if x.type === "date"}{@render aideDate(x.valeur, calendrierNomme(x.calendrier), false)}{/if}
            {#if x.type === "fiches"}<p class="discret aide-fiches">Type « fiches » : juste un nom et la ou les fiches, sans type de lien à choisir.</p>{/if}
          </div>
        {/each}
        {#if avisPropriete}<p class="erreur avis-propriete">{avisPropriete}</p>{/if}
        <div><button type="button" onclick={ajouterPropriete}>+ Ajouter une propriété à cette fiche</button></div>
      </fieldset>
      <ArticleSaisie bind:article={form.article} certitudes={f.certitudes} onselection={selectionNote} />
      <!-- un passage sélectionné dans la note : le citer (son repère « [^N] » est posé à l'enregistrement) -->
      <!-- les citations des passages, enregistrées ou à ajouter : mêmes pastilles que sur les propriétés -->
      {#each (f.citations ?? []).filter((c) => c.passage && c.numero) as c (c.rang)}
        <div class="passage-a-citer"><span class="discret">Passage [^{c.rang}]</span>{@render citationEnregistree(c, { libelle: "passage du texte" })}</div>
      {/each}
      {#each (form.citations ?? []).filter((op) => op.sorte === "citer" && op.d.passage) as op (op)}
        <div class="passage-a-citer"><span class="discret">À citer : « {op.d.passage.length > 60 ? op.d.passage.slice(0, 60) + "…" : op.d.passage} »</span>{@render citationAjoutee(op)}</div>
      {/each}
      <div class="citer-passage">
        {#if passage}<button type="button" class="lien" onclick={citerPassage}>+ Citer le passage sélectionné : « {passage.length > 60 ? passage.slice(0, 60) + "…" : passage} »</button>
        {:else}<span class="discret">Sélectionner un passage du texte ou du raisonnement pour le citer. Les « [^N] » sont les repères des citations.</span>{/if}
      </div>
    </form>
  {:else if proprietesPage.length || champsManquants.length || liensManquants.length || autresChamps.length || sortantesPage.length}
    <!-- les propriétés du modèle dans son ordre (une vide n'est montrée que si elle manque), puis les autres champs -->
    <h2>Propriétés</h2>
    <dl class="champs proprietes-fiche">
      {#each proprietesPage as p (p.cle)}
        <dt class:a-remplir={p.manque}>{p.libelle}</dt>
        <dd>
          {#if p.nature === "champ" && p.type === "choix"}{#each optionsDe(p.valeur) as o (o)}<span class="tag-filtre option-choix">{o}</span>{/each}
          {:else if p.nature === "calcul"}<span title="Propriété calculée">{@render morceaux(p.valeurs)}</span>{#if p.total > p.valeurs.length}<span class="discret"> et {p.total - p.valeurs.length} autres</span>{/if}
          {:else if p.nature === "champ"}{#if p.valeur}{@render valeurChamp(p.valeur)}{/if}
          {:else}{#if p.ou_valeur?.valeur}{@render valeurChamp(p.ou_valeur.valeur)}{/if}{@render liens({ type_relation: p.code, objets: p.objets }, false, sensDe(p))}{#if p.total > p.objets.length}<button class="lien" onclick={() => { tout = true; charger(); }}>… et {nombre(p.total - p.objets.length)} autres</button>{/if}{/if}
          {#if p.manque}{@render aRemplir(manque(p))}{/if}
          {#if !p.manque}{@render citations(p)}{/if}
        </dd>
      {/each}
      {#each champsManquants as o}<dt class="a-remplir">{o.libelle}</dt><dd>{@render aRemplir(o)}</dd>{/each}
      {#each liensManquants as o (o.propriete)}<dt class="a-remplir">{o.libelle}</dt><dd>{@render aRemplir(o)}</dd>{/each}
    </dl>
    <!-- plus de zone à part pour les autres liens (Kothor, 21/12) : un champ ou un lien que le modèle ne déclare pas est une
         propriété de la fiche, montrée sous celles du modèle -->
    {#if autresChamps.length || sortantesPage.length}
      <h3 class="titre-proprietes-fiche">Propriétés de la fiche</h3>
      <dl class="champs proprietes-fiche">
        {#each autresChamps as c}<dt>{c.champ}</dt><dd>{@render valeurChamp(c.valeur)}{@render citations({ libelle: c.champ })}</dd>{/each}
        {#each sortantesPage as [libelle, g]}
          <dt>{libelle}</dt>
          <dd>{@render liens(g, false, "")}{#if g.total > g.objets.length}<button class="lien" onclick={() => { tout = true; charger(); }}>… et {g.total - g.objets.length} autres</button>{/if}{@render citations({ libelle })}</dd>
        {/each}
      </dl>
    {/if}
  {/if}

  {#if !edition && evenements.some(([, g]) => !declare(g, "")) && !f.encart?.length}
    <ul class="vie">
      {#each evenements.filter(([, g]) => !declare(g, "")) as [libelle, g]}
        {#each g.objets as o}
          <li><strong>{libelle}</strong> : <a href={"#/objet/" + o.id} title={o.nom}>{o.date ? dateFr(o.date) : "date inconnue"}</a>{#each o.lieux as l}{" · "}<a href={"#/objet/" + l.id}>{l.nom}</a>{/each}</li>
        {/each}
      {/each}
    </ul>
  {/if}

  <!-- sous-éléments : l'arbre en lecture ; les changer se fait dans le mode Modifier (Kothor, 22/12) -->
  {#if !f.supprime_le && (f.sous_elements?.total || (edition && f.sous_elements?.possible))}
    {#key f}<SousElements id={f.id} titre={f.sous_elements.titre} {edition} attente={edition ? form.sousElements : null} />{/key}
  {/if}

  {#if !edition && (chainesFiche.length || tagsCalcules.length)}
    <section class="tags-modele tags-fiche">
      <h2>Tags</h2>
      <ul>
        {#each chainesFiche as c (c[0].id)}<ChaineTags chaine={c} origine={origineTagFiche} lecture />{/each}
      </ul>
      {#if tagsCalcules.length}<p class="discret">Calculés : {tagsCalcules.map((c) => c.terme).join(", ")}</p>{/if}
    </section>
  {/if}

  <!-- toutes les fiches qui pointent vers celle-ci (Kothor, 18/12), liens doubles compris, par propriété de la fiche
       d'où le lien part -->
  {#if !edition && f.pointent_ici?.length}
    <h2>Pointent ici</h2>
    <p class="discret">Fiches qui ont celle-ci dans une de leurs propriétés.</p>
    <ul class="relations pointent-ici">
      {#each f.pointent_ici as g (g.type_relation)}
        <li><strong>{g.libelle}</strong> :
          {#each g.objets as o, i (o.id)}{#if i}{", "}{/if}<a href={"#/objet/" + o.id}>{o.nom}</a>{/each}
          {#if g.total > g.objets.length}<button class="lien" onclick={() => { tout = true; charger(); }}>… et {g.total - g.objets.length} autres</button>{/if}
        </li>
      {/each}
    </ul>
  {/if}

  {#if jeux.length && !edition}
    <h2>Jeux de données</h2>
    <ul class="sources">
      {#each jeux as x (x.chemin)}<li><a href={"#/tableau/" + x.chemin}>{x.legende ?? x.chemin}</a>
        <span class="discret">tableau joint ; les citations de cette source désignent une de ses lignes</span></li>{/each}
    </ul>
  {/if}

  {#if f.cite_par_total}
    <h2>Citée dans <span class="discret">{f.cite_par_total} fiche{f.cite_par_total > 1 ? "s" : ""}</span></h2>
    <p class="relations">
      {#each f.cite_par as o, i}{#if i}{", "}{/if}<a href={"#/objet/" + o.id}>{o.nom}</a>{/each}
      {#if f.cite_par_total > f.cite_par.length}<button class="lien" onclick={() => { tout = true; charger(); }}>… et {f.cite_par_total - f.cite_par.length} autres</button>{/if}
    </p>
  {/if}

  <SourcesFiche {f} {edition} attente={form.citations ?? []} onretirer={basculerRetrait}
    onannuler={(op) => form.citations.splice(form.citations.indexOf(op), 1)} onchanger={changerBrouillon}
    onciter={(c) => ouvrirCiter({ libelle: c.sur ? c.sur + " = " + c.valeur : c.passage ? "passage du texte" : "toute la fiche", sur: c.sur ?? undefined }, c)} />
  {#if citer && edition}
    {#key citer}<Citer id={f.id} cible={citer.cible} citation={citer.citation} brouillon={citer.brouillon} onfermer={() => (citer = null)} onfait={citationPreparee} />{/key}
  {/if}

  <h2>Historique</h2>
  <ul class="historique">
    {#each historique ?? f.historique as h}
      <li>
        {horodatage(h.le)} — {h.auteur} : {h.resume ?? h.action}
        {#if h.avant !== undefined && (h.avant || h.apres)}
          {@const diff = differences(h.avant, h.apres)}
          {#if diff.length && h.action !== "création"}
            <details><summary class="discret">voir avant / après</summary>
              {#each diff as d}
                <div class="diff"><strong>{d.quoi}</strong>
                  <div class="avant">{d.avant}</div><div class="apres">{d.apres}</div></div>
              {/each}
            </details>
          {/if}
        {/if}
      </li>
    {/each}
  </ul>
  {#if !historique}<button class="lien" onclick={voirHistorique}>Tout l'historique (avec le détail des changements)</button>{/if}
  <p class="discret identifiant">id : {f.id}{#if f.notion_id}{" · Notion"} : {f.notion_id}{/if}</p>

  {#if edition}
    <!-- toujours visible en bas de l'écran : rien n'est écrit avant « Enregistrer » ; en dernier, pour rester
         collée en bas même tout en bas de la fiche (Kothor, 18/12) -->
    <div class="barre-edition">
      <span class="discret">{enAttente.length ? "À enregistrer : " + enAttente.join(", ") : "Aucun changement pour l'instant"}</span>
      <button type="submit" form="form-edition" class="principal">Enregistrer</button>
      <button type="button" onclick={() => (edition = false)}>Annuler</button>
    </div>
  {/if}
{/if}
