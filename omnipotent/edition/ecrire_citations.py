"""Écritures sur les citations : en ajouter une (sur la fiche, un passage de sa note ou une de ses propriétés), la
changer, la retirer, retenir la valeur qu'elle donne.

Une citation dit où chercher dans une source (``localisation`` : page, section, case, ligne, adresse précise), le
passage cité (``extrait``), sa traduction, un commentaire et son sens (``role`` : confirme, contredit, nuance) ;
quand elle contredit une propriété, ``valeur`` dit ce que la source donne à la place. La source elle-même (une page
web, un jeu de données…) est une fiche à part, partagée par toutes ses citations.

Repère dans le texte : « [^R] » juste après le passage cité dans la note (R = rang de la citation sur la fiche).
Sources en désaccord (Kothor, 21/12) : la fiche garde une valeur, d'office celle de la source la plus fiable
(propriété « Fiabilité » du modèle Source) ; ``retenir_citation`` la change à la main."""

from omnipotent.edition import citations as cit
from omnipotent.edition import recoupement
from omnipotent.edition.citations import propriete_visee
from omnipotent.edition.commun import ErreurEdition, resoudre

ROLES = ("confirme", "contredit", "nuance")


class EcrireCitations:
    """Partie de ``Edition`` : les citations."""

    CHAMPS_CITATION = ("localisation", "extrait", "traduction", "commentaire", "valeur")

    def _cible_citation(self, o: str, sur: str | None) -> tuple[str, str, str]:
        """(table, id, fiche dont le fichier garde la citation) : la fiche, ou la propriété « sur »."""
        if not sur:
            return "objet", o, o
        p = propriete_visee(self.cx, o, sur)
        return p["table"], p["id"], p.get("porteur", o)

    def _note(self, o: str) -> str:
        r = self.cx.execute("SELECT markdown FROM note WHERE objet_id = ?", (o,)).fetchone()
        return r[0] if r and r[0] else ""

    def _ecrire_note(self, o: str, texte: str) -> None:
        self.cx.execute("INSERT OR REPLACE INTO note (objet_id, markdown) VALUES (?,?)", (o, texte))
        self._rafraichir_recherche(o)

    def citer(self, ref: str, sources: list[str], extrait: str | None = None, sur: str | None = None,
              localisation: str | None = None, traduction: str | None = None, commentaire: str | None = None,
              role: str | None = None, passage: str | None = None, valeur: str | None = None) -> int:
        """Ajoute à la fiche (avec ``passage`` : à ce passage de sa note, qui reçoit un repère ; avec ``sur`` : à
        une de ses propriétés, « Naissance », « Membre de=Armée… ») une citation de chaque source (adresse ou
        fiche Source). ``valeur`` : ce que la source donne pour la propriété quand elle dit autre chose (sens
        « contredit » d'office) ; si sa source est plus fiable que celles de la valeur actuelle, elle devient la
        valeur retenue. Une citation identique déjà là n'est pas recopiée. Renvoie le nombre ajouté."""
        if not sources:
            raise ErreurEdition("donner la source (--source ADRESSE ou nom de la fiche Source)")
        if role and role not in ROLES:
            raise ErreurEdition(f"sens inconnu : « {role} » (au choix : {', '.join(ROLES)})")
        if passage and sur:
            raise ErreurEdition("une citation appuie soit un passage du texte, soit une propriété, pas les deux")
        if _net(valeur) and not sur:
            raise ErreurEdition("--valeur va avec --sur : la propriété dont la source donne une autre valeur")
        if _net(passage) and len(sources) > 1:
            raise ErreurEdition("un passage du texte : une seule source à la fois")

        def faire() -> int:
            o = resoudre(self.cx, ref)
            self._pas_supprime(o)
            table, ident, porteur = self._cible_citation(o, sur)
            autre = _net(valeur)
            if autre and table != "valeur":
                raise ErreurEdition(f"« {sur} » est un lien : une autre valeur se donne seulement pour une date, "
                                    "un texte ou un nombre")
            if autre and autre.casefold() == propriete_visee(self.cx, o, sur)["valeur"].strip().casefold():
                autre = None  # la source dit la même chose : elle confirme
            note = self._note(o)
            debut = -1
            if _net(passage):
                debut = note.find(passage.strip())
                if debut < 0:
                    raise ErreurEdition(f"passage introuvable dans le texte de la fiche : « {passage.strip()} »")
                if note.find(passage.strip(), debut + 1) >= 0:
                    raise ErreurEdition("ce passage revient plusieurs fois dans le texte : en donner un plus long")
            avant = self._etat(porteur)
            n = self._citer(table, ident, list(sources), _net(extrait), localisation=_net(localisation),
                            traduction=_net(traduction), commentaire=_net(commentaire),
                            role=role or ("contredit" if autre else None), valeur=autre,
                            toujours=debut >= 0)
            if n and debut >= 0:
                rang = self.cx.execute("SELECT max(rang) FROM citation WHERE cible_table = 'objet' AND cible_id = ?",
                                       (o,)).fetchone()[0]
                fin = debut + len(passage.strip())
                self._ecrire_note(o, note[:fin] + cit.repere(rang) + note[fin:])
            if n and autre:
                self._retenir_la_mieux_appuyee(o, ident)
            if n:
                self._historiser(porteur, "modification", avant, self._etat(porteur))
            return n
        return self._transaction(faire)

    def modifier_citation(self, ref: str, rang: int, ajout_commentaire: str | None = None, sur: str | None = None,
                          retirer: bool = False, role: str | None = None, retenir: bool = False, **champs) -> str:
        """Change une citation d'une fiche (celle qui porte le numéro ``rang`` dans ``lire`` ; avec ``sur`` : parmi
        celles de cette propriété) : localisation, extrait, traduction, commentaire, valeur (``None`` : inchangé,
        ``""`` : vidé), ``role`` ; ``ajout_commentaire`` complète le commentaire ; ``retirer`` l'enlève (et son
        repère dans le texte) ; ``retenir`` : la valeur qu'elle donne devient celle de la fiche. La source citée ne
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
            if retenir:
                if table != "valeur" or not ligne["valeur"]:
                    raise ErreurEdition("cette citation ne donne pas d'autre valeur à retenir")
                self._retenir(o, ident, ligne["id"])
                self._historiser(porteur, "modification", avant, self._etat(porteur))
                return o
            if retirer:
                self.cx.execute("DELETE FROM citation WHERE id=?", (ligne["id"],))
                if table == "objet" and cit.repere(rang) in self._note(o):
                    self._ecrire_note(o, self._note(o).replace(cit.repere(rang), ""))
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

    # -- valeur retenue ------------------------------------------------------------------------------

    def _retenir_la_mieux_appuyee(self, o: str, valeur_id: str) -> None:
        """Après une citation qui donne une autre valeur : la valeur retenue d'office est celle qu'appuient le plus de
        camps (sources qui ne remontent à aucune fiche commune, voir ``recoupement``) ; à égalité, celle de la source
        la plus fiable ; sinon la valeur actuelle reste. Une valeur actuelle sans source compte pour un camp (quelqu'un
        l'a écrite) : une seule source contraire ne la remplace pas d'office."""
        lignes = self.cx.execute("SELECT id, source_id, valeur, role FROM citation WHERE cible_table = 'valeur' "
                                 "AND cible_id = ?", (valeur_id,)).fetchall()
        a = recoupement.appuis([(s, v, r) for _, s, v, r in lignes])
        cache: dict = {}

        def force(sources: list[str], defaut: int = 0) -> tuple:
            rangs = [r for r in (cit.fiabilite(self.cx, s)[0] for s in sources) if r is not None]
            n = recoupement.nombre_de_camps(self.cx, sources, cache) or defaut
            return n, -min(rangs) if rangs else float("-inf")

        actuelle = force(a[None], defaut=1)
        meilleure = max(((force(sources), cle) for cle, sources in a.items() if cle is not None), default=None,
                        key=lambda x: x[0])
        if meilleure and meilleure[0] > actuelle:
            ident = next(i for i, _, v, _ in lignes if v and v.strip().casefold() == meilleure[1])
            self._retenir(o, valeur_id, ident)

    def _retenir(self, o: str, valeur_id: str, citation_id: int) -> None:
        """La valeur que donne la citation ``citation_id`` devient celle de la fiche ; les citations suivent : celles
        qui appuyaient l'ancienne valeur la donnent désormais comme autre valeur (« contredit »), celles qui
        donnaient la nouvelle la confirment."""
        v = self.cx.execute("SELECT v.*, c.code FROM valeur v JOIN champ c ON c.id = v.champ_id WHERE v.id = ?",
                            (int(valeur_id),)).fetchone()
        ancienne = next(p["valeur"] for p in cit.proprietes_citables(self.cx, o)
                        if p["table"] == "valeur" and p["id"] == str(valeur_id))
        cites = [dict(r) for r in self.cx.execute("SELECT * FROM citation WHERE cible_table = 'valeur' AND "
                                                  "cible_id = ? ORDER BY id", (str(valeur_id),))]
        nouvelle = next(c["valeur"] for c in cites if c["id"] == citation_id)
        self._poser_valeur(o, v["code"], nouvelle, False)  # l'ancienne ligne part avec ses citations
        nid = self.cx.execute("SELECT max(id) FROM valeur WHERE objet_id = ? AND champ_id = ?",
                              (o, v["champ_id"])).fetchone()[0]
        for c in cites:
            c.pop("id")
            if not c["valeur"]:
                c["valeur"], c["role"] = ancienne, "contredit"
            elif c["valeur"].strip().casefold() == nouvelle.strip().casefold():
                c["valeur"], c["role"] = None, "confirme"
            c["cible_id"] = str(nid)
            cols = list(c)
            self.cx.execute(f"INSERT INTO citation ({', '.join(cols)}) VALUES ({', '.join('?' * len(cols))})",
                            [c[k] for k in cols])


def _net(texte: str | None) -> str | None:
    return (texte or "").strip() or None
