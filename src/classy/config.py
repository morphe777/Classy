"""Configuration (D-26).

- `Boot`: the few values needed before the base opens, from environment variables (container).
- `Settings`: everything else, stored in the base and edited in Administration. Taken at the next run.
- `FIELDS`: the one list that the Administration form is generated from.
"""

from __future__ import annotations

import json
import logging
import os
import ssl
from collections.abc import Mapping
from dataclasses import asdict, dataclass, field, fields, replace
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from croniter import croniter

from classy.db import Database


class ConfigError(ValueError):
    pass


# -- boot: environment ----------------------------------------------------------------------
@dataclass(frozen=True)
class Boot:
    data_dir: str = "/data"
    host: str = "0.0.0.0"  # noqa: S104 - in a container, behind the reverse proxy
    port: int = 8080
    secure_cookies: bool = True  # false only for the dev server over plain HTTP

    @property
    def db_path(self) -> Path:
        return Path(self.data_dir) / "classy.db"


def boot(env: Mapping[str, str] | None = None) -> Boot:
    """CLASSY_DATA_DIR, CLASSY_HOST, CLASSY_PORT, CLASSY_SECURE_COOKIES. Nothing else is read from env."""
    env = os.environ if env is None else env
    b = Boot()
    try:
        return Boot(
            data_dir=env.get("CLASSY_DATA_DIR") or b.data_dir,
            host=env.get("CLASSY_HOST") or b.host,
            port=int(env.get("CLASSY_PORT") or b.port),
            secure_cookies=_bool(env.get("CLASSY_SECURE_COOKIES") or "true"),
        )
    except ValueError as e:
        raise ConfigError(f"environment: {e}") from None


# -- settings: the base ---------------------------------------------------------------------
LOG_LEVELS = ("DEBUG", "INFO", "WARNING", "ERROR")
MAX_SCHEDULES = 10


@dataclass(frozen=True)
class Schedule:
    """D-28: one cron of the scheduled runs; only the enabled ones start runs."""

    cron: str
    enabled: bool = True


@dataclass(frozen=True)
class Settings:
    # Kura
    kura_url: str = ""  # e.g. https://kura.example.test/mcp
    kura_token: str = field(default="", repr=False)
    kura_ca_pem: str = ""  # PEM of a private CA (D-03); empty = system CAs
    # Ollama
    ollama_url: str = "http://host.docker.internal:11434"
    model: str = "qwen3.5:4b"
    passes: int = 3
    temperature: float = 0.2
    num_ctx: int = 16384  # measured on the M1: 4096 too short for real notes
    keep_alive: str = "10m"
    llm_timeout_s: float = 300.0
    shuffle_categories: bool = False  # D-24: fixed order, prefix cache; True if eval shows a position bias
    # Decision
    threshold: float = 0.66  # D-19: 2 of 3 passes
    fallback_category: str = ""  # empty = most sensitive active category
    # Scheduling
    schedules: tuple[Schedule, ...] = (Schedule("0 3 * * *"),)
    tz: str = "Europe/Paris"
    # Alerts (D-04)
    telegram_bot_token: str = field(default="", repr=False)
    telegram_chat_id: str = ""
    public_url: str = ""  # link to Classy in alerts
    # Logs
    gelf_host: str = ""
    gelf_port: int = 12201
    log_level: str = "INFO"

    @property
    def enabled_crons(self) -> list[str]:
        return [x.cron for x in self.schedules if x.enabled]

    @property
    def configured(self) -> bool:
        """A run needs Kura (Ollama has a default URL)."""
        return bool(self.kura_url and self.kura_token)

    def run_snapshot(self) -> dict[str, Any]:
        """What a run is recorded with (D-26): the settings that shape a classification. No secret."""
        return {
            "model": self.model,
            "passes": self.passes,
            "temperature": self.temperature,
            "num_ctx": self.num_ctx,
            "threshold": self.threshold,
            "shuffle_categories": self.shuffle_categories,
        }

    def validate(self) -> Settings:
        label = {f.name: f.label for f in FIELDS}

        def bad(name: str, rule: str) -> ConfigError:
            return ConfigError(f"{label[name]}: {rule}")

        for name in ("kura_url", "ollama_url", "public_url"):
            v = getattr(self, name)
            if v and not v.startswith(("http://", "https://")):
                raise bad(name, "starts with http:// or https://")
        if not self.ollama_url:
            raise bad("ollama_url", "required")
        if not self.model.strip():
            raise bad("model", "required")
        if not 1 <= self.passes <= 9:
            raise bad("passes", "1 to 9")
        if not 0 <= self.temperature <= 2:
            raise bad("temperature", "0 to 2")
        if self.num_ctx < 2048:
            raise bad("num_ctx", "at least 2048")
        if self.llm_timeout_s <= 0:
            raise bad("llm_timeout_s", "above 0")
        if not 0 < self.threshold <= 1:
            raise bad("threshold", "above 0, at most 1")
        if len(self.schedules) > MAX_SCHEDULES:
            raise bad("schedules", f"at most {MAX_SCHEDULES}")
        for x in self.schedules:
            if not croniter.is_valid(x.cron):
                raise bad("schedules", f"{x.cron!r} is not a valid cron expression (5 fields, e.g. 0 3 * * *)")
        try:
            ZoneInfo(self.tz)
        except (ZoneInfoNotFoundError, ValueError):
            raise bad("tz", "unknown time zone (e.g. Europe/Paris)") from None
        if bool(self.telegram_bot_token) != bool(self.telegram_chat_id):
            raise ConfigError("Telegram: the bot token and the chat id go together")
        if not 1 <= self.gelf_port <= 65535:
            raise bad("gelf_port", "1 to 65535")
        if self.log_level not in LOG_LEVELS:
            raise bad("log_level", " / ".join(LOG_LEVELS))
        if self.kura_ca_pem:
            try:
                ssl.create_default_context(cadata=self.kura_ca_pem)
            except (ssl.SSLError, ValueError):
                raise bad("kura_ca_pem", "not a PEM certificate") from None
        return self


# -- the form ----------------------------------------------------------------------------------
@dataclass(frozen=True)
class Field:
    name: str
    label: str
    group: str
    kind: str  # text, int, float, bool, secret, pem, model, category, choice, schedules
    help: str = ""
    choices: tuple[str, ...] = ()


GROUPS = ("Kura", "Ollama", "Classification", "Schedule", "Alerts", "Logs")

FIELDS: tuple[Field, ...] = (
    Field("kura_url", "Kura URL", "Kura", "text", "MCP endpoint, e.g. https://kura.example.test/mcp"),
    Field("kura_token", "Kura token", "Kura", "secret", "Classy's own token, with the Classement capability"),
    Field(
        "kura_ca_pem", "Private CA (PEM)", "Kura", "pem", "Certificate of the CA that signs Kura's; empty = public CAs"
    ),
    Field("ollama_url", "Ollama URL", "Ollama", "text", "From the container: http://host.docker.internal:11434"),
    Field("model", "Model", "Ollama", "model", "Installed in Ollama"),
    Field("passes", "Passes per note", "Ollama", "int", "The passes vote: 3 means 2 of 3 can carry it"),
    Field("temperature", "Temperature", "Ollama", "float", "0 to 2"),
    Field("num_ctx", "Context (num_ctx)", "Ollama", "int", "Tokens; longer notes are split"),
    Field("keep_alive", "Keep alive", "Ollama", "text", "How long Ollama keeps the model loaded, e.g. 10m"),
    Field("llm_timeout_s", "Timeout per call (s)", "Ollama", "float"),
    Field("shuffle_categories", "Shuffle categories", "Ollama", "bool", "Each pass; turns off Ollama's prefix cache"),
    Field("threshold", "Confidence threshold", "Classification", "float", "Share of passes that agree, 0.66 = 2 of 3"),
    Field(
        "fallback_category", "Fallback category", "Classification", "category", "Written when unsure and no category"
    ),
    Field(
        "schedules",
        "Schedules (cron)",
        "Schedule",
        "schedules",
        "Tick the ones that start runs; empty a line to remove it. e.g. 0 3 * * * = every day at 03:00",
    ),
    Field("tz", "Time zone", "Schedule", "text", "e.g. Europe/Paris"),
    Field("telegram_bot_token", "Telegram bot token", "Alerts", "secret", "Empty = alerts in the logs only"),
    Field("telegram_chat_id", "Telegram chat id", "Alerts", "text"),
    Field("public_url", "Classy public URL", "Alerts", "text", "Link to the review in alerts"),
    Field("gelf_host", "Graylog host", "Logs", "text", "GELF over UDP; empty = stdout only"),
    Field("gelf_port", "Graylog port", "Logs", "int"),
    Field("log_level", "Log level", "Logs", "choice", choices=LOG_LEVELS),
)
SECRETS = frozenset(f.name for f in FIELDS if f.kind == "secret")


def parse_form(form: Mapping[str, str], current: Settings) -> Settings:
    """Administration form → Settings (validated). A secret left empty keeps its value; its box
    `clear_<name>` removes it. An unchecked box sends nothing: bool fields absent are False."""
    types = {f.name: f.type for f in fields(Settings)}
    values: dict[str, Any] = {}
    for f in FIELDS:
        raw = str(form.get(f.name, "")).strip()
        if f.kind == "secret":
            values[f.name] = "" if form.get(f"clear_{f.name}") else (raw or getattr(current, f.name))
        elif f.kind == "bool":
            values[f.name] = raw.lower() in ("on", "true", "1")
        elif f.kind == "schedules":
            values[f.name] = schedules_from_form(form)
        elif f.kind == "pem":
            values[f.name] = raw.replace("\r\n", "\n") + ("\n" if raw else "")
        elif types[f.name] in (int, "int"):
            values[f.name] = _number(int, raw, f.label)
        elif types[f.name] in (float, "float"):
            values[f.name] = _number(float, raw.replace(",", "."), f.label)
        else:
            values[f.name] = raw
    return replace(current, **values).validate()


def schedules_from_form(form: Mapping[str, str]) -> tuple[Schedule, ...]:
    """Rows schedule_cron_<i> / schedule_on_<i> (i = 0…MAX_SCHEDULES); an empty cron is no schedule."""
    rows = []
    for i in range(MAX_SCHEDULES + 1):
        cron = " ".join(str(form.get(f"schedule_cron_{i}", "")).split())
        if cron:
            rows.append(Schedule(cron, bool(form.get(f"schedule_on_{i}"))))
    return tuple(rows)


def _number(typ: type[int] | type[float], raw: str, label: str) -> int | float:
    try:
        return typ(raw)
    except ValueError:
        raise ConfigError(f"{label}: a number") from None


def _bool(raw: str) -> bool:
    if raw.lower() in ("1", "true", "yes", "on"):
        return True
    if raw.lower() in ("0", "false", "no", "off"):
        return False
    raise ValueError(f"not a boolean: {raw!r}")


# -- the store ---------------------------------------------------------------------------------
META_KEY = "settings"
log = logging.getLogger("classy.config")


class SettingsStore:
    """Settings in the base (meta 'settings', JSON). Missing keys take the code defaults."""

    def __init__(self, db: Database) -> None:
        self.db = db

    def get(self) -> Settings:
        raw = self.db.get_meta(META_KEY)
        stored: dict[str, Any] = json.loads(raw) if raw else {}
        if "cron" in stored and "schedules" not in stored:  # stored by 0.2.x: one cron, always on
            stored["schedules"] = [{"cron": stored["cron"], "enabled": True}]
        if "schedules" in stored:
            stored["schedules"] = tuple(Schedule(**x) for x in stored["schedules"])
        names = {f.name for f in fields(Settings)}
        s = Settings(**{k: v for k, v in stored.items() if k in names})
        try:
            return s.validate()
        except ConfigError as e:  # stored by an older version under other rules: defaults for safety
            log.error("stored settings invalid, defaults used", extra={"error": str(e)})
            return Settings()

    def save(self, new: Settings) -> list[str]:
        """Stores the settings; returns the names of the fields that changed (never their values)."""
        old = self.get()
        new.validate()
        self.db.set_meta(META_KEY, json.dumps(asdict(new), sort_keys=True))
        return [f.name for f in fields(Settings) if getattr(old, f.name) != getattr(new, f.name)]
