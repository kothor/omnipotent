<script module>
  // lignes dépliées ou repliées à la main (clé : fiche et ligne), gardées tant que l'appli est ouverte
  const choixLignes = $state({});
</script>

<script>
  // Frise du temps, en bas de l'écran, toujours ouverte : l'histoire de la fiche ouverte (sa lignée, ses périodes,
  // ses événements, ses durées sur une ligne par modèle ; calculée par le serveur, voir omnipotent/edition/frise.py ;
  // placée à l'écran par frise.js). Refaite le 23/12 (Kothor : « assez illisible ») : elle s'ouvre calée sur la fiche,
  // tout ce qui est dessiné en entier a son nom, ce qui n'a pas la place est compté (« +12 », un clic zoome) ou en
  // trait fin ; un modèle = une ligne, dépliée d'un clic sur son nom ; les barres de la lignée se fondent l'une dans
  // l'autre (fusion) ou se divisent (scission).
  // Molette : zoom ; Maj + molette (ou glisser) : vers la gauche ou la droite ; Ctrl + molette : vers le haut ou le
  // bas de la frise ; la mini-frise du haut montre tout et la partie visible. Un trait vertical suit la souris : date,
  // durée écoulée, événement le plus proche. Un clic sur un élément ouvre sa fiche. Le bord du haut se glisse pour
  // changer la hauteur de la frise, jusqu'à la moitié de l'écran (gardée d'une fois sur l'autre ; double-clic :
  // hauteur d'origine) ; elle ne change pas quand on se déplace ou qu'on zoome (Kothor, 27/12). Le bouton en haut à
  // droite la masque (seule la ligne du titre reste) ou la réaffiche ; ce
  // choix est gardé. Elle ne monte pas plus haut que ses lignes. Rien de daté (un modèle, une fiche sans aucune date,
  // ou rien d'ouvert) : la frise est repliée et son bouton « Afficher » grisé ; elle ne garde pas l'ancienne fiche.
  import { tick } from "svelte";
  import { api } from "./api.js";
  import { aller } from "./route.svelte.js";
  import { dateFr } from "./format.js";
  import { reperesDansLeCalendrierActif } from "./calendriers.js";
  import { BARRE, compter, nomsCourts, nomsSansRepetition, placerBarres, placerEvenements, placerLignee, placerSuite, vuesTypes } from "./frise.js";

  let { id } = $props();
  let f = $state(null);
  let erreur = $state("");
  let vue = $state({ de: 0, a: 1 });  // partie visible de l'axe du temps (en années)
  let corps = $state(null), mini = $state(null), dock = $state(null);
  let largeur = $state(0);            // de la partie datée, en pixels
  let aide = $state(false);           // explication ouverte (« ? »)
  let hauteurTete = $state(24);       // hauteur de la ligne du titre : la ligne des dates reste juste dessous
  let curseur = $state(null);         // position de la souris, en années (null : hors de la frise)
  // Sa hauteur à l'écran (variable --frise-hauteur de la page) : les bords qui élargissent la barre de gauche et
  // l'aperçu s'arrêtent au-dessus de la frise, qui prend toute la largeur (Kothor, 18/12).
  let hauteurDock = $state(0);
  $effect(() => {
    document.documentElement.style.setProperty("--frise-hauteur", hauteurDock + "px");
    return () => document.documentElement.style.setProperty("--frise-hauteur", "0px");
  });

  // Hauteur choisie en glissant le bord du haut (en pixels ; null : hauteur d'origine, réglée dans style.css).
  const CLE_HAUTEUR = "omnipotent:frise-hauteur";
  const HAUTEUR_MIN = 60;
  let hauteur = $state(lireHauteur());
  let tire = null;  // glissement du bord en cours : { y, h } au départ
  function lireHauteur() {
    const h = Number(localStorage.getItem(CLE_HAUTEUR));
    return h >= HAUTEUR_MIN ? h : null;
  }
  const HAUTEUR_MAX = 0.5;  // part de la hauteur de l'écran (même limite dans style.css : 50vh)
  // la hauteur choisie est un plafond (max-height) : la frise ne monte jamais plus haut que ses lignes
  function borner(h) { return Math.round(Math.min(Math.max(h, HAUTEUR_MIN), window.innerHeight * HAUTEUR_MAX)); }

  const CLE_MASQUEE = "omnipotent:frise-masquee";
  let masquee = $state(localStorage.getItem(CLE_MASQUEE) === "1");
  function basculer() {
    if (vide) return;
    masquee = !masquee;
    if (masquee) localStorage.setItem(CLE_MASQUEE, "1");
    else localStorage.removeItem(CLE_MASQUEE);
  }
  function tirerBord(ev) {
    ev.preventDefault();
    ev.currentTarget.setPointerCapture(ev.pointerId);
    tire = { y: ev.clientY, h: ev.currentTarget.parentElement.getBoundingClientRect().height };
  }
  function bougerBord(ev) {
    if (!tire) return;
    hauteur = borner(tire.h + (tire.y - ev.clientY));  // vers le haut : plus haute
  }
  function lacherBord() {
    if (!tire) return;
    tire = null;
    if (hauteur !== null) localStorage.setItem(CLE_HAUTEUR, String(hauteur));
  }
  function bordParDefaut() {
    hauteur = null;
    localStorage.removeItem(CLE_HAUTEUR);
  }

  $effect(() => {
    const ici = id;
    if (!ici) {
      f = null;
      return;
    }
    erreur = "";
    api.frise(ici).then((r) => {
      if (id !== ici) return;
      f = r;
      if (r.axe) vue = { ...r.axe };
    }).catch((e) => (erreur = e.message));
  });

  // rien de daté à montrer : frise repliée, bouton grisé
  const vide = $derived(!id || (f !== null && !f.axe && !erreur));
  const replie = $derived(masquee || vide);
  const etendue = $derived(Math.max(vue.a - vue.de, 1e-6));
  const x = $derived.by(() => {
    const { de } = vue, l = largeur, e = etendue;
    return (a) => ((a - de) / e) * l;
  });

  // largeur d'un nom à l'écran (gardée : la même pour toute la frise) ; remesurée une fois les polices chargées
  let polices = $state(0);
  document.fonts?.ready.then(() => (polices += 1));
  const mesurer = $derived.by(() => {
    void polices;
    const crayon = document.createElement("canvas").getContext("2d"), connus = new Map();
    const famille = getComputedStyle(document.body).fontFamily;
    return (nom, gras = false) => {
      const cle = (gras ? "*" : "") + nom;
      if (!connus.has(cle)) {
        crayon.font = `${gras ? "700 " : ""}12.5px ${famille}`;
        connus.set(cle, Math.ceil(crayon.measureText(nom).width) + 3);
      }
      return connus.get(cle);
    };
  });

  const deplie = (ligne, dOrigine = false) => choixLignes[`${id}|${ligne}`] ?? dOrigine;
  const basculerLigne = (ligne, dOrigine = false) => {
    if (!aGlisse) choixLignes[`${id}|${ligne}`] = !deplie(ligne, dOrigine);
  };
  const cadre = $derived({ x, largeur, mesurer });
  const cadreDe = (v) => ({ x: (a) => ((a - v.de) / Math.max(v.a - v.de, 1e-6)) * largeur, largeur, mesurer });

  // Hauteur stable : la place de chaque ligne est réservée d'après des vues réparties sur toute la frise ; une vue
  // qui en demande encore plus (« tenir ») l'agrandit, et on ne la reprend pas en se déplaçant.
  let departs = $state(0);  // « Vue de départ » : les hauteurs d'origine aussi
  const reserve = $derived.by(() => {
    void departs;
    const r = {};
    if (!f?.axe || !largeur) return r;
    const parType = Object.groupBy(f.durees, (d) => d.type);
    for (const v of vuesTypes(f.axe, f.etendue)) {
      const c = cadreDe(v);
      tenirLignee(r, disposer(c));
      for (const s of suitesNommees) tenirSuite(r, s, placerSuite(s.barres, { ...c, cotes: s.cotes }));
      tenirEvenements(r, placerEvenements(f.evenements, { ...c, lignes: lignesEvenements }));
      for (const type in parType) if (!deplie(type)) tenir(r, `${type}|traits`, placerBarres(parType[type], c).restes.length ? 1 : 0);
    }
    return r;
  });
  const tenir = (r, cle, n) => (r[cle] = Math.max(r[cle] ?? 0, n));
  const tenirLignee = (r, l) => ({ dessus: tenir(r, ":dessus", l.racine), dessous: tenir(r, ":dessous", l.hauteur - l.racine) });
  const tenirEvenements = (r, p) => ({ hauteur: tenir(r, ":evenements", p.lignes), comptes: tenir(r, ":comptes", p.restes.length ? 1 : 0) });

  const tenirSuite = (r, s, p) => ({ dessus: tenir(r, `suite|${s.nom}|dessus`, p.dessus), dessous: tenir(r, `suite|${s.nom}|dessous`, p.dessous) });

  const dansLaVue = (e) => e.a1 >= vue.de && e.a0 <= vue.a;
  const periodesVues = $derived((f?.periodes ?? []).filter(dansLaVue));
  const courts = $derived(nomsCourts(periodesVues));
  const lignesPeriodes = $derived.by(() => {
    const n = deplie(":periodes") ? Math.max(0, ...(f?.periodes ?? []).map((p) => p.voie)) + 1 : 1;
    return Array.from({ length: n }, (_, voie) => periodesVues.filter((p) => p.voie === voie).sort((p, q) => p.a0 - q.a0));
  });

  // l'ordre des branches est cherché à l'ouverture de la fiche, puis gardé : en zoomant, rien ne change de côté
  let rangs = { cle: "", valeur: null };
  function disposer(c) {
    const toute = deplie(":lignee"), cle = `${f.id}|${toute}|${polices}`;
    const l = placerLignee(f.blocs, f.liens, { ...c, deplie: toute, rangs: rangs.cle === cle ? rangs.valeur : null });
    rangs = { cle, valeur: l.rangs };
    return l;
  }
  const lignee = $derived.by(() => {
    if (!f || !largeur) return null;
    const r = reserve, l = disposer(cadre), { dessus, dessous } = tenirLignee(r, l);
    return { ...l, hauteur: dessus + dessous, decalage: dessus - l.racine };  // la fiche ouverte reste à sa hauteur
  });

  // étapes de la fiche (régimes d'une entité) et ses états datés (niveaux de souveraineté), une ligne par sorte ; un
  // état daté se nomme par ce qu'il dit (« Sous tutelle · France »)
  const suitesNommees = $derived((f?.suites ?? []).map((s) => {
    const courts = nomsSansRepetition(s.barres);
    return { ...s, cotes: s.barres.some((b) => b.rang != null),
      barres: s.barres.map((b) => ({ ...b, entier: b.nom, nom: b.dit || courts.get(b.id) })) };
  }));
  const suites = $derived(!f || !largeur ? [] : suitesNommees.map((s) => {
    const p = placerSuite(s.barres, { ...cadre, cotes: s.cotes }), t = tenirSuite(reserve, s, p);
    return { nom: s.nom, total: s.barres.length, barres: p.barres, dessus: t.dessus, hauteur: t.dessus + t.dessous };
  }));
  const titreSuite = (b) => titre({ ...b, nom: b.entier });

  const lignesEvenements = $derived(deplie(":evenements", true) ? 3 : 1);
  const evenements = $derived.by(() => {
    if (!f || !largeur) return null;
    const p = placerEvenements(f.evenements, { ...cadre, lignes: lignesEvenements }), t = tenirEvenements(reserve, p);
    return { ...p, lignes: t.hauteur, place: t.hauteur * 20 + 4 + t.comptes * 20 };
  });

  // une ligne par modèle, toujours les mêmes et dans le même ordre : d'abord celui qui a le plus de barres au départ
  const groupes = $derived.by(() => {
    if (!f || !largeur) return [];
    const auDepart = (liste) => liste.filter((d) => d.a1 >= f.axe.de && d.a0 <= f.axe.a).length;
    return Object.entries(Object.groupBy(f.durees, (d) => d.type))
      .sort((p, q) => auDepart(q[1]) - auDepart(p[1]) || p[0].localeCompare(q[0], "fr"))
      .map(([type, liste]) => {
        const g = placerBarres(liste, { ...cadre, deplie: deplie(type) });
        const lignes = tenir(reserve, `${type}|lignes`, Math.max(1, g.lignes));
        return { type, ...g, place: lignes * 21 + (tenir(reserve, `${type}|traits`, g.restes.length ? 1 : 0) ? 10 : 4) };
      });
  });

  // années repères : un pas rond pour une dizaine de graduations (du mois au millénaire), dans le calendrier
  // choisi en haut de l'écran (ses années rondes, placées à leur vraie date)
  const PAS = [1 / 12, 1 / 4, 1 / 2, 1, 2, 5, 10, 20, 25, 50, 100, 200, 250, 500, 1000, 2000, 5000, 10000];
  function reperes(de, a, combien, max) {
    const brut = (a - de) / combien;
    const pas = PAS.find((p) => p >= brut) ?? 10 ** Math.ceil(Math.log10(brut));
    const autre = reperesDansLeCalendrierActif(de, a, pas, max);
    if (autre) return autre;
    const res = [];
    for (let y = Math.ceil(de / pas) * pas; y <= a && res.length < max; y += pas) res.push({ y, texte: dateDe(y, pas < 1) });
    return res;
  }
  const graduations = $derived(f?.axe ? reperes(vue.de, vue.a, 10, 40) : []);
  // événements sans place, comptés par demi-graduation (jamais trop étroite pour son « +12 »)
  const comptes = $derived.by(() => {
    if (!evenements?.restes.length) return [];
    const g = graduations.map((r) => r.y);
    const bornes = [vue.de];
    for (const b of g.flatMap((y, i) => (i + 1 < g.length ? [y, (y + g[i + 1]) / 2] : [y])))
      if (x(b) - x(bornes.at(-1)) >= 40 && largeur - x(b) >= 40) bornes.push(b);
    return compter(evenements.restes, [...bornes, vue.a]);
  });
  // la frise elle-même garde la hauteur de ses lignes à l'ouverture : elle n'est remesurée que si on déplie ou replie
  // une ligne, ouvre l'aide, revient au départ ou change la taille de la fenêtre (jamais en se déplaçant)
  let fige = $state(null), largeurFenetre = $state(0);
  $effect(() => {
    void [f, largeur > 0, polices, aide, replie, departs, largeurFenetre, JSON.stringify(choixLignes)];
    fige = null;
    tick().then(() => (fige = dock && !replie && f?.axe ? dock.scrollHeight + dock.offsetHeight - dock.clientHeight : null));
  });
  const zoomerSur = (c) => { if (!aGlisse) vue = bornerVue(c.de - (c.a - c.de) * 0.05, c.a + (c.a - c.de) * 0.05); };
  // une position sur l'axe (années) → date lisible, au mois près quand on est assez zoomé
  const dateDe = (y, auMois) => {
    const an = Math.floor(y + 1e-9);
    if (!auMois) return dateFr(String(an));
    const mois = Math.min(12, Math.floor((y - an) * 12 + 1e-6) + 1);
    return dateFr(`${an}-${String(mois).padStart(2, "0")}`);
  };

  const titre = (b) => `${b.nom} (${b.type})\n${dateFr(b.debut)}${b.ponctuel ? "" : " – "}${b.ponctuel ? "" : b.en_cours ? "en cours" : b.fin ? dateFr(b.fin) : "fin inconnue"}`;
  const titreEvenement = (e) => `${e.nom} (${e.type})\n${dateFr(e.date)}`;

  // --- molette : zoom ; Maj + molette : gauche/droite ; Ctrl + molette : haut/bas ; glisser : se déplacer ---
  const piste = () => corps?.querySelector(".frise-piste");
  const anneeA = (clientX) => {
    const r = piste()?.getBoundingClientRect();
    return r ? vue.de + ((clientX - r.left) / r.width) * etendue : null;
  };
  const bornerVue = (de, a) => {
    const lim = f?.etendue ?? f?.axe;
    const total = lim ? lim.a - lim.de : a - de;
    const largeur = Math.min(Math.max(a - de, 1 / 24), total);  // au plus près : deux semaines
    if (lim) de = Math.min(Math.max(de, lim.de), lim.a - largeur);
    return { de, a: de + largeur };
  };
  function zoomer(e) {
    if (!f?.axe) return;
    e.preventDefault();  // pas de défilement de la page, ni du zoom du navigateur (Ctrl + molette)
    if (e.ctrlKey) {  // haut ou bas de la frise
      if (dock) dock.scrollTop += e.deltaY || e.deltaX;
      return;
    }
    const lateral = e.shiftKey ? e.deltaX || e.deltaY : Math.abs(e.deltaX) > Math.abs(e.deltaY) ? e.deltaX : 0;
    if (lateral) {  // gauche ou droite (Maj + molette, ou pavé tactile)
      const largeur = piste()?.getBoundingClientRect().width || 1;
      const d = (lateral / largeur) * etendue;
      vue = bornerVue(vue.de + d, vue.a + d);
      return;
    }
    const centre = anneeA(e.clientX) ?? (vue.de + vue.a) / 2;
    const k = Math.exp(Math.max(-1, Math.min(1, e.deltaY * 0.0015)));
    vue = bornerVue(centre - (centre - vue.de) * k, centre + (vue.a - centre) * k);
  }
  $effect(() => {
    const el = corps;
    if (!el) return;
    el.addEventListener("wheel", zoomer, { passive: false });
    return () => el.removeEventListener("wheel", zoomer);
  });

  let glisse = $state(null);  // { x, de, a } au début d'un glissement
  let aGlisse = false;        // un glissement vient d'avoir lieu : le clic qui suit n'ouvre pas de fiche
  function appuyer(e) {
    if (e.button !== 0) return;
    glisse = { x: e.clientX, de: vue.de, a: vue.a };
    aGlisse = false;
  }
  function bouger(e) {
    const a = anneeA(e.clientX);
    curseur = a >= vue.de && a <= vue.a ? a : null;  // null : sur les noms des lignes
    if (!glisse) return;
    const r = piste()?.getBoundingClientRect();
    if (!r) return;
    const dx = e.clientX - glisse.x;
    if (Math.abs(dx) > 3) aGlisse = true;
    if (aGlisse) {
      const decalage = (dx / r.width) * (glisse.a - glisse.de);
      vue = bornerVue(glisse.de - decalage, glisse.a - decalage);
    }
  }
  const lacher = () => (glisse = null);
  const ouvrir = (fid) => { if (!aGlisse) aller("objet", fid); };

  // mini-frise : toute l'étendue, la partie visible encadrée ; un clic (ou un glissement) y déplace la vue
  const lim = $derived(f?.etendue ?? f?.axe ?? { de: 0, a: 1 });
  const finAujourdhui = $derived(Math.abs(lim.a - new Date().getFullYear()) < (lim.a - lim.de) * 0.05);
  const posMini = (a) => ((a - lim.de) / Math.max(lim.a - lim.de, 1e-6)) * 100;
  let surMini = false;
  function viserMini(e) {
    const r = mini?.getBoundingClientRect();
    if (!r) return;
    const centre = lim.de + ((e.clientX - r.left) / r.width) * (lim.a - lim.de);
    vue = bornerVue(centre - etendue / 2, centre + etendue / 2);
  }
  // molette sur la mini-frise : vers la gauche ou la droite
  function defilerMini(e) {
    if (!f?.axe || !mini) return;
    e.preventDefault();
    const delta = Math.abs(e.deltaX) > Math.abs(e.deltaY) ? e.deltaX : e.deltaY;
    const d = (delta / (mini.getBoundingClientRect().width || 1)) * (lim.a - lim.de);
    vue = bornerVue(vue.de + d, vue.a + d);
  }
  $effect(() => {
    const el = mini;
    if (!el) return;
    el.addEventListener("wheel", defilerMini, { passive: false });
    return () => el.removeEventListener("wheel", defilerMini);
  });

  // --- trait vertical qui suit la souris ---
  const bulle = $derived.by(() => {
    if (curseur === null || !f?.axe || glisse) return null;
    const morceaux = [dateDe(curseur, etendue < 30)];
    for (const b of f.blocs.filter((b) => b.voie === 0 && b.a0 <= curseur && curseur <= b.a1)) {
      const ans = Math.floor(curseur - b.a0);
      morceaux.push(`${b.nom} : ${ans < 1 ? "moins d'un an" : ans === 1 ? "1 an" : ans + " ans"}`);
    }
    const seuil = etendue / 100;  // événement à moins de 1 % de la largeur
    const proche = f.evenements.reduce((m, e) => (Math.abs(e.a - curseur) < Math.abs((m?.a ?? Infinity) - curseur) ? e : m), null);
    if (proche && Math.abs(proche.a - curseur) <= seuil) morceaux.push(`${proche.nom} (${dateFr(proche.date)})`);
    return morceaux.join(" · ");
  });
</script>

{#snippet etiquette(nom, nombre, ligne, dOrigine = false, fermee = true)}
  <div class="frise-etiquette">
    {#if ligne}
      <button class="frise-deplier" onclick={() => basculerLigne(ligne, dOrigine)} aria-expanded={deplie(ligne, dOrigine)}
        title={deplie(ligne, dOrigine) ? `${nom} : replier` : `${nom} : déplier`}>
        <i>{fermee ? "▸" : "▾"}</i><span>{nom}</span><small>{nombre}</small></button>
    {:else}<span>{nom}</span>{#if nombre}<small>{nombre}</small>{/if}{/if}
  </div>
{/snippet}

<svelte:window bind:innerWidth={largeurFenetre} />
<section class="frise-dock" bind:this={dock} bind:offsetHeight={hauteurDock} class:masquee={replie} style:--frise-tete={hauteurTete + "px"}
  style:height={fige !== null && !replie ? fige + "px" : null} style:max-height={hauteur !== null && !replie ? hauteur + "px" : null} aria-label="Frise du temps">
  {#if !replie}
    <div class="frise-bord" role="separator" aria-orientation="horizontal" aria-label="Hauteur de la frise"
      title="Glisser pour agrandir ou réduire la frise (jusqu'à la moitié de l'écran) ; double-clic : hauteur d'origine"
      onpointerdown={tirerBord} onpointermove={bougerBord} onpointerup={lacherBord} onpointercancel={lacherBord}
      ondblclick={bordParDefaut}></div>
  {/if}
  <div class="frise-tete" bind:clientHeight={hauteurTete}>
    <div class="frise-titre"><b>Frise{f ? " : " + f.nom : ""}</b>
      {#if vide}
        {#if id && f}<span class="discret">aucune date pour cette fiche ni pour ce qui lui est lié</span>{/if}
      {:else if f?.axe && !erreur && !masquee}
        <span class="discret">{dateDe(lim.de, false)}</span>
        <!-- svelte-ignore a11y_no_static_element_interactions -->
        <div class="frise-mini" bind:this={mini} title="Toute la frise : cliquer pour y aller"
             onpointerdown={(e) => { surMini = true; viserMini(e); }} onpointermove={(e) => surMini && viserMini(e)}
             onpointerup={() => (surMini = false)} onpointerleave={() => (surMini = false)}>
          {#each f.blocs.filter((b) => b.voie === 0) as b, i (b.id)}
            <i class:alterne={i % 2} style:left={posMini(b.a0) + "%"} style:width={Math.max(posMini(b.a1) - posMini(b.a0), 0.2) + "%"}></i>
          {/each}
          <div class="frise-fenetre" style:left={posMini(vue.de) + "%"} style:width={Math.max(posMini(vue.a) - posMini(vue.de), 0.5) + "%"}></div>
        </div>
        <span class="discret">{finAujourdhui ? "aujourd'hui" : dateDe(lim.a, false)}</span>
        <button onclick={() => { vue = { ...f.axe }; departs += 1; }}>Vue de départ</button>
        <button onclick={() => (vue = { ...f.etendue })}>Tout voir</button>
        <button onclick={() => (aide = !aide)} aria-expanded={aide} title="Comment lire la frise et s'y déplacer">?</button>
      {/if}
      <button class="frise-masquer" onclick={basculer} aria-expanded={!replie} disabled={vide}
        title={vide ? "Rien de daté à montrer" : masquee ? "Afficher la frise" : "Masquer la frise"}>{replie ? "▴ Afficher" : "▾ Masquer"}</button>
    </div>
    {#if aide && !replie}
      <p class="frise-aide discret">Molette : zoomer · Maj + molette ou glisser : gauche/droite · Ctrl + molette : haut/bas ·
        clic sur un élément : ouvrir sa fiche · clic sur le nom d'une ligne : la déplier.<br>
        <span class="frise-point passage"></span> ouvre ou ferme une fiche de la lignée ·
        <span class="frise-point"></span> autre événement · <span class="frise-compte">+12</span> événements sans place
        pour leur nom (un clic zoome dessus) · trait fin : barre sans place pour son nom.</p>
    {/if}
  </div>
  {#if replie}
  {:else if erreur}
    <p class="erreur">Frise : {erreur}</p>
  {:else if f?.axe}
    <!-- svelte-ignore a11y_no_static_element_interactions -->
    <div class="frise-corps" class:glisse={!!glisse} bind:this={corps} onpointerdown={appuyer} onpointermove={bouger}
         onpointerup={lacher} onpointerleave={() => { lacher(); curseur = null; }}>
      <div class="frise-reperes">
        {#each graduations as g (g.y)}<div class="frise-repere" style:left={x(g.y) + "px"}></div>{/each}
      </div>
      <div class="frise-ligne frise-axe">
        {@render etiquette("")}
        <div class="frise-piste" bind:clientWidth={largeur}>
          {#each graduations as g (g.y)}<span style:left={Math.max(24, Math.min(x(g.y), largeur - 24)) + "px"}>{g.texte}</span>{/each}
          {#if bulle !== null}<span class="frise-bulle" style:left={`clamp(15%, ${x(curseur)}px, 85%)`}>{bulle}</span>{/if}
        </div>
      </div>
      {#if f.periodes.length}
        <div class="frise-ligne">
          {@render etiquette("Périodes", periodesVues.length, ":periodes", false, !deplie(":periodes"))}
          <div class="frise-piste" style:height={lignesPeriodes.length * 22 + 2 + "px"}>
            {#each lignesPeriodes as ligne, i (i)}
              {#each ligne as p, k (p.id)}
                {@const g = Math.max(0, x(p.a0))}
                {@const place = (k + 1 < ligne.length ? x(ligne[k + 1].a0) : largeur) - g}
                <button class="frise-periode" style:left={g + "px"} style:top={i * 22 + 2 + "px"} style:width={Math.max(2, place) + "px"}
                        title={titre(p)} onclick={() => ouvrir(p.id)}>{place > 60 ? courts.get(p.id) : ""}</button>
              {/each}
            {/each}
          </div>
        </div>
      {/if}
      {#if lignee && f.blocs.length}
        <div class="frise-ligne">
          {#if f.blocs.length > 1}{@render etiquette("Lignée", lignee.total, ":lignee", false, lignee.caches > 0)}
          {:else}{@render etiquette("Fiche")}{/if}
          <div class="frise-piste" style:height={lignee.hauteur + 8 + "px"}>
            <div class="frise-lignee" style:top={lignee.decalage + 4 + "px"}>
              <svg aria-hidden="true">
                {#each lignee.virages as v, i (v.de + v.vers)}
                  <linearGradient id={"frise-virage-" + i} gradientUnits="userSpaceOnUse" x1={v.x0} x2={v.x1} y1="0" y2="0">
                    <stop offset="0" class:ouverte={v.de === f.id}></stop><stop offset="1" class:ouverte={v.vers === f.id}></stop>
                  </linearGradient>
                  <path d={v.chemin} fill={`url(#frise-virage-${i})`}></path>
                {/each}
              </svg>
              {#each lignee.barres as l (l.b.id)}
                <button class="frise-bloc" class:ouverte={l.b.ouverte} class:interlude={l.b.interlude} class:sans-fin={l.b.fin_inconnue}
                        class:suite-gauche={l.jointure === "gauche"} class:suite-droite={l.jointure === "droite"} aria-label={l.b.nom}
                        style:left={l.x0 + "px"} style:top={l.y - BARRE / 2 + "px"} style:width={l.x1 - l.x0 + "px"} style:height={BARRE + "px"}
                        title={titre(l.b)} onclick={() => ouvrir(l.b.id)}></button>
              {/each}
              {#each lignee.barres.filter((l) => l.texte) as l (l.b.id)}
                <button class="frise-nom" class:ouverte={l.b.ouverte} tabindex="-1" style:left={l.texte.x + "px"} style:top={l.texte.y - 9 + "px"}
                        style:max-width={l.texte.l + 2 + "px"} title={titre(l.b)} onclick={() => ouvrir(l.b.id)}>{l.b.nom}</button>
              {/each}
            </div>
          </div>
        </div>
      {/if}
      {#each suites as s (s.nom)}
        <div class="frise-ligne">
          {@render etiquette(s.nom, s.total)}
          <div class="frise-piste" style:height={s.hauteur + 8 + "px"}>
            <div class="frise-lignee" style:top={s.dessus + 4 + "px"}>
              {#each s.barres as p (p.b.id)}
                <button class="frise-bloc suite" class:dessus={p.b.voie > 0} class:statut={p.b.rang != null} class:sans-fin={p.b.fin_inconnue}
                        style:--rang={p.b.rang} style:left={p.x0 + "px"} style:top={p.y - BARRE / 2 + "px"} style:width={p.x1 - p.x0 + "px"}
                        style:height={BARRE + "px"} aria-label={p.b.entier} title={titreSuite(p.b)} onclick={() => ouvrir(p.b.id)}></button>
                {#if p.texte?.trait}<i class="frise-rappel" style:left={p.x0 + 1 + "px"} style:top={Math.min(p.y, p.texte.y) + 9 + "px"}
                    style:height={Math.abs(p.y - p.texte.y) - 18 + "px"}></i>{/if}
                {#if p.texte}<button class="frise-nom" tabindex="-1" style:left={p.texte.x + "px"} style:top={p.texte.y - 9 + "px"}
                        style:max-width={p.texte.l + 2 + "px"} title={titreSuite(p.b)} onclick={() => ouvrir(p.b.id)}>{p.b.nom}</button>{/if}
              {/each}
            </div>
          </div>
        </div>
      {/each}
      {#if evenements && f.evenements.length}
        <div class="frise-ligne">
          {@render etiquette("Événements", evenements.poses.length + evenements.restes.length, ":evenements", true, !deplie(":evenements", true))}
          <div class="frise-piste" style:height={evenements.place + "px"}>
            {#each evenements.poses as p (p.e.id)}
              <button class="frise-point" class:passage={p.e.passage} style:left={p.x - 4 + "px"} style:top={p.ligne * 20 + 8 + "px"}
                      title={titreEvenement(p.e)} aria-label={p.e.nom} onclick={() => ouvrir(p.e.id)}></button>
              <button class="frise-nom" tabindex="-1" style:left={p.texte + "px"} style:top={p.ligne * 20 + 3 + "px"} style:max-width={p.l + 2 + "px"}
                      title={titreEvenement(p.e)} onclick={() => ouvrir(p.e.id)}>{p.e.nom}</button>
            {/each}
            {#each comptes as c (c.de)}
              <button class="frise-compte" style:left={(x(c.de) + x(c.a)) / 2 + "px"} style:top={evenements.lignes * 20 + 4 + "px"}
                      title={`${c.n} événement${c.n > 1 ? "s" : ""} de plus ici : cliquer pour zoomer`} onclick={() => zoomerSur(c)}>+{c.n}</button>
            {/each}
          </div>
        </div>
      {/if}
      {#each groupes as g (g.type)}
        <div class="frise-ligne">
          {@render etiquette(g.type, g.total, g.type, false, !deplie(g.type))}
          <div class="frise-piste" style:height={g.place + "px"}>
            {#each g.poses as p (p.b.id)}
              <button class="frise-duree" style:left={p.x0 + "px"} style:top={p.ligne * 21 + 2 + "px"} style:width={p.x1 - p.x0 + "px"}
                      title={titre(p.b)} aria-label={p.b.nom} onclick={() => ouvrir(p.b.id)}></button>
              {#if p.texte}<button class="frise-nom" tabindex="-1" style:left={p.texte.x + "px"} style:top={p.ligne * 21 + 2 + "px"}
                      style:max-width={p.texte.l + 2 + "px"} title={titre(p.b)} onclick={() => ouvrir(p.b.id)}>{p.b.nom}</button>{/if}
            {/each}
            {#each g.restes as p (p.b.id)}
              <button class="frise-duree fine" style:left={p.x0 + "px"} style:width={p.x1 - p.x0 + "px"} title={titre(p.b)}
                      aria-label={p.b.nom} onclick={() => ouvrir(p.b.id)}></button>
            {/each}
          </div>
        </div>
      {/each}
      {#if bulle !== null}<div class="frise-reperes"><div class="frise-curseur" style:left={x(curseur) + "px"}></div></div>{/if}
    </div>
  {/if}
</section>
