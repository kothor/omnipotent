"""« Existait à la divergence » : calculé à partir des dates de la fiche, au lieu d'un tag.

Une ligne temporelle qui part d'une autre (Thanarchy part des Univers réels le 11 janvier 2015) partage tout ce
qui existait dans sa parente à la date de divergence. Le tag Notion « Divergence : Thanarchy » le notait à la
main ; ici, on le calcule :

- la fiche est classée dans l'univers parent (« Univers réels ») ;
- son début (date propre, sinon celle de son événement d'apparition, de naissance…) est au plus tard ce jour-là ;
- sa fin (date propre, sinon celle de sa disparition, de sa mort…) est au plus tôt ce jour-là. Sans fin, elle
  existe toujours, sauf un événement ponctuel (CONFIG["types_ponctuels"], moins CONFIG["types_durables"]) : il ne dure que sa
  date.

Après la divergence, la ligne fille reçoit encore ce qu'aucune petite variation ne peut changer : les fiches de
la parente classées dans l'axe « Passe la divergence » (AXE_PASSE : « Fait géophysique » — séisme, éruption —,
« Échéance fixée » — JO, élection à date fixe décidés avant), quelle que soit leur date.

Une date imprécise couvre toute sa période (« 2015 » va du 1er janvier au 31 décembre) : il suffit qu'elle
touche le jour de la divergence. Réponse : « oui », « non », ou « sans date » quand le début manque (et que la
fin ne suffit pas à dire non).
"""

import sqlite3

from omnipotent import edition as ed
from omnipotent import formes
from omnipotent.organisation import AXE_UNIVERS
from omnipotent.temps import (
    SECONDES_PAR_GIGA_ANNEE,
    SECONDES_PAR_JOUR,
    Instant,
    Precision,
    civil_depuis_jours,
    formater_date,
)

OUI, NON, SANS_DATE = "oui", "non", "sans date"
AXE_PASSE = "passe-divergence"  # axe des événements qui arrivent dans toutes les lignes (séisme, JO prévus)
LIBELLE = "Existait à la divergence : {}"


def lignes(cx: sqlite3.Connection) -> list[dict]:
    """Les lignes temporelles qui partent d'une autre : {libelle, parente, terme_parent, date (texte ou None),
    giga, reste, precision}. Le libellé est celui du terme d'univers de la ligne."""
    res = []
    for r in cx.execute(
            "SELECT t.libelle, p.libelle, p.id, l.divergence_giga, l.divergence_reste, l.divergence_precision, t.id "
            "FROM ligne_temporelle l JOIN terme t ON t.objet_id = l.objet_id JOIN axe a ON a.id = t.axe_id "
            "JOIN terme p ON p.objet_id = l.parente_id AND p.axe_id = a.id "
            "WHERE a.code = ? AND l.parente_id IS NOT NULL ORDER BY t.libelle", (AXE_UNIVERS,)):
        date = formater_date(r[3], r[4], r[5]) if r[3] is not None else None
        res.append({"libelle": r[0], "parente": r[1], "terme_parent": r[2], "date": date,
                    "giga": r[3], "reste": r[4], "precision": r[5], "terme": r[6]})
    return res


def ligne(cx: sqlite3.Connection, libelle: str) -> dict:
    for li in lignes(cx):
        if li["libelle"].casefold() == libelle.strip().casefold():
            return li
    noms = ", ".join(x["libelle"] for x in lignes(cx)) or "aucune"
    raise ed.ErreurEdition(f"pas de ligne temporelle « {libelle} » qui parte d'une autre (lignes : {noms})")


def periode(secondes: int, precision: str | None) -> tuple[int, int]:
    """[début, fin[ en secondes de la période que couvre une date de cette précision."""
    jours = secondes // SECONDES_PAR_JOUR
    a, m, _ = civil_depuis_jours(jours)
    p = precision or Precision.JOUR.value
    if p == Precision.SECONDE.value:
        return secondes, secondes + 1
    if p == Precision.JOUR.value:
        return jours * SECONDES_PAR_JOUR, (jours + 1) * SECONDES_PAR_JOUR
    if p == Precision.MOIS.value:
        debut = Instant.gregorien(a, m).secondes
        return debut, Instant.gregorien(a + (m == 12), m % 12 + 1).secondes
    annees = {Precision.ANNEE.value: 1, Precision.SIECLE.value: 100, Precision.MILLENAIRE.value: 1000}
    if p in annees:
        debut = Instant.gregorien(a).secondes
        return debut, Instant.gregorien(a + annees[p]).secondes
    giga = {Precision.MILLION_ANNEES.value: 10**-3, Precision.MILLIARD_ANNEES.value: 1}.get(p, 0)
    return secondes, secondes + max(1, int(SECONDES_PAR_GIGA_ANNEE * giga))


def _types_ponctuels(cx: sqlite3.Connection) -> set[str]:
    from omnipotent.notion.importer import CONFIG

    def arbre(codes) -> set[str]:
        res: set[str] = set()
        for code in codes:
            r = cx.execute("SELECT objet_id FROM type WHERE code = ?", (code,)).fetchone()
            if r:
                res.update(ed._sous_types(cx, r[0]))
        return res
    return arbre(CONFIG.get("types_ponctuels", ())) - arbre(CONFIG.get("types_durables", ()))


def bornes(cx: sqlite3.Connection) -> dict[str, tuple]:
    """{fiche: (début, fin)} : chaque borne est la période (début, fin[) en secondes de la date, ou None.

    Comme la fiche les affiche : ses dates propres si elle en a, sinon celles de ses événements de début et de
    fin (premier lien, première date)."""
    propres: dict[str, dict] = {}
    for o, code, g, r, p in cx.execute(
            "SELECT v.objet_id, ch.code, v.date_giga, v.date_reste, v.date_precision FROM valeur v "
            "JOIN champ ch ON ch.id = v.champ_id WHERE ch.code IN ('début', 'fin') AND v.date_giga IS NOT NULL "
            "ORDER BY v.id"):
        propres.setdefault(o, {}).setdefault("debut" if code == "début" else "fin", (g, r, p))
    lies: dict[str, dict] = {}
    for o, role, g, r, p in cx.execute(
            "SELECT rel.source_id, t.role_temps, v.date_giga, v.date_reste, v.date_precision FROM relation rel "
            "JOIN type_relation t ON t.id = rel.type_relation_id JOIN valeur v ON v.objet_id = rel.cible_id "
            "JOIN champ ch ON ch.id = v.champ_id WHERE t.role_temps IN ('debut', 'fin') AND ch.code = 'début' "
            "AND v.date_giga IS NOT NULL ORDER BY rel.id, v.id"):
        lies.setdefault(o, {}).setdefault(role, (g, r, p))
    res = {}
    for o in propres.keys() | lies.keys():
        dates = propres.get(o) or lies[o]
        res[o] = tuple(periode(Instant.depuis_paire(d[0], d[1]).secondes, d[2]) if d else None
                       for d in (dates.get("debut"), dates.get("fin")))
    return res


def etats(cx: sqlite3.Connection, libelle: str) -> dict[str, str]:
    """{fiche: oui / non / sans date} pour les fiches de l'univers parent (hors corbeille) ; les autres fiches
    n'ont pas de réponse. Sans date de divergence connue : ErreurEdition."""
    li = ligne(cx, libelle)
    if li["giga"] is None:
        raise ed.ErreurEdition(f"la date de divergence de « {li['libelle']} » n'est pas connue")
    d_debut, d_fin = periode(Instant.depuis_paire(li["giga"], li["reste"]).secondes, li["precision"])
    toutes = bornes(cx)
    ponctuels = _types_ponctuels(cx)
    # seul un événement qui porte sa propre date est ponctuel : un événement prolongé (daté par ses événements
    # de début et de fin) ou « en cours » dure (voir omnipotent/formes.py)
    datees = {r[0] for r in cx.execute("SELECT DISTINCT v.objet_id FROM valeur v JOIN champ ch ON ch.id = v.champ_id "
                                       "WHERE ch.code = ? AND v.date_giga IS NOT NULL", (formes.DEBUT,))}
    en_cours = {r[0] for r in cx.execute("SELECT v.objet_id, v.texte FROM valeur v JOIN champ ch ON ch.id = v.champ_id "
                                         "WHERE ch.code = ?", (formes.EN_COURS,))
                if r[1] and r[1].strip().casefold() in formes.VRAI}
    res = {}
    # jointure depuis le classement : un EXISTS par fiche parcourrait l'index du terme pour chacune (très lent)
    for o, type_id in cx.execute(
            "SELECT DISTINCT o.id, o.type_id FROM classement c JOIN objet o ON o.id = c.objet_id "
            "WHERE c.terme_id = ? AND o.supprime_le IS NULL", (li["terme_parent"],)):
        debut, fin = toutes.get(o, (None, None))
        if fin is None and debut is not None:
            ponctuel = type_id in ponctuels and o in datees and o not in en_cours
            fin = debut if ponctuel else (debut[0], None)  # sans fin : toujours là, sauf un ponctuel
        if fin is not None and fin[1] is not None and fin[1] <= d_debut:
            res[o] = NON  # fini avant
        elif debut is None:
            res[o] = SANS_DATE
        else:
            res[o] = OUI if debut[0] < d_fin else NON
    return res


def heritees(cx: sqlite3.Connection, termes: list[str], memo: dict | None = None) -> list[str]:
    """Fiches que des univers (identifiants de termes, sous-univers compris) reçoivent de leur ligne parente :
    pour chaque ligne temporelle parmi eux dont la date de divergence est connue, les fiches qui existaient à
    cette date (« oui »). Ainsi l'univers Thanarchy montre ce qui existait le 11/01/2015 sans tag.
    ``memo`` : calcul gardé d'un appel à l'autre (une page qui compte plusieurs univers)."""
    memo = {} if memo is None else memo
    res: set[str] = set()
    for li in lignes(cx):
        if li["terme"] in termes and li["giga"] is not None:
            if li["libelle"] not in memo:
                memo[li["libelle"]] = ([o for o, v in etats(cx, li["libelle"]).items() if v == OUI]
                                       + passent(cx, li["terme_parent"]))
            res.update(memo[li["libelle"]])
    return sorted(res)


def passent(cx: sqlite3.Connection, terme_parent: str) -> list[str]:
    """Fiches de la ligne parente (terme ``terme_parent``) classées dans l'axe « Passe la divergence » : la ligne
    fille les reçoit même si elles sont postérieures à la divergence. Aucune si l'axe n'existe pas."""
    return [r[0] for r in cx.execute(
        "SELECT DISTINCT c.objet_id FROM classement c JOIN objet o ON o.id = c.objet_id "
        "WHERE c.terme_id = ? AND o.supprime_le IS NULL AND EXISTS (SELECT 1 FROM classement p JOIN terme t "
        "ON t.id = p.terme_id JOIN axe a ON a.id = t.axe_id WHERE p.objet_id = o.id AND a.code = ?)",
        (terme_parent, AXE_PASSE))]


def comparer_au_tag(cx: sqlite3.Connection, libelle: str) -> dict:
    """Compare le calcul au tag « Divergence : <ligne> » (classement d'univers) avant de retirer ce tag.

    {"tag": libellé du tag ou None, "date": date de divergence ou None,
     "non_reproduits": [{id, nom, type, calcul}] (fiches taguées que le calcul ne dit pas « oui »),
     "en_plus": {type: nombre} (fiches « oui » sans le tag)}."""
    li = ligne(cx, libelle)
    tag = cx.execute("SELECT t.id, t.libelle FROM terme t JOIN axe a ON a.id = t.axe_id WHERE a.code = ? "
                     "AND t.libelle = ?", (AXE_UNIVERS, f"Divergence : {li['libelle']}")).fetchone()
    tagues = [r[0] for r in cx.execute(
        "SELECT c.objet_id FROM classement c JOIN objet o ON o.id = c.objet_id WHERE c.terme_id = ? "
        "AND o.supprime_le IS NULL ORDER BY c.objet_id", (tag[0],))] if tag else []
    calcul = etats(cx, li["libelle"]) if li["giga"] is not None else {}
    codes = dict(cx.execute("SELECT objet_id, code FROM type"))

    def type_de(o):
        return codes.get(cx.execute("SELECT type_id FROM objet WHERE id = ?", (o,)).fetchone()[0], "")

    non_reproduits = []
    for o in tagues:
        c = calcul.get(o)
        if c != OUI:
            non_reproduits.append({"id": o, "nom": ed.nom_principal(cx, o), "type": type_de(o),
                                   "calcul": c or ("hors de l'univers parent" if li["giga"] is not None
                                                   else "date de divergence inconnue")})
    non_reproduits.sort(key=lambda x: (x["calcul"], x["type"], x["nom"].casefold()))
    en_plus: dict[str, int] = {}
    deja = set(tagues)
    for o, c in calcul.items():
        if c == OUI and o not in deja:
            t = type_de(o)
            en_plus[t] = en_plus.get(t, 0) + 1
    return {"ligne": li["libelle"], "tag": tag[1] if tag else None, "date": li["date"], "tagues": len(tagues),
            "non_reproduits": non_reproduits, "en_plus": dict(sorted(en_plus.items(), key=lambda x: -x[1]))}
