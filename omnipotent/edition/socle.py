"""Socle de ``Edition`` : transaction, état et historique d'une fiche, outils internes des écritures."""

import json
import sqlite3
import uuid

from omnipotent import (
    calculs,
    calendriers,
    choix,
    formes,
    modeles,
    ordre_modele,
    proprietes_calculees,
    references,
    tags,
)
from omnipotent.edition.citations import etat_citations_proprietes
from omnipotent.edition.commun import (
    ESPACE,
    INVERSE,
    MAINTENANT,
    NATURE_BOOLEEN,
    ErreurEdition,
    _nombre,
    ascendance,
    branche,
    nom_principal,
    resoudre,
    resoudre_type,
    type_de,
)
from omnipotent.edition.lecture import (
    fiche,
)
from omnipotent.temps import Instant, formater_date
from omnipotent.titres_web import titre_depuis_url


class Socle:
    """Outils internes communs à toutes les écritures de ``Edition``."""

    def __init__(self, cx: sqlite3.Connection, auteur: str):
        self._urls: dict[str, str] | None = None  # clé d'adresse → source, voir _index_urls
        if not auteur.strip():
            raise ErreurEdition("l'auteur est obligatoire")
        self.cx, self.auteur = cx, auteur.strip()
        self._lignes_recherche: dict[str, int] = {}  # fiche → sa ligne dans l'index, voir _rafraichir_recherche
        self._regroupees: dict[str, int] | None = None  # pendant ``enregistrer`` : {fiche: ligne d'historique}

    # outils internes ----------------------------------------------------------------------------

    def _transaction(self, fonction, *args, **kw):
        if self.cx.in_transaction:  # opération faite dans ``enregistrer`` : sa transaction englobe tout
            return fonction(*args, **kw)
        self.cx.execute("BEGIN")
        try:
            resultat = fonction(*args, **kw)
            self.cx.execute("COMMIT")
            return resultat
        except BaseException:
            self.cx.execute("ROLLBACK")
            raise

    def _etat(self, o: str) -> dict:
        """Photo compacte de l'objet pour l'historique (sans les relations entrantes)."""
        f = fiche(self.cx, o, limite_relations=None, entrantes=False, avec_encart=False)
        etat = {"type": f["type"], "noms": f["noms"], "etat_redaction": f["etat_redaction"],
                "supprimee": bool(f["supprime_le"]),
                "champs": f["champs"], "classements": f["classements"], "note": f["note"],
                "relations": self._liens_sortants(o),
                "citations": [[c["source_id"], c["localisation"]] for c in f["citations"]]}
        if f["statut_canonique"] != "réel":  # seulement s'il change : les photos des fiches réelles restent
            etat["statut"] = f["statut_canonique"]
        if f["proprietes_fiche"]:  # ses propriétés propres, seulement s'il y en a
            etat["proprietes"] = [[p["code"], p["nature"]] for p in f["proprietes_fiche"]]
        proprietes_citees = etat_citations_proprietes(self.cx, o)
        if proprietes_citees:  # citations d'une valeur ou d'un lien, seulement s'il y en a
            etat["citations_proprietes"] = proprietes_citees
        if f["fichiers"]:  # seulement s'il y en a : les photos des autres fiches ne changent pas
            etat["fichiers"] = [[x["chemin"], x["legende"]] for x in f["fichiers"]]
        calculs_ = proprietes_calculees.propres(self.cx, o)  # fiche d'un type : ses propriétés calculées (Âge à la mort…)
        if calculs_:
            etat["calculs"] = calculs_
            recettes_ = {c: [r, json.loads(e or "[]")] + ([json.loads(t)] if t else []) for c, r, e, t in self.cx.execute(
                "SELECT calcul, recette, entrees, tags FROM propriete_calculee WHERE type_id = ? AND recette IS NOT NULL",
                (o,))}  # 3e élément, seulement s'il y en a : les tags qui filtrent les fiches lues
            if recettes_:  # recette écrite (Kothor, 21/12) : seulement si elle l'est, l'état d'avant ne change pas
                etat["recettes"] = recettes_
        choix_ = {c: [json.loads(opts or "[]"), bool(m)] for c, opts, m in self.cx.execute(
            "SELECT code, options, multiple FROM champ WHERE type_id = ? AND objet_id IS NULL AND nature = ?",
            (o, choix.NATURE))}
        if choix_:  # fiche d'un type : les options de ses propriétés choix
            etat["choix"] = choix_
        encart_ = modeles.encart_propre(self.cx, o)  # fiche d'un type : l'encart de son modèle, s'il en a un
        if encart_ is not None:
            etat["encart"] = [[modeles.cle_entree(e), e.get("libelle", "")] for e in encart_]
        ordre_ = ordre_modele.propre(self.cx, o)  # fiche d'un type : l'ordre des lignes de ses blocs, s'il en a un
        if ordre_ is not None:
            etat["ordre"] = ordre_
        regles = modeles.regles_propres(self.cx, o)  # fiche d'un type : les règles de son modèle
        if regles:
            etat["regles_liens"] = regles
        limites = modeles.limites_propres(self.cx, o)  # fiche d'un type : les limites « au plus N » de son modèle
        if limites:
            etat["limites"] = limites
        minimums = modeles.limites_propres(self.cx, o, "minimum")  # et ses « au moins N » (2 ou plus)
        if minimums:
            etat["minimums"] = minimums
        from omnipotent import cibles
        filtres = cibles.propres_texte(self.cx, o)  # et le filtre « fiches · tag X » de ses propriétés de lien
        if filtres:
            etat["cibles"] = filtres
        parent = self.cx.execute("SELECT p.code FROM type t JOIN type p ON p.objet_id = t.parent_id "
                                 "WHERE t.objet_id = ?", (o,)).fetchone()
        if parent:  # fiche d'un sous-modèle : le modèle dont il hérite
            etat["modele_parent"] = parent[0]
        famille = self.cx.execute("SELECT famille FROM type WHERE objet_id = ?", (o,)).fetchone()
        if famille and famille[0]:  # fiche d'un modèle racine qui a sa famille (Événement, Entité, Article)
            etat["famille"] = famille[0]
        regroupe_ = self.cx.execute("SELECT regroupe FROM type WHERE objet_id = ?", (o,)).fetchone()
        if regroupe_ and regroupe_[0]:
            etat["regroupe"] = True  # fiche d'un modèle qui ne fait que regrouper (Entité)
        tags_ = {tags.nom(self.cx, t): r for t, r in self.cx.execute(
            "SELECT terme_id, regle FROM tag_modele WHERE type_id = ?", (o,))}
        if tags_:  # fiche d'un modèle qui pose des tags (obligatoires, interdits, facultatifs)
            etat["tags"] = dict(sorted(tags_.items()))
        ligne = self.cx.execute("SELECT parente_id, divergence_giga, divergence_reste, divergence_precision "
                                "FROM ligne_temporelle WHERE objet_id = ?", (o,)).fetchone()
        if ligne and ligne[0]:  # fiche d'une ligne temporelle qui part d'une autre (Thanarchy)
            etat["ligne"] = {"parente": ligne[0], "divergence": formater_date(*ligne[1:]) if ligne[1] is not None
                             else None}
        return etat

    def _liens_sortants(self, o: str) -> dict[str, list[str]]:
        """Tous les liens sortants par libellé, même ceux que la fiche range ailleurs (le lieu de mort est
        affiché avec la mort) : un changement de lieu calculé se voit ainsi dans l'historique."""
        res: dict[str, list[str]] = {}
        for libelle, cible in self.cx.execute(
                "SELECT t.libelle, r.cible_id FROM relation r JOIN type_relation t ON t.id = r.type_relation_id "
                "JOIN objet x ON x.id = r.cible_id WHERE r.source_id=? AND x.supprime_le IS NULL "
                "ORDER BY t.libelle, r.ordre, r.id", (o,)):
            res.setdefault(libelle, []).append(cible)
        return res

    def _historiser(self, o: str, action: str, avant: dict | None, apres: dict | None) -> None:
        dump = lambda x: None if x is None else json.dumps(x, ensure_ascii=False, sort_keys=True)
        groupe = self._regroupees
        if groupe is not None and o in groupe and action == "modification":
            # même « Enregistrer » : une seule ligne d'historique par fiche (avant de tout, après tout)
            self.cx.execute("UPDATE historique SET apres=? WHERE id=?", (dump(apres), groupe[o]))
        else:
            rid = self.cx.execute("INSERT INTO historique (auteur, table_nom, ligne_id, action, avant, apres) "
                                  "VALUES (?, 'objet', ?, ?, ?, ?)",
                                  (self.auteur, o, action, dump(avant), dump(apres))).lastrowid
            if groupe is not None and action == "modification":
                groupe[o] = rid
        self.cx.execute(f"UPDATE objet SET modifie_le={MAINTENANT} WHERE id=?", (o,))

    def _rafraichir_recherche(self, o: str) -> None:
        # objet_id n'est pas indexé dans la table de recherche : la retrouver la parcourt en entier. La ligne écrite
        # par cette ``Edition`` est retenue (0 : fiche qui vient d'être créée), et vérifiée avant d'être retirée.
        ligne = self._lignes_recherche.get(o)
        if ligne and self.cx.execute("SELECT 1 FROM recherche WHERE rowid=? AND objet_id=?", (ligne, o)).fetchone():
            self.cx.execute("DELETE FROM recherche WHERE rowid=?", (ligne,))
        elif ligne != 0:
            self.cx.execute("DELETE FROM recherche WHERE objet_id=?", (o,))
        self._lignes_recherche[o] = self.cx.execute(
            "INSERT INTO recherche (objet_id, noms, note) SELECT ?, "
            "(SELECT group_concat(texte, ' ') FROM nom WHERE objet_id=?), "
            "coalesce((SELECT markdown FROM note WHERE objet_id=?), '')", (o, o, o)).lastrowid

    def _pas_reciproque(self, tr: str, s: str, c: str) -> None:
        """Lien à sens unique strict (``type_relation.sans_reciproque``) : refuse B → A quand A → B existe."""
        libelle, inverse, strict = self.cx.execute(
            "SELECT libelle, libelle_inverse, sans_reciproque FROM type_relation WHERE id=?", (tr,)).fetchone()
        if not strict:
            return
        if s == c:
            raise ErreurEdition(f"une fiche ne peut pas se lier à elle-même par « {libelle} »")
        if self.cx.execute("SELECT 1 FROM relation WHERE type_relation_id=? AND source_id=? AND cible_id=?",
                           (tr, c, s)).fetchone():
            ns, nc = nom_principal(self.cx, s), nom_principal(self.cx, c)
            raise ErreurEdition(
                f"lien dans l'autre sens déjà présent : « {nc} » a « {ns} » dans « {libelle} »"
                + (f" (« {ns} » : {inverse} « {nc} »)" if inverse else "")
                + f". « {libelle} » ne va que dans un sens : retirer d'abord l'autre lien.")

    def _pas_calcule(self, tr: str) -> None:
        r = self.cx.execute("SELECT libelle, calcul FROM type_relation WHERE id=?", (tr,)).fetchone()
        if r and r[1]:
            chemin = " puis ".join(f"« {x} »" for x in json.loads(r[1]))
            raise ErreurEdition(f"« {r[0]} » se calcule tout seul (en suivant {chemin}) : "
                                "modifier plutôt ces liens-là")

    def _recalculer(self, a_refaire: dict[str, set[str]], deja_historisee: str | None = None) -> int:
        """Remet d'accord les liens calculés des fiches ``a_refaire`` ({lien calculé: fiches}).

        Chaque fiche changée reçoit une entrée d'historique (sauf ``deja_historisee``, dont l'opération en
        cours écrit l'historique). Renvoie le nombre de fiches changées."""
        chemins = calculs.chemins(self.cx)
        par_fiche: dict[str, list[str]] = {}
        for calcule, fiches in a_refaire.items():
            for o in fiches:
                par_fiche.setdefault(o, []).append(calcule)
        changees = 0
        for o in sorted(par_fiche):
            ecarts = [(c, *calculs.ecart(self.cx, o, c, chemins[c])) for c in par_fiche[o]]
            ecarts = [e for e in ecarts if e[1] or e[2]]
            if not ecarts:
                continue
            avant = self._etat(o) if o != deja_historisee else None
            for calcule, ajouts, retraits in ecarts:
                calculs.appliquer(self.cx, o, calcule, ajouts, retraits)
            if avant is not None:
                self._historiser(o, "modification", avant, self._etat(o))
            changees += 1
        return changees

    def _pas_supprime(self, o: str) -> None:
        if self.cx.execute("SELECT supprime_le FROM objet WHERE id=?", (o,)).fetchone()[0]:
            raise ErreurEdition(f"« {nom_principal(self.cx, o)} » est dans la corbeille : la restaurer d'abord")

    def _champ(self, o: str, code: str, creer: bool, exemple: str) -> sqlite3.Row:
        type_id = self.cx.execute("SELECT type_id FROM objet WHERE id=?", (o,)).fetchone()[0]
        chaine = ascendance(self.cx, type_id)
        marques = ",".join("?" * len(chaine))
        # une propriété du modèle (ou d'un parent), sinon une propriété propre à la fiche
        r = self.cx.execute(f"SELECT * FROM champ WHERE ((type_id IN ({marques}) AND objet_id IS NULL) OR objet_id = ?) "
                            f"AND (code = ? COLLATE NOCASE OR libelle = ? COLLATE NOCASE) ORDER BY objet_id IS NOT NULL",
                            (*chaine, o, code, code)).fetchone()
        if r:
            return r
        if not creer:
            raise ErreurEdition(f"le type « {type_de(self.cx, o)} » n'a pas de champ « {code} » "
                                f"(liste : « champs {type_de(self.cx, o)} » ; pour le créer : --creer-champ)")
        racine = branche(self.cx, type_id)  # déclaré sur la branche (Faction, pas Entité) : ses sous-types en héritent
        nature = "nombre" if _nombre(exemple) is not None else "texte"
        cid = f"champ:{racine[5:]}:{code}"
        self.cx.execute("INSERT INTO champ (id, type_id, code, libelle, nature) VALUES (?,?,?,?,?)",
                        (cid, racine, code, code, nature))
        return self.cx.execute("SELECT * FROM champ WHERE id=?", (cid,)).fetchone()

    def _verifier_classement(self, o: str, terme: str) -> None:
        """Refuse un classement dans un axe que le modèle du type de la fiche interdit, ou qui dépasserait sa
        limite « au plus N » (nombre de termes de l'axe)."""
        axe = self.cx.execute("SELECT a.code FROM terme t JOIN axe a ON a.id = t.axe_id WHERE t.id=?",
                              (terme,)).fetchone()[0]
        modeles.verifier_propriete(self.cx, o, modeles.AXE + axe)
        deja = self.cx.execute("SELECT 1 FROM classement WHERE objet_id=? AND terme_id=?", (o, terme)).fetchone()
        modeles.verifier_nombre(self.cx, o, ("#axe", axe), 0 if deja else 1)
        m = tags.modele_du_tag(self.cx, terme)
        if m and not deja:
            raise ErreurEdition(f"« {m} » est un tag de modèle : les fiches du modèle « {m} » et de ses héritiers "
                                f"l'ont d'office, on ne le pose pas à la main")
        ou = tags.interdit_pour(self.cx, o, terme)
        if ou and not deja:
            raise ErreurEdition(f"tag « {tags.nom(self.cx, terme)} » interdit par le modèle « {ou} »")

    def _poser_valeur(self, o: str, code: str, valeur: str, creer: bool) -> None:
        champ = self._champ(o, code, creer, valeur)
        modeles.verifier_propriete(self.cx, o, modeles.CHAMP + champ["code"])
        self.cx.execute("DELETE FROM valeur WHERE objet_id=? AND champ_id=? AND debut_giga IS NULL "
                        "AND fin_giga IS NULL AND selon_id IS NULL", (o, champ["id"]))
        modeles.verifier_nombre(self.cx, o, ("#champ", champ["code"]))  # limite « au plus N » (valeurs datées…)
        if champ["lien_id"]:  # double type : la valeur compte avec les fiches liées (« 0 ou 1 » : l'une ou l'autre)
            try:
                modeles.verifier_nombre(self.cx, o, (champ["lien_id"], champ["lien_sens"]))
            except modeles.ErreurModele as e:
                raise ErreurEdition(str(e)) from None
        if champ["nature"] == NATURE_BOOLEEN:  # case à cocher : « oui » ou rien
            try:
                coche = formes.lire_booleen(valeur)
            except ValueError as e:
                raise ErreurEdition(f"champ « {champ['code']} » : {e}") from None
            if coche:
                self.cx.execute("INSERT INTO valeur (objet_id, champ_id, texte) VALUES (?,?,?)",
                                (o, champ["id"], formes.OUI))
        elif champ["nature"] == choix.NATURE:  # une option de la liste, ou plusieurs (« 0 ou plus »)
            opts = json.loads(champ["options"]) if champ["options"] else []
            try:
                texte = choix.valeur(opts, bool(champ["multiple"]), valeur, champ["libelle"])
            except choix.ErreurChoix as e:
                raise ErreurEdition(str(e)) from None
            if texte:
                self.cx.execute("INSERT INTO valeur (objet_id, champ_id, texte) VALUES (?,?,?)", (o, champ["id"], texte))
        elif champ["nature"] == "date":  # « 1917-11-07 », ou dans un calendrier : « Julien:1917-10-25 »
            try:
                secondes, precision = calendriers.lire_date(self.cx, valeur)
            except ValueError as e:
                raise ErreurEdition(str(e)) from None
            giga, reste = Instant(secondes).en_paire()
            self.cx.execute("INSERT INTO valeur (objet_id, champ_id, date_giga, date_reste, date_precision) "
                            "VALUES (?,?,?,?,?)", (o, champ["id"], giga, reste, precision))
        else:
            self.cx.execute("INSERT INTO valeur (objet_id, champ_id, texte, nombre) VALUES (?,?,?,?)",
                            (o, champ["id"], valeur, _nombre(valeur)))

    def _terme(self, ref: str) -> str:
        """Un tag par son nom seul (« Guerre », Kothor 18/12 : plus de racines), un univers par son nom, ou
        encore « axe:terme » (« univers:Thanarchy », « sorte:Guerre ») → id du terme."""
        ref = " ".join((ref or "").split())
        trouve = tags.par_nom(self.cx, ref)  # d'abord le nom entier (un nom peut contenir « : »)
        if trouve:
            return trouve
        if ":" in ref:
            axe, libelle = (x.strip() for x in ref.split(":", 1))
            r = self.cx.execute(
                "SELECT t.id FROM terme t JOIN axe a ON a.id = t.axe_id WHERE a.code = ? COLLATE NOCASE AND "
                "(t.libelle = ? COLLATE NOCASE OR t.id IN (SELECT terme_id FROM synonyme WHERE texte = ? "
                "COLLATE NOCASE))", (axe, libelle, libelle)).fetchone()
            if r:
                return r[0]
            if self.cx.execute("SELECT 1 FROM axe WHERE code = ? COLLATE NOCASE", (axe,)).fetchone():
                raise ErreurEdition(f"terme inconnu : « {libelle} » dans l'axe « {axe} » (liste : « termes {axe} »)")
        r = self.cx.execute("SELECT t.id FROM terme t JOIN axe a ON a.id = t.axe_id WHERE a.code = ? COLLATE NOCASE "
                            "AND t.libelle = ? COLLATE NOCASE", (tags.AXE_UNIVERS, ref)).fetchall()
        if len(r) == 1:
            return r[0][0]
        raise ErreurEdition(f"tag inconnu : « {ref} » (créer : « terme \"{ref}\" --creer » ; "
                            "un univers : « univers:Nom »)")

    def _source(self, ref: str) -> tuple[str, str | None]:
        """Une URL (crée au besoin la source « Page web ») ou un objet existant. Une adresse déjà connue sous une
        autre écriture (« %28 » ou « ( », « www. », version mobile, ancre…, voir ``references.cle_url``) retombe
        sur la source existante : pas de doublon."""
        if references.est_url(ref):
            ref = ref.strip()
            existante = self._source_de_url(ref)
            if existante:
                return existante, ref
            sid = "source:" + str(uuid.uuid5(ESPACE, ref))
            if not self.cx.execute("SELECT 1 FROM objet WHERE id=?", (sid,)).fetchone():
                type_page = resoudre_type(self.cx, "Page web")
                self.cx.execute("INSERT INTO objet (id, type_id) VALUES (?,?)", (sid, type_page))
                self.cx.execute("INSERT INTO nom (objet_id, texte) VALUES (?,?)", (sid, titre_depuis_url(ref)))
                self.cx.execute("INSERT OR IGNORE INTO champ (id, type_id, code, libelle, nature) "
                                "VALUES ('champ:Source:url', 'type:Source', 'url', 'url', 'texte')")
                self.cx.execute("INSERT INTO valeur (objet_id, champ_id, texte) VALUES (?, 'champ:Source:url', ?)",
                                (sid, ref))
                self._historiser(sid, "création", None, {"url": ref})
                self._lignes_recherche[sid] = 0
                self._rafraichir_recherche(sid)
            self._index_urls()[references.cle_url(ref)] = sid
            return sid, ref
        return resoudre(self.cx, ref), None

    def _index_urls(self) -> dict[str, str]:
        """Clé d'adresse → source (hors corbeille), lue une fois par ``Edition`` puis tenue à jour."""
        if getattr(self, "_urls", None) is None:
            self._urls = {}
            for sid, url in self.cx.execute(
                    "SELECT v.objet_id, v.texte FROM valeur v JOIN objet o ON o.id = v.objet_id "
                    "WHERE v.champ_id = 'champ:Source:url' AND o.supprime_le IS NULL ORDER BY o.cree_le, o.id"):
                if references.est_url(url):
                    self._urls.setdefault(references.cle_url(url), sid)
        return self._urls

    def _source_de_url(self, url: str) -> str | None:
        sid = self._index_urls().get(references.cle_url(url))
        if sid and self.cx.execute("SELECT 1 FROM objet WHERE id=? AND supprime_le IS NULL", (sid,)).fetchone():
            return sid
        return None  # inconnue, ou annulée depuis (transaction défaite, corbeille)

    def _citer(self, cible_table: str, cible_id: str, sources: list[str], extrait: str | None,
               **details: str | None) -> int:
        """Ajoute une citation par source ; ``details`` : localisation (l'endroit cité : page, case, ligne ; par
        défaut l'adresse donnée), traduction, commentaire, role, valeur (ce que dit la source qui contredit) ; toujours : ajoutée même si identique (un passage du texte). Une citation identique (même source, même
        endroit, même extrait) déjà présente n'est pas recopiée. Renvoie le nombre de citations ajoutées."""
        ajoutees = 0
        for ref in sources:
            sid, url = self._source(ref)
            localisation = details.get("localisation") or url
            if not details.get("toujours") and self._citation_existe(cible_table, cible_id, sid, localisation, extrait):
                continue
            rang = self.cx.execute("SELECT coalesce(max(rang), 0) + 1 FROM citation WHERE cible_table=? "
                                   "AND cible_id=?", (cible_table, cible_id)).fetchone()[0]
            self.cx.execute("INSERT INTO citation (source_id, cible_table, cible_id, localisation, extrait, "
                            "traduction, commentaire, role, valeur, consulte_le, rang) "
                            "VALUES (?,?,?,?,?,?,?,coalesce(?, 'confirme'),?, date('now'), ?)",
                            (sid, cible_table, cible_id, localisation, extrait, details.get("traduction"),
                             details.get("commentaire"), details.get("role"), details.get("valeur"), rang))
            ajoutees += 1
        return ajoutees

    def _citation_existe(self, cible_table: str, cible_id: str, sid: str, localisation: str | None,
                         extrait: str | None) -> bool:
        """Même source, même endroit (à l'écriture de l'adresse près ; l'adresse de la source elle-même ne dit pas
        d'endroit) et même extrait déjà cités sur cette cible."""
        propre = {references.cle_url(u) for (u,) in self.cx.execute(
            "SELECT texte FROM valeur WHERE objet_id = ? AND champ_id = 'champ:Source:url'", (sid,))
            if references.est_url(u)}

        def cle(x: str | None) -> str:
            x = (x or "").strip()
            k = references.cle_url(x) if references.est_url(x) else x
            return "" if k in propre else k
        return any(cle(loc) == cle(localisation) and (ext or "").strip() == (extrait or "").strip()
                   for loc, ext in self.cx.execute(
                       "SELECT localisation, extrait FROM citation WHERE cible_table=? AND cible_id=? AND source_id=?",
                       (cible_table, str(cible_id), sid)))

    def _type_relation(self, ref: str, source: str) -> tuple[str, bool]:
        """(identifiant, inversé ?) d'après le code, le libellé ou le libellé inverse ; « ~code » = ce type pris
        dans l'autre sens (voir ``lister_types_relation(entrants=True)``)."""
        if ref.startswith(INVERSE):
            r = self.cx.execute("SELECT id FROM type_relation WHERE code = ? COLLATE NOCASE",
                                (ref[len(INVERSE):],)).fetchone()
            if r:
                return r[0], True
        r = self.cx.execute("SELECT id FROM type_relation WHERE code = ? COLLATE NOCASE", (ref,)).fetchone()
        if r:
            return r[0], False
        trouves = [(x[0], False) for x in self.cx.execute(
            "SELECT id FROM type_relation WHERE libelle = ? COLLATE NOCASE", (ref,))]
        trouves += [(x[0], True) for x in self.cx.execute(
            "SELECT id FROM type_relation WHERE libelle_inverse = ? COLLATE NOCASE", (ref,))]
        if len(trouves) > 1:  # départager par l'usage : le type de relation déjà employé par ce type d'objet
            type_id = self.cx.execute("SELECT type_id FROM objet WHERE id=?", (source,)).fetchone()[0]
            col = {False: "source_id", True: "cible_id"}
            usages = [t for t in trouves if self.cx.execute(
                f"SELECT 1 FROM relation r JOIN objet o ON o.id = r.{col[t[1]]} "
                "WHERE r.type_relation_id=? AND o.type_id=? LIMIT 1", (t[0], type_id)).fetchone()]
            if len(usages) == 1:
                return usages[0]
            codes = ", ".join(self.cx.execute("SELECT code FROM type_relation WHERE id=?", (t[0],)).fetchone()[0]
                              for t in trouves)
            raise ErreurEdition(f"« {ref} » est ambigu, préciser le code parmi : {codes}")
        if not trouves:
            raise ErreurEdition(f"type de relation inconnu : « {ref} » (liste : « types-relation --pour <objet> »)")
        return trouves[0]
