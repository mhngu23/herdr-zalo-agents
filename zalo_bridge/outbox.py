"""The only way out to the owner: masks, splits, counts, and copes with what Zalo refuses."""

from __future__ import annotations

import logging
from collections.abc import Awaitable, Callable, Iterable
from datetime import datetime, timedelta
from enum import Enum

from zalo_bridge.mask import Mask, tidy
from zalo_bridge.pairing import Pairing
from zalo_bridge.ports import Clock, ZaloError, ZaloPort
from zalo_bridge.quota import Quota

log = logging.getLogger(__name__)

LONGEST = 1900                      # Zalo takes 2000, but doesn't say how it counts an emoji
PAUSE = timedelta(hours=1)          # after Zalo said that there were too many
TOO_MANY, BANNED_WORDS = 429, 423


class Sent(Enum):
    NOTHING = 0
    PART = 1        # some of it
    NOTICE = 2      # Zalo refused its words, and took the notice instead
    ALL = 3


class Outbox:
    def __init__(self, zalo: ZaloPort, pairing: Pairing, quota: Quota, clock: Clock, secrets: Iterable[str]) -> None:
        self._zalo, self._pairing, self._quota, self._clock = zalo, pairing, quota, clock
        self._mask = Mask(secrets)
        self._paused_until: datetime | None = None

    @property
    def paused(self) -> bool:
        return self._paused_until is not None and self._clock.now() < self._paused_until

    def resume(self) -> None:
        self._paused_until = None

    def clean(self, text: str) -> str:
        """As it will go out. For a text of which only a part is sent, since half a secret isn't
        recognised."""
        return self._mask(tidy(text))

    def clean_screen(self, text: str, width: int = 0) -> str:
        """The same for a screen, or a dialog on it: lines stay lines, and a secret is found across them."""
        return self._mask(self._mask.on_screen(tidy(text), width))

    async def send(self, text: str, notice: str = "Zalo refused my answer because of a word in it. Your message was "
                                                  "read; look at the PC for what came of it.") -> Sent:
        """In as few messages as possible. `notice` goes out instead when Zalo refuses the words."""
        done = 0
        parts = split(self.clean(text))
        for part in parts:
            error = await self._try(lambda chat: self._zalo.send_text(chat, part))
            if error is not None:
                if error.code == BANNED_WORDS and await self._notice(notice):
                    return Sent.NOTICE
                return Sent.PART if done else Sent.NOTHING
            done += 1
        return Sent.ALL

    async def send_file(self, name: str, text: str, caption: str, notice: str) -> Sent:
        data = self.clean(text).encode()
        error = await self._try(lambda chat: self._zalo.send_file(chat, name, data, self.clean(caption)))
        if error is None:
            return Sent.ALL
        return Sent.NOTICE if error.code == BANNED_WORDS and await self._notice(notice) else Sent.NOTHING

    async def _notice(self, notice: str) -> bool:
        return await self._try(lambda chat: self._zalo.send_text(chat, self.clean(notice))) is None

    async def _try(self, call: Callable[[str], Awaitable[None]]) -> ZaloError | None:
        """None when Zalo accepted it."""
        owner = self._pairing.owner()
        if owner is None or self.paused:
            return ZaloError(None, "not sent")
        try:
            await call(owner.chat_id)
        except ZaloError as error:
            log.error("Zalo did not take a message: %s", error)
            if error.code == TOO_MANY:
                self._paused_until = self._clock.now() + PAUSE
                log.error("Zalo says that there were too many messages. Nothing is sent for an hour, or until your "
                          "next message.")
            return error
        self._quota.count()
        return None


def split(text: str) -> list[str]:
    """In as few parts as possible, each cut at the end of a line, else at a space, where that
    doesn't take one more part."""
    text = text.strip("\n")
    parts = []
    while len(text) > LONGEST:
        more = -(-len(text) // LONGEST) - 1
        least = max(1, len(text) - more * LONGEST)
        cut = text.rfind("\n", least, LONGEST + 1)
        if cut < 0:
            cut = text.rfind(" ", least, LONGEST + 1)
        parts.append(text[:LONGEST if cut < 0 else cut].rstrip())
        text = text[LONGEST if cut < 0 else cut + 1:]
    return [part for part in [*parts, text.rstrip()] if part.strip()]


def ending(text: str, longest: int) -> str:
    """The end of the text, from the start of a line where one is near."""
    if len(text) <= longest:
        return text
    text = text[len(text) - longest + 3:]
    line = text.find("\n", 0, longest // 2)
    return "..." + text[line + 1:]
