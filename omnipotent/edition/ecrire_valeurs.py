"""Écritures sur les valeurs partagées (table valeur_def) : en créer une, changer son nom général, la déclarer
sur un modèle. Une valeur est définie une fois (nom, type) et réutilisée par les modèles (table champ, reliée par
le code) ; le nom qu'elle porte dans un modèle peut différer (``renommer_champ``)."""

from omnipotent.edition.commun import NATURES_CHAMP, ErreurEdition, ascendance


class EcrireValeurs:
    """Partie de ``Edition`` : les valeurs."""

    def creer_valeur(self, code: str, nature: str = "texte", libelle: str | None = None) -> str:
        """Nouvelle valeur, déclarée sur aucun modèle (rangée dans catalogues/valeur_def.jsonl). ``nature`` :
        texte, nombre, date ou booléen. Un modèle la reçoit ensuite par sa règle (``modele M --regle``)."""
        def faire() -> str:
            code_ = (code or "").strip()
            if not code_:
                raise ErreurEdition("le code de la valeur est obligatoire")
            if nature not in NATURES_CHAMP:
                raise ErreurEdition(f"type inconnu : « {nature} » (au choix : {', '.join(NATURES_CHAMP)})")
            if self.cx.execute("SELECT 1 FROM valeur_def WHERE code = ?", (code_,)).fetchone():
                raise ErreurEdition(f"la valeur « {code_} » existe déjà (voir « valeur {code_} »)")
            vid = "vd:" + code_
            self.cx.execute("INSERT INTO valeur_def (id, code, libelle, nature) VALUES (?,?,?,?)",
                            (vid, code_, (libelle or code_).strip() or code_, nature))
            return vid
        return self._transaction(faire)

    def renommer_valeur(self, code: str, libelle: str) -> str:
        """Change le nom général d'une valeur (celui des modèles qui ne lui en donnent pas un à eux). Le code,
        les valeurs des fiches et les noms propres à chaque modèle ne changent pas."""
        def faire() -> str:
            libelle_ = (libelle or "").strip()
            if not libelle_:
                raise ErreurEdition("le nouveau nom de la valeur est vide")
            r = self.cx.execute("SELECT id, libelle FROM valeur_def WHERE code = ?", (code.strip(),)).fetchone()
            if not r:
                raise ErreurEdition(f"valeur inconnue : « {code} » (liste : « valeur »)")
            if r[1] == libelle_:
                raise ErreurEdition(f"la valeur « {code} » s'appelle déjà « {libelle_} »")
            self.cx.execute("UPDATE valeur_def SET libelle = ? WHERE id = ?", (libelle_, r[0]))
            return r[0]
        return self._transaction(faire)

    def _declarer_valeur(self, tid: str, code: str) -> str | None:
        """Déclare la valeur ``code`` sur le modèle ``tid`` (et donc ses sous-modèles) s'il ne l'a pas déjà, lui
        ou un parent : sous son nom général et son type. Renvoie l'id du champ créé (None : déjà déclarée)."""
        chaine = ascendance(self.cx, tid)
        if self.cx.execute(f"SELECT 1 FROM champ WHERE code = ? COLLATE NOCASE AND type_id IN "
                           f"({','.join('?' * len(chaine))})", (code, *chaine)).fetchone():
            return None
        d = self.cx.execute("SELECT code, libelle, nature, unite FROM valeur_def WHERE code = ?", (code,)).fetchone()
        if not d:
            raise ErreurEdition(f"valeur inconnue : « {code} »")
        type_code = self.cx.execute("SELECT code FROM type WHERE objet_id=?", (tid,)).fetchone()[0]
        cid = f"champ:{type_code}:{d[0]}"
        self.cx.execute("INSERT INTO champ (id, type_id, code, libelle, nature, unite) VALUES (?,?,?,?,?,?)",
                        (cid, tid, d[0], d[1], d[2], d[3]))
        return cid

    def _valeur_existante(self, code: str, nature: str) -> None:
        """Refuse de déclarer un champ ``code`` d'un autre type que la valeur partagée du même code."""
        r = self.cx.execute("SELECT libelle, nature FROM valeur_def WHERE code = ?", (code,)).fetchone()
        if r and r[1] != nature:
            raise ErreurEdition(f"la valeur « {r[0]} » existe déjà, de type {r[1]} (pas {nature}) : la réutiliser "
                                f"telle quelle, ou choisir un autre nom")



