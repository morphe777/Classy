"""Help of the « i » buttons in Administration (U3): one text per setting and per group.

Light markup, rendered by `render`: a blank line starts a paragraph, a line starting with "- " is a
bullet, **bold**, *italic*, `code`. Text is escaped first: no HTML can come through.
"""

from __future__ import annotations

import re

from markupsafe import Markup, escape

HELP: dict[str, str] = {
    # -- groups --------------------------------------------------------------------------------
    "group:Kura": """Where Classy reads the notes and writes their category, **only through Kura's MCP tools**.

Folded once Kura answers; it opens again when Kura is unreachable.""",
    "group:Ollama": """The local LLM that classifies, on the Docker host (outside Docker, for the GPU).

- The **note content goes to Ollama only**: never to logs, alerts or the base.
- Changes apply **from the next run**.""",
    "group:Classification": """How a proposal becomes a write in Kura.

- Confident enough → written as *classifier*.
- Not confident and no category → the **fallback** is written, and the note goes to *Review*.
- A *human* classification is **never** changed.""",
    "group:Schedule": """When runs start on their own. Changes apply **at once**.

- A run started by hand (*Run now*) ignores these schedules.
- A failed scheduled run is retried **every hour** until the next slot.""",
    "group:Alerts": """One Telegram message per run, **only when there is something new**: counts and note paths.

Never a reason from the LLM nor an excerpt of a note.""",
    "group:Logs": """One JSON line per event on the container's output, and to Graylog if set.

**Never note content**: only known fields (path, duration, tokens, counts…).""",
    # -- Kura ----------------------------------------------------------------------------------
    "kura_url": """Kura's MCP endpoint, as Classy reaches it **from the container**.

- Ends with `/mcp`, e.g. `https://kura.example.test/mcp`
- `https://` needs Kura's certificate to be trusted: see *Private CA*.""",
    "kura_token": """**Classy's own token**, created in Kura.

- Its role has **only** the *Classement* capability.
- Kura then lets it read every category and write classifications, nothing else.
- Never shown again once saved: leave empty to keep it, tick *Remove* to delete it.""",
    "kura_ca_pem": """The certificate of the **CA that signs Kura's certificate**, when that CA is private.

- Paste the whole text, from `-----BEGIN CERTIFICATE-----` to `-----END CERTIFICATE-----`.
- Empty = only public CAs are trusted.
- TLS checks are **never** turned off.""",
    # -- Ollama --------------------------------------------------------------------------------
    "ollama_url": """Ollama as seen **from Classy's container**.

- Docker Desktop on the Mac: `http://host.docker.internal:11434`
- Dev server on the same machine: `http://127.0.0.1:11434`""",
    "model": """The model that classifies, among those **installed in Ollama** (listed live from the Docker host).

- Install another one on the Docker host: `ollama pull <name>`, then reload this page.
- Each run records the model it used: see *Runs*.
- To compare models on your own notes: `classy eval` in the container console.""",
    "passes": """How many times each note is classified; the passes **vote**.

- *Confidence* = share of the passes that agree: with **3**, 2 of 3 can carry it.
- More passes = more reliable confidence, but each pass costs the time of one call.""",
    "temperature": """How much the answers vary from one pass to the next.

- **0** = the same answer every time: the vote tells nothing.
- *0.2* (default) = small variations; up to about *0.6* if the passes always agree.
- From 0 to 2.""",
    "num_ctx": """The size of Ollama's working memory, in **tokens**, set at each call.

- A longer note is **split** into parts; the most sensitive part wins.
- More context = fewer parts, but more memory on the Docker host (16 GB shared).
- Cannot exceed the model's own maximum, shown under the field.
- *16 384* measured as enough for real notes; *4 096* was too short.""",
    "keep_alive": """How long Ollama keeps the model **in memory** after the last call.

- e.g. `10m`, `1h`; `0` unloads it at once.
- Short = memory back soon after the night run; the first call of a run then loads the model again.""",
    "llm_timeout_s": """The longest wait for **one** answer of Ollama, in seconds.

- Past it, *that note* goes to **Errors** (reason *timeout*) and the run **goes on**.
- Notes in error are tried again **last** at the next run.
- Raise it for long notes or a bigger model.""",
    "shuffle_categories": """Shuffle the order of the categories in the prompt **at each pass**.

- Off (default): every pass sends the **same prompt**, and Ollama reuses it from its cache: much faster.
- On only if an evaluation shows that the model favours the first categories of the list.""",
    # -- Classification ------------------------------------------------------------------------
    "threshold": """The **confidence** needed to write a category on its own.

- *0.66* = 2 passes of 3 (with 3 passes).
- Below it: the note goes to **Review**.
- A more sensitive proposal is **always** written, even below it.""",
    "fallback_category": """Written when the note has **no category** and the confidence is too low.

- Default: the **most sensitive** active category (safest).
- The note also goes to **Review** so that you choose.""",
    # -- Schedule ------------------------------------------------------------------------------
    "schedules": """Up to **10** cron expressions; only the **ticked** ones start runs.

- 5 fields: *minute hour day month weekday*.
- `0 3 * * *` = every day at 03:00
- `0 13 * * 1-5` = weekdays at 13:00
- Empty a line to remove it; the empty line at the end adds one.
- A slot that passes while no schedule is ticked is **not** run later.""",
    "tz": """The time zone of the schedules, e.g. `Europe/Paris`.

Days and hours are those of this zone, **never UTC**.""",
    # -- Alerts --------------------------------------------------------------------------------
    "telegram_bot_token": """The token of the **Telegram bot** that sends the alerts (from *@BotFather*).

- Empty = alerts only in the logs.
- Never shown again once saved: leave empty to keep it, tick *Remove* to delete it.""",
    "telegram_chat_id": """The chat that receives the alerts (your user id or a group id).

Goes together with the bot token.""",
    "public_url": """Classy's address **as you open it** (behind the proxy).

Alerts then end with a link to the review queue.""",
    # -- Logs ----------------------------------------------------------------------------------
    "gelf_host": """Graylog's host, for GELF over **UDP**.

Empty = logs on the container's output only (Docker › Logs).""",
    "gelf_port": """Graylog's GELF UDP input port; *12201* by default.""",
    "log_level": """The least important events written.

- *INFO* (default): runs, notes, calls to Ollama.
- *DEBUG*: more detail, for a problem.
- *WARNING*: only what went wrong.""",
}

INTRO: dict[str, str] = {
    "Kura": "Where Classy reads the notes and writes their category.",
    "Ollama": "The local model that classifies, on the Docker host.",
    "Classification": "When a proposal is written to Kura, and what is written when unsure.",
    "Schedule": "When runs start on their own.",
    "Alerts": "One Telegram message per run, only when there is something new.",
    "Logs": "Events on the container's output, and to Graylog if set.",
}

_BOLD = re.compile(r"\*\*([^*]+)\*\*")
_ITALIC = re.compile(r"\*([^*]+)\*")


def _inline(text: str) -> str:
    """`code` first (its content stays as is, e.g. a cron's stars), then **bold** and *italic*."""
    out = []
    for i, piece in enumerate(text.split("`")):
        safe = str(escape(piece))
        if i % 2:
            out.append(f"<code>{safe}</code>")
        else:
            out.append(_ITALIC.sub(r"<em>\1</em>", _BOLD.sub(r"<strong>\1</strong>", safe)))
    return "".join(out)


def render(key: str) -> Markup:
    """Paragraphs and bullets as spans (a tooltip lives inside a label: no block elements)."""
    parts = []
    for line in HELP[key].strip().splitlines():
        line = line.strip()
        if not line:
            continue
        if line.startswith("- "):
            parts.append(f'<span class="li">{_inline(line[2:])}</span>')
        else:
            parts.append(f'<span class="p">{_inline(line)}</span>')
    return Markup("".join(parts))  # noqa: S704 - every piece was escaped by _inline
