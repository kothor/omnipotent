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

    # -- propriétés « fiches » et nombre (Kothor, 18/12) ---------------------------------------------------
    def regler_cibles(self, type_code: str, cibles_: dict[str, list[str] | None]) -> str:
        """Le filtre des propriétés de lien du modèle : {clé de lien (« CODE », « ~CODE ») : [tags] (id ou
        « axe:terme »), ou None / [] pour reprendre celui du parent (ou le déduit)}. Une fiche liée doit avoir l'un
        des tags. Un sous-modèle peut seulement resserrer le filtre de son parent. Une ligne d'historique."""
        def faire() -> str:
            tid = resoudre_type(self.cx, type_code)
            avant = self._etat(tid)
            for cle, refs in cibles_.items():
                self._poser_cibles(tid, cle, refs)
            self._historiser(tid, "modification", avant, self._etat(tid))
            return tid
        return self._transaction(faire)

    def _poser_cibles(self, tid: str, cle: str, refs: list[str] | None) -> None:
        from omnipotent import cibles, modeles, tags
        try:
            k = modeles.lire_cle(self.cx, cle)
        except modeles.ErreurModele as e:
            raise ErreurEdition(str(e)) from None
        if k[0].startswith("#"):
            raise ErreurEdition(f"« {cle} » n'est pas une propriété de lien : pas de filtre par tag")
        ids = []
        for ref in refs or []:
            if self.cx.execute("SELECT 1 FROM terme WHERE id = ?", (ref,)).fetchone():
                i = ref
            else:
                try:
                    i = tags.tag_id(self.cx, ref)
                except tags.ErreurTag as e:
                    raise ErreurEdition(str(e)) from None
            if i not in ids:
                ids.append(i)
        types = modeles._types(self.cx)
        herites = cibles.effectif(types, cibles.propres(self.cx), types[tid]["parent"], k)[0]
        hors = cibles.resserre(self.cx, ids, herites)
        if hors:
            libelle = modeles.libelle_lien(self.cx, cle)
            raise ErreurEdition(
                f"« {libelle} » : un sous-modèle peut seulement resserrer le filtre hérité (tag "
                f"{', '.join(tags.nom_court(self.cx, h) for h in herites)}) ; « {tags.nom_court(self.cx, hors[0])} » "
                "en sort")
        self.cx.execute("DELETE FROM cible_lien WHERE type_id=? AND type_relation_id=? AND sens=?", (tid, *k))
        if sorted(ids) == sorted(herites):
            return  # le même que le parent : rien à écrire
        for i in ids:
            self.cx.execute("INSERT INTO cible_lien (type_id, type_relation_id, sens, terme_id) VALUES (?,?,?,?)",
                            (tid, *k, i))

    def _verifier_nom_libre(self, tid: str, nom: str, sauf: str | None = None) -> None:
        """Deux propriétés d'un modèle n'ont jamais le même nom (Kothor, 18/12) : héritées, revers et propriétés des
        fiches comprises. ``sauf`` : le nom d'une propriété qu'on reprend (elle ne se gêne pas elle-même)."""
        from omnipotent import cibles
        pris = cibles.noms_du_modele(self.cx, tid)
        cle = cibles.simple(nom)
        if cle in pris and cle != cibles.simple(sauf or ""):
            raise ErreurEdition(f"le modèle a déjà une propriété « {pris[cle] or nom} » : choisir un autre nom")

    def _declarer_propriete(self, type_code: str, tid: str, p: dict) -> None:
        """Une propriété nouvelle de l'écran Modèle : {nom, type (texte, nombre, date, booléen, fiches), nombre
        (``NOMBRES``), tags (pour « fiches »), lien (clé d'un type de lien existant qu'on reprend)}."""
        from omnipotent import modeles
        nom = " ".join(str(p.get("nom") or "").split())
        type_ = p.get("type") or "texte"
        nombre = p.get("nombre")
        if nombre is not None and nombre not in NOMBRES:
            raise ErreurEdition(f"nombre inconnu : « {nombre} » (au choix : {', '.join(NOMBRES)})")
        if type_ != "fiches":
            if not nom:
                raise ErreurEdition("donner un nom à la propriété")
            self._verifier_nom_libre(tid, nom)
            self.creer_champ(type_code, nom, type_, nom)
            if nombre in ("0-1", "0+") and type_ != "booléen":
                self._ecrire_regle(tid, ("#champ", nom), "facultatif")
            return
        cle = p.get("lien")
        if not cle and nom:  # un type de lien qui porte déjà ce nom (dans un sens ou dans l'autre) : repris
            cle = self._lien_du_nom(tid, nom)
        if cle:
            try:
                modeles.lire_cle(self.cx, cle)
            except modeles.ErreurModele as e:
                raise ErreurEdition(str(e)) from None
            libelle = modeles.libelle_lien(self.cx, cle)
            self._verifier_champ_libre(tid, libelle)
        else:
            if not nom:
                raise ErreurEdition("donner un nom à la propriété")
            self._verifier_nom_libre(tid, nom)
            cle = self.creer_type_relation(nom, nom)[len("rel:"):]
        regle, maxi = NOMBRES[nombre or "0+"]
        self.regler_liens(type_code, {cle: regle})
        self.limiter(type_code, {cle: maxi})
        if p.get("tags"):
            self._poser_cibles(tid, cle, p["tags"])

    def _lien_du_nom(self, tid: str, nom: str) -> str | None:
        """Le type de lien qui porte ce nom, vu depuis ce modèle (« CODE » ou « ~CODE ») ; plusieurs (anciennes bases
        Notion) : celui que le modèle déclare ou que ses fiches ont le plus."""
        from omnipotent import modeles
        trouves = [(tr, code, "sortant" if sortant else "entrant") for tr, code, sortant in self.cx.execute(
            "SELECT id, code, libelle = ?1 COLLATE NOCASE FROM type_relation WHERE libelle = ?1 COLLATE NOCASE "
            "OR libelle_inverse = ?1 COLLATE NOCASE", (nom,))]
        if not trouves:
            return None
        types = modeles._types(self.cx)
        usages = modeles._usages(self.cx, modeles._descendance(types, tid))
        regles = modeles._regles_propres(self.cx)
        haut = modeles._ascendance(types, tid)

        def poids(x):
            tr, _code, sens = x
            declare = any(regles.get(t, {}).get((tr, sens)) not in (None, "interdit") for t in haut)
            return (declare, sum(n for (_t, r, s), n in usages.items() if r == tr and s == sens), sens == "sortant")
        _tr, code, sens = max(trouves, key=poids)
        return modeles.code_lien(code, sens)

    def _verifier_champ_libre(self, tid: str, nom: str) -> None:
        """Un lien repris ne doit pas porter le nom d'un champ du modèle."""
        from omnipotent import cibles
        from omnipotent.edition.commun import ascendance
        place = ",".join("?" * len(ascendance(self.cx, tid)))
        for code, libelle in self.cx.execute(f"SELECT code, libelle FROM champ WHERE type_id IN ({place})",
                                             ascendance(self.cx, tid)):
            if cibles.simple(nom) in (cibles.simple(code), cibles.simple(libelle)):
                raise ErreurEdition(f"le modèle a déjà une propriété « {libelle} » : choisir un autre nom")


# Nombre d'une propriété (Kothor, 18/12) : (règle, au plus). Un texte, un nombre, une date : « 0 ou 1 » ou
# « exactement 1 » ; une case à cocher : rien (une case vide veut dire « non »).
NOMBRES = {"0-1": ("facultatif", 1), "1": ("obligatoire", 1), "0+": ("facultatif", None), "1+": ("obligatoire", None)}
