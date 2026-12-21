"""Écritures sur les citations : en ajouter une (sur la fiche ou sur une de ses propriétés), la changer, la retirer.

Une citation dit où chercher dans une source (``localisation`` : page, section, case, ligne, adresse précise), le
passage cité (``extrait``), sa traduction, un commentaire et son sens (``role`` : confirme, contredit, nuance).
La source elle-même (une page web, un jeu de données…) est une fiche à part, partagée par toutes ses citations."""

from omnipotent.edition.citations import propriete_visee
from omnipotent.edition.commun import ErreurEdition, resoudre

ROLES = ("confirme", "contredit", "nuance")


class EcrireCitations:
    """Partie de ``Edition`` : les citations."""

    CHAMPS_CITATION = ("localisation", "extrait", "traduction", "commentaire")

    def _cible_citation(self, o: str, sur: str | None) -> tuple[str, str, str]:
        """(table, id, fiche dont le fichier garde la citation) : la fiche, ou la propriété « sur »."""
        if not sur:
            return "objet", o, o
        p = propriete_visee(self.cx, o, sur)
        return p["table"], p["id"], p.get("porteur", o)

    def citer(self, ref: str, sources: list[str], extrait: str | None = None, sur: str | None = None,
              localisation: str | None = None, traduction: str | None = None, commentaire: str | None = None,
              role: str | None = None) -> int:
        """Ajoute à la fiche (ou, avec ``sur``, à une de ses propriétés : « Naissance », « Membre de=Armée… ») une
        citation de chaque source (adresse ou fiche Source). Une citation identique déjà là n'est pas recopiée.
        Renvoie le nombre de citations ajoutées."""
        if not sources:
            raise ErreurEdition("donner la source (--source ADRESSE ou nom de la fiche Source)")
        if role and role not in ROLES:
            raise ErreurEdition(f"sens inconnu : « {role} » (au choix : {', '.join(ROLES)})")

        def faire() -> int:
            o = resoudre(self.cx, ref)
            self._pas_supprime(o)
            table, ident, porteur = self._cible_citation(o, sur)
            avant = self._etat(porteur)
            n = self._citer(table, ident, list(sources), _net(extrait), localisation=_net(localisation),
                            traduction=_net(traduction), commentaire=_net(commentaire), role=role)
            if n:
                self._historiser(porteur, "modification", avant, self._etat(porteur))
            return n
        return self._transaction(faire)

    def modifier_citation(self, ref: str, rang: int, ajout_commentaire: str | None = None, sur: str | None = None,
                          retirer: bool = False, role: str | None = None, **champs) -> str:
        """Change une citation d'une fiche (celle qui porte le numéro ``rang`` dans ``lire`` ; avec ``sur`` : parmi
        celles de cette propriété) : localisation, extrait, traduction, commentaire (``None`` : inchangé, ``""`` :
        vidé), ``role`` ; ``ajout_commentaire`` complète le commentaire ; ``retirer`` l'enlève. La source citée ne
        change pas. Historique : la citation avant et après."""
        inconnus = set(champs) - set(self.CHAMPS_CITATION)
        if inconnus:
            raise ErreurEdition(f"champ de citation inconnu : {', '.join(sorted(inconnus))}")
        if role and role not in ROLES:
            raise ErreurEdition(f"sens inconnu : « {role} » (au choix : {', '.join(ROLES)})")

        def faire() -> str:
            o = resoudre(self.cx, ref)
            self._pas_supprime(o)
            table, ident, porteur = self._cible_citation(o, sur)
            lignes = self.cx.execute("SELECT * FROM citation WHERE cible_table=? AND cible_id=? AND rang=?",
                                     (table, ident, rang)).fetchall()
            if len(lignes) != 1:
                raise ErreurEdition(f"pas de citation n° {rang} " + (f"sur « {sur} »" if sur else "sur cette fiche")
                                    if not lignes else f"plusieurs citations portent le n° {rang}")
            ligne = dict(lignes[0])
            avant = self._etat(porteur)
            avant["citation"] = {k: ligne[k] for k in ("rang", "role", *self.CHAMPS_CITATION)}
            if retirer:
                self.cx.execute("DELETE FROM citation WHERE id=?", (ligne["id"],))
                self._historiser(porteur, "modification", avant, {**self._etat(porteur), "citation": None})
                return o
            nouveau = {k: (v.strip() or None) for k, v in champs.items() if v is not None}
            if role:
                nouveau["role"] = role
            if ajout_commentaire and ajout_commentaire.strip():
                base = nouveau.get("commentaire", ligne["commentaire"]) or ""
                nouveau["commentaire"] = (base.rstrip() + " " + ajout_commentaire.strip()).strip()
            nouveau = {k: v for k, v in nouveau.items() if v != ligne[k]}
            if not nouveau:
                raise ErreurEdition("rien à modifier")
            self.cx.execute(f"UPDATE citation SET {', '.join(k + '=?' for k in nouveau)} WHERE id=?",
                            (*nouveau.values(), ligne["id"]))
            apres = self._etat(porteur)
            apres["citation"] = {**avant["citation"], **nouveau}
            self._historiser(porteur, "modification", avant, apres)
            return o
        return self._transaction(faire)


def _net(texte: str | None) -> str | None:
    return (texte or "").strip() or None
