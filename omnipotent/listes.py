"""Valeurs « liste de tags » : une valeur (nature « tags ») dont les choix sont des tags pris un par un (table
``valeur_tag``) ; une fiche en choisit entre ``au_moins`` et ``au_plus``.

Une liste ne contient jamais deux tags qui ne vont pas ensemble (règle « interdit » entre eux, directe ou par un tag
que l'un exige). La **présence** des autres tags (obligatoire, facultatif, interdit) se déduit de ses choix : un tag
que tous les choix exigent est obligatoire, un tag que tous les choix excluent est interdit, sinon il dépend du
choix fait sur la fiche.
"""

import sqlite3

from omnipotent import tags

NATURE = "tags"


def _libelle(cx: sqlite3.Connection, terme: str) -> str:
    r = cx.execute("SELECT libelle FROM terme WHERE id = ?", (terme,)).fetchone()
    return r[0] if r else terme


def tags_de(cx: sqlite3.Connection, valeur_id: str) -> list[str]:
    """Les tags d'une liste, dans leur ordre."""
    return [r[0] for r in cx.execute("SELECT terme_id FROM valeur_tag WHERE valeur_id = ? ORDER BY rang, terme_id",
                                     (valeur_id,))]


def listes_du_tag(cx: sqlite3.Connection, terme: str) -> list[dict]:
    """Les listes qui contiennent ce tag : [{code, libelle, au_plus, autres (ids des autres tags de la liste)}]."""
    res = []
    for vid, code, libelle, au_plus in cx.execute(
            "SELECT d.id, d.code, d.libelle, d.au_plus FROM valeur_tag v JOIN valeur_def d ON d.id = v.valeur_id "
            "WHERE v.terme_id = ? ORDER BY d.libelle", (terme,)).fetchall():
        res.append({"code": code, "libelle": libelle, "au_plus": au_plus,
                    "autres": [t for t in tags_de(cx, vid) if t != terme]})
    return res


def _exclus(cx: sqlite3.Connection, terme: str, regles: dict) -> dict[str, str]:
    """{tag exclu: tag de « terme » ou de ce qu'il exige qui l'exclut} (règle « interdit », dans les deux sens)."""
    res: dict[str, str] = {}
    for x in tags.avec_les_obligatoires(cx, {terme}, regles):
        for y, regle in regles.get(x, {}).items():
            if regle == "interdit":
                res.setdefault(y, x)
        for y, d in regles.items():
            if d.get(x) == "interdit":
                res.setdefault(y, x)
    return res


def incompatibilite(cx: sqlite3.Connection, a: str, b: str, regles: dict | None = None) -> str | None:
    """Pourquoi les tags a et b ne vont pas ensemble (phrase), ou None s'ils vont ensemble."""
    regles = tags.regles_entre(cx) if regles is None else regles
    exclus_a = _exclus(cx, a, regles)
    for y in tags.avec_les_obligatoires(cx, {b}, regles):
        if y in exclus_a:
            x = exclus_a[y]
            detail = []
            if x != a:
                detail.append(f"« {_libelle(cx, a)} » exige « {_libelle(cx, x)} »")
            if y != b:
                detail.append(f"« {_libelle(cx, b)} » exige « {_libelle(cx, y)} »")
            phrase = f"« {_libelle(cx, a)} » ne va pas avec « {_libelle(cx, b)} »"
            return phrase + (f" ({', '.join(detail)}, et ces deux-là s'excluent)" if detail else "")
    return None


def ecarts_listes(cx: sqlite3.Connection, regles: dict | None = None) -> list[str]:
    """Les listes qui contiennent deux tags qui ne vont pas ensemble : phrases prêtes à afficher."""
    regles = tags.regles_entre(cx) if regles is None else regles
    res = []
    for vid, libelle in cx.execute("SELECT id, libelle FROM valeur_def WHERE nature = ?", (NATURE,)).fetchall():
        choix = tags_de(cx, vid)
        for i, a in enumerate(choix):
            for b in choix[i + 1:]:
                pourquoi = incompatibilite(cx, a, b, regles)
                if pourquoi:
                    res.append(f"{pourquoi}, et les deux sont dans la liste « {libelle} »")
    return res


def presence_deduite(cx: sqlite3.Connection, choix: list[str], au_moins: int | None,
                     regles: dict | None = None) -> list[dict]:
    """La présence des autres tags, déduite des choix de la liste : [{id, libelle, regle, raison}].
    obligatoire : tous les choix l'exigent ; interdit : tous l'excluent ; facultatif : selon le choix. Quand la
    liste peut rester vide (au moins 0), « obligatoire » et « interdit » ne valent que si un choix est fait : la
    présence est alors facultative, la raison le dit."""
    if not choix:
        return []
    regles = tags.regles_entre(cx) if regles is None else regles
    exige = {c: tags.avec_les_obligatoires(cx, {c}, regles) - {c} for c in choix}
    exclut = {c: set(_exclus(cx, c, regles)) for c in choix}
    tous = set().union(*exige.values(), *exclut.values()) - set(choix)
    noms = {c: _libelle(cx, c) for c in choix}
    peut_rester_vide = not au_moins
    res = []
    for t in tous:
        par_exige = [c for c in choix if t in exige[c]]
        par_exclut = [c for c in choix if t in exclut[c]]
        if len(par_exige) == len(choix):
            regle, raison = "obligatoire", "exigé par tous les choix"
        elif len(par_exclut) == len(choix):
            regle, raison = "interdit", "exclu par tous les choix"
        else:
            regle = "facultatif"
            morceaux = []
            if par_exige:
                morceaux.append(f"exigé par {', '.join(noms[c] for c in par_exige)}")
            if par_exclut:
                morceaux.append(f"exclu par {', '.join(noms[c] for c in par_exclut)}")
            raison = "selon le choix : " + " ; ".join(morceaux)
        if regle != "facultatif" and peut_rester_vide:
            raison += " (si un choix est fait ; la liste peut rester vide)"
            regle = "facultatif"
        res.append({"id": t, "libelle": _libelle(cx, t), "regle": regle, "raison": raison})
    return sorted(res, key=lambda x: x["libelle"].casefold())


def exclusions(cx: sqlite3.Connection, regles: dict | None = None) -> dict[str, dict[str, str]]:
    """{tag: {tag qui ne va pas avec lui: pourquoi}}, pour griser dans la recherche d'une liste les tags qu'on ne
    peut pas y ajouter. Seuls les tags qui ont des règles peuvent s'exclure : on ne regarde qu'eux."""
    regles = tags.regles_entre(cx) if regles is None else regles
    concernes = set(regles) | {b for d in regles.values() for b in d}
    res: dict[str, dict[str, str]] = {}
    for a in concernes:
        for b in concernes:
            if a != b:
                pourquoi = incompatibilite(cx, a, b, regles)
                if pourquoi:
                    res.setdefault(a, {})[b] = pourquoi
    return res
