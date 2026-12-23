"""Ranger les anciennes notes en sujets : ``modifier [filtre] --ranger-sujets``.

Chaque ligne « • Pouvoir : … » d'une note devient un sujet « ## Pouvoir » (voir ``sujets.py``). Rien d'autre ne change :
ni le texte, ni ses renvois. Une note sans ces étiquettes, ou qui a déjà des titres avant elles, est laissée telle quelle."""

from omnipotent import sujets
from omnipotent.edition import Edition, ErreurEdition
from omnipotent.edition import citations as cit
from omnipotent.masse import Bilan, Filtre, _executer, _Fiches


def ranger_sujets(e: Edition, filtre: Filtre | None = None, appliquer: bool = False) -> Bilan:
    cx = e.cx
    b = Bilan("ranger-sujets", "étiquettes « • … : » devenues des sujets", appliquer)
    cond, params = filtre.condition(cx, e) if filtre and not filtre.vide() else ("o.supprime_le IS NULL", [])

    def travail(_: _Fiches) -> None:
        for o, note in cx.execute(f"SELECT o.id, n.markdown FROM objet o JOIN note n ON n.objet_id = o.id WHERE {cond} "
                                  "AND instr(n.markdown, '•') > 0 ORDER BY o.id", params).fetchall():
            nouvelle, titres = sujets.etiquettes_en_sujets(note)
            if not titres:
                continue
            if cit.REPERE.findall(nouvelle) != cit.REPERE.findall(note):
                raise ErreurEdition(f"renvois perdus sur la fiche {o} : rien n'est écrit")
            b.noter(cx, o, "sujets : " + ", ".join(titres))
            b.compte += len(titres)
            if appliquer:  # photo réduite (seule la note change), comme ``ranger_citations``
                e._ecrire_note(o, nouvelle)
                e._historiser(o, "modification", {"note": note}, {"note": nouvelle})

    _executer(e, appliquer, travail)
    return b
