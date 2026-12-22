"""Écritures sur l'arbre des fiches (sous-éléments, Kothor 22/12) : ranger une fiche sous une autre, l'en détacher,
la déplacer, en créer une directement sous une fiche. Tout passe par les liens au rôle « parent » (voir
``hierarchie.py``) et par ``lier`` / ``delier`` : les règles des modèles (interdit, « au plus 1 »…) et l'historique
s'appliquent comme pour tout lien."""

from omnipotent.edition import hierarchie
from omnipotent.edition.commun import ErreurEdition, nom_principal, resoudre


class EcrireHierarchie:
    """Partie de ``Edition`` : l'arbre des fiches."""

    def _pas_de_boucle(self, enfant: str, mere: str) -> None:
        if mere == enfant or mere in hierarchie.descendants(self.cx, enfant):
            raise ErreurEdition(f"« {nom_principal(self.cx, mere)} » est rangée sous « {nom_principal(self.cx, enfant)} » "
                                f"(ou c'est la même fiche) : la mettre au-dessus ferait une boucle")

    def _lien_parent(self, enfant: str, mere: str) -> str:
        type_id = self.cx.execute("SELECT type_id FROM objet WHERE id = ?", (enfant,)).fetchone()[0]
        tr = hierarchie.lien_vers(self.cx, type_id, mere)
        if not tr:
            modele = self.cx.execute("SELECT code FROM type WHERE objet_id = ?", (type_id,)).fetchone()[0]
            from omnipotent.speciales import PAR_ROLE
            raise ErreurEdition(f"le modèle « {modele} » n'a pas de propriété « {PAR_ROLE[hierarchie.ROLE]['libelle']} » "
                                f"qui accepte "
                                f"« {nom_principal(self.cx, mere)} » (à régler sur la page du modèle)")
        return self.cx.execute("SELECT code FROM type_relation WHERE id = ?", (tr,)).fetchone()[0]

    def rattacher(self, enfant_ref: str, mere_ref: str) -> str:
        """Range ``enfant_ref`` sous ``mere_ref`` (en plus de ses autres parents)."""
        def faire() -> str:
            enfant, mere = resoudre(self.cx, enfant_ref), resoudre(self.cx, mere_ref)
            self._pas_de_boucle(enfant, mere)
            if mere in hierarchie.parents(self.cx, enfant):
                raise ErreurEdition(f"« {nom_principal(self.cx, enfant)} » est déjà rangée sous "
                                    f"« {nom_principal(self.cx, mere)} »")
            return self.lier(enfant, self._lien_parent(enfant, mere), mere)
        return self._transaction(faire)

    def detacher_de(self, enfant_ref: str, mere_ref: str) -> str:
        """Retire ``enfant_ref`` de sous ``mere_ref`` (tous ses liens au rôle parent vers elle) ; la fiche reste."""
        def faire() -> str:
            enfant, mere = resoudre(self.cx, enfant_ref), resoudre(self.cx, mere_ref)
            trs = [r[0] for r in self.cx.execute(
                f"SELECT DISTINCT t.code FROM relation r JOIN type_relation t ON t.id = r.type_relation_id "
                f"WHERE r.source_id = ? AND r.cible_id = ? "
                f"AND r.type_relation_id IN ({','.join('?' * len(hierarchie.types_parent(self.cx))) or 'NULL'})",
                (enfant, mere, *hierarchie.types_parent(self.cx)))]
            if not trs:
                raise ErreurEdition(f"« {nom_principal(self.cx, enfant)} » n'est pas rangée sous "
                                    f"« {nom_principal(self.cx, mere)} »")
            for tr in trs:
                self.delier(enfant, tr, mere)
            return enfant
        return self._transaction(faire)

    def deplacer_sous(self, enfant_ref: str, ancienne_ref: str | None, nouvelle_ref: str) -> str:
        """Déplace ``enfant_ref`` de sous ``ancienne_ref`` à sous ``nouvelle_ref`` (tout ou rien : un refus laisse
        la fiche où elle était). Sans ancienne : comme ``rattacher``."""
        def faire() -> str:
            enfant, nouvelle = resoudre(self.cx, enfant_ref), resoudre(self.cx, nouvelle_ref)
            ancienne = resoudre(self.cx, ancienne_ref) if ancienne_ref else None
            if ancienne == nouvelle:
                raise ErreurEdition("c'est déjà sa fiche mère")
            self._pas_de_boucle(enfant, nouvelle)
            if ancienne:
                self.detacher_de(enfant, ancienne)  # d'abord : « au plus 1 » parent compte la place libérée
            return self.rattacher(enfant, nouvelle)
        return self._transaction(faire)

    def creer_sous(self, mere_ref: str, type_code: str, nom: str, etat: str = "validée") -> str:
        """Crée une fiche ``nom`` du modèle ``type_code`` directement sous ``mere_ref`` (création et rangement
        ensemble : un refus n'écrit rien)."""
        def faire() -> str:
            mere = resoudre(self.cx, mere_ref)
            o = self.creer(type_code, nom, etat=etat)
            self.lier(o, self._lien_parent(o, mere), mere)
            return o
        return self._transaction(faire)

    def _ranger_sous(self, mere: str, d: dict) -> list[str]:
        """Les sous-éléments changés dans le mode Modifier de la fiche mère, écrits par son « Enregistrer » (dans
        sa transaction) : ``detacher`` [enfants], ``deplacer`` [{enfant, nouvelle}], ``rattacher`` [enfants],
        ``creer`` [{type, nom, mere}] (``mere`` : une fiche de son arbre, menu ⋯ ; absente : elle-même). Les retraits d'abord : « au plus 1 » parent compte la place libérée. Renvoie les
        fiches créées."""
        for enfant in d.get("detacher") or []:
            self.detacher_de(enfant, mere)
        for x in d.get("deplacer") or []:
            self.deplacer_sous(x["enfant"], mere, x["nouvelle"])
        for enfant in d.get("rattacher") or []:
            self.rattacher(enfant, mere)
        sous = hierarchie.descendants(self.cx, mere)
        res = []
        for x in d.get("creer") or []:
            m = resoudre(self.cx, x.get("mere") or mere)
            if m != mere and m not in sous:
                raise ErreurEdition(f"« {nom_principal(self.cx, m)} » n'est pas rangée sous « {nom_principal(self.cx, mere)} »")
            res.append(self.creer_sous(m, x["type"], x["nom"]))
        return res
