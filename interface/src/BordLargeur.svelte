<script>
  // Bord à glisser pour élargir ou rétrécir une colonne (barre de gauche, aperçu de droite), comme le bord du haut
  // de la frise (Kothor, 17/12) : même geste, même trait au survol ; largeur gardée d'une fois sur l'autre dans le
  // navigateur ; double-clic : largeur d'origine. La largeur est posée dans une variable CSS de la page
  // (--largeur-barre, --largeur-apercu), que style.css borne aussi à la taille de la fenêtre.
  // cote : "gauche" (barre de gauche : vers la droite, plus large) ou "droite" (aperçu : vers la gauche, plus large).
  let { variable, cle, cote, min, max, libelle } = $props();

  let largeur = $state(lire());
  let tire = null;  // glissement en cours : { x, l } au départ
  function lire() {
    const l = Number(localStorage.getItem(cle));
    return l >= min ? l : null;
  }
  const RESTE = 480;  // largeur minimale de la page du milieu (même valeur dans style.css)
  // max : part de la largeur de la fenêtre ; plafond : ce que la page du milieu peut céder
  function borner(l, plafond = Infinity) {
    return Math.round(Math.max(Math.min(l, window.innerWidth * max, plafond), min));
  }
  $effect(() => {
    const racine = document.documentElement.style;
    if (largeur === null) racine.removeProperty(variable);
    else racine.setProperty(variable, largeur + "px");
  });

  function tirer(ev) {
    ev.preventDefault();
    ev.currentTarget.setPointerCapture(ev.pointerId);
    // largeur affichée au départ (celle de la page, déjà bornée à la fenêtre) : lue sur la place du bord
    const bord = ev.currentTarget.getBoundingClientRect(), cadre = ev.currentTarget.parentElement.getBoundingClientRect();
    const milieu = bord.left + bord.width / 2;
    const l = cote === "gauche" ? milieu - cadre.left : cadre.right - milieu;
    // la page du milieu garde au moins RESTE pixels : on ne lui prend que ce qu'elle a de plus
    const page = document.querySelector(".principal-zone")?.getBoundingClientRect().width ?? RESTE;
    tire = { x: ev.clientX, l, plafond: Math.max(l, l + page - RESTE) };
  }
  function bouger(ev) {
    if (!tire) return;
    const ecart = ev.clientX - tire.x;
    largeur = borner(tire.l + (cote === "gauche" ? ecart : -ecart), tire.plafond);
  }
  function lacher() {
    if (!tire) return;
    tire = null;
    if (largeur !== null) localStorage.setItem(cle, String(largeur));
  }
  function parDefaut() {
    largeur = null;
    localStorage.removeItem(cle);
  }
</script>

<div class="bord-largeur {cote}" role="separator" aria-orientation="vertical" aria-label={libelle}
  title="Glisser pour élargir ou rétrécir ; double-clic : largeur d'origine"
  onpointerdown={tirer} onpointermove={bouger} onpointerup={lacher} onpointercancel={lacher}
  ondblclick={parDefaut}></div>
