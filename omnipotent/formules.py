"""Valeurs calculées : une petite langue de formules, sûre (elle ne fait que LIRE la fiche).

Une valeur partagée (table ``valeur_def``) de nature « calcul » range son réglage en JSON (colonne ``calcul``) ;
l'encart d'un modèle la montre par une entrée ``{"valeur": code}`` (clé « valeur:<code> »). Le réglage dit :

- ``entrees`` : ce que la formule lit, [{"nom": "Naissance", "cle": "Personnages:Naissance", "absente": …}] ;
  ``cle`` est une clé de propriété (lien « code », « ~code » pour un lien qui arrive, « axe:code »,
  « champ:code » une valeur saisie, « valeur:code » une autre valeur calculée) ; ``absente`` dit quoi faire si la fiche ne l'a pas : « cacher » (la ligne disparaît),
  « remplir » (« à remplir ») ou « texte:… » (ce texte). Une entrée obligatoire dans le modèle montre toujours
  « à remplir ».
- ``formule`` (mode Formule) ou ``code`` (mode Code : un calcul écrit dans le programme, voir
  ``CALCULS_CODE`` ; il reçoit les entrées dans l'ordre).
- ``forme`` : « auto » (ce que la formule donne) ou « compte » (le nombre de lignes seulement) ; ``max`` (lignes
  visibles) reste sur l'entrée, comme pour les autres lignes.

Une valeur est une liste de LIGNES (une par fiche liée, par terme, par valeur de champ…), chaque ligne une liste
de MORCEAUX {texte, id?, date?} : exactement ce que l'encart affiche (morceaux séparés par « · », lignes l'une
sous l'autre). La formule :

    Naissance                       les fiches liées par l'entrée « Naissance » (leur nom, cliquable)
    Naissance.date                  la date de chacune ; aussi .fin, .lieu, .nom, .modèle, ou une propriété
                                    du modèle lié : .[Histoire:Géographie], .[champ:Type], .[axe:sorte]
    fiche.dates, fiche.début…       la fiche elle-même (toujours là, sans entrée) ; aussi .univers, .modèle
    a · b                           côte à côte, ligne par ligne (« Naissance.date · Naissance.lieu »)
    "texte", 12                     un texte, un nombre
    durée(a, b) compte(a) premier(a) garder(a, n) année(a) si(a, b, c) ou(a, b…) joindre(a, " · ")

Un nom avec des espaces s'écrit entre crochets : ``[Lieu de naissance].nom``. Aucune instruction ne peut écrire,
ouvrir un fichier ni lancer quoi que ce soit : la formule est lue par ce module (pas par Python).
"""

import re
import sqlite3
from dataclasses import dataclass, field


class ErreurFormule(ValueError):
    pass


FONCTIONS = {  # nom: (arguments au moins, au plus, explication) — l'aide de l'écran des modèles
    "durée": (2, 2, "années entre deux dates : durée(Naissance.date, Mort.date)"),
    "compte": (1, 1, "nombre de lignes : compte(Membres)"),
    "premier": (1, 1, "la première ligne seulement"),
    "garder": (2, 2, "les n premiers morceaux de chaque ligne : garder(Naissance.lieu, 2)"),
    "année": (1, 1, "l'année d'une date"),
    "si": (2, 3, "si(a, b, c) : b si a n'est pas vide, sinon c"),
    "ou": (2, 9, "la première valeur pas vide"),
    "joindre": (1, 2, "toutes les lignes sur une seule : joindre(Culture, \", \")"),
}
PROPRIETES = {  # propriétés toutes faites d'une fiche (le reste : une propriété de son modèle)
    "nom": "son nom (cliquable)",
    "date": "sa date (début)", "début": "sa date de début", "fin": "sa date de fin",
    "dates": "début et fin", "lieu": "ses lieux", "modèle": "son modèle", "univers": "ses univers",
}
FICHE = "fiche"  # la fiche elle-même, toujours lisible
ABSENTES = ("cacher", "remplir")  # ou « texte:… »
A_REMPLIR = "à remplir"
FORMES = ("auto", "compte")
VALEUR = "valeur:"  # clé d'une valeur calculée (table valeur_def, nature « calcul »)


# -- lecture de la formule -----------------------------------------------------------------------------------
_JETON = re.compile(r"""\s*(?:
    (?P<texte>"(?:[^"\\]|\\.)*"|«[^»]*»)
  | (?P<nombre>-?\d+(?:[.,]\d+)?)
  | (?P<crochet>\[[^\]]+\])
  | (?P<nom>[^\W\d][\w'’\-]*)
  | (?P<signe>[().,·&])
)""", re.VERBOSE)


def _jetons(texte: str) -> list[tuple[str, str]]:
    res, i = [], 0
    while i < len(texte):
        if texte[i:].strip() == "":
            break
        m = _JETON.match(texte, i)
        if not m or m.end() == i:
            raise ErreurFormule(f"je ne comprends pas « {texte[i:].strip()[:20]} »")
        sorte = m.lastgroup
        v = m.group(sorte)
        if sorte == "texte":
            v = v[1:-1].replace('\\"', '"').strip() if v.startswith("«") else v[1:-1].replace('\\"', '"')
        elif sorte == "crochet":
            sorte, v = "nom", v[1:-1].strip()
        elif sorte == "signe" and v == "&":
            v = "·"
        res.append((sorte, v))
        i = m.end()
    return res


@dataclass
class Noeud:
    sorte: str            # texte, nombre, nom, propriete, fonction, cote
    valeur: object = None
    enfants: list = field(default_factory=list)


class _Lecteur:
    def __init__(self, texte: str):
        self.j = _jetons(texte)
        self.i = 0

    def voir(self):
        return self.j[self.i] if self.i < len(self.j) else (None, None)

    def prendre(self, signe: str | None = None):
        s, v = self.voir()
        if s is None:
            raise ErreurFormule("la formule s'arrête trop tôt" + (f" (il manque « {signe} »)" if signe else ""))
        if signe is not None and (s, v) != ("signe", signe):
            raise ErreurFormule(f"« {signe} » attendu, pas « {v} »")
        self.i += 1
        return s, v

    def formule(self) -> Noeud:
        n = self.cote()
        if self.voir()[0] is not None:
            raise ErreurFormule(f"« {self.voir()[1]} » en trop")
        return n

    def cote(self) -> Noeud:
        parts = [self.terme()]
        while self.voir() == ("signe", "·"):
            self.prendre()
            parts.append(self.terme())
        return parts[0] if len(parts) == 1 else Noeud("cote", enfants=parts)

    def terme(self) -> Noeud:
        s, v = self.prendre()
        if s == "texte":
            n = Noeud("texte", v)
        elif s == "nombre":
            n = Noeud("nombre", v.replace(",", "."))
        elif s == "nom" and self.voir() == ("signe", "("):
            if v not in FONCTIONS:
                raise ErreurFormule(f"fonction inconnue : « {v} » (au choix : {', '.join(FONCTIONS)})")
            self.prendre("(")
            args = []
            if self.voir() != ("signe", ")"):
                args.append(self.cote())
                while self.voir() == ("signe", ","):
                    self.prendre()
                    args.append(self.cote())
            self.prendre(")")
            mini, maxi, _ = FONCTIONS[v]
            if not mini <= len(args) <= maxi:
                raise ErreurFormule(f"« {v} » prend {mini if mini == maxi else f'{mini} à {maxi}'} valeur"
                                    f"{'s' if maxi > 1 else ''}, pas {len(args)}")
            n = Noeud("fonction", v, args)
        elif s == "nom":
            n = Noeud("nom", v)
        elif (s, v) == ("signe", "("):
            n = self.cote()
            self.prendre(")")
        else:
            raise ErreurFormule(f"« {v} » inattendu")
        while self.voir() == ("signe", "."):
            self.prendre()
            s2, v2 = self.prendre()
            if s2 != "nom":
                raise ErreurFormule(f"une propriété est attendue après « . », pas « {v2} »")
            n = Noeud("propriete", v2, [n])
        return n


def lire(formule: str) -> Noeud:
    """La formule lue (refuse ce qui n'est pas de la langue, avec une explication en français)."""
    if not (formule or "").strip():
        raise ErreurFormule("formule vide")
    return _Lecteur(formule).formule()


def noms_utilises(noeud: Noeud) -> set[str]:
    """Les noms d'entrées que la formule lit (« fiche » compris)."""
    if noeud.sorte == "nom":
        return {noeud.valeur}
    return set().union(*(noms_utilises(x) for x in noeud.enfants)) if noeud.enfants else set()


def proprietes_de(noeud: Noeud, nom: str) -> set[str]:
    """Les propriétés lues sur l'entrée ``nom`` (« Naissance.lieu » → {"lieu"})."""
    res = set()
    if noeud.sorte == "propriete" and noeud.enfants[0].sorte == "nom" and noeud.enfants[0].valeur == nom:
        res.add(noeud.valeur)
    for x in noeud.enfants:
        res |= proprietes_de(x, nom)
    return res


# -- calcul -------------------------------------------------------------------------------------------------
@dataclass
class Ligne:
    morceaux: list                 # [{texte, id?, date?}]
    fiche: str | None = None       # la fiche dont la ligne parle (pour lire ses propriétés)


class _Calcul:
    def __init__(self, cx: sqlite3.Connection, o: str, f: dict | None, valeurs_entrees: dict[str, list[Ligne]],
                 pile: frozenset = frozenset()):
        self.cx, self.o, self.f, self.entrees, self.pile = cx, o, f, valeurs_entrees, pile

    def valeur(self, n: Noeud) -> list[Ligne]:
        if n.sorte == "texte":
            return [Ligne([{"texte": n.valeur}])] if n.valeur else []
        if n.sorte == "nombre":
            return [Ligne([{"texte": n.valeur}])]
        if n.sorte == "nom":
            if n.valeur == FICHE:
                from omnipotent.edition.commun import nom_principal
                return [Ligne([{"texte": nom_principal(self.cx, self.o), "id": self.o}], self.o)]
            if n.valeur not in self.entrees:
                raise ErreurFormule(f"entrée inconnue : « {n.valeur} » (entrées : "
                                    f"{', '.join([*self.entrees, FICHE])})")
            return self.entrees[n.valeur]
        if n.sorte == "propriete":
            return [Ligne(self.propriete(x.fiche, n.valeur) if x.fiche else [], x.fiche)
                    for x in self.valeur(n.enfants[0])]
        if n.sorte == "cote":
            return _cote([self.valeur(x) for x in n.enfants])
        return getattr(self, "f_" + {"durée": "duree", "année": "annee"}.get(n.valeur, n.valeur))(
            *[self.valeur(x) for x in n.enfants])

    # propriétés d'une fiche
    def propriete(self, x: str, p: str) -> list[dict]:
        from omnipotent.edition import lecture as lec
        from omnipotent.edition.commun import nom_principal
        cx, ici = self.cx, x == self.o and self.f is not None  # sans fiche construite : lue comme une fiche liée
        if p == "nom":
            return [{"texte": nom_principal(cx, x), "id": x}]
        if p in ("date", "début", "fin"):
            code = "fin" if p == "fin" else "début"
            d = (self.f["periode"].get("debut" if code == "début" else "fin") if ici
                 else lec._date_effective(cx, x, code))
            if ici and code == "fin" and self.f["periode"].get("en_cours"):
                return [{"texte": d, "date": False}] if d else []  # « en cours » n'est pas une date
            # la date d'une fiche liée mène à elle (« Naissance » : la date ouvre l'événement)
            return [{"texte": d, "date": True, **({} if ici else {"id": x})}] if d else []
        if p == "dates":
            return self.propriete(x, "début") + self.propriete(x, "fin")
        if p == "lieu":
            return [{"texte": y["nom"], "id": y["id"]} for y in lec._lieux(cx, x)]
        if p == "modèle":
            t = cx.execute("SELECT t.code FROM objet o JOIN type t ON t.objet_id = o.type_id WHERE o.id=?",
                           (x,)).fetchone()
            return [{"texte": lec.libelles_types(cx).get(t[0], t[0])}] if t else []
        if p == "univers":
            if ici:
                return [{"texte": u, "pastille": self.f.get("pastilles", {}).get(u)} for u in self.f["univers"]]
            return []
        return [m for ligne in lignes_propriete(cx, x, p, self.pile) for m in ligne.morceaux]

    # fonctions
    def f_duree(self, a, b):
        from omnipotent.edition.lecture import duree_en_annees, texte_duree
        res = []
        for x, y in _paires(a, b):
            bornes = duree_en_annees(_premiere_date(x), _premiere_date(y))
            res.append(Ligne([{"texte": texte_duree(bornes)}] if bornes else []))
        return res

    def f_compte(self, a):
        n = len([x for x in a if x.morceaux])
        return [Ligne([{"texte": f"{n:,}".replace(",", " ")}])] if n else []

    def f_premier(self, a):
        return [x for x in a if x.morceaux][:1]

    def f_garder(self, a, n):
        try:
            k = int(float(_texte(n)))
        except ValueError:
            raise ErreurFormule("garder(a, n) : n doit être un nombre") from None
        return [Ligne(x.morceaux[:max(0, k)], x.fiche) for x in a]

    def f_annee(self, a):
        res = []
        for x in a:
            d = _premiere_date(x)
            m = re.match(r"^-?\d+", d or "")
            res.append(Ligne([{"texte": m.group(0)}] if m else [], x.fiche))
        return res

    def f_si(self, a, b, c=None):
        return b if _plein(a) else (c or [])

    def f_ou(self, *valeurs):
        """Ligne par ligne, la première valeur pas vide (« ou(Naissance.date, "date inconnue") ») ; un texte de
        repli mène à la fiche de sa ligne."""
        n = max(len(v) for v in valeurs)
        res = []
        for i in range(n):
            lignes = [v[0] if len(v) == 1 else (v[i] if i < len(v) else None) for v in valeurs]
            fiche = next((x.fiche for x in lignes if x and x.fiche), None)
            x = next((x for x in lignes if x and x.morceaux), None)
            morceaux = x.morceaux if x else []
            if x is not None and x.fiche is None and fiche and len(morceaux) == 1 and "id" not in morceaux[0]:
                morceaux = [{**morceaux[0], "id": fiche}]
            res.append(Ligne(morceaux, fiche))
        return res

    def f_joindre(self, a, sep=None):
        s = _texte(sep) if sep else None
        morceaux = []
        for x in a:
            if not x.morceaux:
                continue
            if morceaux and s is not None:
                morceaux[-1] = {**morceaux[-1], "apres": s}  # le séparateur suit le morceau (pas un morceau)
            morceaux += x.morceaux
        return [Ligne(morceaux)] if morceaux else []


def _plein(v: list[Ligne]) -> bool:
    return any(x.morceaux for x in v)


def _texte(v: list[Ligne]) -> str:
    return " ".join(m["texte"] for x in v for m in x.morceaux)


def _premiere_date(x: Ligne) -> str | None:
    return next((m["texte"] for m in x.morceaux if m.get("date")), None)


def _paires(a: list[Ligne], b: list[Ligne]):
    if len(a) == 1 or len(b) == 1:
        return [(x, y) for x in a for y in b]
    return list(zip(a, b))


def _cote(valeurs: list[list[Ligne]]) -> list[Ligne]:
    """Côte à côte, ligne par ligne ; une valeur d'une seule ligne va avec chaque ligne des autres."""
    n = max((len(v) for v in valeurs), default=0)
    res = []
    for i in range(n):
        morceaux, fiche = [], None
        for v in valeurs:
            x = v[0] if len(v) == 1 else (v[i] if i < len(v) else None)
            if x:
                morceaux += x.morceaux
                fiche = fiche or x.fiche
        res.append(Ligne(morceaux, fiche))
    return res


def lignes_propriete(cx: sqlite3.Connection, o: str, cle: str, pile: frozenset = frozenset()) -> list[Ligne]:
    """Les lignes d'une propriété de la fiche ``o`` (clé « code », « ~code », « axe:… », « champ:… », ou le nom
    d'un champ, d'un axe, ou le libellé d'un lien)."""
    from omnipotent.edition import lecture as lec
    from omnipotent.edition.commun import nom_principal
    k = _cle(cx, cle, o)
    if k[0] == "#valeur":  # une autre valeur calculée, lue sur la fiche ``o``
        if k[1] in pile:
            raise ErreurFormule(f"la valeur « {k[1]} » se lit elle-même (boucle)")
        r = calculer(cx, o, None, definition(cx, k[1])[1], pile=pile | {k[1]})
        # chaque ligne mène à la fiche de son premier morceau (Naissance : l'événement), pour lire .date, .lieu…
        return [Ligne(m, m[0].get("id") if m else None) for m in r or []]
    if k[0] == "#champ":
        return [Ligne([{"texte": lec._valeur_affichee(v), "date": v["date_giga"] is not None}]) for v in cx.execute(
            "SELECT v.* FROM valeur v JOIN champ c ON c.id = v.champ_id WHERE v.objet_id = ? AND c.code = ? "
            "ORDER BY v.id", (o, k[1]))]
    if k[0] == "#axe":
        return [Ligne([{"texte": r[0]}]) for r in cx.execute(
            "SELECT t.libelle FROM classement c JOIN terme t ON t.id = c.terme_id JOIN axe a ON a.id = t.axe_id "
            "WHERE c.objet_id = ? AND a.code = ? ORDER BY t.libelle", (o, k[1]))]
    ici, autre = ("source_id", "cible_id") if k[1] == "sortant" else ("cible_id", "source_id")
    symetrique = cx.execute("SELECT symetrique FROM type_relation WHERE id=?", (k[0],)).fetchone()[0]
    sql = (f"SELECT r.{autre}, r.ordre, r.id FROM relation r JOIN objet y ON y.id = r.{autre} WHERE r.{ici} = ? "
           "AND r.type_relation_id = ? AND y.supprime_le IS NULL")
    params = [o, k[0]]
    if symetrique:  # un lien symétrique vaut dans les deux sens
        sql += (f" UNION ALL SELECT r.{ici}, r.ordre, r.id FROM relation r JOIN objet y ON y.id = r.{ici} "
                f"WHERE r.{autre} = ? AND r.type_relation_id = ? AND y.supprime_le IS NULL")
        params += [o, k[0]]
    rangees = sorted(cx.execute(sql, params), key=lambda r: (r[1] is not None, r[1] or 0, r[2]))
    ids = list(dict.fromkeys(r[0] for r in rangees))  # dans l'ordre de l'encart d'avant (ordre, puis id)
    return [Ligne([{"texte": nom_principal(cx, x), "id": x}], x) for x in ids]


def _cle(cx: sqlite3.Connection, cle: str, o: str | None = None) -> tuple[str, str]:
    """Une clé de propriété ; un libellé de lien porté par plusieurs types (« Espèce ») désigne celui que la fiche
    ``o`` utilise, sinon le premier."""
    from omnipotent import modeles
    try:
        if cle.startswith(VALEUR):
            r = cx.execute("SELECT code FROM valeur_def WHERE code = ? COLLATE NOCASE AND nature = 'calcul'",
                           (cle[len(VALEUR):].strip(),)).fetchone()
            if not r:
                raise ErreurFormule(f"valeur calculée inconnue : « {cle[len(VALEUR):]} »")
            return "#valeur", r[0]
        return modeles.lire_cle(cx, cle)
    except modeles.ErreurModele:
        pass
    for table, nature in (("champ", "#champ"), ("axe", "#axe")):
        r = cx.execute(f"SELECT code FROM {table} WHERE code = ? COLLATE NOCASE", (cle,)).fetchone()
        if r:
            return nature, r[0]
    r = cx.execute("SELECT code FROM axe WHERE libelle = ? COLLATE NOCASE", (cle,)).fetchone()
    if r:
        return "#axe", r[0]
    candidats = []
    for code, libelle, inverse in cx.execute("SELECT code, libelle, libelle_inverse FROM type_relation ORDER BY code"):
        if (libelle or "").casefold() == cle.casefold():
            candidats.append(modeles.lire_lien(cx, code))
        if (inverse or "").casefold() == cle.casefold():
            candidats.append(modeles.lire_lien(cx, modeles.INVERSE + code))
    if len(candidats) > 1 and o:
        for k in candidats:
            ici = "source_id" if k[1] == "sortant" else "cible_id"
            if cx.execute(f"SELECT 1 FROM relation WHERE {ici} = ? AND type_relation_id = ? LIMIT 1",
                          (o, k[0])).fetchone():
                return k
    if candidats:
        return candidats[0]
    raise ErreurFormule(f"propriété inconnue : « {cle} »")


# -- calculs écrits dans le programme (mode « Code ») ----------------------------------------------------------
def _age(cx, o, f, *entrees):
    """Âge (ou durée) : années révolues entre la date de la 1re entrée et celle de la 2e ; sans entrée, entre le
    début et la fin de la fiche."""
    c = _Calcul(cx, o, f, {})
    if len(entrees) >= 2:
        a = [Ligne(c.propriete(x.fiche, "date"), x.fiche) if x.fiche else x for x in entrees[0]]
        b = [Ligne(c.propriete(x.fiche, "date"), x.fiche) if x.fiche else x for x in entrees[1]]
    else:
        a, b = [Ligne(c.propriete(o, "début"))], [Ligne(c.propriete(o, "fin"))]
    return c.f_duree(a, b)


CALCULS_CODE = {  # nom: (explication, fonction(cx, fiche, f, *valeurs des entrées) -> lignes)
    "âge": (("Années révolues entre la date de la 1re entrée et celle de la 2e (sans entrée : début et fin de "
             "la fiche), au jour près quand les dates le permettent."), _age),
}


# -- une ligne calculée de l'encart ----------------------------------------------------------------------------
def verifier(cx: sqlite3.Connection, calcul: dict) -> dict:
    """Le réglage d'une ligne calculée, nettoyé ; refuse (ErreurFormule) une formule fausse, une entrée inconnue
    ou en double, un calcul en code inconnu."""
    entrees, noms = [], set()
    for x in calcul.get("entrees") or []:
        nom, cle = (x.get("nom") or "").strip(), (x.get("cle") or "").strip()
        if not nom or not cle:
            raise ErreurFormule("chaque entrée a un nom et une propriété")
        if not re.fullmatch(r"[^\W\d][\w'’\-]*|[^\[\]]+", nom) or nom == FICHE:
            raise ErreurFormule(f"nom d'entrée impossible : « {nom} »")
        if nom in noms:
            raise ErreurFormule(f"deux entrées s'appellent « {nom} »")
        noms.add(nom)
        absente = (x.get("absente") or "cacher").strip()
        if absente not in ABSENTES and not absente.startswith("texte:"):
            raise ErreurFormule(f"« si absente » inconnu : « {absente} »")
        _cle(cx, cle)
        entrees.append({"nom": nom, "cle": cle, "absente": absente})
    res = {"entrees": entrees, "forme": calcul.get("forme") or "auto"}
    if res["forme"] not in FORMES:
        raise ErreurFormule(f"forme inconnue : « {res['forme']} »")
    if calcul.get("code"):
        if calcul["code"] not in CALCULS_CODE:
            raise ErreurFormule(f"calcul inconnu : « {calcul['code']} » (au choix : {', '.join(CALCULS_CODE)})")
        res["code"] = calcul["code"]
    else:
        n = lire(calcul.get("formule") or "")
        inconnus = noms_utilises(n) - noms - {FICHE}
        if inconnus:
            raise ErreurFormule(f"entrée inconnue : « {min(inconnus)} » (entrées : "
                                f"{', '.join([*[e['nom'] for e in entrees], FICHE])})")
        res["formule"] = calcul["formule"].strip()
    return res


def calculer(cx: sqlite3.Connection, o: str, f: dict | None, calcul: dict,
             obligatoires: set[str] = frozenset(), pile: frozenset = frozenset()) -> list[list[dict]] | None:
    """Les lignes de la valeur calculée pour la fiche ``o`` (dict de ``edition.fiche`` déjà construit), ou None :
    ligne à cacher. ``obligatoires`` : clés des entrées obligatoires dans le modèle (« à remplir » si absentes)."""
    valeurs, manque = {}, None
    for e in calcul.get("entrees", []):
        v = lignes_propriete(cx, o, e["cle"], pile)
        valeurs[e["nom"]] = v
        if not v and manque is None:
            manque = "remplir" if e["cle"] in obligatoires else e.get("absente", "cacher")
    if manque == "cacher":
        return None
    if manque == "remplir":
        return [[{"texte": A_REMPLIR, "a_remplir": True}]]
    if manque and manque.startswith("texte:"):
        return [[{"texte": manque[len("texte:"):]}]]
    c = _Calcul(cx, o, f, valeurs, pile)
    if calcul.get("code"):
        lignes = CALCULS_CODE[calcul["code"]][1](cx, o, f, *valeurs.values())
    else:
        lignes = c.valeur(lire(calcul["formule"]))
    lignes = [x.morceaux for x in lignes if x.morceaux]
    if calcul.get("forme") == "compte":
        return [[{"texte": f"{len(lignes):,}".replace(",", " ")}]] if lignes else None
    return lignes or None


def aide() -> dict:
    """Ce que l'écran des modèles montre sous la formule (fonctions, propriétés, calculs en code)."""
    return {"fonctions": [{"nom": k, "aide": v[2]} for k, v in FONCTIONS.items()],
            "proprietes": [{"nom": k, "aide": v} for k, v in PROPRIETES.items()],
            "codes": [{"nom": k, "aide": v[0]} for k, v in CALCULS_CODE.items()]}


# -- lignes d'avant les formules ------------------------------------------------------------------------------
def ref(nom: str) -> str:
    """Comment écrire un nom d'entrée dans une formule (entre crochets s'il a des espaces…)."""
    return nom if re.fullmatch(r"[^\W\d][\w'’\-]*", nom) and nom != FICHE else f"[{nom}]"


def equivalent(cx: sqlite3.Connection, e: dict) -> dict | None:
    """La formule qui donne le même affichage qu'une ligne d'encart d'avant les formules (Dates, Durée, Modèle,
    une ligne de lien dont on avait choisi ce qu'elle montre, un lien daté, un compte), ou None : la ligne
    montre une propriété telle quelle."""
    from omnipotent import modeles
    sorte = e.get("sorte")
    if sorte in ("periode", "duree", "modele"):
        return {"entrees": [], "forme": "auto",
                "formule": {"periode": "fiche.dates", "duree": "durée(fiche.début, fiche.fin)",
                            "modele": "fiche.modèle"}[sorte]}
    if "lien" not in e and "inverse" not in e:
        return None
    cle = modeles.cle_entree(e)
    nom = (e.get("libelle") or "").strip() or "Lien"
    entree = {"nom": nom, "cle": cle, "absente": "cacher"}
    r = ref(nom)
    if e.get("compte"):
        return {"entrees": [entree], "forme": "compte", "formule": r}
    if e.get("details") is not None:
        parts = []
        for d in e["details"]:
            if d == modeles.NOM:
                parts.append(f"{r}.nom")
            elif d == modeles.CHAMP + "début":
                parts.append(f"{r}.date")
            else:
                parts.append(f"{r}.[{d}]")
        return {"entrees": [entree], "forme": "auto", "formule": " · ".join(parts) or r}
    if "lien" in e:
        role = cx.execute("SELECT role_temps FROM type_relation WHERE code=?", (e["lien"],)).fetchone()
        if role and role[0] in ("debut", "fin"):
            return {"entrees": [entree], "forme": "auto", "formule": f'ou({r}.date, "date inconnue") · garder({r}.lieu, 2)'}
    return None


def cles_lues(cx: sqlite3.Connection, calcul: dict, nom: str) -> set[str]:
    """Les propriétés (clés) que la formule lit sur l'entrée ``nom`` : « lieu » = les liens de rôle lieu."""
    from omnipotent import modeles
    try:
        props = proprietes_de(lire(calcul["formule"]), nom)
    except ErreurFormule:
        return set()
    res = set()
    for p in props:
        if p == "lieu":
            res |= {r[0] for r in cx.execute("SELECT code FROM type_relation WHERE role_temps = 'lieu'")}
        elif p in ("date", "début", "fin"):
            res.add(modeles.CHAMP + ("fin" if p == "fin" else "début"))
        elif p not in PROPRIETES:
            try:
                res.add(modeles.texte_cle(modeles._types_relation(cx), _cle(cx, p)) or p)
            except ErreurFormule:
                pass
    return res


def apercu(cx: sqlite3.Connection, type_code: str, calcul: dict, n: int = 3) -> dict:
    """Ce que la ligne calculée donnerait sur de vraies fiches du modèle (les plus liées d'abord) : ``n`` fiches
    où elle a une valeur, et un exemple où elle est cachée ou « à remplir ». ``erreur`` : la formule à revoir."""
    from omnipotent import modeles
    from omnipotent.edition import fiche
    try:
        calcul = verifier(cx, calcul)
    except (ErreurFormule, modeles.ErreurModele) as err:
        return {"erreur": str(err), "fiches": []}
    tid = modeles._type_id(cx, type_code)
    famille = modeles._descendance(modeles._types(cx), tid)
    ids = [r[0] for r in cx.execute(
        f"SELECT o.id FROM objet o WHERE o.type_id IN ({','.join('?' * len(famille))}) AND o.supprime_le IS NULL "
        "ORDER BY (SELECT count(*) FROM relation r WHERE r.source_id = o.id) DESC, o.id LIMIT 60", famille)]
    obligatoires = modeles.obligatoires_parmi(cx, tid, [x["cle"] for x in calcul["entrees"]])
    avec, sans = [], []
    for vus, o in enumerate(ids):
        f = fiche(cx, o)
        try:
            v = calculer(cx, o, f, calcul, obligatoires)
        except ErreurFormule as err:
            return {"erreur": str(err), "fiches": []}
        ligne = {"id": o, "nom": f["noms"][0]["texte"] if f["noms"] else o, "valeurs": v}
        if v and not (len(v) == 1 and v[0][0].get("a_remplir")):
            avec.append(ligne)
        elif not sans:
            sans.append(ligne)
        if len(avec) >= n and (sans or vus >= 20):  # un exemple caché, s'il y en a un parmi les premières
            break
    return {"erreur": None, "fiches": avec[:n] + sans}


def cache_fiche(calcul: dict) -> dict:
    """Ce qu'une ligne calculée sur la fiche elle-même montre déjà, pour ne pas le répéter dans la page : ses
    dates (« fiche.dates ») ou ses univers (« fiche.univers »)."""
    try:
        props = proprietes_de(lire(calcul.get("formule") or ""), FICHE)
    except ErreurFormule:
        return {}
    if "dates" in props:
        return {"sorte": "periode"}
    if "univers" in props:
        return {"sorte": "univers"}
    if {"début", "fin"} <= props and "durée(" in (calcul.get("formule") or ""):
        return {"sorte": "duree"}
    return {}


def definition(cx: sqlite3.Connection, code: str) -> tuple[str, dict]:
    """(nom général, réglage) de la valeur calculée ``code``."""
    import json
    r = cx.execute("SELECT libelle, calcul FROM valeur_def WHERE code = ? COLLATE NOCASE AND nature = 'calcul'",
                   (code,)).fetchone()
    if not r:
        raise ErreurFormule(f"valeur calculée inconnue : « {code} »")
    return r[0], json.loads(r[1] or '{"entrees": [], "formule": "\\"\\""}')
