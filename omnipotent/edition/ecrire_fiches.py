"""Écritures sur les fiches : créer, modifier, enregistrer, supprimer, restaurer, fichiers joints, titres des sources."""

import uuid

from omnipotent import calculs, fichiers
from omnipotent.edition.commun import (
    MAINTENANT,
    STATUTS,
    ErreurEdition,
    nom_principal,
    resoudre,
    resoudre_type,
)
from omnipotent.titres_web import nom_illisible, titre_depuis_url


class EcrireFiches:
    """Partie de ``Edition`` : les fiches."""

    # opérations ---------------------------------------------------------------------------------

    def creer(self, type_code: str, nom: str, note: str | None = None, champs: dict[str, str] | None = None,
              classements: list[str] = (), sources: list[str] = (), extrait: str | None = None,
              etat: str = "validée", creer_champ: bool = False) -> str:
        def faire() -> str:
            if not nom.strip():
                raise ErreurEdition("le nom est obligatoire")
            type_id = resoudre_type(self.cx, type_code)
            o = str(uuid.uuid4())
            self.cx.execute("INSERT INTO objet (id, type_id, etat_redaction) VALUES (?,?,?)", (o, type_id, etat))
            self.cx.execute("INSERT INTO nom (objet_id, texte) VALUES (?,?)", (o, nom.strip()))
            if note:
                self.cx.execute("INSERT INTO note (objet_id, markdown) VALUES (?,?)", (o, note))
            for code, valeur in (champs or {}).items():
                self._poser_valeur(o, code, valeur, creer_champ)
            for ref in classements:
                terme = self._terme(ref)
                self._verifier_classement(o, terme)
                self.cx.execute("INSERT INTO classement (objet_id, terme_id) VALUES (?,?)", (o, terme))
            self._citer("objet", o, list(sources), extrait)
            self._lignes_recherche[o] = 0  # pas encore dans l'index
            self._rafraichir_recherche(o)
            self._historiser(o, "création", None, self._etat(o))
            return o
        return self._transaction(faire)

    def modifier(self, ref: str, nom: str | None = None, alias: list[str] = (), retirer_alias: list[str] = (),
                 note: str | None = None, ajout_note: str | None = None, champs: dict[str, str] | None = None,
                 retirer_champs: list[str] = (), classer: list[str] = (), declasser: list[str] = (),
                 etat: str | None = None, type_code: str | None = None, sources: list[str] = (),
                 extrait: str | None = None, creer_champ: bool = False, statut: str | None = None,
                 proprietes: list[dict] = (), retirer_proprietes: list[str] = ()) -> str:
        """``proprietes`` : propriétés propres à la fiche à déclarer ({nom, type}), avant de poser ``champs`` ;
        ``retirer_proprietes`` : ses propriétés propres à retirer (avec leur valeur)."""
        if statut is not None and statut not in STATUTS:
            raise ErreurEdition(f"statut inconnu : « {statut} » (au choix : {', '.join(STATUTS)})")

        def faire() -> str:
            o = resoudre(self.cx, ref)
            self._pas_supprime(o)
            avant = self._etat(o)
            cx = self.cx
            if nom is not None:
                if not nom.strip():
                    raise ErreurEdition("le nom ne peut pas être vide")
                r = cx.execute("SELECT id FROM nom WHERE objet_id=? AND sorte='principal' ORDER BY id", (o,)).fetchone()
                if r:
                    cx.execute("UPDATE nom SET texte=? WHERE id=?", (nom.strip(), r[0]))
                else:
                    cx.execute("INSERT INTO nom (objet_id, texte) VALUES (?,?)", (o, nom.strip()))
            for a in alias:
                cx.execute("INSERT INTO nom (objet_id, texte, sorte) VALUES (?,?, 'alias')", (o, a.strip()))
            for a in retirer_alias:
                if not cx.execute("DELETE FROM nom WHERE objet_id=? AND sorte != 'principal' AND texte=?",
                                  (o, a)).rowcount:
                    raise ErreurEdition(f"pas d'autre nom « {a} » sur cette fiche")
            if note is not None or ajout_note:
                texte = note if note is not None else ""
                if ajout_note:
                    ancien = cx.execute("SELECT markdown FROM note WHERE objet_id=?", (o,)).fetchone()
                    base = texte if note is not None else (ancien[0] if ancien else "")
                    texte = (base.rstrip() + "\n\n" + ajout_note) if base.strip() else ajout_note
                cx.execute("DELETE FROM note WHERE objet_id=?", (o,))
                if texte.strip():
                    cx.execute("INSERT INTO note (objet_id, markdown) VALUES (?,?)", (o, texte))
            if type_code:
                cx.execute("UPDATE objet SET type_id=? WHERE id=?", (resoudre_type(cx, type_code), o))
            for code in retirer_proprietes:
                self._retirer_propriete_fiche(o, code)
            for p in proprietes:
                self._ajouter_propriete_fiche(o, p.get("nom", ""), p.get("type", "texte"))
            for code, valeur in (champs or {}).items():
                self._poser_valeur(o, code, valeur, creer_champ)
            for code in retirer_champs:
                champ = self._champ(o, code, False, "")
                cx.execute("DELETE FROM valeur WHERE objet_id=? AND champ_id=?", (o, champ["id"]))
            for t in classer:
                terme = self._tag_a_poser(t)
                if not cx.execute("SELECT 1 FROM classement WHERE objet_id=? AND terme_id=? AND provenance='manuel'",
                                  (o, terme)).fetchone():
                    self._verifier_classement(o, terme)
                    cx.execute("INSERT INTO classement (objet_id, terme_id) VALUES (?,?)", (o, terme))
            for t in declasser:
                if not cx.execute("DELETE FROM classement WHERE objet_id=? AND terme_id=?",
                                  (o, self._terme(t))).rowcount:
                    raise ErreurEdition(f"la fiche n'est pas classée « {t} »")
            if etat:
                cx.execute("UPDATE objet SET etat_redaction=? WHERE id=?", (etat, o))
            if statut:
                cx.execute("UPDATE objet SET statut_canonique=? WHERE id=?", (statut, o))
            self._citer("objet", o, list(sources), extrait)
            apres = self._etat(o)
            if apres == avant:
                raise ErreurEdition("rien à modifier")
            self._rafraichir_recherche(o)
            self._historiser(o, "modification", avant, apres)
            return o
        return self._transaction(faire)

    def enregistrer(self, ref: str, modification: dict | None = None, lier: list[dict] = (),
                    delier: list[dict] = (), joindre: list[dict] = (), detacher: list[str] = (),
                    sous_elements: dict | None = None) -> str:
        """Tout ce qu'un « Enregistrer » de l'interface envoie, appliqué d'un bloc : les liens retirés, puis les
        changements de la fiche (arguments de ``modifier``), puis les liens ajoutés ({relation, cible, sources,
        extrait}), puis ses sous-éléments changés (``_ranger_sous``). Si une partie échoue, rien n'est gardé. Une
        seule ligne d'historique par fiche."""
        sous_elements = {k: v for k, v in (sous_elements or {}).items() if v}
        def faire() -> str:
            o = resoudre(self.cx, ref)
            self._regroupees = {}
            try:
                # les liens retirés d'abord : une date tapée peut remplacer l'événement retiré dans une propriété
                # « fiches ou date » en « 0 ou 1 » (Kothor, 20/12)
                for d in delier:
                    self.delier(o, d["relation"], d["cible"])
                if modification:
                    try:
                        self.modifier(o, **modification)
                    except ErreurEdition as e:  # seulement des liens à changer : pas une erreur
                        if str(e) != "rien à modifier" or not (lier or delier or joindre or detacher or sous_elements):
                            raise
                for d in lier:  # « nouveau:Nom » : propriété « fiches » de la fiche, type de lien trouvé ou créé
                    self.lier(o, self._lien_a_poser(o, d["relation"]), d["cible"], d.get("sources") or [], d.get("extrait"))
                for chemin in detacher:
                    self.detacher(o, chemin)
                for d in joindre:  # {chemin, nom, legende} : fichiers déjà rangés (``fichiers.ranger``)
                    self.joindre(o, d["chemin"], d.get("nom") or "", d.get("legende"))
                if sous_elements:
                    self._ranger_sous(o, sous_elements)
                if not (modification or lier or delier or joindre or detacher or sous_elements):
                    raise ErreurEdition("rien à modifier")
            finally:
                self._regroupees = None
            return o
        return self._transaction(faire)

    def _tag_a_poser(self, ref: str) -> str:
        """« axe:terme », ou « nouveau:Nom » (tapé sur la fiche, Kothor 21/12) : le tag de ce nom, créé à plat
        s'il n'existe pas encore (plus de racines : un tag se désigne par son nom seul)."""
        from omnipotent import tags
        from omnipotent.edition.ecrire_modeles import NOUVEAU_TAG
        if not ref.startswith(NOUVEAU_TAG):
            return self._terme(ref)
        nom = " ".join(ref[len(NOUVEAU_TAG):].split())
        return tags.par_nom(self.cx, nom) or self._creer_tag_a_plat(nom)

    def supprimer(self, ref: str) -> str:
        """Met la fiche à la corbeille : masquée partout, mais gardée (liens et historique compris)."""
        def faire() -> str:
            o = resoudre(self.cx, ref)
            self._pas_supprime(o)
            avant = self._etat(o)
            self.cx.execute(f"UPDATE objet SET supprime_le={MAINTENANT} WHERE id=?", (o,))
            self._recalculer(calculs.concernes(self.cx, o), deja_historisee=o)
            self._historiser(o, "suppression", avant, self._etat(o))
            return o
        return self._transaction(faire)

    def restaurer(self, ref: str) -> str:
        """Sort la fiche de la corbeille, avec tous ses liens."""
        def faire() -> str:
            o = resoudre(self.cx, ref)
            if not self.cx.execute("SELECT supprime_le FROM objet WHERE id=?", (o,)).fetchone()[0]:
                raise ErreurEdition(f"« {nom_principal(self.cx, o)} » n'est pas dans la corbeille")
            avant = self._etat(o)
            self.cx.execute("UPDATE objet SET supprime_le=NULL WHERE id=?", (o,))
            self._recalculer(calculs.concernes(self.cx, o), deja_historisee=o)
            self._historiser(o, "restauration", avant, self._etat(o))
            return o
        return self._transaction(faire)

    def joindre(self, ref: str, chemin: str, nom: str = "", legende: str | None = None,
                type_mime: str | None = None) -> str:
        """Joint à la fiche un fichier déjà rangé dans le dossier des fichiers (``fichiers.ranger``).
        ``nom`` : son nom d'origine, qui donne le type (image…) et la légende par défaut."""
        if not fichiers.CHEMIN.match(chemin or ""):
            raise ErreurEdition(f"chemin de fichier invalide : {chemin}")

        def faire() -> str:
            o = resoudre(self.cx, ref)
            self._pas_supprime(o)
            if self.cx.execute("SELECT 1 FROM piece_jointe WHERE objet_id=? AND chemin=?", (o, chemin)).fetchone():
                raise ErreurEdition(f"ce fichier est déjà joint à « {nom_principal(self.cx, o)} »")
            avant = self._etat(o)
            self.cx.execute("INSERT INTO piece_jointe (objet_id, chemin, type_mime, legende) VALUES (?,?,?,?)",
                            (o, chemin, type_mime or fichiers.type_mime(nom or chemin),
                             (legende if legende is not None else nom).strip() or None))
            self._historiser(o, "modification", avant, self._etat(o))
            return o
        return self._transaction(faire)

    def detacher(self, ref: str, chemin: str) -> str:
        """Retire un fichier joint de la fiche (le fichier reste dans les données : l'historique y renvoie)."""
        def faire() -> str:
            o = resoudre(self.cx, ref)
            self._pas_supprime(o)
            avant = self._etat(o)
            if not self.cx.execute("DELETE FROM piece_jointe WHERE objet_id=? AND chemin=?", (o, chemin)).rowcount:
                raise ErreurEdition(f"aucun fichier « {chemin} » joint à « {nom_principal(self.cx, o)} »")
            self._historiser(o, "modification", avant, self._etat(o))
            return o
        return self._transaction(faire)

    def titrer_sources(self, appliquer: bool = False) -> list[dict]:
        """Sources web dont le nom n'est que l'adresse (ou le nom du site) : titre lisible déduit de l'adresse.
        Sans `appliquer`, ne change rien et renvoie seulement la liste {id, avant, apres}."""
        def faire() -> list[dict]:
            res = []
            for o, nom, url in self.cx.execute(
                    "SELECT o.id, n.texte, v.texte FROM objet o "
                    "JOIN nom n ON n.objet_id=o.id AND n.sorte='principal' "
                    "JOIN valeur v ON v.objet_id=o.id AND v.champ_id='champ:Source:url' "
                    "WHERE o.supprime_le IS NULL ORDER BY o.id").fetchall():
                if not url or not nom_illisible(nom, url):
                    continue
                titre = titre_depuis_url(url)
                if titre != nom and titre != url:
                    res.append({"id": o, "avant": nom, "apres": titre})
            if appliquer:
                for r in res:
                    avant = self._etat(r["id"])
                    self.cx.execute("UPDATE nom SET texte=? WHERE objet_id=? AND sorte='principal' AND texte=?",
                                    (r["apres"], r["id"], r["avant"]))
                    self._rafraichir_recherche(r["id"])
                    self._historiser(r["id"], "modification", avant, self._etat(r["id"]))
            return res
        return self._transaction(faire)
