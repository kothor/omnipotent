"""``Edition`` : toutes les écritures, assemblées à partir des fichiers par domaine."""

from omnipotent.edition.ecrire_calculs import EcrireCalculs
from omnipotent.edition.ecrire_catalogue import EcrireCatalogue
from omnipotent.edition.ecrire_certitudes import EcrireCertitudes
from omnipotent.edition.ecrire_choix import EcrireChoix
from omnipotent.edition.ecrire_citations import EcrireCitations
from omnipotent.edition.ecrire_conversion import EcrireConversion
from omnipotent.edition.ecrire_descendre import EcrireDescendre
from omnipotent.edition.ecrire_fiches import EcrireFiches
from omnipotent.edition.ecrire_hierarchie import EcrireHierarchie
from omnipotent.edition.ecrire_liens import EcrireLiens
from omnipotent.edition.ecrire_modeles import EcrireModeles
from omnipotent.edition.ecrire_proprietes import EcrireProprietes
from omnipotent.edition.ecrire_proprietes_fiche import EcrireProprietesFiche
from omnipotent.edition.ecrire_remonter import EcrireRemonter
from omnipotent.edition.ecrire_tags import EcrireTags
from omnipotent.edition.ecrire_textes_sources import EcrireTextesSources
from omnipotent.edition.socle import Socle


class Edition(EcrireFiches, EcrireLiens, EcrireCitations, EcrireCatalogue, EcrireModeles, EcrireProprietes, EcrireProprietesFiche,
              EcrireTags, EcrireConversion, EcrireChoix, EcrireCalculs, EcrireRemonter, EcrireDescendre, EcrireTextesSources, EcrireHierarchie,
              EcrireCertitudes, Socle):
    """Modifications d'un auteur, chacune dans une transaction, avec historique."""

