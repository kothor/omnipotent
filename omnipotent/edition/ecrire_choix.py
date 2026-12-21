"""Propriétés « choix » d'un modèle (Kothor, 21/12, PR 9) : leur liste d'options, une ou plusieurs options par fiche,
et la conversion d'une propriété texte (ou oui / non) dont les valeurs sont en fait une liste."""

import json

from omnipotent import choix, formes
from omnipotent.edition.commun import ErreurEdition, ascendance, nom_principal, resoudre_type

# conversion d'une propriété : « choix » (une option), « choix multiple » (plusieurs, valeurs séparées par des
# virgules), « booléen » (Yes / No, oui / non… → case à cocher)
CONVERSIONS = ("choix", "choix multiple", "booléen")
OUI_NON = {"yes": True, "no": False, "oui": True, "non": False, "vrai": True, "faux": False}


class EcrireChoix:
    def _champ_propre(self, tid: str, code: str):
        r = self.cx.execute("SELECT id, libelle, nature, options, multiple FROM champ WHERE type_id = ? AND code = ? "
                            "COLLATE NOCASE AND objet_id IS NULL AND lien_id IS NULL", (tid, code)).fetchone()
        if not r:
            raise ErreurEdition(f"« {code} » n'est pas déclarée sur ce modèle : la changer sur le modèle qui la déclare")
        return r

    def _champs_du_code(self, tid: str, code: str) -> list[str]:
        """Le champ ``code`` du modèle et ses copies chez les sous-modèles (une fiche d'un sous-modèle a sa valeur
        dans l'un ou l'autre)."""
        sous = [t for (t,) in self.cx.execute("SELECT objet_id FROM type") if tid in ascendance(self.cx, t)]
        return [i for (i,) in self.cx.execute(
            f"SELECT id FROM champ WHERE code = ? COLLATE NOCASE AND objet_id IS NULL AND type_id IN "
            f"({','.join('?' * len(sous))})", (code, *sous))]

    def _regler_choix(self, tid: str, code: str, options: list | None = None, multiple: bool | None = None) -> None:
        """La liste d'options (``options``, dans l'ordre) et « une ou plusieurs » (``multiple``) de la propriété choix
        ``code`` déclarée sur ce modèle. Refusé : retirer une option que des fiches ont choisie, ou n'en garder
        qu'une quand une fiche en a plusieurs."""
        _, libelle, nature, avant, mult = self._champ_propre(tid, code)
        if nature != choix.NATURE:
            raise ErreurEdition(f"« {libelle} » n'est pas une propriété choix")
        ids = self._champs_du_code(tid, code)
        if options is not None:
            try:
                opts = choix.nettoyer_options(options, libelle)
            except choix.ErreurChoix as e:
                raise ErreurEdition(str(e)) from None
            gardees = {o.casefold() for o in opts}
            for o, n in choix.utilisations(self.cx, ids).items():
                if o not in gardees:
                    nom = next((x for x in json.loads(avant or "[]") if x.casefold() == o), o)
                    raise ErreurEdition(f"« {libelle} » : {n} fiche{'s ont' if n > 1 else ' a'} choisi « {nom} » : "
                                        f"le retirer d'abord de {'ces fiches' if n > 1 else 'cette fiche'}")
            self.cx.execute("UPDATE champ SET options = ? WHERE id IN (" + ",".join("?" * len(ids)) + ")",
                            (json.dumps(opts, ensure_ascii=False), *ids))
        if multiple is not None and bool(multiple) != bool(mult):
            if not multiple:
                n = sum(1 for (t,) in self.cx.execute(
                    f"SELECT v.texte FROM valeur v JOIN objet o ON o.id = v.objet_id WHERE o.supprime_le IS NULL "
                    f"AND v.champ_id IN ({','.join('?' * len(ids))})", ids) if len(choix.lire(t)) > 1)
                if n:
                    raise ErreurEdition(f"« {libelle} » : {n} fiche{'s ont' if n > 1 else ' a'} plusieurs options : "
                                        "n'en garder qu'une d'abord")
            self.cx.execute("UPDATE champ SET multiple = ? WHERE id IN (" + ",".join("?" * len(ids)) + ")",
                            (int(bool(multiple)), *ids))

    def convertir_propriete(self, type_code: str, code: str, nature: str, appliquer: bool = False) -> dict:
        """La propriété texte ``code`` du modèle devient « choix » (ses valeurs deviennent les options, les plus
        fréquentes d'abord ; « choix multiple » : chaque valeur est coupée aux virgules) ou « booléen » (Yes / No…
        → case cochée ou vide). Les valeurs des fiches sont réécrites comme les options (historique sur chaque fiche
        changée). Bilan ; ``appliquer`` pour l'écrire."""
        if nature not in CONVERSIONS:
            raise ErreurEdition(f"« {nature} » : au choix {', '.join(CONVERSIONS)}")

        def faire() -> dict:
            tid = resoudre_type(self.cx, type_code)
            _, libelle, ancienne, _, _ = self._champ_propre(tid, code)
            if ancienne != "texte":
                raise ErreurEdition(f"« {libelle} » est une propriété {ancienne}, pas texte")
            ids = self._champs_du_code(tid, code)
            place = ",".join("?" * len(ids))
            valeurs = self.cx.execute(f"SELECT v.id, v.objet_id, v.texte FROM valeur v WHERE v.champ_id IN ({place})",
                                      ids).fetchall()
            bilan = {"modele": type_code, "propriete": libelle, "nature": nature, "options": [], "fiches_changees": []}
            if nature == "booléen":
                inconnues = sorted({t for _, _, t in valeurs if (t or "").strip().casefold() not in OUI_NON})
                if inconnues:
                    raise ErreurEdition(f"« {libelle} » : valeurs qui ne sont ni oui ni non : {', '.join(inconnues)}")
                nouvelles = {v: (formes.OUI if OUI_NON[(t or "").strip().casefold()] else None) for v, _, t in valeurs}
            else:
                multiple = nature == "choix multiple"
                compte: dict[str, int] = {}
                for _, _, t in valeurs:
                    for x in (choix.lire(t) if multiple else [" ".join((t or "").split())] if (t or "").strip() else []):
                        x = " ".join(x.split())
                        cle = next((k for k in compte if k.casefold() == x.casefold()), x)
                        compte[cle] = compte.get(cle, 0) + 1
                opts = sorted(compte, key=lambda x: (-compte[x], x.casefold()))
                if any("," in o for o in opts):
                    raise ErreurEdition(f"« {libelle} » : une valeur contient une virgule (« {next(o for o in opts if ',' in o)} ») : "
                                        "choisir « choix multiple » ou la corriger d'abord")
                bilan["options"] = [{"option": o, "fiches": compte[o]} for o in opts]
                nouvelles = {v: choix.valeur(opts, multiple, t or "", libelle) or None for v, _, t in valeurs}
            changees = {o for v, o, t in valeurs if nouvelles[v] != t}
            bilan["fiches_changees"] = sorted(nom_principal(self.cx, o) for o in changees)
            if not appliquer:
                return bilan
            avants = {o: self._etat(o) for o in changees}
            avant_modele = self._etat(tid)
            if nature == "booléen":
                self.cx.execute(f"UPDATE champ SET nature = 'booléen' WHERE id IN ({place})", ids)
            else:
                self.cx.execute(f"UPDATE champ SET nature = 'choix', options = ?, multiple = ? WHERE id IN ({place})",
                                (json.dumps(opts, ensure_ascii=False), int(multiple), *ids))
            for v, _, t in valeurs:
                if nouvelles[v] is None:
                    self.cx.execute("DELETE FROM valeur WHERE id = ?", (v,))
                elif nouvelles[v] != t:
                    self.cx.execute("UPDATE valeur SET texte = ?, nombre = NULL WHERE id = ?", (nouvelles[v], v))
            for o in changees:
                self._historiser(o, "modification", avants[o], self._etat(o))
            self._historiser(tid, "modification", avant_modele, self._etat(tid))
            return bilan
        return self._transaction(faire)
