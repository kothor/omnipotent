"""Écritures sur les valeurs partagées (table valeur_def) : en créer une, changer son nom général, la déclarer
sur un modèle. Une valeur est définie une fois (nom, type) et réutilisée par les modèles (table champ, reliée par
le code) ; le nom qu'elle porte dans un modèle peut différer (``renommer_champ``)."""

from omnipotent import listes, tags
from omnipotent.edition.commun import NATURES_CHAMP, ErreurEdition, ascendance

NATURES_VALEUR = (*NATURES_CHAMP, listes.NATURE)
INCHANGE = object()


class EcrireValeurs:
    """Partie de ``Edition`` : les valeurs."""

    def creer_valeur(self, code: str, nature: str = "texte", libelle: str | None = None) -> str:
        """Nouvelle valeur, déclarée sur aucun modèle (rangée dans catalogues/valeur_def.jsonl). ``nature`` :
        texte, nombre, date, booléen ou « tags » (une liste de tags, choisis ensuite par ``regler_liste``). Un
        modèle la reçoit ensuite par sa règle (``modele M --regle``)."""
        def faire() -> str:
            code_ = (code or "").strip()
            if not code_:
                raise ErreurEdition("le code de la valeur est obligatoire")
            if nature not in NATURES_VALEUR:
                raise ErreurEdition(f"type inconnu : « {nature} » (au choix : {', '.join(NATURES_VALEUR)})")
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

    def regler_liste(self, code: str, tags_: list[str] | None = None, ajouter: list[str] = (),
                     retirer: list[str] = (), au_moins=INCHANGE, au_plus=INCHANGE) -> str:
        """Les choix d'une valeur « liste de tags » : ``tags_`` remplace toute la liste (dans cet ordre), ou
        ``ajouter`` / ``retirer`` (« axe:terme » ou id du terme) ; ``au_moins`` / ``au_plus`` : combien de tags une
        fiche en choisit (None : 0 / pas de limite). Refusé si deux tags de la liste ne vont pas ensemble, ou si les
        bornes ne tiennent pas (au moins > au plus, au moins > nombre de tags)."""
        def faire() -> str:
            d = self.cx.execute("SELECT id, libelle, nature, au_moins, au_plus FROM valeur_def WHERE code = ?",
                                ((code or "").strip(),)).fetchone()
            if not d:
                raise ErreurEdition(f"valeur inconnue : « {code} » (liste : « valeur »)")
            vid, libelle, nature, moins_avant, plus_avant = d
            if nature != listes.NATURE:
                raise ErreurEdition(f"« {libelle} » est une valeur de type {nature}, pas une liste de tags")
            avant = listes.tags_de(self.cx, vid)
            choix = [self._tag(t) for t in tags_] if tags_ is not None else list(avant)
            for t in ajouter:
                t = self._tag(t)
                if t in choix:
                    raise ErreurEdition(f"« {listes._libelle(self.cx, t)} » est déjà dans la liste « {libelle} »")
                choix.append(t)
            for t in retirer:
                t = self._tag(t)
                if t not in choix:
                    raise ErreurEdition(f"« {listes._libelle(self.cx, t)} » n'est pas dans la liste « {libelle} »")
                choix.remove(t)
            if len(set(choix)) != len(choix):
                raise ErreurEdition("un tag est en double dans la liste")
            regles = tags.regles_entre(self.cx)
            for i, a in enumerate(choix):
                for b in choix[i + 1:]:
                    pourquoi = listes.incompatibilite(self.cx, a, b, regles)
                    if pourquoi:
                        raise ErreurEdition(f"pas dans la même liste : {pourquoi}")
            moins = moins_avant if au_moins is INCHANGE else (au_moins or None)
            plus = plus_avant if au_plus is INCHANGE else au_plus
            for nom, n in (("au moins", moins), ("au plus", plus)):
                if n is not None and n < 0:
                    raise ErreurEdition(f"« {nom} » ne peut pas être négatif")
            if plus == 0:
                raise ErreurEdition("« au plus » 0 : la liste ne servirait à rien (vide : pas de limite)")
            if moins and plus is not None and moins > plus:
                raise ErreurEdition(f"au moins {moins} mais au plus {plus}")
            if moins and moins > len(choix):
                raise ErreurEdition(f"au moins {moins} tag{'s' if moins > 1 else ''} par fiche, mais la liste n'en a "
                                    f"que {len(choix)}")
            if choix == avant and (moins, plus) == (moins_avant, plus_avant):
                raise ErreurEdition("rien à modifier")
            self.cx.execute("DELETE FROM valeur_tag WHERE valeur_id = ?", (vid,))
            self.cx.executemany("INSERT INTO valeur_tag (valeur_id, terme_id, rang) VALUES (?,?,?)",
                                [(vid, t, i) for i, t in enumerate(choix)])
            self.cx.execute("UPDATE valeur_def SET au_moins = ?, au_plus = ? WHERE id = ?", (moins, plus, vid))
            return vid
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



