# Changelog

Format : [Keep a Changelog](https://keepachangelog.com/fr/1.1.0/), versions [SemVer](https://semver.org/lang/fr/).

## [Unreleased]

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
