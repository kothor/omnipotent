"""Lecture et édition de la base, pour la ligne de commande (et plus tard l'interface).

Toute modification passe par ``Edition`` : elle se fait dans une transaction, met à jour la
recherche plein texte et laisse une ligne d'historique (auteur, avant, après) sur l'objet.
Un objet ainsi modifié n'est plus écrasé par un nouvel import Notion.

Rien n'est codé en dur : types, champs, axes, termes et types de relations sont lus dans les
catalogues de la base. Ce module refuse ce qui n'y figure pas, sauf demande explicite
(``creer_champ``).

Rangement (un fichier par domaine, pour que deux changements en parallèle touchent rarement le même) :
lecture dans ``commun`` (références, types), ``univers``, ``recherche``, ``catalogue``, ``lecture`` (une
fiche, son encart, son texte) et ``changements`` (corbeille, historique) ; écriture dans ``Edition``
(``ecriture``), assemblée à partir de ``socle`` (transaction, historique, outils internes),
``ecrire_fiches``, ``ecrire_liens``, ``ecrire_catalogue`` et ``ecrire_modeles``. Tout se lit encore
depuis ``omnipotent.edition`` (``ed.fiche``, ``ed.Edition``…).
"""

from omnipotent.edition.catalogue import (
    _cibles_par_type_relation,
    libelle_famille,
    libelles_types,
    lister_champs,
    lister_termes,
    lister_types,
    lister_types_relation,
    reciproques,
    types_relation_proposes,
)
from omnipotent.edition.certitudes import introductions, lister_certitudes, sujets_par_certitude
from omnipotent.edition.changements import (
    AUTEURS_MACHINE,
    apercus,
    corbeille,
    derniers_changements,
    historique,
    resumer_changement,
)
from omnipotent.edition.commun import (
    ESPACE,
    ETATS,
    INCHANGE,
    INVERSE,
    MAINTENANT,
    NATURE_BOOLEEN,
    NATURES_CHAMP,
    ROLES_TEMPS,
    SANS_UNIVERS,
    STATUTS,
    ErreurEdition,
    _code_racine,
    _nom_ou_id,
    _nombre,
    _sans_accents,
    _sous_types,
    _type_existe,
    ascendance,
    nom_principal,
    resoudre,
    resoudre_type,
    type_de,
)
from omnipotent.edition.ecrire_citations import ROLES as ROLES_CITATION
from omnipotent.edition.ecriture import Edition
from omnipotent.edition.frise import frise, frise_a_montrer
from omnipotent.edition.lecture import (
    DATE_DANS_LE_NOM,
    ENCART_PLAFOND,
    ID_NOTION_NU,
    LISTE_LONGUE,
    _cle_date,
    _date_champ,
    _date_effective,
    _date_parts,
    _detailler,
    _lieux,
    _valeur_affichee,
    duree_en_annees,
    encart,
    fiche,
    fiche_en_texte,
    fiches_du_fichier,
    fichiers_joints,
    jeu_de_donnees,
    jeux_de_donnees,
    note_affichee,
    texte_duree,
)
from omnipotent.edition.recherche import (
    CANDIDATS_RECHERCHE,
    chercher,
    chercher_termes,
    fiche_au_hasard,
    lister,
)
from omnipotent.edition.univers import (
    PASTILLE,
    _terme_univers,
    condition_univers,
    lister_univers,
    pastilles_univers,
    poser_pastille,
    univers_precis,
)

__all__ = [
    "AUTEURS_MACHINE",
    "CANDIDATS_RECHERCHE",
    "DATE_DANS_LE_NOM",
    "ENCART_PLAFOND",
    "ESPACE",
    "ETATS",
    "ID_NOTION_NU",
    "INCHANGE",
    "INVERSE",
    "LISTE_LONGUE",
    "MAINTENANT",
    "NATURES_CHAMP",
    "NATURE_BOOLEEN",
    "PASTILLE",
    "ROLES_CITATION",
    "ROLES_TEMPS",
    "SANS_UNIVERS",
    "STATUTS",
    "Edition",
    "ErreurEdition",
    "_cibles_par_type_relation",
    "_cle_date",
    "_code_racine",
    "_date_champ",
    "_date_effective",
    "_date_parts",
    "_detailler",
    "_lieux",
    "_nom_ou_id",
    "_nombre",
    "_sans_accents",
    "_sous_types",
    "_terme_univers",
    "_type_existe",
    "_valeur_affichee",
    "apercus",
    "ascendance",
    "chercher",
    "chercher_termes",
    "condition_univers",
    "corbeille",
    "derniers_changements",
    "duree_en_annees",
    "encart",
    "fiche",
    "fiche_au_hasard",
    "fiche_en_texte",
    "fiches_du_fichier",
    "fichiers_joints",
    "frise",
    "frise_a_montrer",
    "historique",
    "introductions",
    "jeu_de_donnees",
    "jeux_de_donnees",
    "libelle_famille",
    "libelles_types",
    "lister",
    "lister_certitudes",
    "lister_champs",
    "lister_termes",
    "lister_types",
    "lister_types_relation",
    "lister_univers",
    "nom_principal",
    "note_affichee",
    "pastilles_univers",
    "poser_pastille",
    "reciproques",
    "resoudre",
    "resoudre_type",
    "resumer_changement",
    "sujets_par_certitude",
    "texte_duree",
    "type_de",
    "types_relation_proposes",
    "univers_precis",
]
