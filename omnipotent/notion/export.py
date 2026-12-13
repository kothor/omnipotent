"""Lecture d'un export Notion « Markdown & CSV » (zip, zips imbriqués compris, ou dossier).

Rien n'est décompressé sur disque : les fichiers sont lus en mémoire.

Plusieurs exports peuvent être lus ensemble (``Export(complet, faire_seul)``) : Notion n'exporte pas toujours
toutes les sous-pages d'un grand espace, et l'export d'une seule base les rattrape. Une page présente dans
plusieurs exports est prise dans le premier.

Les CSV « _all » donnent toutes les propriétés de chaque fiche ; les pages .md, le corps. Une ligne de CSV sans
page .md (Notion en oublie quelques-unes) devient une page sans corps (voir ``pages``).
"""

import csv
import hashlib
import io
import re
import zipfile
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import unquote

from omnipotent.notion.liens import extraire_ids

csv.field_size_limit(10**9)

ID_FICHIER = re.compile(r" ?([0-9a-f]{32})\.(md|csv)$")
CSV_BASE = re.compile(r"^(?:Worldbuilding/)?([^/]+) [0-9a-f]{32}_all\.csv$")
# lien vers une page dans une cellule de CSV : « Titre (../Worldbuilding/Base/Titre%20<id>.md) »
LIEN_CSV = re.compile(r"\((?:\.\./)*(?:Worldbuilding/)?([^/()]+)/(?:[^()]|\([^()]*\))*?%20([0-9a-f]{32})\.md\)")
# « Titre (lien) » dans un titre de CSV (Relations : « Relation entre X (lien) et Y »)
TITRE_LIEN = re.compile(r"\s*\((?:\.\./|https?://)(?:[^()]|\([^()]*\))*\)")
CLE = re.compile(r"^([^:\n]{1,60}): ")


@dataclass
class Page:
    notion_id: str
    base: str
    chemin: str
    titre: str
    proprietes: dict[str, str] = field(default_factory=dict)
    corps: str = ""


def titre_simple(titre: str) -> str:
    """Titre sans les liens que Notion y écrit, espaces normalisés."""
    return re.sub(r"\s+", " ", TITRE_LIEN.sub("", titre or "").replace(" ", " ").replace("\xa0", " ")).strip()


class Export:
    def __init__(self, *chemins: str | Path):
        self._fichiers: dict[str, object] = {}
        for rang, chemin in enumerate(chemins):
            chemin = Path(chemin)
            prefixe = f"{rang}:" if rang else ""
            if chemin.is_dir():
                for p in sorted(chemin.rglob("*")):
                    if p.is_file():
                        self._fichiers.setdefault(prefixe + p.relative_to(chemin).as_posix(), p)
            else:
                self._parcourir(zipfile.ZipFile(chemin), prefixe)
        self.colonnes = self._lire_colonnes()
        # colonnes des bases intégrées dans des pages (glossaire, liste de cartes…) : leurs pages les portent
        self.colonnes_integrees = self._lire_colonnes_integrees()
        self._lignes: dict[str, list[dict]] | None = None

    def _parcourir(self, z: zipfile.ZipFile, prefixe: str = "") -> None:
        for info in z.infolist():
            if info.is_dir():
                continue
            if info.filename.lower().endswith(".zip"):
                self._parcourir(zipfile.ZipFile(io.BytesIO(z.read(info))), prefixe)
            else:
                self._fichiers.setdefault(prefixe + info.filename, (z, info))

    def lire(self, nom: str) -> str:
        source = self._fichiers[nom]
        if isinstance(source, Path):
            return source.read_text(encoding="utf-8")
        z, info = source
        return z.read(info).decode("utf-8")

    def lire_octets(self, nom: str) -> bytes:
        """Un fichier de l'export tel quel (une image) ; KeyError s'il n'y est pas."""
        source = self._fichiers[nom]
        if isinstance(source, Path):
            return source.read_bytes()
        z, info = source
        return z.read(info)

    def noms(self) -> list[str]:
        return list(self._fichiers)

    @staticmethod
    def _sans_prefixe(nom: str) -> str:
        return re.sub(r"^\d+:", "", nom)

    def _lire_colonnes(self) -> dict[str, list[str]]:
        """Colonnes de chaque base, d'après l'en-tête de son CSV « _all » (le premier export l'emporte)."""
        colonnes = {}
        for nom in self._fichiers:
            if (m := CSV_BASE.match(self._sans_prefixe(nom))) and m.group(1) not in colonnes:
                colonnes[m.group(1)] = next(csv.reader(io.StringIO(self.lire(nom).lstrip("﻿"))), [])
        return colonnes

    def _lire_colonnes_integrees(self) -> set[str]:
        cles = set()
        for nom in self._fichiers:
            if nom.endswith(".csv") and not CSV_BASE.match(self._sans_prefixe(nom)):
                cles |= set(next(csv.reader(io.StringIO(self.lire(nom).lstrip("﻿"))), []))
        return cles

    def base_de(self, nom: str) -> str | None:
        """Base d'une page : le dossier qui porte le nom d'une base connue."""
        parties = self._sans_prefixe(nom).split("/")
        for partie in parties[:-1]:
            if partie in self.colonnes:
                return partie
        return None

    # -- lignes des CSV « _all » --------------------------------------------------------------------
    def lignes(self) -> dict[str, list[dict]]:
        """Lignes du CSV « _all » de chaque base (toutes les propriétés de chaque fiche)."""
        if self._lignes is None:
            self._lignes, vus = {}, set()
            for nom in self._fichiers:
                if (m := CSV_BASE.match(self._sans_prefixe(nom))) and m.group(1) not in vus:
                    vus.add(m.group(1))
                    self._lignes[m.group(1)] = list(csv.DictReader(io.StringIO(self.lire(nom).lstrip("﻿"))))
        return self._lignes

    def ids_par_titre(self) -> dict[tuple[str, str], set[str]]:
        """(base, titre) -> identifiants, d'après les liens écrits dans les CSV (« Titre (…/Base/Titre <id>.md) »)."""
        res: dict[tuple[str, str], set[str]] = defaultdict(set)
        for lignes in self.lignes().values():
            for ligne in lignes:
                for valeur in ligne.values():
                    for m in LIEN_CSV.finditer(valeur or ""):
                        titre = unquote(re.sub(r"%20[0-9a-f]{32}\.md\)$", "", m.group(0)).split("/")[-1])
                        res[(m.group(1), titre_simple(titre))].add(m.group(2))
        return res

    # -- pages --------------------------------------------------------------------------------------
    def pages(self):
        """Toutes les pages : celles des fichiers .md, puis les lignes de CSV restées sans page."""
        vues: dict[str, Page] = {}
        orphelines = []
        for nom in self._fichiers:
            m = ID_FICHIER.search(nom)
            if not m or m.group(2) != "md" or m.group(1) in vues:
                continue
            base = self.base_de(nom)
            texte = self.lire(nom)
            if base is None:  # titre fait de signes interdits (« <> », « ? ») : fichier rangé à la racine
                orphelines.append((m.group(1), nom, texte))
                continue
            p = analyser_page(m.group(1), base, nom, texte, self.colonnes[base], self.colonnes_integrees)
            vues[p.notion_id] = p
            yield p
        for notion_id, nom, texte in orphelines:
            if notion_id in vues:  # trouvée bien rangée dans un autre export
                continue
            titre = texte.split("\n", 1)[0][2:].strip() if texte.startswith("# ") else ""
            bases = [b for b, lignes in self.lignes().items() if any(titre_simple(r.get("Nom", "")) == titre
                                                                      for r in lignes)]
            if len(bases) == 1:
                p = analyser_page(notion_id, bases[0], nom, texte, self.colonnes[bases[0]], self.colonnes_integrees)
                vues[p.notion_id] = p
                yield p
        yield from self._pages_sans_fichier(vues)

    def apparier(self, pages: dict[str, Page]) -> dict[str, list[tuple[dict, Page | None]]]:
        """Associe chaque ligne de CSV « _all » à sa page (par ID, sinon par titre puis par liens)."""
        par_base: dict[str, list[Page]] = defaultdict(list)
        for p in pages.values():
            par_base[p.base].append(p)
        res = {}
        for base, lignes in self.lignes().items():
            libres = {p.notion_id: p for p in par_base[base]}
            par_titre: dict[str, list[Page]] = defaultdict(list)
            for p in par_base[base]:
                par_titre[_cle_titre(p.titre)].append(p)
            couples, reste = [], []
            for ligne in lignes:
                ident = (ligne.get("ID") or "").strip()
                if ident in libres:
                    couples.append((ligne, libres.pop(ident)))
                else:
                    reste.append(ligne)
            # même titre : les meilleures ressemblances d'abord (deux fiches homonymes dans deux univers)
            groupes: dict[str, list[dict]] = defaultdict(list)
            for ligne in reste:
                groupes[_cle_titre(ligne.get("Nom", ""))].append(ligne)
            choisies: dict[int, Page] = {}
            sans = []
            for titre, lignes_t in groupes.items():
                cands = [p for p in par_titre.get(titre, []) if p.notion_id in libres] if titre else []
                paires = sorted(((_ressemblance(lg, p), k, p) for k, lg in enumerate(lignes_t) for p in cands),
                                key=lambda x: (-x[0], x[1], x[2].notion_id))
                prises = set()
                for _score, k, p in paires:
                    if k not in prises and p.notion_id in libres:
                        prises.add(k)
                        choisies[id(lignes_t[k])] = libres.pop(p.notion_id)
                sans += [lg for k, lg in enumerate(lignes_t) if k not in prises]
            for ligne in sans:  # titre écrit autrement (mentions « @ », « Sans titre ») : par les propriétés
                remplies = sum(1 for k, v in ligne.items() if k != "Nom" and v and v.strip())
                seuil = remplies if remplies < 3 else remplies - 1  # presque toutes les propriétés identiques
                cands = [p for p in libres.values() if _ressemblance(ligne, p) >= max(1, seuil)]
                choix = max(cands, key=lambda p: _ressemblance(ligne, p), default=None)
                if choix is not None:
                    choisies[id(ligne)] = libres.pop(choix.notion_id)
            couples += [(ligne, choisies.get(id(ligne))) for ligne in reste]
            res[base] = couples
        return res

    def _pages_sans_fichier(self, vues: dict[str, Page]):
        """Lignes de CSV qui n'ont pas de page .md : une page sans corps, avec les propriétés du CSV."""
        ids = self.ids_par_titre()
        for base, couples in self.apparier(vues).items():
            n = Counter()
            for ligne, page in couples:
                if page is not None:
                    continue
                titre = titre_simple(ligne.get("Nom", ""))
                connus = sorted(i for i in ids.get((base, titre), ()) if i not in vues)
                if titre and len(connus) == 1:
                    notion_id = connus[0]
                else:  # identifiant inconnu : stable, tiré du contenu de la ligne
                    n[titre] += 1
                    empreinte = f"{base}|{titre}|{n[titre]}|" + "|".join(f"{k}={v}" for k, v in sorted(ligne.items()))
                    notion_id = hashlib.md5(empreinte.encode("utf-8")).hexdigest()
                p = Page(notion_id, base, f"{base} (ligne de CSV)", titre or ligne.get("Nom", "").strip(),
                         {k: v for k, v in ligne.items() if k != "Nom" and v and v.strip()}, "")
                vues[notion_id] = p
                yield p


def _cle_titre(titre: str) -> str:
    t = titre_simple(titre).replace("@", "")
    return "" if t == "Sans titre" else re.sub(r"\s+", " ", t).strip()


def _ressemblance(ligne: dict, page: Page) -> int:
    def cle(v):
        ids = extraire_ids(v or "")
        return frozenset(ids) if ids else re.sub(r"\s+", " ", (v or "").replace(" ", " ")).strip()
    return sum(1 for k, v in ligne.items() if k != "Nom" and v and v.strip() and cle(page.proprietes.get(k)) == cle(v))


def analyser_page(notion_id: str, base: str, chemin: str, texte: str, colonnes: list[str],
                  integrees: set[str] = frozenset()) -> Page:
    """Sépare le titre, les propriétés d'en-tête et le corps d'une page exportée.

    Une propriété peut tenir sur plusieurs paragraphes (une note avec des lignes vides) : la lecture continue
    tant qu'une colonne de la base encore non lue suit, avant tout intertitre. Les pages d'une base intégrée
    (glossaire…) portent les colonnes de cette base : elles sont reconnues en tête de page.
    """
    lignes = texte.split("\n")
    titre = lignes[0][2:].strip() if lignes and lignes[0].startswith("# ") else ""
    connues = set(colonnes)
    proprietes: dict[str, str] = {}
    i = 1
    while i < len(lignes) and not lignes[i].strip():
        i += 1

    def cle_de(ligne: str, admises: set[str]) -> str | None:
        m = CLE.match(ligne)
        return m.group(1) if m and m.group(1) in admises and m.group(1) not in proprietes else None

    admises = connues | set(integrees)
    derniere = None
    while i < len(lignes):
        ligne = lignes[i]
        if not ligne.strip():
            if derniere is None:
                break
            suite = _suite_des_proprietes(lignes, i, lambda x: cle_de(x, connues))
            if suite is None:
                break
            proprietes[derniere] += "\n" + "\n".join(lignes[i:suite])
            i = suite
            continue
        cle = cle_de(ligne, admises)
        if cle:
            proprietes[cle] = ligne[len(cle) + 2:]
            derniere = cle
        elif derniere is not None:
            proprietes[derniere] += "\n" + ligne
        else:
            break
        i += 1
    proprietes = {k: v.rstrip("\n") for k, v in proprietes.items()}
    corps = "\n".join(lignes[i:]).strip()
    return Page(notion_id, base, chemin, titre, proprietes, corps)


def _suite_des_proprietes(lignes: list[str], i: int, est_cle) -> int | None:
    """Après une ligne vide dans l'en-tête : indice de la prochaine colonne non lue, s'il en vient une avant
    tout intertitre ; None sinon (l'en-tête est fini)."""
    for j in range(i, len(lignes)):
        if lignes[j].startswith("#"):
            return None
        if lignes[j].strip() and est_cle(lignes[j]):
            return j
    return None
