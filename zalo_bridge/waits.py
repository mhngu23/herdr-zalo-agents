"""When to look at an agent's screen for something it asks, and what the owner knows of it."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime, timedelta

from zalo_bridge.ports import Agent

DRAWN = timedelta(seconds=1.5)      # after a change, until a dialog is complete on the screen
# While an agent waits: the next request can take the place of an answered one without a new state.
AGAIN = timedelta(seconds=5)
SEND_AGAIN = [timedelta(minutes=minutes) for minutes in (1, 2, 5, 15, 60)]     # and then each hour


@dataclass
class Wait:
    state: str
    state_change: int
    due: datetime | None
    told: str | None = None         # the subject of the request that the owner was told of
    gone: bool = False              # it was not on the screen at the last look
    failed: int = 0                 # how often Zalo did not take the request


class Waits:
    """By agent number. Herdr's state alone doesn't decide, as it can say "done" with a question on
    the screen. So each change of state is a reason to look, and so is an agent not seen before."""

    def __init__(self) -> None:
        self._waits: dict[int, Wait] = {}

    def look(self, agents: Mapping[int, Agent], now: datetime) -> None:
        self._waits = {number: wait for number, wait in self._waits.items() if number in agents}
        for number, agent in agents.items():
            wait = self._waits.get(number)
            if wait is None or (wait.state, wait.state_change) != (agent.state, agent.state_change):
                self._waits[number] = Wait(agent.state, agent.state_change, now + DRAWN)

    def due(self, now: datetime) -> list[int]:
        return sorted(number for number, wait in self._waits.items() if wait.due and wait.due <= now)

    def look_again(self, number: int, at: datetime | None) -> None:
        """None: not before its state changes."""
        if number in self._waits:
            self._waits[number].due = at

    def knows(self, number: int, subject: str) -> bool:
        wait = self._waits.get(number)
        return wait is not None and wait.told == subject and not wait.gone

    def knows_something(self, number: int) -> bool:
        return number in self._waits and self._waits[number].told is not None

    def told(self, number: int, subject: str) -> None:
        if number in self._waits:
            self._waits[number].told, self._waits[number].gone = subject, False
            self._waits[number].failed = 0

    def not_sent(self, number: int, now: datetime) -> None:
        if number in self._waits:
            wait = self._waits[number]
            wait.due = now + SEND_AGAIN[min(wait.failed, len(SEND_AGAIN) - 1)]
            wait.failed += 1

    def nothing_there(self, number: int) -> bool:
        """No request on the screen. True when that is so for the second time and the owner was told
        of none."""
        wait = self._waits[number]
        again, wait.gone = wait.gone, True
        return again and wait.told is None

    def answered(self, number: int, now: datetime) -> None:
        """If it is still there soon after, the owner hears of it again."""
        if number in self._waits:
            self._waits[number].told, self._waits[number].due = None, now + DRAWN
