"""Corrections en masse, toutes faites, pour la ligne de commande (Claude dans le cloud surtout).

Elles remplacent les petits scripts écrits à la main pour chaque correction de données :

- ``modifier``          les changements de ``modifier`` (classer, déclasser ou remplacer un classement, état,
                        statut canonique, type, champs, ajout à la note, sources) sur toutes les fiches d'un filtre ;
- ``retyper_liens``     changer le type de tous les liens d'un type (en gardant dates et sources) ;
- ``dedoublonner``      fondre les liens en double (même type, mêmes fiches) ou retirer ceux d'un type
                        quand un autre lien relie déjà les mêmes fiches ;
- ``supprimer``         mettre à la corbeille les fiches d'un filtre (restaurables) ;
- ``renommer_type_lien`` changer le nom d'un type de lien (catalogue) ;
- ``fondre_modeles``    fondre des modèles proches en un seul : chaque fiche garde le nom de son ancien
                        modèle en classement (axe « Sorte »), et les anciens modèles partent à la corbeille ;
- ``fusionner``         fondre des fiches en double : la fiche gardée reçoit noms, note, liens et sources de
                        l'autre, qui part à la corbeille.

Toutes suivent les mêmes règles :

- un **filtre** de fiches commun (``Filtre`` : type, classement, nom, liste d'identifiants, fiches vides) ;
  pour les liens, il porte sur la fiche qui porte le lien (sa source) ;
- **aperçu par défaut** : rien n'est écrit tant que ``appliquer`` n'est pas vrai ;
- tout ou rien : les changements sont faits dans une seule transaction ;
- passage par ``Edition`` : une ligne d'historique par fiche changée (donc envoyée par ``envoyer``),
  liens calculés remis à jour, règles des modèles respectées (une fiche refusée est sautée et comptée) ;
- un **bilan** (``Bilan``) : un résumé court, et un journal ligne à ligne (fichier TSV) des fiches touchées.
"""

import csv
import io
import sqlite3
from dataclasses import dataclass, field
from pathlib import Path

from omnipotent import calculs, modeles
from omnipotent.edition import (
    INVERSE,
    Edition,
    ErreurEdition,
    _sous_types,
    citations,
    nom_principal,
    resoudre,
    resoudre_type,
    type_de,
)

# colonnes de date d'un lien : reprises sur le lien gardé quand il n'en a pas
_DATES = ("debut_giga", "debut_reste", "debut_precision", "debut_horloge",
          "fin_giga", "fin_reste", "fin_precision", "fin_horloge",
          "evenement_debut_id", "evenement_fin_id", "selon_id", "statut_canonique")


@dataclass
class Bilan:
    """Ce qu'une correction a fait (ou ferait, en aperçu)."""
    commande: str
    description: str
    applique: bool
    lignes: list[tuple[str, str, str, str]] = field(default_factory=list)  # (id, nom, type, changement)
    refus: list[tuple[str, str, str, str]] = field(default_factory=list)  # (id, nom, type, raison)
    compte: int = 0  # éléments changés (liens, classements, fiches) : peut dépasser le nombre de fiches
    remarques: list[str] = field(default_factory=list)  # lignes ajoutées au résumé (modèles, règles…)

    def noter(self, cx: sqlite3.Connection, o: str, changement: str) -> None:
        self.lignes.append((o, nom_principal(cx, o), type_de(cx, o), changement))

    def refuser(self, cx: sqlite3.Connection, o: str, raison: str) -> None:
        self.refus.append((o, nom_principal(cx, o), type_de(cx, o), raison))

    @property
    def fiches(self) -> int:
        return len({x[0] for x in self.lignes})

    def resume(self, exemples: int = 5) -> str:
        """Quelques lignes, quelle que soit la taille de la correction."""
        etat = "fait" if self.applique else "aperçu, rien n'est écrit (relancer avec --appliquer)"
        sur = f" sur {self.fiches} fiche(s)" if self.lignes else ""
        lignes = [f"{self.description} : {self.compte} changement(s){sur} — {etat}."] + self.remarques
        if self.lignes and exemples:
            noms = list(dict.fromkeys(x[1] for x in self.lignes))
            lignes.append("Exemples : " + ", ".join(noms[:exemples])
                          + (f" (+ {len(noms) - exemples})" if len(noms) > exemples else ""))
        if self.refus:
            raisons: dict[str, int] = {}
            for x in self.refus:
                raisons[x[3]] = raisons.get(x[3], 0) + 1
            lignes.append(f"Sautés (refusés) : {len(self.refus)} — " + " ; ".join(
                f"{r} ({n})" for r, n in sorted(raisons.items(), key=lambda x: -x[1])[:3]))
        return "\n".join(lignes)

    def tsv(self) -> str:
        """Le journal : une ligne par changement (id, nom, type, changement), puis les refus."""
        f = io.StringIO()
        w = csv.writer(f, delimiter="\t", lineterminator="\n")
        w.writerow(["id", "nom", "type", "changement"])
        w.writerows(self.lignes)
        w.writerows((o, n, t, f"SAUTÉ : {r}") for o, n, t, r in self.refus)
        return f.getvalue()

    def en_dict(self) -> dict:
        return {"commande": self.commande, "description": self.description, "applique": self.applique,
                "changements": self.compte, "fiches": self.fiches, "refus": len(self.refus),
                "remarques": self.remarques}


def ecrire_journal(bilan: Bilan, dossier: Path, horodatage: str) -> Path:
    """Range le journal dans ``dossier`` (créé au besoin) ; renvoie son chemin."""
    dossier.mkdir(parents=True, exist_ok=True)
    chemin = dossier / f"{horodatage}_{bilan.commande}{'' if bilan.applique else '_apercu'}.tsv"
    chemin.write_text(bilan.tsv(), encoding="utf-8")
    return chemin


# -- filtre de fiches -------------------------------------------------------------------------------

@dataclass
class Filtre:
    """Fiches visées (hors corbeille). Les critères donnés s'ajoutent (toutes les conditions à la fois).

    ``types`` : codes de types, sous-types compris ; ``classes`` / ``sauf_classes`` : « axe:terme » ;
    ``nom`` : texte contenu dans un des noms (sans tenir compte des majuscules) ; ``ids`` : identifiants
    (ou noms exacts) ; ``vides`` : ni note, ni champ, ni lien, ni classement, ni source, ni image ; pas une source citée ailleurs, ni la fiche d'un modèle ou d'un terme ;
    ``forme`` : « ponctuel » (une date, ni fin ni événement de début ou de fin) ou « prolongé » (une fin, ou un
    événement de début ou de fin) : pour ranger les fiches d'un modèle mixte selon leur famille ; ``sous`` : rangées
    sous ces fiches (identifiant ou nom exact), à n'importe quel niveau, par les liens au rôle parent."""
    types: list[str] = field(default_factory=list)
    classes: list[str] = field(default_factory=list)
    sauf_classes: list[str] = field(default_factory=list)
    nom: str | None = None
    ids: list[str] | None = None
    vides: bool = False
    forme: str | None = None
    sans_source: bool = False
    sous: list[str] = field(default_factory=list)

    def vide(self) -> bool:
        return not (self.types or self.classes or self.sauf_classes or self.nom or self.ids is not None
                    or self.vides or self.forme or self.sans_source or self.sous)

    def condition(self, cx: sqlite3.Connection, e: Edition, alias: str = "o") -> tuple[str, list]:
        """(SQL, paramètres) à mettre dans un WHERE sur la table ``objet`` nommée ``alias``."""
        sql, p = [f"{alias}.supprime_le IS NULL"], []
        if self.types:
            ids = sorted({t for code in self.types for t in _sous_types(cx, resoudre_type(cx, code))})
            sql.append(f"{alias}.type_id IN ({','.join('?' * len(ids))})")
            p += ids
        for ref in self.classes:  # classée ainsi, ou son modèle a ce tag obligatoire
            from omnipotent import tags
            condition, params = tags.sql_a_le_tag(cx, alias, e._terme(ref))
            sql.append(condition)
            p += params
        for ref in self.sauf_classes:
            from omnipotent import tags
            condition, params = tags.sql_a_le_tag(cx, alias, e._terme(ref))
            sql.append(f"NOT {condition}")
            p += params
        if self.nom:
            sql.append(f"{alias}.id IN (SELECT objet_id FROM nom WHERE instr(lower(texte), lower(?)) > 0)")
            p.append(self.nom)
        if self.ids is not None:
            ids = sorted({resoudre(cx, i) for i in self.ids})
            sql.append(f"{alias}.id IN ({','.join('?' * len(ids))})" if ids else "0")
            p += ids
        if self.vides:
            sql.append(
                f"NOT EXISTS (SELECT 1 FROM note n WHERE n.objet_id = {alias}.id AND trim(n.markdown) != '') "
                f"AND NOT EXISTS (SELECT 1 FROM valeur v WHERE v.objet_id = {alias}.id) "
                f"AND NOT EXISTS (SELECT 1 FROM relation r JOIN objet x ON x.id = r.cible_id "
                f"WHERE r.source_id = {alias}.id AND x.supprime_le IS NULL) "
                f"AND NOT EXISTS (SELECT 1 FROM relation r JOIN objet x ON x.id = r.source_id "
                f"WHERE r.cible_id = {alias}.id AND x.supprime_le IS NULL) "
                f"AND NOT EXISTS (SELECT 1 FROM classement c WHERE c.objet_id = {alias}.id) "
                f"AND NOT EXISTS (SELECT 1 FROM citation c WHERE c.cible_table = 'objet' AND c.cible_id = {alias}.id) "
                f"AND NOT EXISTS (SELECT 1 FROM citation c WHERE c.source_id = {alias}.id) "
                f"AND NOT EXISTS (SELECT 1 FROM piece_jointe j WHERE j.objet_id = {alias}.id) "
                f"AND NOT EXISTS (SELECT 1 FROM type t WHERE t.objet_id = {alias}.id) "
                f"AND NOT EXISTS (SELECT 1 FROM terme t WHERE t.objet_id = {alias}.id)")
        if self.sans_source:  # aucune source, ni sur elle ni sur ses propriétés (la provenance Notion ne compte pas)
            sql.append(
                f"NOT EXISTS (SELECT 1 FROM citation c WHERE c.cible_table = 'objet' AND c.cible_id = {alias}.id "
                f"AND c.role != 'provenance') "
                f"AND NOT EXISTS (SELECT 1 FROM citation c JOIN valeur v ON c.cible_table = 'valeur' "
                f"AND c.cible_id = CAST(v.id AS TEXT) WHERE v.objet_id = {alias}.id) "
                f"AND NOT EXISTS (SELECT 1 FROM citation c JOIN relation r ON c.cible_table = 'relation' "
                f"AND c.cible_id = CAST(r.id AS TEXT) WHERE r.source_id = {alias}.id)")
        if self.forme:
            from omnipotent import formes
            sql.append(formes.sql_forme(alias, self.forme))
        for haut in self.sous:  # rangée sous cette fiche, à tout niveau (elle-même non comprise)
            from omnipotent.edition import hierarchie
            hierarchie.verifier_haut(cx, haut)
            condition, params = hierarchie.sql_sous(cx, f"{alias}.id", haut, compris=False)
            sql.append(condition)
            p += params
        return " AND ".join(sql), p

    def fiches(self, cx: sqlite3.Connection, e: Edition) -> list[str]:
        sql, p = self.condition(cx, e)
        return [r[0] for r in cx.execute(f"SELECT o.id FROM objet o WHERE {sql} ORDER BY o.id", p)]

    def texte(self) -> str:
        morceaux = ([f"type {', '.join(self.types)}"] if self.types else []) \
            + [f"classées « {c} »" for c in self.classes] + [f"non classées « {c} »" for c in self.sauf_classes] \
            + ([f"nom contenant « {self.nom} »"] if self.nom else []) \
            + ([f"{len(self.ids)} fiche(s) listée(s)"] if self.ids is not None else []) \
            + (["vides"] if self.vides else []) + ([f"forme {self.forme}"] if self.forme else []) \
            + (["sans source"] if self.sans_source else []) + [f"rangées sous « {h} »" for h in self.sous]
        return " ; ".join(morceaux)


def lire_ids(chemin: str | Path) -> list[str]:
    """Identifiants lus dans un fichier : un par ligne, ou la première colonne d'un TSV (un journal de
    correction convient). Lignes vides, « id » d'en-tête et lignes commençant par « # » ignorées."""
    ids = []
    for ligne in Path(chemin).read_text(encoding="utf-8").splitlines():
        x = ligne.split("\t", 1)[0].strip()
        if x and x != "id" and not x.startswith("#"):
            ids.append(x)
    return ids


# -- outils -----------------------------------------------------------------------------------------

def _type_lien(cx: sqlite3.Connection, ref: str) -> tuple[str, bool]:
    """(identifiant, retourné ?) d'un type de lien donné par son code, « ~code », son libellé ou son libellé
    inverse ; refuse un nom ambigu (une correction en masse ne devine pas)."""
    if ref.startswith(INVERSE):
        r = cx.execute("SELECT id FROM type_relation WHERE code = ? COLLATE NOCASE", (ref[len(INVERSE):],)).fetchone()
        if r:
            return r[0], True
    r = cx.execute("SELECT id FROM type_relation WHERE code = ? COLLATE NOCASE", (ref,)).fetchone()
    if r:
        return r[0], False
    trouves = [(x[0], False) for x in cx.execute("SELECT id FROM type_relation WHERE libelle = ? COLLATE NOCASE",
                                                 (ref,))]
    trouves += [(x[0], True) for x in cx.execute(
        "SELECT id FROM type_relation WHERE libelle_inverse = ? COLLATE NOCASE", (ref,))]
    if len(trouves) == 1:
        return trouves[0]
    if not trouves:
        raise ErreurEdition(f"type de lien inconnu : « {ref} » (liste : « types-relation »)")
    codes = ", ".join(cx.execute("SELECT code FROM type_relation WHERE id=?", (t,)).fetchone()[0] for t, _ in trouves)
    raise ErreurEdition(f"« {ref} » est ambigu, donner le code parmi : {codes}")


def _code(cx: sqlite3.Connection, tr: str) -> str:
    return cx.execute("SELECT code FROM type_relation WHERE id=?", (tr,)).fetchone()[0]


def _symetrique(cx: sqlite3.Connection, tr: str) -> bool:
    return bool(cx.execute("SELECT symetrique FROM type_relation WHERE id=?", (tr,)).fetchone()[0])


def _fondre(cx: sqlite3.Connection, garde: int, retire: int) -> None:
    """Supprime le lien ``retire`` après avoir reporté sur ``garde`` ses sources, ses qualificatifs et ses
    dates (seulement celles que ``garde`` n'a pas) : rien ne se perd."""
    cx.execute("UPDATE citation SET cible_id=? WHERE cible_table='relation' AND cible_id=?", (str(garde), str(retire)))
    cx.execute("INSERT OR IGNORE INTO relation_qualificatif (relation_id, terme_id) "
               "SELECT ?, terme_id FROM relation_qualificatif WHERE relation_id=?", (garde, retire))
    for col in _DATES:
        cx.execute(f"UPDATE relation SET {col} = (SELECT {col} FROM relation WHERE id=?) "
                   f"WHERE id=? AND {col} IS NULL", (retire, garde))
    cx.execute("DELETE FROM relation WHERE id=?", (retire,))


class _Fiches:
    """Photos « avant » des fiches touchées, puis historique et liens calculés une fois tout fait."""

    def __init__(self, e: Edition, appliquer: bool):
        self.e, self.appliquer, self.avant, self.liens = e, appliquer, {}, {}

    def toucher(self, o: str, type_relation: str | None = None) -> None:
        if not self.appliquer:  # aperçu : pas de photo (coûteuse), rien ne sera historisé
            return
        if o not in self.avant:
            self.avant[o] = self.e._etat(o)
        if type_relation:
            self.liens.setdefault(o, set()).add(type_relation)

    def finir(self) -> None:
        for o, trs in self.liens.items():
            for tr in trs:
                self.e._recalculer(calculs.concernes(self.e.cx, o, tr), deja_historisee=o)
        for o, avant in self.avant.items():
            apres = self.e._etat(o)
            if apres != avant:
                self.e._historiser(o, "modification", avant, apres)


def _executer(e: Edition, appliquer: bool, travail) -> None:
    """Lance ``travail(fiches)`` : en aperçu dans une transaction annulée à la fin (rien n'est écrit, mais les
    refus des modèles sont bien comptés), sinon dans une transaction gardée si tout réussit."""
    cx = e.cx
    if cx.in_transaction:
        cx.commit()
    cx.execute("BEGIN")
    try:
        fiches = _Fiches(e, appliquer)
        travail(fiches)
        if appliquer:
            fiches.finir()
            cx.execute("COMMIT")
        else:
            cx.execute("ROLLBACK")
    except BaseException:
        cx.execute("ROLLBACK")
        raise


# -- corrections ------------------------------------------------------------------------------------

def modifier(e: Edition, filtre: Filtre | None = None, classer: list[str] = (), declasser: list[str] = (),
             etat: str | None = None, type_code: str | None = None, champs: dict[str, str] | None = None,
             retirer_champs: list[str] = (), ajout_note: str | None = None, sources: list[str] = (),
             extrait: str | None = None, creer_champ: bool = False, statut: str | None = None,
             appliquer: bool = False) -> Bilan:
    """``modifier`` sur toutes les fiches du filtre (les mêmes changements que pour une fiche, sauf le nom, les
    autres noms et la note entière, propres à chaque fiche).

    Classements : la n-ième ``declasser`` est remplacée par la n-ième ``classer`` (dates du classement gardées ;
    une fiche qui a déjà le nouveau perd seulement l'ancien) ; les ``classer`` en plus sont ajoutés. Une fiche
    qui n'a pas le classement à retirer, ou le champ à retirer, n'est pas en faute : elle ne change pas. Sans
    critère de filtre, il faut un ``declasser`` : les fiches visées sont alors celles qui ont ce classement.
    Une fiche que son modèle refuse (classement interdit, limite « au plus N »…) est sautée et comptée."""
    cx, filtre, champs = e.cx, filtre or Filtre(), champs or {}
    from omnipotent.edition import ETATS, STATUTS
    if not (classer or declasser or etat or statut or type_code or champs or retirer_champs or ajout_note or sources):
        raise ErreurEdition("rien à modifier : --classer, --declasser, --etat, --statut, --nouveau-type, --champ, "
                            "--retirer-champ, --ajout-note ou --source")
    if statut and statut not in STATUTS:
        raise ErreurEdition(f"statut inconnu : « {statut} » (au choix : {', '.join(STATUTS)})")
    if etat and etat not in ETATS:
        raise ErreurEdition(f"état inconnu : « {etat} » (au choix : {', '.join(ETATS)})")
    if filtre.vide() and not declasser:
        raise ErreurEdition("donner au moins un critère (--type, --classe, --nom-contient, --ids, --vides…) "
                            "ou un --declasser : on ne modifie pas toute la base")
    termes_retires = [(ref, e._terme(ref)) for ref in declasser]
    termes_ajoutes = [(ref, e._terme(ref)) for ref in classer]
    if any(t == n for (_, t), (_, n) in zip(termes_retires, termes_ajoutes)):
        raise ErreurEdition("l'ancien et le nouveau classement sont les mêmes")
    type_id = resoudre_type(cx, type_code) if type_code else None
    axe_de = lambda t: cx.execute("SELECT a.code FROM terme t JOIN axe a ON a.id = t.axe_id WHERE t.id=?",
                                  (t,)).fetchone()[0]
    quoi = [f"« {r} » → « {n} »" for (r, _), (n, _) in zip(termes_retires, termes_ajoutes)] \
        + [f"retirer « {r} »" for r, _ in termes_retires[len(termes_ajoutes):]] \
        + [f"classer « {n} »" for n, _ in termes_ajoutes[len(termes_retires):]] \
        + ([f"état « {etat} »"] if etat else []) + ([f"statut « {statut} »"] if statut else []) \
        + ([f"type « {type_code} »"] if type_code else []) \
        + [f"{c} = {v}" for c, v in champs.items()] + [f"retirer le champ {c}" for c in retirer_champs] \
        + (["note complétée"] if ajout_note else []) + ([f"{len(sources)} source(s)"] if sources else [])
    b = Bilan("modifier", ", ".join(quoi) + (f" ({filtre.texte()})" if not filtre.vide() else ""), appliquer)

    sources_ids: list[tuple[str, str | None]] = []  # rempli dans la transaction (une URL crée sa source)

    def changer(o: str) -> list[str]:
        """Fait les changements sur la fiche ``o`` ; renvoie ce qui a changé (vide : rien)."""
        faits = []
        for i, (ref, t) in enumerate(termes_retires):
            nouveau = termes_ajoutes[i] if i < len(termes_ajoutes) else None
            for (cid,) in cx.execute("SELECT id FROM classement WHERE objet_id=? AND terme_id=? ORDER BY id",
                                     (o, t)).fetchall():
                if nouveau and not cx.execute("SELECT 1 FROM classement WHERE objet_id=? AND terme_id=?",
                                              (o, nouveau[1])).fetchone():
                    if axe_de(nouveau[1]) == axe_de(t):  # l'ancien part : le nombre de termes de l'axe ne change pas
                        modeles.verifier_propriete(cx, o, modeles.AXE + axe_de(nouveau[1]))
                    else:
                        e._verifier_classement(o, nouveau[1])
                    cx.execute("UPDATE classement SET terme_id=? WHERE id=?", (nouveau[1], cid))
                    faits.append(f"« {ref} » → « {nouveau[0]} »")
                else:
                    cx.execute("DELETE FROM classement WHERE id=?", (cid,))
                    faits.append(f"retiré « {ref} »" + (f" (a déjà « {nouveau[0]} »)" if nouveau else ""))
        for ref, t in termes_ajoutes[len(termes_retires):]:
            if not cx.execute("SELECT 1 FROM classement WHERE objet_id=? AND terme_id=?", (o, t)).fetchone():
                e._verifier_classement(o, t)
                cx.execute("INSERT INTO classement (objet_id, terme_id) VALUES (?,?)", (o, t))
                faits.append(f"classé « {ref} »")
        if type_id and cx.execute("UPDATE objet SET type_id=? WHERE id=? AND type_id IS NOT ?",
                                  (type_id, o, type_id)).rowcount:
            faits.append(f"type « {type_code} »")
        for code, valeur in champs.items():
            avant = cx.execute("SELECT * FROM valeur WHERE objet_id=? ORDER BY id", (o,)).fetchall()
            e._poser_valeur(o, code, valeur, creer_champ)
            if [tuple(r) for r in cx.execute("SELECT * FROM valeur WHERE objet_id=? ORDER BY id", (o,))] \
                    != [tuple(r) for r in avant]:
                faits.append(f"{code} = {valeur}")
        for code in retirer_champs:
            try:
                champ = e._champ(o, code, False, "")
            except ErreurEdition:  # champ que ce type n'a pas : rien à retirer
                continue
            if cx.execute("DELETE FROM valeur WHERE objet_id=? AND champ_id=?", (o, champ["id"])).rowcount:
                faits.append(f"retiré le champ {code}")
        if etat or statut:
            avant_e, avant_s = cx.execute("SELECT etat_redaction, statut_canonique FROM objet WHERE id=?",
                                          (o,)).fetchone()
            if etat and etat != avant_e:
                cx.execute("UPDATE objet SET etat_redaction=? WHERE id=?", (etat, o))
                faits.append(f"état « {avant_e} » → « {etat} »")
            if statut and statut != avant_s:
                cx.execute("UPDATE objet SET statut_canonique=? WHERE id=?", (statut, o))
                faits.append(f"statut « {avant_s} » → « {statut} »")
        if ajout_note:
            ancien = cx.execute("SELECT markdown FROM note WHERE objet_id=?", (o,)).fetchone()
            base = ancien[0] if ancien else ""
            cx.execute("DELETE FROM note WHERE objet_id=?", (o,))
            cx.execute("INSERT INTO note (objet_id, markdown) VALUES (?,?)",
                       (o, (base.rstrip() + "\n\n" + ajout_note) if base.strip() else ajout_note))
            e._rafraichir_recherche(o)
            faits.append("note complétée")
        nouvelles = [ref for ref, (sid, url) in zip(sources, sources_ids) if not cx.execute(
            "SELECT 1 FROM citation WHERE cible_table='objet' AND cible_id=? AND source_id=? "
            "AND localisation IS ?", (o, sid, url)).fetchone()]
        if nouvelles:
            e._citer("objet", o, nouvelles, extrait)
            faits.append(f"{len(nouvelles)} source(s) ajoutée(s)")
        return faits

    def travail(fiches: _Fiches) -> None:
        sources_ids[:] = [e._source(ref) for ref in sources]  # erreur tout de suite si une source est inconnue
        sql, p = filtre.condition(cx, e)
        if filtre.vide():  # seulement les fiches qui ont un des classements à retirer
            sql += f" AND o.id IN (SELECT objet_id FROM classement WHERE terme_id IN " \
                   f"({','.join('?' * len(termes_retires))}))"
            p = [*p, *(t for _, t in termes_retires)]
        for (o,) in cx.execute(f"SELECT o.id FROM objet o WHERE {sql} ORDER BY o.id", p).fetchall():
            cx.execute("SAVEPOINT fiche")
            try:
                faits = changer(o)
                if faits and appliquer:  # refaire après la photo « avant » de l'historique (seulement si ça change)
                    cx.execute("ROLLBACK TO fiche")
                    fiches.toucher(o)
                    faits = changer(o)
            except (modeles.ErreurModele, ErreurEdition) as err:
                cx.execute("ROLLBACK TO fiche")
                cx.execute("RELEASE fiche")
                b.refuser(cx, o, str(err))
                continue
            cx.execute("RELEASE fiche")
            for f in faits:
                b.noter(cx, o, f)
            b.compte += len(faits)

    _executer(e, appliquer, travail)
    return b


def retyper_liens(e: Edition, ancien: str, nouveau: str, filtre: Filtre | None = None,
                  appliquer: bool = False) -> Bilan:
    """Tous les liens de type ``ancien`` (portés par les fiches du filtre) prennent le type ``nouveau``, en
    gardant dates et sources. ``nouveau`` donné par « ~code » ou par son libellé inverse : les liens sont aussi
    retournés. Si le même lien existe déjà avec le nouveau type, l'ancien y est fondu (sources et dates
    reportées). Un lien que le modèle interdit, ou à sens unique déjà présent dans l'autre sens, est sauté."""
    cx, filtre = e.cx, filtre or Filtre()
    t_ancien, inv_a = _type_lien(cx, ancien)
    t_nouveau, inv_n = _type_lien(cx, nouveau)
    retourne = inv_a != inv_n
    for tr in (t_ancien, t_nouveau):
        e._pas_calcule(tr)
    if t_ancien == t_nouveau and not retourne:
        raise ErreurEdition("l'ancien et le nouveau type sont les mêmes")
    sym = _symetrique(cx, t_nouveau)
    strict = bool(cx.execute("SELECT sans_reciproque FROM type_relation WHERE id=?", (t_nouveau,)).fetchone()[0])
    b = Bilan("retyper", f"liens « {_code(cx, t_ancien)} » → « {('~' if retourne else '') + _code(cx, t_nouveau)} »"
              + (f" ({filtre.texte()})" if not filtre.vide() else ""), appliquer)

    def travail(fiches: _Fiches) -> None:
        sql, p = filtre.condition(cx, e)
        for rid, s, c in cx.execute(f"SELECT r.id, r.source_id, r.cible_id FROM relation r "
                                    f"JOIN objet o ON o.id = r.source_id JOIN objet x ON x.id = r.cible_id "
                                    f"WHERE r.type_relation_id = ? AND x.supprime_le IS NULL AND {sql} "
                                    f"ORDER BY r.source_id, r.id", (t_ancien, *p)).fetchall():
            ns, nc = (c, s) if retourne else (s, c)
            if sym:
                ns, nc = min(ns, nc), max(ns, nc)
            existant = cx.execute("SELECT id FROM relation WHERE type_relation_id=? AND source_id=? AND cible_id=? "
                                  "AND id != ?", (t_nouveau, ns, nc, rid)).fetchone()
            if not existant:
                if strict and cx.execute("SELECT 1 FROM relation WHERE type_relation_id=? AND source_id=? "
                                         "AND cible_id=?", (t_nouveau, nc, ns)).fetchone():
                    b.refuser(cx, s, f"« {nom_principal(cx, nc)} » a déjà ce lien dans l'autre sens")
                    continue
                try:
                    modeles.verifier_lien(cx, t_nouveau, ns, nc)
                    modeles.verifier_nombre(cx, ns, (t_nouveau, "sortant"))  # limite « au plus N », deux côtés
                    modeles.verifier_nombre(cx, nc, (t_nouveau, "sortant" if sym else "entrant"))
                except modeles.ErreurModele as err:
                    b.refuser(cx, s, str(err))
                    continue
            fiches.toucher(s, t_ancien)
            fiches.toucher(ns, t_nouveau)
            if existant:
                _fondre(cx, existant[0], rid)
                b.noter(cx, s, f"lien vers « {nom_principal(cx, c)} » fondu dans le lien « {_code(cx, t_nouveau)} » "
                               "déjà présent")
            else:
                ordre = cx.execute("SELECT coalesce(max(ordre), -1) + 1 FROM relation WHERE source_id=? "
                                   "AND type_relation_id=?", (ns, t_nouveau)).fetchone()[0]
                cx.execute("UPDATE relation SET type_relation_id=?, source_id=?, cible_id=?, ordre=? WHERE id=?",
                           (t_nouveau, ns, nc, ordre, rid))
                b.noter(cx, s, f"lien vers « {nom_principal(cx, c)} » : « {_code(cx, t_ancien)} » → "
                               f"« {_code(cx, t_nouveau)} »" + (" (retourné)" if retourne else ""))
            b.compte += 1

    _executer(e, appliquer, travail)
    return b


def dedoublonner(e: Edition, lien: str | None = None, si: list[str] = (), filtre: Filtre | None = None,
                 appliquer: bool = False) -> Bilan:
    """Sans ``si`` : fond les liens en double (même type, mêmes fiches, dans le même sens ou, pour un lien
    symétrique, dans l'autre), tous types ou seulement ``lien``. Le lien gardé est le plus renseigné (dates)
    puis le plus ancien ; il reçoit les sources et dates des autres.

    Avec ``si`` (types de lien, « ~code » = dans l'autre sens) : retire chaque lien de type ``lien`` quand un
    des liens ``si`` relie déjà les mêmes fiches (ex. « Factions » d'un événement qui double « Apparition »
    de la faction : ``dedoublonner("Histoire:Factions (événements)", ["~Factions:Apparition"])``). Ses
    sources et dates passent sur le lien qui le double."""
    cx, filtre = e.cx, filtre or Filtre()
    tr = None
    if lien:
        tr, inv = _type_lien(cx, lien)
        if inv:
            raise ErreurEdition("donner le type de lien sans « ~ » (sens dans lequel il est rangé)")
        e._pas_calcule(tr)
    elif si:
        raise ErreurEdition("avec --si, donner le type de lien à retirer")
    doubleurs = []
    for ref in si:
        t, inv = _type_lien(cx, ref)
        if t == tr and not inv:
            raise ErreurEdition("un lien ne se double pas lui-même : voir la commande sans --si")
        doubleurs.append((t, inv, ref))
    b = Bilan("delier", ((f"liens « {_code(cx, tr)} » doublés par " + ", ".join(f"« {r} »" for *_, r in doubleurs))
                                     if doubleurs else f"liens en double ({_code(cx, tr) if tr else 'tous types'})")
              + (f" ({filtre.texte()})" if not filtre.vide() else ""), appliquer)

    def travail(fiches: _Fiches) -> None:
        sql, p = filtre.condition(cx, e)
        cond_type = "r.type_relation_id = ?" if tr else "1"
        liens = cx.execute(
            f"SELECT r.id, r.type_relation_id, r.source_id, r.cible_id, t.symetrique FROM relation r "
            f"JOIN type_relation t ON t.id = r.type_relation_id JOIN objet o ON o.id = r.source_id "
            f"WHERE {cond_type} AND t.calcul IS NULL AND {sql} "
            f"ORDER BY r.debut_giga IS NULL, r.fin_giga IS NULL, r.id", ([tr] if tr else []) + p).fetchall()
        if doubleurs:
            for rid, t, s, c, _ in liens:
                for td, inv, ref in doubleurs:
                    a, z = (c, s) if inv else (s, c)
                    autre = cx.execute("SELECT id FROM relation WHERE type_relation_id=? AND ((source_id=? AND "
                                       "cible_id=?) OR ((SELECT symetrique FROM type_relation WHERE id=?) AND "
                                       "source_id=? AND cible_id=?))", (td, a, z, td, z, a)).fetchone()
                    if autre:
                        fiches.toucher(s, t)
                        _fondre(cx, autre[0], rid)
                        b.noter(cx, s, f"retiré le lien « {_code(cx, t)} » vers « {nom_principal(cx, c)} » "
                                       f"(doublé par « {ref} »)")
                        b.compte += 1
                        break
            return
        gardes: dict[tuple[str, str, str], int] = {}
        for rid, t, s, c, sym in liens:
            cle = (t, *sorted((s, c))) if sym else (t, s, c)
            if cle not in gardes:
                gardes[cle] = rid
                continue
            fiches.toucher(s, t)
            _fondre(cx, gardes[cle], rid)
            b.noter(cx, s, f"lien « {_code(cx, t)} » vers « {nom_principal(cx, c)} » en double : fondu")
            b.compte += 1

    _executer(e, appliquer, travail)
    return b


def retirer_englobes(e: Edition, lien: str | None = None, filtre: Filtre | None = None,
                     appliquer: bool = False) -> Bilan:
    """Retire les liens recopiés vers ce qui est au-dessus (Kothor, 15 et 22/12) : une fiche liée à Paris et à
    Territoire français perd le lien vers Territoire français, déjà au-dessus de Paris dans la hiérarchie (rôle
    « parent » des types de lien, ``edition.hierarchie`` : aucun nom de lien ni de modèle ici). Seuls comptent
    les liens du même type sur la même fiche ; ``lien`` absent : tous les types (sauf les liens calculés).
    Un lien qui porte une source, une date ou un qualificatif est gardé (compté dans « Sautés ») : rien ne se perd."""
    from omnipotent.edition import hierarchie
    cx, filtre = e.cx, filtre or Filtre()
    tr = None
    if lien:
        tr, inv = _type_lien(cx, lien)
        if inv:
            raise ErreurEdition("donner le type de lien sans « ~ » (sens dans lequel il est rangé)")
        e._pas_calcule(tr)
    b = Bilan("delier", f"liens « {_code(cx, tr) if tr else 'tous types'} » vers une fiche déjà au-dessus d'une autre"
              + (f" ({filtre.texte()})" if not filtre.vide() else ""), appliquer)
    dessus: dict[str, set[str]] = {}

    def au_dessus(x: str) -> set[str]:  # tout ce qui est au-dessus de x (une boucle s'arrête : chaque fiche une fois)
        if x not in dessus:
            vus, a_voir = set(), hierarchie.parents(cx, x)
            while a_voir:
                y = a_voir.pop()
                if y not in vus and y != x:
                    vus.add(y)
                    a_voir += dessus[y] if y in dessus else hierarchie.parents(cx, y)
            dessus[x] = vus
        return dessus[x]

    def travail(fiches: _Fiches) -> None:
        sql, p = filtre.condition(cx, e)
        par_fiche: dict[tuple[str, str], list[tuple[int, str]]] = {}
        for rid, t, s, c in cx.execute(
                f"SELECT r.id, r.type_relation_id, r.source_id, r.cible_id FROM relation r "
                f"JOIN type_relation t ON t.id = r.type_relation_id JOIN objet o ON o.id = r.source_id "
                f"JOIN objet x ON x.id = r.cible_id WHERE {'r.type_relation_id = ?' if tr else '1'} "
                f"AND t.calcul IS NULL AND x.supprime_le IS NULL AND {sql} ORDER BY r.source_id, r.id",
                ([tr] if tr else []) + p).fetchall():
            par_fiche.setdefault((s, t), []).append((rid, c))
        for (s, t), liens in par_fiche.items():
            if len(liens) < 2:
                continue
            cibles_ = {c for _, c in liens}
            for rid, c in liens:
                sous = sorted(m for m in cibles_ if m != c and c in au_dessus(m))
                if not sous:
                    continue
                garde = cx.execute(
                    "SELECT r.debut_giga IS NOT NULL OR r.fin_giga IS NOT NULL OR r.evenement_debut_id IS NOT NULL "
                    "OR r.evenement_fin_id IS NOT NULL OR EXISTS (SELECT 1 FROM citation WHERE cible_table='relation' "
                    "AND cible_id = CAST(r.id AS TEXT)) OR EXISTS (SELECT 1 FROM relation_qualificatif q "
                    "WHERE q.relation_id = r.id) FROM relation r WHERE r.id = ?", (rid,)).fetchone()[0]
                if garde:
                    b.refuser(cx, s, f"lien « {_code(cx, t)} » vers « {nom_principal(cx, c)} » gardé : il porte "
                                     "une source, une date ou un qualificatif")
                    continue
                fiches.toucher(s, t)
                cx.execute("DELETE FROM relation WHERE id=?", (rid,))
                b.noter(cx, s, f"retiré le lien « {_code(cx, t)} » vers « {nom_principal(cx, c)} » (au-dessus de "
                               f"« {nom_principal(cx, sous[0])} »)")
                b.compte += 1

    _executer(e, appliquer, travail)
    return b


def retirer_liens(e: Edition, lien: str, filtre: Filtre, appliquer: bool = False) -> Bilan:
    """Retire tous les liens de type ``lien`` portés par les fiches du filtre (qui doit avoir au moins un
    critère). « ~code » ou libellé inverse : les liens de ce type qui arrivent sur les fiches du filtre."""
    cx = e.cx
    if filtre.vide():
        raise ErreurEdition("donner au moins un critère (--type, --classe, --nom-contient, --ids…) : on ne retire "
                            "pas tous les liens d'un type d'un coup (sinon --si ou --doublons)")
    tr, inv = _type_lien(cx, lien)
    e._pas_calcule(tr)
    porte, autre = ("cible_id", "source_id") if inv else ("source_id", "cible_id")
    b = Bilan("delier", f"liens « {('~' if inv else '') + _code(cx, tr)} » retirés ({filtre.texte()})", appliquer)

    def travail(fiches: _Fiches) -> None:
        sql, p = filtre.condition(cx, e)
        for rid, s, c, o, x in cx.execute(f"SELECT r.id, r.source_id, r.cible_id, r.{porte}, r.{autre} "
                                          f"FROM relation r JOIN objet o ON o.id = r.{porte} "
                                          f"WHERE r.type_relation_id = ? AND {sql} ORDER BY r.{porte}, r.id",
                                          (tr, *p)).fetchall():
            fiches.toucher(s, tr)
            fiches.toucher(c, tr)
            cx.execute("DELETE FROM citation WHERE cible_table='relation' AND cible_id=?", (str(rid),))
            cx.execute("DELETE FROM relation WHERE id=?", (rid,))
            b.noter(cx, o, f"retiré le lien « {_code(cx, tr)} » {'depuis' if inv else 'vers'} « {nom_principal(cx, x)} »")
            b.compte += 1

    _executer(e, appliquer, travail)
    return b


def supprimer(e: Edition, filtre: Filtre, appliquer: bool = False) -> Bilan:
    """Met à la corbeille (restaurable) toutes les fiches du filtre, qui doit avoir au moins un critère."""
    if filtre.vide():
        raise ErreurEdition("donner au moins un critère (--type, --classe, --nom-contient, --ids, --vides…) : "
                            "on ne met pas toute la base à la corbeille")
    b = Bilan("supprimer", f"mise à la corbeille ({filtre.texte()})", appliquer)

    def travail(fiches: _Fiches) -> None:
        for o in filtre.fiches(e.cx, e):
            b.noter(e.cx, o, "mise à la corbeille")
            if appliquer:
                e.supprimer(o)  # dans la transaction de _executer : historique et liens calculés compris
            b.compte += 1

    _executer(e, appliquer, travail)
    return b


def renommer_type_lien(e: Edition, ref: str, libelle: str | None = None, inverse: str | None = None,
                       appliquer: bool = False) -> Bilan:
    """Change le nom d'un type de lien (vu depuis la source) et/ou son nom inverse (vu depuis la cible).
    Seul le catalogue change (aucune fiche) : il part avec le prochain « envoyer »."""
    cx = e.cx
    tr, _ = _type_lien(cx, ref.removeprefix(INVERSE))
    ancien_l, ancien_i, sym = cx.execute("SELECT libelle, libelle_inverse, symetrique FROM type_relation WHERE id=?",
                                         (tr,)).fetchone()
    libelle = (libelle or "").strip() or None
    inverse = (inverse or "").strip() or None
    if not (libelle or inverse):
        raise ErreurEdition("donner --libelle et/ou --inverse")
    if sym and inverse:
        raise ErreurEdition("un lien symétrique n'a pas de nom inverse")
    role = cx.execute("SELECT role_temps FROM type_relation WHERE id=?", (tr,)).fetchone()[0]
    for nom in filter(None, (libelle, inverse)):
        if nom in (ancien_l, ancien_i):
            continue
        # un nom peut être partagé par des types de lien au même rôle (les « Élément parent » de chaque modèle, et
        # leur nom d'en face « Sous-éléments », Kothor 22/12) : ce sont la même propriété spéciale, vue de modèles
        # différents ; un code reste toujours unique
        if cx.execute("SELECT 1 FROM type_relation WHERE id != ?2 AND (code = ?1 COLLATE NOCASE OR ((libelle = ?1 "
                      "COLLATE NOCASE OR libelle_inverse = ?1 COLLATE NOCASE) AND (?3 IS NULL OR role_temps IS NOT ?3)))",
                      (nom, tr, role)).fetchone():
            raise ErreurEdition(f"« {nom} » nomme déjà un autre type de lien : choisir un autre nom")
    changements = ([f"nom « {ancien_l} » → « {libelle} »"] if libelle and libelle != ancien_l else []) \
        + ([f"nom inverse « {ancien_i or ''} » → « {inverse} »"] if inverse and inverse != ancien_i else [])
    b = Bilan("type-lien", f"type de lien « {_code(cx, tr)} » : " + (", ".join(changements) or "rien à changer"),
              appliquer, compte=len(changements))
    usages = cx.execute("SELECT count(*) FROM relation WHERE type_relation_id=?", (tr,)).fetchone()[0]
    b.description += f" ({usages} liens l'utilisent)"
    if appliquer and changements:
        cx.execute("UPDATE type_relation SET libelle=coalesce(?, libelle), "
                   "libelle_inverse=coalesce(?, libelle_inverse) WHERE id=?", (libelle, inverse, tr))
    return b


# -- fondre des modèles --------------------------------------------------------------------------------

def _regles_de(cx: sqlite3.Connection, tid: str) -> set[tuple]:
    """Les règles posées sur ce modèle lui-même (sans héritage, sauf « facultatif » qui n'apprend rien)."""
    return ({("lien", tr, sens, regle) for tr, sens, regle in cx.execute(
                "SELECT type_relation_id, sens, regle FROM regle_lien WHERE type_id=? AND regle != 'facultatif'", (tid,))}
            | {("propriete", nature, code, regle) for nature, code, regle in cx.execute(
                "SELECT nature, code, regle FROM regle_propriete WHERE type_id=? AND regle != 'facultatif'", (tid,))}
            | {("limite", nature, code, sens, maxi, mini) for nature, code, sens, maxi, mini in cx.execute(
                "SELECT nature, code, sens, maximum, minimum FROM limite_propriete WHERE type_id=?", (tid,))})


def _poser_regle(cx: sqlite3.Connection, tid: str, r: tuple) -> None:
    if r[0] == "lien":
        cx.execute("INSERT OR IGNORE INTO regle_lien (type_id, type_relation_id, sens, regle) VALUES (?,?,?,?)",
                   (tid, *r[1:]))
    elif r[0] == "propriete":
        cx.execute("INSERT OR IGNORE INTO regle_propriete (type_id, nature, code, regle) VALUES (?,?,?,?)",
                   (tid, *r[1:]))
    else:
        cx.execute("INSERT OR IGNORE INTO limite_propriete (type_id, nature, code, sens, maximum, minimum) "
                   "VALUES (?,?,?,?,?,?)", (tid, *r[1:]))


def _ecarts(cx: sqlite3.Connection, ancien: str, cible: str) -> tuple[list[tuple], list[tuple]]:
    """Comparer ce qu'impose le modèle ``ancien`` et ce qu'impose ``cible`` (héritage compris), propriété par
    propriété : (plus strict dans la cible : [(clé, borne interdite ou maximum)], perdu : [(clé, ce qui se
    perd)])."""
    types, propres = modeles._types(cx), modeles._regles_propres(cx)
    limites, minimums = modeles._limites_propres(cx), modeles._limites_propres(cx, "minimum")
    cles = {k for t in modeles._ascendance(types, ancien) + modeles._ascendance(types, cible)
            for k in [*propres.get(t, {}), *limites.get(t, {}), *minimums.get(t, {})]}
    plus_strict, perdu = [], []
    for k in sorted(k for k in cles if k[0] != "#champ"):  # un champ passe à la cible : rien ne se perd
        ra, rc = modeles._effective(types, propres, ancien, k)[0], modeles._effective(types, propres, cible, k)[0]
        ma, mc = modeles._limite(types, limites, ancien, k)[0], modeles._limite(types, limites, cible, k)[0]
        na = modeles._minimum(types, propres, minimums, ancien, k)[0]
        nc = modeles._minimum(types, propres, minimums, cible, k)[0]
        if rc == "interdit" and ra != "interdit":
            plus_strict.append((k, 0))
        elif mc is not None and (ma is None or mc < ma):
            plus_strict.append((k, mc))
        if ra != rc and ra != modeles.PAR_DEFAUT and not (ra == "facultatif" and rc == "obligatoire"):
            perdu.append((k, ra))
        elif ma is not None and (mc is None or mc > ma):
            perdu.append((k, f"au plus {ma}"))
        elif na > nc:
            perdu.append((k, f"au moins {na}" if na > 1 else "obligatoire"))
    return plus_strict, perdu


def _texte_cle(cx: sqlite3.Connection, k: tuple) -> str:
    return modeles.libelle_propriete(cx, modeles.texte_cle(modeles._types_relation(cx), k) or str(k))


class _Bloque(Exception):
    """Une règle se perdrait : on s'arrête sans rien écrire."""


def fondre_modeles(e: Edition, anciens: list[str], cible: str, parent: str | None = None, axe: str = "sorte",
                   forcer: bool = False, appliquer: bool = False) -> Bilan:
    """Fond les modèles ``anciens`` dans le modèle ``cible`` (créé s'il n'existe pas, sous ``parent`` ou sous le
    parent commun des anciens ; ce peut être l'un des anciens, ou un modèle déjà là comme « Événement »).

    Chaque fiche d'un ancien modèle passe dans ``cible`` et reçoit, dans l'axe ``axe``, le terme qui porte le nom
    exact de son ancien modèle (repris s'il existe déjà dans l'axe, sinon créé sous un terme au nom de la
    cible) : un filtre sur ce terme redonne exactement les fiches de l'ancien modèle. Les règles posées sur
    tous les anciens modèles à la fois passent sur la cible quand elle est nouvelle ou l'un d'eux ; une règle
    qui se perdrait (obligatoire, interdit, borne que la cible n'impose pas) bloque tout, sauf avec ``forcer``.
    Une fiche que la cible refuserait (propriété interdite, trop de liens) ou qui durerait autrement (fiche
    sans fin d'un modèle durable vers un modèle ponctuel) est sautée : elle garde son modèle, qui reste alors.
    Les autres anciens modèles sont retirés de l'arbre (leur fiche va à la corbeille, avec son historique), après
    avoir donné à la cible leurs sous-modèles, leurs champs et leurs types de liens permis. Pour revenir en
    arrière : annuler l'envoi (ou une copie de sauvegarde) ; le classement permet aussi de refaire le modèle."""
    from omnipotent import divergence
    cx = e.cx
    anciens = list(dict.fromkeys(a.strip() for a in anciens if a.strip()))
    if not anciens:
        raise ErreurEdition("donner au moins un modèle à fondre")
    try:
        ids = {a: modeles._type_id(cx, a) for a in anciens}
    except modeles.ErreurModele as err:
        raise ErreurEdition(str(err)) from None
    types = modeles._types(cx)
    codes = {t: types[t]["code"] for t in ids.values()}
    r = cx.execute("SELECT id, code FROM axe WHERE code = ? COLLATE NOCASE", (axe,)).fetchone()
    if not r:
        raise ErreurEdition(f"axe inconnu : « {axe} » (liste : « termes »)")
    axe_id, axe_code = r
    try:
        cible_id = modeles._type_id(cx, cible)
    except modeles.ErreurModele:
        cible_id = None
    if cible_id and any(cible_id in modeles._descendance(types, t) and cible_id != t for t in ids.values()):
        raise ErreurEdition(f"« {cible} » est un sous-modèle d'un des modèles à fondre")
    if not cible_id and not parent:
        parents = {types[t]["parent"] for t in ids.values()}
        if len(parents) != 1:
            raise ErreurEdition("les modèles à fondre n'ont pas le même parent : préciser --sous")
        parent = types[parents.pop()]["code"] if None not in parents else None
    from omnipotent import familles
    de_chacun = {familles.famille(cx, t) for t in ids.values()}
    if cible_id:
        de_chacun.add(familles.famille(cx, cible_id))
    elif parent:
        de_chacun.add(familles.famille(cx, modeles._type_id(cx, parent)))
    if len(de_chacun) > 1:
        raise ErreurEdition("ces modèles ne sont pas de la même famille ("
                            + ", ".join(sorted(familles.LIBELLES[f] for f in de_chacun))
                            + ") : on ne fond que des modèles d'une même famille")
    b = Bilan("modele-fondre", f"{', '.join(codes.values())} fondus dans « {cible} »", appliquer)

    def travail(fiches: _Fiches) -> None:
        nonlocal cible_id
        nouvelle = cible_id is None
        if nouvelle:
            cible_id = e.creer_modele(cible, parent, famille=None if parent else next(iter(de_chacun)))
            b.remarques.append(f"Modèle créé : « {cible} »" + (f" sous « {parent} »" if parent else " (racine)"))
        cible_code = modeles._types(cx)[cible_id]["code"]
        a_fondre = [t for t in ids.values() if t != cible_id]
        # règles communes à tous les anciens : sur la cible, si elle est nouvelle ou l'un d'eux
        if nouvelle or cible_id in ids.values():
            regles = [_regles_de(cx, t) for t in ids.values()]
            communes = set.intersection(*regles) - _regles_de(cx, cible_id)
            for regle in communes:
                _poser_regle(cx, cible_id, regle)
            if communes:
                b.remarques.append(f"Règles reprises sur « {cible_code} » : {len(communes)}")
            encarts = {cx.execute("SELECT encart FROM type WHERE objet_id=?", (t,)).fetchone()[0]
                       for t in ids.values()}
            if nouvelle and len(encarts) == 1 and None not in encarts:
                cx.execute("UPDATE type SET encart=? WHERE objet_id=?", (encarts.pop(), cible_id))
        # ce qui se perdrait, ce que la cible refuserait
        perdues, strict = [], {}
        for t in a_fondre:
            plus_strict, perdu = _ecarts(cx, t, cible_id)
            strict[t] = plus_strict
            perdues += [f"{codes[t]} : {_texte_cle(cx, k)} ({quoi})" for k, quoi in perdu]
        if perdues:
            b.remarques.append(("Règles perdues (--forcer donné) : " if forcer else
                                "Règles qui seraient perdues (rien n'est fait sans --forcer) : ") + " ; ".join(perdues))
            if not forcer:
                raise _Bloque  # rien n'est gardé, pas même le modèle créé
        ponctuels = divergence._types_ponctuels(cx)
        vers_ponctuel = cible_id in ponctuels and any(t not in ponctuels for t in a_fondre)
        bornes = divergence.bornes(cx) if vers_ponctuel else {}
        # le terme de chaque ancien modèle
        termes: dict[str, str] = {}

        def terme(lib: str, parent_: str | None = None) -> str:
            for tid_, l_ in cx.execute("SELECT id, libelle FROM terme WHERE axe_id=?", (axe_id,)).fetchall():
                if l_.casefold() == lib.casefold():  # comme creer_terme : « É » et « é » sont le même terme
                    return tid_
            if parent_:
                terme(parent_)  # le terme parent, au nom du modèle qui reçoit
            return e.creer_terme(axe_code, lib, parent_, nom_unique=False)  # au nom d'un modèle (qui a son tag)

        for t in ids.values():
            termes[t] = terme(codes[t], None if codes[t] == cible_code else cible_code)
        gardes = set()
        for t in ids.values():
            for o, supprime in cx.execute("SELECT id, supprime_le FROM objet WHERE type_id=? ORDER BY id",
                                          (t,)).fetchall():
                raison = None
                if t != cible_id and vers_ponctuel and t not in ponctuels and not supprime \
                        and bornes.get(o, (None, None))[1] is None:
                    raison = "dure sans date de fin : deviendrait ponctuelle"
                fiches.toucher(o)
                if not raison:
                    cx.execute("UPDATE objet SET type_id=? WHERE id=?", (cible_id, o))
                    for k, maxi in strict.get(t, []):
                        if modeles.nombre(cx, o, k) > maxi:
                            raison = f"« {_texte_cle(cx, k)} » : " + ("interdit dans" if not maxi else
                                                                     f"au plus {maxi} dans") + f" « {cible_code} »"
                            break
                if not raison and not cx.execute("SELECT 1 FROM classement WHERE objet_id=? AND terme_id=?",
                                                 (o, termes[t])).fetchone():
                    try:
                        e._verifier_classement(o, termes[t])
                    except (modeles.ErreurModele, ErreurEdition) as err:
                        raison = str(err)
                    else:
                        cx.execute("INSERT INTO classement (objet_id, terme_id) VALUES (?,?)", (o, termes[t]))
                if raison:
                    cx.execute("UPDATE objet SET type_id=? WHERE id=?", (t, o))
                    b.refuser(cx, o, raison)
                    gardes.add(t)
                    continue
                b.noter(cx, o, (f"modèle « {codes[t]} » → « {cible_code} », " if t != cible_id else "")
                        + f"classé « {axe_code}:{codes[t]} »")
                b.compte += 1
        # les anciens modèles vidés partent à la corbeille
        for t in a_fondre:
            if t in gardes:
                b.remarques.append(f"Modèle gardé : « {codes[t]} » (des fiches sautées y restent)")
                continue
            avant = e._etat(t)
            for (sous,) in cx.execute("SELECT objet_id FROM type WHERE parent_id=?", (t,)).fetchall():
                cx.execute("UPDATE type SET parent_id=? WHERE objet_id=?", (cible_id, sous))
                b.remarques.append(f"Sous-modèle rangé sous « {cible_code} » : "
                                   f"« {modeles._types(cx)[sous]['code']} »")
            lignee = modeles._ascendance(modeles._types(cx), cible_id)
            for cid, code in cx.execute("SELECT id, code FROM champ WHERE type_id=? AND objet_id IS NULL", (t,)).fetchall():
                deja = cx.execute(f"SELECT 1 FROM champ WHERE type_id IN ({','.join('?' * len(lignee))}) AND code=? AND objet_id IS NULL",
                                  (*lignee, code)).fetchone()
                if deja:
                    raise ErreurEdition(f"le champ « {code} » de « {codes[t]} » existe aussi dans « {cible_code} »")
                cx.execute("UPDATE champ SET type_id=? WHERE id=?", (cible_id, cid))
            cx.execute("INSERT OR IGNORE INTO type_relation_admis (type_relation_id, cote, type_id) "
                       "SELECT type_relation_id, cote, ? FROM type_relation_admis WHERE type_id=?", (cible_id, t))
            cx.execute("INSERT OR IGNORE INTO axe_type (axe_id, type_id, obligatoire) "
                       "SELECT axe_id, ?, obligatoire FROM axe_type WHERE type_id=?", (cible_id, t))
            for table in (*modeles.TABLES_DE_MODELE, "propriete_calculee"):
                cx.execute(f"DELETE FROM {table} WHERE type_id=?", (t,))
            apres = e._etat(t)
            if apres != avant:
                e._historiser(t, "modification", avant, apres)
            e.supprimer(t)  # la fiche du modèle, à la corbeille (son historique dit ce qu'il était)
            for (terme,) in cx.execute("SELECT id FROM terme WHERE modele_id=?", (t,)).fetchall():
                cx.execute("DELETE FROM tag_regle WHERE terme_id=? OR autre_id=?", (terme, terme))
                cx.execute("DELETE FROM terme WHERE id=?", (terme,))  # son tag de modèle disparaît avec lui
            cx.execute("DELETE FROM type WHERE objet_id=?", (t,))
            b.remarques.append(f"Modèle mis à la corbeille : « {codes[t]} »")

    try:
        _executer(e, appliquer, travail)
    except _Bloque:
        b.applique = False
    return b


# -- fusion de fiches en double ---------------------------------------------------------------------

def lire_paires(chemin: str | Path) -> list[tuple[str, str]]:
    """Paires (gardée, fondue) lues dans un fichier : deux colonnes séparées par une tabulation (identifiants
    ou noms exacts). Lignes vides, lignes commençant par « # » et en-tête « gardee » ignorées ; les colonnes
    suivantes (remarques) aussi."""
    paires = []
    for ligne in Path(chemin).read_text(encoding="utf-8").splitlines():
        if not ligne.strip() or ligne.lstrip().startswith("#"):
            continue
        cols = [x.strip() for x in ligne.split("\t")]
        if len(cols) < 2 or not cols[1]:
            raise ErreurEdition(f"ligne sans fiche fondue (deux colonnes séparées par une tabulation) : « {ligne} »")
        if cols[0].lower() in ("gardee", "gardée"):
            continue
        paires.append((cols[0], cols[1]))
    return paires


def _noms(cx: sqlite3.Connection, o: str) -> set[str]:
    return {r[0].strip().casefold() for r in cx.execute("SELECT texte FROM nom WHERE objet_id=?", (o,))}


def _reporter_citations(cx: sqlite3.Connection, g: str, f: str, note: str) -> dict[int, int]:
    """Donne à ``g`` les citations de la fiche ``f`` qu'elle n'a pas : celles que cite la note de ``f``, et celles des
    sources que ``g`` ne cite pas. Leur rang suit ceux de ``g`` : sans cela, un repère [^2] désignerait deux
    citations. Renvoie {ancien rang: nouveau rang}, pour les repères de la note reportée."""
    lire = ("SELECT id, source_id, localisation, extrait, role, rang FROM citation "
            "WHERE cible_table='objet' AND cible_id=? ORDER BY rang IS NULL, rang, id")
    siennes = cx.execute(lire, (g,)).fetchall()
    pareilles = {tuple(c[1:5]): c[5] for c in siennes if c[5] is not None}
    sources, suivant = {c[1] for c in siennes}, max((c[5] or 0 for c in siennes), default=0) + 1
    dans_la_note, renvois = {int(n) for n in citations.REPERE.findall(note)}, {}
    for cid, *cle, rang in cx.execute(lire, (f,)).fetchall():
        if rang in dans_la_note and tuple(cle) in pareilles:
            renvois[rang] = pareilles[tuple(cle)]  # la même citation : son repère suffit
        elif rang in dans_la_note or cle[0] not in sources:
            cx.execute("UPDATE citation SET cible_id=?, rang=? WHERE id=?", (g, None if rang is None else suivant, cid))
            if rang is not None:
                renvois[rang], suivant = suivant, suivant + 1
    return renvois


def _fusionner_une(e: Edition, fiches: _Fiches, b: Bilan, g: str, f: str, appliquer: bool) -> None:
    """Fond la fiche ``f`` dans ``g`` (voir ``fusionner``). Lève ``modeles.ErreurModele`` si un lien reporté
    est refusé par le modèle de ``g`` : la paire entière est alors annulée par l'appelant."""
    cx = e.cx
    titre_f = nom_principal(cx, f)
    fiches.toucher(g)
    fiches.toucher(f)
    # noms : ceux que la gardée n'a pas deviennent ses autres noms (sources du nom comprises)
    deja = _noms(cx, g)
    for nid, texte, sorte in cx.execute("SELECT id, texte, sorte FROM nom WHERE objet_id=? ORDER BY id",
                                        (f,)).fetchall():
        if texte.strip().casefold() not in deja:
            cx.execute("UPDATE nom SET objet_id=?, sorte=? WHERE id=?",
                       (g, "alias" if sorte == "principal" else sorte, nid))
            deja.add(texte.strip().casefold())
    # note : à la suite, sous un titre qui dit d'où elle vient
    note = cx.execute("SELECT markdown FROM note WHERE objet_id=?", (f,)).fetchone()
    renvois = _reporter_citations(cx, g, f, note[0] if note else "")
    if note and note[0].strip():
        ancienne = cx.execute("SELECT markdown FROM note WHERE objet_id=?", (g,)).fetchone()
        reportee = citations.REPERE.sub(lambda m: citations.repere(renvois.get(int(m[1]), int(m[1]))), note[0].strip())
        ajout = f"## Note de la fiche fondue « {titre_f} »\n\n{reportee}"
        texte = (ancienne[0].rstrip() + "\n\n" + ajout) if ancienne and ancienne[0].strip() else ajout
        cx.execute("INSERT OR REPLACE INTO note (objet_id, markdown) VALUES (?,?)", (g, texte))
    # champs : seulement ceux que la gardée n'a pas (sa valeur l'emporte)
    cx.execute("UPDATE valeur SET objet_id=? WHERE objet_id=? AND champ_id NOT IN "
               "(SELECT champ_id FROM valeur WHERE objet_id=?)", (g, f, g))
    # classements manuels qu'elle n'a pas (les calculés seront refaits)
    cx.execute("UPDATE classement SET objet_id=? WHERE objet_id=? AND provenance='manuel' AND terme_id NOT IN "
               "(SELECT terme_id FROM classement WHERE objet_id=?)", (g, f, g))
    # fichiers joints (les sources de la fiche sont passées avec la note)
    cx.execute("UPDATE piece_jointe SET objet_id=? WHERE objet_id=?", (g, f))
    # deux sources en double : les citations de la fondue passent sur la gardée (sans doublon)
    for porteur in citations.fiches_qui_citent(cx, f):
        fiches.toucher(porteur)
    cx.execute("UPDATE citation SET source_id=? WHERE source_id=?", (g, f))
    citations.dedoublonner_citations(cx, g)
    # liens, dans les deux sens
    for rid, tr, s, c, sym in cx.execute(
            "SELECT r.id, r.type_relation_id, r.source_id, r.cible_id, t.symetrique FROM relation r "
            "JOIN type_relation t ON t.id = r.type_relation_id WHERE t.calcul IS NULL AND (r.source_id=? OR "
            "r.cible_id=?) ORDER BY r.id", (f, f)).fetchall():
        autre = c if s == f else s
        if autre == g:  # lien entre les deux fiches : n'a plus de sens
            fiches.toucher(s, tr)
            cx.execute("DELETE FROM citation WHERE cible_table='relation' AND cible_id=?", (str(rid),))
            cx.execute("DELETE FROM relation WHERE id=?", (rid,))
            continue
        if cx.execute("SELECT supprime_le FROM objet WHERE id=?", (autre,)).fetchone()[0]:
            continue  # lien vers une fiche de la corbeille : il reste où il est
        ns, nc = (g, c) if s == f else (s, g)
        if sym:
            ns, nc = min(ns, nc), max(ns, nc)
        existant = cx.execute("SELECT id FROM relation WHERE type_relation_id=? AND source_id=? AND cible_id=? "
                              "AND id != ?", (tr, ns, nc, rid)).fetchone()
        fiches.toucher(s, tr)
        fiches.toucher(ns, tr)
        if existant:
            _fondre(cx, existant[0], rid)
            continue
        modeles.verifier_lien(cx, tr, ns, nc)
        modeles.verifier_nombre(cx, g, (tr, "sortant" if (ns == g or sym) else "entrant"))
        ordre = cx.execute("SELECT coalesce(max(ordre), -1) + 1 FROM relation WHERE source_id=? "
                           "AND type_relation_id=?", (ns, tr)).fetchone()[0]
        cx.execute("UPDATE relation SET source_id=?, cible_id=?, ordre=? WHERE id=?", (ns, nc, ordre, rid))
    # fiche citée ailleurs comme événement de début ou de fin d'un lien, ou comme point de vue
    for col in ("evenement_debut_id", "evenement_fin_id", "selon_id"):
        for (s,) in cx.execute(f"SELECT DISTINCT source_id FROM relation WHERE {col}=?", (f,)).fetchall():
            fiches.toucher(s)
        cx.execute(f"UPDATE relation SET {col}=? WHERE {col}=?", (g, f))
    cx.execute("UPDATE valeur SET selon_id=? WHERE selon_id=?", (g, f))
    cx.execute("UPDATE perception SET porteur_id=? WHERE porteur_id=?", (g, f))
    cx.execute("UPDATE perception SET vise_id=? WHERE vise_id=?", (g, f))
    cx.execute("UPDATE terme SET objet_id=? WHERE objet_id=?", (g, f))
    cx.execute("UPDATE OR IGNORE appartenance_ligne SET objet_id=? WHERE objet_id=?", (g, f))
    e._rafraichir_recherche(g)
    if appliquer:
        e.supprimer(f)  # dans la transaction : historique et liens calculés compris


def fusionner(e: Edition, paires: list[tuple[str, str]], appliquer: bool = False) -> Bilan:
    """Fond des fiches en double : pour chaque paire (gardée, fondue), la fiche gardée reçoit de l'autre
    ses noms (en autres noms), sa note (à la suite, sous « Note de la fiche fondue »), les champs et
    classements qu'elle n'a pas, ses sources, ses fichiers et tous ses liens (fondus dans les siens quand ils
    sont identiques) ; puis la fiche fondue part à la corbeille (restaurable). La gardée garde son titre, son
    type et ses valeurs. Une paire dont un lien est refusé par le modèle de la gardée (ex. « au plus une
    apparition ») est sautée en entier : fondre d'abord les fiches liées (les deux fondations en double)."""
    cx = e.cx
    b = Bilan("fusionner", f"fusion de {len(paires)} paire(s) de fiches", appliquer)
    resolues = [(resoudre(cx, rg), resoudre(cx, rf)) for rg, rf in paires]
    gardees, fondues = {g for g, _ in resolues}, [f for _, f in resolues]
    for g, f in resolues:
        if g == f:
            raise ErreurEdition(f"« {nom_principal(cx, g)} » : une fiche ne se fond pas dans elle-même")
        if fondues.count(f) > 1 or f in gardees:
            raise ErreurEdition(f"« {nom_principal(cx, f)} » est fondue deux fois, ou fondue et gardée : "
                                "une fiche fondue part à la corbeille")

    def travail(fiches: _Fiches) -> None:
        for g, f in resolues:
            for o in (g, f):
                if cx.execute("SELECT supprime_le FROM objet WHERE id=?", (o,)).fetchone()[0]:
                    raise ErreurEdition(f"« {nom_principal(cx, o)} » est dans la corbeille")
            titre_f, type_f = nom_principal(cx, f), type_de(cx, f)
            cx.execute("SAVEPOINT fusion")
            try:
                _fusionner_une(e, fiches, b, g, f, appliquer)
            except modeles.ErreurModele as err:
                cx.execute("ROLLBACK TO fusion")
                cx.execute("RELEASE fusion")
                b.refuser(cx, f, f"vers « {nom_principal(cx, g)} » : {err}")
                continue
            cx.execute("RELEASE fusion")
            b.lignes.append((f, titre_f, type_f, f"fondue dans « {nom_principal(cx, g)} » ({g})"))
            b.noter(cx, g, f"reçoit « {titre_f} »")
            b.compte += 1

    _executer(e, appliquer, travail)
    return b


# sorties dans masse_citations (fichier trop long) ; gardées ici pour les appels « masse.pointer_citations »
from omnipotent.masse_citations import (  # noqa: F401
    MOIS,
    date_notion,
    dater_pages_notion,
    lire_correspondances,
    pointer_citations,
)
