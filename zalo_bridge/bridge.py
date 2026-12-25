"""Every decision of the bridge. It makes no network call itself, only through its ports."""

from __future__ import annotations

import logging
from datetime import timedelta
from pathlib import Path

from zalo_bridge import commands
from zalo_bridge.pairing import Pairing
from zalo_bridge.ports import Clock, HerdrPort, ReplyReader, ZaloError, ZaloMessage, ZaloPort

log = logging.getLogger(__name__)

OLDEST = timedelta(minutes=2)


class Bridge:
    """Call `on_message` for one message at a time, and stop when `running` is False.

    `pairing` is for the PC side: it makes the code to show, and resets the pairing."""

    def __init__(self, zalo: ZaloPort, herdr: HerdrPort, replies: ReplyReader, clock: Clock,
                 state_folder: Path) -> None:
        self._zalo, self._herdr, self._replies, self._clock = zalo, herdr, replies, clock
        self.pairing = Pairing(state_folder, clock)
        self.running = True

    async def on_message(self, message: ZaloMessage) -> None:
        if not self.running or not message.private:
            return
        owner = self.pairing.owner()
        if owner is None:
            if self._is_recent(message) and self.pairing.try_code(message):
                await self._say('Paired. Only this chat can use the bridge. Write "help" for the commands.')
            return
        if (message.user_id, message.chat_id) != (owner.user_id, owner.chat_id):
            return

        kind = commands.kind_of(message.text)
        recent = self._is_recent(message)
        log.info("%s from %s, sent %s%s", kind, message.user_id, message.sent_at, "" if recent else ": too old")
        if not recent:
            await self._say("Not done: that message was not from the last 2 minutes. Send it again if you still want it.")
        elif kind == "help":
            await self._say(commands.HELP)
        elif kind == "shutdown":
            self.running = False        # first, so that it holds even when the answer can't be sent
            await self._say("The bridge has stopped. Start it again on the PC.")
        else:
            await self._say('That is not a command, so it was not sent to any agent. Write "help" for the commands.')

    def _is_recent(self, message: ZaloMessage) -> bool:
        """A time in the future means that one of the clocks is wrong, so the real age is unknown."""
        return message.sent_at is not None and abs(self._clock.now() - message.sent_at) <= OLDEST

    async def _say(self, text: str) -> bool:
        """Send a text to the owner, and to nobody else. True when Zalo accepted it."""
        owner = self.pairing.owner()
        if owner is None:
            return False
        try:
            await self._zalo.send_text(owner.chat_id, text)
        except ZaloError as error:
            log.error("Zalo did not take a message: %s", error)
            return False
        return True
