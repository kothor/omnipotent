"""Propriétés propres à une fiche (Kothor, 17/12) : une fiche déclare sa propre propriété (un nom, un type) et la
remplit ; aucune autre fiche ne l'a. Rangée dans la table champ avec la fiche qui la déclare (``objet_id``) ; sa
valeur va dans la table valeur, comme celles des propriétés des modèles."""

from omnipotent import modeles
from omnipotent.edition.commun import NATURES_CHAMP, ErreurEdition, ascendance

NOUVEAU_LIEN = "nouveau:"  # « nouveau:Inspirée par » : propriété « fiches » tapée sur la fiche (Kothor, 21/12)


class EcrireProprietesFiche:
    def _ajouter_propriete_fiche(self, o: str, nom: str, nature: str) -> str:
        """Déclare sur la fiche ``o`` la propriété ``nom`` (texte, nombre, date ou booléen). Renvoie son code."""
        code = (nom or "").strip()
        if not code:
            raise ErreurEdition("donner un nom à la propriété")
        if nature not in NATURES_CHAMP:
            raise ErreurEdition(f"type inconnu : « {nature} » (au choix : {', '.join(NATURES_CHAMP)})")
        type_id = self.cx.execute("SELECT type_id FROM objet WHERE id=?", (o,)).fetchone()[0]
        chaine = ascendance(self.cx, type_id)
        marques = ",".join("?" * len(chaine))
        if self.cx.execute(f"SELECT 1 FROM champ WHERE type_id IN ({marques}) AND objet_id IS NULL "
                           "AND (code = ? COLLATE NOCASE OR libelle = ? COLLATE NOCASE)",
                           (*chaine, code, code)).fetchone():
            raise ErreurEdition(f"le modèle a déjà la propriété « {code} » : la remplir dans « Propriétés du modèle »")
        if self.cx.execute("SELECT 1 FROM champ WHERE objet_id = ? AND code = ? COLLATE NOCASE",
                           (o, code)).fetchone():
            raise ErreurEdition(f"la fiche a déjà la propriété « {code} »")
        self.cx.execute("INSERT INTO champ (id, type_id, code, libelle, nature, objet_id) VALUES (?,?,?,?,?,?)",
                        (f"champ:fiche:{o}:{code}", type_id, code, code, nature, o))
        try:  # une date que la famille n'a pas (« début », « fin » d'une Entité) reste refusée (tout est annulé)
            modeles.verifier_propriete(self.cx, o, modeles.CHAMP + code)
        except modeles.ErreurModele:
            raise ErreurEdition(f"« {code} » : la famille du modèle n'a pas cette date (choisir un autre nom)") from None
        return code

    def _lien_a_poser(self, o: str, relation: str) -> str:
        """Le type de lien d'un lien ajouté sur la fiche ``o`` : ``relation`` tel quel, ou, pour
        « nouveau:Nom » (propriété « fiches » de la fiche : un nom et des fiches, sans type de lien à choisir,
        Kothor 21/12), le type de lien de ce nom, créé s'il n'existe pas. Un type déjà là est repris (d'abord
        celui que la fiche emploie déjà, puis celui dont le code est ce nom) : jamais un lien calculé ni un lien
        qui date (rôle début, fin…)."""
        if not relation.startswith(NOUVEAU_LIEN):
            return relation
        nom = " ".join(relation[len(NOUVEAU_LIEN):].split())
        if not nom:
            raise ErreurEdition("donner un nom à la propriété")
        type_id = self.cx.execute("SELECT type_id FROM objet WHERE id=?", (o,)).fetchone()[0]
        chaine = ascendance(self.cx, type_id)
        marques = ",".join("?" * len(chaine))
        if self.cx.execute(f"SELECT 1 FROM champ WHERE type_id IN ({marques}) AND objet_id IS NULL "
                           "AND (code = ? COLLATE NOCASE OR libelle = ? COLLATE NOCASE)",
                           (*chaine, nom, nom)).fetchone() or self.cx.execute(
                f"SELECT 1 FROM regle_lien r JOIN type_relation t ON t.id = r.type_relation_id "
                f"WHERE r.type_id IN ({marques}) AND r.regle != 'interdit' AND "
                "((r.sens = 'sortant' AND t.libelle = ? COLLATE NOCASE) "
                "OR (r.sens = 'entrant' AND coalesce(t.libelle_inverse, t.libelle) = ? COLLATE NOCASE))",
                (*chaine, nom, nom)).fetchone():
            raise ErreurEdition(f"le modèle a déjà la propriété « {nom} » : la remplir dans « Propriétés du modèle »")
        if self.cx.execute("SELECT 1 FROM champ WHERE objet_id = ? AND code = ? COLLATE NOCASE", (o, nom)).fetchone():
            raise ErreurEdition(f"la fiche a déjà la propriété « {nom} »")
        r = self.cx.execute(
            "SELECT t.code FROM type_relation t WHERE t.libelle = ? COLLATE NOCASE AND t.calcul IS NULL "
            "AND t.role_temps IS NULL ORDER BY EXISTS (SELECT 1 FROM relation x WHERE x.type_relation_id = t.id "
            "AND x.source_id = ?) DESC, t.code = ? COLLATE NOCASE DESC, t.code LIMIT 1", (nom, o, nom)).fetchone()
        if r:
            return r[0]
        type_code = self.cx.execute("SELECT code FROM type WHERE objet_id = ?", (type_id,)).fetchone()[0]
        return self.creer_type_relation(self._code_de_lien(type_code, nom), nom, nom_unique=False)[len("rel:"):]

    def _retirer_propriete_fiche(self, o: str, code: str) -> None:
        """Retire de la fiche ``o`` sa propriété propre ``code``, avec sa valeur."""
        r = self.cx.execute("SELECT id FROM champ WHERE objet_id = ? AND code = ? COLLATE NOCASE",
                            (o, code.strip())).fetchone()
        if not r:
            raise ErreurEdition(f"la fiche n'a pas de propriété propre « {code} »")
        self.cx.execute("DELETE FROM valeur WHERE objet_id = ? AND champ_id = ?", (o, r[0]))
        self.cx.execute("DELETE FROM champ WHERE id = ?", (r[0],))
