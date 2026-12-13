"""Calendriers : des façons de saisir et d'afficher une date, sans toucher à son stockage (des secondes).

Un calendrier se déclare (rien de propre à un calendrier n'est écrit dans le code) :

    {"origine": "1970-01-14",          # jour (grégorien) où commence l'année « premiere_annee »
     "premiere_annee": 1970,
     "annee": {"jours": 365,             # longueur d'une année ordinaire, en jours ; absente : pas encore définie
               "bissextile": [[4, 1]],   # [diviseur, jours ajoutés] : +1 jour les années divisibles par 4…
               "mois_bissextile": 2},    # mois (à partir de 1) qui reçoit les jours ajoutés
     "mois": [["janvier", 31], ["février", 28], …],   # facultatif
     "libelle_annee": "",               # écrit devant le numéro d'année (« An » : « An 12 »)
     "jour": 86400}                     # secondes dans un jour de ce calendrier (horloge)

Le grégorien est [[4, 1], [100, -1], [400, 1]], le julien [[4, 1]]. Un calendrier dont l'année n'est pas encore
définie (le calendrier impérial des Terres de l'Aube) compte en années terrestres moyennes depuis son origine,
et le dit (``incomplet``). Les unités au-delà de l'année (cycles, âges…) et les années réglées par une formule
plus libre viendront en ajoutant des clés, sans changer le stockage.

Les numéros d'année sont astronomiques (l'an 0 existe) : les univers inventés ont leurs propres calendriers.
"""

from dataclasses import dataclass, field
from fractions import Fraction

from omnipotent.temps import SECONDES_PAR_JOUR, Precision, jours_depuis_1970

ANNEE_TERRESTRE = Fraction(3652425, 10000)  # jours d'une année grégorienne moyenne
MILIEU_ANNEE, MILIEU_MOIS = 182, 14  # jours ajoutés pour convertir une date connue à l'année / au mois près

MOIS_GREGORIENS = [["janvier", 31], ["février", 28], ["mars", 31], ["avril", 30], ["mai", 31], ["juin", 30],
                   ["juillet", 31], ["août", 31], ["septembre", 30], ["octobre", 31], ["novembre", 30],
                   ["décembre", 31]]
# Définition du grégorien, calendrier par défaut quand une ligne n'en déclare aucun.
GREGORIEN = {"origine": "1970-01-01", "premiere_annee": 1970,
             "annee": {"jours": 365, "bissextile": [[4, 1], [100, -1], [400, 1]], "mois_bissextile": 2},
             "mois": MOIS_GREGORIENS}


class ErreurCalendrier(ValueError):
    pass


def _plafond(a: int, b: int) -> int:
    return -((-a) // b)


@dataclass
class Calendrier:
    nom: str
    origine: int  # jour (depuis le 1/1/1970 grégorien) où commence l'année premiere_annee
    premiere_annee: int = 1
    jours_annee: int | None = 365
    bissextile: list[tuple[int, int]] = field(default_factory=list)
    mois_bissextile: int | None = None
    mois: list[tuple[str, int]] = field(default_factory=list)
    libelle_annee: str = ""
    jour: int = SECONDES_PAR_JOUR

    @classmethod
    def depuis_definition(cls, nom: str, d: dict) -> "Calendrier":
        try:
            a, m, j = _date_iso(str(d.get("origine", "1970-01-01")))
            annee = d.get("annee") or {}
            cal = cls(nom=nom, origine=jours_depuis_1970(a, m, j), premiere_annee=int(d.get("premiere_annee", 1)),
                      jours_annee=int(annee["jours"]) if annee.get("jours") else None,
                      bissextile=[(int(x), int(y)) for x, y in annee.get("bissextile", [])],
                      mois_bissextile=int(annee["mois_bissextile"]) if annee.get("mois_bissextile") else None,
                      mois=[(str(n), int(k)) for n, k in d.get("mois", [])],
                      libelle_annee=str(d.get("libelle_annee", "")), jour=int(d.get("jour", SECONDES_PAR_JOUR)))
        except (KeyError, TypeError, ValueError) as e:
            raise ErreurCalendrier(f"définition du calendrier « {nom} » illisible : {e}") from None
        if any(x <= 0 for x, _ in cal.bissextile) or cal.jour <= 0 or (cal.jours_annee is not None and cal.jours_annee <= 0):
            raise ErreurCalendrier(f"calendrier « {nom} » : durées et diviseurs doivent être positifs")
        if cal.mois and cal.jours_annee is not None and sum(k for _, k in cal.mois) != cal.jours_annee:
            raise ErreurCalendrier(f"calendrier « {nom} » : les mois font {sum(k for _, k in cal.mois)} jours, "
                                   f"l'année {cal.jours_annee}")
        if cal.mois_bissextile is not None and not 1 <= cal.mois_bissextile <= len(cal.mois):
            raise ErreurCalendrier(f"calendrier « {nom} » : mois_bissextile hors des mois déclarés")
        return cal

    @property
    def incomplet(self) -> bool:
        """L'année n'est pas encore définie : compte en années terrestres moyennes."""
        return self.jours_annee is None

    # années ------------------------------------------------------------------------------------------
    def _avant(self, annee: int) -> int:
        """Jours entre le début de l'année 0 et le début de ``annee`` (numérotation du calendrier)."""
        return annee * self.jours_annee + sum(k * _plafond(annee, d) for d, k in self.bissextile)

    def _duree(self, annee: int) -> int:
        return self._avant(annee + 1) - self._avant(annee)

    def _annee_moyenne(self) -> Fraction:
        return self.jours_annee + sum(Fraction(k, d) for d, k in self.bissextile)

    # conversion --------------------------------------------------------------------------------------
    def depuis_secondes(self, secondes: int) -> tuple[int, int | None, int | None]:
        """(année, mois, jour) de cet instant ; mois et jour à None s'il n'y en a pas (ou année non définie)."""
        if self.incomplet:  # années terrestres moyennes depuis l'origine
            jours = Fraction(secondes - self.origine * SECONDES_PAR_JOUR, SECONDES_PAR_JOUR)
            return self.premiere_annee + int(jours // ANNEE_TERRESTRE), None, None
        n = (secondes - self.origine * SECONDES_PAR_JOUR) // self.jour + self._avant(self.premiere_annee)
        annee = int(n // self._annee_moyenne())
        while self._avant(annee) > n:
            annee -= 1
        while self._avant(annee + 1) <= n:
            annee += 1
        reste = n - self._avant(annee)
        if not self.mois:
            return annee, None, reste + 1
        extra = self._duree(annee) - self.jours_annee
        for i, (_, longueur) in enumerate(self.mois, start=1):
            longueur += extra if i == self.mois_bissextile else 0
            if reste < longueur:
                return annee, i, reste + 1
            reste -= longueur
        return annee, len(self.mois), reste + 1  # jours ajoutés sans mois désigné : à la fin du dernier mois

    def en_secondes(self, annee: int, mois: int | None = None, jour: int | None = None) -> int:
        """Instant du début du jour donné (1er mois, 1er jour par défaut)."""
        if self.incomplet:
            if mois or jour:
                raise ErreurCalendrier(f"calendrier « {self.nom} » : mois et jours pas encore définis")
            jours = (annee - self.premiere_annee) * ANNEE_TERRESTRE
            return self.origine * SECONDES_PAR_JOUR + int(jours * SECONDES_PAR_JOUR)
        n = self._avant(annee) - self._avant(self.premiere_annee)
        if mois:
            if not self.mois or not 1 <= mois <= len(self.mois):
                raise ErreurCalendrier(f"calendrier « {self.nom} » : pas de mois {mois}")
            extra = self._duree(annee) - self.jours_annee
            longueurs = [k + (extra if i == self.mois_bissextile else 0) for i, (_, k) in enumerate(self.mois, 1)]
            n += sum(longueurs[:mois - 1])
            limite = longueurs[mois - 1]
        else:
            limite = self._duree(annee)
        if jour:
            if not 1 <= jour <= limite:
                raise ErreurCalendrier(f"date impossible dans le calendrier « {self.nom} » : jour {jour}")
            n += jour - 1
        return self.origine * SECONDES_PAR_JOUR + n * self.jour

    # affichage et saisie -----------------------------------------------------------------------------
    def afficher(self, secondes: int, precision: str | None) -> str:
        """Texte lisible, selon la précision de la date (« 25 octobre 1917 », « An 12 »…). Une date connue à
        l'année (ou au mois) près se convertit depuis le milieu de la période : « 1917 » reste 1917 en julien.
        (Même règle dans interface/src/calendriers.js.)"""
        if precision == Precision.ANNEE.value:
            secondes += MILIEU_ANNEE * SECONDES_PAR_JOUR
        elif precision == Precision.MOIS.value:
            secondes += MILIEU_MOIS * SECONDES_PAR_JOUR
        annee, mois, jour = self.depuis_secondes(secondes)
        texte_annee = (self.libelle_annee + " " if self.libelle_annee else "") + _nombre(annee)
        fin = " (années terrestres)" if self.incomplet else ""
        if precision in (Precision.JOUR.value, Precision.SECONDE.value) and jour is not None:
            if mois is None:
                return f"jour {jour} de {texte_annee}"
            return f"{'1er' if jour == 1 else jour} {self.mois[mois - 1][0]} {texte_annee}"
        if precision == Precision.MOIS.value and mois is not None:
            return f"{self.mois[mois - 1][0]} {texte_annee}"
        return texte_annee + fin

    def analyser(self, texte: str) -> tuple[int, str]:
        """Date saisie dans ce calendrier (AAAA, AAAA-MM ou AAAA-MM-JJ) → (secondes, précision)."""
        try:
            annee, mois, jour = _date_iso(texte, partielle=True)
        except ValueError:
            raise ErreurCalendrier(f"date illisible : « {texte} » (attendu AAAA, AAAA-MM ou AAAA-MM-JJ)") from None
        precision = Precision.JOUR if jour else Precision.MOIS if mois else Precision.ANNEE
        return self.en_secondes(annee, mois, jour), precision.value


def _date_iso(texte: str, partielle: bool = False) -> tuple[int, int | None, int | None]:
    import re

    m = re.fullmatch(r"\s*(-?\d+)(?:-(\d{1,2})(?:-(\d{1,2}))?)?\s*", texte)
    if not m or (not partielle and not m[3]):
        raise ValueError(f"date attendue AAAA-MM-JJ, reçu « {texte} »")
    return int(m[1]), int(m[2]) if m[2] else None, int(m[3]) if m[3] else None


def _nombre(n: int) -> str:
    """2857106001 → « 2 857 106 001 » (espaces fines insécables à partir de 10 000)."""
    signe, a = ("-" if n < 0 else ""), abs(n)
    if a < 10_000:
        return f"{signe}{a}"
    return signe + f"{a:,}".replace(",", " ")


# -- dans la base ---------------------------------------------------------------------------------------
# Un calendrier est une fiche (type « Calendrier », créé au premier besoin) dont le champ « definition » porte
# la définition JSON ci-dessus. La fiche d'un univers (ligne temporelle) le relie à ses calendriers par des liens
# « Calendriers » : le premier est celui par défaut. Une ligne sans calendrier prend ceux de sa ligne parente ;
# sans rien, le grégorien. Tout est synchronisé et historisé comme les autres fiches.

TYPE = "type:Calendrier"
CHAMP = "champ:Calendrier:definition"
LIEN = "calendrier"  # code du type de lien univers → calendrier


def assurer_catalogue(e) -> None:
    """Type « Calendrier », son champ et le type de lien, créés au premier besoin (des données, pas du code).
    ``e`` : une Edition, dans une transaction ouverte."""
    cx = e.cx
    if not cx.execute("SELECT 1 FROM type WHERE objet_id = ?", (TYPE,)).fetchone():
        cx.execute("INSERT OR IGNORE INTO objet (id, type_id) VALUES (?, 'type:Type')", (TYPE,))
        cx.execute("INSERT INTO type (objet_id, code) VALUES (?, 'Calendrier')", (TYPE,))
        e._historiser(TYPE, "création", None, {"type": "Type", "code": "Calendrier"})
    cx.execute("INSERT OR IGNORE INTO champ (id, type_id, code, libelle, nature) VALUES (?, ?, 'definition', "
               "'définition', 'texte')", (CHAMP, TYPE))
    cx.execute("INSERT OR IGNORE INTO type_relation (id, code, libelle, libelle_inverse) VALUES "
               "('tr:calendrier', ?, 'Calendriers', 'Utilisé par')", (LIEN,))


def _charger(cx, o: str) -> Calendrier:
    import json

    nom = cx.execute("SELECT texte FROM nom WHERE objet_id=? ORDER BY sorte != 'principal', id", (o,)).fetchone()
    d = cx.execute("SELECT texte FROM valeur WHERE objet_id=? AND champ_id=?", (o, CHAMP)).fetchone()
    try:
        definition = json.loads(d[0]) if d else {}
    except ValueError:
        raise ErreurCalendrier(f"définition du calendrier « {nom[0] if nom else o} » : JSON illisible") from None
    return Calendrier.depuis_definition(nom[0] if nom else o, definition)


def gregorien() -> Calendrier:
    return Calendrier.depuis_definition("Grégorien", GREGORIEN)


def lister(cx) -> list[dict]:
    """Tous les calendriers : [{id, nom, univers: [noms des univers qui l'utilisent], definition}]."""
    import json

    if not cx.execute("SELECT 1 FROM type WHERE objet_id = ?", (TYPE,)).fetchone():
        return []
    res = []
    for (o,) in cx.execute("SELECT id FROM objet WHERE type_id = ? AND supprime_le IS NULL ORDER BY id", (TYPE,)):
        univers = [r[0] for r in cx.execute(
            "SELECT t.libelle FROM relation r JOIN type_relation tr ON tr.id = r.type_relation_id "
            "JOIN terme t ON t.objet_id = r.source_id WHERE tr.code = ? AND r.cible_id = ? ORDER BY t.libelle",
            (LIEN, o))]
        d = cx.execute("SELECT texte FROM valeur WHERE objet_id=? AND champ_id=?", (o, CHAMP)).fetchone()
        try:
            definition = json.loads(d[0]) if d else {}
        except ValueError:
            definition = {}
        res.append({"id": o, "nom": _charger(cx, o).nom, "univers": univers, "definition": definition})
    return sorted(res, key=lambda x: x["nom"].casefold())


def trouver(cx, nom: str) -> tuple[str, Calendrier]:
    """(identifiant, calendrier) d'après son nom (casse ignorée)."""
    for (o,) in cx.execute("SELECT o.id FROM objet o JOIN nom n ON n.objet_id = o.id WHERE o.type_id = ? "
                           "AND o.supprime_le IS NULL AND n.texte = ? COLLATE NOCASE", (TYPE, nom.strip())):
        return o, _charger(cx, o)
    if nom.strip().casefold() in ("grégorien", "gregorien"):
        return "", gregorien()
    raise ErreurCalendrier(f"calendrier inconnu : « {nom} » (liste : « calendriers »)")


def de_l_univers(cx, terme: str, profondeur: int = 0) -> list[Calendrier]:
    """Calendriers d'un univers (terme de l'axe univers), le premier par défaut ; sinon ceux de sa ligne parente,
    ou de l'univers au-dessus ; à défaut, le grégorien."""
    from omnipotent import lignes

    if profondeur > lignes.PROFONDEUR_MAX:
        return [gregorien()]
    r = cx.execute("SELECT objet_id, parent_id FROM terme WHERE id=?", (terme,)).fetchone()
    if r and r[0]:
        ids = [x[0] for x in cx.execute(
            "SELECT r.cible_id FROM relation r JOIN type_relation tr ON tr.id = r.type_relation_id JOIN objet c "
            "ON c.id = r.cible_id WHERE tr.code = ? AND r.source_id = ? AND c.supprime_le IS NULL "
            "ORDER BY r.ordre, r.id", (LIEN, r[0]))]
        if ids:
            return [_charger(cx, o) for o in ids]
    ligne = lignes.lignes(cx).get(terme)
    suivant = ligne["parente"] if ligne and ligne["parente"] else (None if ligne else (r[1] if r else None))
    return de_l_univers(cx, suivant, profondeur + 1) if suivant else [gregorien()]


def de_la_fiche(cx, o: str) -> list[Calendrier]:
    """Calendriers dans lesquels montrer les dates d'une fiche : ceux de ses univers les plus précis
    (sans doublon, celui par défaut de chaque univers en premier)."""
    from omnipotent.organisation import AXE_UNIVERS

    termes = [r[0] for r in cx.execute(
        "SELECT t.id FROM classement c JOIN terme t ON t.id = c.terme_id JOIN axe a ON a.id = t.axe_id "
        "WHERE c.objet_id = ? AND a.code = ? AND NOT EXISTS (SELECT 1 FROM classement c2 JOIN terme t2 "
        "ON t2.id = c2.terme_id WHERE c2.objet_id = c.objet_id AND t2.parent_id = t.id) ORDER BY t.libelle",
        (o, AXE_UNIVERS))]
    res: list[Calendrier] = []
    for t in termes or [None]:
        for cal in de_l_univers(cx, t) if t else [gregorien()]:
            if all(cal.nom != x.nom for x in res):
                res.append(cal)
    return res


def lire_date(cx, texte: str) -> tuple[int, str]:
    """Date saisie, éventuellement préfixée d'un calendrier : « Julien:1917-10-25 », « Impérial:12 ».
    Sans préfixe : grégorien. Renvoie (secondes, précision)."""
    if ":" in texte:
        nom, reste = texte.split(":", 1)
        return trouver(cx, nom)[1].analyser(reste)
    return gregorien().analyser(texte)


def _instant(cx, o: str, role: str, propre: bool = False) -> tuple[int, str] | None:
    """(secondes, précision) du début ou de la fin d'une fiche : son champ, sinon son événement de début/fin
    (pas si ``propre`` : un événement daté lui-même ne prend pas la date de la période qu'il clôt)."""
    from omnipotent.temps import Instant

    code = "début" if role == "debut" else "fin"
    r = cx.execute("SELECT v.date_giga, v.date_reste, v.date_precision FROM valeur v JOIN champ ch ON ch.id = v.champ_id "
                   "WHERE v.objet_id = ? AND ch.code = ? AND v.date_giga IS NOT NULL ORDER BY v.id LIMIT 1",
                   (o, code)).fetchone()
    if not r and not propre:
        r = cx.execute(
            "SELECT v.date_giga, v.date_reste, v.date_precision FROM relation rel JOIN type_relation t "
            "ON t.id = rel.type_relation_id JOIN valeur v ON v.objet_id = rel.cible_id JOIN champ ch ON ch.id = v.champ_id "
            "WHERE rel.source_id = ? AND t.role_temps = ? AND ch.code = 'début' AND v.date_giga IS NOT NULL "
            "ORDER BY rel.id, v.id LIMIT 1", (o, role)).fetchone()
    return (Instant.depuis_paire(r[0], r[1]).secondes, r[2]) if r else None


def dates_de_la_fiche(cx, o: str) -> dict:
    """Début et fin de la fiche dans chacun de ses calendriers :
    {"calendriers": [noms], "debut": [{"calendrier", "texte"}…], "fin": […]} (listes vides sans date)."""
    cals = de_la_fiche(cx, o)
    res: dict = {"calendriers": [c.nom for c in cals], "debut": [], "fin": []}
    propre = cx.execute("SELECT 1 FROM valeur v JOIN champ ch ON ch.id = v.champ_id WHERE v.objet_id = ? "
                        "AND ch.code IN ('début', 'fin') AND v.date_giga IS NOT NULL", (o,)).fetchone() is not None
    for role in ("debut", "fin"):
        d = _instant(cx, o, role, propre)
        if d:
            res[role] = [{"calendrier": c.nom, "texte": c.afficher(d[0], d[1]), "incomplet": c.incomplet}
                         for c in cals]
    return res
