"""Écritures sur la liste des certitudes d'un sujet."""

from omnipotent import sujets
from omnipotent.edition.certitudes import lister_certitudes, sujets_par_certitude, trouver_certitude
from omnipotent.edition.commun import ErreurEdition


class EcrireCertitudes:
    """Partie de ``Edition`` : les certitudes."""

    def _certitude(self, nom: str) -> str:
        exact = trouver_certitude(self.cx, nom)
        if not exact:
            liste = ", ".join(c["nom"] for c in lister_certitudes(self.cx)) or "aucune"
            raise ErreurEdition(f"certitude inconnue : « {nom.strip()} » (au choix : {liste} ; en créer une : --creer)")
        return exact

    def _placer_certitude(self, nom: str, place: int | None) -> None:
        """Range la certitude à cette place (1 = la plus sûre ; None : la dernière)."""
        autres = [c["nom"] for c in lister_certitudes(self.cx) if c["nom"] != nom]
        i = len(autres) if place is None else max(0, min(place - 1, len(autres)))
        for n, x in enumerate([*autres[:i], nom, *autres[i:]], 1):
            self.cx.execute("UPDATE certitude SET ordre = ? WHERE nom = ?", (n, x))

    def creer_certitude(self, nom: str, definition: str | None = None, place: int | None = None) -> str:
        def faire() -> str:
            propre = nom.strip()
            if not propre or "\n" in propre:
                raise ErreurEdition("le nom d'une certitude tient sur une ligne, non vide")
            if deja := trouver_certitude(self.cx, propre):
                raise ErreurEdition(f"la certitude « {deja} » existe déjà")
            self.cx.execute("INSERT INTO certitude (nom, ordre, definition) VALUES (?, 0, ?)",
                            (propre, (definition or "").strip() or None))
            self._placer_certitude(propre, place)
            return propre
        return self._transaction(faire)

    def modifier_certitude(self, nom: str, nouveau: str | None = None, definition: str | None = None,
                           place: int | None = None) -> tuple[str, int]:
        """Change le nom, la définition ou la place. Un nouveau nom est aussi écrit dans les sujets qui la portent.
        Renvoie (nom, nombre de fiches réécrites)."""
        def faire() -> tuple[str, int]:
            exact, fiches = self._certitude(nom), 0
            if definition is not None:
                self.cx.execute("UPDATE certitude SET definition = ? WHERE nom = ?", (definition.strip() or None, exact))
            if place is not None:
                self._placer_certitude(exact, place)
            if nouveau is not None and nouveau.strip() != exact:
                propre = nouveau.strip()
                if not propre or "\n" in propre:
                    raise ErreurEdition("le nom d'une certitude tient sur une ligne, non vide")
                if (deja := trouver_certitude(self.cx, propre)) and deja != exact:
                    raise ErreurEdition(f"la certitude « {deja} » existe déjà")
                for o in dict.fromkeys(sujets_par_certitude(self.cx).get(exact, [])):
                    avant = self._etat(o)
                    d = sujets.decouper(self._note(o))
                    for s in d["sujets"]:
                        if s["certitude"] == exact:
                            s["certitude"] = propre
                    self._ecrire_note(o, sujets.assembler(**d))
                    self._historiser(o, "modification", avant, self._etat(o))
                    fiches += 1
                self.cx.execute("UPDATE certitude SET nom = ? WHERE nom = ?", (propre, exact))
                exact = propre
            return exact, fiches
        return self._transaction(faire)

    def supprimer_certitude(self, nom: str) -> str:
        def faire() -> str:
            exact = self._certitude(nom)
            if n := len(sujets_par_certitude(self.cx).get(exact, [])):
                raise ErreurEdition(f"« {exact} » sert encore à {n} sujet(s) : les changer d'abord")
            self.cx.execute("DELETE FROM certitude WHERE nom = ?", (exact,))
            return exact
        return self._transaction(faire)
