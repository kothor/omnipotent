"""Double type (Kothor, 18/12) : une propriété « fiches » qui accepte aussi UNE valeur (date, nombre ou texte) à la
place d'une fiche liée : Naissance, la date tapée OU l'événement. La valeur va dans un champ du modèle rattaché au
lien (``champ.lien_id``, ``champ.lien_sens`` ; un lien symétrique : « sortant ») : ce champ n'est pas une propriété à
part, il fait partie de celle du lien. Fiches liées et valeur se comptent ensemble pour le nombre de la propriété
(« 0 ou 1 » : une date ou un événement, pas les deux)."""

import sqlite3

# un double type = des fiches + une de ces valeurs, jamais plus (Kothor, 18/12)
NATURES = ("date", "nombre", "texte")


def valeur_sql(sens: str | None, existe: bool = False) -> str:
    """Expression SQL : combien de valeurs la fiche ``o`` a dans le champ rattaché au lien ``:tr`` (0 ou 1), ou
    ``existe`` : condition « elle en a une ». ``sens`` : celui de la propriété (« sortant » pour un symétrique)."""
    sens_ = "entrant" if sens == "entrant" else "sortant"
    corps = ("FROM valeur v JOIN champ ch ON ch.id = v.champ_id WHERE v.objet_id = o.id AND ch.lien_id = :tr "
             f"AND ch.lien_sens = '{sens_}'")
    return f"EXISTS (SELECT 1 {corps})" if existe else f"(SELECT count(*) {corps})"


def du_modele(cx: sqlite3.Connection, ascendance: list[str]) -> dict[tuple[str, str], dict]:
    """{(type de lien, sens): {code, libelle, nature, modele}} : les valeurs que ce modèle (``ascendance`` : lui et
    ses parents) accepte à la place d'une fiche liée. Le plus proche l'emporte."""
    res: dict[tuple[str, str], dict] = {}
    if not ascendance:
        return res
    rang = {t: i for i, t in enumerate(ascendance)}
    place = ",".join("?" * len(ascendance))
    for code, libelle, nature, tid, tr, sens in cx.execute(
            f"SELECT code, libelle, nature, type_id, lien_id, lien_sens FROM champ WHERE lien_id IS NOT NULL "
            f"AND objet_id IS NULL AND type_id IN ({place})", ascendance):
        d = res.get((tr, sens))
        if d is None or rang[tid] < rang[d["modele"]]:
            res[(tr, sens)] = {"code": code, "libelle": libelle, "nature": nature, "modele": tid}
    return res


def usages(cx: sqlite3.Connection, types_ids: list[str]) -> dict[tuple[str, str, str], int]:
    """{(type de fiche, type de lien, sens): nombre de fiches qui ont une valeur à la place du lien, et aucun lien de
    ce type} : à ajouter aux fiches qui ont le lien (``modeles._usages``) pour savoir combien ont la propriété."""
    if not types_ids:
        return {}
    place = ",".join("?" * len(types_ids))
    res: dict[tuple[str, str, str], int] = {}
    for t, tr, sens, n in cx.execute(
            f"SELECT o.type_id, ch.lien_id, ch.lien_sens, count(DISTINCT o.id) FROM valeur v JOIN champ ch "
            f"ON ch.id = v.champ_id JOIN objet o ON o.id = v.objet_id WHERE ch.lien_id IS NOT NULL "
            f"AND o.supprime_le IS NULL AND o.type_id IN ({place}) AND NOT EXISTS (SELECT 1 FROM relation r "
            f"WHERE r.type_relation_id = ch.lien_id AND ((ch.lien_sens = 'sortant' AND r.source_id = o.id) "
            f"OR (ch.lien_sens = 'entrant' AND r.cible_id = o.id))) GROUP BY 1, 2, 3", types_ids):
        res[(t, tr, sens)] = n
    return res


def fiches_avec_valeur(cx: sqlite3.Connection, tid: str) -> dict[tuple[str, str], int]:
    """{(type de lien, sens): nombre de fiches qui ont une valeur dans le champ que ce modèle rattache au lien} :
    tant qu'il y en a, la valeur ne peut pas être retirée du modèle (même compte que ``_retirer_propriete``)."""
    return {(tr, sens): n for tr, sens, n in cx.execute(
        "SELECT ch.lien_id, ch.lien_sens, count(DISTINCT v.objet_id) FROM champ ch JOIN valeur v ON v.champ_id = ch.id "
        "WHERE ch.type_id = ? AND ch.lien_id IS NOT NULL AND ch.objet_id IS NULL GROUP BY 1, 2", (tid,))}
