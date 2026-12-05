"""Configuration from environment variables (12-factor). Secrets never in the repository."""

from __future__ import annotations

import os
from dataclasses import dataclass, field, fields
from pathlib import Path


class ConfigError(ValueError):
    pass


@dataclass(frozen=True)
class Settings:
    # Kura
    kura_url: str = ""  # e.g. https://kura.example.test/mcp
    kura_token: str = field(default="", repr=False)
    kura_ca_file: str = ""  # PEM of a private CA (D-03); empty = system CAs
    # Ollama
    ollama_url: str = "http://host.docker.internal:11434"
    model: str = "qwen3.5:4b"
    passes: int = 3
    shuffle_categories: bool = False  # D-24: fixed order, prefix cache; True if eval shows a position bias
    temperature: float = 0.2
    num_ctx: int = 16384  # measured on the M1: 4096 too short for real notes
    keep_alive: str = "10m"
    llm_timeout_s: float = 300.0
    # Decision
    threshold: float = 0.66  # D-19: 2 of 3 passes
    fallback_category: str = ""  # empty = most sensitive active category
    # Scheduling
    cron: str = "0 3 * * *"
    tz: str = "Europe/Paris"
    # Alerts (D-04)
    telegram_bot_token: str = field(default="", repr=False)
    telegram_chat_id: str = ""
    public_url: str = ""  # link to Classy in alerts
    # Logs
    gelf_host: str = ""
    gelf_port: int = 12201
    log_level: str = "INFO"
    # Server
    data_dir: str = "/data"
    host: str = "0.0.0.0"  # noqa: S104 - in a container, behind the reverse proxy
    port: int = 8080
    secure_cookies: bool = True

    @property
    def db_path(self) -> Path:
        return Path(self.data_dir) / "classy.db"

    def validate(self) -> Settings:
        if self.passes < 1 or self.passes > 9:
            raise ConfigError("CLASSY_PASSES: 1 to 9")
        if not 0 <= self.temperature <= 2:
            raise ConfigError("CLASSY_TEMPERATURE: 0 to 2")
        if not 0 < self.threshold <= 1:
            raise ConfigError("CLASSY_THRESHOLD: above 0, at most 1")
        if self.num_ctx < 2048:
            raise ConfigError("CLASSY_NUM_CTX: at least 2048")
        if bool(self.telegram_bot_token) != bool(self.telegram_chat_id):
            raise ConfigError("CLASSY_TELEGRAM_BOT_TOKEN and CLASSY_TELEGRAM_CHAT_ID go together")
        return self


def _convert(raw: str, typ: object, name: str) -> object:
    try:
        if typ in (int, "int"):
            return int(raw)
        if typ in (float, "float"):
            return float(raw)
        if typ in (bool, "bool"):
            if raw.lower() in ("1", "true", "yes", "on"):
                return True
            if raw.lower() in ("0", "false", "no", "off"):
                return False
            raise ValueError(raw)
    except ValueError:
        raise ConfigError(f"{name}: invalid value") from None
    return raw


def load(env: dict[str, str] | None = None) -> Settings:
    """CLASSY_<FIELD> for each field (e.g. CLASSY_MODEL). TZ is also read from TZ."""
    env = dict(os.environ) if env is None else env
    values: dict[str, object] = {}
    for f in fields(Settings):
        name = f"CLASSY_{f.name.upper()}"
        if name in env and env[name] != "":
            values[f.name] = _convert(env[name], f.type, name)
    if "tz" not in values and env.get("TZ"):
        values["tz"] = env["TZ"]
    return Settings(**values).validate()  # type: ignore[arg-type]
