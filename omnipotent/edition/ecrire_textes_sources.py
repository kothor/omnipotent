"""Écriture : garder la copie du texte d'une source (``omnipotent/textes_sources.py``)."""

from omnipotent import fichiers, textes_sources
from omnipotent.edition.commun import ErreurEdition


class EcrireTextesSources:
    """Partie de ``Edition`` : la copie du texte des sources."""

    def garder_copie(self, source: str, chemin: str) -> str:
        """Joint à la source (une fiche, ou une adresse : la source de cette adresse, créée au besoin) la copie
        déjà rangée en ``chemin`` ; la copie d'avant est détachée (l'historique de la source la garde).
        Renvoie l'identifiant de la source."""
        if not fichiers.CHEMIN.match(chemin or ""):
            raise ErreurEdition(f"chemin de fichier invalide : {chemin}")

        def faire() -> str:
            o, _ = self._source(source)
            self._pas_supprime(o)
            avant = self._etat(o)
            self.cx.execute("DELETE FROM piece_jointe WHERE objet_id = ? AND legende = ?", (o, textes_sources.LEGENDE))
            self.cx.execute("INSERT INTO piece_jointe (objet_id, chemin, type_mime, legende) VALUES (?,?,?,?)",
                            (o, chemin, textes_sources.TEXTES[textes_sources.EXTENSION], textes_sources.LEGENDE))
            self._historiser(o, "modification", avant, self._etat(o))
            return o
        return self._transaction(faire)
