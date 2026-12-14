"""Comparaison d'une base omnipotent avec l'export Notion d'origine : rien ne doit manquer.

Chaque fiche de l'export (pages .md, et lignes des CSV « _all », qui ont toutes les propriétés) est cherchée
dans la base, puis chaque propriété : titre, sous-type, catégories, liens (dans un sens ou dans l'autre :
une paire de colonnes inverses n'est gardée que d'un côté), valeurs simples, dates d'Histoire.

Ce qui est volontairement transformé n'est pas compté comme manquant : formules Notion (recalculées par
l'appli), liens vers des pages absentes de l'export (rapport d'import), fiches modifiées depuis dans l'appli
(listées à part : un écart y est un choix).
"""

import re
import sqlite3
from collections import Counter, defaultdict
from dataclasses import dataclass, field

from omnipotent.notion.export import Export, titre_simple
from omnipotent.notion.importer import AUTEUR, CONFIG, modele_attendu, oid, pages_meres
from omnipotent.notion.liens import extraire_ids
from omnipotent.temps import date_notion

COLONNES_DATE = {"Année 1 (365)", "Année 2 (365)", "Mois 1", "Jour 1", "Mois 2", "Jour 2"}


@dataclass
class Comparaison:
    fiches: Counter = field(default_factory=Counter)
    verifie: Counter = field(default_factory=Counter)
    ecarts: dict = field(default_factory=lambda: defaultdict(list))
    modifiees: set = field(default_factory=set)

    def manques(self) -> int:
        return sum(len(v) for v in self.ecarts.values())

    def markdown(self, exemples: int = 30) -> str:
        lignes = ["# Comparaison avec l'export Notion", "",
                  "Fiches par base : " + ", ".join(f"{b} {n}" for b, n in sorted(self.fiches.items())), "",
                  "Vérifié : " + ", ".join(f"{k} {n}" for k, n in sorted(self.verifie.items())), "",
                  f"**Écarts : {self.manques()}**" + (" — rien ne manque." if not self.manques() else ""), ""]
        for sorte, liste in sorted(self.ecarts.items()):
            lignes += [f"## {sorte} ({len(liste)})", ""] + [f"- {x}" for x in liste[:exemples]]
            if len(liste) > exemples:
                lignes.append(f"- … et {len(liste) - exemples} autres")
            lignes.append("")
        if self.modifiees:
            n = len(self.modifiees)
            lignes += [f"Fiches modifiées dans l'appli depuis l'import (écarts voulus, non comptés) : {n}", ""]
        return "\n".join(lignes)


def _norm(t: str | None) -> str:
    # une mention de page dans un texte : le CSV donne son chemin en « .csv », la page en « .md » ; seul
    # l'identifiant compte
    t = re.sub(r"\((?:[^()\s]|\([^()]*\))*?%20([0-9a-f]{32})\.(?:md|csv)\)", r"(\1)", t or "")
    return re.sub(r"\s+", " ", t.replace(" ", " ").replace("\xa0", " ")).strip()


def _entier(t: str | None) -> int | None:
    try:
        return int(_norm(t).replace(" ", ""))
    except ValueError:
        return None


def comparer(cx: sqlite3.Connection, export: Export) -> Comparaison:
    q = cx.execute
    res = Comparaison()
    pages = {p.notion_id: p for p in export.pages() if p.base in CONFIG["types"]}
    lignes = {}  # notion_id -> propriétés du CSV, quand la fiche a sa ligne
    for base, couples in export.apparier(pages).items():
        for ligne, page in couples:
            if page is not None and base in CONFIG["types"]:
                lignes[page.notion_id] = {k: v for k, v in ligne.items() if k != "Nom"}
    objets = {r[0]: r[1:] for r in q("SELECT notion_id, id, type_id FROM objet WHERE notion_id IS NOT NULL")}
    res.modifiees = {r[0] for r in q("SELECT DISTINCT ligne_id FROM historique WHERE auteur != ?", (AUTEUR,))}
    noms = defaultdict(set)
    for o, t in q("SELECT objet_id, texte FROM nom WHERE sorte='principal'"):
        noms[o].add(_norm(t))
    types = dict(q("SELECT objet_id, code FROM type"))
    voisins = defaultdict(set)
    for s, c in q("SELECT source_id, cible_id FROM relation"):
        voisins[s].add(c)
        voisins[c].add(s)
    classes = defaultdict(set)
    for o, t in q("SELECT c.objet_id, t.objet_id FROM classement c JOIN terme t ON t.id=c.terme_id "
                  "WHERE t.objet_id IS NOT NULL"):
        classes[o].add(t)
    valeurs = defaultdict(dict)
    for o, code, texte, g, r, p in q("SELECT v.objet_id, c.code, v.texte, v.date_giga, v.date_reste, "
                                     "v.date_precision FROM valeur v JOIN champ c ON c.id=v.champ_id"):
        valeurs[o][code] = (texte, g, r, p)
    connus = set(pages)
    meres = pages_meres(list(pages.values()))
    etats = dict(q("SELECT id, etat_redaction FROM objet"))
    for nid, page in sorted(pages.items()):
        res.fiches[page.base] += 1
        if nid not in objets:
            res.ecarts["Fiche absente"].append(f"{page.base} : {page.titre}")
            continue
        o, type_id = objets[nid]
        if o in res.modifiees:
            continue
        res.verifie["fiches"] += 1
        if _norm(page.titre or "(sans titre)") not in noms[o] and titre_simple(page.titre) not in noms[o]:
            res.ecarts["Titre différent"].append(f"{page.base} : {page.titre} → {', '.join(noms[o])}")
        props = {**page.proprietes, **lignes.get(nid, {})}
        modele, brouillon = modele_attendu(page, nid in meres)
        if brouillon:
            if etats.get(o) != "brouillon":
                res.ecarts["Brouillon attendu"].append(f"{page.base} : {page.titre} → {etats.get(o)}")
            if types.get(type_id) != modele:
                res.ecarts["Sous-type différent"].append(f"{page.titre} : {modele} → {types.get(type_id)}")
        if meres.get(nid) and oid(meres[nid]) not in voisins[o]:
            res.ecarts["Page mère manquante"].append(f"{page.base} : {page.titre}")
        sous_type = CONFIG["sous_type"].get(page.base)
        for cle, valeur in props.items():
            v = (valeur or "").strip()
            if not v or cle in CONFIG["formules"] or cle == CONFIG["notes"] or cle in CONFIG["classements_calcules"]:
                continue
            if page.base == "Histoire" and cle in COLONNES_DATE:
                continue
            ids = extraire_ids(v)
            if cle == sous_type and nid not in meres:
                attendu = modele_attendu(page, False)[0] or v.split(",")[0].strip()
                if types.get(type_id) != attendu:
                    res.ecarts["Sous-type différent"].append(f"{page.titre} : {attendu} → {types.get(type_id)}")
                continue
            if cle == CONFIG["categories"]:
                for t in ids:
                    if t in connus:
                        res.verifie["catégories"] += 1
                        if oid(t) not in classes[o]:
                            res.ecarts["Catégorie manquante"].append(f"{page.titre} : {pages[t].titre}")
                continue
            if (ids or v.endswith(".csv)")) and _norm((valeurs[o].get(cle) or (None,))[0]) != _norm(v):
                for t in ids:
                    if t in connus:
                        res.verifie["liens"] += 1
                        if oid(t) not in voisins[o]:
                            res.ecarts["Lien manquant"].append(f"{page.base} « {cle} » : {page.titre} → "
                                                               f"{pages[t].titre}")
                continue
            res.verifie["valeurs"] += 1  # (une colonne mêlant texte et liens est gardée en texte)
            obtenu = valeurs[o].get(cle)
            if obtenu is None:
                res.ecarts["Valeur manquante"].append(f"{page.base} « {cle} » : {page.titre} = {v[:60]}")
            elif _norm(obtenu[0]) != _norm(v):
                res.ecarts["Valeur différente"].append(f"{page.base} « {cle} » : {page.titre} : {v[:40]} → "
                                                       f"{_norm(obtenu[0])[:40]}")
        if page.base == "Histoire":
            _dates(res, page.titre, props, valeurs[o])
    return res


def _dates(res: Comparaison, titre: str, props: dict, valeurs: dict) -> None:
    annees = [int(x) for x in re.findall(r"-?\d+", _norm(props.get("Année")).replace(" ", ""))]
    for borne, ca, cm, cj, repli in (("début", "Année 1 (365)", "Mois 1", "Jour 1", annees[0] if annees else None),
                                     ("fin", "Année 2 (365)", "Mois 2", "Jour 2", annees[1] if len(annees) > 1 else None)):
        annee = _entier(props.get(ca)) if _norm(props.get(ca)) else repli
        if annee is None:
            continue
        res.verifie["dates"] += 1
        d = date_notion(annee, _entier(props.get(cm)), _entier(props.get(cj)))
        obtenu = valeurs.get(borne)
        if obtenu is None:
            res.ecarts["Date manquante"].append(f"{titre} ({borne})")
        elif obtenu[1:] != (*d.instant.en_paire(), d.precision.value):
            res.ecarts["Date différente"].append(f"{titre} ({borne})")
        jour = _entier(props.get(cj))
        if jour and not _entier(props.get(cm)) and _entier((valeurs.get(cj) or (None,))[0]) != jour:
            res.ecarts["Jour manquant"].append(f"{titre} ({borne}) : {jour}")
