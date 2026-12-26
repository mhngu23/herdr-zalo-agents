"""Calls Zalo's bot API and polls it for messages. Polling connects out from this PC, so nothing on it
can be reached from outside.

Adapted from the client in github.com/mhngu23/research-partner-agent. The token is part of every address, so
neither an address nor an exception that may hold one gets out of here."""

from __future__ import annotations

import json
import logging
from datetime import UTC, datetime, timedelta

import aiohttp

from zalo_bridge.ports import ZaloError, ZaloMessage
from zalo_bridge.seen import Seen

log = logging.getLogger(__name__)

API = "https://bot-api.zaloplatforms.com"
POLL_SECONDS = 30       # how long Zalo holds a poll open while there is no message
GRACE = 5               # for its answer after that
CALL_SECONDS = 30
FILE_SECONDS = 120
CONNECT_SECONDS = 10
NO_MESSAGE = 408
BAD_TOKEN = (401, 404)  # 404: the token makes an address that doesn't exist
EPOCH = datetime(1970, 1, 1, tzinfo=UTC)


class Webhook(Exception):
    """The bot has a webhook, so it gets no messages here."""


class _NoAnswer(ZaloError):
    """Zalo was reached, but gave no answer in time, or an empty or a web page."""


class Zalo:
    """One bot (ports.ZaloPort)."""

    def __init__(self, session: aiohttp.ClientSession, token: str, seen: Seen, *, api: str = API,
                 poll_seconds: float = POLL_SECONDS, grace: float = GRACE, call_seconds: float = CALL_SECONDS) -> None:
        self._session, self._token, self._seen, self._api = session, token, seen, api
        self._poll_seconds, self._grace, self._call_seconds = poll_seconds, grace, call_seconds

    async def check(self) -> str:
        """The bot's name. Raises Webhook when it can't be polled."""
        me = await self._call("getMe")
        try:
            webhook = await self._call("getWebhookInfo")
        except ZaloError as error:
            if error.code is None:
                raise
            webhook = None          # what Zalo answers for a bot that never had one is not documented
        if isinstance(webhook, dict) and webhook.get("url"):
            raise Webhook("This bot has a webhook, so Zalo sends its messages there. Use a bot made only for this.")
        me = me if isinstance(me, dict) else {}
        return self._plain(me.get("account_name") or me.get("id") or "(no name)")

    async def next_message(self) -> ZaloMessage | None:
        try:
            update = await self._call("getUpdates", self._poll_seconds + self._grace,
                                      json={"timeout": str(self._poll_seconds)})
        except _NoAnswer:
            return None
        except ZaloError as error:
            if error.code == NO_MESSAGE:
                return None
            raise
        if not update:
            return None
        message = _message(update)
        if message is None:
            log.warning("A Zalo message was not understood, and left out.")
            return None
        return message if self._seen.is_new(update["message"]["message_id"]) else None

    async def send_text(self, chat_id: str, text: str) -> None:
        # Without parse_mode: with it, Zalo takes characters out of the text, also out of a command.
        await self._call("sendMessage", json={"chat_id": chat_id, "text": text})

    async def send_file(self, chat_id: str, name: str, data: bytes, caption: str) -> None:
        form = aiohttp.FormData()
        form.add_field("chat_id", chat_id)
        form.add_field("file_name", name)
        form.add_field("caption", caption)
        form.add_field("file", data, filename=name, content_type="text/plain")
        await self._call("sendFile", FILE_SECONDS, data=form)

    async def _call(self, method: str, seconds: float | None = None, **body) -> object:
        """What Zalo answers. Raises ZaloError when it refuses or can't be reached."""
        timeout = aiohttp.ClientTimeout(total=seconds or self._call_seconds, sock_connect=CONNECT_SECONDS)
        problem = None
        try:
            async with self._session.post(f"{self._api}/bot{self._token}/{method}", timeout=timeout,
                                          allow_redirects=False, **body) as response:
                status, raw = response.status, await response.read()
        except aiohttp.ConnectionTimeoutError:
            problem = ZaloError(None, f"{method}: no connection")
        except TimeoutError:
            problem = _NoAnswer(None, f"{method}: no answer in time")
        except (aiohttp.ClientError, OSError, ValueError) as error:
            problem = ZaloError(None, f"{method} could not be called ({type(error).__name__})")
        if problem:
            raise problem           # outside of the except, so that it doesn't carry the other one along
        try:
            answer = json.loads(raw)
        except (ValueError, RecursionError):
            answer = None
        if isinstance(answer, dict) and answer.get("ok") is True:
            return answer.get("result")
        if isinstance(answer, dict):
            code = answer.get("error_code")
            raise ZaloError(code if type(code) is int else status, self._plain(answer.get("description") or method))
        kind = _NoAnswer if status in (200, 408, 504) else ZaloError
        raise kind(status, f"{method}: the answer is not from Zalo's API")

    def _plain(self, text: object) -> str:
        """What Zalo sent, for the pane: one short line without the token."""
        text = str(text)
        for secret in (self._token, self._token.partition(":")[2]):
            if secret:
                text = text.replace(secret, "[token]")
        text = "".join(char if char.isprintable() else " " for char in text)
        return " ".join(text.split())[:200]


def _message(update: object) -> ZaloMessage | None:
    """None when it is not a message of a person, or not as documented."""
    message = update.get("message") if isinstance(update, dict) else None
    if not isinstance(message, dict):
        return None
    sender, chat = message.get("from"), message.get("chat")
    if not isinstance(sender, dict) or not isinstance(chat, dict) or sender.get("is_bot"):
        return None
    if not all(isinstance(one, str) and one for one in (message.get("message_id"), sender.get("id"), chat.get("id"))):
        return None
    return ZaloMessage(sender["id"], chat["id"], chat.get("chat_type") == "PRIVATE", _text(update), _time(message))


def _text(update: dict) -> str:
    """Only what was typed. A caption belongs to a picture that the agent would not get."""
    message = update["message"]
    kind = update.get("event_name")
    if kind == "message.link.received":
        words, link = _string(message.get("caption")) or _string(message.get("text")), _string(message.get("link_url"))
        return words if link in words else f"{words} {link}".strip()
    return _string(message.get("text")) if kind == "message.text.received" else ""


def _string(value: object) -> str:
    return value if isinstance(value, str) else ""


def _time(message: dict) -> datetime | None:
    date = message.get("date")
    if type(date) is not int:
        return None
    try:
        return EPOCH + timedelta(milliseconds=date)
    except OverflowError:
        return None
