"""Chercher et lire plusieurs fiches d'un coup, en peu de mots (Kothor, 22/12 : économiser ce que Claude lit)."""

import re
import sqlite3

from omnipotent.edition.commun import (
    ErreurEdition,
    _sans_accents,
    _sous_types,
    _type_existe,
    nom_principal,
    resoudre,
    resoudre_type,
    type_de,
)
from omnipotent.edition.lecture import fiche
from omnipotent.edition.recherche import chercher

NOTE_MAX, LIENS_MAX = 700, 6  # par fiche courte : caractères de la note, fiches liées montrées par lien
PROCHES = 3


def _nu(texte: str) -> str:
    """Le nom sans accents, majuscules, ponctuation ni sorte d'apostrophe : « L’État-nation » = « l etat nation »."""
    return " ".join(re.findall(r"[^\W_]+", _sans_accents(texte)))


def _sources(cx: sqlite3.Connection) -> set[str]:
    return set(_sous_types(cx, resoudre_type(cx, "Source"))) if _type_existe(cx, "Source") else set()


def nommees(cx: sqlite3.Connection, nom: str, type_code: str | None = None) -> list[str]:
    """Fiches dont un des noms (principal ou autre) est celui-ci, à l'écriture près ; les sources seulement à défaut."""
    voulu = _nu(nom)
    if not voulu:
        return []
    phrase = " ".join(re.findall(r"[^\W_]+", nom))
    ids = [r[0] for r in cx.execute(
        "SELECT r.objet_id FROM recherche r JOIN objet o ON o.id = r.objet_id WHERE recherche MATCH ? "
        "AND o.supprime_le IS NULL", (f'noms : "{phrase}"',))]
    trouvees = [i for i in dict.fromkeys(ids) if any(
        _nu(t) == voulu for (t,) in cx.execute("SELECT texte FROM nom WHERE objet_id = ?", (i,)))]
    types = {i: cx.execute("SELECT type_id FROM objet WHERE id = ?", (i,)).fetchone()[0] for i in trouvees}
    if type_code:
        admis = {t for c in type_code.split(",") if c.strip() for t in _sous_types(cx, resoudre_type(cx, c.strip()))}
        return [i for i in trouvees if types[i] in admis]
    sources = _sources(cx)
    return [i for i in trouvees if types[i] not in sources] or trouvees


def voisines(cx: sqlite3.Connection, nom: str, type_code: str | None, limite: int) -> list[str]:
    """Quand aucune fiche n'a tous les mots : celles dont les noms en ont au moins deux, et la moitié (mots de quatre
    lettres et plus, nombres), les mots rares d'abord. « Loi X de 1906 (Royaume-Uni) » retrouve « Loi X (1906) »."""
    mots = list(dict.fromkeys(m for m in _nu(nom).split() if len(m) > 3 or m.isdigit()))
    if len(mots) < 2:
        return []
    sql = ("SELECT r.objet_id FROM recherche r JOIN objet o ON o.id = r.objet_id WHERE recherche MATCH ? "
           "AND o.supprime_le IS NULL")
    params = ["noms : (" + " OR ".join(f'"{m}"' for m in mots) + ")"]
    if type_code:
        types = sorted({t for c in type_code.split(",") if c.strip() for t in _sous_types(cx, resoudre_type(cx, c.strip()))})
    else:
        types = sorted(_sources(cx))
    sql += f" AND o.type_id {'' if type_code else 'NOT '}IN ({','.join('?' * len(types))}) ORDER BY bm25(recherche, 0, 10, 1)"
    trouvees = []
    for (o,) in cx.execute(sql + " LIMIT 60", [*params, *types]).fetchall():
        siens = {m for (t,) in cx.execute("SELECT texte FROM nom WHERE objet_id = ?", (o,)) for m in _nu(t).split()}
        if len(communs := siens & set(mots)) >= max(2, len(mots) / 2):
            trouvees.append((-len(communs), len(trouvees), o))
    return [o for *_, o in sorted(trouvees)[:limite]]


def chercher_noms(cx: sqlite3.Connection, noms: list[str], type_code: str | None = None,
                  limite: int = PROCHES) -> list[dict]:
    """Pour chaque nom : les fiches qui le portent (``exact``), sinon les plus proches. Une page web du même nom ne
    fait pas « exact » : le sujet n'a pas forcément sa fiche."""
    res = []
    ids = set() if type_code else _sources(cx)
    sources = {code for i, code in cx.execute("SELECT objet_id, code FROM type") if i in ids}
    for nom in noms:
        exactes = [i for i in nommees(cx, nom, type_code) if type_de(cx, i) not in sources]
        if exactes:
            fiches = [{"id": i, "type": type_de(cx, i), "nom": nom_principal(cx, i)} for i in exactes]
        else:
            proches = [{k: r[k] for k in ("id", "type", "nom")} for r in chercher(cx, nom, type_code, limite + 10)]
            fiches = sorted(proches, key=lambda f: f["type"] in sources)[:limite]
            if not fiches or fiches[0]["type"] in sources:
                fiches = [{"id": i, "type": type_de(cx, i), "nom": nom_principal(cx, i)}
                          for i in voisines(cx, nom, type_code, limite)] or fiches
        res.append({"cherche": nom, "exact": bool(exactes), "fiches": fiches})
    return res


def noms_en_texte(resultats: list[dict]) -> str:
    """Une ligne par nom : « = » la fiche porte ce nom, « ~ » les plus proches, « 0 » rien."""
    lignes = []
    for r in resultats:
        signe = "0" if not r["fiches"] else "=" if r["exact"] else "~"
        lignes.append(f"{signe} {r['cherche']}" + (" : " + " | ".join(
            f"[{f['type']}] {f['nom']} {f['id']}" for f in r["fiches"]) if r["fiches"] else ""))
    return "\n".join(lignes)


def resoudre_souple(cx: sqlite3.Connection, ref: str) -> str:
    """``resoudre``, et si aucune fiche n'a ce nom à la lettre, sans tenir compte des accents ni de la ponctuation."""
    try:
        return resoudre(cx, ref)
    except ErreurEdition as x:
        if len(ids := nommees(cx, ref)) == 1:
            return ids[0]
        if ids:
            raise ErreurEdition(f"« {ref} » désigne {len(ids)} fiches : " + " | ".join(
                f"[{type_de(cx, i)}] {nom_principal(cx, i)} {i}" for i in ids[:10])) from None
        proches = chercher(cx, ref, limite=PROCHES)
        if not proches or not str(x).startswith("aucun objet"):
            raise
        raise ErreurEdition(f"aucun objet « {ref} » ; proches : " + " | ".join(
            f"[{r['type']}] {r['nom']} {r['id']}" for r in proches)) from None


def lire_plusieurs(cx: sqlite3.Connection, refs: list[str], limite: int | None = 50) -> tuple[list[dict], list[str]]:
    """Les fiches désignées, et les messages pour celles qu'on n'a pas trouvées (les autres sont lues quand même)."""
    fiches, erreurs = {}, []
    for ref in refs:
        try:
            o = resoudre_souple(cx, ref)
        except ErreurEdition as x:
            erreurs.append(str(x))
        else:
            fiches.setdefault(o, None)
    return [fiche(cx, o, limite) for o in fiches], erreurs


def fiche_courte(f: dict) -> str:
    """L'essentiel d'une fiche : ni identifiants des fiches liées, ni extraits, ni derniers changements."""
    noms = [n["texte"] for n in f["noms"]] or [f["id"]]
    lignes = [f"# {noms[0]} [{f['type']}] {f['id']} · {f['etat_redaction']}"
              + (" · DANS LA CORBEILLE" if f.get("supprime_le") else "")]
    if noms[1:]:
        lignes.append("autres noms : " + " ; ".join(noms[1:]))
    if f["champs"]:
        lignes.append(" ; ".join(f"{c['champ']} : {c['valeur']}" for c in f["champs"]))
    if f["classements"]:
        lignes.append("tags : " + ", ".join(str(c).partition(":")[2] or str(c) for c in f["classements"]))
    for cle, fleche in (("relations", ""), ("relations_entrantes", "← ")):
        for libelle, g in f[cle].items():
            montrees = [x["nom"] for x in g["objets"][:LIENS_MAX]]
            reste = g["total"] - len(montrees)
            lignes.append(f"{fleche}{libelle} : {', '.join(montrees)}" + (f" (+{reste})" if reste else ""))
    if f.get("defauts"):
        lignes.append("écarts au modèle : " + " ; ".join(d["message"] for d in f["defauts"]))
    if note := (f["note"] or "").strip():
        coupe = len(note) - NOTE_MAX
        lignes.append(note if coupe <= 0 else f"{note[:NOTE_MAX].rsplit(' ', 1)[0]}… (+{coupe} caractères)")
    par_source: dict[str, list[str]] = {}
    for c in f["citations"]:
        par_source.setdefault(c["source"], []).append(f"[^{c['rang']}]" if c["rang"] else "fiche")
    for c in f.get("citations_proprietes") or []:
        par_source.setdefault(c["source"], []).append(c["sur"])
    if par_source:
        lignes.append("sources : " + " ; ".join(f"{s} ({', '.join(dict.fromkeys(ou))})" for s, ou in par_source.items()))
    return "\n".join(lignes)
