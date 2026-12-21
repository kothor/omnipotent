"""Propriétés « fiches » d'un modèle (Kothor, 18/12) : une propriété de type lien accepte des fiches qui ont l'un de
ses tags (le tag d'un modèle couvre ses sous-modèles : « tag Histoire » prend tout événement). Le filtre est posé
sur un modèle (table ``cible_lien``, migration 0023) et vaut pour ses sous-modèles, qui peuvent seulement le
resserrer (Faction → État souverain). Sans filtre posé nulle part : déduit des liens qui existent (``vers``).

Aussi : les noms des propriétés d'un modèle, jamais deux fois le même (Kothor, 18/12)."""

import sqlite3
import unicodedata

from omnipotent import modeles, tags


def propres(cx: sqlite3.Connection) -> dict[str, dict[tuple[str, str], list[str]]]:
    """{modèle: {(type de relation, sens): [tags]}} : les filtres posés sur chaque modèle, sans héritage."""
    res: dict[str, dict[tuple[str, str], list[str]]] = {}
    for t, tr, sens, terme in cx.execute(
            "SELECT type_id, type_relation_id, sens, terme_id FROM cible_lien ORDER BY type_id, type_relation_id, "
            "sens, terme_id"):
        res.setdefault(t, {}).setdefault((tr, sens), []).append(terme)
    return res


def effectif(types, propres_, tid: str | None, k: tuple) -> tuple[list[str], str | None]:
    """(tags du filtre qui s'applique au modèle, modèle qui le pose) : le plus proche de son ascendance ; ([], None)
    sans filtre posé."""
    for t in modeles._ascendance(types, tid) if tid else []:
        if k in propres_.get(t, {}):
            return propres_[t][k], t
    return [], None


def implique(cx: sqlite3.Connection, terme_id: str) -> set[str]:
    """Les tags qu'a forcément une fiche qui a ce tag : lui, ceux qu'il entraîne, et, pour le tag d'un modèle, tous
    les tags obligatoires de ce modèle (dont les tags des modèles parents)."""
    res = tags.avec_les_obligatoires(cx, {terme_id})
    r = cx.execute("SELECT modele_id FROM terme WHERE id = ?", (terme_id,)).fetchone()
    if r and r[0]:
        res |= tags.obligatoires(cx, r[0])
    return res


def resserre(cx: sqlite3.Connection, nouveaux: list[str], herites: list[str]) -> list[str]:
    """Les tags de ``nouveaux`` qui sortent du filtre hérité (aucun de ``herites`` n'est sûr pour leurs fiches) :
    [] si le nouveau filtre ne fait que resserrer l'ancien."""
    if not herites:
        return []
    return [t for t in nouveaux if not implique(cx, t) & set(herites)]


def lignes(cx: sqlite3.Connection, type_id: str) -> dict[str, dict]:
    """Pour la page Modèle : {clé de la ligne (« CODE », « ~CODE ») : {tags: [{id, libelle}], propre: posé ici,
    de: code du modèle qui le pose}}, pour les lignes qui ont un filtre (ici ou chez un parent)."""
    types, p, trs = modeles._types(cx), propres(cx), modeles._types_relation(cx)
    cles = {k for t in modeles._ascendance(types, type_id) for k in p.get(t, {})}
    res = {}
    def nom(ids):  # « modele » : le code du modèle de ce tag (le lien de la pastille mène au modèle, Kothor 18/12)
        r = []
        for i in ids:
            m = cx.execute("SELECT modele_id FROM terme WHERE id = ?", (i,)).fetchone()
            r.append({"id": i, "libelle": tags.nom_court(cx, i),
                      "modele": types[m[0]]["code"] if m and m[0] in types else None})
        return r
    for k in cles:
        ids, ou = effectif(types, p, type_id, k)
        texte = modeles.texte_cle(trs, k)
        if not ids or not texte:
            continue
        du_parent, ou_parent = effectif(types, p, types[type_id]["parent"], k)
        res[texte] = {"tags": nom(ids), "propre": ou == type_id, "de": types[ou]["code"] if ou else None,
                      "du_parent": nom(du_parent), "de_parent": types[ou_parent]["code"] if ou_parent else None}
    return res


def propres_texte(cx: sqlite3.Connection, type_id: str) -> dict[str, list[str]]:
    """Filtres posés sur ce modèle (sans héritage), par clé de ligne : pour l'historique de la fiche du modèle."""
    trs = modeles._types_relation(cx)
    res = {}
    for k, ids in propres(cx).get(type_id, {}).items():
        texte = modeles.texte_cle(trs, k)
        if texte:
            res[texte] = [tags.nom(cx, i) for i in ids]
    return dict(sorted(res.items()))


# -- noms des propriétés d'un modèle -------------------------------------------------------------------
def simple(texte: str) -> str:
    """Pour comparer deux noms : sans accents, sans majuscules, espaces réduits."""
    t = unicodedata.normalize("NFD", texte or "")
    return " ".join("".join(c for c in t if not unicodedata.combining(c)).casefold().split())


def noms_du_modele(cx: sqlite3.Connection, type_id: str) -> dict[str, str]:
    """{nom simplifié : nom affiché} des propriétés que le modèle a déjà (ou qu'un sous-modèle a) : ses champs et
    ceux de ses parents et sous-modèles, les propriétés propres de ses fiches, et les liens qu'il déclare (règle
    autre qu'interdite, nombre ou filtre), qu'il hérite ou que ses fiches utilisent."""
    types = modeles._types(cx)
    haut = modeles._ascendance(types, type_id)
    famille = modeles._descendance(types, type_id)
    tous = sorted(set(haut) | set(famille))
    place = ",".join("?" * len(tous))
    res: dict[str, str] = {}
    for code, libelle in cx.execute(f"SELECT code, libelle FROM champ WHERE type_id IN ({place})", tous):
        for n in (libelle, code):
            res.setdefault(simple(n), n)
    for (libelle,) in cx.execute(f"SELECT libelle FROM propriete_calculee WHERE type_id IN ({place})", tous):
        res.setdefault(simple(libelle), libelle)  # propriétés calculées (Âge à la mort…)
    trs = modeles._types_relation(cx)
    regles, limites, filtres = modeles._regles_propres(cx), modeles._limites_propres(cx), propres(cx)
    cles: set[tuple] = set()
    for t in tous:  # liens déclarés (règle, nombre ou filtre) ici, chez un parent ou un sous-modèle
        cles |= {k for k, r in regles.get(t, {}).items() if r != "interdit" and not k[0].startswith("#")}
        cles |= {k for k in limites.get(t, {}) if not k[0].startswith("#")}
        cles |= set(filtres.get(t, {}))
    cles |= {(tr, sens) for (_t, tr, sens), n in modeles._usages(cx, famille).items() if n}
    for tr, sens in cles:
        if tr in trs:
            libelle = modeles.libelle_lien(cx, modeles.code_lien(trs[tr]["code"], sens))
            res.setdefault(simple(libelle), libelle)
    return res


def doubles(cx: sqlite3.Connection, type_id: str, cles: list[str]) -> dict[str, dict]:
    """Liens doubles vus d'un modèle (Kothor, 18/12, pour la colonne Origine) : pour chaque clé de lien (« CODE »,
    « ~CODE ») qui a un nom de l'autre côté, {« nom » : ce nom, « modeles » : codes des modèles qui le déclarent
    (vide : aucun, seules des fiches l'ont), « symetrique »}. Un lien symétrique n'a qu'un sens : l'autre côté, ce sont les
    autres modèles qui le déclarent."""
    types = modeles._types(cx)
    declares: dict[tuple[str, str], list[str]] = {}
    for t, tr, sens in cx.execute("SELECT type_id, type_relation_id, sens FROM regle_lien WHERE regle != 'interdit'"):
        declares.setdefault((tr, sens), []).append(t)
    infos = {tr: (lib, inv, sym) for tr, lib, inv, sym in cx.execute(
        "SELECT id, libelle, libelle_inverse, symetrique FROM type_relation")}
    r: dict[str, dict] = {}
    for cle in cles:
        try:
            tr, sens = modeles.lire_cle(cx, cle)
        except modeles.ErreurModele:
            continue
        if tr not in infos:
            continue
        lib, inv, sym = infos[tr]
        if sym:
            autre, nom = sens, lib
        elif inv:
            autre, nom = ("entrant", inv) if sens == "sortant" else ("sortant", lib)
        else:
            continue
        # symétrique : même clé des deux côtés, donc ce modèle-ci n'est pas « l'autre côté » ; un lien double vers son
        # propre modèle (Faction → Faction) a bien son autre côté ici (Kothor, 19/12)
        chez = [t for t in declares.get((tr, autre), []) if (t != type_id or not sym) and t in types]
        # « modeles » vide : l'autre côté n'est déclaré nulle part (seulement utilisé par des fiches)
        r[cle] = {"nom": nom, "modeles": [types[t]["code"] for t in chez], "symetrique": bool(sym)}
    return r
