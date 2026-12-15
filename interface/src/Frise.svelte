<script>
  // Frise du temps, en bas de l'écran, toujours ouverte : l'histoire de la dernière fiche ouverte (sa lignée,
  // ses périodes en bandes de fond, ses durées sur une ligne par modèle, ses événements ; calculée par le
  // serveur, voir omnipotent/edition/frise.py). Elle reste affichée sur les autres pages et suit la fiche
  // suivante. Molette : zoom ; Maj + molette (ou glisser) : vers la gauche ou la droite ; Ctrl + molette : vers le
  // haut ou le bas de la frise ; la mini-frise du haut montre tout
  // et la partie visible ; les dates sont en haut et en bas. Un trait vertical suit la souris : date, durée écoulée, événement le plus proche.
  // Un clic sur un bloc ou un trait ouvre la fiche. Le bord du haut se glisse pour changer la hauteur de la
  // frise, jusqu'à la moitié de l'écran (gardée d'une fois sur l'autre ; double-clic : hauteur d'origine). Le
  // bouton en haut à droite la masque (seule la ligne du titre reste) ou la réaffiche ; ce choix est gardé.
  // Une fiche sans aucune date (ni elle ni ce qui lui est lié) ne vide pas la frise : elle garde la dernière
  // fiche datée (gardée aussi d'une fois sur l'autre) et le dit sur la ligne du titre.
  import { api } from "./api.js";
  import { aller } from "./route.svelte.js";
  import { dateFr } from "./format.js";
  import { reperesDansLeCalendrierActif } from "./calendriers.js";

  let { id } = $props();
  let f = $state(null);
  let erreur = $state("");
  let vue = $state({ de: 0, a: 1 });  // partie visible de l'axe du temps (en années)
  let corps = $state(null), mini = $state(null), dock = $state(null);
  let hauteurTete = $state(24), hauteurMini = $state(34);  // hauteur de la ligne du titre : la ligne des dates du haut reste juste dessous
  let curseur = $state(null);         // position de la souris, en années (null : hors de la frise)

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
  function borner(h) { return Math.round(Math.min(Math.max(h, HAUTEUR_MIN), window.innerHeight * HAUTEUR_MAX)); }

  const CLE_MASQUEE = "omnipotent:frise-masquee";
  let masquee = $state(localStorage.getItem(CLE_MASQUEE) === "1");
  function basculer() {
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

  const CLE_DATEE = "omnipotent:frise-datee";  // dernière fiche qui avait des dates
  let sansDate = $state("");  // nom de la fiche ouverte qui n'a pas de date (la frise garde la précédente)
  const montrer = (r) => {
    f = r;
    if (r.axe) vue = { ...r.axe };
  };
  async function charger(ici) {
    try {
      const r = await api.frise(ici);
      if (id !== ici) return;
      if (r.axe) {
        montrer(r);
        sansDate = "";
        localStorage.setItem(CLE_DATEE, ici);
        return;
      }
      if (f?.axe) {  // une frise est déjà affichée : on la garde
        sansDate = r.nom;
        return;
      }
      const avant = localStorage.getItem(CLE_DATEE);  // rien d'affiché : reprendre la dernière fiche datée
      if (avant && avant !== ici) {
        const r2 = await api.frise(avant).catch(() => null);
        if (id !== ici) return;
        if (r2?.axe) {
          montrer(r2);
          sansDate = r.nom;
          return;
        }
      }
      montrer(r);
      sansDate = "";
    } catch (e) {
      erreur = e.message;
    }
  }
  $effect(() => {
    const ici = id;
    if (!ici) return;
    erreur = "";
    charger(ici);
  });

  const etendue = $derived(Math.max(vue.a - vue.de, 1e-6));
  const pos = (a) => ((a - vue.de) / etendue) * 100;
  // un bloc à l'écran : coupé aux bords de la partie visible ; null s'il est entièrement dehors
  const place = (a0, a1) => {
    if (a1 < vue.de || a0 > vue.a) return null;
    const g = Math.max(pos(a0), -1), d = Math.min(pos(a1), 101);
    const largeur = Math.max(d - g, 0.2);
    return { left: g + "%", width: largeur + "%", texte: largeur > 2 };  // trop étroit : sans texte (nom au survol)
  };

  const voies = (elements) => {
    const n = elements.length ? Math.max(0, ...elements.map((e) => e.voie ?? 0)) + 1 : 0;
    return Array.from({ length: n }, (_, i) => elements.filter((e) => e.voie === i));
  };
  const lignee = $derived(f ? voies(f.blocs) : []);
  const periodes = $derived(f ? voies(f.periodes ?? []) : []);
  // une ligne (ou plusieurs, si elles se chevauchent) par modèle, dans l'ordre où le serveur les range
  const groupes = $derived.by(() => {
    if (!f) return [];
    const parType = new Map();
    for (const d of f.durees) (parType.get(d.type) ?? parType.set(d.type, []).get(d.type)).push(d);
    return [...parType].map(([type, liste]) => ({ type, voies: voies(liste) }));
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
  // une position sur l'axe (années) → date lisible, au mois près quand on est assez zoomé
  const dateDe = (y, auMois) => {
    const an = Math.floor(y + 1e-9);
    if (!auMois) return dateFr(String(an));
    const mois = Math.min(12, Math.floor((y - an) * 12 + 1e-6) + 1);
    return dateFr(`${an}-${String(mois).padStart(2, "0")}`);
  };

  const an = (texte) => (texte ? dateFr(/^-?\d+/.exec(texte)?.[0] ?? texte) : "");
  const bornes = (b) => `${an(b.debut)} – ${b.en_cours ? "aujourd'hui" : b.fin ? an(b.fin) : "?"}`;
  const titre = (b) => `${b.nom} (${b.type})\n${dateFr(b.debut)} – ${b.en_cours ? "en cours" : b.fin ? dateFr(b.fin) : "fin inconnue"}`;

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
    curseur = anneeA(e.clientX);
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
  const posMini = (a) => ((a - lim.de) / Math.max(lim.a - lim.de, 1e-6)) * 100;
  let surMini = false;
  function viserMini(e) {
    const r = mini?.getBoundingClientRect();
    if (!r) return;
    const centre = lim.de + ((e.clientX - r.left) / r.width) * (lim.a - lim.de);
    vue = bornerVue(centre - etendue / 2, centre + etendue / 2);
  }
  const graduationsMini = $derived(reperes(lim.de, lim.a, 8, 20));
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

<section class="frise-dock" bind:this={dock} class:masquee style:--frise-tete={hauteurTete + "px"} style:--frise-mini={hauteurMini + "px"}
  style:height={hauteur !== null && !masquee ? hauteur + "px" : null} aria-label="Frise du temps">
  {#if !masquee}
    <div class="frise-bord" role="separator" aria-orientation="horizontal" aria-label="Hauteur de la frise"
      title="Glisser pour agrandir ou réduire la frise (jusqu'à la moitié de l'écran) ; double-clic : hauteur d'origine"
      onpointerdown={tirerBord} onpointermove={bougerBord} onpointerup={lacherBord} onpointercancel={lacherBord}
      ondblclick={bordParDefaut}></div>
  {/if}
  <div class="frise-tete" bind:clientHeight={hauteurTete}><b>Frise{f ? " : " + f.nom : ""}</b>
    {#if f && !erreur && !masquee}
      {#if f.axe}
        {#if !sansDate}<span class="discret">molette : zoomer · Maj + molette ou glisser : gauche/droite · Ctrl + molette : haut/bas</span>{/if}
        <button class="lien" onclick={() => (vue = { ...f.axe })}>Vue de départ</button>
        {#if f.etendue}<button class="lien" onclick={() => (vue = { ...f.etendue })}>Tout voir</button>{/if}
        {#if sansDate}<span class="discret frise-garde">« {sansDate} » n'a pas de date : la frise garde la dernière fiche datée</span>{/if}
      {:else}<span class="discret">aucune date pour cette fiche ni pour ce qui lui est lié</span>{/if}
    {/if}
    <button class="frise-masquer" onclick={basculer} aria-expanded={!masquee}
      title={masquee ? "Afficher la frise" : "Masquer la frise"}>{masquee ? "▴ Afficher" : "▾ Masquer"}</button>
  </div>
  {#if masquee}
  {:else if erreur}
    <p class="erreur">Frise : {erreur}</p>
  {:else if f}
    {#if f.axe}
      <div class="frise-mini-ligne" bind:clientHeight={hauteurMini}>
        <span class="frise-etiquette"></span>
        <!-- svelte-ignore a11y_no_static_element_interactions -->
        <div class="frise-mini" bind:this={mini} title="Toute la frise : cliquer pour y aller"
             onpointerdown={(e) => { surMini = true; viserMini(e); }} onpointermove={(e) => surMini && viserMini(e)}
             onpointerup={() => (surMini = false)} onpointerleave={() => (surMini = false)}>
          {#each f.blocs.filter((b) => b.voie === 0) as b, i (b.id)}
            <i class:alterne={i % 2} style:left={posMini(b.a0) + "%"} style:width={Math.max(posMini(b.a1) - posMini(b.a0), 0.2) + "%"}></i>
          {/each}
          <div class="frise-fenetre" style:left={posMini(vue.de) + "%"} style:width={Math.max(posMini(vue.a) - posMini(vue.de), 0.5) + "%"}></div>
          {#each graduationsMini as g (g.y)}<span style:left={posMini(g.y) + "%"}>{g.texte}</span>{/each}
        </div>
      </div>
      <!-- svelte-ignore a11y_no_static_element_interactions -->
      <div class="frise-corps" class:glisse={!!glisse} bind:this={corps} onpointerdown={appuyer} onpointermove={bouger}
           onpointerup={lacher} onpointerleave={() => { lacher(); curseur = null; }}>
        <div class="frise-reperes">
          {#each graduations as g (g.y)}<div class="frise-repere" style:left={pos(g.y) + "%"}></div>{/each}
          {#each periodes[0] ?? [] as p, j (p.id)}
            {@const ici = place(p.a0, p.a1)}
            {#if ici}<div class="frise-bande" class:alterne={j % 2} style:left={ici.left} style:width={ici.width}></div>{/if}
          {/each}
          {#if bulle !== null}<div class="frise-curseur" style:left={pos(curseur) + "%"}></div>{/if}
        </div>
        <div class="frise-voie frise-axe frise-axe-haut">
          <span class="frise-etiquette"></span>
          <div class="frise-piste">
            {#each graduations as g (g.y)}<span style:left={pos(g.y) + "%"}>{g.texte}</span>{/each}
          </div>
        </div>
        <div class="frise-voie frise-ligne-bulle">
          <span class="frise-etiquette"></span>
          <div class="frise-piste">{#if bulle !== null}<span class="frise-bulle" style:left={`clamp(15%, ${pos(curseur)}%, 85%)`}>{bulle}</span>{/if}</div>
        </div>
        {#each periodes as voie, i (i)}
          <div class="frise-voie fine">
            <span class="frise-etiquette">{i === 0 ? "Périodes" : ""}</span>
            <div class="frise-piste">
              {#each voie as p (p.id)}
                {@const ici = place(p.a0, p.a1)}
                {#if ici}<button class="frise-periode" style:left={ici.left} style:width={ici.width} title={titre(p)}
                                 onclick={() => ouvrir(p.id)}>{ici.texte ? p.nom : ""}</button>{/if}
              {/each}
            </div>
          </div>
        {/each}
        {#each lignee as voie, i (i)}
          <div class="frise-voie" class:mince={i > 0}>
            <span class="frise-etiquette">{i === 0 ? (f.blocs.length > 1 ? "Lignée" : "Fiche") : ""}</span>
            <div class="frise-piste">
              {#each voie as b (b.id)}
                {@const ici = place(b.a0, b.a1)}
                {#if ici}
                  <button class="frise-bloc" class:alterne={f.blocs.indexOf(b) % 2} class:interlude={b.interlude}
                          class:ouverte={b.ouverte} class:coupe={b.a0 < vue.de} class:sans-fin={b.fin_inconnue}
                          style:left={ici.left} style:width={ici.width} title={titre(b)} onclick={() => ouvrir(b.id)}>
                    {#if ici.texte}{b.a0 < vue.de ? "← " : ""}{b.nom}{#if b.voie === 0}<small>{bornes(b)}</small>{/if}{/if}
                  </button>
                {/if}
              {/each}
            </div>
          </div>
        {/each}
        {#if f.evenements.length}
          <div class="frise-voie mince">
            <span class="frise-etiquette">Événements</span>
            <div class="frise-piste">
              {#each f.evenements as e (e.id)}
                {#if e.a >= vue.de && e.a <= vue.a}
                  <button class="frise-trait" class:passage={e.passage} style:left={pos(e.a) + "%"}
                          title={`${e.nom} (${e.type})\n${dateFr(e.date)}`} aria-label={e.nom}
                          onclick={() => ouvrir(e.id)}></button>
                {/if}
              {/each}
            </div>
          </div>
        {/if}
        {#each groupes as g (g.type)}
          {#each g.voies as voie, i (i)}
            <div class="frise-voie mince">
              <span class="frise-etiquette" title={g.type}>{i === 0 ? g.type : ""}</span>
              <div class="frise-piste">
                {#each voie as d (d.id)}
                  {@const ici = place(d.a0, d.a1)}
                  {#if ici}<button class="frise-bloc duree" style:left={ici.left} style:width={ici.width}
                                   title={titre(d)} onclick={() => ouvrir(d.id)}>{ici.texte ? d.nom : ""}</button>{/if}
                {/each}
              </div>
            </div>
          {/each}
        {/each}
        <div class="frise-voie frise-axe frise-axe-bas">
          <span class="frise-etiquette"></span>
          <div class="frise-piste">
            {#each graduations as g (g.y)}<span style:left={pos(g.y) + "%"}>{g.texte}</span>{/each}
          </div>
        </div>
      </div>
    {/if}
  {/if}
</section>
