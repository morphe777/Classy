# Changelog

Format: [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), versions: [SemVer](https://semver.org/).

## [Unreleased]

## [2.3.1] - 2026-12-18
### Fixed
- The menu sits on the same line as the icon and the theme and log out buttons from 1024 px (iPad landscape); below, it goes on its own line. The header lines up with the edges of the content.

## [2.3.0] - 2026-12-18
### Changed
- Home, redesigned with the same figures:
  - one "To review" tile with a ring of the settled notes and a "Start review" button; "Nothing to review" when there is none;
  - Disagreements and Errors say "✓ none", or what is left to do;
  - one "Runs" tile for the last run (its status icon) and the next one;
  - a pill under the title when no schedule is enabled, or when the last run failed;
  - categories by sensitivity, from the least to the most contrasted blue, with their share of the notes;
  - the agreement of the passes as one bar, with the unanimous share;
  - one "Last runs" chart instead of two: speed as the bar, notes classified below each run; a run with fewer than 5 notes is drawn faded, its speed being less reliable.
- New colours, light and dark, on every page, in the same blue; Geist Mono for run numbers and axes.
- Menu in groups, with an orange count on Review and Disagreements when there is something to do.
- Pages are 1180 px wide at most; the menu sits on its own line below 1440 px.

## [2.2.0] - 2026-12-18
### Added
- A scheduled run first asks Kura what changed in the last hour (one light call). Nothing new since its last full read, and that read is less than an hour old: it stops there. The whole list of notes is still read at least every hour, which also retries notes in error.
- Footer: when Classy last checked Kura on schedule.

### Changed
- A scheduled run that changed nothing (no note classified, renamed or purged) no longer leaves a line in the run history. Manual runs and failed runs are always kept.
- Alerts: scheduled runs that keep failing send one message when they start failing and one when they work again, instead of one per failed slot.

## [2.1.0] - 2026-12-15
### Added
- Every table sorts by a click on a column name: ascending, then descending, with an arrow on the sorted column.

### Changed
- Review and Disagreements: each button says what it does, the result stays in sight after a click ("saved in Kura as your classification"), and "Set" becomes "Apply". As before, a click writes to Kura at once, without the LLM.
- A refused choice says why and what to do (note edited since the last run, moved, read-only, quota, Kura unreachable…), and the note is marked in the list.
- Runs: the history keeps one line per run; the type (formerly "Kind") and the status are icons, named on hover; no error shows as 0.
- Explanations move into an "i" next to their title, on every page; only states and figures stay displayed.
- Home: the status of the last run is a green, orange or red icon, and every value fits its tile.
- Text in fields: 14 px on a computer, 16 px on phones and tablets; 44 px targets on every touch screen.

### Fixed
- Review, Disagreements and Runs: the tables fit their card; below 1024 px, each note of Review and Disagreements shows as a block.
- The menu lines up with the left edge of the content again, icon on the left, theme and log out on the right.
- Other pages keep answering while Kura writes a choice made in Review.

## [2.0.2] - 2026-12-15
### Fixed
- A note whose classification does not change is never written, so its etag stays valid for the other agents:
  - a run compares with the classification the note has when it is read, no longer with the index read at the start of the run;
  - "Keep" on a category already set by a human only settles the disagreement in Classy.

## [2.0.1] - 2026-12-13
### Fixed
- Startup check of `/data`: any user works (set the stack's `user:` to the owner of the host folder); the message no longer asks for 1000:1000 and gives the `chown` for the user Classy runs as.

### Changed
- Example stack: the host folder of `/data` is the stack variable `CLASSY_DATA_HOST_DIR` (it replaces `CLASSY_CONFIG_DIR`).

## [2.0.0] - 2026-12-13
### Changed
- **Host migration needed**: all data is now in `/data`, mounted from a host folder (`./data:/data`) instead of a named Docker volume, and the container runs as `1000:1000`. Copy the old volume into the folder and give it to `1000:1000` (see README › Deploy). The `/config` mount is gone: put the evaluation reference in `/data`.
- At startup, Classy checks that it can write in `/data`; otherwise it stops at once, with the expected user and the folder's owner in its logs.
- Days and hours are always Paris time (Europe/Paris): the "Time zone" setting is gone, a value saved earlier is ignored.
- New look: the interface is built with Tailwind and shadcn/ui, with Classy's blue as its colour. Same pages, same behaviour.
- Larger touch targets and 16 px field text on phones and tablets; the "i" help opens on a tap too.
- The theme (automatic, light, dark) is kept by the browser; choose it again once after the update.
- Repository: English only; notes for the AI tooling are no longer published.

### Fixed
- The cron table stays readable on a phone (it scrolls sideways in its card).

## [1.2.0] - 2026-12-13
### Added
- Footer: `Classy <version> · <commit>`, last run with a discreet green check or red cross, next run ("today", "tomorrow"…).
- Clickable version: "What's new" window with the latest versions and a link to the full history.
- "New version: reload" when Classy was updated while the tab stayed open (checked every 5 min and when coming back to the tab).
- An abnormal state (last run failed, no schedule, Classy not configured) shows in soft red, with a link to the page that explains it.

### Security
- No version before login: removed from `/healthz` (which answers `{"status": "ok"}`) and from the login page; the OpenAPI description needs a session.

## [1.1.0] - 2026-12-13
### Added
- Administration › Schedule: crons as a table (on, cron, meaning); the "Meaning" column reads each cron in plain English (cronstrue library) and flags an invalid cron before saving.

### Fixed
- A field's help bubble opens next to its "i", not at the other end of the row.
- The "Save" bar comes last, after "Kura categories", with the usual space above.
- Emptying a cron in the middle of the list no longer creates two empty rows.

## [1.0.0] - 2026-12-12
### Changed
- **Front separated from the back**: JSON API `/api/v1` (described in OpenAPI) and a React front (Vite, TanStack Router and Query) in `web/`. One image, one port: nothing changes for the deployment.
- Same look as in 0.5.0 (Kura's stylesheet, Classy's blue).

### Added
- Live run progress (banner, menu counters), without reloading the page; at the end of the run, each page updates.
- Administration: the "Save" bar flags unsaved changes, and the browser warns before leaving the page; the maximum context follows the chosen model, before saving; help bubbles stay on screen.
- Theme changed without reloading the page.

### Security
- Requests that change something: JSON and same origin required, on top of the SameSite=Strict cookie; CSP `script-src 'self'`.

## [0.5.0] - 2026-12-12
### Changed
- Look harmonised with Kura: same stylesheet (Classy's blue colours), same text sizes, buttons, fields, state pills, banners, cards, tables and help bubbles.
- Home: Kura's tiles and bar charts; the next run shows the hour, with the day below.
- Administration on the model of Kura's settings: sticky table of contents on the left, one card per section with an introduction, "Save" bar stuck to the bottom of the screen; Kura's settings are folded while Kura answers.
- Login and first launch: icon and name centred, like Kura.
- Runs: "Run now" and "Reclassify all" at the top right of the page.

## [0.4.1] - 2026-12-12
### Changed
- Top bar on Kura's model: light background tinted blue (the icon stands out), menu aligned on the edge of the blocks.
- Content centred, 1,300 px at most, like Kura; centred footer.

## [0.4.0] - 2026-12-12
### Added
- Home page: tiles (notes, to review, disagreements, errors, speed, last and next run), each leading to its page; "Errors" leads to the review's error list. Charts: notes per category, pass agreement, speed and volume of recent runs. After login, Classy opens the home page.
- Three themes (automatic, light, dark), button at the top right, kept in a cookie.
- Administration: an "i" on each block and each setting, with formatted help; the Tab key does not stop on it.
- Model chosen from the list of models installed in Ollama (size, parameters, quantization), read live; free field if Ollama does not answer.
- Maximum context of the model shown under `num_ctx`; a higher value is refused.

### Changed
- Top bar like Kura: icon on the left, menu in the centre, theme and logout on the right; the icon's blue as main colour.
- Administration: folding blocks; Kura folded once reachable.
- "Send a test alert" in the Alerts block; it tests the values shown, even unsaved, without saving them.

## [0.3.0] - 2026-12-12
### Added
- Several schedules (crons), each turned on by a box.

### Fixed
- An Ollama timeout on a note no longer fails the whole run: the note goes to error (reason *timeout*) and the run goes on; notes in error come last at the next run.

### Changed
- Ollama unreachable: the run ends `incomplete` (resumed at the next run) instead of `failed`.
- Icons in `images/` at the root: `icon.svg` is the source, served by the interface; `favicon.ico`, `apple-touch-icon.png` and `icon-512.png` are generated from it by `tools/icons/render.py`.

## [0.2.1] - 2026-12-12
### Added
- Classy's icon (tagged note): top bar, favicon (16, 32, 48 px), iPhone icon (180 px), 512×512 PNG.
- Administration: precise cause when Kura is unreachable (missing CA, refused token, unknown host, closed port, timeout, URL path, HTTP n), also written in the logs (`kura check failed`, field `cause`).

## [0.2.0] - 2026-12-12
### Changed
- Every setting is made in Administration (Kura, Ollama, model, classification, schedule, alerts, logs), stored in the database, applied at the next run. The stack only keeps the published IP and the console folder.
- Kura's private CA: PEM pasted in Administration instead of a file.
- Compose files on `morphe777/classy:latest`; a precise version is for rolling back.
- First password on a first-launch page, protected by a one-time code written in the container logs.

### Added
- List of the models installed in Ollama to choose the model; "Send a test alert" button.
- Each run keeps the settings that produced it; Model column in Runs.

## [0.1.0] - 2026-12-05
### Added
- Run: Kura index, comparison with the database (new, changed, renamed, purged), note-by-note classification, implicit resume.
- Classification by Ollama: structured output, N passes voted on the same prompt (prefix cache), splitting of long notes, anti-injection instruction; `num_ctx` 16384.
- Decision matrix M1-M6; written by `set_classification` (source classifier / human).
- Web interface (English): review queue, disagreements, runs (Run now, Reclassify all), Administration; password login.
- Cron schedule with hourly retry and catch-up; Telegram alerts; JSON + GELF logs without content.
- Evaluation tool `classy eval` (accuracy, confusion matrix, time, under-classifications, accuracy per agreement level, share of the prompt from cache).
- arm64 Docker image, example Docker stack, Ollama LaunchAgent.
