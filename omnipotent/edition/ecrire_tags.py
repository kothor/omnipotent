"""Écritures sur les tags : tags d'un modèle (obligatoire, interdit, facultatif) et règles entre tags."""

from omnipotent import modeles, tags
from omnipotent.edition.commun import ErreurEdition

DURETE = {"facultatif": 0, "obligatoire": 1, "interdit": 1}


class EcrireTags:
    """Partie de ``Edition`` : les tags (voir omnipotent/tags.py)."""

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

    def regler_tags_modele(self, type_code: str, regles: dict[str, str | None]) -> str:
        """Tags d'un modèle : {« axe:terme »: « obligatoire » | « interdit » | « facultatif » | None (reprendre la
        règle héritée)}. La règle posée ici l'emporte sur celle d'un parent ; deux tags obligatoires qui ne vont pas
        ensemble ne sont pas refusés, mais signalés (``tags.ecarts_modele``). Une ligne d'historique sur la fiche
        du modèle."""
        def faire() -> str:
            try:
                tid = modeles._type_id(self.cx, type_code)
            except modeles.ErreurModele as e:
                raise ErreurEdition(str(e)) from None
            avant = self._etat(tid)
            for ref, regle in regles.items():
                # pas de blocage (Kothor, 16/12) : la règle d'un sous-modèle l'emporte sur celle de son parent, et
                # des tags qui ne vont pas ensemble sont signalés (page du tag, ``tags.ecarts_modele``), pas refusés
                terme, regle = self._tag(ref), self._regle_tag(regle)
                self.cx.execute("DELETE FROM tag_modele WHERE type_id=? AND terme_id=?", (tid, terme))
                if regle is not None:
                    self.cx.execute("INSERT INTO tag_modele (type_id, terme_id, regle) VALUES (?,?,?)",
                                    (tid, terme, regle))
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
        (plus de règle)}. Un modèle que cela rend incohérent est signalé, pas refusé. Rangé dans le catalogue (tag_regle)."""
        def faire() -> str:
            terme = self._tag(ref)
            change = False
            for autre_ref, regle in regles.items():
                autre, regle = self._tag(autre_ref), self._regle_tag(regle)
                if autre == terme:
                    raise ErreurEdition("un tag ne se règle pas par rapport à lui-même")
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
            return terme
        return self._transaction(faire)
