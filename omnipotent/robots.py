"""Règles qu'un site donne aux robots (``/robots.txt``, RFC 9309) : pages à ne pas lire, pause entre deux pages.

Sert aux chargements en série (``charger_sources``). Le module de Python (``urllib.robotparser``) ignore les ``*`` et
``$`` des chemins, courants aujourd'hui (« Disallow: /*pg_ »), d'où cette lecture."""

import re
from urllib.parse import unquote, urlsplit

NOM = "omnipotent"  # le nom sous lequel un site peut nous donner des règles à part


class Regles:
    """Les règles qui nous concernent : celles à notre nom, sinon celles de tous les robots (« * »)."""

    def __init__(self, texte: str = ""):
        groupes: dict[str, dict] = {}
        noms: list[str] = []
        entete = False  # les lignes User-agent qui se suivent partagent le même groupe
        for ligne in texte.lstrip("\ufeff").splitlines():
            cle, sep, valeur = ligne.split("#", 1)[0].partition(":")
            cle, valeur = cle.strip().lower(), valeur.strip()
            if not sep:
                continue
            if cle == "user-agent":
                noms = [*noms, valeur.lower()] if entete else [valeur.lower()]
                entete = True
                groupes.setdefault(valeur.lower(), {"chemins": [], "pause": 0.0})
                continue
            if cle in ("allow", "disallow"):
                entete = False
                if valeur:
                    for n in noms:
                        groupes[n]["chemins"].append((valeur, cle == "allow"))
            elif cle == "crawl-delay":
                entete = False
                if re.fullmatch(r"\d+(\.\d+)?", valeur):
                    for n in noms:
                        groupes[n]["pause"] = float(valeur)
        g = groupes.get(NOM) or groupes.get("*") or {"chemins": [], "pause": 0.0}
        self.chemins, self.pause = g["chemins"], g["pause"]

    def permet(self, url: str) -> bool:
        """La règle la plus longue l'emporte ; à longueur égale, l'autorisation."""
        p = urlsplit(url)
        chemin = unquote(p.path or "/") + (f"?{unquote(p.query)}" if p.query else "")
        trouvees = [(len(r), permis) for r, permis in self.chemins if _correspond(unquote(r), chemin)]
        return max(trouvees)[1] if trouvees else True


def _correspond(regle: str, chemin: str) -> bool:
    fin = regle.endswith("$")
    motif = ".*".join(re.escape(m) for m in regle.removesuffix("$").split("*"))
    return re.match(motif + ("$" if fin else ""), chemin) is not None
