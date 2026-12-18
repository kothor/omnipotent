"""Écritures sur les tags : en créer un, tags d'un modèle (obligatoire, interdit, facultatif) et règles entre tags."""

import unicodedata

from omnipotent import modeles, tags
from omnipotent.edition.commun import ErreurEdition

DURETE = {"facultatif": 0, "obligatoire": 1, "interdit": 1}


class EcrireTags:
    """Partie de ``Edition`` : les tags (voir omnipotent/tags.py)."""

    def creer_tag(self, nom: str, sous: str | None = None, definition: str | None = None) -> str:
        """Nouveau tag (bouton « + Nouveau tag ») : ``sous`` est l'id d'un tag parent (« terme:… ») ou d'un axe
        (« axe:… ») ; sans ``sous``, un tag racine (un axe, sous lequel on range ensuite des tags). Renvoie son id."""
        def faire() -> str:
            libelle = " ".join((nom or "").split())
            if not libelle:
                raise ErreurEdition("le nom du tag est obligatoire")
            if not sous:
                if self.cx.execute("SELECT 1 FROM axe WHERE libelle = ? COLLATE NOCASE", (libelle,)).fetchone():
                    raise ErreurEdition(f"le tag racine « {libelle} » existe déjà")
                self._verifier_nom_de_tag(libelle)
                base = unicodedata.normalize("NFKD", libelle.casefold()).encode("ascii", "ignore").decode()
                code = "-".join("".join(c if c.isalnum() else " " for c in base).split()) or "tag"
                code_, n = code, 2
                while self.cx.execute("SELECT 1 FROM axe WHERE code = ? COLLATE NOCASE", (code_,)).fetchone():
                    code_, n = f"{code}-{n}", n + 1
                if code_.casefold() == tags.AXE_UNIVERS:
                    raise ErreurEdition("les univers ne sont pas des tags")
                self.cx.execute("INSERT INTO axe (id, code, libelle) VALUES (?,?,?)", (f"axe:{code_}", code_, libelle))
                return f"axe:{code_}"
            a = self.cx.execute("SELECT code FROM axe WHERE id = ?", (sous,)).fetchone()
            if sous == f"axe:{tags.AXE_MODELE}" or (not a and tags.modele_du_tag(self.cx, sous)):
                raise ErreurEdition("l'axe Modèle ne reçoit que les tags des modèles (créés avec eux)")
            if a:
                return self.creer_terme(a[0], libelle, None, definition)
            t = self.cx.execute("SELECT a.code, t.libelle FROM terme t JOIN axe a ON a.id = t.axe_id WHERE t.id = ?",
                                (sous,)).fetchone()
            if not t:
                raise ErreurEdition(f"tag parent inconnu : « {sous} »")
            return self.creer_terme(t[0], libelle, t[1], definition)
        return self._transaction(faire)

    def creer_tags_de_modeles(self) -> list[str]:
        """Donne son tag à chaque modèle qui n'en a pas (Kothor, 16/12) : même nom, dans l'axe « Modèle »
        (tags.AXE_MODELE), donné d'office au modèle et à ses héritiers, réservé à eux. Renvoie les tags créés."""
        def faire() -> list[str]:
            return [self._tag_du_modele(t) for (t,) in self.cx.execute(
                "SELECT objet_id FROM type WHERE objet_id NOT IN (SELECT modele_id FROM terme "
                "WHERE modele_id IS NOT NULL) ORDER BY code").fetchall()]
        return self._transaction(faire)

    def _tag_du_modele(self, tid: str) -> str:
        axe = f"axe:{tags.AXE_MODELE}"
        if not self.cx.execute("SELECT 1 FROM axe WHERE id = ?", (axe,)).fetchone():
            self.cx.execute("INSERT INTO axe (id, code, libelle) VALUES (?,?,?)", (axe, tags.AXE_MODELE, "Modèle"))
        code = self.cx.execute("SELECT code FROM type WHERE objet_id = ?", (tid,)).fetchone()[0]
        terme = f"terme:{tags.AXE_MODELE}:{code}"
        if self.cx.execute("SELECT 1 FROM terme WHERE id = ?", (terme,)).fetchone():
            raise ErreurEdition(f"le tag « {code} » de l'axe Modèle existe déjà")
        self.cx.execute("INSERT INTO terme (id, axe_id, libelle, modele_id) VALUES (?,?,?,?)", (terme, axe, code, tid))
        return terme

    def _refuser_tag_de_modele(self, terme: str, quoi: str) -> None:
        m = tags.modele_du_tag(self.cx, terme)
        if m:
            raise ErreurEdition(f"« {tags.nom_court(self.cx, terme)} » est le tag du modèle « {m} » : il est donné "
                                f"d'office à ce modèle, à ses héritiers et à leurs fiches, et réservé à eux ({quoi})")

    def _tag(self, ref: str) -> str:
        """« axe:terme » ou l'id d'un terme (« terme:axe:libellé », celui des pages Tag) → id du terme."""
        r = self.cx.execute("SELECT t.id FROM terme t JOIN axe a ON a.id = t.axe_id WHERE t.id = ? AND a.code != ? "
                            "COLLATE NOCASE", (ref, tags.AXE_UNIVERS)).fetchone()
        if r:
            return r[0]
        try:
            return tags.tag_id(self.cx, ref)
        except tags.ErreurTag as e:
            raise ErreurEdition(str(e)) from None

    @staticmethod
    def _regle_tag(regle: str | None) -> str | None:
        if regle is None or regle.strip().casefold() in ("herite", "hérité", "héritée", "aucune", ""):
            return None
        regle = regle.strip().casefold()
        if regle not in tags.REGLES:
            raise ErreurEdition(f"règle inconnue : « {regle} » (obligatoire, facultatif, interdit ; herite : retirer)")
        return regle

    def _verifier_modeles(self, quoi: str) -> None:
        ecarts = tags.modeles_en_ecart(self.cx)
        if ecarts:
            types = modeles._types(self.cx)
            detail = " ; ".join(f"{types[t]['code']} : {', '.join(e)}" for t, e in sorted(
                ecarts.items(), key=lambda x: types[x[0]]["code"])[:5])
            raise ErreurEdition(f"pas possible, {quoi} rendrait des modèles incohérents ({len(ecarts)}) : {detail}")

    def regler_tags_modele(self, type_code: str, regles: dict[str, str | None]) -> str:
        """Tags d'un modèle : {« axe:terme »: « obligatoire » | None (retirer)}. Un tag sur un modèle est seulement
        obligatoire (Kothor, 16/12) : ni interdit ni facultatif. Un sous-modèle peut seulement durcir ce que son parent pose ; deux tags obligatoires qui
        ne vont pas ensemble sont refusés (pour le modèle et ses sous-modèles). Une ligne d'historique sur la
        fiche du modèle."""
        def faire() -> str:
            try:
                tid = modeles._type_id(self.cx, type_code)
            except modeles.ErreurModele as e:
                raise ErreurEdition(str(e)) from None
            parent = modeles._types(self.cx)[tid]["parent"]
            herites = tags.du_modele(self.cx, parent) if parent else {}
            avant = self._etat(tid)
            for ref, regle in regles.items():
                terme, regle = self._tag(ref), self._regle_tag(regle)
                self._refuser_tag_de_modele(terme, "on ne le pose ni ne le retire à la main")
                if regle not in (None, "obligatoire"):
                    raise ErreurEdition(f"un tag sur un modèle est seulement obligatoire (« {regle} » refusé) ; "
                                        f"« herite » le retire")
                du_parent, ou = herites.get(terme, ("facultatif", None))
                if regle is not None and DURETE[du_parent] and regle != du_parent:
                    code = modeles._types(self.cx)[ou]["code"] if ou else "un autre tag"
                    raise ErreurEdition(f"« {tags.nom(self.cx, terme)} » est {du_parent} dans « {code} » : un "
                                        f"sous-modèle peut seulement durcir une règle héritée")
                self.cx.execute("DELETE FROM tag_modele WHERE type_id=? AND terme_id=?", (tid, terme))
                if regle is not None:
                    self.cx.execute("INSERT INTO tag_modele (type_id, terme_id, regle) VALUES (?,?,?)",
                                    (tid, terme, regle))
            self._verifier_modeles("ce changement")
            apres = self._etat(tid)
            if apres == avant:
                raise ErreurEdition("rien à modifier")
            self._historiser(tid, "modification", avant, apres)
            return tid
        return self._transaction(faire)

    def _retirer_tags_en_conflit(self, tid: str) -> None:
        """Sur ``tid`` et ses sous-modèles : retire un tag posé que le parent rend impossible (il y est obligatoire
        ou interdit autrement) ; le sous-modèle reprend la règle du parent."""
        types = modeles._types(self.cx)
        for t in modeles._descendance(types, tid):
            parent = types[t]["parent"]
            if not parent:
                continue
            herites = tags.du_modele(self.cx, parent)
            for terme, regle in self.cx.execute("SELECT terme_id, regle FROM tag_modele WHERE type_id=?",
                                                (t,)).fetchall():
                du_parent = herites.get(terme, ("facultatif", None))[0]
                if DURETE[du_parent] and regle != du_parent:
                    self.cx.execute("DELETE FROM tag_modele WHERE type_id=? AND terme_id=?", (t, terme))

    def enregistrer_tag(self, ref: str, autres: dict[str, str | None] | None = None,
                        modeles_: dict[str, str | None] | None = None) -> str:
        """Tout ce qu'un « Enregistrer » de la page d'un tag envoie, d'un bloc (tout ou rien) : ses règles avec
        d'autres tags (``regler_tag``) et ce tag dans des modèles ({code du modèle: règle | None},
        ``regler_tags_modele``)."""
        def faire() -> str:
            terme = self._tag(ref)
            if not autres and not modeles_:
                raise ErreurEdition("rien à enregistrer")
            if autres:
                # une ligne « interdit » (vaut dans les deux sens) glissée dans un autre bloc : l'interdit part des
                # deux côtés avant de poser la nouvelle règle (sinon il resterait posé sur l'autre tag)
                for autre_ref, regle in autres.items():
                    autre = self._tag(autre_ref)
                    if regle not in (None, "interdit") and self.cx.execute(
                            "SELECT 1 FROM tag_regle WHERE terme_id=? AND autre_id=? AND regle='interdit'",
                            (autre, terme)).fetchone():
                        self.regler_tag(terme, {autre: None})
                self.regler_tag(terme, autres)
            for code, regle in (modeles_ or {}).items():
                self.regler_tags_modele(code, {terme: regle})
            return terme
        return self._transaction(faire)

    def regler_tag(self, ref: str, regles: dict[str, str | None]) -> str:
        """Avec quels tags ce tag va dans un modèle : {« axe:terme »: « obligatoire » (le modèle qui a ce tag reçoit
        aussi l'autre) | « interdit » (ils ne vont pas ensemble ; posé dans les deux sens) | « facultatif » | None
        (plus de règle)}. Refusé si un modèle devenait incohérent. Rangé dans le catalogue (tag_regle)."""
        def faire() -> str:
            terme = self._tag(ref)
            change = False
            for autre_ref, regle in regles.items():
                autre, regle = self._tag(autre_ref), self._regle_tag(regle)
                if autre == terme:
                    raise ErreurEdition("un tag ne se règle pas par rapport à lui-même")
                if regle == "obligatoire":
                    self._refuser_tag_de_modele(autre, "aucun autre tag ne l'entraîne")
                paires = [(terme, autre), (autre, terme)] if regle == "interdit" else [(terme, autre)]
                for a, b in paires:
                    avant = self.cx.execute("SELECT regle FROM tag_regle WHERE terme_id=? AND autre_id=?",
                                            (a, b)).fetchone()
                    if (avant[0] if avant else None) == regle:
                        continue
                    change = True
                    self.cx.execute("DELETE FROM tag_regle WHERE terme_id=? AND autre_id=?", (a, b))
                    if regle is not None:
                        self.cx.execute("INSERT INTO tag_regle (terme_id, autre_id, regle) VALUES (?,?,?)",
                                        (a, b, regle))
                if regle is None:  # retirer un « interdit » le retire dans les deux sens
                    r = self.cx.execute("SELECT regle FROM tag_regle WHERE terme_id=? AND autre_id=?",
                                        (autre, terme)).fetchone()
                    if r and r[0] == "interdit":
                        self.cx.execute("DELETE FROM tag_regle WHERE terme_id=? AND autre_id=?", (autre, terme))
                        change = True
            if not change:
                raise ErreurEdition("rien à modifier")
            regles_ = tags.regles_entre(self.cx)
            for a, d in regles_.items():
                for b, r in d.items():
                    if r == "obligatoire" and regles_.get(b, {}).get(a) == "interdit" or \
                            r == "obligatoire" and d.get(b) == "interdit":
                        raise ErreurEdition(f"« {tags.nom(self.cx, a)} » ne peut pas à la fois exiger et exclure "
                                            f"« {tags.nom(self.cx, b)} »")
            self._verifier_modeles("cette règle")
            return terme
        return self._transaction(faire)
