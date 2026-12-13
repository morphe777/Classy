# Classy

Classy pose la catégorie de sensibilité des notes d'un vault Obsidian servi par
Kura, avec un LLM **100 % local** (Ollama). Il lit les notes
et écrit le classement **uniquement par les outils MCP de Kura**. Le contenu des notes ne va nulle part
ailleurs qu'à Ollama, et n'apparaît jamais dans les logs ni dans les alertes.

## Fonctionnement

À chaque run (planifié la nuit, ou bouton *Run now* / *Reclassify all*), un seul à la fois :

1. **Index** : catégories (`list_categories`) et index complet des notes (`list_notes_index`).
2. **Comparaison** avec la base locale. On classe une note nouvelle, modifiée (hash), non classée,
   d'une catégorie remplacée, ou en erreur au run précédent. Même hash sous un autre chemin = renommage,
   sans appel au LLM. Une note disparue est purgée de la base.
3. **Classement**, note par note : N passages (3 par défaut) avec le même prompt (consignes, catégories
   dans l'ordre du catalogue, puis la note), que le cache de préfixe d'Ollama sert sans le relire ; seul le
   tirage varie. Vote : confiance = part des passages d'accord. Note trop longue : découpée, niveau le plus
   élevé gardé.
4. **Décision** :

| Situation | Classy écrit ? | Statut |
|---|---|---|
| Classement humain | jamais | désaccord si la proposition diffère |
| Pas de catégorie | la proposition si confiance ≥ seuil, sinon la catégorie de repli | revue si repli |
| Proposition plus sensible | oui, toujours | revue si confiance basse |
| Même niveau, autre catégorie | si confiance ≥ seuil | revue sinon |
| Proposition moins sensible | jamais | revue |
| Contenu mixte | inchangé | revue (« à découper ») |

5. **Résumé** et **alerte Telegram** s'il y a du nouveau (chemins et compteurs seulement).

La reprise après une coupure est implicite : chaque note est enregistrée dès qu'elle est traitée, le run
suivant ne refait que le reste. Une note pour laquelle Ollama dépasse le délai passe en erreur et le run
continue ; les notes en erreur sont retentées en dernier au run suivant. Ollama arrêté : le run s'arrête en
`incomplete` et reprend au suivant. Les règles et leurs raisons sont dans `docs/DECISIONS.md`.

## Interface

- **Accueil** : notes, à revoir, désaccords, erreurs (lien vers la liste à corriger), vitesse (s/note, notes/heure), dernier et prochain run ; graphiques des catégories, de l'accord des passages, de la vitesse et du volume des derniers runs.
- **Review**, **Disagreements**, **Runs**, **Administration**.
- Thème automatique, clair ou sombre : bouton en haut à droite.

## Prérequis côté Kura

- Kura **0.6.1** ou plus (outils `list_notes_index` et `set_classification` ; la 0.6.0 laisse l'empreinte vide dans l'index après la migration, contournement : `kura index rebuild`).
- Un jeton dédié à Classy, avec un rôle qui n'a que la capacité **Classement**. Kura lui donne la lecture
  de toutes les catégories et de « Non classée », rien d'autre (Kura refuse un rôle ou un jeton mixte).
- Quotas du jeton : un run coûte environ 1 lecture + au plus 1 écriture par note à classer, plus
  l'index. Avec 2 000 requêtes par jour, un *Reclassify all* d'un gros vault s'arrête en
  `incomplete` et se termine aux runs suivants. Pour aller plus vite, relever le quota du jeton.

## Installer Ollama en natif sur le Docker host

Ollama tourne **hors Docker** : Docker Desktop pour Mac n'a pas accès au GPU (Metal).

1. **Installer** : `brew install ollama`
   ([formule Homebrew](https://formulae.brew.sh/formula/ollama)).
2. **Service au démarrage, avec ses réglages** : copier `install/ollama/local.ollama.plist` dans
   `~/Library/LaunchAgents/`, puis :
   ```sh
   launchctl bootstrap gui/$(id -u) ~/Library/LaunchAgents/local.ollama.plist
   curl -s http://127.0.0.1:11434/api/version
   ```
   Le fichier fixe `OLLAMA_NUM_PARALLEL=1` (une requête à la fois),
   `OLLAMA_MAX_LOADED_MODELS=1` et `OLLAMA_KEEP_ALIVE`.
   - Variables documentées dans la [FAQ Ollama](https://docs.ollama.com/faq).
   - `launchctl setenv` (méthode de la FAQ pour l'app) ne survit pas à un redémarrage ; le
     LaunchAgent, si.
   - Ne pas lancer en plus l'app Ollama ni `brew services start ollama` : ils prendraient le même port.
   - Un LaunchAgent démarre à l'ouverture de session. Docker Desktop en a déjà besoin : garder
     l'ouverture de session automatique.
3. **Télécharger les modèles** :
   ```sh
   ollama pull qwen3.5:4b
   ollama pull qwen3.5:9b   # optionnel, pour comparer avec l'outil d'évaluation
   ```
   Tailles indiquées par la [bibliothèque Ollama](https://ollama.com/library/qwen3.5/tags) :
   ~3,3-4 Go (4b) et ~6,6-7,6 Go (9b).
4. **Vérifier depuis un conteneur** que l'hôte est joignable :
   ```sh
   docker run --rm curlimages/curl -s http://host.docker.internal:11434/api/version
   ```
   - En cas d'échec : passer `OLLAMA_HOST` à `0.0.0.0:11434` dans le plist, puis recharger le service
     (`launchctl bootout gui/$(id -u)/local.ollama`, puis `launchctl bootstrap` comme au point 2).
   - **Filtrer alors le port 11434 avec pf** : Ollama n'a aucune authentification.

**Mémoire (16 Go partagés)** :
- Classy fixe `num_ctx` à chaque appel (16 384 par défaut) et `keep_alive` (10 min) : le modèle se
  décharge peu après le run de nuit.
- Le 9b tient, mais laisse moins de marge aux autres conteneurs pendant le run.

## Configuration

**Tout se règle dans Classy › Administration** (D-26). Les réglages sont stockés dans la base (volume
`/data`) et s'appliquent au run suivant ; la planification et les logs, tout de suite.

| Groupe | Réglages |
|---|---|
| Kura | URL MCP, jeton de Classy (**secret** : jamais réaffiché), CA privée (PEM collé) |
| Ollama | URL (`http://host.docker.internal:11434` par défaut), modèle (liste lue en direct dans Ollama, avec taille et quantification), passages (3), température (0.2), `num_ctx` (16 384, plafonné au maximum du modèle), `keep_alive` (10m), délai par appel, mélange des catégories |
| Classement | seuil de confiance (0.66 = 2 passages sur 3), catégorie de repli (la plus sensible par défaut) |
| Planification | jusqu'à 10 crons, chacun avec sa case « actif » (`0 3 * * *` par défaut), fuseau horaire (`Europe/Paris`) |
| Alertes | Telegram : jeton du bot (**secret**) et chat id, bouton « Send a test alert » (teste les valeurs affichées, sans enregistrer) ; URL publique de Classy |
| Logs | Graylog (GELF UDP, hôte et port), niveau |

Chaque réglage a son aide (bouton « i »). Les blocs se replient ; Kura l'est dès qu'il répond.

Chaque run garde les réglages qui l'ont produit (modèle, passages…), visibles dans *Runs*.
Tant que Kura n'est pas réglé, aucun run ne part et l'interface ouvre Administration.

Seules variables d'environnement, lues au démarrage : `CLASSY_DATA_DIR` (`/data`), `CLASSY_HOST`,
`CLASSY_PORT` (`8080`), `CLASSY_SECURE_COOKIES` (`true`, `false` seulement pour `make dev`). Leurs valeurs par défaut conviennent au conteneur.

## Déployer

- **Image** : `morphe777/classy:latest` (Docker Hub, arm64), aussi taguée par version pour revenir en arrière.
- **Stack** : exemple dans `install/docker-compose.yml`, variables dans `install/stack.env.example`
  (`CLASSY_BIND_IP`, `CLASSY_CONFIG_DIR`).

1. Créer la stack dans Docker (dépôt « stacks ») avec ces deux variables.
2. **Mot de passe, au premier lancement** (D-27) : Docker › *Containers › classy › Logs*, copier le
   code de la ligne `first launch` (`setup_code`), ouvrir Classy, saisir le code et le mot de passe.
   Le code ne sert qu'une fois ; il change à chaque redémarrage tant qu'aucun mot de passe n'existe.
3. **Administration** : URL et jeton de Kura, CA privée, puis vérifier « reachable » pour Kura et Ollama.
4. **the reverse proxy** : proxy host vers `CLASSY_BIND_IP:4580`, en HTTPS. Le cookie de session
   exige HTTPS.

**Commandes utiles dans le conteneur** :
- `classy run` : un run tout de suite, au premier plan.
- `classy run --all` : reclasser tout.
- `classy set-password` : remplacer un mot de passe oublié.

## Outil d'évaluation

Il compare des modèles sur un fichier de référence que vous remplissez à la main. Il n'écrit rien dans
Kura. Il lit chaque note une fois, ce qui compte dans le quota du jeton.

1. **Fichier CSV** `path,category`, une note par ligne. Les lignes en `#` sont ignorées. Exemple :
   ```csv
   path,category
   Notes/Bilan sanguin.md,Health
   Notes/Docker.md,Technical
   ```
   Le placer dans le dossier de config (monté en `/config`).
2. **Lancer**, dans la console du conteneur :
   ```sh
   classy eval --ref /config/ref.csv --models qwen3.5:4b,qwen3.5:9b --json /data/eval.json
   ```
3. **Lire la sortie**, par modèle :
   - précision ;
   - matrice de confusion (attendu × proposé) ;
   - temps moyen par note ;
   - précision par niveau d'accord des passages (le vote est-il informatif ?) et part du prompt lue en cache ;
   - surtout **UNDER-classified** : le nombre de notes classées **moins sensibles** que l'attendu, et
     leurs chemins. C'est l'erreur qui expose une note : c'est la métrique qui compte.

   Le résumé final trie les modèles par ce nombre.

## Développer

Architecture (D-31), sur le modèle de Memento : **le front ne parle qu'à l'API**.

| Partie | Où | Techno |
|---|---|---|
| Back : moteur, planificateur, API JSON `/api/v1` (décrite en OpenAPI : `/api/v1/openapi.json`, après connexion) | `src/classy` | Python 3.12, FastAPI |
| Front : les pages | `web/` | React 19, Vite, TanStack Router et Query, CSS de Kura (couleur de Classy) |

Une seule image : le front est construit pendant la création de l'image, puis servi par le même processus.

```sh
uv sync
make check        # back : ruff + mypy + tests (faux Kura, faux LLM, horloge fixe) ; front : biome + tsc
make e2e          # parcours dans Chromium (Playwright), front construit d'abord
make dev          # front construit puis serveur local sur le port 4580, réglages dans ./data/dev
pnpm -C web dev   # front avec rechargement à chaud sur 4581 (appels /api envoyés au 4580)
set -a; . ./.env; set +a; uv run pytest -m "kura_live or ollama_live"   # vrais Kura et Ollama, en lecture (.env.example)
```

Licence MIT.
