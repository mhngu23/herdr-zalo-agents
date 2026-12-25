"""The codes that tie an answer to one request. They are never written to the disk."""

from __future__ import annotations

import secrets
from dataclasses import dataclass
from datetime import datetime, timedelta

from zalo_bridge.dialogs import Dialog
from zalo_bridge.pairing import LETTERS
from zalo_bridge.ports import Clock

LENGTH = 4
LIFE = timedelta(minutes=15)
TRIES, TRIES_WITHIN = 5, timedelta(minutes=10)
REMEMBERED = 200


@dataclass(frozen=True)
class Request:
    """What the owner was shown, and may answer."""

    number: int
    terminal_id: str
    state: str
    state_change: int
    dialog: Dialog
    yes: int | None = None
    options: tuple[int, ...] = ()
    doubt: str = ""                 # why there is no "yes" and no "pick"


class BadCode(Exception):
    """The message says why, for the owner."""


class Codes:
    """At most one open code for each agent."""

    def __init__(self, clock: Clock) -> None:
        self._clock = clock
        self._open: dict[str, tuple[Request, datetime]] = {}
        self._closed: dict[str, str] = {}       # why they no longer work
        self._wrong: list[datetime] = []

    def new(self, number: int) -> str:
        """A code for this agent. It works only after `open`; the agent's old one stops at once."""
        for code, (request, _) in list(self._open.items()):
            if request.number == number:
                self.close(code, "was replaced by a newer one")
        while True:
            code = "".join(secrets.choice(LETTERS) for _ in range(LENGTH))
            if code not in self._open and code not in self._closed:
                return code

    def open(self, code: str, request: Request) -> None:
        self._open[code] = request, self._clock.now()

    def find(self, code: str) -> Request:
        """Raises BadCode, and cancels all codes after too many wrong ones."""
        now = self._clock.now()
        if code in self._open:
            request, opened = self._open[code]
            if timedelta(0) <= now - opened < LIFE:
                return request
            self.close(code, "has expired")
        if code in self._closed:
            raise BadCode(f"the code {code} {self._closed[code]}.")
        self._wrong = [tried for tried in self._wrong if now - tried < TRIES_WITHIN] + [now]
        if len(self._wrong) >= TRIES:
            self._wrong = []
            self.cancel_all("was cancelled after too many wrong ones")
            raise BadCode(f"{code} is not the code of a request. That was wrong {TRIES} times, so all codes are "
                          "cancelled.")
        raise BadCode(f"{code} is not the code of a request.")

    def close(self, code: str, why: str) -> None:
        self._open.pop(code, None)
        self._closed[code] = why
        if len(self._closed) > REMEMBERED:
            del self._closed[next(iter(self._closed))]

    def cancel_all(self, why: str) -> None:
        for code in list(self._open):
            self.close(code, why)
