"""Écritures sur les modèles : règles des liens, limites, encart, création et rangement des modèles, axes repris."""

import json
import uuid

from omnipotent import familles, modeles, ordre_modele, proprietes_calculees
from omnipotent.edition.commun import (
    INCHANGE,
    ErreurEdition,
    nom_principal,
    resoudre_type,
)

AXE_TAGS = "tags"  # l'axe où se rangent les tags créés depuis la page d'un modèle (les tags sont à plat)
NOUVEAU_TAG = "nouveau:"  # dans les tags d'un « Enregistrer » : un tag créé dans le même enregistrement


class EcrireModeles:
    """Partie de ``Edition`` : les modèles."""

    def regler_lien(self, type_code: str, lien: str, regle: str | None) -> str:
        """Pose la règle d'un lien dans le modèle d'un type : « obligatoire », « facultatif », « interdit », ou
        None pour revenir à la règle héritée du type parent. ``lien`` : code du type de relation, précédé de
        « ~ » si les fiches du type en sont la cible. Inscrit dans l'historique de la fiche du type."""
        return self.regler_liens(type_code, {lien: regle})

    def regler_liens(self, type_code: str, regles: dict[str, str | None]) -> str:
        """Plusieurs règles d'un même type à la fois (une seule ligne d'historique). Clés : codes de lien, ou
        « axe:code » (classement), « champ:code » (champ)."""
        def faire() -> str:
            try:
                tid = modeles._type_id(self.cx, type_code)
                a_poser = {}
                for lien, regle in regles.items():
                    if regle is not None and regle not in modeles.REGLES:
                        raise ErreurEdition(f"règle inconnue : « {regle} » (au choix : {', '.join(modeles.REGLES)})")
                    a_poser[modeles.lire_cle(self.cx, lien)] = regle
            except modeles.ErreurModele as e:
                raise ErreurEdition(str(e)) from None
            types, propres = modeles._types(self.cx), modeles._regles_propres(self.cx)
            for lien, regle in regles.items():
                self._verifier_verrou(tid, lien, regle)
                self._verifier_speciale_imposee(tid, lien, regle=regle)
                self._jamais_interdite(lien, regle)
                self._verifier_pas_dans_un_calcul(tid, lien, regle)
                imp = modeles.imposee(types, propres, tid, modeles.lire_cle(self.cx, lien))
                if regle is not None and imp and regle != imp[0]:
                    raise ErreurEdition(
                        f"« {modeles.libelle_lien(self.cx, lien)} » est {imp[0]} pour « {types[imp[1]]['code']} » : "
                        f"un sous-modèle ne peut pas l'assouplir (à changer sur « {types[imp[1]]['code']} »)")
            avant = self._etat(tid)
            for k, regle in a_poser.items():
                self._ecrire_regle(tid, k, regle)
            apres = self._etat(tid)
            if apres != avant:
                self._historiser(tid, "modification", avant, apres)
            self._retirer_conflits(tid)
            return tid
        return self._transaction(faire)

    def _verifier_pas_dans_un_calcul(self, tid: str, cle: str, regle: str | None) -> None:
        """Un lien dont un calcul se sert (Naissance, pour Lieu de naissance) ne se retire pas du modèle qui le déclare
        (Kothor, 20/12, PR 8) : le calcul n'aurait plus rien à lire."""
        if regle not in (None, "interdit"):
            return
        k = modeles.lire_cle(self.cx, cle)
        if k[0].startswith("#") or k[1] != "sortant" or k not in modeles._regles_propres(self.cx).get(tid, {}):
            return
        code = self.cx.execute("SELECT code FROM type_relation WHERE id = ?", (k[0],)).fetchone()[0]
        calculs = proprietes_calculees.qui_lisent(self.cx, code)
        if calculs:
            raise ErreurEdition(f"« {modeles.libelle_lien(self.cx, code)} » sert au calcul de "
                                + ", ".join(f"« {c} »" for c in calculs) + " : on ne peut pas la retirer")

    def _jamais_interdite(self, cle: str, regle: str | None) -> None:
        """Une propriété (champ) déclarée est « exactement 1 » (obligatoire) ou « 0 ou 1 » (facultative, Kothor
        18/12), jamais interdite. Pour l'enlever : ``retirer_propriete``."""
        if regle == "interdit" and modeles.lire_cle(self.cx, cle)[0] == "#champ":
            raise ErreurEdition(f"« {modeles.libelle_lien(self.cx, cle)} » est une propriété : jamais interdite "
                                "(pour l'enlever, la retirer du modèle qui la déclare)")

    def _verifier_speciale_imposee(self, tid: str, cle: str, regle: str | None = "facultatif",
                                   maximum: int | None = 1) -> None:
        """Le début et la fin de vie d'une Entité (Naissance, Apparition, Début…, Kothor 20/12) : la propriété de ce
        rôle qu'un modèle déclare est imposée par la famille ; elle ne se retire pas et en vaut au plus une."""
        from omnipotent import speciales
        famille = familles.famille(self.cx, tid)
        tr, sens = modeles.lire_cle(self.cx, cle)
        role = speciales.roles(self.cx).get(tr)
        if sens != "sortant" or role not in speciales.ROLES_IMPOSES.get(famille, ()):
            return
        types, propres = modeles._types(self.cx), modeles._regles_propres(self.cx)
        actuelle, ou = modeles._effective(types, propres, tid, (tr, sens))
        if ou is None:  # déclarée aussi par une simple limite (« 0 ou 1 » sans règle écrite)
            asc = modeles._ascendance(types, tid)
            ou = self.cx.execute(
                f"SELECT 1 FROM limite_propriete WHERE nature = 'lien' AND code = ? AND sens = ? "
                f"AND type_id IN ({','.join('?' * len(asc))})", (tr, sens, *asc)).fetchone()
        if ou is None or actuelle == "interdit":
            return  # pas déclarée ici : ce n'est pas le début (ou la fin) de ce modèle
        s = speciales.PAR_ROLE[role]
        if regle == "interdit" or maximum is None or maximum > 1:
            raise ErreurEdition(f"« {modeles.libelle_lien(self.cx, cle)} » est la spéciale « {s['libelle']} » que la "
                                f"famille {familles.LIBELLES[famille]} impose : au plus 1, jamais retirée")
        if regle is None:
            parent = types[tid]["parent"]
            if not parent or modeles._effective(types, propres, parent, (tr, sens))[1] is None:
                raise ErreurEdition(f"« {modeles.libelle_lien(self.cx, cle)} » est la spéciale « {s['libelle']} » que "
                                    f"la famille {familles.LIBELLES[famille]} impose : elle ne se retire pas")

    def _verifier_verrou(self, tid: str, cle: str, regle: str | None) -> None:
        """Refuse de changer une règle imposée par la famille du modèle (``modeles.regles_de_famille``) :
        retirer une règle écrite (``None``) ou redonner la même reste permis."""
        famille, verrou = modeles.verrouillees(self.cx, tid)
        k = modeles.lire_cle(self.cx, cle)
        if regle is not None and k in verrou and verrou[k] != regle:
            raise ErreurEdition(
                f"« {modeles.libelle_lien(self.cx, cle)} » est {verrou[k]} pour tout modèle de la famille "
                f"{familles.LIBELLES[famille]} : règle verrouillée (pour la changer, ranger le modèle dans une "
                "autre famille)")

    def limiter(self, type_code: str, limites: dict[str, int | None] | None = None,
                minimums: dict[str, int | None] | None = None) -> str:
        """Bornes du modèle d'un type, par propriété (clés comme pour les règles : « code », « ~code »,
        « axe:code », « champ:code ») :

        - ``limites`` : « au plus N » ({propriété: N, ou None : pas de limite propre, donc infinie ou celle du
          parent}). Un sous-modèle peut seulement la baisser ; elle ne peut pas être sous le minimum.
        - ``minimums`` : « au moins N ». 0 rend la propriété facultative, 1 obligatoire ; 2 ou plus la rend
          obligatoire et garde le nombre. None : plus de minimum propre. Un sous-modèle peut seulement le monter.

        Les bornes des sous-modèles devenues inutiles sont retirées. Une ligne d'historique sur la fiche du modèle."""
        def faire() -> str:
            libelle = lambda cle: modeles.libelle_lien(self.cx, cle)
            entier = lambda cle, n, plus_petit: (
                isinstance(n, int) and not isinstance(n, bool) and n >= plus_petit) or self._refuser(
                f"« {libelle(cle)} » : un nombre entier, {plus_petit} ou plus (reçu « {n} »)")
            try:
                tid = modeles._type_id(self.cx, type_code)
                types, propres = modeles._types(self.cx), modeles._regles_propres(self.cx)
                maxis, minis = modeles._limites_propres(self.cx), modeles._limites_propres(self.cx, "minimum")
                regles, mins, maxs = {}, {}, {}
                for cle, n in (minimums or {}).items():
                    k = modeles.lire_cle(self.cx, cle)
                    if n is None:
                        mins[k] = None
                        continue
                    entier(cle, n, 0)
                    voulue = "obligatoire" if n >= 1 else "facultatif"
                    actuelle = modeles._effective(types, propres, tid, k)[0]
                    if not (n == 0 and actuelle == "interdit"):
                        self._verifier_verrou(tid, cle, voulue)
                    self._jamais_interdite(cle, voulue)
                    imp = modeles.imposee(types, propres, tid, k)
                    if n == 0 and actuelle == "interdit":
                        voulue = "interdit"  # au moins 0 : rien ne change pour une propriété interdite
                    if imp and imp[0] != voulue:
                        raise ErreurEdition(f"« {libelle(cle)} » est {imp[0]} pour « {types[imp[1]]['code']} » : "
                                            "un sous-modèle peut seulement durcir (à changer sur ce modèle-là)")
                    if voulue != actuelle:
                        regles[k] = voulue
                    plancher, ou = modeles._minimum(types, propres, minis, types[tid]["parent"], k)
                    if n < plancher:
                        raise ErreurEdition(f"« {libelle(cle)} » : au moins {plancher} pour « {types[ou]['code']} » : "
                                            "un sous-modèle peut seulement monter ce minimum")
                    mins[k] = n if n >= 2 and n > plancher else None
                for cle, n in (limites or {}).items():
                    k = modeles.lire_cle(self.cx, cle)
                    if n is None or n > 1:
                        self._verifier_speciale_imposee(tid, cle, maximum=n)
                    if n is not None:
                        entier(cle, n, 1)
                        cap, ou = modeles.limite_imposee(types, maxis, tid, k)
                        if cap is not None and n > cap:
                            raise ErreurEdition(
                                f"« {libelle(cle)} » : au plus {cap} pour « {types[ou]['code']} » : un sous-modèle "
                                f"peut seulement baisser cette limite (à changer sur « {types[ou]['code']} »)")
                    maxs[k] = n
            except modeles.ErreurModele as e:
                raise ErreurEdition(str(e)) from None
            avant = self._etat(tid)
            for k, regle in regles.items():
                self._ecrire_regle(tid, k, regle)
            for k, n in mins.items():
                self._ecrire_limite(tid, k, "minimum", n)
            for k, n in maxs.items():
                self._ecrire_limite(tid, k, "maximum", n)
            types, propres = modeles._types(self.cx), modeles._regles_propres(self.cx)
            maxis, minis = modeles._limites_propres(self.cx), modeles._limites_propres(self.cx, "minimum")
            for k in set(mins) | set(maxs):  # au plus ≥ au moins, une fois tout posé (sinon tout est annulé)
                mini = modeles._minimum(types, propres, minis, tid, k)[0]
                maxi = modeles._limite(types, maxis, tid, k)[0]
                if maxi is not None and maxi < mini:
                    cle = modeles.texte_cle(modeles._types_relation(self.cx), k)
                    raise ErreurEdition(f"« {libelle(cle)} » : au plus {maxi} mais au moins {mini} : impossible")
            apres = self._etat(tid)
            if apres != avant:
                self._historiser(tid, "modification", avant, apres)
            self._retirer_conflits(tid)
            return tid
        return self._transaction(faire)

    @staticmethod

    def _refuser(message: str):
        raise ErreurEdition(message)

    def _ecrire_limite(self, tid: str, k: tuple, borne: str, n: int | None) -> None:
        """Pose (ou retire, ``n`` None) une borne, « maximum » ou « minimum », sans toucher à l'autre."""
        assert borne in ("maximum", "minimum")
        nature, code, sens = modeles._ligne_limite(k)
        cle = (tid, nature, code, sens)
        self.cx.execute("INSERT OR IGNORE INTO limite_propriete (type_id, nature, code, sens) VALUES (?,?,?,?)", cle)
        self.cx.execute(f"UPDATE limite_propriete SET {borne}=? WHERE type_id=? AND nature=? AND code=? AND sens=?",
                        (n, *cle))
        self.cx.execute("DELETE FROM limite_propriete WHERE type_id=? AND nature=? AND code=? AND sens=? "
                        "AND maximum IS NULL AND minimum IS NULL", cle)

    def regler_encart(self, type_code: str, lignes: list | None) -> str:
        """L'encart d'un modèle : les propriétés qui vont dans l'encart de ses fiches, dans l'ordre (clés comme
        pour les règles, ou {cle, libelle}). None : le modèle reprend l'encart de son parent. Une ligne
        d'historique sur la fiche du modèle."""
        def faire() -> str:
            try:
                tid = modeles._type_id(self.cx, type_code)
                if lignes is None:
                    if not modeles._types(self.cx)[tid]["parent"]:
                        raise ErreurEdition("un modèle racine n'a pas de parent dont reprendre l'encart")
                    texte = None
                else:
                    texte = json.dumps(modeles.nouvel_encart(self.cx, tid, lignes), ensure_ascii=False)
            except modeles.ErreurModele as e:
                raise ErreurEdition(str(e)) from None
            avant = self._etat(tid)
            self.cx.execute("UPDATE type SET encart=? WHERE objet_id=?", (texte, tid))
            apres = self._etat(tid)
            if apres != avant:
                self._historiser(tid, "modification", avant, apres)
            return tid
        return self._transaction(faire)

    def regler_ordre(self, type_code: str, cles: list[str] | None) -> str:
        """L'ordre des propriétés du modèle dans ses blocs (clés, voir ``ordre_modele``). None : le modèle
        reprend l'ordre de son parent. Une ligne d'historique sur la fiche du modèle."""
        def faire() -> str:
            try:
                tid = modeles._type_id(self.cx, type_code)
                valeur = ordre_modele.texte(cles)
            except (modeles.ErreurModele, ordre_modele.ErreurOrdre) as e:
                raise ErreurEdition(str(e)) from None
            avant = self._etat(tid)
            self.cx.execute("UPDATE type SET ordre=? WHERE objet_id=?", (valeur, tid))
            apres = self._etat(tid)
            if apres != avant:
                self._historiser(tid, "modification", avant, apres)
            return tid
        return self._transaction(faire)

    def enregistrer_modele(self, type_code: str, regles: dict[str, str | None] | None = None,
                           encart: list | None | object = INCHANGE, limites: dict[str, int | None] | None = None,
                           minimums: dict[str, int | None] | None = None, ordre: list | None | object = INCHANGE,
                           tags_: dict[str, str | None] | None = None, proprietes: list[dict] | None = None,
                           retirer: list[str] | None = None, cibles: dict[str, list[str] | None] | None = None,
                           nouveaux_tags: list[dict] | None = None, valeurs: dict[str, str | None] | None = None,
                           revers: dict[str, str] | None = None, noms: dict[str, str] | None = None,
                           fiches: dict[str, list[str]] | None = None, choix: dict[str, dict] | None = None,
                           calculs: dict[str, dict] | None = None) -> str:
        """Tout ce qu'un « Enregistrer » de l'écran des modèles envoie, appliqué d'un bloc : les règles d'abord
        (une propriété qu'on autorise peut alors entrer dans l'encart), puis les bornes « au plus » / « au moins »
        (voir ``limiter``), les tags ({id ou « axe:terme »: « obligatoire » | None}, ``regler_tags_modele``),
        puis l'encart (None : reprendre celui du
        parent ; ``INCHANGE`` : ne pas y toucher). Avant tout : les propriétés nouvelles (``proprietes`` :
        [{« nom », « type »}], déclarées sur ce modèle) et celles qu'il ne déclare plus (``retirer`` :
        [« champ:code »]), puis le filtre des propriétés de lien (``cibles``, voir ``regler_cibles``) et leur double type
        (``valeurs`` : {clé de lien : « date », « nombre », « texte », ou None pour l'enlever}) ; les tags nouveaux
        (``nouveaux_tags`` : [{« nom »}], créés puis posés là où ``tags_`` dit « nouveau:Nom ») ; le nom sur l'autre fiche
        des propriétés « fiches » (``revers`` : {clé : nom}, vide : lien simple ; ``_changer_revers``) ; les
        propriétés déclarées ici renommées (``noms`` : {clé : nom}, ``_renommer_propriete``) ; les valeurs qui
        acceptent aussi une fiche (``fiches`` : {« champ:code » : [modèles]}, ``_ajouter_fiches``) ; les options des propriétés
        choix (``choix`` : {« champ:code » : {« options » : [...], « multiple » : oui / non}}, ``_regler_choix``) ; les propriétés
        calculées déclarées ici qui changent (``calculs`` : {« sorte:code » : {« recette », « entrees » (noms),
        « tags_calcul » (ids)}}, ``_modifier_calcul``). Si une partie échoue, rien
        n'est gardé. Une seule ligne d'historique sur la fiche du modèle."""
        def faire() -> str:
            if not regles and not limites and not minimums and not tags_ and encart is INCHANGE and ordre is INCHANGE \
                    and not proprietes and not retirer and not cibles and not nouveaux_tags and not valeurs \
                    and not revers and not noms \
                    and not fiches and not choix and not calculs:
                raise ErreurEdition("rien à enregistrer")
            self._regroupees = {}
            try:
                tid = None
                if proprietes or retirer or revers or noms or fiches or choix or calculs:
                    tid = resoudre_type(self.cx, type_code)
                    avant = self._etat(tid)
                    for p in proprietes or []:
                        self._declarer_propriete(type_code, tid, p)
                    for cle, refs in (fiches or {}).items():  # une valeur qui accepte aussi une fiche
                        if not cle.startswith(modeles.CHAMP):
                            raise ErreurEdition(f"« {cle} » : seule une propriété texte, nombre ou date accepte une fiche")
                        self._ajouter_fiches(type_code, tid, cle[len(modeles.CHAMP):], refs)
                    for cle, d in (choix or {}).items():  # options d'une propriété choix, une ou plusieurs
                        if not cle.startswith(modeles.CHAMP):
                            raise ErreurEdition(f"« {cle} » n'est pas une propriété choix")
                        self._regler_choix(tid, cle[len(modeles.CHAMP):], d.get("options"), d.get("multiple"))
                    for cle, d in (calculs or {}).items():  # un calcul déclaré ici qui change (Kothor, 21/12)
                        if not cle.startswith(modeles.SORTE):
                            raise ErreurEdition(f"« {cle} » n'est pas une propriété calculée")
                        self._modifier_calcul(type_code, cle[len(modeles.SORTE):], d.get("recette") or "",
                                              d.get("entrees") or [], d.get("tags_calcul") or [])
                    for cle, nom in (noms or {}).items():
                        self._renommer_propriete(tid, cle, nom)
                    for cle, nom in (revers or {}).items():
                        self._changer_revers(tid, cle, nom)
                    for cle in retirer or []:
                        if cle.startswith(modeles.SORTE):  # une propriété calculée déclarée ici
                            self._retirer_calcul(tid, cle[len(modeles.SORTE):])
                            continue
                        if not cle.startswith(modeles.CHAMP):
                            raise ErreurEdition(f"seule une propriété se retire du modèle (« {cle} » refusé)")
                        self._retirer_propriete(tid, cle[len(modeles.CHAMP):])
                    self._historiser(tid, "modification", avant, self._etat(tid))
                if regles:
                    tid = self.regler_liens(type_code, regles)
                    self._nettoyer_doubles(tid)  # un lien retiré emporte sa valeur de double type
                if limites or minimums:
                    tid = self.limiter(type_code, limites or {}, minimums or {})
                if cibles:
                    tid = self.regler_cibles(type_code, cibles)
                if valeurs:
                    tid = self.regler_valeurs(type_code, valeurs)
                if nouveaux_tags:
                    crees = {}
                    for n in nouveaux_tags:
                        nom = " ".join(str(n.get("nom") or "").split())
                        crees[NOUVEAU_TAG + nom] = self._creer_tag_a_plat(nom)
                    poses = {crees.get(" ".join(k.split()) if k.startswith(NOUVEAU_TAG) else k, k): v
                             for k, v in (tags_ or {}).items()}
                    if any(k.startswith(NOUVEAU_TAG) for k in poses):
                        raise ErreurEdition("un tag nouveau posé sur le modèle n'a pas été créé")
                else:
                    poses = tags_
                if poses:
                    tid = self.regler_tags_modele(type_code, poses)
                if encart is not INCHANGE:
                    tid = self.regler_encart(type_code, encart)
                if ordre is not INCHANGE:
                    tid = self.regler_ordre(type_code, ordre)
            finally:
                self._regroupees = None
            return tid
        return self._transaction(faire)

    def _creer_tag_a_plat(self, nom: str, definition: str | None = None) -> str:
        """Un nouveau tag (page d'un modèle, fiche, « + Nouveau tag »). Les tags sont à plat (Kothor, 17/12), mais un
        terme est rangé dans un axe : celui-ci, « Tags » (AXE_TAGS), créé au besoin, ne se montre nulle part."""
        if not nom:
            raise ErreurEdition("le nom du tag est obligatoire")
        existe = self.cx.execute("SELECT 1 FROM axe WHERE code = ?", (AXE_TAGS,)).fetchone()
        return self.creer_terme(AXE_TAGS, nom, definition=definition, nouvel_axe=None if existe else "Tags")

    def _ecrire_regle(self, tid: str, k: tuple, regle: str | None) -> None:
        tr, sens = k
        if tr == "#champ":  # une propriété : obligatoire dès qu'elle est déclarée ; « 0 ou 1 » s'écrit (Kothor, 18/12)
            self.cx.execute("DELETE FROM regle_propriete WHERE type_id=? AND nature='champ' AND code=?", (tid, sens))
            declaree = self.cx.execute("SELECT 1 FROM champ WHERE type_id=? AND code=? AND objet_id IS NULL",
                                       (tid, sens)).fetchone()
            if regle == "facultatif" or (regle == "obligatoire" and not declaree):
                self.cx.execute("INSERT INTO regle_propriete (type_id, nature, code, regle) VALUES (?,?,?,?)",
                                (tid, "champ", sens, regle))
            return
        # Un lien « 0 ou plus » (facultatif) s'écrit : c'est le déclarer sur ce modèle (Kothor, 18/12 : ce qui n'est
        # pas déclaré n'est pas prévu). Un classement facultatif n'apprend rien : il ne s'écrit pas.
        if regle == modeles.PAR_DEFAUT and tr.startswith("#"):
            regle = None
        if tr.startswith("#"):  # classement (« #axe », code)
            self.cx.execute("DELETE FROM regle_propriete WHERE type_id=? AND nature=? AND code=?", (tid, tr[1:], sens))
            if regle is not None:
                self.cx.execute("INSERT INTO regle_propriete (type_id, nature, code, regle) VALUES (?,?,?,?)",
                                (tid, tr[1:], sens, regle))
            return
        self.cx.execute("DELETE FROM regle_lien WHERE type_id=? AND type_relation_id=? AND sens=?", (tid, tr, sens))
        if regle is not None:
            self.cx.execute("INSERT INTO regle_lien (type_id, type_relation_id, sens, regle) VALUES (?,?,?,?)",
                            (tid, tr, sens, regle))

    def _retirer_conflits(self, tid: str) -> None:
        """Retire, sur ``tid`` et ses sous-modèles, les règles qu'un parent rend impossibles (il a durci la
        règle, ou le modèle a été rangé ailleurs) : le sous-modèle reprend la règle imposée."""
        par_modele: dict[str, list[tuple]] = {}
        for t, k in modeles.regles_en_conflit(self.cx, tid):
            par_modele.setdefault(t, []).append(("regle", k))
        for t, k, borne in modeles.limites_en_conflit(self.cx, tid):  # borne devenue inutile
            par_modele.setdefault(t, []).append((borne, k))
        for t, cles in par_modele.items():
            avant = self._etat(t)
            for quoi, k in cles:
                if quoi == "regle":
                    self._ecrire_regle(t, k, None)
                else:
                    self._ecrire_limite(t, k, quoi, None)
            self._historiser(t, "modification", avant, self._etat(t))

    def creer_modele(self, nom: str, parent: str | None = None, note: str | None = None,
                     famille: str | None = None, nom_unique: bool = True) -> str:
        """Nouveau modèle (un type de fiche), sous ``parent`` s'il est donné : il en hérite toutes les règles et
        la famille. ``famille`` (Événement, Entité, Article) : celle d'un modèle racine ; sous un parent, elle
        doit être la sienne (on n'hérite qu'au sein de sa famille). Son code est son nom. Renvoie l'identifiant
        de sa fiche. Son tag porte son nom : aucun autre tag ne doit le porter (``nom_unique`` = False seulement pour
        ``modele --reprendre-axe``, qui change un terme en modèle du même nom)."""
        def faire() -> str:
            code = " ".join(nom.split())
            if not code:
                raise ErreurEdition("le nom du modèle est obligatoire")
            if self.cx.execute("SELECT 1 FROM type WHERE code = ? COLLATE NOCASE", (code,)).fetchone():
                raise ErreurEdition(f"le modèle « {code} » existe déjà")
            if nom_unique:
                self._verifier_nom_de_tag(code)
            parent_id = modeles._type_id(self.cx, parent) if parent else None
            voulue = self._lire_famille(famille)
            if parent_id and voulue and voulue != familles.famille(self.cx, parent_id):
                raise ErreurEdition(self._autre_famille(code, voulue, parent_id))
            o = f"type:{code}"
            if self.cx.execute("SELECT 1 FROM objet WHERE id=?", (o,)).fetchone():
                o = f"type:{uuid.uuid4()}"
            self.cx.execute("INSERT INTO objet (id, type_id) VALUES (?, 'type:Type')", (o,))
            self.cx.execute("INSERT INTO nom (objet_id, texte) VALUES (?,?)", (o, code))
            if note:
                self.cx.execute("INSERT INTO note (objet_id, markdown) VALUES (?,?)", (o, note))
            self.cx.execute("INSERT INTO type (objet_id, code, parent_id, famille) VALUES (?,?,?,?)",
                            (o, code, parent_id, None if parent_id else voulue))
            self._tag_du_modele(o)  # son propre tag, donné d'office à lui et à ses héritiers (Kothor, 16/12)
            self._rafraichir_recherche(o)
            self._historiser(o, "création", None, self._etat(o))
            return o
        return self._transaction(faire)

    @staticmethod
    def _lire_famille(famille: str | None) -> str | None:
        if famille is None or not famille.strip():
            return None
        try:
            return familles.lire(famille)
        except familles.ErreurFamille as e:
            raise ErreurEdition(str(e)) from None

    def _autre_famille(self, code: str, voulue: str, parent_id: str) -> str:
        parent = modeles._types(self.cx)[parent_id]["code"]
        return (f"« {parent} » est de la famille {familles.LIBELLES[familles.famille(self.cx, parent_id)]} : "
                f"on n'hérite qu'au sein de sa famille, « {code} » ({familles.LIBELLES[voulue]}) ne peut pas "
                f"être rangé dessous")

    def regler_famille(self, code: str, famille: str) -> str:
        """Change la famille d'un modèle racine (ses sous-modèles suivent). Un sous-modèle a celle de son parent :
        pour en changer, le ranger ailleurs (``deplacer_modele`` avec ``famille``)."""
        def faire() -> str:
            tid = modeles._type_id(self.cx, code)
            voulue = self._lire_famille(famille)
            if not voulue:
                raise ErreurEdition("préciser la famille : " + ", ".join(familles.LIBELLES.values()))
            parent_id = modeles._types(self.cx)[tid]["parent"]
            if parent_id:
                if voulue == familles.famille(self.cx, parent_id):
                    raise ErreurEdition("rien à modifier")
                raise ErreurEdition(self._autre_famille(code, voulue, parent_id)
                                    + " (le ranger ailleurs : --deplacer PARENT --famille F, ou racine)")
            avant = self._etat(tid)
            self.cx.execute("UPDATE type SET famille=? WHERE objet_id=?", (voulue, tid))
            apres = self._etat(tid)
            if apres == avant:
                raise ErreurEdition("rien à modifier")
            self._historiser(tid, "modification", avant, apres)
            return tid
        return self._transaction(faire)

    def regler_regroupe(self, code: str, oui: bool) -> str:
        """Un modèle racine qui ne fait que regrouper (Entité au-dessus de Faction, Personnage…) : le nom affiché,
        la recherche, les liens proposés et les champs créés à la volée suivent alors sa branche. Refusé pour un
        sous-modèle, ou pour un modèle qui a des fiches à lui."""
        def faire() -> str:
            tid = modeles._type_id(self.cx, code)
            if oui:
                if modeles._types(self.cx)[tid]["parent"]:
                    raise ErreurEdition(f"« {code} » est un sous-modèle : seul un modèle racine regroupe")
                n = self.cx.execute("SELECT count(*) FROM objet WHERE type_id = ? AND supprime_le IS NULL",
                                    (tid,)).fetchone()[0]
                if n:
                    raise ErreurEdition(f"« {code} » a {n} fiche{'s' if n > 1 else ''} à lui : un modèle qui regroupe "
                                        "n'en a pas (les ranger d'abord dans un sous-modèle)")
            avant = self._etat(tid)
            self.cx.execute("UPDATE type SET regroupe=? WHERE objet_id=?", (1 if oui else None, tid))
            apres = self._etat(tid)
            if apres == avant:
                raise ErreurEdition("rien à modifier")
            self._historiser(tid, "modification", avant, apres)
            return tid
        return self._transaction(faire)

    def deplacer_modele(self, code: str, parent: str | None, famille: str | None = None) -> str:
        """Range un modèle sous un autre (``parent``), ou à la racine (None). Refuse de le ranger sous lui-même
        ou sous un de ses sous-modèles.

        On n'hérite qu'au sein de sa famille : ranger un modèle sous un parent d'une autre famille change sa
        famille (et celle de ses sous-modèles), ce qui doit être demandé (``famille``) ; à la racine, ``famille``
        change aussi la sienne. Rien de ce qui s'appliquait au modèle ne se perd : les champs, règles, limites
        et l'encart qu'il tenait de ses anciens parents et que les nouveaux n'ont pas sont recopiés sur lui
        (les champs des fiches suivent : même champ du nouveau parent s'il en a un, sinon copie sur le
        modèle)."""
        def faire() -> str:
            types = modeles._types(self.cx)
            tid = modeles._type_id(self.cx, code)
            parent_id = modeles._type_id(self.cx, parent) if parent else None
            if parent_id and parent_id in modeles._descendance(types, tid):
                raise ErreurEdition(f"« {parent} » est « {code} » ou un de ses sous-modèles")
            avant_famille = familles.famille(self.cx, tid)
            voulue = self._lire_famille(famille)
            if parent_id:
                du_parent = familles.famille(self.cx, parent_id)
                if voulue and voulue != du_parent:
                    raise ErreurEdition(self._autre_famille(code, voulue, parent_id))
                if du_parent != avant_famille and not voulue:
                    raise ErreurEdition(
                        f"« {code} » est de la famille {familles.LIBELLES[avant_famille]}, « {parent} » de la famille "
                        f"{familles.LIBELLES[du_parent]} : on n'hérite qu'au sein de sa famille (pour changer sa "
                        f"famille, le demander : --famille {familles.LIBELLES[du_parent]})")
            ancienne = modeles._ascendance(types, tid)
            avant = self._etat(tid)
            self.cx.execute("UPDATE type SET parent_id=?, famille=? WHERE objet_id=?",
                            (parent_id, None if parent_id else (voulue or avant_famille), tid))
            for sous in modeles._descendance(types, tid)[1:]:  # la famille se pose sur la racine seulement
                self.cx.execute("UPDATE type SET famille=NULL WHERE objet_id=?", (sous,))
            self._garder_en_deplacant(tid, ancienne[1:])
            from omnipotent import tags
            self._retirer_tags_en_conflit(tid)  # rangé sous un modèle plus strict : il en prend les tags imposés
            for t in modeles._descendance(modeles._types(self.cx), tid):
                ecarts = tags.ecarts_modele(self.cx, t)
                if ecarts:
                    raise ErreurEdition(f"rangé là, « {modeles._types(self.cx)[t]['code']} » aurait des tags "
                                        f"incohérents : {', '.join(ecarts)}")
            apres = self._etat(tid)
            if apres == avant:
                raise ErreurEdition("rien à modifier")
            self._historiser(tid, "modification", avant, apres)
            self._retirer_conflits(tid)  # rangé sous un modèle plus strict : il en prend les règles imposées
            return tid
        return self._transaction(faire)

    def _garder_en_deplacant(self, tid: str, anciens: list[str]) -> None:
        """Après un déplacement de ``tid`` : recopie sur lui ce qu'il tenait de ses anciens parents ``anciens``
        et que sa nouvelle ascendance n'a pas (champs, règles, limites, encart)."""
        types = modeles._types(self.cx)
        nouvelle = modeles._ascendance(types, tid)
        perdus = [t for t in anciens if t not in nouvelle]
        if not perdus:
            return
        sous = modeles._descendance(types, tid)
        # champs : les valeurs des fiches du modèle (et de ses sous-modèles) suivent
        marques = ",".join("?" * len(nouvelle))
        for cid, code, nature in self.cx.execute(
                f"SELECT id, code, nature FROM champ WHERE type_id IN ({','.join('?' * len(perdus))}) "
                "AND objet_id IS NULL ORDER BY id", perdus).fetchall():
            r = self.cx.execute(f"SELECT id, nature FROM champ WHERE type_id IN ({marques}) AND code = ? "
                                "COLLATE NOCASE AND objet_id IS NULL", (*nouvelle, code)).fetchone()
            if r and r[1] != nature:
                raise ErreurEdition(f"le champ « {code} » est un {nature} dans l'ancien parent, un {r[1]} dans le "
                                    "nouveau")
            if r:
                nouveau = r[0]
            else:
                nouveau = f"champ:{types[tid]['code']}:{code}"
                self.cx.execute("INSERT INTO champ (id, type_id, code, libelle, nature, unite, obligatoire, multiple) "
                                "SELECT ?, ?, code, libelle, nature, unite, obligatoire, multiple FROM champ WHERE id=?",
                                (nouveau, tid, cid))
            self.cx.execute(f"UPDATE valeur SET champ_id=? WHERE champ_id=? AND objet_id IN (SELECT id FROM objet "
                            f"WHERE type_id IN ({','.join('?' * len(sous))}))", (nouveau, cid, *sous))
        # règles : celles qui s'appliquaient (ancienne ascendance) et que la nouvelle ne donne plus
        propres = modeles._regles_propres(self.cx)
        a_moi = propres.get(tid, {})
        anciennes = {k for t in perdus for k in propres.get(t, {})}
        avant_types = {**types, tid: {**types[tid], "parent": anciens[0] if anciens else None}}
        temps = set(modeles.regles_de_famille(self.cx, familles.EVENEMENT))  # la famille les donne déjà
        for k in anciennes:
            if k in a_moi or k in temps:
                continue
            ancienne_regle, _ = modeles._effective(avant_types, propres, tid, k)
            if modeles._effective(types, propres, tid, k)[0] != ancienne_regle:
                self._ecrire_regle(tid, k, ancienne_regle)
        for borne in ("maximum", "minimum"):
            limites = modeles._limites_propres(self.cx, borne)
            for k in {k for t in perdus for k in limites.get(t, {})} - set(limites.get(tid, {})):
                vieille = next(limites[t][k] for t in anciens if k in limites.get(t, {}))
                neuve = next((limites[t][k] for t in nouvelle[1:] if k in limites.get(t, {})), None)
                if neuve != vieille:
                    self._ecrire_limite(tid, k, borne, vieille)
        # propriétés calculées (Âge à la mort…) : celles des anciens parents
        effectives = proprietes_calculees.effectives(self.cx, tid)
        for t in perdus:
            for calcul, libelle in proprietes_calculees.propres(self.cx, t).items():
                if calcul not in effectives:
                    self.cx.execute("INSERT INTO propriete_calculee (type_id, calcul, libelle, recette, entrees, "
                                    "tags) SELECT ?, calcul, libelle, recette, entrees, tags FROM propriete_calculee "
                                    "WHERE type_id = ? AND calcul = ?", (tid, t, calcul))
                    effectives[calcul] = (libelle, tid)
        # tags : ceux que les anciens parents posaient
        from omnipotent import tags
        tags_propres = tags.propres(self.cx)
        a_moi_tags = tags_propres.get(tid, {})
        neufs = tags.du_modele(self.cx, tid, tags_propres)
        des_modeles = set(tags.tags_de_modeles(self.cx).values())  # réservés à leur branche : jamais recopiés
        for terme in {k for t in perdus for k in tags_propres.get(t, {})} - set(a_moi_tags) - des_modeles:
            vieille = next(tags_propres[t][terme] for t in anciens if terme in tags_propres.get(t, {}))
            if neufs.get(terme, ("facultatif",))[0] != vieille:
                self.cx.execute("INSERT INTO tag_modele (type_id, terme_id, regle) VALUES (?,?,?)",
                                (tid, terme, vieille))
        # encart : celui d'un ancien parent, si le modèle n'a pas le sien
        if modeles.encart_propre(self.cx, tid) is None:
            vieux = next((t for t in anciens if modeles.encart_propre(self.cx, t) is not None), None)
            if vieux and vieux in perdus and modeles.encart_effectif(self.cx, tid)[1] != vieux:
                self.cx.execute("UPDATE type SET encart=(SELECT encart FROM type WHERE objet_id=?) WHERE objet_id=?",
                                (vieux, tid))

    def reprendre_axe(self, axe: str, sous: str, remplace: list[str] = (), sauf: list[str] = (),
                      appliquer: bool = False) -> dict:
        """Les termes d'un axe qui disent ce qu'est une fiche (sortes d'événement, formes de faction…) deviennent
        des sous-modèles de ``sous`` (rangés comme les termes : un terme enfant sous son parent), et les fiches
        classées ainsi passent dans ce sous-modèle (leur classement dans l'axe est retiré : le modèle le dit).

        Une fiche ne change que si son modèle est ``sous`` ou un de ``remplace`` (« Événement ponctuel » : la
        forme de la date se lit dans ses dates) et qu'elle n'a qu'un terme de l'axe ; sinon elle garde son
        modèle et son classement (comptée dans le bilan), de même qu'une fiche qui dure sans date de fin (un
        événement prolongé encore en cours) quand le sous-modèle serait ponctuel. Les termes de ``sauf`` (« Autre ») ne deviennent pas
        des modèles et restent des classements. Le suffixe « (faction) » d'un terme est retiré du nom du modèle
        quand le modèle parent s'appelle ainsi. Sans ``appliquer`` : seulement le bilan, rien n'est écrit."""
        def faire() -> dict:
            r = self.cx.execute("SELECT id, code FROM axe WHERE code = ? COLLATE NOCASE", (axe,)).fetchone()
            if not r:
                raise ErreurEdition(f"axe inconnu : « {axe} »")
            axe_id = r[0]
            try:
                sous_id = modeles._type_id(self.cx, sous)
                accepte = {sous_id} | {modeles._type_id(self.cx, x) for x in remplace}
            except modeles.ErreurModele as e:
                raise ErreurEdition(str(e)) from None
            types = modeles._types(self.cx)
            famille = set(modeles._descendance(types, sous_id))
            par_code = {d["code"].casefold(): t for t, d in types.items()}
            exclus = {x.casefold() for x in sauf}
            suffixe = f" ({types[sous_id]['code'].casefold()})"
            termes = {t: (lib, parent, definition) for t, lib, parent, definition in self.cx.execute(
                "SELECT id, libelle, parent_id, definition FROM terme WHERE axe_id=?", (axe_id,))
                if lib.casefold() not in exclus}

            def code_de(t: str) -> str:
                lib = termes[t][0]
                return lib[:-len(suffixe)] if lib.casefold().endswith(suffixe) else lib

            # modèles : un par terme, sous le modèle du terme parent (s'il est repris), sinon sous ``sous``
            a_creer, conflits = [], []
            for t in sorted(termes, key=lambda x: termes[x][0].casefold()):
                code = code_de(t)
                existant = par_code.get(code.casefold())
                if existant and existant not in famille:
                    conflits.append(code)
                elif not existant:
                    a_creer.append(t)
            if conflits:
                raise ErreurEdition("ces noms sont déjà des modèles hors de « " + types[sous_id]["code"] + " » : "
                                    + ", ".join(conflits))

            def parent_de(t: str) -> str:
                p = termes[t][1]
                return code_de(p) if p in termes else types[sous_id]["code"]

            fiches: dict[str, dict] = {}
            for o, terme, type_id in self.cx.execute(
                    "SELECT c.objet_id, c.terme_id, o.type_id FROM classement c JOIN terme t ON t.id = c.terme_id "
                    "JOIN objet o ON o.id = c.objet_id WHERE t.axe_id = ?", (axe_id,)):
                f = fiches.setdefault(o, {"type": type_id, "termes": set()})
                f["termes"].add(terme)
            # une fiche qui dure sans date de fin (événement prolongé encore en cours) ne passe pas dans un
            # sous-modèle ponctuel : sa durée changerait (voir omnipotent/divergence.py)
            from omnipotent import divergence
            ponctuels = divergence._types_ponctuels(self.cx)
            vers_ponctuel = sous_id in ponctuels
            bornes = divergence.bornes(self.cx) if vers_ponctuel else {}
            deplacees: dict[str, list[str]] = {}
            multiples, hors, gardees, sans_fin = [], {}, {}, []
            for o, f in fiches.items():
                repris = f["termes"] & termes.keys()
                if not repris:
                    for t in f["termes"]:
                        lib = self.cx.execute("SELECT libelle FROM terme WHERE id=?", (t,)).fetchone()[0]
                        gardees[lib] = gardees.get(lib, 0) + 1
                elif len(repris) > 1:
                    multiples.append(o)
                elif f["type"] not in accepte:
                    code = types[f["type"]]["code"]
                    hors[code] = hors.get(code, 0) + 1
                elif vers_ponctuel and f["type"] not in ponctuels and bornes.get(o, (None, None))[1] is None:
                    sans_fin.append(o)
                else:
                    deplacees.setdefault(next(iter(repris)), []).append(o)
            bilan = {
                "axe": r[1], "sous": types[sous_id]["code"],
                "modeles_crees": [{"modele": code_de(t), "parent": parent_de(t)} for t in a_creer],
                "fiches_deplacees": {code_de(t): len(v) for t, v in sorted(deplacees.items(),
                                                                         key=lambda x: -len(x[1]))},
                "total_deplacees": sum(len(v) for v in deplacees.values()),
                "plusieurs_termes": [nom_principal(self.cx, o) for o in multiples[:50]],
                "total_plusieurs_termes": len(multiples),
                "autres_modeles": dict(sorted(hors.items(), key=lambda x: -x[1])),
                "durables_sans_fin": [nom_principal(self.cx, o) for o in sans_fin[:50]],
                "total_durables_sans_fin": len(sans_fin),
                "termes_gardes": gardees,
            }
            if not appliquer:
                return bilan
            restant = list(a_creer)
            while restant:  # les parents d'abord
                prets = [t for t in restant if termes[t][1] not in restant]
                if not prets:
                    raise ErreurEdition("les termes de l'axe forment une boucle")
                for t in prets:
                    lib, _, definition = termes[t]
                    note = f"Repris du classement « {lib} » ({r[1]})." + (f"\n\n{definition}" if definition else "")
                    self.creer_modele(code_de(t), parent_de(t), note, nom_unique=False)
                    restant.remove(t)
            types = modeles._types(self.cx)
            par_code = {d["code"].casefold(): t for t, d in types.items()}
            for t, objets in deplacees.items():
                cible = par_code[code_de(t).casefold()]
                for o in objets:
                    avant = self._etat(o)
                    self.cx.execute("UPDATE objet SET type_id=? WHERE id=?", (cible, o))
                    self.cx.execute("DELETE FROM classement WHERE objet_id=? AND terme_id=?", (o, t))
                    self._historiser(o, "modification", avant, self._etat(o))
            return bilan
        return self._transaction(faire)

    def deduire_regles(self, appliquer: bool = False) -> dict[str, dict[str, str]]:
        """Règles de départ déduites des fiches (voir ``modeles.deduire``), posées si ``appliquer``."""
        proposees = modeles.deduire(self.cx)
        if appliquer:
            for type_code, regles in proposees.items():
                self.regler_liens(type_code, regles)
        return proposees
