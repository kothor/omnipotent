"""Propriétés d'un modèle (un champ déclaré sur lui, obligatoire pour lui et ses sous-modèles, Kothor 17/12) :
en retirer une."""

import json

from omnipotent.edition.commun import ErreurEdition, ascendance, resoudre_type


class EcrireProprietes:
    def retirer_propriete(self, type_code: str, code: str) -> str:
        """Le modèle ne déclare plus la propriété ``code`` (déclarée sur lui-même) : refusé si une fiche y a une
        valeur ; ses limites, l'encart et l'ordre (lui et ses sous-modèles) l'oublient."""
        def faire() -> str:
            tid = resoudre_type(self.cx, type_code)
            avant = self._etat(tid)
            self._retirer_propriete(tid, code.strip())
            self._historiser(tid, "modification", avant, self._etat(tid))
            return tid
        return self._transaction(faire)

    def _retirer_propriete(self, tid: str, code: str) -> None:
        r = self.cx.execute("SELECT id FROM champ WHERE type_id = ? AND code = ? COLLATE NOCASE AND objet_id IS NULL",
                            (tid, code)).fetchone()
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
