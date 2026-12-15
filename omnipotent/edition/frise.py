"""La frise d'une fiche : son histoire sur un axe du temps, affichée en bas de l'interface.

Tout est calculé à partir des liens, rien n'est recopié ni codé en dur :

- **la lignée** : les fiches reliées à la fiche ouverte, de proche en proche, par les types de lien de rôle
  « precedent » (la fiche succède à la cible : « Hérite de », « Scission de ») ou « interlude » (la cible
  interrompt la fiche : la Terreur, les Cent-Jours). Pour un État, ce sont ses régimes successifs, ses
  branches et ses interludes ; une fiche sans ces liens est seule sur sa ligne (un personnage : sa vie).
  Les rôles se posent dans le catalogue : ``type-lien CODE --role precedent``.
- **les périodes** : les fiches reliées à la lignée par un type de lien de rôle « periode » (« Périodes »
  d'une faction) : bandes de fond ;
- **les durées** : les fiches de l'arbre d'Histoire liées à la lignée qui ont un début et une fin (guerres,
  crises…), rangées sur une ligne par modèle ; pour un événement, toutes les fiches datées qu'il touche ;
- **les événements** : celles qui n'ont qu'une date, et les événements qui ouvrent ou ferment chaque fiche
  de la lignée (changements de régime).

Les dates sont celles de la fiche (champs « début », « fin ») ou, à défaut, celles des événements de rôle
« debut » et « fin » (Apparition, Disparition, Naissance, Mort…), comme dans la fiche.
"""

import sqlite3
from datetime import UTC, datetime

from omnipotent import formes
from omnipotent.edition.commun import nom_principal, type_de
from omnipotent.edition.lecture import _date_champ, _date_effective, _date_parts

# rôles des types de lien qui forment la lignée, et celui des périodes (colonne type_relation.role_temps)
PRECEDENT, INTERLUDE, PERIODE = "precedent", "interlude", "periode"
LIGNEE_PLAFOND = 150      # fiches de la lignée au plus (la plus grande, dans la vraie base : 113)
EVENEMENTS_PLAFOND = 5000  # fiches liées lues au plus (garde-fou de vitesse ; la France entière : ~700)


def annee(texte: str | None) -> float | None:
    """« 1870-09-04 » → 1870,67 (position sur l'axe du temps) ; None si ce n'est pas une date."""
    p = _date_parts(texte)
    if p is None:
        return None
    a, m, j = p
    return a + ((m or 1) - 1) / 12 + ((j or 1) - 1) / 365


def _bornes(cx: sqlite3.Connection, o: str) -> dict:
    """Début et fin d'une fiche, avec les événements qui l'ouvrent et la ferment (s'ils existent)."""
    res: dict = {}
    for code, role in (("début", "debut"), ("fin", "fin")):
        propre = _date_champ(cx, o, code)
        ev = cx.execute("SELECT r.cible_id FROM relation r JOIN type_relation t ON t.id = r.type_relation_id "
                        "JOIN objet x ON x.id = r.cible_id WHERE r.source_id = ? AND t.role_temps = ? "
                        "AND t.symetrique = 0 AND x.supprime_le IS NULL ORDER BY r.ordre, r.id LIMIT 1",
                        (o, role)).fetchone()
        texte = propre or (_date_effective(cx, ev[0], "début") if ev else None)
        res[role] = texte
        if ev and not propre:
            res[f"evenement_{role}"] = {"id": ev[0], "nom": nom_principal(cx, ev[0]), "date": texte,
                                        "a": annee(texte)}
    if not res["fin"] and formes.en_cours(cx, o):
        res["en_cours"] = True
    return res


def _lignee(cx: sqlite3.Connection, o: str) -> tuple[list[str], set[str]]:
    """Fiches reliées de proche en proche par les liens « precedent » et « interlude » (dans les deux sens),
    dans l'ordre où on les trouve ; et celles qui sont un interlude d'une autre."""
    liens = ("SELECT r.source_id, r.cible_id, t.role_temps FROM relation r "
             "JOIN type_relation t ON t.id = r.type_relation_id JOIN objet a ON a.id = r.source_id "
             "JOIN objet b ON b.id = r.cible_id WHERE t.role_temps IN (?, ?) AND a.supprime_le IS NULL "
             "AND b.supprime_le IS NULL AND (r.source_id = ? OR r.cible_id = ?)")
    vus, ordre, interludes, a_voir = {o}, [o], set(), [o]
    while a_voir and len(ordre) < LIGNEE_PLAFOND:
        x = a_voir.pop(0)
        for s, c, role in cx.execute(liens, (PRECEDENT, INTERLUDE, x, x)).fetchall():
            if role == INTERLUDE:
                interludes.add(c)
            autre = c if s == x else s
            if autre not in vus and len(ordre) < LIGNEE_PLAFOND:
                vus.add(autre)
                ordre.append(autre)
                a_voir.append(autre)
    return ordre, interludes


def _ranger(elements: list[dict]) -> None:
    """Range des intervalles sur des lignes (« voie ») sans chevauchement, le premier qui commence d'abord."""
    fins: list[float] = []
    for e in sorted(elements, key=lambda e: (e["a0"], -(e["a1"] - e["a0"]))):
        voie = next((i for i, f in enumerate(fins) if f <= e["a0"]), None)
        if voie is None:
            fins.append(0.0)
            voie = len(fins) - 1
        fins[voie] = max(e["a1"], e["a0"] + 1e-6)
        e["voie"] = voie


def frise(cx: sqlite3.Connection, o: str) -> dict:
    """L'histoire d'une fiche, prête à dessiner : lignée (blocs), durées, événements, et l'axe du temps."""
    maintenant = annee(datetime.now(UTC).date().isoformat())
    ids, interludes = _lignee(cx, o)
    blocs: list[dict] = []
    evenements: dict[str, dict] = {}
    for x in ids:
        b = _bornes(cx, x)
        a0, a1 = annee(b["debut"]), annee(b["fin"])
        for role in ("debut", "fin"):  # l'événement qui ouvre ou ferme la fiche : un changement sur la frise
            ev = b.get(f"evenement_{role}")
            if ev and ev["a"] is not None:
                evenements.setdefault(ev["id"], {**ev, "type": type_de(cx, ev["id"]), "passage": True})
        if a0 is None:
            continue  # pas datée : pas sur la frise
        ouverte = a1 is None
        blocs.append({"id": x, "nom": nom_principal(cx, x), "type": type_de(cx, x), "debut": b["debut"],
                      "fin": b["fin"], "en_cours": bool(b.get("en_cours")), "fin_inconnue": ouverte and
                      not b.get("en_cours"), "a0": a0, "a1": max(a1 if a1 is not None else maintenant, a0),
                      "interlude": x in interludes, "ouverte": x == o})
    dans_lignee = set(ids)
    # les fiches datées liées à la lignée (dans un sens ou dans l'autre) : périodes, durées et événements.
    # Pour un événement : tout ce qu'il touche (factions, personnes…) ; pour le reste : ce qui lui est arrivé
    # (les fiches de l'arbre d'Histoire).
    datees = formes.types_dates(cx)
    est_evenement = cx.execute("SELECT type_id FROM objet WHERE id=?", (o,)).fetchone()[0] in datees
    marques_l = ",".join("?" * len(ids))
    filtre = "" if est_evenement or not datees else f"AND x.type_id IN ({','.join('?' * len(datees))})"
    lies = cx.execute(
        f"SELECT x.id, max(t.role_temps = ?) FROM relation r JOIN type_relation t ON t.id = r.type_relation_id "
        f"JOIN objet x ON x.id = CASE WHEN r.source_id IN ({marques_l}) THEN r.cible_id ELSE r.source_id END "
        f"WHERE (r.source_id IN ({marques_l}) OR r.cible_id IN ({marques_l})) AND x.supprime_le IS NULL {filtre} "
        f"GROUP BY x.id LIMIT {EVENEMENTS_PLAFOND}",
        (PERIODE, *ids, *ids, *ids, *([] if est_evenement else datees))).fetchall()
    durees: list[dict] = []
    periodes: list[dict] = []
    for x, est_periode in lies:
        if x in dans_lignee or x in evenements:
            continue
        b = _bornes(cx, x)
        a0, a1 = annee(b["debut"]), annee(b["fin"])
        if a0 is None:
            continue
        lie = {"id": x, "nom": nom_principal(cx, x), "type": type_de(cx, x), "debut": b["debut"], "fin": b["fin"]}
        if est_periode:  # reliée par un lien de rôle « periode » : une bande de fond
            periodes.append({**lie, "a0": a0, "a1": a1 if a1 is not None and a1 > a0 else maintenant})
        elif a1 is not None and a1 > a0:
            durees.append({**lie, "a0": a0, "a1": a1})
        else:
            evenements[x] = {**lie, "date": b["debut"], "a": a0, "passage": False}
    _ranger(blocs)
    _ranger(periodes)
    for t in {d["type"] for d in durees}:  # une ligne (ou plusieurs) par modèle
        _ranger([d for d in durees if d["type"] == t])
    durees.sort(key=lambda d: (d["type"], d["voie"], d["a0"]))
    evs = sorted(evenements.values(), key=lambda e: e["a"])
    # l'axe : de la première à la dernière date (« etendue », pour dézoomer). La vue de départ (« axe ») ne
    # laisse pas un premier bloc très long (« ancien régime » depuis 481) écraser le reste : elle n'en montre
    # que le bout, marqué comme coupé (on le voit en entier en dézoomant).
    points = [b["a0"] for b in blocs] + [b["a1"] for b in blocs] + [d["a0"] for d in durees] + \
        [d["a1"] for d in durees] + [e["a"] for e in evs]
    axe = etendue = None
    if points:
        lo, hi = min(points), max(points)
        marge = max((hi - lo) * 0.01, 0.5)
        etendue = {"de": lo - marge, "a": hi + marge}
        if len(blocs) > 1:
            premier = min(blocs, key=lambda b: b["a0"])
            reste = [p for p in points if p >= premier["a1"]]
            if reste and premier["a0"] == lo:
                etendue_reste = max(reste) - premier["a1"]
                if premier["a1"] - premier["a0"] > 2 * max(etendue_reste, 1):
                    lo = premier["a1"] - max(etendue_reste, 1) * 0.25
                    premier["coupe"] = True
        marge = max((hi - lo) * 0.01, 0.5)
        axe = {"de": lo - marge, "a": hi + marge}
    return {"id": o, "nom": nom_principal(cx, o), "blocs": blocs, "durees": durees, "periodes": periodes,
            "evenements": evs, "axe": axe, "etendue": etendue}
