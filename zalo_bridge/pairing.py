"""Which one Zalo account may use the bridge."""

from __future__ import annotations

import logging
import secrets
from dataclasses import asdict, dataclass
from datetime import datetime, timedelta
from pathlib import Path

from zalo_bridge.ports import Clock, ZaloMessage
from zalo_bridge.state import read_json, write_json

log = logging.getLogger(__name__)

LETTERS = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"     # no I, L, O, 0 or 1, which look alike
CODE_LENGTH = 8
CODE_LIFE = timedelta(minutes=10)
TRIES = 5


@dataclass(frozen=True)
class Owner:
    user_id: str
    chat_id: str


class Pairing:
    """The owner is read from the file each time, so that a reset by another program on the PC
    counts at once."""

    def __init__(self, state_folder: Path, clock: Clock) -> None:
        self._file = state_folder / "pairing.json"
        self._clock = clock
        self._code: str | None = None
        self._code_ends: datetime | None = None
        self._tries_left = 0

    def owner(self) -> Owner | None:
        """The paired account. A file that can't be read or understood means that nobody is paired."""
        try:
            data = read_json(self._file)
        except (OSError, ValueError) as error:
            log.error("%s can't be read (%s), so nobody is paired. Pair again.", self._file, type(error).__name__)
            return None
        if data is None:
            return None
        user_id, chat_id = data.get("user_id"), data.get("chat_id")
        if not (isinstance(user_id, str) and user_id and isinstance(chat_id, str) and chat_id):
            log.error("%s is damaged, so nobody is paired. Pair again.", self._file)
            return None
        return Owner(user_id, chat_id)

    def new_code(self) -> str:
        """A code to show on the PC. It replaces the one before."""
        if self.owner():
            raise RuntimeError("An account is already paired. Reset the pairing first.")
        self._code = "".join(secrets.choice(LETTERS) for _ in range(CODE_LENGTH))
        self._code_ends = self._clock.now() + CODE_LIFE
        self._tries_left = TRIES
        return self._code

    def reset(self) -> None:
        """Forget the account and any open code. Raises OSError when the file can't be deleted."""
        self._code = None
        self._file.unlink(missing_ok=True)

    def try_code(self, message: ZaloMessage) -> bool:
        """Pair the sender if the message is the open code. Only call it while nobody is paired."""
        tried = message.text.strip().upper()
        if self._code is None or len(tried) != CODE_LENGTH or " " in tried:     # not a try at all
            return False
        if self._clock.now() >= self._code_ends:
            self._code = None
            log.warning("The pairing code has expired. Make a new one on the PC.")
            return False
        if tried != self._code:
            self._tries_left -= 1
            log.warning("Wrong pairing code from %r, %d tries left.", message.user_id, self._tries_left)
            if self._tries_left == 0:
                self._code = None
                log.warning("The pairing code no longer works. Make a new one on the PC.")
            return False
        try:
            write_json(self._file, asdict(Owner(message.user_id, message.chat_id)))
        except OSError as error:
            log.error("The pairing could not be saved (%s), so nobody is paired.", type(error).__name__)
            return False
        self._code = None
        log.info("Paired with %s, sent %s", message.user_id, message.sent_at)
        return True
