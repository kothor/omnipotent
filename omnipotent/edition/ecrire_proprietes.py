"""Propriétés d'un modèle (un champ déclaré sur lui, obligatoire pour lui et ses sous-modèles, Kothor 17/12) :
en retirer une."""

import json

from omnipotent.cibles import simple as _simple
from omnipotent.edition.commun import ErreurEdition, ascendance, resoudre_type
from omnipotent.tags import tags_de_modeles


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
                self._suivre_cibles(tid, cle)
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
        ids = self._ids_tags(refs)
        # comme Notion, une propriété « fiches » vise des modèles (Kothor, 18/12) : le tag d'un modèle, pas un autre
        for i in ids:
            r = self.cx.execute("SELECT libelle, modele_id FROM terme WHERE id = ?", (i,)).fetchone()
            if not r or not r[1]:
                raise ErreurEdition(f"« {r[0] if r else i} » n'est pas un modèle : une propriété « fiches » vise des "
                                    "modèles (sous-modèles compris)")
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

    def _ids_tags(self, refs: list[str] | None) -> list[str]:
        """Les ids des tags (id ou « axe:terme »), sans doublon."""
        from omnipotent import tags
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
        return ids

    def _modeles_des_tags(self, refs: list[str]) -> list[str]:
        """Les modèles dont les fiches ont l'un de ces tags, sans répéter un sous-modèle d'un modèle déjà pris : le
        modèle d'un tag de modèle, sinon les modèles qui ont le tag obligatoire. Codes de modèle."""
        from omnipotent import modeles, tags
        ids: list[str] = []
        for t in self._ids_tags(refs):
            r = self.cx.execute("SELECT modele_id FROM terme WHERE id = ?", (t,)).fetchone()
            ids += [r[0]] if r and r[0] else tags.modeles_avec(self.cx, t)
        types = modeles._types(self.cx)
        garde = [t for t in dict.fromkeys(ids) if t in types
                 and not any(a in ids for a in modeles._ascendance(types, t)[1:])]
        return [types[t]["code"] for t in garde]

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
        (``NOMBRES``), tags (pour « fiches »), lien (clé d'un type de lien existant qu'on reprend), revers (nom de la
        propriété sur l'autre fiche : lien double, Kothor 18/12 ; déclaré « 0 ou plus » sur les modèles des tags)}."""
        from omnipotent import doubles, modeles
        if p.get("speciale"):
            return self._declarer_speciale(type_code, tid, p)
        nom = " ".join(str(p.get("nom") or "").split())
        type_ = p.get("type") or "texte"
        ou_valeur = p.get("ou_valeur")  # double type (Kothor, 18/12) : « fiches ou date », « fiches ou nombre »…
        if type_.startswith("fiches ou "):
            type_, ou_valeur = "fiches", type_[len("fiches ou "):]
        if ou_valeur and (type_ != "fiches" or ou_valeur not in doubles.NATURES):
            raise ErreurEdition(f"double type inconnu : « {type_} ou {ou_valeur} » (au choix : des fiches ou "
                                f"{', '.join(doubles.NATURES)})")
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
        revers = " ".join(str(p.get("revers") or "").split())
        cle = p.get("lien")
        if not cle and nom:  # un type de lien qui porte déjà ce nom (dans un sens ou dans l'autre) : repris
            cle = self._lien_du_nom(tid, nom)
        if cle and revers:
            raise ErreurEdition(f"« {nom or cle} » existe déjà : son nom sur l'autre fiche ne se change pas ici")
        en_face: list[str] = []
        symetrique = False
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
            if revers:
                en_face = self._en_face(tid, nom, p.get("tags") or [], revers)
            symetrique = bool(revers) and _simple(revers) == _simple(nom)
            cle = self.creer_type_relation(nom, nom, inverse=None if symetrique else revers or None,
                                           symetrique=symetrique)[len("rel:"):]
        regle, maxi = NOMBRES[nombre or "0+"]
        self.regler_liens(type_code, {cle: regle})
        self.limiter(type_code, {cle: maxi})
        if p.get("tags"):
            self._poser_cibles(tid, cle, p["tags"])
        if ou_valeur:
            self._ajouter_valeur(type_code, tid, cle, ou_valeur)
        mon_tag = tags_de_modeles(self.cx).get(tid)
        revers_cle = cle if symetrique else modeles.INVERSE + cle  # un lien symétrique n'a qu'un sens
        for code in en_face:  # le revers devient une propriété des modèles d'en face (« 0 ou plus », tag d'ici)
            self.regler_liens(code, {revers_cle: "facultatif"})
            if mon_tag:
                self._poser_cibles(resoudre_type(self.cx, code), revers_cle, [mon_tag])

    def _declarer_speciale(self, type_code: str, tid: str, p: dict) -> None:
        """Une propriété spéciale (``speciales.SPECIALES``, Kothor 20/12) donnée au modèle : son type et son filtre
        sont ceux de la liste ; le nom (par défaut celui de la spéciale) et le nombre sont au choix. Une seule par
        modèle, sauf « plusieurs » (Précédent…) ; une spéciale calculée (Lieu du début) ne s'ajoute pas à la main."""
        from omnipotent import speciales
        s = speciales.PAR_CODE.get(str(p["speciale"]))
        if not s:
            raise ErreurEdition(f"propriété spéciale inconnue : « {p['speciale']} » (au choix : "
                                f"{', '.join(x['libelle'] for x in speciales.SPECIALES)})")
        if s.get("calculee"):
            raise ErreurEdition(f"« {s['libelle']} » se calcule (depuis {'Début' if s['code'] == 'lieu-debut' else 'Fin'}"
                                f" et son lieu) : elle ne s'ajoute pas à la main")
        deja = self._speciale_du_modele(tid, s)
        if deja and not s.get("plusieurs"):
            raise ErreurEdition(f"le modèle a déjà la propriété spéciale « {s['libelle']} » : « {deja} »")
        nom = " ".join(str(p.get("nom") or "").split()) or s["libelle"]
        nombre = p.get("nombre")
        if nombre is not None and nombre not in NOMBRES:
            raise ErreurEdition(f"nombre inconnu : « {nombre} » (au choix : {', '.join(NOMBRES)})")
        self._verifier_nom_libre(tid, nom)
        if "champ" in s:
            self.creer_champ(type_code, s["champ"], s["type"], nom)
            if nombre in ("0-1", "0+") and s["type"] != "booléen":
                self._ecrire_regle(tid, ("#champ", s["champ"]), "facultatif")
            return
        self._verifier_nom_de_lien(nom)
        cle = self.creer_type_relation(nom, nom, role=s["role"])[len("rel:"):]
        regle, maxi = NOMBRES[nombre or ("0+" if s.get("plusieurs") else "0-1")]
        self.regler_liens(type_code, {cle: regle})
        self.limiter(type_code, {cle: maxi})
        vers = tid if s.get("vers") == "ici" else self._type_du_nom(s.get("vers"))
        tag = tags_de_modeles(self.cx).get(vers) if vers else None
        if tag:
            self._poser_cibles(tid, cle, [tag])
        if s["type"].startswith("fiches ou "):
            self._ajouter_valeur(type_code, tid, cle, s["type"][len("fiches ou "):])

    def _type_du_nom(self, code: str | None) -> str | None:
        r = self.cx.execute("SELECT objet_id FROM type WHERE code = ?", (code,)).fetchone() if code else None
        return r[0] if r else None

    def _speciale_du_modele(self, tid: str, s: dict) -> str | None:
        """Le nom de la propriété spéciale ``s`` que le modèle a déjà (déclarée sur lui ou un parent), sinon None."""
        asc = ascendance(self.cx, tid)
        place = ",".join("?" * len(asc))
        if "champ" in s:
            r = self.cx.execute(f"SELECT libelle FROM champ WHERE code = ? AND nature = ? AND objet_id IS NULL "
                                f"AND type_id IN ({place})", (s["champ"], s["type"], *asc)).fetchone()
            return r[0] if r else None
        # déclarée (règle, nombre) ici ou chez un parent, ou portée par des fiches du modèle (déduite des fiches)
        r = self.cx.execute(
            f"SELECT t.libelle FROM type_relation t WHERE t.role_temps = ? AND (EXISTS (SELECT 1 FROM regle_lien g "
            f"WHERE g.type_relation_id = t.id AND g.sens = 'sortant' AND g.regle != 'interdit' AND g.type_id IN ({place})) "
            f"OR EXISTS (SELECT 1 FROM limite_propriete l WHERE l.nature = 'lien' AND l.code = t.id AND l.sens = 'sortant' "
            f"AND l.type_id IN ({place})) OR EXISTS (SELECT 1 FROM relation r JOIN objet o ON o.id = r.source_id "
            f"WHERE r.type_relation_id = t.id AND o.type_id = ? AND o.supprime_le IS NULL))",
            (s["role"], *asc, *asc, tid)).fetchone()
        return r[0] if r else None

    def _verifier_pas_speciale(self, cle: str) -> None:
        """Le type et le filtre d'une propriété spéciale ne changent pas (Kothor, 20/12) : seulement son nom et son
        nombre."""
        from omnipotent import modeles, speciales
        if cle.startswith(modeles.CHAMP):
            r = self.cx.execute("SELECT nature FROM champ WHERE code = ? COLLATE NOCASE AND objet_id IS NULL "
                                "AND lien_id IS NULL LIMIT 1", (cle[len(modeles.CHAMP):],)).fetchone()
            s = speciales.PAR_CHAMP.get(cle[len(modeles.CHAMP):])
            if not (s and r and r[0] == s["type"]):
                return
        else:
            try:
                tr, sens = modeles.lire_cle(self.cx, cle)
            except modeles.ErreurModele:
                return
            role = speciales.roles(self.cx).get(tr)
            if not role or sens != "sortant":
                return
            s = speciales.PAR_ROLE[role]
        raise ErreurEdition(f"« {modeles.libelle_lien(self.cx, cle)} » est la propriété spéciale « {s['libelle']} » : "
                            "son type et ses fiches visées ne se changent pas (seulement son nom et son nombre)")

    def _ajouter_valeur(self, type_code: str, tid: str, cle: str, nature: str) -> None:
        """Double type : la propriété de lien ``cle`` du modèle accepte aussi une valeur ``nature`` à la place d'une
        fiche. Un champ du même nom, rattaché au lien (le nombre est celui du lien)."""
        from omnipotent import doubles, modeles
        tr, sens = modeles.lire_cle(self.cx, cle)
        haut = modeles._ascendance(modeles._types(self.cx), tid)
        if (tr, sens) in doubles.du_modele(self.cx, haut):
            raise ErreurEdition(f"« {modeles.libelle_lien(self.cx, cle)} » accepte déjà une valeur")
        libelle = modeles.libelle_lien(self.cx, cle)
        cid = self.creer_champ(type_code, libelle, nature, libelle)
        # pas de règle à lui : ni obligatoire ni compté à part (modeles._regles_propres l'écarte)
        self.cx.execute("UPDATE champ SET lien_id = ?, lien_sens = ? WHERE id = ?", (tr, sens, cid))

    def _ajouter_fiches(self, type_code: str, tid: str, code: str, tags_: list[str]) -> str:
        """Double type, dans l'autre sens (Kothor, 20/12) : la propriété texte, nombre ou date ``code`` déclarée sur ce
        modèle accepte aussi une fiche (des modèles ``tags_``) à la place de sa valeur. Elle devient une propriété
        « fiches ou date » du même nom : un lien neuf, au même nombre (« 0 ou 1 » ou « exactement 1 »), auquel le champ
        est rattaché ; les valeurs des fiches ne bougent pas. Rend la clé du lien."""
        from omnipotent import doubles, modeles
        r = self.cx.execute("SELECT id, libelle, nature, lien_id FROM champ WHERE type_id = ? AND code = ? "
                            "COLLATE NOCASE AND objet_id IS NULL", (tid, code)).fetchone()
        if not r:
            raise ErreurEdition(f"« {code} » n'est pas déclarée sur ce modèle : le faire sur le modèle qui la déclare")
        cid, libelle, nature, lien = r
        if lien:
            raise ErreurEdition(f"« {libelle} » accepte déjà des fiches")
        if nature not in doubles.NATURES:
            raise ErreurEdition(f"« {libelle} » : seule une propriété texte, nombre ou date peut accepter une fiche")
        if not tags_:
            raise ErreurEdition(f"« {libelle} » : choisir le modèle des fiches")
        self._verifier_nom_de_lien(libelle)
        regle = modeles._regles_propres(self.cx).get(tid, {}).get(("#champ", code), "obligatoire")
        cle = self.creer_type_relation(libelle, libelle)[len("rel:"):]
        self._ecrire_regle(tid, ("#champ", code), None)  # le nombre est maintenant celui du lien
        self.regler_liens(type_code, {cle: "facultatif" if regle == "facultatif" else "obligatoire"})
        self.limiter(type_code, {cle: 1})
        self._poser_cibles(tid, cle, tags_)
        tr, sens = modeles.lire_cle(self.cx, cle)
        self.cx.execute("UPDATE champ SET lien_id = ?, lien_sens = ? WHERE id = ?", (tr, sens, cid))
        return cle

    def regler_valeurs(self, type_code: str, valeurs: dict[str, str | None]) -> str:
        """Double type des propriétés de lien du modèle : {clé de lien : « date », « nombre », « texte » (accepte
        aussi cette valeur à la place d'une fiche), ou None (ne l'accepte plus : refusé si des fiches en ont une)}.
        Seulement sur le modèle qui la pose (un sous-modèle hérite du double type)."""
        from omnipotent import doubles, modeles
        def faire() -> str:
            tid = resoudre_type(self.cx, type_code)
            avant = self._etat(tid)
            for cle, nature in valeurs.items():
                try:
                    tr, sens = modeles.lire_cle(self.cx, cle)
                except modeles.ErreurModele as e:
                    raise ErreurEdition(str(e)) from None
                if nature is None:
                    d = doubles.du_modele(self.cx, [tid]).get((tr, sens))
                    if not d:
                        raise ErreurEdition(f"« {modeles.libelle_lien(self.cx, cle)} » : ce modèle ne lui donne pas "
                                            "de valeur (elle vient peut-être d'un modèle parent)")
                    self._retirer_propriete(tid, d["code"])
                elif nature not in doubles.NATURES:
                    raise ErreurEdition(f"double type inconnu : « fiches ou {nature} » (au choix : "
                                        f"{', '.join(doubles.NATURES)})")
                else:
                    self._ajouter_valeur(type_code, tid, cle, nature)
            self._historiser(tid, "modification", avant, self._etat(tid))
            return tid
        return self._transaction(faire)

    def _nettoyer_doubles(self, tid: str) -> None:
        """Un lien que le modèle ne déclare plus emporte la valeur de son double type (refusé si des fiches en ont
        une : la retirer d'abord des fiches)."""
        from omnipotent import modeles
        declares = modeles._regles_propres(self.cx).get(tid, {})
        for code, tr, sens in self.cx.execute("SELECT code, lien_id, lien_sens FROM champ WHERE type_id = ? "
                                              "AND lien_id IS NOT NULL AND objet_id IS NULL", (tid,)).fetchall():
            if declares.get((tr, sens)) in (None, "interdit"):
                self._retirer_propriete(tid, code)

    def _en_face(self, tid: str, nom: str, tags_: list[str], revers: str) -> list[str]:
        """Les modèles qui reçoivent le revers d'un lien double (ceux des tags) ; refus si l'un a déjà une propriété
        de ce nom. Le même nom des deux côtés : un seul lien, symétrique (un allié est l'allié de son allié, Kothor
        18/12) ; le modèle d'ici n'est alors pas « en face »."""
        from omnipotent import modeles
        if not tags_:
            raise ErreurEdition(f"« {nom} » : choisir le tag des fiches pour lui donner un nom sur l'autre fiche")
        symetrique = _simple(revers) == _simple(nom)
        types = modeles._types(self.cx)
        en_face = [c for c in self._modeles_des_tags(tags_)
                   if not (symetrique and tid in modeles._ascendance(types, resoudre_type(self.cx, c)))]
        for code in en_face:
            try:
                self._verifier_nom_libre(resoudre_type(self.cx, code), revers)
            except ErreurEdition:
                raise ErreurEdition(f"le modèle « {code} » (les fiches d'en face) a déjà une propriété "
                                    f"« {revers} » : choisir un autre nom sur l'autre fiche") from None
        return en_face

    def refus_revers(self, type_code: str, nom: str, tags_: list[str], revers: str) -> str:
        """Lecture seule, pour l'écran pendant la frappe (Kothor, 18/12) : pourquoi ce nom sur l'autre fiche serait
        refusé à « Enregistrer » (vide : accepté)."""
        revers = " ".join(str(revers or "").split())
        if not revers:
            return ""
        try:
            nom = " ".join(str(nom or "").split())
            self._en_face(resoudre_type(self.cx, type_code), nom, tags_, revers)
            if _simple(revers) != _simple(nom):
                self._verifier_nom_de_lien(revers)
        except ErreurEdition as e:
            return str(e)
        return ""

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

    # -- le nom de l'autre côté d'une propriété « fiches » déjà déclarée (Kothor, 18/12) ---------------------------
    def _changer_revers(self, tid: str, cle: str, nom: str, essai: bool = False) -> None:
        """Le nom sur l'autre fiche d'un lien déclaré sur ce modèle : un autre nom, lien double (le retour est
        déclaré sur les modèles visés) ; le même nom, lien symétrique ; vide, lien simple (le retour n'est plus
        déclaré nulle part, les liens des fiches restent). ``essai`` : seulement les refus, rien d'écrit."""
        from omnipotent import cibles, modeles
        try:
            tr, sens = modeles.lire_cle(self.cx, cle)
        except modeles.ErreurModele as e:
            raise ErreurEdition(str(e)) from None
        if tr.startswith("#"):
            raise ErreurEdition(f"« {cle} » n'est pas une propriété « fiches » : pas de nom sur l'autre fiche")
        code, lib, inv, sym = self.cx.execute(
            "SELECT code, libelle, libelle_inverse, symetrique FROM type_relation WHERE id = ?", (tr,)).fetchone()
        ici = lib if sens == "sortant" or sym else inv  # son nom sur ce modèle
        nom = " ".join(str(nom or "").split())
        autre = sens if sym else ("entrant" if sens == "sortant" else "sortant")
        autre_cle = modeles.code_lien(code, autre)
        types = modeles._types(self.cx)
        moi = set(modeles._ascendance(types, tid))
        ids = cibles.effectif(types, cibles.propres(self.cx), tid, (tr, sens))[0]

        def retirer_en_face(s: str) -> None:  # le retour n'est plus déclaré ailleurs (règles et filtres)
            for t in [t for (t,) in self.cx.execute("SELECT type_id FROM regle_lien WHERE type_relation_id = ? "
                                                    "AND sens = ?", (tr, s)) if t not in moi or s != sens]:
                self._ne_plus_declarer(t, tr, s, historiser=t != tid)

        if not nom:  # lien simple
            if essai:
                return
            retirer_en_face(autre)
            if sym:
                self.cx.execute("UPDATE type_relation SET symetrique = 0 WHERE id = ?", (tr,))
            if sens == "sortant":
                self.cx.execute("UPDATE type_relation SET libelle_inverse = NULL WHERE id = ?", (tr,))
            return
        if not ids:
            raise ErreurEdition(f"« {ici} » : choisir d'abord le modèle des fiches, pour savoir où va son nom")
        symetrique = _simple(nom) == _simple(ici)
        if symetrique and not sym:
            paires = self.cx.execute(
                "SELECT a.texte, b.texte FROM relation r JOIN relation s ON s.type_relation_id = r.type_relation_id "
                "AND s.source_id = r.cible_id AND s.cible_id = r.source_id AND r.source_id < r.cible_id "
                "JOIN nom a ON a.objet_id = r.source_id AND a.sorte = 'principal' "
                "JOIN nom b ON b.objet_id = r.cible_id AND b.sorte = 'principal' "
                "WHERE r.type_relation_id = ? LIMIT 6", (tr,)).fetchall()
            if paires:
                raise ErreurEdition("des fiches se lient déjà dans les deux sens (" + ", ".join(
                    f"{a} ↔ {b}" for a, b in paires[:5]) + (" …" if len(paires) > 5 else "")
                    + ") : symétrique, ces liens seraient en double")
        deja = _simple(nom) == _simple((lib if sens == "entrant" else inv) or "") and not sym and not symetrique
        en_face = self._en_face(tid, ici, ids, nom) if not deja else self._modeles_des_tags(ids)
        if not symetrique and not deja:
            self._verifier_nom_de_lien(nom, tr)
        if essai:
            return
        depuis_retour = symetrique and not sym and sens == "entrant"
        if symetrique != bool(sym) and not depuis_retour:
            retirer_en_face(autre)  # l'ancien retour (l'autre sens, ou le même pour un symétrique) part
        if depuis_retour:
            # rendu symétrique depuis le côté « retour » (Kothor, 19/12 : peu importe quel côté est le premier) : un
            # lien symétrique n'a qu'un sens, celui de son code ; la déclaration d'ici y passe, avec son nombre ; les
            # autres modèles qui déclarent l'aller le gardent tel quel (même nombre)
            self._ne_plus_declarer(tid, tr, "sortant", historiser=False)  # vers son propre modèle : les 2 sens ici
            for table, colonne in (("regle_lien", "type_relation_id"), ("cible_lien", "type_relation_id"),
                                   ("limite_propriete", "code")):
                self.cx.execute(f"UPDATE {table} SET sens = 'sortant' WHERE type_id = ? AND {colonne} = ? "
                                "AND sens = 'entrant'", (tid, tr))
            for (t,) in self.cx.execute("SELECT DISTINCT type_id FROM regle_lien WHERE type_relation_id = ? "
                                        "AND sens = 'entrant'", (tr,)).fetchall():
                self._ne_plus_declarer(t, tr, "entrant")
            self.cx.execute("UPDATE type_relation SET symetrique = 1, libelle = ?, libelle_inverse = NULL WHERE id = ?",
                            (nom, tr))
            autre_cle = modeles.code_lien(code, "sortant")
        elif symetrique:
            self.cx.execute("UPDATE type_relation SET symetrique = 1, libelle_inverse = NULL WHERE id = ?", (tr,))
            autre_cle = cle
        else:
            colonne = "libelle_inverse" if sens == "sortant" else "libelle"
            self.cx.execute(f"UPDATE type_relation SET symetrique = 0, {colonne} = ? WHERE id = ?", (nom, tr))
            autre_cle = modeles.code_lien(code, "entrant" if sens == "sortant" else "sortant")
        mon_tag = tags_de_modeles(self.cx).get(tid)
        k = modeles.lire_cle(self.cx, autre_cle)
        for c in en_face:
            if self.cx.execute("SELECT 1 FROM regle_lien WHERE type_id = ? AND type_relation_id = ? AND sens = ? "
                               "AND regle != 'interdit'", (resoudre_type(self.cx, c), *k)).fetchone():
                continue  # déjà déclarée en face : son nombre et son filtre restent
            self.regler_liens(c, {autre_cle: "facultatif"})
            if mon_tag:
                self._poser_cibles(resoudre_type(self.cx, c), autre_cle, [mon_tag])

    def _verifier_nom_de_lien(self, nom: str, sauf: str | None = None) -> None:
        """Deux liens de la base n'ont jamais le même nom (dans un sens ou dans l'autre), comme à leur création :
        les commandes les retrouvent par leur nom. ``sauf`` : le lien qu'on renomme."""
        if self.cx.execute("SELECT 1 FROM type_relation WHERE id != ?2 AND (code = ?1 COLLATE NOCASE OR libelle = ?1 "
                           "COLLATE NOCASE OR libelle_inverse = ?1 COLLATE NOCASE)", (nom, sauf or "")).fetchone():
            raise ErreurEdition(f"« {nom} » nomme déjà un autre lien de la base : choisir un autre nom sur l'autre fiche")

    def _suivre_cibles(self, tid: str, cle: str) -> None:
        """Les modèles visés d'un lien double déclaré ici ont changé : l'autre côté les suit (retiré des modèles qui
        ne sont plus visés, déclaré « 0 ou plus » sur les nouveaux, avec refus si le nom y est pris). Un lien simple,
        ou hérité : rien."""
        from omnipotent import cibles, modeles
        tr, sens = modeles.lire_cle(self.cx, cle)
        if tr.startswith("#") or not self.cx.execute(
                "SELECT 1 FROM regle_lien WHERE type_id = ? AND type_relation_id = ? AND sens = ? AND regle != 'interdit'",
                (tid, tr, sens)).fetchone():
            return
        code, lib, inv, sym = self.cx.execute(
            "SELECT code, libelle, libelle_inverse, symetrique FROM type_relation WHERE id = ?", (tr,)).fetchone()
        autre = sens if sym else ("entrant" if sens == "sortant" else "sortant")
        nom = lib if sym or sens == "entrant" else inv
        types = modeles._types(self.cx)
        moi = set(modeles._ascendance(types, tid))
        avant = {t for (t,) in self.cx.execute("SELECT type_id FROM regle_lien WHERE type_relation_id = ? AND sens = ? "
                                               "AND regle != 'interdit'", (tr, autre)) if not (sym and t in moi)}
        if not nom or not (avant or sym):
            return  # lien simple : l'autre côté n'est déclaré nulle part
        ids = cibles.effectif(types, cibles.propres(self.cx), tid, (tr, sens))[0]
        vises = {resoudre_type(self.cx, c) for c in self._modeles_des_tags(ids)}
        if sym:
            vises = {t for t in vises if tid not in modeles._ascendance(types, t)}
        for t in avant:  # plus visé (ni lui ni un de ses parents) : l'autre côté n'y est plus déclaré
            if not any(a in vises for a in modeles._ascendance(types, t)):
                self._ne_plus_declarer(t, tr, autre)
        mon_tag = tags_de_modeles(self.cx).get(tid)
        autre_cle = cle if sym else modeles.code_lien(code, autre)
        for t in vises - avant:
            # un parent ou un sous-modèle le déclare déjà : ce nom est celui de ce lien, pas un autre
            famille = set(modeles._ascendance(types, t)) | set(modeles._descendance(types, t))
            try:
                self._verifier_nom_libre(t, nom, sauf=nom if famille & avant else None)
            except ErreurEdition:
                raise ErreurEdition(f"le modèle « {types[t]['code']} » (les fiches d'en face) a déjà une propriété "
                                    f"« {nom} » : choisir un autre nom sur l'autre fiche") from None
            self.regler_liens(types[t]["code"], {autre_cle: "facultatif"})
            if mon_tag:
                self._poser_cibles(t, autre_cle, [mon_tag])

    def _ne_plus_declarer(self, t: str, tr: str, sens: str, historiser: bool = True) -> None:
        """Le modèle ``t`` ne déclare plus ce côté du lien : règle, filtre et bornes ôtés (les liens des fiches
        restent)."""
        avant = self._etat(t) if historiser else None
        for table in ("regle_lien", "cible_lien"):
            self.cx.execute(f"DELETE FROM {table} WHERE type_id = ? AND type_relation_id = ? AND sens = ?", (t, tr, sens))
        self.cx.execute("DELETE FROM limite_propriete WHERE type_id = ? AND nature = 'lien' AND code = ? AND sens = ?",
                        (t, tr, sens))
        if historiser:  # l'historique du modèle d'en face le dit aussi
            self._historiser(t, "modification", avant, self._etat(t))

    def _renommer_propriete(self, tid: str, cle: str, nom: str, essai: bool = False) -> None:
        """Le nom d'une propriété déclarée sur ce modèle (Kothor, 19/12). Un champ : son libellé (le code et les
        valeurs ne changent pas). Un lien : son nom de ce côté (le code et les liens des fiches ne changent pas) ;
        jamais deux propriétés du même nom. ``essai`` : seulement les refus, rien d'écrit."""
        from omnipotent import modeles
        nom = " ".join(str(nom or "").split())
        if not nom:
            raise ErreurEdition("donner un nom à la propriété")
        ailleurs = "n'est pas déclarée sur ce modèle : la renommer sur le modèle qui la déclare"
        if cle.startswith(modeles.CHAMP):
            code = cle[len(modeles.CHAMP):]
            r = self.cx.execute("SELECT id, libelle FROM champ WHERE type_id = ? AND code = ? COLLATE NOCASE "
                                "AND objet_id IS NULL", (tid, code)).fetchone()
            if not r:
                raise ErreurEdition(f"« {code} » {ailleurs}")
            if _simple(nom) != _simple(r[1]):
                self._verifier_nom_libre(tid, nom, sauf=r[1])
            if not essai:
                self.cx.execute("UPDATE champ SET libelle = ? WHERE id = ?", (nom, r[0]))
            return
        try:
            tr, sens = modeles.lire_cle(self.cx, cle)
        except modeles.ErreurModele as e:
            raise ErreurEdition(str(e)) from None
        if tr.startswith("#") or not self.cx.execute(
                "SELECT 1 FROM regle_lien WHERE type_id = ? AND type_relation_id = ? AND sens = ? AND regle != 'interdit'",
                (tid, tr, sens)).fetchone():
            raise ErreurEdition(f"« {cle} » {ailleurs}")
        lib, inv, sym = self.cx.execute("SELECT libelle, libelle_inverse, symetrique FROM type_relation WHERE id = ?",
                                        (tr,)).fetchone()
        ici, autre = (lib, None) if sym else ((lib, inv) if sens == "sortant" else (inv, lib))
        if _simple(nom) != _simple(ici or ""):
            if autre and _simple(nom) == _simple(autre):
                raise ErreurEdition(f"« {nom} » est déjà son nom sur l'autre fiche : pour un lien symétrique, mettre "
                                    "ce nom dans la colonne Origine")
            self._verifier_nom_libre(tid, nom, sauf=ici)
            self._verifier_nom_de_lien(nom, tr)
        if not essai:
            colonne = "libelle" if sym or sens == "sortant" else "libelle_inverse"
            self.cx.execute(f"UPDATE type_relation SET {colonne} = ? WHERE id = ?", (nom, tr))

    def refus_renommer(self, type_code: str, cle: str, nom: str) -> str:
        """Lecture seule, pendant la frappe : pourquoi ce nouveau nom de propriété serait refusé (vide : accepté)."""
        try:
            self._renommer_propriete(resoudre_type(self.cx, type_code), cle, nom, essai=True)
        except ErreurEdition as e:
            return str(e)
        return ""

    def refus_changer_revers(self, type_code: str, cle: str, nom: str) -> str:
        """Lecture seule, pendant la frappe : pourquoi ce nom sur l'autre fiche serait refusé (vide : accepté)."""
        try:
            self._changer_revers(resoudre_type(self.cx, type_code), cle, nom, essai=True)
        except ErreurEdition as e:
            return str(e)
        return ""

# Nombre d'une propriété (Kothor, 18/12) : (règle, au plus). Un texte, un nombre, une date : « 0 ou 1 » ou
# « exactement 1 » ; une case à cocher : rien (une case vide veut dire « non »).
NOMBRES = {"0-1": ("facultatif", 1), "1": ("obligatoire", 1), "0+": ("facultatif", None), "1+": ("obligatoire", None)}
