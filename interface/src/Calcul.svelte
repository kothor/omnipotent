<script>
  // Réglage d'une valeur calculée de l'encart (ƒ) : ce que la formule lit (les entrées, avec leur règle dans le
  // modèle et quoi montrer si la fiche ne les a pas), le calcul (une formule de la petite langue, ou un calcul
  // écrit dans le programme : onglet « Code »), l'affichage et un aperçu sur de vraies fiches. Rien n'est
  // envoyé : « Valider » met la ligne en attente dans l'encart, comme le reste de l'écran (« Enregistrer »).
  // Deux tailles : dépliée sous sa ligne dans l'encart, ou en grand à la place de la page du modèle.
  import { api } from "./api.js";
  import { dateFr } from "./format.js";
  import { refEntree } from "./modeles.js";

  // ``etat`` : un réglage laissé en cours (Réduire, Agrandir), repris tel quel ; sinon celui de la ligne
  let { type, ligne = null, etat = null, proprietes = [], grand = false, envoi = false,
        valider, annuler, reduire, agrandir } = $props();

  const depart = etat ?? ligne?.calcul ?? ligne?.equivalent ?? { entrees: [], formule: "", forme: "auto" };
  let libelle = $state(etat?.libelle ?? ligne?.libelle ?? "Valeur calculée");
  let entrees = $state((depart.entrees ?? []).map((e) => ({ ...e })));
  let mode = $state(etat?.mode ?? (depart.code ? "code" : "formule"));
  let formule = $state(depart.formule ?? "");
  let code = $state(depart.code ?? "");
  let forme = $state(depart.forme ?? "auto");
  let max = $state(etat ? etat.max : (ligne?.max ?? ""));
  const enCours = () => JSON.parse(JSON.stringify({ libelle, entrees, mode, formule, code, forme, max }));
  let ajout = $state("");
  let aide = $state(null);
  let apercu = $state(null);
  let champFormule = $state(null);

  api.aideFormules().then((a) => { aide = a; if (!code && a.codes.length) code = mode === "code" ? a.codes[0].nom : ""; }).catch(() => {});

  const regle = (cle) => proprietes.find((p) => p.lien === cle)?.regle ?? "facultatif";
  const libelleDe = (cle) => proprietes.find((p) => p.lien === cle)?.libelle ?? cle;
  // les propriétés qu'on peut lire : pas les interdites, pas déjà en entrée
  const possibles = $derived(proprietes.filter((p) => p.regle !== "interdit" && !entrees.some((e) => e.cle === p.lien)));

  const calcul = $derived(mode === "code"
    ? { entrees, code, forme }
    : { entrees, formule, forme });

  // aperçu recalculé un peu après chaque changement
  let minuterie;
  $effect(() => {
    const corps = JSON.parse(JSON.stringify(calcul));
    clearTimeout(minuterie);
    minuterie = setTimeout(async () => {
      try { apercu = await api.apercuCalcul(type, corps); } catch (e) { apercu = { erreur: e.message, fiches: [] }; }
    }, 350);
    return () => clearTimeout(minuterie);
  });

  function ajouterEntree() {
    const p = proprietes.find((x) => x.lien === ajout);
    if (!p) return;
    let nom = p.libelle, n = 2;
    while (entrees.some((e) => e.nom === nom)) nom = `${p.libelle} ${n++}`;
    entrees = [...entrees, { nom, cle: p.lien, absente: "cacher" }];
    ajout = "";
  }
  const retirerEntree = (i) => { entrees = entrees.filter((_, j) => j !== i); };

  // un clic sur une aide l'écrit dans la formule, là où est le curseur
  function inserer(texte) {
    if (mode !== "formule") return;
    const c = champFormule;
    const a = c ? c.selectionStart : formule.length, b = c ? c.selectionEnd : formule.length;
    formule = formule.slice(0, a) + texte + formule.slice(b);
    requestAnimationFrame(() => { if (c) { c.focus(); c.selectionStart = c.selectionEnd = a + texte.length; } });
  }

  const absenteChoix = (e) => (e.absente?.startsWith("texte:") ? "texte" : e.absente || "cacher");
  function reglerAbsente(e, v) { e.absente = v === "texte" ? "texte:" : v; }
  const morceau = (m) => (m.date ? dateFr(m.texte) : m.texte);
  const valeurTexte = (v) => (v ?? []).map((l) => l.map(morceau).join(" · ")).join(" ; ");

  function ok() {
    const c = mode === "code" ? { entrees, code, forme } : { entrees, formule: formule.trim(), forme };
    valider(libelle.trim(), JSON.parse(JSON.stringify(c)), max === "" || max === null ? null : Number(max));
  }
</script>

<div class="reglage-calcul" class:grand>
  {#if grand}
    <div class="barre-calcul">
      <button onclick={annuler} title="Fermer sans garder les changements">← Retour au modèle</button>
      <button onclick={() => reduire(enCours())} title="Revenir au modèle, le réglage restant ouvert dans l'encart">⤡ Réduire</button>
      <span class="fx">ƒ</span>
      <input class="titre-calcul" bind:value={libelle} title="Nom de la ligne dans l'encart : cliquer pour le changer" />
    </div>
  {:else}
    <span class="actions-calcul">
      <button class="lien" onclick={() => reduire(enCours())} title="Replier (le réglage en cours est gardé jusqu'à Valider ou Annuler)">▴ Réduire</button>
      <button class="lien" onclick={() => agrandir(enCours())} title="Ouvrir en grand">⤢ Agrandir</button>
    </span>
  {/if}

  <div class="colonnes-calcul">
    <div>
      <span class="et">Entrées : ce que la formule lit</span>
      {#each entrees as e, i (i)}
        <div class="entree-calcul">
          <input class="nom-entree" bind:value={e.nom} title={`Nom dans la formule (propriété « ${libelleDe(e.cle)} »)`} />
          <span class={"pastille-regle " + regle(e.cle)}>{regle(e.cle)}</span>
          {#if regle(e.cle) === "obligatoire"}
            <span class="discret">absente : « à remplir »</span>
          {:else}
            <span class="discret">absente :</span>
            <select value={absenteChoix(e)} onchange={(ev) => reglerAbsente(e, ev.currentTarget.value)}>
              <option value="cacher">cacher la ligne</option>
              <option value="remplir">« à remplir »</option>
              <option value="texte">un texte…</option>
            </select>
            {#if absenteChoix(e) === "texte"}
              <input class="texte-absente" value={e.absente.slice(6)} placeholder="toujours active"
                     oninput={(ev) => (e.absente = "texte:" + ev.currentTarget.value)} />
            {/if}
          {/if}
          <button class="x" onclick={() => retirerEntree(i)} title="Retirer cette entrée">×</button>
        </div>
      {/each}
      <div class="ajout-entree">
        <select bind:value={ajout} onchange={ajouterEntree}>
          <option value="">+ Ajouter une entrée…</option>
          {#each possibles as p (p.lien)}<option value={p.lien}>{p.libelle} ({p.regle})</option>{/each}
        </select>
      </div>

      <span class="et">Calcul</span>
      <div class="onglets-calcul">
        <button class:actif={mode === "formule"} onclick={() => (mode = "formule")}>Formule</button>
        <button class:actif={mode === "code"} onclick={() => { mode = "code"; if (!code && aide?.codes.length) code = aide.codes[0].nom; }}>Code (cas complexes)</button>
      </div>
      {#if mode === "formule"}
        <textarea class="formule" rows={grand ? 3 : 2} bind:value={formule} bind:this={champFormule} spellcheck="false"
                  placeholder="durée(Naissance.date, Mort.date)"></textarea>
        <div class="aides">
          {#each entrees as e}<button class="aide entree" onclick={() => inserer(refEntree(e.nom))}>{e.nom}</button>{/each}
          <button class="aide entree" onclick={() => inserer("fiche")} title="la fiche elle-même">fiche</button>
          {#each aide?.proprietes ?? [] as p}<button class="aide propriete" title={p.aide} onclick={() => inserer("." + p.nom)}>.{p.nom}</button>{/each}
          {#each aide?.fonctions ?? [] as f}<button class="aide" title={f.aide} onclick={() => inserer(f.nom + "(")}>{f.nom}</button>{/each}
          <button class="aide" title="côte à côte sur la même ligne" onclick={() => inserer(" · ")}>·</button>
        </div>
      {:else}
        <select bind:value={code}>
          {#each aide?.codes ?? [] as c}<option value={c.nom}>{c.nom}</option>{/each}
        </select>
        <p class="discret petit">{aide?.codes.find((c) => c.nom === code)?.aide ?? ""} Un nouveau calcul en code s'écrit dans le programme (à demander).</p>
      {/if}
    </div>

    <div>
      <span class="et">Affichage</span>
      <div class="deux-calcul">
        <span>Forme</span>
        <select bind:value={forme}><option value="auto">ce que la formule donne</option><option value="compte">le nombre de lignes</option></select>
        <span>Lignes visibles</span>
        <input class="nombre-lignes" type="number" min="1" bind:value={max} placeholder="4" />
      </div>
      <span class="et">Aperçu sur de vraies fiches</span>
      <div class="apercu-calcul">
        {#if !apercu}<span class="discret">calcul…</span>
        {:else if apercu.erreur}<span class="erreur">{apercu.erreur}</span>
        {:else if !apercu.fiches.length}<span class="discret">aucune fiche</span>
        {:else}
          {#each apercu.fiches as f (f.id)}
            <div><a href={"#/objet/" + f.id}>{f.nom}</a><b>{f.valeurs ? valeurTexte(f.valeurs) : "ligne cachée"}</b></div>
          {/each}
        {/if}
      </div>
    </div>
  </div>
  <div class="boutons-calcul">
    <button onclick={annuler} disabled={envoi}>Annuler</button>
    <button class="principal" onclick={ok} disabled={envoi || !!apercu?.erreur}>Valider</button>
  </div>
</div>
