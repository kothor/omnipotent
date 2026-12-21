"""Conversion des liens en propriétés (PR 6 du chantier « tout devient propriété », Kothor 20/12) : écriture.

Lectures et vocabulaire : omnipotent/conversion.py."""

import json

from omnipotent import calculs, cibles, conversion, modeles, proprietes_calculees
from omnipotent.tags import tags_de_modeles


class _Apercu(Exception):
    def __init__(self, bilan: dict):
        super().__init__("aperçu")
        self.bilan = bilan


class EcrireConversion:
    def convertir_liens(self, appliquer: bool = False) -> dict:
        """Chaque lien que des fiches utilisent devient une propriété déclarée, comme dans Notion (Kothor, 20/12) :

        1. un type de lien utilisé sous plusieurs racines (Géographie : des événements et des entités) est coupé
           en un type par racine (même nom, ids des liens gardés : leurs sources et citations restent) ; règles,
           nombres, filtres, encart et valeurs des modèles de cette racine suivent ;
        2. les « interdit » écrits disparaissent (ce qui n'est pas déclaré n'est pas prévu) ; ceux de la famille
           restent (ils ne sont pas écrits) ;
        3. chaque propriété de lien (des deux côtés : lien double) est déclarée « 0 ou plus » sur le modèle le plus
           général qui couvre les fiches qui l'ont, dans leur racine, avec les modèles qu'elle vise ; deux propriétés
           d'un modèle n'ont jamais le même nom : sinon elle est déclarée plus bas (sur chaque modèle qui l'utilise),
           et un nom qui gêne encore reste à régler à la main (listé).

        Une ligne d'historique par modèle touché et par fiche dont un lien change de type. Renvoie le bilan ;
        ``appliquer`` : l'écrire (tout ou rien). Relancer ne refait rien de ce qui est déjà fait."""
        def faire() -> dict:
            bilan = {"coupes": [], "interdits": 0, "declarees": [], "plus_bas": [], "conflits": [],
                     "renommees": [], "fiches": 0, "modeles": 0, "dates": [], "bornees": [], "ou_date": [], "completees": [], "encarts_nettoyes": [], "encarts_herites": [],
                     "calculs": [], "recettes": [], "valeurs_rangees": 0, "visees": []}
            avant: dict[str, dict] = {}

            def noter(tid: str) -> None:
                if tid not in avant:
                    avant[tid] = self._etat(tid)
            nouveaux: dict[str, str] = {}  # type créé : code du type d'origine
            for tr, ps in conversion.a_couper(self.cx).items():
                for p in ps:
                    nouveaux[self._couper_lien(tr, p, noter, bilan)] = tr[len("rel:"):]
            for (tid,) in self.cx.execute("SELECT DISTINCT type_id FROM regle_lien WHERE regle='interdit'").fetchall():
                noter(tid)
            bilan["interdits"] = self.cx.execute("DELETE FROM regle_lien WHERE regle='interdit'").rowcount
            self._dates_en_debut_fin(noter, bilan)
            self._declarer_usages(nouveaux, noter, bilan)
            self._completer_debut_fin(noter, bilan)
            self._borner_debut_fin(noter, bilan)
            self._ranger_encarts(noter, bilan)
            self._calculs_en_proprietes(noter, bilan)
            self._ecrire_recettes(noter, bilan)
            self._ranger_valeurs(bilan)
            self._viser_declarees(noter, bilan)
            for tid, a in avant.items():
                apres = self._etat(tid)
                if apres != a:
                    self._historiser(tid, "modification", a, apres)
                    bilan["modeles"] += 1
            if not appliquer:
                raise _Apercu(bilan)
            return bilan
        try:
            return self._transaction(faire)
        except _Apercu as a:
            return a.bilan

    def _couper_lien(self, tr: str, part: dict, noter, bilan: dict) -> str:
        """Donne aux liens de ``part`` (une racine) un type à eux, copie de ``tr`` ; renvoie son id."""
        types = modeles._types(self.cx)
        code, libelle, inverse, sym, sans, role, axe = self.cx.execute(
            "SELECT code, libelle, libelle_inverse, symetrique, sans_reciproque, role_temps, axe_qualificatifs_id "
            "FROM type_relation WHERE id=?", (tr,)).fetchone()
        racine = types[part["racine"]]["code"]
        nouveau_code, n = f"{racine}:{libelle}", 2
        while self.cx.execute("SELECT 1 FROM type_relation WHERE code = ? COLLATE NOCASE", (nouveau_code,)).fetchone():
            nouveau_code, n = f"{racine}:{libelle} ({n})", n + 1
        nouveau = self.creer_type_relation(nouveau_code, libelle, inverse=inverse, symetrique=bool(sym),
                                           sans_reciproque=bool(sans), role=role, nom_unique=False)
        self.cx.execute("UPDATE type_relation SET axe_qualificatifs_id=? WHERE id=?", (axe, nouveau))
        # les fiches : le lien garde son id (sources, citations, dates) ; leur photo ne change pas (les liens y
        # sont rangés par nom), mais la ligne d'historique fait partir la fiche au prochain envoi
        photos = {o: self._etat(o) for o in part["fiches"]}
        for i in range(0, len(part["relations"]), 500):
            morceau = part["relations"][i:i + 500]
            self.cx.execute(f"UPDATE relation SET type_relation_id=? WHERE id IN ({','.join('?' * len(morceau))})",
                            (nouveau, *morceau))
        calcule = any(tr in chemin for chemin in calculs.chemins(self.cx).values())
        for o, photo in photos.items():
            if calcule:
                self._recalculer(calculs.concernes(self.cx, o, tr), deja_historisee=o)
                self._recalculer(calculs.concernes(self.cx, o, nouveau), deja_historisee=o)
            self._historiser(o, "modification", photo, self._etat(o) if calcule else photo)
        bilan["fiches"] += len(photos)
        # les modèles de cette racine : ce qu'ils disent de ce lien passe au nouveau type
        famille = modeles._descendance(types, part["racine"])
        place = ",".join("?" * len(famille))
        sens = "" if sym else " AND sens = 'sortant'"
        for table, col in (("regle_lien", "type_relation_id"), ("cible_lien", "type_relation_id"),
                           ("limite_propriete", "code")):
            cond = f"{col} = ? AND type_id IN ({place}){sens}" + (" AND nature = 'lien'" if col == "code" else "")
            for (tid,) in self.cx.execute(f"SELECT DISTINCT type_id FROM {table} WHERE {cond}", (tr, *famille)):
                noter(tid)
            self.cx.execute(f"UPDATE {table} SET {col} = ? WHERE {cond}", (nouveau, tr, *famille))
        cond_champ = f"lien_id = ? AND type_id IN ({place})" + ("" if sym else " AND lien_sens = 'sortant'")
        for (tid,) in self.cx.execute(f"SELECT DISTINCT type_id FROM champ WHERE {cond_champ}", (tr, *famille)):
            noter(tid)
        self.cx.execute(f"UPDATE champ SET lien_id = ? WHERE {cond_champ}", (nouveau, tr, *famille))
        for tid, texte in self.cx.execute(f"SELECT objet_id, encart FROM type WHERE objet_id IN ({place}) "
                                          "AND encart IS NOT NULL", famille).fetchall():
            # encart : la ligne de ce lien, côté fiche qui le porte
            lignes = json.loads(texte)
            change = False
            for ligne in lignes:
                if ligne.get("lien") == code:
                    ligne["lien"], change = nouveau_code, True
                if sym and ligne.get("inverse") == code:
                    ligne["inverse"], change = nouveau_code, True
            if change:
                noter(tid)
                self.cx.execute("UPDATE type SET encart=? WHERE objet_id=?",
                                (json.dumps(lignes, ensure_ascii=False), tid))
        bilan["coupes"].append({"lien": libelle, "ancien": code, "nouveau": nouveau_code, "racine": racine,
                                "liens": part["n"], "fiches": len(photos)})
        return nouveau

    def _declarer_usages(self, nouveaux: dict[str, str], noter, bilan: dict) -> None:
        """Étape 3 de ``convertir_liens`` : chaque propriété de lien utilisée est déclarée sur son modèle."""
        types = modeles._types(self.cx)
        enfants = {t: [x for x in types if types[x]["parent"] == t] for t in types}

        def dessous(t: str) -> list[str]:
            res, pile = [], [t]
            while pile:
                x = pile.pop()
                res.append(x)
                pile += enfants[x]
            return res
        declarees: dict[str, set] = {}  # modèle : propriétés de lien qu'il déclare (règle, nombre ou filtre)
        for t, tr, sens in self.cx.execute("SELECT type_id, type_relation_id, sens FROM regle_lien UNION "
                                           "SELECT type_id, code, sens FROM limite_propriete WHERE nature='lien' "
                                           "UNION SELECT type_id, type_relation_id, sens FROM cible_lien"):
            declarees.setdefault(t, set()).add((tr, sens))
        nom = lambda k: modeles.libelle_lien(self.cx, modeles.code_lien(
            self.cx.execute("SELECT code FROM type_relation WHERE id=?", (k[0],)).fetchone()[0], k[1]))
        # les noms que voit chaque modèle : champs et propriétés de lien déclarées, chez lui et ses parents
        vus: dict[str, dict[str, object]] = {t: {} for t in types}
        champs: dict[str, list[str]] = {}
        for t, code, libelle in self.cx.execute("SELECT type_id, code, libelle FROM champ WHERE objet_id IS NULL "
                                                "AND lien_id IS NULL"):  # un double type a le nom de son lien
            champs.setdefault(t, []).extend([libelle, code])
        for t in types:
            for a in modeles._ascendance(types, t):
                for n in champs.get(a, []):
                    vus[t].setdefault(cibles.simple(n), ("#champ", n))
                for k in declarees.get(a, ()):
                    vus[t].setdefault(cibles.simple(nom(k)), k)

        def libre(t: str, n: str, k: tuple) -> bool:
            return all(vus[d].get(cibles.simple(n), k) == k for d in dessous(t))

        def poser(t: str, n: str, k: tuple) -> None:
            for d in dessous(t):
                vus[d][cibles.simple(n)] = k
        memo: dict = {}
        groupes = conversion.regroupent(self.cx)
        mes_tags = tags_de_modeles(self.cx)
        usages = conversion.usages(self.cx)
        # les types d'origine d'abord (leurs noms restent), puis ceux de la coupe, qui s'adaptent ; les plus utilisés d'abord
        for k in sorted(usages, key=lambda k: (k[0] in nouveaux, -sum(usages[k].values()), k)):
            par_racine: dict[str, list[str]] = {}
            for t in usages[k]:
                if not conversion.interdit_par_famille(self.cx, t, k, memo):
                    par_racine.setdefault(conversion.racine(types, t), []).append(t)
            branches = [(haut, [t for t in ts if haut in modeles._ascendance(types, t)])
                        for _r, ts in sorted(par_racine.items()) for haut in conversion.sommets(types, groupes, ts)]
            for haut, ts in branches:
                if any(k in declarees.get(a, ()) for a in modeles._ascendance(types, haut)):
                    poser(haut, nom(k), k)
                    continue  # déjà déclarée là ou plus haut
                n = nom(k)
                lieux, gene = self._ou_declarer(types, declarees, ts, haut, n, k, libre)
                if gene and k[0] in nouveaux:  # un type créé par la coupe : on peut changer son nom
                    n2 = self._renommer(k, nouveaux[k[0]], n, lambda essai, ts=ts, haut=haut, k=k: not self._ou_declarer(
                        types, declarees, ts, haut, essai, k, libre)[1], bilan)
                    if n2 != n:
                        n = n2
                        lieux, gene = self._ou_declarer(types, declarees, ts, haut, n, k, libre)
                if lieux != [haut]:
                    for t in gene:
                        autre = vus[t].get(cibles.simple(n))
                        bilan["conflits"].append({"modele": types[t]["code"], "nom": n, "lien": k[0][4:], "avec": (
                            autre[1] if autre and autre[0] == "#champ" else nom(autre) if autre else "")})
                    if lieux:
                        bilan["plus_bas"].append({"nom": n, "au_lieu_de": types[haut]["code"],
                                                  "modeles": [types[t]["code"] for t in lieux]})
                for t in lieux:
                    noter(t)
                    self._ecrire_regle(t, k, "facultatif")
                    declarees.setdefault(t, set()).add(k)
                    poser(t, n, k)
                    self._viser(types, groupes, t, k, conversion.autre_cote(self.cx, k, dessous(t)), mes_tags)
                    bilan["declarees"].append({"modele": types[t]["code"], "nom": n, "sens": k[1]})

    def _dates_en_debut_fin(self, noter, bilan: dict) -> None:
        """Début et fin d'une Entité (Kothor, 20/12) : les vieilles cases de date « début » et « fin » d'un modèle de la
        famille Entité (Événement prolongé, Période : la famille les interdit) deviennent le « ou date » de sa
        propriété Début ou Fin (le lien de ce rôle que ses fiches utilisent, déclaré sur lui) : les dates tapées
        restent, et la frise les lit comme le début ou la fin."""
        from omnipotent import familles, speciales
        types = modeles._types(self.cx)
        usages = conversion.usages(self.cx)
        roles_ = speciales.roles(self.cx)
        for cid, tid, code, nature in self.cx.execute(
                "SELECT id, type_id, code, nature FROM champ WHERE objet_id IS NULL AND lien_id IS NULL "
                "AND code IN ('début', 'fin')").fetchall():
            role = "debut" if code == "début" else "fin"
            if (nature != "date" or tid not in types
                    or role not in speciales.ROLES_IMPOSES.get(familles.famille(self.cx, tid), ())):
                continue
            dessous = set(modeles._descendance(types, tid))
            liens = {tr for (tr, sens), par in usages.items()
                     if sens == "sortant" and roles_.get(tr) == role and dessous & set(par)}
            if len(liens) != 1:
                continue
            tr = liens.pop()
            noter(tid)
            if modeles._effective(types, modeles._regles_propres(self.cx), tid, (tr, "sortant"))[1] is None:
                self._ecrire_regle(tid, (tr, "sortant"), "facultatif")
            self.cx.execute("UPDATE champ SET lien_id = ?, lien_sens = 'sortant' WHERE id = ?", (tr, cid))
            bilan["dates"].append({"modele": types[tid]["code"], "champ": code, "lien": tr[len("rel:"):]})

    def _completer_debut_fin(self, noter, bilan: dict) -> None:
        """Tous les modèles d'Entité héritent d'un début et d'une fin (Kothor, 20/12 : « Espèce hérite d'Entité ») :
        chaque branche (Lieu…) qui n'en déclare pas encore reçoit le sien, « Début » ou « Fin », à renommer ; le lien
        de ce rôle qu'un de ses sous-modèles déclare déjà (Fin du lieu sur Terre émergée) remonte sur elle."""
        from omnipotent import familles, speciales
        types = modeles._types(self.cx)
        groupes = conversion.regroupent(self.cx)
        mes_tags = tags_de_modeles(self.cx)
        roles_ = speciales.roles(self.cx)
        evenement = next((t for t, x in types.items() if x["parent"] is None
                          and familles.famille(self.cx, t) == "evenement"), None)
        for b, x in types.items():
            racine = conversion.racine(types, b)
            if b in groupes or not (x["parent"] == racine and racine in groupes or x["parent"] is None):
                continue
            for role in speciales.ROLES_IMPOSES.get(familles.famille(self.cx, b), ()):
                propres = modeles._regles_propres(self.cx)
                dessous = modeles._descendance(types, b)
                declares = [(t, tr) for t in dessous for (tr, sens), regle in propres.get(t, {}).items()
                            if sens == "sortant" and regle != "interdit" and roles_.get(tr) == role]
                declares += [(t, tr) for t, tr in self.cx.execute(  # « 0 ou 1 » : une simple limite le déclare
                    f"SELECT type_id, code FROM limite_propriete WHERE nature = 'lien' AND sens = 'sortant' AND "
                    f"type_id IN ({','.join('?' * len(dessous))})", dessous) if roles_.get(tr) == role]
                if any(t == b for t, _ in declares):
                    continue
                noter(b)
                if declares:  # déclaré plus bas : il remonte (les sous-modèles en héritent)
                    tr = declares[0][1]
                    t0 = declares[0][0]  # sa case « ou date » monte avec lui (ses valeurs gardent leur case)
                    self.cx.execute("UPDATE champ SET type_id = ? WHERE type_id = ? AND lien_id = ? AND "
                                    "lien_sens = 'sortant' AND objet_id IS NULL", (b, t0, tr))
                else:
                    nom = speciales.PAR_ROLE[role]["libelle"]
                    tr = self.creer_type_relation(self._code_de_lien(x["code"], nom), nom,
                                                  inverse=f"{nom} de {x['code']}", role=role, nom_unique=False)
                    roles_[tr] = role
                    if evenement in mes_tags:
                        self.cx.execute("INSERT OR IGNORE INTO cible_lien (type_id, type_relation_id, sens, terme_id) "
                                        "VALUES (?,?,?,?)", (b, tr, "sortant", mes_tags[evenement]))
                self._ecrire_regle(b, (tr, "sortant"), "facultatif")
                bilan["completees"].append({"modele": x["code"], "lien": tr[len("rel:"):]})

    def _ranger_encarts(self, noter, bilan: dict) -> None:
        """L'encart ne garde que des propriétés (Kothor, 20/12) : les tags (Sorte, Forme) et l'univers (toujours en tête,
        à part) en sortent ; un encart devenu la copie exacte de celui dont il hériterait redevient hérité."""
        import json
        types = modeles._types(self.cx)
        effectif: dict[str, list | None] = {}
        for tid in sorted(types, key=lambda t: len(modeles._ascendance(types, t))):  # les parents d'abord
            propre = modeles.encart_propre(self.cx, tid)
            parent = types[tid]["parent"]
            herite = effectif.get(parent) if parent else None
            if propre is None:
                effectif[tid] = herite
                continue
            net = [e for e in propre if not modeles.hors_encart(e)]
            if parent and herite is not None and net == herite:
                noter(tid)
                self.cx.execute("UPDATE type SET encart = NULL WHERE objet_id = ?", (tid,))
                bilan["encarts_herites"].append(types[tid]["code"])
            elif net != propre:
                noter(tid)
                self.cx.execute("UPDATE type SET encart = ? WHERE objet_id = ?", (json.dumps(net, ensure_ascii=False), tid))
                bilan["encarts_nettoyes"].append(types[tid]["code"])
            effectif[tid] = net

    def _calculs_en_proprietes(self, noter, bilan: dict) -> None:
        """Les lignes calculées d'un encart deviennent des propriétés calculées du modèle (Kothor, 20/12, PR 8) : la
        Durée d'une faction, l'Âge à la mort d'un personnage, la Date d'un événement ou d'une période, sous le nom de
        leur ligne ; une ligne calculée que l'appli ne connaît plus (« Modèle ») sort de l'encart."""
        types = modeles._types(self.cx)
        for tid in sorted(types, key=lambda t: len(modeles._ascendance(types, t))):  # les parents d'abord
            propre = modeles.encart_propre(self.cx, tid)
            if not propre:
                continue
            garde = []
            for e in propre:
                calcul = e.get("sorte") if not modeles.hors_encart(e) else None
                if calcul and calcul not in modeles.LIGNES_CALCULEES:
                    continue
                garde.append(e)
                if calcul and calcul not in proprietes_calculees.effectives(self.cx, tid):
                    noter(tid)
                    nom = e.get("libelle") or modeles.LIGNES_CALCULEES[calcul]
                    self.cx.execute("INSERT INTO propriete_calculee (type_id, calcul, libelle) VALUES (?,?,?)",
                                    (tid, calcul, nom))
                    bilan["calculs"].append({"modele": types[tid]["code"], "nom": nom})
            if garde != propre:
                noter(tid)
                self.cx.execute("UPDATE type SET encart = ? WHERE objet_id = ?",
                                (json.dumps(garde, ensure_ascii=False), tid))

    def _ecrire_recettes(self, noter, bilan: dict) -> None:
        """Les calculs d'avant les recettes (Âge à la mort, Durée, Date : colonne vide) reçoivent leur recette écrite
        (Kothor, 21/12) : « Écart en années » ou « De … à … », de Début à Fin ; le calcul ne change pas."""
        types = modeles._types(self.cx)
        for tid, code, libelle in self.cx.execute("SELECT type_id, calcul, libelle FROM propriete_calculee WHERE "
                                                  "recette IS NULL ORDER BY type_id, calcul").fetchall():
            if code not in proprietes_calculees.D_ORIGINE:
                continue
            noter(tid)
            self.cx.execute("UPDATE propriete_calculee SET recette = ?, entrees = ? WHERE type_id = ? AND calcul = ?",
                            (proprietes_calculees.D_ORIGINE[code], json.dumps(proprietes_calculees.DEBUT_FIN),
                             tid, code))
            bilan["recettes"].append({"modele": types[tid]["code"], "nom": libelle,
                                      "recette": proprietes_calculees.RECETTES[proprietes_calculees.D_ORIGINE[code]]})

    def _ranger_valeurs(self, bilan: dict) -> None:
        """Une valeur rangée dans le champ d'un autre modèle (fiche changée de modèle : la date d'une Réforme agraire
        dans le champ « début » d'Événement) passe dans le champ du même code de son propre modèle (« Début ou
        date » d'Événement prolongé) : la frise et les calculs la lisent comme son début."""
        types = modeles._types(self.cx)
        champs: dict[tuple[str, str], str] = {}
        for cid, tid, code in self.cx.execute("SELECT id, type_id, code FROM champ WHERE objet_id IS NULL"):
            champs[(tid, code)] = cid
        for vid, o, tid, code, chez in self.cx.execute(
                "SELECT v.id, o.id, o.type_id, c.code, c.type_id FROM valeur v JOIN champ c ON c.id = v.champ_id "
                "JOIN objet o ON o.id = v.objet_id WHERE c.objet_id IS NULL AND o.type_id IS NOT NULL").fetchall():
            haut = modeles._ascendance(types, tid) if tid in types else []
            if chez in haut:
                continue
            cid = next((champs[(t, code)] for t in haut if (t, code) in champs), None)
            if cid:
                self.cx.execute("UPDATE valeur SET champ_id = ? WHERE id = ?", (cid, vid))
                bilan["valeurs_rangees"] += 1

    def _borner_debut_fin(self, noter, bilan: dict) -> None:
        """Le début et la fin d'une Entité valent au plus 1 (la spéciale imposée par la famille)."""
        from omnipotent import doubles, familles, speciales
        types = modeles._types(self.cx)
        roles_ = speciales.roles(self.cx)
        limites = modeles._limites_propres(self.cx)
        for tid, tr in self.cx.execute("SELECT type_id, type_relation_id FROM regle_lien WHERE sens = 'sortant' "
                                       "AND regle != 'interdit' UNION SELECT type_id, code FROM limite_propriete "
                                       "WHERE nature = 'lien' AND sens = 'sortant'").fetchall():
            if tid not in types or roles_.get(tr) not in speciales.ROLES_IMPOSES.get(familles.famille(self.cx, tid), ()):
                continue
            k = (tr, "sortant")
            haut = modeles._ascendance(types, tid)
            if k not in doubles.du_modele(self.cx, haut):  # un événement ou une date (Kothor, 20/12)
                noter(tid)
                self._ajouter_valeur(types[tid]["code"], tid, modeles.code_lien(
                    self.cx.execute("SELECT code FROM type_relation WHERE id=?", (tr,)).fetchone()[0], "sortant"), "date")
                bilan["ou_date"].append({"modele": types[tid]["code"], "lien": tr[len("rel:"):]})
            cap = modeles.limite_imposee(types, limites, tid, k)[0]
            if limites.get(tid, {}).get(k) == 1 or cap == 1:
                continue
            noter(tid)
            self.cx.execute("INSERT INTO limite_propriete (type_id, nature, code, sens, maximum) VALUES (?,?,?,?,1) "
                            "ON CONFLICT (type_id, nature, code, sens) DO UPDATE SET maximum = 1",
                            (tid, "lien", tr, "sortant"))
            limites.setdefault(tid, {})[k] = 1
            bilan["bornees"].append({"modele": types[tid]["code"], "lien": tr[len("rel:"):]})

    @staticmethod
    def _ou_declarer(types: dict, declarees: dict, ts: list[str], haut: str, n: str, k: tuple, libre):
        """(modèles où déclarer la propriété, modèles où son nom gêne). ``haut`` si le nom y est libre ; sinon, pour
        chaque modèle qui l'utilise, le plus haut modèle au-dessus de lui (sous ``haut``) où il est libre."""
        if libre(haut, n, k):
            return [haut], []
        lieux, gene = [], []
        for t in ts:
            chemin = modeles._ascendance(types, t)
            if any(k in declarees.get(a, ()) for a in chemin):
                continue
            chemin = chemin[:chemin.index(haut)]
            if not libre(t, n, k):
                gene.append(t)
                continue
            x = t
            for a in chemin[1:]:
                if not libre(a, n, k):
                    break
                x = a
            lieux.append(x)
        lieux = list(dict.fromkeys(lieux))
        return [t for t in lieux if not any(a in lieux for a in modeles._ascendance(types, t)[1:])], gene

    def _viser_declarees(self, noter, bilan: dict) -> None:
        """Une propriété « fiches » déclarée sans modèle visé (Espèce sur Personnage, déclarée avant la conversion) :
        elle vise le modèle des fiches qu'elle relie déjà (Kothor, 21/12 : plus rien de « déduit des fiches »)."""
        types = modeles._types(self.cx)
        groupes, mes_tags = conversion.regroupent(self.cx), tags_de_modeles(self.cx)
        for tid, tr, sens in self.cx.execute("SELECT type_id, type_relation_id, sens FROM regle_lien WHERE regle <> "
                                             "'interdit' ORDER BY type_id, type_relation_id, sens").fetchall():
            k = (tr, sens)
            if cibles.effectif(types, cibles.propres(self.cx), tid, k)[0]:
                continue
            vises = conversion.autre_cote(self.cx, k, modeles._descendance(types, tid))
            if not vises:
                continue
            noter(tid)
            self._viser(types, groupes, tid, k, vises, mes_tags)
            if cibles.effectif(types, cibles.propres(self.cx), tid, k)[0]:
                bilan["visees"].append({"modele": types[tid]["code"], "nom": modeles.libelle_lien(
                    self.cx, modeles.code_lien(self.cx.execute("SELECT code FROM type_relation WHERE id=?",
                                                               (tr,)).fetchone()[0], sens))})

    def _viser(self, types: dict, groupes: set[str], tid: str, k: tuple, vises: dict[str, int],
               mes_tags: dict[str, str]) -> None:
        """Les modèles que la propriété vise (comme Notion) : le plus petit ancêtre des modèles des fiches liées, par
        racine ; rien si un filtre s'applique déjà (posé plus haut)."""
        if cibles.effectif(types, cibles.propres(self.cx), tid, k)[0]:
            return
        par_racine: dict[str, list[str]] = {}
        for t in vises:
            par_racine.setdefault(conversion.racine(types, t), []).append(t)
        for ts in par_racine.values():
            for haut in conversion.sommets(types, groupes, ts):
                if haut not in mes_tags:
                    continue
                self.cx.execute("INSERT OR IGNORE INTO cible_lien (type_id, type_relation_id, sens, terme_id) "
                                "VALUES (?,?,?,?)", (tid, *k, mes_tags[haut]))

    def _renommer(self, k: tuple, ancien: str, nom: str, convient, bilan: dict) -> str:
        """Un type créé par la coupe dont le nom gêne (``convient`` : le nom essayé ne gêne nulle part) : côté fiche qui le porte, le nom complet du type
        d'origine (« Factions (événements) ») ; en face, « <nom> de » ; sinon « … (racine) »."""
        tr, sens = k
        libelle = self.cx.execute("SELECT libelle FROM type_relation WHERE id=?", (tr,)).fetchone()[0]
        racine = tr[len("rel:"):].split(":")[0]
        queue = ancien.split(":", 1)[-1]
        essais = ([queue] if cibles.simple(queue) != cibles.simple(nom) else []) if sens == "sortant" else \
            [f"{libelle} de", f"{libelle} de ({racine})"]
        colonne = "libelle" if sens == "sortant" else "libelle_inverse"
        for essai in [*essais, f"{nom} ({racine})"]:
            if convient(essai):
                self.cx.execute(f"UPDATE type_relation SET {colonne}=? WHERE id=?", (essai, tr))
                bilan["renommees"].append({"lien": tr[len("rel:"):], "avant": nom, "apres": essai})
                return essai
        return nom
