"""Lignes temporelles : un univers qui part d'un autre à une date donnée, et hérite de ce qui précède.

Une ligne est un univers du sélecteur (terme de l'axe « univers ») auquel on donne une ligne parente et une
date de divergence, rangées dans la table ``ligne_temporelle`` (sur la fiche du concept de l'univers, donc
synchronisées et historisées comme le reste). Exemple : Thanarchy part des Univers réels le 11/01/2015.

Ce que montre une ligne :

- ses propres fiches : classées dans son univers ou un de ses sous-univers ;
- par héritage, ce que montre sa parente et qui commence avant la divergence, ou qui n'a pas de date
  (un lieu, une culture existent des deux côtés). Tant que la date de divergence n'est pas fixée, seules les
  fiches sans date sont héritées. La date d'une fiche est son champ « début », sinon la date
  de son événement de début (naissance, apparition… : liens de rôle temporel « debut »).

Une ligne ne remonte pas dans l'univers au-dessus d'elle dans l'arbre : choisir « Univers réels » ne montre
pas les fiches propres à Thanarchy, même si Thanarchy est rangé sous « Univers réels ». Une ligne sans parente
est « à part » : même univers physique, mais ni mélangée ni héritée (Les Terres de l'Aube, sur une autre
planète des milliards d'années plus tôt) ; sauf si d'autres lignes en partent : c'est alors une racine
(Univers réels), qui reste comprise dans l'univers au-dessus d'elle.
Rien n'est propre à un univers : tout vient des données.
"""

import sqlite3

from omnipotent.organisation import AXE_UNIVERS, descendants
from omnipotent.temps import SECONDES_PAR_GIGA_ANNEE, Instant, formater_date

PROFONDEUR_MAX = 20  # garde-fou contre une boucle (A part de B qui part de A)


def debut_sql(alias: str = "o") -> str:
    """Expression SQL : début de la fiche en secondes (NULL si elle n'a pas de date)."""
    g = SECONDES_PAR_GIGA_ANNEE
    return (f"coalesce((SELECT min(v.date_giga * {g} + v.date_reste) FROM valeur v JOIN champ ch ON ch.id = v.champ_id "
            f"WHERE v.objet_id = {alias}.id AND ch.code = 'début' AND v.date_giga IS NOT NULL), "
            f"(SELECT min(v.date_giga * {g} + v.date_reste) FROM relation r JOIN type_relation t "
            f"ON t.id = r.type_relation_id JOIN valeur v ON v.objet_id = r.cible_id JOIN champ ch ON ch.id = v.champ_id "
            f"WHERE r.source_id = {alias}.id AND t.role_temps = 'debut' AND ch.code = 'début' "
            f"AND v.date_giga IS NOT NULL))")


def lignes(cx: sqlite3.Connection) -> dict[str, dict]:
    """Les lignes déclarées, par terme d'univers : {terme: {parente: terme ou None, divergence: secondes ou None…}}."""
    res = {}
    for t, libelle, parente, libelle_parente, giga, reste, precision in cx.execute(
            "SELECT t.id, t.libelle, tp.id, tp.libelle, l.divergence_giga, l.divergence_reste, l.divergence_precision "
            "FROM ligne_temporelle l JOIN terme t ON t.objet_id = l.objet_id JOIN axe a ON a.id = t.axe_id "
            "LEFT JOIN terme tp ON tp.objet_id = l.parente_id AND tp.axe_id = t.axe_id WHERE a.code = ?",
            (AXE_UNIVERS,)):
        res[t] = {"libelle": libelle, "parente": parente, "parente_libelle": libelle_parente,
                  "divergence": None if giga is None else Instant.depuis_paire(giga, reste).secondes,
                  "divergence_texte": None if giga is None else formater_date(giga, reste, precision),
                  "divergence_precision": precision}
    return res


def termes_propres(cx: sqlite3.Connection, terme: str, decl: dict[str, dict] | None = None) -> list[str]:
    """Le terme et ses sous-termes, sans les sous-univers qui sont des lignes (divergentes ou à part)."""
    decl = lignes(cx) if decl is None else decl
    exclus: set[str] = set()
    racines = {x["parente"] for x in decl.values()}  # une racine (Univers réels) reste dans l'univers au-dessus
    for d in descendants(cx, terme):
        if d != terme and d in decl and (decl[d]["parente"] or d not in racines):
            exclus.update(descendants(cx, d))
    return [d for d in descendants(cx, terme) if d not in exclus]


def condition(cx: sqlite3.Connection, terme: str, alias: str = "o") -> tuple[str, list]:
    """Condition SQL : l'objet est visible dans cet univers (ses fiches, plus l'héritage de ses lignes parentes)."""
    decl = lignes(cx)
    params, vus = [], set()

    def visible(t: str, profondeur: int) -> str:
        if t in vus or profondeur > PROFONDEUR_MAX:
            return "0"
        vus.add(t)
        ids = termes_propres(cx, t, decl)
        params.extend(ids)
        # sous-requête non corrélée, calculée une fois : avec « EXISTS … c.objet_id = o.id », SQLite parcourait
        # parfois tous les classements du terme pour chaque fiche (des minutes pour « Divergence : Thanarchy »)
        sql = f"{alias}.id IN (SELECT c.objet_id FROM classement c WHERE c.terme_id IN ({','.join('?' * len(ids))}))"
        ligne = decl.get(t)
        if ligne and ligne["parente"]:
            herite = visible(ligne["parente"], profondeur + 1)
            # date de divergence pas encore fixée (Eternal Crisis) : seules les fiches sans date sont héritées
            avant = (f"{debut_sql(alias)} IS NULL" if ligne["divergence"] is None
                     else f"({debut_sql(alias)} IS NULL OR {debut_sql(alias)} < ?)")
            sql = f"({sql} OR ({herite} AND {avant}))"
            if ligne["divergence"] is not None:
                params.append(ligne["divergence"])
        return sql

    sql = visible(terme, 0)
    return sql, params


def herite_de(cx: sqlite3.Connection, objet: str, terme: str) -> str | None:
    """Si la fiche n'est visible dans cet univers que par héritage : le nom de l'univers d'où elle vient."""
    decl = lignes(cx)
    t, profondeur = terme, 0
    while profondeur <= PROFONDEUR_MAX:
        ids = termes_propres(cx, t, decl)
        if cx.execute(f"SELECT 1 FROM classement WHERE objet_id = ? AND terme_id IN ({','.join('?' * len(ids))})",
                      (objet, *ids)).fetchone():
            return None if t == terme else decl[t]["libelle"] if t in decl else _libelle(cx, t)
        ligne = decl.get(t)
        if not ligne or not ligne["parente"]:
            return None
        t, profondeur = ligne["parente"], profondeur + 1
    return None


def _libelle(cx: sqlite3.Connection, terme: str) -> str:
    r = cx.execute("SELECT libelle FROM terme WHERE id=?", (terme,)).fetchone()
    return r[0] if r else terme
