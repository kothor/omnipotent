"""Écritures dans les catalogues : types de lien, champs, termes, lignes temporelles, calendriers."""

from omnipotent import calendriers, tags
from omnipotent.edition.commun import (
    INVERSE,
    NATURES_CHAMP,
    ROLES_TEMPS,
    ErreurEdition,
    _sous_types,
    ascendance,
    nom_principal,
    resoudre_type,
)
from omnipotent.edition.univers import (
    _terme_univers,
)
from omnipotent.organisation import AXE_UNIVERS, descendants


class EcrireCatalogue:
    """Partie de ``Edition`` : les catalogues."""

    def supprimer_type_relation(self, code: str) -> dict:
        """Retire du catalogue un type de lien qui ne sert à aucun lien (même sur une fiche à la corbeille), ni
        dans l'encart d'un modèle. Ses règles de modèles (obligatoire, interdit, « au plus N ») partent avec lui.
        Renvoie {"id", "regles"} (nombre de règles retirées)."""
        def faire() -> dict:
            r = self.cx.execute("SELECT id, code FROM type_relation WHERE code = ? COLLATE NOCASE",
                                (code.strip().removeprefix(INVERSE),)).fetchone()
            if not r:
                raise ErreurEdition(f"type de lien inconnu : « {code} » (liste : « types-relation »)")
            tid, code_ = r
            n = self.cx.execute("SELECT count(*) FROM relation WHERE type_relation_id=?", (tid,)).fetchone()[0]
            if n:
                raise ErreurEdition(f"« {code_} » sert encore à {n} lien(s) : les retirer ou les retyper d'abord "
                                    f"(« delier {code_} » + filtre, « retyper {code_} AUTRE »)")
            from omnipotent import proprietes_calculees
            calculs = proprietes_calculees.qui_lisent(self.cx, code_)
            if calculs:  # même sans lien : le calcul n'aurait plus rien à lire (Kothor, 21/12)
                raise ErreurEdition(f"« {code_} » sert au calcul de " + ", ".join(f"« {c} »" for c in calculs)
                                    + " : changer ou retirer le calcul d'abord")
            encarts = [x[0] for x in self.cx.execute(
                "SELECT t.code FROM type t WHERE t.encart IS NOT NULL AND (instr(t.encart, ?) OR instr(t.encart, ?))",
                (f'"{code_}"', f'"{INVERSE}{code_}"'))]
            if encarts:
                raise ErreurEdition(f"« {code_} » est dans l'encart de : {', '.join(encarts)} (l'en retirer d'abord)")
            regles = self.cx.execute("DELETE FROM regle_lien WHERE type_relation_id=?", (tid,)).rowcount
            regles += self.cx.execute("DELETE FROM limite_propriete WHERE nature='lien' AND code IN (?, ?)",
                                      (tid, code_)).rowcount
            self.cx.execute("DELETE FROM type_relation_admis WHERE type_relation_id=?", (tid,))
            self.cx.execute("DELETE FROM cible_lien WHERE type_relation_id=?", (tid,))
            self.cx.execute("DELETE FROM type_relation WHERE id=?", (tid,))
            return {"id": tid, "regles": regles}
        return self._transaction(faire)

    def role_type_relation(self, code: str, role: str | None) -> str:
        """Pose (ou retire, ``role`` vide ou « aucun ») le rôle d'un type de lien existant (``ROLES_TEMPS``) :
        « precedent » pour « Hérite de », « Scission de » (la frise en tire la lignée), « interlude »…"""
        def faire() -> str:
            role_ = None if role in (None, "", "aucun") else role
            if role_ is not None and role_ not in ROLES_TEMPS:
                raise ErreurEdition(f"rôle inconnu : « {role} » (au choix : {', '.join(ROLES_TEMPS)}, aucun)")
            r = self.cx.execute("SELECT id, code, symetrique FROM type_relation WHERE code = ? COLLATE NOCASE",
                                (code.strip().removeprefix(INVERSE),)).fetchone()
            if not r:
                raise ErreurEdition(f"type de lien inconnu : « {code} » (liste : « types-relation »)")
            if role_ and r[2]:
                raise ErreurEdition("un lien symétrique n'a pas de rôle (il n'a pas de sens)")
            self.cx.execute("UPDATE type_relation SET role_temps=? WHERE id=?", (role_, r[0]))
            return r[0]
        return self._transaction(faire)

    def creer_type_relation(self, code: str, libelle: str, inverse: str | None = None, symetrique: bool = False,
                            sans_reciproque: bool = False, role: str | None = None, nom_unique: bool = True) -> str:
        """Nouveau type de lien, rangé dans le catalogue (catalogues/type_relation.jsonl). ``inverse`` : son nom
        vu depuis la cible (« Membre de » pour « Membres ») ; un lien symétrique n'en a pas. ``role`` : rôle
        temporel (``ROLES_TEMPS``) : « debut » pour un lien vers l'événement qui commence la fiche (naissance,
        apparition, début d'un événement prolongé), qui la date ; « fin » pour celui qui la termine…"""
        def faire() -> str:
            if role is not None and role not in ROLES_TEMPS:
                raise ErreurEdition(f"rôle inconnu : « {role} » (au choix : {', '.join(ROLES_TEMPS)})")
            if role and symetrique:
                raise ErreurEdition("un lien symétrique n'a pas de rôle temporel (il n'a pas de sens)")
            code_, libelle_ = code.strip(), libelle.strip()
            inverse_ = (inverse or "").strip() or None
            if not code_ or not libelle_:
                raise ErreurEdition("le code et le libellé sont obligatoires")
            if code_.startswith(INVERSE):
                raise ErreurEdition(f"un code ne commence pas par « {INVERSE} »")
            if symetrique and (inverse_ or sans_reciproque):
                raise ErreurEdition("un lien symétrique n'a ni libellé inverse ni sens unique")
            if self.cx.execute("SELECT 1 FROM type_relation WHERE code = ? COLLATE NOCASE", (code_,)).fetchone():
                raise ErreurEdition(f"le type de lien « {code_} » existe déjà")
            # ``nom_unique`` : la CLI (« type-lien --creer ») retrouve un lien par son nom ; une propriété créée sur un
            # modèle peut porter le nom de celle d'un autre modèle (Kothor, 18-20/12)
            for nom in filter(None, (libelle_, inverse_) if nom_unique else ()):
                if self.cx.execute("SELECT 1 FROM type_relation WHERE code = ?1 COLLATE NOCASE OR libelle = ?1 "
                                   "COLLATE NOCASE OR libelle_inverse = ?1 COLLATE NOCASE", (nom,)).fetchone():
                    raise ErreurEdition(f"« {nom} » nomme déjà un autre type de lien : choisir un autre nom")
            tid = "rel:" + code_
            self.cx.execute("INSERT INTO type_relation (id, code, libelle, libelle_inverse, symetrique, "
                            "sans_reciproque, role_temps) VALUES (?,?,?,?,?,?,?)",
                            (tid, code_, libelle_, inverse_, int(symetrique), int(sans_reciproque), role or None))
            return tid
        return self._transaction(faire)

    def creer_champ(self, type_code: str, code: str, nature: str = "texte", libelle: str | None = None) -> str:
        """Nouveau champ d'un modèle (et de ses sous-modèles), rangé dans le catalogue (catalogues/champ.jsonl).
        ``nature`` : texte, nombre, date ou booléen (case à cocher : « en cours »…)."""
        def faire() -> str:
            if nature not in NATURES_CHAMP:
                raise ErreurEdition(f"nature inconnue : « {nature} » (au choix : {', '.join(NATURES_CHAMP)})")
            tid = resoudre_type(self.cx, type_code)
            code_ = code.strip()
            if not code_:
                raise ErreurEdition("le code du champ est obligatoire")
            from omnipotent import familles, modeles
            f, verrou = modeles.verrouillees(self.cx, tid)
            if verrou.get(("#champ", code_.casefold())) == "interdit" or verrou.get(("#champ", code_)) == "interdit":
                raise ErreurEdition(f"« {code_} » : la famille {familles.LIBELLES[f]} n'a pas cette date (choisir un "
                                    "autre nom)")
            famille = set(ascendance(self.cx, tid)) | set(_sous_types(self.cx, tid))
            if self.cx.execute(f"SELECT 1 FROM champ WHERE code = ? COLLATE NOCASE AND objet_id IS NULL AND type_id IN "
                               f"({','.join('?' * len(famille))})", (code_, *famille)).fetchone():
                raise ErreurEdition(f"le champ « {code_} » existe déjà pour ce modèle (ou un modèle parent ou enfant)")
            sous = _sous_types(self.cx, tid)
            r = self.cx.execute(f"SELECT objet_id FROM champ WHERE code = ? COLLATE NOCASE AND objet_id IS NOT NULL "
                                f"AND type_id IN ({','.join('?' * len(sous))}) LIMIT 1", (code_, *sous)).fetchone()
            if r:
                raise ErreurEdition(f"la fiche « {nom_principal(self.cx, r[0])} » a déjà sa propre propriété "
                                    f"« {code_} » : la retirer de la fiche d'abord")
            type_code_ = self.cx.execute("SELECT code FROM type WHERE objet_id=?", (tid,)).fetchone()[0]
            cid = f"champ:{type_code_}:{code_}"
            self.cx.execute("INSERT INTO champ (id, type_id, code, libelle, nature) VALUES (?,?,?,?,?)",
                            (cid, tid, code_, (libelle or code_).strip(), nature))
            return cid
        return self._transaction(faire)

    def renommer_champ(self, type_code: str, code: str, libelle: str) -> str:
        """Change le nom affiché (libellé) du champ ``code`` du modèle (déclaré sur lui ou le plus proche de ses
        parents) : « début » → « Début ». Le code ne change pas, ni les valeurs des fiches (catalogue)."""
        def faire() -> str:
            libelle_ = (libelle or "").strip()
            if not libelle_:
                raise ErreurEdition("le nouveau nom du champ est vide")
            tid = resoudre_type(self.cx, type_code)
            for t in ascendance(self.cx, tid):
                r = self.cx.execute("SELECT id, libelle FROM champ WHERE type_id = ? AND code = ? COLLATE NOCASE AND objet_id IS NULL",
                                    (t, code.strip())).fetchone()
                if r:
                    if r[1] == libelle_:
                        raise ErreurEdition(f"le champ « {code} » s'appelle déjà « {libelle_} »")
                    from omnipotent import cibles  # jamais deux propriétés de même nom (Kothor, 18/12)
                    pris = cibles.noms_du_modele(self.cx, tid)
                    nom = cibles.simple(libelle_)
                    if nom in pris and nom not in (cibles.simple(code), cibles.simple(r[1])):
                        raise ErreurEdition(f"le modèle a déjà une propriété « {pris[nom]} » : choisir un autre nom")
                    self.cx.execute("UPDATE champ SET libelle = ? WHERE id = ?", (libelle_, r[0]))
                    return r[0]
            raise ErreurEdition(f"pas de champ « {code} » pour « {type_code} » (liste : « champs {type_code} »)")
        return self._transaction(faire)

    def creer_terme(self, axe: str, libelle: str, parent: str | None = None, definition: str | None = None,
                    nouvel_axe: str | None = None, nom_unique: bool = True) -> str:
        """Nouveau terme de classement, rangé dans le catalogue (catalogues/terme.jsonl). ``axe`` : code de l'axe ;
        s'il n'existe pas, ``nouvel_axe`` (son libellé) le crée. ``parent`` : terme du même axe qui le regroupe.
        Un tag (tout terme sauf un univers) prend un nom qu'aucun autre tag ne porte (``tags.nom_pris``) ;
        ``nom_unique`` = False seulement pour ``modele --fondre`` (le terme de Sorte au nom de l'ancien modèle)."""
        def faire() -> str:
            code, libelle_ = axe.strip(), libelle.strip()
            if not code or not libelle_:
                raise ErreurEdition("l'axe et le terme sont obligatoires")
            r = self.cx.execute("SELECT id FROM axe WHERE code = ? COLLATE NOCASE", (code,)).fetchone()
            if r:
                if nouvel_axe:
                    raise ErreurEdition(f"l'axe « {code} » existe déjà : retirer --nouvel-axe")
                axe_id = r[0]
            elif nouvel_axe and nouvel_axe.strip():
                if self.cx.execute("SELECT 1 FROM axe WHERE libelle = ? COLLATE NOCASE",
                                   (nouvel_axe.strip(),)).fetchone():
                    raise ErreurEdition(f"« {nouvel_axe.strip()} » nomme déjà un autre axe")
                if nom_unique and code.casefold() != AXE_UNIVERS:
                    self._verifier_nom_de_tag(nouvel_axe.strip())
                axe_id = f"axe:{code}"
                self.cx.execute("INSERT INTO axe (id, code, libelle) VALUES (?,?,?)", (axe_id, code, nouvel_axe.strip()))
            else:
                raise ErreurEdition(f"axe inconnu : « {code} » (pour le créer : --nouvel-axe \"Libellé\")")
            if any(r[0].casefold() == libelle_.casefold() for r in self.cx.execute(
                    "SELECT libelle FROM terme WHERE axe_id = ?", (axe_id,))):  # NOCASE ignore les accents : « É »
                raise ErreurEdition(f"le terme « {libelle_} » existe déjà dans l'axe « {code} »")
            if nom_unique and code.casefold() != AXE_UNIVERS:
                self._verifier_nom_de_tag(libelle_)
            parent_id = None
            if parent:
                p = self.cx.execute("SELECT id FROM terme WHERE axe_id = ? AND libelle = ? COLLATE NOCASE",
                                    (axe_id, parent.strip())).fetchone()
                if not p:
                    raise ErreurEdition(f"terme parent inconnu dans l'axe « {code} » : « {parent.strip()} »")
                parent_id = p[0]
            tid = f"terme:{code}:{libelle_}"
            self.cx.execute("INSERT INTO terme (id, axe_id, parent_id, libelle, definition) VALUES (?,?,?,?,?)",
                            (tid, axe_id, parent_id, libelle_, (definition or "").strip() or None))
            return tid
        return self._transaction(faire)

    def _verifier_nom_de_tag(self, libelle: str, sauf: str | None = None) -> None:
        pris = tags.nom_pris(self.cx, libelle, sauf)
        if pris:
            raise ErreurEdition(f"le tag « {pris} » existe déjà : tous les tags ont un nom différent (majuscules et "
                                "accents ignorés)")

    def _terme_de_l_axe(self, axe: str, libelle: str) -> tuple[str, str]:
        """(id du terme, id de l'axe) ; ErreurEdition si l'axe ou le terme n'existe pas."""
        r = self.cx.execute("SELECT id FROM axe WHERE code = ? COLLATE NOCASE", (axe.strip(),)).fetchone()
        if not r:
            raise ErreurEdition(f"axe inconnu : « {axe.strip()} »")
        t = next((x[0] for x in self.cx.execute("SELECT id, libelle FROM terme WHERE axe_id = ?", (r[0],))
                  if x[1].casefold() == libelle.strip().casefold()), None)
        if not t:
            raise ErreurEdition(f"terme inconnu dans l'axe « {axe.strip()} » : « {libelle.strip()} »")
        return t, r[0]

    def modifier_terme(self, axe: str, libelle: str, nouveau_libelle: str | None = None,
                       parent: str | None = None, definition: str | None = None) -> str:
        """Renomme un terme de classement, le range sous un autre terme du même axe (``parent`` ; « racine » :
        à la racine) ou change sa définition. Les fiches classées le gardent : son identifiant ne change pas
        (« Univers réels » devient « Ligne principale » sans toucher aux 34 000 fiches)."""
        def faire() -> str:
            tid, axe_id = self._terme_de_l_axe(axe, libelle)
            if nouveau_libelle is not None:
                nouveau = nouveau_libelle.strip()
                if not nouveau:
                    raise ErreurEdition("le nouveau nom du terme est vide")
                if any(r[0] != tid and r[1].casefold() == nouveau.casefold() for r in self.cx.execute(
                        "SELECT id, libelle FROM terme WHERE axe_id = ?", (axe_id,))):
                    raise ErreurEdition(f"le terme « {nouveau} » existe déjà dans l'axe « {axe.strip()} »")
                if axe_id != f"axe:{AXE_UNIVERS}":
                    self._verifier_nom_de_tag(nouveau, tid)
                self.cx.execute("UPDATE terme SET libelle = ? WHERE id = ?", (nouveau, tid))
            if parent is not None:
                if parent.strip().casefold() == "racine":
                    parent_id = None
                else:
                    parent_id, _ = self._terme_de_l_axe(axe, parent)
                    if parent_id in descendants(self.cx, tid):
                        raise ErreurEdition(f"« {parent.strip()} » est « {libelle.strip()} » ou un de ses "
                                            "sous-termes : un terme ne peut pas se ranger sous lui-même")
                self.cx.execute("UPDATE terme SET parent_id = ? WHERE id = ?", (parent_id, tid))
            if definition is not None:
                self.cx.execute("UPDATE terme SET definition = ? WHERE id = ?", (definition.strip() or None, tid))
            return tid
        return self._transaction(faire)

    def supprimer_terme(self, axe: str, libelle: str) -> dict:
        """Retire du catalogue un tag (terme) qui ne sert plus : aucune fiche classée avec (même à la corbeille ;
        les classements « calculés » de l'import Notion comptent aussi), aucun sous-tag, aucun modèle qui le pose,
        aucun lien ni perception qui le cite ; pas un tag de modèle. Ses règles entre tags
        et ses synonymes partent avec lui. Renvoie {"id", "regles"} (nombre de règles entre tags retirées)."""
        def faire() -> dict:
            tid, _ = self._terme_de_l_axe(axe, libelle)
            nom = f"{axe.strip()}:{libelle.strip()}"
            if self.cx.execute("SELECT modele_id FROM terme WHERE id=?", (tid,)).fetchone()[0]:
                raise ErreurEdition(f"« {nom} » est le tag d'un modèle : il part avec son modèle")
            n = self.cx.execute("SELECT count(*) FROM classement WHERE terme_id=?", (tid,)).fetchone()[0]
            if n:
                raise ErreurEdition(f"« {nom} » classe encore {n} fiche(s) : les déclasser d'abord "
                                    f"(« modifier --declasser \"{nom}\" »)")
            enfants = [r[0] for r in self.cx.execute("SELECT libelle FROM terme WHERE parent_id=? ORDER BY libelle",
                                                     (tid,))]
            if enfants:
                raise ErreurEdition(f"« {nom} » regroupe encore : {', '.join(enfants)} (les ranger ailleurs d'abord, "
                                    "« terme AXE TERME --parent racine »)")
            modeles_ = [r[0] for r in self.cx.execute(
                "SELECT t.code FROM tag_modele m JOIN type t ON t.objet_id = m.type_id WHERE m.terme_id=? "
                "ORDER BY t.code", (tid,))]
            if modeles_:
                raise ErreurEdition(f"« {nom} » est posé sur les modèles : {', '.join(modeles_)} (l'en retirer "
                                    "d'abord, « modele M --tag AXE:TERME=herite »)")
            calculs = [r[0] for r in self.cx.execute(
                "SELECT DISTINCT c.libelle FROM propriete_calculee c, json_tree(c.tags) j WHERE j.atom = ? ORDER BY 1",
                (tid,))]
            if calculs:
                raise ErreurEdition(f"« {nom} » filtre les fiches des calculs : {', '.join(calculs)} (les retirer "
                                    "d'abord, « modele M --retirer-calcul NOM »)")
            autres = sum(self.cx.execute(q, (tid,)).fetchone()[0] for q in (
                "SELECT count(*) FROM relation_qualificatif WHERE terme_id=?",
                "SELECT count(*) FROM perception WHERE nature_id=?",
                "SELECT count(*) FROM perception_qualificatif WHERE terme_id=?",
                "SELECT count(*) FROM citation WHERE certitude_id=?"))
            if autres:
                raise ErreurEdition(f"« {nom} » sert encore {autres} fois (lien, perception ou "
                                    "citation)")
            regles = len({a if b == tid else b for b, a in self.cx.execute(  # une règle par autre tag (sens confondus)
                "SELECT terme_id, autre_id FROM tag_regle WHERE terme_id=? OR autre_id=?", (tid, tid))})
            self.cx.execute("DELETE FROM tag_regle WHERE terme_id=? OR autre_id=?", (tid, tid))
            self.cx.execute("DELETE FROM synonyme WHERE terme_id=?", (tid,))
            self.cx.execute("DELETE FROM terme WHERE id=?", (tid,))
            return {"id": tid, "regles": regles}
        return self._transaction(faire)

    def regler_ligne(self, univers: str, parente: str | None = None, divergence: str | None = None,
                     aucune: bool = False) -> str:
        """Fait d'un univers (terme de l'axe « univers » qui a sa fiche) une ligne temporelle : ``parente``, la
        ligne dont elle part, et ``divergence``, la date où elle s'en sépare (« 2015-01-11 », « 1750 »). Elle
        reçoit alors tout ce que sa parente avait à cette date (omnipotent/divergence.py). ``aucune`` : ce
        n'est plus une ligne qui part d'une autre. Rend l'identifiant de la fiche de la ligne."""
        def faire() -> str:
            tid, _ = self._terme_de_l_axe(AXE_UNIVERS, univers)
            o = self.cx.execute("SELECT objet_id FROM terme WHERE id = ?", (tid,)).fetchone()[0]
            if not o:
                raise ErreurEdition(f"« {univers.strip()} » n'a pas de fiche : impossible d'en faire une ligne")
            avant = self._etat(o)
            existe = self.cx.execute("SELECT parente_id, divergence_giga, divergence_reste, divergence_precision "
                                     "FROM ligne_temporelle WHERE objet_id = ?", (o,)).fetchone()
            parente_id, giga, reste, precision = existe or (None, None, None, None)
            if aucune:
                parente_id = giga = reste = precision = None
            if parente is not None:
                pid, _ = self._terme_de_l_axe(AXE_UNIVERS, parente)
                parente_id = self.cx.execute("SELECT objet_id FROM terme WHERE id = ?", (pid,)).fetchone()[0]
                if not parente_id:
                    raise ErreurEdition(f"« {parente.strip()} » n'a pas de fiche : ce ne peut pas être une parente")
                if parente_id == o:
                    raise ErreurEdition("une ligne ne peut pas partir d'elle-même")
                anc = parente_id
                while anc:  # pas de boucle : la parente ne doit pas descendre de cette ligne
                    anc = (self.cx.execute("SELECT parente_id FROM ligne_temporelle WHERE objet_id = ?",
                                           (anc,)).fetchone() or (None,))[0]
                    if anc == o:
                        raise ErreurEdition(f"« {parente.strip()} » part déjà de « {univers.strip()} » : boucle")
                if not self.cx.execute("SELECT 1 FROM ligne_temporelle WHERE objet_id = ?", (parente_id,)).fetchone():
                    self.cx.execute("INSERT INTO ligne_temporelle (objet_id) VALUES (?)", (parente_id,))
            if divergence is not None:
                from omnipotent.temps import analyser_date
                try:
                    d = analyser_date(divergence)
                except ValueError as e:
                    raise ErreurEdition(str(e)) from None
                giga, reste = d.instant.en_paire()
                precision = d.precision.value
            if parente_id is None and giga is not None:
                raise ErreurEdition("une date de divergence demande une ligne parente (--parente)")
            if existe:
                self.cx.execute("UPDATE ligne_temporelle SET parente_id=?, divergence_giga=?, divergence_reste=?, "
                                "divergence_precision=? WHERE objet_id=?", (parente_id, giga, reste, precision, o))
            else:
                self.cx.execute("INSERT INTO ligne_temporelle (objet_id, parente_id, divergence_giga, "
                                "divergence_reste, divergence_precision) VALUES (?,?,?,?,?)",
                                (o, parente_id, giga, reste, precision))
            self._historiser(o, "modification", avant, self._etat(o))
            return o
        return self._transaction(faire)

    def calendrier(self, nom: str, definition: dict | None = None, pour: list[str] = (),
                   par_defaut: bool = False) -> str:
        """Crée ou modifie un calendrier (sa définition, voir omnipotent/calendriers.py) et le donne aux univers
        ``pour`` (libellés de l'axe univers) ; ``par_defaut`` : il passe en premier chez eux."""
        import json as json_

        if definition is not None:
            try:
                calendriers.Calendrier.depuis_definition(nom, definition)  # vérifiée avant d'être enregistrée
            except ValueError as e:
                raise ErreurEdition(str(e)) from None
        self.cx.execute("BEGIN")
        try:
            calendriers.assurer_catalogue(self)
            self.cx.execute("COMMIT")
        except BaseException:
            self.cx.execute("ROLLBACK")
            raise
        try:
            o = calendriers.trouver(self.cx, nom)[0]
        except ValueError:
            o = ""
        texte = json_.dumps(definition, ensure_ascii=False) if definition is not None else None
        if not o:
            if definition is None:
                raise ErreurEdition(f"nouveau calendrier « {nom} » : donner sa définition (--definition)")
            o = self.creer("Calendrier", nom, champs={"definition": texte})
        elif texte is not None:
            try:
                self.modifier(o, champs={"definition": texte})
            except ErreurEdition as e:
                if "rien à modifier" not in str(e):
                    raise
        for u in pour:
            def lier_univers(u=u) -> None:
                r = self.cx.execute("SELECT objet_id FROM terme WHERE id=?", (_terme_univers(self.cx, u),)).fetchone()
                if not r or not r[0]:
                    raise ErreurEdition(f"l'univers « {u} » n'a pas de fiche à laquelle rattacher un calendrier")
                source = r[0]
                avant = self._etat(source)
                existe = self.cx.execute("SELECT r.id FROM relation r WHERE r.type_relation_id='tr:calendrier' "
                                         "AND r.source_id=? AND r.cible_id=?", (source, o)).fetchone()
                bornes = self.cx.execute("SELECT min(ordre), max(ordre) FROM relation WHERE type_relation_id="
                                         "'tr:calendrier' AND source_id=?", (source,)).fetchone()
                ordre = ((bornes[0] or 0) - 1) if par_defaut else ((bornes[1] or 0) + 1)
                if existe:
                    if not par_defaut:
                        return
                    self.cx.execute("UPDATE relation SET ordre=? WHERE id=?", (ordre, existe[0]))
                else:
                    self.cx.execute("INSERT INTO relation (type_relation_id, source_id, cible_id, ordre) "
                                    "VALUES ('tr:calendrier', ?, ?, ?)", (source, o, ordre))
                apres = self._etat(source)
                if apres != avant:
                    self._historiser(source, "modification", avant, apres)
            self._transaction(lier_univers)
        return o
