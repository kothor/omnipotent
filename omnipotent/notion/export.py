"""Lecture d'un export Notion « Markdown & CSV » (zip, zips imbriqués compris, ou dossier).

Rien n'est décompressé sur disque : les fichiers sont lus en mémoire.
"""

import csv
import io
import re
import zipfile
from dataclasses import dataclass, field
from pathlib import Path

csv.field_size_limit(10**9)

ID_FICHIER = re.compile(r" ?([0-9a-f]{32})\.(md|csv)$")
CSV_BASE = re.compile(r"^(?:Worldbuilding/)?([^/]+) [0-9a-f]{32}_all\.csv$")


@dataclass
class Page:
    notion_id: str
    base: str
    chemin: str
    titre: str
    proprietes: dict[str, str] = field(default_factory=dict)
    corps: str = ""


class Export:
    def __init__(self, chemin: str | Path):
        self._fichiers: dict[str, object] = {}
        chemin = Path(chemin)
        if chemin.is_dir():
            for p in chemin.rglob("*"):
                if p.is_file():
                    self._fichiers[p.relative_to(chemin).as_posix()] = p
        else:
            self._parcourir(zipfile.ZipFile(chemin))
        self.colonnes = self._lire_colonnes()

    def _parcourir(self, z: zipfile.ZipFile) -> None:
        for info in z.infolist():
            if info.is_dir():
                continue
            if info.filename.lower().endswith(".zip"):
                self._parcourir(zipfile.ZipFile(io.BytesIO(z.read(info))))
            else:
                self._fichiers[info.filename] = (z, info)

    def lire(self, nom: str) -> str:
        source = self._fichiers[nom]
        if isinstance(source, Path):
            return source.read_text(encoding="utf-8")
        z, info = source
        return z.read(info).decode("utf-8")

    def noms(self) -> list[str]:
        return list(self._fichiers)

    def _lire_colonnes(self) -> dict[str, list[str]]:
        """Colonnes de chaque base, d'après l'en-tête de son CSV « _all »."""
        colonnes = {}
        for nom in self._fichiers:
            if m := CSV_BASE.match(nom):
                premiere = next(csv.reader(io.StringIO(self.lire(nom).lstrip("﻿"))), [])
                colonnes[m.group(1)] = premiere
        return colonnes

    def base_de(self, nom: str) -> str | None:
        """Base d'une page : le dossier qui porte le nom d'une base connue."""
        parties = nom.split("/")
        for partie in parties[:-1]:
            if partie in self.colonnes:
                return partie
        return None

    def pages(self):
        for nom in self._fichiers:
            m = ID_FICHIER.search(nom)
            if not m or m.group(2) != "md":
                continue
            base = self.base_de(nom)
            if base is None:
                continue
            yield analyser_page(m.group(1), base, nom, self.lire(nom), self.colonnes[base])


def analyser_page(notion_id: str, base: str, chemin: str, texte: str, colonnes: list[str]) -> Page:
    """Sépare le titre, les propriétés d'en-tête et le corps d'une page exportée."""
    lignes = texte.split("\n")
    titre = lignes[0][2:].strip() if lignes and lignes[0].startswith("# ") else ""
    connues = set(colonnes)
    proprietes: dict[str, str] = {}
    i = 1
    while i < len(lignes) and not lignes[i].strip():
        i += 1
    derniere = None
    while i < len(lignes) and lignes[i].strip():
        cle, sep, valeur = lignes[i].partition(": ")
        if sep and cle in connues:
            proprietes[cle] = valeur
            derniere = cle
        elif derniere is not None:
            proprietes[derniere] += "\n" + lignes[i]
        else:
            break
        i += 1
    corps = "\n".join(lignes[i:]).strip()
    return Page(notion_id, base, chemin, titre, proprietes, corps)
