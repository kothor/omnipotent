"""Écritures sur les modèles : règles des liens, limites, encart, création et rangement des modèles, axes repris."""

import json
import uuid

from omnipotent import modeles
from omnipotent.edition.commun import (
    INCHANGE,
    ErreurEdition,
    nom_principal,
)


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

    def enregistrer_modele(self, type_code: str, regles: dict[str, str | None] | None = None,
                           encart: list | None | object = INCHANGE, limites: dict[str, int | None] | None = None,
                           minimums: dict[str, int | None] | None = None) -> str:
        """Tout ce qu'un « Enregistrer » de l'écran des modèles envoie, appliqué d'un bloc : les règles d'abord
        (une propriété qu'on autorise peut alors entrer dans l'encart), puis les bornes « au plus » / « au moins »
        (voir ``limiter``), puis l'encart (None : reprendre celui du
        parent ; ``INCHANGE`` : ne pas y toucher). Si une partie échoue, rien n'est gardé. Une seule ligne
        d'historique sur la fiche du modèle."""
        def faire() -> str:
            if not regles and not limites and not minimums and encart is INCHANGE:
                raise ErreurEdition("rien à enregistrer")
            self._regroupees = {}
            try:
                tid = None
                if regles:
                    tid = self.regler_liens(type_code, regles)
                if limites or minimums:
                    tid = self.limiter(type_code, limites or {}, minimums or {})
                if encart is not INCHANGE:
                    tid = self.regler_encart(type_code, encart)
            finally:
                self._regroupees = None
            return tid
        return self._transaction(faire)

    def _ecrire_regle(self, tid: str, k: tuple, regle: str | None) -> None:
        tr, sens = k
        if tr.startswith("#"):  # classement (« #axe », code) ou champ (« #champ », code)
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

    def creer_modele(self, nom: str, parent: str | None = None, note: str | None = None) -> str:
        """Nouveau modèle (un type de fiche), sous ``parent`` s'il est donné : il en hérite toutes les règles.
        Son code est son nom. Renvoie l'identifiant de sa fiche."""
        def faire() -> str:
            code = " ".join(nom.split())
            if not code:
                raise ErreurEdition("le nom du modèle est obligatoire")
            if self.cx.execute("SELECT 1 FROM type WHERE code = ? COLLATE NOCASE", (code,)).fetchone():
                raise ErreurEdition(f"le modèle « {code} » existe déjà")
            parent_id = modeles._type_id(self.cx, parent) if parent else None
            o = f"type:{code}"
            if self.cx.execute("SELECT 1 FROM objet WHERE id=?", (o,)).fetchone():
                o = f"type:{uuid.uuid4()}"
            self.cx.execute("INSERT INTO objet (id, type_id) VALUES (?, 'type:Type')", (o,))
            self.cx.execute("INSERT INTO nom (objet_id, texte) VALUES (?,?)", (o, code))
            if note:
                self.cx.execute("INSERT INTO note (objet_id, markdown) VALUES (?,?)", (o, note))
            self.cx.execute("INSERT INTO type (objet_id, code, parent_id) VALUES (?,?,?)", (o, code, parent_id))
            self._rafraichir_recherche(o)
            self._historiser(o, "création", None, self._etat(o))
            return o
        return self._transaction(faire)

    def deplacer_modele(self, code: str, parent: str | None) -> str:
        """Range un modèle sous un autre (``parent``), ou à la racine (None). Refuse de le ranger sous lui-même
        ou sous un de ses sous-modèles."""
        def faire() -> str:
            tid = modeles._type_id(self.cx, code)
            parent_id = modeles._type_id(self.cx, parent) if parent else None
            if parent_id and parent_id in modeles._descendance(modeles._types(self.cx), tid):
                raise ErreurEdition(f"« {parent} » est « {code} » ou un de ses sous-modèles")
            avant = self._etat(tid)
            self.cx.execute("UPDATE type SET parent_id=? WHERE objet_id=?", (parent_id, tid))
            apres = self._etat(tid)
            if apres == avant:
                raise ErreurEdition("rien à modifier")
            self._historiser(tid, "modification", avant, apres)
            self._retirer_conflits(tid)  # rangé sous un modèle plus strict : il en prend les règles imposées
            return tid
        return self._transaction(faire)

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
                    self.creer_modele(code_de(t), parent_de(t), note)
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
