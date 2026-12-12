"""Builds Classy's clients from the settings of the moment (D-26), and keeps them while the settings
that shape them do not change."""

from __future__ import annotations

import logging
from datetime import datetime
from zoneinfo import ZoneInfo

from classy.alerts import AlertPort, NullAlerter, TelegramAlerter
from classy.classifier import Classifier
from classy.config import Settings, SettingsStore
from classy.kura import KuraClient, explain_failure
from classy.llm import ModelInfo, OllamaClient
from classy.runner import NotConfigured, RunConfig

log = logging.getLogger("classy.services")


class Services:
    def __init__(self, store: SettingsStore) -> None:
        self.store = store
        self._kura: tuple[tuple[str, str, str], KuraClient] | None = None
        self._ollama: tuple[tuple[object, ...], OllamaClient] | None = None
        self._alerts: tuple[tuple[str, str], AlertPort] | None = None
        self._contexts: dict[tuple[str, str], int] = {}

    def settings(self) -> Settings:
        return self.store.get()

    def now(self) -> datetime:
        return datetime.now(ZoneInfo(self.settings().tz))

    # -- clients ----------------------------------------------------------------------------
    def kura(self, s: Settings | None = None) -> KuraClient:
        s = s or self.settings()
        if not s.configured:
            raise NotConfigured
        key = (s.kura_url, s.kura_token, s.kura_ca_pem)
        if self._kura is None or self._kura[0] != key:
            self._kura = (key, KuraClient(s.kura_url, s.kura_token, s.kura_ca_pem))
        return self._kura[1]

    def ollama(self, s: Settings | None = None) -> OllamaClient:
        s = s or self.settings()
        key = (s.ollama_url, s.model, s.temperature, s.num_ctx, s.keep_alive, s.llm_timeout_s)
        if self._ollama is None or self._ollama[0] != key:
            self._ollama = (
                key,
                OllamaClient(s.ollama_url, s.model, s.temperature, s.num_ctx, s.keep_alive, s.llm_timeout_s),
            )
        return self._ollama[1]

    def alerts(self, s: Settings | None = None) -> AlertPort:
        s = s or self.settings()
        key = (s.telegram_bot_token, s.telegram_chat_id)
        if self._alerts is None or self._alerts[0] != key:
            alerter: AlertPort = (
                TelegramAlerter(s.telegram_bot_token, s.telegram_chat_id) if s.telegram_bot_token else NullAlerter()
            )
            self._alerts = (key, alerter)
        return self._alerts[1]

    def run_config(self) -> RunConfig:
        """For Runner.configure: NotConfigured while Kura is not set."""
        s = self.settings()
        return RunConfig(
            kura=self.kura(s),
            classifier=Classifier(self.ollama(s), s.model, s.passes, s.num_ctx, shuffle=s.shuffle_categories),
            alerts=self.alerts(s),
            threshold=s.threshold,
            fallback_category=s.fallback_category,
            public_url=s.public_url,
            snapshot=s.run_snapshot(),
        )

    # -- Administration status -------------------------------------------------------------
    def kura_check(self) -> tuple[str | None, str | None]:
        """(Kura's version, None) or (None, why it failed) for the Administration page."""
        try:
            return self.kura().initialize() or "?", None
        except NotConfigured:
            return None, None
        except Exception as e:  # any failure is explained on the page and logged (type and cause)
            cause = explain_failure(e)
            log.info("kura check failed", extra={"error": type(e).__name__, "cause": cause})
            return None, cause

    def ollama_version(self) -> str | None:
        return self.ollama().version()

    def ollama_models(self) -> list[ModelInfo]:
        return self.ollama().models()

    def max_context(self, model: str) -> int | None:
        """The model's maximum context (U6), kept per model: it does not change while installed."""
        key = (self.settings().ollama_url, model)
        if key not in self._contexts:
            value = self.ollama().max_context(model)
            if value is None:
                return None  # not cached: Ollama may answer later
            self._contexts[key] = value
        return self._contexts[key]

    def send_test_alert(self, s: Settings, text: str) -> None:
        """U8: with the values of the form, saved or not. RuntimeError / httpx errors on failure."""
        TelegramAlerter(s.telegram_bot_token, s.telegram_chat_id).send(text)
