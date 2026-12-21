"""Corrections en masse sur les citations : repère de ligne d'un jeu de données (``pointer_citations``), date de
création des pages Notion sur la provenance (``dater_pages_notion``). Mêmes règles que ``masse`` (aperçu,
--appliquer, bilan) ; sorti de ``masse`` pour garder les fichiers courts."""

import re
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

from omnipotent.edition import Edition, ErreurEdition, nom_principal, resoudre
from omnipotent.masse import Bilan, Filtre, _executer, _Fiches

# -- citations vers une ligne d'un jeu de données -------------------------------------------------------

_GUILLEMETS = re.compile(r"«\s*([^»]+?)\s*»")


def lire_correspondances(chemin: str | Path) -> dict[str, str]:
    """« fiche<TAB>repère » par ligne (fiche : identifiant, identifiant Notion ou nom exact ; # : commentaire)."""
    res = {}
    for n, ligne in enumerate(Path(chemin).read_text(encoding="utf-8-sig").splitlines(), 1):
        if not ligne.strip() or ligne.lstrip().startswith("#"):
            continue
        morceaux = ligne.split("\t")
        if len(morceaux) < 2 or not morceaux[1].strip():
            raise ErreurEdition(f"{chemin}, ligne {n} : attendu « fiche<TAB>repère »")
        res[morceaux[0].strip()] = morceaux[1].strip()
    return res


def pointer_citations(e: Edition, source: str, dossiers: list[Path], colonne: str | None = None,
                      cle: str | None = None, dates: list[str] = (), repli: str | None = None,
                      correspondances: dict[str, str] | None = None, remplacer: bool = False,
                      filtre: Filtre | None = None, appliquer: bool = False, fichier: str | None = None) -> Bilan:
    """Donne à chaque citation de ``source`` le repère de sa ligne dans le jeu de données joint à la source
    (``tableaux.py``) : « ``cle``=valeur » de la ligne trouvée.

    La ligne se trouve d'après l'extrait de la citation : chaque passage entre « » (sinon l'extrait entier) est
    cherché dans la colonne ``colonne``. Plusieurs lignes : on garde celles dont une colonne de ``dates`` commence
    par une date de la fiche (début ou fin) ; s'il en reste plusieurs et qu'elles ont la même valeur dans la
    colonne ``repli`` (ex. le même dirigeant pour plusieurs mandats), le repère est « ``repli``=valeur ».
    ``correspondances`` (fiche → repère) passe avant l'extrait : cas réglés ailleurs (journaux d'un chantier).
    Une citation qui a déjà un repère n'est changée qu'avec ``remplacer`` ; une ligne introuvable ou ambiguë est
    sautée (raison au journal), rien n'est deviné. Plusieurs jeux joints à la source : ``fichier`` (sa légende)
    dit lequel, et le repère commence par ``[légende]``."""
    from omnipotent import tableaux
    from omnipotent.edition import _date_effective, jeu_de_donnees, jeux_de_donnees
    from omnipotent.fichiers import trouver

    cx, filtre = e.cx, filtre or Filtre()
    sid = resoudre(cx, source)
    chemin = jeu_de_donnees(cx, sid, fichier)
    if not chemin:
        raise ErreurEdition(f"« {nom_principal(cx, sid)} » n'a pas de jeu de données joint "
                            + (f"de légende « {fichier} »" if fichier else "(commande « joindre »)"))
    if not fichier and len(jeux_de_donnees(cx, sid)) > 1:
        raise ErreurEdition(f"« {nom_principal(cx, sid)} » a plusieurs jeux de données joints : dire lequel avec "
                            "--fichier (sa légende : " + ", ".join(leg or c for c, leg in jeux_de_donnees(cx, sid))
                            + ")")
    prefixe = f"[{fichier.strip()}] " if fichier else ""
    disque = trouver(dossiers, chemin)
    if disque is None:
        raise ErreurEdition(f"fichier {chemin} introuvable dans les données (pas encore récupéré ?)")
    entete, lignes = tableaux.lire(disque)
    index = {c.strip().lower(): i for i, c in reversed(list(enumerate(entete)))}

    def col(nom: str | None) -> int | None:
        if nom is None:
            return None
        if nom.strip().lower() not in index:
            raise ErreurEdition(f"pas de colonne « {nom} » ; colonnes : {', '.join(entete)}")
        return index[nom.strip().lower()]

    i_col, i_dates, i_repli = col(colonne), [col(d) for d in dates], col(repli)
    cle = cle or colonne
    i_cle = col(cle)
    if i_col is None and not correspondances:
        raise ErreurEdition("donner --colonne (où chercher l'extrait) ou --correspondances")
    if i_cle is None:
        raise ErreurEdition("donner --cle (colonne qui identifie une ligne)")
    par_valeur: dict[str, list[int]] = {}
    if i_col is not None:
        for n, x in enumerate(lignes):
            if i_col < len(x):
                par_valeur.setdefault(x[i_col].strip().lower(), []).append(n)
    cellule = lambda n, i: lignes[n][i].strip() if i < len(lignes[n]) else ""
    corr = {}
    for ref, rep in (correspondances or {}).items():
        try:
            corr[resoudre(cx, ref)] = rep
        except ErreurEdition:
            corr[ref] = rep  # fiche inconnue : signalée plus bas si une citation la vise
    b = Bilan("pointer-citations", f"citations de « {nom_principal(cx, sid)} » vers une ligne de son jeu de données"
              + (f" ({filtre.texte()})" if not filtre.vide() else ""), appliquer)

    def trouver_repere(o: str, extrait: str | None) -> tuple[str | None, str]:
        if o in corr:
            nomme, rep = tableaux.separer(corr[o])
            if nomme and (not fichier or nomme.lower() != fichier.strip().lower()):
                return None, f"correspondance pour un autre fichier ({nomme})"
            try:
                n = tableaux.trouver(entete, lignes, rep)
            except tableaux.ErreurTableau as err:
                return None, f"correspondance illisible : {err}"
            return (rep, "") if n else (None, f"correspondance « {rep} » : aucune ligne")
        if i_col is None:
            return None, "pas dans les correspondances"
        textes = _GUILLEMETS.findall(extrait or "") or ([extrait.strip()] if (extrait or "").strip() else [])
        if not textes:
            return None, "pas d'extrait"
        trouvees = sorted({n for t in textes for n in par_valeur.get(t.strip().lower(), [])})
        if not trouvees:
            return None, "aucune ligne pour l'extrait"
        if len({cellule(n, i_cle) for n in trouvees}) > 1 and i_dates:
            datees = [d for d in (_date_effective(cx, o, "début"), _date_effective(cx, o, "fin")) if d]
            gardees = [n for n in trouvees if any(cellule(n, i).startswith(d) for i in i_dates for d in datees)]
            trouvees = gardees or trouvees
        valeurs = {cellule(n, i_cle) for n in trouvees}
        if len(valeurs) == 1:
            return f"{entete[i_cle].strip()}={valeurs.pop()}", ""
        if i_repli is not None and len({cellule(n, i_repli) for n in trouvees}) == 1:
            return f"{entete[i_repli].strip()}={cellule(trouvees[0], i_repli)}", ""
        return None, f"ambigu : {len(valeurs)} lignes ({', '.join(sorted(valeurs)[:4])})"

    def travail(fiches: _Fiches) -> None:
        sql, p = filtre.condition(cx, e)
        for cid, o, loc, extrait in cx.execute(
                "SELECT c.id, c.cible_id, c.localisation, c.extrait FROM citation c JOIN objet o ON o.id = c.cible_id "
                f"WHERE c.cible_table = 'objet' AND c.source_id = ? AND o.supprime_le IS NULL AND {sql} "
                "ORDER BY c.cible_id, c.rang", (sid, *p)).fetchall():
            if tableaux.est_repere(loc) and not remplacer:
                continue
            repere, raison = trouver_repere(o, extrait)
            if repere is None:
                b.refuser(cx, o, raison)
                continue
            repere = prefixe + repere
            if repere == loc:
                continue
            fiches.toucher(o)
            cx.execute("UPDATE citation SET localisation = ? WHERE id = ?", (repere, cid))
            b.noter(cx, o, f"repère {repere}" + (f" (avant : {loc})" if loc else ""))
            b.compte += 1

    _executer(e, appliquer, travail)
    return b


# -- dates de création Notion ---------------------------------------------------------------------------

# Identifiant d'une page Notion récente : « 12620a9fc3ca80… » ; les 3 premiers chiffres (hexadécimal) comptent les
# jours depuis le 1/1/2024 (vérifié sur les vraies pages : 126 → 21/10/2024, 247 → 6/8/2025). Les pages plus
# anciennes ont un identifiant tiré au hasard : pas de date.
ID_NOTION_DATE = re.compile(r"^([0-9a-f]{3})20a9fc3ca8")
EPOQUE_NOTION = date(2024, 1, 1)


def date_notion(notion_id: str | None) -> date | None:
    """Jour de création d'une page Notion lu dans son identifiant ; None si l'identifiant n'en porte pas."""
    m = ID_NOTION_DATE.match(notion_id or "")
    return EPOQUE_NOTION + timedelta(days=int(m.group(1), 16)) if m else None


MOIS = ("janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août", "septembre", "octobre",
        "novembre", "décembre")


def dater_pages_notion(e: Edition, filtre: Filtre | None = None, appliquer: bool = False) -> Bilan:
    """Provenance Notion de chaque fiche (citation de rôle « provenance », localisation = identifiant de la page) :
    le jour de création de la page, lu dans son identifiant, va dans le commentaire (« page créée le 22 juin
    2025 »). Un commentaire déjà écrit, différent, n'est pas remplacé (fiche sautée). La date de la fiche dans
    omnipotent (celle de l'import) ne change pas."""
    cx = e.cx
    b = Bilan("dater-pages-notion", "date de création des pages Notion, sur la provenance", appliquer)
    cond, params = filtre.condition(cx, e) if filtre and not filtre.vide() else ("o.supprime_le IS NULL", [])
    lignes = cx.execute(
        "SELECT c.id, o.id, c.localisation, c.commentaire FROM citation c JOIN objet o ON o.id = c.cible_id "
        f"WHERE c.cible_table = 'objet' AND c.role = 'provenance' AND c.source_id LIKE 'source:export-notion%' "
        f"AND {cond} ORDER BY o.id, c.id", params).fetchall()
    sans = 0

    def travail(fiches: _Fiches) -> None:
        nonlocal sans
        for cid, o, localisation, commentaire in lignes:
            jour = date_notion(localisation)
            if jour is None or jour > datetime.now(UTC).date():
                sans += 1
                continue
            texte = f"page créée le {jour.day} {MOIS[jour.month - 1]} {jour.year}"
            if commentaire == texte:
                continue
            if commentaire:
                b.refuser(cx, o, "commentaire de provenance déjà écrit")
                continue
            b.noter(cx, o, texte)
            b.compte += 1
            if appliquer:
                cx.execute("UPDATE citation SET commentaire=? WHERE id=?", (texte, cid))
                # photo réduite : la photo complète de 44 000 fiches prendrait des dizaines de minutes
                e._historiser(o, "modification", {"provenance": None}, {"provenance": texte})

    _executer(e, appliquer, travail)
    if sans:
        b.remarques.append(f"Sans date dans l'identifiant (pages Notion anciennes, lignes de CSV) : {sans}")
    return b
