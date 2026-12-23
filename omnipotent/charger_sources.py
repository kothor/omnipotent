"""Charger les textes de plusieurs sources en une fois (``charger-sources``, Kothor 23/12), pour préparer un lot.

Chaque adresse donne, dans un dossier de travail, un texte ``<clé>.md`` (la même copie que celle du panneau
« Citer » : ``textes_sources``) et une entrée de ``sources.json`` :

    {"kronstadt": {"adresse": "https://…", "texte": "kronstadt.md", "localisation": "version 123 de la page",
                   "nom": "titre de la page", "auteurs": ["…"], "parution": "1938-04"}}

Un lot (``lot.py``) reprend ce fichier tel quel : ``"sources": "sources.json"``. On peut le corriger à la main avant :
recharger une adresse déjà là rafraîchit son texte et garde ce qui est écrit. Rien n'est écrit dans la base ici.
Une adresse en échec n'arrête pas les autres.

Les règles du site pour les robots sont suivies (``robots``) : une page qu'il leur ferme n'est pas lue, et deux pages
d'un même site sont espacées de la pause qu'il demande (``PAUSE`` s'il n'en dit rien)."""

import json
import re
import time
from functools import partial
from pathlib import Path
from urllib.parse import unquote, urlsplit

from omnipotent import references, robots, textes_sources
from omnipotent.edition.commun import ErreurEdition, _sans_accents

FICHIER = "sources.json"
TAILLE_MAX = 60 * 1024 * 1024  # un livre entier en PDF
ESSAIS, ATTENTE, ATTENTE_MAX = 4, 5, 60  # site qui demande de ralentir : secondes, doublées à chaque essai
PAUSE = 1  # secondes entre deux pages d'un même site
COURT = 1000  # caractères : en dessous, sans doute pas l'article (page d'attente, vérification anti-robot…)
LONGUEUR_CLE = 30


def _cle(url: str, prises: set[str]) -> str:
    morceaux = [m for m in unquote(urlsplit(url).path).split("/") if m] or [urlsplit(url).hostname or "source"]
    base = re.sub(r"\.\w{2,4}$", "", morceaux[-1])
    if re.fullmatch(r"\W*|index|\d+", base) and len(morceaux) > 1:
        base = f"{morceaux[-2]} {base}"
    base = re.sub(r"[^a-z0-9]+", "-", _sans_accents(base)).strip("-")[:LONGUEUR_CLE].strip("-") or "source"
    cle, n = base, 2
    while cle in prises:
        cle, n = f"{base}-{n}", n + 1
    return cle


def _patiemment(charger, url: str, dormir):
    """Recharge quand le site demande de ralentir (« 429 »), en attendant ce qu'il demande."""
    for essai in range(ESSAIS):
        try:
            return charger(url)
        except textes_sources.ErreurCopie as x:
            if not x.ralentir or essai == ESSAIS - 1:
                raise
            dormir(min(x.attendre or ATTENTE * 2 ** essai, ATTENTE_MAX))
    raise AssertionError


class _Sites:
    """Les règles de chaque site, lues une fois, et la pause entre deux de ses pages."""

    def __init__(self, telecharger, dormir):
        self.telecharger, self.dormir, self.regles, self.lus = telecharger, dormir, {}, set()

    def attendre_son_tour(self, url: str):
        p = urlsplit(url)
        if p.scheme not in ("http", "https"):
            return  # refusée ensuite, avec son explication
        site = f"{p.scheme}://{p.netloc}"
        if site not in self.regles:
            self.regles[site] = self._lire(site)
        regles = self.regles[site]
        if regles is None:
            raise textes_sources.ErreurCopie("règles du site pour les robots illisibles (robots.txt) : page non lue")
        # Wikipédia : l'adresse de l'article compte ; son API est la voie que Wikimédia prévoit pour les programmes
        if not regles.permet(url):
            raise textes_sources.ErreurCopie("le site ferme cette page aux robots (robots.txt) : page non lue")
        if site in self.lus:
            self.dormir(max(regles.pause, PAUSE))
        self.lus.add(site)

    def _lire(self, site: str) -> robots.Regles | None:
        try:
            contenu, _ = _patiemment(self.telecharger, f"{site}/robots.txt", self.dormir)
        except textes_sources.ErreurCopie as x:
            # pas de règles (404…) : tout est ouvert ; site en panne ou qui demande d'attendre : on ne sait pas
            return robots.Regles() if x.code and 400 <= x.code < 500 and x.code != 429 else None
        return robots.Regles(contenu.decode("utf-8", errors="replace"))


def lire_sources(chemin: Path) -> dict:
    try:
        d = json.loads(chemin.read_text(encoding="utf-8"))
    except OSError:
        raise ErreurEdition(f"fichier de sources introuvable : {chemin}") from None
    except ValueError as x:
        raise ErreurEdition(f"{chemin.name} n'est pas du JSON lisible : {x}") from None
    if not isinstance(d, dict):
        raise ErreurEdition(f"{chemin.name} : un objet JSON {{clé: source}} est attendu")
    return d


def charger_liste(adresses: list[str], dossier: str | Path, telecharger=None, dormir=time.sleep) -> list[dict]:
    """Une ligne par adresse : {adresse, cle, nom, caracteres, court, auteurs, parution} ou {adresse, erreur}."""
    dossier = Path(dossier)
    index = dossier / FICHIER
    sources = lire_sources(index) if index.exists() else {}
    connues = {references.cle_url(s["adresse"] if isinstance(s, dict) else s): c for c, s in sources.items()}
    telecharger = telecharger or partial(textes_sources._telecharger, taille_max=TAILLE_MAX)
    charger = partial(textes_sources.charger, telecharger=telecharger)
    sites = _Sites(telecharger, dormir)
    lignes = []
    for url in dict.fromkeys(a.strip() for a in adresses if a.strip()):
        try:
            sites.attendre_son_tour(url)
            c = _patiemment(charger, url, dormir)
        except textes_sources.ErreurCopie as x:
            lignes.append({"adresse": url, "erreur": str(x)})
            continue
        cle = connues.get(references.cle_url(url)) or _cle(url, set(sources))
        connues[references.cle_url(url)] = cle
        avant = sources.get(cle)
        trouve = {"nom": c["titre"], "auteurs": c.get("auteurs"), "parution": c.get("parution")}
        s = {k: v for k, v in trouve.items() if v} | (avant if isinstance(avant, dict) else {}) \
            | {"adresse": url, "texte": f"{cle}.md"}
        if c["version"]:
            s["localisation"] = f"version {c['version']} de la page"
        dossier.mkdir(parents=True, exist_ok=True)
        (dossier / s["texte"]).write_bytes(textes_sources.ecrire(c["texte"], url, c["chargee_le"], c["version"],
                                                                c["titre"]))
        sources[cle] = s
        index.write_text(json.dumps(sources, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        n = len(c["texte"])
        lignes.append({"adresse": url, "cle": cle, "caracteres": n, "court": n < COURT,
                       **{k: s.get(k) for k in ("nom", "auteurs", "parution")}})
    return lignes


def resume(lignes: list[dict], dossier: str | Path) -> str:
    res = []
    for r in lignes:
        if "erreur" in r:
            res.append(f"✗ {r['adresse']} : {r['erreur']}")
            continue
        infos = [r["nom"] or "sans titre", *([", ".join(r["auteurs"])] if r["auteurs"] else []),
                 *([r["parution"]] if r["parution"] else [])]
        res.append(f"✓ {r['cle']} : {' · '.join(infos)} ({r['caracteres']} caractères)"
                   + (" ; très court, vérifier que c'est bien la page" if r["court"] else ""))
    bons = sum("erreur" not in r for r in lignes)
    fin = f"{bons} source(s) sur {len(lignes)} dans {Path(dossier) / FICHIER} (dans un lot : \"sources\": \"{FICHIER}\")"
    return "\n".join([*res, fin])
