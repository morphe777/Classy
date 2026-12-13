# Changelog

Format : [Keep a Changelog](https://keepachangelog.com/fr/1.1.0/), versions [SemVer](https://semver.org/lang/fr/).

## [Unreleased]

## [1.2.0] - 2026-12-13
### Added
- Pied de page (D-32) : `Classy <version> · <commit>`, dernier run avec une coche verte ou une croix rouge discrètes, prochain run (« today », « tomorrow »… dans le fuseau réglé).
- Version cliquable : fenêtre « What's new » avec les dernières versions et un lien vers l'historique complet.
- « New version: reload » quand Classy a été mis à jour pendant que l'onglet restait ouvert (vérifié toutes les 5 min et au retour sur l'onglet).
- Un état anormal (dernier run en échec, aucune planification, Classy non configuré) s'affiche en rouge doux, avec un lien vers la page qui l'explique.

### Security
- Plus de version avant connexion : retirée de `/healthz` (qui répond `{"status": "ok"}`) et de la page de connexion ; la description OpenAPI demande une session.

## [1.1.0] - 2026-12-13
### Added
- Administration › Schedule : les crons en tableau (actif, cron, signification) ; la colonne « Meaning » lit chaque cron en clair (bibliothèque cronstrue) et signale un cron invalide avant l'enregistrement.

### Fixed
- La bulle d'aide d'un champ s'ouvre à côté de son « i », et non à l'autre bout de la ligne.
- La barre « Save » vient en dernier, après « Kura categories », avec l'espace habituel au-dessus.
- Vider un cron au milieu de la liste ne crée plus deux lignes vides.

## [1.0.0] - 2026-12-12
### Changed
- **Front séparé du back** (D-31), sur le modèle de Memento : API JSON `/api/v1` (décrite en OpenAPI) et front React (Vite, TanStack Router et Query) dans `web/`. Une seule image, un seul port : rien ne change pour le déploiement.
- Même apparence qu'en 0.5.0 (feuille de style de Kura, bleu de Classy).

### Added
- Progression du run en direct (bandeau, compteurs du menu), sans recharger la page ; à la fin du run, chaque page se met à jour.
- Administration : la barre « Save » signale les modifications non enregistrées, et le navigateur prévient avant de quitter la page ; le contexte maximum suit le modèle choisi, avant d'enregistrer ; les bulles d'aide restent dans l'écran.
- Thème changé sans recharger la page.

### Security
- Requêtes qui modifient : JSON et même origine obligatoires, en plus du cookie SameSite=Strict ; CSP `script-src 'self'`.

## [0.5.0] - 2026-12-12
### Changed
- Apparence harmonisée avec Kura : même feuille de style (couleurs bleues de Classy), mêmes tailles de texte, boutons, champs, pastilles d'état, bandeaux, cartes, tableaux et bulles d'aide.
- Accueil : tuiles et graphiques en barres de Kura ; le prochain run affiche l'heure, le jour en dessous.
- Administration sur le modèle des réglages de Kura : sommaire collant à gauche, une carte par section avec une phrase de présentation, barre « Save » collée en bas de l'écran ; les réglages de Kura sont repliés tant que Kura répond.
- Connexion et premier lancement : icône et nom centrés, comme Kura.
- Runs : « Run now » et « Reclassify all » en haut à droite de la page.

## [0.4.1] - 2026-12-12
### Changed
- Barre du haut sur le modèle de Kura : fond clair teinté de bleu (l'icône ressort), menu aligné sur le bord des blocs.
- Contenu centré, 1 300 px au plus, comme Kura ; pied de page centré.

## [0.4.0] - 2026-12-12
### Added
- Page d'accueil : tuiles (notes, à revoir, désaccords, erreurs, vitesse, dernier et prochain run), chacune vers sa page ; « Errors » mène à la liste des erreurs de la revue. Graphiques : notes par catégorie, accord des passages, vitesse et volume des derniers runs. Après connexion, Classy ouvre l'accueil.
- Trois thèmes (automatique, clair, sombre), bouton en haut à droite, gardé dans un cookie (D-30).
- Administration : un « i » sur chaque bloc et chaque réglage, avec une aide mise en forme ; la touche Tab ne s'y arrête pas.
- Modèle choisi dans la liste des modèles installés dans Ollama (taille, paramètres, quantification), lue en direct ; champ libre si Ollama ne répond pas.
- Contexte maximum du modèle affiché sous `num_ctx` ; une valeur au-dessus est refusée (D-30).

### Changed
- Barre du haut comme Kura : icône à gauche, menu au centre, thème et déconnexion à droite ; bleu de l'icône comme couleur dominante.
- Administration : blocs repliables ; Kura replié une fois joignable.
- « Send a test alert » dans le bloc Alerts ; il teste les valeurs affichées, même non enregistrées, sans les enregistrer (D-30).

## [0.3.0] - 2026-12-12
### Added
- Plusieurs planifications (crons), chacune activable par une case (D-28).

### Fixed
- Un délai dépassé par Ollama sur une note ne fait plus échouer tout le run : la note passe en erreur (motif *timeout*) et le run continue ; les notes en erreur passent en dernier au run suivant (D-29).

### Changed
- Ollama injoignable : le run finit en `incomplete` (reprise au run suivant) au lieu de `failed` (D-29).
- Icônes dans `images/` à la racine (règle de livraison) : `icon.svg` est la source, servie par l'interface ; `favicon.ico`, `apple-touch-icon.png` et `icon-512.png` en sont générés par `tools/icons/render.py`.

## [0.2.1] - 2026-12-12
### Added
- Icône de Classy (note étiquetée) : barre du haut, favicon (16, 32, 48 px), icône iPhone (180 px), PNG 512×512 (`install/icon-512.png`).
- Administration : cause précise quand Kura est injoignable (CA manquante, jeton refusé, hôte introuvable, port fermé, délai, chemin de l'URL, HTTP n), aussi écrite dans les logs (`kura check failed`, champ `cause`).

## [0.2.0] - 2026-12-12
### Changed
- Tous les réglages se font dans Administration (Kura, Ollama, modèle, classement, planification, alertes, logs), stockés en base, pris au run suivant (D-26). La stack ne garde que l'IP publiée et le dossier de la console.
- CA privée de Kura : PEM collé dans Administration au lieu d'un fichier.
- Composes en `morphe777/classy:latest` (règle de livraison) ; une version précise sert à revenir en arrière.
- Premier mot de passe sur une page de premier lancement, protégée par un code à usage unique écrit dans les logs du conteneur (D-27).

### Added
- Liste des modèles installés dans Ollama pour choisir le modèle ; bouton « Send a test alert ».
- Chaque run garde les réglages qui l'ont produit ; colonne Model dans Runs.

## [0.1.0] - 2026-12-05
### Added
- Run : index Kura, comparaison avec la base (nouvelles, modifiées, renommées, purgées), classement note par note, reprise implicite.
- Classement par Ollama : sortie structurée, N passages votés au même prompt (cache de préfixe, D-24), découpage des notes longues, consigne anti-injection ; `num_ctx` 16384.
- Matrice de décision M1-M6 ; écriture par `set_classification` (source classifier / human).
- Interface web (anglais) : file de revue, désaccords, runs (Run now, Reclassify all), Administration ; connexion par mot de passe.
- Planification cron avec reprise horaire et rattrapage ; alertes Telegram ; logs JSON + GELF sans contenu.
- Outil d'évaluation `classy eval` (précision, matrice de confusion, temps, sous-classements, précision par niveau d'accord, part du prompt en cache).
- Image Docker arm64, exemple de stack Docker, LaunchAgent Ollama.
