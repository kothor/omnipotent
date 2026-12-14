"""Les gros fichiers d'omnipotent restent découpés par domaine (moins de conflits entre PR menées en parallèle) :
commandes dans omnipotent/commandes/, lecture et écritures dans omnipotent/edition/, rien de changé pour qui
les utilise (``from omnipotent import edition as ed`` ; ``python -m omnipotent …``)."""

import argparse
from pathlib import Path

from omnipotent import edition as ed

CODE = Path(__file__).resolve().parent.parent / "omnipotent"
PLAFOND = 1200  # lignes : au-delà, découper le fichier par domaine


def test_aucun_fichier_de_code_trop_long():
    trop = {str(f.relative_to(CODE)): n for f in CODE.rglob("*.py")
            if (n := len(f.read_text(encoding="utf-8").splitlines())) > PLAFOND}
    assert not trop, f"à découper par domaine : {trop}"


def test_chaque_commande_dans_un_seul_domaine():
    from omnipotent import commandes

    assert Path(commandes.__file__).parent == CODE / "commandes"
    vues = [c for d in commandes.DOMAINES for c in d.COMMANDES] + sorted(commandes.COMMANDES_MASSE)
    assert len(vues) == len(set(vues))
    p = argparse.ArgumentParser()
    commandes.ajouter_commandes(p.add_subparsers(dest="commande"))
    declarees = set(p._subparsers._group_actions[0].choices)
    assert declarees == set(vues)
    assert commandes.MODIFIENT - {"pastille"} <= commandes.COMMANDES_EDITION


def test_edition_assemblee_par_domaine():
    from omnipotent.edition import ecrire_catalogue, ecrire_fiches, ecrire_liens, ecrire_modeles, socle

    for partie in (ecrire_fiches.EcrireFiches, ecrire_liens.EcrireLiens, ecrire_catalogue.EcrireCatalogue,
                   ecrire_modeles.EcrireModeles, socle.Socle):
        assert issubclass(ed.Edition, partie)
    for nom in ("creer", "modifier", "lier", "delier", "retyper", "creer_terme", "limiter", "_transaction"):
        assert callable(getattr(ed.Edition, nom))
    # l'ancien accès reste : ed.fiche, ed.resoudre, ed.ErreurEdition…
    for nom in ed.__all__:
        assert hasattr(ed, nom), nom
