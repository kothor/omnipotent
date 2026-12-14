"""Forme d'un événement : ponctuel ou prolongé.

- **Ponctuel** : la fiche porte sa date (champ « début »), exacte ou imprécise (sa précision : jour, mois,
  année…). Elle n'a ni fin ni événement de début.
- **Prolongé** : la fiche ne porte aucune date. Elle est reliée à l'événement (ponctuel) qui la commence et à
  celui qui la termine, par des liens de rôle « debut » et « fin » (type de relation, colonne ``role_temps`` :
  « Début » et « Fin » dans Histoire). Ses dates sont celles de ces deux événements. Une fin manquante est soit
  un manque, soit un événement encore en cours : le champ « en cours » (valeur « oui ») le dit.

Une faction ou un personnage sont datés de la même façon (apparition, naissance…), mais sans champ « début » :
ce qui suit ne vaut que pour les fiches dont le modèle déclare le champ « début » (l'arbre d'Histoire).
Les liens symétriques (« Début de période ») ne comptent pas : ils relient un événement à une période dans
les deux sens, ce ne sont pas les bornes de la fiche.

Les règles de chaque sorte (une guerre est toujours prolongée, une naissance toujours ponctuelle) sont dans
les modèles (omnipotent/modeles.py), avec les règles ordinaires : lien « Début » obligatoire ou interdit, champ
« fin » interdit… Ici, seulement ce que ces règles ne savent pas dire : une date ou un événement de début, pas les
deux, pas aucun ; un prolongé a une fin ou est « en cours ».
"""

import sqlite3

DEBUT, FIN, EN_COURS = "début", "fin", "en cours"  # codes des champs
ROLES = {DEBUT: "debut", FIN: "fin"}  # champ de date → rôle des liens qui le remplacent
OUI = "oui"  # valeur d'un champ booléen coché ; tout autre texte (ou rien) = non
VRAI = {"oui", "o", "vrai", "true", "1", "x"}
FAUX = {"non", "n", "faux", "false", "0", ""}


def lire_booleen(texte: str) -> bool:
    """« oui », « vrai », « 1 »… → True ; « non », « », « 0 »… → False ; sinon ValueError."""
    t = (texte or "").strip().casefold()
    if t in VRAI:
        return True
    if t in FAUX:
        return False
    raise ValueError(f"oui ou non attendu, reçu « {texte} »")


def sql_valeur_liee(objet: str, role: str) -> str:
    """Expression SQL : id de la date (champ « début ») de l'événement relié à ``objet`` (colonne SQL) par un
    lien sortant non symétrique de rôle ``role`` (texte SQL : « 'debut' », « ? »…), fiches à la corbeille
    exclues ; NULL s'il n'y en a pas."""
    return ("(SELECT v.id FROM relation r JOIN type_relation t ON t.id = r.type_relation_id "
            "JOIN objet x ON x.id = r.cible_id JOIN valeur v ON v.objet_id = r.cible_id "
            "JOIN champ ch ON ch.id = v.champ_id "
            f"WHERE r.source_id = {objet} AND t.role_temps = {role} AND t.symetrique = 0 "
            "AND x.supprime_le IS NULL AND ch.code = 'début' AND v.date_giga IS NOT NULL "
            "ORDER BY r.ordre, r.id, v.id LIMIT 1)")


def a_le_champ(cx: sqlite3.Connection, type_id: str, code: str) -> bool:
    """Le modèle ``type_id`` (ou un modèle parent) déclare-t-il le champ ``code`` ?"""
    from omnipotent.edition import ascendance
    chaine = ascendance(cx, type_id)
    return cx.execute(f"SELECT 1 FROM champ WHERE code = ? AND type_id IN ({','.join('?' * len(chaine))})",
                      (code, *chaine)).fetchone() is not None


def types_dates(cx: sqlite3.Connection) -> list[str]:
    """Les modèles qui déclarent le champ « début » (eux ou un modèle parent) : l'arbre d'Histoire."""
    from omnipotent.edition import _sous_types
    res: set[str] = set()
    for (t,) in cx.execute("SELECT type_id FROM champ WHERE code = ?", (DEBUT,)):
        res.update(_sous_types(cx, t))
    return sorted(res)


def en_cours(cx: sqlite3.Connection, o: str) -> bool:
    r = cx.execute("SELECT v.texte FROM valeur v JOIN champ ch ON ch.id = v.champ_id WHERE v.objet_id = ? "
                   "AND ch.code = ? ORDER BY v.id LIMIT 1", (o, EN_COURS)).fetchone()
    return bool(r and r[0] and r[0].strip().casefold() in VRAI)


def _liens(cx: sqlite3.Connection, o: str, role: str) -> int:
    return cx.execute("SELECT count(*) FROM relation r JOIN type_relation t ON t.id = r.type_relation_id "
                      "JOIN objet x ON x.id = r.cible_id WHERE r.source_id = ? AND t.role_temps = ? "
                      "AND t.symetrique = 0 AND x.supprime_le IS NULL", (o, role)).fetchone()[0]


def _valeurs(cx: sqlite3.Connection, o: str, code: str) -> int:
    return cx.execute("SELECT count(*) FROM valeur v JOIN champ ch ON ch.id = v.champ_id WHERE v.objet_id = ? "
                      "AND ch.code = ?", (o, code)).fetchone()[0]


def forme(cx: sqlite3.Connection, o: str) -> str | None:
    """« ponctuel », « prolongé », ou None (fiche hors de l'arbre d'Histoire, ou ni date ni début)."""
    tid = cx.execute("SELECT type_id FROM objet WHERE id=?", (o,)).fetchone()
    if not tid or not a_le_champ(cx, tid[0], DEBUT):
        return None
    if _liens(cx, o, ROLES[DEBUT]):
        return "prolongé"
    return "ponctuel" if _valeurs(cx, o, DEBUT) else None


def defauts(cx: sqlite3.Connection, o: str, deja: set[str] = frozenset()) -> list[dict]:
    """Écarts de forme de la fiche, au format de ``modeles.defauts_fiche`` : date et événement de début à la
    fois ; ni l'un ni l'autre ; événement de début sans événement de fin ni « en cours ». ``deja`` : propriétés
    déjà signalées par les règles du modèle (« champ:début » obligatoire…), pour ne pas les répéter."""
    r = cx.execute("SELECT o.type_id, t.code FROM objet o JOIN type t ON t.objet_id = o.type_id WHERE o.id=?",
                   (o,)).fetchone()
    if not r or not a_le_champ(cx, r[0], DEBUT):
        return []
    from omnipotent.edition import libelles_types
    modele, libelle_modele = r[1], libelles_types(cx).get(r[1], r[1])
    date, debut = _valeurs(cx, o, DEBUT), _liens(cx, o, ROLES[DEBUT])
    fin = _valeurs(cx, o, FIN) + _liens(cx, o, ROLES[FIN])
    res = []

    def ecart(propriete: str, libelle: str, regle: str, message: str) -> None:
        if propriete not in deja:
            res.append({"propriete": propriete, "libelle": libelle, "regle": regle, "nombre": 0, "borne": None,
                        "modele": modele, "modele_libelle": libelle_modele, "message": message})

    if date and debut:
        ecart("forme:date-et-debut", "Date", "interdit",
              "Date et événement de début à la fois : un événement ponctuel a une date, un événement prolongé "
              "a un événement de début et un de fin (pas de date)")
    elif not date and not debut:
        ecart("champ:" + DEBUT, DEBUT, "obligatoire",
              "Ni date ni événement de début : une date (événement ponctuel), ou un événement de début et un de "
              "fin (événement prolongé)")
    elif debut and not fin and not en_cours(cx, o) and a_le_champ(cx, r[0], EN_COURS):
        ecart("forme:fin", "Fin", "obligatoire",
              "Fin manquante : relier l'événement de fin, ou cocher « en cours » s'il n'est pas fini")
    return res
