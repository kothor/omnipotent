"""Écritures sur les propriétés partagées (table propriete) : en créer une, la déclarer sur un modèle, donner à un
modèle sa propre propriété à la place d'une propriété partagée (``separer_propriete``). Une propriété est
définie une fois (nom, type) et réutilisée par les modèles (table champ, reliée par le code) ; le nom qu'elle
porte dans un modèle peut différer (``renommer_champ``)."""

import json

from omnipotent.edition.commun import NATURES_CHAMP, ErreurEdition, ascendance, resoudre_type


class EcrireProprietes:
    """Partie de ``Edition`` : les propriétés."""

    def creer_propriete(self, code: str, nature: str = "texte", libelle: str | None = None) -> str:
        """Nouvelle propriété, déclarée sur aucun modèle (rangée dans catalogues/propriete.jsonl). ``nature`` :
        texte, nombre, date ou booléen. Un modèle la reçoit ensuite par sa règle ou par une fiche qui la saisit."""
        def faire() -> str:
            code_ = (code or "").strip()
            if not code_:
                raise ErreurEdition("le nom de la propriété est obligatoire")
            if nature not in NATURES_CHAMP:
                raise ErreurEdition(f"type inconnu : « {nature} » (au choix : {', '.join(NATURES_CHAMP)})")
            if self.cx.execute("SELECT 1 FROM propriete WHERE code = ?", (code_,)).fetchone():
                raise ErreurEdition(f"la propriété « {code_} » existe déjà")
            pid = "pr:" + code_
            self.cx.execute("INSERT INTO propriete (id, code, libelle, nature) VALUES (?,?,?,?)",
                            (pid, code_, (libelle or code_).strip() or code_, nature))
            return pid
        return self._transaction(faire)

    def separer_propriete(self, type_code: str, code: str, nouveau: str) -> str:
        """Le modèle ``type_code`` (qui déclare lui-même le champ ``code``) prend une propriété à lui, ``nouveau``,
        du même type, à la place de la propriété partagée : ses fiches gardent leurs valeurs, ses règles, limites,
        encart et ordre suivent. Pour séparer des propriétés de même nom qui ne veulent pas dire la même chose
        (« Type » de Lieu, de Théorie politique, de Ticket)."""
        def faire() -> str:
            tid = resoudre_type(self.cx, type_code)
            code_, nouveau_ = code.strip(), (nouveau or "").strip()
            if not nouveau_:
                raise ErreurEdition("le nom de la nouvelle propriété est vide")
            r = self.cx.execute("SELECT id, nature, unite FROM champ WHERE type_id = ? AND code = ? COLLATE NOCASE",
                                (tid, code_)).fetchone()
            if not r:
                raise ErreurEdition(f"« {type_code} » ne déclare pas lui-même la propriété « {code_} »")
            if self.cx.execute("SELECT 1 FROM propriete WHERE code = ?", (nouveau_,)).fetchone():
                raise ErreurEdition(f"la propriété « {nouveau_} » existe déjà")
            self.cx.execute("INSERT INTO propriete (id, code, libelle, nature, unite) VALUES (?,?,?,?,?)",
                            ("pr:" + nouveau_, nouveau_, nouveau_, r[1], r[2]))
            self.cx.execute("UPDATE champ SET code = ?, libelle = ? WHERE id = ?", (nouveau_, nouveau_, r[0]))
            branche = [t for (t,) in self.cx.execute("SELECT objet_id FROM type")
                       if tid in ascendance(self.cx, t)]
            place = ",".join("?" * len(branche))
            for table in ("regle_propriete", "limite_propriete"):
                self.cx.execute(f"UPDATE {table} SET code = ? WHERE nature = 'champ' AND code = ? COLLATE NOCASE "
                                f"AND type_id IN ({place})", (nouveau_, code_, *branche))
            for t in branche:
                self._recoder_encart_ordre(t, code_, nouveau_)
            return "pr:" + nouveau_
        return self._transaction(faire)

    def retirer_propriete(self, type_code: str, code: str) -> str:
        """Le modèle ne déclare plus la propriété ``code`` (déclarée sur lui-même) : refusé si une fiche y a une
        valeur ; ses règles, limites, encart et ordre (lui et ses sous-modèles) l'oublient. La propriété reste
        dans la liste des propriétés (réutilisable)."""
        def faire() -> str:
            return self._retirer_propriete(resoudre_type(self.cx, type_code), code.strip())
        return self._transaction(faire)

    def _retirer_propriete(self, tid: str, code: str) -> str:
        r = self.cx.execute("SELECT id FROM champ WHERE type_id = ? AND code = ? COLLATE NOCASE", (tid, code)).fetchone()
        if not r:
            raise ErreurEdition(f"ce modèle ne déclare pas lui-même la propriété « {code} »")
        n = self.cx.execute("SELECT count(DISTINCT objet_id) FROM valeur WHERE champ_id = ?", (r[0],)).fetchone()[0]
        if n:
            raise ErreurEdition(f"{n} fiche{'s ont' if n > 1 else ' a'} une valeur pour « {code} » : la retirer "
                                f"d'abord de {'ces fiches' if n > 1 else 'cette fiche'}")
        branche = [t for (t,) in self.cx.execute("SELECT objet_id FROM type") if tid in ascendance(self.cx, t)]
        place = ",".join("?" * len(branche))
        for table in ("regle_propriete", "limite_propriete"):
            self.cx.execute(f"DELETE FROM {table} WHERE nature = 'champ' AND code = ? COLLATE NOCASE "
                            f"AND type_id IN ({place})", (code, *branche))
        for t in branche:
            self._oublier_encart_ordre(t, code)
        self.cx.execute("DELETE FROM champ WHERE id = ?", (r[0],))
        return tid

    def _oublier_encart_ordre(self, tid: str, code: str) -> None:
        enc, ordre = self.cx.execute("SELECT encart, ordre FROM type WHERE objet_id = ?", (tid,)).fetchone()
        if enc:
            e = [x for x in json.loads(enc) if x.get("champ") != code]
            self.cx.execute("UPDATE type SET encart = ? WHERE objet_id = ?", (json.dumps(e, ensure_ascii=False), tid))
        if ordre:
            o = json.loads(ordre)
            if isinstance(o, list):
                o = [k for k in o if k != "champ:" + code]
                self.cx.execute("UPDATE type SET ordre = ? WHERE objet_id = ?", (json.dumps(o, ensure_ascii=False), tid))

    def _recoder_encart_ordre(self, tid: str, code: str, nouveau: str) -> None:
        enc, ordre = self.cx.execute("SELECT encart, ordre FROM type WHERE objet_id = ?", (tid,)).fetchone()
        if enc:
            e = json.loads(enc)
            for x in e:
                if x.get("champ") == code:
                    x["champ"] = nouveau
            self.cx.execute("UPDATE type SET encart = ? WHERE objet_id = ?", (json.dumps(e, ensure_ascii=False), tid))
        if ordre:
            o = json.loads(ordre)
            o = [("champ:" + nouveau) if k == "champ:" + code else k for k in o] if isinstance(o, list) else o
            self.cx.execute("UPDATE type SET ordre = ? WHERE objet_id = ?", (json.dumps(o, ensure_ascii=False), tid))

    def _declarer_propriete(self, tid: str, code: str) -> str | None:
        """Déclare la propriété ``code`` sur le modèle ``tid`` (et donc ses sous-modèles) s'il ne l'a pas déjà, lui
        ou un parent : sous son nom général et son type. Renvoie l'id du champ créé (None : déjà déclarée)."""
        chaine = ascendance(self.cx, tid)
        if self.cx.execute(f"SELECT 1 FROM champ WHERE code = ? COLLATE NOCASE AND type_id IN "
                           f"({','.join('?' * len(chaine))})", (code, *chaine)).fetchone():
            return None
        d = self.cx.execute("SELECT code, libelle, nature, unite FROM propriete WHERE code = ?", (code,)).fetchone()
        if not d:
            raise ErreurEdition(f"propriété inconnue : « {code} »")
        type_code = self.cx.execute("SELECT code FROM type WHERE objet_id=?", (tid,)).fetchone()[0]
        cid, n = f"champ:{type_code}:{d[0]}", 1
        while self.cx.execute("SELECT 1 FROM champ WHERE id = ?", (cid,)).fetchone():  # id gardé par une séparation
            n += 1
            cid = f"champ:{type_code}:{d[0]}:{n}"
        self.cx.execute("INSERT INTO champ (id, type_id, code, libelle, nature, unite) VALUES (?,?,?,?,?,?)",
                        (cid, tid, d[0], d[1], d[2], d[3]))
        return cid

    def _propriete_existante(self, code: str, nature: str) -> None:
        """Refuse de déclarer un champ ``code`` d'un autre type que la propriété partagée du même code."""
        r = self.cx.execute("SELECT libelle, nature FROM propriete WHERE code = ?", (code,)).fetchone()
        if r and r[1] != nature:
            raise ErreurEdition(f"la propriété « {r[0]} » existe déjà, de type {r[1]} (pas {nature}) : la réutiliser "
                                f"telle quelle, ou choisir un autre nom")
