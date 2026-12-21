"""Remonter sur un modèle les propriétés que tous ses sous-modèles déclarent pareil (Kothor, 21/12 : Période et
Événement prolongé répètent les mêmes propriétés ; un modèle « Temps long » au-dessus d'eux les porte une fois).

Ce qui remonte, seulement si CHAQUE sous-modèle direct le déclare à l'identique :
- une propriété de lien (même règle, même nombre) ; les modèles visés : leur réunion sur le parent, chaque
  sous-modèle garde les siens s'ils sont plus étroits (un sous-modèle peut resserrer) ;
- une propriété (champ : même nom, type, options, « ou » fiche), avec les valeurs des fiches ;
- une règle de classement (univers obligatoire…), un tag posé par le modèle, une propriété calculée, l'encart.
Le parent ne doit pas déjà déclarer autrement la même chose."""

import json

from omnipotent import modeles
from omnipotent.edition.commun import ErreurEdition


class _Apercu(Exception):
    def __init__(self, bilan: dict):
        super().__init__("aperçu")
        self.bilan = bilan


def _identiques(lignes_par_enfant: list[set]) -> set:
    """Ce qui est dans chaque ensemble."""
    commun = set(lignes_par_enfant[0])
    for x in lignes_par_enfant[1:]:
        commun &= x
    return commun


class EcrireRemonter:
    def remonter_proprietes(self, code: str, appliquer: bool = False) -> dict:
        """Remonte sur le modèle ``code`` ce que tous ses sous-modèles directs déclarent pareil (voir le module).
        Renvoie le bilan ; ``appliquer`` : l'écrire (tout ou rien). Une ligne d'historique par modèle touché, et
        par fiche dont une valeur change de propriété (pour qu'elle parte au prochain envoi)."""
        def faire() -> dict:
            cx = self.cx
            tid = modeles._type_id(cx, code)
            types = modeles._types(cx)
            enfants = sorted(t for t, x in types.items() if x["parent"] == tid)
            if len(enfants) < 2:
                raise ErreurEdition(f"« {code} » a moins de deux sous-modèles directs : rien de commun à remonter")
            nom = {t: types[t]["code"] for t in types}
            bilan = {"modele": code, "sous_modeles": [nom[t] for t in enfants], "liens": [], "champs": [],
                     "classements": [], "tags": [], "calculs": [], "encart": False, "fiches": 0}
            avant = {t: self._etat(t) for t in [tid, *enfants]}
            marques = ",".join("?" * len(enfants))

            def par_enfant(sql: str) -> list[set]:
                lignes = cx.execute(sql.format(marques=marques), enfants).fetchall()
                return [{tuple(x[1:]) for x in lignes if x[0] == t} for t in enfants]

            # liens : règle et nombre identiques
            regles = _identiques(par_enfant(
                "SELECT type_id, type_relation_id, sens, regle FROM regle_lien WHERE type_id IN ({marques})"))
            limites = par_enfant("SELECT type_id, nature, code, sens, maximum, minimum FROM limite_propriete "
                                 "WHERE type_id IN ({marques})")
            limites_communes = _identiques(limites)
            deja = {(a, b) for a, b in cx.execute("SELECT type_relation_id, sens FROM regle_lien WHERE type_id=?", (tid,))}
            libelles = dict(cx.execute("SELECT id, libelle FROM type_relation"))
            inverses = dict(cx.execute("SELECT id, coalesce(libelle_inverse, libelle) FROM type_relation"))
            for tr, sens, regle in sorted(regles):
                if (tr, sens) in deja:
                    continue
                sa_limite = [{x for x in lim if x[0] == "lien" and x[1] == tr and x[2] == sens} for lim in limites]
                if any(s != sa_limite[0] for s in sa_limite):
                    continue  # nombres différents : chaque sous-modèle garde le sien
                cx.execute("INSERT INTO regle_lien (type_id, type_relation_id, sens, regle) VALUES (?,?,?,?)",
                           (tid, tr, sens, regle))
                cx.execute(f"DELETE FROM regle_lien WHERE type_relation_id=? AND sens=? AND type_id IN ({marques})",
                           (tr, sens, *enfants))
                for _, c, s, maxi, mini in sa_limite[0]:
                    cx.execute("INSERT INTO limite_propriete (type_id, nature, code, sens, maximum, minimum) "
                               "VALUES (?,?,?,?,?,?)", (tid, "lien", c, s, maxi, mini))
                cx.execute(f"DELETE FROM limite_propriete WHERE nature='lien' AND code=? AND sens=? "
                           f"AND type_id IN ({marques})", (tr, sens, *enfants))
                vises = [{t for (t,) in cx.execute("SELECT terme_id FROM cible_lien WHERE type_id=? AND "
                                                   "type_relation_id=? AND sens=?", (e, tr, sens))} for e in enfants]
                if all(vises):  # chacun vise des modèles : le parent vise leur réunion, chacun garde les siens s'ils
                    reunion = set().union(*vises)  # sont plus étroits
                    for terme in sorted(reunion):
                        cx.execute("INSERT INTO cible_lien (type_id, type_relation_id, sens, terme_id) VALUES "
                                   "(?,?,?,?)", (tid, tr, sens, terme))
                    for e, v in zip(enfants, vises):
                        if v == reunion:
                            cx.execute("DELETE FROM cible_lien WHERE type_id=? AND type_relation_id=? AND sens=?",
                                       (e, tr, sens))
                bilan["liens"].append(libelles[tr] if sens == "sortant" else inverses[tr])
            # classements (univers obligatoire…) et leurs nombres
            deja = {(a, b) for a, b in cx.execute("SELECT nature, code FROM regle_propriete WHERE type_id=?", (tid,))}
            for nature, c, regle in sorted(_identiques(par_enfant(
                    "SELECT type_id, nature, code, regle FROM regle_propriete WHERE nature='axe' "
                    "AND type_id IN ({marques})"))):
                if (nature, c) in deja:
                    continue
                cx.execute("INSERT INTO regle_propriete (type_id, nature, code, regle) VALUES (?,?,?,?)",
                           (tid, nature, c, regle))
                cx.execute(f"DELETE FROM regle_propriete WHERE nature=? AND code=? AND type_id IN ({marques})",
                           (nature, c, *enfants))
                bilan["classements"].append(c)
            for nature, c, s, maxi, mini in sorted(x for x in limites_communes if x[0] == "axe"):
                if cx.execute("SELECT 1 FROM limite_propriete WHERE type_id=? AND nature=? AND code=? AND sens=?",
                              (tid, nature, c, s)).fetchone():
                    continue
                cx.execute("INSERT INTO limite_propriete (type_id, nature, code, sens, maximum, minimum) "
                           "VALUES (?,?,?,?,?,?)", (tid, nature, c, s, maxi, mini))
                cx.execute(f"DELETE FROM limite_propriete WHERE nature=? AND code=? AND sens=? "
                           f"AND type_id IN ({marques})", (nature, c, s, *enfants))
            # propriétés (champs) identiques, avec les valeurs des fiches
            colonnes = "code, libelle, nature, unite, obligatoire, multiple, lien_id, lien_sens, options"
            deja = {c for (c,) in cx.execute("SELECT code FROM champ WHERE type_id=? AND objet_id IS NULL", (tid,))}
            regles_champ = par_enfant("SELECT type_id, code, regle FROM regle_propriete WHERE nature='champ' "
                                      "AND type_id IN ({marques})")
            fiches: set[str] = set()
            for ligne in sorted(_identiques(par_enfant(
                    f"SELECT type_id, {colonnes} FROM champ WHERE objet_id IS NULL AND type_id IN ({{marques}})")),
                    key=lambda x: x[0]):
                c = ligne[0]
                sa_regle = [{x for x in r if x[0] == c} for r in regles_champ]
                sa_limite_champ = [{x for x in lim if x[0] == "champ" and x[1] == c} for lim in limites]
                if c in deja or any(s != sa_regle[0] for s in sa_regle) \
                        or any(s != sa_limite_champ[0] for s in sa_limite_champ):
                    continue
                nouveau = f"champ:{code}:{c}"
                cx.execute(f"INSERT INTO champ (id, type_id, {colonnes}) VALUES (?,?,{','.join('?' * len(ligne))})",
                           (nouveau, tid, *ligne))
                anciens = [i for (i,) in cx.execute(
                    f"SELECT id FROM champ WHERE code=? AND objet_id IS NULL AND type_id IN ({marques})", (c, *enfants))]
                a_marques = ",".join("?" * len(anciens))
                fiches |= {o for (o,) in cx.execute(
                    f"SELECT DISTINCT objet_id FROM valeur WHERE champ_id IN ({a_marques})", anciens)}
                cx.execute(f"UPDATE valeur SET champ_id=? WHERE champ_id IN ({a_marques})", (nouveau, *anciens))
                cx.execute(f"DELETE FROM champ WHERE id IN ({a_marques})", anciens)
                for _, regle in sa_regle[0]:
                    cx.execute("INSERT INTO regle_propriete (type_id, nature, code, regle) VALUES (?,?,?,?)",
                               (tid, "champ", c, regle))
                cx.execute(f"DELETE FROM regle_propriete WHERE nature='champ' AND code=? AND type_id IN ({marques})",
                           (c, *enfants))
                for _, cc, s, maxi, mini in sa_limite_champ[0]:
                    cx.execute("INSERT INTO limite_propriete (type_id, nature, code, sens, maximum, minimum) "
                               "VALUES (?,?,?,?,?,?)", (tid, "champ", cc, s, maxi, mini))
                cx.execute(f"DELETE FROM limite_propriete WHERE nature='champ' AND code=? AND type_id IN ({marques})",
                           (c, *enfants))
                bilan["champs"].append(ligne[1])
            # tags posés par les modèles (pas leur propre tag de modèle)
            for terme, regle in sorted(_identiques(par_enfant(
                    "SELECT type_id, terme_id, regle FROM tag_modele WHERE type_id IN ({marques})"))):
                if cx.execute("SELECT 1 FROM tag_modele WHERE type_id=? AND terme_id=?", (tid, terme)).fetchone():
                    continue
                cx.execute("INSERT INTO tag_modele (type_id, terme_id, regle) VALUES (?,?,?)", (tid, terme, regle))
                cx.execute(f"DELETE FROM tag_modele WHERE terme_id=? AND type_id IN ({marques})", (terme, *enfants))
                bilan["tags"].append(cx.execute("SELECT libelle FROM terme WHERE id=?", (terme,)).fetchone()[0])
            # propriétés calculées (Date d'une période…)
            for calcul, libelle, recette, entrees, tags_ in sorted(_identiques(par_enfant(
                    "SELECT type_id, calcul, libelle, recette, entrees, tags FROM propriete_calculee "
                    "WHERE type_id IN ({marques})")), key=lambda x: tuple(str(v) for v in x)):
                if cx.execute("SELECT 1 FROM propriete_calculee WHERE type_id=? AND calcul=?", (tid, calcul)).fetchone():
                    continue
                cx.execute("INSERT INTO propriete_calculee (type_id, calcul, libelle, recette, entrees, tags) "
                           "VALUES (?,?,?,?,?,?)", (tid, calcul, libelle, recette, entrees, tags_))
                cx.execute(f"DELETE FROM propriete_calculee WHERE calcul=? AND type_id IN ({marques})",
                           (calcul, *enfants))
                bilan["calculs"].append(libelle)
            # encart : le même partout, et le parent n'en a pas
            encarts = {json.dumps(modeles.encart_propre(cx, e), sort_keys=True) for e in enfants}
            if len(encarts) == 1 and modeles.encart_propre(cx, enfants[0]) is not None \
                    and modeles.encart_propre(cx, tid) is None:
                cx.execute("UPDATE type SET encart=(SELECT encart FROM type WHERE objet_id=?) WHERE objet_id=?",
                           (enfants[0], tid))
                cx.execute(f"UPDATE type SET encart=NULL WHERE objet_id IN ({marques})", enfants)
                bilan["encart"] = True
            conflits = [(nom[t], k) for t, k in modeles.regles_en_conflit(cx, tid)]
            if conflits:
                raise ErreurEdition(f"remonter rendrait des règles impossibles : {conflits[:5]}")
            if not any(bilan[k] for k in ("liens", "champs", "classements", "tags", "calculs", "encart")):
                raise ErreurEdition(f"rien de commun à remonter sur « {code} »")
            for t, a in avant.items():  # les propriétés déclarées ne sont pas dans la photo : le parent a sa ligne
                apres = self._etat(t)
                if apres != a or t == tid:
                    self._historiser(t, "modification", a, apres)
            for o in sorted(fiches):  # la valeur change de propriété : la fiche part au prochain envoi
                etat = self._etat(o)
                self._historiser(o, "modification", etat, etat)
            bilan["fiches"] = len(fiches)
            if not appliquer:
                raise _Apercu(bilan)
            return bilan
        try:
            return self._transaction(faire)
        except _Apercu as a:
            return a.bilan
