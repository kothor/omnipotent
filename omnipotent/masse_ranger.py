"""Ranger les anciennes citations « de toute la fiche » (Kothor, 22/12 : une source se cite sur un passage du texte
ou sur une propriété, plus sur toute la fiche) : ``modifier [filtre] --ranger-citations``.

1. Repères venus de Notion dans la note (« ¹ », « ² »…) : le repère k désigne la k-ième citation de la fiche (dans
   l'ordre des rangs). Il devient le repère omnipotent de cette citation (« [^R] »), qui appuie alors ce passage.
   Seulement si la note a autant de repères différents que la fiche a de citations. Une fiche à une seule
   citation et un seul « ¹ » : toujours. Sinon, chaque repère seulement si une année de la phrase qui le précède se
   retrouve dans la citation (extrait, commentaire ou endroit) : les autres restent tels quels.
2. Citation qui donne une date complète (« date de naissance (P569) : 1809-01-15 », « … le 1919-09-26 ») : elle va
   sur la propriété de la fiche qui a cette date (sa valeur, ou la date de la fiche liée : Naissance, Mort…), sur
   chacune s'il y en a plusieurs. Aucun nom de propriété n'est écrit en dur : seule la date compte.
3. Numéro porté par plusieurs citations de la fiche (anciennes fusions) : la première le garde, chaque autre prend le
   suivant libre. Un repère [^R] de la note désigne la première : à relire dans les fiches du journal.
Le reste reste sur toute la fiche (« Sources de toute la fiche »), à ranger à la main."""

import re

from omnipotent.edition import Edition, ErreurEdition
from omnipotent.edition import citations as cit
from omnipotent.masse import Bilan, Filtre, _executer, _Fiches

EXPOSANTS = "⁰¹²³⁴⁵⁶⁷⁸⁹"
# un repère Notion : chiffres en exposant (souvent juste après une année : « en 1919¹ »), pas après une unité (km², m³)
MARQUE = re.compile(r"([⁰¹²³⁴⁵⁶⁷⁸⁹]+)")
UNITE = re.compile(r"\b(?:k?m|cm|mm|mi|ft|in|pi)$", re.IGNORECASE)
ANNEE = re.compile(r"(?<!\d)(1[0-9]{3}|20[0-9]{2})(?!\d)")
DATE = re.compile(r"(?<![\d-])(-?\d{3,4}-\d{2}-\d{2})(?![\d-])")
PHRASE_MAX = 300  # caractères avant le repère où chercher l'année


def _nombre(exposant: str) -> int:
    return int("".join(str(EXPOSANTS.index(c)) for c in exposant))


def _texte(c) -> str:
    return " ".join(x or "" for x in (c["extrait"], c["commentaire"], c["localisation"]))


def reperes_notion(note: str, citations: list) -> list[tuple[int, int, object]]:
    """[(début, fin, citation)] : les repères Notion de la note à remplacer par celui de leur citation."""
    marques = [m for m in MARQUE.finditer(note) if not UNITE.search(note[max(0, m.start() - 4):m.start()])]
    valeurs = {_nombre(m.group(1)) for m in marques}
    if not marques or len(valeurs) != len(citations) or not valeurs <= set(range(1, len(citations) + 1)):
        return []
    res, debut = [], 0
    for m in marques:
        c = citations[_nombre(m.group(1)) - 1]
        phrase = note[max(debut, m.start() - PHRASE_MAX):m.start()]
        debut = m.end()
        if len(citations) == 1 or set(ANNEE.findall(phrase)) & set(ANNEE.findall(_texte(c))):
            res.append((m.start(), m.end(), c))
    return res


def _dates_des_proprietes(cx, o: str) -> list[tuple[dict, set[str]]]:
    """Chaque propriété citable de la fiche, avec ses dates (sa valeur, ou les dates de la fiche liée)."""
    res = []
    for p in cit.proprietes_citables(cx, o):
        if p["table"] == "valeur":
            dates = set(DATE.findall(p["valeur"] or ""))
        else:
            s, c = cx.execute("SELECT source_id, cible_id FROM relation WHERE id = ?", (int(p["id"]),)).fetchone()
            autre = c if s == o else s
            dates = {d for q in cit.proprietes_citables(cx, autre) if q["table"] == "valeur"
                     for d in DATE.findall(q["valeur"] or "")}
        if dates:
            res.append((p, dates))
    return res


def _numeros_repetes(citations: list) -> dict[int, int]:
    """{id de citation: nouveau rang} : celles dont le numéro est déjà pris par une citation plus ancienne."""
    pris, res = set(), {}
    suivant = max((c["rang"] or 0 for c in citations), default=0) + 1
    for c in citations:  # par rang, puis de la plus ancienne à la plus récente
        if c["rang"] is None:
            continue
        if c["rang"] in pris:
            res[c["id"]], suivant = suivant, suivant + 1
        pris.add(c["rang"])
    return res


def ranger_citations(e: Edition, filtre: Filtre | None = None, appliquer: bool = False) -> Bilan:
    cx = e.cx
    b = Bilan("ranger-citations", "anciennes citations rangées sur un passage ou une propriété", appliquer)
    cond, params = filtre.condition(cx, e) if filtre and not filtre.vide() else ("o.supprime_le IS NULL", [])
    fiches_citees = [r[0] for r in cx.execute(
        "SELECT DISTINCT o.id FROM citation c JOIN objet o ON o.id = c.cible_id WHERE c.cible_table = 'objet' "
        f"AND coalesce(c.role, '') NOT IN ('provenance', 'non retenue') AND {cond} ORDER BY o.id", params)]
    passages = proprietes = 0

    def travail(_: _Fiches) -> None:
        nonlocal passages, proprietes
        for o in fiches_citees:
            citations = cx.execute(
                "SELECT * FROM citation WHERE cible_table = 'objet' AND cible_id = ? "
                "AND coalesce(role, '') NOT IN ('provenance', 'non retenue') ORDER BY rang, id", (o,)).fetchall()
            repetes = _numeros_repetes(citations)
            for cid, rang in repetes.items():
                cx.execute("UPDATE citation SET rang = ? WHERE id = ?", (rang, cid))
            if repetes:
                citations = cx.execute("SELECT * FROM citation WHERE cible_table = 'objet' AND cible_id = ? AND "
                                       "coalesce(role, '') NOT IN ('provenance', 'non retenue') ORDER BY rang, id",
                                       (o,)).fetchall()
            note = e._note(o)
            deja = {int(r) for r in cit.REPERE.findall(note)}
            libres = [c for c in citations if c["rang"] not in deja]
            changements = []
            # photo réduite pour l'historique (la photo complète de 40 000 fiches prendrait des heures) : la note
            # avant / après, et les citations déplacées (l'annulation d'un envoi, elle, relit les fichiers)
            avant, apres = {"note": note}, {}
            if repetes:
                changements.append(f"{len(repetes)} citation(s) renumérotée(s) (numéro déjà pris)")
                apres["citations_renumerotees"] = sorted(repetes.values())
            # 1. repères Notion de la note
            places = reperes_notion(note, citations) if len(libres) == len(citations) else []
            if places:
                for debut, fin, c in reversed(places):
                    note = note[:debut] + cit.repere(c["rang"]) + note[fin:]
                e._ecrire_note(o, note)
                apres["note"] = note
                faites = {c["id"] for _, _, c in places}
                passages += len(faites)
                changements.append(f"{len(faites)} citation(s) sur un passage ({len(places)} repère(s) Notion)")
            # 2. dates complètes : sur la propriété qui a cette date
            sur_passage = {c["id"] for _, _, c in places}
            proprietes_dates = None
            for c in citations:
                if c["id"] in sur_passage or c["rang"] in deja:
                    continue
                dates = set(DATE.findall(c["extrait"] or ""))
                if not dates:
                    continue
                if proprietes_dates is None:
                    proprietes_dates = _dates_des_proprietes(cx, o)
                visees = [p for p, ds in proprietes_dates if ds & dates]
                if not visees or not dates <= set().union(*(ds for p, ds in proprietes_dates if p in visees)):
                    continue  # une date de la citation ne se retrouve nulle part : laissée sur la fiche
                noms = []
                try:
                    for i, p in enumerate(visees):
                        table, ident, _ = e._cible_citation(o, f"{p['nom']}={p['valeur']}")
                        rang = cx.execute("SELECT coalesce(max(rang), 0) + 1 FROM citation WHERE cible_table = ? "
                                          "AND cible_id = ?", (table, ident)).fetchone()[0]
                        if i == 0:
                            cx.execute("UPDATE citation SET cible_table = ?, cible_id = ?, rang = ? WHERE id = ?",
                                       (table, ident, rang, c["id"]))
                        else:
                            cx.execute("INSERT INTO citation (source_id, cible_table, cible_id, localisation, extrait, "
                                       "consulte_le, certitude_id, role, traduction, commentaire, rang, valeur) "
                                       "SELECT source_id, ?, ?, localisation, extrait, consulte_le, certitude_id, role, "
                                       "traduction, commentaire, ?, valeur FROM citation WHERE id = ?",
                                       (table, ident, rang, c["id"]))
                        noms.append(p["nom"])
                except ErreurEdition as x:
                    b.refuser(cx, o, f"propriété ambiguë ({x})")
                    continue
                proprietes += 1
                apres.setdefault("citations_rangees", []).append([c["source_id"], c["extrait"], noms])
                changements.append("1 citation sur " + ", ".join(dict.fromkeys(noms)))
            if changements:
                b.noter(cx, o, " ; ".join(changements))
                b.compte += 1
                if appliquer:
                    apres.setdefault("note", note)
                    e._historiser(o, "modification", avant, apres)

    _executer(e, appliquer, travail)
    b.remarques.append(f"Citations placées sur un passage (repères Notion) : {passages} ; sur une propriété "
                       f"(par sa date) : {proprietes}")
    return b
