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
suivant ne refait que le reste. Les règles et leurs raisons sont dans `docs/DECISIONS.md`.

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

Variables d'environnement (stack Docker). **Les secrets ne vont jamais dans Git.**

| Variable | Défaut | Rôle |
|---|---|---|
| `CLASSY_KURA_URL` | — | URL MCP de Kura, ex. `https://kura.example.test/mcp` |
| `CLASSY_KURA_TOKEN` | — | jeton Kura de Classy (**secret**) |
| `CLASSY_KURA_CA_FILE` | — | PEM de la CA privée qui signe le certificat de Kura |
| `CLASSY_OLLAMA_URL` | `http://host.docker.internal:11434` | Ollama sur l'hôte |
| `CLASSY_MODEL` | `qwen3.5:4b` | modèle Ollama |
| `CLASSY_PASSES` | `3` | passages par note (vote) |
| `CLASSY_TEMPERATURE` | `0.2` | un peu au-dessus de 0 |
| `CLASSY_NUM_CTX` | `16384` | contexte fixé à chaque appel (4096 trop court pour de vraies notes, mesuré) |
| `CLASSY_SHUFFLE_CATEGORIES` | `false` | mélanger l'ordre des catégories à chaque passage (désactive le cache de préfixe) |
| `CLASSY_KEEP_ALIVE` | `10m` | durée de maintien du modèle après un appel |
| `CLASSY_THRESHOLD` | `0.66` | seuil de confiance (2 passages sur 3) |
| `CLASSY_FALLBACK_CATEGORY` | la plus sensible | catégorie de repli |
| `CLASSY_CRON` | `0 3 * * *` | planification, dans le fuseau `TZ` |
| `TZ` | `Europe/Paris` | fuseau horaire |
| `CLASSY_TELEGRAM_BOT_TOKEN` / `CLASSY_TELEGRAM_CHAT_ID` | — | alertes Telegram (**secret**) ; vide = alertes dans les logs |
| `CLASSY_PUBLIC_URL` | — | lien vers Classy dans les alertes |
| `CLASSY_GELF_HOST` / `CLASSY_GELF_PORT` | — / `12201` | Graylog (GELF UDP) ; vide = stdout seulement |

## Déployer

- **Image** : `morphe777/classy:<version>` (Docker Hub, arm64).
- **Stack** : exemple dans `install/docker-compose.yml`, variables dans `install/stack.env.example`.

1. Dossier de config sur le Docker host (`CLASSY_CONFIG_DIR`) : y mettre `ca.pem`, la CA privée qui signe
   le certificat de Kura.
2. Créer la stack dans Docker (dépôt « stacks ») avec les variables.
3. **Mot de passe de l'interface** : Docker › *Containers › classy › Console*, puis
   `classy set-password`.
4. **the reverse proxy** : proxy host vers `CLASSY_BIND_IP:4580`, en HTTPS. Le cookie de session
   exige HTTPS.

**Commandes utiles dans le conteneur** :
- `classy run` : un run tout de suite, au premier plan.
- `classy run --all` : reclasser tout.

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

```sh
uv sync
make check        # ruff + mypy + tests (faux Kura, faux LLM, horloge fixe)
make e2e          # parcours de revue dans Chromium (Playwright)
make dev          # serveur local sur le port 4580, avec .env (voir .env.example)
set -a; . ./.env; set +a; uv run pytest -m "kura_live or ollama_live"   # vrais Kura et Ollama, en lecture
```

Licence MIT.
