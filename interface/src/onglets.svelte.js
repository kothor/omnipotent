// Un seul onglet d'omnipotent qui marche : le premier ouvert. Il tient un verrou du navigateur (Web Locks,
// partagé entre les onglets de la même adresse) tant qu'il est ouvert ; un onglet ouvert ensuite (raccourci
// relancé…) attend ce verrou et affiche seulement « déjà ouvert dans un autre onglet ». Le navigateur rend le
// verrou quand l'onglet se ferme (même s'il plante) : l'onglet suivant prend alors le relais tout seul.
// Le premier onglet compte ceux qui attendent, pour dire qu'on peut les fermer.
const VERROU = "omnipotent:onglet-principal";

export const onglets = $state({ autres: 0 });

// Promesse : true si cet onglet est le premier (il garde la main), false s'il attend ; ``quandLibre`` est appelé
// quand le premier onglet se ferme et que celui-ci prend la main.
export function prendreLaMain(quandLibre) {
  if (!navigator.locks) return Promise.resolve(true);  // navigateur trop ancien : comme avant
  return new Promise((resoudre) => {
    navigator.locks.request(VERROU, { ifAvailable: true }, (verrou) => {
      if (verrou) { resoudre(true); return new Promise(() => {}); }  // gardé tant que l'onglet vit
      resoudre(false);
      navigator.locks.request(VERROU, () => { quandLibre(); return new Promise(() => {}); });
      return null;
    });
  });
}

// Dans le premier onglet : combien d'autres onglets d'omnipotent attendent (à fermer).
export function compterLesAutres() {
  if (!navigator.locks?.query) return;
  const compter = async () => {
    try {
      const q = await navigator.locks.query();
      onglets.autres = (q.pending ?? []).filter((v) => v.name === VERROU).length;
    } catch { /* rien : le bandeau ne s'affiche pas */ }
  };
  compter();
  setInterval(compter, 2000);
  document.addEventListener("visibilitychange", compter);
}
