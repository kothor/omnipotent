# Application locale (hors Notion) : périmètre du MVP

Proposition du 10/12/2026, validée par Kothor le même jour. Point de départ : sa liste de fonctionnalités à long terme. La liste d'actions viendra après validation.

## Principe d'architecture (dès la v1)

- Les données vivent dans une base SQLite locale, et tout passe par une API locale (un petit serveur sur le PC).
- L'interface de la v1 est une page web ouverte dans le navigateur, qui parle à cette API.
- Plus tard, le site, l'appli mobile et l'IA locale (« Claudine ») se branchent sur la même API, sans refaire le cœur.
- Le schéma prévoit dès le départ des valeurs datées (une propriété peut avoir une date de début et de fin), même si la v1 ne les affiche pas encore : c'est ce qui rendra possibles les sliders temporels et l'espace-temps.
- Code sur un dépôt GitHub privé, pour pouvoir continuer depuis le cloud.

## Tout est un objet (principe validé le 11/12)

- **Une seule table d'objets** : univers, ligne temporelle, personnage, faction, culture, lieu, événement, article, calendrier, horloge… sont tous des objets, avec un identifiant stable, un type, des noms, un état de rédaction et un statut canonique.
- **L'arbre des types** dit ce qu'est chaque objet ; **chaque type déclare ses champs** (texte, nombre, date, séries chiffrées, axes de tags) et ses sous-types en héritent.
- **Tout ce qui relie** passe par des tables de jointure génériques entre n'importe quels objets : relations, successions, perceptions, « s'applique à » des articles, appartenance aux lignes et univers, classements sur les axes, verdicts.
- **Les catalogues** (types, champs, types de relations et leurs qualificatifs, axes et vocabulaires) sont eux aussi des données, modifiables sans toucher au code.
- **Garde-fous** :
  - intégrité : l'API refuse ce que le catalogue n'autorise pas (un champ non déclaré pour ce type, une relation entre types non admis, une valeur hors vocabulaire), et les contrôles le vérifient aussi sur l'existant ;
  - performances : index sur le type, les dates, les deux bouts de chaque relation et les axes ; recherche plein texte FTS5 ; si une requête fréquente devient lente, une table de lecture calculée (vue matérialisée) que l'on régénère ;
  - les TNR couvrent ces règles, pour qu'une évolution du catalogue ne casse rien sans qu'on le voie.

## Fondations du schéma (validées le 11/12)

Ces champs existent dans le schéma dès la v1 ; l'interface complète peut venir plus tard.

1. **Identifiant stable** pour chaque fiche, distinct du titre et de l'ID Notion (l'ID Notion est gardé à part, pour l'import).
2. **Relations typées et datées** : chaque lien a un type (membre de, dirigeant de, allié de…) et peut avoir une date de début et de fin.
3. **Noms multiples** : nom principal, alias, noms datés et noms par langue.
4. **Source et degré de certitude** par fait (valeur, lien, date).
5. **Statut canonique** de chaque fiche ou fait : réel, canon de l'univers, hypothèse, prédiction. (Le brouillon est un état de rédaction à part, voir « Brouillons ».)
6. **Historique des modifications** avec l'auteur (Kothor, Claude, Claudine), la date et la possibilité d'annuler.
7. **Migrations de schéma** : scripts numérotés appliqués au démarrage, couverts par les TNR.
8. **Pièces jointes et images** stockées hors de la base, dans un dossier de fichiers ; la base ne garde que leur chemin.

En v1, l'interface montre l'identifiant, le type et les dates des relations, les noms, le statut et l'historique en lecture ; la saisie fine des sources, de la certitude et l'annulation depuis l'écran viennent en v2.

## Compléments validés le 11/12

- **Successions d'entités (v1)** : relations typées « devient », « fusionne avec », « se scinde en », « succède à », datées, et possibles d'une ligne temporelle ou d'un univers à l'autre. Une entité peut appartenir à plusieurs lignes ou univers à la fois.
- **Champs modulaires par type (v1)** : chaque type déclare ses champs, ses données chiffrées (séries datées avec unité et source) et ses axes de tags ; les sous-types en héritent. Une culture n'a pas les mêmes champs qu'une guerre. C'est la même mécanique que les règles par type de la catégorisation.
- **Visibilité (v1, simple champ)** : privé, partageable, public, pour le futur site.
- **Transition depuis Notion (v1)** : l'import se relance sans doublons (chaque fiche garde son ID Notion), et il n'écrase jamais ce qui a été modifié dans l'appli (l'historique dit qui a modifié quoi) ; les conflits sont listés dans un rapport.
- **Point de vue interne (piste, non figée)** : un fait peut porter un champ « selon » : vide, c'est la vérité de l'univers ; rempli, c'est ce qu'en dit une faction, un personnage ou une source interne (croyance, propagande). Le champ est prévu dans le schéma, l'usage sera décidé plus tard.
- **Géographie (plus tard)** : formes datées des territoires (GeoJSON), comme les images. Rien en v1, mais le schéma ne la bloque pas (une forme sera un fichier joint daté).

## Relations et perceptions (ajout du 11/12)

**Relations entre éléments** (factions, personnages, cultures…), dans une seule table :
- source, cible, **type**, dates de début et de fin, et si besoin l'événement qui ouvre ou ferme la relation (règle « même événement » de relations.md) ;
- chaque type est déclaré dans un catalogue : son nom inverse (« Scission de » / « Scissions »), s'il est symétrique (alliance, « Membres ») ou orienté (loyauté, mentorat), et les types d'éléments qu'il accepte des deux côtés ;
- **aucune échelle codée en dur** : chaque type de relation déclare dans le catalogue ses propres qualificatifs, de nature différente selon le type (une alliance : défensive, commerciale, dynastique… ; une parenté : père, cousin, adoption… ; une loyauté : ses propres termes). Ces qualificatifs sont des vocabulaires contrôlés, modifiables sans toucher au code, comme les champs par type ;
- source, certitude, statut canonique et champ « selon », comme tout fait.
- Le catalogue reprend tel quel les relations de relations.md (Hérite de, Scission de, Intégration dans, Interlude, parent / sous-élément, Membres), puis ajoute alliance, rivalité, loyauté, parenté, mentorat, emploi, etc. Une relation asymétrique se saisit en deux relations orientées (A loyal à B ne dit rien de B envers A).

**Perceptions** : comment un personnage, une faction ou une culture voit un autre élément (technologie, personnage, faction, religion, événement…) :
- porteur, objet, dates, une **nature** de perception (religieuse, morale, utilitaire, esthétique, politique… : vocabulaire libre et extensible), des **qualificatifs** propres à cette nature et déclarés dans un catalogue, sans échelle numérique imposée, une **justification** en texte, une source ;
- une perception évolue en ajoutant une nouvelle ligne datée : on garde la trajectoire (l'Église et l'imprimerie, une culture et le nucléaire).
- **Lien avec « selon »** : la perception dit ce que X *pense* ou *ressent* de Y ; le champ « selon » dit ce que X *affirme comme fait* (une croyance, une propagande). Les deux ensemble forment le point de vue interne d'un élément, à côté de la vérité de l'univers.
- En v1 : les deux tables dans le schéma, l'affichage sur la fiche (relations et perceptions, entrantes et sortantes), la saisie simple. En v2 : graphes de relations, courbes d'évolution d'une perception, agrégats (comment une culture voit une technologie au fil du temps).

## Brouillons (ajout du 11/12, les deux sens)

- **Fiches en brouillon** : chaque fiche a un état de rédaction (brouillon, à relire, validée), distinct du statut canonique (on peut avoir une hypothèse validée, ou un fait réel encore en brouillon). Les brouillons sont exclus par défaut des vues, des exports et du futur site, et visibles dans une vue « Mes brouillons ».
- **Modifications en brouillon (propositions)** : un lot de changements sur une ou plusieurs fiches existantes, pas encore appliqué. Il a un auteur (Kothor, Claude, Claudine, ou l'import Notion en cas de conflit), une description, et se lit comme un avant/après. On l'accepte ou on le refuse ; accepté, il est appliqué et inscrit dans l'historique avec son auteur. Par défaut, ce que proposent Claude et Claudine passe par là.
- En v1 : l'état de rédaction complet ; les propositions dans le schéma, avec un écran simple qui les liste, montre l'avant/après et permet d'accepter ou refuser un lot entier. En v2 : accepter ou refuser changement par changement, retoucher une proposition avant de l'accepter.

## Gestion des sources (détail, 12/12)

- **Les sources sont des objets** de type « Source », avec des sous-types déclarés : ouvrage, article, page web, jeu de données (Archigos, COW, Cliopatria…), entité Wikidata, page Notion d'origine, et aussi **sources internes à un univers** (chronique, archive, témoignage fictifs), qui rejoignent le champ « selon ».
- **Une citation relie une source à un fait** : la valeur d'un champ, une date, une relation, une perception, un classement ou l'existence même d'un objet. Elle porte : où chercher dans la source (page, URL, QID, ligne du jeu de données), un extrait éventuel, la date de consultation, un **degré de certitude** (vocabulaire déclaré dans le catalogue, pas codé en dur) et un rôle (confirme, contredit, nuance).
- Plusieurs sources par fait : les contradictions restent visibles au lieu d'être écrasées.
- **À l'import** : chaque fait importé cite la page Notion d'origine (export du 10/12), et les sources déjà présentes dans Notion (propriété Source, QID Wikidata, jeux de données) deviennent des objets Source reliés.
- Requêtes utiles : faits sans source, faits à une seule source, faits contredits, tout ce qui vient d'une source donnée.
- En v1 (avant le 23/12) : le schéma, la reprise à l'import, et l'ajout de sources par l'outil en ligne de commande (pour que Claude source ce qu'il écrit depuis le cloud) ; affichage des sources sur la fiche. En v2 : saisie confortable dans l'interface, écran des contradictions.

## Catégorisation robuste (exigence du 11/12, au cœur du schéma v1)

- **Le type** dit ce qu'est une fiche (Événement > Guerre > Guerre civile ; Scène > Scène d'action). Chaque fiche a un seul type, dans un arbre.
- **Les axes de classement** sont indépendants du type et chacun a son vocabulaire : Univers, Champ, Portée, Appartenance, Sorte, domaine des inventions, type anthropologique des cultures… On peut en créer d'autres sans toucher au code. Un axe peut autoriser une ou plusieurs valeurs par fiche.
- **Vocabulaires contrôlés et hiérarchiques** : chaque valeur a une définition, un parent éventuel et des synonymes. Filtrer sur « Énergie » inclut ses sous-valeurs. Renommer ou fusionner deux valeurs ne casse aucun lien. Fini les tags hors règle : un nouveau terme est proposé, puis validé.
- **Provenance** : chaque classement est marqué manuel ou calculé (comme la Sorte calculée et la Sorte manuelle d'aujourd'hui), et le manuel l'emporte.
- **Classement daté** si besoin : une organisation peut changer de nature au fil du temps (s'appuie sur les valeurs datées).
- **Règles par type** : quels axes sont obligatoires ou permis pour chaque type, ce qui alimente les contrôles.
- En v1 : le schéma complet, l'attribution et le filtrage avec sous-valeurs ; l'import reprend les Catégories et la Sorte de Notion. En v2 : écran de gestion des vocabulaires, fusions, statistiques par axe.

## Ce que le schéma prévoit dès la v1 pour les articles

- Les articles sont des fiches comme les autres (une base « Articles »), donc consultables, éditables et exportables dès la v1.
- Un lien « s'applique à » relie un article à un univers, une ligne, une histoire, un type ou une fiche précise.
- Les **types sont hiérarchiques** (Scène > Scène d'action ; Événement > Guerre…), et les fiches ont un parent (univers > ligne > histoire > élément). C'est ce qui permet de calculer tous les articles hérités.
- Une table de **verdicts** : élément, article, version de l'article, verdict, justification, vérificateur (Claude, Claudine, Kothor), date. Quand un article change, les verdicts liés repassent « à revérifier ».

## Le temps (décidé dans le schéma dès la v1)

- Une date est stockée en **secondes**, l'unité physique, qui ne suppose ni jour, ni mois, ni planète. Pour dépasser la limite d'un seul nombre (environ 292 milliards d'années), elle est stockée en deux entiers : des milliards d'années et des secondes restantes. La portée devient pratiquement illimitée, et le tri reste simple.
- Chaque date porte sa **précision** (jour, mois, année, siècle, million d'années…), ce qui règle aussi les dates imprécises actuelles.
- Chaque date porte son **horloge** : celle de sa ligne temporelle ou de son univers. Les **calendriers** ne sont que des façons de saisir et d'afficher ce nombre. Un calendrier se définit librement : une origine, puis une suite d'unités de durées quelconques (« rotation », « cycle de 37 rotations », « âge »…), régulières ou réglées par une formule. Le grégorien n'est qu'un calendrier parmi d'autres.
- Le **temps relatif** se gère par des correspondances entre horloges (par exemple « 1 an ici = 3 ans là-bas », ou une table de points pour un voyage près de la vitesse de la lumière).
- En v1 : le stockage, la précision et le calendrier grégorien. Plusieurs calendriers et le temps relatif viennent plus tard, sans changer le schéma.

## Indispensable à la v1 (MVP)

1. **Récupération depuis Notion** : import de l'export « Markdown & CSV » (bases, propriétés, notes), avec reconstruction des relations à partir du texte exporté, et un rapport des liens non retrouvés.
2. **Consultation** : liste de chaque base (Histoire, Factions, Cultures, Géographie, Personnages…), fiche avec ses propriétés, sa note en Markdown, ses liens cliquables et ses rétroliens.
3. **Édition** : propriétés, tags, relations et notes Markdown, avec création et suppression de fiches.
4. **Recherche et vues** : recherche plein texte, filtres et tris, vues enregistrées (l'équivalent des vues Notion).
5. **Catégorisation** : types hiérarchiques et axes de classement à vocabulaire contrôlé (voir plus haut), filtrage avec sous-valeurs.
6. **Univers et embranchements** : filtre par univers, et dès le schéma, des « lignes temporelles » : chacune a une ligne parente et une date de divergence (ex. Thanarchy part de la ligne réelle le 11/01/2015). Une ligne hérite de tout ce que sa parente contient avant la divergence, puis a ses propres fiches. En v1 : rattacher chaque fiche à une ou plusieurs lignes ou univers (le lien n'est pas exclusif : un empire peut traverser plusieurs univers ou temporalités), et afficher une ligne avec ce dont elle hérite. Sans encore la hiérarchie cosmique.
7. **Champs calculés essentiels** : la Sorte et les quelques formules dont le travail quotidien dépend, recodées.
8. **Exports** : CSV par base ou par vue, et Markdown par fiche.
9. **Sauvegarde** : copie automatique de la base, pour ne rien perdre.

## Ensuite (v2)

- **Articles et vérification de conformité** (proposé le 11/12) : des articles (règles, conventions) rattachés à un univers, une ligne temporelle, une histoire, un type ou un élément. Un élément doit respecter ses propres articles et tous ceux hérités du dessus (une scène d'action respecte les articles sur les scènes en général, et ceux de son univers). Un rapport de conformité liste pour chaque élément les articles respectés ou non, avec la justification. Au début, c'est Claude qui vérifie ; plus tard, Claudine.

- Toutes les formules de vérification recodées en une page « Contrôles ».
- Graphiques (comptages par sorte, par période…).
- Frise chronologique simple avec slider de dates (premier pas vers l'espace-temps).
- Ticketing : en v1, la base « Faire » est importée comme une base ordinaire ; un vrai suivi (statuts, priorités) vient ici.
- Connexion à internet pour des requêtes (Wikidata, Wikipédia) depuis l'appli.
- Images placeholder sur les fiches.
- Site web en lecture seule, branché sur l'API.

## Plus tard

- Géographie : formes datées des territoires (GeoJSON) et cartes.
- Calendriers multiples (saisie et affichage), horloges relatives entre univers et pour les voyageurs.
- Divergences avancées : modifier dans une ligne une fiche héritée sans toucher l'originale, comparer deux lignes côte à côte, assistant pour créer une divergence.

- IA locale « Claudine » pour les manipulations simples.
- Appli mobile connectée.
- Multivers, Univers, Galaxie, Système, Planète, « Bizarrerie », avec assistant de création et liens temporels entre univers.
- Espace-temps en 3D avec déplacement dans le temps et propriétés qui changent.
- Moteur de prédiction matérialiste.
- Notion gardé seulement pour les jeux.

## Ce que le MVP laisse volontairement de côté

L'IA, le mobile, le site, la 3D et le moteur : chacun est un chantier en soi. Le MVP doit d'abord prouver qu'on peut travailler sur la base aussi bien qu'avec Notion, sans Notion.
