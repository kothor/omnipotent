"""Descendre une propriété d'un modèle sur l'un de ses sous-modèles (Kothor, 28/12 : Mana, Rareté… ne servent qu'aux
éléments de jeu, mais tous les tickets les montraient « à remplir »). L'inverse de ``ecrire_remonter``.

La propriété garde son nom, son type, ses choix, sa règle, son nombre et les valeurs des fiches ; les autres
sous-modèles n'en héritent plus. Refusé si une fiche hors du sous-modèle, même à la corbeille, y a une valeur."""

from omnipotent import modeles, proprietes_calculees
from omnipotent.edition.commun import ErreurEdition, resoudre_type


class _Apercu(Exception):
    def __init__(self, bilan: dict):
        super().__init__("aperçu")
        self.bilan = bilan


class EcrireDescendre:
    def descendre_proprietes(self, type_code: str, codes: list[str], vers: str, appliquer: bool = False) -> dict:
        """Les propriétés ``codes``, déclarées sur ``type_code``, sont déclarées sur son sous-modèle ``vers`` (tout ou
        rien). Renvoie le bilan ; ``appliquer`` : l'écrire. Une ligne d'historique par modèle, et par fiche dont une
        valeur change de propriété (pour qu'elle parte au prochain envoi)."""
        def faire() -> dict:
            cx = self.cx
            tid, cible = resoudre_type(cx, type_code), resoudre_type(cx, vers)
            types = modeles._types(cx)
            if cible == tid or tid not in modeles._ascendance(types, cible):
                raise ErreurEdition(f"« {types[cible]['code']} » n'est pas un sous-modèle de « {types[tid]['code']} »")
            avant = {t: self._etat(t) for t in (tid, cible)}
            fiches: set[str] = set()
            noms = [self._descendre(types, tid, cible, c.strip(), fiches) for c in codes]
            for t, a in avant.items():
                self._historiser(t, "modification", a, self._etat(t))
            for o in sorted(fiches):
                etat = self._etat(o)
                self._historiser(o, "modification", etat, etat)
            bilan = {"modele": types[tid]["code"], "vers": types[cible]["code"], "champs": noms, "fiches": len(fiches)}
            if not appliquer:
                raise _Apercu(bilan)
            return bilan
        try:
            return self._transaction(faire)
        except _Apercu as a:
            return a.bilan

    def _descendre(self, types: dict, tid: str, cible: str, code: str, fiches: set[str]) -> str:
        cx = self.cx
        r = cx.execute("SELECT id, code, libelle, lien_id FROM champ WHERE type_id = ? AND code = ? COLLATE NOCASE "
                       "AND objet_id IS NULL", (tid, code)).fetchone()
        if not r:
            raise ErreurEdition(f"« {types[tid]['code']} » ne déclare pas lui-même la propriété « {code} »")
        ancien, code, libelle, lien = r
        if lien:
            raise ErreurEdition(f"« {libelle} » accepte aussi des fiches : elle ne peut pas descendre")
        refus = proprietes_calculees.refus_lu(cx, libelle, modeles.CHAMP + code, "sortant")
        if refus:
            raise ErreurEdition(refus)
        garde = set(modeles._descendance(types, cible))
        entre = [t for t in modeles._descendance(types, tid) if t != tid]
        for t in entre:
            if cx.execute("SELECT 1 FROM champ WHERE type_id = ? AND code = ? COLLATE NOCASE AND objet_id IS NULL",
                          (t, code)).fetchone():
                raise ErreurEdition(f"« {types[t]['code']} » déclare déjà une propriété « {code} »")
        valeurs = cx.execute("SELECT DISTINCT o.id, o.type_id, o.supprime_le FROM valeur v JOIN objet o "
                             "ON o.id = v.objet_id WHERE v.champ_id = ?", (ancien,)).fetchall()
        dehors = [x for x in valeurs if x[1] not in garde]
        if dehors:
            corbeille = sum(1 for x in dehors if x[2])
            raise ErreurEdition(
                f"« {libelle} » a une valeur sur {len(dehors)} fiche(s) hors de « {types[cible]['code']} » "
                f"(dont {corbeille} à la corbeille) : {', '.join(x[0] for x in dehors[:5])}")
        nouveau = f"champ:{types[cible]['code']}:{code}"
        colonnes = "code, libelle, nature, unite, obligatoire, multiple, options"
        cx.execute(f"INSERT INTO champ (id, type_id, {colonnes}) SELECT ?, ?, {colonnes} FROM champ WHERE id = ?",
                   (nouveau, cible, ancien))
        cx.execute("UPDATE valeur SET champ_id = ? WHERE champ_id = ?", (nouveau, ancien))
        cx.execute("DELETE FROM champ WHERE id = ?", (ancien,))
        # règle et nombre : ceux du sous-modèle s'il en a, sinon ceux dont il héritait (le plus proche)
        chaine = modeles._ascendance(types, cible)
        chaine = chaine[:chaine.index(tid) + 1]
        hors = [t for t in [tid, *entre] if t not in garde]
        for table in ("regle_propriete", "limite_propriete"):
            for t in chaine:
                if cx.execute(f"SELECT 1 FROM {table} WHERE nature = 'champ' AND code = ? AND type_id = ?",
                              (code, t)).fetchone():
                    cx.execute(f"UPDATE {table} SET type_id = ? WHERE nature = 'champ' AND code = ? AND type_id = ?",
                               (cible, code, t))
                    break
            cx.execute(f"DELETE FROM {table} WHERE nature = 'champ' AND code = ? AND type_id IN "
                       f"({','.join('?' * len(hors))})", (code, *hors))
        for t in hors:
            self._oublier_encart_ordre(t, code)
        fiches |= {x[0] for x in valeurs}
        return libelle
