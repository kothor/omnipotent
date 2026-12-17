# Installer omnipotent sur le PC

Tout se passe dans **un seul dossier dédié**. Il contiendra deux sous-dossiers, côte à côte :
`omnipotent` (le programme) et `omnipotent-donnees` (la base, en fichiers texte).

Durée : environ 15 minutes, dont la plupart en téléchargements. Rien n'est payant.

## Une seule fois : l'installation (Windows)

1. **Installer Git** depuis https://git-scm.com/downloads (bouton « Windows »). Garder toutes les options par défaut.
2. **Installer Python** avec le « Python install manager », depuis https://www.python.org/downloads/ (ou le
   Microsoft Store, application « Python Install Manager »). Garder les options par défaut. Python lui-même
   s'installe tout seul la première fois qu'on s'en sert.
3. **Créer le dossier dédié** à la racine d'un disque interne, par exemple `D:\omnipotent-projet` (ou
   `C:\omnipotent-projet`). Éviter « Documents » et le Bureau, souvent synchronisés par OneDrive, qui essaierait
   de copier les 64 000 fichiers en ligne. Place nécessaire : environ 1 Go.
4. **Récupérer le programme.** Ouvrir ce dossier dans l'Explorateur, cliquer dans la barre d'adresse en haut,
   taper `cmd` puis Entrée : une fenêtre noire s'ouvre dans le dossier. Y taper :

   ```
   git clone https://github.com/kothor/omnipotent.git
   ```

   La première fois, une fenêtre GitHub demande de se connecter (les dépôts sont privés) : choisir
   « Sign in with your browser » et accepter.
5. **Lancer l'installation** : dans le dossier `omnipotent`, double-cliquer sur `installer-windows.bat`.
   Il prépare Python, télécharge les données (environ 250 Mo) et construit la base. À la fin :
   « Installation terminée ». Compter 10 à 15 minutes en tout : sous Windows, l'antivirus examine chacun des
   64 000 petits fichiers, ce qui rend l'étape 4 (construction de la base) bien plus longue que les
   30 secondes affichées. Le long avertissement « BuildBackendWarning » de l'étape 2 est normal.

Si Windows affiche « Windows a protégé votre ordinateur » sur un fichier `.bat` : « Informations
complémentaires », puis « Exécuter quand même » (ces fichiers viennent du dépôt, on peut les lire dans le Bloc-notes).

## À chaque fois : travailler

1. Double-cliquer sur le raccourci **omnipotent** (avec le logo) du bureau, ou sur `omnipotent\omnipotent.bat`.
   Le raccourci est créé tout seul au premier lancement (dans le dossier d'omnipotent et sur le bureau) ;
   s'il a disparu, le recréer avec `.venv\Scripts\python.exe -m omnipotent raccourci`. Une fenêtre noire met le programme à jour en quelques
   secondes, puis disparaît, et l'interface s'ouvre dans le navigateur (http://127.0.0.1:8765). Elle affiche
   la **récupération** des changements faits dans le cloud, avec sa progression : seules les fiches modifiées
   sont relues, c'est donc rapide sauf après un gros changement (un réimport par exemple).
2. Travailler dans le navigateur. Les changements sont **synchronisés automatiquement** toutes les 3 minutes
   (envoyés vers le cloud, et ceux du cloud récupérés), avec un message qui liste les fiches changées.
   Le bouton **Synchroniser** le fait tout de suite. En haut : « ✓ Synchronisé à … » ou
   « ● Changements pas encore synchronisés ».
3. Bouton **Quitter** (en haut à droite) pour arrêter. S'il reste des changements pas synchronisés, il propose
   « Synchroniser puis quitter ».
   Relancer alors que le programme tourne déjà ouvre simplement un nouvel onglet. Si le code a été mis à
   jour entre-temps, l'ancienne version est d'abord arrêtée (après sa synchronisation en cours, rien n'est
   perdu) et la nouvelle prend sa place ; un onglet resté ouvert se recharge tout seul.

Tout se fait seul. Seule précaution : ne pas modifier la même
fiche sur le PC et dans le cloud en même temps ; si ça arrive, rien n'est perdu : un message « Conflit »
s'affiche, et il suffit de demander à Claude.

## Copies de sauvegarde

Chaque jour, au premier lancement, omnipotent fait une **copie datée** de toutes les fiches (avec les catalogues,
l'historique et les images) : un fichier zip d'environ 90 Mo, rangé dans le dossier `omnipotent-copies`, à côté
de `omnipotent` et `omnipotent-donnees`. On garde les 6 dernières quotidiennes plus une par semaine sur les 4 semaines d'avant,
les 5 dernières faites à la demande et les 5 dernières faites avant une restauration : 20 au plus (environ
1,9 Go). Dès qu'une copie est faite, la plus ancienne de la même sorte est effacée.

Dans la barre de gauche, **💾 Copies de sauvegarde** : la liste des copies, le bouton « Faire une copie
maintenant », et « Restaurer » à côté de chaque copie. Restaurer remet **toutes** les fiches dans l'état de la
copie, puis l'envoie au cloud comme un changement normal. L'état actuel est copié juste avant : pour annuler une
restauration, restaurer cette copie-là (raison « avant la restauration… »).

## Tests : environnement de test, essayer une PR avant de la fusionner

Bouton **🧪 Tests** en haut. **Ouvrir un environnement de test** ouvre la version actuelle d'omnipotent sur une
copie de ta base, sans PR : pour essayer quelque chose sans risque (bandeau « Environnement de test », puis
« Fermer le test et revenir »). Pour une PR :

1. Dans le panneau **Tests**, la liste des PR ouvertes s'affiche (numéro et titre).
2. **Essayer** à côté de la PR voulue. omnipotent télécharge son code et recopie ta base (quelques secondes
   à une minute), puis ouvre la version d'essai dans le même onglet. Un **bandeau jaune** le rappelle :
   tout ce que tu y modifies reste dans la copie, rien n'est synchronisé ni envoyé.
3. **Fermer l'essai et revenir** (dans le bandeau) : l'essai s'arrête, la copie est effacée, et tu reviens à
   la version normale. Si la PR te plaît, tu la fusionnes ensuite sur GitHub ; au lancement suivant,
   omnipotent se met à jour avec elle.

## Depuis le cloud (sans le PC)

Demander à Claude dans le projet : il récupère les mêmes données, fait les changements avec la ligne de commande
(`python -m omnipotent …`, voir le README) et les envoie. Au retour sur le PC, le lanceur les récupère.

## Mac ou Linux

Installer Git et Python 3.12 ou plus récent, puis dans un terminal, depuis le dossier dédié :

```
git clone https://github.com/kothor/omnipotent.git
git clone https://github.com/kothor/omnipotent-donnees.git
cd omnipotent
python3 -m venv .venv && .venv/bin/pip install -e .
.venv/bin/python -m omnipotent recuperer
.venv/bin/python -m omnipotent interface
```

## En cas de souci

- « git n'est pas reconnu » ou « Python n'est pas installé » : refaire l'étape 1 ou 2, puis fermer et rouvrir la fenêtre.
- La récupération échoue : le message s'affiche en rouge dans l'interface, qui reste utilisable sur la version
  locale. Copier le message à Claude.
- Rien ne s'ouvre : le fichier `omnipotent.log` (dans le dossier du programme) contient l'explication ; le
  copier à Claude.
- Le port 8765 est déjà pris : `".venv\Scripts\python.exe" -m omnipotent interface --port 8766`.
