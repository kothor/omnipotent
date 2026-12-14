"""Écritures sur les liens : lier, citations, délier, retyper, symétriser, recalculer."""

from omnipotent import calculs, modeles
from omnipotent.edition.commun import (
    ErreurEdition,
    resoudre,
)


class EcrireLiens:
    """Partie de ``Edition`` : les liens."""

    def lier(self, source_ref: str, type_ref: str, cible_ref: str, sources: list[str] = (),
             extrait: str | None = None) -> str:
        def faire() -> str:
            s, c = resoudre(self.cx, source_ref), resoudre(self.cx, cible_ref)
            self._pas_supprime(s)
            self._pas_supprime(c)
            tr, inverse = self._type_relation(type_ref, s)
            self._pas_calcule(tr)
            if inverse:
                s, c = c, s
            sym = self.cx.execute("SELECT symetrique FROM type_relation WHERE id=?", (tr,)).fetchone()[0]
            if sym:
                s, c = min(s, c), max(s, c)
            if self.cx.execute("SELECT 1 FROM relation WHERE type_relation_id=? AND source_id=? AND cible_id=?",
                               (tr, s, c)).fetchone():
                raise ErreurEdition("ce lien existe déjà")
            self._pas_reciproque(tr, s, c)
            try:
                modeles.verifier_lien(self.cx, tr, s, c)
                modeles.verifier_nombre(self.cx, s, (tr, "sortant"))  # limite « au plus N » des deux côtés
                modeles.verifier_nombre(self.cx, c, (tr, "sortant" if sym else "entrant"))
            except modeles.ErreurModele as e:
                raise ErreurEdition(str(e)) from None
            avant = self._etat(s)
            ordre = self.cx.execute("SELECT coalesce(max(ordre), -1) + 1 FROM relation WHERE source_id=? "
                                    "AND type_relation_id=?", (s, tr)).fetchone()[0]
            rid = self.cx.execute("INSERT INTO relation (type_relation_id, source_id, cible_id, ordre) "
                                  "VALUES (?,?,?,?)", (tr, s, c, ordre)).lastrowid
            self._citer("relation", str(rid), list(sources), extrait)
            self._recalculer(calculs.concernes(self.cx, s, tr), deja_historisee=s)
            self._historiser(s, "modification", avant, self._etat(s))
            return s
        return self._transaction(faire)

    CHAMPS_CITATION = ("localisation", "extrait", "traduction", "commentaire")

    def modifier_citation(self, ref: str, rang: int, ajout_commentaire: str | None = None, **champs) -> str:
        """Change une citation d'une fiche (celle qui porte le numéro ``rang`` dans ``lire``) :
        localisation, extrait, traduction, commentaire (``None`` : inchangé, ``""`` : vidé) ; ``ajout_commentaire``
        complète le commentaire. La source citée ne change pas. Historique : la citation avant et après."""
        inconnus = set(champs) - set(self.CHAMPS_CITATION)
        if inconnus:
            raise ErreurEdition(f"champ de citation inconnu : {', '.join(sorted(inconnus))}")

        def faire() -> str:
            o = resoudre(self.cx, ref)
            self._pas_supprime(o)
            lignes = self.cx.execute("SELECT * FROM citation WHERE cible_table='objet' AND cible_id=? AND rang=?",
                                     (o, rang)).fetchall()
            if len(lignes) != 1:
                raise ErreurEdition(f"pas de citation n° {rang} sur cette fiche" if not lignes
                                    else f"plusieurs citations portent le n° {rang} sur cette fiche")
            ligne = dict(zip([c[0] for c in self.cx.execute("SELECT * FROM citation LIMIT 0").description], lignes[0]))
            nouveau = {k: (v.strip() or None) for k, v in champs.items() if v is not None}
            if ajout_commentaire and ajout_commentaire.strip():
                base = nouveau.get("commentaire", ligne["commentaire"]) or ""
                nouveau["commentaire"] = (base.rstrip() + " " + ajout_commentaire.strip()).strip()
            nouveau = {k: v for k, v in nouveau.items() if v != ligne[k]}
            if not nouveau:
                raise ErreurEdition("rien à modifier")
            avant = self._etat(o)
            avant["citation"] = {k: ligne[k] for k in ("rang", *self.CHAMPS_CITATION)}
            self.cx.execute(f"UPDATE citation SET {', '.join(k + '=?' for k in nouveau)} WHERE id=?",
                            (*nouveau.values(), ligne["id"]))
            apres = self._etat(o)
            apres["citation"] = {**avant["citation"], **nouveau}
            self._historiser(o, "modification", avant, apres)
            return o
        return self._transaction(faire)

    def delier(self, source_ref: str, type_ref: str, cible_ref: str) -> str:
        def faire() -> str:
            s, c = resoudre(self.cx, source_ref), resoudre(self.cx, cible_ref)
            tr, inverse = self._type_relation(type_ref, s)
            self._pas_calcule(tr)
            if inverse:
                s, c = c, s
            avant = self._etat(s)
            ids = [r[0] for r in self.cx.execute(
                "SELECT id FROM relation WHERE type_relation_id=? AND ((source_id=? AND cible_id=?) "
                "OR (source_id=? AND cible_id=? AND (SELECT symetrique FROM type_relation WHERE id=?)))",
                (tr, s, c, c, s, tr))]
            if not ids:
                raise ErreurEdition("ce lien n'existe pas")
            for rid in ids:
                self.cx.execute("DELETE FROM citation WHERE cible_table='relation' AND cible_id=?", (str(rid),))
                self.cx.execute("DELETE FROM relation WHERE id=?", (rid,))
            self._recalculer(calculs.concernes(self.cx, s, tr), deja_historisee=s)
            self._historiser(s, "modification", avant, self._etat(s))
            return s
        return self._transaction(faire)

    def retyper(self, source_ref: str, ancien_ref: str, cible_ref: str, nouveau_ref: str) -> list[str]:
        """Change le type d'un lien existant, en gardant ses dates et ses sources. ``nouveau_ref`` précédé de
        « ~ » (ou donné par son libellé inverse) : le lien est aussi retourné (la cible devient la source).
        Ex. ``retyper("France (3e)", "Membre de", "Empire colonial français", "Empire colonial")``.
        Renvoie les fiches changées (celles qui portaient ou portent désormais le lien)."""
        def faire() -> list[str]:
            s, c = resoudre(self.cx, source_ref), resoudre(self.cx, cible_ref)
            ancien, inv_a = self._type_relation(ancien_ref, s)
            nouveau, inv_n = self._type_relation(nouveau_ref, s)
            for tr in (ancien, nouveau):
                self._pas_calcule(tr)
            vs, vc = (c, s) if inv_a else (s, c)
            r = self.cx.execute("SELECT id FROM relation WHERE type_relation_id=? AND source_id=? AND cible_id=?",
                                (ancien, vs, vc)).fetchone()
            if not r:
                raise ErreurEdition("ce lien n'existe pas")
            ns, nc = (c, s) if inv_n else (s, c)
            if self.cx.execute("SELECT symetrique FROM type_relation WHERE id=?", (nouveau,)).fetchone()[0]:
                ns, nc = min(ns, nc), max(ns, nc)
            if (ns, nc, nouveau) == (vs, vc, ancien):
                raise ErreurEdition("rien à changer")
            if self.cx.execute("SELECT 1 FROM relation WHERE type_relation_id=? AND source_id=? AND cible_id=?",
                               (nouveau, ns, nc)).fetchone():
                raise ErreurEdition("ce lien existe déjà avec le nouveau type : retirer plutôt l'ancien (delier)")
            touchees = list(dict.fromkeys([vs, ns]))
            avant = {o: self._etat(o) for o in touchees}
            ordre = self.cx.execute("SELECT coalesce(max(ordre), -1) + 1 FROM relation WHERE source_id=? "
                                    "AND type_relation_id=?", (ns, nouveau)).fetchone()[0]
            self.cx.execute("UPDATE relation SET type_relation_id=?, source_id=?, cible_id=?, ordre=? WHERE id=?",
                            (nouveau, ns, nc, ordre, r[0]))
            self._pas_reciproque(nouveau, ns, nc)
            for o in touchees:
                self._recalculer(calculs.concernes(self.cx, o, ancien), deja_historisee=o)
                self._recalculer(calculs.concernes(self.cx, o, nouveau), deja_historisee=o)
                self._historiser(o, "modification", avant[o], self._etat(o))
            return touchees
        return self._transaction(faire)

    def symetriser(self, code: str, appliquer: bool = False) -> dict:
        """Rend symétrique un type de lien rangé à sens unique alors qu'il vaut dans les deux sens
        (« Parallèles » : Paris ↔ Paris (26)) : le catalogue le déclare symétrique (plus de libellé inverse), et
        chaque paire de fiches n'a plus qu'un lien, rangé comme ``lier`` range un lien symétrique (du plus petit
        identifiant au plus grand). Les citations des liens en double passent sur le lien gardé ; une règle de
        modèle posée sur le sens entrant devient celle du lien (s'il n'y en a pas déjà une). Chaque fiche changée
        reçoit une ligne d'historique. Sans ``appliquer`` : seulement compter, rien n'est écrit."""
        def faire() -> dict:
            r = self.cx.execute("SELECT id, symetrique FROM type_relation WHERE code = ? COLLATE NOCASE",
                                (code,)).fetchone()
            if not r:
                raise ErreurEdition(f"type de lien inconnu : « {code} »")
            tr = r[0]
            garde: dict[tuple[str, str], int] = {}
            doublons, retournes = [], []
            for rid, src, cib in self.cx.execute(
                    "SELECT id, source_id, cible_id FROM relation WHERE type_relation_id=? "
                    "ORDER BY source_id > cible_id, id", (tr,)).fetchall():  # les liens déjà bien rangés d'abord
                cle = (min(src, cib), max(src, cib))
                if cle in garde:
                    doublons.append((rid, src, garde[cle]))
                else:
                    garde[cle] = rid
                    if src > cib:
                        retournes.append((rid, src, cib))
            fiches = {x[1] for x in doublons} | {x[1] for x in retournes} | {x[2] for x in retournes}
            types_regles = [x[0] for x in self.cx.execute(
                "SELECT DISTINCT type_id FROM regle_lien WHERE type_relation_id=? AND sens='entrant'", (tr,))]
            bilan = {"lien": code, "deja_symetrique": bool(r[1]), "doublons_retires": len(doublons),
                     "liens_retournes": len(retournes), "fiches": len(fiches), "modeles": len(types_regles)}
            if not appliquer:
                return bilan
            avant = {o: self._etat(o) for o in fiches | set(types_regles)}
            for rid, _, gardee in doublons:
                self.cx.execute("UPDATE citation SET cible_id=? WHERE cible_table='relation' AND cible_id=?",
                                (str(gardee), str(rid)))
                self.cx.execute("DELETE FROM relation WHERE id=?", (rid,))
            for rid, src, cib in retournes:
                self.cx.execute("UPDATE relation SET source_id=?, cible_id=? WHERE id=?", (cib, src, rid))
            self.cx.execute("UPDATE type_relation SET symetrique=1, libelle_inverse=NULL, sans_reciproque=0 "
                            "WHERE id=?", (tr,))
            for t in types_regles:  # un lien symétrique n'a qu'une règle, celle du sens « sortant »
                self.cx.execute("UPDATE OR IGNORE regle_lien SET sens='sortant' WHERE type_id=? AND "
                                "type_relation_id=? AND sens='entrant'", (t, tr))
                self.cx.execute("DELETE FROM regle_lien WHERE type_id=? AND type_relation_id=? AND sens='entrant'",
                                (t, tr))
            for t in [x[0] for x in self.cx.execute(  # de même pour les limites « au plus N »
                    "SELECT type_id FROM limite_propriete WHERE nature='lien' AND code=? AND sens='entrant'", (tr,))]:
                self.cx.execute("UPDATE OR IGNORE limite_propriete SET sens='sortant' WHERE type_id=? AND "
                                "nature='lien' AND code=? AND sens='entrant'", (t, tr))
                self.cx.execute("DELETE FROM limite_propriete WHERE type_id=? AND nature='lien' AND code=? "
                                "AND sens='entrant'", (t, tr))
            for o, etat in avant.items():
                apres = self._etat(o)
                if apres != etat:
                    self._historiser(o, "modification", etat, apres)
            return bilan
        return self._transaction(faire)

    def recalculer(self) -> int:
        """Recalcule tous les liens calculés de la base (après avoir déclaré un nouveau calcul, par exemple).
        Renvoie le nombre de fiches changées."""
        def faire() -> int:
            a_refaire: dict[str, set[str]] = {}
            for calcule, chemin in calculs.chemins(self.cx).items():
                a_refaire[calcule] = {r[0] for r in self.cx.execute(
                    "SELECT source_id FROM relation WHERE type_relation_id IN (?,?)", (chemin[0], calcule))}
            return self._recalculer(a_refaire)
        return self._transaction(faire)
