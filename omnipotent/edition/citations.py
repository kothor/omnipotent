"""Lecture des citations portées par les propriétés d'une fiche (une valeur, un lien), et choix de la propriété
visée par « --sur ».

Une citation appuie soit la fiche entière (``cible_table = 'objet'``), soit une de ses propriétés : une valeur
(``'valeur'``, ex. la date de naissance tapée) ou un lien (``'relation'``, ex. « Membre de → Armée
insurrectionnelle »). Les citations d'une propriété sont rangées avec la fiche qui la porte (le lien : avec la
fiche d'où il part)."""

import re
import sqlite3

from omnipotent.edition.commun import ErreurEdition, nom_principal
from omnipotent.edition.lecture import _valeur_affichee


def _pareil(a: str | None, b: str | None) -> bool:
    return (a or "").strip().casefold() == (b or "").strip().casefold()


def proprietes_citables(cx: sqlite3.Connection, o: str) -> list[dict]:
    """Les propriétés de la fiche qu'une citation peut viser : ses valeurs, ses liens sortants, et les liens qui
    arrivent sur elle (vus avec leur nom de ce côté). Chaque entrée : table, id, nom (le nom de la propriété),
    noms (tous les noms qui la désignent : libellé, code), valeur (ce qu'elle vaut : texte, date, fiche liée)."""
    res = []
    for v in cx.execute("SELECT c.code, c.libelle, v.* FROM valeur v JOIN champ c ON c.id = v.champ_id "
                        "WHERE v.objet_id = ? ORDER BY c.code, v.id", (o,)):
        res.append({"table": "valeur", "id": str(v["id"]), "nom": v["libelle"] or v["code"],
                    "noms": {v["code"], v["libelle"] or v["code"]}, "valeur": _valeur_affichee(v)})
    for r in cx.execute("SELECT r.id, r.source_id, r.cible_id, t.code, t.libelle, t.libelle_inverse, t.symetrique "
                        "FROM relation r JOIN type_relation t ON t.id = r.type_relation_id "
                        "WHERE (r.source_id = ? OR r.cible_id = ?) AND t.calcul IS NULL ORDER BY r.id", (o, o)):
        sortant = r["source_id"] == o
        if sortant:
            nom, noms = r["libelle"], {r["code"], r["libelle"]}
        elif r["libelle_inverse"] or r["symetrique"]:
            nom = r["libelle_inverse"] or r["libelle"]
            noms = {nom, "~" + r["code"]}
        else:
            continue  # lien sans nom de ce côté : on le cite depuis la fiche d'où il part
        autre = r["cible_id"] if sortant else r["source_id"]
        res.append({"table": "relation", "id": str(r["id"]), "nom": nom, "noms": noms,
                    "valeur": nom_principal(cx, autre), "porteur": r["source_id"]})
    return res


def propriete_visee(cx: sqlite3.Connection, o: str, sur: str) -> dict:
    """La propriété désignée par ``sur`` : « NOM » (une seule valeur ou un seul lien de ce nom sur la fiche) ou
    « NOM=VALEUR » (celle qui vaut VALEUR : texte, date telle qu'affichée, ou nom de la fiche liée)."""
    nom, _, valeur = sur.partition("=")
    trouvees = [p for p in proprietes_citables(cx, o) if any(_pareil(nom, n) for n in p["noms"])]
    if not trouvees:
        noms = sorted({p["nom"] for p in proprietes_citables(cx, o)})
        raise ErreurEdition(f"la fiche n'a pas de propriété remplie « {nom.strip()} »"
                            + (f" (elle a : {', '.join(noms)})" if noms else ""))
    if valeur.strip():
        trouvees = [p for p in trouvees if _pareil(p["valeur"], valeur)]
        if not trouvees:
            raise ErreurEdition(f"« {nom.strip()} » ne vaut pas « {valeur.strip()} » sur cette fiche")
    if len(trouvees) > 1:
        valeurs = " ; ".join(p["valeur"] for p in trouvees)
        raise ErreurEdition(f"« {nom.strip()} » a plusieurs valeurs ({valeurs}) : préciser « {nom.strip()}=VALEUR »")
    return trouvees[0]


def citations_proprietes(cx: sqlite3.Connection, o: str) -> list[dict]:
    """Les citations des propriétés de la fiche, dans l'ordre des propriétés puis de leur numéro : sur (le nom
    de la propriété), valeur, et les champs de la citation (comme ``fiche()["citations"]``)."""
    res = []
    for p in proprietes_citables(cx, o):
        for c in cx.execute("SELECT * FROM citation WHERE cible_table = ? AND cible_id = ? "
                            "ORDER BY rang IS NULL, rang, id", (p["table"], p["id"])):
            res.append({"sur": p["nom"], "valeur": p["valeur"], "table": p["table"],
                        "source": nom_principal(cx, c["source_id"]),
                        "source_id": c["source_id"], "localisation": c["localisation"], "extrait": c["extrait"],
                        "traduction": c["traduction"], "commentaire": c["commentaire"], "role": c["role"],
                        "rang": c["rang"], "valeur_citee": c["valeur"], "fiabilite": fiabilite(cx, c["source_id"])[1]})
    return res


def etat_citations_proprietes(cx: sqlite3.Connection, o: str) -> list[list]:
    """Pour la photo d'historique de la fiche : les citations des propriétés qu'elle porte (ses valeurs, ses liens
    sortants), [propriété, valeur, source, endroit]."""
    return [[p["nom"], p["valeur"], c[0], c[1]]
            for p in proprietes_citables(cx, o) if p.get("porteur", o) == o
            for c in cx.execute("SELECT source_id, localisation FROM citation WHERE cible_table = ? AND cible_id = ? "
                                "ORDER BY rang IS NULL, rang, id", (p["table"], p["id"]))]


_PORTEUR = ("SELECT DISTINCT CASE c.cible_table WHEN 'objet' THEN c.cible_id "
            "WHEN 'valeur' THEN (SELECT v.objet_id FROM valeur v WHERE v.id = CAST(c.cible_id AS INTEGER)) "
            "ELSE (SELECT r.source_id FROM relation r WHERE r.id = CAST(c.cible_id AS INTEGER)) END "
            "FROM citation c WHERE c.source_id = ?")


def fiches_qui_citent(cx: sqlite3.Connection, source: str) -> list[str]:
    """Les fiches dont le fichier garde une citation de ``source`` (sur elles, une de leurs valeurs ou un de leurs
    liens), corbeille comprise."""
    return sorted(r[0] for r in cx.execute(_PORTEUR, (source,)) if r[0])


def dedoublonner_citations(cx: sqlite3.Connection, source: str) -> int:
    """Retire les citations de ``source`` en double sur une même cible (même endroit, à l'écriture de l'adresse
    près ; l'adresse de la source elle-même ne dit pas d'endroit ; même extrait) : la plus ancienne reste et reçoit traduction et commentaire qui lui manquent.
    Dans la note, le repère d'une citation retirée devient celui de la citation gardée. Renvoie le nombre retiré."""
    from omnipotent import references

    propre = {references.cle_url(u) for (u,) in cx.execute(
        "SELECT texte FROM valeur WHERE objet_id = ? AND champ_id = 'champ:Source:url'", (source,))
        if references.est_url(u)}

    def cle(x: str | None) -> str:
        x = (x or "").strip()
        k = references.cle_url(x) if references.est_url(x) else x
        return "" if k in propre else k

    gardees: dict[tuple, int] = {}
    retirees = 0
    for c in cx.execute("SELECT id, cible_table, cible_id, localisation, extrait, traduction, commentaire, role, rang "
                        "FROM citation WHERE source_id = ? ORDER BY id", (source,)).fetchall():
        k = (c["cible_table"], c["cible_id"], cle(c["localisation"]), (c["extrait"] or "").strip(), c["role"])
        if k not in gardees:
            gardees[k] = c["id"]
            continue
        for col in ("traduction", "commentaire"):
            if c[col]:
                cx.execute(f"UPDATE citation SET {col} = ? WHERE id = ? AND {col} IS NULL", (c[col], gardees[k]))
        cx.execute("DELETE FROM citation WHERE id = ?", (c["id"],))
        retirees += 1
        if c["cible_table"] == "objet" and c["rang"] is not None:
            _reporter_repere(cx, c["cible_id"], c["rang"], gardees[k])
    return retirees


def _reporter_repere(cx: sqlite3.Connection, o: str, rang: int, gardee: int) -> None:
    """La citation n° ``rang`` de la fiche ``o`` vient d'être retirée au profit de la citation ``gardee`` : son repère
    dans la note devient celui de ``gardee`` (sauf si une autre citation porte le même numéro)."""
    note = cx.execute("SELECT markdown FROM note WHERE objet_id = ?", (o,)).fetchone()
    if not note or repere(rang) not in note[0] or cx.execute(
            "SELECT 1 FROM citation WHERE cible_table = 'objet' AND cible_id = ? AND rang = ?", (o, rang)).fetchone():
        return
    nouveau = cx.execute("SELECT rang FROM citation WHERE id = ?", (gardee,)).fetchone()[0]
    if nouveau is None:
        cx.execute("UPDATE citation SET rang = ? WHERE id = ?", (rang, gardee))
        return
    r = re.escape(repere(nouveau))
    texte = re.sub(f"{r}(?:[ ·]*{r})+", repere(nouveau), note[0].replace(repere(rang), repere(nouveau)))
    cx.execute("UPDATE note SET markdown = ? WHERE objet_id = ?", (texte, o))


# -- fiabilité d'une source --------------------------------------------------------------------------

# Code de la propriété « choix » du modèle Source qui dit la fiabilité (son nom affiché peut changer dans l'appli : le
# code reste) ; ses options vont de la plus fiable à la moins fiable : niveaux et ordre se changent dans l'appli, sur
# le modèle Source (rien de codé en dur, Kothor 22/12).
FIABILITE = "Fiabilité"


def fiabilite(cx: sqlite3.Connection, source: str) -> tuple[int | None, str | None]:
    """(rang, option) de la fiabilité de la source : rang 0 = l'option la plus fiable de la liste ; (None, None) si
    elle n'en a pas."""
    import json
    r = cx.execute("SELECT v.texte, c.options FROM valeur v JOIN champ c ON c.id = v.champ_id "
                   "WHERE v.objet_id = ? AND (c.code = ? COLLATE NOCASE OR c.libelle = ? COLLATE NOCASE) "
                   "AND c.nature = 'choix' ORDER BY c.code = ? COLLATE NOCASE DESC",
                   (source, FIABILITE, FIABILITE, FIABILITE)).fetchone()
    if not r or not r[0]:
        return None, None
    options = [o.casefold() for o in json.loads(r[1] or "[]")]
    texte = r[0].split(",")[0].strip()
    return (options.index(texte.casefold()) if texte.casefold() in options else None), texte


def plus_fiable(a: int | None, b: int | None) -> bool:
    """La fiabilité de rang ``a`` passe-t-elle avant ``b`` ? Une fiabilité connue passe avant une inconnue."""
    return a is not None and (b is None or a < b)


# -- repères dans le texte -----------------------------------------------------------------------------

def repere(rang: int) -> str:
    """Le repère d'une citation dans la note de la fiche : « [^3] » (3 = rang de la citation sur la fiche, qui ne
    change pas ; le numéro affiché, lui, suit l'ordre d'apparition)."""
    return f"[^{rang}]"


REPERE = re.compile(r"\[\^(\d+)\]")


def numeroter(note: str | None, citations: list[dict], citations_proprietes: list[dict]) -> None:
    """Donne à chaque citation son numéro affiché (« numero »), dans l'ordre d'apparition : d'abord les repères du
    texte, puis les propriétés ; une citation de toute la fiche sans repère dans le texte n'a pas de numéro."""
    n = 0
    par_rang = {c["rang"]: c for c in citations if c.get("rang") is not None}
    for m in REPERE.finditer(note or ""):
        c = par_rang.get(int(m.group(1)))
        if c is not None and c.get("numero") is None:
            n += 1
            c["numero"], c["passage"] = n, True
    for c in citations:
        c.setdefault("numero", None)
        c.setdefault("passage", False)
    for c in citations_proprietes:
        n += 1
        c["numero"] = n


def desaccords(citations_proprietes: list[dict]) -> list[dict]:
    """Les propriétés où une source donne une autre valeur que celle retenue : sur, valeur retenue, et les autres
    (valeur, numéro, rang, source, fiabilité)."""
    res: dict[tuple, dict] = {}
    for c in citations_proprietes:
        if c.get("valeur_citee") and c["valeur_citee"].strip().casefold() != (c["valeur"] or "").strip().casefold():
            d = res.setdefault((c["sur"], c["valeur"]), {"sur": c["sur"], "retenue": c["valeur"], "autres": []})
            d["autres"].append({"valeur": c["valeur_citee"], "numero": c.get("numero"), "rang": c["rang"],
                                "source": c["source"], "fiabilite": c.get("fiabilite")})
    return list(res.values())
