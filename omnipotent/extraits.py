"""Retrouver dans le texte d'une source la phrase exacte qui contient un bout de phrase donné.

Sert aux lots de fiches (``lot.py``) : on n'écrit que quelques mots de la phrase citée, la citation reçoit la phrase
entière, telle qu'elle est dans le texte lu. Les écarts sans importance ne comptent pas (apostrophes ’ et ', espaces
insécables, retours à la ligne, majuscules, appels de note « [12] »)."""

import re

LONGUEUR_MAX = 600  # caractères : une phrase plus longue est coupée autour du bout donné, « … » à la coupe
AUTOUR = 220  # caractères gardés de chaque côté du bout, dans ce cas
APERCU = 90  # caractères montrés de chaque phrase, quand le bout donné est dans plusieurs

_APPEL = re.compile(r"\[(?:\d{1,3}|note \d+)\]", re.IGNORECASE)
_INVISIBLES = re.compile("[\u200b\u200c\u200d\ufeff\u00ad]")
_FIN = re.compile(r"[.!?…][\"»”’')]*\s+(?=[«\"“(]?\s?[A-ZÀ-ÖØ-Þ])")
_INITIALE = re.compile(r"(?:^|[\s(])[A-ZÀ-ÖØ-Þ]\.\s+$")  # « J. Nehru » : pas une fin de phrase
_ABREGE = re.compile(r"(?:^|[\s(])[A-ZÀ-ÖØ-Þ]\w{0,3}\.\s+$")  # « Pub. L. 88 » : non plus, devant une initiale
_DEVANT_INITIALE = re.compile(r"[A-ZÀ-ÖØ-Þ]\.\s")
_PAGE = re.compile(r"## Page (\d+)")  # titre posé par « charger-sources » devant chaque page d'un PDF
_ENTRE = re.compile(r"\s+(?:…|\.\.\.)\s+")
_PAREILS = str.maketrans({"’": "'", "‘": "'", "ʼ": "'", "“": '"', "”": '"', "–": "-", "‑": "-"})


class ErreurExtrait(ValueError):
    """Bout de phrase absent du texte, ou présent dans plusieurs phrases."""


def _net(texte: str) -> str:
    return _INVISIBLES.sub("", _APPEL.sub("", texte))


def _cle(texte: str) -> str:
    """Pour comparer, à la même longueur que ``texte`` (les positions se correspondent)."""
    return "".join(b if len(b := c.lower()) == 1 else c for c in texte.translate(_PAREILS))


class Texte:
    """Le texte d'une source, découpé en phrases."""

    def __init__(self, texte: str):
        self.phrases: list[str] = []
        titres: list[tuple[int, str]] = []  # rang de la phrase qui commence une page, numéro de cette page
        for paragraphe in re.split(r"\s*\n\s*", _net(texte)):
            p, debut = " ".join(paragraphe.split()), 0
            if m := _PAGE.fullmatch(p):
                titres.append((len(self.phrases), m[1]))
            for m in _FIN.finditer(p):
                avant = p[debut:m.end()]
                if not (_INITIALE.search(avant) or _ABREGE.search(avant) and _DEVANT_INITIALE.match(p, m.end())):
                    self.phrases.append(p[debut:m.end()].strip())
                    debut = m.end()
            if p[debut:].strip():
                self.phrases.append(p[debut:].strip())
        self._tout = " ".join(self.phrases)
        self._cle = _cle(self._tout)
        places, position = [], 0
        for p in self.phrases:
            places.append(position)
            position += len(p) + 1
        self._pages = [(places[rang], n) for rang, n in titres]

    def extrait(self, bout: str) -> str:
        """La phrase (ou les phrases qui se suivent) contenant ``bout`` ; « début … fin » : le morceau de texte qui va
        de l'un à l'autre, sans le reste de la phrase."""
        if len(bornes := [x.strip() for x in _ENTRE.split(bout.strip())]) == 2 and all(bornes):
            return self._morceau(bout, *(_cle(" ".join(_net(x).split())) for x in bornes))
        cherche = _cle(" ".join(_net(bout).split()))
        if not cherche:
            raise ErreurExtrait("bout de phrase vide")
        trouves, i = {}, self._cle.find(cherche)
        while i >= 0:
            a, b = self._bornes(i, i + len(cherche))
            trouves.setdefault(self._tout[a:b], (a, b, i))
            i = self._cle.find(cherche, i + 1)
        if not trouves:
            raise ErreurExtrait(f"introuvable dans le texte de la source : « {bout} »")
        if len(trouves) > 1:
            debuts = " | ".join(p if len(p) <= APERCU else p[:APERCU].rsplit(" ", 1)[0] + "…"
                                for p in list(trouves)[:3])
            raise ErreurExtrait(f"« {bout} » est dans {len(trouves)} phrases du texte de la source, en donner plus "
                                f"(ou « début … fin » : ces mots seuls) : {debuts}")
        a, b, i = next(iter(trouves.values()))
        if b - a <= LONGUEUR_MAX:
            return self._tout[a:b]
        g, d = max(a, i - AUTOUR), min(b, i + len(cherche) + AUTOUR)
        if g > a:  # jamais au milieu d'un mot
            g = min(self._tout.find(" ", g, i) + 1 or i, i)
        if d < b:
            espace = self._tout.rfind(" ", i + len(cherche), d)
            d = espace if espace > 0 else i + len(cherche)
        return ("…" if g > a else "") + self._tout[g:d].strip() + ("…" if d < b else "")

    def page(self, extrait: str) -> str | None:
        """Le numéro de la page du PDF où commence cet extrait ; rien si le texte n'a pas de pages, ou si le même
        extrait est sur plusieurs."""
        cherche, trouvees = _cle(extrait.strip("…")), set()
        i = self._cle.find(cherche) if self._pages else -1
        while i >= 0:
            trouvees.add(next((n for place, n in reversed(self._pages) if place <= i), None))
            i = self._cle.find(cherche, i + 1)
        return trouvees.pop() if len(trouvees) == 1 else None

    def _morceau(self, bout: str, debut: str, fin: str) -> str:
        trouves, i = {}, self._cle.find(debut)  # le même passage écrit deux fois n'en fait qu'un
        while i >= 0:
            j = self._cle.find(fin, i + len(debut))
            if 0 <= j and j + len(fin) - i <= LONGUEUR_MAX:
                trouves.setdefault(self._cle[i:j + len(fin)], self._tout[i:j + len(fin)])
            i = self._cle.find(debut, i + 1)
        if len(trouves) != 1:
            raise ErreurExtrait(f"{'plusieurs passages' if trouves else 'aucun passage'} de la source de ce début à cette "
                                f"fin ({LONGUEUR_MAX} caractères au plus) : « {bout} »")
        return next(iter(trouves.values()))

    def _bornes(self, debut: int, fin: int) -> tuple[int, int]:
        a = position = 0
        for p in self.phrases:
            suivante = position + len(p) + 1
            if position <= debut < suivante:
                a = position
            if fin <= position + len(p):
                return a, position + len(p)
            position = suivante
        return a, len(self._tout)
