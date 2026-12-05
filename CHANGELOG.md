# Changelog

Format : [Keep a Changelog](https://keepachangelog.com/fr/1.1.0/), versions [SemVer](https://semver.org/lang/fr/).

## [Unreleased]

## [0.1.0] - non publiée
### Added
- Run : index Kura, comparaison avec la base (nouvelles, modifiées, renommées, purgées), classement note par note, reprise implicite.
- Classement par Ollama : sortie structurée, N passages votés, ordre des catégories mélangé, découpage des notes longues, consigne anti-injection.
- Matrice de décision M1-M6 ; écriture par `set_classification` (source classifier / human).
- Interface web (anglais) : file de revue, désaccords, runs (Run now, Reclassify all), Administration ; connexion par mot de passe.
- Planification cron avec reprise horaire et rattrapage ; alertes Telegram ; logs JSON + GELF sans contenu.
- Outil d'évaluation `classy eval` (précision, matrice de confusion, temps, sous-classements).
- Image Docker arm64, exemple de stack Docker, LaunchAgent Ollama.
