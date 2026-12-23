"""Optional Telegram alerts. Missing keys disable alerts; a failed send never stops trading."""

from __future__ import annotations

import logging
from typing import Protocol

import httpx

from tb.core.config import Settings

logger = logging.getLogger("tb.execution.alerts")


class Notifier(Protocol):
    def send(self, text: str) -> None: ...


class LogNotifier:
    """Default: alerts go to the log only."""

    def __init__(self) -> None:
        self.sent: list[str] = []

    def send(self, text: str) -> None:
        self.sent.append(text)
        logger.info("alert: %s", text)


class TelegramNotifier:
    def __init__(self, token: str, chat_id: str, *, client: httpx.Client | None = None) -> None:
        self._url = f"https://api.telegram.org/bot{token}/sendMessage"
        self._chat = chat_id
        self._client = client or httpx.Client(timeout=10)

    def send(self, text: str) -> None:
        logger.info("alert: %s", text)
        try:
            response = self._client.post(self._url, data={"chat_id": self._chat, "text": text})
            if response.status_code != 200:
                logger.warning("telegram alert failed: HTTP %s", response.status_code)
        except httpx.HTTPError as exc:  # never include the token-bearing URL in the log
            logger.warning("telegram alert failed: %s", type(exc).__name__)


def notifier_from_settings(settings: Settings) -> Notifier:
    if settings.telegram_bot_token and settings.telegram_chat_id:
        return TelegramNotifier(
            settings.telegram_bot_token.get_secret_value(),
            settings.telegram_chat_id.get_secret_value(),
        )
    return LogNotifier()
