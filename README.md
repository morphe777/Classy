# Classy

Classy sets the sensitivity category of the notes of an Obsidian vault served by Kura, with a
**100 % local** LLM (Ollama). It reads the notes and writes their category **only through Kura's MCP
tools**. Note contents go nowhere but Ollama, and never appear in the logs or in the alerts.

## How it works

At each run (scheduled at night, or the *Run now* / *Reclassify all* buttons), one at a time:

1. **Index**: categories (`list_categories`) and the full index of notes (`list_notes_index`).
2. **Comparison** with the local database. A note is classified when it is new, changed (hash),
   unclassified, in a replaced category, or in error at the previous run. Same hash under another path =
   rename, without calling the LLM. A note that is gone is purged from the database.
3. **Classification**, note by note: N passes (3 by default) with the same prompt (instructions,
   categories in catalogue order, then the note), which Ollama's prefix cache serves without reading it
   again; only the sampling varies. Vote: confidence = share of passes that agree. A note too long is
   split, and the highest level is kept.
4. **Decision**:

| Situation | Does Classy write? | Status |
|---|---|---|
| Human classification | never | disagreement if the proposal differs |
| No category | the proposal if confidence ≥ threshold, else the fallback category | review if fallback |
| More sensitive proposal | yes, always | review if confidence is low |
| Same level, other category | if confidence ≥ threshold | review otherwise |
| Less sensitive proposal | never | review |
| Mixed content | unchanged | review ("to split") |

5. **Summary** and **Telegram alert** when there is something new (paths and counts only).

Resuming after a stop is implicit: each note is saved as soon as it is processed, and the next run only
does the rest. A note for which Ollama times out goes to error and the run goes on; notes in error are
retried last at the next run that reads the whole list. Ollama stopped: the run ends `incomplete` and resumes at the next one.

Scheduled runs can be frequent (every minute):
- a scheduled run first asks Kura what changed in the last hour (`list_changes`); same answer as at the last full
  read, and that read is less than an hour old → it stops there, after one call;
- a scheduled run that changed nothing (no note classified, renamed or purged) is not kept in the history;
  the footer shows the last check;
- an outage alerts once when scheduled runs start failing, and once when they work again.

## Interface

- **Home**: notes, to review, disagreements, errors (link to the list to fix), speed (s/note,
  notes/hour), last and next run; charts of categories, pass agreement, speed and volume of recent runs.
- **Review**, **Disagreements**: accept the proposal, keep the current category or apply another one. A click
  writes to Kura at once, without the LLM. If the note was edited since the last run, Kura refuses and the
  page says why: the next run reads the note again.
- **Runs**, **Administration**. Every table sorts by a click on a column name.
- Automatic, light or dark theme: button at the top right.
- Footer: version (click: what's new), commit, last run, last scheduled check and next run.

All days and hours are **Paris time** (Europe/Paris).

## Kura requirements

- Kura **0.6.1** or later (tools `list_notes_index` and `set_classification`; 0.6.0 leaves the hash
  empty in the index after its migration, workaround: `kura index rebuild`).
- A token for Classy only, with a role that only has the **Classification** capability. Kura gives it
  read access to every category and to "Unclassified", nothing else (Kura refuses a mixed role or token).
- Token quotas: a run costs about 1 read + at most 1 write per note to classify, plus the index. With
  2,000 requests a day, a *Reclassify all* of a large vault ends `incomplete` and finishes over the next
  runs. To go faster, raise the token's quota.

## Install Ollama natively (macOS)

Ollama runs **outside Docker**: Docker Desktop for Mac has no GPU (Metal) access.

1. **Install**: `brew install ollama` ([Homebrew formula](https://formulae.brew.sh/formula/ollama)).
2. **Service at login, with its settings**: copy `install/ollama/local.ollama.plist` into
   `~/Library/LaunchAgents/`, then:
   ```sh
   launchctl bootstrap gui/$(id -u) ~/Library/LaunchAgents/local.ollama.plist
   curl -s http://127.0.0.1:11434/api/version
   ```
   The file sets `OLLAMA_NUM_PARALLEL=1` (one request at a time), `OLLAMA_MAX_LOADED_MODELS=1` and
   `OLLAMA_KEEP_ALIVE`.
   - Variables documented in the [Ollama FAQ](https://docs.ollama.com/faq).
   - `launchctl setenv` (the FAQ's method for the app) does not survive a restart; the LaunchAgent does.
   - Do not also start the Ollama app or `brew services start ollama`: they would take the same port.
   - A LaunchAgent starts at login. Docker Desktop needs it too: keep automatic login.
3. **Download the models**:
   ```sh
   ollama pull qwen3.5:4b
   ollama pull qwen3.5:9b   # optional, to compare with the evaluation tool
   ```
   Sizes given by the [Ollama library](https://ollama.com/library/qwen3.5/tags): ~3.3-4 GB (4b) and
   ~6.6-7.6 GB (9b).
4. **Check from a container** that the host is reachable:
   ```sh
   docker run --rm curlimages/curl -s http://host.docker.internal:11434/api/version
   ```
   - On failure: set `OLLAMA_HOST` to `0.0.0.0:11434` in the plist, then reload the service
     (`launchctl bootout gui/$(id -u)/local.ollama`, then `launchctl bootstrap` as in step 2).
   - **Then filter port 11434 with pf**: Ollama has no authentication.

**Memory**: Classy sets `num_ctx` at each call (16,384 by default) and `keep_alive` (10 min): the model
is unloaded soon after the nightly run. A larger model leaves less room to the other containers during
the run.

## Configuration

**Everything is set in Classy › Administration.** Settings are stored in the database (in `/data`) and
apply at the next run; schedules and logs, at once.

| Group | Settings |
|---|---|
| Kura | MCP URL, Classy's token (**secret**: never shown again), private CA (pasted PEM) |
| Ollama | URL (`http://host.docker.internal:11434` by default), model (list read live from Ollama, with size and quantization), passes (3), temperature (0.2), `num_ctx` (16,384, capped at the model's maximum), `keep_alive` (10m), timeout per call, category shuffle |
| Classification | confidence threshold (0.66 = 2 passes out of 3), fallback category (the most sensitive by default) |
| Schedule | up to 10 crons, each with its "on" box (`0 3 * * *` by default), in Paris time |
| Alerts | Telegram: bot token (**secret**) and chat id, "Send a test alert" button (tests the values shown, without saving); Classy's public URL |
| Logs | Graylog (GELF UDP, host and port), level |

Each setting has its help ("i" button). Sections fold; Kura's is folded once it answers.

Each run keeps the settings that produced it (model, passes…), shown in *Runs*. Until Kura is set, no run
starts and the interface opens Administration.

Only environment variables, read at startup: `CLASSY_DATA_DIR` (`/data`), `CLASSY_HOST`, `CLASSY_PORT`
(`8080`), `CLASSY_SECURE_COOKIES` (`true`; `false` only for `make dev`). Their defaults suit the container.

## Deploy

- **Image**: `morphe777/classy:latest` (Docker Hub, arm64), also tagged by version to roll back.
- **Stack**: example in `install/docker-compose.yml`, variables in `install/stack.env.example`
  (`CLASSY_BIND_IP`, `CLASSY_DATA_HOST_DIR`).
- **Data**: everything Classy keeps is in `/data`, mounted from the host folder `CLASSY_DATA_HOST_DIR`. The container
  runs as the stack's `user:` (`1000:1000` in the example): set it to the folder's owner on the host
  (`id -u`, `id -g`). If Classy cannot write there, it stops at startup and says which `chown` to run.

1. Create the folder, set `user:` to its owner, then start the stack with its two variables.
2. **Password, at first launch**: in the container logs, copy the code of the `first launch` line
   (`setup_code`), open Classy, enter the code and the password. The code works once; it changes at each
   restart as long as no password exists.
3. **Administration**: Kura's URL and token, private CA, then check "reachable" for Kura and Ollama.
4. **Reverse proxy**: proxy host to `CLASSY_BIND_IP:4580`, in HTTPS. The session cookie requires HTTPS.

**Update**: `docker compose pull && docker compose up -d`.

**Useful commands in the container**:
- `classy run`: one run now, in the foreground.
- `classy run --all`: reclassify everything.
- `classy set-password`: replace a forgotten password.

## Evaluation tool

It compares models on a reference file you fill in by hand. It writes nothing to Kura. It reads each note
once, which counts in the token's quota.

1. **CSV file** `path,category`, one note per line. Lines starting with `#` are ignored. Example:
   ```csv
   path,category
   Notes/Blood test.md,Health
   Notes/Docker.md,Technical
   ```
   Put it in the data folder (mounted on `/data`).
2. **Run**, in the container console:
   ```sh
   classy eval --ref /data/ref.csv --models qwen3.5:4b,qwen3.5:9b --json /data/eval.json
   ```
3. **Read the output**, per model:
   - accuracy;
   - confusion matrix (expected × proposed);
   - mean time per note;
   - accuracy per level of pass agreement (is the vote informative?) and share of the prompt read from cache;
   - above all **UNDER-classified**: the number of notes classified **less sensitive** than expected, and
     their paths. That is the error that exposes a note: the metric that matters.

   The final summary sorts the models by that number.

## Develop

**The front only talks to the API.**

| Part | Where | Stack |
|---|---|---|
| Back: engine, scheduler, JSON API `/api/v1` (described in OpenAPI: `/api/v1/openapi.json`, after login) | `src/classy` | Python 3.12, FastAPI, SQLite |
| Front: the pages | `web/` | React 19, Vite, TanStack Router and Query, Tailwind, shadcn/ui |

One image: the front is built while building the image, then served by the same process.

```sh
uv sync
make check        # back: ruff + mypy + tests (fake Kura, fake LLM, fixed clock); front: biome + tsc
make e2e          # journeys in Chromium (Playwright), front built first
make dev          # front built, then local server on port 4580, settings in ./data/dev
pnpm -C web dev   # front with hot reload on 4581 (/api calls sent to 4580)
set -a; . ./.env; set +a; uv run pytest -m "kura_live or ollama_live"   # real Kura and Ollama, read only (.env.example)
```

MIT licence.
