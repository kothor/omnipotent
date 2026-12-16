"""``Edition`` : toutes les écritures, assemblées à partir des fichiers par domaine."""

from omnipotent.edition.ecrire_catalogue import EcrireCatalogue
from omnipotent.edition.ecrire_fiches import EcrireFiches
from omnipotent.edition.ecrire_liens import EcrireLiens
from omnipotent.edition.ecrire_modeles import EcrireModeles
from omnipotent.edition.ecrire_tags import EcrireTags
from omnipotent.edition.ecrire_valeurs import EcrireValeurs
from omnipotent.edition.socle import Socle


class Edition(EcrireFiches, EcrireLiens, EcrireCatalogue, EcrireModeles, EcrireTags, EcrireValeurs, Socle):
    """Modifications d'un auteur, chacune dans une transaction, avec historique."""

