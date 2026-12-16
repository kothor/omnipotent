"""Import d'un export Notion dans la base omnipotent.

Principes :
- chaque page devient un objet ; son identifiant omnipotent est dérivé de l'identifiant
  Notion (uuid5), donc stable d'un import à l'autre, mais distinct de lui ;
- les liens sont reconstruits par l'identifiant Notion, jamais par le titre ;
- les paires de colonnes inverses (« Scission de » / « Scissions ») sont détectées dans les
  données : on n'importe qu'un sens, et les écarts entre les deux sens vont au rapport ;
- relancer l'import ne crée pas de doublon et ne touche pas un objet modifié dans
  l'appli (historique dont l'auteur n'est pas « import ») : il est listé dans le rapport.

La configuration propre à l'export de Kothor (noms des bases, colonnes figées par des
formules) est dans ``CONFIG`` : c'est de la configuration d'import, pas une règle de l'appli.
"""

import json
import posixpath
import re
import sqlite3
import uuid
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import unquote

from omnipotent import fichiers
from omnipotent.notion.export import Export, Page
from omnipotent.notion.liens import extraire_ids
from omnipotent.notion.sources import extraire_sources, liens_au_fil
from omnipotent.organisation import organiser
from omnipotent.temps import date_notion
from omnipotent.titres_web import nom_illisible, titre_depuis_url

ESPACE = uuid.UUID("6f6d6e69-706f-7465-6e74-2d6e6f74696f")
AUTEUR = "import"

CONFIG = {
    # base Notion -> type racine dans omnipotent
    "types": {
        "Histoire": "Événement", "Factions": "Faction", "Cultures": "Culture", "Géographie": "Lieu",
        "Personnages": "Personnage", "Population": "Population", "Biologie": "Espèce", "Faire": "Ticket",
        "Concepts": "Concept", "Relations (factions)": "Relation entre factions",
        "Relations (personnages)": "Relation entre personnages",
        "Théorie politique": "Théorie politique",
    },
    "ignorees": {"Œuvres", "Événéments", "Évolution politique"},
    # colonne qui donne le sous-type, par base
    "sous_type": {"Histoire": "Type", "Géographie": "Type", "Biologie": "Biologie", "Théorie politique": "Type"},
    # valeurs de la colonne de sous-type qui donnent un autre modèle que « sous-modèle du même nom » :
    # [modèle, modèle parent] (parent None : modèle racine, à part de la base)
    "modeles_par_valeur": {
        "Théorie politique": {"Fiche de lecture": ["Fiche de lecture", None],
                              "Concepts": ["Concept politique", "Théorie politique"]},
    },
    # valeurs de la colonne de sous-type qui font une fiche brouillon (état « brouillon », modèle de la base)
    "valeurs_brouillon": {"Théorie politique": ["Brouillons", "Faire"]},
    # bases dont les sous-pages (pages rangées dans une fiche, pas des lignes de la base) sont des brouillons
    # du modèle de la base, reliées à leur page par ce lien (l'arborescence de Notion est gardée)
    "sous_pages_brouillon": {"Théorie politique": "Page mère"},
    # colonnes calculées par des formules Notion : non importées comme faits
    "formules": {"Vérification", "Vérif univers", "Année", "Calcul d'âge", "Durée de période",
                 "Apparition (date)", "Disparition (date)", "Date de naissance", "Date de mort",
                 "Début de période (date)", "Fin de période (date)", "Début (date)", "Fin (date)",
                 "ID", "Date (576)", "En cours"},
    # formules dont la valeur figée est gardée comme classement calculé
    "classements_calcules": {"Sorte": "Sorte"},
    # sens importé d'une paire inverse (l'autre sens devient le libellé inverse)
    "sens_prefere": {"Hérite de", "Scission de", "Intégration dans", "Interlude", "élément parent",
                     "Élément parent", "Période précédente", "Ancêtre probable", "Dérive de",
                     "Culture dominante", "Factions (événements)", "Factions (périodes)"},
    "categories": "Catégories",
    "notes": "Notes",
    # les catégories vont sur l'axe de leur concept racine (voir omnipotent/organisation.py) ;
    # ici seulement les racines regroupées sur un même axe, et le nom de l'axe
    "lien_parent_concepts": "Concepts:élément parent",
    "axes_categories": {
        "univers|Univers": ["Univers"],
        "champ|Champ": ["Champ politique", "Champ militaire", "Champ économique", "Champ naturel",
                        "Champ scientifique", "Champ du travail", "Champ de la reproduction sociale",
                        "Champ esthétique", "Champ judiciaire"],
        "camp|Camp": ["Camps progressiste", "Camps réactionnaire"],
        "personnage|Personnage": ["Personnage réel", "Personnage fictif"],
        "organisation-perso|Organisation perso": ["Organisation perso"],
        "forme-faction|Forme de faction": ["Faction"],
        "appartenance|Appartenance collective": ["Appartenance collective"],
        "recit|Récit": ["Récit"],
        "portee|Portée": ["Histoire"],
    },
    # liens qui datent une fiche : son début, sa fin, et les lieux qui vont avec
    "roles_temps": {
        "Personnages:Naissance": "debut", "Personnages:Mort": "fin",
        "Personnages:Lieu de naissance": "lieu-debut", "Personnages:Lieu de mort": "lieu-fin",
        "Factions:Apparition": "debut", "Factions:Disparition": "fin",
        "Biologie:Apparition": "debut", "Biologie:Extinction": "fin",
        "Histoire:Début de période": "debut", "Histoire:Fin de période": "fin",
        "Géographie:Fin": "fin",
        "Histoire:Géographie": "lieu",  # lieu d'un événement
    },
    # liens calculés (comme les « rollups » de Notion) : le chemin de liens qui donne leurs cibles ;
    # tenus à jour tout seuls, ils ne se saisissent pas (voir omnipotent/calculs.py)
    "liens_calcules": {
        "Personnages:Lieu de naissance": ["Personnages:Naissance", "Histoire:Géographie"],
        "Personnages:Lieu de mort": ["Personnages:Mort", "Histoire:Géographie"],
    },
    # liens qui ne vont que dans un sens : si A → B existe, B → A est refusé (« l'OTAN a pour membres les
    # États-Unis » exclut « les États-Unis ont pour membre l'OTAN »)
    "liens_sans_reciproque": ["Factions:Membres"],
    # liens qui valent dans les deux sens, même si Notion les range à sens unique (un lieu et son équivalent
    # dans un autre univers : Paris ↔ Paris (26)) ; « symetriser » convertit une base déjà importée
    "liens_symetriques": ["Géographie:Parallèles"],
    # libellés des liens, à l'endroit et à l'envers (le nom de colonne Notion reste dans le code du lien) ;
    # None garde le libellé lu dans Notion
    "libelles_liens": {
        "Factions:Related to Population (Factions)": ["Populations", "Factions"],
        "Histoire:Factions (événements)": ["Factions", "Événements"],
        "Histoire:Factions (périodes)": ["Factions", "Périodes"],
        "Histoire:Géographie": [None, "Événements"],
        "Histoire:Personnages": [None, "Événements"],
        "Histoire:Biologie": ["Espèces", "Événements"],
        "Histoire:Début de période": [None, "Début de"],
        "Histoire:Fin de période": [None, "Fin de"],
        "Histoire:Relations (personnage)": ["Relations entre personnages", None],
        "Histoire:Relations (factions)": ["Relations entre factions", None],
        "Factions:Géographie": [None, "Factions"],
        "Factions:Biologie": ["Espèce", "Factions"],
        "Factions:Apparition": [None, "Apparition de"],
        "Factions:Disparition": [None, "Disparition de"],
        "Factions:Membres": [None, "Membre de"],
        "Factions:Personnages": [None, "Factions"],
        "Factions:Brouillon/Récit": [None, "Factions liées"],
        "Factions:élément parent": ["Élément parent", None],
        "Histoire:élément parent": ["Élément parent", None],
        "Biologie:élément parent": ["Élément parent", None],
        "Cultures:élément parent": ["Élément parent", None],
        "Concepts:élément parent": ["Élément parent", None],
        "Personnages:Espèce": [None, "Personnages"],
        "Personnages:Naissance": [None, "Naissance de"],
        "Personnages:Mort": [None, "Mort de"],
        "Personnages:Lieu de naissance": [None, "Lieu de naissance de"],
        "Personnages:Lieu de mort": [None, "Lieu de mort de"],
        "Personnages:Culture": [None, "Personnages"],
        "Population:Cultures": [None, "Populations"],
        "Population:Période": [None, "Populations"],
        "Population:Biologie": ["Espèce", "Populations"],
        "Biologie:Géographie": [None, "Espèces"],
        "Biologie:Apparition": [None, "Apparition de"],
        "Biologie:Extinction": [None, "Extinction de"],
        "Relations (personnages):Personnages": [None, "Relations entre personnages"],
        "Relations (factions):Factions": [None, "Relations entre factions"],
        "Relations (factions):Cultures": [None, "Relations entre factions"],
        "Géographie:Fin": [None, "Fin de"],
        "Faire:Éléments liés": [None, "Tickets"],
        "Faire:Factions liées": [None, "Tickets"],
        "Faire:Géographie liés": ["Lieux liés", None],
        "Théorie politique:Page mère": [None, "Sous-pages"],
        "Géographie:Parallèles": [None, "Parallèles"], "Factions:Parallèles": [None, "Parallèles"],
        "Personnages:Parallèles": [None, "Parallèles"], "Cultures:Parallèles": [None, "Parallèles"],
        "Histoire:Parallèles": [None, "Parallèles"], "Biologie:Parallèles": [None, "Parallèles"],
    },
    # encart de chaque type, comme l'infobox de Wikipédia (sortes d'entrées : voir edition.encart)
    "encarts": {
        "Personnage": [
            {"lien": "Personnages:Naissance", "libelle": "Naissance"},
            {"lien": "Personnages:Mort", "libelle": "Mort"},
            {"sorte": "duree", "libelle": "Âge à la mort"},
            {"lien": "Personnages:Culture", "libelle": "Culture"},
            {"lien": "Personnages:Espèce", "libelle": "Espèce"},
            {"sorte": "univers", "libelle": "Univers"},
        ],
        "Faction": [
            {"axe": "forme-faction", "libelle": "Forme"},
            {"lien": "Factions:Apparition", "libelle": "Apparition"},
            {"lien": "Factions:Disparition", "libelle": "Disparition"},
            {"sorte": "duree", "libelle": "Durée"},
            {"lien": "Factions:Géographie", "libelle": "Territoire", "max": 3},
            {"lien": "Factions:Culture dominante", "libelle": "Culture dominante", "max": 10},
            {"lien": "Factions:Hérite de", "libelle": "Prédécesseur"},
            {"inverse": "Factions:Hérite de", "libelle": "Successeurs"},
            {"lien": "Factions:élément parent", "libelle": "Élément parent"},
            {"sorte": "univers", "libelle": "Univers"},
        ],
        "Événement": [
            {"sorte": "periode", "libelle": "Date"},
            {"axe": "sorte", "libelle": "Sorte"},
            {"lien": "Histoire:Géographie", "libelle": "Lieu", "max": 3},
            {"lien": "Histoire:Factions (événements)", "libelle": "Factions", "max": 5},
            {"lien": "Histoire:Personnages", "libelle": "Personnages", "max": 5},
            {"sorte": "univers", "libelle": "Univers"},
        ],
        "Culture": [
            {"lien": "Cultures:élément parent", "libelle": "Élément parent"},
            {"lien": "Cultures:Dérive de", "libelle": "Dérive de"},
            {"inverse": "Factions:Culture dominante", "libelle": "Factions liées", "compte": True},
            {"inverse": "Personnages:Culture", "libelle": "Personnages liés", "compte": True},
            {"sorte": "univers", "libelle": "Univers"},
        ],
        "Lieu": [
            {"champ": "Type", "libelle": "Type"},
            {"lien": "Géographie:Élément parent", "libelle": "Élément parent"},
            {"sorte": "univers", "libelle": "Univers"},
        ],
        "Population": [
            {"champ": "Total (fin)", "libelle": "Effectif"},
            {"lien": "Population:Cultures", "libelle": "Cultures"},
            {"inverse": "Factions:Related to Population (Factions)", "libelle": "Faction"},
            {"sorte": "univers", "libelle": "Univers"},
        ],
        "Espèce": [
            {"lien": "Biologie:Apparition", "libelle": "Apparition"},
            {"lien": "Biologie:Extinction", "libelle": "Extinction"},
            {"lien": "Biologie:Ancêtre probable", "libelle": "Ancêtre probable"},
            {"lien": "Biologie:Géographie", "libelle": "Régions", "max": 3},
            {"sorte": "univers", "libelle": "Univers"},
        ],
    },
    # pastille de chaque univers : l'icône de sa page dans Notion (un émoji), ou une couleur CSS éventuellement
    # suivie d'un symbole (« #9b59b6 ⇄ » pour les icônes Notion « transfers » colorées). Valeur par défaut :
    # celle choisie ensuite (python -m omnipotent pastille …) l'emporte. Un sous-univers sans pastille prend
    # celle de son parent.
    # nom affiché d'un modèle (« Événement » s'affiche « Histoire », comme la base Notion) : écrit à l'import comme
    # nom de la fiche du modèle ; l'appli ne lit que ce nom (il se change avec « Modifier » sur la fiche du modèle)
    "libelles_types": {"Événement": "Histoire"},
    # famille des modèles racines (voir omnipotent/familles.py), posée à l'import ; les autres : Article
    "familles": {"Événement": "evenement", "Faction": "entite", "Personnage": "entite", "Lieu": "entite",
                 "Espèce": "entite"},
    # éléments spéciaux : modèles qui ne sont pas des fiches du monde (ils servent à le décrire). La barre de
    "types_speciaux": ["Calendrier", "Ligne temporelle", "Source"],
    # modèles cachés partout (barre de gauche et « Modèles ») : « Type » = la fiche de chaque modèle elle-même
    "types_caches": ["Type"],
    "pastilles_univers": {
        "Thanarchy": "🟣", "Divergence : Thanarchy": "#9b59b6 ⇄",
        "Eternal Crisis": "🔴", "Divergence : Eternal Crisis": "#dd2e44 ⇄",
        "Les Terres de l’Aube": "🟢", "Altercracy": "🔵", "Pseudo histoire": "🔵", "Ouroboros": "🟡",
        "Antigenesis": "⭕", "Nexus": "🌟", "<Univers karmique>": "🟤",
    },
}

TYPES_SYSTEME = ["Type", "Source", "Ligne temporelle"]


def pages_meres(pages: list[Page]) -> dict[str, str | None]:
    """Sous-pages des bases de ``sous_pages_brouillon`` -> identifiant de leur page mère (None si elle manque).

    Notion range les sous-pages d'une page « Titre <id>.md » dans un dossier « Titre » à côté d'elle ; les
    lignes d'une base intégrée sont un dossier plus bas, sans page pour ce dossier : on remonte."""
    par_chemin = {re.sub(r" ?[0-9a-f]{32}\.md$", "", p.chemin): p.notion_id for p in pages}
    meres = {}
    for p in pages:
        if p.base not in CONFIG["sous_pages_brouillon"] or not p.chemin.endswith(".md"):
            continue
        parties = p.chemin.split("/")
        if p.base in parties[:-1] and len(parties) - parties.index(p.base) > 2:
            dossier = parties[:-1]
            while len(dossier) > parties.index(p.base) + 1 and "/".join(dossier) not in par_chemin:
                dossier = dossier[:-1]
            meres[p.notion_id] = par_chemin.get("/".join(dossier))
    return meres


def modele_attendu(p: Page, sous_page: bool) -> tuple[str | None, bool]:
    """Ce que la colonne de sous-type donne à une page : (modèle nommé autrement que la valeur, ou None ; brouillon).

    Une sous-page (``pages_meres``) est un brouillon du modèle de sa base : la colonne « Type » d'une base
    intégrée n'est pas un sous-type."""
    if sous_page:
        return CONFIG["types"][p.base], True
    valeur = p.proprietes.get(CONFIG["sous_type"].get(p.base) or "", "").strip()
    if valeur in CONFIG["valeurs_brouillon"].get(p.base, ()):
        return CONFIG["types"][p.base], True
    if valeur in CONFIG["modeles_par_valeur"].get(p.base, {}):
        return CONFIG["modeles_par_valeur"][p.base][valeur][0], False
    return None, False


def oid(notion_id: str) -> str:
    return str(uuid.uuid5(ESPACE, notion_id))


def tid(code: str) -> str:
    return "type:" + code


@dataclass
class Rapport:
    objets: int = 0
    relations: int = 0
    liens_non_resolus: Counter = field(default_factory=Counter)
    ecarts_inverses: list = field(default_factory=list)
    paires_inverses: list = field(default_factory=list)
    preserves: list = field(default_factory=list)
    sources: int = 0
    sources_retirees: int = 0
    images: int = 0  # images de l'export jointes aux fiches (hors du résumé : instantané des tests)

    def markdown(self) -> str:
        r = self.resume()
        lignes = ["# Rapport d'import", "", *(f"- {k} : {v}" for k, v in r.items()), "",
                  "## Paires de colonnes inverses détectées", ""]
        lignes += [f"- {a[0]} « {a[1]} » ⇄ {b[0]} « {b[1]} »" for a, b in self.paires_inverses]
        lignes += ["", "## Liens non résolus, par colonne", ""]
        lignes += [f"- {b} « {c} » : {n}" for (b, c), n in self.liens_non_resolus.most_common()]
        lignes += ["", f"## Écarts entre les deux sens d'une paire ({len(self.ecarts_inverses)})", ""]
        lignes += [f"- {a[0]} « {a[1]} » : {s} → {c}" for a, _b, s, c in self.ecarts_inverses[:500]]
        lignes += ["", f"Images jointes aux fiches : {self.images}"]
        if self.preserves:
            lignes += ["", "## Objets modifiés dans l'appli, non réimportés", ""]
            lignes += [f"- {n}" for n in self.preserves]
        return "\n".join(lignes) + "\n"

    def resume(self) -> dict:
        return {
            "objets": self.objets, "relations": self.relations, "sources": self.sources,
            "liens_non_resolus": sum(self.liens_non_resolus.values()),
            "paires_inverses": len(self.paires_inverses), "ecarts_inverses": len(self.ecarts_inverses),
            "objets_preserves": len(self.preserves), "sources_retirees": self.sources_retirees,
        }


class Importeur:
    def __init__(self, cx: sqlite3.Connection, export: Export, date_export: str = "2026-12-12",
                 dossier_fichiers: str | Path | None = None):
        """``dossier_fichiers`` : où ranger les images de l'export (le dossier « fichiers » des données) ;
        sans lui, les images restent de simples liens dans la note, comme avant."""
        self.cx, self.export, self.date_export = cx, export, date_export
        self.dossier_fichiers = Path(dossier_fichiers) if dossier_fichiers is not None else None
        self.rapport = Rapport()

    # -- amorçage des catalogues ------------------------------------------------------------------
    def _type(self, code: str, parent: str | None = None) -> str:
        t = tid(code)
        if not self.cx.execute("SELECT 1 FROM type WHERE objet_id=?", (t,)).fetchone():
            self.cx.execute("INSERT INTO type (objet_id, code, parent_id) VALUES (?,?,?)",
                            (t, code, tid(parent) if parent else None))
            famille = None if parent else CONFIG["familles"].get(code)
            if famille and any(r[1] == "famille" for r in self.cx.execute("PRAGMA table_info(type)")):
                self.cx.execute("UPDATE type SET famille=? WHERE objet_id=?", (famille, t))  # base pas trop ancienne
            self.cx.execute("INSERT INTO objet (id, type_id) VALUES (?,?)", (t, tid("Type")))
            self.cx.execute("INSERT INTO nom (objet_id, texte) VALUES (?,?)",
                            (t, CONFIG["libelles_types"].get(code, code)))
        return t

    def _amorcer(self) -> None:
        self.cx.execute("INSERT OR IGNORE INTO type (objet_id, code) VALUES (?, 'Type')", (tid("Type"),))
        if not self.cx.execute("SELECT 1 FROM objet WHERE id=?", (tid("Type"),)).fetchone():
            self.cx.execute("INSERT INTO objet (id, type_id) VALUES (?, ?)", (tid("Type"), tid("Type")))
            self.cx.execute("INSERT INTO nom (objet_id, texte) VALUES (?, 'Type')", (tid("Type"),))
        for code in TYPES_SYSTEME[1:]:
            self._type(code)
        self._type("Page web", "Source")
        self._type("Export Notion", "Source")
        for code in CONFIG["types"].values():
            self._type(code)
        self.cx.execute("INSERT OR IGNORE INTO axe (id, code, libelle) VALUES "
                        "('axe:categories-notion', 'categories-notion', 'Catégories (Notion)'), "
                        "('axe:sorte', 'sorte', 'Sorte')")
        self.source_export = "source:export-notion-" + self.date_export
        if not self.cx.execute("SELECT 1 FROM objet WHERE id=?", (self.source_export,)).fetchone():
            self.cx.execute("INSERT INTO objet (id, type_id) VALUES (?,?)",
                            (self.source_export, tid("Export Notion")))
            self.cx.execute("INSERT INTO nom (objet_id, texte) VALUES (?,?)",
                            (self.source_export, f"Export Notion du {self.date_export}"))

    def _champ(self, type_id: str, code: str, nature: str = "texte") -> str:
        cid = f"champ:{type_id[5:]}:{code}"
        self.cx.execute("INSERT OR IGNORE INTO champ (id, type_id, code, libelle, nature) VALUES (?,?,?,?,?)",
                        (cid, type_id, code, code, nature))
        return cid

    def _terme(self, axe: str, libelle: str, objet_id: str | None = None) -> str:
        t = f"terme:{axe[4:]}:{libelle}"
        self.cx.execute("INSERT OR IGNORE INTO terme (id, axe_id, libelle, objet_id) VALUES (?,?,?,?)",
                        (t, axe, libelle, objet_id))
        return t

    # -- import -----------------------------------------------------------------------------------
    def importer(self) -> Rapport:
        cx = self.cx
        cx.execute("BEGIN")
        try:
            self._amorcer()
            # ordre fixe (par identifiant) : l'import donne le même résultat sur toute machine
            pages = sorted((p for p in self.export.pages() if p.base not in CONFIG["ignorees"]
                            and p.base in CONFIG["types"]), key=lambda p: p.notion_id)
            self.connus = {p.notion_id for p in pages}
            self.par_id = {p.notion_id: p for p in pages}
            self.preserves = self._objets_modifies_dans_l_appli()
            self.meres = pages_meres(pages)
            colonnes_relation = self._detecter_colonnes_relation(pages)
            # 1er passage : créer tous les objets nouveaux, pour que chaque lien trouve sa cible
            # même si elle est lue plus loin (catégories, relations)
            self.nouveaux = set()
            for p in pages:
                o = oid(p.notion_id)
                if not cx.execute("SELECT 1 FROM objet WHERE id=?", (o,)).fetchone():
                    cx.execute("INSERT INTO objet (id, type_id, notion_id) VALUES (?,?,?)",
                               (o, tid(CONFIG["types"][p.base]), p.notion_id))
                    self.nouveaux.add(o)
            for p in pages:
                if oid(p.notion_id) in self.preserves:
                    self.rapport.preserves.append(p.notion_id)
                    continue
                self._importer_page(p, colonnes_relation.get(p.base, set()))
            self._hierarchie_concepts(pages)
            self._relations(pages, colonnes_relation)
            self._liens_meres()
            self._sources_orphelines()
            organiser(cx, CONFIG, transaction=False)
            self._recherche()
            cx.execute("COMMIT")
        except BaseException:
            cx.execute("ROLLBACK")
            raise
        return self.rapport

    def _liens_meres(self) -> None:
        for base, colonne in CONFIG["sous_pages_brouillon"].items():
            trid = f"rel:{base}:{colonne}"
            couples = [(f, m) for f, m in sorted(self.meres.items())
                       if m and self.par_id[f].base == base and oid(f) not in self.preserves]
            if not couples:
                continue
            self.cx.execute("INSERT OR IGNORE INTO type_relation (id, code, libelle) VALUES (?,?,?)",
                            (trid, f"{base}:{colonne}", colonne))
            for fille, mere in couples:
                self.cx.execute("INSERT INTO relation (type_relation_id, source_id, cible_id, ordre) VALUES (?,?,?,0)",
                                (trid, oid(fille), oid(mere)))
                self.rapport.relations += 1

    def _existe(self, notion_id: str) -> bool:
        """Page déjà dans la base (importée avant, par un autre export) : un lien vers elle est résolu."""
        return self.cx.execute("SELECT 1 FROM objet WHERE notion_id=?", (notion_id,)).fetchone() is not None

    def _objets_modifies_dans_l_appli(self) -> set[str]:
        return {r[0] for r in self.cx.execute(
            "SELECT DISTINCT ligne_id FROM historique WHERE table_nom='objet' AND auteur != ?", (AUTEUR,))}

    def _detecter_colonnes_relation(self, pages: list[Page]) -> dict[str, set[str]]:
        """Une colonne est une relation si ses valeurs non vides contiennent des liens Notion."""
        avec, total = Counter(), Counter()
        for p in pages:
            for cle, valeur in p.proprietes.items():
                if valeur.strip() and cle != CONFIG["notes"] and cle not in CONFIG["formules"]:
                    total[(p.base, cle)] += 1
                    if extraire_ids(valeur):
                        avec[(p.base, cle)] += 1
        resultat: dict[str, set[str]] = defaultdict(set)
        for (base, cle), n in total.items():
            if avec[(base, cle)] >= 0.8 * n and cle != CONFIG["categories"]:
                resultat[base].add(cle)
        return resultat

    def _purger(self, o: str) -> None:
        for table in ("nom", "valeur", "classement", "note", "piece_jointe"):
            self.cx.execute(f"DELETE FROM {table} WHERE objet_id=?", (o,))
        self.cx.execute("DELETE FROM relation WHERE source_id=?", (o,))
        self.cx.execute("DELETE FROM citation WHERE cible_table='objet' AND cible_id=?", (o,))

    def _importer_page(self, p: Page, relations: set[str]) -> None:
        cx, o = self.cx, oid(p.notion_id)
        racine = CONFIG["types"][p.base]
        type_id = tid(racine)
        colonne_sous_type = CONFIG["sous_type"].get(p.base)
        sous_page = p.notion_id in self.meres
        modele, brouillon = modele_attendu(p, sous_page)
        if modele and modele != racine:
            parent = CONFIG["modeles_par_valeur"][p.base][p.proprietes[colonne_sous_type].strip()][1]
            type_id = self._type(modele, parent)
            if parent is None:
                racine = modele
        elif colonne_sous_type and not modele and p.proprietes.get(colonne_sous_type, "").strip():
            valeurs = [v.strip() for v in p.proprietes[colonne_sous_type].split(",") if v.strip()]
            sous = valeurs[0]
            if len(valeurs) > 1:  # sélection multiple : la première donne le type, le tout reste en champ
                self._valeur_texte_plus_tard = (colonne_sous_type, p.proprietes[colonne_sous_type].strip())
            type_id = self._type(sous if sous != racine else racine, racine if sous != racine else None)
        multiple = getattr(self, "_valeur_texte_plus_tard", None)
        self._valeur_texte_plus_tard = None
        existe = o not in self.nouveaux
        if existe:
            self._purger(o)
            cx.execute("UPDATE objet SET type_id=?, modifie_le=strftime('%Y-%m-%dT%H:%M:%SZ','now') WHERE id=?",
                       (type_id, o))
        else:
            cx.execute("UPDATE objet SET type_id=? WHERE id=?", (type_id, o))
        if brouillon:
            cx.execute("UPDATE objet SET etat_redaction='brouillon' WHERE id=?", (o,))
        cx.execute("INSERT INTO nom (objet_id, texte) VALUES (?,?)", (o, p.titre or "(sans titre)"))
        note = "\n\n".join(x for x in (p.proprietes.get(CONFIG["notes"], "").strip(), p.corps) if x)
        note = self._sources(o, note)
        note = self._images(o, p, note)
        if note:
            cx.execute("INSERT INTO note (objet_id, markdown) VALUES (?,?)", (o, note))
        cx.execute("INSERT INTO citation (source_id, cible_table, cible_id, localisation, role) "
                   "VALUES (?,?,?,?, 'provenance')", (self.source_export, "objet", o, p.notion_id))
        # catégories -> classements
        for cible in extraire_ids(p.proprietes.get(CONFIG["categories"], "")):
            titre = self.par_id[cible].titre if cible in self.par_id else None
            if titre:
                terme = self._terme("axe:categories-notion", titre, oid(cible))
                cx.execute("INSERT INTO classement (objet_id, terme_id) VALUES (?,?)", (o, terme))
            else:
                self.rapport.liens_non_resolus[(p.base, CONFIG["categories"])] += 1
        for colonne, axe in CONFIG["classements_calcules"].items():
            if p.proprietes.get(colonne, "").strip():
                terme = self._terme("axe:" + axe.lower(), p.proprietes[colonne].strip())
                cx.execute("INSERT INTO classement (objet_id, terme_id, provenance) VALUES (?,?, 'calculé')",
                           (o, terme))
        if multiple:
            cx.execute("INSERT INTO valeur (objet_id, champ_id, texte) VALUES (?,?,?)",
                       (o, self._champ(tid(racine), multiple[0]), multiple[1]))
        # dates (Histoire)
        if p.base == "Histoire":
            self._dates_evenement(o, type_id, p)
        # autres propriétés -> champs texte (ou nombre)
        ignorees = (relations | CONFIG["formules"] | set(CONFIG["classements_calcules"])
                    | {CONFIG["categories"], CONFIG["notes"], None if sous_page else colonne_sous_type, "Nom",
                       "Année 1 (365)", "Année 2 (365)", "Mois 1", "Jour 1", "Mois 2", "Jour 2"})
        for cle, valeur in p.proprietes.items():
            if cle in ignorees or not valeur.strip():
                continue
            nombre = _nombre(valeur)
            champ = self._champ(tid(racine), cle, "nombre" if nombre is not None else "texte")
            cx.execute("INSERT INTO valeur (objet_id, champ_id, texte, nombre) VALUES (?,?,?,?)",
                       (o, champ, valeur.strip(), nombre))
        cx.execute("INSERT INTO historique (auteur, table_nom, ligne_id, action, apres) VALUES (?,?,?,?,?)",
                   (AUTEUR, "objet", o, "modification" if existe else "création",
                    json.dumps({"notion_id": p.notion_id, "titre": p.titre}, ensure_ascii=False)))
        self.rapport.objets += 1

    def _dates_evenement(self, o: str, type_id: str, p: Page) -> None:
        pr = p.proprietes
        annee_brute = pr.get("Année", "")
        annees = [int(x) for x in re.findall(r"-?\d+", annee_brute)]
        for borne, cle_annee, cle_mois, cle_jour, repli in (
                ("début", "Année 1 (365)", "Mois 1", "Jour 1", annees[0] if annees else None),
                ("fin", "Année 2 (365)", "Mois 2", "Jour 2", annees[1] if len(annees) > 1 else None)):
            annee = _entier(pr.get(cle_annee)) if pr.get(cle_annee, "").strip() else repli
            if annee is None:
                continue
            mois, jour = _entier(pr.get(cle_mois)), _entier(pr.get(cle_jour))
            if jour and not mois:  # jour sans mois : la date reste à l'année, le jour est gardé tel quel
                self.cx.execute("INSERT INTO valeur (objet_id, champ_id, texte, nombre) VALUES (?,?,?,?)",
                                (o, self._champ(tid("Événement"), cle_jour, "nombre"), str(jour), jour))
            d = date_notion(annee, mois, jour)
            giga, reste = d.instant.en_paire()
            champ = self._champ(tid("Événement"), borne, "date")
            self.cx.execute("INSERT INTO valeur (objet_id, champ_id, date_giga, date_reste, date_precision) "
                            "VALUES (?,?,?,?,?)", (o, champ, giga, reste, d.precision.value))

    def _source_web(self, url: str, titre: str) -> str:
        sid = "source:" + str(uuid.uuid5(ESPACE, url))
        if not self.cx.execute("SELECT 1 FROM objet WHERE id=?", (sid,)).fetchone():
            self.cx.execute("INSERT INTO objet (id, type_id) VALUES (?,?)", (sid, tid("Page web")))
            if not titre or nom_illisible(titre, url):  # lien sans texte, ou texte = l'adresse / le site
                titre = titre_depuis_url(url)
            self.cx.execute("INSERT INTO nom (objet_id, texte) VALUES (?,?)", (sid, titre))
            self.cx.execute("INSERT INTO valeur (objet_id, champ_id, texte) VALUES (?,?,?)",
                            (sid, self._champ(tid("Source"), "url"), url))
            self.rapport.sources += 1
        return sid

    def _sources(self, o: str, note: str) -> str:
        """Sources écrites dans la note -> citations ; renvoie la note sans les entrées reconnues."""
        note, entrees = extraire_sources(note)
        rang = 0
        for e in entrees:
            rang += 1
            self.cx.execute(
                "INSERT INTO citation (source_id, cible_table, cible_id, localisation, extrait, traduction, "
                "commentaire, role, rang) VALUES (?, 'objet', ?, ?, ?, ?, ?, ?, ?)",
                (self._source_web(e.url, e.titre), o, e.url, e.extrait, e.traduction, e.commentaire, e.role, rang))
        deja = {e.url for e in entrees}
        for titre, url in liens_au_fil(note):  # liens cités au fil du texte (À revoir, Références…)
            if url in deja:
                continue
            rang += 1
            self.cx.execute(
                "INSERT INTO citation (source_id, cible_table, cible_id, localisation, commentaire, rang) "
                "VALUES (?, 'objet', ?, ?, 'cité dans la note', ?)", (self._source_web(url, titre), o, url, rang))
        return note

    def _images(self, o: str, p: Page, note: str) -> str:
        """Images de la note (« ![Capture.png](Page/Capture.png) », fichier de l'export) : rangées avec les
        données et jointes à la fiche, où elles s'affichent dans l'encart ; leur ligne quitte la note."""
        if self.dossier_fichiers is None or "![" not in note:
            return note
        dossier = posixpath.dirname(p.chemin)
        jointes = 0

        def joindre(m: re.Match) -> str:
            nonlocal jointes
            cible = unquote(m.group(2))
            if re.match(r"[a-z]+:", cible):  # adresse web : laissée telle quelle
                return m.group(0)
            nom = posixpath.normpath(posixpath.join(dossier, cible))
            try:
                contenu = self.export.lire_octets(nom)
                chemin = fichiers.ranger(self.dossier_fichiers, contenu, nom)
            except (KeyError, fichiers.ErreurFichier):
                return m.group(0)
            if not self.cx.execute("SELECT 1 FROM piece_jointe WHERE objet_id=? AND chemin=?", (o, chemin)).fetchone():
                legende = re.sub(r"\.[A-Za-z0-9]{1,5}$", "", m.group(1).strip()) or None
                self.cx.execute("INSERT INTO piece_jointe (objet_id, chemin, type_mime, legende) VALUES (?,?,?,?)",
                                (o, chemin, fichiers.type_mime(nom), legende))
                self.rapport.images += 1
            jointes += 1
            return ""
        note = IMAGE_NOTE.sub(joindre, note)
        if jointes:  # lignes laissées vides (images en retrait sous une puce) : une seule ligne vide
            note = re.sub(r"\n{3,}", "\n\n", re.sub(r"^[ \t]+$", "", note, flags=re.MULTILINE)).strip()
        return note

    def _sources_orphelines(self) -> None:
        """Pages web créées par un import précédent et plus citées par personne (adresse corrigée depuis)."""
        orphelines = [r[0] for r in self.cx.execute(
            "SELECT o.id FROM objet o WHERE o.type_id=? AND o.id LIKE 'source:%' "
            "AND NOT EXISTS (SELECT 1 FROM citation c WHERE c.source_id=o.id) "
            "AND NOT EXISTS (SELECT 1 FROM historique h WHERE h.ligne_id=o.id AND h.auteur != ?)",
            (tid("Page web"), AUTEUR))]
        for o in orphelines:
            for table in ("nom", "valeur", "classement", "note"):
                self.cx.execute(f"DELETE FROM {table} WHERE objet_id=?", (o,))
            self.cx.execute("DELETE FROM objet WHERE id=?", (o,))
        self.rapport.sources_retirees = len(orphelines)

    def _hierarchie_concepts(self, pages: list[Page]) -> None:
        for p in pages:
            if p.base != "Concepts":
                continue
            parents = extraire_ids(p.proprietes.get("élément parent", ""))
            if parents and parents[0] in self.par_id:
                enfant = self._terme("axe:categories-notion", p.titre, oid(p.notion_id))
                parent = self._terme("axe:categories-notion", self.par_id[parents[0]].titre, oid(parents[0]))
                self.cx.execute("UPDATE terme SET parent_id=? WHERE id=?", (parent, enfant))

    def _relations(self, pages: list[Page], colonnes: dict[str, set[str]]) -> None:
        liens: dict[tuple[str, str], list[tuple[str, str]]] = defaultdict(list)
        for p in pages:
            for cle in colonnes.get(p.base, ()):
                for cible in extraire_ids(p.proprietes.get(cle, "")):
                    if cible in self.connus or self._existe(cible):
                        liens[(p.base, cle)].append((p.notion_id, cible))
                    else:
                        self.rapport.liens_non_resolus[(p.base, cle)] += 1
        inverse_de = self._paires_inverses(liens)
        # un lien présent seulement du côté « esclave » est gardé, retourné, côté « maître »
        for cle_esclave, (b, c, role) in list(inverse_de.items()):
            if role == "esclave":
                liens[(b, c)] = liens[(b, c)] + [(t, s) for s, t in liens[cle_esclave]]
        for (base, cle), couples in sorted(liens.items()):
            if (base, cle) in inverse_de and inverse_de[(base, cle)][2] == "esclave":
                continue
            maitre = inverse_de.get((base, cle))
            libelle_inverse = maitre[1] if maitre else None
            symetrique = 1 if ((maitre and maitre[0] == base and maitre[1] == cle)
                               or f"{base}:{cle}" in CONFIG.get("liens_symetriques", [])) else 0
            trid = f"rel:{base}:{cle}"
            self.cx.execute(
                "INSERT OR IGNORE INTO type_relation (id, code, libelle, libelle_inverse, symetrique) "
                "VALUES (?,?,?,?,?)", (trid, f"{base}:{cle}", cle, None if symetrique else libelle_inverse,
                                       symetrique))
            if symetrique:  # un seul sens, toujours le même : du plus petit identifiant au plus grand
                couples = [(min(s, c), max(s, c)) for s, c in couples]
            vus = set()
            for ordre, (s, c) in enumerate(couples):
                if oid(s) in self.preserves or (s, c) in vus or (symetrique and (c, s) in vus):
                    continue
                vus.add((s, c))
                self.cx.execute("INSERT INTO relation (type_relation_id, source_id, cible_id, ordre) "
                                "VALUES (?,?,?,?)", (trid, oid(s), oid(c), ordre))
                self.rapport.relations += 1

    def _paires_inverses(self, liens) -> dict:
        """Associe deux colonnes quand l'une est, à 90 % au moins, l'inverse de l'autre."""
        ensembles = {k: set(v) for k, v in liens.items()}
        inverses = {k: {(c, s) for s, c in v} for k, v in ensembles.items()}
        resultat = {}
        cles = sorted(ensembles)
        for i, a in enumerate(cles):
            for b in cles[i:]:
                if a in resultat or b in resultat:
                    continue
                commun = len(ensembles[a] & inverses[b])
                if commun and commun >= 0.9 * max(len(ensembles[a]), len(ensembles[b])):
                    x, y = a, b
                    if x == y:
                        resultat[x] = (x[0], x[1], "symétrique")
                    else:
                        if y[1] in CONFIG["sens_prefere"] and x[1] not in CONFIG["sens_prefere"]:
                            x, y = y, x
                        resultat[x] = (y[0], y[1], "maître")
                        resultat[y] = (x[0], x[1], "esclave")
                    self.rapport.paires_inverses.append((x, y))
                    for s, c in ensembles[x] ^ inverses[y]:
                        self.rapport.ecarts_inverses.append((x, y, self._titre(s), self._titre(c)))
        return {k: (v[0], v[1], v[2]) for k, v in resultat.items()}

    def _titre(self, notion_id: str) -> str:
        p = self.par_id.get(notion_id)
        return f"{p.titre} ({notion_id[:8]})" if p else notion_id

    def _recherche(self) -> None:
        self.cx.execute("DELETE FROM recherche")
        self.cx.execute(
            "INSERT INTO recherche (objet_id, noms, note) "
            "SELECT o.id, (SELECT group_concat(texte, ' ') FROM nom WHERE objet_id=o.id), "
            "coalesce((SELECT markdown FROM note WHERE objet_id=o.id), '') FROM objet o")


def _entier(texte: str | None) -> int | None:
    try:
        return int(str(texte).strip().replace(" ", "").replace(" ", ""))
    except (TypeError, ValueError):
        return None


def _nombre(texte: str) -> float | None:
    t = texte.strip().replace(" ", "").replace(" ", "").replace(",", ".")
    try:
        return float(t)
    except ValueError:
        return None


IMAGE_NOTE = re.compile(r"^[ \t]*!\[([^\]\n]*)\]\(([^)\s]+)\)[ \t]*$", re.MULTILINE)


def importer(cx: sqlite3.Connection, export: Export, **kw) -> Rapport:
    return Importeur(cx, export, **kw).importer()
