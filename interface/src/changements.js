// La base a changé (Kothor, 18/12) : chaque enregistrement le dit au reste de l'interface ; la page principale et
// l'aperçu à droite rechargent alors leurs données sur place (même défilement, mêmes plis), EN GARDANT ce qui
// n'est pas encore enregistré (Kothor : « recharger et mettre à jour tout en gardant les informations pas encore
// enregistrées »). La barre de gauche (comptes, corbeille, état) écoute le même signal.
const SIGNAL = "omnipotent:change";

// origine : la page qui vient d'enregistrer (elle a déjà ses données à jour : elle ne se recharge pas)
export function annoncerChangement(origine = null) {
  window.dispatchEvent(new CustomEvent(SIGNAL, { detail: { origine } }));
}

// À appeler dans un $effect : recharger() à chaque changement venu d'ailleurs ; renvoie de quoi arrêter d'écouter.
export function suivreChangements(moi, recharger) {
  const f = (e) => { if (!moi || e.detail?.origine !== moi) recharger(); };
  window.addEventListener(SIGNAL, f);
  return () => window.removeEventListener(SIGNAL, f);
}

// Fiche en mode Modifier rechargée : chaque valeur du formulaire que la personne n'a pas touchée prend la valeur
// enregistrée nouvelle ; une valeur touchée est gardée. Les ajouts et retraits (classements, liens, alias…) sont
// des listes à part, gardées telles quelles. convertir(code, valeur) : écriture de la date dans le calendrier choisi.
export function reprendreFormulaire(form, avant, apres, convertir = (code, v) => v) {
  if (form.nom === (avant.noms[0]?.texte ?? "")) form.nom = apres.noms[0]?.texte ?? "";
  for (const [cle, prop] of [["etat", "etat_redaction"], ["statut", "statut_canonique"], ["note", "note"]])
    if (form[cle] === avant[prop]) form[cle] = apres[prop];
  const valeurs = (x) => Object.fromEntries(x.champs.map((c) => [c.champ, c.valeur]));
  const va = valeurs(avant), vb = valeurs(apres);
  for (const k of new Set([...Object.keys(va), ...Object.keys(vb), ...Object.keys(form.champs)])) {
    const initial = k in form.initiaux ? form.initiaux[k] : va[k];
    if ((form.champs[k] ?? "") !== (initial ?? "")) continue;  // touchée : gardée
    const v = convertir(k, vb[k]);
    form.champs[k] = v;
    if (k in form.initiaux) form.initiaux[k] = v;
  }
  return form;
}
