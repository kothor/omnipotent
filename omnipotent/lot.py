"""Créer ou modifier un lot de fiches décrit dans un fichier (``creer --fichier``, ``modifier --fichier``).

Remplace le script écrit à la main à chaque chantier : fiches, liens entre elles, citations et contrôles en une seule
commande. Le fichier est en JSON :

    {"sources": {"nz": {"adresse": "https://…", "texte": "nz.txt", "localisation": "version 123 de la page"}},
     "commun": {"etat": "à relire", "classer": ["univers:Ligne principale"]},
     "fiches": [
       {"type": "Événement", "nom": "Loi électorale", "classer": ["Champ politique"],
        "note": "Les femmes obtiennent le droit de vote.{{nz: bout de la phrase => sa traduction}}",
        "proprietes": {"Date": "1893-09-19 {{nz: 19 September 1893}}", "Géographie": ["Nouvelle-Zélande"]}},
       {"fiche": "Une fiche existante", "ajout_note": "…", "passages": ["déjà écrit {{nz: …}}"]}]}

- ``{{CLÉ: bout => traduction}}`` : une citation de la source CLÉ, sur ce qui précède (passage de la note, ou valeur de
  la propriété). Si la source a un ``texte`` (fichier de ce qui a été lu, rangé à côté du lot), la phrase entière y est
  retrouvée (``extraits.py``) : absente ou dans plusieurs phrases, c'est une erreur. Sans ``texte``, l'extrait est
  gardé tel quel et compté comme non vérifié. « début … fin » : seulement ce morceau, sans le reste de la phrase. Si le
  texte vient d'un PDF, la citation dit la page où la phrase a été trouvée.
- ``proprietes`` : par leur nom, champs et liens confondus. Une fiche liée se désigne par son nom exact, « [Type] Nom »
  ou son identifiant ; elle peut être dans le lot, avant ou après, ou décrite sur place (un objet JSON).
- ``fiche`` au lieu de ``type`` et ``nom`` : la fiche existe déjà, on la modifie.
- ``citer`` : citations plus détaillées, ex. ``{"sur": "Date", "source": "nz", "extrait": "…", "valeur": "1894"}``
  quand la source donne une autre valeur.
- ``commun`` : ``etat`` et ``classer`` de toutes les fiches créées ; ``sources`` : ``proprietes`` posées sur chaque
  source citée.
- une source peut dire son ``nom``, ses ``auteurs``, sa ``parution`` et ses ``proprietes`` (celles de ``commun`` sont
  posées d'abord, les siennes les remplacent). ``{auteurs}`` et ``{parution}`` dans une valeur sont remplacés par ceux de
  chaque source, ex. ``"commun": {"sources": {"proprietes": {"Auteurs": "{auteurs}"}}}`` ; rien n'est posé si la source ne
  le dit pas, ni pour un auteur qui n'a pas de fiche (signalé). Le ``nom`` ne remplace que le nom fait de l'adresse.
- ``"sources": "sources.json"`` : les sources préparées par ``charger-sources`` (``charger_sources.py``). La copie du
  texte ainsi chargé est gardée sur la source, si elle n'en a pas.
- ``note`` remplace la note entière : une citation dont l'ancienne note portait le repère et que la nouvelle n'a plus est
  retirée.

Aperçu par défaut : tout est fait puis annulé, donc l'aperçu dit exactement ce qui se passera. Tout ou rien : à la
moindre erreur rien n'est écrit, et toutes les erreurs sont données d'un coup. Une seule ligne d'historique par fiche.
Rien n'est connu d'avance ici : ni modèle, ni propriété, ni site."""

import json
import re
from pathlib import Path

from omnipotent import calendriers, cibles, fichiers, modeles, textes_sources
from omnipotent.charger_sources import lire_sources
from omnipotent.edition import Edition, ErreurEdition, citations, nom_principal, resoudre_type, type_de
from omnipotent.edition import textes_sources as lecture_textes
from omnipotent.edition.commun import INVERSE, _sans_accents, _sous_types, _type_existe, branche, resoudre
from omnipotent.extraits import ErreurExtrait, Texte
from omnipotent.masse import Bilan, _executer, _Fiches
from omnipotent.titres_web import titre_depuis_url

MARQUE = re.compile(r"[ \t]*\{\{\s*([^:{}]+?)\s*(?::\s*(.*?))?\s*\}\}", re.DOTALL)
TRADUCTION = "=>"
TROU = re.compile(r"\{(auteurs|parution)\}")  # rempli par ce que dit chaque source
REPERES = re.compile(r"(?:\[\^\d+\])*")
ERREURS_MAX, HOMONYMES_MAX, ECARTS_MAX = 40, 5, 10

CLES = {"lot": {"sources", "commun", "fiches"},
        "commun": {"etat", "classer", "sources"},
        "commun.sources": {"proprietes"},
        "source": {"adresse", "texte", "localisation", "nom", "auteurs", "parution", "proprietes"},
        "fiche": {"type", "nom", "fiche", "alias", "classer", "declasser", "etat", "statut", "note", "ajout_note",
                  "passages", "proprietes", "citer", "doublon"},
        "citer": {"sur", "source", "extrait", "traduction", "commentaire", "sens", "valeur"}}


def lire(chemin: str | Path) -> dict:
    chemin = Path(chemin)
    if not chemin.is_file():
        raise ErreurEdition(f"fichier introuvable : {chemin}")
    try:
        lot = json.loads(chemin.read_text(encoding="utf-8"))
    except ValueError as x:
        raise ErreurEdition(f"{chemin.name} n'est pas du JSON lisible : {x}") from None
    _cles(lot, "lot", "le lot")
    if isinstance(lot.get("sources"), str):
        lot["sources"] = lire_sources(chemin.parent / lot["sources"])
    if not isinstance(lot.get("fiches"), list) or not lot["fiches"]:
        raise ErreurEdition("le lot n'a pas de « fiches »")
    _cles(lot.setdefault("commun", {}), "commun", "« commun »")
    _cles(lot["commun"].get("sources", {}), "commun.sources", "« commun » › « sources »")
    return lot


def _cles(d, sorte: str, ou: str) -> None:
    if not isinstance(d, dict):
        raise ErreurEdition(f"{ou} : un objet JSON est attendu")
    if inconnues := set(d) - CLES[sorte]:
        raise ErreurEdition(f"{ou} : clé inconnue {', '.join(sorted(inconnues))} (au choix : "
                            f"{', '.join(sorted(CLES[sorte]))})")


def _liste(x) -> list:
    return [] if x is None else x if isinstance(x, list) else [x]


class _Sources:
    """Les sources du lot : leur adresse, et leur texte (lu une fois) où retrouver les extraits."""

    def __init__(self, declarees: dict, dossier: Path):
        self.declarees, self.dossier = {}, dossier
        self.textes: dict[str, Texte] = {}
        self.copies: dict[str, bytes] = {}  # clé → texte chargé par « charger-sources », à garder sur la source
        self.citees: dict[str, str] = {}  # adresse → clé
        self.non_verifies = 0
        for cle, s in declarees.items():
            s = {"adresse": s} if isinstance(s, str) else s
            _cles(s, "source", f"source « {cle} »")
            if not s.get("adresse"):
                raise ErreurEdition(f"source « {cle} » : il manque « adresse » (adresse web, ou fiche Source)")
            if s.get("texte") and not (dossier / s["texte"]).is_file():
                raise ErreurEdition(f"source « {cle} » : texte introuvable, {dossier / s['texte']}")
            self.declarees[cle] = s

    def citation(self, cle: str, bout: str | None) -> dict:
        """{adresse, localisation, extrait} pour un bout de phrase de la source ``cle``."""
        s = self.declarees.get(cle)
        if s is None:
            raise ErreurEdition(f"source inconnue : « {cle} » (celles du lot : {', '.join(self.declarees) or 'aucune'})")
        extrait, localisation = (bout or "").strip() or None, s.get("localisation")
        if extrait and s.get("texte"):
            if cle not in self.textes:
                contenu = (self.dossier / s["texte"]).read_bytes()
                lu = textes_sources.lire(contenu)
                self.textes[cle] = Texte(lu["texte"])
                if lu["chargee_le"]:
                    self.copies[cle] = contenu
            try:
                extrait = self.textes[cle].extrait(extrait)
            except ErreurExtrait as x:
                raise ErreurEdition(f"source « {cle} », {x}") from None
            if page := self.textes[cle].page(extrait):
                localisation = f"{localisation}, page {page} du PDF" if localisation else f"page {page} du PDF"
        elif extrait:
            self.non_verifies += 1
        self.citees.setdefault(s["adresse"], cle)
        return {"adresse": s["adresse"], "localisation": localisation, "extrait": extrait}

    def marques(self, texte: str) -> tuple[str, list[tuple[int, dict]]]:
        """Le texte sans ses « {{…}} », et pour chacune sa place dans ce texte et sa citation."""
        net, fin, res, rates = "", 0, [], []
        for m in MARQUE.finditer(texte):
            net += texte[fin:m.start()]
            fin = m.end()
            bout, _, traduction = (m[2] or "").partition(TRADUCTION)
            try:
                res.append((len(net), {**self.citation(m[1], bout), "traduction": traduction.strip() or None}))
            except ErreurEdition as x:
                rates.append(str(x))
        if rates:
            raise ErreurEdition("\n  et ".join(rates))
        return net + texte[fin:], res


class _Lot:
    def __init__(self, e: Edition, lot: dict, dossier: Path, b: Bilan, dossier_fichiers: Path | None = None):
        self.e, self.cx, self.lot, self.b = e, e.cx, lot, b
        self.dossier_fichiers = dossier_fichiers  # où ranger les copies ; None : pas de copie
        self.sans_fiche: dict[str, None] = {}  # auteurs de sources qui n'ont pas de fiche
        self.sources = _Sources(lot.get("sources", {}), dossier)
        self.crees: dict[str, str] = {}  # fiche → nom
        self.ecarts_avant: dict[str, set[str]] = {}  # fiche modifiée → ses écarts au modèle avant le lot
        self.par_nom: dict[str, list[str]] = {}
        self.erreurs: list[str] = []
        self.rates: set[str] = set()  # fiches du lot en erreur : ne pas signaler en plus chaque lien vers elles
        self.comptes: dict[str, dict[str, int]] = {}
        self.sources_types = (set(_sous_types(self.cx, resoudre_type(self.cx, "Source")))
                              if _type_existe(self.cx, "Source") else set())

    # -- étapes ----------------------------------------------------------------------------------------

    def faire(self) -> None:
        self.e._regroupees = {}  # une seule ligne d'historique par fiche
        try:
            for o, n in self.cx.execute("SELECT n.objet_id, n.texte FROM nom n JOIN objet o ON o.id = n.objet_id "
                                        "WHERE o.supprime_le IS NULL"):
                self.par_nom.setdefault(_sans_accents(n), []).append(o)
            travaux = []
            for i, f in enumerate(self.lot["fiches"], 1):
                self._ouvrir(f, i, travaux)
            for o, f, nom in travaux:  # une fois toutes les fiches créées : elles peuvent se lier entre elles
                self._essayer(nom, self._remplir, o, f)
            for adresse, cle in self.sources.citees.items():
                self._essayer(f"source {adresse}", self._completer_source, adresse, cle)
            if self.erreurs:
                n = len(self.erreurs)
                raise ErreurEdition("\n".join([f"{n} erreur(s), rien n'est écrit :", *self.erreurs[:ERREURS_MAX]]
                                              + ([f"… et {n - ERREURS_MAX} autres"] if n > ERREURS_MAX else [])))
            self._bilan([(o, nom) for o, _, nom in travaux])
        finally:
            self.e._regroupees = None

    def _essayer(self, nom: str, fonction, *args):
        """Une erreur n'arrête pas le lot : tout est essayé, pour les donner toutes d'un coup."""
        self.cx.execute("SAVEPOINT lot")
        try:
            r = fonction(*args)
        except (ErreurEdition, modeles.ErreurModele, ValueError) as x:
            self.cx.execute("ROLLBACK TO lot")
            self.cx.execute("RELEASE lot")
            self.erreurs.append(f"- {nom} : {x}")
            self.rates.add(_sans_accents(nom))
            return None
        self.cx.execute("RELEASE lot")
        return r

    def _ouvrir(self, f, numero: int, travaux: list) -> str | None:
        """Crée la fiche (ou trouve celle à modifier), et celles décrites dans ses propriétés."""
        nom = str((f.get("nom") or f.get("fiche")) if isinstance(f, dict) else "") or f"fiche n° {numero}"
        o = self._essayer(nom, self._creer_ou_trouver, f, nom)
        if o:
            travaux.append((o, f, nom))
            for v in f.get("proprietes", {}).values():
                for x in _liste(v):
                    if isinstance(x, dict):
                        x["_id"] = self._ouvrir(x, numero, travaux)
        return o

    def _creer_ou_trouver(self, f, nom: str) -> str:
        _cles(f, "fiche", nom)
        if not isinstance(f.get("proprietes", {}), dict):
            raise ErreurEdition("« proprietes » : un objet JSON {nom: valeur} est attendu")
        if f.get("fiche"):
            if f.get("type"):
                raise ErreurEdition("« type » va avec « nom » (fiche à créer), pas avec « fiche »")
            o = self._trouver(f["fiche"], None, None)
            self.e._pas_supprime(o)
            self.ecarts_avant.setdefault(o, {d["message"] for d in modeles.defauts_fiche(self.cx, o)})
            return o
        if not f.get("type") or not (f.get("nom") or "").strip():
            raise ErreurEdition("donner « type » et « nom » (à créer), ou « fiche » (à modifier)")
        type_id = resoudre_type(self.cx, f["type"])
        meme = [x for x in self.par_nom.get(_sans_accents(nom.strip()), [])
                if branche(self.cx, self._type(x)) == branche(self.cx, type_id)]
        if meme and not f.get("doublon"):
            raise ErreurEdition(f"existe déjà : {self._homonymes(meme)} (« fiche » pour la modifier, « doublon »: true "
                                "pour en créer une autre)")
        commun = self.lot["commun"]
        etat = f.get("etat") or commun.get("etat")
        o = self.e.creer(f["type"], nom, classements=list(dict.fromkeys(
            [*_liste(commun.get("classer")), *_liste(f.get("classer"))])), **({"etat": etat} if etat else {}))
        # la suite complète la ligne d'historique de la création
        self.e._regroupees[o] = self.cx.execute("SELECT max(id) FROM historique WHERE ligne_id = ?", (o,)).fetchone()[0]
        self.crees[o] = nom
        self.par_nom.setdefault(_sans_accents(nom.strip()), []).append(o)
        return o

    def _remplir(self, o: str, f: dict) -> None:
        e, nouvelle = self.e, o in self.crees
        noms = {r[0] for r in self.cx.execute("SELECT texte FROM nom WHERE objet_id = ?", (o,))}
        champs = {"alias": [a for a in _liste(f.get("alias")) if a not in noms], "statut": f.get("statut")}
        if not nouvelle:
            champs |= {"nom": f.get("nom"), "classer": _liste(f.get("classer")), "etat": f.get("etat")}
        champs["declasser"] = _liste(f.get("declasser"))
        if any(champs.values()):
            try:
                e.modifier(o, **champs)
            except ErreurEdition as x:
                if str(x) != "rien à modifier":  # déjà fait
                    raise
        parties = [(self._propriete, o, nom, v) for nom, valeurs in f.get("proprietes", {}).items() for v in _liste(valeurs)]
        parties += [(self._citer, o, c) for c in _liste(f.get("citer"))]
        if any(f.get(k) for k in ("note", "ajout_note", "passages")):
            parties.insert(0, (self._autour, o, self._note, o, f))
        rates = []
        for fonction, *args in parties:  # tout est essayé : une erreur dans la note ne cache pas les suivantes
            try:
                fonction(*args)
            except (ErreurEdition, modeles.ErreurModele, ValueError) as x:
                rates.append(str(x))
        if rates:
            raise ErreurEdition("\n  et ".join(rates))

    def _autour(self, o: str, fonction, *args) -> None:
        avant = self.e._etat(o)
        fonction(*args)
        apres = self.e._etat(o)
        if apres != avant:
            self.e._historiser(o, "modification", avant, apres)

    # -- note ------------------------------------------------------------------------------------------

    def _note(self, o: str, f: dict) -> None:
        note = avant = self.e._note(o)
        if f.get("note"):
            note = self._inserer(o, *self.sources.marques(f["note"]))
        if f.get("ajout_note"):
            ajout = self._inserer(o, *self.sources.marques(f["ajout_note"]))
            note = f"{note.rstrip()}\n\n{ajout}" if note.strip() else ajout
        for p in _liste(f.get("passages")):
            passage, marques = self.sources.marques(p)
            passage = passage.strip()
            if not marques or not passage:
                raise ErreurEdition(f"« passages » : un passage de la note suivi d'une citation, reçu « {p} »")
            if note.count(passage) != 1:
                raise ErreurEdition(f"passage {'répété' if passage in note else 'introuvable'} dans la note : « {passage} »")
            place = REPERES.match(note, note.index(passage) + len(passage)).end()  # après les repères déjà là
            note = note[:place] + self._inserer(o, "", [(0, c) for _, c in marques]) + note[place:]
        self.e._ecrire_note(o, note)
        if f.get("note"):
            for rang in {int(r) for r in citations.REPERE.findall(avant)} - {int(r) for r in citations.REPERE.findall(note)}:
                self._compter(o, "citation retirée", self.cx.execute(
                    "DELETE FROM citation WHERE cible_table = 'objet' AND cible_id = ? AND rang = ?", (o, rang)).rowcount)

    def _inserer(self, o: str, texte: str, marques: list[tuple[int, dict]]) -> str:
        """Le texte avec, à la place de chaque marque, le repère de sa citation."""
        res, fin = "", 0
        for place, c in marques:
            self._ajouter_citation("objet", o, c, o, toujours=True)
            rang = self.cx.execute("SELECT max(rang) FROM citation WHERE cible_table = 'objet' AND cible_id = ?",
                                   (o,)).fetchone()[0]
            res += texte[fin:place] + citations.repere(rang)
            fin = place
        return res + texte[fin:]

    def _ajouter_citation(self, table: str, ident: str, c: dict, o: str, **options) -> None:
        n = self.e._citer(table, ident, [c["adresse"]], c["extrait"], localisation=c["localisation"],
                          traduction=c.get("traduction"), **options)
        self._compter(o, "citation", n)

    def _compter(self, o: str, quoi: str, n: int = 1) -> None:
        if n:
            d = self.comptes.setdefault(o, {})
            d[quoi] = d.get(quoi, 0) + n

    # -- propriétés ------------------------------------------------------------------------------------

    def _propriete(self, o: str, nom: str, v) -> None:
        cites, ref = [], v
        if isinstance(v, dict):
            ref = v.get("_id")
            if not ref:
                return  # pas créée : son erreur est déjà donnée
        else:
            texte, marques = self.sources.marques("oui" if v is True else str(v))
            ref, cites = texte.strip(), [c for _, c in marques]
            if not ref:
                raise ErreurEdition(f"« {nom} » : valeur vide")
        champ = self._champ(o, nom)
        if champ is not None and not isinstance(v, dict) and (not champ["lien_id"] or self._est_valeur(champ, ref)):
            self._valeur(o, nom, champ, ref, cites)
        else:
            self._lien(o, nom, champ, ref, cites)

    def _champ(self, o: str, nom: str):
        try:
            return self.e._champ(o, nom, False, "")
        except ErreurEdition:
            return None

    def _est_valeur(self, champ, texte: str) -> bool:
        """Double type (« fiches ou date ») : la valeur tapée, ou le nom d'une fiche ?"""
        if champ["nature"] == "date":
            try:
                calendriers.lire_date(self.cx, texte)
                return True
            except ValueError:
                return False
        return not self.par_nom.get(_sans_accents(texte))

    def _valeur(self, o: str, nom: str, champ, valeur: str, cites: list[dict]) -> None:
        def ecrire() -> None:
            deja = [tuple(r) for r in self.cx.execute(
                "SELECT texte, nombre, date_giga, date_reste, date_precision FROM valeur WHERE objet_id = ? AND "
                "champ_id = ?", (o, champ["id"]))]
            self.cx.execute("SAVEPOINT valeur")
            self.e._poser_valeur(o, champ["code"], valeur, False)
            if deja and deja == [tuple(r) for r in self.cx.execute(
                    "SELECT texte, nombre, date_giga, date_reste, date_precision FROM valeur WHERE objet_id = ? AND "
                    "champ_id = ?", (o, champ["id"]))]:
                self.cx.execute("ROLLBACK TO valeur")  # la même : la ligne d'avant reste, avec ses citations
            else:
                self._compter(o, "valeur")
            self.cx.execute("RELEASE valeur")
        self._autour(o, ecrire)
        for c in cites:
            self._compter(o, "citation", self.e.citer(o, [c["adresse"]], extrait=c["extrait"], sur=champ["code"],
                                                      localisation=c["localisation"], traduction=c["traduction"]))

    def _lien(self, o: str, nom: str, champ, ref: str, cites: list[dict]) -> None:
        if champ is not None and champ["lien_id"]:
            tr, inverse = champ["lien_id"], champ["lien_sens"] == "entrant"
        else:
            tr, inverse = self._type_lien(o, nom)
        if _sans_accents(ref) in self.rates and not self.par_nom.get(_sans_accents(ref)):
            return  # fiche du lot déjà signalée en erreur
        cible = self._trouver(ref, o, (tr, inverse))
        code, sym = self.cx.execute("SELECT code, symetrique FROM type_relation WHERE id = ?", (tr,)).fetchone()
        s, c = (cible, o) if inverse else (o, cible)
        if sym:
            s, c = min(s, c), max(s, c)
        trouver = lambda: self.cx.execute("SELECT id FROM relation WHERE type_relation_id = ? AND source_id = ? "
                                          "AND cible_id = ?", (tr, s, c)).fetchone()
        if not trouver():
            self.e.lier(o, (INVERSE if inverse else "") + code, cible)
            self._compter(o, "lien")
        if cites:
            ident = str(trouver()[0])
            self._autour(s, lambda: [self._ajouter_citation("relation", ident, x, o) for x in cites])

    def _type_lien(self, o: str, nom: str) -> tuple[str, bool]:
        """Le lien de ce nom. Plusieurs liens portent ce nom (« Géographie ») : celui que déclare le modèle de la
        fiche ou le plus proche de ses parents, sinon celui qu'emploient leurs fiches."""
        try:
            return self.e._type_relation(nom, o)
        except ErreurEdition as x:
            types = modeles._types(self.cx)
            trouves = [(tr, sens == "entrant") for tr, sens in self.cx.execute(
                "SELECT id, 'sortant' FROM type_relation WHERE libelle = ? COLLATE NOCASE UNION ALL "
                "SELECT id, 'entrant' FROM type_relation WHERE libelle_inverse = ? COLLATE NOCASE", (nom, nom))]
            declares = [modeles._regles_propres(self.cx), modeles._limites_propres(self.cx), cibles.propres(self.cx)]
            chaine = modeles._ascendance(types, self._type(o))
            for siens in [*([k for k in trouves if any((k[0], "entrant" if k[1] else "sortant") in d.get(t, {})
                                                       for d in declares)] for t in chaine),
                          *([k for k in trouves if self._emploie(modeles._descendance(types, t), *k)] for t in chaine)]:
                if len(siens) == 1:
                    return siens[0]
            if trouves:
                raise
            noms = sorted(cibles.noms_du_modele(self.cx, self._type(o)).values())
            raise ErreurEdition(f"propriété inconnue : « {nom} » (celles de « {type_de(self.cx, o)} » : "
                                f"{', '.join(noms)})") from x

    def _emploie(self, types: list[str], tr: str, inverse: bool) -> bool:
        return self.cx.execute(
            f"SELECT 1 FROM relation r JOIN objet o ON o.id = r.{'cible_id' if inverse else 'source_id'} WHERE "
            f"r.type_relation_id = ? AND o.type_id IN ({','.join('?' * len(types))}) LIMIT 1", (tr, *types)).fetchone() is not None

    def _citer(self, o: str, c: dict) -> None:
        _cles(c, "citer", "« citer »")
        s = self.sources.citation(c.get("source") or "", c.get("extrait"))
        n = self.e.citer(o, [s["adresse"]], extrait=s["extrait"], sur=c.get("sur"), localisation=s["localisation"],
                         traduction=c.get("traduction"), commentaire=c.get("commentaire"), role=c.get("sens"),
                         valeur=c.get("valeur"))
        self._compter(o, "citation", n)

    def _completer_source(self, adresse: str, cle: str) -> None:
        s = self.sources.declarees[cle]
        proprietes = {**self.lot["commun"].get("sources", {}).get("proprietes", {}), **s.get("proprietes", {})}
        sid = self.e._source(adresse)[0]
        actuel = nom_principal(self.cx, sid)
        if s.get("nom") not in (None, "", actuel) and actuel == titre_depuis_url(lecture_textes.adresse(self.cx, sid) or ""):
            self.e.modifier(sid, nom=s["nom"])
        for nom, valeurs in proprietes.items():
            for v in _liste(valeurs):
                for x in self._remplacer(v, s):
                    self._propriete(sid, nom, x)
        if cle in self.sources.copies and self.dossier_fichiers and not lecture_textes.copie(self.cx, sid):
            try:
                self.e.garder_copie(sid, fichiers.ranger(self.dossier_fichiers, self.sources.copies[cle],
                                                         "copie" + textes_sources.EXTENSION, tableaux=True))
            except fichiers.ErreurFichier as x:
                self.b.remarques.append(f"Copie du texte non gardée ({adresse}) : {x}")

    def _remplacer(self, valeur, source: dict) -> list:
        """La valeur avec ce que dit la source à la place de « {auteurs} » ou « {parution} » : une par auteur."""
        if not isinstance(valeur, str) or not (m := TROU.search(valeur)):
            return [valeur]
        dits = [str(x) for x in _liste(source.get(m[1]))]
        if m[1] == "auteurs":
            self.sans_fiche |= {x: None for x in dits if not self.par_nom.get(_sans_accents(x))}
            dits = [x for x in dits if x not in self.sans_fiche]
        return [valeur.replace(m[0], x) for x in dits]

    # -- références ------------------------------------------------------------------------------------

    def _type(self, o: str) -> str:
        return self.cx.execute("SELECT type_id FROM objet WHERE id = ?", (o,)).fetchone()[0]

    def _homonymes(self, ids: list[str]) -> str:
        ids = list(dict.fromkeys(ids))
        return " ; ".join(f"{i} [{type_de(self.cx, i)}] {nom_principal(self.cx, i)}" for i in ids[:HOMONYMES_MAX]) \
            + (f" ; et {len(ids) - HOMONYMES_MAX} autres" if len(ids) > HOMONYMES_MAX else "")

    def _trouver(self, ref: str, depuis: str | None, lien: tuple[str, bool] | None) -> str:
        """La fiche désignée par son identifiant, « [Type] Nom » ou son nom. Des homonymes sont départagés par ce
        que le lien accepte, puis en écartant les sources, puis par l'univers de la fiche ``depuis``."""
        ref = str(ref).strip()
        if self.cx.execute("SELECT 1 FROM objet WHERE id = ?", (ref,)).fetchone():
            return ref
        m = re.fullmatch(r"\[([^\]]+)\]\s*(.+)", ref)
        ids = list(dict.fromkeys(self.par_nom.get(_sans_accents(m[2] if m else ref), [])))
        if m:
            types = set(_sous_types(self.cx, resoudre_type(self.cx, m[1])))
            ids = [i for i in ids if self._type(i) in types]
        if not ids:
            return resoudre(self.cx, ref)  # identifiant Notion ; sinon l'erreur habituelle
        exacts = [i for i in ids if self.cx.execute("SELECT 1 FROM nom WHERE objet_id = ? AND texte = ?",
                                                    (i, m[2] if m else ref)).fetchone()]
        ids = exacts or ids  # « Etat » et « État » sont deux noms : l'écriture exacte d'abord
        for garder in (lambda i: lien is None or self._accepte(lien, depuis, i),
                       lambda i: self._type(i) not in self.sources_types,
                       lambda i: depuis is None or bool(self._univers(i) & self._univers(depuis))):
            if len(ids) > 1:
                ids = [i for i in ids if garder(i)] or ids
        if len(ids) > 1:
            raise ErreurEdition(f"« {ref} » désigne plusieurs fiches, donner l'identifiant ou « [Type] Nom » : "
                                f"{self._homonymes(ids)}")
        return ids[0]

    def _accepte(self, lien: tuple[str, bool], o: str, cible: str) -> bool:
        tr, inverse = lien
        try:
            modeles.verifier_lien(self.cx, tr, *((cible, o) if inverse else (o, cible)))
            return True
        except modeles.ErreurModele:
            return False

    def _univers(self, o: str) -> set[str]:
        from omnipotent.organisation import AXE_UNIVERS
        return {r[0] for r in self.cx.execute(
            "SELECT c.terme_id FROM classement c JOIN terme t ON t.id = c.terme_id JOIN axe a ON a.id = t.axe_id "
            "WHERE c.objet_id = ? AND a.code = ?", (o, AXE_UNIVERS))}

    # -- bilan -----------------------------------------------------------------------------------------

    def _bilan(self, fiches: list[tuple[str, str]]) -> None:
        b, ecarts, creees, changees = self.b, {}, 0, 0
        touchees = self.e._regroupees
        for o, nom in dict(fiches).items():
            if o not in self.crees and o not in touchees:
                continue  # déjà comme demandé
            creees, changees = creees + (o in self.crees), changees + (o not in self.crees)
            detail = ", ".join(f"{n} {quoi}(s)" for quoi, n in sorted(self.comptes.get(o, {}).items()))
            b.noter(self.cx, o, ("créée" if o in self.crees else "modifiée") + (f" : {detail}" if detail else ""))
            for d in modeles.defauts_fiche(self.cx, o):
                if d["message"] not in self.ecarts_avant.get(o, ()):
                    ecarts.setdefault(d["message"], []).append(nom)
        b.compte = creees + changees
        total = lambda quoi: sum(c.get(quoi, 0) for c in self.comptes.values())
        b.remarques.append(f"{creees} créée(s), {changees} modifiée(s) ; {total('lien')} lien(s), "
                           f"{total('citation')} citation(s)"
                           + (f", dont {self.sources.non_verifies} extrait(s) non vérifié(s) (source sans « texte »)"
                              if self.sources.non_verifies else ""))
        if n := total("citation retirée"):
            b.remarques.append(f"{n} citation(s) retirée(s) : leur repère n'est plus dans la nouvelle note")
        if self.sans_fiche:
            b.remarques.append(f"Auteurs de sources sans fiche, non liés : {', '.join(self.sans_fiche)}")
        for message, noms in sorted(ecarts.items(), key=lambda x: -len(x[1]))[:ECARTS_MAX]:
            b.remarques.append(f"Écart au modèle : {message} — {len(noms)} fiche(s) : {', '.join(noms[:3])}"
                               + ("…" if len(noms) > 3 else ""))
        if len(ecarts) > ECARTS_MAX:
            b.remarques.append(f"… et {len(ecarts) - ECARTS_MAX} autres écarts au modèle")


def appliquer_lot(e: Edition, chemin: str | Path, appliquer: bool = False, commande: str = "creer",
                  dossier_fichiers: str | Path | None = None) -> Bilan:
    chemin = Path(chemin)
    lot = lire(chemin)
    b = Bilan(commande, f"lot « {chemin.name} »", appliquer)

    def travail(_fiches: _Fiches) -> None:
        _Lot(e, lot, chemin.parent, b, Path(dossier_fichiers) if appliquer and dossier_fichiers else None).faire()

    _executer(e, appliquer, travail)
    return b
